"""Main-thread 3ds Max BakeToTexture integration. No separate renderer process."""
import base64
from datetime import datetime
import json
import math
import os
from pathlib import Path
import re
import time
import uuid
from contextlib import contextmanager

from pymxs import runtime as rt
from bencgn_max_ao_data import DEFAULTS, SCHEMA, filename, migrate_filename, atomic_json, validate, match_record
from bencgn_max_ao_output import validate_png, snapshot


class BakeCancelled(Exception):
    pass


def output_key(path):
    return os.path.normcase(os.path.abspath(str(path)))

UID_PROP='BenCGN_AO_UUID'
CONFIG_PROP='BenCGN_AO_Config_v1'
BACKUP_PROP='BenCGN_AO_LastMaterialBackup'
ACTIVE=None
SCENE_REVISION=0
OPTION_ALIASES={
    'samples':('samples','aosamples'), 'spread':('spread',),
    'distance':('maxdistance','maxdist','fardistance','farclip'),
    'falloff':('falloff',),
}


def on_scene_changed():
    global SCENE_REVISION
    SCENE_REVISION+=1


def valid_node(node):
    try:
        return node is not None and bool(rt.isValidNode(node))
    except Exception:
        return False


def norm(text):
    return re.sub('[^a-z0-9]','',str(text).lower())


def uid_for(node):
    value=rt.getUserProp(node,UID_PROP)
    if not value:
        value=str(uuid.uuid4())
        rt.setUserProp(node,UID_PROP,value)
    return str(value)


def geometry():
    return [n for n in rt.geometry if valid_node(n)]


def is_ao_map(m):
    name=norm(m.mapTypeName)
    return 'occlusion' in name or name in ('ao','arnoldao')


def simple_options(m):
    result={}
    for i in range(1,int(m.getOptionsCount())+1):
        if m.isOptionReadOnly(i):
            continue
        typ=int(m.getOptionType(i))
        value=m.getOptionValue(i)
        if typ==0:
            value=float(value)
        elif typ==1:
            value=int(value)
        elif typ==4:
            value=bool(value)
        elif typ==8215:
            value=[float(value.r),float(value.g),float(value.b)]
        else:
            continue
        result[str(m.getOptionName(i))]=value
    return result


def set_options(m, values):
    for i in range(1,int(m.getOptionsCount())+1):
        name=str(m.getOptionName(i))
        if name not in values or m.isOptionReadOnly(i):
            continue
        value=values[name]
        typ=int(m.getOptionType(i))
        if typ==8215:
            value=rt.color(*value[:3])
        elif typ==1:
            value=int(value)
        elif typ==0:
            value=float(value)
        elif typ==4:
            value=bool(value)
        else:
            continue
        # pymxs sends Python floats as MAXScript Double values. The native
        # Arnold bake element requires Float for its TYPE_FLOAT parameters.
        try:
            accepted=(rt.BenCGN_AO_SetFloatOption(m,i,value) if typ==0
                      else m.setOptionValue(i,value))
        except Exception as exc:
            raise RuntimeError('Could not set AO option {}: {}'.format(name,exc)) from exc
        if not accepted:
            raise RuntimeError('Arnold rejected AO option: '+name)


def install_callbacks():
    rt.execute('''
    global BenCGN_AO_MapDone
    global BenCGN_AO_SetFloatOption
    fn BenCGN_AO_SetFloatOption bakeMap optionIndex optionValue =
        bakeMap.setOptionValue optionIndex (optionValue as float)
    fn BenCGN_AO_MapDone ok filePath =
    (
        local py = python.import "bencgn_max_ao_core"
        py.on_map_baked ok filePath
    )
    callbacks.removeScripts id:#BenCGN_AO_Scene
    callbacks.addScript #filePostOpen "(python.import \\"bencgn_max_ao_core\\").on_scene_changed()" id:#BenCGN_AO_Scene
    callbacks.addScript #systemPostReset "(python.import \\"bencgn_max_ao_core\\").on_scene_changed()" id:#BenCGN_AO_Scene
    global BenCGN_AO_CheckUV
    global BenCGN_AO_UVIntegrity
    fn BenCGN_AO_UVIntegrity obj channel =
    (
        local msh = snapshotAsMesh obj
        if msh.numfaces == 0 then return "No faces"
        if not (meshop.getMapSupport msh channel) then return "Missing UV channel"
        local nv = meshop.getNumMapVerts msh channel
        local nf = meshop.getNumMapFaces msh channel
        if nv == 0 then return "Empty UV channel"
        if nf != msh.numfaces then return "UV face count does not match mesh"
        for i = 1 to nv do
        (
            local p = meshop.getMapVert msh channel i
            if p.x != p.x or p.y != p.y or p.z != p.z or abs(p.x) > 1e20 or abs(p.y) > 1e20 or abs(p.z) > 1e20 then return "Invalid UV coordinates (NaN/Infinity)"
        )
        for i = 1 to nf do
        (
            local f = meshop.getMapFace msh channel i
            if f.x < 1 or f.y < 1 or f.z < 1 or f.x > nv or f.y > nv or f.z > nv then return "Invalid UV face indices"
        )
        "OK"
    )
    fn BenCGN_AO_CheckUV obj channel =
    (
        local integrity = BenCGN_AO_UVIntegrity obj channel
        if integrity != "OK" then return integrity
        local msh = snapshotAsMesh obj
        if msh.numfaces == 0 then return "No faces"
        if not (meshop.getMapSupport msh channel) then return "Missing UV channel"
        local count = meshop.getNumMapVerts msh channel
        if count == 0 then return "Empty UV channel"
        for i = 1 to count do
        (
            local p = meshop.getMapVert msh channel i
            if p.x < -0.0001 or p.x > 1.0001 or p.y < -0.0001 or p.y > 1.0001 then return "UV outside 0-1"
        )
        "OK"
    )
    ''')


def on_map_baked(success, path):
    if ACTIVE is None:
        return True
    return ACTIVE.on_map(bool(success),str(path))


class Baker:
    def __init__(self, notify=None):
        self.settings=dict(DEFAULTS)
        self.settings['output_dir']=str(Path(str(rt.maxFilePath) or str(rt.getDir(rt.Name('renderoutput'))))/'AO_Bakes')
        self.rows=[]
        self.notify=notify or (lambda text:None)
        self.busy=False
        self.cancel_requested=False
        self.material_backup=''
        self.memory_backup=[]
        self.last_outputs={}
        self.finished_count=0
        self.total_count=0
        self.succeeded_count=0
        self.skipped_count=0
        self.failed_count=0
        self.phase='Idle'
        self.last_outcome='Idle'
        self.expected_outputs={}
        self.log=[]
        self.arnold=None
        self.ao_class_id=None
        self._btt_initialized=False
        self._last_scene_blob=None
        self.common_dirty=False
        self.common_dirty_keys=set()
        self.common_values={}
        self.common_mixed=set()
        self._map_cache=None
        self.capabilities=set()
        self.temporary_uv=[]
        self.render_log=None
        self.render_errors=[]
        self._render_log_offset=0
        self._render_log_tail=''
        install_callbacks()

    def message(self,text):
        self.log.append(str(text))
        self.notify(str(text))

    def check_cancel(self):
        if self.cancel_requested:
            raise BakeCancelled('Cancelled')

    @contextmanager
    def map_lookup(self):
        previous=self._map_cache
        if previous is None:
            cache={}
            for m in rt.BakeToTexture.getAllMaps():
                if is_ao_map(m):
                    cache.setdefault(int(rt.getHandleByAnim(m.sceneObject)),[]).append(m)
            self._map_cache=cache
        try:
            yield
        finally:
            self._map_cache=previous

    def candidates(self):
        return [dict(node=n, name=str(n.name), uid=str(rt.getUserProp(n,UID_PROP) or '')) for n in geometry()]

    def resolve(self, row, candidates=None):
        if valid_node(row.get('_node')):
            return row['_node']
        found,reason=match_record(row,candidates if candidates is not None else self.candidates())
        if not found:
            row['status']=reason
            return None
        node=found['node']
        row['_node']=node
        row['uid']=uid_for(node)
        row['name']=str(node.name)
        row['status']='Ready ('+reason+')'
        return node

    def row_for(self,node):
        return dict(uid=uid_for(node),name=str(node.name),enabled=True,
                    size=self.settings['size'],channel=self.settings['channel'],
                    filename=filename(str(node.name)),options={},_node=node,
                    _map_id=None,status='Ready')

    def add_selected(self):
        known=[self.resolve(r) for r in self.rows]
        for node in list(rt.selection):
            if rt.superClassOf(node) != rt.GeometryClass or node in known:
                continue
            uid=uid_for(node)
            # Copies inherit user properties. Give a newly added duplicate its own ID.
            if any(r['uid']==uid for r in self.rows):
                rt.setUserProp(node,UID_PROP,str(uuid.uuid4()))
            self.rows.append(self.row_for(node))
            known.append(node)
        self.sync_to_btt()

    def bind_selected(self,index):
        nodes=list(rt.selection)
        if len(nodes)!=1 or rt.superClassOf(nodes[0])!=rt.GeometryClass:
            raise ValueError('Select exactly one geometry object to bind this row')
        node=nodes[0]
        for i,row in enumerate(self.rows):
            if i!=index and self.resolve(row)==node:
                raise ValueError('That object is already in the list')
        row=self.rows[index]
        row.update(uid=uid_for(node),name=str(node.name),_node=node,_map_id=None,status='Bound')
        self.sync_to_btt()

    def ensure_arnold(self):
        if 'arnold' not in str(rt.classOf(rt.renderers.current)).lower():
            self._btt_initialized=False
            classes=[c for c in rt.RendererClass.classes if 'arnold' in str(c).lower()]
            if not classes:
                raise RuntimeError('Arnold/MAXtoA is not installed in this 3ds Max')
            if self.arnold is None:
                self.arnold=classes[0]()
            rt.renderers.current=self.arnold
        self.arnold=rt.renderers.current
        # Autodesk requires initialization before enumerating renderer bake maps.
        if not self._btt_initialized:
            rt.BakeToTexture.showDialog()
            self._btt_initialized=True
        entries=[str(x) for x in rt.BakeToTexture.getCompatibleMapTypes()]
        self.ao_class_id=None
        for text in entries:
            name=text.split(':',1)[0].strip()
            if 'arnold' in name.lower() and ('ambient' in name.lower() or 'occlusion' in name.lower()):
                tail=text.split(':',1)[-1]
                ids=[int(v) for v in re.findall(r'-?\d+',tail)]
                if len(ids)==2:
                    self.ao_class_id=ids
                    break

    def map_for(self,row,create=False):
        node=self.resolve(row)
        if not node:
            return None
        # The per-node getMaps() call raises an unclassified native exception
        # in the user's Max 2025 session. Enumerate the global queue and match
        # node references instead; an object with no maps produces an empty list.
        cache=getattr(self,'_map_cache',None)
        if cache is not None:
            maps=cache.get(int(rt.getHandleByAnim(node)),[])
        else:
            maps=[m for m in rt.BakeToTexture.getAllMaps()
                  if m.sceneObject==node and is_ao_map(m)]
        for m in maps:
            if int(m.id)==row.get('_map_id'):
                return m
        same=[m for m in maps if migrate_filename(str(node.name),str(m.fileName))==row['filename']]
        if len(same)==1:
            row['_map_id']=int(same[0].id)
            return same[0]
        if len(maps)==1:
            row['_map_id']=int(maps[0].id)
            return maps[0]
        if len(maps)>1:
            raise ValueError(row['name']+': multiple AO maps; import the intended map from BTT first')
        if not create or (row.get('_removed') and not row['enabled']):
            return None
        if self.ao_class_id:
            m=rt.BakeToTexture.addMapByClassID(node,rt.Array(*self.ao_class_id))
        else:
            m=rt.BakeToTexture.addMap(node,rt.Name('OcclusionMap'))
        if not m or not is_ao_map(m):
            raise RuntimeError('Arnold AO bake element is unavailable')
        row['_map_id']=int(m.id)
        row.pop('_removed',None)
        if cache is not None:
            cache.setdefault(int(rt.getHandleByAnim(node)),[]).append(m)
        return m

    def common_options(self,m):
        existing=simple_options(m)
        values={}
        s=self.settings
        aliases={alias:s[key] for key,names in OPTION_ALIASES.items() for alias in names}
        aliases.update({'bright':[255.,255.,255.],'brightcolor':[255.,255.,255.],'white':[255.,255.,255.],
                 'dark':[0.,0.,0.],'darkcolor':[0.,0.,0.],'black':[0.,0.,0.],
                 'selfonly':False,'selfocclusion':False,'filtering':True,'filter':True,'filteron':True})
        for name in existing:
            if norm(name) in aliases:
                values[name]=aliases[norm(name)]
        return values

    def aa_property(self):
        if self.arnold is None:
            return None
        owners=[self.arnold]
        if rt.isProperty(self.arnold,rt.Name('options')):
            owners.append(rt.getProperty(self.arnold,rt.Name('options')))
        for owner in owners:
            if owner is not None:
                for prop in rt.getPropNames(owner):
                    if norm(prop)=='aasamples':
                        return owner,prop
        return None

    def update_capabilities(self):
        options=[]
        for row in self.rows:
            if valid_node(row.get('_node')) and not row.get('_removed'):
                names={norm(n) for n in row['options']}
                options.append({key for key,aliases in OPTION_ALIASES.items() if names.intersection(aliases)})
        self.capabilities=set.intersection(*options) if options else set()
        if self.aa_property():
            self.capabilities.add('aa')

        self.common_values={}
        self.common_mixed=set()
        for key,aliases in OPTION_ALIASES.items():
            values=[v for row in self.rows if row.get('enabled') and not row.get('_removed')
                    for name,v in row['options'].items() if norm(name) in aliases]
            if values and all(v==values[0] for v in values):
                self.common_values[key]=values[0]
                if key not in self.common_dirty_keys:
                    self.settings[key]=values[0]
            elif values:
                self.common_mixed.add(key)

    def sync_to_btt(self, apply_common=False, internal=False):
        if self.busy and not internal:
            return
        self.ensure_arnold()
        with self.map_lookup():
            self._sync_maps(apply_common)

    def _sync_maps(self, apply_common):
        dirty=set(self.common_dirty_keys)
        if self.common_dirty and not dirty:
            dirty=set(OPTION_ALIASES)-self.common_mixed
        if apply_common:
            dirty |= set(OPTION_ALIASES)-self.common_mixed
        rt.BakeToTexture.outputPath=self.settings['output_dir']
        for row in self.rows:
            m=self.map_for(row,create=True)
            if m is None:
                continue
            row['filename']=migrate_filename(str(m.sceneObject.name),row['filename'])
            m.renderable=bool(row['enabled'])
            m.fileName=row['filename']
            m.fileType='png'
            m.setImageSize(int(row['size']),int(row['size']))
            # Never ask BTT for a channel that does not exist yet. Native setters
            # can reject it without raising a Python exception in batch mode.
            uv_state=str(rt.BenCGN_AO_CheckUV(m.sceneObject,int(row['channel'])))
            row['_uv_pending']=uv_state!='OK'
            if not row['_uv_pending']:
                m.uvChannel=int(row['channel'])
                if int(m.uvChannel)!=int(row['channel']):
                    row['_uv_pending']=True
                    m.renderable=False
                    raise RuntimeError(row['name']+': native BTT rejected UV channel '+str(row['channel']))
            else:
                m.renderable=False
            m.edgePadding=int(self.settings['padding'])
            m.backgroundColor=rt.color(0,0,0)
            m.projectionModifierIndex=0  # Projection from SELF, while AO sees neighbors.
            m.UDIMEnabled=False
            common=self.common_options(m)
            if not row['options']:
                row['options'].update(common)
            else:
                aliases={alias for key in dirty for alias in OPTION_ALIASES[key]}
                row['options'].update({k:v for k,v in common.items() if norm(k) in aliases})
            # Scene contact AO and neutral endpoints are required for this tool.
            forced={'selfonly','selfocclusion','bright','brightcolor','white','dark','darkcolor','black'}
            row['options'].update({k:v for k,v in self.common_options(m).items() if norm(k) in forced})
            set_options(m,row['options'])
            row['options']=simple_options(m)
            row['status']=('UV '+str(row['channel'])+': '+uv_state if row['_uv_pending'] else 'Synced: '+str(m.mapTypeName))
            alpha,typ=rt.pngio.getAlpha(),rt.pngio.getType()
            try:
                rt.pngio.setAlpha(False)
                rt.pngio.setType(rt.Name('true24'))
                if not m.applyImageTypeSettings():
                    raise RuntimeError('Could not configure PNG output for '+row['name'])
            finally:
                rt.pngio.setAlpha(alpha)
                rt.pngio.setType(typ)
        self.common_dirty=False
        self.common_dirty_keys.clear()
        self.update_capabilities()
        self.save_scene_state()

    def pull_btt(self, import_new=False):
        if self.busy:
            return
        native=[m for m in rt.BakeToTexture.getAllMaps() if is_ao_map(m)]
        if import_new:
            known={r.get('_map_id') for r in self.rows}
            for m in native:
                if int(m.id) not in known:
                    same=[r for r in self.rows if self.resolve(r)==m.sceneObject]
                    if same and same[0].get('_map_id') is None:
                        row=same[0]
                    else:
                        row=self.row_for(m.sceneObject)
                        self.rows.append(row)
                    row['_map_id']=int(m.id)
        by_id={int(m.id):m for m in native}
        for row in self.rows:
            m=by_id.get(row.get('_map_id'))
            if m is None:
                if valid_node(row.get('_node')) and row.get('_map_id') is not None:
                    row['status']='Removed in BTT (disabled)'
                    row['enabled']=False
                    row['_map_id']=None
                    row['_removed']=True
                continue
            updated_name=migrate_filename(str(m.sceneObject.name),str(m.fileName))
            if updated_name!=str(m.fileName):
                m.fileName=updated_name
            row.update(name=str(m.sceneObject.name),_node=m.sceneObject,
                       size=int(m.imageWidth),
                       filename=str(m.fileName),options=simple_options(m))
            if not row.get('_uv_pending'):
                row.update(enabled=bool(m.renderable),channel=int(m.uvChannel))
            if not row.get('_uv_pending') and row.get('status') not in ('Done','Failed','Skipped','Cancelled'):
                row['status']='BTT: '+str(m.mapTypeName)
        if import_new:
            self.settings['output_dir']=str(rt.BakeToTexture.outputPath)
        self.update_capabilities()
        self.save_scene_state()

    def remove_rows(self,indices):
        for index in sorted(indices,reverse=True):
            row=self.rows[index]
            m=self.map_for(row)
            if m:
                rt.BakeToTexture.deleteMapById(int(m.id))
            self.rows.pop(index)
        self.save_scene_state()

    def config(self):
        rows=[]
        for row in self.rows:
            node=self.resolve(row)
            if node:
                row['name']=str(node.name)
            rows.append({k:v for k,v in row.items() if not k.startswith('_') and k!='status'})
        return dict(schema=SCHEMA,settings=dict(self.settings),objects=rows,material_backup=self.material_backup)

    def save_scene_state(self):
        blob=base64.b64encode(json.dumps(self.config(),ensure_ascii=False).encode('utf-8')).decode('ascii')
        if blob!=self._last_scene_blob:
            rt.setUserProp(rt.rootNode,CONFIG_PROP,blob)
            self._last_scene_blob=blob

    def load_scene_state(self):
        blob=rt.getUserProp(rt.rootNode,CONFIG_PROP)
        if blob:
            self.load_data(json.loads(base64.b64decode(str(blob)).decode('utf-8')))
            # Reconnect persisted rows to native maps before polling.
            for row in self.rows:
                m=self.map_for(row)
                if m is not None and int(m.uvChannel)!=int(row['channel']):
                    row['_uv_pending']=True
                    row['status']='Pending UV '+str(row['channel'])

    def save_config(self,path):
        self.pull_btt()
        atomic_json(path,self.config())

    def load_data(self,data):
        checked=validate(data)
        self.settings=checked['settings']
        self.rows=checked['objects']
        self.material_backup=checked['material_backup']
        candidates=self.candidates()
        for row in self.rows:
            row.update(_node=None,_map_id=None,status='Not resolved')
            self.resolve(row,candidates)

    def load_config(self,path):
        if Path(path).stat().st_size>20*1024*1024:
            raise ValueError('Config file is too large')
        self.load_data(json.loads(Path(path).read_text(encoding='utf-8-sig')))
        self.sync_to_btt()

    def prepare_uv(self,row):
        node=self.resolve(row)
        if not node:
            raise ValueError(row['name']+': '+row['status'])
        if not node.renderable:
            raise ValueError(row['name']+': Renderable is disabled in Object Properties')
        state=str(rt.BenCGN_AO_CheckUV(node,int(row['channel'])))
        if state in ('Missing UV channel','Empty UV channel') and self.settings['auto_uv']:
            unwrap=rt.Unwrap_UVW()
            unwrap.name='BenCGN_AO_UV'+str(row['channel'])
            previous=list(rt.selection)
            try:
                rt.addModifier(node,unwrap)
                unwrap.setMapChannel(int(row['channel']))
                rt.select(node)
                rt.modPanel.setCurrentObject(unwrap)
                unwrap.flattenMap(66.0,rt.Array(),min(.05,(2*self.settings['padding']+4)/row['size']),True,0,True,True)
                state=str(rt.BenCGN_AO_CheckUV(node,int(row['channel'])))
                if state!='OK':
                    raise ValueError(state)
            except Exception:
                rt.deleteModifier(node,unwrap)
                raise
            finally:
                rt.select(rt.Array(*[n for n in previous if valid_node(n)]))
        if state!='OK':
            raise ValueError(row['name']+': '+state+'. Supply a non-overlapping UV channel '+str(row['channel']))

    def backup_materials(self,folder):
        if self.memory_backup:
            raise RuntimeError('Restore Materials must finish before making another backup or bake.')
        entries=[]
        lib=rt.MaterialLibrary()
        unique={}
        self.memory_backup=[]
        nodes=geometry()
        for index,node in enumerate(nodes):
            if self.busy:
                if index%25==0:
                    self.message('Backing up materials {}/{}'.format(index,len(nodes)))
                self.check_cancel()
            material=node.material
            self.memory_backup.append((node,material))
            index=None
            if material is not None:
                handle=int(rt.getHandleByAnim(material))
                if handle not in unique:
                    rt.append(lib,material)
                    unique[handle]=int(lib.count)-1
                index=unique[handle]
            entries.append(dict(uid=uid_for(node),name=str(node.name),material_index=index))
        backup=folder/'_BenCGN_Material_Backups'/(datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:6])
        backup.mkdir(parents=True)
        matfile=backup/'original_materials.mat'
        if int(lib.count) and not rt.saveTempMaterialLibrary(lib,str(matfile)):
            raise RuntimeError('Could not save original materials; whitening was cancelled')
        manifest=backup/'restore_materials.json'
        atomic_json(manifest,dict(schema='bencgn.material-backup.v1',library=matfile.name,
                                  material_count=int(lib.count),objects=entries))
        self.material_backup=str(manifest)
        rt.setUserProp(rt.rootNode,BACKUP_PROP,str(manifest))
        self.save_scene_state()
        return manifest

    def white_scene(self):
        white=rt.Physical_Material()
        white.name='BenCGN_AO_Temporary_White'
        values=dict(base_color=rt.color(255,255,255),base_weight=1.0,metalness=0.0,
                    roughness=1.0,reflectivity=0.0,transparency=0.0,
                    emission=0.0,coat=0.0)
        for key,value in values.items():
            if rt.isProperty(white,rt.Name(key)):
                rt.setProperty(white,rt.Name(key),value)
        for index,(node,material) in enumerate(self.memory_backup):
            if index%25==0:
                self.message('Applying white material {}/{}'.format(index,len(self.memory_backup)))
            self.check_cancel()
            if valid_node(node):
                node.material=white
        nodes=geometry()
        wrong=[str(node.name) for node in nodes if node.material!=white]
        if wrong:
            raise RuntimeError('White material assignment failed: '+', '.join(wrong))
        self.message('Verified white material on {}/{} geometry objects'.format(len(nodes),len(nodes)))
        return white

    def prepare_export_uv(self,rows):
        """Repair only malformed export UV1 while the scene uses flat white.

        Arnold exports channel 1 even when baking channel 2. NaN UVs on a
        neighboring object can abort the entire render with a successful BTT
        callback. A temporary UVW Map preserves geometry/contact AO and UV2.
        """
        self.message('Checking scene UV data for Arnold export...')
        channel_one_targets=[self.resolve(r) for r in rows if int(r['channel'])==1]
        checked=0
        nodes=geometry()
        for index,node in enumerate(nodes):
            if index%25==0:
                self.message('Checking export UV {}/{}'.format(index,len(nodes)))
            self.check_cancel()
            if not node.renderable or (node.isHidden and not rt.rendHidden):
                continue
            checked+=1
            state=str(rt.BenCGN_AO_UVIntegrity(node,1))
            # An absent channel is legal for a flat untextured occluder.
            if state in ('OK','No faces','Missing UV channel'):
                continue
            if node in channel_one_targets:
                raise ValueError(str(node.name)+': invalid bake UV1: '+state)
            mod=rt.UVWMap(mapChannel=1,maptype=4)
            mod.name='BenCGN_AO_Temporary_ExportUV1'
            rt.addModifier(node,mod)
            self.temporary_uv.append((node,mod))
            repaired=str(rt.BenCGN_AO_UVIntegrity(node,1))
            if repaired!='OK':
                raise RuntimeError(str(node.name)+': could not prepare Arnold export UV1: '+repaired)
            self.message('Temporary export UV1 repair: {} ({})'.format(node.name,state))
        self.message('Checked {} renderable geometry objects; {} temporary UV1 repairs'.format(checked,len(self.temporary_uv)))

    def restore_export_uv(self):
        remaining=[]
        for node,mod in reversed(self.temporary_uv):
            if valid_node(node):
                try:
                    rt.deleteModifier(node,mod)
                except Exception:
                    remaining.append((node,mod))
        self.temporary_uv=list(reversed(remaining))
        if remaining:
            raise RuntimeError('Temporary UV modifier removal failed: '+', '.join(str(n.name) for n,_ in remaining))

    def begin_render_log(self,folder,saved):
        self.render_errors=[]
        self.render_log=None
        self._render_log_offset=0
        self._render_log_tail=''
        keys=('log_to_file','log_file','verbosity_level')
        if not all(rt.isProperty(self.arnold,rt.Name(k)) for k in keys):
            self.message('Arnold file logging is unavailable; render error checks are limited')
            return
        logdir=folder/'_BenCGN_Render_Logs'
        logdir.mkdir(exist_ok=True)
        self.render_log=logdir/(datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:8]+'.log')
        for key in keys:
            saved.append((self.arnold,rt.Name(key),rt.getProperty(self.arnold,rt.Name(key))))
        self.arnold.log_file=str(self.render_log)
        self.arnold.verbosity_level=4
        self.arnold.log_to_file=True

    def read_render_errors(self):
        if self.render_log and self.render_log.is_file():
            if self.render_log.stat().st_size<self._render_log_offset:
                self._render_log_offset=0
                self._render_log_tail=''
            with self.render_log.open('rb') as stream:
                stream.seek(self._render_log_offset)
                text=self._render_log_tail+stream.read().decode('utf-8',errors='replace')
                self._render_log_offset=stream.tell()
            lines=text.splitlines(keepends=True)
            self._render_log_tail=''
            if lines and not lines[-1].endswith(('\n','\r')):
                self._render_log_tail=lines[-1]
            for line in lines:
                if re.search(r'\b(?:ERROR|FATAL)\s*\|',line,re.IGNORECASE):
                    detail=line.split('|',1)[-1].strip()
                    if detail not in self.render_errors:
                        self.render_errors.append(detail)
        return self.render_errors

    def restore_memory(self):
        errors=[]
        for node,material in self.memory_backup:
            if valid_node(node):
                try:
                    node.material=material
                except Exception:
                    errors.append(str(node.name))
        if not errors:
            self.memory_backup=[]
        else:
            raise RuntimeError('Could not restore materials on: '+', '.join(errors))

    def restore_backup(self,path=None):
        if self.memory_backup:
            self.restore_memory()
            return 'Original materials restored from memory'
        path=Path(path or self.material_backup or str(rt.getUserProp(rt.rootNode,BACKUP_PROP) or ''))
        data=json.loads(path.read_text(encoding='utf-8'))
        if data.get('schema')!='bencgn.material-backup.v1':
            raise ValueError('Invalid material backup')
        lib=rt.loadTempMaterialLibrary(str(path.parent/data['library'])) if data['material_count'] else []
        candidates=self.candidates()
        restored,skipped=0,[]
        for entry in data['objects']:
            found,reason=match_record(entry,candidates)
            if not found:
                skipped.append(entry['name']+': '+reason)
                continue
            index=entry['material_index']
            found['node'].material=lib[index] if index is not None else None
            restored+=1
        rt.redrawViews()
        return '{} restored; {} unresolved'.format(restored,len(skipped))

    def on_map(self,success,path):
        key=output_key(path)
        entry=self.expected_outputs.get(key)
        if entry is None:
            self.message('Unexpected bake callback: '+str(path))
            self.cancel_requested=True
            return False
        if entry['status']!='Pending':
            return not self.cancel_requested
        ok,reason=validate_png(path,int(entry['row']['size']))
        if ok and snapshot(path)==entry['before']:
            ok,reason=False,'Output was not updated by this bake'
        ok=bool(success and ok and not self.read_render_errors())
        entry['status']='Done' if ok else 'Failed'
        entry['row']['status']=entry['status']
        self.last_outputs[str(entry['path'])]=ok
        self.finished_count+=1
        self.succeeded_count+=int(ok)
        self.failed_count+=int(not ok)
        self.message('{}: {}{}'.format(entry['status'],Path(path).name,
                     '' if ok else ' ('+(reason or 'Renderer reported failure')+')'))
        return bool(ok and not self.cancel_requested)

    def reconcile_outputs(self,native_result):
        missing=[]
        for entry in self.expected_outputs.values():
            if entry['status']=='Pending':
                entry['status']='Failed' if native_result else 'Cancelled'
                entry['row']['status']=entry['status']
                if native_result:
                    missing.append(entry['path'].name)
                    self.last_outputs[str(entry['path'])]=False
                    self.failed_count+=1
        if missing:
            raise RuntimeError('Missing bake completion/output: '+', '.join(missing))
        if any(e['status']=='Failed' for e in self.expected_outputs.values()):
            raise RuntimeError('One or more AO images failed validation; inspect the log.')
        return bool(native_result and not self.cancel_requested)

    def bake(self):
        global ACTIVE
        if self.busy:
            raise RuntimeError('Bake is already running')
        if self.memory_backup:
            raise RuntimeError('Restore Materials must finish before starting another bake.')
        self.last_outputs={}
        self.expected_outputs={}
        self.finished_count=self.succeeded_count=self.skipped_count=self.failed_count=0
        self.total_count=0
        self.cancel_requested=False
        self.phase='Preparing'
        self.last_outcome='Running'
        self.render_errors=[]
        self.render_log=None
        self.log=[]
        flags=[]
        output_modes=[]
        native_flags={}
        arnold_values=[]
        hidden_renderables=[]
        render_hidden=bool(rt.rendHidden)
        folder=None
        rows=[]
        result=False
        errors=[]
        self.busy=True
        ACTIVE=self
        try:
            if self.temporary_uv:
                self.restore_export_uv()
            # Rows are the requested configuration. A failed native UV setter
            # must never pull the previous channel back over that request.
            validate(self.config())
            rows=[r for r in self.rows if r['enabled']]
            if not rows:
                raise ValueError('Add objects to the list and enable at least one row')
            self.total_count=len(rows)
            for row in rows:
                row['status']='Queued'
            folder=Path(self.settings['output_dir']).expanduser().resolve()
            folder.mkdir(parents=True,exist_ok=True)
            self.message('Preparing {} maps...'.format(len(rows)))
            self.check_cancel()
            seen=set()
            render_rows=[]
            for index,row in enumerate(rows):
                self.check_cancel()
                name=row['filename'].casefold()
                if name in seen:
                    raise ValueError('Duplicate output filename: '+row['filename'])
                seen.add(name)
                path=folder/(row['filename']+'.png')
                entry=dict(row=row,path=path,before=snapshot(path),status='Pending')
                self.expected_outputs[output_key(path)]=entry
                if path.exists() and not self.settings['overwrite']:
                    ok,reason=validate_png(path,int(row['size']))
                    if not ok:
                        entry['status']=row['status']='Failed'
                        self.failed_count+=1
                        self.last_outputs[str(path)]=False
                        raise ValueError('Existing PNG is invalid: '+path.name+' ('+reason+'). Enable Overwrite PNG to rebuild it.')
                    entry['status']=row['status']='Skipped'
                    self.last_outputs[str(path)]=True
                    self.skipped_count+=1
                    self.finished_count+=1
                else:
                    # Create/validate UV before BTT receives its channel.
                    self.prepare_uv(row)
                    render_rows.append(row)
                if index%10==0 or index==len(rows)-1:
                    self.message('Checked UV/output {}/{}'.format(index+1,len(rows)))
            self.check_cancel()
            if render_rows:
                self.sync_to_btt(internal=True)
                for entry in self.expected_outputs.values():
                    if entry['status']=='Skipped':
                        entry['row']['status']='Skipped'
                self.check_cancel()
                allmaps=list(rt.BakeToTexture.getAllMaps())
                flags=[(m,bool(m.renderable)) for m in allmaps]
                with self.map_lookup():
                    maps=[(row,self.map_for(row)) for row in render_rows]
                if any(m is None for _,m in maps):
                    raise RuntimeError('A queued AO map could not be resolved')
                own_ids={int(m.id) for _,m in maps}
                native_flags={key:getattr(rt.BakeToTexture,key) for key in
                              ('autoCloseProgressDialog','showFrameBuffer','alwaysOverwriteExistingFiles','alwaysSkipExistingFiles')}
                targets=[self.resolve(row) for row in render_rows]
                if not render_hidden and any(node.isHidden for node in targets):
                    for node in geometry():
                        if node.isHidden and node.renderable and node not in targets:
                            hidden_renderables.append(node)
                            node.renderable=False
                    rt.rendHidden=True
                for m in allmaps:
                    m.renderable=int(m.id) in own_ids
                for row,m in maps:
                    node=self.resolve(row)
                    mode=rt.BakeToTexture.getOutputTo(node)
                    newmat=rt.BakeToTexture.getNewMaterial(node) if str(mode).lower().endswith('createnewmaterial') else None
                    output_modes.append((node,mode,newmat))
                    if not rt.BakeToTexture.setOutputTo(node,rt.Name('FilesOnly')):
                        raise RuntimeError(row['name']+': could not set Files Only output')
                    if int(m.uvChannel)!=int(row['channel']):
                        raise RuntimeError(row['name']+': native UV channel does not match requested UV')
                    if not m.bakeable:
                        raise ValueError(row['name']+': invalid AO settings in Bake to Texture')
                if not rt.BakeToTexture.bakeableMapsAreValid():
                    raise ValueError('Bake to Texture reports invalid maps')
                aa=self.aa_property()
                if aa:
                    owner,prop=aa
                    arnold_values.append((owner,prop,rt.getProperty(owner,prop)))
                    rt.setProperty(owner,prop,self.settings['aa'])
                self.message('Backing up original materials...')
                self.check_cancel()
                self.backup_materials(folder)
                self.message('Applying temporary white material...')
                self.check_cancel()
                self.white_scene()
                self.prepare_export_uv(render_rows)
                self.check_cancel()
                self.begin_render_log(folder,arnold_values)
                rt.BakeToTexture.outputPath=str(folder)
                # Batch Quiet Mode rejects UI settings. Do not attempt them there.
                if not rt.maxOps.isInNonInteractiveMode():
                    rt.BakeToTexture.autoCloseProgressDialog=True
                    rt.BakeToTexture.showFrameBuffer=self.settings['show_framebuffer']
                rt.BakeToTexture.alwaysOverwriteExistingFiles=True
                rt.BakeToTexture.alwaysSkipExistingFiles=False
                self.phase='Baking'
                for row in render_rows:
                    row['status']='Queued for Arnold'
                self.message('Baking Arnold AO - native Cancel stops the active render')
                self.check_cancel()
                result=bool(rt.BakeToTexture.bake(onMapBakedCallback=rt.BenCGN_AO_MapDone))
                if self.read_render_errors():
                    for entry in self.expected_outputs.values():
                        if entry['status']!='Skipped':
                            entry['status']=entry['row']['status']='Failed'
                            self.last_outputs[str(entry['path'])]=False
                    raise RuntimeError('Arnold render error: '+'; '.join(self.render_errors))
                result=self.reconcile_outputs(result)
            else:
                result=True
                self.message('All outputs validated; skipped {} existing PNGs'.format(self.skipped_count))
        except BakeCancelled:
            result=False
        except Exception as exc:
            errors.append(str(exc))
        finally:
            for entry in self.expected_outputs.values():
                if entry['status']=='Pending':
                    entry['status']=entry['row']['status']='Failed' if errors else 'Cancelled'
            self.phase='Restoring'
            # Notification must not prevent cleanup if the UI has been destroyed.
            try:
                self.message('Restoring original scene state...')
            except Exception:
                pass
            for restore in (self.restore_export_uv,self.restore_memory):
                try:
                    restore()
                except Exception as exc:
                    errors.append(str(exc))
            for node,mode,newmat in output_modes:
                try:
                    if valid_node(node):
                        restored=(rt.BakeToTexture.setOutputTo(node,mode,material=newmat) if newmat is not None
                                  else rt.BakeToTexture.setOutputTo(node,mode))
                        if not restored:
                            errors.append('Output mode restore rejected: '+str(node.name))
                except Exception as exc:
                    errors.append('Output mode restore: '+str(exc))
            for m,enabled in flags:
                try:
                    m.renderable=enabled
                except Exception as exc:
                    errors.append('Bake map restore: '+str(exc))
            for owner,prop,value in arnold_values:
                try:
                    rt.setProperty(owner,prop,value)
                except Exception as exc:
                    errors.append('Arnold setting restore: '+str(exc))
            for node in hidden_renderables:
                try:
                    if valid_node(node): node.renderable=True
                except Exception as exc:
                    errors.append('Object renderability restore: '+str(exc))
            try:
                rt.rendHidden=render_hidden
            except Exception as exc:
                errors.append('Render Hidden restore: '+str(exc))
            for key,value in native_flags.items():
                if key in ('autoCloseProgressDialog','showFrameBuffer') and rt.maxOps.isInNonInteractiveMode():
                    continue
                try:
                    setattr(rt.BakeToTexture,key,value)
                except Exception as exc:
                    errors.append('BTT setting restore: '+str(exc))
            self.busy=False
            ACTIVE=None
            self.failed_count=sum(e['status']=='Failed' for e in self.expected_outputs.values())
            self.succeeded_count=sum(e['status']=='Done' for e in self.expected_outputs.values())
            try:
                rt.redrawViews()
                self.save_scene_state()
                if folder is not None:
                    atomic_json(folder/'BenCGN_AO_Last_Config.json',self.config())
            except Exception as exc:
                errors.append('Saving bake config: '+str(exc))
            self.phase=self.last_outcome='Failed' if errors else ('Finished' if result and not self.cancel_requested else 'Cancelled')
            summary='{}: {} done, {} skipped, {} failed'.format(self.phase,self.succeeded_count,self.skipped_count,self.failed_count)
            if self.memory_backup:
                summary+=' - RESTORE NEEDED: use Restore Materials before baking again'
            self.message(summary)
            if folder is not None:
                try:
                    (folder/'BenCGN_AO_Last_Bake.log').write_text('\n'.join(self.log+errors),encoding='utf-8')
                except Exception as exc:
                    errors.append('Writing bake log: '+str(exc))
                    self.phase=self.last_outcome='Failed'
        if errors:
            raise RuntimeError('\n'.join(errors))
        return self.last_outcome=='Finished'

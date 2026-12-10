"""Run only with 3dsmaxbatch.exe; creates an isolated throwaway scene."""
import sys, json, time, traceback, tempfile
from pathlib import Path
from pymxs import runtime as rt
SOURCE=Path(__file__).resolve().parents[1]/'ArchTool'/'ArnoldAO'
sys.path.insert(0,str(SOURCE))
OUT=Path(tempfile.gettempdir())/'BenCGN_AO_106_native_test'
OUT.mkdir(exist_ok=True)
results=[]
try:
    assert rt.maxOps.isInNonInteractiveMode()
    rt.resetMaxFile(rt.Name('noPrompt'))
    import bencgn_max_ao_core as core
    from bencgn_max_ao_output import validate_png
    def make_baker(label,channel=1,auto_uv=False):
        rt.BakeToTexture.deleteAllMaps()
        b=core.Baker()
        b.settings.update(output_dir=str(OUT/label),size=32,channel=channel,auto_uv=auto_uv,samples=1,aa=1,padding=2)
        nodes=[rt.Plane(name=label+str(i),width=10,length=10,widthsegs=1,lengthsegs=1,pos=rt.Point3(i*20,0,0)) for i in range(2)]
        material=rt.Physical_Material()
        for n in nodes: n.material=material
        b.rows=[b.row_for(n) for n in nodes]
        b.ensure_arnold()
        b.arnold.render_device=0
        b.arnold.gpu_rendering=False
        return b,nodes,material
    b,nodes,mat=make_baker('normal')
    t=time.perf_counter()
    assert b.bake() and b.phase=='Finished'
    assert b.succeeded_count==2 and b.failed_count==0
    assert all(n.material==mat for n in nodes)
    assert all(validate_png(p,32)[0] for p in b.last_outputs)
    results.append(dict(case='normal',passed=True,seconds=round(time.perf_counter()-t,3)))
    b.settings['overwrite']=False
    assert b.bake() and b.skipped_count==2 and b.succeeded_count==0
    assert all(r['status']=='Skipped' for r in b.rows)
    results.append(dict(case='skip_valid',passed=True))
    Path(next(iter(b.last_outputs))).write_bytes(b'')
    try: b.bake()
    except RuntimeError as exc: assert 'Existing PNG is invalid' in str(exc)
    else: raise AssertionError('Corrupt existing PNG accepted')
    assert b.phase=='Failed' and all(n.material==mat for n in nodes)
    results.append(dict(case='reject_corrupt',passed=True))
    b,nodes,mat=make_baker('cancel')
    def stop(text):
        if text.startswith('Baking Arnold AO'): b.cancel_requested=True
    b.notify=stop
    assert not b.bake() and b.phase=='Cancelled' and b.succeeded_count==0
    assert not list(Path(b.settings['output_dir']).glob('*.png'))
    assert all(n.material==mat for n in nodes)
    results.append(dict(case='stop_before_render',passed=True))
    b,nodes,mat=make_baker('auto_uv2',channel=2,auto_uv=True)
    b.sync_to_btt()
    b.pull_btt()
    assert all(r['channel']==2 and r['enabled'] for r in b.rows)
    assert b.bake(), b.log
    assert all(int(b.map_for(r).uvChannel)==2 for r in b.rows)
    assert all(n.material==mat for n in nodes)
    assert all(validate_png(p,32)[0] for p in b.last_outputs)
    results.append(dict(case='auto_uv2_correct_channel',passed=True))
    # Native option changes must update common state, and intentional edits
    # must not flatten an unrelated mixed option across rows.
    maps=[b.map_for(r) for r in b.rows]
    for m in maps:
        opts=core.simple_options(m)
        samples=next(k for k in opts if core.norm(k) in core.OPTION_ALIASES['samples'])
        core.set_options(m,{samples:16})
    b.pull_btt()
    assert b.settings['samples']==16 and b.common_values['samples']==16
    core.set_options(maps[1],{samples:8})
    b.pull_btt()
    assert 'samples' in b.common_mixed
    b.settings['distance']=23.0; b.common_dirty=True; b.common_dirty_keys={'distance'}
    b.sync_to_btt()
    assert [core.simple_options(m)[samples] for m in maps]==[16,8]
    results.append(dict(case='native_samples_sync_and_mixed_preserved',passed=True))
    import bencgn_max_ao
    w=bencgn_max_ao.show()
    w.model=b; w.read_settings(); w.refresh_table(); w.update_progress()
    assert w.samples.lineEdit().placeholderText()=='Mixed'
    assert w.windowTitle().endswith('1.0.6')
    w.close()
    results.append(dict(case='real_qt_ui',passed=True))
except Exception:
    results.append(dict(passed=False,error=traceback.format_exc()))
finally:
    (OUT/'results.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
    print(json.dumps(results,indent=2))

"""BenCGN Arnold AO UI for 3ds Max 2022+ (PySide2 / PySide6)."""
import json
from pathlib import Path
import traceback
try:
    from PySide6 import QtCore, QtGui, QtWidgets
except ImportError:
    from PySide2 import QtCore, QtGui, QtWidgets
import qtmax
from pymxs import runtime as rt
from bencgn_max_ao_core import Baker, valid_node
import bencgn_max_ao_core as core

VERSION='1.0.6'
WINDOW=None


class AOWindow(QtWidgets.QDialog):
    def __init__(self):
        super().__init__(qtmax.GetQMaxMainWindow())
        self.setWindowTitle('BenCGN | Arnold AO Baker '+VERSION)
        self.resize(540,560)
        self.setMinimumSize(460,440)
        self.setWindowFlags(self.windowFlags() | QtCore.Qt.WindowMinMaxButtonsHint)
        self.guard=False
        self.reading_settings=False
        self.common_edits=set()
        self.model=Baker(self.log_message)
        self.scene_revision=core.SCENE_REVISION
        self.build_ui()
        try:
            self.model.load_scene_state()
        except Exception as exc:
            self.log_message('Saved scene config could not be read: '+str(exc))
        self.read_settings()
        self.refresh_table()
        self.timer=QtCore.QTimer(self)
        self.timer.setInterval(1200)
        self.timer.timeout.connect(self.poll_native)
        self.timer.start()

    def button(self,text,callback,layout):
        button=QtWidgets.QPushButton(text)
        button.clicked.connect(lambda checked=False:self.call(callback))
        layout.addWidget(button)
        return button

    def menu_button(self,text,layout):
        button=QtWidgets.QToolButton()
        button.setText(text)
        button.setMinimumWidth(button.fontMetrics().horizontalAdvance(text)+25)
        button.setPopupMode(QtWidgets.QToolButton.InstantPopup)
        button.setToolButtonStyle(QtCore.Qt.ToolButtonTextOnly)
        menu=QtWidgets.QMenu(button)
        button.setMenu(menu)
        layout.addWidget(button)
        return menu

    def menu_action(self,menu,text,callback):
        action=menu.addAction(text)
        action.triggered.connect(lambda checked=False:self.call(callback))
        return action

    def fold(self,button,panel,expanded):
        before=self.height()
        button.setArrowType(QtCore.Qt.DownArrow if expanded else QtCore.Qt.RightArrow)
        if expanded and panel.layout() is not None:
            panel.setMinimumHeight(panel.layout().sizeHint().height())
        panel.setVisible(expanded)
        self.controls.layout().invalidate()
        self.controls.layout().activate()
        self.layout().invalidate()
        self.layout().activate()
        needed=self.minimumSizeHint().height()
        if expanded:
            button.setProperty('auto_height',max(0,needed-before))
            self.resize(self.width(),max(before,needed))
        else:
            self.resize(self.width(),max(needed,before-int(button.property('auto_height') or 0)))

    def show_filenames(self,visible):
        mode=QtWidgets.QHeaderView.Interactive if visible else QtWidgets.QHeaderView.Stretch
        self.tree.header().setSectionResizeMode(0,mode)
        if visible:
            self.tree.setColumnWidth(0,190)
        self.tree.setColumnHidden(3,not visible)

    def build_ui(self):
        root=QtWidgets.QVBoxLayout(self)
        root.setContentsMargins(10,8,10,8)
        root.setSpacing(6)
        title=QtWidgets.QLabel('ARNOLD AO')
        title.setStyleSheet('font-size:14px; font-weight:700;')
        title.setToolTip('Scene contact AO | Temporary white material | Automatic original-material restore')
        root.addWidget(title)
        self.controls=QtWidgets.QWidget()
        box=QtWidgets.QVBoxLayout(self.controls)
        box.setContentsMargins(0,0,0,0)
        box.setSpacing(6)
        pathrow=QtWidgets.QHBoxLayout()
        pathrow.setSpacing(4)
        pathrow.addWidget(QtWidgets.QLabel('Output'))
        self.output=QtWidgets.QLineEdit()
        self.output.setMinimumWidth(80)
        pathrow.addWidget(self.output,1)
        browse=self.button('...',self.browse_output,pathrow)
        browse.setFixedWidth(28); browse.setToolTip('Choose output folder')
        open_folder=self.button('Open',self.open_output,pathrow)
        open_folder.setFixedWidth(44); open_folder.setToolTip('Open output folder')
        box.addLayout(pathrow)
        self.size=QtWidgets.QComboBox()
        self.size.addItems(['1024','2046','2048','4096'])
        self.size.setEditable(True)
        self.size.setToolTip('Default image size for new objects. Apply updates the entire list.')
        self.channel=QtWidgets.QSpinBox(); self.channel.setRange(1,99)
        self.channel.setToolTip('Default UV channel for new objects. Apply updates the entire list.')
        self.samples=QtWidgets.QSpinBox(); self.samples.setRange(1,4096)
        self.aa=QtWidgets.QSpinBox(); self.aa.setRange(1,10)
        self.padding=QtWidgets.QSpinBox(); self.padding.setRange(0,128)
        self.spread=QtWidgets.QDoubleSpinBox(); self.spread.setRange(0,1); self.spread.setSingleStep(.1); self.spread.setDecimals(3)
        self.distance=QtWidgets.QDoubleSpinBox(); self.distance.setRange(0,1e9); self.distance.setDecimals(4)
        self.falloff=QtWidgets.QDoubleSpinBox(); self.falloff.setRange(0,1e6); self.falloff.setDecimals(3)
        for key in ('samples','spread','distance','falloff'):
            getattr(self,key).valueChanged.connect(lambda value, key=key:self.common_edited(key))
        quick=QtWidgets.QHBoxLayout()
        quick.setSpacing(5)
        for label,widget in [('Size',self.size),('UV',self.channel),('Samples',self.samples)]:
            quick.addWidget(QtWidgets.QLabel(label))
            quick.addWidget(widget,1)
        apply_button=self.button('Apply',self.apply_settings,quick)
        apply_button.setFixedWidth(48)
        apply_button.setToolTip('Apply size, UV channel and AO settings to the entire bake list')
        box.addLayout(quick)

        self.advanced_toggle=QtWidgets.QToolButton()
        self.advanced_toggle.setText('Bake settings')
        self.advanced_toggle.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
        self.advanced_toggle.setArrowType(QtCore.Qt.RightArrow)
        self.advanced_toggle.setCheckable(True)
        box.addWidget(self.advanced_toggle)
        self.advanced=QtWidgets.QWidget()
        advanced_layout=QtWidgets.QVBoxLayout(self.advanced)
        advanced_layout.setContentsMargins(4,0,4,2)
        advanced_layout.setSpacing(5)
        grid=QtWidgets.QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(4)
        fields=[('Arnold AA',self.aa),('Padding px',self.padding),
                ('Spread',self.spread),('Max distance',self.distance),('Falloff',self.falloff)]
        for index,(label,widget) in enumerate(fields):
            row=index//2; col=(index%2)*2
            widget.setMinimumHeight(22)
            grid.setRowMinimumHeight(row,22)
            grid.addWidget(QtWidgets.QLabel(label),row,col)
            grid.addWidget(widget,row,col+1)
        self.distance.setToolTip('Scene system units. 0 = unlimited when supported by the Arnold AO element.')
        self.spread.setToolTip('AO hemisphere spread: 0 to 1. This is not distance.')
        self.aa.setToolTip('Arnold Camera AA sampling; higher values improve antialiasing and increase bake time.')
        advanced_layout.addLayout(grid)
        self.option_note=QtWidgets.QLabel('Gray AO controls: unavailable for this map; check native BTT options.')
        self.option_note.setWordWrap(True)
        advanced_layout.addWidget(self.option_note)
        flags=QtWidgets.QGridLayout()
        flags.setContentsMargins(0,0,0,0)
        self.auto_uv=QtWidgets.QCheckBox('Create missing UV')
        self.auto_uv.setToolTip('Create the chosen UV channel if missing, using an Unwrap modifier; existing UVs are kept.')
        self.overwrite=QtWidgets.QCheckBox('Overwrite PNG')
        self.framebuffer=QtWidgets.QCheckBox('Show render window')
        self.autosync=QtWidgets.QCheckBox('Live sync from BTT')
        for index,checkbox in enumerate((self.auto_uv,self.overwrite,self.framebuffer,self.autosync)):
            flags.addWidget(checkbox,index//2,index%2)
        advanced_layout.addLayout(flags)
        box.addWidget(self.advanced)
        self.advanced.setVisible(False)
        self.advanced_toggle.toggled.connect(lambda checked:self.fold(self.advanced_toggle,self.advanced,checked))

        actions=QtWidgets.QHBoxLayout()
        actions.setSpacing(4)
        self.button('Add Selected',self.add_selected,actions)
        self.button('Remove',self.remove_rows,actions).setToolTip('Remove selected rows and their AO maps from BTT')
        self.button('Select',self.select_in_scene,actions).setToolTip('Select highlighted objects in the scene')
        self.list_menu=self.menu_button('More',actions)
        self.menu_action(self.list_menu,'Bind Selected Object',self.bind_selected)
        self.list_menu.addSeparator()
        self.filename_action=self.list_menu.addAction('Show PNG filenames')
        self.filename_action.setCheckable(True)
        self.filename_action.toggled.connect(self.show_filenames)
        actions.addStretch(1)
        self.count_label=QtWidgets.QLabel('0 / 0')
        self.count_label.setToolTip('Enabled objects / total objects')
        actions.addWidget(self.count_label)
        box.addLayout(actions)
        self.tree=QtWidgets.QTreeWidget()
        self.tree.setHeaderLabels(['Object','Size','UV','PNG name (no .png)','Status'])
        self.tree.setMinimumHeight(130)
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.setSelectionMode(QtWidgets.QAbstractItemView.ExtendedSelection)
        self.tree.setColumnWidth(0,200); self.tree.setColumnWidth(1,54)
        self.tree.setColumnWidth(2,34); self.tree.setColumnWidth(3,200)
        self.tree.setColumnWidth(4,120)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0,QtWidgets.QHeaderView.Stretch)
        self.tree.setColumnHidden(3,True)
        self.tree.setToolTip('Tick objects to bake. Double-click Size or UV to edit. More > Show PNG filenames to edit names.')
        self.tree.itemChanged.connect(self.row_changed)
        box.addWidget(self.tree,1)
        row=QtWidgets.QHBoxLayout()
        row.setSpacing(4)
        self.config_menu=self.menu_button('Config',row)
        self.menu_action(self.config_menu,'Save Config JSON...',self.save_config)
        self.menu_action(self.config_menu,'Load Config JSON...',self.load_config)
        self.btt_menu=self.menu_button('Bake to Texture',row)
        self.menu_action(self.btt_menu,'Open Bake to Texture',lambda:rt.BakeToTexture.showDialog())
        self.menu_action(self.btt_menu,'Send / Sync to BTT',self.sync_btt)
        self.menu_action(self.btt_menu,'Import AO from BTT',self.import_btt)
        row.addStretch(1)
        self.button('Restore Materials',self.restore,row)
        box.addLayout(row)
        root.addWidget(self.controls,1)
        row=QtWidgets.QHBoxLayout()
        self.bake_button=self.button('BAKE AO',self.start_bake,row)
        self.bake_button.setMinimumHeight(36)
        self.bake_button.setSizePolicy(QtWidgets.QSizePolicy.Expanding,QtWidgets.QSizePolicy.Fixed)
        self.bake_button.setStyleSheet('font-weight:700; background:#255d80; color:white;')
        self.cancel_button=self.button('Stop',self.stop,row)
        self.cancel_button.setFixedSize(58,36)
        self.cancel_button.setToolTip('Stop after the current map. Use native Baking Progress > Cancel to stop the render immediately.')
        self.cancel_button.setEnabled(False)
        root.addLayout(row)
        self.progress=QtWidgets.QProgressBar()
        self.progress.setFixedHeight(16)
        self.progress.setRange(0,100); self.progress.setValue(0)
        root.addWidget(self.progress)
        self.progress_detail=QtWidgets.QLabel('Ready')
        self.progress_detail.setWordWrap(True)
        root.addWidget(self.progress_detail)
        statusrow=QtWidgets.QHBoxLayout()
        self.status_label=QtWidgets.QLabel('Ready. Original materials restore after bake.')
        self.status_label.setMinimumWidth(0)
        self.status_label.setSizePolicy(QtWidgets.QSizePolicy.Ignored,QtWidgets.QSizePolicy.Preferred)
        statusrow.addWidget(self.status_label,1)
        self.log_toggle=QtWidgets.QToolButton()
        self.log_toggle.setText('Log')
        self.log_toggle.setCheckable(True)
        self.log_toggle.setArrowType(QtCore.Qt.RightArrow)
        self.log_toggle.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
        statusrow.addWidget(self.log_toggle)
        root.addLayout(statusrow)
        self.log=QtWidgets.QPlainTextEdit()
        self.log.setReadOnly(True); self.log.setFixedHeight(90)
        self.log.setMaximumBlockCount(1000)
        root.addWidget(self.log)
        self.log.setVisible(False)
        self.log_toggle.toggled.connect(lambda checked:self.fold(self.log_toggle,self.log,checked))

    def update_progress(self,failed=False):
        model=self.model
        phase='Failed' if failed else getattr(model,'phase','Idle')
        total=getattr(model,'total_count',sum(r['enabled'] for r in model.rows))
        processed=getattr(model,'finished_count',0)
        done=getattr(model,'succeeded_count',0)
        skipped=getattr(model,'skipped_count',0)
        errors=getattr(model,'failed_count',0)
        detail='{} | {}/{} maps processed | {} done, {} skipped, {} failed'.format(
            phase,processed,total,done,skipped,errors)
        if phase in ('Preparing','Baking','Restoring') and not failed:
            self.progress.setRange(0,0)
            self.progress.setFormat(phase)
        else:
            self.progress.setRange(0,100)
            complete=phase=='Finished' and not model.busy and not failed
            self.progress.setValue(100 if complete else 0)
            self.progress.setFormat('Complete' if complete else phase)
        self.progress_detail.setText(detail)
        if model.busy:
            self.cancel_button.setEnabled(phase!='Restoring' and not model.cancel_requested)

    def update_row_statuses(self):
        # During a bake rows do not change identity. Keep their widgets and selection.
        if self.tree.topLevelItemCount()!=len(self.model.rows):
            self.refresh_table()
            return
        self.guard=True
        try:
            for index,row in enumerate(self.model.rows):
                item=self.tree.topLevelItem(index)
                status=row.get('status','')
                short='Ready' if status.startswith(('Synced:','BTT:','Ready (')) else status
                if item.text(4)!=short:
                    item.setText(4,short)
                    item.setToolTip(4,status)
        finally:
            self.guard=False

    def log_message(self,text):
        if hasattr(self,'log'):
            self.log.appendPlainText(str(text))
            self.status_label.setText(str(text))
            self.status_label.setToolTip(str(text))
            if str(text).startswith('ERROR:'):
                self.log_toggle.setChecked(True)
            self.update_progress()
            if self.model.busy:
                self.update_row_statuses()
                QtWidgets.QApplication.processEvents()

    def call(self,callback):
        try:
            callback()
        except Exception as exc:
            self.log_message('ERROR: '+str(exc))
            try:
                folder=Path(self.output.text()).expanduser()
                if str(folder) not in ('','.'):
                    folder.mkdir(parents=True,exist_ok=True)
                    (folder/'BenCGN_AO_Last_Error.log').write_text(traceback.format_exc(),encoding='utf-8')
            except Exception:
                pass
            QtWidgets.QMessageBox.warning(self,'BenCGN Arnold AO',str(exc))

    def common_edited(self,key):
        if self.reading_settings:
            return
        self.common_edits.add(key)
        getattr(self,key).lineEdit().setPlaceholderText('')
        self.refresh_common_note()

    def refresh_common_note(self):
        mixed=set(getattr(self.model,'common_mixed',set()))-self.common_edits
        labels={'samples':'Samples','spread':'Spread','distance':'Max distance','falloff':'Falloff'}
        text='Gray AO controls: unavailable for this map; check native BTT options.'
        if mixed:
            text='Mixed per-map values: '+', '.join(labels[k] for k in sorted(mixed))+'. Edit a field to apply one value to all maps.'
        if self.common_edits:
            text+=' Pending edits: '+', '.join(labels[k] for k in sorted(self.common_edits))+'.'
        self.option_note.setText(text)

    def refresh_common_controls(self):
        values=getattr(self.model,'common_values',{})
        mixed=getattr(self.model,'common_mixed',set())
        self.reading_settings=True
        try:
            for key in ('samples','spread','distance','falloff'):
                widget=getattr(self,key)
                if key in self.common_edits or widget.hasFocus() or widget.lineEdit().hasFocus():
                    continue
                if key in mixed:
                    widget.lineEdit().clear()
                    widget.lineEdit().setPlaceholderText('Mixed')
                else:
                    widget.lineEdit().setPlaceholderText('')
                    widget.setValue(values.get(key,self.model.settings[key]))
                    # setValue may be unchanged after a Mixed placeholder was shown.
                    widget.lineEdit().setText(widget.textFromValue(widget.value()))
        finally:
            self.reading_settings=False
        self.refresh_common_note()

    def common_settings_applied(self):
        if not self.model.common_dirty:
            self.common_edits.clear()
        self.refresh_common_controls()

    def read_settings(self):
        s=self.model.settings
        self.reading_settings=True
        try:
            self.common_edits.clear()
            self.output.setText(s['output_dir']); self.size.setCurrentText(str(s['size']))
            for key,widget in [('channel',self.channel),('samples',self.samples),('aa',self.aa),
                               ('padding',self.padding),('spread',self.spread),('distance',self.distance),('falloff',self.falloff)]:
                widget.setValue(s[key])
            for key,widget in [('auto_uv',self.auto_uv),('overwrite',self.overwrite),
                               ('show_framebuffer',self.framebuffer),('sync_native',self.autosync)]:
                widget.setChecked(s[key])
        finally:
            self.reading_settings=False
        self.refresh_common_controls()

    def write_settings(self):
        size=int(self.size.currentText())
        if not 32<=size<=8192:
            raise ValueError('Image size must be between 32 and 8192')
        s=self.model.settings
        # Only deliberate edits may overwrite native per-map AO options.
        if self.common_edits:
            s.update({key:getattr(self,key).value() for key in self.common_edits})
            self.model.common_dirty=True
            self.model.common_dirty_keys=set(getattr(self.model,'common_dirty_keys',set()))|self.common_edits
        s.update(output_dir=self.output.text().strip(),size=size,
                 channel=self.channel.value(),aa=self.aa.value(),
                 padding=self.padding.value(),auto_uv=self.auto_uv.isChecked(),
                 overwrite=self.overwrite.isChecked(),show_framebuffer=self.framebuffer.isChecked(),
                 sync_native=self.autosync.isChecked())
        if not s['output_dir']:
            raise ValueError('Choose an output folder')

    def indices(self):
        return sorted({int(item.data(0,QtCore.Qt.UserRole)) for item in self.tree.selectedItems()})

    def refresh_table(self):
        self.count_label.setText('{0} / {1}'.format(sum(r['enabled'] for r in self.model.rows),len(self.model.rows)))
        for key in ('samples','spread','distance','falloff','aa'):
            getattr(self,key).setEnabled(key in self.model.capabilities)
        selected=set(self.indices()) if self.tree.topLevelItemCount() else set()
        self.guard=True
        self.tree.clear()
        for index,row in enumerate(self.model.rows):
            status=row.get('status','')
            short_status='Ready' if status.startswith(('Synced:','BTT:','Ready (')) else status
            item=QtWidgets.QTreeWidgetItem([row['name'],str(row['size']),str(row['channel']),row['filename'],short_status])
            item.setData(0,QtCore.Qt.UserRole,index)
            item.setToolTip(0,row['name']+'\n'+row['filename']+'.png')
            item.setToolTip(3,row['filename']+'.png')
            item.setToolTip(4,row.get('status',''))
            item.setFlags(item.flags() | QtCore.Qt.ItemIsUserCheckable | QtCore.Qt.ItemIsEditable)
            item.setCheckState(0,QtCore.Qt.Checked if row['enabled'] else QtCore.Qt.Unchecked)
            self.tree.addTopLevelItem(item)
            item.setSelected(index in selected)
        self.guard=False
        self.refresh_common_controls()

    def row_changed(self,item,column):
        if self.guard or self.model.busy:
            return
        def edit():
            row=self.model.rows[int(item.data(0,QtCore.Qt.UserRole))]
            row['enabled']=item.checkState(0)==QtCore.Qt.Checked
            if column==1:
                value=int(item.text(1))
                if not 32<=value<=8192: raise ValueError('Invalid image size')
                row['size']=value
            elif column==2:
                value=int(item.text(2))
                if not 1<=value<=99: raise ValueError('Invalid UV channel')
                row['channel']=value
            elif column==3:
                from bencgn_max_ao_data import validate
                old=row['filename']; row['filename']=item.text(3).strip()
                try: validate(self.model.config())
                except Exception:
                    row['filename']=old
                    raise
            self.write_settings()
            self.model.sync_to_btt()
            self.common_settings_applied()
            self.refresh_table()
        self.call(edit)

    def browse_output(self):
        path=QtWidgets.QFileDialog.getExistingDirectory(self,'AO output folder',self.output.text())
        if path: self.output.setText(path)

    def add_selected(self):
        self.write_settings(); self.model.add_selected(); self.common_settings_applied(); self.refresh_table()

    def remove_rows(self):
        self.model.remove_rows(self.indices()); self.refresh_table()

    def select_in_scene(self):
        nodes=[self.model.resolve(self.model.rows[i]) for i in self.indices()]
        rt.select(rt.Array(*[n for n in nodes if valid_node(n)]))

    def bind_selected(self):
        indices=self.indices()
        if len(indices)!=1: raise ValueError('Select exactly one row to bind')
        self.model.bind_selected(indices[0]); self.refresh_table()

    def apply_settings(self):
        self.write_settings()
        for row in self.model.rows:
            row['size']=self.model.settings['size']; row['channel']=self.model.settings['channel']
        self.model.sync_to_btt(apply_common=True); self.common_settings_applied(); self.refresh_table()
        self.log_message('Settings applied to the whole bake list')

    def sync_btt(self):
        self.write_settings(); self.model.sync_to_btt(); self.common_settings_applied(); self.refresh_table()

    def import_btt(self):
        self.model.pull_btt(import_new=True); self.read_settings(); self.refresh_table()

    def save_config(self):
        self.write_settings()
        path,_=QtWidgets.QFileDialog.getSaveFileName(self,'Save AO config',str(Path(self.output.text())/'BenCGN_AO_Config.json'),'AO config (*.json)')
        if path:
            self.model.save_config(path); self.log_message('Config saved: '+path)

    def load_config(self):
        path,_=QtWidgets.QFileDialog.getOpenFileName(self,'Load AO config after Merge',self.output.text(),'AO config (*.json)')
        if path:
            self.model.load_config(path); self.read_settings(); self.refresh_table()
            self.log_message('Config loaded. Missing/ambiguous rows can be relinked with Bind Selected Object.')

    def restore(self):
        path=None
        if not self.model.memory_backup and not Path(self.model.material_backup).is_file():
            path,_=QtWidgets.QFileDialog.getOpenFileName(self,'Load material restore manifest',self.output.text(),'Material restore (*.json)')
            if not path: return
        self.log_message(self.model.restore_backup(path))

    def open_output(self):
        self.write_settings(); Path(self.output.text()).mkdir(parents=True,exist_ok=True)
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(Path(self.output.text()).resolve())))

    def poll_native(self):
        if self.scene_revision!=core.SCENE_REVISION and not self.model.busy:
            self.scene_revision=core.SCENE_REVISION
            self.model=Baker(self.log_message)
            try: self.model.load_scene_state()
            except Exception as exc: self.log_message('Scene config: '+str(exc))
            self.read_settings(); self.refresh_table()
            return
        if self.model.busy or not self.autosync.isChecked() or not self.model.rows:
            return
        if self.tree.state()==QtWidgets.QAbstractItemView.EditingState:
            return
        before=json.dumps([{k:v for k,v in r.items() if not k.startswith('_')} for r in self.model.rows],sort_keys=True)
        try:
            self.model.pull_btt()
            after=json.dumps([{k:v for k,v in r.items() if not k.startswith('_')} for r in self.model.rows],sort_keys=True)
            if before!=after: self.refresh_table()
            else: self.refresh_common_controls()
        except Exception as exc:
            self.autosync.setChecked(False)
            self.log_message('Live sync paused: '+str(exc))

    def start_bake(self):
        try:
            self.write_settings()
        except Exception:
            self.model.phase=self.model.last_outcome='Failed'
            self.update_progress(failed=True)
            raise
        self.controls.setEnabled(False); self.bake_button.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self.progress.setRange(0,0); self.progress_detail.setText('Preparing...')
        self.timer.stop()
        failed=False
        try:
            self.model.bake()
        except Exception:
            failed=True
            self.model.phase=self.model.last_outcome='Failed'
            raise
        finally:
            self.controls.setEnabled(True); self.bake_button.setEnabled(True)
            self.cancel_button.setEnabled(False)
            self.common_settings_applied()
            self.refresh_table()
            self.update_progress(failed=failed)
            self.timer.start()

    def stop(self):
        if not self.model.busy or getattr(self.model,'phase','')=='Restoring':
            return
        self.model.cancel_requested=True
        self.cancel_button.setEnabled(False)
        message=('Stopping before render starts...' if self.model.phase=='Preparing' else
                 'Stop requested. Waiting for current map; native Cancel can stop the render immediately.')
        self.log_message(message)

    def closeEvent(self,event):
        if self.model.busy:
            event.ignore()
            self.log_message('Cancel the active bake before closing; materials restore when bake returns.')
            return
        self.timer.stop()
        try: self.write_settings(); self.model.save_scene_state()
        except Exception: pass
        super().closeEvent(event)


def show():
    global WINDOW
    if WINDOW is not None:
        try:
            WINDOW.show(); WINDOW.raise_(); WINDOW.activateWindow()
            WINDOW.timer.start()
            return WINDOW
        except RuntimeError:
            pass
    WINDOW=AOWindow()
    WINDOW.show()
    return WINDOW

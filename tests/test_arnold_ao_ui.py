"""UI behavior regressions without requiring a live 3ds Max session."""
import ast
from pathlib import Path
from types import SimpleNamespace as NS
import unittest

SOURCE = Path(__file__).resolve().parents[1] / 'ArchTool/ArnoldAO/bencgn_max_ao.py'

def method(name):
    tree = ast.parse(SOURCE.read_text(encoding='utf-8'))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'AOWindow')
    node = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == name)
    scope = {}
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(SOURCE), 'exec'), scope)
    return scope[name]

class Control:
    def __init__(self, value=0):
        self.number = value
        self.text = ''
        self.placeholder = ''
        self.focused = False
        self.enabled = True
    def setRange(self, a, b): self.range = (a, b)
    def setValue(self, value): self.number = value
    def setFormat(self, text): self.format = text
    def setText(self, text): self.text = text
    def setEnabled(self, value): self.enabled = value
    def hasFocus(self): return self.focused
    def lineEdit(self): return self
    def clear(self): self.text = ''
    def setPlaceholderText(self, text): self.placeholder = text
    def textFromValue(self, value): return str(value)
    def value(self): return self.number

class ProgressTests(unittest.TestCase):
    def window(self, phase, busy=False):
        return NS(model=NS(phase=phase,busy=busy,total_count=1,finished_count=1,
                          succeeded_count=0,skipped_count=0,failed_count=1,
                          cancel_requested=False,rows=[{'enabled':True}]),
                  progress=Control(),progress_detail=Control(),cancel_button=Control())
    def test_failed_last_map_never_looks_complete(self):
        w=self.window('Failed')
        method('update_progress')(w)
        self.assertEqual(w.progress.number,0)
        self.assertEqual(w.progress.format,'Failed')
        self.assertIn('1 failed',w.progress_detail.text)
    def test_rendering_and_restore_do_not_claim_renderer_percentage(self):
        for phase in ['Preparing','Baking','Restoring']:
            w=self.window(phase,True)
            method('update_progress')(w)
            self.assertEqual(w.progress.range,(0,0))
            self.assertIn(phase,w.progress_detail.text)
            if phase=='Restoring': self.assertFalse(w.cancel_button.enabled)
    def test_completed_requires_finalized_nonbusy_state(self):
        w=self.window('Finished')
        w.model.failed_count=0; w.model.succeeded_count=1
        method('update_progress')(w)
        self.assertEqual(w.progress.number,100)
        w.model.busy=True
        method('update_progress')(w)
        self.assertEqual(w.progress.number,0)
    def test_cancelled_is_not_a_successful_percentage(self):
        w=self.window('Cancelled')
        method('update_progress')(w)
        self.assertEqual(w.progress.number,0)
        self.assertEqual(w.progress.format,'Cancelled')

class NativeSettingsTests(unittest.TestCase):
    def window(self):
        w=NS(model=NS(common_values={'samples':16,'spread':1.0,'distance':100.0,'falloff':1.0},
                      common_mixed=set(),settings={'samples':64,'spread':1.0,'distance':100.0,'falloff':1.0}),
             common_edits=set(),reading_settings=False,refresh_common_note=lambda:None)
        for key,val in w.model.settings.items(): setattr(w,key,Control(val))
        return w
    def test_native_homogeneous_value_is_displayed(self):
        w=self.window()
        method('refresh_common_controls')(w)
        self.assertEqual(w.samples.value(),16)
        self.assertFalse(w.common_edits)
    def test_pending_user_value_survives_native_poll(self):
        w=self.window(); w.common_edits={'samples'}; w.samples.setValue(128)
        method('refresh_common_controls')(w)
        self.assertEqual(w.samples.value(),128)
    def test_focus_preserves_uncommitted_keyboard_input(self):
        w=self.window(); w.samples.focused=True; w.samples.text='128'
        method('refresh_common_controls')(w)
        self.assertEqual(w.samples.text,'128')
    def test_mixed_is_explicit_without_inventing_common_value(self):
        w=self.window(); w.model.common_mixed={'samples'}
        method('refresh_common_controls')(w)
        self.assertEqual(w.samples.placeholder,'Mixed')
        self.assertEqual(w.samples.text,'')
        self.assertFalse(w.common_edits)
    def test_programmatic_refresh_does_not_mark_user_edit(self):
        w=self.window(); w.reading_settings=True
        method('common_edited')(w,'samples')
        self.assertFalse(w.common_edits)

class RowStatusTests(unittest.TestCase):
    def test_status_update_preserves_table_widgets(self):
        class Item:
            def __init__(self): self.status='Ready'
            def text(self,col): return self.status
            def setText(self,col,value): self.status=value
            def setToolTip(self,col,value): self.tooltip=value
        item=Item()
        w=NS(model=NS(rows=[{'status':'Failed'}]),
             tree=NS(topLevelItemCount=lambda:1,topLevelItem=lambda index:item),
             refresh_table=lambda: self.fail('Must not rebuild whole table during progress'),guard=False)
        method('update_row_statuses')(w)
        self.assertEqual(item.status,'Failed')
        self.assertFalse(w.guard)

if __name__=='__main__': unittest.main()

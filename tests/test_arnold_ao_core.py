"""Core regressions without importing a running 3ds Max session."""
import importlib
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

SOURCE = Path(__file__).resolve().parents[1] / 'ArchTool' / 'ArnoldAO'
sys.path.insert(0, str(SOURCE))
with patch.dict(sys.modules, {'pymxs': NS(runtime=NS())}):
    core = importlib.import_module('bencgn_max_ao_core')


def output_key(path):
    return os.path.normcase(os.path.abspath(str(path)))


class CoreRegressionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.node = NS(name='Box', isHidden=False, renderable=True, material=None)
        self.native_map = NS(id=1, renderable=True, bakeable=True, uvChannel=2,
                             sceneObject=self.node, mapTypeName='Arnold_ambient_occlusion')
        self.native = NS(
            outputPath=str(self.folder), autoCloseProgressDialog=False,
            showFrameBuffer=False, alwaysOverwriteExistingFiles=True,
            alwaysSkipExistingFiles=False, getAllMaps=lambda: [self.native_map],
            getOutputTo=lambda node: 'FilesOnly', setOutputTo=lambda *a, **kw: True,
            bakeableMapsAreValid=lambda: True, bake=Mock(return_value=True))
        self.rt = NS(
            maxFilePath='', getDir=lambda name: str(self.folder), Name=lambda x: x,
            execute=lambda code: None, BakeToTexture=self.native,
            rendHidden=False, redrawViews=lambda: None, isValidNode=lambda n: True,
            geometry=[self.node], getHandleByAnim=id, BenCGN_AO_MapDone=lambda *args: True,
            maxOps=NS(isInNonInteractiveMode=lambda: False))
        runtime_patch = patch.object(core, 'rt', self.rt)
        runtime_patch.start()
        self.addCleanup(runtime_patch.stop)
        self.baker = core.Baker()
        self.baker.settings.update(output_dir=str(self.folder), size=32, channel=2)
        self.row = dict(uid='box-id', name='Box', enabled=True, size=32,
                        channel=2, filename='T_Box_ORM', options={},
                        status='Ready', _node=self.node, _map_id=1)
        self.baker.rows = [self.row]

    def expect_output(self):
        path = self.folder / 'T_Box_ORM.png'
        self.baker.expected_outputs = {
            output_key(path): dict(row=self.row, path=path, before=None, status='Pending')}
        return path

    def isolate_bake_scene(self):
        """Keep the actual orchestration, replace only scene/API operations."""
        b = self.baker
        b.pull_btt = lambda *a, **kw: None
        b.sync_to_btt = lambda *a, **kw: None
        b.prepare_uv = lambda row: None
        b.resolve = lambda row: self.node
        b.map_for = lambda row, **kw: self.native_map
        b.aa_property = lambda: None
        b.backup_materials = lambda folder: None
        b.white_scene = lambda: None
        b.prepare_export_uv = lambda rows: None
        b.begin_render_log = lambda *args: None
        b.read_render_errors = lambda: []
        b.restore_export_uv = lambda: None
        b.restore_memory = lambda: None
        b.save_scene_state = lambda: None

    def test_pending_material_recovery_blocks_another_bake(self):
        original = object()
        self.baker.memory_backup = [(self.node, original)]
        self.baker.pull_btt = Mock()
        with self.assertRaisesRegex(RuntimeError, '[Rr]estor'):
            self.baker.bake()
        self.baker.pull_btt.assert_not_called()
        self.assertIs(self.baker.memory_backup[0][1], original)

    def test_backup_does_not_replace_pending_original_materials(self):
        original = object()
        self.baker.memory_backup = [(self.node, original)]
        with self.assertRaisesRegex(RuntimeError, '[Rr]estor'):
            self.baker.backup_materials(self.folder)
        self.assertIs(self.baker.memory_backup[0][1], original)

    def test_empty_png_callback_is_failed(self):
        path = self.expect_output()
        path.write_bytes(b'')
        self.baker.on_map(True, str(path))
        self.assertEqual(self.row['status'], 'Failed')
        self.assertFalse(any(self.baker.last_outputs.values()))
        self.assertEqual(self.baker.succeeded_count, 0)

    def test_native_success_without_callback_is_not_finished(self):
        self.expect_output()
        with self.assertRaises(RuntimeError):
            self.baker.reconcile_outputs(True)
        self.assertNotEqual(self.row['status'], 'Done')

    def test_stop_during_preparation_never_calls_native_bake(self):
        self.isolate_bake_scene()
        self.baker.white_scene = lambda: setattr(self.baker, 'cancel_requested', True)
        self.assertFalse(self.baker.bake())
        self.native.bake.assert_not_called()
        self.assertFalse(self.baker.busy)
        self.assertEqual(self.baker.phase, 'Cancelled')

    def test_missing_output_is_rejected_by_full_bake_orchestration(self):
        self.isolate_bake_scene()
        with self.assertRaises(RuntimeError):
            self.baker.bake()
        self.native.bake.assert_called_once()
        self.assertFalse(self.baker.busy)
        self.assertEqual(self.baker.phase, 'Failed')
        self.assertFalse(any(text.startswith('Finished') for text in self.baker.log))

    def test_uv_preparation_precedes_native_sync_in_bake(self):
        self.isolate_bake_scene()
        order = []
        self.baker.prepare_uv = lambda row: order.append('prepare_uv')
        self.baker.sync_to_btt = lambda *a, **kw: order.append('sync')
        try:
            self.baker.bake()
        except RuntimeError:
            pass  # Missing fake output is expected; this test checks setup order.
        self.assertIn('prepare_uv', order)
        self.assertIn('sync', order)
        self.assertLess(order.index('prepare_uv'), order.index('sync'))

    def test_live_pull_preserves_pending_uv_and_enabled_intent(self):
        self.row.update(channel=2, enabled=True, _uv_pending=True)
        self.native_map.__dict__.update(
            uvChannel=1, renderable=False, mapTypeName='Arnold_ambient_occlusion',
            sceneObject=self.node, fileName='T_Box_ORM', imageWidth=32)
        self.baker.update_capabilities = lambda: None
        self.baker.save_scene_state = lambda: None
        with patch.object(core, 'simple_options', return_value={}):
            self.baker.pull_btt()
        self.assertEqual(self.row['channel'], 2)
        self.assertTrue(self.row['enabled'])
        self.assertTrue(self.row['_uv_pending'])

    def test_native_uv_setter_silent_rejection_is_not_accepted(self):
        class RejectUV:
            sceneObject = self.node
            renderable = True
            fileName = 'T_Box_ORM'
            mapTypeName = 'Arnold_ambient_occlusion'
            id = 1
            @property
            def uvChannel(self):
                return 1
            @uvChannel.setter
            def uvChannel(self, value):
                pass  # Models the native setter rejecting an unavailable channel.
            def setImageSize(self, width, height):
                pass
            def getOptionsCount(self):
                return 0
            def applyImageTypeSettings(self):
                return True
        self.baker.ensure_arnold = lambda: None
        self.baker.map_for = lambda *a, **kw: RejectUV()
        self.baker.save_scene_state = lambda: None
        self.baker.update_capabilities = lambda: None
        self.rt.BenCGN_AO_CheckUV = lambda *a: 'OK'
        self.rt.color = lambda *a: a
        self.rt.pngio = NS(getAlpha=lambda: False, getType=lambda: 'true24',
                           setAlpha=lambda *a: None, setType=lambda *a: None)
        with self.assertRaisesRegex((RuntimeError, ValueError), '[Uu][Vv]|channel'):
            self.baker.sync_to_btt()

    def test_check_cancel_raises_before_work_can_continue(self):
        self.baker.cancel_requested = True
        with self.assertRaises(core.BakeCancelled):
            self.baker.check_cancel()


if __name__ == '__main__':
    unittest.main()

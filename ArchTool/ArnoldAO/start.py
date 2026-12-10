from pathlib import Path
import sys
import importlib
from pymxs import runtime as rt
if int(rt.maxVersion()[0]) < 24000:
    raise RuntimeError('BenCGN Arnold AO requires 3ds Max 2022 or newer with MAXtoA.')
folder=str(Path(__file__).resolve().parent)
if folder not in sys.path:
    sys.path.insert(0,folder)
import bencgn_max_ao
if getattr(bencgn_max_ao,'VERSION','1.0.0')!='1.0.6':
    old_window=getattr(bencgn_max_ao,'WINDOW',None)
    if old_window is not None:
        try:
            if old_window.model.busy or old_window.model.memory_backup or old_window.model.temporary_uv:
                raise RuntimeError('Finish the active bake and restore materials/temporary UV before updating the tool.')
            old_window.close()
        except RuntimeError as exc:
            if 'deleted' not in str(exc).lower():
                raise
    importlib.invalidate_caches()
    for name in ('bencgn_max_ao_output','bencgn_max_ao_data','bencgn_max_ao_core','bencgn_max_ao'):
        if name in sys.modules:
            importlib.reload(sys.modules[name])
window=bencgn_max_ao.show()
window.raise_()
window.activateWindow()
if not window.isVisible():
    raise RuntimeError('The AO window was created but could not be shown.')
rt.BenCGN_AO_UI_Opened=True

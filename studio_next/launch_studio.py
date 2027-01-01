"""Launch from the isolated snapshot using the reference virtual environment."""
from pathlib import Path
import os
import sys
import runpy

root = Path(__file__).resolve().parent
src = root / "src"
os.chdir(root)
# CPU-only analysis; WebView graphics acceleration is unaffected.
os.environ["CUDA_VISIBLE_DEVICES"] = "-1"
os.environ["PYTHONPATH"] = str(src)
sys.path.insert(0, str(src))
import taikolab
if not Path(taikolab.__file__).resolve().is_relative_to(src):
    raise RuntimeError("Studio refused to load the reference app's package.")
module = "taikolab.ui.native_studio" if "--source-inspector" in sys.argv else "taikolab.ui.desktop"
sys.argv = [sys.argv[0]]
runpy.run_module(module, run_name="__main__")

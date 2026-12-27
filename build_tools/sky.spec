# PyInstaller recipe: a folder with the program, so it starts fast on slow disks.
import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, copy_metadata

root = Path(SPECPATH).parent
info = root / "skyagent" / "product.json"
a = Analysis(
    [str(root / "build_tools" / "start.py")],
    pathex=[str(root)],
    binaries=[(str(Path(sys.prefix) / "Scripts" / f"{n}.dll"), "runtime") for n in ("msvcp140", "vcruntime140", "vcruntime140_1")] + collect_dynamic_libs("pypdfium2_raw"),  # for the offline AI (brain.py)
    datas=[(str(root / "THIRD-PARTY.md"), "."), (str(root / "skyagent" / "knowhow"), "skyagent/knowhow"), (str(root / "skyagent" / "blender"), "skyagent/blender"), (str(root / "skyagent" / "update_keys.txt"), "skyagent"), *(d for n in ("pypdfium2", "openpyxl", "et_xmlfile", "python-docx", "python-pptx", "lxml", "XlsxWriter", "fonttools", "manifold3d") for d in copy_metadata(n)), *collect_data_files("docx"), *collect_data_files("rapidocr"), *copy_metadata("rapidocr"), *collect_data_files("pptx"), *collect_data_files("pypdfium2_raw"), *collect_data_files("pypdfium2"), (str(root / "skyagent" / "silero_vad.int8.onnx"), "skyagent"), *([(str(info), "skyagent")] if info.exists() else [])],
    hiddenimports=["rapidocr", "onnxruntime", "comtypes.stream", "comtypes.gen", "sherpa_onnx", "winrt.windows.foundation", "winrt.windows.foundation.collections", "winrt.windows.globalization", "winrt.windows.graphics.imaging", "winrt.windows.media", "winrt.windows.media.control", "winrt.windows.media.ocr", "winrt.windows.storage.streams"],
    excludes=["unittest", "pydoc", "test", "mypy", "PIL.AvifImagePlugin", "PIL._avif", "PIL._webp", "PIL.ImageQt", "lib2to3"],
)
# Time zones and Tcl's own tests and message files are not used.
a.binaries = [b for b in a.binaries if "videoio_ffmpeg" not in b[0]]  # OpenCV's films: not needed, and under another licence
a.datas = [d for d in a.datas if "videoio_ffmpeg" not in d[0] and not d[0].replace("\\", "/").startswith(("_tcl_data/tzdata", "_tcl_data/msgs", "_tk_data/demos", "_tk_data/msgs", "_tk_data/images"))]
# Only what the recogniser needs: not sherpa-onnx's own C and C++ interfaces.
a.binaries = [b for b in a.binaries if "sherpa-onnx-c" not in b[0]]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name=os.environ.get("SKY_EXE", "SkyAgent"), console=False, upx=False,
          icon=str(root / "build_tools" / "icon.ico"), version=str(root / "build_tools" / "version.txt"))
COLLECT(exe, a.binaries, a.datas, name="app", upx=False)

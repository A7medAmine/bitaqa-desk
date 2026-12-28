# Build with setup/build.bat
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

root = Path(SPECPATH).parent
a = Analysis(
    [str(root / "setup" / "BitaqaDesk.py")],
    pathex=[str(root)],
    datas=[(str(root / "web"), "web"), (str(root / "templates"), "templates"),
           (str(root / "idocr" / "data"), "idocr/data"), *collect_data_files("rapidocr", excludes=["models/*_cls_*"])],
    hiddenimports=["pystray._win32"],
    excludes=["tkinter", "matplotlib", "pytest", "IPython", "torch", "paddle", "openvino", "pandas", "scipy",
              "PIL._avif"],
)
# OpenCV brings a 40 MB video library; the app only reads photos. onnxruntime.dll is a second copy, for C
# programs, of what is already inside onnxruntime_pybind11_state.pyd.
UNUSED = ("videoio_ffmpeg", "onnxruntime.dll")
a.binaries = [b for b in a.binaries if not any(name in b[0].lower() for name in UNUSED)]
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="BitaqaDesk", console=False,
          icon=str(root / "web" / "icon.ico"))
COLLECT(exe, a.binaries, a.datas, name="BitaqaDesk")

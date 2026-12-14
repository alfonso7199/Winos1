# PyInstaller: genera dist\Winos\Winos.exe (carpeta, arranca más rápido y da menos falsos positivos que un único .exe)
from PyInstaller.utils.hooks import collect_submodules

hidden = (collect_submodules("webview.platforms") + collect_submodules("zeroconf")
          + ["pystray._win32", "clr_loader", "pythonnet"])

a = Analysis(
    ["Winos.pyw"],
    pathex=["."],
    datas=[("winos/ui", "winos/ui"), ("winos/assets", "winos/assets"), ("winos/locales.json", "winos")],
    hiddenimports=hidden,
    excludes=["tkinter", "unittest", "pydoc", "test"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="Winos",
    icon="winos/assets/winos.ico",
    console=False,
    version="version.txt",
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="Winos", upx=False)

# PyInstaller spec for the Windows and Linux builds. Build with: pyinstaller --noconfirm itvr-assets.spec
# PyInstaller cannot cross-compile: build the .exe on Windows and the Linux binary on Linux.
from PyInstaller.utils.hooks import collect_data_files

a = Analysis(
    ["launcher.py"],
    pathex=["."],
    datas=[("static", "static"), ("VERSION", ".")] + collect_data_files("tzdata"),
    hiddenimports=["cheroot.ssl.builtin", "manage"],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name="itvr-assets",
    console=True,   # the first-run admin password is printed here
    upx=False,
)

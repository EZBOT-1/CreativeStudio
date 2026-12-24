# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
import re
from PyInstaller.utils.hooks import collect_all
from PyInstaller.utils.win32 import versioninfo

source = Path(SPECPATH) / 'studio'
version = re.search(r'^#define StudioVersion "([0-9.]+)"',
                    (source.parent / 'CreativeStudio.iss').read_text(), re.M)[1]
file_version = tuple(int(part) for part in version.split('.'))
file_version += (0,) * (4 - len(file_version))


def windows_identity(description, executable):
    fields = {
        'FileDescription': description,
        'FileVersion': version,
        'OriginalFilename': executable,
        'ProductName': 'Creative Studio',
        'ProductVersion': version,
    }
    return versioninfo.VSVersionInfo(
        ffi=versioninfo.FixedFileInfo(filevers=file_version, prodvers=file_version),
        kids=[
            versioninfo.StringFileInfo([versioninfo.StringTable(
                '040904B0', [versioninfo.StringStruct(key, value) for key, value in fields.items()])]),
            versioninfo.VarFileInfo([versioninfo.VarStruct('Translation', [1033, 1200])]),
        ],
    )

datas = []
binaries = []
hiddenimports = ['websocket', 'PIL.Image']
tmp_ret = collect_all('pillow_heif')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('webview')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('pythonnet')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('clr_loader')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('playwright')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    [str(source / 'studio.py')],
    pathex=[str(source)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='CreativeStudio',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    version=windows_identity('Creative Studio', 'CreativeStudio.exe'),
    icon=[str(source / 'assets/app-icon.ico')],
)
mcp = EXE(pyz, a.scripts, [], exclude_binaries=True, name='CreativeStudio-MCP', console=True,
          version=windows_identity('Creative Studio MCP', 'CreativeStudio-MCP.exe'))
coll = COLLECT(
    exe,
    mcp,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='CreativeStudio',
)

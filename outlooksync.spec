# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_submodules

hiddenimports = (
    collect_submodules("keyring.backends")
    + [
        "win32com.client",
        "win32com.client.gencache",
        "pythoncom",
        "pywintypes",
        # caldav 3.x exposes these through PEP 562 lazy imports. PyInstaller
        # cannot discover them from ``caldav.DAVClient`` attribute access.
        "caldav.davclient",
        "caldav.base_client",
        "caldav.collection",
        "caldav.davobject",
        "caldav.calendarobjectresource",
        "caldav.search",
        "caldav.lib.error",
    ]
)

a = Analysis(
    ["outlooksync.py"],
    pathex=[],
    binaries=[],
    datas=[("config/config.example.yaml", "config")],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

desktop_exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="OutlookSync",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
)
mcp_exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="OutlookSyncMCP",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
)
coll = COLLECT(
    desktop_exe,
    mcp_exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="OutlookSync",
)

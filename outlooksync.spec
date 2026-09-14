# -*- mode: python ; coding: utf-8 -*-

hiddenimports = (
    [
        "win32com.client",
        "win32com.client.gencache",
        "pythoncom",
        "pywintypes",
        "win32timezone",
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
    datas=[
        ("assets/outlooksync-icon-512.png", "assets"),
        ("assets/outlooksync.ico", "assets"),
    ],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)

# The bundled document runtime adds Poppler to PATH. Its ICU DLL exports
# version-suffixed symbols and must not shadow Windows ICU used by Qt 6.11.
# Keep ICU supplied by a Qt distribution; exclude only the unrelated Poppler copy.
a.binaries = [
    entry for entry in a.binaries
    if not (entry[0].lower() == "icuuc.dll" and "poppler" in entry[1].lower())
]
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
    icon="assets/outlooksync.ico",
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
    icon="assets/outlooksync.ico",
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

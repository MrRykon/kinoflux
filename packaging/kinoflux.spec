# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec bundling Kinoflux desktop app + FFmpeg, yt-dlp, FastAPI, and web UI."""

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files

ROOT = Path(SPECPATH).resolve().parent

datas = [
    (str(ROOT / "web"), "web"),
    (str(ROOT / "packaging" / "icons"), "packaging/icons"),
]
binaries = []
hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan.on",
    "kinoflux.server",
    "kinoflux.catalog",
    "kinoflux.iptv",
    "kinoflux.providers",
    "kinoflux.downloader",
    "kinoflux.models",
    "kinoflux.desktop",
]

datas += collect_data_files("imageio_ffmpeg")

for pkg in ("yt_dlp", "httpx", "webview"):
    try:
        p_datas, p_bins, p_hidden = collect_all(pkg)
        datas += p_datas
        binaries += p_bins
        hiddenimports += p_hidden
    except Exception:
        pass

icon_file = str(
    ROOT / "packaging" / "icons" / ("kinoflux.ico" if sys.platform == "win32" else "kinoflux.png")
)

a = Analysis(
    [str(ROOT / "kinoflux" / "desktop.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "scipy", "pandas"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Kinoflux",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    icon=icon_file,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="Kinoflux",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="Kinoflux.app",
        icon=str(ROOT / "packaging" / "icons" / "kinoflux.png"),
        bundle_identifier="com.mrrykon.kinoflux",
        info_plist={
            "CFBundleDisplayName": "Kinoflux",
            "CFBundleName": "Kinoflux",
            "CFBundleShortVersionString": "0.1.0",
            "NSHighResolutionCapable": True,
        },
    )

# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec для Photo Sorter (Windows/Linux)."""
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH).resolve().parent
heif_datas, heif_binaries, heif_hidden = collect_all("pillow_heif")
try:
    ffmpeg_datas, ffmpeg_binaries, ffmpeg_hidden = collect_all("imageio_ffmpeg")
except Exception:
    ffmpeg_datas, ffmpeg_binaries, ffmpeg_hidden = [], [], []

a = Analysis(
    [str(ROOT / "photo_sorter_web.py")],
    pathex=[str(ROOT)],
    binaries=heif_binaries + ffmpeg_binaries,
    datas=heif_datas + ffmpeg_datas,
    hiddenimports=heif_hidden + ffmpeg_hidden + ["numpy", "PIL", "PIL.Image", "PIL.ImageOps"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "test", "unittest", "pydoc"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PhotoSorter",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "assets" / "icon.ico") if sys.platform == "win32" else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="PhotoSorter",
)

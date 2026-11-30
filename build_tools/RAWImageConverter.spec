# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller build. Produces dist/RAWImageConverter/RAWImageConverter.exe.

Everything the application needs is bundled: Qt, LibRaw, Pillow's codecs
(JPEG, PNG, WEBP, AVIF, TIFF) and the pure Python helpers. The installed
application never needs Python, FFmpeg or any other separate download.
"""
import os
import sys

from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(SPEC)), ".."))

hidden = [
    "rawpy",
    "rawpy._rawpy",
    "tifffile",
    "piexif",
    "exifread",
    "PIL._imaging",
    "PIL._imagingcms",
    "PIL._webp",
    "PIL._avif",
    "PIL.AvifImagePlugin",
    "PIL.WebPImagePlugin",
    "PIL.TiffImagePlugin",
    "PIL.JpegImagePlugin",
    "PIL.PngImagePlugin",
    "PIL.BmpImagePlugin",
    "PIL.GifImagePlugin",
    "PIL.IcoImagePlugin",
    "PIL.ImageCms",
]
hidden += collect_submodules("rawconverter")

# Qt modules this application never touches. Leaving them out keeps the
# installer small without changing behaviour.
excludes = [
    "tkinter", "matplotlib", "scipy", "pandas", "IPython", "pytest", "yaml",
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick", "PySide6.QtWebChannel", "PySide6.QtWebSockets",
    "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuick3D",
    "PySide6.QtQuickWidgets", "PySide6.QtQuickControls2",
    "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.Qt3DInput",
    "PySide6.Qt3DLogic", "PySide6.Qt3DAnimation", "PySide6.Qt3DExtras",
    "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtGraphs",
    "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets",
    "PySide6.QtBluetooth", "PySide6.QtNfc", "PySide6.QtPositioning",
    "PySide6.QtSerialPort", "PySide6.QtSensors", "PySide6.QtTest",
    "PySide6.QtDesigner", "PySide6.QtHelp", "PySide6.QtSql",
    "PySide6.QtRemoteObjects", "PySide6.QtScxml", "PySide6.QtSpatialAudio",
    "PySide6.QtPdf", "PySide6.QtPdfWidgets", "PySide6.QtTextToSpeech",
]

# rawpy ships the LibRaw shared library beside its extension module, and
# Pillow ships its codec libraries the same way. Collect both explicitly so
# the frozen application never depends on anything installed on the machine.
binaries = []
for package in ("rawpy", "PIL", "numpy"):
    try:
        binaries += collect_dynamic_libs(package)
    except Exception:
        pass

analysis = Analysis(
    [os.path.join(ROOT, "main.py")],
    pathex=[ROOT],
    binaries=binaries,
    datas=[(os.path.join(ROOT, "rawconverter", "resources"), "rawconverter/resources")],
    hiddenimports=hidden,
    hookspath=[],
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

pyz = PYZ(analysis.pure)

executable = EXE(
    pyz,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="RAWImageConverter",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=os.path.join(ROOT, "rawconverter", "resources", "app.ico"),
    version=os.path.join(ROOT, "build_tools", "version_info.txt") if sys.platform == "win32" else None,
)

collection = COLLECT(
    executable,
    analysis.binaries,
    analysis.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="RAWImageConverter",
)

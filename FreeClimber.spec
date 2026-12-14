# -*- mode: python ; coding: utf-8 -*-
"""Cross-platform PyInstaller spec file for FreeClimber (Windows / macOS / Linux)."""

import os
import sys

ROOT_DIR = os.path.abspath(SPECPATH)
SCRIPTS_DIR = os.path.join(ROOT_DIR, 'scripts')

block_cipher = None

a = Analysis(
    [os.path.join(SCRIPTS_DIR, 'FreeClimber_gui.py')],
    pathex=[SCRIPTS_DIR],
    binaries=[],
    datas=[],
    hiddenimports=[
        'detector',
        'FreeClimber_main',
        'i18n',
        'ui_widgets',
        'matplotlib.backends.backend_wxagg',
        'matplotlib.backends.backend_agg',
        'trackpy',
        'trackpy.refine.center_of_mass',
        'trackpy.masks',
        'trackpy.find',
        'trackpy.preprocessing',
        'trackpy.uncertainty',
        'scipy.ndimage',
        'scipy.signal',
        'scipy.stats',
        'cv2',
        'wx',
        'openpyxl',
    ],
    hookspath=[],
    hooksconfig={
        'matplotlib': {
            'backends': ['WXAgg', 'Agg'],
        },
    },
    runtime_hooks=[],
    excludes=[
        'tkinter',
        '_tkinter',
        'PyQt5',
        'PyQt6',
        'PySide2',
        'PySide6',
        'IPython',
        'jupyter',
        'notebook',
        'pytest',
        'imageio_ffmpeg',
        'numba',
        'llvmlite',
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='FreeClimber',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    manifest=os.path.join(ROOT_DIR, 'FreeClimber.manifest') if sys.platform == 'win32' else None,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='FreeClimber',
)

if sys.platform == 'darwin':
    app = BUNDLE(
        coll,
        name='FreeClimber.app',
        icon=None,
        bundle_identifier='com.atlancooper.freeclimber',
        info_plist={
            'CFBundleDisplayName': 'FreeClimber',
            'CFBundleShortVersionString': '0.8.0',
            'NSHighResolutionCapable': True,
        },
    )

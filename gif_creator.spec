# -*- mode: python ; coding: utf-8 -*-

import os
import sys
from PyInstaller.utils.hooks import collect_data_files

datas = [
    ('head_transparent.ico', '.'),
    ('head_transparent.png', '.'),
]

# Manually collect dist-info directories for packages that need metadata
def add_dist_info(pkg_name):
    for path in sys.path:
        if not os.path.isdir(path):
            continue
        for item in os.listdir(path):
            if item.lower().startswith(pkg_name.lower()) and item.endswith('.dist-info'):
                src_dir = os.path.join(path, item)
                if os.path.isdir(src_dir):
                    datas.append((src_dir, '.'))
                    break

add_dist_info('imageio')
add_dist_info('imageio_ffmpeg')
add_dist_info('numpy')
add_dist_info('Pillow')
add_dist_info('opencv_python')

# Collect any data files
datas += collect_data_files('imageio')
datas += collect_data_files('customtkinter')

a = Analysis(
    ['gif_creator.py'],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=[
        'customtkinter',
        'PIL',
        'PIL.Image',
        'PIL.ImageTk',
        'PIL.ImageSequence',
        'PIL.ImageDraw',
        'cv2',
        'cv2.data',
        'imageio',
        'imageio_ffmpeg',
        'tkinter',
        'tkinter.filedialog',
        'tkinter.messagebox',
    ],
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
    a.binaries,
    a.datas,
    [],
    name='gif_creator',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='head_transparent.ico',
)
# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['../desk.py'],
    pathex=[],
    binaries=[],
    datas=[('../ocr.ps1', '.'), ('../desk.ico', '.'), ('../logo.png', '.'), ('../welcome.png', '.')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['PIL', 'numpy', 'matplotlib', 'networkx', 'fontTools', 'scipy', 'IPython'],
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
    name='报销助手',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['../desk.ico'],
    hide_console='hide-early',
)

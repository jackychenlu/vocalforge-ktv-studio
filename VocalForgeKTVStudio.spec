# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['vocalforge_ktv_studio.py'],
    pathex=['.'],
    binaries=[],
    datas=[],
    hiddenimports=[
        'services.task_result',
        'services.task_runner',
        'services.ffmpeg_service',
        'services.download_service',
        'services.separation_service',
        'services.environment_service',
        'services.workflow_service',
        'services.stem_index',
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
    name='VocalForgeKTVStudio',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,  # UPX 壓縮過的 EXE 容易被防毒軟體誤判
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

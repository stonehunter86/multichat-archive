# -*- mode: python ; coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 Hanbai Han
# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files

packaging = Path(SPECPATH)
v2 = packaging.parent

a = Analysis(
    [str(v2 / 'app.py')],
    pathex=[str(v2)],
    binaries=[],
    datas=[(str(v2 / 'web'), 'web'), (str(v2 / 'vendor'), 'vendor')]
          + collect_data_files('webview', subdir='js'),
    hiddenimports=[
        'backup_codec',
        'backup_download',
        'backup_history',
        'backup_manager',
        'backup_restore',
        'catalog',
        'claude_files',
        'compat_report_audit',
        'compat_reports',
        'core',
        'cryptography.hazmat.primitives.asymmetric.ed25519',
        'deepseek_import',
        'diagnostic_details',
        'diagnostic_inventory',
        'diagnostic_reports',
        'diagnostic_scan',
        'export_history',
        'gemini_files',
        'gemini_html',
        'gemini_import',
        'gemini_store',
        'gpt_manifest',
        'grok_import',
        'import_engine',
        'import_plan',
        'import_rules',
        'obsidian_export',
        'operation_log',
        'rule_packages',
        'rule_selftest',
        'sidebar',
        'storage_usage',
        'vault_moves',
        'vault_registry',
        'webview.platforms.edgechromium',
        'webview.platforms.winforms',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'setuptools', 'pytest', 'IPython', 'jupyter', 'numpy', 'pandas',
        'matplotlib', 'scipy', 'PIL', 'cv2', 'torch', 'tensorflow',
        'PySide6', 'PyQt6', 'PyQt5', 'tkinter', 'gi', 'cefpython3',
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='MultiChatArchive',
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
    icon=[str(packaging / 'app.ico')],
    version=str(packaging / 'version_info.txt'),
    contents_directory='.',
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='MultiChatArchive',
)

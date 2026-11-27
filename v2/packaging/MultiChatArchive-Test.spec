# SPDX-FileCopyrightText: 2026 Hanbai Han
# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files

packaging = Path(SPECPATH)
v2 = packaging.parent

a = Analysis(
    [str(packaging / 'test_entry.py')],
    pathex=[str(v2)],
    binaries=[],
    datas=[(str(v2 / 'web'), 'web'), (str(v2 / 'vendor'), 'vendor')]
          + collect_data_files('webview', subdir='js'),
    hiddenimports=['compat_selfcheck', 't11_selfcheck', 'diagnostic_selfcheck', 'release153_selfcheck', 'rule_selftest', 'rule_packages', 'import_rules', 'import_engine', 'compat_reports', 'compat_report_audit', 'diagnostic_scan', 'diagnostic_reports', 'diagnostic_details', 'deepseek_import', 'cryptography.hazmat.primitives.asymmetric.ed25519', 'vault_registry', 'vault_moves', 'grok_import', 'obsidian_export', 'backup_download', 'catalog', 'sidebar', 'import_plan', 'export_history', 'operation_log', 'webview.platforms.winforms',
                   'webview.platforms.edgechromium', 'claude_files', 'release154_selfcheck', 'backup_manager', 'backup_codec', 'backup_history', 'backup_restore', 'storage_usage', 'release155_selfcheck', 'release156_selfcheck', 'release160_selfcheck',
                   'gemini_import', 'gemini_store', 'gemini_files', 'gemini_html', 'gpt_manifest', 'diagnostic_inventory'],
    hookspath=[],
    runtime_hooks=[],
    excludes=['setuptools', 'pytest', 'IPython', 'jupyter', 'numpy', 'pandas',
              'matplotlib', 'scipy', 'PIL', 'cv2', 'torch', 'tensorflow',
              'PySide6', 'PyQt6', 'PyQt5', 'tkinter', 'gi', 'cefpython3'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [], exclude_binaries=True, name='MultiChatArchive-Test',
    debug=False, bootloader_ignore_signals=False, strip=False, upx=False,
    console=False, disable_windowed_traceback=False,
    version=str(packaging / 'test_version_info.txt'),
    icon=[str(packaging / 'app.ico')], contents_directory='.',
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='MultiChatArchive-Test')

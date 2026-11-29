"""Monthly local operation summaries. Never accept bodies, URLs or free-form details."""
import re
import json
import threading
from datetime import datetime
from pathlib import Path

import core

_LOCK = threading.RLock()
_MONTH = re.compile(r'[0-9]{4}-(?:0[1-9]|1[0-2])\Z')
ACTIONS = {
    'restore_history': '还原为新仓库 / Restore as new vault',
    'import': '导入 / Import', 'export': 'MD导出 / Markdown export',
    'project_export': '跨库筛选MD导出 / Search & Export Markdown',
    'create_group': '新建或恢复分组 / Create or restore group',
    'rename_group': '分组改名 / Rename group', 'hide_group': '移除分组显示 / Hide group',
    'rename_account': '账号改名 / Rename account', 'hide_account': '移除账号显示 / Hide account',
    'reorder_accounts': '账号排序 / Reorder accounts',
    'catalog': '目录管理 / Catalog management',
}
OUTCOMES = {'success': '成功 / Success', 'failed': '失败 / Failed', 'cancelled': '取消 / Cancelled'}


def directory(root):
    root = Path(root).absolute()
    if root.resolve() != root:
        raise ValueError('Operation log directory must not be redirected')
    return root


def _file(root, month):
    if not isinstance(month, str) or not _MONTH.fullmatch(month):
        raise ValueError('Invalid operation month')
    root = directory(root)
    path = root / (month + '.md')
    if path.resolve() != path:
        raise ValueError('Operation log must not be redirected')
    return path


def months(root):
    with _LOCK:
        root = directory(root)
        if not root.exists():
            return []
        return sorted((p.stem for p in root.iterdir() if p.suffix == '.md'
                       and _MONTH.fullmatch(p.stem) and _file(root, p.stem).is_file()), reverse=True)


def read(root, month):
    with _LOCK:
        return _file(root, month).read_text(encoding='utf-8')


def record(root, action, result, options=None):
    """Whitelist typed counters and platform/opaque ID only; never serialize a reply/options."""
    if action not in ACTIONS:
        action = 'catalog'
    options = options if isinstance(options, dict) else {}
    outcome = 'failed' if result.get('error_code') else 'cancelled' if result.get('cancelled') else 'success'
    fields = []
    if action == 'restore_history':
        digest = options.get('history_hash')
        name = options.get('new_vault_name')
        if isinstance(digest, str) and re.fullmatch(r'[0-9a-f]{12}', digest):
            fields.append('history=' + digest)
        if isinstance(name, str) and 1 <= len(name) <= 120 and not any(ord(c) < 32 or c in '/\\:' for c in name):
            fields.append('new_vault=' + json.dumps(name, ensure_ascii=False))
    source = options.get('source')
    if isinstance(source, str) and source in core.SOURCE_LABEL_MD:
        fields.append('platform=' + source)
    aid = result.get('account_id') or options.get('account_id')
    if isinstance(aid, str) and re.fullmatch('[0-9a-f]{32}', aid):
        fields.append('account_id=' + aid)
    for key in ('added', 'updated', 'skipped', 'total', 'md', 'conversations', 'attachments', 'attachment_notes'):
        if type(result.get(key)) is int and result[key] >= 0:
            fields.append(f'{key}={result[key]}')
    ids = options.get('account_ids')
    if isinstance(ids, list):
        fields.append('accounts=' + str(len(ids)))
    # Only fixed known codes enter the file; exception messages and URLs are omitted.
    code = result.get('error_code')
    if code in ('internal', 'invalidBackup', 'noSourceDir', 'downloadBusy', 'emptyLibrary',
                'exportScopeEmpty', 'exportSelectionMissing', 'exportPreviewChanged', 'importPlatformMismatch'):
        fields.append('error=' + code)
    if result.get('changelog_warning'):
        fields.append('legacy_changelog=warning')
    if result.get('export_history_warning'):
        fields.append('export_history=warning')
    with _LOCK:
        now = datetime.now().astimezone()
        path = _file(root, now.strftime('%Y-%m'))
        header = f'# 操作记录 / Operation records — {now:%Y-%m}\n\n'
        previous = path.read_text(encoding='utf-8') if path.exists() else header
        if not previous.startswith(header):
            raise ValueError('Unrecognized operation log; original preserved')
        entry = (f'## {now.isoformat(timespec="seconds")} | {ACTIONS[action]} | {OUTCOMES[outcome]}\n\n'
                 + ('; '.join(fields) if fields else '—') + '\n\n')
        core.atomic_write(path, (previous + entry).encode('utf-8'))

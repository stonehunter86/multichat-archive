"""Read-only backup inspection and explicit account targets for a single import transaction."""
import hashlib
import json
import re
import zipfile
from collections import Counter
from pathlib import Path

import core
import catalog
import grok_import
import import_engine
import compat_reports as _reports


def find_folders(root):
    """Keep direct-backup priority without mistaking a total folder for its nested Grok export."""
    import gemini_import
    root=Path(root)
    if root.is_file():
        if gemini_import.selected(root) is not None:return [root]
        raise core.BackupValidationError('Unsupported selected backup file')
    def direct(folder):
        if folder.is_symlink() or folder.is_junction():
            raise core.BackupValidationError('Linked backup folders refused')
        if (any(p.is_file() and core._conversation_file(p.name) for p in folder.iterdir())
                or core._manifest_paths(folder) or (folder / grok_import.BACKEND).is_file()):
            return True
        for path in folder.glob('*.zip'):
            if path.is_symlink():
                raise core.BackupValidationError('Linked backup ZIP refused')
            try:
                with zipfile.ZipFile(path) as z:
                    if any(grok_import._member(i.filename) for i in z.infolist() if not i.is_dir()):
                        return True
            except zipfile.BadZipFile:
                if 'grok' in path.name.lower():
                    raise core.BackupValidationError('Unreadable Grok ZIP')
        return False
    if direct(root):
        return [root]
    found = []
    for child in sorted(p for p in root.iterdir() if p.is_dir()):
        if direct(child):
            found.append(child)
            continue
        grandchildren = [p for p in sorted(child.iterdir()) if p.is_dir() and direct(p)]
        if grandchildren:
            found.extend(grandchildren)
        elif core._is_backup_dir(child):
            found.append(child)
    gemini=gemini_import.candidates(root)
    return found+gemini if found or gemini else core.find_backup_folders(root)


def find_selected_folders(selected):
    """把显式选择合并为一批；只去重实际相同目录，不按父子关系猜测。"""
    selected = list(selected)
    if len(selected) > 128:
        raise core.BackupValidationError('Too many selected folders', code='RESOURCE_LIMIT', stage='identify')
    folders = []
    seen = set()
    for value in selected:
        root = Path(value)
        if root.is_symlink() or root.is_junction():
            raise core.BackupValidationError('Linked backup folders refused')
        if not root.is_dir() and not root.is_file():
            raise core.BackupValidationError('Selected backup folder is unavailable')
        found = find_folders(root)
        if not found:
            return []
        for folder in found:
            identity = folder.resolve()
            if identity not in seen:
                seen.add(identity)
                folders.append(folder)
    return folders


def inspect(folders, pending, snapshot=None):
    snapshot = snapshot if snapshot is not None else import_engine.capture()
    manifests = {}
    for batch in pending:
        folder = batch.manifest.parent.resolve()
        manifests[folder] = batch
    rows = []
    identical = {}
    related = {}
    for i, folder in enumerate(folders):
        if folder.resolve() in manifests:
            source = 'claude'
        else:
            stats = Counter()
            conversations = import_engine.load_conversations(folder, stats, snapshot=snapshot)
            supplements = import_engine.load_supplements(folder, snapshot=snapshot)
            if core.unknown_blocks(stats):
                raise core.BackupValidationError('Unknown content blocks in selected backup',code='UNKNOWN_CONTENT',stage='preflight')
            sources = {c.get('source') or 'claude' for c in conversations}
            if getattr(conversations,'source',None):sources.add(conversations.source)
            if supplements['projects'] or supplements['memories']:
                sources.add('claude')
            if len(sources) != 1:
                raise core.BackupValidationError('Backup platform is empty or ambiguous')
            source = sources.pop()
        row = dict(key=str(i), name=folder.name, source=source, folder=folder)
        # Only complete Claude batches qualify. Downloads may change their inputs
        # and target folders, so they retain their original explicit selection.
        if len(folders) > 1 and not pending and source == 'claude' and conversations:
            original = []
            # Identity-only rereads must not inflate the shared report's row counts.
            with _reports.bind(None):
                for path in core._selected_input_files(folder, Counter()):
                    original.extend(core._read_conversation_file(path, snapshot))
            raw_key = _records_digest(original)
            family_key = _records_digest([{'id': core.conversation_id(c)} for c in conversations])
            content_key = _records_digest(conversations)
            extra_key = _content_digest({k: supplements[k] for k in ('projects', 'memories')})
            key = (raw_key, content_key, extra_key)
            if key in identical:
                identical[key].setdefault('duplicate_names', []).append(folder.name)
                identical[key]['_copy_checks'].append((folder, content_key, extra_key))
                _reports.event('provider', folder, source)
                continue
            # Matching conversation identities do not prove matching content.
            # Keep different exports separate and explain why they were not grouped.
            for other in related.get(family_key, []):
                other['different_copy'] = row['different_copy'] = True
            related.setdefault(family_key, []).append(row)
            row['_copy_checks'] = [(folder, content_key, extra_key)]
            identical[key] = row
        rows.append(row)
        _reports.event('provider',folder,source)
    return rows


def _content_digest(value):
    """Private input identity stays in memory, never in shared diagnostics or UI."""
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True,
                         separators=(',', ':'), allow_nan=False).encode('utf-8')
    return hashlib.sha256(encoded).hexdigest()


def _records_digest(rows):
    # Export shard order is not an identity. Keep multiplicity and every field.
    return _content_digest(sorted(_content_digest(row) for row in rows))


def verify_copies(rows, snapshot):
    """Recheck every grouped input, including files without conventional extensions."""
    for row in rows:
        if not row.get('duplicate_names'):
            continue
        for folder, content_key, extra_key in row['_copy_checks']:
            stats = Counter()
            with _reports.bind(None):
                conversations = import_engine.load_conversations(folder, stats, snapshot=snapshot)
                supplements = import_engine.load_supplements(folder, snapshot=snapshot)
            current_extra = {k: supplements[k] for k in ('projects', 'memories')}
            if (core.unknown_blocks(stats) or _records_digest(conversations) != content_key
                    or _content_digest(current_extra) != extra_key):
                raise core.BackupValidationError('SOURCE_CHANGED', code='SOURCE_CHANGED', stage='preflight')


def display_accounts(library, source, state):
    rows = [a for a in catalog.registry(library).get('accounts', []) if a['source'] == source]
    counts = Counter(a['label'] for a in rows)
    result = []
    for i, a in enumerate(rows):
        label = a['label']
        if counts[label] > 1 or re.fullmatch(r'(?:Claude|Grok|ChatGPT|DeepSeek|Gemini)\s*\d+号', label, re.I):
            label = str(i + 1)
        else:
            label = re.sub(r'^(\d+)号$', r'\1', label)
        label = state['accounts'].get(a['id'], {}).get('label') or label
        result.append(dict(id=a['id'], label=label, original=a['label']))
    return result


def targets(library, rows, choices, state, shared_confirmed=False):
    if (not isinstance(choices, list) or len(choices) != len(rows)
            or any(not isinstance(c, dict) for c in choices)):
        raise core.BackupValidationError('Choose a target for every backup')
    by_key = {c.get('key'): c for c in choices if isinstance(c.get('key'), str)}
    if set(by_key) != {r['key'] for r in rows} or len(by_key) != len(choices):
        raise core.BackupValidationError('Invalid import target selection')
    drafts = {}
    result = {}
    for row in rows:
        choice = by_key[row['key']]
        if set(choice) not in ({'key', 'new_label'}, {'key', 'account_id'}):
            raise core.BackupValidationError('Ambiguous import target')
        source = row['source']
        if 'new_label' in choice:
            label = choice['new_label']
            if not isinstance(label, str) or not label.strip():
                raise core.BackupValidationError('A new account needs a name')
            label = label.strip()
            if any(label in (a['label'], a['original']) for a in display_accounts(library, source, state)):
                raise core.BackupValidationError('Account name already exists; choose its internal ID')
            key = source, label
            if key in drafts and not shared_confirmed:
                raise core.BackupValidationError('Confirm sharing a new account between backups')
            if key not in drafts:
                _, drafts[key] = catalog.create_account(library, source, label)
            draft = drafts[key]
            result[str(row['folder'].resolve())] = dict(account_id=draft['id'], new_account=draft)
        elif isinstance(choice.get('account_id'), str):
            aid = choice['account_id']
            catalog.account(library, aid, source)
            result[str(row['folder'].resolve())] = dict(account_id=aid, new_account=None)
        else:
            raise core.BackupValidationError('Choose an existing or new account')
    return result

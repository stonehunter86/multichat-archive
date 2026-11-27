"""History metadata and explicit save/conversion recovery, outside the v1 policy."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import uuid

import backup_codec as codec

META = '.backup-history-meta.json'
JOURNAL = '.backup-history-transactions.json'
REASONS = {'import', 'account_change', 'upgrade', 'other'}


def read(data_json, name, default):
    import backup_manager as manager
    manager._paths(data_json)
    path = Path(data_json).parent / name
    if path.is_symlink() or path.is_junction():
        raise ValueError('backupManagementUnavailable')
    if not path.exists():
        return default
    if codec.regular(path).st_size > 16 * 1024 * 1024:
        raise ValueError('backupManagementUnavailable')
    return json.loads(path.read_text(encoding='utf-8'))


def store(data_json, name, value):
    import core
    import backup_manager as manager
    manager._paths(data_json)
    path = Path(data_json).parent / name
    if path.is_symlink() or path.is_junction():
        raise ValueError('backupManagementUnavailable')
    core.atomic_write(path, json.dumps(value, sort_keys=True).encode('utf-8'))


def metadata(data_json):
    import backup_manager as manager
    value = read(data_json, META, dict(version=1, entries={}))
    manager._check(isinstance(value, dict) and set(value) == {'version', 'entries'} and type(value['version']) is int and value['version'] == 1)
    manager._check(isinstance(value['entries'], dict) and len(value['entries']) <= manager.MAX_FILES)
    for digest, row in value['entries'].items():
        manager._check(isinstance(digest, str) and manager.HASH.fullmatch(digest))
        manager._check(isinstance(row, dict) and set(row) == {'created_at', 'reason', 'conversation_count', 'archive_schema'})
        manager._check(row['reason'] in REASONS and type(row['conversation_count']) is int and row['conversation_count'] >= 0)
        manager._check(row['archive_schema'] is None or type(row['archive_schema']) is int and row['archive_schema'] in (0, 1, 2, 3))
        manager._check(isinstance(row['created_at'], str) and len(row['created_at']) <= 40)
        datetime.fromisoformat(row['created_at'].replace('Z', '+00:00'))
    return value


def journal(data_json):
    import backup_manager as manager
    value = read(data_json, JOURNAL, dict(version=1, save=None, conversion=None))
    manager._check(isinstance(value, dict) and set(value) == {'version', 'save', 'conversion'} and type(value['version']) is int and value['version'] == 1)
    return value


def record_metadata(data_json, digest, row):
    value = metadata(data_json)
    # Retention may have removed older files; do not let stale metadata reset policy.
    folder = Path(data_json).parent / 'backups'
    value['entries'] = {key: entry for key, entry in value['entries'].items()
                        if any((folder / ('data-' + key + suffix)).is_file() for suffix in ('.json', '.json.gz'))}
    value['entries'].setdefault(digest, row)
    store(data_json, META, value)


def prepare_save(data_json, old, new, reason='other'):
    import backup_manager as manager
    metadata(data_json)  # Invalid metadata cannot silently become defaults.
    value = journal(data_json)
    manager._check(value['save'] is None)
    digest = hashlib.sha256(old).hexdigest()
    folder = Path(data_json).parent / 'backups'
    plain = folder / ('data-' + digest + '.json')
    if plain.exists() or plain.is_symlink() or plain.is_junction():
        codec.consume(plain, digest)
    else:
        codec.publish(folder, digest, old)
    decoded = json.loads(old)
    conversations = decoded if isinstance(decoded, list) else decoded['conversations']
    value['save'] = dict(old=digest, new=hashlib.sha256(new).hexdigest(),
        metadata=dict(created_at=datetime.now(timezone.utc).isoformat(timespec='seconds'),
                      reason=reason if reason in REASONS else 'other', conversation_count=len(conversations),
                      archive_schema=0 if isinstance(decoded, list) else decoded.get('schema_version')))
    store(data_json, JOURNAL, value)
    return digest


def recover_save(data_json):
    import backup_manager as manager
    value = journal(data_json)
    pending = value['save']
    if pending is None:
        return False
    manager._check(isinstance(pending, dict) and set(pending) == {'old', 'new', 'metadata'})
    manager._check(all(isinstance(pending[key], str) and manager.HASH.fullmatch(pending[key]) for key in ('old', 'new')))
    data = Path(data_json)
    current = hashlib.sha256(data.read_bytes()).hexdigest() if data.exists() else None
    if current == pending['new']:
        record_metadata(data, pending['old'], pending['metadata'])
        if pending['metadata']['reason']=='upgrade':
            state=manager._load(data)
            state['upgrades']=sorted(set(state['upgrades'])|{pending['old']})
            state['protected']=sorted(set(state['protected'])|{pending['old']})
            manager._store(data,state)
        manager.after_save(data, pending['old'])
    elif current != pending['old']:
        raise ValueError('backupManagementUnavailable')
    # A failed primary commit leaves its preimage as unmanaged history, never deleted.
    value['save'] = None
    store(data, JOURNAL, value)
    return True


def conversion_preview(data_json, cancelled=lambda: False, progress=lambda value: None):
    import backup_manager as manager
    manager._preview_checkpoint(cancelled, progress, 0, 0)
    state = manager._load(data_json)
    rows, skipped = manager._inventory(data_json)
    candidates = []
    skipped_entries = []
    folder = Path(data_json).parent / 'backups'
    if folder.exists():
        for path in folder.iterdir():
            if len(skipped_entries) >= 50:
                break
            if not manager.NAME.fullmatch(path.name) or path.is_symlink() or path.is_junction() or not path.is_file():
                skipped_entries.append(dict(name=path.name, reason='unrelated'))
    total = 0
    for index, row in enumerate(rows):
        manager._preview_checkpoint(cancelled, progress, index, len(rows))
        plain = next((item for item in row['representations'] if item['name'].endswith('.json')), None)
        if plain is None:
            continue
        total += plain['bytes']
        if total > manager.MAX_BYTES:
            skipped += 1
            if len(skipped_entries) < 50:
                skipped_entries.append(dict(name=plain['name'], reason='limited'))
            continue
        try:
            manager._valid(data_json, row['id'])
            candidates.append(dict(id=row['id'], bytes=plain['bytes'], token=codec.token(Path(data_json).parent / 'backups' / plain['name'])))
        except (OSError, ValueError, TypeError, KeyError):
            skipped += 1
            if len(skipped_entries) < 50:
                skipped_entries.append(dict(name=plain['name'], reason='unreadable'))
    manager._preview_checkpoint(cancelled, progress, len(rows), len(rows))
    primary = hashlib.sha256(Path(data_json).read_bytes()).hexdigest()
    binding = hashlib.sha256(json.dumps([state, rows, candidates, primary], sort_keys=True).encode()).hexdigest()
    return dict(binding=binding, candidates=candidates, count=len(candidates), bytes=sum(row['bytes'] for row in candidates),
                estimated_bytes=round(sum(row['bytes'] for row in candidates) / 4.109724562362018), skipped=skipped,
                skipped_entries=skipped_entries, estimate_only=True)


def conversion_execute(data_json, plan, cancelled=lambda: False, progress=lambda value: None):
    import backup_manager as manager
    fresh = conversion_preview(data_json)
    if fresh['binding'] != plan['binding']:
        raise manager.BackupError('backupPreviewExpired')
    metadata(data_json)
    value = journal(data_json)
    manager._check(value['conversion'] is None and value['save'] is None)
    value['conversion'] = dict(id=uuid.uuid4().hex, confirmed=True, entries=[dict(row, gzip_token=None) for row in fresh['candidates']])
    store(data_json, JOURNAL, value)
    result = recover_conversion(data_json, cancelled, progress)
    result['skipped'] += fresh['skipped']
    result['skipped_entries'] = (fresh['skipped_entries'] + result.get('skipped_entries', []))[:50]
    return result


def recover_conversion(data_json, cancelled=lambda: False, progress=lambda value: None):
    import backup_manager as manager
    value = journal(data_json)
    transaction = value['conversion']
    if transaction is None:
        return dict(converted=0, skipped=0, saved_bytes=0, warning=False)
    manager._load(data_json)  # Never operate destructively with an unreadable policy.
    manager._check(isinstance(transaction, dict) and set(transaction) == {'id', 'confirmed', 'entries'}
                   and transaction['confirmed'] is True and isinstance(transaction['entries'], list)
                   and len(transaction['entries']) <= manager.MAX_FILES)
    folder = Path(data_json).parent / 'backups'
    done = saved = 0
    remaining = []
    cancelled_by_user = False
    total = len(transaction['entries'])
    for index, item in enumerate(transaction['entries']):
        if cancelled():
            cancelled_by_user = True
            break
        manager._check(isinstance(item, dict) and set(item) == {'id', 'bytes', 'token', 'gzip_token'})
        digest = item['id']
        manager._check(isinstance(digest, str) and manager.HASH.fullmatch(digest))
        plain = folder / ('data-' + digest + '.json')
        zipped = folder / ('data-' + digest + '.json.gz')
        try:
            if not plain.exists():
                codec.consume(zipped, digest)
                done += 1
                continue
            manager._check(codec.token(plain) == item['token'])
            raw, _, _ = codec.load(plain, digest)
            if zipped.exists():
                try:
                    codec.consume(zipped, digest)
                except (OSError, ValueError, EOFError):
                    # Remove only the compressed representation whose identity we published.
                    if item['gzip_token'] is not None and codec.token(zipped) == item['gzip_token']:
                        zipped.unlink()
                    else:
                        raise
            zipped = codec.publish(folder, digest, raw)
            item['gzip_token'] = codec.token(zipped)
            store(data_json, JOURNAL, value)
            manager._check(codec.token(plain) == item['token'])
            codec.consume(plain, digest)
            manager._paths(data_json)
            plain.unlink()  # Explicitly confirmed representation replacement, not retention.
            saved += item['bytes'] - zipped.stat().st_size
            done += 1
        except (OSError, ValueError, TypeError, KeyError, EOFError):
            remaining.append(item)
        progress(dict(processed=index + 1, total=total, converted=done, skipped=len(remaining)))
    # Cancellation revokes permission to retry the remaining files on restart.
    # Plain files and any fully verified duplicate representation remain intact.
    if cancelled_by_user:
        remaining = []
    value['conversion'] = dict(transaction, entries=remaining) if remaining else None
    store(data_json, JOURNAL, value)
    return dict(converted=done, skipped=len(remaining), saved_bytes=saved, warning=bool(remaining), cancelled=cancelled_by_user,
                skipped_entries=[dict(name='data-'+item['id']+'.json', reason='unreadable') for item in remaining[:50]])


def recover(data_json):
    # Missing journal is a read-only no-op. Opening does not create management files.
    if not (Path(data_json).parent / JOURNAL).exists():
        return
    recover_save(data_json)
    recover_conversion(data_json)

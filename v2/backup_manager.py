"""Vault-local snapshot retention. Never touches originals, attachments or the primary archive."""
import hashlib
import json
import logging
from pathlib import Path
import re
import stat

RELEASE = '1.7.4'
STATE = '.backup-management.json'
HASH = re.compile(r'[0-9a-f]{64}\Z')
NAME = re.compile(r'data-([0-9a-f]{64})\.json(?:\.gz)?\Z')
KEEPS = (0, 5, 10, 20)
MAX_FILES = 50000
MAX_FILE = 512 * 1024 * 1024
MAX_BYTES = 2 * 1024 * 1024 * 1024
_warnings = set()


class BackupError(ValueError):
    pass


def _check(ok):
    if not ok:
        raise BackupError('backupManagementUnavailable')


def _paths(data_json):
    data = Path(data_json)
    folder = data.parent / 'backups'
    state = data.parent / STATE
    for path in (data.parent, folder, state):
        _check(not path.is_symlink() and not path.is_junction())
    _check(not folder.exists() or folder.is_dir())
    return data, folder, state


def _default():
    return dict(version=1, release='', keep=5, managed=[], protected=[], upgrades=[], warning=False)


def _load(data_json):
    _, _, path = _paths(data_json)
    if not path.exists():
        return _default()
    _check(path.stat().st_size <= 16 * 1024 * 1024)
    value = json.loads(path.read_text(encoding='utf-8'))
    _check(isinstance(value, dict) and set(value) == set(_default()))
    _check(type(value['version']) is int and value['version'] == 1)
    _check(type(value['keep']) is int and value['keep'] in KEEPS)
    _check(isinstance(value['release'], str) and len(value['release']) <= 30)
    _check(type(value['warning']) is bool)
    for key in ('managed', 'protected', 'upgrades'):
        rows = value[key]
        _check(isinstance(rows, list) and len(rows) <= MAX_FILES)
        _check(all(isinstance(v, str) and HASH.fullmatch(v) for v in rows))
        _check(len(set(rows)) == len(rows))
    _check(set(value['upgrades']) <= set(value['protected']))
    return value


def _store(data_json, value):
    import core
    _, _, path = _paths(data_json)
    core.atomic_write(path, json.dumps(value, sort_keys=True).encode('utf-8'))


def _inventory(data_json):
    _, folder, _ = _paths(data_json)
    grouped = {}
    skipped = 0
    if folder.exists():
        for index, path in enumerate(folder.iterdir()):
            _check(index < MAX_FILES)
            match = NAME.fullmatch(path.name)
            info = path.lstat()
            if not match or path.is_symlink() or path.is_junction() or not stat.S_ISREG(info.st_mode):
                skipped += 1
                continue
            row = grouped.setdefault(match[1], dict(id=match[1], bytes=0, modified_ns=0, representations=[]))
            row['bytes'] += info.st_size
            row['modified_ns'] = max(row['modified_ns'], info.st_mtime_ns)
            row['representations'].append(dict(name=path.name, bytes=info.st_size, modified_ns=info.st_mtime_ns))
    rows = list(grouped.values())
    for row in rows:
        row['representations'].sort(key=lambda item: item['name'])
        row['compressed'] = any(item['name'].endswith('.gz') for item in row['representations'])
    return sorted(rows, key=lambda row: row['id']), skipped


def status(data_json, offset=0, limit=100):
    _check(type(offset) is int and offset >= 0 and type(limit) is int and 1 <= limit <= 200)
    state = _load(data_json)
    rows, skipped = _inventory(data_json)
    order = {value: index for index, value in enumerate(state['managed'])}
    import backup_history
    try:
        metadata = backup_history.metadata(data_json)['entries']
        metadata_warning = False
    except (OSError, ValueError, TypeError, KeyError):
        metadata = {}
        metadata_warning = True
    for row in rows:
        row['protected'] = row['id'] in state['protected']
        row['upgrade'] = row['id'] in state['upgrades']
        row['legacy'] = row['id'] not in order
        row.update(metadata.get(row['id'], dict(created_at=None, reason=None, conversation_count=None, archive_schema=None)))
        row['verified'] = False
    rows.sort(key=lambda row: (row['modified_ns'], row['id']), reverse=True)
    return dict(keep=state['keep'], count=len(rows), bytes=sum(r['bytes'] for r in rows),
                protected=sum(r['protected'] for r in rows), legacy=sum(r['legacy'] for r in rows),
                skipped=skipped, warning=metadata_warning or state['warning'] or str(data_json) in _warnings,
                rows=rows[offset:offset+limit], more=max(0, len(rows)-offset-limit), offset=offset)


def set_keep(data_json, keep):
    _check(type(keep) is int and keep in KEEPS)
    state = _load(data_json)
    state['keep'] = keep
    _store(data_json, state)


def _valid(data_json, digest):
    import backup_codec
    _check(isinstance(digest, str) and HASH.fullmatch(digest))
    _, folder, _ = _paths(data_json)
    paths = [folder / ('data-' + digest + suffix) for suffix in ('.json', '.json.gz')]
    found = []
    for path in paths:
        _check(not path.is_symlink() and not path.is_junction())
        if path.exists():
            backup_codec.load(path, digest)
            found.append(path)
    _check(bool(found))
    return found[0]


def protect(data_json, digest, enabled):
    _check(type(enabled) is bool)
    state = _load(data_json)
    _valid(data_json, digest)
    _check(enabled or digest not in state['upgrades'])
    pins = set(state['protected'])
    if enabled:
        pins.add(digest)
    else:
        pins.discard(digest)
    state['protected'] = sorted(pins)
    _store(data_json, state)


def _preview_checkpoint(cancelled, progress, processed, total):
    if cancelled():
        raise BackupError('historyPreviewCancelled')
    progress(dict(processed=processed, total=total))


def preview(data_json, include_legacy=False, cancelled=lambda: False, progress=lambda value: None):
    _preview_checkpoint(cancelled, progress, 0, 0)
    _check(type(include_legacy) is bool)
    state = _load(data_json)
    rows, skipped = _inventory(data_json)
    order = {value: index for index, value in enumerate(state['managed'])}
    ordinary = [r for r in rows if r['id'] not in state['protected'] and (include_legacy or r['id'] in order)]
    # Managed recency is explicit save order; old files use timestamps only in an explicit manual preview.
    ordinary.sort(key=lambda r: (r['id'] in order, order.get(r['id'], r['modified_ns']), r['id']), reverse=True)
    selected = ordinary[state['keep']:] if state['keep'] else []
    candidates = []
    total = 0
    for index, row in enumerate(selected):
        _preview_checkpoint(cancelled, progress, index, len(selected))
        total += row['bytes']
        _check(total <= MAX_BYTES)
        try:
            _valid(data_json, row['id'])
        except (OSError, ValueError, TypeError, KeyError):
            skipped += 1
            continue
        candidates.append(row)
    _preview_checkpoint(cancelled, progress, len(selected), len(selected))
    data, _, _ = _paths(data_json)
    primary = hashlib.sha256(data.read_bytes()).hexdigest() if data.exists() else ''
    binding = hashlib.sha256(json.dumps([state, sorted(rows, key=lambda r:r['id']), primary, include_legacy,
                                        [r['id'] for r in candidates], skipped], sort_keys=True).encode()).hexdigest()
    return dict(binding=binding, include_legacy=include_legacy, count=len(candidates),
                bytes=sum(r['bytes'] for r in candidates), skipped=skipped, candidates=candidates)


def execute(data_json, plan):
    current = preview(data_json, plan['include_legacy'])
    if current['binding'] != plan['binding']:
        raise BackupError('backupPreviewExpired')
    state = _load(data_json)
    deleted = []
    failed = 0
    size = 0
    for row in current['candidates']:
        try:
            _valid(data_json, row['id'])
            _paths(data_json)  # Recheck the directory boundary immediately before deletion.
            for representation in row['representations']:
                path = Path(data_json).parent / 'backups' / representation['name']
                import backup_codec
                backup_codec.consume(path, row['id'])
                path.unlink()
            deleted.append(row['id'])
            size += row['bytes']
        except (OSError, ValueError, TypeError, KeyError):
            failed += 1
    state['managed'] = [v for v in state['managed'] if v not in deleted]
    state['warning'] = bool(failed)
    warning = bool(failed)
    try:
        _store(data_json, state)
    except Exception:
        warning = True
    if warning:
        _warnings.add(str(data_json))
    else:
        _warnings.discard(str(data_json))
    return dict(deleted=len(deleted), bytes=size, failed=failed, warning=warning)


def after_save(data_json, digest):
    """Called only after primary commit. Any maintenance error remains a warning."""
    try:
        state = _load(data_json)
        if state['release'] != RELEASE:
            state['release'] = RELEASE
            state['upgrades'] = sorted(set(state['upgrades']) | {digest})
            state['protected'] = sorted(set(state['protected']) | {digest})
        state['managed'] = [v for v in state['managed'] if v != digest] + [digest]
        _check(len(state['managed']) <= MAX_FILES)
        _store(data_json, state)
        plan = preview(data_json)
        if plan['count']:
            result = execute(data_json, plan)
            if result['warning']:
                raise BackupError('backupCleanupWarning')
        else:
            if state['warning']:
                state['warning'] = False
                _store(data_json, state)
            _warnings.discard(str(data_json))
    except Exception:
        _warnings.add(str(data_json))
        try:
            logging.getLogger(__name__).warning('Archive saved; backup maintenance was not completed')
        except Exception:
            pass

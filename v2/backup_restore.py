"""Read-only history preview and explicit restoration into an independent new vault."""
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath, PurePosixPath
import tempfile

import backup_codec
import backup_manager
import core


def _iter_file_blocks(library):
    for conversation in library:
        for message in conversation.get('messages', []):
            for block in message.get('blocks', []):
                yield block
        for block in (conversation.get('gemini') or {}).get('unassigned_files') or []:
            yield block


def _collect_restore_attachments(library, source_attach_dir):
    """Gather embedded created_file/artifact/data_b64 and referenced external blobs."""
    import grok_import
    writes = core.annotate_attachments(library)
    missing = set()
    for block in _iter_file_blocks(library):
        if block.get('t') != 'file' or block.get('data_b64') is not None:
            continue
        saved = block.get('saved')
        if not isinstance(saved, str) or not saved or saved in writes or saved in missing:
            continue
        try:
            data = grok_import.file_bytes(block, source_attach_dir)
        except core.BackupValidationError:
            data = None
        if data is not None:
            writes[saved] = data
        else:
            missing.add(saved)
    return writes, len(missing)


def preview(data_json, digest):
    state = backup_manager._load(data_json)
    backup_manager._check(digest in state['managed'])
    path = backup_manager._valid(data_json, digest)
    raw, value, library = backup_codec.load(path, digest)
    backup_manager._check(isinstance(value, dict) and type(value.get('schema_version')) is int and value['schema_version'] in (2,3))
    core.assert_library_privacy(library)
    import backup_history
    meta = backup_history.metadata(data_json)['entries'].get(digest, {})
    accounts = {}
    for row in library.catalog['accounts']:
        accounts[row['source']] = accounts.get(row['source'], 0) + 1
    cleared = 0
    # Only interpreted local attachment locations are adjusted in the new work copy.
    for block in _iter_file_blocks(library):
        if 'saved' in block:
            saved = block['saved']
            if not isinstance(saved, str) or block.get('t') not in ('file', 'created_file', 'artifact'):
                raise ValueError('backupManagementUnavailable')
            win, posix = PureWindowsPath(saved), PurePosixPath(saved)
            if win.drive and (not win.is_absolute() or win.drive.startswith('\\\\')):
                raise ValueError('backupManagementUnavailable')
            if win.drive or win.is_absolute() or posix.is_absolute():
                block.pop('saved')
                cleared += 1
            elif '..' in win.parts or '..' in posix.parts or ':' in saved or '\\' in saved:
                raise ValueError('backupManagementUnavailable')
    source_attach_dir = Path(data_json).parent / 'attachments'
    writes, missing_count = _collect_restore_attachments(library, source_attach_dir)
    summary = dict(id=digest, created_at=meta.get('created_at'), conversations=len(library), accounts=accounts,
                   projects=len(library.catalog['projects']), attachments_copied=bool(writes),
                   attachments_count=len(writes), attachments_missing=missing_count, cleared_local_paths=cleared)
    binding = hashlib.sha256(json.dumps([digest, backup_codec.token(path), state, summary], sort_keys=True).encode()).hexdigest()
    return dict(summary, binding=binding), library


def details(data_json, digest):
    path = backup_manager._valid(data_json, digest)
    _, value, library = backup_codec.load(path, digest)
    state = backup_manager._load(data_json)
    restorable = digest in state['managed'] and isinstance(value, dict) and value.get('schema_version') in (2,3)
    result = dict(id=digest, verified=True, conversations=len(library), restorable=False,
                  restore_reason='legacy' if digest not in state['managed'] else 'schema')
    if restorable:
        try:
            summary, _ = preview(data_json, digest)
            result.update(summary, restorable=True, restore_reason=None)
        except (OSError, ValueError, TypeError, KeyError):
            result['restore_reason'] = 'incompatible'
    return result


def destination(parent, name, source, registered):
    import vault_registry
    name = vault_registry.folder_name(name)
    parent = Path(parent).absolute()
    for path in (parent, *parent.parents):
        if path.is_symlink() or path.is_junction():
            raise ValueError('backupRestoreTargetInvalid')
    parent = parent.resolve(strict=True)
    target = parent / name
    if not parent.is_dir() or target.exists() or target.is_symlink() or target.is_junction():
        raise ValueError('backupRestoreTargetInvalid')
    for root in [Path(source).resolve(), *(Path(row['path']).resolve() for row in registered)]:
        if target.is_relative_to(root) or root.is_relative_to(target):
            raise ValueError('backupRestoreTargetInvalid')
    return target


def restore(data_json, digest, plan, parent, name, registry):
    current, library = preview(data_json, digest)
    if current['binding'] != plan['binding']:
        raise backup_manager.BackupError('backupPreviewExpired')
    source = Path(data_json).parent.parent
    target = destination(parent, name, source, registry.snapshot()['vaults'])
    temporary = None
    try:
        temporary = Path(tempfile.mkdtemp(prefix='.mca-history-restore-', dir=target.parent))
        (temporary / 'library').mkdir()
        for label in core.SOURCE_LABEL_MD.values():
            (temporary / 'sources' / label).mkdir(parents=True, exist_ok=True)
        source_attach_dir = Path(data_json).parent / 'attachments'
        target_attach_dir = temporary / 'library/attachments'
        writes, missing_count = _collect_restore_attachments(library, source_attach_dir)
        if writes:
            core.validate_attachment_targets(writes, target_attach_dir)
            for fname, content in writes.items():
                raw_bytes = content if isinstance(content, bytes) else content.encode('utf-8')
                core.atomic_write(target_attach_dir / fname, raw_bytes)
        core.save_library(library, temporary / 'library/data.json', attachments_dir=target_attach_dir)  # First write; no empty-history preimage.
        restored = core.load_library(temporary / 'library/data.json')
        if len(restored) != current['conversations']:
            raise ValueError('backupManagementUnavailable')
        import operation_log
        operation_log.record(temporary / 'operations', 'restore_history',
                             {'conversations': len(restored), 'attachments': len(writes)},
                             {'history_hash': digest[:12], 'new_vault_name': target.name})
        marker = dict(version=1, history_hash=digest, target_name=target.name,
                      attachments_copied=bool(writes), attachments_count=len(writes),
                      attachments_missing=missing_count)
        core.atomic_write(temporary / 'library/.restored-history.json', json.dumps(marker).encode())
        destination(parent, name, source, registry.snapshot()['vaults'])
        os.rename(temporary, target)
        temporary = target
        row = registry.register_new(target, target.name)
        return dict(ok=True, vault=row, path=str(target), conversations=len(restored),
                    attachments_copied=bool(writes), attachments_count=len(writes),
                    attachments_missing=missing_count)
    except Exception:
        # If atomic registration committed before an injected late error, report its actual result.
        try:
            row = next((row for row in registry.snapshot()['vaults'] if Path(row['path']).resolve() == target), None)
            if row is not None:
                return dict(ok=True, vault=row, path=str(target), conversations=current['conversations'],
                            attachments_copied=current['attachments_copied'],
                            attachments_count=current['attachments_count'],
                            attachments_missing=current['attachments_missing'])
        except Exception:
            pass
        return dict(error_code='backupRestoreFailed', retained_path=str(temporary) if temporary is not None else None)

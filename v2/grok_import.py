# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline Grok export reader with explicit asset matching and safe references."""
import copy
import base64
import hashlib
import json
import zipfile
import compat_reports as _reports
from datetime import datetime, timedelta, timezone
from pathlib import Path

from core import BackupValidationError

BACKEND = 'prod-grok-backend.json'
MAX_BACKEND_BYTES = 64 * 1024 * 1024


class Batch(list):
    """Unassociated assets have no conversation owner; materialize separately."""
    asset_writes = None


def safe_url(value):
    from urllib.parse import urlsplit
    if not isinstance(value, str) or any(c in value for c in '\r\n\x00'):
        return ''
    try:
        u = urlsplit(value)
    except ValueError:
        return ''
    return value if u.scheme in ('http', 'https') and u.netloc else ''


def has_file_data(block, attachments_dir=None):
    if block.get('data_b64') is not None:
        return True
    saved = block.get('saved')
    if not (isinstance(saved, str) and saved and block.get('sha256')):
        return False
    if attachments_dir is None:
        return True
    if '/' in saved or '\\' in saved or ':' in saved or saved in ('.', '..'):
        return False
    expected_size = block.get('bytes')
    bases = [Path(attachments_dir)]
    if bases[0].name == 'attachments':
        bases.append(bases[0].parent / 'md' / 'attachments')
    for base in bases:
        candidate = base / saved
        if candidate.is_file() and not candidate.is_symlink() and not candidate.is_junction():
            if expected_size is None or candidate.stat().st_size == expected_size:
                return True
    return False


def file_digest(block, attachments_dir=None):
    digest = block.get('sha256')
    if isinstance(digest, str) and len(digest) == 64:
        return digest
    data = file_bytes(block, attachments_dir)
    return hashlib.sha256(data).hexdigest() if data is not None else None


def can_enrich(new, old, attachments_dir=None):
    """Upgrade already imported equal-revision records without changing their text."""
    def transcript(c):
        return [(m.get('uuid'), m.get('parent_uuid'), m.get('sender'), m.get('created_at'),
                 [b for b in m.get('blocks', []) if b.get('t') != 'file'], m.get('grok')) for m in c['messages']]
    def recovered(c, att_dir=None):
        return {b.get('asset_id') for m in c['messages'] for b in m.get('blocks', [])
                if b.get('t') == 'file' and has_file_data(b, att_dir)}
    new_rec, old_rec = recovered(new), recovered(old, attachments_dir)
    return (transcript(new) == transcript(old) and new_rec >= old_rec and
            (old.get('grok', {}).get('import_version', 0) < 3 or new_rec > old_rec))


def confirm_local_link(message, url, name, data):
    """Attach an explicitly user-confirmed original; never infer from filenames."""
    if not safe_url(url) or not isinstance(data, bytes) or not any(
            '](' + url + ')' in b.get('text', '') for b in message.get('blocks', []) if b.get('t') == 'text'):
        raise BackupValidationError('Confirmed link does not match message text')
    if Path(name).name != name or not name.lower().endswith(_asset_type(data)):
        raise BackupValidationError('Invalid confirmed asset name')
    digest = hashlib.sha256(data).hexdigest()
    block = dict(t='file', name=name, asset_id='confirmed-' + digest,
                 source_url=url, user_confirmed=True, sha256=digest, bytes=len(data),
                 data_b64=base64.b64encode(data).decode('ascii'))
    existing = [b for b in message['blocks'] if b.get('source_url') == url]
    if existing and any(file_digest(b) != digest for b in existing):
        raise BackupValidationError('Conflicting confirmed asset link')
    if not existing:
        message['blocks'].append(block)


def carry_confirmed_links(new, old, attachments_dir=None):
    """Keep local confirmations on reimport while their message/link still exists."""
    by_id = {m.get('uuid'): m for m in old.get('messages', [])}
    for message in new.get('messages', []):
        for block in by_id.get(message.get('uuid'), {}).get('blocks', []):
            if block.get('t') == 'file' and block.get('user_confirmed') and block.get('source_url'):
                url = block['source_url']
                if any('](' + url + ')' in b.get('text', '') for b in message.get('blocks', []) if b.get('t') == 'text'):
                    try:
                        data = file_bytes(block, attachments_dir)
                    except BackupValidationError:
                        data = None
                    if data is not None:
                        confirm_local_link(message, url, block['name'], data)
                    elif block.get('saved') and not any(b.get('source_url') == url for b in message['blocks']):
                        message['blocks'].append(copy.deepcopy(block))


def reference_lines(message):
    """Safe export links only; never synthesize content from search previews."""
    lines = []
    for ref in message.get('grok', {}).get('cited_web_search_results') or []:
        if not isinstance(ref, dict):
            continue
        url = safe_url(ref.get('url'))
        if url:
            title = str(ref.get('title') or url).replace('\n', ' ')
            title = title.replace('\\', '\\\\').replace('[', '\\[').replace(']', '\\]').replace('<', '&lt;').replace('>', '&gt;')
            from urllib.parse import quote
            lines.append('- [' + title + '](' + quote(url, safe=':/?&=%#@+;,') + ')')
    return lines


def file_bytes(block, attachments_dir=None):
    value = block.get('data_b64')
    if value is not None:
        try:
            return base64.b64decode(value, validate=True)
        except (ValueError, TypeError):
            raise BackupValidationError('Invalid binary attachment data') from None
    saved = block.get('saved')
    if not isinstance(saved, str) or not saved or attachments_dir is None:
        return None
    if '/' in saved or '\\' in saved or ':' in saved or saved in ('.', '..'):
        return None
    bases = [Path(attachments_dir)]
    if bases[0].name == 'attachments':
        bases.append(bases[0].parent / 'md' / 'attachments')
    for base in bases:
        if not base.is_dir():
            continue
        candidate = base / saved
        if candidate.is_symlink() or candidate.is_junction():
            raise BackupValidationError('Linked attachment refused')
        resolved_base = base.resolve()
        resolved = candidate.resolve()
        if not resolved.is_relative_to(resolved_base):
            return None
        if candidate.is_file():
            data = candidate.read_bytes()
            expected = block.get('sha256')
            if isinstance(expected, str) and len(expected) == 64:
                if hashlib.sha256(data).hexdigest() != expected:
                    raise BackupValidationError('Attachment digest mismatch')
            return data
    return None


def _asset_type(data):
    if data.startswith(b'%PDF-'): return '.pdf'
    if data.startswith(b'\x89PNG\r\n\x1a\n'): return '.png'
    if data.startswith(b'\xff\xd8\xff'): return '.jpg'
    if data.startswith(b'RIFF') and data[8:12] == b'WEBP': return '.webp'
    return '.bin'


def _assets(candidate):
    path, member = candidate
    records = {}
    if member is not None:
        prefix = member.replace('\\', '/').split('/')[:-1] + ['prod-mc-asset-server']
        with zipfile.ZipFile(path) as z:
            for info in z.infolist():
                parts = [p for p in info.filename.replace('\\', '/').split('/') if p]
                if parts[:len(prefix)] != prefix or parts[-1:] != ['content']:
                    continue
                if len(parts) != len(prefix) + 2 or any(p in ('.', '..') or ':' in p for p in parts):
                    raise BackupValidationError('Invalid Grok asset path')
                if info.file_size > MAX_BACKEND_BYTES or sum(len(v) for v in records.values()) + info.file_size > 2 * MAX_BACKEND_BYTES:
                    raise BackupValidationError('Grok assets exceed size limit',code='RESOURCE_LIMIT',stage='read')
                if parts[-2] in records:
                    raise BackupValidationError('Duplicate Grok asset identity')
                records[parts[-2]] = z.read(info)
    else:
        folder = path.parent / 'prod-mc-asset-server'
        if folder.exists():
            for p in sorted(folder.glob('*/content')):
                if p.is_symlink() or not p.resolve().is_relative_to(path.parent.resolve()):
                    raise BackupValidationError('Linked Grok asset refused')
                if p.stat().st_size > MAX_BACKEND_BYTES or sum(len(v) for v in records.values()) + p.stat().st_size > 2 * MAX_BACKEND_BYTES:
                    raise BackupValidationError('Grok assets exceed size limit',code='RESOURCE_LIMIT',stage='read')
                records[p.parent.name] = p.read_bytes()
    return records


def _attach(rows, assets, stats):
    used = set()
    for c in rows:
        c['grok']['import_version'] = 3
        for m in c['messages']:
            for aid in m['grok']['attachment_ids']:
                raw = assets.get(aid)
                ext = _asset_type(raw) if raw is not None else ''
                # Export does not supply a trustworthy original filename.
                name = 'Grok-' + hashlib.sha256(aid.encode()).hexdigest()[:16] + ext
                block = dict(t='file', name=name, asset_id=aid)
                if raw is not None:
                    block['data_b64'] = base64.b64encode(raw).decode('ascii')
                    used.add(aid)
                    stats['grok.recovered'] += 1
                else:
                    stats['grok.missing'] += 1
                m['blocks'].append(block)
    rows.asset_writes = {}
    for aid in sorted(assets.keys() - used):
        raw = assets[aid]
        name = 'unlinked/grok-' + hashlib.sha256(aid.encode()).hexdigest()[:16] + '-' + hashlib.sha256(raw).hexdigest()[:16] + _asset_type(raw)
        rows.asset_writes[name] = raw
        stats['grok.unlinked'] += 1


def _member(name):
    parts = name.replace('\\', '/').split('/')
    if parts[-1] != BACKEND:
        return False
    if any(p in ('', '.', '..') or ':' in p for p in parts):
        raise BackupValidationError('Invalid Grok backend member path')
    return True


def candidates(folder):
    """Locate one batch without extracting ZIPs or reading account metadata."""
    folder = Path(folder)
    found = []
    for p in sorted(folder.rglob(BACKEND)):
        if p.is_symlink() or not p.resolve().is_relative_to(folder.resolve()):
            raise BackupValidationError('Linked Grok backend refused')
        found.append((p, None))
    for p in sorted(folder.glob('*.zip')):
        if p.is_symlink() or not p.resolve().is_relative_to(folder.resolve()):
            raise BackupValidationError('Linked backup ZIP refused')
        try:
            with zipfile.ZipFile(p) as z:
                members = [i for i in z.infolist() if not i.is_dir() and _member(i.filename)]
                if len(members) > 1:
                    raise BackupValidationError('Multiple Grok backends in ZIP')
                if members:
                    found.append((p, members[0].filename))
        except zipfile.BadZipFile:
            if 'grok' in p.name.lower():
                raise BackupValidationError('Unreadable Grok ZIP') from None
    if len(found) > 1:
        raise BackupValidationError('Multiple Grok export batches; select one batch')
    return found


def _text(value, label, required=False):
    if not isinstance(value, str) or (required and not value):
        raise BackupValidationError('Invalid Grok ' + label)
    return value


def _time(value):
    try:
        if isinstance(value, dict):
            millis = value['$date']['$numberLong']
            if not isinstance(millis, str) or not millis.lstrip('-').isdigit():
                raise ValueError()
            dt = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=int(millis))
        else:
            dt = datetime.fromisoformat(_text(value, 'timestamp', True).replace('Z', '+00:00'))
            if dt.tzinfo is None:
                raise ValueError()
        return dt.astimezone(timezone.utc).isoformat(timespec='microseconds').replace('+00:00', 'Z')
    except (ValueError, TypeError, KeyError, OverflowError):
        raise BackupValidationError('Invalid Grok timestamp') from None


def _validate_ancestry(messages, parents, stats):
    """Accept only the reviewed connected human-root export boundary.

    External references remain in parent_uuid. They are not invented roots or
    permission to accept arbitrary missing interior nodes/disconnected fragments.
    Ordinary fully included trees retain the existing behavior.
    """
    outside = [m for m in messages if parents[m['uuid']] and parents[m['uuid']] not in parents]
    if outside:
        roots = [mid for mid, parent in parents.items() if not parent or parent not in parents]
        if (len(outside) != 1 or len(roots) != 1 or outside[0]['sender'] != 'human'
                or outside[0]['created_at'] != min(m['created_at'] for m in messages)):
            raise BackupValidationError('Broken or cyclic Grok message ancestry',code='CHAIN_INVALID',stage='chain')
    # Memoize completed paths so a long valid export does not require quadratic
    # ancestry walks. Every component is checked, including disconnected cycles.
    checked = set()
    for mid in parents:
        path = set()
        node = mid
        while node in parents and node not in checked:
            if node in path:
                raise BackupValidationError('Broken or cyclic Grok message ancestry',code='CHAIN_INVALID',stage='chain')
            path.add(node)
            node = parents[node]
        checked.update(path)
    if outside:
        stats['grok.boundary_roots'] += 1


def normalize(row, stats):
    import import_engine
    return import_engine.normalize('grok', row, stats)


def _sender(raw_sender,rule):
    roles={'human':'human','ASSISTANT':'assistant','assistant':'assistant'}
    roles.update({alias['source']:alias['target'] for alias in rule['role_aliases']})
    return roles.get(raw_sender) if isinstance(raw_sender,str) else None


def _normalize_v1(row, stats, rule):
    if not isinstance(row, dict) or not isinstance(row.get('conversation'), dict) or not isinstance(row.get('responses'), list):
        raise BackupValidationError('Malformed Grok conversation')
    c = row['conversation']
    uid = _text(c.get('id'), 'conversation ID', True)
    out = dict(source='grok', uuid=uid, name=_text(c.get('title') or '无标题', 'title'),
               summary=_text(c.get('summary') or '', 'summary'), created_at=_time(c.get('create_time')),
               updated_at=_time(c.get('modify_time')), messages=[])
    out['grok'] = {key: copy.deepcopy(c[key]) for key in
                   ('asset_ids', 'root_asset_id', 'leaf_response_id') if key in c}
    parents = {}
    for item in row['responses']:
        if not isinstance(item, dict) or not isinstance(item.get('response'), dict):
            raise BackupValidationError('Malformed Grok response')
        m = item['response']
        mid = _text(m.get('_id'), 'message ID', True)
        if mid in parents or m.get('conversation_id') != uid:
            raise BackupValidationError('Duplicate or mismatched Grok message identity')
        parent = m.get('parent_response_id')
        if parent is None:
            parent = ''
        _text(parent, 'parent ID')
        parents[mid] = parent
        raw_sender = m.get('sender')
        sender = _sender(raw_sender,rule)
        if sender is None:
            raise BackupValidationError('Unknown Grok sender')
        body = _text(m.get('message'), 'message body')
        refs = m.get('file_attachments') or []
        if not isinstance(refs, list) or any(not isinstance(v, str) or not v for v in refs):
            raise BackupValidationError('Invalid Grok attachment references')
        meta = m.get('metadata') or {}
        if not isinstance(meta, dict):
            raise BackupValidationError('Invalid Grok message metadata')
        # Explicit allowlist: no user/account/session records enter the archive.
        extra = {'attachment_ids': list(refs)}
        for key in ('cited_web_search_results', 'xpost_ids', 'query', 'query_type'):
            if key in m:
                extra[key] = copy.deepcopy(m[key])
        for key in ('requestModelDetails', 'memoryReferences'):
            if key in meta:
                extra[key] = copy.deepcopy(meta[key])
        msg = dict(uuid=mid, parent_uuid=parent, sender=sender, created_at=_time(m.get('create_time')),
                   blocks=[{'t': 'text', 'text': body}] if body else [], grok=extra)
        out['messages'].append(msg)
        stats['grok.attachment_refs'] += len(refs)
    _reports.event('stage','chain')
    _validate_ancestry(out['messages'], parents, stats)
    _reports.event('stage','normalize')
    # Preserve every response, including branches; never infer a selected leaf.
    out['messages'].sort(key=lambda m: (m['created_at'], m['uuid']))
    stats['grok.messages'] += len(out['messages'])
    return out


def load(candidate, stats, snapshot=None):
    import import_engine
    snapshot = snapshot if snapshot is not None else import_engine.capture()
    p, member = candidate
    _reports.event('stage','read' if member is None else 'decompress')
    try:
        if member is None:
            if p.stat().st_size > MAX_BACKEND_BYTES:
                raise BackupValidationError('Grok backend exceeds size limit',code='RESOURCE_LIMIT',stage='read')
            raw = p.read_bytes()
        else:
            with zipfile.ZipFile(p) as z:
                info = z.getinfo(member)
                if info.file_size > MAX_BACKEND_BYTES:
                    raise BackupValidationError('Grok backend exceeds size limit',code='RESOURCE_LIMIT',stage='decompress')
                raw = z.read(info)
        _reports.event('file_read',str(p)+'::'+str(member) if member else p)
        _reports.event('stage','read')
        data = json.loads(raw)
    except BackupValidationError:
        raise
    except zipfile.BadZipFile:
        raise BackupValidationError('Unreadable Grok backend',code='ZIP_INVALID',stage='decompress') from None
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, ValueError, UnicodeError):
        raise BackupValidationError('Unreadable Grok backend') from None
    rows = import_engine.grok_backend(data, snapshot)
    _reports.event('raw_rows',rows)
    result = Batch(import_engine.normalize('grok', c, stats, snapshot=snapshot) for c in rows)
    if len({c['uuid'] for c in result}) != len(result):
        raise BackupValidationError('Duplicate Grok conversation identity')
    try:
        _reports.event('stage','read')
        assets=_assets(candidate);_reports.event('assets',len(assets))
        _attach(result, assets, stats)
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError):
        raise BackupValidationError('Unreadable Grok asset',code='ZIP_INVALID',stage='decompress') from None
    stats['read:' + p.name] += 1
    stats['manifest:unchecked'] += 1
    stats['grok.conversations'] += len(result)
    return result

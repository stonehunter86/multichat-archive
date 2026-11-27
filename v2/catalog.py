"""Offline account, project, memory and local-membership operations (standard library only)."""
import copy
import json
import re
import uuid
import zipfile
from pathlib import Path, PurePosixPath

import core


def registry(library):
    return getattr(library, 'catalog', {})


def clone(library):
    result = core.archive_copy(library,copy.deepcopy(list(library)))
    if not result.catalog:
        result.catalog = {'accounts': [], 'projects': [], 'memories': [], 'links': {}}
    return result


def identity(kind, row):
    import base64
    values = [row.get('source') or 'claude', row.get('account_id') or '', row['uuid']]
    return kind + '/' + base64.urlsafe_b64encode(json.dumps(values, ensure_ascii=False,
        separators=(',', ':')).encode()).decode().rstrip('=')


def text(value, field, empty=True):
    if not isinstance(value, str) or (not empty and not value.strip()):
        raise core.BackupValidationError('Invalid ' + field)
    return value


def account(library, account_id, source=None):
    if not account_id:
        return None
    matches = [a for a in registry(library).get('accounts', []) if a['id'] == account_id]
    if len(matches) != 1 or (source and matches[0]['source'] != source):
        raise core.BackupValidationError('Account not found or belongs to another platform')
    return matches[0]


def validate(library):
    cat = registry(library)
    if not isinstance(cat, dict) or set(cat) != {'accounts', 'projects', 'memories', 'links'}:
        raise core.BackupValidationError('Invalid catalog structure')
    for key in ('accounts', 'projects', 'memories'):
        if not isinstance(cat[key], list) or any(not isinstance(x, dict) for x in cat[key]):
            raise core.BackupValidationError('Invalid catalog collection')
    aids = set()
    for a in cat['accounts']:
        for key in ('id', 'source', 'label'):
            text(a.get(key), 'account ' + key, False)
        if a['id'] in aids:
            raise core.BackupValidationError('Duplicate account identity')
        aids.add(a['id'])
    seen = set()
    for kind in ('projects', 'memories'):
        for row in cat[kind]:
            text(row.get('uuid'), kind + ' identity', False)
            text(row.get('source'), 'platform', False)
            text(row.get('account_id', ''), 'account identity')
            account(library, row.get('account_id'), row['source'])
            ident = identity(kind, row)
            if ident in seen:
                raise core.BackupValidationError('Duplicate catalog identity')
            seen.add(ident)
            core.parse_timestamp(row.get('updated_at'))
            if kind == 'projects':
                for key in ('name', 'description', 'prompt_template', 'created_at'):
                    text(row.get(key), 'project ' + key)
                if not isinstance(row.get('docs'), list):
                    raise core.BackupValidationError('Invalid project documents')
                docids = set()
                for doc in row['docs']:
                    for key in ('uuid', 'filename', 'content', 'created_at'):
                        text(doc.get(key), 'document ' + key, key != 'uuid')
                    if doc['uuid'] in docids:
                        raise core.BackupValidationError('Duplicate document identity')
                    docids.add(doc['uuid'])
            else:
                for key in ('path', 'content'):
                    text(row.get(key), 'memory ' + key)
                if row.get('scope') not in ('project', 'global'):
                    raise core.BackupValidationError('Unsupported memory scope')
                if row['scope'] == 'project':
                    text(row.get('project_uuid'), 'memory project', False)
    cids = set()
    for c in library:
        account(library, c.get('account_id'), c.get('source') or 'claude')
        ident = core.conversation_id(c)
        if ident in cids:
            raise core.BackupValidationError('Duplicate conversation identity')
        cids.add(ident)
    if not isinstance(cat['links'], dict):
        raise core.BackupValidationError('Invalid local memberships')
    for cid, pid in cat['links'].items():
        if cid not in cids or (pid is not None and pid not in seen):
            raise core.BackupValidationError('Dangling local membership')
        if pid is not None:
            c = next(c for c in library if core.conversation_id(c) == cid)
            p = next((p for p in cat['projects'] if identity('projects', p) == pid), None)
            if p is None or (c.get('source') or 'claude', c.get('account_id') or '') != (p['source'], p.get('account_id') or ''):
                raise core.BackupValidationError('Cross-account membership refused')
    core.assert_library_privacy(cat)


def create_account(library, source, label):
    text(source, 'platform', False)
    label = text(label, 'account label', False).strip()
    if source not in core.SOURCE_LABEL_MD or len(label) > 80:
        raise core.BackupValidationError('Unsupported platform or account label too long')
    result = clone(library)
    row = {'id': uuid.uuid4().hex, 'source': source, 'label': label}
    result.catalog['accounts'].append(row)
    validate(result)
    return result, row


def rename_account(library, aid, label):
    result = clone(library)
    label = text(label, 'account label', False).strip()
    if len(label) > 80:
        raise core.BackupValidationError('Account label too long')
    account(result, aid)['label'] = label
    validate(result)
    return result


def assign_account(library, cids, aid):
    """Explicit reclassification of legacy conversations; all checks precede commit."""
    result = clone(library)
    target = account(result, aid)
    if target is None or not isinstance(cids, list) or not cids or len(set(cids)) != len(cids):
        raise core.BackupValidationError('Select an account and conversations')
    selected = [c for c in result if core.conversation_id(c) in cids]
    if len(selected) != len(cids):
        raise core.BackupValidationError('Conversation selection changed')
    for c in selected:
        if c.get('account_id') or (c.get('source') or 'claude') != target['source']:
            raise core.BackupValidationError('Only unmarked conversations of the same platform can be assigned')
        old = core.conversation_id(c)
        result.catalog['links'].pop(old, None)
        c['account_id'] = aid
    validate(result)
    return result


def project_for(library, conv):
    cat = registry(library)
    cid = core.conversation_id(conv)
    if cid in cat.get('links', {}):
        return cat['links'][cid]
    if conv.get('project_uuid'):
        row = dict(conv, uuid=conv['project_uuid'])
        pid = identity('projects', row)
        if any(identity('projects', p) == pid for p in cat.get('projects', [])):
            return pid
    return None


def set_memberships(library, cids, pid):
    result = clone(library)
    if not isinstance(cids, list) or not cids or len(cids) != len(set(cids)):
        raise core.BackupValidationError('Select conversations')
    known = {core.conversation_id(c) for c in result}
    if not set(cids) <= known:
        raise core.BackupValidationError('Conversation selection changed')
    for cid in cids:
        result.catalog['links'][cid] = pid or None
    validate(result)
    return result


def _members(path, kind):
    """Only known files are read in memory; unrelated account metadata remains unopened."""
    import compat_reports as reports
    reports.event('mark_supplement')
    reports.event('stage','decompress' if path.suffix.lower()=='.zip' else 'supplements')
    if path.suffix.lower() != '.zip':
        data=path.read_bytes();reports.event('file_read',path)
        yield path.name, core._read_json(data, path.name)
        return
    try:
        with zipfile.ZipFile(path) as z:
            found = False
            seen = set()
            for entry in z.infolist():
                if entry.is_dir():
                    continue
                parts = entry.filename.split('/')
                if (len(parts) != 2 or parts[0] != kind or not parts[1].endswith('.json')
                        or any(p in ('', '.', '..') or '\\' in p for p in parts)):
                    raise core.BackupValidationError('Unsupported ' + kind + ' package member layout')
                if entry.filename.casefold() in seen:
                    raise core.BackupValidationError('Duplicate package member')
                seen.add(entry.filename.casefold())
                found = True
                data=z.read(entry);reports.event('file_read',str(path)+'::'+entry.filename)
                yield entry.filename, core._read_json(data, kind + ' JSON')
            if not found:
                raise core.BackupValidationError('Empty ' + kind + ' package')
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError):
        raise core.BackupValidationError('Unreadable ' + kind + ' ZIP',code='ZIP_INVALID',stage='decompress') from None


def _memory_rows(obj):
    """Normalize reviewed memory layouts without guessing account or project links."""
    if isinstance(obj, list):
        if not obj:
            return []
        if len(obj) != 1 or not isinstance(obj[0], dict) or not any(
                field in obj[0] for field in ('conversations_memory', 'project_memories')):
            raise core.BackupValidationError('Unsupported memories JSON structure')
        obj = obj[0]
    if not isinstance(obj, dict):
        raise core.BackupValidationError('Unsupported memories JSON structure')
    if not any(field in obj for field in ('memory_files', 'conversations_memory', 'project_memories')):
        raise core.BackupValidationError('Unsupported memory_files structure')
    result = []
    if 'memory_files' in obj:
        if not isinstance(obj['memory_files'], list):
            raise core.BackupValidationError('Unsupported memory_files structure')
        for m in obj['memory_files']:
            if not isinstance(m, dict):
                raise core.BackupValidationError('Invalid memory record')
            path_value = text(m.get('path'), 'memory path', False)
            parts = PurePosixPath(path_value).parts
            if '..' in parts or '\\' in path_value or '\x00' in path_value:
                raise core.BackupValidationError('Invalid memory path')
            match = re.fullmatch(r'/?projects/([^/]+)/(.+\.md)', path_value)
            classified = path_value == '/profile.md' or re.fullmatch(r'/(areas|people|topics)/[^/]+\.md', path_value)
            if match:
                scope, project = 'project', match[1]
            elif m.get('scope') == 'global' or ('scope' not in m and classified):
                scope, project = 'global', ''
            else:
                raise core.BackupValidationError('Unknown memory scope; not treated as global memory')
            result.append({'uuid': path_value, 'path': path_value, 'scope': scope, 'project_uuid': project,
                           'content': text(m.get('content'), 'memory content'),
                           'updated_at': text(m.get('updated_at', ''), 'memory update time')})
    # Legacy fields have no source path or timestamp. Give each field a stable,
    # separate identity and logical field location; never deduplicate by content.
    def legacy(field, value, project=''):
        content = text(value, 'legacy memory content')
        if not content:
            return
        uid = json.dumps(['claude-legacy', field, project], ensure_ascii=False, separators=(',', ':'))
        result.append({'uuid': uid, 'path': field + ('/' + project if project else ''),
                       'scope': 'project' if project else 'global', 'project_uuid': project,
                       'content': content, 'updated_at': ''})
    if 'conversations_memory' in obj:
        legacy('conversations_memory', obj['conversations_memory'])
    if 'project_memories' in obj:
        if not isinstance(obj['project_memories'], dict):
            raise core.BackupValidationError('Invalid legacy project memories')
        for project, content in obj['project_memories'].items():
            legacy('project_memories', content, text(project, 'legacy memory project', False))
    return result


def load_supplements(folder, manifest_path=None):
    import import_engine
    return import_engine.load_supplements(folder, manifest_path)


def _load_supplements_v1(folder, manifest_path=None):
    folder = Path(folder)
    import gemini_import
    if folder.is_file() or (not core._manifest_paths(folder) and
            not any(core._conversation_file(p.name) for p in folder.iterdir() if p.is_file()) and
            not (folder/'prod-grok-backend.json').is_file() and
            gemini_import.selected(folder) is not None):
        return dict(projects=[], memories=[], read=[])
    import deepseek_import
    if deepseek_import.selected(folder, manifest_path):
        return dict(projects=[], memories=[], read=[])
    manifests = [Path(manifest_path)] if manifest_path else core._manifest_paths(folder)
    if len(manifests) > 1:
        raise core.BackupValidationError('Multiple manifests')
    declared = core._manifest_files(manifests[0]) if manifests else None
    projects, memories, read = [], [], []
    for kind in ('projects', 'memories'):
        if declared is not None:
            paths = [folder / n for n in declared if re.fullmatch(kind + r'-\d+\.(zip|json)', n)]
        else:
            paths = sorted(p for p in folder.iterdir() if p.is_file() and
                re.fullmatch(kind + r'-\d+\.(zip|json)', p.name))
            directory = folder / (kind + '-000')
            if directory.is_dir():
                paths.extend(sorted(directory.glob('*.json')))
                if (directory / kind).is_dir():
                    paths.extend(sorted((directory / kind).glob('*.json')))
            if (folder / kind).is_dir():
                paths.extend(sorted((folder / kind).glob('*.json')))
            if (folder / (kind + '.json')).is_file():
                paths.append(folder / (kind + '.json'))
            if len({p.suffix for p in paths}) > 1:
                raise core.BackupValidationError('Ambiguous ' + kind + ' JSON/ZIP layouts')
        for path in paths:
            for member, obj in _members(path, kind):
                if kind == 'memories':
                    read.append(path.name + ':' + member)
                    memories.extend(_memory_rows(obj))
                    continue
                rows = obj if isinstance(obj, list) else [obj]
                if any(not isinstance(row, dict) for row in rows):
                    raise core.BackupValidationError('Unsupported ' + kind + ' JSON structure')
                read.append(path.name + ':' + member)
                for obj in rows:
                    p = {k: text(obj.get(k, ''), 'project ' + k, k != 'uuid') for k in
                         ('uuid', 'name', 'description', 'prompt_template', 'created_at', 'updated_at')}
                    if not isinstance(obj.get('docs'), list):
                        raise core.BackupValidationError('Unsupported project documents')
                    p['docs'] = []
                    for doc in obj['docs']:
                        if not isinstance(doc, dict):
                            raise core.BackupValidationError('Invalid project document')
                        p['docs'].append({k: text(doc.get(k, ''), 'document ' + k, k != 'uuid')
                            for k in ('uuid', 'filename', 'content', 'created_at')})
                    if len({d['uuid'] for d in p['docs']}) != len(p['docs']):
                        raise core.BackupValidationError('Duplicate incoming document identity')
                    projects.append(p)
    return {'projects': projects, 'memories': memories, 'read': read}


def merge_supplements(library, supplements, aid='', source='claude'):
    result = clone(library)
    account(result, aid, source)
    counts = {kind: {'added': 0, 'updated': 0, 'skipped': 0} for kind in ('projects', 'documents', 'memories')}
    for kind in ('projects', 'memories'):
        rows = {identity(kind, row): row for row in result.catalog[kind]}
        incoming = set()
        for row in supplements[kind]:
            row = dict(copy.deepcopy(row), source=source, account_id=aid)
            key = identity(kind, row)
            if key in incoming:
                raise core.BackupValidationError('Duplicate incoming ' + kind + ' identity')
            incoming.add(key)
            core.parse_timestamp(row.get('updated_at'))
            old = rows.get(key)
            can_update = old is None or core.parse_timestamp(row.get('updated_at')) >= core.parse_timestamp(old.get('updated_at'))
            if kind == 'projects':
                olddocs = {d['uuid']: d for d in (old or {}).get('docs', [])}
                if len({d['uuid'] for d in row['docs']}) != len(row['docs']):
                    raise core.BackupValidationError('Duplicate incoming document identity')
                for doc in row['docs']:
                    prev = olddocs.get(doc['uuid'])
                    dstatus = ('added' if prev is None else 'updated' if prev != doc else 'skipped') if can_update else 'skipped'
                    counts['documents'][dstatus] += 1
                    if dstatus != 'skipped':
                        olddocs[doc['uuid']] = doc
                row['docs'] = list(olddocs.values())
            status = 'added' if old is None else 'updated' if row != old and can_update else 'skipped'
            counts[kind][status] += 1
            if status != 'skipped':
                rows[key] = row
        result.catalog[kind] = list(rows.values())
    validate(result)
    return result, counts


def overview(library):
    cat = registry(library)
    projects = [dict(p, id=identity('projects', p)) for p in cat.get('projects', [])]
    pids = {p['id'] for p in projects}
    memories = []
    for m in cat.get('memories', []):
        pid = identity('projects', dict(m, uuid=m['project_uuid'])) if m['scope'] == 'project' else None
        memories.append(dict(m, id=identity('memories', m), project_id=pid,
                             orphan=bool(pid and pid not in pids)))
    overview = {'accounts': cat.get('accounts', []), 'projects': projects, 'memories': memories,
                'memberships': {core.conversation_id(c): project_for(library, c) for c in library}}
    return overview


def subset(library, conversations, options):
    """Catalog projection for export; never pass unrelated private records to the writer."""
    def view(cat):
        if any(c.get('source') == 'gemini' for c in library):
            import gemini_store
            return gemini_store.export_view(library,conversations,cat,options)
        return core.archive_copy(library,conversations,cat,read_only=True)
    if not registry(library):
        return view({})
    scope = options.get('scope') or 'all'
    cat = registry(library)
    if scope == 'all':
        return view(copy.deepcopy(cat))
    source = options.get('src') or ''
    aid = options.get('account_id') or ''
    if scope in ('source', 'account'):
        keep = lambda r: r['source'] == source and (scope != 'account' or r.get('account_id', '') == aid)
        projects = [p for p in cat['projects'] if keep(p)]
        memories = [m for m in cat['memories'] if keep(m)]
    else:
        pids = {project_for(library, c) for c in conversations} - {None}
        mids = set()
        if scope == 'selected':
            pids.update(options.get('project_ids') or [])
            mids.update(options.get('memory_ids') or [])
        projects = [p for p in cat['projects'] if identity('projects', p) in pids]
        memories = [m for m in cat['memories'] if identity('memories', m) in mids or
            (m['scope'] == 'project' and identity('projects', dict(m, uuid=m['project_uuid'])) in pids)]
    used_aids = {r.get('account_id') for r in list(conversations) + projects + memories}
    cids = {core.conversation_id(c) for c in conversations}
    projected = {'accounts': [a for a in cat['accounts'] if a['id'] in used_aids],
        'projects': copy.deepcopy(projects), 'memories': copy.deepcopy(memories),
        'links': {k: v for k, v in cat['links'].items() if k in cids}}
    return view(projected)

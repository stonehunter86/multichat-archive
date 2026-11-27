"""Fixed DeepSeek format-3 directory reader, reconstructed from diagnostic evidence.

No filename is inferred from private IDs; index/detail identity must agree.
"""
from pathlib import Path
import re

import compat_reports as reports

MAX_FILE = 64 * 1024 * 1024
MAX_BYTES = 256 * 1024 * 1024
MAX_FILES = 2000
PRIVATE = re.compile(r'^(auth|billing|account|accounts|profile|user|users|credentials|secrets|oauth|prod-(mc|grok)-(auth|billing))([-_][a-z0-9_-]+)?\.json$', re.I)
INDEX_FIELDS = {'id', 'title', 'pinned', 'inserted_at', 'updated_at', 'message_count'}


def fail(message, code='INPUT_INVALID'):
    import core
    raise core.BackupValidationError('DeepSeek: ' + message, code=code, stage='read')


def check_path(path):
    if path.is_symlink() or path.is_junction():
        fail('linked input refused')


def manifest_version(path):
    """Return True only for the exact, observed version-only protocol marker."""
    import core
    check_path(path)
    if path.stat().st_size > MAX_FILE:
        fail('input exceeds read limit', 'RESOURCE_LIMIT')
    value = core._read_json(path.read_bytes(), path.name)
    reports.event('file_read', path)
    return type(value) is dict and set(value) == {'export_format_version'} and type(value['export_format_version']) is int and value['export_format_version'] == 3


def selected(folder, manifest_path=None):
    import core
    manifests = core._manifest_paths(folder)
    if manifest_path is not None and Path(manifest_path).resolve() not in [p.resolve() for p in manifests]:
        fail('selected manifest is outside this batch')
    return len(manifests) == 1 and manifest_version(manifests[0])


def prepare(value):
    """Validate all relationships, then expose the existing mapping operation."""
    if not isinstance(value, dict) or not isinstance(value.get('messages'), list):
        fail('unsupported conversation structure')
    if len(value['messages']) > 10000:
        fail('too many message nodes','RESOURCE_LIMIT')
    if any(k in value for k in ('mapping', 'chat_messages', 'current_node')):
        fail('mixed conversation layouts', 'AMBIGUOUS_FORMAT')
    if (not isinstance(value.get('id'), str) or not value['id'] or
            any(not isinstance(value.get(k), str) for k in ('title','inserted_at','updated_at')) or
            type(value.get('pinned')) is not bool):
        fail('invalid conversation fields')
    nodes = {}
    for msg in value['messages']:
        if not isinstance(msg, dict) or type(msg.get('id')) is not int or msg['id'] in nodes:
            fail('invalid or duplicate message identity')
        if msg.get('parent_id') is not None and type(msg['parent_id']) is not int:
            fail('invalid parent identity')
        if (msg.get('role') not in ('USER','ASSISTANT') or
                not isinstance(msg.get('inserted_at'), str) or
                not isinstance(msg.get('fragments'), list)):
            fail('unsupported message structure or role')
        for f in msg['fragments']:
            if not isinstance(f, dict) or not isinstance(f.get('type'), str):
                fail('invalid fragment structure')
            t = f['type']
            if t in ('REQUEST','RESPONSE','THINK','CONTENT_RISK') and not isinstance(f.get('content'), str):
                fail('invalid fragment text')
            if t == 'REQUEST' and msg['role'] != 'USER' or t in ('RESPONSE','THINK','CONTENT_RISK') and msg['role'] != 'ASSISTANT':
                fail('fragment and role disagree')
            if t == 'CONTENT_RISK' and (set(f) != {'type','content','style'} or not isinstance(f['style'],str)):
                fail('unsupported content-risk structure')
            if t == 'READ_LINK' and (set(f) != {'type','results'} or not isinstance(f['results'],list)):
                fail('unsupported read-link structure')
            if t == 'FILE':
                if not isinstance(f.get('files'),list):fail('invalid file references')
                for item in f['files']:
                    if not isinstance(item,dict) or not isinstance(item.get('file_name'),str) or not item['file_name']:
                        fail('invalid file reference name')
                    # This observed layout carries unavailable attachments. A non-null
                    # export path needs a separate, verified asset resolution contract.
                    if item.get('export_path') is not None:
                        fail('unsupported file export path')
        nodes[msg['id']] = dict(message=msg, parent=msg.get('parent_id'), children=[])
    current = value.get('current_message_id')
    if not nodes:
        if current is not None:fail('current message is missing')
    elif type(current) is not int or current not in nodes:
        fail('current message is missing')
    roots = []
    for key, node in nodes.items():
        parent = node['parent']
        if parent is None:roots.append(key)
        elif parent not in nodes:fail('parent message is missing')
        else:nodes[parent]['children'].append(key)
    if nodes and len(roots) != 1:fail('ambiguous message roots')
    finished = set()
    for key in nodes:
        path = set()
        while key is not None and key not in finished:
            if key in path:fail('message cycle')
            path.add(key);key=nodes[key]['parent']
        finished.update(path)
    result = dict(value)
    result['mapping'] = {str(k):dict(n, parent=None if n['parent'] is None else str(n['parent']),
        children=[str(c) for c in n['children']]) for k,n in nodes.items()}
    result['_ds_current_node'] = None if current is None else str(current)
    return result


def load(folder, stats):
    import core
    check_path(folder)
    manifests = set(core._manifest_paths(folder))
    total = count = 0
    def read(path):
        nonlocal total, count
        check_path(path)
        size=path.stat().st_size;total+=size;count+=1
        if size>MAX_FILE or total>MAX_BYTES or count>MAX_FILES:
            fail('input exceeds read limit','RESOURCE_LIMIT')
        data=path.read_bytes()
        if len(data)!=size:fail('input changed while reading','SOURCE_CHANGED')
        reports.event('file_read',path);stats['read:'+path.relative_to(folder).as_posix()]+=1
        try:
            return core._read_json(data, 'DeepSeek input')
        except RecursionError:
            fail('JSON nesting exceeds read limit','RESOURCE_LIMIT')
    indexes=[];groups=[]
    for path in sorted(folder.iterdir()):
        check_path(path)
        if path.is_file():
            if path in manifests or PRIVATE.fullmatch(path.name):continue
            if path.suffix.lower()=='.zip':fail('mixed compressed layout','AMBIGUOUS_FORMAT')
            if path.suffix.lower()!='.json':continue
            value=read(path)
            if not isinstance(value,list):fail('unsupported index layout')
            indexes.append(value)
        elif path.is_dir():
            # Exactly one level, as observed; never recurse into a second batch.
            children=sorted(path.iterdir())
            for child in children:check_path(child)
            if any(c.is_dir() for c in children):fail('nested or mixed detail layout','AMBIGUOUS_FORMAT')
            if any(c.suffix.lower()=='.zip' for c in children):fail('mixed compressed detail layout','AMBIGUOUS_FORMAT')
            jsons=[c for c in children if c.suffix.lower()=='.json' and not PRIVATE.fullmatch(c.name)]
            if jsons:groups.append(jsons)
    if len(indexes)!=1 or len(groups)!=1:fail('expected one index and one detail directory','AMBIGUOUS_FORMAT')
    index={}
    for row in indexes[0]:
        if (not isinstance(row,dict) or set(row)!=INDEX_FIELDS or not isinstance(row['id'],str)
                or not row['id'] or row['id'] in index or type(row['message_count']) is not int
                or row['message_count']<0 or type(row['pinned']) is not bool
                or any(not isinstance(row[k],str) for k in ('title','inserted_at','updated_at'))):
            fail('invalid or duplicate index record')
        index[row['id']]=row
    details={}
    for path in groups[0]:
        value=read(path);prepared=prepare(value);key=value['id']
        if key in details:fail('duplicate conversation identity')
        if key not in index:fail('detail is absent from index','AMBIGUOUS_FORMAT')
        if any(value[k]!=index[key][k] for k in ('title','pinned','inserted_at','updated_at')):
            fail('index and detail disagree')
        if len(value['messages'])!=index[key]['message_count']:fail('index message count disagrees')
        details[key]=prepared
    if set(details)!=set(index):fail('indexed conversation file is missing')
    stats['manifest:ok']+=1
    stats['deepseek:format3']+=1
    return [details[k] for k in index]

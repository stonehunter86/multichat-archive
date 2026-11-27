"""Generated reviewed read-only functions from 1.4.1; no application startup or I/O."""
import json,re
from collections import Counter
from pathlib import PurePosixPath
from types import SimpleNamespace
BUILD_ID='20261028-import-ui-141'
class BackupValidationError(ValueError):pass
core=SimpleNamespace(BackupValidationError=BackupValidationError)
ARTIFACT_TOOL_NAMES = {'artifacts', 'artifact'}

CLAUDE_KNOWN_IGNORABLE = frozenset({'injected_prompt_block'})

def _build_main_chain(chat_messages: list) -> list:
    """按 parent_message_uuid 从根走到叶,分叉时每层取最后一个子节点。
    链走不通(缺根/断链)时回退原始顺序。"""
    if not chat_messages:
        return []
    by_uuid = {m.get('uuid'): m for m in chat_messages}
    children = {}
    roots = []
    for m in chat_messages:
        p = m.get('parent_message_uuid')
        if p in by_uuid:
            children.setdefault(p, []).append(m)
        else:
            roots.append(m)
    if not roots:
        return list(chat_messages)
    chain = []
    node = roots[-1]
    while node is not None:
        chain.append(node)
        kids = children.get(node.get('uuid'))
        node = kids[-1] if kids else None
    return chain if len(chain) >= 2 or len(chat_messages) <= 1 else list(chat_messages)

def _clean_message(msg: dict, stats: Counter) -> dict:
    """把一条 Claude 消息清洗成公共 schema 消息,content 缺失回退 text。
    tool_result 丢弃;未知类型计数(调用方决定硬停止)。"""
    out = {'sender': msg.get('sender') or 'unknown', 'created_at': msg.get('created_at') or '', 'blocks': []}
    content = msg.get('content')
    if not content:
        stats['fallback_text'] += 1
        txt = msg.get('text') or ''
        if txt:
            out['blocks'].append({'t': 'text', 'text': txt})
    else:
        for blk in content:
            btype = blk.get('type')
            stats[btype] += 1
            if btype == 'text':
                txt = blk.get('text') or ''
                if txt:
                    out['blocks'].append({'t': 'text', 'text': txt})
            elif btype == 'thinking':
                txt = blk.get('thinking') or ''
                if txt:
                    out['blocks'].append({'t': 'thinking', 'text': txt})
            elif btype == 'tool_use':
                name = blk.get('name') or 'tool'
                inp = blk.get('input') or {}
                if name == 'create_file':
                    out['blocks'].append({'t': 'created_file', 'path': inp.get('path') or '', 'description': inp.get('description') or '', 'file_text': inp.get('file_text') or ''})
                    stats['created_file'] += 1
                elif name in ARTIFACT_TOOL_NAMES:
                    out['blocks'].append({'t': 'artifact', 'name': name, 'input': inp})
                    stats['artifact'] += 1
                else:
                    out['blocks'].append({'t': 'tool', 'name': name})
            elif btype == 'tool_result':
                pass
            elif btype in CLAUDE_KNOWN_IGNORABLE:
                stats['ignore:%s' % btype] += 1
            else:
                stats['unknown:%s' % btype] += 1
    atts = []
    for key in ('attachments', 'files'):
        for f in msg.get(key) or []:
            n = f.get('file_name') if isinstance(f, dict) else str(f)
            if n:
                atts.append(n)
    if atts:
        out['atts'] = atts
    return out

def text(value, field, empty=True):
    if not isinstance(value, str) or (not empty and (not value.strip())):
        raise core.BackupValidationError('Invalid ' + field)
    return value

def _memory_rows(obj):
    """Normalize reviewed memory layouts without guessing account or project links."""
    if isinstance(obj, list):
        if not obj:
            return []
        if len(obj) != 1 or not isinstance(obj[0], dict) or (not any((field in obj[0] for field in ('conversations_memory', 'project_memories')))):
            raise core.BackupValidationError('Unsupported memories JSON structure')
        obj = obj[0]
    if not isinstance(obj, dict):
        raise core.BackupValidationError('Unsupported memories JSON structure')
    if not any((field in obj for field in ('memory_files', 'conversations_memory', 'project_memories'))):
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
            match = re.fullmatch('/?projects/([^/]+)/(.+\\.md)', path_value)
            classified = path_value == '/profile.md' or re.fullmatch('/(areas|people|topics)/[^/]+\\.md', path_value)
            if match:
                scope, project = ('project', match[1])
            elif m.get('scope') == 'global' or ('scope' not in m and classified):
                scope, project = ('global', '')
            else:
                raise core.BackupValidationError('Unknown memory scope; not treated as global memory')
            result.append({'uuid': path_value, 'path': path_value, 'scope': scope, 'project_uuid': project, 'content': text(m.get('content'), 'memory content'), 'updated_at': text(m.get('updated_at', ''), 'memory update time')})

    def legacy(field, value, project=''):
        content = text(value, 'legacy memory content')
        if not content:
            return
        uid = json.dumps(['claude-legacy', field, project], ensure_ascii=False, separators=(',', ':'))
        result.append({'uuid': uid, 'path': field + ('/' + project if project else ''), 'scope': 'project' if project else 'global', 'project_uuid': project, 'content': content, 'updated_at': ''})
    if 'conversations_memory' in obj:
        legacy('conversations_memory', obj['conversations_memory'])
    if 'project_memories' in obj:
        if not isinstance(obj['project_memories'], dict):
            raise core.BackupValidationError('Invalid legacy project memories')
        for project, content in obj['project_memories'].items():
            legacy('project_memories', content, text(project, 'legacy memory project', False))
    return result

def project_rows(obj):
    kind='projects'
    rows=obj if isinstance(obj,list) else [obj]
    if any(not isinstance(row,dict) for row in rows):
        raise core.BackupValidationError('Unsupported projects JSON structure')
    projects=[]
    for obj in rows:
        p = {k: text(obj.get(k, ''), 'project ' + k, k != 'uuid') for k in ('uuid', 'name', 'description', 'prompt_template', 'created_at', 'updated_at')}
        if not isinstance(obj.get('docs'), list):
            raise core.BackupValidationError('Unsupported project documents')
        p['docs'] = []
        for doc in obj['docs']:
            if not isinstance(doc, dict):
                raise core.BackupValidationError('Invalid project document')
            p['docs'].append({k: text(doc.get(k, ''), 'document ' + k, k != 'uuid') for k in ('uuid', 'filename', 'content', 'created_at')})
        if len({d['uuid'] for d in p['docs']}) != len(p['docs']):
            raise core.BackupValidationError('Duplicate incoming document identity')
        projects.append(p)
    return projects

"""Bounded, offline Gemini Apps activity input. No HTML execution or file extraction."""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import stat
from urllib.parse import urlsplit

MAX_JSON=64*1024*1024
MAX_FILE=64*1024*1024
MAX_ASSETS=256*1024*1024
MAX_ENTRIES=2000
MAX_ACTIVITIES=100000
MAX_DEPTH=48
PARSER_VERSION='1.0.0'
PRIVATE=re.compile(r'^(auth|billing|account|accounts|profile|user|users|credentials|secrets|oauth)([-_][a-z0-9_-]+)?(?:\.json)?$',re.I)
REQUIRED={'header','title','time','products','activityControls'}
OPTIONAL={'details','safeHtmlItem','subtitles','attachedFiles','imageFile'}

def fail(message,code='INPUT_INVALID'):
    import core
    raise core.BackupValidationError('Gemini: '+message,code=code,stage='read')

def check(ok,message='invalid activity structure'):
    if not ok:fail(message)

def canonical(value):
    return json.dumps(value,ensure_ascii=True,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')

def digest(value):return hashlib.sha256(canonical(value)).hexdigest()

def timestamp(value):
    check(type(value) is str and re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})',value) is not None,'invalid activity time')
    try:return datetime.fromisoformat(value.replace('Z','+00:00')).astimezone(timezone.utc).isoformat(timespec='microseconds').replace('+00:00','Z')
    except ValueError:fail('invalid activity time')

def reference(value):
    check(type(value) is str and 0<len(value)<=255,'invalid attachment reference')
    check(not any(ord(c)<32 for c in value) and not any(c in value for c in '/\\:')
          and value not in ('.','..') and not value.endswith((' ','.'))
          and not PureWindowsPath(value).drive,'unsafe attachment reference')
    check(re.fullmatch(r'(?i:con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\..*)?',value) is None,'unsafe attachment reference')
    return value

def ids(row):
    result=[]
    for item in row.get('details',[]):
        try:url=urlsplit(item['url'])
        except ValueError:fail('invalid conversation URL')
        check(url.scheme=='https' and url.netloc=='gemini.google.com' and not url.query and not url.fragment,'unsupported conversation URL')
        match=re.fullmatch(r'/app/([0-9a-fA-F]{16})/?',url.path)
        check(match is not None,'unsupported conversation URL')
        if match[1] not in result:result.append(match[1])
    return sorted(result)

def validate_record(row):
    check(type(row) is dict and REQUIRED<=set(row)<=REQUIRED|OPTIONAL)
    for key in ('header','title','time'):check(type(row[key]) is str)
    check(row['header']=='Gemini Apps','unsupported product')
    for key in ('products','activityControls'):
        check(type(row[key]) is list and len(row[key])<=32 and all(type(v) is str for v in row[key]))
    check(row['products']==['Gemini Apps'],'unsupported product')
    timestamp(row['time'])
    for key,required,optional in (('details',{'name','url'},set()),('safeHtmlItem',{'html'},set()),('subtitles',{'name'},{'url'})):
        if key not in row:continue
        check(type(row[key]) is list and len(row[key])<=2000)
        for value in row[key]:
            check(type(value) is dict and required<=set(value)<=required|optional and all(type(v) is str for v in value.values()))
    if 'attachedFiles' in row:
        check(type(row['attachedFiles']) is list and len(row['attachedFiles'])<=MAX_ENTRIES)
        for value in row['attachedFiles']:reference(value)
    if 'imageFile' in row:reference(row['imageFile'])
    for value in row.get('subtitles',[]):
        if 'url' in value:reference(value['url'])
    ids(row)
    return row

def category(row):
    if row['title']=='Prompted a Communications query.':return 'communications'
    if row['title'].startswith('Prompted '):return 'prompt' if ids(row) else 'unclassified'
    if not ids(row) and row['title'] in ('Cleared previous feedback','Selected preferred draft'):return 'operation'
    return 'unclassified'

def refs(row):
    # Auxiliary-only references are preserved rather than silently discarded.
    values=list(row.get('attachedFiles',[]))
    values.extend(item['url'] for item in row.get('subtitles',[]) if 'url' in item)
    if row.get('imageFile'):values.append(row['imageFile'])
    return list(dict.fromkeys(values))


def activity_counts(rows):
    """Count logical replies, HTML blocks and raw IDs independently."""
    counts = Counter()
    raw_ids = set()
    for row in rows:
        keys = ids(row)
        raw_ids.update(keys)
        counts['activities'] += 1
        counts['multi_id'] += len(keys) > 1
        counts['no_id'] += not keys
        kind = category(row)
        counts[kind] += 1
        blocks = row.get('safeHtmlItem', [])
        counts['html_blocks'] += len(blocks)
        if kind == 'prompt':
            counts['html_replies'] += 'safeHtmlItem' in row
            counts['without_html'] += 'safeHtmlItem' not in row
    return dict(activities=counts['activities'], multi_id=counts['multi_id'], raw_ids=len(raw_ids),
                operations=counts['operation'], unclassified=counts['unclassified'],
                communications=counts['communications'], html_blocks=counts['html_blocks'],
                prompts=counts['prompt'], no_id=counts['no_id'], html_replies=counts['html_replies'],
                without_html=counts['without_html'])

def strict_json(data):
    def pairs(items):
        value={}
        for key,item in items:
            check(key not in value,'duplicate JSON field');value[key]=item
        return value
    def invalid(_):fail('nonfinite JSON number')
    try:value=json.loads(data.decode('utf-8-sig'),object_pairs_hook=pairs,parse_constant=invalid)
    except (ValueError,UnicodeError,RecursionError):fail('invalid JSON')
    stack=[(value,0)]
    while stack:
        node,depth=stack.pop();check(depth<=MAX_DEPTH,'JSON depth limit')
        if type(node) is dict:stack.extend((v,depth+1) for v in node.values())
        elif type(node) is list:stack.extend((v,depth+1) for v in node)
    return value

def regular(path):
    path=Path(path)
    for item in (path,*path.parents):
        check(not item.is_symlink() and not item.is_junction(),'linked input refused')
    info=path.stat();check(stat.S_ISREG(info.st_mode),'non-file input refused')
    return info

def read(path,limit=MAX_JSON):
    path=Path(path);before=regular(path)
    if before.st_size>limit:fail('resource limit','RESOURCE_LIMIT')
    with path.open('rb') as stream:data=stream.read(limit+1)
    after=regular(path)
    if len(data)>limit:fail('resource limit','RESOURCE_LIMIT')
    if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns) or len(data)!=after.st_size:fail('source changed','SOURCE_CHANGED')
    return data

def recognizable(value):
    return type(value) is list and bool(value) and any(type(r) is dict and
        (r.get('header')=='Gemini Apps' or r.get('products')==['Gemini Apps']) for r in value)

def candidates(root):
    """Known legacy files remain with existing adapters; never follow filesystem links."""
    root=Path(root)
    for item in (root,*root.parents):
        check(not item.is_symlink() and not item.is_junction(),'linked input refused')
    if root.is_file():
        if root.suffix.lower()=='.zip':fail('extract Takeout before import','UNSUPPORTED_FORMAT')
        if root.suffix.lower()!='.json' or PRIVATE.fullmatch(root.name):return []
        value=strict_json(read(root))
        return [root] if recognizable(value) else []
    if not root.is_dir():return []
    found=[];count=0;total=0
    for current,dirs,files in os.walk(root,followlinks=False):
        current=Path(current);depth=len(current.relative_to(root).parts)
        for name in dirs+files:
            count+=1
            if count>MAX_ENTRIES:fail('discovery limit','RESOURCE_LIMIT')
            path=current/name
            check(not path.is_symlink() and not path.is_junction(),'linked input refused')
        dirs[:]=sorted(n for n in dirs if depth<3 and not PRIVATE.fullmatch(n))
        for name in sorted(files):
            if PRIVATE.fullmatch(name) or not name.lower().endswith('.json') or re.fullmatch(r'(conversations|projects|memories)(-\d+)?\.json',name,re.I):continue
            path=current/name
            # Discovery of unrelated data must not impose a new size limit on legacy imports.
            if path.stat().st_size>MAX_JSON:continue
            data=read(path);total+=len(data)
            if total>MAX_JSON*2:fail('discovery byte limit','RESOURCE_LIMIT')
            try:value=strict_json(data)
            except ValueError:continue
            if recognizable(value):found.append(path)
    return found

def selected(root):
    paths=candidates(root)
    if len(paths)>1:fail('multiple Gemini inputs; select a JSON explicitly','AMBIGUOUS_FORMAT')
    return paths[0] if paths else None

def fingerprint(path):
    """Bind explicit JSON, the sibling candidate inventory and all non-private asset bytes."""
    path=Path(path);check(path.is_file(),'selected JSON missing')
    result={};total=0
    entries=sorted(path.parent.iterdir())
    if len(entries)>MAX_ENTRIES:fail('attachment inventory limit','RESOURCE_LIMIT')
    for item in entries:
        check(not item.is_symlink() and not item.is_junction(),'linked input refused')
        if PRIVATE.fullmatch(item.name):continue
        if not item.is_file():
            result[item.name+'/']=(0,None);continue
        info=regular(item)
        if item!=path and item.suffix.lower()=='.json':
            result[item.name]=(info.st_size,None);continue
        limit=MAX_JSON if item==path else MAX_FILE
        data=read(item,limit);total+=len(data)
        if total>MAX_ASSETS+MAX_JSON:fail('attachment byte limit','RESOURCE_LIMIT')
        result[item.name]=(len(data),hashlib.sha256(data).hexdigest())
    return result

class Batch(list):
    source='gemini'
    def __init__(self,path,rows,source_hash,dependency_hash):
        self.path=Path(path);self.records=rows;self.source_hash=source_hash;self.dependency_hash=dependency_hash
        # Only preview identities. Persisted activity identities are established during merge.
        preview_ids=sorted({uid for row in rows for uid in ids(row)})
        super().__init__(dict(source='gemini',uuid=uid,name='Gemini',messages=[]) for uid in preview_ids)

def load(path,stats):
    import compat_reports as reports
    value=selected(path)
    check(value is not None,'unrecognized Gemini input')
    reports.event('provider',path,'gemini')
    before=fingerprint(value);data=read(value);rows=strict_json(data)
    reports.event('file_read',value)
    check(type(rows) is list and len(rows)<=MAX_ACTIVITIES)
    for row in rows:validate_record(row)
    if before!=fingerprint(value):fail('source changed','SOURCE_CHANGED')
    counts = activity_counts(rows)
    stats.update({'gemini.' + key: value for key, value in counts.items()})
    reports.event('gemini_counts', counts)
    import gemini_files
    batch=Batch(value,rows,hashlib.sha256(data).hexdigest(),digest(before))
    batch.files=gemini_files.capture(value,before)
    batch.file_matches,batch.orphan_files=gemini_files.match(rows,batch.files)
    if before!=fingerprint(value):fail('source changed','SOURCE_CHANGED')
    reports.event('assets',sum(r['status']=='resolved' for r in batch.file_matches.values()))
    primary={ref for row in rows for ref in row.get('attachedFiles',[])}
    resolved=[(ref,r) for ref,r in batch.file_matches.items() if r['status']=='resolved']
    reports.event('gemini_file_counts',dict(references=len(batch.file_matches),exact=sum(r['method']=='exact' for _,r in resolved),
        special=sum(r['method']!='exact' for _,r in resolved),missing=sum(r['status']=='missing' for r in batch.file_matches.values()),
        ambiguous=sum(r['status']=='ambiguous' for r in batch.file_matches.values()),unsupported=sum(r['status']=='unsupported' for r in batch.file_matches.values()),
        orphan=len(batch.orphan_files),unknown_format=sum(batch.files[r['entity']]['format']=='unknown' for _,r in resolved),
        auxiliary_only=len(set(batch.file_matches)-primary),extension_mismatch=sum(gemini_files.body(ref)[1]!=batch.files[r['entity']]['format'] for ref,r in resolved)))
    return batch

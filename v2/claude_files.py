"""Exact Claude file references and bounded local recovery; never fetches URLs."""
import base64
import copy
import hashlib
import os
from pathlib import Path
import re
import stat
import zipfile

import compat_reports as reports

MAX_FILE = 64 * 1024 * 1024
MAX_BYTES = 256 * 1024 * 1024
MAX_ENTRIES = 2000
MAX_DEPTH = 3
PRIVATE = re.compile(r'^(auth|billing|account|accounts|profile|user|users|credentials|secrets|oauth)([-_][a-z0-9_-]+)?(?:\.json)?$', re.I)
COMMON = {'type', 'file_uuid', 'flags', 'start_timestamp', 'stop_timestamp'}


def fail(message, code='INPUT_INVALID'):
    import core
    raise core.BackupValidationError('Claude attachment: '+message,code=code,stage='read')


def reference(block):
    """Only the three field combinations present in the shared reports qualify."""
    kind=block.get('type');keys=set(block)
    if kind=='image':
        if keys!=COMMON|{'source'} or block['source'] is not None:return None
    elif kind=='document':
        if keys not in (COMMON,COMMON|{'title'}):return None
        if 'title' in block and not isinstance(block['title'],str):return None
    else:return None
    if any(block[k] is not None for k in ('flags','start_timestamp','stop_timestamp')):return None
    uid=block['file_uuid']
    if not isinstance(uid,str) or re.fullmatch(r'[A-Za-z0-9_-]{1,128}',uid) is None:return None
    return dict(t='file',name=name(block),asset_id=uid,claude_reference=dict(block))


def extension(data):
    if data.startswith(b'\x89PNG\r\n\x1a\n'):return '.png'
    if data.startswith(b'\xff\xd8\xff'):return '.jpg'
    if data.startswith((b'GIF87a',b'GIF89a')):return '.gif'
    if data.startswith(b'RIFF') and data[8:12]==b'WEBP':return '.webp'
    if data.startswith(b'%PDF-'):return '.pdf'
    return '.bin'


def name(ref,data=None):
    import core
    title=ref.get('title')
    result=title if title else 'Claude-'+ref['type']+'-'+hashlib.sha256(ref['file_uuid'].encode()).hexdigest()[:16]
    if data is not None:
        suffix=extension(data)
        if Path(result).suffix.lower()==suffix:result=result[:-len(suffix)]
        return core.clean_filename(result,50-len(suffix))+suffix
    return core.clean_filename(result)


def blocks(conversation):
    for message in conversation.get('messages',[]):
        for block in message.get('blocks',[]):
            if block.get('t')=='file' and isinstance(block.get('claude_reference'),dict):yield block


def attach(rows,folder,inputs,stats,manifest_path=None):
    import core
    if core.unknown_blocks(stats):return rows
    refs={b['asset_id'] for c in rows for b in blocks(c)}
    if not refs:return rows
    root=Path(folder)
    if root.is_symlink() or root.is_junction():fail('linked backup refused')
    root=root.resolve();entries=total=0;found={}
    def tick():
        nonlocal entries
        entries+=1
        if entries>MAX_ENTRIES:fail('entry limit exceeded','RESOURCE_LIMIT')
    def key(filename):
        if PRIVATE.fullmatch(filename):return None
        return filename if filename in refs else Path(filename).stem if Path(filename).stem in refs else None
    def retain(uid,data):
        nonlocal total
        total+=len(data)
        if len(data)>MAX_FILE or total>MAX_BYTES:fail('byte limit exceeded','RESOURCE_LIMIT')
        if uid in found and found[uid]!=data:fail('conflicting files for one reference','AMBIGUOUS_FORMAT')
        if uid in found:stats['claude.assets.duplicate']+=1
        found[uid]=data
    def local(path):
        if path.is_symlink() or path.is_junction() or not path.resolve().is_relative_to(root):fail('linked or outside input refused')
    def walk(directory,depth):
        with os.scandir(directory) as iterator:
            for item in iterator:
                tick();path=Path(item.path);local(path)
                if PRIVATE.fullmatch(path.name):continue
                if item.is_dir(follow_symlinks=False):
                    if depth<MAX_DEPTH:walk(path,depth+1)
                    else:stats['claude.assets.uninspected']+=1
                    continue
                uid=key(path.name)
                if uid is None:continue
                before=path.stat()
                if not stat.S_ISREG(before.st_mode):fail('non-file asset refused')
                if before.st_size>MAX_FILE or total+before.st_size>MAX_BYTES:fail('byte limit exceeded','RESOURCE_LIMIT')
                with path.open('rb') as stream:data=stream.read(MAX_FILE+1)
                after=path.stat()
                if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns) or len(data)!=before.st_size:fail('source changed','SOURCE_CHANGED')
                reports.event('file_read',path);retain(uid,data)
    walk(root,0)
    archives={Path(p) for p in inputs if Path(p).suffix.lower()=='.zip'}
    manifests=[Path(manifest_path)] if manifest_path else core._manifest_paths(root)
    if len(manifests)==1:
        archives.update(root/n for n in core._manifest_files(manifests[0]) if n.lower().endswith('.zip'))
    try:
        for path in sorted(archives):
            local(path)
            with zipfile.ZipFile(path) as archive:
                for info in archive.infolist():
                    tick();parts=info.filename.replace('\\','/').split('/')
                    if info.is_dir():continue
                    if any(p in ('','.','..') or ':' in p or '\x00' in p for p in parts):fail('unsafe ZIP member','ZIP_INVALID')
                    if any(PRIVATE.fullmatch(p) for p in parts):continue
                    uid=key(parts[-1])
                    if uid is None:continue
                    if len(parts)>MAX_DEPTH+1:fail('asset ZIP depth exceeded','RESOURCE_LIMIT')
                    if info.flag_bits&1 or stat.S_ISLNK(info.external_attr>>16):fail('linked or encrypted ZIP asset','ZIP_INVALID')
                    if info.file_size>MAX_FILE or total+info.file_size>MAX_BYTES:fail('byte limit exceeded','RESOURCE_LIMIT')
                    with archive.open(info) as stream:data=stream.read(MAX_FILE+1)
                    if len(data)!=info.file_size:fail('ZIP asset size changed','ZIP_INVALID')
                    retain(uid,data);reports.event('file_read',path)
    except (zipfile.BadZipFile,RuntimeError,NotImplementedError):fail('unreadable ZIP asset','ZIP_INVALID')
    for conversation in rows:
        for block in blocks(conversation):
            data=found.get(block['asset_id'])
            if data is None:stats['claude.assets.missing']+=1
            else:
                block['data_b64']=base64.b64encode(data).decode('ascii')
                block['name']=name(block['claude_reference'],data);stats['claude.assets.recovered']+=1
    reports.event('assets',len(found))
    return rows


def carry_available(new,old,attachments_dir=None):
    """A reference cannot lose already archived bytes when an export omits them."""
    import core
    import grok_import
    existing={}
    for block in blocks(old):
        digest=grok_import.file_digest(block,attachments_dir)
        if digest is None:continue
        ref=block['claude_reference'];key=(ref['type'],ref['file_uuid'])
        if key in existing and existing[key]['sha256']!=digest:fail('conflicting archived reference')
        try:
            data=grok_import.file_bytes(block,attachments_dir)
        except core.BackupValidationError:
            data=None
        existing[key]=dict(sha256=digest,bytes=block.get('bytes') if block.get('bytes') is not None else (len(data) if data is not None else None),
                           saved=block.get('saved'),name=block.get('name'),data=data)
    for block in blocks(new):
        ref=block['claude_reference'];prev=existing.get((ref['type'],ref['file_uuid']))
        incoming_digest=grok_import.file_digest(block,attachments_dir)
        if prev is not None:
            if incoming_digest is not None and incoming_digest!=prev['sha256']:fail('reference bytes changed','AMBIGUOUS_FORMAT')
            if incoming_digest is None:
                block['sha256']=prev['sha256']
                if prev['bytes'] is not None:block['bytes']=prev['bytes']
                if prev['saved']:block['saved']=prev['saved']
                if prev['data'] is not None:
                    block['data_b64']=base64.b64encode(prev['data']).decode('ascii')
                    block['name']=name(ref,prev['data'])
                elif prev['name']:
                    block['name']=prev['name']


def can_enrich(new,old,attachments_dir=None):
    import grok_import
    def _strip(block, fields):
        result=copy.deepcopy(block)
        for field in fields:result.pop(field,None)
        return result
    def _meta(conv):
        return {k:v for k,v in conv.items() if k!='messages'}
    if _meta(new)!=_meta(old):return False
    old_msgs=old.get('messages') or [];new_msgs=new.get('messages') or []
    if len(old_msgs)!=len(new_msgs):return False
    enriched=False
    for om,nm in zip(old_msgs,new_msgs):
        if {k:v for k,v in om.items() if k!='blocks'}!={k:v for k,v in nm.items() if k!='blocks'}:
            return False
        ob_list=om.get('blocks') or [];nb_list=nm.get('blocks') or []
        if len(ob_list)!=len(nb_list):return False
        for ob,nb in zip(ob_list,nb_list):
            if ob.get('t')=='file' and isinstance(ob.get('claude_reference'),dict) and nb.get('t')=='file' and isinstance(nb.get('claude_reference'),dict):
                if _strip(ob,('saved','data_b64','sha256','bytes','name'))!=_strip(nb,('saved','data_b64','sha256','bytes','name')):
                    return False
                if not grok_import.has_file_data(ob,attachments_dir) and grok_import.has_file_data(nb):
                    enriched=True
            elif ob.get('t') in ('created_file','artifact') and ob.get('t')==nb.get('t'):
                if _strip(ob,('saved',))!=_strip(nb,('saved',)):
                    return False
            elif ob=={'t':'tool','name':'Write'} and nb.get('t')=='created_file':
                enriched=True
            elif ob.get('t')=='tool' and ob.get('name') in ('SendUserFile','present_files') and nb.get('t')=='tool' and str(nb.get('name') or '').startswith(ob['name']+' · '):
                enriched=True
            elif ob!=nb:
                return False
    return enriched

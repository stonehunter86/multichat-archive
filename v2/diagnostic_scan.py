"""Bounded read-only structure inventory. No text values, paths or raw exceptions.

The original import outcome is never changed by this supplementary examination.
Only the already selected backup roots and supported data containers are opened.
"""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import time
import zipfile
import zlib
import diagnostic_details as details

MAX_FILE = 64 * 1024 * 1024
MAX_BYTES = 256 * 1024 * 1024
MAX_FILES = 2000
MAX_NODES = 200000
MAX_DEPTH = 48
MAX_SHAPES = 2048
MAX_SECONDS = 20
MAX_CONTROL = 2 * 1024 * 1024
DATA = re.compile(r'^(conversations|projects|memories)(-\d+)?\.json$')
SUPPLEMENT = re.compile(r'^(projects|memories)(-\d+)?$')
PRIVATE_FILE = re.compile(r'^(auth|billing|prod-(mc|grok)-(auth|billing)([-_][a-z0-9_-]+)?)\.json$', re.I)
PRIVATE_NAME = re.compile(r'^(auth|billing|account|accounts|profile|user|users|credentials|secrets|oauth)([-_][a-z0-9_-]+)?(?:\.json)?$', re.I)
DISCOVERY_DEPTH = 3
LABEL = re.compile(r'[a-z][A-Za-z0-9_-]{0,63}\Z')
DYNAMIC = {'mapping', 'project_memories', 'account', 'accounts', 'users', 'user', 'metadata_by_id'}
STANDARD_ROLES = {'human','assistant','ASSISTANT','USER','user','system','tool','developer','function'}


class Limited(Exception):
    pass


def kind(name, parents=()):
    """A role, never the potentially private original filename."""
    if PRIVATE_FILE.fullmatch(name):
        return None
    if name == 'prod-grok-backend.json':
        return 'grok'
    match = DATA.fullmatch(name)
    if match:
        return match[1]
    if 'manifest' in name.lower() and name.lower().endswith('.json'):
        return 'manifest'
    if re.fullmatch(r'(chats?|messages|history|index)(-\d+)?\.json',name):
        return 'candidate'
    if name.endswith('.json'):
        for parent in parents:
            match = SUPPLEMENT.fullmatch(parent)
            if match:
                return match[1]
    return None


class Scan:
    role = staticmethod(kind)
    private_name = PRIVATE_NAME
    private_file = PRIVATE_FILE
    directory_hints = details.DIRECTORY_HINTS
    discovery_depth = DISCOVERY_DEPTH

    def __init__(self, snapshot, baseline=None, rejection=None):
        self.snapshot = snapshot
        self.baseline = baseline or {}
        self.deadline = time.monotonic() + MAX_SECONDS
        self.nodes = self.bytes = self.entries = 0
        self.shapes = Counter()
        self.array_lens = {}
        self.objects = Counter()
        self.labels = Counter()
        self.validation = Counter()
        self.scopes = Counter()
        self.notes = Counter()
        self.documents = []
        self.aliases = {}
        self.stopped = False
        self.project_ids=set();self.project_refs=[]
        self.asset_ids=set();self.asset_refs=set()
        self.graphs=[];self.graph_nodes=0;self.graph_edges=0
        self.root_group=0
        self.evidence=details.Evidence()
        self.payloads={}
        self.visited=0
        self.entry_names=[]
        self.rejection = rejection or {}

    def check(self):
        if time.monotonic() > self.deadline or self.nodes >= MAX_NODES:
            raise Limited()

    def name(self, value):
        if isinstance(value, str) and value in details.FIXED_LABELS:
            return value
        if isinstance(value, str) and LABEL.fullmatch(value) and not re.search(r'\d{8}|secret|private|password|@|^(api_)?token$|^[a-f0-9]{16,}$|^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$', value, re.I):
            return value
        # No reversible hash, UUID, path, title or arbitrary value is emitted.
        if value not in self.aliases:
            self.aliases[value] = 'anonymous_' + str(len(self.aliases) + 1)
        return self.aliases[value]

    def add(self, counter, key, count=1):
        if key in counter or len(counter) < MAX_SHAPES:
            counter[key] += count
        else:
            self.notes['structure_groups_limited'] += 1

    def walk(self, value, path='$', depth=0, dynamic=False):
        self.check()
        if len(path)>384:
            self.notes['path_depth_limited']+=1
            return
        self.nodes += 1
        from compat_reports import json_type
        category = json_type(value)
        self.add(self.shapes, (path, category))
        if depth >= MAX_DEPTH:
            if isinstance(value, (dict, list)) and value:
                self.notes['depth_limited'] += 1
            return
        if isinstance(value, dict):
            # Keys carrying identities are deliberately merged, preserving shape.
            signature=tuple(sorted((('entry' if dynamic else self.name(k)),json_type(v))
                                   for k,v in list(value.items())[:32]))
            object_key=(path,signature)
            if not dynamic:
                self.evidence.object(value,path,signature,self.name)
            if object_key in self.objects or len(self.objects)<512:
                self.objects[object_key]+=1
            else:self.notes['object_groups_limited']+=1
            if len(value)>32:self.notes['object_fields_limited']+=1
            for key, child in value.items():
                self.check()
                name = 'entry' if dynamic else self.name(key)
                child_path = path + '.' + name
                if key in ('type','content_type','role','sender') and isinstance(child, str):
                    label = child if key in ('role','sender') and child in STANDARD_ROLES else self.name(child)
                    self.add(self.labels, (child_path, label))
                self.walk(child, child_path, depth + 1, key in DYNAMIC)
        elif isinstance(value, list):
            # All element shapes are visited subject to explicit global budgets.
            length = len(value)
            rec = self.array_lens.get(path)
            if rec is None:
                if len(self.array_lens) < MAX_SHAPES:
                    self.array_lens[path] = [length, length, 1]
                else:
                    self.notes['structure_groups_limited'] += 1
            else:
                if length < rec[0]: rec[0] = length
                if length > rec[1]: rec[1] = length
                rec[2] += 1
            for child in value:
                self.walk(child, path + '[]', depth + 1)

    def validate_rows(self, data, role):
        """Use the actual immutable import engine; keep its counts and codes only."""
        if role in ('projects','memories'):
            import catalog
            try:
                if role=='memories':
                    for memory in catalog._memory_rows(data):
                        if memory['scope']=='project':self.project_refs.append((self.root_group,memory['project_uuid']))
                        self.validation['memory_records']+=1
                else:
                    for project in (data if isinstance(data,list) else [data]):
                        self.check()
                        if not isinstance(project,dict) or not isinstance(project.get('uuid'),str) or not isinstance(project.get('docs'),list):
                            self.validation['SUPPLEMENT_INVALID']+=1;continue
                        key=(self.root_group,project['uuid'])
                        if key in self.project_ids:self.validation['duplicate_project_ids']+=1
                        self.project_ids.add(key);self.validation['project_records']+=1
                        ids=[d.get('uuid') for d in project['docs'] if isinstance(d,dict)]
                        if len(ids)!=len(project['docs']) or any(not isinstance(v,str) for v in ids):
                            self.validation['SUPPLEMENT_INVALID']+=1
                        elif len(ids)!=len(set(ids)):self.validation['duplicate_document_ids']+=1
                        self.validation['project_documents']+=len(ids)
            except Limited:raise
            except (ValueError,TypeError,KeyError):self.validation['SUPPLEMENT_INVALID']+=1
            return
        flat = isinstance(data,dict) and {'id','title','pinned','inserted_at','updated_at','messages','current_message_id'} <= set(data)
        if isinstance(data,list) and data and all(isinstance(v,dict) and
                set(v)=={'id','title','pinned','inserted_at','updated_at','message_count'} for v in data):
            return  # Index summaries are not conversation bodies.
        if role=='candidate' and not flat:return
        if flat:role='conversations'
        if role not in ('conversations','grok'):
            self.notes['manifest_only'] += 1
            return
        import compat_reports as reports
        import import_engine as engine
        import core
        try:
            with reports.bind(None):
                if flat:
                    import deepseek_import
                    rows=[deepseek_import.prepare(data)]
                else:
                    rows = engine.grok_backend(data, self.snapshot) if role == 'grok' else engine.conversation_rows(data, self.snapshot)
            for record,row in enumerate(rows,1):
                self.check()
                # Prevent an expensive normalizer call on an enormous record.
                nodes = row.get('chat_messages', row.get('mapping', row.get('responses', []))) if isinstance(row,dict) else []
                if not isinstance(nodes,(list,dict)) or len(nodes)>10000:
                    self.notes['relationship_check_limited'] += 1
                    continue
                observer = reports.Collector(self.snapshot)
                counts = Counter()
                provider='grok' if role=='grok' else None
                try:
                    with reports.bind(observer):
                        provider = 'grok' if role == 'grok' else engine.identify(row, self.snapshot)
                        normalized=engine.normalize(provider, row, counts, snapshot=self.snapshot)
                    for message in normalized.get('messages',[]):
                        if provider=='grok':
                            for aid in message.get('grok',{}).get('attachment_ids',[]):
                                if isinstance(aid,str):self.asset_refs.add((self.root_group,aid))
                        elif any(block.get('t') in ('file','image') for block in message.get('blocks',[]) if isinstance(block,dict)):
                            self.notes['attachment_relationships_not_validated']+=1
                    project=row.get('project_uuid')
                    if isinstance(project,str) and project:self.project_refs.append((self.root_group,project))
                    self.validation['normalized_records'] += 1
                    self.validation['selected_unknown_blocks'] += sum(core.unknown_blocks(counts).values())
                except Exception as exc:
                    code = getattr(exc,'report_code',None) or getattr(exc,'code',None)
                    self.validation[code if code in reports.audit.CODES else 'INPUT_INVALID'] += 1
                    if provider is not None:self.graph(row,provider,record)
                for key, count in observer.counts['messages'].items():
                    if count is not None:
                        self.scopes[key] += count
                for issue in observer.issues:
                    self.validation['observed_' + issue['code']] += 1
                if observer.incomplete:
                    self.notes['relationship_check_incomplete'] += 1
        except Limited:
            raise
        except Exception:
            self.validation['container_invalid'] += 1

    def graph(self,raw,provider,record):
        """Anonymous relationship evidence for failed records; never export IDs."""
        import import_engine
        mapped=import_engine._mapped(raw,provider,self.snapshot.rule(provider))
        if provider in ('gpt','deepseek'):
            mapping=mapped.get('mapping')
            if not isinstance(mapping,dict):return
            rows=[(key,n.get('parent'),n.get('children'),bool(n.get('message'))) for key,n in mapping.items() if isinstance(n,dict)]
        elif provider=='claude':
            value=mapped.get('chat_messages')
            if not isinstance(value,list):return
            rows=[(n.get('uuid'),n.get('parent_message_uuid'),None,True) for n in value if isinstance(n,dict)]
        else:
            value=mapped.get('responses')
            if not isinstance(value,list):return
            rows=[]
            for n in value:
                response=n.get('response') if isinstance(n,dict) else None
                if isinstance(response,dict):rows.append((response.get('id'),response.get('parent_response_id'),None,True))
        available=max(0,2048-self.graph_nodes)
        if len(self.graphs)>=100 or len(rows)>available:
            self.notes['graph_nodes_limited']+=1
            if len(self.graphs)>=100:return
        rows=rows[:available]
        names={};duplicates=set()
        for index,(identity,*_) in enumerate(rows,1):
            if isinstance(identity,str):
                if identity in names:duplicates.add(identity)
                else:names[identity]='node_'+str(index)
        external={}
        def reference(value):
            if value is None or value=='':return None
            if not isinstance(value,str):return 'invalid'
            if value in duplicates:return 'ambiguous'
            if value in names:return names[value]
            if value not in external:external[value]='external_'+str(len(external)+1)
            return external[value]
        result=[]
        for index,(_,parent,children,has_message) in enumerate(rows,1):
            self.check()
            edge_limit=max(0,min(2048,4096-self.graph_edges))
            if isinstance(children,list) and len(children)>edge_limit:
                self.notes['graph_nodes_limited']+=1
            child_refs=[reference(c) for c in children[:edge_limit]] if isinstance(children,list) else []
            self.graph_edges+=len(child_refs)
            result.append(dict(id='node_'+str(index),parent=reference(parent),
                children=child_refs,has_message=has_message))
        self.graph_nodes+=len(result)
        self.graphs.append(dict(input_group=self.root_group,record=record,provider=provider,
                                current=reference(mapped.get('current_node')),nodes=result))

    def document(self, data, role, row, directory=None):
        try:
            key=(self.root_group,role,hashlib.sha256(data).digest())
            if key in self.payloads:
                row['status']='duplicate'
                self.evidence.append(self.evidence.duplicates,dict(input=row['input'],same_as=self.payloads[key]))
                self.evidence.reasons.add('DUPLICATE_INPUT')
                return
            obj = json.loads(data)
            self.payloads[key]=row['input']
            row['status'] = 'read'
            self.evidence.document(obj,row['input'],role,self.name)
            flat = isinstance(obj,dict) and {'id','title','pinned','inserted_at','updated_at','messages','current_message_id'} <= set(obj)
            index = isinstance(obj,list) and obj and all(isinstance(v,dict) and
                set(v)=={'id','title','pinned','inserted_at','updated_at','message_count'} for v in obj)
            if role == 'candidate':
                import gemini_import
                if gemini_import.recognizable(obj):
                    self.walk(obj)
                    for activity in obj:
                        self.check()
                        try:
                            gemini_import.validate_record(activity)
                        except ValueError:
                            self.validation['INPUT_INVALID'] += 1
                        else:
                            self.validation['gemini_activity_records'] += 1
                    return
                if not (flat or index):
                    self.evidence.reasons.add('UNKNOWN_DATA_LAYOUT')
            self.walk(obj)
            self.validate_rows(obj, role)
            if role == 'manifest' and isinstance(obj,dict):
                import gpt_manifest
                if gpt_manifest.matches(obj):
                    try:
                        declared = gpt_manifest.structure(obj, Path('export_manifest.json'))
                        row['declared_files'] = len(declared)
                    except ValueError:
                        self.notes['manifest_invalid_declarations'] += 1
                    return
                # Missing declared data is reported as a count, never a filename.
                row['declared_files'] = sum(len(obj[k]) for k in ('data_files','files','shards','conversation_files')
                                            if isinstance(obj.get(k),list))
                if directory is not None:
                    for group in ('data_files','files','shards','conversation_files'):
                        for declared in obj.get(group,[]) if isinstance(obj.get(group),list) else []:
                            self.check()
                            name=declared.get('filename',declared.get('name')) if isinstance(declared,dict) else declared
                            if not isinstance(name,str) or name in ('.','..') or any(c in name for c in '/\\:\x00'):
                                self.notes['manifest_invalid_declarations']+=1
                            elif (directory/name).is_symlink() or (directory/name).is_junction():
                                self.notes['linked_input']+=1
                            elif not (directory/name).is_file():self.notes['declared_file_missing']+=1
        except Limited:
            row['status'] = 'limited'
            raise
        except (ValueError, UnicodeError, RecursionError):
            row['status'] = 'invalid_json'
            self.notes['unreadable_json'] += 1

    def read(self, stream, limit):
        chunks = []
        size = 0
        while True:
            self.check()
            block = stream.read(min(1024*1024, limit-size+1))
            if not block:
                return b''.join(chunks)
            size += len(block)
            self.bytes += len(block)
            if size > limit or self.bytes > MAX_BYTES:
                raise Limited()
            chunks.append(block)

    def file(self, root, path, role, inventory=None):
        self.check()
        self.entries += 1
        if self.entries > MAX_FILES:
            raise Limited()
        row = dict(input=len(self.documents)+1,role=role,status='pending',bytes=None)
        self.documents.append(row)
        if inventory is not None:inventory['input']=row['input']
        try:
            if path.is_symlink() or path.is_junction() or path.resolve()!=path:
                row['status']='linked';self.notes['linked_input']+=1;return
            before=path.stat()
            observed = getattr(self, 'inventory_identities', {}).get(str(path))
            if observed is not None and observed != (before.st_size, before.st_mtime_ns):
                row['status'] = 'source_changed'
                self.notes['source_changed'] += 1
                return
            if not stat.S_ISREG(before.st_mode):
                row['status']='unsupported';return
            row['bytes']=before.st_size
            limit = min(MAX_FILE, MAX_CONTROL) if role == 'manifest' else MAX_FILE
            if before.st_size>limit:
                row['status']='limited';self.notes['file_size_limited']+=1;return
            relative = path.name if path == root else path.relative_to(root).as_posix()
            expected=self.baseline.get(str(root),{}).get(relative)
            if expected is None:
                # Discovery after an early rejection is a separate observation,
                # not a claim that the import lease included this input.
                self.notes['additional_input_observed']+=1
            with path.open('rb') as stream:
                raw=self.read(stream,limit)
            after=path.stat()
            if (before.st_size,before.st_mtime_ns)!=(after.st_size,after.st_mtime_ns) or (expected and (expected[0]!=len(raw) or (expected[1] and hashlib.sha256(raw).hexdigest()!=expected[1]))):
                row['status']='source_changed';self.notes['source_changed']+=1;return
            if path.suffix.lower()=='.zip':
                self.archive(raw,row,inventory['entry'] if inventory else 0)
            else:
                self.document(raw,role,row,path.parent)
        except Limited:
            row['status']='limited';raise
        except (OSError, ValueError, zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError, zlib.error):
            row['status']='unreadable';self.notes['unreadable_input']+=1

    def inventory(self,parent,kind,hint,size=None,input_id=None,name=None):
        self.visited+=1
        if self.visited>MAX_FILES:raise Limited()
        item=dict(entry=len(self.evidence.inventory)+1,parent=parent,kind=kind,hint=hint,bytes=size,input=input_id,reference=None)
        self.evidence.append(self.evidence.inventory,item)
        if name is not None and hint!='excluded':self.entry_names.append((self.root_group,item,name))
        return item

    def archive(self, raw, row, parent=0):
        import io
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            infos=archive.infolist()
            if len(infos)>MAX_FILES:
                raise Limited()
            row['status']='archive';found=False
            discovery=any(kind(i.filename.replace('\\','/').split('/')[-1])=='manifest' for i in infos)
            directories={():parent}
            for entry in infos:
                self.check()
                parts=entry.filename.replace('\\','/').split('/')
                if entry.is_dir():parts=parts[:-1]
                if any(p in ('','.', '..') or ':' in p or '\x00' in p for p in parts) or entry.flag_bits & 1 or stat.S_ISLNK(entry.external_attr>>16):
                    self.notes['unsupported_zip_member']+=1;continue
                if len(parts)-(0 if entry.is_dir() else 1)>DISCOVERY_DEPTH:
                    self.evidence.reasons.add('UNINSPECTED_ENTRIES');continue
                directory_parts=parts if entry.is_dir() else parts[:-1]
                owner=parent
                for depth in range(1,min(len(directory_parts),DISCOVERY_DEPTH)+1):
                    prefix=tuple(directory_parts[:depth])
                    if prefix not in directories:
                        directories[prefix]=self.inventory(owner,'directory',prefix[-1] if prefix[-1] in details.DIRECTORY_HINTS else 'other')['entry']
                    owner=directories[prefix]
                if entry.is_dir():continue
                role=kind(parts[-1],parts[:-1])
                excluded=any(PRIVATE_NAME.fullmatch(p) for p in parts) or PRIVATE_FILE.fullmatch(parts[-1])
                if excluded:role=None
                elif role is None and parts[-1].lower().endswith('.json') and len(parts)-1<=DISCOVERY_DEPTH and (discovery or any(p in ('chat','chats','conversations') for p in parts[:-1])):
                    role='candidate'
                item=self.inventory(owner,'json' if parts[-1].lower().endswith('.json') else 'other',
                    'excluded' if excluded else role or 'unrecognized',entry.file_size,name=parts[-1])
                if role is None:
                    self.notes['unread_members']+=1
                    if not excluded:self.evidence.reasons.add('UNINSPECTED_ENTRIES')
                    continue
                found=True;self.entries+=1
                if self.entries>MAX_FILES:
                    raise Limited()
                member=dict(input=len(self.documents)+1,role=role,status='pending',bytes=entry.file_size)
                self.documents.append(member)
                item['input']=member['input']
                if entry.file_size>MAX_FILE:
                    member['status']='limited';self.notes['file_size_limited']+=1;continue
                try:
                    with archive.open(entry) as stream:
                        data=self.read(stream,min(MAX_FILE,entry.file_size))
                    self.document(data,role,member)
                except Limited:
                    member['status']='limited';raise
                except (OSError,ValueError,zipfile.BadZipFile,RuntimeError,NotImplementedError,EOFError,zlib.error):
                    member['status']='unreadable';self.notes['unreadable_input']+=1
            if not found:
                self.notes['no_supported_zip_members']+=1

    def root(self, folder):
        root=Path(folder).absolute()
        if root.is_symlink() or root.is_junction() or root.resolve()!=root or not root.is_dir():
            self.notes['unavailable_root']+=1;return
        # Discovery stays within the explicitly selected root and a small depth.
        # A manifest permits unknown layouts, while unrelated loose files remain
        # inventory-only in conventional conversation backups.
        from itertools import islice
        initial=list(islice(root.iterdir(),MAX_FILES+1))
        if len(initial)>MAX_FILES:raise Limited()
        discovery=any(kind(p.name)=='manifest' and not p.is_symlink() and not p.is_junction() for p in initial)
        root_item=self.inventory(0,'directory','root')
        pending=[(root,root_item['entry'],0)]
        seen=set()
        while pending:
            self.check()
            current,parent,depth=pending.pop()
            paths=list(islice(current.iterdir(),MAX_FILES+1))
            if len(paths)>MAX_FILES:raise Limited()
            for path in sorted(paths):
                self.check()
                self.nodes+=1
                if path.is_symlink() or path.is_junction():
                    self.inventory(parent,'linked','excluded')
                    self.notes['linked_input']+=1;continue
                if path.is_dir():
                    excluded=bool(PRIVATE_NAME.fullmatch(path.name))
                    item=self.inventory(parent,'directory','excluded' if excluded else path.name if path.name in details.DIRECTORY_HINTS else 'other')
                    if not excluded and (discovery or SUPPLEMENT.fullmatch(path.name) or path.name in ('chat','chats','conversations')):
                        if depth<DISCOVERY_DEPTH:pending.append((path,item['entry'],depth+1))
                        else:self.evidence.reasons.add('UNINSPECTED_ENTRIES')
                    elif not excluded:self.evidence.reasons.add('UNINSPECTED_ENTRIES')
                    continue
                role=kind(path.name,path.relative_to(root).parts[:-1])
                excluded=bool(PRIVATE_NAME.fullmatch(path.name) or PRIVATE_FILE.fullmatch(path.name))
                if excluded:role=None
                elif role is None and path.suffix.lower()=='.json' and (discovery or current!=root):role='candidate'
                archive=path.suffix.lower()=='.zip' and not excluded
                item=self.inventory(parent,'json' if path.suffix.lower()=='.json' else 'zip' if archive else 'other',
                    'excluded' if excluded else role or ('archive' if archive else 'unrecognized'),path.stat().st_size,name=path.name)
                if role or archive:
                    self.file(root,path,role or 'archive',item)
                    seen.add(path.relative_to(root).as_posix())
                elif not excluded:self.evidence.reasons.add('UNINSPECTED_ENTRIES')
        # The original import lease already recorded nested Grok input paths.
        # Use those exact dependencies instead of an unbounded recursive search.
        for relative in self.baseline.get(str(root),{}):
            self.check()
            parts=Path(relative).parts
            if parts[-1]=='content' and 'prod-mc-asset-server' in parts[:-1] and len(parts)>=2:
                self.asset_ids.add((self.root_group,parts[-2]))
            if relative not in seen and parts[-1]=='prod-grok-backend.json':
                self.file(root,root/relative,'grok')
            elif relative not in seen and kind(parts[-1],parts[:-1]) and not (root/relative).exists():
                self.notes['source_missing']+=1

    def member(self, job, inventory):
        """Read one previously registered ZIP member; never extract to disk."""
        group, root, path, role, item, entry = job
        self.check()
        self.entries += 1
        if self.entries > MAX_FILES:
            raise Limited()
        row = dict(input=len(self.documents) + 1, role=role, status='pending', bytes=entry.file_size)
        self.documents.append(row)
        item['input'] = row['input']
        try:
            if path.is_symlink() or path.is_junction() or path.resolve() != path:
                row['status'] = 'linked'
                self.notes['linked_input'] += 1
                return
            before = path.stat()
            expected = inventory.identities.get(str(path))
            if expected != (before.st_size, before.st_mtime_ns):
                row['status'] = 'source_changed'
                self.notes['source_changed'] += 1
                return
            limit = min(MAX_FILE, MAX_CONTROL) if role == 'manifest' else MAX_FILE
            if entry.file_size > limit:
                row['status'] = 'limited'
                self.notes['file_size_limited'] += 1
                return
            with zipfile.ZipFile(path) as archive:
                with archive.open(entry) as stream:
                    raw = self.read(stream, min(limit, entry.file_size))
            after = path.stat()
            if expected != (after.st_size, after.st_mtime_ns):
                row['status'] = 'source_changed'
                self.notes['source_changed'] += 1
                return
            self.document(raw, role, row)
        except Limited:
            row['status'] = 'limited'
            raise
        except (OSError, ValueError, zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError, zlib.error):
            row['status'] = 'unreadable'
            self.notes['unreadable_input'] += 1

    def run(self, roots):
        import diagnostic_inventory
        inventory = diagnostic_inventory.Inventory(self).collect(roots)
        self.inventory_identities = inventory.identities
        # Content time and node budgets start after metadata registration finishes.
        self.deadline = time.monotonic() + MAX_SECONDS
        failed_path = self.rejection.get('path')
        jobs = sorted(inventory.jobs, key=lambda job: (
            0 if str(job[2]) == failed_path else 1 if job[3] == 'manifest' else
            2 if job[4]['hint'] == 'candidate' else 3,
            job[0], str(job[2]), job[5].filename if job[5] else ''))
        try:
            for job in jobs:
                self.check()
                group, root, path, role, item, member = job
                self.root_group = group
                self.evidence.group = group
                if member is None:
                    self.file(root, path, role, item)
                else:
                    self.member(job, inventory)
        except Limited:
            self.stopped=True;self.notes['resource_limited']+=1
        if inventory.limited or inventory.reasons:
            self.notes['inventory_incomplete'] += 1
        self.validation['project_references']=len(self.project_refs)
        self.validation['project_references_unresolved']=sum(key not in self.project_ids for key in self.project_refs)
        if self.validation['project_references_unresolved']:self.notes['project_relationships_incomplete']+=1
        self.validation['attachment_references']=len(self.asset_refs)
        self.validation['attachment_references_unresolved']=len(self.asset_refs-self.asset_ids)
        if self.asset_refs-self.asset_ids:self.notes['attachment_relationships_incomplete']+=1
        self.notes['attachment_contents_not_examined']+=1
        for group,item,name in self.entry_names:
            for identity in (name,Path(name).stem):
                token=self.evidence.identities.get((group,'str',identity))
                if token:item['reference']=token;break
        file_refs = set(self.evidence.file_uuid_refs)
        inventory_refs={r['reference'] for r in self.evidence.inventory if r['kind'] not in ('directory','linked')}
        self.validation['file_uuid_references']=len(file_refs)
        self.validation['file_uuid_inventory_matches']=len(file_refs & inventory_refs)
        self.validation['file_uuid_not_observed']=len(file_refs-inventory_refs)
        if file_refs-inventory_refs:self.evidence.reasons.add('ATTACHMENT_TARGET_NOT_OBSERVED')
        if self.evidence.incomplete:self.notes['evidence_limited']+=1
        # "complete" means supported structure traversal, never full semantic validation.
        incomplete=bool(self.notes.keys()-{'unread_members','manifest_only','attachment_contents_not_examined','additional_input_observed'}) or bool(self.evidence.reasons & {'MANIFEST_FILE_LIST_ABSENT','UNKNOWN_DATA_LAYOUT','UNINSPECTED_ENTRIES','CONTROL_VALUE_NOT_RECORDED'})
        statuses = {row['input']: row['status'] for row in self.documents}
        inventory_rows = {row['entry']: row for row in self.evidence.inventory}
        content_states = dict(read='checked', duplicate='checked_duplicate', limited='partial',
                              invalid_json='unreadable', linked='excluded', unsupported='uninspected',
                              source_changed='source_changed', unreadable='unreadable', pending='uninspected', archive='checked')
        for row in inventory.coverage:
            item = inventory_rows[row['entry']]
            if item['input'] is not None:
                row['content'] = content_states[statuses[item['input']]]
        coverage_counts = Counter(row['content'] for row in inventory.coverage)
        rejection_entry = next((job[4]['entry'] for job in jobs if str(job[2]) == failed_path), None)
        coverage = dict(inventory_status='limited' if inventory.limited else 'partial' if inventory.reasons else 'complete',
                        registered=len(inventory.coverage), counts=dict(coverage_counts), reasons=sorted(inventory.reasons),
                        entries=inventory.coverage,
                        rejection=dict(reason=self.rejection.get('reason'), entry=rejection_entry))
        combined_shapes = dict(self.shapes)
        for p, (lo, hi, cnt) in self.array_lens.items():
            if len(combined_shapes) < MAX_SHAPES:
                combined_shapes[(p, f'array_len_{lo}..{hi}')] = cnt
            else:
                self.notes['structure_groups_limited'] += 1
        return dict(scan_format=4,status='limited' if self.stopped or inventory.limited else 'partial' if incomplete else 'complete' if roots else 'not_started',
                    coverage=coverage,
                    details=self.evidence.export(),
                    files=self.documents,nodes=self.nodes,bytes_read=self.bytes,
                    shapes=[dict(path=p,json_type=t,occurrences=n) for (p,t),n in sorted(combined_shapes.items())],
                    objects=[dict(path=p,fields=[dict(name=k,json_type=t) for k,t in fields],occurrences=n)
                             for (p,fields),n in sorted(self.objects.items())],
                    graphs=self.graphs,
                    labels=[dict(path=p,name=t,occurrences=n) for (p,t),n in sorted(self.labels.items())],
                    validation=dict(self.validation),message_scopes=dict(self.scopes),notes=dict(self.notes),
                    names_anonymized=len(self.aliases))


def examine(roots,snapshot,baseline=None,rejection=None):
    return Scan(snapshot,baseline,rejection).run(roots)

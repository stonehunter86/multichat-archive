"""Offline structural diagnosis. No app imports, extraction, network or source writes."""
import json
import os
import re
import stat
import zipfile
from collections import Counter
from pathlib import Path, PurePosixPath
import baseline_141 as B
import claude_content as C

VERSION = '0.1.2'
REPORT_FORMAT = 4
MAX_JSON = 128 * 1024 * 1024
MAX_TOTAL = 256 * 1024 * 1024
MAX_ENTRIES = 20000
MAX_FILES = 2000
MAX_DEPTH = 7
MAX_ISSUES = 50
ROLES = frozenset(('human','HUMAN','Human','assistant','ASSISTANT','Assistant',
    'user','USER','User','system','SYSTEM','System','tool','TOOL','Tool',
    'model','MODEL','Model','grok','GROK','bot','BOT','Bot','ai','AI'))
MEMORY_FIELDS = ('memory_files','conversations_memory','project_memories','account_uuid')
MEMORY_RECORD_FIELDS = ('path','content','scope','updated_at','project_id','project_uuid')
SHAPE_KEYS = ('record_fields','path_layout_counts','path_root_counts','path_suffix_counts',
              'path_segment_counts','project_key_relation_counts','scope_value_counts')
SHAPE_LABELS = frozenset(('missing','empty','non_string','relative','posix_absolute','windows_drive','unc',
    'windows_path','project_markdown','projects_other','memories_prefix','conversations_prefix',
    'root_markdown','other_markdown','other_path','markdown','text_file','json_file','other_suffix','no_suffix',
    'zero','one','two','three','four_or_more','path_segment_match','path_stem_match','both_matches',
    'no_match','no_legacy_keys'))
CONV_FIELDS = ('uuid','chat_messages','source','created_at','updated_at','name')
PROJECT_FIELDS = ('uuid','name','description','prompt_template','created_at','updated_at','docs')
DOCUMENT_FIELDS = ('uuid','filename','content','created_at')
GROK_FIELDS = ('conversation','responses')
MSG_FIELDS = ('sender','message','_id','conversation_id','parent_response_id','create_time','file_attachments','metadata')
CODES = frozenset(('INPUT_UNREADABLE','INPUT_LINK_REFUSED','INPUT_REMOTE_REFUSED','DRIVE_ROOT_REFUSED',
    'INPUT_KIND_UNSUPPORTED','NO_RELEVANT_JSON','INVALID_JSON','JSON_DUPLICATE_KEYS','INVALID_ZIP',
    'ZIP_LAYOUT_REFUSED','FILE_TOO_LARGE','TOTAL_LIMIT_REACHED','ENTRY_LIMIT_REACHED','FILE_LIMIT_REACHED',
    'DEPTH_LIMIT_REACHED','CLAUDE_LEGACY_MEMORY','UNSUPPORTED_CLAUDE_MEMORY','INVALID_MEMORY_FILE_LIST',
    'UNSUPPORTED_CLAUDE_JSON','INVALID_CLAUDE_MESSAGES','UNSUPPORTED_GROK_ROOT','INVALID_GROK_CONVERSATION',
    'INVALID_GROK_RESPONSES','INVALID_GROK_RESPONSE','UNKNOWN_GROK_SENDER','MULTIPLE_GROK_BACKENDS',
    'INTERNAL_DIAGNOSTIC_ERROR','UNKNOWN_CLAUDE_MEMORY_SCOPE','INVALID_MEMORY_RECORD','INVALID_MEMORY_PATH',
    'INVALID_CLAUDE_PROJECTS','UNKNOWN_CLAUDE_MAIN_BLOCK','UNKNOWN_CLAUDE_BRANCH_BLOCK',
    'UNKNOWN_CLAUDE_UNCLASSIFIED_BLOCK','CLAUDE_CHAIN_UNAVAILABLE','INVALID_CLAUDE_CONTENT'))


class DiagnosticError(Exception):
    pass


def kind(value):
    if value is None:return 'null'
    if isinstance(value,bool):return 'boolean'
    if isinstance(value,str):return 'string'
    if isinstance(value,list):return 'array'
    if isinstance(value,dict):return 'object'
    return 'number'


def fields(rows, allowed):
    return {name:dict(Counter(kind(row[name]) for row in rows if isinstance(row,dict) and name in row))
            for name in allowed if any(isinstance(row,dict) and name in row for row in rows)}


def linked(path):
    info=path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info,'st_file_attributes',0) & 0x400)


def local_input(path):
    # Explicit user selection only; do not follow links or scan parents.
    p=Path(os.path.normpath(os.path.abspath(path)))
    if str(p).startswith(('\\\\','//')):raise DiagnosticError('INPUT_REMOTE_REFUSED')
    if os.name=='nt':
        import ctypes
        if ctypes.windll.kernel32.GetDriveTypeW(str(p.anchor))==4:raise DiagnosticError('INPUT_REMOTE_REFUSED')
    for part in [p]+list(p.parents):
        if linked(part):raise DiagnosticError('INPUT_LINK_REFUSED')
    if p.is_dir() and p==Path(p.anchor):raise DiagnosticError('DRIVE_ROOT_REFUSED')
    return p


def _object(pairs):
    out={}
    for key,value in pairs:
        if key in out:raise DiagnosticError('JSON_DUPLICATE_KEYS')
        out[key]=value
    return out


def _constant(_):
    raise DiagnosticError('INVALID_JSON')


def json_data(raw):
    try:return json.loads(raw.decode('utf-8-sig'),object_pairs_hook=_object,parse_constant=_constant)
    except (ValueError,UnicodeError,RecursionError):raise DiagnosticError('INVALID_JSON') from None


def _role(value):
    if isinstance(value,str):return value if value in ROLES else 'other_string'
    return kind(value)


def memory_shape(item, project_keys):
    """Return fixed categories only; never return path pieces, stems or key values."""
    path=item.get('path');scope=item.get('scope')
    scope_value=('missing' if 'scope' not in item else scope if scope in ('project','global')
                 else 'other_string' if isinstance(scope,str) else kind(scope))
    if not isinstance(path,str):
        return dict(path_layout_counts='non_string',path_root_counts='non_string',
                    path_suffix_counts='non_string',path_segment_counts='zero',
                    project_key_relation_counts='non_string',scope_value_counts=scope_value)
    segments=[p for p in path.replace('\\','/').split('/') if p]
    stem=PurePosixPath(segments[-1]).stem if segments else ''
    segment_match=any(p in project_keys for p in segments)
    stem_match=bool(stem and stem in project_keys)
    relation=('no_legacy_keys' if not project_keys else 'both_matches' if segment_match and stem_match
              else 'path_segment_match' if segment_match else 'path_stem_match' if stem_match else 'no_match')
    root=('empty' if not path else 'unc' if path.startswith(('\\\\','//')) else
          'windows_drive' if re.match(r'^[A-Za-z]:',path) else 'posix_absolute' if path.startswith('/') else 'relative')
    suffix=PurePosixPath(segments[-1]).suffix.lower() if segments else ''
    extension={'.md':'markdown','.txt':'text_file','.json':'json_file'}.get(suffix,'other_suffix' if suffix else 'no_suffix')
    first=segments[0] if segments else ''
    layout=('empty' if not path else 'windows_path' if '\\' in path or root in ('windows_drive','unc') else
            'project_markdown' if re.fullmatch(r'/?projects/[^/]+/.+\.md',path) else
            'projects_other' if first=='projects' else 'memories_prefix' if first=='memories' else
            'conversations_prefix' if first=='conversations' else
            'root_markdown' if len(segments)==1 and suffix=='.md' else
            'other_markdown' if suffix=='.md' else 'other_path')
    return dict(path_layout_counts=layout,path_root_counts=root,path_suffix_counts=extension,
                path_segment_counts=('zero','one','two','three')[len(segments)] if len(segments)<4 else 'four_or_more',
                project_key_relation_counts=relation,scope_value_counts=scope_value)


class Scanner:
    def __init__(self, provider, input_kind):
        self.provider=provider;self.total=0;self.entries=0;self.local_details=[]
        self.report=dict(tool='MultiChat_Backup_Diagnostics',tool_version=VERSION,report_format=REPORT_FORMAT,
            privacy='structure_only_no_original_text_ids_paths_or_unknown_values',
            scope='structural_not_full_import',provider=provider,input_kind=input_kind,
            limits=dict(json_bytes=MAX_JSON,total_bytes=MAX_TOTAL,entries=MAX_ENTRIES,files=MAX_FILES,depth=MAX_DEPTH),
            counts=dict(files_examined=0,json_bytes_read=0,issues=0),sections=[],issue_counts={},issues=[])

    def issue(self,code,file_number=0,conversation_number=0,message_number=0):
        if code not in CODES:code='INTERNAL_DIAGNOSTIC_ERROR'
        r=self.report;r['counts']['issues']+=1;r['issue_counts'][code]=r['issue_counts'].get(code,0)+1
        if len(r['issues'])<MAX_ISSUES:
            r['issues'].append(dict(code=code,file_number=file_number,conversation_number=conversation_number,message_number=message_number))

    def document(self,raw,hint):
        if self.report['counts']['files_examined']>=MAX_FILES:raise DiagnosticError('FILE_LIMIT_REACHED')
        self.report['counts']['files_examined']+=1;n=self.report['counts']['files_examined']
        self.report['counts']['json_bytes_read']+=len(raw)
        try:obj=json_data(raw)
        except DiagnosticError as error:self.issue(str(error),n);return
        section=dict(file_number=n,root_type=kind(obj))
        self.report['sections'].append(section)
        if self.provider=='grok':self.grok(obj,section)
        else:self.claude(obj,section,hint)

    def claude(self,obj,s,hint):
        n=s['file_number'];rows=obj if isinstance(obj,list) else [obj]
        # File selection supplies semantic context, including empty collections.
        # Check it before heuristics so [] is not misclassified as conversations.
        if hint=='claude_projects':
            s.update(kind='claude_projects',records=len(rows),record_types=dict(Counter(kind(x) for x in rows)),
                     known_fields=fields(rows,PROJECT_FIELDS))
            documents=[];doc_types=Counter()
            for row in rows:
                if not isinstance(row,dict):
                    self.issue('INVALID_CLAUDE_PROJECTS',n);continue
                docs=row.get('docs');doc_types[kind(docs)]+=1
                if not isinstance(row.get('uuid'),str) or not row['uuid'].strip() or not isinstance(docs,list):
                    self.issue('INVALID_CLAUDE_PROJECTS',n)
                if isinstance(docs,list):
                    documents.extend(docs)
                    if any(not isinstance(d,dict) for d in docs):self.issue('INVALID_CLAUDE_PROJECTS',n)
            s.update(documents=len(documents),document_list_types=dict(doc_types),
                     document_types=dict(Counter(kind(d) for d in documents)),document_fields=fields(documents,DOCUMENT_FIELDS))
            try:B.project_rows(obj);s['compatibility']='supported_structure'
            except Exception:s['compatibility']='rejected_structure';self.issue('INVALID_CLAUDE_PROJECTS',n)
            return
        memory=hint=='claude_memories' or any(isinstance(x,dict) and any(k in x for k in MEMORY_FIELDS[:3]) for x in rows)
        if memory:
            s.update(kind='claude_memories',records=len(rows),record_types=dict(Counter(kind(x) for x in rows)),known_fields=fields(rows,MEMORY_FIELDS))
            s['legacy']=dict(conversations_memory_types={},project_memories_types={},project_values=0,project_value_types={})
            s['memory_structure']={key:{} for key in SHAPE_KEYS}
            legacy=False;modern=0;path_types=Counter();content_types=Counter();scopes=Counter()
            for row in rows:
                if not isinstance(row,dict):continue
                for key in ('conversations_memory','project_memories'):
                    if key in row:
                        legacy=True;c=s['legacy'][key+'_types'];t=kind(row[key]);c[t]=c.get(t,0)+1
                projects=row.get('project_memories')
                if isinstance(projects,dict):
                    s['legacy']['project_values']+=len(projects)
                    c=s['legacy']['project_value_types']
                    for value in projects.values():t=kind(value);c[t]=c.get(t,0)+1
                if 'memory_files' in row:
                    if not isinstance(row['memory_files'],list):self.issue('INVALID_MEMORY_FILE_LIST',n);continue
                    modern+=len(row['memory_files'])
                    for item in row['memory_files']:
                        if not isinstance(item,dict):
                            scopes['non_object']+=1;self.issue('INVALID_MEMORY_RECORD',n);continue
                        details=s['memory_structure']
                        for field,types in fields([item],MEMORY_RECORD_FIELDS).items():
                            dest=details['record_fields'].setdefault(field,{})
                            for value,count in types.items():dest[value]=dest.get(value,0)+count
                        for key,value in memory_shape(item,set(projects) if isinstance(projects,dict) else set()).items():
                            dest=details[key];dest[value]=dest.get(value,0)+1
                        path=item.get('path');path_types[kind(path)]+=1;content_types[kind(item.get('content'))]+=1
                        if (not isinstance(path,str) or not path or '\\' in path or '\x00' in path
                                or '..' in PurePosixPath(path).parts):self.issue('INVALID_MEMORY_PATH',n)
                        classified=isinstance(path,str) and (path=='/profile.md' or re.fullmatch(r'/(areas|people|topics)/[^/]+\.md',path))
                        scope='project' if isinstance(path,str) and re.fullmatch(r'/?projects/[^/]+/.+\.md',path) else 'global' if item.get('scope')=='global' or ('scope' not in item and classified) else 'unknown'
                        scopes[scope]+=1
                        if scope=='unknown':self.issue('UNKNOWN_CLAUDE_MEMORY_SCOPE',n)
            s.update(memory_files=modern,path_types=dict(path_types),content_types=dict(content_types),scope_counts=dict(scopes))
            try:B._memory_rows(obj);s['compatibility']='supported_structure'
            except Exception:s['compatibility']='rejected_structure';self.issue('UNSUPPORTED_CLAUDE_MEMORY',n)
        elif isinstance(obj,list) and (hint=='claude_conversations' or all(isinstance(x,dict) and 'chat_messages' in x for x in obj)):
            s.update(kind='claude_conversations',conversations=len(obj),known_fields=fields(obj,CONV_FIELDS))
            messages=0;types=Counter();roles=Counter()
            for ci,c in enumerate(obj,1):
                if not isinstance(c,dict) or not isinstance(c.get('chat_messages'),list):self.issue('INVALID_CLAUDE_MESSAGES',n,ci);continue
                messages+=len(c['chat_messages'])
                for message in c['chat_messages']:
                    if isinstance(message,dict):
                        roles[_role(message.get('sender'))]+=1
                        for block in message.get('content',[]) if isinstance(message.get('content'),list) else []:
                            if isinstance(block,dict):
                                value=block.get('type');types[value if isinstance(value,str) and value in {'text','thinking','tool_use','tool_result','injected_prompt_block','image','document'} else 'other']+=1
            s.update(messages=messages,role_counts=dict(roles),block_type_counts=dict(types))
            s['content_analysis']=C.analyze(obj,n,self.issue,self.local_details)
        else:s['kind']='claude_unknown';self.issue('UNSUPPORTED_CLAUDE_JSON',n)

    def grok(self,obj,s):
        n=s['file_number'];s['kind']='grok_backend'
        if not isinstance(obj,dict) or not isinstance(obj.get('conversations'),list):self.issue('UNSUPPORTED_GROK_ROOT',n);return
        rows=obj['conversations'];s.update(conversations=len(rows),known_fields=fields(rows,GROK_FIELDS))
        messages=0;roles=Counter();body_types=Counter();response_fields={}
        for ci,row in enumerate(rows,1):
            if not isinstance(row,dict) or not isinstance(row.get('conversation'),dict):self.issue('INVALID_GROK_CONVERSATION',n,ci);continue
            if not isinstance(row.get('responses'),list):self.issue('INVALID_GROK_RESPONSES',n,ci);continue
            messages+=len(row['responses'])
            for mi,item in enumerate(row['responses'],1):
                if not isinstance(item,dict) or not isinstance(item.get('response'),dict):self.issue('INVALID_GROK_RESPONSE',n,ci,mi);continue
                message=item['response'];value=message.get('sender');roles[_role(value)]+=1;body_types[kind(message.get('message'))]+=1
                if not isinstance(value,str) or value not in ('human','ASSISTANT','assistant'):self.issue('UNKNOWN_GROK_SENDER',n,ci,mi)
                for key,counts in fields([message],MSG_FIELDS).items():
                    target=response_fields.setdefault(key,{})
                    for t,count in counts.items():target[t]=target.get(t,0)+count
        s.update(messages=messages,role_counts=dict(roles),body_types=dict(body_types),response_fields=response_fields)

    def read(self,read,size,hint):
        if size>MAX_JSON:raise DiagnosticError('FILE_TOO_LARGE')
        if self.total+size>MAX_TOTAL:raise DiagnosticError('TOTAL_LIMIT_REACHED')
        self.total+=size;raw=read(MAX_JSON+1)
        if len(raw)>MAX_JSON:raise DiagnosticError('FILE_TOO_LARGE')
        self.document(raw,hint)

    def file(self,path,explicit=False,hint=None):
        if linked(path):raise DiagnosticError('INPUT_LINK_REFUSED')
        if path.suffix.lower()=='.zip':
            try:
                with zipfile.ZipFile(path) as z:
                    for entry in z.infolist():
                        self.entries+=1
                        if self.entries>MAX_ENTRIES:raise DiagnosticError('ENTRY_LIMIT_REACHED')
                        if entry.is_dir():continue
                        name=entry.filename.replace('\\','/');hint=select(name,self.provider)
                        if not hint:continue
                        parts=PurePosixPath(name).parts
                        if name.startswith('/') or any(p in ('.','..') or ':' in p for p in parts) or stat.S_ISLNK(entry.external_attr>>16):raise DiagnosticError('ZIP_LAYOUT_REFUSED')
                        with z.open(entry) as member:self.read(member.read,entry.file_size,hint)
            except (zipfile.BadZipFile,RuntimeError,NotImplementedError,EOFError):raise DiagnosticError('INVALID_ZIP') from None
        elif path.suffix.lower()=='.json':
            with path.open('rb') as f:self.read(f.read,path.stat().st_size,hint or select(path.as_posix(),self.provider) or ('grok_backend' if self.provider=='grok' else 'claude_unknown'))
        elif explicit:raise DiagnosticError('INPUT_KIND_UNSUPPORTED')

    def folder(self,path,depth=0):
        with os.scandir(path) as iterator:
            for entry in iterator:
                self.entries+=1
                if self.entries>MAX_ENTRIES:raise DiagnosticError('ENTRY_LIMIT_REACHED')
                child=Path(entry.path)
                if linked(child):continue
                if entry.is_dir(follow_symlinks=False):
                    if depth<MAX_DEPTH:self.folder(child,depth+1)
                    else:self.issue('DEPTH_LIMIT_REACHED')
                elif entry.is_file(follow_symlinks=False) and (child.suffix.lower()=='.zip' or select(child.as_posix(),self.provider)):
                    try:self.file(child,hint=select(child.as_posix(),self.provider))
                    except DiagnosticError as error:self.issue(str(error))


def select(name,provider):
    name=name.replace('\\','/');parts=PurePosixPath(name).parts;leaf=parts[-1] if parts else ''
    if provider=='grok':return 'grok_backend' if leaf=='prod-grok-backend.json' else None
    if leaf=='memories.json' or re.fullmatch(r'memories-\d+\.json',leaf) or (len(parts)>1 and parts[-2]=='memories' and leaf.endswith('.json')):return 'claude_memories'
    if leaf=='conversations.json' or re.fullmatch(r'conversations-\d+\.json',leaf):return 'claude_conversations'
    if leaf=='projects.json' or (len(parts)>1 and parts[-2]=='projects' and leaf.endswith('.json')) or re.fullmatch(r'projects-\d+\.json',leaf):return 'claude_projects'
    return None


def diagnose(path,provider,local_details=None):
    if provider not in ('claude','grok'):raise ValueError('Choose Claude or Grok')
    scanner=Scanner(provider,'unknown')
    try:
        source=local_input(path)
        scanner.report['input_kind']='folder' if source.is_dir() else 'zip' if source.suffix.lower()=='.zip' else 'json'
        if source.is_dir():scanner.folder(source)
        else:scanner.file(source,True)
    except DiagnosticError as error:scanner.issue(str(error))
    except (OSError,ValueError,RecursionError):scanner.issue('INPUT_UNREADABLE')
    except Exception:scanner.issue('INTERNAL_DIAGNOSTIC_ERROR')
    if not scanner.report['counts']['files_examined']:scanner.issue('NO_RELEVANT_JSON')
    if provider=='grok' and sum(s.get('kind')=='grok_backend' for s in scanner.report['sections'])>1:scanner.issue('MULTIPLE_GROK_BACKENDS')
    if provider=='claude':
        sections=scanner.report['sections'];analyses=[s['content_analysis'] for s in sections if 'content_analysis' in s]
        def stage(name):
            rows=[s for s in sections if s.get('kind')==name]
            return 'not_examined' if not rows else 'rejected_structure' if any(s.get('compatibility')=='rejected_structure' for s in rows) else 'supported_structure'
        incomplete=any(c in scanner.report['issue_counts'] for c in ('INPUT_UNREADABLE','INVALID_JSON','INVALID_ZIP','JSON_DUPLICATE_KEYS','NO_RELEVANT_JSON','TOTAL_LIMIT_REACHED','FILE_TOO_LARGE','ENTRY_LIMIT_REACHED','FILE_LIMIT_REACHED','DEPTH_LIMIT_REACHED','INPUT_LINK_REFUSED','ZIP_LAYOUT_REFUSED','INPUT_REMOTE_REFUSED','INTERNAL_DIAGNOSTIC_ERROR'))
        content='not_examined' if not analyses else 'incomplete' if any(a['normalization_errors'] or a['selection_counts'].get('unavailable') for a in analyses) or 'INVALID_CLAUDE_MESSAGES' in scanner.report['issue_counts'] else 'blocked_by_unknown' if any(a['blocking_unknown'] for a in analyses) else 'supported_structure'
        scanner.report['claude_checks']=dict(baseline_build=B.BUILD_ID,read_status='incomplete' if incomplete else 'read_completed',
            projects=stage('claude_projects'),memories=stage('claude_memories'),content=content,
            blocking_unknown=sum(a['blocking_unknown'] for a in analyses),unknown_branch=sum(a['unknown_branch'] for a in analyses),
            unknown_unclassified=sum(a['unknown_unclassified'] for a in analyses))
    scanner.report['status']='concerns_found' if scanner.report['counts']['issues'] else 'structure_checked'
    audit_report(scanner.report)
    if local_details is not None:local_details.extend(scanner.local_details)
    return scanner.report


# Both keys and string values are audited against constants. No input-derived
# field name, filename, value, exception or ID can accidentally enter a report.
SAFE_KEYS=set(('tool','tool_version','report_format','privacy','scope','provider','input_kind','limits','counts','sections','issue_counts','issues','status',
 'json_bytes','total_bytes','entries','files','depth','files_examined','json_bytes_read','file_number','root_type','kind','records','record_types','known_fields','legacy',
 'conversations_memory_types','project_memories_types','project_values','project_value_types','path_types','content_types','scope_counts','conversations','messages',
 'role_counts','block_type_counts','body_types','response_fields','code','conversation_number','message_number','memory_structure',
 'documents','document_list_types','document_types','document_fields','compatibility','content_analysis',
 'baseline_build','selection_counts','selected','fallback_all','unavailable','messages_main','messages_branch','messages_unclassified',
 'unknown_all','unknown_main','unknown_branch','unknown_unclassified','unlisted_unknown_blocks','groups','normalization_errors','blocking_unknown',
 'group_number','type_kind','all','main','branch','unclassified','other_field_types','positions','block_number','chain',
 'claude_checks','read_status','projects','memories','content')) | set(MEMORY_FIELDS+MEMORY_RECORD_FIELDS+CONV_FIELDS+PROJECT_FIELDS+DOCUMENT_FIELDS+GROK_FIELDS+MSG_FIELDS+SHAPE_KEYS+C.FIELDS) | set(SHAPE_LABELS) | set(ROLES) | set(CODES) | set(('null','boolean','string','array','object','number','other_string','other','non_object','global','project','unknown','text','thinking','tool_use','tool_result','injected_prompt_block','image','document'))
SAFE_VALUES=set(('MultiChat_Backup_Diagnostics',VERSION,'structure_only_no_original_text_ids_paths_or_unknown_values','structural_not_full_import',
 'claude','grok','unknown','folder','zip','json','null','boolean','string','array','object','number','claude_memories','claude_conversations','claude_projects','claude_unknown','grok_backend','structure_checked','concerns_found',
 'supported_structure','rejected_structure','main','branch','unclassified','not_examined','incomplete','blocked_by_unknown','read_completed',B.BUILD_ID)) | set(CODES)


def audit_report(value):
    if isinstance(value,dict):
        for key,item in value.items():
            if key not in SAFE_KEYS:raise ValueError('Report schema refused')
            audit_report(item)
    elif isinstance(value,list):
        for item in value:audit_report(item)
    elif isinstance(value,str):
        if value not in SAFE_VALUES:raise ValueError('Report value refused')
    elif type(value) is not int or value<0:raise ValueError('Report value refused')


def report_text(report):
    audit_report(report)
    return json.dumps(report,ensure_ascii=False,indent=2)+'\n'


def save_report(report,target,source):
    target=Path(os.path.normpath(os.path.abspath(target)));source=Path(os.path.normpath(os.path.abspath(source)))
    if target.suffix.lower()!='.json':raise ValueError('Use JSON report filename')
    # Validate only explicit output ancestors; never follow an output reparse point.
    local_input(target.parent)
    if source.is_dir() and target.is_relative_to(source):raise ValueError('Save outside selected backup folder')
    if target==source:raise ValueError('Do not replace source')
    payload=report_text(report)
    with target.open('x',encoding='utf-8',newline='\n') as f:f.write(payload)

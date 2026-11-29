"""Ephemeral import evidence from the active engine; default output is audited data.

No backup values or exception strings enter the shareable object. Exact type and
field names live only in a separate local view and user-reviewed sidecar.
"""
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import tempfile
from itertools import islice

import compat_report_audit as audit

SOFTWARE_VERSION='1.7.4'
SOFTWARE_BUILD='20261129-174'
DIAGNOSTIC_VERSION = '1.5.6-diagnostic'
DIAGNOSTIC_BUILD = '20261120-t743-evidence-02'
MAX_MESSAGES=100000
MAX_BLOCKS=200000
_CURRENT=ContextVar('import_report_observer',default=None)
_UNOBSERVED=object()


def current():
    return _CURRENT.get()


@contextmanager
def bind(observer):
    token=_CURRENT.set(observer)
    try:yield observer
    finally:_CURRENT.reset(token)


def event(method,*args,**kwargs):
    observer=current()
    if observer is not None:
        try:getattr(observer,method)(*args,**kwargs)
        except Exception:
            observer.incomplete=True


def json_type(value):
    if value is None:return 'null'
    if type(value) is bool:return 'boolean'
    if type(value) in (int,float):return 'number'
    if isinstance(value,str):return 'string'
    if isinstance(value,list):return 'array'
    return 'object'


def _file_hash(path):
    path=Path(path)
    if not path.exists():return None
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def machine_version(value):
    match = re.fullmatch(r'(\d+\.\d+(?:\.\d+)?)测试版', value)
    if not match:
        return value
    version = match[1]
    return version + ('.0' if version.count('.') == 1 else '') + '-test'


class Collector:
    def __init__(self,snapshot,version=SOFTWARE_VERSION,build=SOFTWARE_BUILD,*,is_fixture=False,diagnostic_only=False):
        expected = (DIAGNOSTIC_VERSION, DIAGNOSTIC_BUILD) if diagnostic_only else (SOFTWARE_VERSION, SOFTWARE_BUILD)
        audit.require((machine_version(version), build) == expected)
        self.software=dict(version=expected[0],build=expected[1])
        self.is_fixture=is_fixture
        self.set_snapshot(snapshot)
        self.tx=dict(state='not_started',accounts='unchanged',master='unchanged',md='unchanged',
                     attachments='unchanged',operation_log='not_attempted',report_save='not_attempted')
        self.primary_path=None;self.primary_before=None;self.primary_saved=False
        self.artifacts={};self.md_started=False;self.md_saved=False;self.commit_started=False
        self.source_baseline={}
        self.start_scan()

    def set_snapshot(self,snapshot):
        self.snapshot=snapshot
        description=snapshot.describe()
        self.trusted=dict(software=copy.deepcopy(self.software),engine={k:description[k] for k in ('version','digest')},
                         rules=[{k:r[k] for k in ('provider','origin','package_id','version','digest')} for r in description['rules']])

    def start_scan(self,folders=None):
        self.phase='identify';self.failure=None;self.issues=[];self.omitted=0;self.truncated=False
        self.incomplete=False;self.limited=False;self.files={};self.raw_locations={};self.groups={};self.local=[]
        self.started=False
        self.folder_providers={};self.expected=None;self.done=set();self.roots=[];self.conversation_serial=0
        self.last_input=None
        self.rejection = {}
        self.counts=dict(conversations=None,messages={k:None for k in ('tree','selected','branch','unclassified')},
            blocks={k:None for k in ('selected_unknown','branch_unknown','unclassified_unknown','known_metadata')},
            projects=None,documents=None,memories=None,assets=None,duplicate_copies=None,skipped_files=None)
        if 'gemini' in {r['provider'] for r in self.trusted['rules']}:self.counts['gemini']=None
        self.blocks_seen=0;self.messages_seen=0
        if folders is not None:self.bind_inputs(folders)

    def bind_inputs(self,folders):
        self.expected={str(Path(p).resolve()) for p in folders};self.roots=[Path(p) for p in self.expected]

    def source_identity(self,value):
        self.source_baseline=copy.deepcopy(value)

    def stage(self,value):
        if value in audit.STAGES:self.phase=value
        if value in ('read','decompress','normalize','chain','supplements'):self.started=True

    def file_read(self,key):
        key=str(key)
        if key not in self.files:self.files[key]=len(self.files)+1
        self.last_input=self.files[key]

    def raw_rows(self,rows):
        self.counts['conversations']=(self.counts['conversations'] or 0)+len(rows)
        for index,row in enumerate(rows,1):
            self.raw_locations[id(row)]=(getattr(self,'last_input',None),index)

    def provider(self,folder,provider):
        key=str(Path(folder).resolve());old=self.folder_providers.get(key)
        self.folder_providers[key]=provider if old is None or old==provider else 'unknown'

    def input_started(self,folder):
        self.started=True
        self.active_folder=str(Path(folder).resolve())
        self.folder_providers.setdefault(self.active_folder,None)

    def mark_supplement(self):
        if hasattr(self,'active_folder'):self.provider(self.active_folder,'claude')

    def assets(self,count):
        self.counts['assets']=(self.counts['assets'] or 0)+count

    def gemini_file_counts(self,value):
        audit.obj(value,' '.join(sorted(audit.GEMINI_FILE_COUNTS)))
        for count in value.values():audit.number(count,False)
        old=self.counts.get('gemini_files') or {k:0 for k in audit.GEMINI_FILE_COUNTS}
        self.counts['gemini_files']={k:old[k]+value[k] for k in old}

    def gemini_counts(self,value):
        audit.obj(value, ' '.join(sorted(audit.GEMINI_ACTIVITY_COUNTS)))
        for count in value.values():audit.number(count,False)
        current=self.counts.get('gemini') or {k:0 for k in audit.GEMINI_ACTIVITY_COUNTS}
        self.counts['gemini']={k:current[k]+value[k] for k in current}
        self.counts['conversations']=(self.counts['conversations'] or 0)+value['raw_ids']
        # Flat activities have no exported message tree/branch evidence.
        self.counts['messages']={k:None for k in ('tree','selected','branch','unclassified')}

    def supplements(self,folder,value):
        for key in ('projects','memories'):
            self.counts[key]=(self.counts[key] or 0)+len(value[key])
        self.counts['documents']=(self.counts['documents'] or 0)+sum(len(p['docs']) for p in value['projects'])
        if value['projects'] or value['memories']:self.provider(folder,'claude')
        self.done.add(str(Path(folder).resolve()))

    def batch_result(self,folder,rows,stats):
        sources={r.get('source') for r in rows}
        if len(sources)==1:self.provider(folder,next(iter(sources)))
        self.counts['skipped_files']=(self.counts['skipped_files'] or 0)+sum(v for k,v in stats.items() if k.startswith('skip:'))
        if 'grok.assets.total' in stats:
            self.counts['assets']=(self.counts['assets'] or 0)+stats['grok.assets.total']
        if not rows and getattr(rows,'source',None)!='gemini':
            for group in ('messages','blocks'):
                for key in self.counts[group]:
                    if self.counts[group][key] is None:self.counts[group][key]=0

    def _inc(self,group,key,value=1):
        self.counts[group][key]=(self.counts[group][key] or 0)+value

    def issue(self,code,provider='unknown',location=None,block=None,type_name=None):
        audit.require(code in audit.CODES)
        if len(self.issues)>=100:
            self.omitted+=1;self.truncated=True;return
        location=location or dict(input=None,conversation=None,message=None,block=None,scope='input')
        group=None;shape=[];fields=[]
        if isinstance(block,dict):
            name=type_name if isinstance(type_name,str) else None
            key=(provider,name if name is not None else json_type(type_name))
            if key not in self.groups:self.groups[key]=len(self.groups)+1
            group=self.groups[key]
            for i,(field,value) in enumerate(islice(block.items(),32)):
                if i<16:shape.append(dict(field='field_'+str(i+1),json_type=json_type(value)))
                if i<32:fields.append(dict(name=str(field)[:128],json_type=json_type(value)))
            if len(block)>16:self.truncated=True
            self.local.append(dict(issue_index=len(self.issues)+1,type_name=(name or json_type(type_name))[:128],
                                   fields=fields,names_truncated=(name is not None and len(name)>128)
                                       or len(block)>32 or any(len(str(k))>128 for k in block)))
        self.issues.append(dict(code=code,provider=provider,location=location,type_group=group,shape=shape,occurrences=1))

    def problem(self,code,stage=None,provider='unknown'):
        self.failure=code if code in audit.CODES else 'INPUT_INVALID'
        if stage:self.stage(stage)
        if len(self.issues)>=100:
            self.issues.pop();self.local=[r for r in self.local if r['issue_index']!=100]
            self.omitted+=1;self.truncated=True
        self.issue(self.failure,provider)

    def failed(self,error,default='INPUT_INVALID',stage=None):
        reason = getattr(error, 'report_reason', None)
        if reason in audit.REJECTION_REASONS:
            path = getattr(error, 'report_input', None)
            if path is None and self.files:
                path = next(reversed(self.files))
            self.rejection = dict(reason=reason, path=path)
        code=getattr(error,'code',None)
        mapping={'SOURCE_LINKED':'INPUT_INVALID','SOURCE_RESOURCE_LIMIT':'RESOURCE_LIMIT',
                 'RULE_PLAN_EXPIRED':'RULE_CHANGED','RULE_BUSY':'RULE_BUSY'}
        if code in mapping:code=mapping[code]
        if code not in audit.CODES:code=getattr(error,'report_code',None)
        if code not in audit.CODES:
            if isinstance(error,OSError):code='COMMIT_FAILED' if self.commit_started else 'READ_ERROR'
            elif self.failure is not None:return
            else:code=default
        if code in ('SOURCE_CHANGED','RULE_CHANGED'):
            roots=list(self.roots);self.start_scan(roots)
        self.problem(code,getattr(error,'report_stage',None) or stage or self.phase)

    def observe(self,provider,original,mapped,normalized,asset_map=None):
        """Use the same fixed chain/cleaner operations, with separate counters."""
        import core
        input_no,conversation=self.raw_locations.get(id(original),(getattr(self,'last_input',None),self.conversation_serial+1))
        self.conversation_serial+=1
        if self.counts['conversations'] is None:self.counts['conversations']=1
        rule=self.snapshot.rule(provider)
        if self.expected is not None and len(self.expected)==1:self.provider(next(iter(self.expected)),provider)
        with bind(None):
            try:
                if provider=='claude':
                    nodes=mapped.get('chat_messages') or []
                    selected=core._build_main_chain(nodes);path=selected
                elif provider in ('gpt','deepseek'):
                    mapping=mapped.get('mapping') or {}
                    nodes=[n for n in mapping.values() if n and n.get('message')]
                    path=(core._gpt_main_chain(mapping,mapped.get('current_node')) if provider=='gpt' else core._ds_selected_chain(mapped))
                    selected=[n for n in path if n.get('message') and (provider!='gpt' or
                        (n['message'].get('metadata') or {}).get('is_visually_hidden_from_conversation') is not True)]
                else:
                    nodes=mapped.get('responses') or [];path=[];selected=[]
                audit.require(isinstance(nodes,list) and all(isinstance(n,dict) for n in nodes))
            except Exception:
                self.incomplete=True
                nodes=(mapped.get('chat_messages') or []) if provider=='claude' else []
                if isinstance(nodes,list):
                    self._inc('messages','tree',len(nodes));self._inc('messages','unclassified',len(nodes))
                    self._inc('messages','selected',0);self._inc('messages','branch',0)
                return
            selected_ids={id(n) for n in selected};path_ids={id(n) for n in path}
            for key in self.counts['messages']:self._inc('messages',key,0)
            for key in self.counts['blocks']:self._inc('blocks',key,0)
            self._inc('messages','tree',len(nodes))
            for number,node in enumerate(nodes,1):
                scope=('unclassified' if provider=='grok' or (id(node) in path_ids and id(node) not in selected_ids)
                       else 'selected' if id(node) in selected_ids else 'branch')
                self._inc('messages',scope)
                self.messages_seen+=1
                if self.messages_seen>MAX_MESSAGES:self.limited=True;continue
                if provider=='claude':
                    blocks=node.get('content') or []
                elif provider=='deepseek':
                    blocks=(node.get('message') or {}).get('fragments') or []
                elif provider=='gpt':
                    content=(node.get('message') or {}).get('content') or {}
                    blocks=([p for p in content.get('parts',[]) if isinstance(p,dict)]
                            if content.get('content_type')=='multimodal_text' else [content])
                else:
                    import grok_import
                    message=node.get('response') or {}
                    if grok_import._sender(message.get('sender'),rule) is None:
                        self.issue('INPUT_INVALID',provider,dict(input=input_no,conversation=conversation,
                            message=number,block=None,scope='unclassified'),message,message.get('sender'))
                    continue
                if not isinstance(blocks,list):self.incomplete=True;continue
                for block_no,block in enumerate(blocks,1):
                    self.blocks_seen+=1
                    if self.blocks_seen>MAX_BLOCKS:self.limited=True;continue
                    if not isinstance(block,dict):self.incomplete=True;continue
                    counts=Counter()
                    try:
                        if provider=='claude':core._clean_message_v1(dict(content=[block]),counts,rule)
                        elif provider=='deepseek':core._ds_clean_message(dict(message=dict(fragments=[block])),counts)
                        else:
                            kind=((node.get('message') or {}).get('content') or {}).get('content_type')
                            content=(dict(content_type='multimodal_text',parts=[block]) if kind=='multimodal_text' else block)
                            core._gpt_clean_message(dict(message=dict(content=content)),counts,asset_map or {},'')
                    except Exception:
                        self.incomplete=True
                        self.issue('INPUT_INVALID',provider,dict(input=input_no,conversation=conversation,
                            message=number,block=block_no,scope=scope),block,
                            block.get('type' if provider!='gpt' else 'content_type'))
                        continue
                    metadata=sum(v for k,v in counts.items() if k.startswith('metadata:'))
                    unknown=sum(core.unknown_blocks(counts).values())
                    self._inc('blocks','known_metadata',metadata)
                    self._inc('blocks',scope+'_unknown',unknown)
                    if unknown:
                        location=dict(input=input_no,conversation=conversation,message=number,block=block_no,scope=scope)
                        self.issue('UNKNOWN_CONTENT',provider,location,block,block.get('type' if provider!='gpt' else 'content_type'))

    def before_artifact(self,path):
        self.commit_started=True;self.phase='commit'
        path=Path(path)
        if path not in self.artifacts:
            try:self.artifacts[path]=_file_hash(path)
            except OSError:self.artifacts[path]=_UNOBSERVED

    def begin_commit(self):
        self.commit_started=True;self.phase='commit'

    def before_primary(self,path,accounts=True):
        self.commit_started=True;self.phase='commit';self.primary_path=Path(path)
        self.accounts_expected=accounts
        try:self.primary_before=_file_hash(path)
        except OSError:self.primary_before=_UNOBSERVED

    def primary_committed(self):
        self.primary_saved=True;self.tx.update(state='committed',master='committed',
            accounts='committed' if getattr(self,'accounts_expected',True) else 'unchanged')
        self._reconcile()

    def export_started(self):
        self.md_started=True;self.phase='auxiliary'

    def export_committed(self):
        self.md_saved=True;self.tx['md']='committed'

    def operation_logged(self,status):
        self.tx['operation_log']=status

    def _reconcile(self):
        changed=False;unknown=False
        for path,before in self.artifacts.items():
            if before is _UNOBSERVED:unknown=True;continue
            try:changed=changed or _file_hash(path)!=before
            except OSError:unknown=True
        if self.primary_saved and (changed or unknown):self.tx['attachments']='committed'
        elif unknown:self.tx['attachments']='unknown'
        elif changed:self.tx['attachments']='partial'
        if self.primary_path is not None and not self.primary_saved:
            try:
                if self.primary_before is _UNOBSERVED or _file_hash(self.primary_path)!=self.primary_before:self.tx.update(master='unknown',
                    accounts='unknown' if getattr(self,'accounts_expected',True) else 'unchanged')
            except OSError:self.tx.update(master='unknown',accounts='unknown')
        if self.md_started and not self.md_saved:self.tx['md']='unknown'

    def finish(self,result=None,error=None,operation_log=None):
        result=result or {}
        if operation_log is not None:self.tx['operation_log']=operation_log
        self._reconcile()
        provider_values=set(self.folder_providers.values())
        provider=next(iter(provider_values)) if len(provider_values)==1 and None not in provider_values else 'unknown'
        if result.get('cancelled'):
            outcome='cancelled';self.phase='cancel';self.issues=[];self.local=[];self.omitted=0;self.truncated=False
            self.issue('CANCELLED');actions=['NONE']
            if any(self.tx[k] in ('partial','unknown') for k in ('accounts','master','md','attachments')):
                outcome='recovery_required';self.tx['state']='recovery_required'
                self.problem('RECOVERY_REQUIRED','commit');actions=['CHECK_RECOVERY']
            elif self.primary_saved:
                outcome='committed';self.tx['state']='committed'
        else:
            failed=error is not None or bool(result.get('error_code'))
            if failed and self.failure is None:
                mapping={'unknownBlocks':'UNKNOWN_CONTENT','importPlatformMismatch':'INPUT_INVALID',
                         'invalidBackup':'INPUT_INVALID','noSourceDir':'READ_ERROR','downloadBusy':'RULE_BUSY'}
                if error is not None:self.failed(error,'COMMIT_FAILED' if self.commit_started else 'INPUT_INVALID')
                else:self.problem(mapping.get(result['error_code'],'COMMIT_FAILED' if self.commit_started else 'INPUT_INVALID'),
                                  'commit' if self.commit_started else 'preflight')
            unsafe=any(self.tx[k] in ('partial','unknown') for k in ('accounts','master','md','attachments'))
            if unsafe:
                self.tx['state']='recovery_required';outcome='recovery_required';self.problem('RECOVERY_REQUIRED','commit');actions=['CHECK_RECOVERY']
            elif self.primary_saved:
                outcome='committed';self.tx['state']='committed';actions=['NONE']
                if failed or result.get('operation_log_warning') or result.get('changelog_warning'):
                    self.problem('AUXILIARY_FAILED','auxiliary');actions=['CHECK_RECOVERY']
            elif failed:
                outcome='failed' if self.failure in ('READ_ERROR','RULE_BUSY','COMMIT_FAILED','AUXILIARY_FAILED') else 'rejected'
                actions=(['NEED_RULE_REVIEW','REVIEW_LOCAL_DETAILS'] if self.failure in
                         ('UNKNOWN_CONTENT','UNSUPPORTED_FORMAT','AMBIGUOUS_FORMAT','SUPPLEMENT_INVALID','CHAIN_INVALID')
                         else ['RETRY_INPUT'] if self.failure=='RULE_BUSY' else ['CHECK_SOURCE'])
            else:
                # A successful empty import still saves its archive in the real
                # flow. Missing commit evidence is deliberately not invented.
                outcome='failed';self.problem('COMMIT_FAILED','commit');actions=['CHECK_RECOVERY']
        if self.local and outcome in ('rejected','failed') and 'REVIEW_LOCAL_DETAILS' not in actions:
            actions.append('REVIEW_LOCAL_DETAILS')
        complete=self.expected is not None and self.done==self.expected and not self.incomplete and not self.limited
        status=('limited' if self.limited else 'complete' if complete else 'interrupted' if self.started or self.files or self.conversation_serial else 'not_started')
        truncated=self.truncated or self.limited
        omitted=(self.omitted if complete else None) if truncated else 0
        doc=dict(report_format=2 if 'gemini' in self.counts else 1,is_fixture=self.is_fixture,privacy='shareable',**copy.deepcopy(self.trusted),
            provider=provider,outcome=outcome,stage=self.phase,
            scan=dict(status=status,files_read=len(self.files),counts_complete=complete,
                      issues_returned=len(self.issues),issues_omitted=omitted,truncated=truncated),
            counts=copy.deepcopy(self.counts),issues=copy.deepcopy(self.issues),transaction=copy.deepcopy(self.tx),
            next_actions=actions,ai_handoff=dict(template_version=1,includes_user_selected_names=False))
        return Bundle(doc,self.trusted,self.local,self.roots)


def _markdown(data,title):
    text=data.decode('utf-8').rstrip('\n')
    fence='~'*max(3,1+max((len(s) for s in re.findall(r'~+',text)),default=0))
    result=('# '+title+'\n\n'+fence+'json\n'+text+'\n'+fence+'\n').encode('utf-8')
    audit.require(len(result)<=audit.MAX_BYTES)
    return result


def _atomic_new(path,data):
    path=Path(path);temporary=None
    audit.require(not path.is_symlink() and not path.is_junction())
    if path.exists():
        with path.open('rb') as stream:audit.require(stream.read(len(data)+1)==data)
        return
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent,prefix='.mca-report-',delete=False) as stream:
            temporary=Path(stream.name);stream.write(data);stream.flush();os.fsync(stream.fileno())
        if os.name=='nt':os.rename(temporary,path)
        else:os.link(temporary,path)
    finally:
        if temporary is not None and temporary.exists():temporary.unlink()


class Bundle:
    def __init__(self,doc,trusted,local,roots):
        self.shared_bytes=audit.audit_shared(doc,trusted)
        self.markdown_bytes=_markdown(self.shared_bytes,'MultiChat Archive import report')
        self.digest=hashlib.sha256(self.shared_bytes).hexdigest();self.token=secrets.token_hex(16)
        self._local=copy.deepcopy(local);self._roots=tuple(Path(p).resolve() for p in roots);self._review=None

    def preview(self):
        return dict(token=self.token,report=json.loads(self.shared_bytes),markdown=self.markdown_bytes.decode('utf-8'))

    def local_details(self):
        return dict(items=copy.deepcopy(self._local),privacy='local_only')

    def preview_appendix(self,items):
        audit.audit_items(items)
        details={r['issue_index']:r for r in self._local}
        for item in items:
            audit.require(item['issue_index'] in details)
            types=Counter(f['json_type'] for f in details[item['issue_index']]['fields'])
            for field in item['fields']:types[field['json_type']]-=1
            audit.require(all(n>=0 for n in types.values()))
        doc=dict(appendix_format=1,is_fixture=json.loads(self.shared_bytes)['is_fixture'],privacy='user_selected_names',
                 reviewed_by_user=False,report_digest=self.digest,items=copy.deepcopy(items))
        candidate=copy.deepcopy(doc);candidate['reviewed_by_user']=True
        audit.audit_appendix(candidate,self.digest)
        data=audit.encode(doc);token=secrets.token_hex(16)
        self._review=dict(token=token,doc=doc,data=None,confirmed=False)
        return dict(review_token=token,appendix=doc,markdown=_markdown(data,'User-selected compatibility names').decode('utf-8'),confirmed=False)

    def confirm_appendix(self,token):
        audit.require(self._review is not None and type(token) is str and secrets.compare_digest(token,self._review['token']))
        doc=copy.deepcopy(self._review['doc']);doc['reviewed_by_user']=True
        self._review['data']=audit.audit_appendix(doc,self.digest)
        self._review['confirmed']=True
        return dict(appendix_token=token,confirmed=True)

    def save(self,directory,formats=('json','markdown'),appendix_token=None):
        audit.require(type(formats) in (list,tuple) and 0<len(formats)<=4 and len(set(formats))==len(formats)
                      and all(f in ('json','markdown','appendix_json','appendix_markdown') for f in formats))
        target=Path(directory)
        audit.require(not target.is_symlink() and not target.is_junction())
        target=target.resolve(strict=True)
        audit.require(target.is_dir() and not any(target.is_relative_to(root) for root in self._roots))
        contents={'json':(self.shared_bytes,'.json'),'markdown':(self.markdown_bytes,'.md')}
        if any(f.startswith('appendix') for f in formats):
            audit.require(self._review is not None and self._review['confirmed'] and type(appendix_token) is str
                          and secrets.compare_digest(appendix_token,self._review['token']))
            data=self._review['data'];contents.update(appendix_json=(data,'-names.json'),
                appendix_markdown=(_markdown(data,'User-selected compatibility names'),'-names.md'))
        saved=[];failed=[]
        for name in formats:
            data,suffix=contents[name];path=target/('MultiChatArchive-import-report-'+self.token+suffix)
            try:_atomic_new(path,data);saved.append(dict(format=name,path=str(path)))
            except (OSError,ValueError):failed.append(dict(format=name,code='REPORT_SAVE_FAILED'))
        return dict(saved=saved,failed=failed,report_digest=self.digest)

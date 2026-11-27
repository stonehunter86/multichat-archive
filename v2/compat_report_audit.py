"""Closed schema audit for reports. Never accepts arbitrary diagnostic text."""
import json
import re

LEGACY_PROVIDERS = frozenset(('claude','gpt','deepseek','grok'))
PROVIDERS = LEGACY_PROVIDERS | {'gemini'}
GEMINI_COUNTS = frozenset(('activities','multi_id','raw_ids','operations','unclassified','communications','html_blocks'))
GEMINI_ACTIVITY_COUNTS = GEMINI_COUNTS | {'prompts', 'no_id', 'html_replies', 'without_html'}
GEMINI_FILE_COUNTS = frozenset(('references','exact','special','missing','ambiguous','unsupported','orphan','unknown_format','auxiliary_only','extension_mismatch'))
CODES = frozenset('UNSUPPORTED_FORMAT AMBIGUOUS_FORMAT INPUT_INVALID READ_ERROR ZIP_INVALID RESOURCE_LIMIT UNKNOWN_CONTENT CHAIN_INVALID SUPPLEMENT_INVALID ACCOUNT_CONFLICT SOURCE_CHANGED RULE_CHANGED COMMIT_FAILED RECOVERY_REQUIRED AUXILIARY_FAILED CANCELLED RULE_BUSY'.split())
ACTIONS = frozenset('RETRY_INPUT CHECK_SOURCE NEED_RULE_REVIEW NEED_ENGINE_UPDATE REVIEW_LOCAL_DETAILS CHECK_RECOVERY NONE'.split())
STAGES = frozenset('identify read decompress normalize chain supplements preflight commit auxiliary cancel'.split())
JSON_TYPES = frozenset(('null','boolean','number','string','array','object'))
MAX_BYTES = 2*1024*1024
REJECTION_REASONS = frozenset('JSON_INVALID MANIFEST_TOPLEVEL_INVALID MANIFEST_FILE_LIST_ABSENT MANIFEST_FILE_LIST_AMBIGUOUS MANIFEST_TOTAL_INVALID MANIFEST_NAME_INVALID MANIFEST_NAME_DUPLICATE MANIFEST_CONVERSATIONS_ABSENT MANIFEST_DECLARED_FILE_MISSING MANIFEST_UNDECLARED_SHARD INPUT_LAYOUT_AMBIGUOUS CONVERSATION_TOPLEVEL_INVALID'.split())
REJECTION_REASONS = REJECTION_REASONS | frozenset(('MANIFEST_ENTRY_INVALID', 'MANIFEST_LOGICAL_INVALID', 'MANIFEST_SIZE_MISMATCH', 'MANIFEST_SOURCE_LINKED'))


class ReportError(ValueError):
    pass


def require(ok):
    if not ok:
        raise ReportError('REPORT_INVALID')


def obj(value,keys):
    require(type(value) is dict and set(value)==set(keys.split()))


def number(value,nullable=True,minimum=0):
    require((nullable and value is None) or (type(value) is int and value>=minimum))


def sequence(value,maximum):
    require(type(value) is list and len(value)<=maximum)


def digest(value):
    require(type(value) is str and re.fullmatch(r'[0-9a-f]{64}',value) is not None)


def encode(value):
    data=(json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('utf-8')
    require(len(data)<=MAX_BYTES)
    return data


def audit_shared(doc,trusted):
    obj(doc,'report_format is_fixture privacy software engine rules provider outcome stage scan counts issues transaction next_actions ai_handoff')
    require(type(doc['report_format']) is int and doc['report_format'] in (1,2) and type(doc['is_fixture']) is bool and doc['privacy']=='shareable')
    providers=LEGACY_PROVIDERS if doc['report_format']==1 else PROVIDERS
    obj(doc['software'],'version build');obj(doc['engine'],'version digest')
    require(doc['software']==trusted['software'] and doc['engine']==trusted['engine'] and doc['rules']==trusted['rules'])
    for value in doc['software'].values():
        require(type(value) is str and re.fullmatch(r'[A-Za-z0-9_.-]{1,64}',value) is not None)
    require(type(doc['engine']['version']) is str and re.fullmatch(r'\d+\.\d+\.\d+',doc['engine']['version']) is not None)
    digest(doc['engine']['digest'])
    sequence(doc['rules'],len(providers));require(len(doc['rules'])==len(providers) and {r['provider'] for r in doc['rules']}==providers)
    for row in doc['rules']:
        obj(row,'provider origin package_id version digest')
        require(row['origin'] in ('builtin','signed'))
        require(type(row['package_id']) is str and re.fullmatch(r'[a-z0-9][a-z0-9.-]{0,63}',row['package_id']) is not None)
        require(type(row['version']) is str and re.fullmatch(r'\d+\.\d+\.\d+',row['version']) is not None);digest(row['digest'])
    require(type(doc['provider']) is str and doc['provider'] in providers|{'unknown'})
    require(doc['outcome'] in ('rejected','failed','committed','recovery_required','cancelled') and doc['stage'] in STAGES)
    scan=doc['scan'];obj(scan,'status files_read counts_complete issues_returned issues_omitted truncated')
    require(scan['status'] in ('not_started','complete','interrupted','limited') and type(scan['counts_complete']) is bool and type(scan['truncated']) is bool)
    number(scan['files_read'],False);number(scan['issues_returned'],False);number(scan['issues_omitted'])
    require(not scan['counts_complete'] or scan['status']=='complete')
    require(scan['truncated'] or scan['issues_omitted']==0)
    counts=doc['counts'];obj(counts,'conversations messages blocks projects documents memories assets duplicate_copies skipped_files'+(' gemini' if doc['report_format']==2 else '')+(' gemini_files' if doc['report_format']==2 and 'gemini_files' in counts else ''))
    if 'gemini_files' in counts:
        obj(counts['gemini_files'],' '.join(sorted(GEMINI_FILE_COUNTS)))
        for value in counts['gemini_files'].values():number(value,False)
    if doc['report_format']==2 and counts['gemini'] is not None:
        require(type(counts['gemini']) is dict and set(counts['gemini']) in (GEMINI_COUNTS, GEMINI_ACTIVITY_COUNTS))
        for value in counts['gemini'].values():number(value,False)
    for key in ('conversations','projects','documents','memories','assets','duplicate_copies','skipped_files'):
        number(counts[key])
    obj(counts['messages'],'tree selected branch unclassified')
    obj(counts['blocks'],'selected_unknown branch_unknown unclassified_unknown known_metadata')
    for value in list(counts['messages'].values())+list(counts['blocks'].values()):number(value)
    m=counts['messages']
    if all(v is not None for v in m.values()):require(m['tree']==m['selected']+m['branch']+m['unclassified'])
    sequence(doc['issues'],100);require(scan['issues_returned']==len(doc['issues']))
    for issue in doc['issues']:
        obj(issue,'code provider location type_group shape occurrences')
        require(type(issue['code']) is str and issue['code'] in CODES)
        require(type(issue['provider']) is str and issue['provider'] in providers|{'unknown'})
        obj(issue['location'],'input conversation message block scope')
        for key in ('input','conversation','message','block'):number(issue['location'][key],minimum=1)
        require(issue['location']['scope'] in ('selected','branch','unclassified','input'))
        number(issue['type_group'],minimum=1);number(issue['occurrences'],False,1);sequence(issue['shape'],16)
        for n,field in enumerate(issue['shape'],1):
            obj(field,'field json_type');require(field['field']=='field_'+str(n) and field['json_type'] in JSON_TYPES)
    tx=doc['transaction'];obj(tx,'state accounts master md attachments operation_log report_save')
    require(tx['state'] in ('not_started','committed','rolled_back','recovery_required'))
    for key in ('accounts','master','md','attachments'):
        require(tx[key] in ('unchanged','committed','rolled_back','partial','unknown'))
    for key in ('operation_log','report_save'):
        require(tx[key] in ('not_attempted','written','failed','unknown'))
    if tx['state']=='not_started':require(all(tx[k]=='unchanged' for k in ('accounts','master','md','attachments')))
    if doc['outcome']=='committed':require(tx['state']=='committed' and tx['master']=='committed')
    if doc['outcome']=='recovery_required':require(tx['state']=='recovery_required')
    if doc['outcome']=='cancelled':require(doc['stage']=='cancel' and all(i['code']=='CANCELLED' for i in doc['issues']))
    sequence(doc['next_actions'],8);require(bool(doc['next_actions']) and all(type(a) is str and a in ACTIONS for a in doc['next_actions']))
    obj(doc['ai_handoff'],'template_version includes_user_selected_names')
    require(type(doc['ai_handoff']['template_version']) is int and doc['ai_handoff']['template_version']==1
            and doc['ai_handoff']['includes_user_selected_names'] is False)
    return encode(doc)


def audit_items(items):
    sequence(items,32);seen=set()
    def name(value):
        require(type(value) is str and 0<len(value)<=128 and not any(ord(c)<32 or 127<=ord(c)<=159 for c in value))
    for item in items:
        obj(item,'issue_index type_name fields');number(item['issue_index'],False,1)
        require(item['issue_index'] not in seen);seen.add(item['issue_index']);name(item['type_name'])
        sequence(item['fields'],32)
        for field in item['fields']:
            obj(field,'name json_type');name(field['name']);require(field['json_type'] in JSON_TYPES)


def audit_appendix(doc,report_digest):
    obj(doc,'appendix_format is_fixture privacy reviewed_by_user report_digest items')
    require(type(doc['appendix_format']) is int and doc['appendix_format']==1 and type(doc['is_fixture']) is bool)
    require(doc['privacy']=='user_selected_names' and doc['reviewed_by_user'] is True and doc['report_digest']==report_digest)
    digest(doc['report_digest']);audit_items(doc['items'])
    return encode(doc)

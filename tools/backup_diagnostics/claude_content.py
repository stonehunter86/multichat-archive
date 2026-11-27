"""Bounded content diagnosis; unknown literals are confined to local-only details."""
import json
from collections import Counter
import baseline_141 as B

MAX_GROUPS=64
MAX_POSITIONS=50
MAX_FIELDS=32
MAX_LITERAL=160
KNOWN=frozenset(('text','thinking','tool_use','tool_result'))|B.CLAUDE_KNOWN_IGNORABLE
FIELDS=('type','text','thinking','name','input','content','id','tool_use_id','citations','source')

def kind(value):
    if value is None:return 'null'
    if isinstance(value,bool):return 'boolean'
    if isinstance(value,str):return 'string'
    if isinstance(value,list):return 'array'
    if isinstance(value,dict):return 'object'
    return 'number'

def selected_messages(messages):
    """Guard the original chain walker against malformed inputs or an infinite path.

    Valid traversals delegate to the exact reviewed function, including its
    root/last-child ordering and full-list fallback. A bad path is never called
    a nonblocking branch merely because selection could not be determined.
    """
    if any(not isinstance(m,dict) for m in messages):return None,'unavailable'
    try:
        by_uuid={m.get('uuid'):m for m in messages};children={};roots=[]
        for m in messages:
            parent=m.get('parent_message_uuid')
            if parent in by_uuid:children.setdefault(parent,[]).append(m)
            else:roots.append(m)
        if not roots:return B._build_main_chain(messages),'fallback_all'
        node=roots[-1];seen=set();chain=[]
        while node is not None:
            if id(node) in seen:return None,'unavailable'
            seen.add(id(node));chain.append(node)
            kids=children.get(node.get('uuid'));node=kids[-1] if kids else None
        chosen=B._build_main_chain(messages)
        return chosen,'fallback_all' if len(chain)<2 and len(messages)>1 else 'selected'
    except (TypeError,ValueError,KeyError,AttributeError):return None,'unavailable'

def literal(value):
    rendered=json.dumps(value[:MAX_LITERAL],ensure_ascii=False) if isinstance(value,str) else '<'+kind(value)+'>'
    if isinstance(value,str) and len(value)>MAX_LITERAL:rendered+='…'
    return rendered[:MAX_LITERAL]+('…' if len(rendered)>MAX_LITERAL else '')

def analyze(conversations,file_number,issue,local):
    result=dict(baseline_build=B.BUILD_ID,selection_counts={},messages_main=0,messages_branch=0,
        messages_unclassified=0,unknown_all=0,unknown_main=0,unknown_branch=0,unknown_unclassified=0,
        unlisted_unknown_blocks=0,groups=[],normalization_errors=0,blocking_unknown=0)
    groups={};locations=0
    for ci,conv in enumerate(conversations,1):
        if not isinstance(conv,dict) or not isinstance(conv.get('chat_messages'),list):continue
        messages=conv['chat_messages'];selected,mode=selected_messages(messages)
        result['selection_counts'][mode]=result['selection_counts'].get(mode,0)+1
        if selected is None:issue('CLAUDE_CHAIN_UNAVAILABLE',file_number,ci)
        main_ids={id(m) for m in selected} if selected is not None else set()
        for mi,message in enumerate(messages,1):
            chain='unclassified' if selected is None else 'main' if id(message) in main_ids else 'branch'
            result['messages_'+chain]+=1
            if not isinstance(message,dict):continue
            if chain=='main':
                try:
                    counters=Counter();B._clean_message(message,counters)
                    result['blocking_unknown']+=sum(v for k,v in counters.items() if isinstance(k,str) and k.startswith('unknown:'))
                except Exception:
                    result['normalization_errors']+=1;issue('INVALID_CLAUDE_CONTENT',file_number,ci,mi)
            content=message.get('content')
            if not isinstance(content,list):continue
            for bi,block in enumerate(content,1):
                if not isinstance(block,dict):continue
                value=block.get('type')
                if isinstance(value,str) and value in KNOWN:continue
                result['unknown_all']+=1;result['unknown_'+chain]+=1
                key=('string',value) if isinstance(value,str) else (kind(value),None)
                if key not in groups:
                    if len(groups)>=MAX_GROUPS:
                        result['unlisted_unknown_blocks']+=1;continue
                    group=dict(group_number=len(groups)+1,type_kind=kind(value),all=0,main=0,branch=0,
                        unclassified=0,known_fields={},other_field_types={},positions=[])
                    groups[key]=group;result['groups'].append(group)
                    # Never place this input-derived type label or field name in the report.
                    if len(local)<MAX_GROUPS:local.append(dict(file_number=file_number,group_number=group['group_number'],
                        type_label=literal(value),fields={},fields_truncated=False))
                group=groups[key];group['all']+=1;group[chain]+=1
                detail=next((d for d in local if d['file_number']==file_number and d['group_number']==group['group_number']),None)
                for name,v in block.items():
                    t=kind(v)
                    if name in FIELDS:
                        counter=group['known_fields'].setdefault(name,{})
                        counter[t]=counter.get(t,0)+1
                    else:
                        group['other_field_types'][t]=group['other_field_types'].get(t,0)+1
                    if detail is None:continue
                    display=literal(name)
                    if display in detail['fields'] or len(detail['fields'])<MAX_FIELDS:
                        counter=detail['fields'].setdefault(display,{})
                        counter[t]=counter.get(t,0)+1
                    else:detail['fields_truncated']=True
                if locations<MAX_POSITIONS:
                    group['positions'].append(dict(conversation_number=ci,message_number=mi,block_number=bi,chain=chain));locations+=1
    if result['blocking_unknown']:issue('UNKNOWN_CLAUDE_MAIN_BLOCK',file_number)
    if result['unknown_branch']:issue('UNKNOWN_CLAUDE_BRANCH_BLOCK',file_number)
    if result['unknown_unclassified']:issue('UNKNOWN_CLAUDE_UNCLASSIFIED_BLOCK',file_number)
    return result

def local_text(report,details):
    lines=['仅本机类型详情：不写入脱敏报告，不自动复制或上传。',
        '只显示type原值、字段名和JSON类型，不显示正文/字段值；这些名称仍可能包含私人信息。',
        '判定基准：1.4.1 / '+B.BUILD_ID,'']
    analyses={s['file_number']:s['content_analysis'] for s in report['sections'] if 'content_analysis' in s}
    if not details:lines.append('未找到可列出的未知内容块；其他结构/读取问题请查看脱敏报告。')
    if sum(len(a['groups']) for a in analyses.values())>len(details):lines.append('类型组较多，本机详情最多显示64组；其余计数见脱敏报告。')
    for d in details:
        group=next(g for g in analyses[d['file_number']]['groups'] if g['group_number']==d['group_number'])
        lines += ['文件编号 '+str(d['file_number'])+' · 未知类型组 '+str(d['group_number']),
            'type = '+d['type_label'],
            '全部 '+str(group['all'])+'；主链（纳入1.4.1解析）'+str(group['main'])+'；分支 '+str(group['branch'])+'；未能判断 '+str(group['unclassified']),
            '字段结构（只列类型，无内容）：']
        for name,types in d['fields'].items():lines.append('  '+name+' : '+', '.join(k+' × '+str(v) for k,v in sorted(types.items())))
        if d['fields_truncated']:lines.append('  字段名过多，已限制显示；脱敏报告保留聚合计数。')
        if group['positions']:lines.append('数字位置：'+json.dumps(group['positions'],ensure_ascii=False))
        lines.append('')
    return '\n'.join(lines)

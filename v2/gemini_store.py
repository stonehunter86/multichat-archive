"""Clean schema-2 Gemini conversation merge plus read-only legacy schema-3 compatibility."""
import base64
from collections import Counter, defaultdict
import copy
import hashlib
import re

import gemini_import as gi

HASH=re.compile(r'[0-9a-f]{64}\Z')
UID=re.compile(r'[0-9a-f]{32}\Z')
ACCOUNT_KEYS={'activities','conversation_ids','pending_activity_ids','non_chat_activity_ids','attachments','sources'}

def require(ok,message='invalid Gemini ledger'):
    gi.check(ok,message)

def empty_account():return dict(activities={},conversation_ids={},pending_activity_ids=[],non_chat_activity_ids=[],attachments={},sources={})

def preferred(item):
    return next(v['raw_record'] for v in item['versions'] if v['raw_sha256']==item['preferred_version'])

def current_ids(item):return sorted({uid for v in item['versions'] for uid in gi.ids(v['raw_record'])})

def is_pending(item):return item['identity_state']=='pending' or len(current_ids(item))>1

def classify_refs(row):
    uploaded={item['url'] for item in row.get('subtitles',[]) if 'url' in item}
    descriptions=[item['name'] for item in row.get('subtitles',[]) if 'url' not in item]
    has_upload=any(re.fullmatch(r'Attached \d+ files?\.',v) for v in descriptions)
    generated=any(re.fullmatch(r'\d+ generated (?:images?|videos?)\.',v) for v in descriptions)
    for ref in gi.refs(row):
        role='human' if has_upload and ref in uploaded else 'assistant' if generated and ref not in uploaded else 'unknown'
        yield ref,role

def index(account):
    links=defaultdict(list);pending=[];events=[];relations={};old=account['attachments']
    for aid,item in account['activities'].items():
        for cid in current_ids(item):links[cid].append(aid)
        row=preferred(item)
        if is_pending(item):pending.append(aid)
        if gi.category(row)!='prompt':events.append(aid)
        roles=defaultdict(set)
        for version in item['versions']:
            for ref,role in classify_refs(version['raw_record']):roles[ref].add(role)
        item['attachment_relation_ids']=[]
        for ref,role_set in sorted(roles.items()):
            known=role_set-{'unknown'}
            if len(known)==1:role_set=known
            rid=gi.digest([aid,ref]);item['attachment_relation_ids'].append(rid)
            relations[rid]=dict(activity_id=aid,reference=ref,role=next(iter(role_set)) if len(role_set)==1 else 'unknown',status='unresolved')
            if rid in old:
                for key in ('status','resolution','candidates'):
                    if key in old[rid]:relations[rid][key]=copy.deepcopy(old[rid][key])
            resolution=relations[rid].get('resolution')
            if relations[rid]['role']=='assistant' and resolution and resolution['format'] not in ('png','jpeg','gif','webp','mp4'):
                relations[rid]['role']='unknown'
    account['conversation_ids']={cid:sorted(aids) for cid,aids in sorted(links.items())}
    account['pending_activity_ids']=sorted(pending);account['non_chat_activity_ids']=sorted(events)
    account['attachments']=relations

def projection(account,account_id,old=(),version=2):
    """Core-only projection: HTML evidence is retained; conversion is a later stage."""
    existing={c['uuid']:c for c in old}
    groups={cid:[] for cid in account['conversation_ids']}
    for aid,item in account['activities'].items():
        row=preferred(item);cids=current_ids(item)
        if gi.category(row)!='prompt':continue
        key='pending/'+aid if is_pending(item) else cids[0] if len(cids)==1 else None
        if key is not None:groups.setdefault(key,[]).append((aid,item))
    result=[]
    for cid,items in sorted(groups.items()):
        items.sort(key=lambda pair:(gi.timestamp(preferred(pair[1])['time']),pair[0]))
        messages=[];times=[];names=[]
        for aid,item in items:
            row=preferred(item);when=gi.timestamp(row['time']);times.append(when)
            prompt=row['title'][len('Prompted '):]
            if prompt.strip():names.append(' '.join(prompt.split()))
            messages.append(dict(uuid=aid+'/human',sender='human',created_at=when,
                blocks=[dict(t='text',text=prompt)] if prompt else [],atts=[],
                gemini=dict(activity_id=aid,time_origin='activity',role='input')))
            if 'safeHtmlItem' in row:
                messages.append(dict(uuid=aid+'/assistant',sender='assistant',created_at=when,blocks=[],atts=[],
                    gemini=dict(activity_id=aid,time_origin='activity',reply_state='html_preserved',html_blocks=len(row['safeHtmlItem']))))
                if version==2:
                    import gemini_html
                    converted,visible=gemini_html.blocks(row)
                    messages[-1]['blocks']=converted
                    messages[-1]['gemini']['reply_state']='visible' if visible else 'no_visible_content'
            else:messages[-1]['gemini']['reply_state']='not_exported'
            import gemini_files
            for rid in item['attachment_relation_ids']:
                relation=account['attachments'][rid]
                if relation['role']=='human':
                    next(m for m in messages if m['uuid']==aid+'/human')['blocks'].append(gemini_files.block(rid,relation))
                elif relation['role']=='assistant':
                    reply=next((m for m in messages if m['uuid']==aid+'/assistant'),None)
                    if reply is None:
                        reply=dict(uuid=aid+'/assistant',sender='assistant',created_at=when,blocks=[],atts=[],gemini=dict(activity_id=aid,time_origin='activity',reply_state='media_only'))
                        messages.append(reply)
                    reply['blocks'].append(gemini_files.block(rid,relation))
                    if version==2 and reply['gemini']['reply_state']=='no_visible_content' and relation['status']=='resolved':reply['gemini']['reply_state']='media_only'
        if not times:
            linked=account['conversation_ids'].get(cid,[])
            times=[gi.timestamp(preferred(account['activities'][aid])['time']) for aid in linked]
        title=names[0][:60]+('…' if len(names[0])>60 else '') if names else 'Gemini · '+('关联待定' if cid.startswith('pending/') else '附件对话/特殊活动')
        if cid in existing:title=existing[cid]['name']
        result.append(dict(source='gemini',account_id=account_id,uuid=cid,name=title,summary='',
            created_at=min(times),updated_at=max(times),messages=messages,
            gemini=dict(projection_version=version,title_origin='generated',activity_ids=[aid for aid,_ in items],
                        kind='pending' if cid.startswith('pending/') else 'conversation',
                        related_activity_ids=account['conversation_ids'].get(cid,[]))))
        if version==2:
            import gemini_files
            metadata=result[-1]['gemini']
            metadata['unassigned_files']=[gemini_files.block(rid,account['attachments'][rid]) for aid,item in items for rid in item['attachment_relation_ids'] if account['attachments'][rid]['role']=='unknown']
            metadata['special_activities']=[dict(activity_id=aid,kind=gi.category(preferred(account['activities'][aid])),time=preferred(account['activities'][aid])['time'],description=preferred(account['activities'][aid])['title']) for aid in account['conversation_ids'].get(cid,[]) if gi.category(preferred(account['activities'][aid]))!='prompt']
    return result

def compatible(left,right):
    if gi.timestamp(left['time'])!=gi.timestamp(right['time']) or left['title']!=right['title'] or gi.ids(left)!=gi.ids(right):return False
    for key in set(left)|set(right):
        if key=='time':continue
        if key=='details':
            if sorted(left.get(key,[]),key=gi.canonical)!=sorted(right.get(key,[]),key=gi.canonical):return False
        elif key in ('attachedFiles','subtitles'):
            a={gi.canonical(x) for x in left.get(key,[])};b={gi.canonical(x) for x in right.get(key,[])}
            if not (a<=b or b<=a):return False
        elif left.get(key) and right.get(key) and left[key]!=right[key]:return False
    return True

def richer(left,right):
    # Attachment evidence is the union of all versions; prefer a reply without losing old HTML.
    for key,value in left.items():
        if not value or key in ('details','time','attachedFiles','subtitles','imageFile'):continue
        other=right.get(key)
        if key in ('attachedFiles','subtitles'):
            if not {gi.canonical(v) for v in value}<={gi.canonical(v) for v in other or []}:return False
        elif value!=other:return False
    return True

def _file_ref_key(blk):
    ref = (blk.get('gemini_reference') or {}).get('reference')
    if ref:
        return ('ref', ref)
    rid = (blk.get('gemini_reference') or {}).get('relation_id') or blk.get('asset_id')
    if rid:
        return ('rid', rid)
    return ('name', blk.get('name') or '')


def _prompt_text_of(human_msg):
    if not human_msg:
        return ''
    for blk in human_msg.get('blocks') or []:
        if blk.get('t') == 'text':
            return blk.get('text') or ''
    return ''


def _merge_file_lists(existing_files, incoming_files, attachments_dir):
    import grok_import
    merged = [copy.deepcopy(b) for b in existing_files]
    changed = False
    for inc in incoming_files:
        inc_key = _file_ref_key(inc)
        inc_ref = (inc.get('gemini_reference') or {}).get('reference')
        idx = None
        for i, old in enumerate(merged):
            if _file_ref_key(old) == inc_key or (inc_ref and old.get('name') == inc_ref):
                idx = i
                break
        if idx is None:
            merged.append(copy.deepcopy(inc))
            changed = True
            continue
        old = merged[idx]
        old_ref = old.get('gemini_reference') or {}
        inc_gref = inc.get('gemini_reference') or {}
        old_status = old_ref.get('status')
        inc_status = inc_gref.get('status')
        old_resolved = old_status == 'resolved'
        inc_resolved = inc_status == 'resolved'
        if old_resolved and inc_resolved:
            old_digest = grok_import.file_digest(old, attachments_dir)
            inc_digest = grok_import.file_digest(inc, attachments_dir)
            if old_digest and inc_digest and old_digest != inc_digest:
                gi.fail('conflicting bytes for attachment reference', 'AMBIGUOUS_FORMAT')
            # Ensure reference & digest metadata are carried forward without dropping confirmed bytes.
            if inc_ref and not old_ref.get('reference'):
                old_ref['reference'] = inc_ref
            if inc.get('sha256') and not old.get('sha256'):
                old['sha256'] = inc['sha256']
            if inc.get('bytes') and not old.get('bytes'):
                old['bytes'] = inc['bytes']
        elif old_resolved and not inc_resolved:
            if inc_ref and not old_ref.get('reference'):
                old_ref['reference'] = inc_ref
        elif not old_resolved and inc_resolved:
            merged[idx] = copy.deepcopy(inc)
            changed = True
        else:
            if inc_status and inc_status != old_status:
                old_ref['status'] = inc_status
                changed = True
            if inc_ref and not old_ref.get('reference'):
                old_ref['reference'] = inc_ref
    return merged, changed


def _extract_activities(conv):
    """Reconstruct activity entries from an existing schema-2 Gemini conversation."""
    entries = {}
    order = []
    for msg in conv.get('messages') or []:
        aid = (msg.get('gemini') or {}).get('activity_id') or (msg.get('uuid') or '').split('/', 1)[0]
        if not aid:
            continue
        if aid not in entries:
            entries[aid] = dict(human=None, assistant=None, unassigned=[])
            order.append(aid)
        if msg.get('sender') == 'human':
            entries[aid]['human'] = copy.deepcopy(msg)
        else:
            entries[aid]['assistant'] = copy.deepcopy(msg)
    orphan_unassigned = []
    for blk in (conv.get('gemini') or {}).get('unassigned_files') or []:
        gref = blk.get('gemini_reference') or {}
        aid = gref.get('activity_id')
        if aid and aid in entries:
            entries[aid]['unassigned'].append(copy.deepcopy(blk))
        else:
            matched = None
            ref = gref.get('reference') or blk.get('name')
            rid = gref.get('relation_id') or blk.get('asset_id')
            if ref and rid:
                for cand in order:
                    if gi.digest([cand, ref]) == rid:
                        matched = cand
                        break
            if matched is not None:
                entries[matched]['unassigned'].append(copy.deepcopy(blk))
            else:
                orphan_unassigned.append(copy.deepcopy(blk))
    return entries, orphan_unassigned


def _build_incoming_activity(row, aid, batch, asset_writes, encoded_state):
    import gemini_files as gf
    import gemini_html

    when = gi.timestamp(row['time'])
    prompt = row['title'][len('Prompted '):]
    human_msg = dict(
        uuid=aid + '/human',
        sender='human',
        created_at=when,
        blocks=[dict(t='text', text=prompt)] if prompt else [],
        atts=[],
        gemini=dict(activity_id=aid, time_origin='activity', role='input'),
    )
    asst_msg = None
    if 'safeHtmlItem' in row:
        converted, visible = gemini_html.blocks(row)
        asst_msg = dict(
            uuid=aid + '/assistant',
            sender='assistant',
            created_at=when,
            blocks=converted,
            atts=[],
            gemini=dict(
                activity_id=aid,
                time_origin='activity',
                reply_state='visible' if visible else 'no_visible_content',
                html_blocks=len(row['safeHtmlItem']),
            ),
        )
    else:
        human_msg['gemini']['reply_state'] = 'not_exported'

    unassigned = []
    for ref, role in classify_refs(row):
        rid = gi.digest([aid, ref])
        match = batch.file_matches.get(ref)
        if match and match['status'] == 'resolved':
            entity = match['entity']
            finfo = batch.files[entity]
            data = finfo['data']
            kind = finfo['format']
            digest = hashlib.sha256(data).hexdigest()
            if role == 'assistant' and kind not in ('png', 'jpeg', 'gif', 'webp', 'mp4'):
                role = 'unknown'
            labels = [item['name'] for item in row.get('subtitles', []) if item.get('url') == ref]
            display = labels[0] if labels else ref
            name = (gf.body(display)[0] if gf.body(display)[1] else display) + gf.SUFFIX[kind]
            saved = gf.saved_name_from_digest(digest, kind)
            if saved not in asset_writes:
                encoded_state[0] += len(data)
                if encoded_state[0] > gi.MAX_ASSETS:
                    gi.fail('attachment relationship byte limit', 'RESOURCE_LIMIT')
                asset_writes[saved] = data
            blk = dict(
                t='file',
                asset_id=rid,
                name=name,
                saved=saved,
                sha256=digest,
                bytes=len(data),
                data_b64=base64.b64encode(data).decode('ascii'),
                gemini_reference=dict(relation_id=rid, reference=ref, activity_id=aid, status='resolved'),
            )
        else:
            status = match['status'] if match else 'unresolved'
            blk = dict(
                t='file',
                asset_id=rid,
                name=ref,
                gemini_reference=dict(relation_id=rid, reference=ref, activity_id=aid, status=status),
            )
        if role == 'human':
            human_msg['blocks'].append(blk)
        elif role == 'assistant':
            if asst_msg is None:
                asst_msg = dict(
                    uuid=aid + '/assistant',
                    sender='assistant',
                    created_at=when,
                    blocks=[],
                    atts=[],
                    gemini=dict(activity_id=aid, time_origin='activity', reply_state='media_only'),
                )
                human_msg['gemini'].pop('reply_state', None)
            asst_msg['blocks'].append(blk)
            if asst_msg['gemini'].get('reply_state') == 'no_visible_content' and (blk['gemini_reference']['status'] == 'resolved'):
                asst_msg['gemini']['reply_state'] = 'media_only'
        else:
            unassigned.append(blk)
    return dict(human=human_msg, assistant=asst_msg, unassigned=unassigned)


def _assemble_conversation(cid, account_id, entries, orphan_unassigned, existing_conv=None, related_ids=None):
    ordered = sorted(
        entries.items(),
        key=lambda kv: (((kv[1]['human'] or kv[1]['assistant'] or {}).get('created_at') or ''), kv[0]),
    )
    messages = []
    times = []
    names = []
    unassigned_files = []
    activity_ids = []
    for aid, entry in ordered:
        activity_ids.append(aid)
        human = entry['human']
        asst = entry['assistant']
        if human is not None:
            if human.get('created_at'):
                times.append(human['created_at'])
            prompt = _prompt_text_of(human)
            if prompt.strip():
                names.append(' '.join(prompt.split()))
            messages.append(human)
        if asst is not None:
            if asst.get('created_at'):
                times.append(asst['created_at'])
            messages.append(asst)
        unassigned_files.extend(entry['unassigned'])
    unassigned_files.extend(orphan_unassigned)
    if not times and existing_conv:
        times = [existing_conv.get('created_at') or '', existing_conv.get('updated_at') or '']
        times = [t for t in times if t]
    title = (
        names[0][:60] + ('…' if len(names[0]) > 60 else '')
        if names
        else 'Gemini · ' + ('关联待定' if cid.startswith('pending/') else '对话')
    )
    if existing_conv is not None and existing_conv.get('name'):
        title = existing_conv['name']
    meta = dict(
        projection_version=2,
        title_origin='generated',
        activity_ids=activity_ids,
        kind='pending' if cid.startswith('pending/') else 'conversation',
        related_ids=sorted(set(related_ids or (existing_conv or {}).get('gemini', {}).get('related_ids', []))),
        unassigned_files=unassigned_files,
    )
    return dict(
        source='gemini',
        account_id=account_id,
        uuid=cid,
        name=title,
        summary='',
        created_at=min(times) if times else '',
        updated_at=max(times) if times else '',
        messages=messages,
        gemini=meta,
    )


def merge(batch, base, account_id):
    """Merge Gemini Takeout prompt activities directly into clean schema-2 conversations."""
    import catalog
    import core

    require(bool(account_id), 'Gemini requires an explicit account')
    catalog.account(base, account_id, 'gemini')
    result = catalog.clone(base)
    result.schema_version = 2
    result.provider_data = {}
    attachments_dir = getattr(base, 'attachments_dir', None)

    existing_convs = {
        c['uuid']: copy.deepcopy(c)
        for c in result
        if c.get('source') == 'gemini' and c.get('account_id') == account_id
    }
    state = {}
    for cid, conv in existing_convs.items():
        entries, orphans = _extract_activities(conv)
        state[cid] = dict(
            entries=entries,
            orphans=orphans,
            existing=conv,
            related_ids=list((conv.get('gemini') or {}).get('related_ids', [])),
        )

    prompt_rows = [row for row in batch.records if gi.category(row) == 'prompt']
    anchor_counts = Counter((gi.timestamp(r['time']), r['title'], tuple(gi.ids(r))) for r in prompt_rows)
    seen_anchors = Counter()
    asset_writes = {}
    encoded_state = [0]
    added = updated = skipped = 0

    for row in prompt_rows:
        cids = gi.ids(row)
        when = gi.timestamp(row['time'])
        prompt_text = row['title'][len('Prompted '):]
        anchor_key = (when, row['title'], tuple(cids))
        occ = seen_anchors[anchor_key]
        seen_anchors[anchor_key] += 1
        aid = gi.digest([when, row['title'], cids])[:32] if occ == 0 else gi.digest([when, row['title'], cids, occ])[:32]
        is_multi = len(cids) > 1
        cid = ('pending/' + aid) if is_multi else cids[0]
        inc = _build_incoming_activity(row, aid, batch, asset_writes, encoded_state)

        # Match existing activity (by exact aid, or by unique timestamp+prompt anchor for migrated v3 vaults).
        target_cid = cid
        matched_aid = None
        if cid in state and aid in state[cid]['entries']:
            matched_aid = aid
        elif is_multi and occ == 0 and anchor_counts[anchor_key] == 1:
            cands = [
                (ecid, eaid)
                for ecid, bucket in state.items()
                if ecid.startswith('pending/') and sorted(bucket['related_ids']) == sorted(cids)
                for eaid, entry in bucket['entries'].items()
                if entry['human'] and entry['human'].get('created_at') == when and _prompt_text_of(entry['human']) == prompt_text
            ]
            if len(cands) == 1:
                target_cid, matched_aid = cands[0]
        elif not is_multi and cid in state and occ == 0 and anchor_counts[anchor_key] == 1:
            cands = [
                eaid
                for eaid, entry in state[cid]['entries'].items()
                if entry['human'] and entry['human'].get('created_at') == when and _prompt_text_of(entry['human']) == prompt_text
            ]
            if len(cands) == 1:
                matched_aid = cands[0]

        if matched_aid is None:
            bucket = state.setdefault(target_cid, dict(entries={}, orphans=[], existing=None, related_ids=list(cids) if is_multi else []))
            bucket['entries'][aid] = inc
            if is_multi:
                bucket['related_ids'] = sorted(set(bucket['related_ids']) | set(cids))
            added += 1
            continue

        prev = state[target_cid]['entries'][matched_aid]
        prev_asst = prev['assistant']
        inc_asst = inc['assistant']
        prev_has_html = prev_asst is not None and (prev_asst.get('gemini') or {}).get('reply_state') != 'media_only'
        inc_has_html = inc_asst is not None and (inc_asst.get('gemini') or {}).get('reply_state') != 'media_only'
        prev_text_blocks = [b for b in (prev_asst or {}).get('blocks', []) if b.get('t') != 'file']
        inc_text_blocks = [b for b in (inc_asst or {}).get('blocks', []) if b.get('t') != 'file']

        if prev_has_html and inc_has_html and prev_text_blocks != inc_text_blocks:
            conflict_aid = gi.digest([when, row['title'], cids, 'conflict', gi.digest(row)])[:32]
            conflict_cid = 'pending/' + conflict_aid
            if conflict_cid in state:
                skipped += 1
            else:
                conflict_inc = _build_incoming_activity(row, conflict_aid, batch, asset_writes, encoded_state)
                state[conflict_cid] = dict(entries={conflict_aid: conflict_inc}, orphans=[], existing=None, related_ids=list(cids))
                added += 1
            continue

        changed = False
        # Preserve already-established human/assistant file roles when a later export omits subtitle metadata.
        prev_h_nonfiles = [b for b in (prev['human'] or {}).get('blocks', []) if b.get('t') != 'file']
        prev_h_files = [b for b in (prev['human'] or {}).get('blocks', []) if b.get('t') == 'file']
        prev_a_files = [b for b in (prev_asst or {}).get('blocks', []) if b.get('t') == 'file']
        inc_h_files = [b for b in inc['human'].get('blocks', []) if b.get('t') == 'file']
        inc_a_files = [b for b in (inc_asst or {}).get('blocks', []) if b.get('t') == 'file']
        inc_u_files = list(inc['unassigned'])

        prev_h_keys = {_file_ref_key(b) for b in prev_h_files}
        prev_a_keys = {_file_ref_key(b) for b in prev_a_files}
        kept_u_files = []
        for blk in inc_u_files:
            key = _file_ref_key(blk)
            if key in prev_h_keys:
                inc_h_files.append(blk)
            elif key in prev_a_keys:
                inc_a_files.append(blk)
            else:
                kept_u_files.append(blk)

        # Merge human file blocks.
        merged_h_files, h_changed = _merge_file_lists(prev_h_files, inc_h_files, attachments_dir)
        if h_changed:
            prev['human']['blocks'] = prev_h_nonfiles + merged_h_files
            changed = True

        # Merge unassigned file blocks.
        merged_unassigned, u_changed = _merge_file_lists(prev['unassigned'], kept_u_files, attachments_dir)
        if u_changed:
            prev['unassigned'] = merged_unassigned
            changed = True

        # Merge assistant reply and file blocks.
        merged_a_files, a_files_changed = _merge_file_lists(prev_a_files, inc_a_files, attachments_dir)

        if not prev_has_html and inc_has_html:
            new_asst = copy.deepcopy(inc_asst)
            new_asst['uuid'] = matched_aid + '/assistant'
            new_asst['gemini']['activity_id'] = matched_aid
            new_asst['blocks'] = inc_text_blocks + merged_a_files
            prev['assistant'] = new_asst
            if prev['human']:
                prev['human'].get('gemini', {}).pop('reply_state', None)
            changed = True
        elif prev_asst is None and merged_a_files:
            prev['assistant'] = dict(
                uuid=matched_aid + '/assistant',
                sender='assistant',
                created_at=when,
                blocks=merged_a_files,
                atts=[],
                gemini=dict(activity_id=matched_aid, time_origin='activity', reply_state='media_only'),
            )
            if prev['human']:
                prev['human'].get('gemini', {}).pop('reply_state', None)
            changed = True
        elif prev_asst is not None and a_files_changed:
            prev_asst['blocks'] = prev_text_blocks + merged_a_files
            if prev_asst.get('gemini', {}).get('reply_state') == 'no_visible_content' and any(
                (b.get('gemini_reference') or {}).get('status') == 'resolved' for b in merged_a_files
            ):
                prev_asst['gemini']['reply_state'] = 'media_only'
            changed = True

        if changed:
            updated += 1
        else:
            skipped += 1

    rebuilt = [
        _assemble_conversation(cid, account_id, bucket['entries'], bucket['orphans'], bucket['existing'], bucket['related_ids'])
        for cid, bucket in sorted(state.items())
        if bucket['entries'] or bucket['orphans']
    ]
    batch.asset_writes = asset_writes
    result[:] = [c for c in result if not (c.get('source') == 'gemini' and c.get('account_id') == account_id)] + rebuilt
    result.sort(key=core.creation_time, reverse=True)
    return result, dict(added=added, updated=updated, skipped=skipped)

def validate(library):
    import catalog
    data=library.provider_data
    require(type(data) is dict and set(data)=={'gemini'})
    gemini=data['gemini'];require(type(gemini) is dict and set(gemini)=={'format_version','accounts'} and type(gemini['format_version']) is int and gemini['format_version']==1)
    require(type(gemini['accounts']) is dict)
    account_rows={a['id']:a for a in catalog.registry(library).get('accounts',[])}
    covered=set()
    for account_id,account in gemini['accounts'].items():
        require(account_id in account_rows and account_rows[account_id]['source']=='gemini','invalid Gemini account')
        require(type(account) is dict and set(account)==ACCOUNT_KEYS)
        require(all(type(account[k]) is dict for k in ('activities','conversation_ids','attachments','sources')))
        require(all(type(account[k]) is list for k in ('pending_activity_ids','non_chat_activity_ids')))
        for digest,source in account['sources'].items():
            require(type(digest) is str and HASH.fullmatch(digest) is not None)
            require(type(source) is dict and {'parser_version','activity_count','dependency_digests'}<=set(source)<={'parser_version','activity_count','dependency_digests','orphan_files'})
            if 'orphan_files' in source:
                require(type(source['orphan_files']) is list and len(source['orphan_files'])<=gi.MAX_ENTRIES)
                for name in source['orphan_files']:gi.reference(name)
            require(source['parser_version']==gi.PARSER_VERSION and type(source['activity_count']) is int and 0<=source['activity_count']<=gi.MAX_ACTIVITIES)
            require(type(source['dependency_digests']) is list and len(source['dependency_digests'])==len(set(source['dependency_digests'])) and all(type(d) is str and HASH.fullmatch(d) for d in source['dependency_digests']))
        occurrences=set()
        for aid,item in account['activities'].items():
            require(type(aid) is str and UID.fullmatch(aid) is not None)
            require(type(item) is dict and set(item)=={'versions','preferred_version','source_occurrences','attachment_relation_ids','identity_state','conflict_candidates'})
            require(item['identity_state'] in ('established','pending') and type(item['conflict_candidates']) is list)
            require(all(v in account['activities'] and v!=aid for v in item['conflict_candidates']))
            require(type(item['versions']) is list and bool(item['versions']))
            hashes=[]
            for version in item['versions']:
                require(type(version) is dict and set(version)=={'raw_sha256','raw_record'})
                gi.validate_record(version['raw_record']);require(version['raw_sha256']==gi.digest(version['raw_record']))
                hashes.append(version['raw_sha256'])
            require(len(hashes)==len(set(hashes)) and item['preferred_version'] in hashes)
            require(type(item['source_occurrences']) is list and bool(item['source_occurrences']))
            for occurrence in item['source_occurrences']:
                require(type(occurrence) is dict and set(occurrence)=={'json_sha256','index'})
                source=account['sources'].get(occurrence['json_sha256'])
                require(source is not None and type(occurrence['index']) is int and 0<=occurrence['index']<source['activity_count'])
                key=(occurrence['json_sha256'],occurrence['index']);require(key not in occurrences);occurrences.add(key)
        expected=copy.deepcopy(account);index(expected)
        import gemini_files
        for relation in account['attachments'].values():gemini_files.validate(relation,account_id,account['sources'])
        require(all(expected[k]==account[k] for k in ('conversation_ids','pending_activity_ids','non_chat_activity_ids','attachments')),'Gemini relationship mismatch')
        require(all(expected['activities'][aid]['attachment_relation_ids']==item['attachment_relation_ids'] for aid,item in account['activities'].items()))
        actual=[c for c in library if c.get('source')=='gemini' and c.get('account_id')==account_id]
        candidates={version:{c['uuid']:c for c in projection(account,account_id,actual,version)} for version in (1,2)}
        require({c['uuid'] for c in actual}==set(candidates[2]),'Gemini projection identities mismatch')
        for conversation in actual:
            version=conversation.get('gemini',{}).get('projection_version')
            require(type(version) is int and version in candidates and conversation==candidates[version].get(conversation['uuid']),'Gemini projection mismatch')
        covered.update(id(c) for c in actual)
    require(all(id(c) in covered for c in library if c.get('source')=='gemini'),'Gemini ledger missing')
    return library

def attach_legacy_links(library):
    """Hydrate schema-3 Gemini conversations in memory with related_ids and file references for lossless schema-2 migration."""
    accounts = getattr(library, 'provider_data', {}).get('gemini', {}).get('accounts', {})
    for conv in library:
        if conv.get('source') != 'gemini':
            continue
        account = accounts.get(conv.get('account_id'))
        if not account:
            continue
        meta = conv.setdefault('gemini', {})
        if meta.get('kind') == 'pending' and meta.get('activity_ids'):
            act = account['activities'].get(meta['activity_ids'][0])
            if act is not None:
                meta['related_ids'] = current_ids(act)
        else:
            meta.setdefault('related_ids', [])
        all_blocks = [
            b for m in conv.get('messages', []) for b in m.get('blocks', [])
        ] + meta.get('unassigned_files', [])
        for blk in all_blocks:
            if blk.get('t') != 'file':
                continue
            gref = blk.get('gemini_reference') or {}
            rid = gref.get('relation_id') or blk.get('asset_id')
            rel = account['attachments'].get(rid) if rid else None
            if rel is not None:
                gref['reference'] = rel['reference']
                gref['activity_id'] = rel['activity_id']
                res = rel.get('resolution')
                if res is not None:
                    blk.setdefault('sha256', res['sha256'])
                    blk.setdefault('bytes', res['bytes'])
                    blk.setdefault('data_b64', res['data_b64'])
    return library


def search_parts(library,conversation):
    """Gemini-only visible evidence beyond message text; no attachment contents."""
    if conversation.get('source')!='gemini':return []
    metadata=conversation.get('gemini') or {};parts=[]
    blocks=[b for m in conversation.get('messages',[]) for b in m.get('blocks',[])]+metadata.get('unassigned_files',[])
    notes={'missing':'未找到本地原件 missing original','unresolved':'原件待匹配 unresolved original',
           'ambiguous':'附件匹配歧义 ambiguous attachment','unsupported':'不支持的附件格式 unsupported attachment'}
    for block in blocks:
        if block.get('t')=='file':
            parts.append(block.get('name') or '')
            gref=block.get('gemini_reference') or {}
            if gref.get('reference'):parts.append(gref['reference'])
            parts.append(notes.get(gref.get('status'),''))
    parts.extend(a.get('description') or '' for a in metadata.get('special_activities',[]))
    return [p for p in dict.fromkeys(parts) if p]


def reading_links(library, conversation):
    """Resolve local pending <-> conversation routes directly from schema-2 conversations."""
    from core import conversation_id

    aid = conversation['account_id']
    meta = conversation.get('gemini') or {}
    def link(key):
        return dict(key=key, id=conversation_id(dict(source='gemini', account_id=aid, uuid=key)))

    if meta.get('kind') == 'pending':
        return [link(key) for key in meta.get('related_ids', [])]
    related = [
        other['uuid']
        for other in library
        if other.get('source') == 'gemini'
        and other.get('account_id') == aid
        and (other.get('gemini') or {}).get('kind') == 'pending'
        and conversation['uuid'] in (other.get('gemini') or {}).get('related_ids', [])
    ]
    return [link(key) for key in sorted(related)]


def refresh_projections(library):
    """Upgrade only in-memory derived data after validating legacy projections; zero disk writes."""
    for account_id,account in library.provider_data.get('gemini',{}).get('accounts',{}).items():
        old=[c for c in library if c.get('source')=='gemini' and c.get('account_id')==account_id]
        if all(c['gemini']['projection_version']==2 for c in old):continue
        library[:]=[c for c in library if c not in old]+projection(account,account_id,old)
    return library


def _confirmed_gemini_digests(library):
    import grok_import
    attach_dir = getattr(library, 'attachments_dir', None)
    digests = {}
    for conv in library:
        if conv.get('source') != 'gemini':
            continue
        aid = conv.get('account_id') or ''
        blocks = [b for m in conv.get('messages', []) for b in m.get('blocks', [])] + (conv.get('gemini') or {}).get('unassigned_files', [])
        for blk in blocks:
            if blk.get('t') == 'file' and (blk.get('gemini_reference') or {}).get('status') == 'resolved':
                digest = grok_import.file_digest(blk, attach_dir)
                key = (aid, conv['uuid'], (blk.get('gemini_reference') or {}).get('relation_id') or blk.get('asset_id'))
                if digest:
                    digests[key] = digest
    return digests


def ensure_preserved(old,new):
    """Allow schema-3 -> schema-2 migration while refusing silent loss of Gemini accounts, conversations or confirmed files."""
    import catalog
    old_accounts = {a['id'] for a in catalog.registry(old).get('accounts', []) if a.get('source') == 'gemini'}
    new_accounts = {a['id'] for a in catalog.registry(new).get('accounts', []) if a.get('source') == 'gemini'}
    require(old_accounts <= new_accounts, 'refusing to discard Gemini account')
    old_convs = {(c.get('account_id') or '', c['uuid']) for c in old if c.get('source') == 'gemini' and c.get('messages')}
    new_convs = {(c.get('account_id') or '', c['uuid']) for c in new if c.get('source') == 'gemini'}
    require(old_convs <= new_convs, 'refusing to discard Gemini conversation')
    old_digests = _confirmed_gemini_digests(old)
    new_digests = _confirmed_gemini_digests(new)
    for key, digest in old_digests.items():
        if key in new_digests:
            require(new_digests[key] == digest, 'refusing to replace confirmed Gemini bytes')


def export_view(library,conversations,cat,options):
    """Include pending Gemini conversations linked to selected Gemini conversations; views cannot be saved."""
    import core
    expanded = list(conversations)
    identities = {core.conversation_id(c) for c in expanded}
    selected_gemini = {(c.get('account_id') or '', c['uuid']) for c in expanded if c.get('source') == 'gemini'}
    if selected_gemini:
        for conv in library:
            if conv.get('source') != 'gemini':
                continue
            meta = conv.get('gemini') or {}
            if meta.get('kind') != 'pending':
                continue
            aid = conv.get('account_id') or ''
            if any((aid, rid) in selected_gemini for rid in meta.get('related_ids', [])):
                cid = core.conversation_id(conv)
                if cid not in identities:
                    expanded.append(conv)
                    identities.add(cid)
    return core.Archive(
        expanded,
        copy.deepcopy(cat),
        schema_version=2 if (cat or any(c.get('source') == 'gemini' for c in expanded)) else 1,
        read_only=True,
        attachments_dir=getattr(library, 'attachments_dir', None),
    )

"""Opt-in frozen compatibility checks. All fixtures stay under the marked copy."""
import hashlib
import json
from pathlib import Path
import time

MARKER='MCA compatibility checks'

def guard(folder,vault):
    folder=Path(folder).resolve();vault=Path(vault).resolve()
    if vault.parent!=folder or vault.name!='Compat原生隔离库' or (folder/'compat-check-marker.txt').read_text(encoding='utf-8')!=MARKER:
        raise RuntimeError('Marked compatibility check copy required')

def prepare(folder,vault):
    import core,catalog
    guard(folder,vault)
    if (vault/'library/data.json').exists():raise RuntimeError('Existing compatibility fixture retained')
    lib=core.Archive();accounts={}
    for source,label in [('grok','Grok'),('claude','Legacy'),('deepseek','DeepSeek'),('gpt','ChatGPT'),('claude','Mixed')]:
        lib,a=catalog.create_account(lib,source,label);accounts[label]=a
        if source in ('gpt','deepseek'):
            lib.append(dict(uuid='seed-'+source,source=source,account_id=a['id'],name='MCA142-SearchPath Native '+label,
                created_at='2026-09-03T00:00:00Z',updated_at='2026-09-03T00:00:00Z',messages=[]))
    def write(path,obj):
        path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(obj),encoding='utf-8')
    legacy=dict(account_uuid='PRIVATE_ACCOUNT',conversations_memory='Native legacy account memory',
                project_memories={'synthetic-project':'Native legacy project memory'})
    project=dict(uuid='synthetic-project',name='Synthetic project',description='',prompt_template='',created_at='',updated_at='',docs=[])
    paths=['/profile.md']+['/'+group+'/synthetic-'+str(i)+'.md' for group,count in [('areas',4),('people',3),('topics',4)] for i in range(count)]
    for label,obj in [('Legacy',[legacy]),('Mixed',dict(legacy,memory_files=[
            dict(path=p,content='Native classified '+p,updated_at='2026-09-03T01:02:03Z') for p in paths]))]:
        base=vault/'sources'/label
        write(base/'memories.json',obj);write(base/'projects.json',[project])
        write(base/'conversations.json',[dict(uuid='compat-'+label,name='MCA142-SearchPath Native '+label,created_at='2026-09-03T00:00:00Z',
            updated_at='2026-09-03T00:00:00Z',chat_messages=[dict(uuid='message',sender='human',content=[dict(type='token_budget',remaining=123.5,start_timestamp=None,stop_timestamp=None,flags=None) for _ in range(504)]+[dict(type='text',text='MCA142-ClaudeBody Native conversation')])])])
    responses=[]
    for mid,sender,parent in [('human','human','outside-export'),('lower','assistant','human'),('upper','ASSISTANT','human')]:
        responses.append(dict(response=dict(_id=mid,conversation_id='native-grok',parent_response_id=parent,sender=sender,
            message='Native Grok '+mid,create_time='2026-09-03T01:02:03Z',file_attachments=[],metadata={})))
    write(vault/'sources/Grok/prod-grok-backend.json',dict(conversations=[dict(conversation=dict(id='native-grok',
        title='MCA142-SearchPath Native Grok compatibility',create_time='2026-09-03T01:02:03Z',modify_time='2026-09-03T01:02:03Z'),responses=responses)]))
    core.save_library(lib,vault/'library/data.json')

def run(window,folder,phase):
    import app,core
    vault=Path(folder)/'Compat原生隔离库';guard(folder,vault)
    api=window._js_api;result=dict(ok=False,compat_phase=phase,checks=[])
    def check(value,label):
        if not value:raise AssertionError(label)
        result['checks'].append(label)
    def wait(expr):
        deadline=time.monotonic()+30
        while time.monotonic()<deadline:
            if window.evaluate_js('Boolean('+expr+')'):return
            time.sleep(.1)
        raise TimeoutError(expr)
    def evaluate(body):
        window.evaluate_js('window.__compatReply=null;(async()=>{try{window.__compatReply={value:await(async()=>{'+body+'})()};}catch(e){window.__compatReply={error:String(e)};}})();')
        wait('window.__compatReply!==null');reply=window.evaluate_js('window.__compatReply')
        if reply.get('error'):raise AssertionError(reply['error'])
        return reply.get('value')
    def call(method,*args):return evaluate('return await window.pywebview.api['+json.dumps(method)+'](...'+json.dumps(args)+');')
    def click(selector):
        node='document.querySelector('+json.dumps(selector)+')'
        wait(node+' && !'+node+'.disabled');window.evaluate_js(node+'.click()')
    def digest():return hashlib.sha256((vault/'library/data.json').read_bytes()).hexdigest()
    accounts={a['label']:a for a in api.get_catalog()['accounts']}
    data=vault/'library/data.json';state=vault/'compat-state.json'
    if phase=='read':check(digest()==json.loads(state.read_text(encoding='utf-8'))['archive_sha256'],'restart keeps archive bytes')
    for label,count in [('Legacy',2),('Mixed',14),('Grok',0)]:
        source='grok' if label=='Grok' else 'claude';api._pick_dir=lambda initial,label=label:vault/'sources'/label
        answer=call('scan_import',dict(source=source,account_id=accounts[label]['id']))
        check(not answer.get('error_code'),'native bridge imports '+label)
        if phase=='write':check(answer['added']==1,'native new conversation '+label)
        else:check(answer['skipped']==1,'native reimport skips '+label)
        if source=='claude':check(answer['supplements']['memories']['added' if phase=='write' else 'skipped']==count,'native memory counts '+label)
    catalog=api.get_catalog();rows=catalog['memories']
    check(len(rows)==16,'all old and modern memories retained')
    check(len({m['id'] for m in rows})==16,'account-scoped memory identities are distinct')
    check(all(c['messages'][0]['blocks']==[dict(t='text',text='MCA142-ClaudeBody Native conversation')] for c in core.load_library(data) if c.get('uuid') in ('compat-Legacy','compat-Mixed')),'reviewed 504 budget blocks never become body text')
    check(len([r for r in rows if r['account_id']==accounts['Mixed']['id'] and r['scope']=='global'])==13,'classified paths are account memories')
    check(len(api.search_catalog('Native classified'))==12,'all classified memories searchable')
    lib=core.load_library(data);grok=next(c for c in lib if c.get('source')=='grok' and c.get('account_id')==accounts['Grok']['id'])
    check([m['sender'] for m in grok['messages']]==['human','assistant','assistant'],'lowercase and original aliases keep branch messages')
    check(grok['messages'][0]['parent_uuid']=='outside-export','native external root reference retained')
    check('PRIVATE_ACCOUNT' not in data.read_text(encoding='utf-8'),'raw account metadata excluded')
    before=digest();bad=vault/'sources/Mixed/memories.json';original=bad.read_bytes()
    obj=json.loads(original);obj['memory_files'][0]['path']='/unreviewed/memory.md';bad.write_text(json.dumps(obj),encoding='utf-8')
    try:
        api._pick_dir=lambda initial:bad.parent
        answer=call('scan_import',dict(source='claude',account_id=accounts['Mixed']['id']))
        check(answer.get('error_code')=='invalidBackup' and digest()==before,'unknown memory scope refuses before commit')
    finally:bad.write_bytes(original)
    bad=vault/'sources/Grok/prod-grok-backend.json';original=bad.read_bytes();obj=json.loads(original)
    obj['conversations'][0]['responses'][1]['response']['sender']='UNKNOWN';bad.write_text(json.dumps(obj),encoding='utf-8')
    try:
        api._pick_dir=lambda initial:bad.parent
        answer=call('scan_import',dict(source='grok',account_id=accounts['Grok']['id']))
        check(answer.get('error_code')=='invalidBackup' and digest()==before,'unknown Grok role refuses before commit')
    finally:bad.write_bytes(original)
    export=vault/'exports';export.mkdir(exist_ok=True);api._pick_dir=lambda initial:export
    options=dict(scope='account',src='claude',account_id=accounts['Mixed']['id'])
    preview=call('preview_export',options);check(digest()==before,'export preview is read only')
    answer=call('export_md',dict(options,preview_fingerprint=preview['fingerprint']))
    check(not answer.get('error_code') and answer['memories']==14,'native account export keeps both memory layouts')
    window.evaluate_js('window.__compatOldDocument=true;location.reload()')
    # Old locator nodes can satisfy the old predicate before navigation begins.
    # Require the replacement document and the normal startup unlock first.
    wait('!window.__compatOldDocument && document.readyState==="complete" && document.querySelector("#btn-merge") && !document.querySelector("#btn-merge").disabled && document.querySelector("[data-loc-src=claude]")')
    snapshot=window.evaluate_js('({side:Array.from(document.querySelectorAll("[data-source-base]")).map(n=>n.dataset.sourceBase),locator:Array.from(document.querySelectorAll("[data-loc-src]")).map(n=>n.dataset.locSrc),ready:document.readyState,mergeDisabled:document.querySelector("#btn-merge").disabled})')
    order=snapshot['side'];locator=snapshot['locator']
    (Path(folder)/('order-ready-'+phase+'.json')).write_text(json.dumps(snapshot,ensure_ascii=False,indent=2),encoding='utf-8')
    check(order==['gpt','claude','deepseek','gemini','grok'] and locator==['gpt','claude','deepseek','grok'],
          'native sidebar offers Gemini import and locator lists the four populated platforms in English order')
    for source in ('claude','gpt','deepseek','grok'):click('[data-loc-src="'+source+'"]')
    evaluate('const q=document.querySelector("#search");q.value="MCA142-SearchPath";q.dispatchEvent(new Event("input"));return true;')
    wait('document.querySelectorAll("#tree .t-item").length===5 && !document.querySelector("#tree .t-group.closed")')
    check(window.evaluate_js('Array.from(document.querySelectorAll("#tree .t-item")).every(n=>n.getClientRects().length>0)'),'native search paths are actually visible after platform locator switches')
    click('#btn-fold')
    evaluate('const q=document.querySelector("#search");q.value="MCA142-ClaudeBody";q.dispatchEvent(new Event("input"));return true;')
    wait('document.querySelectorAll("#tree .t-item").length===2 && !document.querySelector("#tree .t-group.closed")')
    evaluate('const q=document.querySelector("#search");q.value="";q.dispatchEvent(new Event("input"));return true;')
    click('#btn-settings');click('[data-settings-tab="memories"]')
    target=json.dumps(accounts['Mixed']['id'])
    evaluate('const s=document.querySelector(".memory-source");s.value="claude";s.dispatchEvent(new Event("change"));return true;')
    evaluate('const a=document.querySelector(".memory-account");a.value='+target+';a.dispatchEvent(new Event("change"));return true;')
    wait('document.querySelectorAll(".memory-list button").length===14')
    evaluate('const q=document.querySelector(".memory-search");q.value="profile.md";q.dispatchEvent(new Event("input"));return true;')
    wait('document.querySelectorAll(".memory-list button").length===1')
    check(window.evaluate_js('document.querySelector(".memory-reader").textContent.includes("Native classified /profile.md")'),'native memory reader renders classified content')
    click('.settings-close');wait('!document.querySelector(".settings-dialog")');click('#btn-help')
    wait('document.querySelector("#app").textContent.includes('+json.dumps(app.APP_VERSION)+')')
    check(api.get_vault_state()['version']==app.APP_VERSION and api.get_vault_state()['build_id']==app.APP_BUILD_ID,'native backend build identity matches')
    click('#vault-name');click('.vault-manage-link');wait('document.querySelector(".vault-version")')
    check(window.evaluate_js('document.querySelector(".vault-version").textContent')==app.APP_VERSION,'native manager display matches about version')
    window.evaluate_js('document.querySelector(".vault-manager").close()')
    check(digest()==before,'read/search/export/UI checks keep archive bytes')
    window.evaluate_js('location.hash=encodeURIComponent('+json.dumps(core.conversation_id(grok))+')')
    wait('document.querySelector(".conv-title")')
    check(window.evaluate_js('Boolean(document.querySelector(".conv-meta .reader-source .account-badge"))'),'native account is after dates below title')
    logs=vault/'operations'
    old_logs={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in logs.glob('*.md')}
    click('#btn-settings');click('[data-settings-tab="operations"]');wait('document.querySelector(".operation-event time")')
    check(window.evaluate_js('document.querySelector(".operation-event-line").textContent.includes(" · ") && !document.querySelector(".operation-event-line").textContent.includes(" | ")'),'native readable operation event')
    check(window.evaluate_js('document.querySelector(".operation-original").textContent.startsWith("## ")'),'native original Markdown retained in details')
    check(window.evaluate_js('(()=>{const a=Array.from(document.querySelectorAll(".operation-event time")).map(n=>Date.parse(n.dateTime));return a.every((n,i)=>!i || a[i-1]>=n);})()'),'native operation events newest first')
    click('.settings-close');wait('!document.querySelector(".settings-dialog")')
    check(old_logs=={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in logs.glob('*.md')},'native log view keeps historical MD bytes')
    # Optional private input is copied by the workspace runner into this marked
    # frozen check directory. Normal startup never reaches this helper.
    real=Path(folder)/'real-grok'
    if real.is_dir():
        target=next((a for a in api.get_catalog()['accounts'] if a['source']=='grok' and a['label']=='Local input comparison'),None)
        if target is None:
            made=call('edit_catalog','create_account',dict(source='grok',label='Local input comparison'))
            check(not made.get('error_code'),'create isolated real-input account')
            target=next(a for a in api.get_catalog()['accounts'] if a['label']=='Local input comparison')
        api._pick_dir=lambda initial:real
        answer=call('scan_import',dict(source='grok',account_id=target['id']))
        check(not answer.get('error_code'),'frozen real Grok import')
        check(answer['added' if phase=='write' else 'skipped']==21,'frozen real Grok 21 conversations')
        check(answer.get('attachments')==(20 if phase=='write' else 0),'frozen real Grok 20 original assets and no repeat writes')
        actual=core.load_library(data);selected=[c for c in actual if c.get('account_id')==target['id']]
        check(len(selected)==21 and sum(len(c['messages']) for c in selected)==218,'frozen real Grok 218 messages')
        raw=json.loads(next(real.rglob('prod-grok-backend.json')).read_bytes())
        original={r['conversation']['id']:{x['response']['_id']:x['response'] for x in r['responses']} for r in raw['conversations']}
        check(all(m['parent_uuid']==(original[c['uuid']][m['uuid']].get('parent_response_id') or '') for c in selected for m in c['messages']),'frozen raw external and internal parent references preserved')
        check(all([b['text'] for b in m['blocks'] if b['t']=='text']==([original[c['uuid']][m['uuid']]['message']] if original[c['uuid']][m['uuid']]['message'] else []) for c in selected for m in c['messages']),'frozen real Grok message text preserved')
        assets=next(real.rglob('prod-grok-backend.json')).parent/'prod-mc-asset-server'
        check(all((app.ATTACH_DIR/b['saved']).read_bytes()==(assets/b['asset_id']/'content').read_bytes() for c in selected for m in c['messages'] for b in m['blocks'] if b['t']=='file' and b.get('saved')),'frozen associated original bytes preserved')
        stable=digest();repeated=call('scan_import',dict(source='grok',account_id=target['id']))
        check(repeated.get('skipped')==21 and repeated.get('attachments')==0 and digest()==stable,'frozen real Grok repeat is byte stable')
        options=dict(scope='account',src='grok',account_id=target['id'])
        preview=call('preview_export',options)
        check(preview['conversations']==21 and preview['attachments']==17,'frozen real Grok export plan keeps 17 associated originals')
        result['real_grok']=dict(conversations=21,messages=218,repeat_skipped=21,associated_originals=17,private_fixture=True)
    state.write_text(json.dumps(dict(archive_sha256=digest())),encoding='utf-8')
    result.update(ok=True,conversations=len(lib),memories=16,classified_memories=12,archive_unchanged_by_reads=True)
    return result

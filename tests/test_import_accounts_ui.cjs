// Real frontend and actual API class over local stdio; synthetic files, no HTTP/native picker.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {spawn}=require('node:child_process'),{pathToFileURL}=require('node:url');
const {chromium}=require('playwright');
const out=process.env.MCA_TEST_OUTPUT || path.resolve(__dirname,'../../测试输出/当前运行/test_import_accounts_ui');
const python=process.env.MCA_PYTHON;if(!python)throw Error('MCA_PYTHON required');
(async()=>{
 fs.mkdirSync(out,{recursive:true});const root=fs.mkdtempSync(path.join(out,'synthetic-'));
 const code=String.raw`
import sys,json
from pathlib import Path
sys.path[:0]=[sys.argv[1],sys.argv[2]]
import test_import as f, test_grok_import as gf, test_gemini_import as gm, test_gemini_files as gmfiles, core, catalog
case=f.ImportTests();case.root=Path(sys.argv[3]);case.src=case.root/'input';case.src.mkdir()
api,_=case.api();lib=core.Archive()
for source,label in [('claude','Claude 2号'),('claude','2'),('grok','1'),('gpt','1'),('deepseek','1')]:
 lib,_=catalog.create_account(lib,source,label)
core.save_library(lib,api._library.__globals__['DATA_JSON'])
for name in ('Claude','Grok','GPT','DeepSeek','Bulk/Claude','Bulk/Grok','Shared/One','Shared/Two'):
 folder=case.src/name;folder.mkdir(parents=True)
 if name.endswith('Grok'):(folder/'prod-grok-backend.json').write_text(json.dumps(gf.fixture()),encoding='utf-8')
 elif name=='GPT':(folder/'conversations.json').write_text(json.dumps([dict(id='language-gpt',title='GPT',create_time=1,update_time=2,mapping={},current_node=None)]))
 elif name=='DeepSeek':(folder/'conversations.json').write_text(json.dumps([dict(id='language-ds',title='DeepSeek',inserted_at='2026-01-01T00:00:00Z',updated_at='2026-01-01T00:00:00Z',mapping={})]))
 else:(folder/'conversations.json').write_text(json.dumps([f.claude(uid='unique-'+name if name.startswith('Shared') else 'same')]),encoding='utf-8')
gemini=case.src/'Gemini'/'Takeout'/'My Activity'/'Gemini Apps'
gemini.mkdir(parents=True)
ids=('0000000000000001','0000000000000002')
rows=[gm.row('Prompted Gemini single',ids=ids[:1]),
      gm.row('Prompted Gemini shared needle',ids=ids,html=('<p>Gemini first block</p>', '<p>Gemini second block</p>')),
      dict(gm.row('Prompted a Communications query.',ids=ids[1:],html=None),attachedFiles=['absent.png']),
      dict(gm.row('Selected preferred draft',ids=(),html=None),attachedFiles=['local.png'])]
(gemini/'localized.json').write_text(json.dumps(rows),encoding='utf-8')
(gemini/'local.png').write_bytes(gmfiles.PNG)
other=case.src/'GeminiOther';other.mkdir()
(other/'activities.json').write_text(json.dumps([gm.row('Cleared previous feedback',ids=(),html=None)]),encoding='utf-8')
for line in sys.stdin:
 try:
  req=json.loads(line)
  if 'chosen' in req:
   raw=req['chosen']
   selected=[Path(p) for p in raw] if isinstance(raw,list) else [Path(raw)] if raw else []
   api._pick_dir=lambda initial:selected[0] if selected else None
   api._pick_dirs=lambda initial:selected
   api._pick_gemini_file=lambda:selected[0] if selected else None
  result=getattr(api,req['method'])(*req.get('args',[]))
  print(json.dumps({'id':req['id'],'result':result},ensure_ascii=False),flush=True)
 except Exception as e:print(json.dumps({'id':req['id'],'error':str(e)}),flush=True)
`;
 const child=spawn(python,['-X','utf8','-u','-B','-c',code,path.resolve(__dirname,'../v2'),__dirname,root],{stdio:['pipe','pipe','pipe']});
 child.stdout.setEncoding('utf8');
 let buffer='',seq=0,stderr='',calls=[];const pending=new Map();
 child.stderr.on('data',data=>stderr+=data);
 child.stdout.on('data',data=>{buffer+=data.toString('utf8');let i;while((i=buffer.indexOf('\n'))>=0){const line=buffer.slice(0,i);buffer=buffer.slice(i+1);const r=JSON.parse(line);const p=pending.get(r.id);if(p){pending.delete(r.id);r.error?p.reject(new Error(r.error)):p.resolve(r.result);}}});
 child.on('exit',()=>{for(const p of pending.values())p.reject(new Error('Python exited: '+stderr));pending.clear();});
 function rpc(method,args=[],chosen){return new Promise((resolve,reject)=>{const id=++seq,request={id,method,args};if(chosen!==undefined)request.chosen=chosen;calls.push(request);pending.set(id,{resolve,reject});child.stdin.write(JSON.stringify(request)+'\n');});}
 let chosen=path.join(root,'input/Claude');
 const browser=await chromium.launch({headless:true,executablePath:process.env.MCA_BROWSER_EXE,args:['--disable-background-networking','--disable-component-update','--no-first-run']});
 try{
  const page=await browser.newPage({viewport:{width:1150,height:850}}),errors=[];let outbound=0;
  page.on('pageerror',e=>errors.push(e.message));await page.route(/^https?:/,async r=>{outbound++;await r.abort();});
  await page.exposeFunction('__api',(method,args)=>rpc(method,args,method==='scan_import'?chosen:undefined));
  await page.addInitScript(()=>{const api={};for(const method of ['ensure_vault','get_conversations','get_conversation','get_catalog','get_sidebar','edit_sidebar','scan_import','commit_import_plan','cancel_import_plan','cancel_pending_import','search','project_search','get_gemini_overview','get_diagnostic_status','get_diagnostic_report','list_diagnostic_reports','read_attachment','preview_export','get_operation_months','read_operation_month'])api[method]=(...args)=>window.__api(method,args);api.get_settings=async()=>({lang:'zh'});api.save_settings=async()=>({ok:true});window.pywebview={api};});
  await page.goto(pathToFileURL(path.resolve(__dirname,'../v2/web/index.html')).href);await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));
  await page.waitForSelector('[data-account-add="grok"]');
  let accounts=(await rpc('get_catalog')).accounts;
  const c1=accounts.find(a=>a.source==='claude'&&a.label==='Claude 2号').id,c2=accounts.find(a=>a.label==='2').id,g1=accounts.find(a=>a.source==='grok').id;
  const disk=path.join(root,'vault/data.json');
  async function plus(s){await page.locator('[data-account-add="'+s+'"]').click();await page.waitForSelector('.new-account-form');}
  async function existing(aid){await page.locator('.new-account-form [name=target]').selectOption('account:'+aid);}
  async function submit(){await page.locator('.new-account-form button[type=submit]').click();}
  async function success(){
    try{await page.waitForFunction(()=>!location.hash&&!document.querySelector('.new-account-form')&&!document.querySelector('#btn-merge')?.disabled);}
    catch(error){fs.writeFileSync(path.join(out,'failure-state.json'),JSON.stringify({calls:calls.slice(-8),status:await page.locator('#statusbar-msg').textContent()},null,2));throw error;}
    await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
    assert.equal(await page.locator('#statusbar').isVisible(),true,'Precise imports must show completion after automatic home navigation');
    assert.match(await page.locator('#statusbar-msg').innerText(),/合并完成|Merged:/);
  }
  const scanCount=()=>calls.filter(r=>r.method==='scan_import').length;
  await plus('grok');assert.equal(await page.locator('[name=label]').inputValue(),'2');
  await existing(g1);chosen=path.join(root,'input/Grok');await submit();await success();
  assert.equal((await rpc('get_catalog')).accounts.length,5);assert.ok((await rpc('get_conversations')).some(c=>c.account_id===g1));
  const beforeRepeat=fs.readFileSync(disk);await plus('grok');await existing(g1);await submit();await success();assert.deepEqual(fs.readFileSync(disk),beforeRepeat);
  await plus('claude');await page.locator('[name=label]').fill('1');chosen=path.join(root,'input/Claude');let count=scanCount();await submit();
  await page.waitForSelector('[data-confirm-target]');assert.equal(scanCount(),count);
  assert.ok((await page.locator('.import-confirm').textContent()).includes('已存在'));
  await page.locator('[data-confirm-target]').click();await success();assert.equal((await rpc('get_catalog')).accounts.length,5);
  await plus('claude');await existing(c2);await submit();await success();assert.ok((await rpc('get_conversations')).some(c=>c.account_id===c2));
  await plus('grok');await page.locator('[name=label]').fill('2');const beforeFailure=fs.readFileSync(disk);await submit();
  await page.waitForFunction(()=>document.getElementById('statusbar-msg').textContent.includes('当前平台不一致'));assert.deepEqual(fs.readFileSync(disk),beforeFailure);
  chosen=null;await submit();await page.waitForFunction(()=>document.getElementById('statusbar-msg').textContent.includes('已取消'));assert.deepEqual(fs.readFileSync(disk),beforeFailure);
  chosen=path.join(root,'input/Grok');await submit();await success();assert.equal((await rpc('get_catalog')).accounts.length,6);
  async function batch(folder){chosen=Array.isArray(folder)?folder.map(p=>path.join(root,'input',p)):path.join(root,'input',folder);await page.locator('#nav-home').click();await page.waitForSelector('#btn-merge');await page.locator('#btn-merge').click();await page.waitForSelector('.import-target-dialog[open]');}
  await batch(['Bulk/Claude','Bulk/Grok']);
  for(const field of await page.locator('.import-target-dialog fieldset').all()){
    const legend=await field.locator('legend').textContent();await field.locator('select[name=target]').selectOption('account:'+(legend.includes('Claude')?c1:g1));
  }
  await page.locator('.import-target-dialog button[type=submit]').click();await page.locator('.import-target-dialog').waitFor({state:'detached'});await page.waitForFunction(()=>!document.getElementById('btn-merge').disabled);
  assert.equal((await rpc('get_catalog')).accounts.length,6);
  await batch('Bulk');const beforeCancel=fs.readFileSync(disk),commits=calls.filter(r=>r.method==='commit_import_plan').length;await page.locator('.import-target-dialog [data-cancel]').click();
  assert.deepEqual(fs.readFileSync(disk),beforeCancel);assert.equal(calls.filter(r=>r.method==='commit_import_plan').length,commits);
  await batch('Shared');
  const sharedFirst=page.locator('.import-target-dialog fieldset').first();
  await sharedFirst.locator('select[name=target]').selectOption('new');await sharedFirst.locator('input').fill('Shared');
  await sharedFirst.locator('[data-apply-target]').click();
  for(const field of await page.locator('.import-target-dialog fieldset').all()){assert.equal(await field.locator('select[name=target]').inputValue(),'new');assert.equal(await field.locator('input').inputValue(),'Shared');}
  await page.locator('.import-target-dialog button[type=submit]').click();await page.waitForSelector('[data-confirm-shared]');
  assert.equal((await rpc('get_catalog')).accounts.length,6);await page.screenshot({path:path.join(out,'shared-confirmation.png')});
  await page.locator('[data-confirm-shared]').click();await page.locator('.import-target-dialog').waitFor({state:'detached'});await page.waitForFunction(()=>!document.getElementById('btn-merge').disabled);
  accounts=(await rpc('get_catalog')).accounts;assert.equal(accounts.length,7);const shared=accounts.find(a=>a.label==='Shared').id;
  assert.equal((await rpc('get_conversations')).filter(c=>c.account_id===shared).length,2);
  // Two equal display names require explicit selection of the real ID.
  const g2=accounts.find(a=>a.source==='grok'&&a.id!==g1).id;
  await rpc('edit_sidebar',['rename_account',{source:'grok',account_id:g1,label:'Same'}]);await rpc('edit_sidebar',['rename_account',{source:'grok',account_id:g2,label:'Same'}]);
  await page.reload();await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));await page.waitForSelector('[data-account-add="grok"]');
  await plus('grok');await page.locator('[name=label]').fill('Same');chosen=path.join(root,'input/Grok');count=scanCount();await submit();await page.waitForSelector('[data-confirm-target]');
  await page.locator('[data-confirm-target]').click();assert.equal(scanCount(),count);
  await page.locator('.import-confirm-account').selectOption(g2);await page.locator('[data-confirm-target]').click();await success();assert.equal((await rpc('get_catalog')).accounts.length,7);
  await rpc('edit_sidebar',['hide_account',{source:'grok',account_id:g1,confirmed:true}]);
  await page.reload();await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));await page.waitForSelector('[data-account-add="grok"]');
  await plus('grok');await existing(g1);await submit();await success();
  assert.equal(await page.locator('[data-account-tab="'+g1+'"]').count(),0);
  await plus('gpt');await page.setViewportSize({width:650,height:760});await page.screenshot({path:path.join(out,'account-chooser-narrow.png')});
  await page.locator('#btn-expand').click();
  await page.locator('#btn-settings').click();await page.locator('[data-k=lang][data-v=en]').click();await page.locator('.settings-close').click();await page.locator('.settings-dialog').waitFor({state:'detached'});
  assert.ok((await page.locator('.new-account-page h1').textContent()).includes('Import ChatGPT account'));
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),true);await page.screenshot({path:path.join(out,'account-chooser-en.png')});
  // T8-01: translations must preserve the request identity AND the actual committed account.
  await page.setViewportSize({width:1150,height:850});
  async function language(lang){await page.locator('#btn-settings').click();await page.locator('[data-settings-tab=general]').click();await page.locator('[data-k=lang][data-v='+lang+']').click();await page.locator('.settings-close').click();await page.locator('.settings-dialog').waitFor({state:'detached'});}
  const languageChecks=[];
  for(const [source,folder] of [['claude','Claude'],['grok','Grok'],['gpt','GPT'],['deepseek','DeepSeek']]){
    await language('zh');await page.locator('#nav-home').click();await page.waitForSelector('#btn-merge');await plus(source);
    const beforeAccounts=(await rpc('get_catalog')).accounts,target=beforeAccounts.find(a=>a.source===source).id;
    await existing(target);
    for(const lang of ['en','zh']){await language(lang);assert.equal(await page.locator('[name=target]').inputValue(),'account:'+target);}
    chosen=path.join(root,'input',folder);await submit();await success();
    assert.equal((await rpc('get_catalog')).accounts.length,beforeAccounts.length);
    assert.equal(calls.filter(c=>c.method==='scan_import').at(-1).args[0].account_id,target);
    assert.ok((await rpc('get_conversations')).some(c=>c.source===source&&c.account_id===target));
    await plus(source);const custom='Language '+source;await page.locator('[name=label]').fill(custom);
    for(const lang of ['en','zh']){await language(lang);assert.equal(await page.locator('[name=target]').inputValue(),'new');assert.equal(await page.locator('[name=label]').inputValue(),custom);}
    await submit();await success();
    const afterAccounts=(await rpc('get_catalog')).accounts,created=afterAccounts.find(a=>a.source===source&&a.label===custom);
    assert.equal(afterAccounts.length,beforeAccounts.length+1);assert.ok(created);
    assert.ok((await rpc('get_conversations')).some(c=>c.source===source&&c.account_id===created.id));
    languageChecks.push({source,existingTargetRetained:true,noExtraAccountOnExisting:true,customNameCommitted:true,bothDirections:true});
  }
  // Pending ambiguous confirmation, then confirmed identity, survive translation, cancel and failure.
  await plus('grok');await page.locator('[name=label]').fill('Same');await submit();await page.waitForSelector('[data-confirm-target]');
  await page.locator('.import-confirm-account').selectOption(g2);count=scanCount();
  for(const lang of ['en','zh']){await language(lang);assert.equal(await page.locator('.import-confirm-account').inputValue(),g2);assert.equal(scanCount(),count);}
  chosen=null;await page.locator('[data-confirm-target]').click();await page.waitForFunction(()=>document.getElementById('statusbar-msg').textContent.includes('已取消'));
  await language('en');assert.equal(await page.locator('[name=target]').inputValue(),'account:'+g2);
  const unchanged=fs.readFileSync(disk);chosen=path.join(root,'input/Claude');await submit();
  await page.waitForFunction(()=>document.getElementById('statusbar-msg').textContent.includes('match'));assert.deepEqual(fs.readFileSync(disk),unchanged);
  await language('zh');assert.equal(await page.locator('[name=target]').inputValue(),'account:'+g2);
  // Busy controls remain locked even when translation reconstructs the form.
  await page.evaluate(()=>{window.__realScan=window.pywebview.api.scan_import;window.pywebview.api.scan_import=(...args)=>new Promise(resolve=>{window.__resumeImport=()=>window.__realScan(...args).then(resolve);});});
  chosen=null;await submit();assert.equal(await page.locator('.import-back').isDisabled(),true);
  await language('en');assert.equal(await page.locator('.import-back').isDisabled(),true);assert.equal(await page.locator('[name=target]').isDisabled(),true);
  await page.evaluate(()=>window.__resumeImport());await page.waitForFunction(()=>!document.querySelector('.import-back').disabled);
  await page.evaluate(()=>window.pywebview.api.scan_import=window.__realScan);assert.equal(await page.locator('[name=target]').inputValue(),'account:'+g2);
  await language('zh');await page.locator('.import-back').click();await page.waitForSelector('#btn-merge');
  // Presentation counts use the whole archive despite the selected tab/search scope; hidden targets stay available.
  await page.locator('#search').fill('no matching conversation');await plus('claude');
  const option=page.locator('[name=target] option[value="account:'+c2+'"]'),whole=(await rpc('get_conversations')).filter(c=>c.account_id===c2).length;
  assert.ok((await option.textContent()).includes(whole+'篇对话'));assert.equal((await option.textContent()).includes(c2.slice(-6)),false);
  assert.ok((await page.locator('.import-hint').textContent()).includes('新账号仅在导入成功后保存'));
  await existing(c2);
  await page.screenshot({path:path.join(out,'t8-account-description-zh.png')});
  await page.locator('.import-back').click();await page.waitForSelector('#btn-merge');await page.locator('#search').fill('');await plus('grok');
  assert.ok((await page.locator('[name=target] option[value="account:'+g1+'"]').textContent()).includes('已从侧栏隐藏'));
  await page.locator('.import-back').click();await page.waitForSelector('#btn-merge');
  // A directly opened import route has a deterministic home fallback.
  await page.reload();await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));await page.waitForSelector('#btn-merge');
  await page.evaluate(()=>location.hash=encodeURIComponent('r/'+JSON.stringify({kind:'new-account',source:'gpt'})));await page.waitForSelector('.import-back');
  await page.locator('.import-back').click();await page.waitForSelector('#btn-merge');
  // Gemini uses the shared homepage import and the sidebar account workflow.
  const geminiRoot=path.join(root,'input/Gemini');
  async function activities(){
    await page.locator('#btn-settings').click();
    await page.locator('[data-settings-tab=other]').click();
    await page.locator('#gemini-activity-title').waitFor();
  }
  await activities();
  assert.match(await page.locator('.gemini-load-status').textContent(),/导入 Gemini/);
  assert.equal(await page.locator('#gemini-account').count(),0);
  await page.locator('.settings-close').click();
  assert.deepEqual(await page.locator('.home-actions > button').evaluateAll(buttons=>buttons.map(button=>button.id)),['btn-merge','btn-export']);
  await plus('gemini');
  assert.match(await page.locator('.import-hint').textContent(),/Takeout/);
  await page.locator('[name=label]').fill('Gemini fixture');
  chosen=geminiRoot;await page.locator('.import-input-actions button').first().click();await success();
  const geminiAid=(await rpc('get_catalog')).accounts.find(a=>a.label==='Gemini fixture').id;
  assert.equal(await page.locator('[data-source-base=gemini]').textContent(),'Gemini');
  await plus('gemini');await existing(geminiAid);await language('en');
  assert.equal(await page.locator('[name=target]').inputValue(),'account:'+geminiAid);
  const beforeGeminiRepeat=fs.readFileSync(disk);
  chosen=path.join(geminiRoot,'Takeout/My Activity/Gemini Apps/localized.json');
  await page.locator('[data-input-kind=file]').click();await success();
  assert.equal(calls.filter(c=>c.method==='scan_import').at(-1).args[0].input_kind,'file');
  assert.deepEqual(fs.readFileSync(disk),beforeGeminiRepeat);
  await batch('Gemini');
  assert.equal(await page.locator('.import-target-dialog fieldset').count(),1);
  await page.locator('.import-target-dialog select[name=target]').selectOption('account:'+geminiAid);
  await page.locator('.import-target-dialog button[type=submit]').click();
  await page.locator('.import-target-dialog').waitFor({state:'detached'});
  await page.waitForFunction(()=>!document.querySelector('#btn-merge').disabled);
  assert.match(await page.locator('#statusbar-msg').innerText(),/Merged:/);
  assert.deepEqual(fs.readFileSync(disk),beforeGeminiRepeat);
  assert.deepEqual(await page.locator('.home-actions > button').evaluateAll(buttons=>buttons.map(button=>button.id)),['btn-merge','btn-export']);
  assert.equal(await page.locator('#app').getByText('Gemini activities',{exact:true}).count(),0);
  assert.equal(await page.locator('[data-key="s|gemini"] .t-head a').count(),0);
  await activities();
  assert.equal(await page.locator('#gemini-account').inputValue(),geminiAid);
  const metrics=page.locator('.gemini-metrics');
  await metrics.waitFor();
  assert.deepEqual(await metrics.locator('dd').allTextContents(),['4','1','1','1','1']);
  assert.equal(await page.locator('.gemini-section[open]').count(),0);
  await page.locator('[data-gemini-section=details] summary').first().click();
  await page.getByText(/HTML blocks 3/).waitFor();
  await page.locator('[data-gemini-section=special] summary').first().click();
  await page.getByRole('heading',{name:'Gemini historical actions'}).waitFor();
  await page.getByText(/Local original missing/).waitFor();
  await page.locator('.gemini-overview a.att').click();await page.locator('.att-img').waitFor();
  await page.getByRole('link',{name:'Back to Gemini activities'}).click();
  await page.getByRole('heading',{name:'Gemini historical actions'}).waitFor();
  assert.equal(await page.locator('#gemini-account').inputValue(),geminiAid);
  const pending=page.locator('[data-gemini-section=pending]');
  await pending.locator(':scope > summary').click();
  assert.equal(await pending.locator('.gemini-related[open]').count(),0);
  await pending.locator('.gemini-related > summary').click();
  assert.equal(await pending.locator('.gemini-related a:visible').count(),2);
  await pending.locator('.gemini-related a').first().click();
  await page.locator('.conv-title').waitFor();
  assert.equal(await page.locator('.conv-header').getByText(/Original ID|Gemini activities|Pending associations/).count(),0);
  await activities();
  await pending.getByRole('link',{name:'View conversation'}).click();
  await page.getByText('Gemini second block',{exact:true}).waitFor();
  assert.equal(await page.locator('.settings-dialog').count(),0);
  await page.locator('#search').fill('Gemini second block');
  await page.locator('.t-item').filter({hasText:'Gemini shared needle'}).waitFor();
  await page.locator('#search').fill('');
  await page.locator('#btn-project-search').click();
  await page.locator('.project-query').fill('Gemini second block');
  await page.locator('.project-result').filter({hasText:'Gemini shared needle'}).waitFor();
  await page.keyboard.press('Escape');
  await page.locator('#nav-home').click();await page.locator('#btn-export').click();
  await page.locator('[data-exp-src=gemini]').click();
  await page.getByText(/Gemini special activity records: 2/).waitFor();
  await page.locator('#btn-settings').click();await page.locator('[data-settings-tab=compatibility]').click();
  await page.locator('.diagnostic-gemini-counts').waitFor();
  assert.match(await page.locator('.diagnostic-gemini-counts').innerText(),/HTML blocks 3/);
  await page.locator('[data-settings-tab=operations]').click();
  await page.waitForFunction(()=>document.querySelector('.operation-content')?.textContent.includes('platform=gemini'));
  await page.locator('.settings-close').click();

  await plus('gemini');await page.locator('[name=label]').fill('Gemini other fixture');
  chosen=path.join(root,'input/GeminiOther');
  await page.locator('.import-input-actions button').first().click();await success();
  const secondAid=(await rpc('get_catalog')).accounts.find(a=>a.label==='Gemini other fixture').id;
  await language('zh');await activities();await metrics.waitFor();
  assert.equal(await page.locator('#gemini-account').inputValue(),geminiAid);
  await page.locator('#gemini-account').selectOption(secondAid);await metrics.waitFor();
  assert.deepEqual(await metrics.locator('dd').allTextContents(),['1','0','0','0','0']);
  await page.locator('[data-gemini-section=special] summary').first().click();
  await page.getByText(/Cleared previous feedback/).waitFor();
  assert.equal(await page.getByText(/Selected preferred draft/).count(),0);
  await page.locator('#gemini-account').selectOption(geminiAid);await metrics.waitFor();
  await page.screenshot({path:path.join(out,'gemini-settings-wide.png')});
  await page.setViewportSize({width:480,height:820});
  assert.equal(await page.locator('.gemini-overview').evaluate(n=>n.scrollWidth<=n.clientWidth+1),true);
  assert.equal(await page.locator('.settings-content').evaluate(n=>n.scrollWidth<=n.clientWidth+1),true);
  await page.screenshot({path:path.join(out,'gemini-settings-narrow.png')});

  // An older settings response must never replace the latest account or recreate a disposed tab.
  await page.evaluate(aid=>{const real=window.pywebview.api.get_gemini_overview;
    window.pywebview.api.get_gemini_overview=(...args)=>args[0]===aid?
      new Promise(resolve=>{window.__releaseGemini=()=>real(...args).then(resolve);}):real(...args);
  },secondAid);
  await page.locator('#gemini-account').selectOption(secondAid);
  await page.waitForFunction(()=>typeof window.__releaseGemini==='function');
  await page.locator('#gemini-account').selectOption(geminiAid);await metrics.waitFor();
  await page.evaluate(()=>window.__releaseGemini());
  assert.deepEqual(await metrics.locator('dd').allTextContents(),['4','1','1','1','1']);
  await page.evaluate(()=>{window.__releaseGemini=null;});
  await page.locator('#gemini-account').selectOption(secondAid);
  await page.waitForFunction(()=>typeof window.__releaseGemini==='function');
  await page.locator('[data-settings-tab=general]').click();
  await page.evaluate(()=>window.__releaseGemini());
  assert.equal(await page.locator('.gemini-overview').count(),0);
  await page.locator('.settings-close').click();
  await page.evaluate(aid=>{location.hash='g/'+aid;},geminiAid);
  await metrics.waitFor();
  assert.equal(await page.locator('#gemini-account').inputValue(),geminiAid);
  assert.equal(await page.evaluate(()=>location.hash),'');
  assert.deepEqual(await page.evaluate(()=>window.__t_missing),[]);
  fs.writeFileSync(path.join(out,'gemini-platform.json'),JSON.stringify({realApi:true,settingsOnly:true,emptyState:true,
    explicitJson:true,existingTargetBilingual:true,relatedIdsInSettings:true,standardReader:true,attachmentReturn:true,
    twoSearches:true,accountIsolation:true,staleAccountAndTab:true,exportPreview:true,diagnosticCounts:true,
    operationLog:true,narrow:true,outbound,errors},null,2));
  fs.writeFileSync(path.join(out,'language-account-identity.json'),JSON.stringify({languageChecks,confirmationPreserved:true,cancelFailureRetainTarget:true,busyTranslationLocked:true,fullArchiveCounts:true,hiddenTargetLabel:true,directRouteBackHome:true},null,2));
  assert.deepEqual(errors,[]);assert.equal(outbound,0);assert.equal(stderr,'');
  fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify({ok:true,realApi:true,outbound,errors,existingEmpty:true,sameNameConfirmation:true,ambiguousNameById:true,mismatchNoWrite:true,cancelNoWrite:true,bulkIdentity:true,sharedAccount:true,languageActualIdentityFourProviders:true,confirmationState:true,busyTranslation:true,accountDescription:true,backHome:true},null,2));
  console.log('Real API account import, explicit same-name targets, bulk transaction and failure guards: PASS');
 }finally{await browser.close();child.stdin.end();}
})().catch(e=>{console.error(e);process.exitCode=1;});

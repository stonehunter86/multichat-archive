// Actual frontend/catalog API on synthetic files; summaries must never write data.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {spawn}=require('node:child_process'),{pathToFileURL}=require('node:url'),{chromium}=require('playwright');
const out=process.env.MCA_TEST_OUTPUT || path.resolve(__dirname,'../../测试输出/当前运行/test_sidebar_summary_ui');
(async()=>{
 fs.mkdirSync(out,{recursive:true});const root=fs.mkdtempSync(path.join(out,'synthetic-'));
 const code=String.raw`
import sys,json,copy,zipfile
from pathlib import Path
sys.path[:0]=[sys.argv[1],sys.argv[2]]
import test_archive_export as f,test_catalog as m,core,catalog,sidebar
case=f.ArchiveTests();fixture_root=Path(sys.argv[3]);generation=0
def reset(mode):
 global lib,accounts,api,data,state,generation
 lib=core.Archive();accounts=[]
 if mode not in ('empty','groups'):
  for source,label in [('claude','1'),('claude','2'),('claude','Empty'),('deepseek','1'),('grok','Empty')]:
   lib,a=catalog.create_account(lib,source,label);accounts.append(a)
  for a in ([] if mode=='accounts' else [accounts[0],accounts[1],accounts[3]]):
   supp=m.supplements('Synthetic summary material')
   if a==accounts[0]:
    supp['projects'][0]['docs'].append(dict(uuid='d2',filename='two.txt',content='Synthetic document',created_at=''))
    supp['memories'].append(dict(uuid='/memory.md',path='/memory.md',content='Synthetic global memory',updated_at='',scope='global'))
   if mode=='projects':
    supp['memories']=[];supp['projects'][0]['docs']=[]
   elif mode=='documents':supp['memories']=[]
   elif mode=='memories':
    supp['projects']=[];supp['memories']=[dict(uuid='/memory-only.md',path='/memory-only.md',content='Synthetic memory',updated_at='',scope='global')]
   lib,_=catalog.merge_supplements(lib,supp,a['id'],source=a['source'])
  if mode in ('populated','scoped'):
   for a,uid in [(accounts[0],'one'),(accounts[0],'two'),(accounts[1],'three')]:
    row=f.conv(uid=uid,source=a['source'],text='summary needle');row['account_id']=a['id'];lib.append(row)
   legacy=f.conv(uid='legacy',source='claude',text='summary needle');legacy.pop('source');lib.append(legacy)
   if mode=='populated':lib.append(f.conv(uid='gpt-legacy',source='gpt',text='summary needle'))
 generation+=1;case.root=fixture_root/(str(generation)+'-'+mode);case.root.mkdir()
 api=case.api(lib);data=api._library.__globals__['DATA_JSON'];state=data.parent/'sidebar.json'
 core.save_library(lib,data);api._lib=lib
 if accounts:sidebar.change(state,lib,'hide_account',dict(source='claude',account_id=accounts[1]['id'],confirmed=True))
 if mode=='groups':sidebar.change(state,lib,'create_group',dict(source='grok',label='Grok'))
 return {'accounts':accounts}
reset('populated')
for line in sys.stdin:
 try:
  q=json.loads(line);method=q['method']
  if method=='_reset':result=reset(q['args'][0])
  elif method=='_prepare_import':
   src=case.root/'input';src.mkdir();(src/'conversations.json').write_text('[]',encoding='utf-8')
   with zipfile.ZipFile(src/'projects-000.zip','w') as z:z.writestr('projects/p.json',json.dumps(m.supplements()['projects'][0]))
   api._pick_dir=lambda initial:src
   result=True
  else:result=getattr(api,method)(*q.get('args',[]))
  print(json.dumps({'id':q['id'],'result':result}),flush=True)
 except Exception as e:print(json.dumps({'id':q['id'],'error':str(e)}),flush=True)
`;
 const child=spawn(process.env.MCA_PYTHON,['-X','utf8','-B','-u','-c',code,path.resolve(__dirname,'../v2'),__dirname,root],{stdio:['pipe','pipe','pipe']});
 let buffer='',seq=0,stderr='',childError=null;const pending=new Map();child.stdout.setEncoding('utf8');child.stderr.on('data',s=>stderr+=s);
 child.stdout.on('data',s=>{buffer+=s;let i;while((i=buffer.indexOf('\n'))>=0){const r=JSON.parse(buffer.slice(0,i));buffer=buffer.slice(i+1);const p=pending.get(r.id);if(p){pending.delete(r.id);r.error?p.reject(Error(r.error)):p.resolve(r.result);}}});
 child.on('exit',()=>{childError=Error(stderr||'Fixture exited');for(const p of pending.values())p.reject(childError);pending.clear();});
 function rpc(method,args=[]){if(childError)return Promise.reject(childError);return new Promise((resolve,reject)=>{const id=++seq;pending.set(id,{resolve,reject});child.stdin.write(JSON.stringify({id,method,args})+'\n');});}
 function snapshot(){const hashes={};function walk(dir){for(const e of fs.readdirSync(dir,{withFileTypes:true})){const p=path.join(dir,e.name);if(e.isDirectory())walk(p);else hashes[path.relative(root,p)]=crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');}}walk(root);return hashes;}
 const browser=await chromium.launch({headless:true,executablePath:process.env.MCA_BROWSER_EXE,args:['--disable-background-networking','--no-first-run']});
 try{
  await rpc('get_catalog');const page=await browser.newPage({viewport:{width:1150,height:850}}),errors=[];let outbound=0;
  page.on('pageerror',e=>errors.push(e.message));await page.route(/^https?:/,r=>{outbound++;return r.abort();});
  await page.exposeFunction('__api',rpc);await page.addInitScript(()=>{
   const api={};for(const method of ['ensure_vault','get_conversations','get_conversation','get_catalog','get_sidebar','edit_sidebar','search','project_search'])api[method]=(...args)=>window.__api(method,args);
   api.get_settings=async()=>({lang:'zh'});api.save_settings=async()=>({ok:true});window.pywebview={api};
   api.scan_import=async()=>{const result=await window.__api('scan_import',[{source:'claude',new_label:'Imported material'}]);window.__importResult=result;return result;};
   const catalog=api.get_catalog;api.get_catalog=async(...args)=>{
    if(window.__holdCatalog){window.__catalogStarted=true;await new Promise(resolve=>window.__releaseCatalog=resolve);}
    if(window.__failCatalog)throw Error('Synthetic catalog read failed');return catalog(...args);
   };
  });
  const url=pathToFileURL(path.resolve(__dirname,'../v2/web/index.html')).href,dialog=page.locator('.sidebar-summary-dialog');
  const base=s=>page.locator('[data-source-base="'+s+'"]');let english=false;
  async function load(){await page.goto(url);await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));await page.waitForSelector('#btn-export:not(:disabled)');english=false;}
  async function open(source){await base(source).click({button:'right'});await page.getByRole('menuitem',{name:english?'Summary':'摘要',exact:true}).click();await dialog.waitFor({state:'visible'});}
  async function close(){await dialog.locator('[data-summary-close]').click();await dialog.waitFor({state:'detached'});}
  async function text(){return dialog.locator('.sidebar-summary-body').textContent();}
  const expected={claude:'账号3个 · 对话4篇\n项目2个 · 文档3份 · 记忆3条',deepseek:'账号1个 · 对话0篇\n项目1个 · 文档1份 · 记忆1条',gpt:'账号0个 · 对话1篇\n项目0个 · 文档0份 · 记忆0条',grok:'账号1个 · 对话0篇\n项目0个 · 文档0份 · 记忆0条'};
  await load();const before=snapshot(),cat=await rpc('get_catalog'),a=cat.accounts.find(a=>a.source==='claude'&&a.label==='1'),hidden=cat.accounts.find(a=>a.source==='claude'&&a.label==='2');
  assert.equal(await page.locator('[data-account-tab="'+hidden.id+'"]').count(),0);
  await base('claude').hover();assert.equal(await dialog.count(),0);await page.locator('[data-account-tab="'+a.id+'"]').click({button:'right'});assert.equal(await page.getByRole('menuitem',{name:'摘要',exact:true}).count(),0);await page.keyboard.press('Escape');
  for(const source of Object.keys(expected)){await open(source);assert.equal(await text(),expected[source]);await close();}
  await page.locator('[data-account-tab="'+a.id+'"]').click();await page.locator('#search').fill('no matches');await page.waitForFunction(()=>document.querySelector('.t-empty')?.textContent.includes('no matches'));
  const route=await page.evaluate(()=>location.hash);await open('claude');assert.equal(await text(),expected.claude);
  await dialog.locator('p').click();assert.equal(await dialog.isVisible(),true);await page.waitForTimeout(3300);assert.equal(await dialog.isVisible(),true);
  const selection=await dialog.locator('p').evaluate(n=>{const s=getSelection();s.removeAllRanges();const r=document.createRange();r.selectNodeContents(n);s.addRange(r);return s.toString();});assert.equal(selection,expected.claude);
  await page.keyboard.press('Tab');assert.equal(await dialog.evaluate(n=>n.contains(document.activeElement)),true);await page.keyboard.press('Shift+Tab');assert.equal(await dialog.evaluate(n=>n.contains(document.activeElement)),true);
  await page.screenshot({path:path.join(out,'summary-zh.png')});await close();assert.equal(await page.evaluate(()=>document.activeElement.dataset.sourceBase),'claude');
  assert.equal(await page.locator('#search').inputValue(),'no matches');assert.equal(await page.evaluate(()=>location.hash),route);assert.equal(await page.locator('[data-account-tab="'+a.id+'"] ').getAttribute('aria-selected'),'true');
  await open('claude');await page.mouse.click(5,5);await dialog.waitFor({state:'detached'});await open('claude');await page.keyboard.press('Escape');await dialog.waitFor({state:'detached'});
  // A pending archive refresh may replace the original context-menu anchor.
  await open('claude');await page.evaluate(()=>{window.__oldSummaryAnchor=document.querySelector('[data-source-base="claude"]');window.dispatchEvent(new Event('pywebviewready'));});
  await page.waitForFunction(()=>window.__oldSummaryAnchor!==document.querySelector('[data-source-base="claude"]')&&!document.querySelector('#btn-export').disabled);
  await close();assert.equal(await page.evaluate(()=>document.activeElement.dataset.sourceBase),'claude');
  assert.deepEqual(snapshot(),before);
  // Reading/scroll must survive the dialog; source totals ignore account/month filters.
  await page.locator('#search').fill('');await page.waitForSelector('.t-item',{state:'attached'});const rows=await rpc('get_conversations'),row=rows.find(c=>c.account_id===a.id);
  await page.locator('[data-id="'+row.id+'"]').evaluate(n=>n.click());await page.waitForSelector('.conv-title');
  const readRoute=await page.evaluate(()=>location.hash),scroll=await page.locator('#main').evaluate(n=>{n.scrollTop=30;return n.scrollTop;});await open('claude');assert.equal(await text(),expected.claude);await close();
  assert.equal(await page.evaluate(()=>location.hash),readRoute);assert.equal(await page.locator('#main').evaluate(n=>n.scrollTop),scroll);
  // Renaming the platform is presentation only; HTML in the label remains text.
  await rpc('edit_sidebar',['rename_group',{source:'claude',label:'研究 <img src=x> Platform group with a very long display name'}]);await load();const renamedBefore=snapshot();
  await page.setViewportSize({width:380,height:680});await page.locator('#btn-expand').click();await open('claude');assert.ok((await dialog.locator('h2').textContent()).startsWith('研究 <img src=x>'));assert.equal(await dialog.locator('img').count(),0);assert.equal(await text(),expected.claude);
  assert.equal(await dialog.evaluate(n=>n.scrollWidth>n.clientWidth),false);await page.screenshot({path:path.join(out,'summary-long-label-narrow.png')});await close();assert.deepEqual(snapshot(),renamedBefore);
  await page.setViewportSize({width:1150,height:850});await page.locator('#btn-settings').click();await page.locator('[data-k=lang][data-v=en]').click();await page.locator('.settings-close').click();await page.locator('.settings-dialog').waitFor({state:'detached'});english=true;
  await page.setViewportSize({width:380,height:680});await page.locator('#btn-expand').click();await open('deepseek');assert.equal(await dialog.locator('h2').textContent(),'DeepSeek summary');assert.equal(await text(),'Accounts: 1 · Conversations: 0\nProjects: 1 · Documents: 1 · Memories: 1');assert.equal(await dialog.evaluate(n=>n.scrollWidth>n.clientWidth),false);await page.screenshot({path:path.join(out,'summary-en-narrow.png')});await close();assert.deepEqual(snapshot(),renamedBefore);
  // Reload from changed actual files; then all-empty and materials-only archives.
  await page.setViewportSize({width:1150,height:850});await rpc('_reset',['materials']);await load();const materialsBefore=snapshot();await open('claude');assert.equal(await text(),expected.claude.replace('对话4篇','对话0篇'));await close();assert.deepEqual(snapshot(),materialsBefore);
  const emptyObserved={tree:await page.locator('.t-empty').textContent(),home:await page.locator('.home-card').textContent()};
  fs.writeFileSync(path.join(out,'materials-empty-state.json'),JSON.stringify(emptyObserved,null,2));
  assert.equal(emptyObserved.tree,'暂无对话','A material-only archive is not an empty library');
  assert.equal(emptyObserved.home,'已导入项目资料或记忆，暂无对话');
  await rpc('_reset',['empty']);await load();const emptyBefore=snapshot();await open('claude');assert.equal(await text(),'账号0个 · 对话0篇\n项目0个 · 文档0份 · 记忆0条');await close();assert.deepEqual(snapshot(),emptyBefore);
  const emptyStates=[];
  async function language(lang){await page.locator('#btn-settings').click();await page.locator('[data-k=lang][data-v='+lang+']').click();await page.locator('.settings-close').click();await page.locator('.settings-dialog').waitFor({state:'detached'});english=lang==='en';}
  for(const mode of ['empty','accounts','groups','projects','documents','memories','materials']){
   await rpc('_reset',[mode]);await load();const unchanged=snapshot(),content=!['empty','accounts','groups'].includes(mode);
   assert.equal(await page.locator('.t-empty').textContent(),content?'暂无对话':'库为空,点「导入文件」');
   assert.equal(await page.locator('.home-card').textContent(),content?'已导入项目资料或记忆，暂无对话':'点下方「导入文件」导入你的第一批对话');
   await language('en');assert.equal(await page.locator('.t-empty').textContent(),content?'No conversations yet':'Library is empty — click "Import Files"');
   assert.equal(await page.locator('.home-card').textContent(),content?'Project materials or memories are available; no conversations yet.':'Click "Import Files" below to import your first conversations');
   await page.locator('#search').fill('absent');await page.waitForFunction(()=>document.querySelector('.t-empty')?.textContent==='No conversations matching "absent"');
   await page.locator('#search').fill('');
   if(mode==='materials'){
    await page.setViewportSize({width:480,height:760});await page.screenshot({path:path.join(out,'materials-home-en-narrow.png')});
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),true);await page.locator('#btn-expand').click();await language('zh');
    await page.screenshot({path:path.join(out,'materials-home-zh-narrow.png')});await page.setViewportSize({width:1150,height:850});
   }
   assert.deepEqual(snapshot(),unchanged);emptyStates.push({mode,content,bilingual:true,searchPriority:true,readonly:true});
  }
  await rpc('_reset',['scoped']);await load();const scopeBefore=snapshot(),scopeCatalog=await rpc('get_catalog');
  const emptyAccount=scopeCatalog.accounts.find(a=>a.source==='claude'&&a.label==='Empty');
  await page.locator('[data-account-tab="'+emptyAccount.id+'"]').click();assert.equal(await page.locator('.t-empty').textContent(),'当前范围暂无对话');assert.equal(await page.locator('.home-card').count(),0);
  await language('en');assert.equal(await page.locator('.t-empty').textContent(),'No conversations in the current view');
  assert.equal(await page.locator('[data-account-tab="'+emptyAccount.id+'"]').getAttribute('aria-selected'),'true');
  await page.locator('#search').fill('absent');await page.waitForFunction(()=>document.querySelector('.t-empty')?.textContent.includes('absent'));
  await page.locator('#search').fill('');assert.equal(await page.locator('.t-empty').textContent(),'No conversations in the current view');
  await base('claude').click();assert.equal(await page.locator('.t-empty').count(),0);assert.deepEqual(snapshot(),scopeBefore);
  // Unknown catalog contents never turn into a false empty-library guide.
  await rpc('_reset',['materials']);await page.goto(url);await page.evaluate(()=>{window.__holdCatalog=true;window.dispatchEvent(new Event('pywebviewready'));});
  await page.waitForFunction(()=>window.__catalogStarted);const loadingBefore=snapshot();await language('en');
  assert.equal((await page.locator('#app').textContent()).includes('import your first conversations'),false);assert.equal((await page.locator('#tree').textContent()).includes('Library is empty'),false);
  await page.evaluate(()=>window.__releaseCatalog());await page.waitForSelector('#btn-export:not(:disabled)');
  assert.equal(await page.locator('.home-card').textContent(),'Project materials or memories are available; no conversations yet.');assert.deepEqual(snapshot(),loadingBefore);
  await page.goto(url);await page.evaluate(()=>{window.__failCatalog=true;window.dispatchEvent(new Event('pywebviewready'));});
  await page.waitForFunction(()=>document.querySelector('#statusbar-msg')?.textContent.includes('Synthetic catalog read failed'));
  assert.equal(await page.locator('#statusbar').isVisible(),true);assert.equal(await page.locator('#btn-export').count(),0);
  assert.equal((await page.locator('#app').textContent()).includes('第一批对话'),false);assert.deepEqual(snapshot(),loadingBefore);
  // A real materials-only import must replace the initial guide without a page reload.
  await rpc('_reset',['empty']);await load();await rpc('_prepare_import');const importBefore=snapshot();
  await page.locator('#btn-merge').click();await page.waitForFunction(()=>window.__importResult);
  const imported=await page.evaluate(()=>window.__importResult);assert.equal(imported.error_code,undefined);
  await page.waitForFunction(()=>document.querySelector('.home-card')?.textContent==='已导入项目资料或记忆，暂无对话');
  assert.equal(await page.locator('.t-empty').textContent(),'暂无对话');assert.equal((await rpc('get_conversations')).length,0);assert.equal((await rpc('get_catalog')).projects.length,1);
  const importAfter=snapshot();for(const [file,hash] of Object.entries(importBefore))if(file.includes(path.sep+'input'+path.sep))assert.equal(importAfter[file],hash);
  fs.writeFileSync(path.join(out,'empty-state-checks.json'),JSON.stringify({emptyStates,emptyScope:true,loadingNotEmpty:true,readErrorVisible:true,readonlyScenariosUnchanged:true,actualMaterialsImportRefresh:true,imported},null,2));
  assert.deepEqual(errors,[]);assert.equal(outbound,0);assert.equal(stderr,'');assert.deepEqual(await page.evaluate(()=>window.__t_missing),[]);
  fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify({ok:true,realApi:true,realCatalog:true,syntheticOnly:true,readonlyScenariosUnchanged:true,actualMaterialsImportRefresh:true,expected,hiddenAndEmptyAccountsIncluded:true,unmarkedNotInventedAsAccount:true,ignoresSearchAndAccountFilter:true,materialsOnly:true,emptyArchive:true,freshReload:true,closeXOutsideEscape:true,insideClickAndNoTimeout:true,keyboardFocusAndSelectableText:true,anchorRefreshFocusRestored:true,readingUnchanged:true,escapedDisplayName:true,bilingualNarrow:true,accountMenuUnchanged:true,errors,outbound},null,2));
  console.log('Sidebar summary: actual catalog totals, filtering independence, readonly modal and bilingual/narrow interactions: PASS');
 }finally{await browser.close();child.stdin.end();child.kill();}
})().catch(e=>{console.error(e);process.exitCode=1;});

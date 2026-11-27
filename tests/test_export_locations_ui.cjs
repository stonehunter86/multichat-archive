// Actual frontend + API + exporter + index. Synthetic files; native Explorer launch is replaced.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {spawn}=require('node:child_process'),{pathToFileURL}=require('node:url'),{chromium}=require('playwright');
const out=process.env.MCA_TEST_OUTPUT || path.resolve(__dirname,'../../测试输出/当前运行/test_export_locations_ui');
(async()=>{
 fs.mkdirSync(out,{recursive:true});const root=fs.mkdtempSync(path.join(out,'synthetic-'));
 const code=String.raw`
import sys,json,os
from pathlib import Path
sys.path[:0]=[sys.argv[1],sys.argv[2]]
import test_archive_export as f,core,catalog
case=f.ArchiveTests();case.root=Path(sys.argv[3]);lib=core.Archive();accounts=[]
for source,label in [('claude','1'),('claude','2'),('grok','1'),('gpt','Empty'),('deepseek','Empty')]:
 lib,a=catalog.create_account(lib,source,label);accounts.append(a)
for a in accounts[:3]:
 row=f.conv(source=a['source'],text='needle');row['account_id']=a['id'];lib.append(row)
api=case.api(lib);data=api._library.__globals__['DATA_JSON'];core.save_library(lib,data)
opened=[];fail_open=False
def open_folder(p):
 if fail_open:raise OSError('synthetic ShellExecute failure')
 opened.append(p)
os.startfile=open_folder
atomic=core.atomic_write;fail_history=False
def write(p,b):
 if fail_history and Path(p)==data.parent/'export-history.json':raise OSError('synthetic history write failure')
 return atomic(p,b)
core.atomic_write=write
for line in sys.stdin:
 try:
  q=json.loads(line);method=q['method']
  if method=='_opened':result=opened
  elif method=='_fail_history':fail_history=q['args'][0];result=True
  elif method=='_fail_open':fail_open=q['args'][0];result=True
  elif method=='_restart':api=case.api(core.load_library(data));result=True
  else:result=getattr(api,method)(*q.get('args',[]))
  print(json.dumps({'id':q['id'],'result':result}),flush=True)
 except Exception as e:print(json.dumps({'id':q['id'],'error':str(e)}),flush=True)
`;
 const child=spawn(process.env.MCA_PYTHON,['-X','utf8','-B','-u','-c',code,path.resolve(__dirname,'../v2'),__dirname,root],{stdio:['pipe','pipe','pipe']});
 let buffer='',seq=0,stderr='';const pending=new Map();child.stdout.setEncoding('utf8');child.stderr.on('data',v=>stderr+=v);
 child.stdout.on('data',v=>{buffer+=v;let i;while((i=buffer.indexOf('\n'))>=0){const r=JSON.parse(buffer.slice(0,i));buffer=buffer.slice(i+1);const p=pending.get(r.id);if(p){pending.delete(r.id);r.error?p.reject(Error(r.error)):p.resolve(r.result);}}});
 child.on('exit',()=>{for(const p of pending.values())p.reject(Error(stderr));pending.clear();});
 function rpc(method,args=[]){return new Promise((resolve,reject)=>{const id=++seq;pending.set(id,{resolve,reject});child.stdin.write(JSON.stringify({id,method,args})+'\n');});}
 const browser=await chromium.launch({headless:true,executablePath:process.env.MCA_BROWSER_EXE,args:['--disable-background-networking','--disable-component-update','--no-first-run']});
 try{
  const page=await browser.newPage({viewport:{width:1150,height:850}}),errors=[];let outbound=0,english=false;
  page.on('pageerror',e=>errors.push(e.message));await page.route(/^https?:/,async r=>{outbound++;await r.abort();});
  await page.exposeFunction('__api',rpc);await page.addInitScript(()=>{
   const api={};for(const method of ['ensure_vault','get_conversations','get_conversation','get_catalog','get_sidebar','edit_sidebar','search','project_search','export_md','export_project_md','preview_export','preview_project_export','get_export_locations','open_export_folder','open_export_result'])api[method]=(...args)=>window.__api(method,args);
   api.get_settings=async()=>({lang:'zh'});api.save_settings=async()=>({ok:true});window.pywebview={api};
   window.__openReplies=[];const open=api.open_export_folder;api.open_export_folder=async(...args)=>{const result=await open(...args);window.__openReplies.push(result);return result;};
   window.__exports=[];for(const method of ['export_md','export_project_md']){const run=api[method];api[method]=async(...args)=>{const result=await run(...args);window.__exports.push(result);return result;};}
  });
  const url=pathToFileURL(path.resolve(__dirname,'../v2/web/index.html')).href;
  await rpc('get_catalog'); // Wait for the synthetic API to finish creating its archive.
  const originalData=fs.readFileSync(path.join(root,'vault/data.json'));
  await page.goto(url);await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));await page.waitForSelector('[data-account-tab]');
  const accounts=(await rpc('get_catalog')).accounts,a=accounts.find(x=>x.source==='claude'&&x.label==='1'),g=accounts.find(x=>x.source==='grok');
  const cs=await rpc('get_conversations'),ids=[cs.find(c=>c.account_id===a.id).id,cs.find(c=>c.account_id===g.id).id];
  const tab=aid=>page.locator('[data-account-tab="'+aid+'"]');
  async function menu(target){await target.click({button:'right'});await page.getByRole('menuitem',{name:english?'View backup export locations':'查看备份导出位置',exact:true}).click();}
  async function ordinary(source){await page.locator('#nav-home').click();await page.waitForSelector('#btn-export');await page.locator('#btn-export').click();if(source)await page.locator('[data-exp-src="'+source+'"]').click();await page.locator('#btn-export-go').click();await page.waitForFunction(()=>!document.querySelector('#btn-export').disabled);}
  for(const source of ['claude','grok','gpt','deepseek']){
   await menu(page.locator('[data-source-base="'+source+'"]'));await page.waitForSelector('.export-locations-dialog[open]');
   assert.ok((await page.locator('.export-locations-dialog').textContent()).includes('导入对话不会自动生成MD'));
   assert.equal(await page.locator('.export-location').count(),0);await page.keyboard.press('Escape');await page.locator('.export-locations-dialog').waitFor({state:'detached'});
  }
  assert.deepEqual(await rpc('_opened'),[]);assert.equal(fs.existsSync(path.join(root,'vault/export-history.json')),false);
  await ordinary('claude');const normal=(await rpc('get_export_locations',['claude',a.id])).locations[0];
  const ordinaryResult=await page.evaluate(()=>window.__exports.at(-1));
  await page.locator('.export-open-result').click();await page.waitForFunction(()=>document.getElementById('statusbar-msg').textContent.includes('已打开MD'));
  assert.equal((await rpc('_opened')).at(-1),ordinaryResult.path);
  await menu(tab(a.id));await page.waitForFunction(()=>window.__openReplies.length===1);
  assert.equal((await rpc('_opened')).at(-1),normal.path);assert.equal(await page.locator('.export-locations-dialog').count(),0);
  await menu(page.locator('[data-source-base="claude"]'));await page.waitForFunction(()=>window.__openReplies.length===2);
  assert.equal((await rpc('_opened')).at(-1),path.dirname(normal.path));
  await rpc('_fail_open',[true]);await menu(tab(a.id));await page.waitForSelector('.export-locations-dialog[open]');
  assert.ok((await page.locator('.export-locations-dialog [role=alert]').textContent()).includes('synthetic ShellExecute failure'));
  assert.equal(await page.locator('.export-location-path').inputValue(),normal.path);
  await page.locator('.export-location-path').click();assert.equal(await page.locator('.export-location-path').evaluate(n=>n.selectionEnd-n.selectionStart),normal.path.length);
  await rpc('_fail_open',[false]);await page.locator('.export-location').click();await page.locator('.export-locations-dialog').waitFor({state:'detached'});
  await rpc('_fail_open',[true]);await menu(tab(a.id));await page.waitForSelector('.export-locations-dialog[open]');
  fs.renameSync(normal.path,normal.path+'-changed-after-list');await rpc('_fail_open',[false]);
  await page.locator('.export-location').click();await page.waitForFunction(()=>document.querySelector('.export-locations-dialog [role=alert]').textContent.includes('失效'));
  assert.equal(await page.locator('.export-location').isDisabled(),true);fs.renameSync(normal.path+'-changed-after-list',normal.path);
  await page.keyboard.press('Escape');await page.locator('.export-locations-dialog').waitFor({state:'detached'});
  await rpc('_restart'); // New API reads the persisted synthetic library and location index.
  await page.reload();await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));await page.waitForSelector('[data-account-tab]');
  const flat=await rpc('export_project_md',[ids]);await menu(tab(a.id));await page.waitForSelector('.export-locations-dialog[open]');
  assert.equal(await page.locator('.export-location').count(),2);assert.equal(await page.locator('.export-location-path').first().inputValue(),flat.path);
  assert.ok((await page.locator('.export-location').first().textContent()).includes('共享目录'));
  await page.locator('[data-export-close]').focus();await page.keyboard.press('Tab');assert.equal(await page.evaluate(()=>!!document.activeElement.closest('.export-locations-dialog')),true);
  await page.screenshot({path:path.join(out,'locations-zh.png')});await page.keyboard.press('Escape');await page.locator('.export-locations-dialog').waitFor({state:'detached'});
  assert.equal(await page.evaluate(()=>document.activeElement.dataset.accountTab),a.id);
  // Display renames never redirect a persisted internal target; reload reads the existing index.
  await rpc('edit_sidebar',['rename_account',{source:'claude',account_id:a.id,label:'Work <img src=x>'}]);
  await page.reload();await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));await page.waitForSelector('[data-account-tab]');
  assert.ok(path.resolve(normal.path).startsWith(path.resolve(root)+path.sep));fs.renameSync(normal.path,normal.path+'-moved');
  await menu(tab(a.id));await page.waitForSelector('.export-locations-dialog[open]');assert.equal(await page.locator('.export-location:disabled').count(),1);
  assert.equal(await page.locator('.export-locations-dialog img').count(),0);assert.ok((await page.locator('.export-locations-dialog').textContent()).includes('Work <img src=x>'));
  await page.locator('.export-location:not(:disabled)').click();await page.locator('.export-locations-dialog').waitFor({state:'detached'});
  assert.equal((await rpc('_opened')).at(-1),flat.path);assert.ok((await page.locator('#statusbar-msg').textContent()).includes('共享'));
  await menu(tab(g.id));await page.waitForFunction(()=>window.__openReplies.length===2);await page.waitForFunction(()=>document.getElementById('statusbar-msg').textContent.includes('共享MD'));
  assert.equal((await rpc('_opened')).at(-1),flat.path);
  const b=accounts.find(x=>x.source==='claude'&&x.label==='2'),missing=(await rpc('get_export_locations',['claude',b.id])).locations[0];
  assert.ok(path.resolve(missing.path).startsWith(path.resolve(root)+path.sep));fs.renameSync(missing.path,missing.path+'-moved');
  const missingOpened=(await rpc('_opened')).length;await menu(tab(b.id));await page.waitForFunction(()=>document.getElementById('statusbar-msg').textContent.includes('此MD导出位置已失效'));
  assert.equal(await page.locator('.export-locations-dialog').count(),1);assert.equal(await page.locator('.export-location:disabled').count(),1);assert.equal((await rpc('_opened')).length,missingOpened);
  assert.equal(await page.locator('.export-location-path').inputValue(),missing.path);await page.keyboard.press('Escape');await page.locator('.export-locations-dialog').waitFor({state:'detached'});
  // Successful exports with an index-write failure still report success and keep the real output.
  await rpc('_fail_history',[true]);const history=path.join(root,'vault/export-history.json'),before=fs.readFileSync(history);
  await ordinary();assert.ok((await page.locator('#statusbar-msg').textContent()).includes('MD已导出'));assert.ok((await page.locator('#statusbar-msg').textContent()).includes('无需重复导出'));
  await page.locator('.export-open-result').click();await page.waitForFunction(()=>document.getElementById('statusbar-msg').textContent.includes('已打开MD'));
  assert.equal((await rpc('_opened')).at(-1),(await page.evaluate(()=>window.__exports.at(-1))).path);
  assert.deepEqual(fs.readFileSync(history),before);assert.equal(await page.locator('#statusbar').evaluate(n=>n.classList.contains('err')),false);
  await page.locator('#btn-project-search').click();await page.locator('.project-query').fill('needle');await page.waitForFunction(()=>document.querySelectorAll('[data-project-id]').length===3);
  await page.locator('.project-select-all').click();await page.locator('.project-export').click();await page.waitForFunction(()=>document.querySelector('.project-export-status').textContent.includes('MD已导出'));
  assert.ok((await page.locator('.project-export-status').textContent()).includes('无需重复导出'));assert.ok((await page.locator('.project-selection').textContent()).includes('3'));
  const projectResult=await page.evaluate(()=>window.__exports.at(-1));await rpc('_fail_open',[true]);await page.locator('.project-export-open').click();
  await page.waitForFunction(()=>document.querySelector('.project-export-status').textContent.includes('synthetic ShellExecute failure'));
  assert.ok((await page.locator('.project-export-status').textContent()).includes('MD已导出'));
  await rpc('_fail_open',[false]);await page.locator('.project-export-open').click();await page.waitForFunction(()=>document.querySelector('.project-export-status').textContent.includes('已打开MD'));
  assert.equal((await rpc('_opened')).at(-1),projectResult.path);
  assert.deepEqual(fs.readFileSync(history),before);await page.locator('.project-close').click();await page.locator('.project-dialog').waitFor({state:'detached'});
  await page.locator('#btn-settings').click();await page.locator('[data-k=lang][data-v=en]').click();await page.locator('.settings-close').click();await page.locator('.settings-dialog').waitFor({state:'detached'});english=true;
  await page.locator('#btn-project-search').click();assert.equal(await page.locator('.project-query').inputValue(),'needle');
  await page.locator('.project-export').click();await page.waitForFunction(()=>document.querySelector('.project-export-status').textContent.includes('Markdown was exported'));
  assert.ok((await page.locator('.project-export-status').textContent()).includes('no need to export again'));
  assert.equal(await page.locator('.project-export-open').textContent(),'Open this export folder');
  assert.deepEqual(fs.readFileSync(history),before);await page.locator('.project-close').click();await page.locator('.project-dialog').waitFor({state:'detached'});await rpc('_fail_history',[false]);
  await page.setViewportSize({width:650,height:760});await page.locator('#btn-expand').click();await menu(tab(a.id));await page.waitForSelector('.export-locations-dialog[open]');
  assert.equal(await page.locator('.export-locations-dialog h2').textContent(),'Choose a Markdown export location');
  assert.equal(await page.locator('.export-locations-dialog').evaluate(n=>n.scrollWidth>n.clientWidth),false);
  assert.equal(await page.locator('.export-location-path').evaluateAll(nodes=>nodes.every(n=>n.scrollWidth<=n.clientWidth+1 && n.scrollHeight<=n.clientHeight+1)),true);
  await page.screenshot({path:path.join(out,'locations-en-narrow.png')});await page.locator('[data-export-close]').click();await page.locator('.export-locations-dialog').waitFor({state:'detached'});
  fs.writeFileSync(history,'{broken');const openedBefore=(await rpc('_opened')).length;await menu(tab(a.id));
  await page.waitForFunction(()=>document.getElementById('statusbar-msg').textContent.includes('Cannot read Markdown'));
  await page.waitForSelector('.export-locations-dialog[open]');assert.ok((await page.locator('.export-locations-dialog [role=alert]').textContent()).includes('Cannot read Markdown'));
  assert.equal((await page.locator('.export-locations-hint').textContent()).includes('No recorded'),false);
  assert.equal((await rpc('_opened')).length,openedBefore);assert.equal(fs.readFileSync(history,'utf8'),'{broken');
  assert.deepEqual(fs.readFileSync(path.join(root,'vault/data.json')),originalData);
  assert.deepEqual(errors,[]);assert.equal(outbound,0);assert.equal(stderr,'');assert.deepEqual(await page.evaluate(()=>window.__t_missing),[]);
  fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify({ok:true,realApi:true,realExports:true,nativeOpenMocked:true,fourProviderNoHistoryDialogs:true,currentFolderOrdinaryAndProject:true,openFailurePathAndRetry:true,newApiRestart:true,noHistory:true,scopedSingle:true,newestFirst:true,sharedBatch:true,movedDisabled:true,renameAndReload:true,warningSuccessOrdinaryAndProject:true,indexFailurePreserved:true,focusAndEscape:true,bilingualNarrow:true,corruptRefused:true,errors,outbound},null,2));
  console.log('Export locations: actual exports/index, scoped opens, shared/missing paths and warning-only failures: PASS');
 }finally{await browser.close();child.stdin.end();}
})().catch(error=>{console.error(error);process.exitCode=1;});

// Actual settings + operation API and disk writes. Synthetic archive; native opens mocked.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {spawn}=require('node:child_process'),{pathToFileURL}=require('node:url'),{chromium}=require('playwright');
const out=process.env.MCA_TEST_OUTPUT || path.resolve(__dirname,'../../测试输出/当前运行/test_operation_log_ui');
(async()=>{
 fs.mkdirSync(out,{recursive:true});const root=fs.mkdtempSync(path.join(out,'synthetic-'));
 const code=String.raw`
import sys,json,os
from pathlib import Path
from datetime import datetime
from unittest.mock import patch
sys.path[:0]=[sys.argv[1],sys.argv[2]]
import test_archive_export as f,test_import,core,catalog,operation_log
case=f.ArchiveTests();case.root=Path(sys.argv[3]);lib=core.Archive();accounts=[]
for label in ['1','2']:
 lib,a=catalog.create_account(lib,'claude',label);accounts.append(a)
 row=f.conv(source='claude',text='needle');row['account_id']=a['id'];lib.append(row)
api=case.api(lib);data=api._library.__globals__['DATA_JSON'];core.save_library(lib,data)
source=case.root/'input';source.mkdir();(source/'conversations.json').write_text(json.dumps([test_import.claude()]),encoding='utf-8')
opened=[];os.startfile=lambda p:opened.append(p)
record=operation_log.record;reader=operation_log.read;fail_log=False;fail_read=False

def audit(*args,**kwargs):
 if fail_log:raise OSError('SECRET_TOKEN not returned')
 return record(*args,**kwargs)
def read(*args,**kwargs):
 if fail_read:raise OSError('Synthetic read failure')
 return reader(*args,**kwargs)
operation_log.record=audit;operation_log.read=read
for line in sys.stdin:
 try:
  q=json.loads(line);method=q['method']
  if method=='_opened':result=opened
  elif method=='_fail_log':fail_log=q['args'][0];result=True
  elif method=='_fail_read':fail_read=q['args'][0];result=True
  elif method=='scan_import':
   pick=api._pick_dir;api._pick_dir=lambda initial:source
   try:result=api.scan_import(*q.get('args',[]))
   finally:api._pick_dir=pick
  elif method=='_seed':
   for month in ['2024-01','2024-02']:
    with patch.object(operation_log,'datetime') as clock:
     clock.now.return_value.astimezone.return_value=datetime.fromisoformat(month+'-01T12:34:56+08:00')
     for i in range(45):record(case.root/'operations','import',{'added':i,'total':i})
     if month=='2024-02':
      record(case.root/'operations','import',{'cancelled':True})
      record(case.root/'operations','import',{'error_code':'invalidBackup'})
   with (case.root/'operations/2024-01.md').open('a',encoding='utf-8') as file:file.write('<img src=x onerror=window.__unsafe=1>\n<script>window.__unsafe=1</script>\n')
   result=True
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
   const api={};for(const method of ['ensure_vault','get_conversations','get_conversation','get_catalog','get_sidebar','edit_sidebar','search','project_search','export_md','export_project_md','preview_export','preview_project_export','get_export_locations','open_export_folder','get_operation_months','read_operation_month','open_operation_folder','scan_import','cancel_import_plan'])api[method]=(...args)=>window.__api(method,args);
   api.get_settings=async()=>({lang:'zh'});api.save_settings=async()=>({ok:true});window.pywebview={api};
   window.__delayed=[];const read=api.read_operation_month;api.read_operation_month=async(...args)=>{const result=await read(...args);if(window.__delayReads)await new Promise(resolve=>window.__delayed.push(resolve));return result;};
   window.__openReplies=[];const open=api.open_export_folder;api.open_export_folder=async(...args)=>{const result=await open(...args);window.__openReplies.push(result);return result;};
  });
  const url=pathToFileURL(path.resolve(__dirname,'../v2/web/index.html')).href;

  await rpc('get_catalog');const originalData=fs.readFileSync(path.join(root,'vault/data.json'));
  await page.goto(url);await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));await page.waitForSelector('[data-account-tab]');
  await page.locator('.t-item[data-id]').first().evaluate(n=>n.click());await page.waitForSelector('.conv-title');
  await page.locator('#main').evaluate(n=>n.scrollTop=120);const hash=await page.evaluate(()=>location.hash),scroll=await page.locator('#main').evaluate(n=>n.scrollTop);
  async function open(){await page.locator('#btn-settings').click();await page.locator('[data-settings-tab="operations"]').click();}
  async function ready(){await page.waitForFunction(()=>document.querySelector('.operation-content')?.querySelector('.operation-event'));}
  await open();await page.waitForFunction(()=>document.querySelector('.operation-status').textContent.includes('尚无'));
  assert.equal(fs.existsSync(path.join(root,'operations')),false);assert.equal(await page.locator('.operation-month').isDisabled(),true);
  await page.locator('.operation-open').click();await page.waitForFunction(()=>document.querySelector('.operation-status').textContent.includes('已打开'));
  assert.equal((await rpc('_opened')).at(-1),path.join(root,'operations'));
  await page.keyboard.press('Escape');await page.locator('.settings-dialog').waitFor({state:'detached'});assert.equal(await page.evaluate(()=>document.activeElement.id),'btn-settings');
  await rpc('_seed');await open();await ready();assert.deepEqual(await page.locator('.operation-month option').allTextContents(),['2024-02','2024-01']);
  const historical=['2024-01','2024-02'].map(m=>fs.readFileSync(path.join(root,'operations',m+'.md')));
  assert.ok((await page.locator('.operation-controls label').first().innerText()).startsWith('时间'));
  assert.equal(await page.locator('.operation-event-line').first().innerText(),'2024-02-01 12:34:56 · 导入 · 成功');
  assert.equal(await page.locator('.operation-details summary').first().innerText(),'原始记录 · UTC+08:00');
  assert.ok((await page.locator('.operation-original').first().textContent()).startsWith('## 2024-02-01T12:34:56+08:00 | 导入 / Import | 成功 / Success'));
  const filter=page.locator('.operation-filter');
  const outcomes=()=>page.locator('.operation-outcome').allTextContents();
  assert.equal(await filter.inputValue(),'all');
  assert.deepEqual((await outcomes()).slice(-2),[' · 取消',' · 失败']);
  await filter.selectOption('completed');
  assert.equal((await outcomes()).filter(label=>label===' · 成功').length,45);
  assert.equal((await outcomes()).includes(' · 取消'),false);
  assert.equal((await outcomes()).at(-1),' · 失败');
  await filter.selectOption('all');
  assert.deepEqual((await outcomes()).slice(-2),[' · 取消',' · 失败']);
  await filter.selectOption('completed');
  await page.locator('.operation-month').selectOption('2024-01');await page.waitForFunction(()=>document.querySelector('.operation-content').textContent.includes('<script>'));
  assert.equal(await filter.inputValue(),'completed');
  assert.equal(await page.locator('.operation-content img,.operation-content script').count(),0);assert.equal(await page.evaluate(()=>window.__unsafe),undefined);
  assert.equal(await page.locator('.operation-content [contenteditable],.operation-content input,.operation-content textarea').count(),0);
  await filter.selectOption('all');
  await page.locator('.operation-content').evaluate(n=>{n.scrollTop=450;n.dispatchEvent(new Event('scroll'));});
  await page.locator('[data-settings-tab="general"]').click();await page.locator('[data-k="lang"][data-v="en"]').click();await page.locator('[data-settings-tab="operations"]').click();await ready();
  assert.equal(await page.locator('.operation-month').inputValue(),'2024-01');assert.equal(await page.locator('.operation-content').evaluate(n=>n.scrollTop),450);
  assert.ok((await page.locator('.operation-controls label').first().innerText()).startsWith('Time'));
  assert.deepEqual(await filter.locator('option').allTextContents(),['All','Successes and failures only']);
  assert.equal(await page.locator('.operation-event-line').first().innerText(),'2024-01-01 12:34:56 · Import · Success');
  for(let i=0;i<2;i++)assert.deepEqual(fs.readFileSync(path.join(root,'operations',['2024-01','2024-02'][i]+'.md')),historical[i]);
  await page.screenshot({path:path.join(out,'operations-en.png')});
  await page.setViewportSize({width:480,height:740});
  await filter.selectOption('completed');
  assert.equal(await page.locator('.operation-controls').evaluate(n=>n.scrollWidth>n.clientWidth),false);
  await page.screenshot({path:path.join(out,'operations-filter-en-480.png')});
  await filter.selectOption('all');
  await page.setViewportSize({width:1150,height:850});
  await page.locator('.operation-content').evaluate(n=>{n.scrollTop=450;n.dispatchEvent(new Event('scroll'));});
  await page.keyboard.press('Escape');await page.locator('.settings-dialog').waitFor({state:'detached'});assert.equal(await page.evaluate(()=>location.hash),hash);assert.equal(await page.locator('#main').evaluate(n=>n.scrollTop),scroll);
  await open();await ready();assert.equal(await page.locator('.operation-month').inputValue(),'2024-01');assert.equal(await page.locator('.operation-content').evaluate(n=>n.scrollTop),450);
  await page.evaluate(()=>window.__delayReads=true);await page.locator('.operation-month').selectOption('2024-02');await page.waitForFunction(()=>window.__delayed.length===1);
  await page.locator('.operation-month').selectOption('2024-01');await page.waitForFunction(()=>window.__delayed.length===2);
  await page.evaluate(()=>{window.__delayed[1]();});await page.waitForFunction(()=>document.querySelector('.operation-content').textContent.includes('<script>'));
  await page.evaluate(()=>{window.__delayed[0]();window.__delayReads=false;});await page.waitForFunction(()=>document.querySelector('.operation-content').textContent.includes('<script>'));
  assert.equal(await page.locator('.operation-month').inputValue(),'2024-01');
  await rpc('_fail_read',[true]);await page.locator('.operation-refresh').click();await page.waitForFunction(()=>document.querySelector('.operation-status').textContent.includes('Cannot read'));
  assert.equal(await page.locator('.operation-content').textContent(),'');await rpc('_fail_read',[false]);await page.locator('.operation-refresh').click();await ready();
  await page.locator('[data-settings-tab="general"]').click();await page.locator('[data-k="lang"][data-v="zh"]').click();await page.locator('[data-settings-tab="operations"]').click();await ready();
  await page.setViewportSize({width:480,height:740});assert.equal(await page.locator('.settings-dialog').evaluate(n=>n.scrollWidth>n.clientWidth),false);
  await page.locator('.operation-content').focus();await page.keyboard.press('Tab');assert.equal(await page.evaluate(()=>!!document.activeElement.closest('.settings-dialog')),true);
  await page.screenshot({path:path.join(out,'operations-zh-narrow.png')});await page.keyboard.press('Escape');await page.locator('.settings-dialog').waitFor({state:'detached'});
  await page.setViewportSize({width:1150,height:850});
  // Real batch-target cancellation clears the pending plan and records one cancellation only.
  await page.locator('#nav-home').click();await page.waitForSelector('#btn-merge');await page.locator('#btn-merge').click();await page.waitForSelector('.import-target-dialog[open]');
  await page.locator('.import-target-dialog [data-cancel]').click();await page.waitForFunction(()=>!document.querySelector('#btn-merge').disabled);
  const cancelledMonth=(await rpc('get_operation_months')).months[0],cancelled=(await rpc('read_operation_month',[cancelledMonth])).content;
  assert.ok(cancelled.includes('Cancelled'));assert.equal(cancelled.match(/## /g).length,1);assert.deepEqual(fs.readFileSync(path.join(root,'vault/data.json')),originalData);
  await open();await ready();await page.locator('.operation-month').selectOption(cancelledMonth);
  await page.waitForFunction(()=>document.querySelector('.operation-outcome')?.textContent.includes('取消'));
  await filter.selectOption('completed');
  assert.equal(await page.locator('.operation-event').count(),0);
  assert.equal(await page.locator('.operation-status').textContent(),'本月没有成功或失败的记录。');
  await page.keyboard.press('Escape');await page.locator('.settings-dialog').waitFor({state:'detached'});
  await open();await ready();assert.equal(await filter.inputValue(),'all');
  assert.deepEqual(await outcomes(),[' · 取消']);
  assert.equal((await rpc('read_operation_month',[cancelledMonth])).content,cancelled);
  await page.keyboard.press('Escape');await page.locator('.settings-dialog').waitFor({state:'detached'});
  // Ancillary failure returns the successful primary result and remains visible in the real UI.
  await rpc('_fail_log',[true]);await page.locator('#nav-home').click();await page.waitForSelector('#btn-export');await page.locator('#btn-export').click();await page.locator('#btn-export-go').click();
  await page.waitForFunction(()=>document.querySelector('#statusbar-msg').textContent.includes('操作记录未能保存'));
  assert.ok((await page.locator('#statusbar-msg').textContent()).includes('导出'));assert.ok(fs.readdirSync(path.join(root,'exports')).length>0);
  const account=(await rpc('get_catalog')).accounts[0];await page.locator('[data-account-tab="'+account.id+'"]').click({button:'right'});await page.getByRole('menuitem',{name:'重命名',exact:true}).click();await page.waitForSelector('.sidebar-dialog[open]');
  await page.locator('.sidebar-dialog input').fill('Renamed');await page.locator('.sidebar-dialog button[type=submit]').click();await page.locator('.sidebar-dialog').waitFor({state:'detached'});
  assert.equal(await page.locator('[data-account-tab="'+account.id+'"]').textContent(),'Renamed');assert.ok((await page.locator('#statusbar-msg').textContent()).includes('操作记录未能保存'));
  await page.locator('#btn-project-search').click();await page.waitForSelector('.project-dialog[open]');await page.locator('.project-query').fill('needle');await page.locator('.project-query').press('Enter');await page.waitForSelector('.project-select-all:not(:disabled)');await page.locator('.project-select-all').click();await page.locator('.project-export').click();
  await page.waitForFunction(()=>document.querySelector('.project-export-status').textContent.includes('操作记录未能保存'));
  await page.locator('.project-close').click();await page.locator('.project-dialog').waitFor({state:'detached'});await rpc('_fail_log',[false]);
  await rpc('edit_sidebar',['rename_group',{source:'claude',label:'Claude renamed'}]);
  await open();await ready();await page.locator('.operation-refresh').click();await page.waitForFunction(()=>document.querySelector('.operation-month').options.length===3);
  const current=(await rpc('get_operation_months')).months[0];await page.locator('.operation-month').selectOption(current);await page.waitForFunction(()=>document.querySelector('.operation-content').textContent.includes('Rename group'));
  assert.deepEqual(fs.readFileSync(path.join(root,'vault/data.json')),originalData);assert.deepEqual(errors,[]);assert.equal(outbound,0);assert.equal(stderr,'');assert.deepEqual(await page.evaluate(()=>window.__t_missing),[]);
  fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify({ok:true,realApi:true,monthlyDiskRead:true,nativeOpenMocked:true,emptyNoWrite:true,readonlyEventView:true,originalMarkdownRetained:true,noHtmlExecution:true,monthAndScrollRetained:true,staleReadDiscarded:true,errorRecovery:true,actualBatchCancelRecorded:true,primarySuccessWarnings:['ordinary','sidebar','project'],bilingualNarrow:true,errors,outbound},null,2));
  console.log('Operation records: real API/monthly MD, read-only settings, stale reads and primary-success warnings: PASS');
 }finally{await browser.close();child.stdin.end();child.kill();}
})().catch(e=>{console.error(e);process.exit(1);});

// Actual diagnostic APIs and context-bound progress over concurrent stdio.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {spawn}=require('node:child_process'),{pathToFileURL}=require('node:url'),{chromium}=require('playwright');
const out=process.env.MCA_TEST_OUTPUT;if(!out || !process.env.MCA_PYTHON)throw Error('Project-only output/runtime required');
(async()=>{
 fs.mkdirSync(out,{recursive:true});const root=fs.mkdtempSync(path.join(out,'synthetic-'));
 const code=String.raw`
import sys,json,threading,time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
sys.path[:0]=[sys.argv[1],sys.argv[2]]
import test_import as f,diagnostic_reports as reports
case=f.ImportTests();case.root=Path(sys.argv[3]);case.src=case.root/'input';case.src.mkdir()
api,_=case.api();opened=[]
api._library.__globals__['os'].startfile=lambda p:opened.append(p)
normal=f.claude();normal['chat_messages'][0]['content']=[dict(type='text',text='Synthetic conversation')]
source=case.src/'conversations.json';source.write_text(json.dumps([normal]),encoding='utf-8');api.scan_and_merge()
bad=f.claude();bad['chat_messages'][0]['content']=[dict(type='sample_future',remaining=7,attributes={'flags':None})]
source.write_text(json.dumps([bad]),encoding='utf-8');api.scan_and_merge()
release=threading.Event();slow=False;original=reports.build;output_lock=threading.Lock()
def build(*a,**k):
 global slow
 if slow:slow=False;release.wait(10)
 return original(*a,**k)
reports.build=build
def execute(req):
 global slow
 try:
  method=req['method'];args=req.get('args',[])
  if 'pick' in req:api._pick_dir=lambda initial,p=req['pick']:Path(p) if p else None
  if method=='meta':r={'context':api._context_id,'opened':opened}
  elif method=='test_many':
   import copy
   history=reports.History(case.root);doc=history.read(history.list()['reports'][0]['report_id'])['report']
   for i in range(103):
    more=copy.deepcopy(doc);more['created_at']='2026-01-01T00:00:00.000000Z';more['report_id']=format(i,'032x');history.persist(more)
   r={'ok':True}
  elif method=='test_arm':
   source.write_text(json.dumps([bad]),encoding='utf-8');api._pick_dir=lambda initial:case.src;release.clear();slow=True;r={'ok':True}
  elif method=='test_release':release.set();r={'ok':True}
  elif method=='test_prepare_cancel':
   if args[0]:
    source.write_text(json.dumps([normal]),encoding='utf-8')
    api._pick_dir=lambda initial:case.src
   else:
    api._pick_dir=lambda initial:None
   r={'ok':True}
  elif method=='test_generate':
   source.write_text(json.dumps([bad]),encoding='utf-8');api._pick_dir=lambda initial:case.src;r=api.scan_and_merge()
  elif method=='test_save_failure':
   original_persist=reports.History.persist
   def fail(*a,**k):raise OSError('synthetic storage failure')
   try:
    reports.History.persist=fail
    source.write_text(json.dumps([bad]),encoding='utf-8');api._pick_dir=lambda initial:case.src;r=api.scan_and_merge()
   finally:reports.History.persist=original_persist
  elif method=='test_empty':
   (case.root/'diagnostics').rename(case.root/'history-held')
   api._diagnostic_status={'state':'idle'};api._diagnostic_draft=None;r={'ok':True}
  elif method=='test_block_history':
   (case.root/'diagnostics').write_text('synthetic occupied history directory',encoding='utf-8')
   source.write_text(json.dumps([bad]),encoding='utf-8');api._pick_dir=lambda initial:case.src;r=api.scan_and_merge()
  elif method=='test_clear_draft':api._diagnostic_status={'state':'idle'};api._diagnostic_draft=None;r={'ok':True}
  elif method=='test_storage_bytes':r=(case.root/'diagnostics').read_text(encoding='utf-8')
  elif method=='test_corrupt':
   p=next((case.root/'diagnostics').rglob('*'+args[0]+'.md'));p.write_text('broken synthetic report',encoding='utf-8');r={'ok':True}
  elif method=='test_remove_source':source.unlink();r={'ok':True}
  else:r=getattr(api,method)(*args)
  response={'id':req['id'],'result':r}
 except Exception as e:response={'id':req['id'],'error':type(e).__name__+': '+str(e)}
 with output_lock:print(json.dumps(response),flush=True)
pool=ThreadPoolExecutor(max_workers=4)
for line in sys.stdin:pool.submit(execute,json.loads(line))
pool.shutdown()
`;
 const child=spawn(process.env.MCA_PYTHON,['-X','utf8','-u','-B','-c',code,path.resolve(__dirname,'../v2'),__dirname,root],{stdio:['pipe','pipe','pipe']});
 let buffer='',seq=0,stderr='',chosen=null;const pending=new Map(),calls=[];
 child.stdout.setEncoding('utf8');child.stderr.on('data',d=>stderr+=d);
 child.stdout.on('data',data=>{buffer+=data;let i;while((i=buffer.indexOf('\n'))>=0){const response=JSON.parse(buffer.slice(0,i));buffer=buffer.slice(i+1);const p=pending.get(response.id);if(p){pending.delete(response.id);response.error?p.reject(Error(response.error)):p.resolve(response.result);}}});
 child.on('exit',()=>{for(const p of pending.values())p.reject(Error(stderr));pending.clear();});
 function rpc(method,args=[],pick){return new Promise((resolve,reject)=>{const id=++seq,req={id,method,args};if(pick!==undefined)req.pick=pick;calls.push(method==='vault_request'?args[1]:method);pending.set(id,{resolve,reject});child.stdin.write(JSON.stringify(req)+'\n');});}
 const meta=await rpc('meta');await rpc('test_many');const initial=await rpc('list_diagnostic_reports');assert.equal(initial.total,105);
 const browser=await chromium.launch({headless:true,executablePath:process.env.MCA_BROWSER_EXE});
 try{
  const page=await browser.newPage({viewport:{width:1150,height:850},timezoneId:'Asia/Shanghai'}),errors=[];let outbound=0;
  page.on('pageerror',e=>errors.push(e.message));await page.route(/^https?:/,r=>{outbound++;return r.abort();});
  await page.exposeFunction('rpc',(method,args)=>rpc(method,args,(method==='export_diagnostic_report'||method==='vault_request'&&args[1]==='export_diagnostic_report')?chosen:undefined));
  await page.addInitScript(context=>{
   window.pywebview={api:{ensure_vault:async()=>({ok:true,context}),get_settings:async()=>({theme:'warm',fontsize:'medium',lang:'zh',vault_name:'Synthetic'}),save_settings:async()=>({ok:true})}};
   'vault_request get_conversations get_conversation get_catalog get_sidebar search_conversations scan_import cancel_import_plan get_diagnostic_status list_diagnostic_reports get_diagnostic_report export_diagnostic_report open_diagnostic_folder'.split(' ').forEach(k=>window.pywebview.api[k]=(...args)=>window.rpc(k,args));
  },meta.context);
  await page.goto(pathToFileURL(path.resolve(__dirname,'../v2/web/index.html')).href);await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));
  await page.waitForSelector('#btn-merge:not([disabled])');
  async function open(){await page.locator('#btn-settings').click();await page.locator('[data-settings-tab=compatibility]').click();await idle();}
  async function idle(){await page.waitForFunction(()=>document.querySelector('.settings-body')?.getAttribute('aria-busy')==='false');}
  const select=page.locator('[data-diagnostic=history]');
  await open();assert.equal(await page.locator('[data-settings-tab=compatibility]').textContent(),'诊断');
  assert.equal(await select.inputValue(),initial.reports[0].report_id);
  assert.equal(await select.locator('option').count(),105);assert.equal(await page.locator('[data-compat]').count(),0);
  const old=initial.reports[1].report_id;await select.selectOption(old);await idle();assert.match(await page.locator('.diagnostic-outcome').textContent(),/已提交/);
  const oldReport=await rpc('get_diagnostic_report',[old]);
  await page.locator('[data-diagnostic=export]').click();assert.equal(await page.locator('.diagnostic-md').textContent(),oldReport.markdown);
  assert.equal(calls.filter(n=>n==='export_diagnostic_report').length,0);
  await page.locator('[data-diagnostic=confirm]').click();await idle();assert.match(await page.locator('.diagnostic-status').textContent(),/已取消/);
  chosen=path.join(root,'chosen');fs.mkdirSync(chosen);await rpc('test_remove_source');
  await page.locator('[data-diagnostic=confirm]').click();await idle();
  assert.match(await page.locator('.diagnostic-status').textContent(),/已导出/);assert.deepEqual(fs.readdirSync(chosen),[oldReport.filename]);
  assert.equal(fs.readFileSync(path.join(chosen,oldReport.filename),'utf8'),oldReport.markdown);
  await page.locator('[data-diagnostic=folder]').click();await idle();assert.equal((await rpc('meta')).opened.length,1);
  await page.locator('[data-diagnostic=closePreview]').click();
  await rpc('test_generate');await page.evaluate(()=>window.dispatchEvent(new Event('mca-diagnostics-changed')));await idle();
  assert.equal(await select.inputValue(),old);assert.match(await page.locator('.diagnostic-status').textContent(),/当前选择已保留/);
  const all=await rpc('list_diagnostic_reports');
  await page.locator('.settings-close').click();await open();assert.equal(await select.inputValue(),all.reports[0].report_id);
  // Both languages and narrow windows use the actual settings and actual report API.
  for(const lang of ['zh','en']){
   if(lang==='en'){await page.locator('[data-settings-tab=general]').click();await page.locator('[data-k=lang][data-v=en]').click();await page.locator('[data-settings-tab=compatibility]').click();await idle();}
   for(const width of [1150,480]){
    await page.setViewportSize({width,height:850});await page.locator('.settings-content').evaluate(n=>n.scrollTop=0);
    await page.screenshot({path:path.join(out,`diagnostics-${lang}-${width}.png`),fullPage:true});
    const fits=await page.locator('.settings-content').evaluate(n=>n.scrollWidth<=n.clientWidth+1);assert.ok(fits,lang+' '+width+' overflow');
    await page.locator('[data-diagnostic=view]').click();assert.equal(await page.locator('.diagnostic-md img').count(),0);
    await page.locator('[data-diagnostic=closePreview]').click();
    if(width===480){await page.locator('[data-diagnostic=export]').scrollIntoViewIfNeeded();await page.screenshot({path:path.join(out,`diagnostics-${lang}-${width}-actions.png`),fullPage:true});}
   }
  }
  await page.setViewportSize({width:1150,height:850});await page.locator('[data-settings-tab=general]').click();await page.locator('[data-k=lang][data-v=zh]').click();await page.locator('.settings-close').click();
  const beforeCancel = await rpc('list_diagnostic_reports');
  for (const cancelAccount of [false, true]) {
    await rpc('test_prepare_cancel', [cancelAccount]);
    await page.locator('#btn-merge').click();
    if (cancelAccount) await page.locator('.import-target-dialog [data-cancel]').click();
    await page.waitForSelector('#btn-merge:not([disabled])');
    assert.match(await page.locator('#statusbar').textContent(), /已取消/);
    assert.equal(await page.locator('.diagnostic-notice').count(), 0);
    assert.deepEqual(await rpc('list_diagnostic_reports'), beforeCancel);
  }
  assert.equal(calls.filter(method => method === 'cancel_import_plan').length, 1);
  // The progress read must not wait behind the import context lock.
  await rpc('test_arm');await page.locator('#btn-merge').click();
  await page.waitForFunction(()=>document.querySelector('.diagnostic-notice')?.textContent==='正在生成诊断报告…');
  assert.equal(await page.locator('.diagnostic-notice button').count(),0);await rpc('test_release');
  await page.waitForSelector('.diagnostic-notice.saved');assert.equal(await page.locator('.diagnostic-notice').textContent(),'诊断报告已生成，在设置-诊断中查看');
  assert.equal(await page.locator('.import-report-actions').count(),0);assert.equal(await page.locator('#statusbar button').count(),1);
  const colors=await page.locator('.diagnostic-notice').evaluate(n=>({note:getComputedStyle(n).color,parent:getComputedStyle(n.parentElement).color}));assert.notEqual(colors.note,colors.parent);
  await page.screenshot({path:path.join(out,'home-failure-diagnostic-saved.png'),fullPage:true});
  await page.waitForSelector('#btn-merge:not([disabled])');await rpc('test_arm');await page.locator('#btn-merge').click();
  await page.waitForSelector('.diagnostic-notice:not(.saved)');await page.locator('#statusbar-close').click();await rpc('test_release');
  await page.waitForSelector('#btn-merge:not([disabled])');assert.equal(await page.locator('#statusbar').isVisible(),false);
  // A corrupt latest record stays isolated; selecting an older valid record works.
  const newest=(await rpc('list_diagnostic_reports')).reports[0].report_id;await rpc('test_corrupt',[newest]);await open();
  assert.equal(await select.inputValue(),newest);assert.equal(await page.locator('[data-diagnostic=export]').isDisabled(),true);
  await select.selectOption(old);await idle();assert.equal(await page.locator('[data-diagnostic=export]').isDisabled(),false);
  await page.locator('.settings-close').click();
  const failed=await page.evaluate(()=>window.DiagnosticProgress.run(()=>window.rpc('test_save_failure',[])));assert.equal(failed.diagnostic_report.state,'failed');
  assert.equal(await page.locator('.diagnostic-notice.saved').count(),0);
  assert.match(await page.locator('.diagnostic-notice.failed').textContent(),/自动保存失败/);
  await open();assert.match(await select.locator('option:checked').textContent(),/未保存/);
  assert.match(await page.locator('.diagnostic-warning').textContent(),/未保存/);
  const draft=await rpc('get_diagnostic_report');assert.equal(draft.saved,false);
  await page.locator('[data-diagnostic=export]').click();await page.locator('[data-diagnostic=confirm]').click();await idle();
  assert.equal(fs.readFileSync(path.join(chosen,draft.filename),'utf8'),draft.markdown);
  await page.locator('.settings-close').click();await rpc('test_empty');await open();
  assert.match(await page.locator('.diagnostic-result').textContent(),/暂无诊断报告/);
  assert.equal(await select.isDisabled(),true);assert.equal(await page.locator('[data-diagnostic=export]').isDisabled(),true);
  await page.locator('[data-diagnostic=folder]').click();await idle();assert.equal((await rpc('meta')).opened.length,1);
  await page.locator('.settings-close').click();const blocked=await rpc('test_block_history');assert.equal(blocked.diagnostic_report.error_code,'diagnosticSaveFailed');
  await open();assert.equal(await page.locator('.diagnostic-history-warning').isVisible(),true);
  assert.match(await select.locator('option:checked').textContent(),/未保存/);assert.equal(await page.locator('[data-diagnostic=export]').isDisabled(),false);
  const blockedDraft=await rpc('get_diagnostic_report');
  await page.locator('[data-diagnostic=export]').click();assert.equal(await page.locator('.diagnostic-md').textContent(),blockedDraft.markdown);
  await page.locator('[data-diagnostic=confirm]').click();await idle();
  assert.equal(fs.readFileSync(path.join(chosen,blockedDraft.filename),'utf8'),blockedDraft.markdown);
  assert.match(await page.locator('.diagnostic-status').textContent(),/仍未能将这份报告保存到仓库/);
  assert.equal(await page.locator('.diagnostic-history-warning').isVisible(),true);
  assert.equal((await rpc('get_diagnostic_status')).state,'failed');assert.equal(await rpc('test_storage_bytes'),'synthetic occupied history directory');
  await page.locator('[data-diagnostic=closePreview]').click();
  for(const lang of ['zh','en']){
   await page.locator('[data-settings-tab=general]').click();await page.locator('[data-k=lang][data-v='+lang+']').click();
   await page.locator('[data-settings-tab=compatibility]').click();await idle();await page.setViewportSize({width:480,height:850});
   await page.locator('[data-diagnostic=export]').scrollIntoViewIfNeeded();await page.screenshot({path:path.join(out,'blocked-history-'+lang+'-480.png'),fullPage:true});
   assert.ok(await page.locator('.settings-content').evaluate(n=>n.scrollWidth<=n.clientWidth+1));
  }
  await rpc('test_clear_draft');await page.evaluate(()=>window.dispatchEvent(new Event('mca-diagnostics-changed')));await idle();
  assert.equal(await select.isDisabled(),true);assert.equal(await page.locator('[data-diagnostic=export]').isDisabled(),true);
  assert.match(await page.locator('.diagnostic-result').textContent(),/No unsaved report/);assert.equal(await page.locator('.diagnostic-history-warning').isVisible(),true);
  assert.equal(await page.evaluate(()=>window.__t_missing.length),0);assert.deepEqual(errors,[]);assert.equal(outbound,0);
  fs.writeFileSync(path.join(out,'result.json'),JSON.stringify({ok:true,realAPI:true,contextBound:true,liveProgress:true,viewports:4,singleMD:true,historySelection:true,paginatedHistory:105,unsavedDraftExport:true,emptyHistory:true,unreadableHistoryDraftExport:true,unreadableHistoryNoDraft:true,noHomepageReportButtons:true,errors,outbound,calls},null,2));
 }finally{await browser.close();child.stdin.end();child.kill();}
})().catch(e=>{console.error(e);process.exitCode=1;});

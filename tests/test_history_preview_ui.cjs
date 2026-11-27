// Actual vault proxy, settings components and API; controlled slow synthetic history only.
const assert=require('node:assert/strict'), fs=require('node:fs'), path=require('node:path');
const {spawn}=require('node:child_process'), {chromium}=require('playwright');
const out=process.env.MCA_TEST_OUTPUT;
if(!out || !process.env.MCA_PYTHON)throw Error('Isolated output/runtime required');
(async()=>{
 fs.mkdirSync(out,{recursive:true});const root=fs.mkdtempSync(path.join(out,'synthetic-'));
 const code=String.raw`
import hashlib,json,sys,time
from pathlib import Path
sys.path[:0]=[sys.argv[1],sys.argv[2]]
import test_storage_history as fixtures,backup_manager as manager,backup_history as history
case=fixtures.StorageHistoryTests();case.setUp();api=case.bridge
# TestCase temporary root is set by TEMP in the runner, entirely inside this run.
for n in range(24):case.plain(n)
case.plain(99,corrupt=True)
original=manager._valid;conversion=history.conversion_preview
mode=dict(delay=.08,fail=False);starts=0
def slow(*args):
 time.sleep(mode['delay']);return original(*args)
manager._valid=slow
def preview(*args):
 if mode['fail']:raise OSError('PRIVATE_PATH')
 return conversion(*args)
history.conversion_preview=preview
for line in sys.stdin:
 try:
  q=json.loads(line);method=q['method'];args=q.get('args',[])
  if method=='_inspect':result=dict(tree=case.snapshot(),context=api._context_id,starts=starts,state=(api._history_preview_job or {}).get('state'))
  elif method=='_mode':mode.update(args[0]);result=True
  elif method=='vault_request':
   if args[1]=='start_history_preview':starts+=1
   result=api.vault_request(*args)
  else:result=getattr(api,method)(*args)
  print(json.dumps(dict(id=q['id'],result=result)),flush=True)
 except Exception as e:print(json.dumps(dict(id=q['id'],error=type(e).__name__)),flush=True)
case.doCleanups()
`;
 const child=spawn(process.env.MCA_PYTHON,['-X','utf8','-u','-B','-c',code,path.resolve('v2'),path.resolve('tests'),root]);
 child.stdout.setEncoding('utf8');let seq=0,buffer='',stderr='';const pending=new Map();
 child.stderr.on('data',s=>stderr+=s);
 child.stdout.on('data',s=>{buffer+=s;let n;while((n=buffer.indexOf('\n'))>=0){const row=JSON.parse(buffer.slice(0,n));buffer=buffer.slice(n+1);const p=pending.get(row.id);pending.delete(row.id);row.error?p.reject(Error(row.error)):p.resolve(row.result);}});
 function rpc(method,args=[]){return new Promise((resolve,reject)=>{const id=++seq;pending.set(id,{resolve,reject});child.stdin.write(JSON.stringify({id,method,args})+'\n');});}
 const browser=await chromium.launch({headless:true,executablePath:process.env.MCA_BROWSER_EXE});
 try{
  const page=await browser.newPage({viewport:{width:900,height:650}}),errors=[];let outbound=0;
  page.on('pageerror',e=>errors.push(e.message));await page.route(/^https?:/,r=>{outbound++;return r.abort();});
  await page.exposeFunction('__historyApi',rpc);
  await page.setContent('<button id="vault-name">Synthetic</button>');
  await page.addStyleTag({path:path.resolve('v2/web/style.css')});
  for(const name of ['i18n.js','vault-manager.js','backup-manager.js','storage-manager.js','settings.js'])await page.addScriptTag({path:path.resolve('v2/web',name)});
  const before=await rpc('_inspect');
  await page.evaluate(context=>{
   const raw={};for(const method of ['vault_request','start_history_preview','get_history_preview','cancel_history_preview','get_backup_management','get_history_details','set_backup_retention','protect_backup','confirm_history_conversion','get_history_conversion','cancel_history_conversion','confirm_backup_cleanup'])raw[method]=(...args)=>window.__historyApi(method,args);
   window.pywebview={api:raw};window.__rawHistoryApi=raw;
   const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
   window.__vault=VaultUI.create({t:window.t,esc,status:()=>{},busy:()=>false,changed:()=>{}});window.__vault.install();window.__vault.use(context);
   window.__prefs={lang:'zh',theme:'warm',fontsize:'medium'};
   window.__settings=SettingsUI.create({t:window.t,esc,values:()=>window.__prefs,active:()=>{},change:()=>{}});window.__settings.open();
  },before.context);
  async function open(){await page.locator('[data-settings-tab=storage]').click();await page.waitForFunction(()=>document.querySelectorAll('.backup-point').length===25&&!document.querySelector('[data-history-convert]').disabled);await page.locator('.backup-points summary').click();}
  await open();
  await page.locator('[data-history-convert]').click();
  await page.waitForSelector('[data-history-preview-cancel]');
  assert.ok((await page.locator('.history-conversion-preview').innerText()).includes('正在检查'));
  await page.screenshot({path:path.join(out,'checking.png')});
  assert.equal(await page.locator('[data-history-convert]').isDisabled(),true);
  assert.ok(Number(await page.locator('[data-history-convert]').evaluate(n=>getComputedStyle(n).opacity))<1);
  await page.evaluate(()=>document.querySelector('[data-history-convert]').onclick());
  assert.equal((await rpc('_inspect')).starts,1,'Repeated invocation cannot start another check');
  await page.waitForFunction(()=>document.querySelector('.history-conversion-preview').textContent.includes('已检查'));
  await page.locator('[data-history-preview-cancel]').click();
  await page.waitForFunction(()=>document.querySelector('.history-conversion-preview').textContent.includes('检查已取消')&&!document.querySelector('[data-history-convert]').disabled);
  assert.deepEqual((await rpc('_inspect')).tree,before.tree);
  await page.locator('[data-backup=preview]').click();
  await page.waitForFunction(()=>document.querySelector('.backup-cleanup-preview').textContent.includes('暂无可清理'));
  assert.equal(await page.locator('[data-backup=confirm]').count(),0);
  await rpc('_mode',[{fail:true}]);await page.locator('[data-history-convert]').click();
  await page.waitForFunction(()=>!document.querySelector('[data-history-convert]').disabled&&!document.querySelector('.history-conversion-preview').hasAttribute('aria-busy'));
  const failure=await page.locator('.history-conversion-preview').innerText();
  assert.ok(failure.length>5 && !failure.includes('PRIVATE_PATH'));
  assert.equal(await page.locator('[data-history-conversion-confirm]').count(),0);
  await rpc('_mode',[{fail:false,delay:.005}]);await page.locator('[data-history-convert]').click();
  await page.waitForSelector('[data-history-conversion-confirm]');
  assert.ok((await page.locator('.history-conversion-preview').innerText()).includes('24'));
  assert.ok((await page.locator('.history-conversion-preview textarea').inputValue()).includes(await page.evaluate(()=>t('history.skip.unreadable'))));
  assert.deepEqual((await rpc('_inspect')).tree,before.tree,'No preview can convert, prune or write history');
  await page.setViewportSize({width:480,height:650});
  await page.screenshot({path:path.join(out,'result-480.png')});
  await rpc('_mode',[{delay:.08}]);
  await page.locator('[data-history-convert]').click();
  await page.waitForSelector('[data-history-preview-cancel]');
  await page.locator('[data-settings-tab=appearance]').click();
  await page.waitForTimeout(300);
  assert.equal(await page.locator('.history-conversion-preview').count(),0);
  assert.equal((await rpc('_inspect')).state,'cancelled');
  // Dispose while the start reply is withheld: the late token must also be cancelled.
  await open();
  await page.evaluate(()=>{
   const api=window.__rawHistoryApi;
   window.__originalRequest=api.vault_request;
   // The proxy dispatches through raw.vault_request, whose property can be wrapped.
   api.vault_request=(...args)=>args[1]==='start_history_preview'?new Promise((resolve,reject)=>window.__originalRequest(...args).then(value=>window.__releaseStart=()=>resolve(value),reject)):window.__originalRequest(...args);
  });
  await page.locator('[data-history-convert]').click();
  await page.waitForFunction(()=>typeof window.__releaseStart==='function');
  await page.locator('[data-settings-tab=appearance]').click();
  await page.evaluate(()=>window.__releaseStart());
  await page.waitForTimeout(400);
  assert.equal((await rpc('_inspect')).state,'cancelled');
  assert.deepEqual((await rpc('_inspect')).tree,before.tree);
  assert.deepEqual(errors,[]);assert.deepEqual(await page.evaluate(()=>window.__t_missing),[]);assert.equal(stderr,'');assert.equal(outbound,0);
  fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify({ok:true,actualVaultProxy:true,actualApi:true,immediateStatus:true,progress:true,cancel:true,duplicateBlocked:true,zeroCleanup:true,failureVisible:true,readFailuresSkipped:true,noPreviewWrites:true,disposeAndLateStartCancel:true,realUserFailureReproduced:false},null,2));
 }catch(error){
  const page=browser.contexts()[0]?.pages()[0];
  if(page){
   await page.screenshot({path:path.join(out,'failure.png')});
   const dom=await page.evaluate(()=>({conversion:document.querySelector('.history-conversion-preview')?.textContent,disabled:document.querySelector('[data-history-convert]')?.disabled,message:document.querySelector('.backup-management-message')?.textContent}));
   const state=await rpc('_inspect');console.error(JSON.stringify({dom,backend:{state:state.state,starts:state.starts}}));
  }
  throw error;
 }finally{await browser.close();child.stdin.end();}
})().catch(error=>{console.error(error);process.exitCode=1;});

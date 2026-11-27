// Actual Python API and actual frontend; synthetic imports, controlled stale replies.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {spawn}=require('node:child_process'),{pathToFileURL}=require('node:url'),{chromium}=require('playwright');
const repo=path.resolve(__dirname,'..'),out=process.env.MCA_TEST_OUTPUT||path.resolve(repo,'../测试输出/当前运行/test_import_search_ui');
const code=String.raw`
import sys,json,hashlib
from pathlib import Path
sys.path[:0]=[sys.argv[1],sys.argv[2]]
import test_import as f,core
case=f.ImportTests();case.root=Path(sys.argv[3]);case.src=case.root/'input';case.src.mkdir()
api,_=case.api();file=case.src/'conversations.json'
old=f.claude(uid='search-old');old['name']='Old conversation'
old['chat_messages'][0]['content'][0]['text']='needle original\n\n'+'\n\n'.join('Reading paragraph '+str(i) for i in range(180))
new=f.claude(uid='search-new');new['name']='New conversation';new['chat_messages'][0]['content'][0]['text']='needle added'
other=f.claude(uid='search-other');other['name']='Other account';other['chat_messages'][0]['content'][0]['text']='needle other account'
file.write_text(json.dumps([old]),encoding='utf-8');first=api.scan_import(dict(source='claude',new_label='1'))
file.write_text(json.dumps([other]),encoding='utf-8');second=api.scan_import(dict(source='claude',new_label='2'))
assert 'error_code' not in first and 'error_code' not in second
revision=0;entries=[old,new];picker='normal'
def pick(_):return None if picker=='cancel' else case.src
api._pick_dir=pick
for line in sys.stdin:
 try:
  q=json.loads(line);method=q['method'];args=q.get('args',[])
  if method=='_prepare':
   mode=args[0];revision+=1;picker='cancel' if mode=='cancel' else 'normal'
   if mode=='invalid':file.write_text('invalid synthetic json',encoding='utf-8')
   else:
    old['updated_at']='2026-02-'+str(revision).zfill(2)+'T00:00:00Z'
    old['chat_messages'][0]['content'][0]['text']=('no current match' if mode=='remove' else 'needle original')+'\n\n'+'\n\n'.join('Reading paragraph '+str(i) for i in range(180))
    if mode in ('warning','empty'):
     extra=f.claude(uid='search-'+mode);extra['name']=mode+' conversation';extra['chat_messages'][0]['content'][0]['text']='needle extra' if mode=='warning' else 'without query'
     entries.append(extra)
    file.write_text(json.dumps(entries),encoding='utf-8')
   result=True
  elif method=='_library_hash':result=hashlib.sha256(api._library.__globals__['DATA_JSON'].read_bytes()).hexdigest()
  else:result=getattr(api,method)(*args)
  print(json.dumps(dict(id=q['id'],result=result)),flush=True)
 except Exception as error:print(json.dumps(dict(id=q['id'],error=str(error))),flush=True)
`;
(async()=>{
 fs.mkdirSync(out,{recursive:true});const fixture=fs.mkdtempSync(path.join(out,'synthetic-'));
 const child=spawn(process.env.MCA_PYTHON,['-X','utf8','-B','-u','-c',code,path.join(repo,'v2'),__dirname,fixture],{stdio:['pipe','pipe','pipe']});
 let buffer='',seq=0,stderr='',dead=null;const pending=new Map();
 child.stdout.setEncoding('utf8');child.stderr.on('data',s=>stderr+=s);
 child.stdout.on('data',s=>{buffer+=s;let i;while((i=buffer.indexOf('\n'))>=0){const r=JSON.parse(buffer.slice(0,i));buffer=buffer.slice(i+1);const p=pending.get(r.id);if(p){pending.delete(r.id);r.error?p.reject(Error(r.error)):p.resolve(r.result);}}});
 child.on('exit',()=>{dead=Error(stderr||'Fixture exited');for(const p of pending.values())p.reject(dead);pending.clear();});
 function rpc(method,args=[]){if(dead)return Promise.reject(dead);return new Promise((resolve,reject)=>{const id=++seq;pending.set(id,{resolve,reject});child.stdin.write(JSON.stringify({id,method,args})+'\n');});}
 const browser=await chromium.launch({headless:true,executablePath:process.env.MCA_BROWSER_EXE,args:['--disable-background-networking','--no-first-run']});
 try{
  const page=await browser.newPage({viewport:{width:1150,height:850}}),errors=[],requests=[];
  page.on('pageerror',e=>errors.push(e.message));await page.route(/^https?:/,async r=>{requests.push(r.request().url());await r.abort();});
  await page.exposeFunction('__api',rpc);
  await page.exposeFunction('__corruptSidebar',()=>fs.writeFileSync(path.join(fixture,'vault/sidebar.json'),'{invalid synthetic sidebar','utf8'));
  await page.addInitScript(()=>{
   const api={};for(const m of ['ensure_vault','get_conversations','get_conversation','get_catalog','get_sidebar','edit_sidebar','commit_import_plan','project_search','preview_project_export'])api[m]=(...args)=>window.__api(m,args);
   window.__searchCalls=[];window.__searchReturns=[];window.__imports=[];window.__refreshReads=[];
   for(const [method,kind] of [['get_conversations','list'],['get_catalog','catalog']]){
    const read=api[method];api[method]=async(...args)=>{
     window.__refreshReads.push(kind);
     if(kind==='list'&&window.__holdReload){window.__holdReload=false;await new Promise(resolve=>window.__releaseReload=resolve);}
     if((window.__refreshFailures||[]).includes(kind))throw Error('Synthetic '+kind+' refresh failure');
     return read(...args);
    };
   }
   const sidebarRead=api.get_sidebar;window.__sidebarReads=0;window.__sidebarReturns=[];
   api.get_sidebar=async(...args)=>{
    window.__sidebarReads++;const hold=window.__holdNextSidebar,reject=window.__rejectSidebar;window.__holdNextSidebar=false;
    const result=await sidebarRead(...args);
    if(hold)await new Promise(resolve=>window.__releaseSidebar=resolve);
    window.__sidebarReturns.push({error:!!result.error_code,reject:!!reject});
    if(reject)throw Error('Synthetic sidebar <img src="https://example.invalid/error.png"> read failure');
    return result;
   };
   api.search=async query=>{
    const failed=window.__failNextSearch||(window.__refreshFailures||[]).includes('search'),hold=window.__holdNextSearch;window.__failNextSearch=false;window.__holdNextSearch=false;
    window.__searchCalls.push({query,failed:!!failed});if(failed){window.__searchReturns.push({query,failed:true});throw Error('Synthetic refresh failure');}
    const rows=await window.__api('search',[query]);
    if(hold){window.__oldSearchRows=rows;await new Promise(resolve=>window.__releaseOldSearch=resolve);window.__oldSearchReturned=true;}
    window.__searchReturns.push({query,rows});return rows;
   };
   api.scan_import=async opts=>{
    const report=await window.__api('scan_import',[opts||{source:'claude',account_id:window.__targetAccount}]);
    // Commit is real; only auxiliary log failures are injected for notification rendering.
    if(window.__auxiliaryWarnings&&!report.error_code&&!report.cancelled){report.operation_log_warning='Synthetic operation record failure';report.changelog_warning='Synthetic merge log failure';}
    if(window.__breakSidebarAfterImport&&!report.error_code&&!report.cancelled){window.__breakSidebarAfterImport=false;await window.__corruptSidebar();}
    window.__imports.push(report);
    if(window.__failRefreshAfterImport){window.__refreshFailures=window.__failRefreshAfterImport;window.__failRefreshAfterImport=null;}
    if(window.__holdImport){window.__holdImport=false;await new Promise(resolve=>window.__releaseImport=resolve);}
    return report;
   };
   api.get_settings=async()=>({lang:'zh'});api.save_settings=async()=>({ok:true});window.pywebview={api};
  });
  await page.goto(pathToFileURL(path.join(repo,'v2/web/index.html')).href);await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));await page.waitForSelector('#btn-merge:not(:disabled)');
  const account=(await rpc('get_catalog')).accounts.find(a=>a.label==='1').id;
  await page.evaluate(aid=>window.__targetAccount=aid,account);
  await page.locator('[data-account-tab="'+account+'"]').click();
  async function search(query){const count=await page.evaluate(()=>window.__searchReturns.length);await page.locator('#search').fill(query);if(query.trim())await page.waitForFunction(({n,q})=>window.__searchReturns.length>n&&window.__searchReturns.at(-1).query===q,{n:count,q:query.trim().toLowerCase()});await page.evaluate(()=>new Promise(requestAnimationFrame));}
  async function importToAccount(mode,newLabel){
   await rpc('_prepare',[mode]);await page.locator('[data-account-add=claude]').click();await page.waitForSelector('.new-account-page');
   if(newLabel){await page.locator('[name=target]').selectOption('new');await page.locator('[name=label]').fill(newLabel);}
   else{await page.locator('[name=target]').selectOption('account:'+account);}
   const count=await page.evaluate(()=>window.__imports.length);await page.locator('.new-account-form button[type=submit]').click();await page.waitForFunction(n=>window.__imports.length>n,count);
   await page.waitForFunction(()=>!document.querySelector('#btn-merge')?.disabled && !document.querySelector('.new-account-form button[type=submit]')?.disabled);
   return page.evaluate(()=>window.__imports.at(-1));
  }
  async function visible(){return page.locator('.t-item').evaluateAll(ns=>ns.map(n=>n.dataset.id).sort());}
  async function expected(){const all=await rpc('get_conversations'),hits=await rpc('search',['needle']);return all.filter(c=>c.account_id===account&&hits.includes(c.id)).map(c=>c.id).sort();}
  await search('needle');await page.waitForFunction(()=>document.querySelectorAll('.t-item').length===1);
  // Hold a pre-import reply until after the replacement search has completed.
  await page.evaluate(()=>window.__holdNextSearch=true);await page.locator('#search').fill('needle ');await page.waitForFunction(()=>typeof window.__releaseOldSearch==='function');
  const first=await importToAccount('add');assert.equal(first.added,1);
  await page.waitForFunction(()=>!location.hash);
  await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
  assert.equal(await page.locator('#statusbar').isVisible(),true,'Automatic home navigation must leave the committed import result visible');
  const firstObserved={backend:await expected(),tree:await visible(),query:await page.locator('#search').inputValue()};
  fs.writeFileSync(path.join(out,'first-import.json'),JSON.stringify(firstObserved,null,2));
  assert.deepEqual(firstObserved.tree,firstObserved.backend,'Successful import must refresh the current search without retyping');
  assert.equal(firstObserved.query,'needle ');assert.equal(firstObserved.tree.length,2);
  assert.equal(await page.locator('[data-account-tab="'+account+'"]').getAttribute('aria-selected'),'true');
  await page.evaluate(()=>window.__releaseOldSearch());await page.waitForFunction(()=>window.__oldSearchReturned);await page.evaluate(()=>new Promise(requestAnimationFrame));
  assert.deepEqual(await visible(),await expected(),'A pre-import reply cannot overwrite refreshed results');
  const removed=await importToAccount('remove');assert.ok(removed.updated>=1);assert.deepEqual(await visible(),await expected());assert.equal((await visible()).length,1);
  await importToAccount('match');assert.deepEqual(await visible(),await expected());assert.equal((await visible()).length,2);
  // A search error is a warning after a committed import, with a working retry.
  await page.locator('#btn-settings').click();await page.locator('[data-k=lang][data-v=en]').click();await page.locator('.settings-close').click();await page.locator('.settings-dialog').waitFor({state:'detached'});
  await page.evaluate(()=>window.__failNextSearch=true);const warning=await importToAccount('warning');assert.equal(warning.added,1);
  const notice=await page.locator('#statusbar-msg').textContent();assert.ok(notice.includes('Merged:'),notice);assert.ok(notice.includes('search results could not be refreshed'),notice);
  assert.ok(!notice.includes('Synthetic refresh failure'));assert.equal(await page.locator('#search').inputValue(),'needle ');
  await search('needle');await page.waitForFunction(()=>document.querySelectorAll('.t-item').length===3);assert.deepEqual(await visible(),await expected());
  // Change the query while the import-triggered refresh is suspended.
  await rpc('_prepare',['match']);await page.locator('[data-account-add=claude]').click();await page.waitForSelector('.new-account-page');
  await page.locator('[name=target]').selectOption('account:'+account);
  await page.evaluate(()=>{delete window.__releaseOldSearch;window.__holdNextSearch=true;});
  await page.locator('.new-account-form button[type=submit]').click();await page.waitForFunction(()=>typeof window.__releaseOldSearch==='function');
  await search('added');await page.waitForFunction(()=>document.querySelectorAll('.t-item').length===1);
  await page.evaluate(()=>window.__releaseOldSearch());await page.waitForSelector('#btn-merge:not(:disabled)');
  assert.equal(await page.locator('#search').inputValue(),'added');assert.equal((await visible()).length,1);
  await search('needle');await page.waitForFunction(()=>document.querySelectorAll('.t-item').length===3);
  const hash=await rpc('_library_hash'),searches=await page.evaluate(()=>window.__searchCalls.length);
  assert.ok((await importToAccount('cancel')).cancelled);assert.equal(await rpc('_library_hash'),hash);assert.equal(await page.evaluate(()=>window.__searchCalls.length),searches);
  assert.ok((await importToAccount('invalid')).error_code);assert.equal(await rpc('_library_hash'),hash);assert.equal(await page.evaluate(()=>window.__searchCalls.length),searches);
  assert.equal((await page.locator('#statusbar-msg').textContent()).includes('Merged:'),false);assert.equal(await page.locator('.import-refresh-retry').count(),0);
  const failureNotice=await page.locator('#statusbar').boundingBox(),returnButton=await page.locator('.import-back').boundingBox();
  assert.ok(failureNotice.y+failureNotice.height<=returnButton.y,'Diagnostic failure notice must not cover the return button');
  await page.screenshot({path:path.join(out,'import-failure-return.png')});
  await page.locator('.import-back').click();await page.waitForSelector('#btn-merge');
  await search('');const emptyCalls=await page.evaluate(()=>window.__searchCalls.length);await importToAccount('empty');assert.equal(await page.evaluate(()=>window.__searchCalls.length),emptyCalls);
  assert.equal((await visible()).length,4);await search('needle');await page.waitForFunction(()=>document.querySelectorAll('.t-item').length===3);
  // Existing reading and independent project selection survive a homepage import.
  await page.locator('#btn-project-search').click();await page.locator('.project-query').fill('Other');await page.waitForSelector('[data-project-id]');await page.locator('[data-project-id]').first().check();
  await page.locator('.project-close').click();await page.locator('.project-dialog').waitFor({state:'detached'});
  await rpc('_prepare',['match']);await page.evaluate(()=>window.__holdImport=true);await page.locator('#btn-merge').click();await page.waitForFunction(()=>typeof window.__releaseImport==='function');
  const old=(await rpc('get_conversations')).find(c=>c.uuid==='search-old'&&c.account_id===account);
  await page.locator('.t-item[data-id="'+old.id+'"]').click();await page.waitForSelector('.conv-title');
  await page.evaluate(()=>document.querySelector('#main').scrollTop=600);const route=await page.evaluate(()=>location.hash);
  const readerReturns=await page.evaluate(()=>window.__searchReturns.length);
  await page.evaluate(()=>window.__releaseImport());await page.waitForFunction(n=>window.__searchReturns.length>n,readerReturns);await page.evaluate(()=>new Promise(requestAnimationFrame));
  assert.equal(await page.evaluate(()=>location.hash),route);assert.equal(await page.locator('#main').evaluate(n=>n.scrollTop),600);
  assert.equal(await page.locator('#search').inputValue(),'needle');assert.equal(await page.locator('[data-account-tab="'+account+'"]').getAttribute('aria-selected'),'true');
  await page.locator('#btn-project-search').click();assert.equal(await page.locator('.project-query').inputValue(),'Other');await page.waitForFunction(()=>document.querySelector('.project-selection')?.textContent.includes('1'));
  assert.equal(await page.locator('#search').inputValue(),'needle');await page.locator('.project-close').click();await page.locator('.project-dialog').waitFor({state:'detached'});
  await page.screenshot({path:path.join(out,'import-search-en.png')});
  // A committed import survives list/catalog/search refresh failures. Retry is read-only.
  const crypto=require('node:crypto');
  function diskSnapshot(){return Object.fromEntries(fs.readdirSync(fixture,{recursive:true}).filter(n=>fs.statSync(path.join(fixture,n)).isFile()).sort().map(n=>[n,crypto.createHash('sha256').update(fs.readFileSync(path.join(fixture,n))).digest('hex')]));}
  await page.locator('#nav-home').click();await page.waitForSelector('#btn-merge');
  // Normal precise imports must remain visible after automatic navigation and rendered frames.
  const navigationChecks=[];
  for(const [index,test] of [{lang:'zh',fresh:false,warnings:false},{lang:'en',fresh:false,warnings:true},{lang:'zh',fresh:true,warnings:true},{lang:'en',fresh:true,warnings:false}].entries()){
   await page.locator('#btn-settings').click();await page.locator('[data-k=lang][data-v='+test.lang+']').click();await page.locator('.settings-close').click();await page.locator('.settings-dialog').waitFor({state:'detached'});
   await page.evaluate(value=>window.__auxiliaryWarnings=value,test.warnings);
   const committed=await importToAccount('match',test.fresh?'Notice '+test.lang:undefined);
   await page.waitForFunction(()=>!location.hash&&!!document.querySelector('#btn-merge'));
   await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
   const message=await page.locator('#statusbar-msg').innerText(),summary=await page.evaluate(r=>window.t('scan.result',r),committed);
   assert.ok(message.includes(summary),message);assert.equal(await page.locator('#statusbar').isVisible(),true);
   if(test.warnings){assert.ok(message.includes('Synthetic operation record failure'),message);assert.ok(message.includes('Synthetic merge log failure'),message);}
   const unchanged=diskSnapshot(),imports=await page.evaluate(()=>window.__imports.length);
   await page.setViewportSize({width:480,height:780});
   const bounds=await page.locator('#statusbar-msg').boundingBox();assert.ok(bounds&&bounds.x>=0&&bounds.x+bounds.width<=480&&bounds.y>=0&&bounds.y<780);
   assert.ok((await page.locator('#statusbar-msg').innerText()).includes(summary));
   await page.screenshot({path:path.join(out,'completion-'+index+'-'+test.lang+'-narrow.png')});await page.setViewportSize({width:1150,height:850});await page.waitForFunction(()=>document.querySelector('#layout').classList.contains('collapsed')===matchMedia('(max-width:700px)').matches);
   if(index===0){
    await page.goBack();await page.waitForSelector('.new-account-page');assert.equal(await page.locator('#statusbar').isVisible(),false);
    await page.goForward();await page.waitForSelector('#btn-merge');assert.equal(await page.locator('#statusbar').isVisible(),false);
   }else{
    await page.locator('#btn-help').click();await page.waitForFunction(()=>location.hash==='#about');assert.equal(await page.locator('#statusbar').isVisible(),false);
    await page.locator('#nav-home').click();await page.waitForSelector('#btn-merge');assert.equal(await page.locator('#statusbar').isVisible(),false);
   }
   assert.deepEqual(diskSnapshot(),unchanged);assert.equal(await page.evaluate(()=>window.__imports.length),imports);
   navigationChecks.push({...test,summary,visibleAfterAutomaticHome:true,manualNavigationHides:true,historyOrNavigationReadonly:true});
   await page.locator('[data-account-tab="'+account+'"]').click();await page.waitForSelector('#btn-merge');
  }
  await page.evaluate(()=>window.__auxiliaryWarnings=false);
  // Closing or navigating during the scan/refresh must not resurrect a result or hijack the route.
  for(const test of [{phase:'scan',action:'navigate'},{phase:'refresh',action:'navigate'},{phase:'scan',action:'dismiss'},{phase:'refresh',action:'dismiss'},{phase:'refresh',action:'roundtrip'}]){
   await rpc('_prepare',['match']);await page.locator('[data-account-add=claude]').click();await page.waitForSelector('.new-account-page');
   await page.locator('[name=target]').selectOption('account:'+account);
   await page.evaluate(phase=>{delete window.__releaseImport;delete window.__releaseReload;if(phase==='scan')window.__holdImport=true;else window.__holdReload=true;},test.phase);
   await page.locator('.new-account-form button[type=submit]').click();
   await page.waitForFunction(phase=>typeof window[phase==='scan'?'__releaseImport':'__releaseReload']==='function',test.phase);
   const unchanged=diskSnapshot(),imports=await page.evaluate(()=>window.__imports.length);
   if(test.action==='navigate'){
    await page.locator('.t-item[data-id="'+old.id+'"]').click();await page.waitForSelector('.conv-title');await page.locator('#main').evaluate(n=>n.scrollTop=600);
   }else if(test.action==='roundtrip'){
    await page.locator('#btn-help').click();await page.waitForFunction(()=>location.hash==='#about');
    await page.goBack();await page.waitForSelector('.new-account-page');
   }else await page.locator('#statusbar-close').click();
   const origin=await page.evaluate(()=>location.hash);
   await page.evaluate(phase=>window[phase==='scan'?'__releaseImport':'__releaseReload'](),test.phase);
   await page.waitForFunction(()=>!document.querySelector('#btn-merge')?.disabled&&!document.querySelector('.new-account-form button[type=submit]')?.disabled);
   await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
   assert.equal(await page.evaluate(()=>location.hash),origin);assert.equal(await page.locator('#statusbar').isVisible(),false);
   if(test.action==='navigate')assert.equal(await page.locator('#main').evaluate(n=>n.scrollTop),600);
   assert.deepEqual(diskSnapshot(),unchanged);assert.equal(await page.evaluate(()=>window.__imports.length),imports);
   navigationChecks.push({...test,lateResultDiscarded:true,routeAndScrollKept:true,readonlyAfterCommit:true});
   await page.locator('#nav-home').click();await page.waitForSelector('#btn-merge');
  }
  fs.writeFileSync(path.join(out,'navigation-checks.json'),JSON.stringify(navigationChecks,null,2));
  const refreshChecks=[];
  for(const [index,failures] of [['list'],['catalog'],['search'],['list','catalog','search']].entries()){
   const zh=index===0;
   await page.locator('#btn-settings').click();await page.locator('[data-k=lang][data-v='+(zh?'zh':'en')+']').click();await page.locator('.settings-close').click();await page.locator('.settings-dialog').waitFor({state:'detached'});
   await page.evaluate(f=>window.__failRefreshAfterImport=f,failures);
   const committed=await importToAccount('match');assert.ok(committed.updated>0);
   await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
   const warning=await page.locator('#statusbar-msg').textContent();
   fs.writeFileSync(path.join(out,'refresh-'+failures.join('-')+'.json'),JSON.stringify({failures,committed,warning,visible:await page.locator('#statusbar').isVisible()},null,2));
   assert.ok(warning.includes(zh?'合并完成':'Merged:'),'Refresh errors must retain the actual committed import summary');
   assert.ok(warning.includes(zh?'无需重新导入':'No need to import again'),warning);assert.equal(await page.locator('#statusbar').isVisible(),true);
   assert.equal(warning.includes('Synthetic'),false);assert.equal(await page.locator('.import-refresh-retry').isVisible(),true);
   await page.setViewportSize({width:480,height:760});await page.waitForFunction(()=>document.querySelector('#layout').classList.contains('collapsed')===matchMedia('(max-width:700px)').matches);assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),true);
   assert.equal(await page.locator('#statusbar').evaluate(n=>{n.scrollTop=0;const p=n.getBoundingClientRect(),b=n.querySelector('.import-refresh-retry').getBoundingClientRect();return b.top>=p.top&&b.bottom<=p.bottom;}),true,'The retry action must be visible before long import details at 480px');
   await page.screenshot({path:path.join(out,'refresh-'+(zh?'zh':'en')+'-'+index+'-narrow.png')});await page.setViewportSize({width:1150,height:850});await page.waitForFunction(()=>document.querySelector('#layout').classList.contains('collapsed')===matchMedia('(max-width:700px)').matches);
   const unchanged=diskSnapshot(),importCount=await page.evaluate(()=>window.__imports.length);
   const route=await page.evaluate(()=>location.hash),query=await page.locator('#search').inputValue();
   const selection=await page.locator('[data-account-tab="'+account+'"]').getAttribute('aria-selected');
   await page.locator('.import-refresh-retry').click();await page.waitForSelector('.import-refresh-retry:not(:disabled)');
   assert.ok((await page.locator('#statusbar-msg').textContent()).includes(zh?'无需重新导入':'No need to import again'));
   assert.deepEqual(diskSnapshot(),unchanged);assert.equal(await page.evaluate(()=>window.__imports.length),importCount);
   await page.evaluate(()=>window.__refreshFailures=[]);await page.locator('.import-refresh-retry').click();
   await page.waitForFunction(()=>!document.querySelector('.import-refresh-retry')&&!document.querySelector('.new-account-form button[type=submit]')?.disabled);
   assert.equal(await page.locator('#statusbar').isVisible(),true);assert.ok((await page.locator('#statusbar-msg').textContent()).includes(zh?'合并完成':'Merged:'));
   assert.equal(await page.evaluate(()=>location.hash),route);assert.equal(await page.locator('#search').inputValue(),query);
   assert.equal(await page.locator('[data-account-tab="'+account+'"]').getAttribute('aria-selected'),selection);
   assert.equal(await page.locator('[name=target]').inputValue(),'account:'+account);assert.deepEqual(await visible(),await expected());
   assert.deepEqual(diskSnapshot(),unchanged);assert.equal(await page.evaluate(()=>window.__imports.length),importCount);
   refreshChecks.push({failures,committedSummaryVisible:true,repeatedFailureVisible:true,retryReadonly:true,stateKept:true,retryVisibleAt480:true});
  }
  // A retry cannot reappear over a dismissed result, or over a user-selected reading view.
  for(const action of ['query','dismiss','navigate']){
   await page.evaluate(()=>window.__failRefreshAfterImport=['list']);await importToAccount('match');
   await page.waitForSelector('.import-refresh-retry');const unchanged=diskSnapshot(),imports=await page.evaluate(()=>window.__imports.length);
   await page.evaluate(()=>{window.__refreshFailures=[];window.__holdReload=true;delete window.__releaseReload;});
   const readCount=await page.evaluate(()=>window.__refreshReads.length);
   await page.locator('.import-refresh-retry').click();await page.waitForFunction(()=>typeof window.__releaseReload==='function');
   await page.locator('.import-refresh-retry').dispatchEvent('click');
   assert.equal(await page.evaluate(()=>window.__refreshReads.length),readCount+1,'A double click must not start another refresh');
   let readingRoute='';
   if(action==='query')await search('added');
   else if(action==='dismiss')await page.locator('#statusbar-close').click();
   else{await page.locator('.t-item').first().click();await page.waitForSelector('.conv-title');await page.locator('#main').evaluate(n=>n.scrollTop=600);readingRoute=await page.evaluate(()=>location.hash);}
   await page.evaluate(()=>window.__releaseReload());await page.waitForFunction(()=>!document.querySelector('#btn-merge')?.disabled&&!document.querySelector('.new-account-form button[type=submit]')?.disabled);
   await page.evaluate(()=>new Promise(requestAnimationFrame));assert.equal(await page.locator('#statusbar').isVisible(),action==='query');
   if(action==='query'){
    assert.equal(await page.locator('#search').inputValue(),'added');
    const all=await rpc('get_conversations'),hits=await rpc('search',['added']);
    assert.deepEqual(await visible(),all.filter(c=>c.account_id===account&&hits.includes(c.id)).map(c=>c.id).sort());
   }
   if(action==='navigate'){assert.equal(await page.evaluate(()=>location.hash),readingRoute);assert.equal(await page.locator('#main').evaluate(n=>n.scrollTop),600);}
   assert.deepEqual(diskSnapshot(),unchanged);assert.equal(await page.evaluate(()=>window.__imports.length),imports);
   refreshChecks.push({action,doubleClickGuard:true,noStaleNotice:true,readonly:true});
   if(action==='query')await search('needle');
  }
  await page.locator('#btn-project-search').click();assert.equal(await page.locator('.project-query').inputValue(),'Other');
  await page.waitForFunction(()=>document.querySelector('.project-selection')?.textContent.includes('1'));await page.locator('.project-close').click();await page.locator('.project-dialog').waitFor({state:'detached'});
  fs.writeFileSync(path.join(out,'refresh-checks.json'),JSON.stringify(refreshChecks,null,2));
  // Actual corrupt display config after a successful commit, then read-only recovery.
  const sidebarPath=path.join(fixture,'vault/sidebar.json'),hiddenAccount=(await rpc('get_catalog')).accounts.find(a=>a.label==='2').id;
  await rpc('edit_sidebar',['hide_account',{source:'claude',account_id:hiddenAccount,confirmed:true}]);
  const validSidebar=fs.readFileSync(sidebarPath),sidebarChecks=[];
  await page.evaluate(()=>window.__breakSidebarAfterImport=true);const sidebarCommit=await importToAccount('match');assert.ok(sidebarCommit.updated>0);
  await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
  fs.writeFileSync(path.join(out,'sidebar-after-import-before-assert.json'),JSON.stringify({status:await page.locator('#statusbar-msg').textContent(),tree:await page.locator('#tree').textContent(),committed:sidebarCommit},null,2));
  assert.equal(await page.locator('.sidebar-load-error').count(),1,'A sidebar read failure must show an explicit persistent error instead of an empty scope');
  assert.ok((await page.locator('.sidebar-load-error').textContent()).includes('Sidebar display settings could not be read'));
  assert.ok((await page.locator('.sidebar-load-reason').textContent()).includes('JSONDecodeError'));
  assert.equal(await page.locator('.t-item,[data-source-base],[data-account-tab]').count(),0);
  let sidebarNotice=await page.locator('#statusbar-msg').textContent();assert.ok(sidebarNotice.includes('Merged:'));assert.ok(sidebarNotice.includes('sidebar display'));assert.equal(await page.locator('#statusbar').isVisible(),true);
  const broken=diskSnapshot(),sidebarImports=await page.evaluate(()=>window.__imports.length),sidebarRoute=await page.evaluate(()=>location.hash);
  await page.evaluate(()=>window.__refreshFailures=['list','catalog','search']);
  await page.locator('.sidebar-load-retry').click();await page.waitForSelector('.sidebar-load-retry:not(:disabled)');
  assert.deepEqual(diskSnapshot(),broken);assert.equal(await page.evaluate(()=>window.__imports.length),sidebarImports);
  assert.ok((await page.locator('#statusbar-msg').textContent()).includes('Merged:'));assert.equal(await page.locator('.sidebar-load-error').count(),1);
  assert.ok((await page.locator('#statusbar-msg').textContent()).includes('sidebar display'));
  await page.setViewportSize({width:480,height:760});await page.waitForFunction(()=>document.querySelector('#layout').classList.contains('collapsed')===matchMedia('(max-width:700px)').matches);
  assert.equal(await page.locator('#statusbar').evaluate(n=>{n.scrollTop=0;const p=n.getBoundingClientRect(),b=n.querySelector('.import-refresh-retry').getBoundingClientRect();return b.top>=p.top&&b.bottom<=p.bottom;}),true);
  await page.screenshot({path:path.join(out,'sidebar-combined-warning-en-narrow.png')});await page.setViewportSize({width:1150,height:850});await page.waitForFunction(()=>document.querySelector('#layout').classList.contains('collapsed')===matchMedia('(max-width:700px)').matches);
  await page.evaluate(()=>window.__refreshFailures=[]);
  fs.writeFileSync(sidebarPath,validSidebar);const repaired=diskSnapshot();await page.locator('.sidebar-load-retry').click();
  await page.waitForFunction(()=>!document.querySelector('.sidebar-load-error')&&!document.querySelector('.import-refresh-retry'));
  assert.deepEqual(diskSnapshot(),repaired);assert.equal(await page.evaluate(()=>window.__imports.length),sidebarImports);
  assert.ok((await page.locator('#statusbar-msg').textContent()).includes('Merged:'));assert.equal(await page.locator('#statusbar').isVisible(),true);
  assert.equal(await page.locator('[data-account-tab="'+hiddenAccount+'"]').count(),0);assert.equal(await page.evaluate(()=>location.hash),sidebarRoute);
  sidebarChecks.push({afterCommit:true,actualCorruptJson:true,summaryAndWarningVisible:true,repeatedRetryReadonly:true,restoredOnlyAfterRepair:true,hiddenAccountKept:true});
  // Startup failures persist through searches/language changes and require no disk writes.
  for(const mode of ['corrupt','transport']){
   if(mode==='corrupt')fs.writeFileSync(sidebarPath,'{invalid synthetic sidebar','utf8');
   await page.goto(pathToFileURL(path.join(repo,'v2/web/index.html')).href);
   await page.evaluate(mode=>{window.__rejectSidebar=mode==='transport';window.dispatchEvent(new Event('pywebviewready'));},mode);
   await page.waitForSelector('.sidebar-load-retry:not(:disabled)');const unchanged=diskSnapshot();
   assert.equal(await page.locator('.t-item,[data-account-tab]').count(),0);assert.equal(await page.locator('.sidebar-load-error img').count(),0);
   await page.locator('#search').fill('absent');await page.waitForFunction(()=>window.__searchReturns.length>0);
   assert.equal(await page.locator('.sidebar-load-error').count(),1);assert.ok(!(await page.locator('#tree').textContent()).includes('没有匹配'));
   await page.evaluate(()=>{window.__holdNextSidebar=true;delete window.__releaseSidebar;});const readCount=await page.evaluate(()=>window.__sidebarReads);
   await page.locator('.sidebar-load-retry').click();await page.waitForFunction(()=>typeof window.__releaseSidebar==='function');
   assert.equal(await page.locator('.sidebar-load-retry').isDisabled(),true);await page.locator('.sidebar-load-retry').dispatchEvent('click');
   assert.equal(await page.evaluate(()=>window.__sidebarReads),readCount+1);await page.evaluate(()=>window.__releaseSidebar());
   await page.waitForSelector('.sidebar-load-retry:not(:disabled)');assert.deepEqual(diskSnapshot(),unchanged);
   await page.setViewportSize({width:480,height:760});await page.waitForFunction(()=>document.querySelector('#layout').classList.contains('collapsed')===matchMedia('(max-width:700px)').matches);await page.locator('#btn-expand').click();await page.locator('.sidebar-load-error details').evaluate(n=>n.open=true);
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),true);await page.screenshot({path:path.join(out,'sidebar-'+mode+'-zh-narrow.png')});await page.setViewportSize({width:1150,height:850});await page.waitForFunction(()=>document.querySelector('#layout').classList.contains('collapsed')===matchMedia('(max-width:700px)').matches);
   await page.locator('#btn-settings').click();await page.locator('[data-k=lang][data-v=en]').click();await page.locator('.settings-close').click();await page.locator('.settings-dialog').waitFor({state:'detached'});
   await page.setViewportSize({width:480,height:760});await page.waitForFunction(()=>document.querySelector('#layout').classList.contains('collapsed')===matchMedia('(max-width:700px)').matches);await page.locator('#btn-expand').click();
   assert.ok((await page.locator('.sidebar-load-error').textContent()).includes('Sidebar display settings could not be read'));
   await page.locator('.sidebar-load-error details').evaluate(n=>n.open=true);
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),true);
   await page.screenshot({path:path.join(out,'sidebar-'+mode+'-en-narrow.png')});await page.setViewportSize({width:1150,height:850});await page.waitForFunction(()=>document.querySelector('#layout').classList.contains('collapsed')===matchMedia('(max-width:700px)').matches);
   assert.deepEqual(diskSnapshot(),unchanged);
   if(mode==='corrupt')fs.writeFileSync(sidebarPath,validSidebar);else await page.evaluate(()=>window.__rejectSidebar=false);
   const recovery=diskSnapshot();await page.locator('.sidebar-load-retry').click();await page.waitForFunction(()=>!document.querySelector('.sidebar-load-error'));
   assert.deepEqual(diskSnapshot(),recovery);assert.equal(await page.locator('[data-account-tab="'+hiddenAccount+'"]').count(),0);
   assert.equal(await page.locator('#search').inputValue(),'absent');
   sidebarChecks.push({startup:mode,persistentError:true,escapedReason:true,bilingualNarrow:true,retryReadonly:true,recoveryKeepsHidden:true});
  }
  // Older sidebar replies must not clear a newer error or replace a newer valid state.
  for(const oldError of [false,true]){
   fs.writeFileSync(sidebarPath,oldError?'{invalid synthetic sidebar':validSidebar);
   await page.goto(pathToFileURL(path.join(repo,'v2/web/index.html')).href);
   await page.evaluate(()=>{window.__holdNextSidebar=true;window.dispatchEvent(new Event('pywebviewready'));});await page.waitForFunction(()=>typeof window.__releaseSidebar==='function');
   fs.writeFileSync(sidebarPath,oldError?validSidebar:'{invalid synthetic sidebar');const unchanged=diskSnapshot();
   await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));await page.waitForFunction(()=>window.__sidebarReturns.length===1);
   if(oldError)await page.waitForSelector('[data-account-tab]');else await page.waitForSelector('.sidebar-load-error');
   await page.evaluate(()=>window.__releaseSidebar());await page.waitForFunction(()=>window.__sidebarReturns.length===2);await page.evaluate(()=>new Promise(requestAnimationFrame));
   assert.equal(await page.locator('.sidebar-load-error').count(),oldError?0:1);assert.deepEqual(diskSnapshot(),unchanged);
   if(!oldError){fs.writeFileSync(sidebarPath,validSidebar);await page.locator('.sidebar-load-retry').click();await page.waitForFunction(()=>!document.querySelector('.sidebar-load-error'));}
   assert.equal(await page.locator('[data-account-tab="'+hiddenAccount+'"]').count(),0);
   sidebarChecks.push({oldReplyWasError:oldError,lateReplyDiscarded:true,archiveAndConfigUntouched:true});
  }
  fs.writeFileSync(path.join(out,'sidebar-error-checks.json'),JSON.stringify(sidebarChecks,null,2));
  assert.deepEqual(errors,[]);assert.deepEqual(requests,[]);assert.deepEqual(await page.evaluate(()=>window.__t_missing),[]);assert.equal(stderr,'');
  fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify({ok:true,actualApi:true,addedMatches:true,updatedMatchRemovedAndRestored:true,
   staleReplyRejected:true,queryChangedDuringRefresh:true,queryAndAccountRetained:true,searchFailureWarning:true,cancelFailureNoRefresh:true,emptyQueryNoSearch:true,
   readerRouteAndScrollRetained:true,projectQueryAndSelectionIndependent:true,refreshFailuresAndReadonlyRetry:true,sidebarReadFailuresAndRecovery:true,requests,errors},null,2));
  console.log('Actual import/search refresh, old replies, warnings, empty/cancel/failure and state: PASS');
 }finally{await browser.close();child.stdin.end();child.kill();}
})().catch(error=>{console.error(error);process.exitCode=1;});

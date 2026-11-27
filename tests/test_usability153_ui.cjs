// Actual UI with synthetic bridge; immutable history and explicit account choices.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {pathToFileURL}=require('node:url'),{chromium}=require('playwright');
const out=process.env.MCA_TEST_OUTPUT;if(!out)throw Error('Project output required');
(async()=>{
 fs.mkdirSync(out,{recursive:true});const browser=await chromium.launch({headless:true,executablePath:process.env.MCA_BROWSER_EXE});
 try{
  const page=await browser.newPage({viewport:{width:1150,height:850}}),errors=[];let outbound=0;
  page.on('pageerror',e=>errors.push(e.message));await page.route(/^https?:/,r=>{outbound++;return r.abort();});
  await page.addInitScript(()=>{
   const cs=[{id:'c/one',uuid:'one',source:'claude',account_id:'account-a',name:'Synthetic',created_at:'2026-01-01T00:00:00Z',messages:[]}];
   const accounts=[{id:'account-a',source:'claude',label:'Same'}];
   const outcomes=['committed','rejected','failed','recovery_required','cancelled'];
   const reports=outcomes.map((outcome,i)=>({report_id:String(i).padStart(32,'0'),created_at:'2026-01-01T00:00:00Z',provider:'claude',outcome,available:true}));
   reports.push({report_id:'bad',available:false});window.__reportBytes=JSON.stringify(reports);window.__reports=reports;window.__exportIds=[];
   window.__path='D:\\Synthetic folder\\'+('long directory\\'.repeat(12))+'missing.json';
   window.pywebview={api:{ensure_vault:async()=>({ok:true}),get_settings:async()=>({theme:'warm',fontsize:'medium',lang:'zh'}),save_settings:async()=>({ok:true}),get_conversations:async()=>cs,get_catalog:async()=>({accounts,projects:[],memories:[],memberships:{}}),
    start_storage_scan:async()=>({token:'synthetic-storage',state:'scanning'}),
    get_storage_scan:async()=>({state:'complete',result:{bytes:1536,files:2,complete:true,measured_at:'2026-01-01T00:00:00Z',categories:[],external:[]}}),search:async()=>[],
    list_diagnostic_reports:async()=>({reports,total:reports.length,more:false}),
    get_diagnostic_report:async id=>{const row=reports.find(r=>r.report_id===(id || reports[0].report_id));return {available:true,saved:true,report_id:row.report_id,digest:row.report_id,filename:'synthetic.md',markdown:'# Synthetic '+row.outcome,report:{created_at:row.created_at,import_report:{provider:'claude',outcome:row.outcome,transaction:{master:'unchanged',attachments:'unchanged',accounts:'unchanged',md:'unchanged'}},structure:{status:'partial',files:[],nodes:0}}};},
    export_diagnostic_report:async id=>{window.__exportIds.push(id);return {saved:true,report_id:id};},
    scan_import:async()=>({error_code:'invalidBackup',detail:'Missing input: '+window.__path})
   }};
  });
  await page.goto(pathToFileURL(path.resolve(__dirname,'../v2/web/index.html')).href);await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));await page.waitForSelector('[data-account-tab=account-a]');
  assert.match(await page.locator('[data-account-tab=account-a]').getAttribute('title'),/Same · 1篇对话/);
  await page.locator('#search').fill('no match');await page.waitForTimeout(100);
  assert.match(await page.locator('[data-account-tab=account-a]').getAttribute('title'),/1篇对话/);
  await page.locator('#search').fill('');
  async function openPicker(){await page.evaluate(()=>{window.__choice='pending';const ui=ImportAccounts.create({t:window.t,esc:s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),accounts:()=>[{id:'account-a',label:'Same',original:'Same',count:1}],source:()=> 'Claude'});ui.chooseTargets({folders:[{key:'0',source:'claude',name:'Synthetic backup '+('long '.repeat(8))}]}).then(r=>window.__choice=r);});}
  await openPicker();const field=page.locator('.import-target-dialog fieldset'),mode=field.locator('[name=target]');
  assert.deepEqual(await mode.locator('option').evaluateAll(ns=>ns.map(n=>n.value)),['','account:account-a','new']);
  assert.equal(await field.locator('select').count(),1);
  assert.equal(await page.locator('.import-target-dialog .import-legacy').getAttribute('open'),null);
  await page.locator('.import-target-dialog button[type=submit]').click();assert.match(await page.locator('.import-target-dialog [role=alert]').textContent(),/选择/);
  await mode.selectOption('new');await field.locator('input').fill('Same');await page.locator('.import-target-dialog button[type=submit]').click();await page.locator('[data-confirm-target]').click();
  assert.equal(await mode.inputValue(),'account:account-a');
  await page.locator('.import-target-dialog button[type=submit]').click();await page.waitForFunction(()=>window.__choice!=='pending');assert.equal((await page.evaluate(()=>window.__choice)).choices[0].account_id,'account-a');
  await openPicker();await page.locator('.import-target-dialog .import-legacy summary').click();await page.locator('[data-legacy-target]').click();await page.locator('.import-target-dialog .import-legacy summary').click();assert.equal(await field.locator('.import-target-summary').isVisible(),true);
  await page.setViewportSize({width:480,height:850});await page.screenshot({path:path.join(out,'accounts-zh-480.png')});
  assert.ok(await page.locator('.import-target-dialog').evaluate(n=>n.scrollWidth<=n.clientWidth+1));
  await page.locator('.import-target-dialog button[type=submit]').click();await page.waitForFunction(()=>window.__choice!=='pending');assert.equal((await page.evaluate(()=>window.__choice)).choices[0].account_id,'');
  await page.setViewportSize({width:1150,height:850});
  await page.locator('#btn-settings').click();await page.locator('[data-settings-tab=storage]').click();await page.waitForFunction(()=>document.querySelector('.storage-status')?.textContent.includes('1.5 KiB'));
  await page.screenshot({path:path.join(out,'storage-zh-1150.png')});
  await page.evaluate(()=>{window.__usage=window.pywebview.api.get_storage_scan;window.pywebview.api.get_storage_scan=()=>new Promise(resolve=>window.__usageRelease=resolve);});
  await page.locator('[data-storage-refresh]').click();await page.waitForFunction(()=>typeof window.__usageRelease==='function');await page.locator('[data-settings-tab=appearance]').click();
  await page.evaluate(()=>{window.__usageRelease({state:'complete',result:{bytes:99,files:99,complete:true,categories:[],external:[]}});window.pywebview.api.get_storage_scan=window.__usage;});
  assert.equal(await page.locator('.storage-status').count(),0);
  await page.locator('[data-settings-tab=general]').click();
  for(const lang of ['zh','en']){
   if(lang==='en'){await page.locator('[data-settings-tab=general]').click();await page.locator('[data-k=lang][data-v=en]').click();}
   await page.locator('[data-settings-tab=storage]').click();await page.waitForFunction(()=>document.querySelector('.storage-status')?.textContent.includes('1.5 KiB'));
   await page.setViewportSize({width:480,height:850});await page.screenshot({path:path.join(out,`storage-${lang}-480.png`)});
   await page.locator('[data-settings-tab=compatibility]').click();await page.waitForFunction(()=>document.querySelector('.settings-body')?.getAttribute('aria-busy')==='false');
   const filter=page.locator('[data-diagnostic=filter]'),history=page.locator('[data-diagnostic=history]');
   await filter.selectOption('attention');await page.waitForFunction(()=>document.querySelector('.settings-body')?.getAttribute('aria-busy')==='false');assert.equal(await history.locator('option').count(),4);
   await filter.selectOption('committed');await page.waitForFunction(()=>document.querySelector('.settings-body')?.getAttribute('aria-busy')==='false');assert.equal(await history.locator('option').count(),1);
   await page.locator('[data-diagnostic=export]').click();await page.locator('[data-diagnostic=confirm]').click();
   await filter.selectOption('cancelled');await page.waitForFunction(()=>document.querySelector('.settings-body')?.getAttribute('aria-busy')==='false');assert.equal(await history.locator('option').count(),1);
   for(const width of [1150,480]){await page.setViewportSize({width,height:850});await page.locator('.settings-content').evaluate(n=>n.scrollTop=0);await page.screenshot({path:path.join(out,`diagnostic-filter-${lang}-${width}.png`)});assert.ok(await page.locator('.settings-content').evaluate(n=>n.scrollWidth<=n.clientWidth+1));}
   await filter.selectOption('all');await page.waitForFunction(()=>document.querySelector('.settings-body')?.getAttribute('aria-busy')==='false');assert.equal(await history.locator('option').count(),6);
  }
  assert.equal(await page.evaluate(()=>JSON.stringify(window.__reports)===window.__reportBytes),true);
  assert.deepEqual(await page.evaluate(()=>window.__exportIds),['0'.repeat(32),'0'.repeat(32)]);
  await page.locator('[data-diagnostic=filter]').selectOption('attention');await page.waitForFunction(()=>document.querySelector('.settings-body')?.getAttribute('aria-busy')==='false');
  await page.evaluate(()=>{const api=window.pywebview.api;window.__getReport=api.get_diagnostic_report;api.get_diagnostic_report=async id=>{if(id && id!=='d'.repeat(32))return window.__getReport(id);const r=await window.__getReport(window.__reports[0].report_id);r.saved=false;r.report_id='d'.repeat(32);r.digest=r.report_id;return r;};window.dispatchEvent(new Event('mca-diagnostics-changed'));});
  await page.waitForFunction(()=>document.querySelector('.settings-body')?.getAttribute('aria-busy')==='false');assert.equal(await page.locator('[data-diagnostic=history] option[value="'+('d'.repeat(32))+'"]').count(),1);
  await page.locator('[data-diagnostic=history]').selectOption('d'.repeat(32));await page.waitForFunction(()=>document.querySelector('.settings-body')?.getAttribute('aria-busy')==='false');assert.match(await page.locator('.diagnostic-result').textContent(),/Automatic saving failed/);
  await page.evaluate(()=>{window.pywebview.api.get_diagnostic_report=window.__getReport;window.dispatchEvent(new Event('mca-diagnostics-changed'));});await page.waitForFunction(()=>document.querySelector('.settings-body')?.getAttribute('aria-busy')==='false');
  await page.locator('[data-diagnostic=filter]').selectOption('cancelled');await page.waitForFunction(()=>document.querySelector('.settings-body')?.getAttribute('aria-busy')==='false');
  await page.evaluate(()=>{window.__list=window.pywebview.api.list_diagnostic_reports;window.pywebview.api.list_diagnostic_reports=async()=>({reports:window.__reports.slice(0,1),total:1,more:false});window.dispatchEvent(new Event('mca-diagnostics-changed'));});
  await page.waitForFunction(()=>document.querySelector('.settings-body')?.getAttribute('aria-busy')==='false');assert.equal(await page.locator('[data-diagnostic=history] option').count(),0);assert.equal(await page.locator('[data-diagnostic=export]').isDisabled(),true);assert.match(await page.locator('.diagnostic-result').textContent(),/No reports match/);
  await page.evaluate(()=>{window.pywebview.api.list_diagnostic_reports=window.__list;window.dispatchEvent(new Event('mca-diagnostics-changed'));});await page.waitForFunction(()=>document.querySelector('.settings-body')?.getAttribute('aria-busy')==='false');
  await page.setViewportSize({width:1150,height:850});await page.locator('.settings-close').click();await page.locator('#btn-settings').click();await page.locator('[data-settings-tab=compatibility]').click();assert.equal(await page.locator('[data-diagnostic=filter]').inputValue(),'all');await page.locator('.settings-close').click();
  await page.setViewportSize({width:1150,height:850});await page.locator('[data-account-add=claude]').click();await page.locator('.new-account-form button[type=submit]').click();await page.waitForSelector('.status-error-details');
  assert.equal(await page.locator('.status-error-details').getAttribute('open'),null);assert.equal(await page.locator('#statusbar-msg').evaluate(n=>Array.from(n.childNodes).filter(n=>n.nodeType===3).map(n=>n.textContent).join('').includes('D:\\')),false);
  await page.locator('.status-error-details summary').click();assert.ok((await page.locator('.status-error-details textarea').inputValue()).includes(await page.evaluate(()=>window.__path)));
  await page.setViewportSize({width:480,height:850});await page.screenshot({path:path.join(out,'error-path-en-480.png')});
  assert.equal(await page.evaluate(()=>window.__t_missing.length),0);assert.deepEqual(errors,[]);assert.equal(outbound,0);
  fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify({ok:true,accountModes:true,legacyExplicit:true,sameNameById:true,backupUsage:true,resultFilters:true,historyUnchanged:true,selectedExport:true,accountFullCounts:true,errorPathExpandable:true,errors,outbound},null,2));
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});

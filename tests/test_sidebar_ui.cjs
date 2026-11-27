// Actual UI and Python sidebar storage; synthetic archive only, no external requests.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {execFileSync}=require('node:child_process'),{pathToFileURL}=require('node:url');
const {chromium}=require('playwright');
const out=process.env.MCA_TEST_OUTPUT || path.resolve(__dirname,'../../测试输出/当前运行/test_sidebar_ui');
const python=process.env.MCA_PYTHON;
if(!python)throw Error('MCA_PYTHON must identify a usable Python runtime');
const providers=['claude','grok','gpt','deepseek'],accounts=providers.flatMap(s=>[1,2].map(n=>({id:s+n,source:s,label:s==='claude'?'Claude 2号':String(n)})));
const cs=accounts.map(a=>({id:'c/'+a.id,uuid:a.id,source:a.source,account_id:a.id,name:'needle '+a.id,
  created_at:'2026-10-18T00:00:00Z',updated_at:'2026-10-18T00:00:00Z',messages:[]}));
cs.push({...cs[0],id:'c/legacy',uuid:'legacy',account_id:'',name:'needle legacy'});
(async()=>{
 fs.mkdirSync(out,{recursive:true});
 const vault=fs.mkdtempSync(path.join(out,'synthetic-vault-')),data=path.join(vault,'data.json'),state=path.join(vault,'sidebar.json');
 fs.writeFileSync(data,JSON.stringify({schema_version:2,conversations:cs,catalog:{accounts,projects:[],memories:[],links:{}}}));
 const original=fs.readFileSync(data);
 function backend(action,options){
  const code="import sys,json;from pathlib import Path;sys.path.insert(0,sys.argv[1]);import core,sidebar;lib=core.load_library(Path(sys.argv[2]));p=Path(sys.argv[3]);print(json.dumps(sidebar.load(p,lib) if sys.argv[4]=='get' else sidebar.change(p,lib,sys.argv[4],json.loads(sys.argv[5]))))";
  return JSON.parse(execFileSync(python,['-X','utf8','-B','-c',code,path.resolve(__dirname,'../v2'),data,state,action,JSON.stringify(options||{})],{encoding:'utf8'}));
 }
 const browser=await chromium.launch({headless:true,executablePath:process.env.MCA_BROWSER_EXE,
  args:['--disable-background-networking','--disable-component-update','--no-first-run']});
 try{
  const page=await browser.newPage({viewport:{width:1150,height:850}}),errors=[];let outbound=0;
  page.on('pageerror',e=>errors.push(e.message));await page.route(/^https?:/,async r=>{outbound++;await r.abort();});
  await page.exposeFunction('__sidebarGet',()=>backend('get'));
  await page.exposeFunction('__sidebarEdit',(action,options)=>backend(action,options));
  await page.addInitScript(({cs,accounts})=>{
   window.pywebview={api:{ensure_vault:async()=>({ok:true}),get_settings:async()=>({lang:'zh'}),save_settings:async()=>({ok:true}),
    get_conversations:async()=>cs,get_catalog:async()=>({accounts,projects:[],memories:[],memberships:{}}),
    get_conversation:async id=>cs.find(c=>c.id===id),get_sidebar:()=>window.__sidebarGet(),
    edit_sidebar:(action,opts)=>{(window.__edits || (window.__edits=[])).push({action,opts});return window.__failEdit?Promise.resolve({error_code:'internal',detail:'synthetic write failure'}):window.__sidebarEdit(action,opts);},
    search:async()=>cs.map(c=>c.id),project_search:async()=>cs.map(c=>({...c,hits:1,snippet:'needle'}))}};
  },{cs,accounts});
  async function load(){await page.goto(pathToFileURL(path.resolve(__dirname,'../v2/web/index.html')).href);await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));await page.waitForSelector('[data-source-base="grok"]');}
  const base=s=>page.locator('[data-source-base="'+s+'"]');
  const tab=id=>page.locator('[data-account-tab="'+id+'"]');
  async function manage(target,label){await target.click({button:'right'});await page.getByRole('menuitem',{name:label,exact:true}).click();await page.waitForSelector('.sidebar-dialog[open]');}
  async function save(label){if(label!==undefined)await page.locator('.sidebar-dialog input').fill(label);await page.locator('.sidebar-dialog button[type=submit]').click();await page.locator('.sidebar-dialog').waitFor({state:'detached'});}
  async function create(s,label){await manage(page.locator('#tree'),'新建平台分组');await page.locator('.sidebar-dialog select').selectOption(s);await save(label);}
  await load();
  const platformOrder=['gpt','claude','deepseek','grok'];
  async function assertPlatformOrder(){
   assert.deepEqual(await page.locator('[data-source-base]').evaluateAll(ns=>ns.map(n=>n.dataset.sourceBase)),platformOrder);
   assert.deepEqual(await page.locator('[data-loc-src]').evaluateAll(ns=>ns.map(n=>n.dataset.locSrc)),platformOrder);
  }
  assert.deepEqual(await page.locator('[data-source-base]').allTextContents(),['ChatGPT','Claude','DeepSeek','Grok']);
  await assertPlatformOrder();
  for(const order of [['grok','claude','deepseek','gpt'],['deepseek','gpt','grok','claude'],['gpt','deepseek','claude','grok']]){
   const changed=backend('get');changed.groups.sort((a,b)=>order.indexOf(a.source)-order.indexOf(b.source));
   fs.writeFileSync(state,JSON.stringify(changed));await load();await assertPlatformOrder();
  }
  await page.evaluate(()=>location.hash='about');await page.waitForFunction(()=>document.querySelector('#app').textContent.includes('1.6.3测试版'));
  await page.screenshot({path:path.join(out,'about-1.4-zh.png')});await page.locator('#nav-home').click();
  await page.locator('#btn-settings').click();await page.locator('[data-k="lang"][data-v="en"]').click();
  await page.locator('.settings-close').click();await page.locator('.settings-dialog').waitFor({state:'detached'});
  await page.setViewportSize({width:480,height:800});await page.waitForSelector('#btn-expand',{state:'visible'});await page.locator('#btn-expand').click();await assertPlatformOrder();
  await page.screenshot({path:path.join(out,'platform-order-en-480.png'),fullPage:true});
  await page.locator('#btn-settings').click();await page.locator('[data-k="lang"][data-v="zh"]').click();
  await page.locator('.settings-close').click();await page.locator('.settings-dialog').waitFor({state:'detached'});
  await page.setViewportSize({width:1150,height:850});await assertPlatformOrder();
  assert.equal(await page.locator('.account-tab').count(),8);assert.equal(await page.locator('.account-add').count(),4);
  // Platform identity must survive app themes and the all/account selection cascade.
  const brandColors={claude:'rgb(182, 83, 53)',deepseek:'rgb(54, 89, 217)',gpt:'rgb(35, 45, 109)',grok:'rgb(15, 20, 25)'},brandChecks=[];
  async function brandColor(source){return base(source).evaluate(n=>getComputedStyle(n).color);}
  for(const theme of ['warm','coolgray','celadon','almond','mistblue','mauve']){
    await page.evaluate(v=>document.documentElement.dataset.theme=v,theme);
    for(const source of providers){
      assert.equal(await base(source).getAttribute('aria-pressed'),'true');assert.equal(await brandColor(source),brandColors[source]);
      await tab(source+'1').click();assert.equal(await base(source).getAttribute('aria-pressed'),'false');assert.equal(await brandColor(source),brandColors[source]);
      await base(source).hover();assert.equal(await brandColor(source),brandColors[source]);
      await base(source).click();assert.equal(await brandColor(source),brandColors[source]);brandChecks.push({theme,source,allAccountAndHover:true});
    }
  }
  await page.evaluate(()=>document.documentElement.dataset.theme='warm');
  await page.screenshot({path:path.join(out,'platform-colors.png')});
  await page.locator('[data-account-add="gpt"]').click();
  assert.ok((await page.locator('#statusbar-msg').textContent()).includes('导入文件'));
  assert.equal(await page.locator('.account-tab').count(),8);
  await tab('grok1').click();assert.equal(await page.locator('.t-name').filter({hasText:'grok'}).count(),1);
  await base('grok').click();assert.equal(await page.locator('.t-name').filter({hasText:'grok'}).count(),2);
  await manage(tab('grok1'),'重命名');await save('工作 <账号>');assert.equal(await tab('grok1').textContent(),'工作 <账号>');
  await manage(base('grok'),'重命名');await page.locator('[data-cancel]').click();assert.equal(await base('grok').textContent(),'Grok');
  await manage(base('grok'),'重命名');await page.keyboard.press('Escape');
  await page.locator('.sidebar-dialog').waitFor({state:'detached'});assert.equal(await base('grok').textContent(),'Grok');
  await manage(base('grok'),'重命名');await save('研究组');assert.equal(await base('grok').textContent(),'研究组');assert.equal(await brandColor('grok'),brandColors.grok);await assertPlatformOrder();
  await manage(tab('grok1'),'移除');assert.ok((await page.locator('.sidebar-dialog p').first().textContent()).includes('不删除归档数据'));
  await page.locator('[data-cancel]').click();assert.equal(await tab('grok1').count(),1);
  await tab('grok1').click();await manage(tab('grok1'),'移除');
  await page.screenshot({path:path.join(out,'remove-confirmation.png')});
  await save();assert.equal(await tab('grok1').count(),0);
  assert.equal(await base('grok').getAttribute('aria-pressed'),'true');
  assert.equal(await page.locator('.t-name').filter({hasText:'grok'}).count(),1);
  await manage(base('grok'),'移除');await save();assert.equal(await base('grok').count(),0);
  // Reload the real page and Python settings; hidden state must not reappear.
  await page.reload();await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));await page.waitForSelector('[data-source-base="claude"]');
  assert.equal(await base('grok').count(),0);assert.equal(await tab('grok1').count(),0);
  await page.locator('#btn-project-search').click();await page.locator('.project-query').fill('needle');
  await page.waitForFunction(()=>document.querySelectorAll('.project-result').length===9);
  await page.locator('[data-open-project-id="c/grok1"]').click();await page.waitForSelector('.conv-title');
  assert.equal(await page.locator('.conv-title').textContent(),'needle grok1');assert.equal(await base('grok').count(),0);
  await create('grok','恢复组');assert.equal(await tab('grok1').textContent(),'工作 <账号>');assert.equal(await tab('grok2').count(),1);
  await create('deepseek','新项目');assert.equal(await base('deepseek').textContent(),'新项目');assert.equal(await page.locator('[data-source-base]').count(),4);
  assert.equal(await page.locator('[data-account-add="deepseek"]').count(),1);
  await page.evaluate(()=>window.__failEdit=true);await manage(base('gpt'),'重命名');
  await page.locator('.sidebar-dialog input').fill('Failed');await page.locator('.sidebar-dialog button[type=submit]').click();
  await page.waitForFunction(()=>document.querySelector('.sidebar-dialog [role=alert]').textContent.includes('synthetic write failure'));
  assert.equal(await base('gpt').textContent(),'ChatGPT');await page.locator('[data-cancel]').click();await page.evaluate(()=>window.__failEdit=false);
  await base('gpt').click({button:'right'});await page.keyboard.press('Escape');assert.equal(await page.locator('.sidebar-menu').count(),0);
  // T8-02: native mouse dragging saves only presentation order through real Python storage.
  async function order(source){return page.locator('[data-account-source="'+source+'"] [data-account-tab]').evaluateAll(nodes=>nodes.map(n=>n.dataset.accountTab));}
  async function waitOrder(source,expected){await page.waitForFunction(({source,expected})=>JSON.stringify(Array.from(document.querySelectorAll('[data-account-source="'+source+'"] [data-account-tab]')).map(n=>n.dataset.accountTab))===JSON.stringify(expected),{source,expected});}
  async function drag(from,to,after=false){
    const a=await tab(from).boundingBox(),b=await tab(to).boundingBox();
    await page.mouse.move(a.x+a.width/2,a.y+a.height/2);await page.mouse.down();
    await page.mouse.move(a.x+a.width/2+6,a.y+a.height/2,{steps:3});
    await page.mouse.move(b.x+b.width*(after?.8:.2),b.y+b.height/2,{steps:12});await page.mouse.up();
  }
  async function syntheticDrag(from,to){
    await page.evaluate(({from,to})=>{const find=id=>Array.from(document.querySelectorAll('[data-account-tab]')).find(n=>n.dataset.accountTab===id),a=find(from),b=find(to),dataTransfer=new DataTransfer(),box=b.getBoundingClientRect();a.dispatchEvent(new DragEvent('dragstart',{bubbles:true,cancelable:true,dataTransfer}));b.dispatchEvent(new DragEvent('dragover',{bubbles:true,cancelable:true,dataTransfer,clientX:box.left+1}));b.dispatchEvent(new DragEvent('drop',{bubbles:true,cancelable:true,dataTransfer,clientX:box.left+1}));a.dispatchEvent(new DragEvent('dragend',{bubbles:true,dataTransfer}));},{from,to});
  }
  const groupOrder=await page.locator('[data-source-base]').evaluateAll(nodes=>nodes.map(n=>n.dataset.sourceBase));
  const readingRoute=await page.evaluate(()=>location.hash),readingTitle=await page.locator('.conv-title').textContent();
  for(const source of providers){
    await drag(source+'2',source+'1');await waitOrder(source,[source+'2',source+'1']);
    assert.equal(await page.locator('[data-account-source="'+source+'"] button').last().getAttribute('data-account-add'),source);
    assert.equal(await base(source).getAttribute('draggable'),null);
  }
  assert.deepEqual(await page.locator('[data-source-base]').evaluateAll(nodes=>nodes.map(n=>n.dataset.sourceBase)),groupOrder);
  assert.equal(await page.evaluate(()=>location.hash),readingRoute);assert.equal(await page.locator('.conv-title').textContent(),readingTitle);
  assert.deepEqual(await page.locator('[data-account-source="claude"] [data-account-tab]').allTextContents(),['2','1']);
  assert.equal(await tab('grok1').textContent(),'工作 <账号>');assert.deepEqual(fs.readFileSync(data),original);
  // Cross-platform, self and cancelled drags produce no persistence request.
  const priorState=fs.readFileSync(state),priorEdits=await page.evaluate(()=>window.__edits.length);
  await syntheticDrag('grok2','claude1');await syntheticDrag('grok2','grok2');
  await tab('grok2').dispatchEvent('dragstart',{dataTransfer:await page.evaluateHandle(()=>new DataTransfer())});await tab('grok2').dispatchEvent('dragend');
  assert.equal(await page.evaluate(()=>window.__edits.length),priorEdits);assert.deepEqual(fs.readFileSync(state),priorState);
  // A click emitted right after dragend must not switch accounts or leave the reader.
  await page.waitForTimeout(260);await tab('grok1').click();const selection=await tab('grok1').getAttribute('aria-selected'),route=await page.evaluate(()=>location.hash);
  await page.evaluate(()=>{const a=document.querySelector('[data-account-tab="grok2"]'),dt=new DataTransfer();a.dispatchEvent(new DragEvent('dragstart',{bubbles:true,cancelable:true,dataTransfer:dt}));a.dispatchEvent(new DragEvent('dragend',{bubbles:true,dataTransfer:dt}));a.click();});
  assert.equal(await tab('grok1').getAttribute('aria-selected'),selection);assert.equal(await page.evaluate(()=>location.hash),route);
  // Rejected saves keep both DOM and disk order; hiding/restoring leaves the saved slots intact.
  await page.evaluate(()=>window.__failEdit=true);await drag('grok1','grok2');
  await page.waitForFunction(()=>document.getElementById('statusbar-msg').textContent.includes('synthetic write failure'));
  assert.deepEqual(await order('grok'),['grok2','grok1']);assert.deepEqual(fs.readFileSync(state),priorState);await page.evaluate(()=>window.__failEdit=false);
  await manage(tab('grok1'),'移除');await save();assert.deepEqual(await order('grok'),['grok2']);assert.equal(await tab('grok2').textContent(),'2');
  await create('grok','恢复组');assert.deepEqual(await order('grok'),['grok2','grok1']);assert.equal(await tab('grok1').textContent(),'工作 <账号>');
  await page.reload();await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));await page.waitForSelector('[data-source-base="grok"]');
  for(const source of providers)assert.equal(await brandColor(source),brandColors[source]);
  for(const source of providers)assert.deepEqual(await order(source),[source+'2',source+'1']);
  // While one order is being saved, another drag cannot submit a stale sequence.
  await page.evaluate(()=>{const api=window.pywebview.api;window.__realEdit=api.edit_sidebar;api.edit_sidebar=(action,opts)=>action==='reorder_accounts'?new Promise(resolve=>{window.__releaseOrder=()=>window.__realEdit(action,opts).then(resolve);}):window.__realEdit(action,opts);});
  await drag('grok1','grok2');await page.waitForFunction(()=>typeof window.__releaseOrder==='function');
  await syntheticDrag('claude1','claude2');assert.deepEqual(await order('claude'),['claude2','claude1']);
  await page.evaluate(()=>window.__releaseOrder());await waitOrder('grok',['grok1','grok2']);
  await page.evaluate(()=>window.pywebview.api.edit_sidebar=window.__realEdit);await drag('grok2','grok1');await waitOrder('grok',['grok2','grok1']);
  await page.locator('#nav-home').click();await page.setViewportSize({width:650,height:760});
  await page.locator('#btn-expand').click();
  await manage(tab('gpt1'),'重命名');await save('Long account title one for scrolling');await manage(tab('gpt2'),'重命名');await save('Long account title two for scrolling');
  const narrowScroll=await page.evaluate(()=>{
    const strip=document.querySelector('[data-account-source="gpt"]'),a=strip.querySelector('[data-account-tab="gpt1"]'),b=strip.querySelector('[data-account-tab="gpt2"]'),dt=new DataTransfer();
    strip.scrollLeft=strip.scrollWidth;const before=strip.scrollLeft,box=strip.getBoundingClientRect();
    a.dispatchEvent(new DragEvent('dragstart',{bubbles:true,cancelable:true,dataTransfer:dt}));
    b.dispatchEvent(new DragEvent('dragover',{bubbles:true,cancelable:true,dataTransfer:dt,clientX:box.left+1}));
    const after=strip.scrollLeft;a.dispatchEvent(new DragEvent('dragend',{bubbles:true,dataTransfer:dt}));return {before,after,overflow:strip.scrollWidth>strip.clientWidth};
  });
  assert.equal(narrowScroll.overflow,true);assert.ok(narrowScroll.after<narrowScroll.before);assert.deepEqual(await order('gpt'),['gpt2','gpt1']);
  await page.screenshot({path:path.join(out,'sidebar-narrow.png')});
  await page.locator('#btn-settings').click();await page.locator('[data-k="lang"][data-v="en"]').click();await page.locator('.settings-close').click();
  await page.locator('.settings-dialog').waitFor({state:'detached'});await base('gpt').click({button:'right'});
  assert.equal(await page.getByRole('menuitem',{name:'Rename',exact:true}).count(),1);
  assert.equal(await page.getByRole('menuitem',{name:'View backup export locations',exact:true}).count(),1);await page.keyboard.press('Escape');
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),true);
  await page.screenshot({path:path.join(out,'sidebar-en.png')});
  fs.writeFileSync(path.join(out,'drag-order.json'),JSON.stringify({providers,nativeMouseDrag:true,groupsAndPlusFixed:true,legacyLabelsStable:true,crossSelfCancelNoWrite:true,noDragClick:true,failedSaveKeepsOrder:true,hideRestoreSlots:true,reloadWithFreshPythonRead:true,readerUnchanged:true,pendingSaveRejectsSecondDrag:true,narrowScroll},null,2));
  fs.writeFileSync(path.join(out,'platform-colors.json'),JSON.stringify({ok:true,brandColors,brandChecks,renamedGroupKeepsColor:true,reloadedColors:true},null,2));
  assert.deepEqual(fs.readFileSync(data),original);assert.deepEqual(errors,[]);assert.equal(outbound,0);
  fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify({ok:true,outbound,errors,archiveUnchanged:true,
   realPythonStorage:true,hideRestore:true,reloadRetained:true,allPlatformTabs:true,hiddenSearch:true,saveFailure:true,nativeDragFourPlatforms:true,dragIdentityAndLabels:true,dragFailureAndReload:true},null,2));
  console.log('Sidebar management, real Python persistence, identity preservation and hidden search: PASS');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});

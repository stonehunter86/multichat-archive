// Actual settings overlay and memory panel, synthetic bridge; never reads private data.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {pathToFileURL}=require('node:url'),{chromium}=require('playwright');
const out=process.env.MCA_TEST_OUTPUT || path.resolve(__dirname,'../../测试输出/当前运行/test_settings_ui');
(async()=>{
 fs.mkdirSync(out,{recursive:true});const browser=await chromium.launch({headless:true,executablePath:process.env.MCA_BROWSER_EXE});
 try{
  const page=await browser.newPage({viewport:{width:1150,height:850},timezoneId:'Asia/Shanghai'}),errors=[];let outbound=0;
  page.on('pageerror',e=>errors.push(e.message));await page.route(/^https?:/,async r=>{outbound++;await r.abort();});
  await page.addInitScript(()=>{
   const text=Array.from({length:100},(_,i)=>'Paragraph '+i).join('\n\n');
   const cs=[{id:'c/main',uuid:'main',source:'claude',name:'Long conversation',created_at:'2026-10-01T00:00:00Z',messages:[{sender:'human',blocks:[{t:'text',text},{t:'created_file',saved:'synthetic.txt',path:'synthetic.txt'}]}]},
    {id:'c/gpt',uuid:'gpt',source:'gpt',name:'Other platform',created_at:'2026-10-01T00:00:00Z',messages:[]}];
   const cat={accounts:[{id:'a',source:'claude',label:'1号'},{id:'b',source:'claude',label:'2号'}],projects:[{id:'projects/p',source:'claude',account_id:'a',name:'Project A'}],
    memories:[{id:'m/global',source:'claude',account_id:'a',path:'/memory.md',scope:'global',content:'---\nname: internal-test-name\ndescription: A useful summary\nsources: [chat]\naliases: [unique-alias]\n---\n\n[stated] Global text [s:0123456789abcdef] and [s:ordinary]\n\n`literal [s:fedcba9876543210]`\n\n[link](https://example.invalid/[s:0123456789abcdef])',updated_at:'2026-10-17T03:29:28.396440+00:00'},
     {id:'m/project',source:'claude',account_id:'a',path:'/projects/p/index.md',scope:'project',project_id:'projects/p',content:'needle and **needle**\n\n'+text+'\n\n![external](https://example.invalid/image.png)\n\n<svg/onload=window.__unsafe=1>',updated_at:''},
     {id:'m/legacy',source:'claude',account_id:'',path:'/legacy.md',scope:'global',content:'---\nname: legacy\ncustom: keep-this-field\n---\n\nLegacy memory',updated_at:'unknown-date'}],memberships:{}};
   if(location.search.includes('compat=1')){
    ['/profile.md','/areas/synthetic.md','/people/synthetic.md','/topics/synthetic.md','conversations_memory','project_memories/p'].forEach((p,i)=>
     cat.memories.push({id:'m/compat-'+i,source:'claude',account_id:'a',path:p,scope:i===5?'project':'global',project_id:i===5?'projects/p':null,
      content:(i<4?'Modern compatible text':'Legacy compatible text')+' '+i,updated_at:i<4?'2026-09-03T01:02:03Z':''}));
    for(const [key,name,file] of [['q','Project B','index.md'],['r','Project C','index.md'],['u','Shared name','summary.md'],['v','Shared name','summary.md']]){
     const project_id='projects/'+key;
     cat.projects.push({id:project_id,source:'claude',account_id:'a',name});
     cat.memories.push({id:'m/'+key,source:'claude',account_id:'a',path:`/${project_id}/${file}`,scope:'project',project_id,content:`Synthetic memory ${key}`,updated_at:''});
    }
   }
   window.__saved=[];window.__inflight=0;window.__maxInflight=0;window.__persisted={theme:'warm',fontsize:'medium',lang:'zh'};window.__raw={cs,cat};window.__fixture=JSON.stringify({cs,cat});
   window.pywebview={api:{ensure_vault:async()=>({ok:true}),get_settings:async()=>window.__persisted,get_conversations:async()=>cs,get_conversation:async id=>cs.find(c=>c.id===id),get_catalog:async()=>cat,read_attachment:async()=>({kind:'text',name:'synthetic.txt',content:text}),
    save_settings:async s=>{window.__inflight++;window.__maxInflight=Math.max(window.__maxInflight,window.__inflight);await new Promise(r=>setTimeout(r,40));window.__inflight--;if(window.__fail)throw Error('Synthetic write failure');window.__persisted=s;window.__saved.push(s);return {ok:true};}}};
  });
  const url=pathToFileURL(path.resolve(__dirname,'../v2/web/index.html')).href;
  await page.goto(url);await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));
  await page.waitForSelector('.t-item',{state:'attached'});await page.locator('[data-id="c/main"]').evaluate(n=>n.click());await page.waitForSelector('.conv-title');
  await page.locator('#main').evaluate(n=>n.scrollTop=1200);const originalHash=await page.evaluate(()=>location.hash);
  await page.locator('#btn-settings').click();await page.waitForSelector('.settings-dialog[open]');
  assert.equal(await page.locator('#app .conv-title').textContent(),'Long conversation');assert.equal(await page.evaluate(()=>location.hash),originalHash);
  assert.deepEqual(await page.locator('[data-settings-tab]').allTextContents(),['通用','外观','存储管理','记忆','操作记录','诊断','其他']);
  await page.locator('[data-settings-tab="appearance"]').click();assert.equal(await page.locator('[data-k="theme"]').count(),6);
  await page.locator('[data-k="theme"][data-v="celadon"]').click();await page.locator('[data-k="theme"][data-v="mistblue"]').click();
  await page.waitForFunction(()=>window.__saved.length===2);assert.equal(await page.evaluate(()=>window.__maxInflight),1);assert.equal(await page.evaluate(()=>window.__persisted.theme),'mistblue');
  await page.screenshot({path:path.join(out,'appearance.png'),fullPage:true});
  for(const theme of ['warm','coolgray','celadon','almond','mauve','mistblue']){
   await page.locator('[data-settings-tab="appearance"]').click();
   assert.equal(await page.locator('[data-settings-tab="appearance"]').evaluate(n=>getComputedStyle(n).outlineStyle),'none');
   await page.locator(`[data-k="theme"][data-v="${theme}"]`).click();
   await page.waitForFunction(value=>window.__persisted.theme===value,theme);
   await page.locator('.settings-close').focus();
   await page.keyboard.press('Tab');
   const focus=await page.locator('[data-settings-tab="general"]').evaluate(n=>{
    const style=getComputedStyle(n);
    const hex=style.getPropertyValue('--accent').trim().slice(1);
    const accent='rgb('+hex.match(/../g).map(v=>parseInt(v,16)).join(', ')+')';
    return {active:n===document.activeElement,visible:n.matches(':focus-visible'),width:style.outlineWidth,color:style.outlineColor,accent};
   });
   assert.deepEqual(focus,{active:true,visible:true,width:'2px',color:focus.accent,accent:focus.accent},theme);
   await page.screenshot({path:path.join(out,`keyboard-focus-${theme}.png`)});
  }
  await page.locator('.settings-close').click();await page.locator('.settings-dialog').waitFor({state:'detached'});
  assert.equal(await page.locator('#main').evaluate(n=>n.scrollTop),1200);assert.equal(await page.evaluate(()=>document.activeElement.id),'btn-settings');
  await page.locator('#btn-settings').click();await page.locator('[data-settings-tab="memories"]').click();
  assert.equal(await page.locator('.settings-dialog').count(),1);assert.equal(await page.locator('.memory-dialog').count(),0);
  await page.locator('.memory-account').selectOption('a');assert.deepEqual(await page.locator('.memory-list button').allTextContents(),['memory.md','index.md']);
  const toolbar=await page.locator('.memory-controls').evaluate(n=>{const a=n.querySelector('.memory-source').getBoundingClientRect(),b=n.querySelector('.memory-account').getBoundingClientRect(),q=n.querySelector('.memory-search').getBoundingClientRect();return {aligned:Math.abs(a.y-b.y)<3 && Math.abs(b.y-q.y)<3,ordered:a.right<b.left && b.right<q.left};});
  assert.deepEqual(toolbar,{aligned:true,ordered:true});
  assert.ok(await page.locator('.memory-search').evaluate(n=>n.getBoundingClientRect().width<=145));
  const toggle=page.locator('.memory-source-toggle');
  assert.equal(await toggle.textContent(),'显示标记');assert.equal(await toggle.getAttribute('aria-pressed'),'false');
  assert.equal((await page.locator('.memory-content').textContent()).includes('[s:0123456789abcdef]'),false);
  assert.ok((await page.locator('.memory-content').textContent()).includes('[s:ordinary]'));
  assert.equal(await page.locator('.memory-content a').getAttribute('href'),'https://example.invalid/%5Bs:0123456789abcdef%5D');
  assert.equal(await page.locator('.memory-content code').textContent(),'literal ');
  assert.equal(await page.locator('.memory-description').textContent(),'A useful summary');
  assert.equal(await page.locator('.memory-metadata').count(),0);
  assert.equal(await page.locator('.memory-reader time').textContent(),'2026-10-17 11:29');
  assert.equal(await page.locator('.memory-reader time').getAttribute('title'),'2026-10-17T03:29:28.396440+00:00');
  const copiedSelection=await page.locator('.memory-reader').evaluate(n=>{const range=document.createRange();range.selectNodeContents(n);const selection=getSelection();selection.removeAllRanges();selection.addRange(range);const text=selection.toString();selection.removeAllRanges();return text;});
  assert.ok(copiedSelection.includes('A useful summary'));assert.ok(copiedSelection.includes('Global text'));
  for(const hidden of ['[stated]','[s:0123456789abcdef]','name:','description:','sources:','aliases:','.396440','+00:00'])assert.equal(copiedSelection.includes(hidden),false,hidden);
  await page.screenshot({path:path.join(out,'clean-memory.png'),fullPage:true});
  await page.locator('.memory-search').fill('unique-alias');assert.equal(await page.locator('.memory-list button').count(),1);
  assert.equal(await page.locator('.memory-metadata').count(),0);

  await page.locator('.memory-search').fill('0123456789abcdef');assert.equal(await page.locator('.memory-list button').count(),0); // Hidden reference identifiers do not produce visible-text search results.
  await page.locator('.memory-search').fill('fedcba9876543210');assert.equal(await page.locator('.memory-list button').count(),0);
  await toggle.click();assert.equal(await page.locator('.memory-list button').count(),1);
  assert.ok((await page.locator('.memory-content').textContent()).includes('[s:0123456789abcdef]'));
  assert.ok((await page.locator('.memory-content').textContent()).includes('[stated]'));
  assert.ok((await page.locator('.memory-metadata').textContent()).includes('name: internal-test-name'));
  await page.screenshot({path:path.join(out,'raw-memory.png'),fullPage:true});
  assert.equal(await page.locator('.memory-content code').textContent(),'literal [s:fedcba9876543210]');
  await page.locator('.memory-search').fill('');
  await page.locator('.settings-close').click();await page.locator('.settings-dialog').waitFor({state:'detached'});await page.locator('#btn-settings').click();
  assert.equal(await toggle.getAttribute('aria-pressed'),'true');
  await toggle.click();assert.equal(await toggle.getAttribute('aria-pressed'),'false');
  await page.locator('.memory-search').fill('needle');assert.equal(await page.locator('.memory-list button').count(),1);
  assert.ok((await page.locator('.memory-project').textContent()).includes('Project A'));assert.equal(await page.locator('.memory-reader img').count(),0);assert.equal(await page.evaluate(()=>window.__unsafe),undefined);
  await page.locator('.memory-search').press('Enter');assert.ok((await page.locator('.memory-reader .search-match-count').textContent()).includes('2 / 2'));
  await page.locator('.memory-reader').evaluate(n=>n.scrollTop=500);await page.locator('[data-settings-tab="general"]').click();await page.locator('[data-k="lang"][data-v="en"]').click();
  await page.locator('[data-settings-tab="memories"]').click();assert.equal(await page.locator('.memory-account').inputValue(),'a');assert.equal(await page.locator('.memory-search').inputValue(),'needle');
  assert.equal(await page.locator('.memory-source-toggle').textContent(),'Show markers');
  assert.equal(await page.locator('.memory-reader').evaluate(n=>n.scrollTop),500);assert.ok((await page.locator('.memory-project').textContent()).includes('Project:'));
  await page.screenshot({path:path.join(out,'memories.png'),fullPage:true});
  await page.locator('.memory-account').selectOption('b');assert.equal(await page.locator('.memory-list button').count(),0);assert.equal(await page.locator('.memory-project').count(),0);
  await page.locator('.memory-account').selectOption('');assert.deepEqual(await page.locator('.memory-list button').allTextContents(),['legacy.md']);
  assert.ok((await page.locator('.memory-content').textContent()).includes('custom: keep-this-field'));
  assert.equal(await page.locator('.memory-reader time').textContent(),'unknown-date');
  await page.locator('.memory-source').selectOption('gpt');assert.equal(await page.locator('.memory-list button').count(),0);
  await page.locator('[data-settings-tab="appearance"]').click();await page.evaluate(()=>window.__fail=true);await page.locator('[data-k="theme"][data-v="almond"]').click();
  await page.waitForFunction(()=>document.querySelector('.settings-error')?.textContent.includes('Synthetic write failure'));
  await page.evaluate(()=>window.__fail=false);await page.locator('[data-k="theme"][data-v="warm"]').click();await page.waitForFunction(()=>window.__persisted.theme==='warm');assert.equal(await page.locator('.settings-error').textContent(),'');
  await page.setViewportSize({width:520,height:740});await page.locator('[data-settings-tab="memories"]').click();await page.locator('.memory-source').selectOption('claude');await page.locator('.memory-account').selectOption('a');
  assert.equal(await page.locator('.settings-dialog').evaluate(n=>n.scrollWidth>n.clientWidth),false);
  assert.equal(await page.locator('.memory-search').evaluate(n=>n.getBoundingClientRect().right<=n.closest('.settings-dialog').getBoundingClientRect().right),true);
  await page.screenshot({path:path.join(out,'narrow.png'),fullPage:true});
  await page.keyboard.press('Escape');await page.locator('.settings-dialog').waitFor({state:'detached'});
  await page.evaluate(()=>location.hash='settings');await page.waitForSelector('.settings-dialog[open]');assert.equal(await page.evaluate(()=>location.hash),originalHash);
  await page.locator('.settings-close').click();await page.locator('.settings-dialog').waitFor({state:'detached'});
  await page.setViewportSize({width:1150,height:850});
  await page.locator('[data-id="c/main"]').evaluate(n=>n.click());await page.waitForSelector('#app .att');await page.locator('#app .att').click();await page.waitForSelector('.att-pre');
  await page.locator('#main').evaluate(n=>n.scrollTop=300);const attachmentHash=await page.evaluate(()=>location.hash);
  await page.locator('#btn-settings').click();await page.locator('[data-settings-tab="general"]').click();
  for(let i=0;i<8;i++){await page.keyboard.press('Tab');assert.equal(await page.evaluate(()=>!!document.activeElement.closest('.settings-dialog')),true);}
  await page.locator('[data-k="lang"][data-v="zh"]').click();await page.waitForSelector('.att-pre');
  await page.locator('.settings-close').click();await page.locator('.settings-dialog').waitFor({state:'detached'});
  assert.equal(await page.evaluate(()=>location.hash),attachmentHash);assert.equal(await page.locator('#main').evaluate(n=>n.scrollTop),300);
  // Reviewed imported layouts remain readable/searchable and account-isolated.
  await page.goto(url+'?compat=1');await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));
  await page.waitForSelector('.t-item',{state:'attached'});
  await page.locator('#btn-settings').click();await page.locator('[data-settings-tab="memories"]').click();
  await page.locator('.memory-source').selectOption('claude');await page.locator('.memory-account').selectOption('a');await page.locator('.memory-search').fill('');
  for(const title of ['profile.md','areas/synthetic.md','people/synthetic.md','topics/synthetic.md','conversations_memory','project_memories/p']){
   await page.locator('.memory-list button').filter({hasText:title}).click();
   assert.equal(await page.locator('.memory-reader .conv-title').innerText(),title);
   assert.ok((await page.locator('.memory-content').innerText()).includes('compatible text'));
   assert.equal(await page.locator('.memory-project').count(),title==='project_memories/p'?1:0);
  }
  await page.locator('.memory-search').fill('Modern compatible');assert.equal(await page.locator('.memory-list button').count(),4);
  await page.locator('.memory-search').fill('index.md');
  assert.deepEqual(await page.locator('.memory-list button').allTextContents(),
   ['Project A / index.md','Project B / index.md','Project C / index.md']);
  await page.getByRole('button',{name:'Project B / index.md',exact:true}).click();
  assert.equal(await page.locator('.memory-reader .conv-title').innerText(),'index.md');
  assert.equal(await page.locator('.memory-content').innerText(),'Synthetic memory q');
  await page.locator('.memory-search').fill('Project C');
  assert.deepEqual(await page.locator('.memory-list button').allTextContents(),['Project C / index.md']);
  await page.locator('.memory-search').fill('Shared name');
  assert.deepEqual(await page.locator('.memory-list button').allTextContents(),['/projects/u/summary.md','/projects/v/summary.md']);
  await page.locator('.memory-search').fill('index.md');
  await page.setViewportSize({width:480,height:800});
  assert.equal(await page.locator('.memory-list').evaluate(n=>n.scrollWidth>n.clientWidth),false);
  await page.screenshot({path:path.join(out,'compatible-memories-480.png'),fullPage:true});
  await page.locator('.memory-account').selectOption('b');assert.equal(await page.locator('.memory-list button').count(),0);
  await page.locator('.settings-close').click();await page.locator('.settings-dialog').waitFor({state:'detached'});
  assert.equal(await page.evaluate(()=>JSON.stringify(window.__raw)),await page.evaluate(()=>window.__fixture));
  assert.deepEqual(await page.evaluate(()=>window.__t_missing),[]);assert.deepEqual(errors,[]);assert.equal(outbound,0);
  fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify({ok:true,scrollPreserved:true,attachmentLanguageScrollPreserved:true,focusTrapped:true,savesSerialized:true,saveFailureHandled:true,legacyRoute:true,memoryGroupsIsolated:true,sourceReferencesToggle:true,cleanCopySelection:true,metadataRestorable:true,aliasesSearchable:true,localMinuteTime:true,compactSearch:true,unmarkedMemories:true,bilingual:true,narrow:true,errors,outbound},null,2));
  console.log('Settings overlay, scroll, save queue/failure and memory groups: PASS');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});

// Actual frontend with synthetic accounts; no HTTP or private data.
const assert=require('node:assert/strict');
const fs=require('node:fs');const path=require('node:path');const {pathToFileURL}=require('node:url');
const {chromium}=require('playwright');
const out=process.env.MCA_TEST_OUTPUT || path.resolve(__dirname,'../../测试输出/当前运行/test_catalog_ui');
const url=pathToFileURL(path.resolve(__dirname,'../v2/web/index.html')).href;
(async()=>{
 fs.mkdirSync(out,{recursive:true});
 const browser=await chromium.launch({headless:true,executablePath:process.env.MCA_BROWSER_EXE,
  args:['--disable-background-networking','--disable-component-update','--no-first-run']});
 try{
  const page=await browser.newPage({viewport:{width:1150,height:850}});const errors=[];let outbound=0;
  page.on('pageerror',e=>errors.push(e.message));await page.route(/^https?:/,async r=>{outbound++;await r.abort();});
  await page.addInitScript(()=>{
   const cs=[{id:'c/one',uuid:'same',source:'claude',account_id:'a',name:'Account A conversation',created_at:'2026-10-01T00:00:00Z',messages:[]},
    {id:'c/two',uuid:'same',source:'claude',account_id:'b',name:'Account B conversation',created_at:'2026-10-01T00:00:00Z',messages:[]},
    {id:'c/legacy',uuid:'legacy',source:'claude',account_id:'',name:'Legacy conversation',created_at:'2026-10-01T00:00:00Z',messages:[]}];
   const cat={accounts:[{id:'a',source:'claude',label:'Claude 2号'},{id:'b',source:'claude',label:'Claude 2号'}],
    projects:[{id:'projects/p',uuid:'p',source:'claude',account_id:'a',name:'Project A',docs:[]}],
    memories:[{id:'memories/m',source:'claude',account_id:'a',path:'/projects/p/index.md',content:'memory **needle** 城市 and needle. `code` [link](https://example.invalid/link)\n\n![external](https://example.invalid/image.png)\n\n<svg/onload=window.__unsafe=1>',scope:'project',project_id:'projects/p',updated_at:'2026-10-17'},
     {id:'memories/global',source:'claude',account_id:'a',path:'/memory.md',content:'Account-wide text',scope:'global',project_id:null,updated_at:''},
     {id:'memories/other',source:'claude',account_id:'b',path:'/other.md',content:'Other account only',scope:'global',project_id:null,updated_at:''}],memberships:{}};
   window.__fixture={cs,cat};window.__calls=[];
   window.pywebview={api:{ensure_vault:async()=>({ok:true}),get_settings:async()=>({lang:'zh'}),get_conversations:async()=>cs,
    get_conversation:async id=>cs.find(c=>c.id===id),get_catalog:async()=>cat,
    search:async q=>cs.filter(c=>c.name.toLowerCase().includes(q)).map(c=>c.id),
    scan_and_merge:async aid=>{window.__calls.push({import_account:aid});return {added:0,updated:0,skipped:1,total:cs.length,account_id:aid};},
    scan_new_claude_account:async label=>{
     window.__calls.push({new_account:label});
     if(window.__cancelNew)return {cancelled:true};
     if(window.__invalidNew)return {error_code:'invalidBackup',detail:'Synthetic invalid input'};
     cat.accounts.push({id:'new',source:'claude',label});cs.push({id:'c/new',uuid:'new',source:'claude',account_id:'new',name:'New conversation',created_at:'2026-10-17T00:00:00Z',messages:[]});
     return {added:1,updated:0,skipped:0,total:cs.length,account_id:'new',changelog_warning:'OSError: synthetic log failure'};
    },save_settings:async()=>({ok:true})}};
  });
  await page.goto(url);await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));
  await page.waitForSelector('.account-tab');
  assert.deepEqual(await page.locator('.account-tab').allTextContents(),['1','2']);
  assert.deepEqual(await page.evaluate(()=>window.__fixture.cat.accounts.map(a=>a.label)),['Claude 2号','Claude 2号']);
  assert.equal(await page.locator('#catalog-panel').count(),0);
  assert.equal(await page.locator('#side .account-badge,#side .catalog-project-row,#side .catalog-memories').count(),0);
  assert.equal(await page.locator('[data-all],[data-create],.catalog-account-title').count(),0);
  assert.deepEqual(await page.locator('.t-name').allTextContents(),['Account A conversation','Account B conversation','Legacy conversation']);
  assert.equal(await page.locator('.claude-base.active').count(),1);assert.equal(await page.locator('.account-tab.active').count(),0);
  await page.screenshot({path:path.join(out,'all-claude-accounts.png'),fullPage:true});
  await page.locator('[data-account-tab="a"]').click();
  await page.waitForFunction(()=>document.querySelector('.t-name')?.textContent==='Account A conversation');
  assert.equal(await page.locator('.account-tab.active').textContent(),'1');
  assert.equal(await page.locator('[data-project],[data-membership],[data-rename],[data-export-view]').count(),0);
  assert.equal(await page.locator('.memory-button,[data-memory-account]').count(),0);
  const memoryData=await page.evaluate(()=>JSON.stringify(window.__fixture.cat.memories));
  await page.locator('.t-item').evaluate(n=>n.click());await page.waitForSelector('.conv-header');
  assert.equal(await page.locator('.conv-header .account-badge').textContent(),'Claude · 1');
  assert.ok(await page.locator('.conv-header').evaluate(n=>n.querySelector('.conv-meta .reader-source .account-badge') && n.querySelector('.conv-meta').getBoundingClientRect().top>=n.querySelector('.conv-title').getBoundingClientRect().bottom));
  await page.screenshot({path:path.join(out,'tabs-conversation.png'),fullPage:true});
  await page.locator('[data-claude-base]').click();await page.waitForFunction(()=>document.querySelectorAll('.t-item').length===3);
  assert.equal(await page.locator('.claude-base.active').count(),1);assert.equal(await page.locator('.account-tab.active').count(),0);
  await page.locator('[data-id="c/two"]').evaluate(n=>n.click());await page.waitForFunction(()=>document.querySelector('.conv-title')?.textContent==='Account B conversation');
  assert.equal(await page.locator('.t-item').count(),3);assert.equal(await page.locator('.claude-base.active').count(),1);
  await page.locator('#search').fill('account b');await page.waitForFunction(()=>document.querySelectorAll('.t-item').length===1);
  assert.equal(await page.locator('.claude-base.active').count(),1);await page.locator('#search').fill('');
  await page.waitForFunction(()=>document.querySelectorAll('.t-item').length===3);
  await page.locator('[data-account-tab="b"]').click();await page.waitForFunction(()=>document.querySelector('.t-name')?.textContent==='Account B conversation');
  assert.equal(await page.locator('.memory-button,[data-memory-account]').count(),0);
  await page.locator('[data-account-add]').click();await page.waitForSelector('.new-account-form');
  assert.ok((await page.locator('#app').textContent()).includes('导入 Claude 新账号'));
  assert.equal(await page.locator('.new-account-form input').inputValue(),'3');
  assert.equal(await page.locator('#app select,.account-badge').count(),0);
  await page.screenshot({path:path.join(out,'add-account.png'),fullPage:true});
  await page.evaluate(()=>window.__cancelNew=true);await page.locator('.new-account-form button').click();
  await page.waitForFunction(()=>!document.querySelector('.new-account-form button').disabled);
  assert.equal(await page.locator('.account-tab').count(),2);
  await page.locator('.new-account-form input').fill('1');await page.locator('.new-account-form button').click();
  assert.ok((await page.locator('.new-account-error').textContent()).includes('已存在'));
  await page.locator('.new-account-form input').fill('3');
  await page.evaluate(()=>{window.__cancelNew=false;window.__invalidNew=true;});await page.locator('.new-account-form button').click();
  await page.waitForFunction(()=>!document.querySelector('.new-account-form button').disabled);
  assert.equal(await page.locator('.account-tab').count(),2);
  await page.evaluate(()=>window.__invalidNew=false);await page.locator('.new-account-form button').click();
  await page.waitForFunction(()=>document.querySelector('.account-tab.active')?.textContent==='3');
  assert.equal(await page.locator('.new-account-page').count(),0);
  assert.deepEqual(await page.locator('.t-name').allTextContents(),['New conversation']);
  await page.waitForFunction(()=>document.getElementById('statusbar-msg').textContent.includes('归档已保存'));
  assert.ok((await page.locator('#statusbar-msg').textContent()).includes('无需重新导入'));
  assert.ok((await page.locator('#statusbar-msg').textContent()).includes('新增 1'));
  assert.equal(await page.locator('#statusbar.err').count(),0);
  await page.locator('#btn-merge').click();await page.waitForFunction(()=>window.__calls.some(c=>c.import_account==='new'));
  assert.equal(await page.locator('dialog').filter({has:page.locator('select[name="account"]')}).count(),0);
  await page.locator('[data-account-add]').click();await page.waitForSelector('.new-account-form');
  assert.equal(await page.locator('.new-account-form input').inputValue(),'4');
  await page.locator('[data-account-tab="a"]').click();await page.waitForSelector('#btn-merge');
  await page.locator('#search').fill('account b');await page.waitForTimeout(150);
  assert.equal(await page.locator('.t-item').count(),0); // A search cannot leak another account's conversations.
  await page.locator('#search').fill('');await page.locator('.t-item').evaluate(n=>n.click());await page.waitForSelector('.conv-header');
  await page.setViewportSize({width:680,height:800});await page.locator('#btn-expand').click();
  await page.screenshot({path:path.join(out,'tabs-narrow.png'),fullPage:true});
  assert.ok(await page.locator('.conv-header').evaluate(n=>Math.abs(n.querySelector('.conv-title').getBoundingClientRect().right-n.getBoundingClientRect().right)<2));
  await page.locator('#btn-settings').click();await page.locator('[data-settings-tab="general"]').click();await page.locator('[data-k="lang"][data-v="en"]').click();await page.locator('.settings-close').click();await page.locator('.settings-dialog').waitFor({state:'detached'});
  assert.equal(await page.locator('.memory-button,[data-memory-account],.memory-dialog').count(),0);
  assert.equal(await page.evaluate(()=>JSON.stringify(window.__fixture.cat.memories)),memoryData);
  assert.deepEqual(await page.evaluate(()=>window.__t_missing),[]);assert.deepEqual(errors,[]);assert.equal(outbound,0);
  const empty=await browser.newPage();await empty.addInitScript(()=>{
   window.pywebview={api:{ensure_vault:async()=>({ok:true}),get_settings:async()=>({lang:'zh'}),get_conversations:async()=>[],get_catalog:async()=>({accounts:[],projects:[],memories:[],memberships:{}})}};
  });
  await empty.goto(url);await empty.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));await empty.waitForSelector('[data-account-add]');
  assert.equal(await empty.locator('.claude-base').textContent(),'Claude');assert.equal(await empty.locator('.account-tab,.memory-button,[data-all],[data-create]').count(),0);
  await empty.locator('[data-account-add]').click();await empty.waitForSelector('.new-account-form');assert.equal(await empty.locator('.new-account-form input').inputValue(),'1');
  await empty.screenshot({path:path.join(out,'empty-initial.png'),fullPage:true});await empty.close();
  fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify({ok:true,outbound,errors,scenarios:16,allAccountsOnClaude:true,openingConversationKeepsScope:true,numericLabels:true,memoryButtonRemoved:true,memoryDataUnchanged:true,inlineAccountTabs:true,emptyClaudePlus:true,sourceBadgeOnlyInConversation:true},null,2));
  console.log('Claude account tabs: 16 interaction groups passed; no HTTP requests.');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});

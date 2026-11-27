// Real picker: one selector, explicit same-platform apply, legacy and identity guards.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {chromium}=require('playwright');
const out=process.env.MCA_TEST_OUTPUT;if(!out)throw Error('Project output required');
(async()=>{
 fs.mkdirSync(out,{recursive:true});
 const browser=await chromium.launch({headless:true,executablePath:process.env.MCA_BROWSER_EXE});
 try{
  const page=await browser.newPage({viewport:{width:1150,height:900}}),errors=[];let outbound=0;
  page.on('pageerror',e=>errors.push(e.message));
  await page.route(/^https?:/,r=>{outbound++;return r.abort();});
  await page.setContent('<!doctype html><html><head><meta charset="utf-8"></head><body><button id="origin">Import</button><div id="root"></div></body></html>');
  await page.addStyleTag({path:path.resolve('v2/web/style.css')});
  await page.addScriptTag({path:path.resolve('v2/web/i18n.js')});
  await page.addScriptTag({path:path.resolve('v2/web/import-accounts.js')});
  await page.evaluate(()=>{
   const accounts={claude:[{id:'one-ABCDEF',label:'Same',count:10},{id:'two-UVWXYZ',label:'Same',count:10},{id:'new',label:'2',count:5,hidden:true}],grok:[{id:'g1',label:'1',count:2}]};
   window.__accounts=accounts;window.__starts=[];
   window.__picker=ImportAccounts.create({t:window.t,esc:s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),accounts:s=>accounts[s],source:s=>s==='claude'?'Claude':'Grok',busy:()=>false,start:r=>window.__starts.push(r)});
  });
  async function open(rows){
   await page.locator('#origin').focus();
   await page.evaluate(rows=>{window.__choice='waiting';window.__picker.chooseTargets({folders:rows}).then(v=>window.__choice=v);},rows);
   await page.waitForSelector('dialog[open]');
  }
  async function cancel(escape=false){
   if(escape)await page.keyboard.press('Escape');else await page.locator('[data-cancel]').click();
   await page.waitForFunction(()=>window.__choice!=='waiting');assert.equal(await page.evaluate(()=>window.__choice),null);
   assert.equal(await page.evaluate(()=>document.activeElement.id),'origin');
  }
  const rows=[{key:'a',source:'claude',name:'first <img src=x onerror=window.__unsafe=1>'},{key:'b',source:'claude',name:'second'},{key:'g',source:'grok',name:'other platform'}];
  await open(rows);
  const fields=page.locator('fieldset'),first=fields.nth(0),second=fields.nth(1),grok=fields.nth(2);
  assert.deepEqual(await page.locator('.sidebar-dialog-actions button').evaluateAll(ns=>ns.map(n=>n.type)),['submit','button']);
  assert.equal(await fields.locator('select').count(),3);
  assert.equal(await page.locator('.import-legacy').count(),1);
  assert.equal(await page.locator('.import-legacy').getAttribute('open'),null);
  assert.equal(await first.locator('.batch-new').isVisible(),false);
  assert.equal(await first.locator('img').count(),0);
  const target=first.locator('[name=target]');
  assert.equal(await target.inputValue(),'');
  assert.ok(await target.locator('option[value=""]').evaluate(n=>n.disabled&&n.hidden));
  const same=await target.locator('option').allTextContents();
  assert.ok(same.some(s=>s.includes('ABCDEF'))&&same.some(s=>s.includes('UVWXYZ')));
  await target.selectOption('account:new');
  assert.equal(await second.locator('[name=target]').inputValue(),'','Changes must not propagate without an apply click');
  await first.locator('[data-apply-target]').click();
  assert.equal(await second.locator('[name=target]').inputValue(),'account:new');
  assert.equal(await grok.locator('[name=target]').inputValue(),'','Apply must never cross providers');
  await second.locator('[name=target]').selectOption('account:two-UVWXYZ');
  assert.equal(await target.inputValue(),'account:new');
  await grok.locator('[name=target]').selectOption('account:g1');
  await page.locator('button[type=submit]').click();await page.waitForFunction(()=>window.__choice!=='waiting');
  assert.deepEqual((await page.evaluate(()=>window.__choice)).choices,[{key:'a',account_id:'new'},{key:'b',account_id:'two-UVWXYZ'},{key:'g',account_id:'g1'}]);
  await open(rows.slice(0,2));
  await first.locator('[name=target]').selectOption('new');await first.locator('input').fill('Joint');
  await first.locator('[data-apply-target]').click();assert.equal(await second.locator('input').inputValue(),'Joint');
  await page.locator('button[type=submit]').click();await page.waitForSelector('[data-confirm-shared]');
  assert.equal(await page.evaluate(()=>window.__choice),'waiting');
  await second.locator('[name=target]').selectOption('account:one-ABCDEF');
  assert.equal(await page.locator('[data-confirm-shared]').count(),0,'Changing a target must discard the stale shared confirmation');
  await second.locator('[name=target]').selectOption('new');await second.locator('input').fill('Joint');
  await page.locator('button[type=submit]').click();await page.locator('[data-confirm-shared]').click();
  await page.waitForFunction(()=>window.__choice!=='waiting');assert.equal((await page.evaluate(()=>window.__choice)).shared_confirmed,true);
  await open(rows.slice(0,2));
  await page.locator('.import-legacy summary').click();await page.locator('[data-legacy-target="a"]').click();
  await page.locator('.import-legacy summary').click();assert.equal(await first.locator('.import-target-summary').isVisible(),true);
  await first.locator('[name=target]').selectOption('account:one-ABCDEF');
  assert.equal(await first.locator('.import-target-summary').isVisible(),false);
  assert.equal(await page.locator('[data-legacy-target="a"]').getAttribute('aria-pressed'),'false');
  await first.locator('[data-apply-target]').click();
  await page.locator('button[type=submit]').click();await page.waitForFunction(()=>window.__choice!=='waiting');
  assert.ok((await page.evaluate(()=>window.__choice)).choices.every(c=>c.account_id==='one-ABCDEF'));
  await open(rows.slice(0,1));
  await first.locator('[name=target]').selectOption('new');await first.locator('input').fill('Same');
  await page.locator('button[type=submit]').click();await page.waitForSelector('.import-confirm-account');
  assert.equal(await page.locator('.import-confirm-account').inputValue(),'');
  await page.locator('.import-confirm-account').selectOption('two-UVWXYZ');await page.locator('[data-confirm-target]').click();
  assert.equal(await target.inputValue(),'account:two-UVWXYZ');
  await cancel();
  // 没有账号时仍需主动选择新建，取消不产生账号或导入请求。
  await page.evaluate(()=>{window.__oldGrok=window.__accounts.grok;window.__accounts.grok=[];});
  await open([{key:'empty',source:'grok',name:'Empty account list'}]);
  assert.deepEqual(await target.locator('option').evaluateAll(ns=>ns.map(n=>n.value)),['','new']);
  await page.locator('button[type=submit]').click();assert.equal(await page.evaluate(()=>window.__choice),'waiting');
  await target.selectOption('new');assert.equal(await first.locator('.batch-new').isVisible(),true);
  await first.locator('input').fill('');await page.locator('button[type=submit]').click();
  assert.equal(await page.evaluate(()=>window.__choice),'waiting');
  await target.focus();await page.keyboard.press('Shift+Tab');
  assert.equal(await page.locator('[data-cancel]').evaluate(n=>document.activeElement===n),true);
  await page.keyboard.press('Tab');assert.equal(await target.evaluate(n=>document.activeElement===n),true);
  await cancel(true);await page.evaluate(()=>window.__accounts.grok=window.__oldGrok);
  for(const lang of ['zh','en']){
   await page.evaluate(lang=>window.i18nSetLang(lang),lang);
   await open([{key:'single',source:'claude',name:'conversations-000',duplicate_names:['归档']}]);
   await target.selectOption('account:new');
   await page.setViewportSize({width:480,height:850});
   assert.equal(await first.locator('select').count(),1);
   assert.equal(await first.locator('.batch-new').isVisible(),false);
   assert.ok(await first.locator('.import-source-folder').textContent());
   assert.ok(await page.locator('dialog').evaluate(n=>n.scrollWidth<=n.clientWidth+1));
   const confirm=await page.locator('.sidebar-dialog-actions button[type=submit]').boundingBox(),cancelButton=await page.locator('[data-cancel]').boundingBox();
   assert.ok(confirm.x<cancelButton.x);assert.ok(Math.abs(confirm.y-cancelButton.y)<2);
   await page.screenshot({path:path.join(out,`account-picker-${lang}-480.png`)});
   await cancel(true);
  }
  assert.deepEqual(errors,[]);assert.equal(outbound,0);assert.deepEqual(await page.evaluate(()=>window.__t_missing),[]);
  fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify({ok:true,singleSelect:true,explicitApply:true,platformIsolation:true,individualOverrides:true,sharedConfirmation:true,sameNameById:true,legacyReset:true,escapeFocus:true,narrowLanguages:2,errors,outbound},null,2));
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});

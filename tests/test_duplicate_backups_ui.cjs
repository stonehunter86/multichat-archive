// The real account picker displays content grouping safely in both languages.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {chromium}=require('playwright');
const out=process.env.MCA_TEST_OUTPUT;if(!out)throw Error('Project output required');
(async()=>{
 fs.mkdirSync(out,{recursive:true});
 const browser=await chromium.launch({headless:true,executablePath:process.env.MCA_BROWSER_EXE});
 try{
  const page=await browser.newPage({viewport:{width:1150,height:850}}),errors=[];let outbound=0;
  page.on('pageerror',e=>errors.push(e.message));
  await page.route(/^https?:/,r=>{outbound++;return r.abort();});
  await page.setContent('<!doctype html><html><head><meta charset="utf-8"></head><body></body></html>');
  await page.addStyleTag({path:path.resolve('v2/web/style.css')});
  await page.addScriptTag({path:path.resolve('v2/web/i18n.js')});
  await page.addScriptTag({path:path.resolve('v2/web/import-accounts.js')});
  for(const lang of ['zh','en']){
   await page.evaluate(lang=>{
    window.__choice='waiting';window.i18nSetLang(lang);
    window.__picker=ImportAccounts.create({esc:s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),
     t:window.t,
     accounts:()=>[{id:'account-a',label:'2',count:10}],source:()=> 'Claude',busy:()=>false});
    window.__picker.chooseTargets({folders:[{key:'0',name:'conversations-000',source:'claude',duplicate_names:['归档 <img src=x onerror=window.__unsafe=1> '+('long-name-'.repeat(16))]}]}).then(v=>window.__choice=v).catch(e=>window.__failure=String(e));
   },lang);
   await page.waitForFunction(()=>document.querySelector('.import-target-dialog[open]') || window.__failure);
   assert.equal(await page.evaluate(()=>window.__failure),undefined);
   assert.equal(await page.locator('fieldset').count(),1);
   assert.match(await page.locator('.import-copy-note').textContent(),lang==='zh'?/相同副本/:/identical copies/);
   assert.equal(await page.locator('fieldset img').count(),0);
   await page.locator('[name=target]').selectOption('account:account-a');
   await page.setViewportSize({width:480,height:850});
   assert.ok(await page.locator('dialog').evaluate(n=>n.scrollWidth<=n.clientWidth+1));
   await page.screenshot({path:path.join(out,`duplicates-${lang}-480.png`)});
   await page.locator('button[type=submit]').click();
   await page.waitForFunction(()=>window.__choice!=='waiting');
   assert.equal((await page.evaluate(()=>window.__choice)).choices[0].account_id,'account-a');
   await page.evaluate(()=>{window.__choice='waiting';window.__picker.chooseTargets({folders:[{key:'0',name:'one',source:'claude',different_copy:true},{key:'1',name:'two',source:'claude',different_copy:true}]}).then(v=>window.__choice=v);});
   await page.waitForSelector('.import-target-dialog[open]');
   assert.equal(await page.locator('fieldset').count(),2);
   assert.equal(await page.locator('.import-copy-note').count(),2);
   await page.locator('[data-cancel]').click();
   await page.waitForFunction(()=>window.__choice!=='waiting');
   assert.equal(await page.evaluate(()=>window.__choice),null);
  }
  assert.deepEqual(errors,[]);assert.equal(outbound,0);assert.equal(await page.evaluate(()=>window.__unsafe),undefined);
  assert.deepEqual(await page.evaluate(()=>window.__t_missing),[]);
  fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify({ok:true,languages:2,narrowLayout:true,groupedChoice:true,differencesSeparate:true,cancel:true,escapedNames:true,errors,outbound},null,2));
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});

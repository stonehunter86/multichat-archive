// Actual rendered paths, isolated browsing/search folds and stale replies.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {pathToFileURL}=require('node:url'),{chromium}=require('playwright');
(async()=>{
 const out=process.env.MCA_TEST_OUTPUT;fs.mkdirSync(out,{recursive:true});
 const cs=['claude','gpt','deepseek','grok'].flatMap(source=>['2025','2026'].map(year=>({
  id:source+year,uuid:source+year,source,name:'needle '+source+year,created_at:year+'-01-01T00:00:00Z',updated_at:year+'-01-01T00:00:00Z',messages:[{sender:'human',blocks:[{t:'text',text:'needle alternate '+('body '.repeat(800))}]}]})));
 const browser=await chromium.launch({headless:true,executablePath:process.env.MCA_BROWSER_EXE});
 try{
  const page=await browser.newPage({viewport:{width:1150,height:850}}),errors=[];page.on('pageerror',e=>errors.push(e.message));await page.route(/^https?:/,r=>r.abort());
  await page.addInitScript(cs=>{window.__pending=[];window.pywebview={api:{ensure_vault:async()=>({ok:true}),get_settings:async()=>({lang:'zh'}),get_conversations:async()=>cs,get_conversation:async id=>cs.find(c=>c.id===id),search:async q=>{
   if(q==='slow')return new Promise(resolve=>window.__pending.push(()=>resolve([cs[0].id])));
   if(q==='fail')throw Error('synthetic search failure');
   return q==='absent'?[]:cs.map(c=>c.id);
  }}};},cs);
  await page.goto(pathToFileURL(path.resolve(__dirname,'../v2/web/index.html')).href);await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));await page.waitForSelector('[data-loc-src="grok"]');
  for(const source of ['claude','gpt','deepseek','grok']){
   await page.locator('[data-loc-src="'+source+'"]').click();await page.locator('[data-loc-year="2025"]').click();await page.locator('[data-loc-ym="2025-01"]').click();
  }
  const snapshot=()=>page.locator('#tree .t-group').evaluateAll(ns=>ns.map(n=>[n.dataset.key,n.classList.contains('closed')]));
  const before=await snapshot();assert.ok(before.some(x=>x[1]));
  const input=page.locator('#search');
  await input.fill('needle');await page.waitForFunction(()=>document.querySelectorAll('#tree .t-item').length===8 && !document.querySelector('#tree .t-group.closed'));
  assert.equal(await page.locator('#tree .t-item:visible').count(),8);
  await page.locator('#tree .t-src[data-key="s|claude"] > .t-head').click();assert.equal(await page.locator('#tree .t-item:visible').count(),6);
  await input.fill('alternate');await page.waitForFunction(()=>!document.querySelector('#tree .t-group.closed'));assert.equal(await page.locator('#tree .t-item:visible').count(),8);
  await page.locator('#btn-fold').click();assert.equal(await page.locator('#tree .t-item:visible').count(),0);
  await input.fill('needle');await page.waitForFunction(()=>!document.querySelector('#tree .t-group.closed'));assert.equal(await page.locator('#tree .t-item:visible').count(),8);
  await input.fill('');assert.deepEqual(await snapshot(),before);
  await input.fill('slow');await page.waitForFunction(()=>window.__pending.length===1);await input.fill('alternate');await page.waitForFunction(()=>!document.querySelector('#tree .t-group.closed'));
  await page.evaluate(()=>window.__pending[0]());assert.equal(await page.locator('#tree .t-item:visible').count(),8);
  await input.fill('absent');await page.waitForFunction(()=>!document.querySelector('#tree .t-item'));await input.fill('needle');await page.waitForFunction(()=>document.querySelectorAll('#tree .t-item').length===8);assert.equal(await page.locator('#tree .t-item:visible').count(),8);
  await page.locator('#tree .t-item').first().click();await page.waitForSelector('.conv-title');const hash=await page.evaluate(()=>location.hash);
  await input.fill('alternate');await page.waitForFunction(()=>!document.querySelector('#tree .t-group.closed'));assert.equal(await page.evaluate(()=>location.hash),hash);
  await page.locator('#main').evaluate(n=>n.scrollTop=250);const scroll=await page.locator('#main').evaluate(n=>n.scrollTop);
  await page.locator('#btn-fold').click();assert.equal(await page.locator('#main').evaluate(n=>n.scrollTop),scroll);await page.locator('#btn-fold').click();
  await page.screenshot({path:path.join(out,'search-paths-desktop.png')});
  await page.setViewportSize({width:480,height:740});await page.waitForFunction(()=>!document.getElementById('btn-expand').hidden);await page.locator('#btn-expand').click();
  assert.equal(await page.locator('#tree .t-item:visible').count(),8);await page.screenshot({path:path.join(out,'search-paths-narrow.png')});
  assert.deepEqual(errors,[]);console.log('Four providers, years/months, actual visibility, independent folds, new queries, stale replies, no-match, reader and narrow view passed.');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});

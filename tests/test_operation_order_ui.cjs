// Full offset ordering, stable ties, unknown slots and verbatim details.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {pathToFileURL}=require('node:url'),{chromium}=require('playwright');
(async()=>{
 const out=process.env.MCA_TEST_OUTPUT;fs.mkdirSync(out,{recursive:true});
 const event=(time,text)=>`## ${time} | 导入 / Import | 成功 / Success\nadded=1\n${text}\n\n`;
 const chunks=['# 操作记录 / Operation records — 2026-10\nPREFACE\n',event('2026-10-02T08:00:00+08:00','old body'),
 '## unknown heading\n<img src=x onerror=window.__unsafe=1>\n',event('2026-10-02T01:00:00Z','tie first'),event('2026-10-01T23:00:00-02:00','tie second'),event('2026-10-02T03:00:00+01:00','latest body')];
 const raw=chunks.join(''),browser=await chromium.launch({headless:true,executablePath:process.env.MCA_BROWSER_EXE});
 try{
  const page=await browser.newPage({viewport:{width:1150,height:850}});await page.route(/^https?:/,r=>r.abort());
  await page.addInitScript(raw=>{window.pywebview={api:{ensure_vault:async()=>({ok:true}),get_settings:async()=>({lang:'zh'}),get_conversations:async()=>[],get_operation_months:async()=>({months:['2026-10']}),read_operation_month:async()=>({content:raw})}};},raw);
  await page.goto(pathToFileURL(path.resolve(__dirname,'../v2/web/index.html')).href);await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));await page.locator('#btn-settings').click();await page.locator('[data-settings-tab="operations"]').click();await page.waitForSelector('.operation-event');
  assert.deepEqual(await page.locator('.operation-event time').evaluateAll(ns=>ns.map(n=>n.dateTime)),['2026-10-02T03:00:00+01:00','2026-10-02T01:00:00Z','2026-10-01T23:00:00-02:00','2026-10-02T08:00:00+08:00']);
  assert.deepEqual(await page.locator('.operation-original').allTextContents(),[chunks[5],chunks[3],chunks[4],chunks[1]]);
  assert.ok((await page.locator('.operation-content').textContent()).includes('PREFACE'));assert.equal(await page.locator('.operation-content img').count(),0);assert.equal(await page.evaluate(()=>window.__unsafe),undefined);
  const children=await page.locator('.operation-content').evaluate(n=>Array.from(n.children).map(c=>c.className));assert.equal(children[3],'operation-raw');
  await page.screenshot({path:path.join(out,'operations-offset-order.png')});
  await page.locator('.operation-refresh').click();await page.waitForSelector('.operation-event');assert.equal(await page.locator('.operation-event time').first().getAttribute('datetime'),'2026-10-02T03:00:00+01:00');
  console.log('Offset chronology, stable ties, unknown section slots, exact original event bodies and refresh passed.');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});

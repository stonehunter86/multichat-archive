// Synthetic binary metadata through the real reader; no native apps or HTTP.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {execFileSync}=require('node:child_process'),{pathToFileURL}=require('node:url'),{chromium}=require('playwright');
const root=path.resolve(__dirname,'..'),out=process.env.MCA_TEST_OUTPUT||path.resolve(root,'../测试输出/当前运行/test_grok_assets_ui');
const rows=JSON.parse(execFileSync(process.env.MCA_PYTHON,['-B','-c',`
import sys,json
sys.path[:0]=['v2','tests']
import test_grok_assets,test_import,core,grok_import
t=test_grok_assets.GrokAssetTests();t.setUp()
try:
 t.package();rows=t.load()
 m=rows[0]['messages'][0]
 m['blocks'][0]['text']+='\\n[local chart](https://example.invalid/chart.png)'
 grok_import.confirm_local_link(m,'https://example.invalid/chart.png','chart.png',test_grok_assets.PNG)
 writes=core.annotate_attachments(rows)
 api,_=test_import.ImportTests.api(t)
 attach=t.root/'vault/md/attachments';attach.mkdir(parents=True)
 for saved,data in writes.items():(attach/saved).write_bytes(data)
 api._lib=rows
 print(json.dumps([api.get_conversation(core.conversation_id(c)) for c in rows]))
finally:t.doCleanups()
`],{cwd:root,encoding:'utf8'}));
(async()=>{
 fs.mkdirSync(out,{recursive:true});const browser=await chromium.launch({headless:true,executablePath:process.env.MCA_BROWSER_EXE});
 try{
  const page=await browser.newPage({viewport:{width:1150,height:850}}),errors=[];let outbound=0;
  page.on('pageerror',e=>errors.push(e.message));await page.route(/^https?:/,async r=>{outbound++;await r.abort();});
  await page.addInitScript(cs=>{
   window.__fixture=cs;window.__opened=[];window.__links=[];
   window.pywebview={api:{ensure_vault:async()=>({ok:true}),get_settings:async()=>({lang:'zh'}),
    get_conversations:async()=>cs,get_conversation:async id=>cs.find(c=>c.id===id),
    get_catalog:async()=>({accounts:[],projects:[],memories:[],memberships:{}}),
    save_settings:async()=>({ok:true}),read_attachment:async saved=>saved.endsWith('.png') ?
      {kind:'image',name:'chart.png',src:'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a3ioAAAAASUVORK5CYII='} : {kind:'binary',name:'synthetic.pdf'},
    open_attachment:async saved=>{window.__opened.push(saved);return {ok:true};},
    open_external:async url=>{window.__links.push(url);return {ok:true};}}};
  },rows);
  await page.goto(pathToFileURL(path.join(root,'v2/web/index.html')).href);await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));
  await page.waitForSelector('.t-item',{state:'attached'});await page.locator('.t-item').evaluate(n=>n.click());await page.waitForSelector('.conv-header');
  assert.equal(await page.locator('.att').count(),2);
  const imageLink=page.getByRole('link',{name:'local chart',exact:true});
  assert.equal(await imageLink.getAttribute('href'),'#');
  await imageLink.click();await page.waitForSelector('.att-img');
  assert.equal(await page.locator('.att-title').textContent(),'📎 chart.png');
  assert.deepEqual(await page.evaluate(()=>window.__links),[]);
  await page.locator('.back').click();await page.waitForSelector('.conv-header');
  assert.ok((await page.locator('#app').textContent()).includes('原件未包含在备份中'));
  await page.locator('.grok-references summary').click();assert.equal(await page.locator('.grok-references a').count(),1);
  await page.locator('.grok-references a').click();assert.deepEqual(await page.evaluate(()=>window.__links),['https://example.invalid/a(b)']);
  await page.screenshot({path:path.join(out,'grok-files-and-references.png'),fullPage:true});
  await page.locator('.att[data-saved$=".pdf"]').click();await page.waitForFunction(()=>window.__opened.length===1);
  await page.waitForSelector('.conv-header');assert.equal(await page.locator('.att').count(),2);
  await page.locator('#btn-settings').click();await page.locator('[data-settings-tab="general"]').click();await page.locator('[data-k="lang"][data-v="en"]').click();await page.locator('.settings-close').click();await page.locator('.settings-dialog').waitFor({state:'detached'});
  await page.locator('.t-item').evaluate(n=>n.click());await page.waitForSelector('.conv-header');
  assert.ok((await page.locator('#app').textContent()).includes('Original file not included in backup'));
  assert.equal(await page.locator('.grok-references summary').textContent(),'Search references');
  assert.deepEqual(await page.evaluate(()=>window.__fixture),rows);assert.deepEqual(await page.evaluate(()=>window.__t_missing),[]);
  assert.deepEqual(errors,[]);assert.equal(outbound,0);
  fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify({ok:true,confirmedImageOpensLocally:true,binaryOpenAndReturn:true,missingLabel:true,safeReferences:true,bilingual:true,outbound,errors},null,2));
  console.log('Grok binary open/return, missing originals and safe references: PASS');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});

// Actual API-normalized synthetic Claude files through the real reader.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {execFileSync}=require('node:child_process'),{pathToFileURL}=require('node:url'),{chromium}=require('playwright');
const root=path.resolve(__dirname,'..'),out=process.env.MCA_TEST_OUTPUT||path.join(root,'build/claude-files-ui');
const fixture=JSON.parse(execFileSync(process.env.MCA_PYTHON,['-X','utf8','-B','-c',`
import sys,json,base64
sys.path[:0]=['v2','tests']
import test_claude_files,core
t=test_claude_files.ClaudeFileTests();t.setUp()
try:
 t.package()
 (t.src/'PRIVATE_FILE.png').write_bytes(base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a3ioAAAAASUVORK5CYII='))
 (t.src/'PRIVATE_DOCUMENT').write_bytes(test_claude_files.PDF)
 api,_=t.api();result=api.scan_and_merge()
 assert 'error_code' not in result,result
 rows=[api.get_conversation(core.conversation_id(c)) for c in core.load_library(t.root/'vault/data.json')]
 attachments={b['saved']:api.read_attachment(b['saved']) for c in rows for b in test_claude_files.claude_files.blocks(c) if b.get('saved')}
 # Transport the actual saved pixels after this isolated temporary vault closes.
 for saved,attachment in attachments.items():
  if attachment['kind']=='image':attachment['src']='data:image/png;base64,'+base64.b64encode((t.root/'vault/md/attachments'/saved).read_bytes()).decode('ascii')
 print(json.dumps(dict(rows=rows,attachments=attachments)))
finally:t.doCleanups()
`],{cwd:root,encoding:'utf8'}));
(async()=>{
 fs.mkdirSync(out,{recursive:true});const browser=await chromium.launch({headless:true,executablePath:process.env.MCA_BROWSER_EXE});
 try{
  const page=await browser.newPage({viewport:{width:1120,height:800}}),errors=[];let outbound=0;
  page.on('pageerror',e=>errors.push(e.message));await page.route(/^https?:/,async r=>{outbound++;await r.abort();});
  await page.addInitScript(data=>{
   window.__fixture=data;window.__opened=[];
   window.pywebview={api:{ensure_vault:async()=>({ok:true}),get_settings:async()=>({lang:'zh'}),
    get_conversations:async()=>data.rows,get_conversation:async id=>data.rows.find(c=>c.id===id),
    get_catalog:async()=>({accounts:[],projects:[],memories:[],memberships:{}}),save_settings:async()=>({ok:true}),
    read_attachment:async saved=>data.attachments[saved],open_attachment:async saved=>{window.__opened.push(saved);return {ok:true};}}};
  },fixture);
  await page.goto(pathToFileURL(path.join(root,'v2/web/index.html')).href);await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));
  await page.waitForSelector('.t-item',{state:'attached'});await page.locator('.t-item').evaluate(n=>n.click());await page.waitForSelector('.conv-header');
  assert.equal(await page.locator('.attach').count(),3);assert.equal(await page.locator('a.att').count(),2);
  assert.ok((await page.locator('#app').textContent()).includes('未找到可对应的本地原件（引用已保留）'));
  await page.locator('.att[data-saved$=".png"]').click();await page.waitForFunction(()=>document.querySelector('.att-img')?.naturalWidth===1);
  await page.locator('.back').click();await page.waitForSelector('.conv-header');
  await page.locator('.att[data-saved$=".pdf"]').click();await page.waitForFunction(()=>window.__opened.length===1);
  assert.ok((await page.evaluate(()=>window.__opened[0])).endsWith('.pdf'));
  await page.locator('#btn-settings').click();await page.locator('[data-settings-tab="general"]').click();
  await page.locator('[data-k="lang"][data-v="en"]').click();await page.locator('.settings-close').click();await page.locator('.settings-dialog').waitFor({state:'detached'});
  await page.locator('.t-item').evaluate(n=>n.click());await page.waitForSelector('.conv-header');
  assert.ok((await page.locator('#app').textContent()).includes('No matching local original found (reference retained)'));
  await page.setViewportSize({width:480,height:760});await page.screenshot({path:path.join(out,'claude-files-en-narrow.png'),fullPage:true});
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),true);
  await page.locator('#btn-expand').click();await page.locator('#btn-settings').click();await page.locator('[data-settings-tab="general"]').click();
  await page.locator('[data-k="lang"][data-v="zh"]').click();await page.locator('.settings-close').click();await page.locator('.settings-dialog').waitFor({state:'detached'});
  await page.waitForSelector('.conv-header');await page.screenshot({path:path.join(out,'claude-files-zh-narrow.png'),fullPage:true});
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),true);
  assert.deepEqual(await page.evaluate(()=>window.__fixture),fixture);assert.deepEqual(await page.evaluate(()=>window.__t_missing),[]);
  assert.deepEqual(errors,[]);assert.equal(outbound,0);
  fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify({ok:true,actualApiFixture:true,imagePreview:true,binaryOpen:true,missingReference:true,bilingualNarrow:true,outbound,errors},null,2));
  console.log('Claude reference reader, real image bytes, binary open and bilingual missing hints: PASS');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});

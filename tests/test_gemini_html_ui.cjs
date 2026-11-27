// Actual Gemini API output rendered by the shipped reader; synthetic sources only.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {execFileSync}=require('node:child_process'),{pathToFileURL}=require('node:url'),{chromium}=require('playwright');
const root=path.resolve(__dirname,'..'),out=process.env.MCA_TEST_OUTPUT;
const rows=JSON.parse(execFileSync(process.env.MCA_PYTHON,['-X','utf8','-B','-c',`
import sys,json
sys.path[:0]=['v2','tests']
import test_gemini_import as f,test_gemini_html as h,core
t=f.GeminiTests();t.setUp()
try:
 rows=[f.row('Prompted <img src="https://example.invalid/prompt"> **literal**\\n  Second line & <tag>',html=(h.STRUCTURES,h.HOSTILE)),
       dict(f.row('Prompted missing',html=None),time='2026-01-03T00:00:00Z'),
       dict(f.row('Prompted empty',html=('<p></p>',)),time='2026-01-04T00:00:00Z')]
 t.source(rows);api=t.api();api._pick_dir=lambda _:t.input
 imported=api.scan_import(dict(source='gemini',new_label='HTML UI'))
 assert 'error_code' not in imported,imported
 lib=core.load_library(t.disk)
 print(json.dumps([api.get_conversation(core.conversation_id(c)) for c in lib]))
finally:t.doCleanups()
`],{cwd:root,encoding:'utf8'}));
(async()=>{
 fs.mkdirSync(out,{recursive:true});const browser=await chromium.launch({headless:true,executablePath:process.env.MCA_BROWSER_EXE});
 try{
  const page=await browser.newPage({viewport:{width:1150,height:900}}),errors=[];let outbound=0;
  page.on('pageerror',e=>errors.push(e.message));await page.route(/^https?:/,async r=>{outbound++;await r.abort();});
  await page.addInitScript(cs=>{
   window.__fixture=cs;window.__links=[];
   window.pywebview={api:{ensure_vault:async()=>({ok:true}),get_settings:async()=>({lang:'zh'}),
    get_conversations:async()=>cs,get_conversation:async id=>cs.find(c=>c.id===id),
    get_catalog:async()=>({accounts:[],projects:[],memories:[],memberships:{}}),save_settings:async()=>({ok:true}),
    open_external:async url=>{window.__links.push(url);return {ok:true};}}};
  },rows);
  await page.goto(pathToFileURL(path.join(root,'v2/web/index.html')).href);await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));
  await page.waitForSelector('.t-item',{state:'attached'});await page.locator('.t-item').evaluate(n=>n.click());await page.waitForSelector('.conv-header');
  const prompt=page.locator('.msg.human .conv-text > p.gemini-plain').first();
  assert.equal(await prompt.textContent(),'<img src="https://example.invalid/prompt"> **literal**\n  Second line & <tag>');
  assert.equal(await prompt.locator('*').count(),0);
  assert.deepEqual(await prompt.evaluate(n=>{
   const style=getComputedStyle(n);return [style.whiteSpace,style.marginBottom];
  }),['pre-wrap','8px']);
  assert.equal(await page.locator('.conv-text img,.conv-text script,.conv-text iframe,.conv-text object,.conv-text svg').count(),0);
  assert.equal(await page.evaluate(()=>window.__pwned),undefined);
  assert.equal(await page.locator('.conv-text table').count(),1);assert.ok(await page.locator('.conv-text ul ol li').count());
  const code=await page.locator('.conv-text pre code').allTextContents();assert.ok(code.some(s=>s.includes('  if a < b:\n    x = `ticks`')));
  assert.ok(code.some(s=>s.includes('<script>window.__pwned=true</script>')));
  assert.ok((await page.locator('.gemini-state').allTextContents()).some(s=>s==='回复未包含在导出数据中。'));
  await page.getByRole('link',{name:'Reference',exact:true}).click();
  assert.deepEqual(await page.evaluate(()=>window.__links),['https://example.invalid/a%28b%29']);
  await page.screenshot({path:path.join(out,'gemini-html-wide.png'),fullPage:true});
  await page.setViewportSize({width:480,height:900});
  assert.ok(await page.locator('.conv-title').evaluate(n=>n.scrollWidth<=n.clientWidth+1));
  await page.screenshot({path:path.join(out,'gemini-html-narrow.png'),fullPage:true});
  assert.ok(await page.locator('.conv-text').count());
  await page.setViewportSize({width:1150,height:900});
  await page.locator('#btn-settings').click();await page.locator('[data-settings-tab="general"]').click();await page.locator('[data-k="lang"][data-v="en"]').click();await page.locator('.settings-close').click();await page.locator('.settings-dialog').waitFor({state:'detached'});
  await page.locator('.t-item').evaluate(n=>n.click());await page.waitForSelector('.conv-header');
  assert.ok((await page.locator('.gemini-state').allTextContents()).some(s=>s.includes('not included')));
  assert.deepEqual(await page.evaluate(()=>window.__t_missing),[]);assert.deepEqual(await page.evaluate(()=>window.__fixture),rows);
  assert.deepEqual(errors,[]);assert.equal(outbound,0);
  fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify({ok:true,blocks:rows[0].messages[1].blocks.length,codeWhitespace:true,table:true,nestedList:true,plainPrompt:true,inertHTML:true,bilingual:true,outbound,errors},null,2));
  console.log('Gemini ordered HTML, literal prompt, inert evidence and bilingual reader: PASS');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});

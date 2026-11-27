// Real parser output + actual frontend, synthetic records only, HTTP blocked.
const assert=require('node:assert/strict');
const fs=require('node:fs');const path=require('node:path');
const {execFileSync}=require('node:child_process');const {pathToFileURL}=require('node:url');
const {chromium}=require('playwright');
const python=process.env.MCA_PYTHON;
if(!python)throw Error('MCA_PYTHON must identify the local Python runtime');
const repo=path.resolve(__dirname,'..');
const rows=JSON.parse(execFileSync(python,['-B','-c',`
import sys,json
from collections import Counter
sys.path[:0]=['v2','tests']
import core,grok_import,test_grok_import
d=test_grok_import.fixture()
d['conversations'][0]['responses'][0]['response']['message']='城市 needle and **needle**. <svg/onload=window.__unsafe=1>'
c=grok_import.normalize(d['conversations'][0],Counter())
c['id']=core.conversation_id(c)
rows=[c]
for source in ('claude','gpt','deepseek'):
    old=dict(source=source,uuid=c['uuid'],name=source+' old conversation',created_at=c['created_at'],messages=[dict(sender='human',blocks=[dict(t='text',text=source+' unique body')])])
    old['id']=core.conversation_id(old)
    rows.append(old)
print(json.dumps(rows))
`],{cwd:repo,encoding:'utf8'}));
const out=process.env.MCA_TEST_OUTPUT || path.resolve(repo,'../测试输出/当前运行/test_grok_ui');
(async()=>{
 fs.mkdirSync(out,{recursive:true});
 const browser=await chromium.launch({headless:true,executablePath:process.env.MCA_BROWSER_EXE,
  args:['--disable-background-networking','--disable-component-update','--no-first-run']});
 try{
  const page=await browser.newPage({viewport:{width:1150,height:850}});let outbound=0;const errors=[];
  page.on('pageerror',e=>errors.push(e.message));await page.route(/^https?:/,async r=>{outbound++;await r.abort();});
  await page.addInitScript(cs=>{
   window.__fixture=cs;
   window.pywebview={api:{ensure_vault:async()=>({ok:true}),get_settings:async()=>({lang:'zh'}),
    get_catalog:async()=>({accounts:[],projects:[],memories:[],memberships:{}}),
    get_conversations:async()=>cs,get_conversation:async id=>cs.find(c=>c.id===id),
    search:async q=>cs.filter(c=>[c.name,c.summary,...c.messages.flatMap(m=>m.blocks.map(b=>b.text||''))].join('\n').toLowerCase().includes(q)).map(c=>c.id),
    save_settings:async()=>({ok:true})}};
  },rows);
  await page.goto(pathToFileURL(path.join(repo,'v2/web/index.html')).href);
  await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));
  await page.waitForFunction(()=>document.querySelectorAll('.t-item').length===4);
  assert.ok((await page.locator('[data-key="s|grok"] > .t-head').textContent()).includes('Grok'));
  assert.equal(await page.locator('#side .account-badge,.memory-button').count(),0);
  assert.equal(await page.locator('[data-key="s|grok"] .account-tab').count(),0); // Legacy unmarked records do not invent accounts.
  assert.equal(await page.locator('[data-key="s|grok"] .account-add').count(),1); // T6 adds the consistent plus entry.
  for(const c of rows){
   await page.locator('.t-item').filter({hasText:c.name}).evaluate(n=>n.click());
   await page.waitForFunction(id=>document.querySelector('.t-item.active')?.dataset.id===id,c.id);
   assert.ok((await page.locator('#app').textContent()).includes(c.messages[0].blocks[0].text.split('. <svg')[0].replaceAll('**','')));
   if(c.source==='grok'){
    assert.ok((await page.locator('.conv-header .account-badge').textContent()).startsWith('Grok ·'));
    assert.equal(await page.locator('.msg.human').count(),1);assert.equal(await page.locator('.msg.assistant').count(),1);
    assert.equal(await page.locator('.att').count(),0); // References are retained, not presented as recovered files.
    assert.equal(await page.evaluate(()=>window.__unsafe),undefined);
    await page.screenshot({path:path.join(out,'grok-reading.png'),fullPage:true});
   }
  }
  await page.locator('#search').fill('needle');
  await page.waitForFunction(()=>document.querySelectorAll('.t-item').length===1);
  assert.equal(await page.locator('.t-item').getAttribute('data-id'),rows[0].id);
  await page.locator('.t-item').evaluate(n=>n.click());
  await page.waitForFunction(()=>document.querySelectorAll('mark.search-hit').length===2);
  await page.locator('#search').press('Enter');
  assert.ok((await page.locator('.search-match-count').textContent()).includes('/ 2'));
  await page.screenshot({path:path.join(out,'grok-search.png'),fullPage:true});
  await page.locator('#search').fill('城市');await page.waitForFunction(()=>document.querySelectorAll('mark.search-hit').length===1);
  await page.locator('#search').fill('not-present');await page.waitForFunction(()=>document.querySelectorAll('.t-item').length===0);
  await page.locator('#search').fill('');await page.waitForFunction(()=>document.querySelectorAll('.t-item').length===4);
  await page.locator('#btn-settings').click();await page.locator('[data-settings-tab="general"]').click();await page.locator('[data-k="lang"][data-v="en"]').click();await page.locator('.settings-close').click();await page.locator('.settings-dialog').waitFor({state:'detached'});
  await page.locator('.t-item').filter({hasText:rows[0].name}).evaluate(n=>n.click());
  await page.waitForSelector('.conv-header');assert.ok((await page.locator('.account-badge').textContent()).startsWith('Grok ·'));
  await page.setViewportSize({width:680,height:800});
  assert.ok(await page.locator('.conv-header .account-badge').evaluate(n=>n.getBoundingClientRect().right<=innerWidth));
  await page.screenshot({path:path.join(out,'grok-narrow.png'),fullPage:true});
  assert.deepEqual(await page.evaluate(()=>window.__fixture),rows);
  assert.deepEqual(await page.evaluate(()=>window.__t_missing),[]);assert.deepEqual(errors,[]);assert.equal(outbound,0);
  fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify({ok:true,parserOutputUsed:true,platforms:4,reading:true,search:true,sourceBadge:true,bilingual:true,narrow:true,fixtureUnchanged:true,outbound,errors},null,2));
  console.log('Grok parser-to-frontend reading/search and 3 existing platforms: PASS');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});

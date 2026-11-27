// Actual frontend with a synthetic bridge: composite identity, search, attachments and export report.
const assert = require('node:assert/strict');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const {chromium} = require('playwright');
const conversations = ['claude', 'gpt'].map(source => ({
  id: 'c/' + Buffer.from(JSON.stringify([source, 'same-uuid'])).toString('base64url'),
  uuid:'same-uuid', source, name:source + ' conversation', created_at:'2026-10-16T00:00:00Z',
  updated_at:'2026-10-16T00:00:00Z', messages:[{sender:'human', blocks:[
    {t:'text',text:source + ' distinct body'}, {t:'created_file',saved:source+'.txt',path:'note.txt'}],atts:[]}]
}));
(async()=>{
  const browser = await chromium.launch({headless:true, executablePath:process.env.MCA_BROWSER_EXE,
    args:['--disable-background-networking','--disable-component-update','--no-first-run']});
  try {
    const page = await browser.newPage();
    const errors=[]; let outbound=0;
    page.on('pageerror', e=>errors.push(e.message));
    await page.route(/^https?:/, async r=>{outbound++;await r.abort();});
    await page.addInitScript(cs=>{
      window.__calls=[];
      window.pywebview={api:{ensure_vault:async()=>({ok:true}),
        get_settings:async()=>({theme:'warm',fontsize:'medium',lang:'zh',vault_name:'Synthetic'}),
        get_conversations:async()=>cs,
        get_conversation:async id=>{window.__calls.push(id); return cs.find(c=>c.id===id);},
        search:async q=>cs.filter(c=>c.source.includes(q)).map(c=>c.id),
        read_attachment:async saved=>({kind:'text',text:'attachment '+saved,name:saved}),
        preview_export:async()=>({conversations:2,projects:0,documents:0,memories:0,attachment_notes:4,attachments:2,fingerprint:'synthetic-preview'}),
        export_md:async()=>({conversations:2,attachment_notes:4,attachments:2,md:6,path:'Synthetic/exports/2026-10-17-001'})
      }};
    }, conversations);
    await page.goto(pathToFileURL(path.resolve(__dirname,'../v2/web/index.html')).href);
    await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));
    await page.waitForFunction(()=>document.querySelectorAll('.t-item').length===2);
    for (const c of conversations){
      await page.locator('.t-item').filter({hasText:c.name}).evaluate(el=>el.click());
      await page.waitForFunction(text=>document.querySelector('#app').textContent.includes(text),c.source+' distinct body');
      assert.equal(await page.locator('.t-item.active').getAttribute('data-id'),c.id);
      await page.locator('#app a.att').click();
      await page.waitForSelector('#app .back');
      assert.equal(await page.locator('#app .back').getAttribute('href'),'#'+c.id);
      await page.locator('#app .back').click();
      await page.waitForFunction(text=>document.querySelector('#app').textContent.includes(text),c.source+' distinct body');
    }
    await page.locator('#search').fill('gpt');
    await page.waitForFunction(()=>document.querySelectorAll('.t-item').length===1);
    assert.equal(await page.locator('.t-item').getAttribute('data-id'), conversations[1].id);
    await page.locator('#search').fill('');
    await page.evaluate(()=>location.hash='');
    await page.locator('#btn-export').click();
    await page.locator('#btn-export-go').click();
    await page.waitForFunction(()=>document.body.textContent.includes('附件说明 4 篇'));
    assert.equal((await page.locator('body').textContent()).includes('{conversations}'),false);
    assert.deepEqual(errors,[]);
    assert.equal(outbound,0);
    console.log('Composite routes, search, attachment return and export counts passed; no HTTP requests.');
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});

// Actual reader and Markdown renderer; synthetic fixtures, all HTTP intercepted.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {pathToFileURL}=require('node:url'),{chromium}=require('playwright');
const out=process.env.MCA_TEST_OUTPUT||path.resolve(__dirname,'../../测试输出/当前运行/test_offline_images_ui');
const png='data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a3ioAAAAASUVORK5CYII=';
const markdown=[
 '![HTTPS image](https://example.invalid/https.png)',
 '![HTTP image](http://example.invalid/http.png)',
 '![Protocol image](//example.invalid/protocol.png)',
 '![Relative image](relative.png)',
 '![File image](file:///synthetic-unconfirmed.png)',
 '![Embedded image]('+png+')',
 '![Escaped <img onerror=unsafe>](https://example.invalid/escaped.png)',
 '<img src="https://example.invalid/raw.png" onerror="window.__unsafe=1">',
 '[ordinary link](https://example.invalid/ordinary)',
 '[local chart](https://example.invalid/confirmed.png)',
 '![confirmed chart](https://example.invalid/confirmed.png)',
].join('\n\n');
const fixtures=['claude','gpt','deepseek','grok'].map(source=>({id:'c/'+source,uuid:source,source,
 name:'Offline images '+source,created_at:'2026-10-19T00:00:00Z',messages:[{sender:'assistant',local_images:{'https://example.invalid/confirmed.png':'chart.png'},blocks:[
  {t:'text',text:markdown},{t:'thinking',text:'![Thought image](https://example.invalid/thought.png)'},
  {t:'created_file',path:'images.md',saved:'synthetic.md'},
  {t:'file',name:'chart.png',saved:'chart.png',user_confirmed:true,source_url:'https://example.invalid/confirmed.png'}],atts:[]},
 {sender:'assistant',local_images:{'https://example.invalid/confirmed.png':'second.png'},blocks:[
  {t:'text',text:'[second chart](https://example.invalid/confirmed.png "Second")\n\n![second preview][p]\n\n[p]: https://example.invalid/confirmed.png'},
  {t:'file',name:'second.png',saved:'second.png',source_url:'https://example.invalid/confirmed.png'}]},
 {sender:'assistant',local_images:{},blocks:[{t:'text',text:'[unassociated](https://example.invalid/confirmed.png)'}]}
 ]}));
(async()=>{
 fs.mkdirSync(out,{recursive:true});
 const browser=await chromium.launch({headless:true,executablePath:process.env.MCA_BROWSER_EXE,
  args:['--disable-background-networking','--disable-component-update','--no-first-run']});
 try{
  const page=await browser.newPage({viewport:{width:1150,height:850}}),errors=[],requests=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.route(/^https?:/,async r=>{requests.push({url:r.request().url(),type:r.request().resourceType()});await r.abort();});
  await page.addInitScript(({rows,body,image})=>{
   window.__fixture=rows;window.__external=[];
   window.pywebview={api:{ensure_vault:async()=>({ok:true}),get_settings:async()=>({lang:'zh'}),
    save_settings:async()=>({ok:true}),get_conversations:async()=>rows,
    get_conversation:async id=>rows.find(c=>c.id===id),
    get_catalog:async()=>({accounts:[],projects:[],memories:[],memberships:{}}),
    read_attachment:async saved=>saved==='chart.png'||saved==='second.png'?{kind:'image',name:saved,src:image}:
     {kind:'markdown',name:'images.md',content:body},
    open_external:async url=>{window.__external.push(url);return {ok:true};}}};
  },{rows:fixtures,body:markdown,image:png});
  await page.goto(pathToFileURL(path.resolve(__dirname,'../v2/web/index.html')).href);
  await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));
  await page.waitForSelector('#btn-merge:not(:disabled)');
  const groups=[];
  for(const row of fixtures){
   await page.evaluate(id=>location.hash=id,row.id);await page.waitForFunction(name=>document.querySelector('.conv-title')?.textContent===name,row.name);
   // Save the attempted resources even on the original failing implementation.
   const initial={source:row.source,images:await page.locator('#app img').evaluateAll(ns=>ns.map(n=>n.getAttribute('src'))),requests:requests.slice()};
   fs.writeFileSync(path.join(out,'observed-'+row.source+'.json'),JSON.stringify(initial,null,2));
   assert.equal(initial.images.length,0,'Markdown images must not attach an automatic image resource');
   assert.equal(requests.length,0,'Reading must not attempt any HTTP request');
   assert.equal(await page.getByRole('link',{name:'second chart',exact:true}).getAttribute('data-saved'),'second.png');
   assert.equal(await page.getByRole('link',{name:'unassociated',exact:true}).getAttribute('href'),'https://example.invalid/confirmed.png');
   await page.getByRole('link',{name:'second chart',exact:true}).click();await page.waitForSelector('.att-img');
   assert.equal(await page.locator('.att-title').textContent(),'📎 second.png');
   await page.locator('.back').click();await page.waitForSelector('.conv-title');
   const secondPreview=page.locator('a.att.image-placeholder').filter({hasText:'second preview'});
   assert.equal(await secondPreview.getAttribute('data-saved'),'second.png');
   await page.locator('.think summary').click();assert.ok((await page.locator('.think').textContent()).includes('Thought image'));
   assert.equal(await page.locator('#app img').count(),0);
   assert.ok((await page.locator('.conv-text').first().textContent()).includes('Escaped <img onerror=unsafe>'));
   assert.equal(await page.evaluate(()=>window.__unsafe),undefined);
   const linksBefore=await page.evaluate(()=>window.__external.length);
   await page.getByRole('link',{name:'ordinary link',exact:true}).click();
   await page.waitForFunction(n=>window.__external.length===n+1,linksBefore);
   assert.equal(await page.evaluate(()=>window.__external.at(-1)),'https://example.invalid/ordinary');
   const placeholder=page.locator('.conv-text').first().getByRole('link').filter({hasText:'HTTPS image'});
   await placeholder.click();await page.waitForFunction(n=>window.__external.length===n+2,linksBefore);
   assert.equal(await page.evaluate(()=>window.__external.at(-1)),'https://example.invalid/https.png');
   const local=page.getByRole('link',{name:'local chart',exact:true});
   assert.equal(await local.getAttribute('href'),'#');await local.click();await page.waitForSelector('.att-img');
   await page.waitForFunction(()=>document.querySelector('.att-img')?.naturalWidth===1);
   await page.locator('.back').click();await page.waitForSelector('.conv-title');
   const confirmed=page.locator('a.att').filter({hasText:'confirmed chart'});
   assert.equal(await confirmed.count(),1);await confirmed.click();await page.waitForSelector('.att-img');
   await page.waitForFunction(()=>document.querySelector('.att-img')?.naturalWidth===1);
   await page.locator('.back').click();await page.waitForSelector('.conv-title');
   await page.locator('a.att[data-saved="synthetic.md"]').click();await page.waitForSelector('.att-md');
   assert.equal(await page.locator('.att-md img').count(),0);assert.equal(requests.length,0);
   await page.locator('.back').click();await page.waitForSelector('.conv-title');
   groups.push(row.source);
  }
  await page.locator('#btn-settings').click();await page.locator('[data-k=lang][data-v=en]').click();
  await page.locator('.settings-close').click();await page.locator('.settings-dialog').waitFor({state:'detached'});
  await page.waitForSelector('.conv-title');assert.ok((await page.locator('#app').textContent()).includes('Image not loaded automatically'));
  await page.setViewportSize({width:480,height:760});await page.screenshot({path:path.join(out,'images-en-narrow.png'),fullPage:true});
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),true);
  await page.locator('#btn-expand').click();await page.locator('#btn-settings').click();await page.locator('[data-k=lang][data-v=zh]').click();
  await page.locator('.settings-close').click();await page.locator('.settings-dialog').waitFor({state:'detached'});
  await page.waitForSelector('.conv-title');assert.ok((await page.locator('#app').textContent()).includes('图片未自动加载'));
  await page.screenshot({path:path.join(out,'images-zh-narrow.png'),fullPage:true});
  assert.deepEqual(await page.evaluate(()=>window.__fixture),fixtures);
  assert.deepEqual(await page.evaluate(()=>window.__t_missing),[]);assert.deepEqual(errors,[]);assert.deepEqual(requests,[]);
  fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify({ok:true,providers:groups,bodyThinkingMarkdown:true,
   localImagePixels:true,confirmedMarkdownImage:true,explicitExternalOnly:true,bilingualNarrow:true,fixtureUnchanged:true,requests,errors},null,2));
  console.log('Offline Markdown images, confirmed local previews, explicit links and bilingual reading: PASS');
 }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});

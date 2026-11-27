// Four providers, both languages, narrow layouts, long/unmarked names and absent dates.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {pathToFileURL}=require('node:url'),{chromium}=require('playwright');
const out=process.env.MCA_TEST_OUTPUT;if(!out)throw Error('Explicit isolated output required');
(async()=>{
 fs.mkdirSync(out,{recursive:true});const browser=await chromium.launch({headless:true,executablePath:process.env.MCA_BROWSER_EXE,args:['--disable-background-networking','--disable-component-update','--no-first-run']});
 let scenarios=0,outbound=0;const errors=[];
 try{
  for(const lang of ['zh','en']){
   const page=await browser.newPage();page.on('pageerror',e=>errors.push(e.message));await page.route(/^https?:/,r=>{outbound++;return r.abort();});
   await page.addInitScript(lang=>{
    const accounts=[],cs=[];for(const source of ['gpt','claude','deepseek','grok']){
     accounts.push({id:source,source,label:'Very long 自定义账号名称 '.repeat(8)});
     for(let dates=0;dates<4;dates++)for(const marked of [true,false]){
      const id=source+'-'+dates+'-'+marked;
      cs.push({id,uuid:id,source,account_id:marked?source:'',name:id,summary:'needle summary',created_at:dates&1?'2026-10-19T12:00:00Z':'',updated_at:dates&2?'2026-10-20T12:00:00Z':'',messages:[{sender:'human',blocks:[{t:'text',text:'needle body'}]}]});
     }
    }
    window.__cs=cs;window.pywebview={api:{ensure_vault:async()=>({ok:true}),get_settings:async()=>({lang}),save_settings:async()=>({ok:true}),get_conversations:async()=>cs,get_catalog:async()=>({accounts,projects:[],memories:[],memberships:{}}),get_conversation:async id=>cs.find(c=>c.id===id),search:async()=>cs.map(c=>c.id)}};
   },lang);
   await page.goto(pathToFileURL(path.resolve(__dirname,'../v2/web/index.html')).href);await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));
   await page.waitForFunction(()=>document.querySelectorAll('.t-item').length===32);
   for(const width of [1150,480]){
    await page.setViewportSize({width,height:850});
    for(const c of await page.evaluate(()=>window.__cs)){
     await page.evaluate(id=>location.hash=encodeURIComponent(id),c.id);
     await page.waitForFunction(name=>document.querySelector('.conv-title')?.textContent===name,c.name);
     const g=await page.locator('.conv-header').evaluate(n=>{
      const title=n.querySelector('.conv-title'),meta=n.querySelector('.conv-meta'),badge=n.querySelector('.account-badge'),dates=n.querySelector('.conv-dates');
      const r=badge.getBoundingClientRect();return {nested:!!meta.querySelector('.reader-source .account-badge'),last:meta.lastElementChild.className==='reader-source',below:r.top>=title.getBoundingClientRect().bottom,inside:r.right<=n.getBoundingClientRect().right+1,width:document.querySelector('#app').scrollWidth<=document.querySelector('#app').clientWidth+1,dates:dates?.textContent||'',text:badge.textContent};
     });
     assert.ok(g.nested&&g.last&&g.below&&g.inside&&g.width,JSON.stringify({lang,width,id:c.id,g}));
     assert.equal(!!g.dates,!!(c.created_at||c.updated_at));assert.ok(!g.dates.startsWith('·')&&!g.dates.endsWith(' · ')&&!g.dates.includes('· ·'));
     if(!c.account_id)assert.ok(g.text.includes(lang==='zh'?'未标记':'Unmarked'));
     scenarios++;
    }
    await page.evaluate(()=>location.hash=encodeURIComponent('grok-3-true'));
    await page.waitForFunction(()=>document.querySelector('.conv-title')?.textContent==='grok-3-true');
    if(!await page.locator('#search').isVisible())await page.locator('#btn-expand').click();
    await page.locator('#search').fill('summary');await page.waitForFunction(()=>document.querySelector('.search-summary'));
    assert.ok(await page.locator('.conv-meta .reader-source .account-badge').count());
    if(width===480)await page.locator('#btn-collapse').click();
    await page.screenshot({path:path.join(out,`header-${lang}-${width}.png`)});
    if(!await page.locator('#search').isVisible())await page.locator('#btn-expand').click();
    await page.locator('#search').fill('');
    if(width===480)await page.locator('#btn-collapse').click();
   }
   assert.deepEqual(await page.evaluate(()=>window.__t_missing),[]);await page.close();
  }
  assert.deepEqual(errors,[]);assert.equal(outbound,0);
  fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify({ok:true,scenarios,outbound,errors,datesThenAccount:true,searchSummary:true},null,2));console.log('Reader header '+scenarios+' cases: PASS');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});

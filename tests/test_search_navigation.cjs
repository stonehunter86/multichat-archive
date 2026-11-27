// Actual frontend, synthetic bridge, no HTTP access. Search changes no stored content.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
const {chromium}=require('playwright');
const out=process.env.MCA_TEST_OUTPUT || path.resolve(__dirname,'../../测试输出/当前运行/test_search_navigation');
const main={id:'c/main',uuid:'main',source:'claude',name:'Synthetic title',summary:'onlysummarytoken',
  created_at:'2026-10-17T00:00:00Z',updated_at:'2026-10-17T00:00:00Z',messages:[{sender:'human',blocks:[
    {t:'text',text:Array.from({length:70},(_,i)=>'Filler paragraph '+i).join('\n\n')+
      '\n\nNeedle **Match** and needle match. Literal [a+b]. Unicode İi emoji🐈.\n\n'+
      '`code needle` and [needle](https://example.invalid/unchanged).\n\n城市规划 城市规划. A & B. <svg/onload=window.__unsafe=1>'},
    {t:'thinking',text:'hidden needle in thought'},
    {t:'created_file',saved:'synthetic.md',path:'synthetic.md'}],atts:[]}]};
const other={...main,id:'c/other',uuid:'other',name:'Other title',summary:'',messages:[{sender:'human',blocks:[{t:'text',text:'Other body'}],atts:[]}]};
(async()=>{
  fs.mkdirSync(out,{recursive:true});
  const browser=await chromium.launch({headless:true,executablePath:process.env.MCA_BROWSER_EXE,
    args:['--disable-background-networking','--disable-component-update','--no-first-run']});
  try{
    const page=await browser.newPage({viewport:{width:1150,height:800}});
    let outbound=0;const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    await page.route(/^https?:/,async r=>{outbound++;await r.abort();});
    await page.addInitScript(cs=>{
      window.__fixture=cs;window.__detailDelay=0;
      window.pywebview={api:{ensure_vault:async()=>({ok:true}),
        get_settings:async()=>({theme:'warm',fontsize:'medium',lang:'zh',vault_name:'Synthetic'}),
        get_conversations:async()=>cs,
        get_conversation:async id=>{if(id==='c/main')await new Promise(r=>setTimeout(r,window.__detailDelay));return cs.find(c=>c.id===id);},
        search:async q=>{if(window.__holdSearch)await new Promise(r=>window.__releaseSearch=r);if(q==='missing-token'&&window.__slowMissing)await new Promise(r=>setTimeout(r,250));return cs.filter(c=>[c.name,c.summary,...c.messages.flatMap(m=>m.blocks.map(b=>b.text||''))].join('\n').toLowerCase().includes(q)).map(c=>c.id);},
        read_attachment:async()=>({kind:'text',text:'synthetic generated attachment',name:'synthetic.md'})}};
    },[main,other]);
    await page.goto(pathToFileURL(path.resolve(__dirname,'../v2/web/index.html')).href);
    await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));
    await page.waitForFunction(()=>document.querySelectorAll('.t-item').length===2);
    const open=async id=>{await page.evaluate(id=>location.hash=id,id);await page.waitForSelector('.conv-title');};
    const query=async(q,count)=>{
      await page.locator('#search').fill(q);
      if(count)await page.waitForFunction(n=>document.querySelector('.search-match-count')?.textContent===`匹配 1 / ${n}`,count);
    };
    await open('c/main');
    await page.evaluate(()=>window.__holdSearch=true);
    await query('needle',5);
    // Sample the current DOM and computed styles in one browser task. A locator's
    // resolved element can be detached by the async search reply before evaluate runs.
    const readStyleState=()=>page.evaluate(()=>({
      readyState:document.readyState,
      sheets:Array.from(document.styleSheets,s=>({href:s.href,disabled:s.disabled})),
      marks:Array.from(document.querySelectorAll('mark.search-hit'),el=>({
        text:el.textContent,weight:getComputedStyle(el).fontWeight,
        visible:el.checkVisibility(),rects:el.getClientRects().length,
        details:el.closest('details')?.outerHTML.slice(0,180) || null
      }))
    }));
    const styleState=await readStyleState();
    fs.writeFileSync(path.join(out,'highlight-style.json'),JSON.stringify(styleState,null,2));
    assert.equal(styleState.marks.length,5);
    assert.ok(Number(styleState.marks[0].weight)>=700,JSON.stringify(styleState));

    // Reproduce the old assertion's failure without changing production styles:
    // resolve a mark, then deliver the real pending search reply that rebuilds it.
    await page.waitForFunction(()=>typeof window.__releaseSearch==='function');
    const staleMark=await page.locator('mark.search-hit').first().elementHandle();
    await page.evaluate(()=>{window.__holdSearch=false;window.__releaseSearch();});
    await page.waitForFunction(el=>!el.isConnected,staleMark);
    const staleState=await staleMark.evaluate(el=>({
      connected:el.isConnected,weight:getComputedStyle(el).fontWeight,
      currentWeight:getComputedStyle(document.querySelector('mark.search-hit')).fontWeight
    }));
    fs.writeFileSync(path.join(out,'detached-mark.json'),JSON.stringify(staleState,null,2));
    assert.equal(staleState.connected,false);
    assert.equal(Number(staleState.weight)>=700,false); // The original assertion fails here.
    assert.ok(Number(staleState.currentWeight)>=700);
    await staleMark.dispose();

    // A real style regression must still be detected; no retries or fixed sleeps
    // are used to turn a bad weight into a pass.
    const badStyle=await page.addStyleTag({content:'mark.search-hit{font-weight:400!important}'});
    const badState=await readStyleState();
    assert.equal(Number(badState.marks[0].weight),400);
    await badStyle.evaluate(el=>el.remove());
    const restoredState=await readStyleState();
    assert.ok(Number(restoredState.marks[0].weight)>=700);
    fs.writeFileSync(path.join(out,'style-control.json'),JSON.stringify({badWeight:badState.marks[0].weight,
      restoredWeight:restoredState.marks[0].weight},null,2));
    assert.ok(await page.locator('#main').evaluate(el=>el.scrollTop)>500);
    assert.equal(await page.locator('.think').getAttribute('open'),null);
    await page.locator('#search').press('Enter');
    assert.equal(await page.locator('.search-match-count').textContent(),'匹配 2 / 5');
    await page.locator('#search').press('Shift+Enter');
    await page.getByRole('button',{name:'上一处',exact:true}).click();
    assert.equal(await page.locator('.search-match-count').textContent(),'匹配 5 / 5');
    assert.equal(await page.locator('.think').evaluate(el=>el.open),true);
    await page.waitForTimeout(150); // Backend result refresh must not re-hide the active thought.
    assert.equal(await page.locator('.think').evaluate(el=>el.open),true);
    await query('',0);
    assert.equal(await page.locator('mark.search-hit,.search-nav').count(),0);
    assert.equal(await page.locator('.think').evaluate(el=>el.open),false);
    assert.equal(await page.locator('.conv-text code').textContent(),'code needle');
    assert.equal(await page.locator('.conv-text a').getAttribute('href'),'https://example.invalid/unchanged');

    await query('needle match',2);
    assert.equal(await page.locator('mark.search-hit.is-current').count(),2); // One logical match across emphasis.
    assert.equal(await page.locator('.conv-text strong').textContent(),'Match');
    await query('[a+b]',1);
    assert.equal(await page.locator('mark.search-hit').textContent(),'[a+b]');
    await query('İ',1);
    assert.equal(await page.locator('mark.search-hit').textContent(),'İ');
    await query('emoji🐈',1);
    assert.equal(await page.locator('mark.search-hit').textContent(),'emoji🐈');
    await query('城市规划',2);
    await query('&',1);
    assert.equal(await page.locator('mark.search-hit').textContent(),'&');
    await query('<svg',1);
    assert.equal(await page.locator('.conv-text svg').count(),0);
    assert.equal(await page.evaluate(()=>window.__unsafe),undefined);
    await query('onlysummarytoken',1);
    assert.equal(await page.locator('.search-summary mark').textContent(),'onlysummarytoken');
    await query('',0);
    assert.equal(await page.locator('.search-summary').count(),0);
    await query('**',0);
    await page.waitForFunction(()=>document.querySelector('.search-match-count')?.textContent.includes('原始内容里'));
    assert.equal(await page.locator('.search-match-buttons button:disabled').count(),2);
    await query('missing-token',0);
    await page.waitForFunction(()=>document.querySelectorAll('.t-item').length===0);
    assert.equal(await page.locator('.search-match-count').textContent(),'当前对话中没有可定位的匹配。');
    await page.evaluate(()=>window.__slowMissing=true);
    await page.locator('#search').fill('missing-token');
    await page.waitForTimeout(80);
    await query('needle',5);
    await page.waitForTimeout(300);
    assert.equal(await page.locator('.t-item').count(),1);

    await query('needle',5);
    await page.getByRole('button',{name:'下一处',exact:true}).click();
    await page.locator('#app a.att').click();
    await page.waitForSelector('#app .back');
    await page.locator('#app .back').click();
    await page.waitForFunction(()=>document.querySelector('.search-match-count')?.textContent==='匹配 2 / 5');
    await query('',0);
    await page.evaluate(()=>{window.__detailDelay=200;location.hash='about';});
    await page.waitForSelector('.panel');
    await page.evaluate(()=>{location.hash='c/main';});
    await page.waitForTimeout(25);
    await page.evaluate(()=>{location.hash='c/other';});
    await page.waitForFunction(()=>document.querySelector('.conv-title')?.textContent==='Other title');
    await page.waitForTimeout(250);
    assert.equal(await page.locator('.conv-title').textContent(),'Other title');
    await page.evaluate(()=>{window.__detailDelay=0;location.hash='c/main';});
    await page.waitForFunction(()=>document.querySelector('.conv-title')?.textContent==='Synthetic title');
    await query('needle',5);
    await page.screenshot({path:path.join(out,'search-zh.png')});
    await page.evaluate(()=>{i18nSetLang('en');location.hash='about';});
    await page.waitForSelector('.panel');
    await page.evaluate(()=>location.hash='c/main');
    await page.waitForFunction(()=>document.querySelector('.search-match-count')?.textContent.startsWith('Match '));
    assert.equal(await page.getByRole('button',{name:'Next',exact:true}).count(),1);
    await page.setViewportSize({width:600,height:700});
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1));
    assert.ok(await page.evaluate(()=>document.querySelector('.search-nav').getBoundingClientRect().left > document.querySelector('#btn-expand').getBoundingClientRect().right));
    await page.screenshot({path:path.join(out,'search-narrow-en.png')});
    assert.deepEqual(await page.evaluate(()=>window.__fixture),[main,other]);
    assert.deepEqual(errors,[]);assert.equal(outbound,0);
    fs.writeFileSync(path.join(out,'browser-summary.json'),JSON.stringify({pass:true,http_requests:outbound,
      scenarios:['highlight','detached-mark race','bad-style control','first scroll','navigation','thought','clear','inline Markdown','literal punctuation','Unicode','CJK','HTML safety','summary','raw-only','no match','attachment return','stale search','stale detail','English','narrow','archive unchanged']},null,2));
    console.log('Search highlighting, navigation, Markdown preservation and route regressions: PASS');
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});

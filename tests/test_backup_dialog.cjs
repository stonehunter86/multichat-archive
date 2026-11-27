// Optional browser checks. Requires Playwright and a locally installed Chromium/Edge.
// The real application HTML/JS is loaded, but the Python bridge is a synthetic stub.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { chromium } = require('playwright');
const out = process.env.MCA_TEST_OUTPUT || path.resolve(__dirname, '../../测试输出/当前运行/test_backup_dialog');
const fixture = {
  needs_download: true, selected: 0,
  choices: [{name:'manifest-fixture.json', folder:'C:\\Synthetic Backup', created_at:'2026-10-17'},
            {name:'manifest-second.json', folder:'C:\\Second Batch', created_at:'2026-10-16'}],
  batch: {manifest:'manifest-fixture.json', folder:'C:\\Synthetic Backup', running:false,
    current:'', bytes_received:0, complete:false, error:'',
    files:[{name:'conversations-000.zip', state:'missing', url:'https://claude.ai/fixture/one?token=FICTIONAL'},
           {name:'projects-000.zip', state:'missing', url:'https://claude.ai/fixture/two?token=FICTIONAL'},
           {name:'memories-000.zip', state:'missing', url:'https://claude.ai/fixture/three?token=FICTIONAL'},
           {name:'light_metadata-000.zip', state:'missing', url:'https://claude.ai/fixture/four?token=FICTIONAL'},
           {name:'feedback-000.zip', state:'missing', url:'https://claude.ai/fixture/five?token=FICTIONAL'}]}
};
(async()=>{
  fs.mkdirSync(out, {recursive:true});
  const browser = await chromium.launch({headless:true,
    ...(process.env.MCA_BROWSER_EXE ? {executablePath:process.env.MCA_BROWSER_EXE} : {}),
    args:['--disable-background-networking','--disable-component-update','--no-first-run']});
  try {
    const page = await browser.newPage({viewport:{width:1280,height:1100}});
    const errors=[]; let outbound=0;
    page.on('pageerror', e=>errors.push(e.message));
    await page.route(/^https?:/, async r=>{outbound++; await r.abort();});
    await page.addInitScript(initial=>{
      window.__fixture=initial; window.__calls=[]; window.__copied=[];
      window.__manualComplete=false;
      Object.defineProperty(navigator,'clipboard',{value:{writeText:async text=>{window.__copied.push(text);}},configurable:true});
      window.pywebview={api:{
        scan_and_merge:async()=>structuredClone(window.__fixture),
        backup_select:async index=>{window.__calls.push('select'); const r=structuredClone(window.__fixture); r.selected=index; return r;},
        backup_choose_target:async()=>{window.__calls.push('target'); return {cancelled:true};},
        backup_open_folder:async()=>{window.__calls.push('open'); return {ok:true};},
        backup_start:async()=>{window.__calls.push('start'); const r=structuredClone(window.__fixture);
          r.batch.running=true; r.batch.current='conversations-000.zip'; return r;},
        backup_poll:async()=>{window.__calls.push('poll'); const r=structuredClone(window.__fixture);
          if (window.__autoOutcome==='success'){r.batch.complete=true; r.batch.files.forEach(f=>f.state='ready');}
          else {r.batch.error='requestFailed'; r.batch.files[0].state='attempted';} return r;},
        backup_refresh:async()=>{window.__calls.push('refresh'); const r=structuredClone(window.__fixture);
          if(window.__manualComplete){r.batch.complete=true; r.batch.files.forEach(f=>f.state='ready');} return r;},
        backup_stop:async()=>{window.__calls.push('stop'); return {ok:true};},
        backup_check_and_import:async()=>{window.__calls.push('check'); if(window.__diagnosticError)return {error_code:'unknownBlocks',diagnostic_report:{state:'saved',saved:true,report_id:'synthetic-report'}}; if(window.__checkError)return {error_code:'unknownBlocks',detail:'synthetic×1'}; return window.__manualComplete
          ? {added:1,updated:0,skipped:0,total:1,ignored_blocks:{},import_report:[]}
          : structuredClone(window.__fixture);},
        get_conversations:async()=>[],
        get_settings:async()=>({theme:'warm',fontsize:'medium',lang:'zh',vault_name:'Synthetic'}),
        ensure_vault:async()=>({ok:true})
      }};
    },fixture);
    await page.goto(pathToFileURL(path.resolve(__dirname,'../v2/web/index.html')).href);
    await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));
    await page.locator('#btn-merge').click();
    const dialog=page.locator('#backup-dialog');
    assert.equal(await dialog.isVisible(),true);
    assert.equal(await dialog.locator('[value="manual"]').isChecked(),true);
    assert.equal(await dialog.locator('#backup-start').count(),0);
    assert.equal(await dialog.locator('tbody tr').count(),5);
    assert.equal(await dialog.locator('legend').textContent(),'下载方式');
    assert.equal(await dialog.locator('#backup-later').count(),0);
    assert.equal(await dialog.locator('#backup-import').isDisabled(),true);
    assert.deepEqual(await page.evaluate(()=>window.__calls),[]);
    assert.equal(await dialog.locator('a').count(),0); // URLs never become navigable links.
    await dialog.locator('[data-copy="0"]').click();
    await page.waitForFunction(()=>window.__copied.length===1);
    assert.equal((await page.evaluate(()=>window.__copied))[0],fixture.batch.files[0].url);
    await dialog.locator('#backup-change').click();
    await page.waitForFunction(()=>document.querySelector('#backup-change').disabled===false);
    await page.screenshot({path:path.join(out,'download-manual-zh.png')});
    await page.evaluate(()=>i18nSetLang('en'));
    await dialog.locator('[value="auto"]').check();
    await dialog.locator('[value="manual"]').check();
    await page.screenshot({path:path.join(out,'download-manual-en.png')});
    assert.equal(await dialog.locator('[value="manual"]').isChecked(),true);
    await dialog.locator('[value="auto"]').check();
    await dialog.locator('#backup-start').click();
    await page.waitForFunction(()=>document.querySelector('[value="manual"]').checked &&
      document.querySelector('#backup-message').textContent.includes('Download failed'));
    const calls=await page.evaluate(()=>window.__calls);
    assert.equal(calls.filter(c=>c==='start').length,1);
    assert.equal(calls.filter(c=>c==='poll').length,1);
    assert.equal(await dialog.locator('[data-copy="0"]').isEnabled(),true);
    await page.screenshot({path:path.join(out,'download-failure-en.png')});
    await dialog.locator('#backup-refresh').click();
    await page.waitForFunction(()=>document.querySelector('#backup-message').textContent.includes('Files are missing'));
    assert.equal((await page.evaluate(()=>window.__calls)).filter(c=>c==='check').length,0);
    await page.evaluate(()=>window.__manualComplete=true);
    await dialog.locator('#backup-refresh').click();
    await page.waitForFunction(()=>document.querySelector('#backup-import').disabled===false);
    assert.equal((await page.evaluate(()=>window.__calls)).filter(c=>c==='check').length,0);
    await page.evaluate(()=>window.__checkError=true);
    await dialog.locator('#backup-import').click();
    await page.waitForFunction(()=>document.querySelector('#backup-message').textContent.includes('synthetic×1'));
    await page.evaluate(()=>window.__checkError=false);
    await page.evaluate(()=>window.__manualComplete=true);
    await dialog.locator('#backup-import').click();
    await page.waitForFunction(()=>!document.querySelector('#backup-dialog').open);
    assert.ok((await page.locator('#statusbar-msg').textContent()).includes('Merged:'));
    await page.evaluate(()=>window.__autoOutcome='success');
    await page.locator('#btn-merge').click();
    await dialog.locator('[value="auto"]').check();
    const importsBeforeAuto=(await page.evaluate(()=>window.__calls)).filter(c=>c==='check').length;
    await dialog.locator('#backup-start').click();
    await page.waitForFunction(()=>document.querySelector('#backup-import').disabled===false);
    assert.equal(await dialog.isVisible(),true);
    assert.equal((await page.evaluate(()=>window.__calls)).filter(c=>c==='check').length,importsBeforeAuto);
    await dialog.locator('#backup-import').click();
    await page.waitForFunction(()=>!document.querySelector('#backup-dialog').open);
    assert.equal((await page.evaluate(()=>window.__calls)).filter(c=>c==='start').length,2);
    await page.evaluate(()=>i18nSetLang('zh'));
    await page.locator('#btn-merge').click();
    await page.setViewportSize({width:700,height:900});
    const box=await dialog.boundingBox();
    assert.ok(box.x>=0 && box.x+box.width<=700);
    await page.screenshot({path:path.join(out,'download-manual-narrow.png')});
    await dialog.locator('#backup-close').click();assert.equal(await dialog.isVisible(),false);
    await page.locator('#btn-merge').click();
    await dialog.locator('#backup-refresh').click();
    await page.waitForFunction(()=>document.querySelector('#backup-import').disabled===false);
    await page.evaluate(()=>window.__diagnosticError=true);
    await dialog.locator('#backup-import').click();
    await page.waitForFunction(()=>!document.querySelector('#backup-dialog').open);
    await page.waitForSelector('.diagnostic-notice.saved');
    assert.equal(await page.locator('.diagnostic-notice').textContent(),'诊断报告已生成，在设置-诊断中查看');
    assert.equal(await dialog.isVisible(),false);
    assert.equal(outbound,0);
    assert.deepEqual(errors,[]);
    assert.deepEqual(await page.evaluate(()=>window.__t_missing),[]);
    const summary={manualDefault:true,noNetworkOnDisplay:true,copy:true,cancelFolder:true,
      failureReturnsToManual:true,noAutomaticRetry:true,fiveFiles:true,refreshDoesNotImport:true,
      importRequiresExplicitClick:true,manualCompletionImports:true,autoCompletionWaitsForImport:true,
      narrowLayout:true,diagnosticFailureReturnsHome:true,zhEnMissingKeys:0,pageErrors:0};
    fs.writeFileSync(path.join(out,'browser-summary.json'),JSON.stringify(summary,null,2));
    console.log('Backup dialog browser checks: PASS');
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});

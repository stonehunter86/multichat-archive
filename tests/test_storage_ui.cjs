// Real history/storage bridge, isolated synthetic vault and registration only.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {spawn} = require('node:child_process');
const {chromium} = require('playwright');
const out = process.env.MCA_TEST_OUTPUT;
if (!out || !process.env.MCA_PYTHON) throw Error('Isolated output/runtime required');
(async () => {
  fs.mkdirSync(out,{recursive:true});
  const root = fs.mkdtempSync(path.join(out,'synthetic-'));
  const code = String.raw`
import hashlib,json,sys
from pathlib import Path
sys.path[:0]=[sys.argv[1],sys.argv[2]]
import test_import as f,core,catalog,backup_manager as manager,backup_codec,vault_registry
base=Path(sys.argv[3]);source=base/'source';source.mkdir()
case=f.ImportTests();case.root=source;case.src=source/'input';case.src.mkdir()
api,_=case.api();disk=api._library.__globals__['DATA_JSON']
api._vault_registry=vault_registry.Registry(base/'registry')
dest=base/'destinations';dest.mkdir();api._pick_dir=lambda title:str(dest)
lib,account=catalog.create_account(core.Archive(),'gpt','Synthetic')
lib.append(dict(uuid='ui',source='gpt',account_id=account['id'],name='Original',messages=[]))
core.save_library(lib,disk);manager.set_keep(disk,0)
for n in range(4):
 lib[0]['name']='Managed '+str(n);core.save_library(lib,disk,reason='import')
for n in range(25):
 lib[0]['name']='Legacy '+str(n)
 raw=json.dumps(dict(schema_version=2,catalog=lib.catalog,conversations=lib)).encode()
 digest=hashlib.sha256(raw).hexdigest()
 (disk.parent/'backups'/('data-'+digest+'.json')).write_bytes(raw)
(disk.parent/'backups'/('data-'+'a'*64+'.json')).write_bytes(b'broken')
(disk.parent/'backups'/'unrelated.txt').write_bytes(b'keep')
for line in sys.stdin:
 try:
  req=json.loads(line);method=req['method']
  if method=='_inspect':
   state=manager._load(disk)
   result=dict(primary=hashlib.sha256(disk.read_bytes()).hexdigest(),policy=hashlib.sha256((disk.parent/manager.STATE).read_bytes()).hexdigest(),managed=state['managed'],current=api._context_id)
  else:result=api.vault_request(api._context_id,method,req.get('args',[]))
  print(json.dumps(dict(id=req['id'],result=result)),flush=True)
 except Exception as error:print(json.dumps(dict(id=req['id'],error=str(error))),flush=True)
`;
  const child = spawn(process.env.MCA_PYTHON,['-X','utf8','-u','-B','-c',code,path.resolve('v2'),path.resolve('tests'),root]);
  let seq = 0, buffer = '', stderr = '';
  const pending = new Map();
  child.stdout.setEncoding('utf8');
  child.stderr.on('data',s => stderr += s);
  child.stdout.on('data',s => {
    buffer += s;
    let i;
    while ((i=buffer.indexOf('\n')) >= 0) {
      const r = JSON.parse(buffer.slice(0,i));
      buffer = buffer.slice(i+1);
      const p = pending.get(r.id);
      pending.delete(r.id);
      r.error ? p.reject(Error(r.error)) : p.resolve(r.result);
    }
  });
  function rpc(method,args=[]) {
    return new Promise((resolve,reject) => {
      const id = ++seq;
      pending.set(id,{resolve,reject});
      child.stdin.write(JSON.stringify({id,method,args})+'\n');
    });
  }
  const browser = await chromium.launch({headless:true,executablePath:process.env.MCA_BROWSER_EXE});
  try {
    const page = await browser.newPage({viewport:{width:1150,height:900}});
    const errors = [];
    page.on('pageerror',error => errors.push(error.message));
    let outbound = 0;
    await page.route(/^https?:/,route => {outbound++; return route.abort();});
    await page.exposeFunction('__storageApi',rpc);
    await page.setContent('<!doctype html><html><head><meta charset="utf-8"></head><body></body></html>');
    await page.addStyleTag({path:path.resolve('v2/web/style.css')});
    for (const file of ['i18n.js','backup-manager.js','storage-manager.js','settings.js']) {
      await page.addScriptTag({path:path.resolve('v2/web',file)});
    }
    await page.evaluate(() => {
      const api = {};
      for (const method of ['start_history_preview','get_history_preview','cancel_history_preview','start_storage_scan','get_storage_scan','open_storage_folder','open_storage_export','get_backup_management','get_history_details','preview_history_conversion','confirm_history_conversion','get_history_conversion','cancel_history_conversion','preview_history_restore','confirm_history_restore','open_restored_history','set_backup_retention','protect_backup','preview_backup_cleanup','confirm_backup_cleanup']) {
        api[method] = (...args) => window.__storageApi(method,args);
      }
      window.pywebview = {api};
      window.__prefs = {lang:'zh',theme:'warm',fontsize:'medium'};
      window.__settings = SettingsUI.create({t:window.t,esc:s => String(s).replace(/[&<>"']/g,c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),values:() => window.__prefs,active:() => {},change:(k,v) => {window.__prefs[k]=v;window.i18nSetLang(window.__prefs.lang);window.__settings.refresh();}});
      window.__settings.open();
    });
    await page.locator('[data-settings-tab=storage]').click();
    await page.waitForSelector('.storage-category');
    await page.waitForFunction(() => !document.querySelector('[data-history-convert]').disabled);
    const before = await rpc('_inspect');
    await page.locator('.backup-points summary').click();
    assert.equal(await page.locator('.backup-point').count(),30);
    assert.ok((await page.locator('.backup-points-list').innerText()).includes('未知'));
    const bad = page.locator('[data-history-detail="'+'a'.repeat(64)+'"]');
    await bad.click();
    await page.waitForFunction(() => [...document.querySelectorAll('.history-validation')].some(n => n.textContent.includes('无法读取')));
    await page.locator('[data-history-convert]').click();
    await page.waitForSelector('[data-history-conversion-confirm]');
    assert.ok((await page.locator('.history-conversion-preview textarea').inputValue()).includes('unrelated.txt'));
    assert.deepEqual(await rpc('_inspect'),before,'Preview cannot change archive or policy');
    await page.locator('.history-conversion-preview button').click();
    await page.waitForFunction(() => document.querySelector('.backup-management-message').textContent.includes('已压缩'),null,{timeout:30000});
    await page.waitForFunction(() => !document.querySelector('[data-history-convert]').disabled);
    assert.deepEqual(await rpc('_inspect'),before,'Conversion cannot prune or change archive/policy');
    const id = before.managed.at(-1);
    await page.locator('[data-history-detail="'+id+'"]').click();
    const row = page.locator('.backup-point').filter({has:page.locator('[data-history-detail="'+id+'"]')});
    await row.getByRole('button',{name:'预览还原为新仓库',exact:true}).click();
    await row.locator('[data-history-name]').fill('Independent Restore');
    await row.locator('[data-history-restore-confirm]').click();
    await page.waitForFunction(() => document.querySelector('.history-restore-result')?.textContent.includes('新仓库已建立'));
    assert.deepEqual(await rpc('_inspect'),before,'Restore must not switch or alter current archive/history policy');
    assert.equal(await row.getByRole('button',{name:'是否立即打开新仓库？点击打开'}).count(),1);
    for (const lang of ['zh','en']) {
      for (const theme of ['warm','coolgray','celadon','almond','mistblue','mauve']) {
        await page.evaluate(({lang,theme}) => {window.__prefs.lang=lang;window.__prefs.theme=theme;document.documentElement.dataset.theme=theme;window.i18nSetLang(lang);window.__settings.refresh();},{lang,theme});
        await page.setViewportSize({width:480,height:900});
        await page.waitForSelector('.storage-category');
        assert.ok(await page.locator('.settings-dialog').evaluate(n => n.scrollWidth<=n.clientWidth+1));
        await page.locator('.backup-points summary').click();
        assert.ok(await page.locator('.settings-dialog').evaluate(n => n.scrollWidth<=n.clientWidth+1));
        const text = await page.locator('.settings-body').innerText();
        assert.ok(!/内部历史副本|快照|保护点|恢复点|普通副本|snapshots?|recovery points?|protection points?/i.test(text));
        if (theme==='warm') await page.screenshot({path:path.join(out,'storage-'+lang+'-480.png')});
      }
    }
    await page.evaluate(() => {
      window.pywebview.api.get_storage_scan=() => new Promise(resolve => window.__lateStorage=resolve);
      window.__settings.refresh();
    });
    await page.waitForFunction(() => typeof window.__lateStorage==='function');
    await page.locator('[data-settings-tab=appearance]').click();
    await page.evaluate(() => window.__lateStorage({state:'complete',result:{bytes:999}}));
    assert.equal(await page.locator('.storage-management').count(),0);
    assert.deepEqual(errors,[]);
    assert.deepEqual(await page.evaluate(() => window.__t_missing),[]);
    assert.equal(outbound,0);
    assert.equal(stderr,'');
    fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify({ok:true,realApi:true,conversion25:true,corruptAndUnrelatedSkipped:true,restoreIndependent:true,primaryAndPolicyUnchanged:true,languages:2,themes:6,narrow:480,lateResponseDiscarded:true},null,2));
  } finally {
    await browser.close();
    child.stdin.end();
  }
})().catch(error => {console.error(error);process.exitCode=1;});

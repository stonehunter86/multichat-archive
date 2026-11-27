// Real settings components and actual API over local stdio; synthetic snapshots only.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {spawn}=require('node:child_process'),{chromium}=require('playwright');
const out=process.env.MCA_TEST_OUTPUT,python=process.env.MCA_PYTHON;if(!out||!python)throw Error('Isolated runtime required');
(async()=>{
 fs.mkdirSync(out,{recursive:true});const root=fs.mkdtempSync(path.join(out,'synthetic-'));
 const code=String.raw`
import hashlib,json,sys
from pathlib import Path
sys.path[:0]=[sys.argv[1],sys.argv[2]]
import test_import as f,core,backup_manager as m
case=f.ImportTests();case.root=Path(sys.argv[3]);case.src=case.root/'input';case.src.mkdir()
api,_=case.api();disk=api._library.__globals__['DATA_JSON'];core.save_library(core.Archive(),disk)
m.set_keep(disk,0)
for n in range(8):core.save_library(core.Archive([dict(uuid='ui',source='claude',name=str(n),messages=[])]),disk)
m.set_keep(disk,5)
for n in range(3):
 b=json.dumps(dict(schema_version=1,conversations=[dict(uuid='legacy'+str(n),source='claude',messages=[])])).encode()
 (disk.parent/'backups'/('data-'+hashlib.sha256(b).hexdigest()+'.json')).write_bytes(b)
for line in sys.stdin:
 try:
  req=json.loads(line)
  if req['method']=='_inspect':result=dict(primary=hashlib.sha256(disk.read_bytes()).hexdigest(),count=m.status(disk)['count'])
  else:result=api.vault_request(api._context_id,req['method'],req.get('args',[]))
  print(json.dumps(dict(id=req['id'],result=result)),flush=True)
 except Exception as e:print(json.dumps(dict(id=req['id'],error=str(e))),flush=True)
`;
 const child=spawn(python,['-X','utf8','-u','-B','-c',code,path.resolve('v2'),path.resolve('tests'),root],{stdio:['pipe','pipe','pipe']});
 child.stdout.setEncoding('utf8');let seq=0,buffer='',stderr='';const pending=new Map();
 child.stderr.on('data',s=>stderr+=s);
 child.stdout.on('data',s=>{buffer+=s;let i;while((i=buffer.indexOf('\n'))>=0){const r=JSON.parse(buffer.slice(0,i));buffer=buffer.slice(i+1);const p=pending.get(r.id);pending.delete(r.id);r.error?p.reject(Error(r.error)):p.resolve(r.result);}});
 function rpc(method,args=[]){return new Promise((resolve,reject)=>{const id=++seq;pending.set(id,{resolve,reject});child.stdin.write(JSON.stringify({id,method,args})+'\n');});}
 const browser=await chromium.launch({headless:true,executablePath:process.env.MCA_BROWSER_EXE});
 try{
  const page=await browser.newPage({viewport:{width:1150,height:900}}),errors=[];let outbound=0;
  page.on('pageerror',e=>errors.push(e.message));await page.route(/^https?:/,r=>{outbound++;return r.abort();});
  await page.exposeFunction('__backupApi',rpc);
  await page.setContent('<!doctype html><html><head><meta charset="utf-8"></head><body></body></html>');
  await page.addStyleTag({path:path.resolve('v2/web/style.css')});
  for(const file of ['i18n.js','backup-manager.js','storage-manager.js','settings.js'])await page.addScriptTag({path:path.resolve('v2/web',file)});
  await page.evaluate(()=>{
   const api={};for(const m of ['start_history_preview','get_history_preview','cancel_history_preview','get_backup_usage','get_backup_management','set_backup_retention','protect_backup','preview_backup_cleanup','confirm_backup_cleanup'])api[m]=(...a)=>window.__backupApi(m,a);
   window.pywebview={api};window.__prefs={lang:'zh',theme:'warm',fontsize:'medium'};
   window.__settings=SettingsUI.create({t:window.t,esc:s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])),values:()=>window.__prefs,active:()=>{},change:(k,v)=>{window.__prefs[k]=v;window.i18nSetLang(window.__prefs.lang);window.__settings.refresh();}});
   window.__settings.open();
  });
  async function ready(){await page.waitForFunction(()=>document.querySelector('[data-backup=keep]')?.value==='5'&&!document.querySelector('[data-backup=preview]').disabled);}
  await page.locator('[data-settings-tab=storage]').click();
  await ready();await page.locator('.backup-points summary').click();const before=await rpc('_inspect');assert.equal(before.count,11);
  await page.locator('[data-backup=preview]').click();await page.waitForSelector('[data-backup=confirm]');
  assert.equal((await rpc('_inspect')).count,11,'Preview must not delete snapshots');
  await page.locator('[data-backup=confirm]').click();await ready();await page.waitForFunction(()=>document.querySelector('.backup-management-message').textContent.includes('2'));
  const after=await rpc('_inspect');assert.equal(after.count,9);assert.equal(after.primary,before.primary);
  assert.equal(await page.locator('[data-upgrade=true]').isDisabled(),true);
  const pin=page.locator('[data-pin][data-upgrade=false]').first();await pin.click();await ready();
  assert.ok((await rpc('get_backup_management')).protected>=2);
  await page.locator('[data-backup=legacy]').check();await page.locator('[data-backup=preview]').click();await page.waitForSelector('[data-backup=confirm]');
  await rpc('set_backup_retention',[20]);const state=await rpc('_inspect');
  await page.locator('[data-backup=confirm]').click();await page.waitForFunction(()=>document.querySelector('.backup-management-message').textContent.includes('重新预览'));
  assert.deepEqual(await rpc('_inspect'),state,'Expired confirmation must not delete');
  await page.locator('[data-backup=keep]').selectOption('5');await ready();
  for(const lang of ['zh','en']){
   await page.locator('[data-settings-tab=general]').click();await page.locator('[data-k=lang][data-v='+lang+']').click();await page.locator('[data-settings-tab=storage]').click();await ready();
   await page.setViewportSize({width:480,height:900});
   assert.ok(await page.locator('.settings-dialog').evaluate(n=>n.scrollWidth<=n.clientWidth+1));
   await page.screenshot({path:path.join(out,'backup-manager-'+lang+'-480.png')});
  }
  await page.evaluate(()=>{window.__getManagement=window.pywebview.api.get_backup_management;window.pywebview.api.get_backup_management=()=>new Promise(resolve=>window.__late=resolve);window.__settings.refresh();});
  await page.waitForFunction(()=>typeof window.__late==='function');await page.locator('[data-settings-tab=appearance]').click();
  await page.evaluate(()=>window.__late({keep:5,count:999,protected:0,legacy:0,rows:[],skipped:0,warning:false,more:0}));
  assert.equal(await page.locator('.backup-management').count(),0);
  assert.deepEqual(errors,[]);assert.equal(outbound,0);assert.equal(stderr,'');assert.deepEqual(await page.evaluate(()=>window.__t_missing),[]);
  fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify({ok:true,realApi:true,previewNoDelete:true,confirmedCleanup:true,primaryUnchanged:true,protectedUpgrade:true,userProtection:true,expiredPlanNoDelete:true,languages:2,lateResponseDiscarded:true,errors,outbound},null,2));
 }finally{await browser.close();child.stdin.end();}
})().catch(e=>{console.error(e);process.exitCode=1;});

// Actual app API and actual startup frontend, with isolated synthetic configuration.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {spawn}=require('node:child_process'),{pathToFileURL}=require('node:url'),{chromium}=require('playwright');
const repo=path.resolve(__dirname,'..'),out=process.env.MCA_TEST_OUTPUT||path.resolve(repo,'../测试输出/当前运行/test_vault_startup_ui');
const code=String.raw`
import sys,os,json,types,hashlib
from pathlib import Path
from unittest.mock import Mock
sys.path.insert(0,sys.argv[1]);base=Path(sys.argv[2]);home=base/'user';os.environ['MCA_CONFIG_HOME']=str(home)
sys.modules['webview']=types.SimpleNamespace()
import app,core,catalog,vault_registry as vr
app.APP_DIR=base/'application';app.CONFIG_JSON=base/'old-config.json';app.LEGACY_SETTINGS_JSON=base/'old-settings.json'
api=app.Api();api._window=Mock();chosen=None;api._pick_dir=lambda _:chosen
existing=base/'Existing vault'
if not existing.exists():
 vr.create(base,existing.name)
 lib,account=catalog.create_account(core.Archive(),'grok','1')
 lib.append(dict(uuid='startup-synthetic',source='grok',account_id=account['id'],name='Synthetic existing conversation',created_at='2026-10-20T00:00:00Z',messages=[]))
 core.save_library(lib,existing/'library/data.json')
 (existing/'library/attachments').mkdir();(existing/'library/attachments/note.txt').write_bytes(b'synthetic original bytes')
 (existing/'operations').mkdir();(existing/'operations/2026-10.md').write_bytes(b'# Existing synthetic record')
invalid=base/'Invalid folder';invalid.mkdir(exist_ok=True)
def snapshot(p):return {str(f.relative_to(p)):hashlib.sha256(f.read_bytes()).hexdigest() for f in p.rglob('*') if f.is_file()}
for line in sys.stdin:
 try:
  q=json.loads(line);method=q['method'];args=q.get('args',[])
  if method=='_pick':chosen=None if args[0] is None else base/args[0];result=True
  elif method=='_state':result=dict(root=str(app.ROOT) if app.ROOT else None,existing=snapshot(existing),invalid=snapshot(invalid),registry=api._registry().snapshot(),exited=api._window.destroy.called)
  elif method=='_language':
   home.mkdir(exist_ok=True);(home/'settings.json').write_text(json.dumps(dict(lang=args[0],theme='warm',fontsize='medium')));result=True
  elif method=='_corrupt':
   home.mkdir(exist_ok=True);(home/'vaults.json').write_bytes(b'{synthetic damaged registration');result=True
  else:result=getattr(api,method)(*args)
  print(json.dumps(dict(id=q['id'],result=result)),flush=True)
 except Exception as error:print(json.dumps(dict(id=q['id'],error=str(error))),flush=True)
api._close_vault()
`;
(async()=>{
 fs.mkdirSync(out,{recursive:true});const fixture=fs.mkdtempSync(path.join(out,'synthetic-'));
 const browser=await chromium.launch({headless:true,executablePath:process.env.MCA_BROWSER_EXE,args:['--disable-background-networking','--no-first-run']});
 const errors=[],requests=[],checks=[];
 function backend(){
  const child=spawn(process.env.MCA_PYTHON,['-X','utf8','-B','-u','-c',code,path.join(repo,'v2'),fixture],{stdio:['pipe','pipe','pipe']});
  let buffer='',seq=0,stderr='',dead=false;const pending=new Map();
  child.stdout.setEncoding('utf8');child.stderr.on('data',s=>stderr+=s);
  child.stdout.on('data',s=>{buffer+=s;let i;while((i=buffer.indexOf('\n'))>=0){const r=JSON.parse(buffer.slice(0,i));buffer=buffer.slice(i+1);const p=pending.get(r.id);if(p){pending.delete(r.id);r.error?p.reject(Error(r.error)):p.resolve(r.result);}}});
  child.on('exit',()=>{dead=true;for(const p of pending.values())p.reject(Error(stderr||'Fixture exited'));pending.clear();});
  const rpc=(method,args=[])=>new Promise((resolve,reject)=>{if(dead)return reject(Error(stderr||'Fixture exited'));const id=++seq;pending.set(id,{resolve,reject});child.stdin.write(JSON.stringify({id,method,args})+'\n');});
  return {rpc,close:()=>new Promise(resolve=>{child.once('exit',resolve);child.stdin.end();})};
 }
 async function pageFor(server,viewport={width:1150,height:850}){
  const page=await browser.newPage({viewport});page.on('pageerror',e=>errors.push(e.message));
  await page.route(/^https?:/,async r=>{requests.push(r.request().url());await r.abort();});
  await page.exposeFunction('__api',server.rpc);
  await page.addInitScript(()=>{
   window.__dataReads=0;window.__apiCalls=[];const api=new Proxy({}, {get:(_,method)=>(...args)=>{
    window.__apiCalls.push(method);if(['get_conversations','get_catalog','get_sidebar'].includes(method))window.__dataReads++;
    return window.__api(method,args);
   }});window.pywebview={api};
   window.addEventListener('DOMContentLoaded',()=>window.dispatchEvent(new Event('pywebviewready')));
  });
  await page.goto(pathToFileURL(path.join(repo,'v2/web/index.html')).href);return page;
 }
 let server;
 try{
  server=backend();let before=(await server.rpc('_state')).existing;
  let page=await pageFor(server);await page.locator('.vault-manager').waitFor();
  assert.match(await page.locator('.vault-legacy-note').innerText(), /请勿再用 1\.3\.x 打开.*丢失账号和项目目录/);
  for(let i=0;i<9;i++)await page.keyboard.press('Tab');
  assert.equal(await page.evaluate(()=>document.querySelector('.vault-manager').contains(document.activeElement)),true);
  assert.equal(await page.evaluate(()=>window.__dataReads),0);
  await server.rpc('_pick',[null]);await page.locator('[data-vault-open]').click();
  await page.waitForFunction(()=>!document.querySelector('[data-vault-open]').disabled);
  assert.equal((await server.rpc('_state')).root,null);assert.equal(await page.evaluate(()=>window.__dataReads),0);
  await server.rpc('_pick',['Invalid folder']);await page.locator('[data-vault-open]').click();
  await page.waitForFunction(()=>document.querySelector('.vault-error').textContent.length>0);
  assert.deepEqual((await server.rpc('_state')).invalid,{});
  await server.rpc('_pick',['Existing vault']);await page.locator('[data-vault-open]').click();
  await page.waitForFunction(()=>!document.querySelector('.vault-manager') && document.querySelector('#btn-merge') && !document.querySelector('#btn-merge').disabled);
  await page.locator('[data-key="s|grok"] > .t-head').click();
  await page.locator('[data-key="grok|2026-10"] > .t-head').click();
  await page.getByText('Synthetic existing conversation',{exact:true}).first().waitFor();
  let state=await server.rpc('_state');assert.deepEqual(state.existing,before);assert.equal(state.registry.vaults.length,1);
  const identity=state.registry.current;checks.push('cancel, invalid folder, read-only existing vault, data guard');
  await page.screenshot({path:path.join(out,'existing-opened.png'),fullPage:true});await page.close();await server.close();
  server=backend();page=await pageFor(server);
  await page.waitForFunction(()=>document.querySelector('#btn-merge') && !document.querySelector('#btn-merge').disabled);
  assert.equal(await page.locator('.vault-manager').count(),0);state=await server.rpc('_state');assert.equal(state.registry.current,identity);assert.deepEqual(state.existing,before);
  checks.push('fresh process resumes shared identity and entire tree');await page.close();await server.close();
  server=backend();await server.rpc('_language',['en']);await server.rpc('_corrupt');page=await pageFor(server,{width:480,height:780});
  await page.locator('[data-vault-recover]').waitFor({state:'visible'});
  assert.match(await page.locator('.vault-legacy-note').innerText(), /do not open it in 1\.3\.x.*remove the account and project catalog/);
  assert.equal(await page.evaluate(()=>window.__dataReads),0);
  assert.match(await page.locator('.vault-error').innerText(),/vault list could not be read/i);
  assert.doesNotMatch(await page.locator('.vault-error').innerText(),/backed up/i);
  await page.screenshot({path:path.join(out,'damaged-registration-en-480.png'),fullPage:true});
  page.once('dialog',dialog=>dialog.dismiss());await page.locator('[data-vault-recover]').click();
  assert.equal(fs.readFileSync(path.join(fixture,'user/vaults.json'),'utf8'),'{synthetic damaged registration');
  page.once('dialog',dialog=>dialog.accept());await page.locator('[data-vault-recover]').click();
  await page.waitForFunction(()=>document.querySelector('.vault-manager').getAttribute('aria-busy')==='false' && document.querySelector('[data-vault-recover]').hidden);
  assert.match(await page.locator('.vault-error').innerText(),/was backed up/,'Recovery notice remains after the registry refresh completes');
  assert.equal(fs.readdirSync(path.join(fixture,'user')).filter(n=>n.startsWith('vaults.damaged-')).length,1);
  await server.rpc('_pick',[null]);await page.locator('[data-vault-create]').click();
  await page.locator('.vault-create-dialog button[type="submit"]').click();
  await page.waitForFunction(()=>!document.querySelector('.vault-create-dialog button[type="submit"]').disabled);
  assert.equal(await page.locator('.vault-create-dialog input').inputValue(),'Multichat Vault');
  assert.equal(fs.existsSync(path.join(fixture,'Multichat Vault')),false);
  await server.rpc('_pick',['']);await page.locator('.vault-create-dialog input').fill('Existing vault');
  await page.locator('.vault-create-dialog button[type="submit"]').click();
  await page.waitForFunction(()=>document.querySelector('.vault-create-dialog [role="alert"]').textContent.length>0);
  assert.deepEqual((await server.rpc('_state')).existing,before);
  await page.locator('.vault-create-dialog input').fill('New synthetic vault');
  await page.locator('.vault-create-dialog button[type="submit"]').click();
  await page.waitForFunction(()=>!document.querySelector('.vault-manager') && document.querySelector('#btn-merge') && !document.querySelector('#btn-merge').disabled);
  state=await server.rpc('_state');assert.equal(state.registry.vaults.length,1);assert.equal(state.registry.vaults[0].name,'New synthetic vault');assert.deepEqual(state.existing,before);
  checks.push('English 480px, preserve damaged registration, explicit recovery, create cancel/conflict/success');
  await page.close();await server.close();server=null;
  assert.deepEqual(errors,[]);assert.deepEqual(requests,[]);
  fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify({ok:true,checks,pageErrors:errors,remoteRequests:requests},null,2));
  console.log(JSON.stringify({ok:true,checks}));
 }finally{if(server)await server.close();await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});


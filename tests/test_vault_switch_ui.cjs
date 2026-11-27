// Actual API + actual frontend, synthetic vaults with deliberately colliding IDs.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {spawn}=require('node:child_process'),{pathToFileURL}=require('node:url'),{chromium}=require('playwright');
const repo=path.resolve(__dirname,'..'),out=process.env.MCA_TEST_OUTPUT||path.resolve(repo,'../测试输出/当前运行/test_vault_switch_ui');
const code=String.raw`
import sys,os,json,types,copy,hashlib
from collections import Counter
from pathlib import Path
sys.path.insert(0,sys.argv[1]);base=Path(sys.argv[2]);os.environ['MCA_CONFIG_HOME']=str(base/'user')
sys.modules['webview']=types.SimpleNamespace()
import app,core,catalog,sidebar,import_engine,vault_registry as vr
app.APP_DIR=base/'app';app.CONFIG_JSON=base/'old.json';app.LEGACY_SETTINGS_JSON=base/'old-settings.json'
api=app.Api();roots={};original={};opened=[];app.os.startfile=lambda p:opened.append(str(Path(p).resolve()))
(base/'destination').mkdir()
lib,account=catalog.create_account(core.Archive(),'grok','1')
lib,gemini=catalog.create_account(lib,'gemini','Same Gemini')
lib.append(dict(uuid='shared-conversation',source='grok',account_id=account['id'],name='needle A',created_at='2026-10-20T00:00:00Z',messages=[dict(sender='human',blocks=[dict(t='text',text='needle A only\n\n'+'\n\n'.join('Paragraph '+str(i) for i in range(80)))])]))
for label in ('A','B'):
 root=vr.create(base,label);roots[label]=root;data=copy.deepcopy(lib);data[0]['name']='needle '+label;data[0]['messages'][0]['blocks'][0]['text']=data[0]['messages'][0]['blocks'][0]['text'].replace(' A ',' '+label+' ')
 source=root/'sources/Gemini/fixture.json'
 source.write_text(json.dumps([dict(header='Gemini Apps',title='Exclusive Gemini activity '+label,
   time='2026-10-20T00:00:00Z',products=['Gemini Apps'],activityControls=['Gemini Apps Activity'])]),encoding='utf-8')
 data,_=core.merge_into_library(import_engine.load_conversations(source,Counter()),data,account_id=gemini['id'])
 core.save_library(data,root/'library/data.json');sidebar.change(root/'library/sidebar.json',data,'rename_group',dict(source='grok',label='Grok '+label))
 (root/'library/attachments').mkdir();(root/'library/attachments/same.txt').write_text(label+' attachment')
 (root/'operations').mkdir();(root/'operations/2026-10.md').write_text('# '+label+' record')
 original[label]=(root/'library/data.json').read_bytes()
r=vr.Registry(base/'user');r.activate(roots['B']);r.close()
chosen=roots['A'];api._pick_dir=lambda _:chosen;assert api.open_vault()['ok']
def snapshot(root):return {str(f.relative_to(root)):hashlib.sha256(f.read_bytes()).hexdigest() for f in root.rglob('*') if f.is_file()}
for line in sys.stdin:
 try:
  q=json.loads(line);method=q['method'];args=q.get('args',[])
  if method=='_state':result=dict(state=api.get_vault_state(),root=app.ROOT.name if app.ROOT else None,trees={k:snapshot(p) for k,p in roots.items()},plan=api._import_plan,opened=opened)
  elif method=='_busy':api._backup_batches=[types.SimpleNamespace(running=True)] if args[0] else [];result=True
  elif method=='_picker':chosen=None if args[0] is None else base/'destination' if args[0]=='destination' else base/'destination/B' if args[0]=='moved' else roots.get(args[0],base);result=True
  elif method=='_invalid':
   (roots['B']/'library/data.json').write_bytes(b'{synthetic invalid' if args[0] else original['B']);result=True
  elif method=='_language':result=api.save_settings(dict(lang=args[0],theme='celadon',fontsize='medium'))
  elif method=='_default_legacy':
   chosen=vr.create(base,'测试库');result=api.open_vault()
  else:result=getattr(api,method)(*args)
  print(json.dumps(dict(id=q['id'],result=result)),flush=True)
 except Exception as error:print(json.dumps(dict(id=q['id'],error=str(error))),flush=True)
api._close_vault()
`;
(async()=>{
 fs.mkdirSync(out,{recursive:true});const fixture=fs.mkdtempSync(path.join(out,'synthetic-'));
 const child=spawn(process.env.MCA_PYTHON,['-X','utf8','-B','-u','-c',code,path.join(repo,'v2'),fixture],{stdio:['pipe','pipe','pipe']});
 let buffer='',seq=0,stderr='';const pending=new Map();
 child.stdout.setEncoding('utf8');child.stderr.on('data',s=>stderr+=s);
 child.stdout.on('data',s=>{buffer+=s;let i;while((i=buffer.indexOf('\n'))>=0){const r=JSON.parse(buffer.slice(0,i));buffer=buffer.slice(i+1);const p=pending.get(r.id);if(p){pending.delete(r.id);r.error?p.reject(Error(r.error)):p.resolve(r.result);}}});
 child.on('exit',()=>{for(const p of pending.values())p.reject(Error(stderr||'API exited'));pending.clear();});
 function rpc(method,args=[]){return new Promise((resolve,reject)=>{const id=++seq;pending.set(id,{resolve,reject});child.stdin.write(JSON.stringify({id,method,args})+'\n');});}
 const browser=await chromium.launch({headless:true,executablePath:process.env.MCA_BROWSER_EXE,args:['--disable-background-networking','--no-first-run']});
 const errors=[],requests=[],checks=[];let hold=null,held=null;
 async function bridge(method,args){
  const result=await rpc(method,args);
  if(hold && (method==='vault_request' && args[1]===hold || method===hold)){hold=null;return new Promise((resolve,reject)=>{held={resolve,reject,result};});}
  return result;
 }
 async function loaded(page,name){
  await page.waitForFunction(label=>document.querySelector('#vault-name').textContent.includes(label)&&document.querySelector('#btn-merge')&&!document.querySelector('#btn-merge').disabled,name);
  assert.equal(await page.locator('#vault-name .vault-icon').evaluate(icon=>icon.complete&&icon.naturalWidth>0),true);
 }
 async function openMenu(page){await page.locator('#vault-name').click();await page.locator('.vault-switcher').waitFor();}
 async function switchTo(page,id,name){await openMenu(page);await page.locator('.vault-switcher [data-vault-id="'+id+'"]').click();await loaded(page,name);}
 try{
  const first=await rpc('_state'),before=first.trees,ids=Object.fromEntries(first.state.vaults.map(v=>[v.name,v.id]));
  const page=await browser.newPage({viewport:{width:1150,height:850}});page.on('pageerror',e=>errors.push(e.message));
  await page.route(/^https?:/,async route=>{requests.push(route.request().url());await route.abort();});
  await page.exposeFunction('__api',bridge);
  await page.addInitScript(()=>{
   window.pywebview={api:new Proxy({}, {get:(_,name)=>name==='__vaultBridge'?false:(...args)=>window.__api(name,args)})};
   window.addEventListener('DOMContentLoaded',()=>window.dispatchEvent(new Event('pywebviewready')));
  });
  await page.goto(pathToFileURL(path.join(repo,'v2/web/index.html')).href);await loaded(page,'A');
  hold='get_vault_state';await page.locator('#vault-name').click();
  for(let i=0;i<100&&!held;i++)await new Promise(r=>setTimeout(r,20));assert(held);
  await page.locator('#vault-name').click();held.resolve(held.result);held=null;
  await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
  assert.equal(await page.locator('.vault-switcher').count(),0);
  await openMenu(page);assert.equal(await page.locator('.vault-switcher [data-vault-id]').count(),2);
  assert.equal(await page.locator('.vault-switcher .vault-row-path').count(),0);
  assert.equal(await page.locator('.vault-switcher [data-vault-id]').evaluateAll(ns=>ns.every(n=>!n.title.includes('\\')&&!n.title.includes('/'))),true);
  await page.screenshot({path:path.join(out,'switcher-name-only-zh.png'),fullPage:true});
  assert.equal(await page.locator('.vault-switcher [aria-current="true"]').getAttribute('data-vault-id'),ids.A);
  await page.keyboard.press('Escape');assert.equal(await page.locator('.vault-switcher').count(),0);
  assert.equal(await page.locator('#vault-name').evaluate(n=>n===document.activeElement),true);
  await openMenu(page);hold='get_vault_state';await page.locator('.vault-manage-link').click();await page.locator('.vault-manager').waitFor();
  for(let i=0;i<100&&!held;i++)await new Promise(r=>setTimeout(r,20));assert(held);
  assert.equal(await page.locator('.vault-manager').getAttribute('aria-busy'),'true');
  assert.equal(await page.locator('[data-vault-more]').first().isDisabled(),true);
  await page.locator('[data-vault-more]').first().evaluate(n=>n.click());assert.equal(await page.locator('.vault-more-menu').count(),0);
  held.resolve(held.result);held=null;await page.waitForFunction(()=>document.querySelector('.vault-manager').getAttribute('aria-busy')==='false');
  await page.locator('[data-vault-more]').first().click();await page.locator('.vault-more-menu').waitFor();await page.keyboard.press('Escape');
  assert.equal(await page.locator('.vault-manager h1').innerText(),'MultiChat Archive');
  assert.equal(await page.locator('.vault-manager .vault-row-path').count(),2);
  assert.equal(await page.locator('.vault-manager .vault-version').innerText(),'1.6.3测试版');
  assert.equal(await page.locator('.vault-manager img').evaluate(n=>n.naturalWidth>0),true);
  await page.screenshot({path:path.join(out,'manager-zh-desktop.png'),fullPage:true});
  await page.keyboard.press('Escape');await page.locator('.vault-manager').waitFor({state:'detached'});
  await openMenu(page);await page.locator('.vault-manage-link').click();await page.locator('.vault-manager').waitFor();
  await page.mouse.click(10,10);await page.locator('.vault-manager').waitFor({state:'detached'});
  // Failed/cancelled open keeps the actual reader/query/selection page in place.
  await page.locator('#search').fill('needle');await page.locator('.t-item').first().click();await page.locator('.conv-title').waitFor();
  const oldHash=await page.evaluate(()=>location.hash);
  await rpc('_picker',[null]);await openMenu(page);await page.locator('.vault-manage-link').click();
  await page.locator('[data-vault-open]').click();await page.waitForFunction(()=>!document.querySelector('[data-vault-open]').disabled);
  await page.keyboard.press('Escape');await page.locator('.vault-manager').waitFor({state:'detached'});
  assert.equal(await page.locator('#search').inputValue(),'needle');assert.equal(await page.evaluate(()=>location.hash),oldHash);
  await rpc('_busy',[true]);await openMenu(page);await page.locator('[data-vault-id="'+ids.B+'"]').click();
  await page.waitForFunction(()=>document.querySelector('#statusbar-msg').textContent.length>0);
  assert.equal((await rpc('_state')).root,'A');assert.equal(await page.evaluate(()=>location.hash),oldHash);await rpc('_busy',[false]);
  await rpc('_invalid',[true]);await openMenu(page);await page.locator('[data-vault-id="'+ids.B+'"]').click();
  await page.waitForFunction(()=>document.querySelector('#statusbar-msg').textContent.includes('仓库'));
  assert.equal((await rpc('_state')).root,'A');assert.equal(await page.locator('#search').inputValue(),'needle');await rpc('_invalid',[false]);
  checks.push('two-layer menu, current marker, manager logo/version, cancellation/busy/bad-target keep reader');
  // Hold a successful old search after the real backend returned, then switch documents.
  hold='search';await page.locator('#search').fill('A only');
  for(let i=0;i<100&&!held;i++)await new Promise(r=>setTimeout(r,20));assert(held);
  await switchTo(page,ids.B,'B');assert.equal(await page.locator('#search').inputValue(),'');
  assert.equal(await page.evaluate(()=>location.hash),'');assert.equal(await page.locator('.conv-title').count(),0);
  held.resolve(held.result);held=null;
  await page.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
  assert.equal(await page.locator('[data-source-base="grok"]').innerText(),'Grok B');
  assert.equal(await page.locator('#search').inputValue(),'');
  await page.locator('#btn-project-search').click();assert.equal(await page.locator('.project-query').inputValue(),'');
  assert.match(await page.locator('.project-selection').innerText(),/0/);await page.keyboard.press('Escape');
  checks.push('actual full-document switch clears colliding reader/search/project selections and late success');
  // Browser history cannot reinterpret an A route as a B conversation with the same ID.
  await page.goBack();await loaded(page,'B');assert.equal(await page.evaluate(()=>location.hash),'');
  async function geminiSettings(){
    await page.locator('#btn-settings').click();
    await page.locator('[data-settings-tab=other]').click();
  }
  await switchTo(page,ids.A,'A');
  hold='get_gemini_overview';await geminiSettings();
  for(let i=0;i<100&&!held;i++)await new Promise(r=>setTimeout(r,20));assert(held);
  assert.match(held.result.events[0].description,/activity A$/);
  await page.locator('.settings-close').click();
  await switchTo(page,ids.B,'B');held.resolve(held.result);held=null;
  assert.equal(await page.locator('.gemini-overview').count(),0);
  await geminiSettings();
  await page.locator('[data-gemini-section=special] > summary').click();
  await page.getByText(/Exclusive Gemini activity B/).waitFor();
  assert.equal(await page.getByText(/Exclusive Gemini activity A/).count(),0);
  await page.locator('.settings-close').click();
  await page.locator('#nav-home').click();await loaded(page,'B');
  checks.push('actual vault switch discards a delayed Gemini activity response for a colliding account ID');
  await rpc('_language',['en']);await page.reload();await loaded(page,'B');await page.setViewportSize({width:480,height:800});
  await page.locator('#btn-expand').waitFor({state:'visible'});
  await page.locator('#btn-expand').click();
  await openMenu(page);await page.locator('.vault-manage-link').click();await page.locator('.vault-manager').waitFor();
  assert.equal(await page.locator('.vault-manager h1').innerText(),'MultiChat Archive');
  const bounds=await page.locator('.vault-manager').boundingBox();assert(bounds.x>=0&&bounds.x+bounds.width<=480);
  await page.screenshot({path:path.join(out,'manager-en-480.png'),fullPage:true});
  await page.keyboard.press('Escape');await page.locator('.vault-manager').waitFor({state:'detached'});
  assert.deepEqual((await rpc('_state')).trees,before);
  checks.push('history context, English 480px, both complete vault trees unchanged');
  // Exercise the same central bridge without a reload: neither stale success nor error reaches callbacks.
  const gate=await browser.newPage();await gate.setContent('<button id="vault-name">Vault</button>');
  await gate.exposeFunction('__api',bridge);await gate.addScriptTag({path:path.join(repo,'v2/web/vault-manager.js')});
  for(const reject of [false,true]){
    const context=(await rpc('get_vault_state')).context;hold='get_conversations';
    await gate.evaluate(token=>{
      document.querySelector('#vault-name').replaceWith(Object.assign(document.createElement('button'),{id:'vault-name'}));
      window.pywebview={api:new Proxy({}, {get:(_,name)=>name==='__vaultBridge'?false:(...args)=>window.__api(name,args)})};
      window.gate=VaultUI.create({t:k=>k,esc:String,error:()=>'',status:()=>{},busy:()=>false});gate.install();gate.use(token);
      window.deliveries=[];window.pywebview.api.get_conversations().then(x=>deliveries.push('success'),x=>deliveries.push('error'));
    },context);
    for(let i=0;i<100&&!held;i++)await new Promise(r=>setTimeout(r,20));assert(held);
    await gate.evaluate(()=>gate.use('next-context'));
    if(reject)held.reject(Error('Synthetic delayed failure'));else held.resolve(held.result);held=null;
    await gate.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
    assert.deepEqual(await gate.evaluate(()=>deliveries),[]);
  }
  checks.push('central bridge discards both old success and old error before callbacks');
  // Management uses the same real API: four actions, display-only rename, and safe move/removal.
  async function manager(){await openMenu(page);await page.locator('.vault-manage-link').click();await page.locator('.vault-manager').waitFor();}
  async function more(id){await page.locator('[data-vault-more="'+id+'"]').click();await page.locator('.vault-more-menu').waitFor();}
  async function action(name){await page.locator('[data-vault-action="'+name+'"]').click();await page.locator('.vault-action-dialog').waitFor();}
  await manager();await more(ids.B);
  assert.deepEqual(await page.locator('[data-vault-action]').evaluateAll(ns=>ns.map(n=>n.dataset.vaultAction)),['rename','move','show','remove']);
  assert.equal(await page.locator('[data-vault-action="remove"]').evaluate(n=>getComputedStyle(n).color),'rgb(172, 98, 85)');
  await page.screenshot({path:path.join(out,'four-actions-en-480.png'),fullPage:true});
  await page.keyboard.press('Escape');assert.equal(await page.locator('.vault-more-menu').count(),0);assert.equal(await page.locator('.vault-manager').count(),1);
  await more(ids.B);await page.mouse.click(10,10);assert.equal(await page.locator('.vault-more-menu').count(),0);assert.equal(await page.locator('.vault-manager').count(),1);
  await more(ids.B);await action('rename');await page.mouse.click(10,10);await page.locator('.vault-action-dialog').waitFor({state:'detached'});assert.equal(await page.locator('.vault-manager').count(),1);
  const longVaultName='Renamed <vault> with a longer display name for the narrow sidebar';
  await more(ids.B);await action('rename');await page.locator('.vault-action-dialog input').fill(longVaultName);await page.locator('.vault-action-dialog button[type="submit"]').click();
  await page.waitForFunction(name=>!document.querySelector('.vault-action-dialog')&&document.querySelector('#vault-name .vault-label')?.textContent===name,longVaultName);
  assert.equal(await page.locator('#vault-name .vault-icon').evaluate(icon=>icon.complete&&icon.naturalWidth>0),true);
  assert.ok((await page.locator('#vault-name').getAttribute('title')).includes(longVaultName));
  assert.equal(await page.locator('#vault-name .vault-label').evaluate(label=>getComputedStyle(label).textOverflow==='ellipsis'&&label.scrollWidth>label.clientWidth),true);
  assert.equal((await rpc('_state')).state.vaults.find(v=>v.id===ids.B).path,path.join(fixture,'B'));
  await more(ids.B);await page.locator('[data-vault-action="show"]').click();
  await page.waitForFunction(()=>!document.querySelector('[data-vault-more]').disabled);assert.deepEqual((await rpc('_state')).opened,[path.join(fixture,'B')]);
  await more(ids.A);await action('remove');await page.locator('.vault-action-dialog [data-cancel]').click();
  assert.equal((await rpc('_state')).state.vaults.length,2);
  await more(ids.A);await action('remove');await page.locator('.vault-action-dialog button[type="submit"]').click();
  await page.waitForFunction(()=>document.querySelectorAll('[data-vault-more]').length===1);assert.equal((await rpc('_state')).root,'B');
  await rpc('_picker',[null]);await more(ids.B);await action('move');await page.locator('.vault-action-dialog button[type="submit"]').click();
  await page.waitForFunction(()=>!document.querySelector('.vault-action-dialog button[type="submit"]').disabled);assert.equal((await rpc('_state')).state.vaults[0].path,path.join(fixture,'B'));
  await page.locator('.vault-action-dialog [data-cancel]').click();
  await rpc('_picker',['destination']);await more(ids.B);await action('move');
  await Promise.all([page.waitForEvent('domcontentloaded'),page.locator('.vault-action-dialog button[type="submit"]').click()]);await loaded(page,'Renamed <vault>');
  let moved=await rpc('_state');assert.equal(moved.state.vaults[0].path,path.join(fixture,'destination/B'));assert.equal(moved.state.vaults[0].id,ids.B);
  assert.deepEqual(moved.trees,before);assert.equal(fs.readFileSync(path.join(fixture,'destination/B/library/data.json'),'utf8'),fs.readFileSync(path.join(fixture,'B/library/data.json'),'utf8'));
  assert.match(await page.locator('#statusbar-msg').innerText(),/recovery copy retained/i);
  await rpc('_picker',['B']);assert.equal((await rpc('open_vault',[moved.state.context])).error_code,'vaultMoved');
  if(await page.locator('#btn-expand').isVisible())await page.locator('#btn-expand').click();
  await manager();await more(ids.B);await action('remove');
  await Promise.all([page.waitForEvent('domcontentloaded'),page.locator('.vault-action-dialog button[type="submit"]').click()]);
  await page.locator('.vault-manager').waitFor();await page.waitForFunction(()=>document.querySelector('.vault-list').textContent.includes('No vaults yet'));
  assert.equal((await rpc('_state')).root,null);assert.equal(fs.existsSync(path.join(fixture,'destination/B/library/data.json')),true);
  await page.screenshot({path:path.join(out,'zero-vaults-en-480.png'),fullPage:true});
  await rpc('_picker',['moved']);await page.locator('[data-vault-open]').click();await loaded(page,'B');
  checks.push('four actions, escaped display-only rename, Explorer path recorder, cancel, noncurrent removal, move/recovery copy, zero-vault removal and reopen');
  assert.equal((await rpc('_default_legacy')).vault.name,'Multichat Vault');
  await rpc('_language',['zh']);await page.reload();await loaded(page,'Multichat Vault');
  await page.setViewportSize({width:1150,height:850});
  if(await page.locator('#btn-expand').isVisible())await page.locator('#btn-expand').click();
  const launcher=page.locator('#vault-name');
  const launcherBackground=()=>launcher.evaluate(button=>getComputedStyle(button).backgroundColor);
  const previousTheme=await page.evaluate(()=>document.documentElement.getAttribute('data-theme'));
  assert.equal(await launcher.locator('.vault-icon').evaluate(icon=>icon.getBoundingClientRect().width),18);
  for(const theme of ['warm','coolgray','celadon','almond','mistblue','mauve']){
   await page.evaluate(value=>document.documentElement.dataset.theme=value,theme);
   await page.mouse.move(1020,200);
   const resting=await launcherBackground();
   await launcher.locator('.vault-icon').hover();
   assert.notEqual(await launcherBackground(),resting,theme+' icon hover');
   await launcher.locator('.vault-label').hover();
   assert.notEqual(await launcherBackground(),resting,theme+' label hover');
   await page.mouse.move(1020,200);
   assert.equal(await launcherBackground(),resting,theme+' hover exit');
  }
  await page.evaluate(theme=>{
   if(theme===null)document.documentElement.removeAttribute('data-theme');
   else document.documentElement.dataset.theme=theme;
  },previousTheme);
  const resting=await launcherBackground();
  await page.locator('.side-bottom').screenshot({path:path.join(out,'vault-launcher-normal.png')});
  await launcher.hover();
  await page.locator('.side-bottom').screenshot({path:path.join(out,'vault-launcher-hover.png')});
  await page.mouse.move(1020,200);
  await launcher.focus();await page.keyboard.press('Tab');await page.keyboard.press('Shift+Tab');
  assert.equal(await launcher.evaluate(button=>button.matches(':focus-visible')&&getComputedStyle(button).outlineWidth==='2px'),true);
  await page.keyboard.press('Enter');await page.locator('.vault-switcher').waitFor();
  assert.equal(await launcher.getAttribute('aria-expanded'),'true');
  assert.notEqual(await launcherBackground(),resting);
  await page.keyboard.press('Escape');await page.locator('.vault-switcher').waitFor({state:'detached'});
  assert.equal(await launcher.getAttribute('aria-expanded'),'false');
  assert.equal(await launcherBackground(),resting);
  checks.push('C icon stays loaded on switching and renaming, six theme hovers, keyboard focus, expanded highlight and long-name ellipsis');
  await openMenu(page);assert.equal(await page.locator('.vault-switcher .vault-row-path').count(),0);
  await page.screenshot({path:path.join(out,'default-name-switcher-zh.png'),fullPage:true});
  await page.locator('.vault-manage-link').click();await page.locator('.vault-manager').waitFor();
  assert.equal(await page.locator('.vault-row.current .vault-row-name').innerText(),'Multichat Vault');
  assert.match(await page.locator('.vault-row.current .vault-row-path').innerText(),/测试库$/);
  await page.screenshot({path:path.join(out,'default-name-manager-zh.png'),fullPage:true});
  await page.keyboard.press('Escape');await page.setViewportSize({width:480,height:800});
  await page.waitForFunction(()=>document.querySelector('.layout').classList.contains('collapsed'));
  if(!(await page.locator('#vault-name').isVisible()))await page.locator('#btn-expand').click();
  await openMenu(page);await page.screenshot({path:path.join(out,'default-name-switcher-480.png'),fullPage:true});
  checks.push('default test-folder display Multichat Vault, name-only switcher, manager retains real path, desktop/480px');
  await page.locator('.vault-manage-link').click();
  await page.locator('[data-vault-create]').click();
  await rpc('_picker',['']);
  await page.locator('.vault-create-dialog input').fill('Platform folders vault');
  await page.locator('.vault-create-dialog button[type="submit"]').click();
  await loaded(page,'Platform folders vault');
  const sources=path.join(fixture,'Platform folders vault','sources');
  assert.deepEqual(fs.readdirSync(sources).sort(),['ChatGPT','Claude','DeepSeek','Gemini','Grok']);
  for(const name of fs.readdirSync(sources))assert.deepEqual(fs.readdirSync(path.join(sources,name)),[]);
  checks.push('new vault from management has five empty platform folders');
  assert.deepEqual(errors,[]);assert.deepEqual(requests,[]);
  fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify({ok:true,checks,pageErrors:errors,remoteRequests:requests},null,2));console.log(JSON.stringify({ok:true,checks}));
 }finally{
  if(held){held.resolve(held.result);held=null;}
  await browser.close();child.stdin.end();await new Promise(r=>child.exitCode!==null?r():child.once('exit',r));
 }
})().catch(error=>{console.error(error);process.exitCode=1;});


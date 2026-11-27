// Real export plans/API/files; synthetic archive, no native picker or network.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {spawn}=require('node:child_process'),{pathToFileURL}=require('node:url'),{chromium}=require('playwright');
const out=process.env.MCA_TEST_OUTPUT||path.resolve(__dirname,'../../测试输出/当前运行/test_export_preview_ui');
(async()=>{
 fs.mkdirSync(out,{recursive:true});const root=fs.mkdtempSync(path.join(out,'synthetic-'));
 const code=String.raw`
import sys,json
from pathlib import Path
sys.path[:0]=[sys.argv[1],sys.argv[2]]
import test_export_preview as f,core,catalog,obsidian_export
case=f.ExportPreviewTests();case.root=Path(sys.argv[3]);lib=case.library()
lib,_=catalog.create_account(lib,'gpt','Empty')
lib=catalog.set_memberships(lib,[core.conversation_id(lib[0])],catalog.identity('projects',lib.catalog['projects'][0]))
api=case.api(lib);data=api._library.__globals__['DATA_JSON'];core.save_library(lib,data)
picker_mode='normal';picker_calls=0
def pick(_):
 global picker_mode,picker_calls
 picker_calls+=1;mode=picker_mode;picker_mode='normal'
 if mode=='cancel':return None
 if mode=='change':
  lib[0]['messages'][0]['blocks'][0]['text']+=' changed after preview'
  core.save_library(lib,data)
 return case.root/'exports'
api._pick_dir=pick
for line in sys.stdin:
 try:
  q=json.loads(line);method=q['method']
  if method=='_picker_mode':picker_mode=q['args'][0];result=True
  elif method=='_picker_calls':result=picker_calls
  elif method=='_verify_export':
   entry=q['args'][0];selected=entry['method']=='export_project_md';args=entry['args']
   subset=api._export_selection(lib,ids=args[0],flat=True) if selected else api._export_selection(lib,opts=args[0])
   files,counts=obsidian_export.plan(subset,keep_thinking=True,flat=selected)
   destination=Path(entry['result']['path']);actual={p.relative_to(destination) for p in destination.rglob('*') if p.is_file()}
   assert actual==set(files),(actual,set(files))
   for p,content in files.items():
    if isinstance(content,bytes):assert (destination/p).read_bytes()==content
    else:assert (destination/p).read_text(encoding='utf-8')==content.replace('\r\n','\n')
   for key,value in counts.items():assert entry['result'].get(key,0)==value,(key,value,entry['result'])
   result=dict(files=len(files),counts=counts,exactPlanFiles=True)
  else:result=getattr(api,method)(*q.get('args',[]))
  print(json.dumps({'id':q['id'],'result':result}),flush=True)
 except Exception as e:print(json.dumps({'id':q['id'],'error':str(e)}),flush=True)
`;
 const child=spawn(process.env.MCA_PYTHON,['-X','utf8','-B','-u','-c',code,path.resolve(__dirname,'../v2'),__dirname,root],{stdio:['pipe','pipe','pipe']});
 let buffer='',seq=0,stderr='',dead=null;const pending=new Map();child.stdout.setEncoding('utf8');child.stderr.on('data',s=>stderr+=s);
 child.stdout.on('data',s=>{buffer+=s;let i;while((i=buffer.indexOf('\n'))>=0){const r=JSON.parse(buffer.slice(0,i));buffer=buffer.slice(i+1);const p=pending.get(r.id);if(p){pending.delete(r.id);r.error?p.reject(Error(r.error)):p.resolve(r.result);}}});
 child.on('exit',()=>{dead=Error(stderr||'Fixture exited');for(const p of pending.values())p.reject(dead);pending.clear();});
 function rpc(method,args=[]){if(dead)return Promise.reject(dead);return new Promise((resolve,reject)=>{const id=++seq;pending.set(id,{resolve,reject});child.stdin.write(JSON.stringify({id,method,args})+'\n');});}
 function snapshot(){const r={};function walk(p){for(const e of fs.readdirSync(p,{withFileTypes:true})){const f=path.join(p,e.name);if(e.isDirectory())walk(f);else r[path.relative(root,f)]=crypto.createHash('sha256').update(fs.readFileSync(f)).digest('hex');}}walk(root);return r;}
 const browser=await chromium.launch({headless:true,executablePath:process.env.MCA_BROWSER_EXE,args:['--disable-background-networking','--no-first-run']});
 try{
  await rpc('get_catalog');const page=await browser.newPage({viewport:{width:1150,height:850}}),errors=[];let outbound=0;
  page.on('pageerror',e=>errors.push(e.message));await page.route(/^https?:/,r=>{outbound++;return r.abort();});await page.exposeFunction('__api',rpc);
  await page.addInitScript(()=>{
   const api={};for(const m of ['ensure_vault','get_catalog','get_sidebar','edit_sidebar','get_conversations','get_conversation','search','project_search'])api[m]=(...args)=>window.__api(m,args);
   api.get_settings=async()=>({lang:'zh'});api.save_settings=async()=>({ok:true});window.__previews=[];window.__exports=[];
   for(const m of ['preview_export','preview_project_export'])api[m]=async(...args)=>{const r=await window.__api(m,args);window.__previews.push({method:m,args,result:r});
    if((m==='preview_export'&&args[0].src==='claude'&&window.__holdOrdinary)||(m==='preview_project_export'&&args[0].length===1&&window.__holdSelected))await new Promise(resolve=>window.__releasePreview=resolve);return r;};
   for(const m of ['export_md','export_project_md'])api[m]=async(...args)=>{const result=await window.__api(m,args);window.__exports.push({method:m,args,result});return result;};
   window.pywebview={api};
  });
  await page.goto(pathToFileURL(path.resolve(__dirname,'../v2/web/index.html')).href);await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));await page.waitForSelector('#btn-export:not(:disabled)');
  const completionChecks=[];
  async function verifyCompletion(entry,english=false){
   const r=entry.result,counts=await rpc('_verify_export',[entry]);
   const expected=english?`Exported: ${r.conversations} conversations · ${r.projects||0} projects · ${r.documents||0} documents · ${r.memories||0} memories · ${r.attachment_notes} attachment notes · ${r.attachments} original files → ${r.path}`
    :`导出完成：对话 ${r.conversations} 篇 · 项目 ${r.projects||0} 个 · 文档 ${r.documents||0} 份 · 记忆 ${r.memories||0} 条 · 附件说明 ${r.attachment_notes} 篇 · 附件原件 ${r.attachments} 个 → ${r.path}`;
   await page.waitForFunction(text=>document.querySelector('#statusbar-msg').textContent.startsWith(text),expected);
   completionChecks.push({scope:entry.args[0],english,...counts});
  }
  const before=snapshot();await page.locator('#search').fill('no-match');await page.waitForFunction(()=>document.querySelector('.t-empty')?.textContent.includes('no-match'));
  await page.locator('#btn-export').click();await page.waitForSelector('#btn-export-go:not(:disabled)');
  assert.deepEqual(await page.locator('[data-exp-src]').evaluateAll(ns=>ns.map(n=>n.dataset.expSrc)),['claude','deepseek','grok']);
  assert.ok((await page.locator('#export-preview').textContent()).includes('对话2篇 · 项目3个 · 文档3份 · 记忆3条'));
  const previewCount=await page.evaluate(()=>window.__previews.length);await page.evaluate(()=>window.dispatchEvent(new Event('pywebviewready')));
  await page.waitForFunction(n=>window.__previews.length>n&&!document.querySelector('#btn-export-go').disabled,previewCount);
  await page.evaluate(()=>window.pywebview.api.scan_import=()=>new Promise(resolve=>{window.__releaseImport=()=>resolve({cancelled:true});}));
  await page.locator('#btn-merge').click();await page.waitForFunction(()=>typeof window.__releaseImport==='function');
  assert.equal(await page.locator('#btn-export-go').isDisabled(),true,'Range export must share the import/export busy lock');
  await page.locator('#btn-export-go').dispatchEvent('click');assert.equal(await page.evaluate(()=>window.__exports.length),0);
  await page.evaluate(()=>window.__releaseImport());await page.waitForSelector('#btn-export-go:not(:disabled)');
  await page.evaluate(()=>window.__holdOrdinary=true);await page.locator('[data-exp-src=claude]').click();await page.waitForFunction(()=>typeof window.__releasePreview==='function');assert.equal(await page.locator('#btn-export-go').isDisabled(),true);
  await page.locator('[data-exp-src=deepseek]').click();await page.waitForSelector('#btn-export-go:not(:disabled)');await page.evaluate(()=>{window.__holdOrdinary=false;window.__releasePreview();});
  assert.ok((await page.locator('#export-preview').textContent()).includes('本次：DeepSeek'));assert.ok((await page.locator('#export-preview').textContent()).includes('对话0篇 · 项目1个 · 文档1份 · 记忆1条'));
  await page.screenshot({path:path.join(out,'materials-only-preview.png')});assert.deepEqual(snapshot(),before);assert.equal(await rpc('_picker_calls'),0);
  await page.locator('#btn-export-cancel').click();assert.equal(await page.locator('#export-range').count(),0);assert.deepEqual(snapshot(),before);
  await page.evaluate(()=>{window.__realPreview=window.pywebview.api.preview_export;window.pywebview.api.preview_export=async()=>({error_code:'internal',detail:'Synthetic preview unavailable'});});
  await page.locator('#btn-export').click();await page.waitForFunction(()=>document.querySelector('#export-preview')?.textContent.includes('Synthetic preview unavailable'));assert.equal(await page.locator('#btn-export-go').isDisabled(),true);assert.deepEqual(snapshot(),before);
  await page.locator('#btn-export-cancel').click();await page.evaluate(()=>window.pywebview.api.preview_export=window.__realPreview);
  await page.locator('#btn-export').click();await page.waitForSelector('#btn-export-go:not(:disabled)');await page.locator('[data-exp-src=deepseek]').click();await page.waitForSelector('#btn-export-go:not(:disabled)');
  await page.locator('#btn-export-go').click();await page.waitForFunction(()=>window.__exports.length===1);const first=await page.evaluate(()=>window.__exports[0]);assert.equal(first.result.projects,1);assert.equal(first.result.conversations,0);assert.equal(first.args[0].scope,'source');assert.equal(first.args[0].src,'deepseek');assert.ok(first.args[0].preview_fingerprint);
  await verifyCompletion(first);await page.setViewportSize({width:480,height:760});await page.screenshot({path:path.join(out,'materials-completion-zh-narrow.png')});await page.setViewportSize({width:1150,height:850});
  // Existing linked-project/month semantics, then a changed archive at the picker.
  await page.locator('#btn-export').click();await page.locator('[data-exp-src=claude]').click();await page.locator('[data-exp-year="2026"]').click();await page.locator('[data-exp-ym="2026-10"]').click();await page.waitForSelector('#btn-export-go:not(:disabled)');
  assert.ok((await page.locator('#export-preview').textContent()).includes('对话1篇 · 项目1个 · 文档1份 · 记忆1条'));await page.locator('#btn-export-cancel').click();
  await page.locator('#btn-export').click();await page.waitForSelector('#btn-export-go:not(:disabled)');await rpc('_picker_mode',['change']);await page.locator('#btn-export-go').click();await page.waitForFunction(()=>window.__exports.length===2);
  assert.equal((await page.evaluate(()=>window.__exports[1])).result.error_code,'exportPreviewChanged');await page.waitForSelector('#btn-export-go:not(:disabled)');assert.ok((await page.locator('#statusbar-msg').textContent()).includes('资料已变化'));
  assert.ok(!(await page.locator('#statusbar-msg').textContent()).includes('导出完成'));
  await page.locator('#btn-export-go').click();await page.waitForFunction(()=>window.__exports.length===3);assert.equal((await page.evaluate(()=>window.__exports[2])).result.conversations,2);
  await verifyCompletion(await page.evaluate(()=>window.__exports[2]));
  // Selection previews ignore ordinary filters and never include catalog materials.
  await page.locator('#btn-project-search').click();await page.locator('.project-query').fill('hello');await page.waitForFunction(()=>document.querySelectorAll('[data-project-id]').length===2);
  await page.evaluate(()=>window.__holdSelected=true);await page.locator('[data-project-id]').first().check();await page.waitForFunction(()=>typeof window.__releasePreview==='function');assert.equal(await page.locator('.project-export').isDisabled(),true);
  await page.locator('.project-select-all').click();await page.waitForSelector('.project-export:not(:disabled)');await page.evaluate(()=>{window.__holdSelected=false;window.__releasePreview();});
  assert.ok((await page.locator('.project-preview').textContent()).includes('对话2篇 · 项目0个 · 文档0份 · 记忆0条'));
  await page.locator('.project-query').fill('no-current-results');await page.waitForFunction(()=>document.querySelector('.project-message')?.textContent.includes('找到 0'));assert.ok((await page.locator('.project-selection').textContent()).includes('已选 2'));
  const selectedBefore=snapshot();await page.screenshot({path:path.join(out,'selected-preview.png')});assert.deepEqual(snapshot(),selectedBefore);
  await rpc('_picker_mode',['cancel']);await page.locator('.project-export').click();await page.waitForFunction(()=>window.__exports.length===4);assert.ok((await page.evaluate(()=>window.__exports[3])).result.cancelled);assert.ok((await page.locator('.project-selection').textContent()).includes('已选 2'));
  await page.waitForSelector('.project-export:not(:disabled)');await page.locator('.project-export').click();await page.waitForFunction(()=>window.__exports.length===5);const selected=await page.evaluate(()=>window.__exports[4]);assert.equal(selected.result.conversations,2);assert.equal(selected.args[0].length,2);assert.ok(selected.args[1]);
  assert.equal(fs.readdirSync(selected.result.path,{recursive:true}).some(n=>String(n).includes('记忆索引')),false);
  await rpc('_verify_export',[selected]);assert.ok(!(await page.locator('.project-export-status').textContent()).includes('项目 '));
  await page.locator('.project-close').click();await page.locator('.project-dialog').waitFor({state:'detached'});
  await page.locator('#btn-settings').click();await page.locator('[data-k=lang][data-v=en]').click();await page.locator('.settings-close').click();await page.locator('.settings-dialog').waitFor({state:'detached'});
  await page.locator('#btn-project-search').click();await page.waitForSelector('.project-export:not(:disabled)');await page.setViewportSize({width:380,height:760});assert.equal(await page.locator('.project-dialog').evaluate(n=>n.scrollWidth>n.clientWidth),false);await page.screenshot({path:path.join(out,'preview-en-narrow.png')});
  await page.locator('.project-close').click();await page.locator('.project-dialog').waitFor({state:'detached'});await page.setViewportSize({width:1150,height:850});
  const cat=await rpc('get_catalog'),account=cat.accounts.find(a=>a.source==='claude');
  const accountOpts={scope:'account',src:'claude',account_id:account.id},accountPreview=await rpc('preview_export',[accountOpts]);
  const accountArgs=[{...accountOpts,preview_fingerprint:accountPreview.fingerprint}];
  const accountResult=await rpc('export_md',accountArgs),accountFiles=await rpc('_verify_export',[{method:'export_md',args:accountArgs,result:accountResult}]);
  assert.deepEqual(['conversations','projects','documents','memories'].map(k=>accountResult[k]),[1,1,1,1]);
  completionChecks.push({scope:accountOpts,apiOnly:true,...accountFiles});
  const scopes=[{scope:'all'},{scope:'source',src:'deepseek'},
   {scope:'year',src:'claude',year:'2026'},{scope:'month',src:'claude',ym:'2026-10'},{scope:'month',src:'grok',ym:'2026-10'}];
  // Select real home controls and verify the resulting API scope and published files.
  for(const opts of scopes){
   const n=await page.evaluate(()=>window.__exports.length);
   await page.locator('#btn-export').click();
   if(opts.src)await page.locator('[data-exp-src="'+opts.src+'"]').click();
   if(opts.scope==='year')await page.locator('[data-exp-year="'+opts.year+'"]').click();
   if(opts.scope==='month'){
    await page.locator('[data-exp-year="'+opts.ym.slice(0,4)+'"]').click();await page.locator('[data-exp-ym="'+opts.ym+'"]').click();
   }
   await page.waitForSelector('#btn-export-go:not(:disabled)');await page.locator('#btn-export-go').click();
   await page.waitForFunction(n=>window.__exports.length>n,n);const entry=await page.evaluate(()=>window.__exports.at(-1));
   for(const [key,value] of Object.entries(opts))assert.equal(entry.args[0][key],value);
   await verifyCompletion(entry,true);
   if(opts.scope==='source'){
    await page.setViewportSize({width:480,height:760});assert.equal(await page.locator('#statusbar').evaluate(n=>n.scrollWidth<=n.clientWidth+1),true);
    await page.screenshot({path:path.join(out,'materials-completion-en-narrow.png')});await page.setViewportSize({width:1150,height:850});
   }
  }
  const cancelFiles=fs.readdirSync(path.join(root,'exports')),cancelCount=await page.evaluate(()=>window.__exports.length);
  await rpc('_picker_mode',['cancel']);await page.locator('#btn-export').click();await page.waitForSelector('#btn-export-go:not(:disabled)');await page.locator('#btn-export-go').click();
  await page.waitForFunction(n=>window.__exports.length>n,cancelCount);assert.equal((await page.evaluate(()=>window.__exports.at(-1))).result.cancelled,true);
  await page.waitForFunction(()=>document.querySelector('#statusbar-msg').textContent==='Cancelled — nothing was changed');
  assert.deepEqual(fs.readdirSync(path.join(root,'exports')),cancelFiles);
  fs.writeFileSync(path.join(out,'completion-checks.json'),JSON.stringify({completionChecks,selectedExcludesMaterials:true,exactPublishedFiles:true,cancelAndFailureNoSuccess:true},null,2));
  assert.deepEqual(errors,[]);assert.equal(outbound,0);assert.equal(stderr,'');assert.deepEqual(await page.evaluate(()=>window.__t_missing),[]);
  fs.writeFileSync(path.join(out,'summary.json'),JSON.stringify({ok:true,realApi:true,realPlans:true,realExports:true,readonlyPreview:true,noPickerBeforeExport:true,materialsOnlyOption:true,emptyAccountExcluded:true,scopeIndependent:true,lateRepliesDiscarded:true,refreshInvalidatesPreview:true,previewFailureBlocksExport:true,busyLockAndClickGuard:true,monthLinkRulesKept:true,stalePlanRequiresReview:true,selectedAcrossQueries:true,noUnselectedMaterials:true,cancelPreservesSelection:true,bilingualNarrow:true,errors,outbound},null,2));console.log('Export preview: readonly actual plans, exact exports, scoped materials, stale/racing replies and bilingual selection: PASS');
 }finally{await browser.close();child.stdin.end();child.kill();}
})().catch(e=>{console.error(e);process.exitCode=1;});

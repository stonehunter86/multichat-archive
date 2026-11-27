"""Opt-in frozen Claude reference acceptance; explicitly marked synthetic roots only."""
import base64
import hashlib
import json
import os
from pathlib import Path
import time
import traceback

PNG=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a3ioAAAAASUVORK5CYII=')
PDF=b'%PDF-1.7\nSynthetic native document\x00\xff'


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def write(path,value):Path(path).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')


def prepare():
    import app,vault_registry
    from t11_selfcheck import root
    p=root()
    if os.environ['MCA_T11_PHASE']=='release154-write':
        vault=vault_registry.create(p,'vault');source=vault/'sources/Claude';(source/'files').mkdir()
        def ref(kind,uid,**extra):
            value=dict(type=kind,file_uuid=uid,flags=None,start_timestamp=None,stop_timestamp=None)
            if kind=='image':value['source']=None
            value.update(extra);return value
        blocks=[dict(type='text',text='Synthetic native references')]
        blocks.extend(ref('image','synthetic-image-'+str(i)) for i in range(31))
        blocks.extend([ref('document','synthetic-document',title='Synthetic document.pdf'),ref('document','synthetic-missing')])
        write(source/'conversations.json',[dict(uuid='synthetic-native-claude',name='Synthetic Claude references',
            created_at='2026-01-01T00:00:00Z',updated_at='2026-01-01T00:00:00Z',chat_messages=[
                dict(uuid='message',sender='human',content=blocks)])])
        (source/'files/synthetic-image-0.png').write_bytes(PNG)
        (source/'files/synthetic-document.pdf').write_bytes(PDF)
    app.LEGACY_VAULT=p/'vault'


def run(window,folder):
    import app,core,claude_files,grok_import,obsidian_export
    from t11_selfcheck import root
    p=root();phase=os.environ['MCA_T11_PHASE'];api=window._js_api
    result=dict(ok=False,phase=phase,checks=[],native_backend='edgechromium',synthetic_only=True)
    exe=Path(folder)/'MultiChatArchive-Test.exe';before=sha(exe)
    source=p/'vault/sources/Claude';detail=source/'conversations.json';input_before=sha(detail)
    image=source/'files/synthetic-image-0.png'
    def check(value,label):
        if not value:raise AssertionError(label)
        result['checks'].append(label)
    def wait(expression):
        limit=time.monotonic()+40
        while time.monotonic()<limit:
            try:
                if window.evaluate_js('Boolean('+expression+')'):return
            except Exception:pass
            time.sleep(.08)
        raise TimeoutError(expression)
    def click(selector):
        item='document.querySelector('+json.dumps(selector)+')'
        wait(item+' && !'+item+'.disabled');window.evaluate_js(item+'.click()')
    try:
        wait('window.pywebview?.api && document.querySelector("#btn-merge") && !document.querySelector("#btn-merge").disabled')
        check(app.APP_VERSION=='1.6.3测试版' and app.APP_BUILD_ID=='20261126-vault-launcher-163','frozen version and build match 1.6.3')
        check(app.ROOT==p/'vault','marked synthetic vault adopted')
        api._pick_dir=lambda initial:source
        api._pick_dirs=lambda initial:[api._pick_dir(initial)]
        if phase=='release154-write':
            click('#btn-merge');wait('document.querySelector(".import-target-dialog")')
            check(window.evaluate_js('(()=>{const s=document.querySelector(".import-target-dialog [name=target]"),o=s.options[0];return s.value==="" && o.disabled && o.hidden && o.selected;})()'),'placeholder initially selected but hidden and disabled')
            window.evaluate_js('var s=document.querySelector(".import-target-dialog [name=target]");s.value="new";s.dispatchEvent(new Event("change"));document.querySelector(".import-target-dialog input").value="Native Claude";')
            click('.import-target-dialog button[type=submit]')
            wait('!document.querySelector(".import-target-dialog") && !document.querySelector("#btn-merge").disabled && document.querySelector("[data-account-tab]")')
            library=core.load_library(app.DATA_JSON);check(len(library)==1 and library[0]['source']=='claude','Claude reference import commits')
            aid=library[0]['account_id']
        else:
            state=json.loads((p/'release154-state.json').read_text(encoding='utf-8'))
            check(sha(app.DATA_JSON)==state['master'],'restart retains exact archived bytes')
            aid=state['account'];library=core.load_library(app.DATA_JSON)
        master=sha(app.DATA_JSON);blocks=list(claude_files.blocks(library[0]))
        check(len(blocks)==33 and sum(b['claude_reference']['type']=='image' for b in blocks)==31,'all 31 image and 2 document references retained')
        check([grok_import.file_bytes(b) for b in blocks if grok_import.file_bytes(b) is not None]==[PNG,PDF],'original PNG and PDF bytes retained')
        check(sum(grok_import.file_bytes(b) is None for b in blocks)==31,'missing originals remain explicit references')
        detail_view=api.get_conversation(core.conversation_id(library[0]));check('data_b64' not in json.dumps(detail_view),'reader response omits embedded binary payload')
        wait('document.querySelector(".t-item")');window.evaluate_js('document.querySelector(".t-item").click()');wait('document.querySelector(".conv-header")')
        check('未找到可对应的本地原件（引用已保留）' in window.evaluate_js('document.querySelector("#app").textContent'),'native missing reference hint retained')
        click('.att[data-saved$=".png"]');wait('document.querySelector(".att-img")?.naturalWidth===1')
        check(window.evaluate_js('document.querySelector(".att-img").src.startsWith("file:")'),'native preview reads actual saved local image')
        click('.back');wait('document.querySelector(".conv-header")')
        repeat=api.scan_import(dict(source='claude',account_id=aid));check(repeat.get('skipped')==1,'reimport deduplicates references')
        check(sha(app.DATA_JSON)==master,'repeat preserves master bytes')
        image.unlink()
        try:
            check(api.scan_import(dict(source='claude',account_id=aid)).get('skipped')==1,'later missing original preserves archived image')
            check(sha(app.DATA_JSON)==master,'missing-source reimport preserves master')
        finally:image.write_bytes(PNG)
        image.write_bytes(PNG+b'conflict')
        try:
            check(bool(api.scan_import(dict(source='claude',account_id=aid)).get('error_code')),'conflicting bytes refused')
            check(sha(app.DATA_JSON)==master,'conflicting reimport preserves master')
        finally:image.write_bytes(PNG)
        original=detail.read_bytes();raw=json.loads(original);raw[0]['chat_messages'][0]['content'][1]['source']={}
        write(detail,raw)
        try:
            check(bool(api.scan_import(dict(source='claude',account_id=aid)).get('error_code')),'unknown reference variant refused')
            check(sha(app.DATA_JSON)==master,'unknown variant preserves master')
        finally:detail.write_bytes(original)
        for flat in (False,True):
            target=p/(phase+('-flat' if flat else '-md'))
            obsidian_export.export_library(core.load_library(app.DATA_JSON),target,flat=flat)
            files=[f.read_bytes() for f in target.rglob('*') if f.is_file()]
            check(PNG in files and PDF in files,'flat' if flat else 'account'+' export retains original bytes')
            text='\n'.join(f.decode('utf-8') for f in files if not f.startswith((PNG[:8],PDF[:5])))
            check('synthetic-missing' in text and '引用信息已保留' in text,'Markdown exports include missing reference metadata')
        report=api.get_diagnostic_report()
        check(report.get('report',{}).get('software',{}).get('version')=='1.6.3-test','diagnostic version follows current build')
        if phase=='release154-write':write(p/'release154-state.json',dict(master=master,account=aid))
        check(sha(detail)==input_before and image.read_bytes()==PNG,'synthetic input restored exactly')
        check(sha(exe)==before,'frozen EXE unchanged')
        check(not window.evaluate_js('window.__t_missing.length'),'native translations complete')
        result.update(ok=True,exe_sha256=before,placeholder_verified=phase=='release154-write',binary_fidelity=True,references=33)
    except Exception:result['error']=traceback.format_exc()
    finally:write(Path(folder)/('T11原生自检-'+phase+'.json'),result);window.destroy()

"""Frozen 1.5.3 acceptance using only explicitly marked synthetic fixtures."""
import hashlib
import json
import os
from pathlib import Path
import time
import traceback


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def write(path,value):Path(path).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')


def prepare():
    import app,vault_registry
    from t11_selfcheck import root
    p=root()
    if os.environ['MCA_T11_PHASE']=='release153-write':
        vault=vault_registry.create(p,'vault');source=vault/'sources/DeepSeek'
        (source/'data').mkdir();(p/'exports').mkdir()
        stamp='2026-01-01T00:00:00Z'
        def msg(mid,parent,role,fragments):return dict(id=mid,parent_id=parent,role=role,inserted_at=stamp,fragments=fragments)
        raw=dict(id='synthetic-native-ds',title='Synthetic native DeepSeek',pinned=False,inserted_at=stamp,updated_at=stamp,current_message_id=2,messages=[
            msg(1,None,'USER',[dict(type='REQUEST',content='Synthetic question')]),
            msg(2,1,'ASSISTANT',[dict(type='THINK',content='Synthetic reasoning',elapsed_secs=1),dict(type='READ_LINK',results=[]),dict(type='CONTENT_RISK',content='Synthetic notice',style='info'),dict(type='RESPONSE',content='Selected answer')]),
            msg(3,1,'ASSISTANT',[dict(type='RESPONSE',content='Unselected branch')])])
        write(source/'manifest.json',dict(export_format_version=3))
        write(source/'index.json',[dict({k:v for k,v in raw.items() if k in ('id','title','pinned','inserted_at','updated_at')},message_count=3)])
        write(source/'data/synthetic.json',raw)
    app.LEGACY_VAULT=p/'vault'


def run(window,folder):
    import app,core
    from t11_selfcheck import root
    p=root();phase=os.environ['MCA_T11_PHASE'];api=window._js_api
    result=dict(ok=False,phase=phase,checks=[],native_backend='edgechromium')
    exe=Path(folder)/'MultiChatArchive-Test.exe';before=sha(exe)
    source=p/'vault/sources/DeepSeek';detail=source/'data/synthetic.json';input_before=sha(detail)
    def check(value,label):
        if not value:raise AssertionError(label)
        result['checks'].append(label)
    def wait(expression):
        until=time.monotonic()+40
        while time.monotonic()<until:
            try:
                if window.evaluate_js('Boolean('+expression+')'):return
            except Exception:pass
            time.sleep(.08)
        raise TimeoutError(expression)
    def click(selector):
        n='document.querySelector('+json.dumps(selector)+')';wait(n+' && !'+n+'.disabled');window.evaluate_js(n+'.click()')
    def idle():wait('document.querySelector(".settings-body")?.getAttribute("aria-busy")==="false"')
    def filter(value):
        window.evaluate_js('var f=document.querySelector("[data-diagnostic=filter]");f.value='+json.dumps(value)+';f.dispatchEvent(new Event("change"));');idle()
    try:
        wait('window.pywebview?.api && document.querySelector("#btn-merge") && !document.querySelector("#btn-merge").disabled')
        check(app.APP_VERSION=='1.6.3测试版','frozen version is 1.6.3')
        check(app.ROOT==p/'vault','marked synthetic vault adopted')
        if phase=='release153-write':
            api._pick_dir=lambda initial:source
            api._pick_dirs=lambda initial:[api._pick_dir(initial)]
            click('#btn-merge');wait('document.querySelector(".import-target-dialog")')
            check(window.evaluate_js('document.querySelector(".import-target-dialog h2").textContent')=='选择导入账号','new account target dialog is frozen')
            window.evaluate_js('var s=document.querySelector(".import-target-dialog [name=target]");s.value="new";s.dispatchEvent(new Event("change"));document.querySelector(".import-target-dialog input").value="Native DS";')
            click('.import-target-dialog button[type=submit]')
            wait('!document.querySelector(".import-target-dialog") && !document.querySelector("#btn-merge").disabled && document.querySelector("[data-account-tab]")')
            library=core.load_library(app.DATA_JSON);check(len(library)==1 and library[0]['source']=='deepseek','frozen format3 directory imports')
            messages=library[0]['messages'];check(len(messages)==2 and messages[-1]['blocks'][-1]['text']=='Selected answer','current message chooses the selected branch')
            check(any(b.get('text')=='Synthetic notice' for b in messages[-1]['blocks']),'content-risk text retained')
            check('Native DS · 1篇对话' in window.evaluate_js('document.querySelector("[data-account-tab]").title'),'native account tooltip includes full count')
            aid=library[0]['account_id'];master=sha(app.DATA_JSON)
            check(api.scan_import(dict(source='deepseek',account_id=aid)).get('added')==0,'frozen reimport adds no duplicates')
            raw_bytes=detail.read_bytes();raw=json.loads(raw_bytes);raw['messages'][1]['fragments'].append(dict(type='FUTURE_NATIVE',content='synthetic'))
            write(detail,raw)
            try:check(api.scan_import(dict(source='deepseek',account_id=aid)).get('error_code')=='invalidBackup','unknown fragment remains blocked')
            finally:detail.write_bytes(raw_bytes)
            check(sha(app.DATA_JSON)==master,'reimport and rejection do not rewrite master')
            write(p/'release153-state.json',dict(master=master,input=input_before,account=aid))
        else:
            state=json.loads((p/'release153-state.json').read_text(encoding='utf-8'))
            check(sha(app.DATA_JSON)==state['master'],'restart retains archived messages and accounts')
            api._pick_dir=lambda initial:source
            check(api.scan_import(dict(source='deepseek',account_id=state['account'])).get('added')==0,'restart reimport still deduplicates')
            check(sha(app.DATA_JSON)==state['master'],'restart reimport keeps master bytes')
        click('#btn-settings');click('[data-settings-tab=storage]')
        wait('document.querySelector(".storage-status")?.textContent && document.querySelectorAll(".storage-category").length>=5')
        usage=api.get_backup_usage();check(usage.get('count',0)>=1 and usage['bytes']>0,'frozen backup usage reads automatic snapshots')
        click('[data-settings-tab=compatibility]');idle();filter('attention')
        check(window.evaluate_js('document.querySelector("[data-diagnostic=history]").options.length')>=1,'native attention filter finds rejection')
        selected=window.evaluate_js('document.querySelector("[data-diagnostic=history]").value');doc=api.get_diagnostic_report(selected)
        check(doc['report']['structure']['scan_format']==3,'enhanced diagnostic evidence is frozen')
        export_dir=p/'exports'/phase;export_dir.mkdir()
        click('[data-diagnostic=export]');api._pick_dir=lambda initial:export_dir;click('[data-diagnostic=confirm]');idle()
        check((export_dir/doc['filename']).read_text(encoding='utf-8')==doc['markdown'],'filtered export matches selected complete MD')
        filter('committed');check(window.evaluate_js('document.querySelector("[data-diagnostic=history]").options.length')>=1,'native success filter retains reports')
        check(sha(detail)==input_before,'synthetic input restored exactly')
        check(sha(exe)==before,'frozen EXE unchanged')
        check(not window.evaluate_js('window.__t_missing.length'),'native translations complete')
        result.update(ok=True,exe_sha256=before,synthetic_only=True)
    except Exception:result['error']=traceback.format_exc()
    finally:
        write(Path(folder)/('T11原生自检-'+phase+'.json'),result);window.destroy()

"""Frozen diagnostics acceptance, only reached through the marked T11 entry."""
import hashlib
import json
import os
from pathlib import Path
import threading
import time
import traceback

def root():
    from t11_selfcheck import root as checked_root
    return checked_root()

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,data):p.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')

def prepare():
    import app,vault_registry
    p=root()
    if os.environ['MCA_T11_PHASE'] in ('diagnostics-write','diagnostics-storage'):
        vault=vault_registry.create(p,'vault');vault_registry.create(p,'other')
        source=vault/'sources/Claude'
        raw=dict(uuid='diagnostic-synthetic',name='PRIVATE_TITLE_SENTINEL',chat_messages=[dict(uuid='message',sender='human',content=[dict(type='text',text='PRIVATE_BODY_SENTINEL')])])
        write(source/'conversations.json',[raw]);(p/'exports').mkdir()
    app.LEGACY_VAULT=p/'vault'

def run(window,folder):
    import app,diagnostic_reports as reports
    p=root();phase=os.environ['MCA_T11_PHASE'];api=window._js_api
    result=dict(ok=False,phase=phase,native_backend='edgechromium',checks=[])
    exe=Path(folder)/'MultiChatArchive-Test.exe';before_exe=sha(exe)
    release=threading.Event()
    def check(value,label):
        if not value:raise AssertionError(label)
        result['checks'].append(label)
    def wait(expression,timeout=35):
        until=time.monotonic()+timeout
        while time.monotonic()<until:
            try:
                if window.evaluate_js('Boolean('+expression+')'):return
            except Exception:pass
            time.sleep(.08)
        raise TimeoutError(expression)
    def click(selector):
        n='document.querySelector('+json.dumps(selector)+')';wait(n+' && !'+n+'.disabled')
        window.evaluate_js(n+'.click()')
    def idle():wait('document.querySelector(".settings-body")?.getAttribute("aria-busy")==="false"')
    def settings():click('#btn-settings');click('[data-settings-tab=compatibility]');idle()
    def value():return window.evaluate_js('document.querySelector("[data-diagnostic=history]").value')
    def select(report_id):
        window.evaluate_js('var s=document.querySelector("[data-diagnostic=history]");s.value='+json.dumps(report_id)+';s.dispatchEvent(new Event("change"));')
        idle()
    def export(report_id):
        doc=api.get_diagnostic_report(report_id)
        click('[data-diagnostic=export]')
        check(window.evaluate_js('document.querySelector(".diagnostic-md").textContent')==doc['markdown'],'preview matches selected complete MD')
        check(not list((p/'exports').glob(doc['filename'])),'preview itself did not write export')
        api._pick_dir=lambda initial:p/'exports'
        click('[data-diagnostic=confirm]');idle()
        check((p/'exports'/doc['filename']).read_text(encoding='utf-8')==doc['markdown'],'UI confirmation exports exactly one selected MD')
        check(not list((p/'exports').glob('*.json')),'no extra JSON or appendix')
    try:
        api._pick_dirs=lambda initial:([chosen] if (chosen:=api._pick_dir(initial)) is not None else [])
        wait('window.pywebview?.api && document.querySelector("#btn-merge") && !document.querySelector("#btn-merge").disabled')
        check(app.ROOT==p/'vault','startup adopts isolated registered vault')
        if phase=='diagnostics-storage':
            storage=p/'vault/diagnostics';storage.write_bytes(b'synthetic occupied history directory')
            source=p/'vault/sources/Claude/conversations.json';data=json.loads(source.read_text(encoding='utf-8'))
            data[0]['chat_messages'][0]['content'].insert(0,dict(type='future_diagnostic_counter',remaining=7))
            write(source,data);before_source=sha(source);master=sha(app.DATA_JSON)
            api._pick_dir=lambda initial:source.parent
            failed=api.scan_and_merge();check(failed.get('error_code')=='unknownBlocks','real import remains rejected')
            check(failed['diagnostic_report']['error_code']=='diagnosticSaveFailed','actual occupied storage reports save failure')
            draft=api.get_diagnostic_report();check(draft.get('available') and draft.get('saved') is False,'valid draft independent of unreadable history')
            settings();check(value()==draft['report_id'],'UI selects unsaved draft despite history error')
            check(window.evaluate_js('!document.querySelector(".diagnostic-history-warning").hidden'),'history warning visible')
            click('[data-diagnostic=export]')
            check(window.evaluate_js('document.querySelector(".diagnostic-md").textContent')==draft['markdown'],'complete draft preview')
            api._pick_dir=lambda initial:None;click('[data-diagnostic=confirm]');idle()
            check(not list((p/'exports').iterdir()),'cancelled draft export writes nothing')
            api._pick_dir=lambda initial:p/'exports';click('[data-diagnostic=confirm]');idle()
            check((p/'exports'/draft['filename']).read_text(encoding='utf-8')==draft['markdown'],'UI exports complete unsaved MD')
            check('仍未能将这份报告保存到仓库' in window.evaluate_js('document.querySelector(".diagnostic-status").textContent'),'export does not claim automatic retention success')
            check(api.get_diagnostic_status()['state']=='failed' and storage.read_bytes()==b'synthetic occupied history directory','storage failure and original file retained')
            click('.settings-close');wait('!document.querySelector(".settings-dialog")')
            api._diagnostic_draft=None;api._diagnostic_status={'state':'idle'}
            settings();check(window.evaluate_js('document.querySelector("[data-diagnostic=export]").disabled'),'unreadable history without draft disables export')
            check('未保存报告' in window.evaluate_js('document.querySelector(".diagnostic-result").textContent'),'no draft is distinguished from empty history')
            check(sha(app.DATA_JSON)==master and sha(source)==before_source,'draft fallback never changes primary archive or selected backup')
            result['n72_regression_passed']=True
        elif phase=='diagnostics-write':
            prior_path=p/'prior-diagnostic.md'
            prior=None
            if prior_path.is_file():
                prior_bytes=prior_path.read_bytes()
                prior=reports.parse(prior_bytes)
                check(prior['software']['version']=='1.5.1-test','fixture is a 1.5.1 report')
                reports.History(app.ROOT).persist(prior)
            api._pick_dir=lambda initial:p/'vault/sources/Claude'
            committed=api.scan_and_merge();check(committed.get('added')==1,'normal synthetic import succeeds')
            first=api.list_diagnostic_reports()['reports'][0]['report_id']
            history_before_cancel=api.list_diagnostic_reports()
            api._pick_dir=lambda initial:None
            click('#btn-merge')
            wait('!document.querySelector("#btn-merge").disabled && document.querySelector("#statusbar-msg").textContent.includes("已取消")')
            api._pick_dir=lambda initial:p/'vault/sources/Claude'
            click('#btn-merge');click('.import-target-dialog [data-cancel]')
            wait('!document.querySelector("#btn-merge").disabled && !document.querySelector(".import-target-dialog")')
            check(api.list_diagnostic_reports()==history_before_cancel and api.get_diagnostic_status()=={'state':'idle'},'picker and account cancellation leave no diagnostic')
            month,=api.get_operation_months()['months']
            check(api.read_operation_month(month)['content'].count('取消 / Cancelled')==2,'both cancellations leave one operation each')
            source=p/'vault/sources/Claude/conversations.json'
            data=json.loads(source.read_text(encoding='utf-8'));data[0]['chat_messages'][0]['content'].insert(0,dict(type='future_diagnostic_counter',attributes={'remaining':7,'flags':None}))
            write(source,data);before_source=sha(source);master=sha(app.DATA_JSON)
            original=reports.build
            def paused(*args,**kwargs):
                release.wait(15)
                return original(*args,**kwargs)
            reports.build=paused
            try:
                click('#btn-merge')
                wait('document.querySelector(".diagnostic-notice")?.textContent==="正在生成诊断报告…"')
                check(not window.evaluate_js('document.querySelector(".diagnostic-notice.saved")'),'generating is not saved success')
                release.set();wait('document.querySelector(".diagnostic-notice.saved")')
                wait('!document.querySelector("#btn-merge").disabled')
            finally:release.set();reports.build=original
            check(window.evaluate_js('document.querySelector(".diagnostic-notice").textContent')=='诊断报告已生成，在设置-诊断中查看','exact homepage saved text')
            check(window.evaluate_js('document.querySelectorAll("#statusbar button").length')==1,'only dismiss button on homepage notice')
            check(sha(app.DATA_JSON)==master and sha(source)==before_source,'failed import retains archive and input bytes')
            history=api.list_diagnostic_reports();check(history['total']==2+bool(prior),'success and failure both retained')
            latest=history['reports'][0]['report_id'];doc=api.get_diagnostic_report(latest)
            check(doc['report']['software']['build']==app.APP_BUILD_ID,'new report carries the current build identity')
            check('future_diagnostic_counter' in doc['markdown'] and 'remaining' in doc['markdown'],'single MD includes useful nested structure names')
            check(all(x not in doc['markdown'] for x in ('PRIVATE_TITLE_SENTINEL','PRIVATE_BODY_SENTINEL',str(source))),'shared MD excludes private values and complete paths')
            settings();check(value()==latest,'settings defaults to latest actual report')
            check(window.evaluate_js('document.querySelectorAll("[data-compat]").length')==0,'no maintenance controls')
            select(first);export(first)
            if prior is not None:
                select(prior['report_id']);export(prior['report_id'])
                check((p/'exports'/reports.filename(prior)).read_bytes()==prior_bytes,'1.5.1 report is still readable and exports byte-identically')
                result['legacy_history_verified']=True
            # Keep a record of the actual system-open call, then invoke it normally.
            opened=[];original_open=os.startfile
            def open_folder(path):opened.append(str(path));return original_open(path)
            os.startfile=open_folder
            try:click('[data-diagnostic=folder]');idle()
            finally:os.startfile=original_open
            check(opened==[str(p/'vault/diagnostics')],'folder button calls real system opener for current history root')
            check('error' not in window.evaluate_js('document.querySelector(".diagnostic-status").textContent').lower(),'folder UI completed')
            files={str(f.relative_to(p/'vault')):sha(f) for f in (p/'vault/diagnostics').rglob('*.md')}
            write(p/'diagnostic-state.json',dict(first=first,latest=latest,files=files,source=before_source,master=master,exe=before_exe))
        else:
            state=json.loads((p/'diagnostic-state.json').read_text(encoding='utf-8'))
            check(sha(app.DATA_JSON)==state['master'],'restart retains archive')
            check(all(sha(p/'vault'/name)==digest for name,digest in state['files'].items()),'all diagnostic history bytes retained across restart')
            settings();check(value()==state['latest'],'restart defaults to persisted latest report')
            if phase=='diagnostics-read':
                select(state['latest']);source=p/'vault/sources/Claude/conversations.json';held=source.with_suffix('.held');source.rename(held)
                try:export(state['latest'])
                finally:held.rename(source)
                check(sha(source)==state['source'],'history export does not need source or alter it')
            elif phase=='diagnostics-switch':
                click('.settings-close')
                api._pick_dir=lambda initial:p/'other'
                opened=api.open_vault(api._context_id);check(opened.get('ok'),'register other isolated vault')
                # Reload obtains the new context just like ordinary startup.
                window.evaluate_js('window.__diagReloadOld=true;location.reload()')
                wait('!window.__diagReloadOld && window.pywebview?.api && document.querySelector("#btn-merge") && !document.querySelector("#btn-merge").disabled')
                settings();check(api.list_diagnostic_reports()['total']==0,'other vault has no borrowed reports')
                check(window.evaluate_js('document.querySelector("[data-diagnostic=export]").disabled'),'empty other history disables export')
                click('.settings-close')
                rows=api.get_vault_state()['vaults'];original_id=next(r['id'] for r in rows if Path(r['path'])==p/'vault')
                window.evaluate_js('window.__diagBeforeSwitch=true')
                click('#vault-name');click('[data-vault-id="'+original_id+'"]')
                wait('!window.__diagBeforeSwitch && window.pywebview?.api && document.querySelector("#btn-merge") && !document.querySelector("#btn-merge").disabled && !document.querySelector("#btn-settings").disabled')
                settings();check(app.ROOT==p/'vault' and value()==state['latest'],'UI switches back to original history/default latest')
                check(all(sha(p/'vault'/n)==d for n,d in state['files'].items()),'switching never rewrites history')
        check(sha(exe)==before_exe,'EXE unchanged by diagnostics')
        check(not window.evaluate_js('window.__t_missing.length'),'no missing translations')
        result.update(ok=True,exe_sha256=before_exe,single_md=True,history_persisted=phase!='diagnostics-storage')
    except Exception:result['error']=traceback.format_exc()
    finally:
        release.set()
        write(Path(folder)/('T11原生自检-'+phase+'.json'),result)
        window.destroy()

"""Frozen backup-management and multi-root UI checks in a marked synthetic vault."""
import hashlib,json,os,time,traceback,zipfile
from pathlib import Path

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def write(path,value):Path(path).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')

def prepare():
    import app,core,vault_registry,backup_manager
    from t11_selfcheck import root
    p=root()
    if os.environ['MCA_T11_PHASE']=='release155-write':
        vault=vault_registry.create(p,'vault');disk=vault/'library/data.json'
        source=vault/'sources/Claude'
        for name in ('loose','packed','second'):(source/name).mkdir()
        def row(uid):return dict(uuid=uid,name='Native 155',created_at='2026-01-01T00:00:00Z',updated_at='2026-01-01T00:00:00Z',chat_messages=[dict(uuid='msg',sender='human',content=[dict(type='text',text='Synthetic 155')])])
        write(source/'loose/conversations.json',[row('one')]);write(source/'second/conversations.json',[row('two')])
        with zipfile.ZipFile(source/'packed/conversations-000.zip','w') as archive:archive.writestr('conversations.json',json.dumps([row('one')]))
        backup_manager.set_keep(disk,0)
        for n in range(8):
            old=core.load_library(disk)
            core.save_library(core.Archive([dict(uuid='snapshot-fixture',source='claude',name=str(n),messages=[])],old.catalog),disk)
        backup_manager.set_keep(disk,5)
    app.LEGACY_VAULT=p/'vault'

def run(window,folder):
    import app,core,backup_manager
    from t11_selfcheck import root
    p=root();api=window._js_api;phase=os.environ['MCA_T11_PHASE']
    result=dict(ok=False,phase=phase,checks=[],native_backend='edgechromium')
    exe=Path(folder)/'MultiChatArchive-Test.exe';exe_before=sha(exe)
    source=p/'vault/sources/Claude';roots=[source/'loose',source/'packed',source/'second',source/'loose']
    inputs={str(f):sha(f) for f in source.rglob('*') if f.is_file()}
    def check(value,label):
        if not value:raise AssertionError(label)
        result['checks'].append(label)
    def wait(expression):
        end=time.monotonic()+45
        while time.monotonic()<end:
            try:
                if window.evaluate_js('Boolean('+expression+')'):return
            except Exception:pass
            time.sleep(.08)
        raise TimeoutError(expression)
    def click(selector):
        code='document.querySelector('+json.dumps(selector)+')'
        wait(code+' && !'+code+'.disabled');window.evaluate_js(code+'.click()')
    try:
        wait('window.pywebview?.api && document.querySelector("#btn-merge") && !document.querySelector("#btn-merge").disabled')
        check(app.APP_VERSION=='1.6.3测试版','version 1.6.3')
        disk=app.DATA_JSON
        if phase=='release155-picker':
            selected=api._pick_dirs(source)
            check({p.resolve() for p in selected}=={(source/'loose').resolve(),(source/'second').resolve()},'actual Windows folder dialog returns both selected directories')
            check(all(sha(f)==digest for f,digest in inputs.items()),'picker leaves synthetic originals unchanged')
            result.update(ok=True,synthetic_only=True,actual_windows_folder_dialog=True)
            return
        if phase=='release155-write':
            check(api.get_backup_management()['count']==8,'eight synthetic snapshots before cleanup')
            click('#btn-settings');click('[data-settings-tab=storage]');wait('document.querySelector("[data-backup=keep]")?.value==="5" && !document.querySelector("[data-backup=preview]").disabled')
            check(window.evaluate_js('document.querySelector("[data-upgrade=true]")?.disabled'),'upgrade point cannot be unprotected')
            click('.backup-points summary')
            click('[data-backup=preview]');wait('document.querySelector("[data-backup=confirm]")')
            check(api.get_backup_management()['count']==8,'preview does not delete')
            click('[data-backup=confirm]');wait('document.querySelector(".backup-management-message")?.textContent.includes("2") && !document.querySelector("[data-backup=preview]").disabled')
            check(api.get_backup_management()['count']==6,'confirmed cleanup keeps five plus protected upgrade')
            click('.settings-close');wait('!document.querySelector(".settings-dialog")')
        else:
            saved=json.loads((p/'release155-state.json').read_text(encoding='utf-8'))
            check(sha(disk)==saved['primary'],'primary bytes persist after restart')
            check(api.get_backup_management()['keep']==5,'retention persists after restart')
        api._pick_dirs=lambda initial:roots
        click('#btn-merge');wait('document.querySelector(".import-target-dialog")')
        check(window.evaluate_js('document.querySelectorAll(".import-target-dialog fieldset").length')==2,'multiple roots and repeated path collapse to two distinct batches')
        check(window.evaluate_js('Array.from(document.querySelectorAll(".import-target-dialog fieldset")).every(n=>n.querySelectorAll("select").length===1)'),'one selector per backup')
        check(window.evaluate_js('(()=>{const a=document.querySelector(".sidebar-dialog-actions [type=submit]").getBoundingClientRect(),b=document.querySelector(".sidebar-dialog-actions [data-cancel]").getBoundingClientRect();return a.x<b.x;})()'),'confirm left and cancel right')
        if phase=='release155-write':
            window.evaluate_js('var f=document.querySelector(".import-target-dialog fieldset"),s=f.querySelector("select");s.value="new";s.dispatchEvent(new Event("change"));f.querySelector("input").value="Native155";f.querySelector("[data-apply-target]").click();')
        else:
            aid=next(a['id'] for a in api.get_catalog()['accounts'] if a['label']=='Native155')
            window.evaluate_js('var f=document.querySelector(".import-target-dialog fieldset"),s=f.querySelector("select");s.value='+json.dumps('account:'+aid)+';s.dispatchEvent(new Event("change"));f.querySelector("[data-apply-target]").click();')
        click('.import-target-dialog [type=submit]')
        if phase=='release155-write':click('[data-confirm-shared]')
        wait('!document.querySelector(".import-target-dialog") && !document.querySelector("#btn-merge").disabled')
        library=core.load_library(disk);accounts=[a for a in library.catalog['accounts'] if a['label']=='Native155']
        check(len(accounts)==1 and len([c for c in library if c.get('account_id')==accounts[0]['id']])==2,'actual multi-root import uses one explicit new account')
        if phase=='release155-read':check(sha(disk)==saved['primary'],'reimport does not change primary')
        else:write(p/'release155-state.json',dict(primary=sha(disk)))
        check(api.get_backup_management()['count']==6,'automatic cleanup retains five ordinary and upgrade')
        check(all(sha(f)==digest for f,digest in inputs.items()),'all selected originals unchanged')
        check(sha(exe)==exe_before,'frozen EXE unchanged')
        check(not window.evaluate_js('window.__t_missing.length'),'translations complete')
        result.update(ok=True,synthetic_only=True)
    except Exception:result['error']=traceback.format_exc()
    finally:
        write(Path(folder)/('T11原生自检-'+phase+'.json'),result);window.destroy()

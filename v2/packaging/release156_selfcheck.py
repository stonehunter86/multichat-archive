"""Frozen GPT inventory, compressed history and independent restore acceptance."""
import copy
import gzip
import hashlib
import json
import os
from pathlib import Path
import time
import traceback


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def tree(root):
    return {path.relative_to(root).as_posix():sha(path) for path in Path(root).rglob('*') if path.is_file()}


def write(path, value):
    Path(path).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')


def prepare():
    import app
    import vault_registry
    from t11_selfcheck import root
    base = root()
    if os.environ['MCA_T11_PHASE'] == 'release156-write':
        vault = vault_registry.create(base,'vault')
        source = vault/'sources/ChatGPT/new-inventory'
        source.mkdir()
        fixture = json.loads((base/'synthetic-gpt.json').read_text(encoding='utf-8'))
        fixture['id'] = 'native156-gpt'
        fixture['title'] = 'Native156 marker'
        raw = json.dumps([fixture]).encode()
        (source/'conversations-000.json').write_bytes(raw)
        write(source/'export_manifest.json',dict(version=1,manifest_file='export_manifest.json',
            export_files=[dict(path='conversations-000.json',size_bytes=len(raw))],
            logical_files={'conversations':dict(files=['conversations-000.json'],sharded=True,shard_count=1)}))
    app.LEGACY_VAULT = base/'vault'


def run(window, folder):
    import app
    import backup_codec
    import backup_manager as manager
    import core
    from t11_selfcheck import root
    base = root()
    phase = os.environ['MCA_T11_PHASE']
    api = window._js_api
    result = dict(ok=False,phase=phase,checks=[],synthetic_only=True)
    def check(value, label):
        if not value:
            raise AssertionError(label)
        result['checks'].append(label)
    def wait(expression, seconds=45):
        deadline = time.monotonic()+seconds
        while time.monotonic()<deadline:
            try:
                if window.evaluate_js('Boolean('+expression+')'):
                    return
            except Exception:
                pass
            time.sleep(.08)
        raise TimeoutError(expression)
    def click(selector):
        code = 'document.querySelector('+json.dumps(selector)+')'
        wait(code+' && !'+code+'.disabled')
        window.evaluate_js(code+'.click()')
    try:
        wait('window.pywebview?.api && document.querySelector("#btn-merge") && !document.querySelector("#btn-merge").disabled')
        check(app.APP_VERSION=='1.6.3测试版' and app.APP_BUILD_ID=='20261126-vault-launcher-163','frozen 1.6.3 identity')
        state_path = base/'release156-state.json'
        if phase == 'release156-write':
            source = base/'vault/sources/ChatGPT/new-inventory'
            source_bytes = tree(source)
            api._pick_dirs = lambda initial:[source]
            click('#btn-merge')
            wait('document.querySelector(".import-target-dialog")')
            window.evaluate_js('var s=document.querySelector(".import-target-dialog [name=target]");s.value="new";s.dispatchEvent(new Event("change"));document.querySelector(".import-target-dialog input").value="Native156";')
            click('.import-target-dialog [type=submit]')
            wait('!document.querySelector(".import-target-dialog") && !document.querySelector("#btn-merge").disabled')
            disk = app.DATA_JSON
            library = core.load_library(disk)
            check(len(library)==1 and library[0]['source']=='gpt','new GPT manifest imports through frozen UI')
            account = library[0]['account_id']
            check(tree(source)==source_bytes,'GPT source remains unchanged')
            for n in range(16):
                library[0]['name'] = 'Native156 marker '+str(n)
                core.save_library(library,disk,reason='import')
            check(manager.status(disk)['count']==11,'ten ordinary versions plus one pre-upgrade version')
            ordinary = next(row['id'] for row in manager.status(disk)['rows'] if not row['upgrade'])
            manager.protect(disk,ordinary,True)
            for n in range(16,32):
                library[0]['name'] = 'Native156 marker '+str(n)
                core.save_library(library,disk,reason='import')
            check(ordinary in {row['id'] for row in manager.status(disk)['rows']},'marked version survives sixteen later saves')
            manager.protect(disk,ordinary,False)
            library[0]['name'] = 'Native156 marker final'
            core.save_library(library,disk,reason='account_change')
            check(ordinary not in {row['id'] for row in manager.status(disk)['rows']},'unmarked old version follows ordinary retention')
            manager.set_keep(disk,20)
            for n in range(25):
                old = copy.deepcopy(library)
                old[0]['name'] = 'Legacy156 '+str(n)
                raw = json.dumps(dict(schema_version=2,catalog=old.catalog,conversations=old)).encode()
                digest = hashlib.sha256(raw).hexdigest()
                (disk.parent/'backups'/('data-'+digest+'.json')).write_bytes(raw)
            bad = disk.parent/'backups'/('data-'+'a'*64+'.json')
            bad.write_bytes(b'broken synthetic history')
            unrelated = disk.parent/'backups/unrelated.txt'
            unrelated.write_bytes(b'keep')
            primary = sha(disk)
            policy = (disk.parent/manager.STATE).read_bytes()
            api._lib = None
            click('#btn-settings')
            click('[data-settings-tab=storage]')
            wait('document.querySelectorAll(".storage-category").length>=5 && !document.querySelector("[data-history-convert]").disabled')
            check(window.evaluate_js('document.querySelector(".storage-status").textContent.includes("已统计")'),'native storage categories measured')
            click('.backup-points summary')
            # Actual native bridge cancellation while a file check is deliberately held.
            import threading
            entered, release = threading.Event(), threading.Event()
            original_valid = manager._valid
            def held_check(*args):
                entered.set()
                if not release.wait(10):
                    raise RuntimeError('Synthetic preview hold timeout')
                return original_valid(*args)
            before_preview = tree(base/'vault')
            manager._valid = held_check
            try:
                click('[data-history-convert]')
                wait('document.querySelector("[data-history-preview-cancel]") && document.querySelector(".history-conversion-preview").textContent.includes("正在检查")')
                check(entered.wait(2),'native background file check reached')
                check(api.get_history_preview(api._history_preview_job['token'])['state']=='running','native preview status stays responsive')
                click('[data-history-preview-cancel]')
                wait('document.querySelector(".history-conversion-preview").textContent.includes("正在取消")')
                release.set()
                wait('document.querySelector(".history-conversion-preview").textContent.includes("检查已取消") && !document.querySelector("[data-history-convert]").disabled')
                check(api._history_conversion_preview is None and tree(base/'vault')==before_preview,'native cancel publishes no plan and changes no file')
            finally:
                release.set()
                manager._valid = original_valid
            click('[data-history-convert]')
            wait('document.querySelector("[data-history-conversion-confirm]")')
            check(sha(disk)==primary and (disk.parent/manager.STATE).read_bytes()==policy,'conversion preview is zero-write')
            click('[data-history-conversion-confirm]')
            wait('document.querySelector(".backup-management-message").textContent.includes("已压缩 25") && !document.querySelector("[data-history-convert]").disabled')
            check(sha(disk)==primary and (disk.parent/manager.STATE).read_bytes()==policy,'conversion preserves primary and retention')
            check(bad.read_bytes()==b'broken synthetic history' and unrelated.read_bytes()==b'keep','bad and unrelated files retained')
            for path in (disk.parent/'backups').glob('*.json.gz'):
                backup_codec.consume(path,path.name[5:-8])
            check(len(list((disk.parent/'backups').glob('*.json')))==1,'all twenty-five eligible plain representations converted')
            chosen = next(row['id'] for row in manager.status(disk)['rows'] if not row['legacy'] and not row['upgrade'])
            original = tree(base/'vault')
            click('[data-history-detail="'+chosen+'"]')
            wait('Array.from(document.querySelectorAll(".history-details button")).some(b=>b.textContent==="预览还原为新仓库")')
            window.evaluate_js('Array.from(document.querySelectorAll(".history-details button")).find(b=>b.textContent==="预览还原为新仓库").click()')
            wait('document.querySelector("[data-history-name]")')
            window.evaluate_js('document.querySelector("[data-history-name]").value="Independent156"')
            destination = base/'restored'
            destination.mkdir()
            api._pick_dir = lambda initial:destination
            click('[data-history-restore-confirm]')
            wait('document.querySelector(".history-restore-result").textContent.includes("新仓库已建立")')
            check(tree(base/'vault')==original and app.ROOT==base/'vault','restore leaves all source bytes and active vault unchanged')
            window.evaluate_js('Array.from(document.querySelectorAll(".history-details button")).find(b=>b.textContent.includes("立即打开新仓库")).click()')
            wait('window.pywebview?.api && !document.querySelector(".settings-dialog") && document.querySelector("#btn-merge") && !document.querySelector("#btn-merge").disabled')
            check(app.ROOT==destination/'Independent156','new vault opens only after explicit click')
            check(len(api.get_conversations())==1 and len(api.search('native156'))==1,'independent vault browses and searches')
            exports = base/'independent-export'
            exports.mkdir()
            api._pick_dir = lambda initial:exports
            exported = api.export_md()
            check('error_code' not in exported and bool(list(exports.rglob('*.md'))),'independent vault exports Markdown')
            check(manager.status(app.DATA_JSON)['count']==0,'new vault history starts empty')
            check(tree(base/'vault')==original,'source still unchanged after opening and exporting new vault')
            write(state_path,dict(source_tree=original,source_primary=primary,new_path=str(app.ROOT),new_primary=sha(app.DATA_JSON),account=account))
        else:
            state = json.loads(state_path.read_text(encoding='utf-8'))
            if phase == 'release156-read':
                check(str(app.ROOT)==state['new_path'] and sha(app.DATA_JSON)==state['new_primary'],'restart resumes independent restored vault')
                check(len(api.get_conversations())==1 and len(api.search('native156'))==1,'restored vault remains readable after restart')
            else:
                original = next(row for row in api.get_vault_state()['vaults'] if Path(row['path'])==base/'vault')
                switched = api.switch_vault(original['id'],api._context_id)
                check(switched.get('ok'),'switch back to original registered vault')
                source = base/'vault/sources/ChatGPT/new-inventory'
                api._pick_dir = lambda initial:source
                api._pick_dirs = lambda initial:[source]
                check(api.scan_import(dict(source='gpt',account_id=state['account'])).get('added')==0,'GPT reimport still deduplicates after restart')
                check(sha(app.DATA_JSON)==state['source_primary'],'reimport preserves current primary')
                check(manager.status(app.DATA_JSON)['keep']==20,'retention twenty survives restart')
                # Reimport adds an operation record; compare the archive/history/source subset.
                check(all(sha(base/'vault'/name)==digest for name,digest in state['source_tree'].items() if not name.startswith('operations/') and name!='CHANGELOG.md'),'all prior archive and history bytes retained')
            check(not window.evaluate_js('window.__t_missing.length'),'native translations complete')
        result['ok'] = True
    except Exception:
        result['error'] = traceback.format_exc()
    finally:
        write(Path(folder)/('T11原生自检-'+phase+'.json'),result)
        window.destroy()

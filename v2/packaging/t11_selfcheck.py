"""Opt-in frozen test only. Marked synthetic root; production TRUSTED_KEYS stays empty.

The temporary signing key lives in memory. Public test material persists only in
this explicitly marked fixture, and is never read by a normal startup.
"""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import time
import traceback
import zipfile
import compat_reports

def root():
    path=Path(os.environ['MCA_T11_CHECK_ROOT']).resolve(strict=True)
    if (path/'synthetic-only.txt').read_text(encoding='utf-8')!='T11 isolated checks':raise RuntimeError('Marked T11 root required')
    home=Path(os.environ['MCA_T11_CHECK_HOME']).resolve()
    if not home.is_relative_to(path):raise RuntimeError('Isolated T11 home required')
    return path

def raw():
    return dict(uuid='t11-frozen-synthetic',name='T11 synthetic conversation',chat_messages=[dict(uuid='message',sender='human',content=[
        dict(type='verified_counter',remaining=7,flags=None),dict(type='text',text='Synthetic T11 body')])])

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def write(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')

def make_package(private):
    import core,import_engine as engine,import_rules as rules,rule_packages as packages
    from collections import Counter
    base=engine.builtin_snapshot();doc=rules.builtin_documents()[0]
    doc['metadata_rules'].append(dict(tag='frozen-counter',type_value='verified_counter',fields={'remaining':'finite_number','flags':'null'},action='metadata_count'))
    docs=list(base.documents);docs[0]=rules.canonical(doc)
    candidate=engine.Snapshot(base.engine_version,base.engine_digest,tuple(docs))
    stats=Counter();normalized=engine.normalize('claude',raw(),stats,snapshot=candidate)
    fixtures=dict(fixture_format=1,cases=[dict(case_id='frozen-counter',operation='normalize_conversation',input=raw(),expect=dict(status='accepted',metadata=1,unknown=0,normalized=normalized))])
    data={'rules.json':rules.canonical(doc),'fixtures.json':rules.canonical(fixtures)}
    manifest=dict(package_format=1,package_id='mca.claude.frozen-test',provider='claude',package_version='1.0.1',
        engine_min='1.0.0',engine_max_exclusive='2.0.0',required_capabilities=['claude.web.v1'],
        files=[dict(path=k,role='rules' if k=='rules.json' else 'fixtures',size=len(v),sha256=hashlib.sha256(v).hexdigest()) for k,v in data.items()])
    data['manifest.json']=rules.canonical(manifest)
    data['signature.json']=rules.canonical(dict(signature_format=1,algorithm='ed25519',key_id='test-only',manifest_sha256=hashlib.sha256(data['manifest.json']).hexdigest(),signature_base64=base64.b64encode(private.sign(packages.DOMAIN+data['manifest.json'])).decode()))
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w',zipfile.ZIP_DEFLATED) as z:
        for name,value in data.items():z.writestr(name,value)
    return stream.getvalue()

_store=None
_original_store=None
def use_test_store():
    global _store,_original_store
    import rule_packages as packages
    if _original_store is None:_original_store=packages.Store
    if packages.TRUSTED_KEYS:raise RuntimeError('Production trust must remain empty')
    key=(root()/'test-public.bin').read_bytes()
    _store=_original_store(Path(os.environ['MCA_T11_CHECK_HOME'])/'compatibility',trust={'test-only':packages.TrustKey(key,frozenset(packages.PROVIDERS))})
    packages.Store=lambda: _store

def prepare():
    import app,vault_registry as registry
    path=root();phase=os.environ['MCA_T11_PHASE']
    if phase.startswith('release160-'):
        import release160_selfcheck
        return release160_selfcheck.prepare()
    if phase.startswith('release156-'):
        import release156_selfcheck
        return release156_selfcheck.prepare()
    if phase.startswith('release155-'):
        import release155_selfcheck
        return release155_selfcheck.prepare()
    if phase.startswith('release154-'):
        import release154_selfcheck
        return release154_selfcheck.prepare()
    if phase.startswith('release153-'):
        import release153_selfcheck
        return release153_selfcheck.prepare()
    if phase.startswith('diagnostics-'):
        import diagnostic_selfcheck
        return diagnostic_selfcheck.prepare()
    if phase=='write':
        if (path/'vault').exists():raise RuntimeError('Fresh T11 fixture required')
        vault=registry.create(path,'vault')
        source=vault/'sources/Claude'
        write(source/'conversations.json',[raw()]);(path/'reports').mkdir()
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
        private=Ed25519PrivateKey.generate()
        (path/'test-public.bin').write_bytes(private.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw))
        (path/'candidate.zip').write_bytes(make_package(private))
        del private
    app.LEGACY_VAULT=path/'vault'
    if phase in ('read','restore','restart-builtin'):use_test_store()

def run(window,folder):
    import app,rule_packages as packages
    path=root();phase=os.environ['MCA_T11_PHASE'];api=window._js_api
    if phase.startswith('release160-'):
        import release160_selfcheck
        return release160_selfcheck.run(window,folder)
    if phase.startswith('release156-'):
        import release156_selfcheck
        return release156_selfcheck.run(window,folder)
    if phase.startswith('release155-'):
        import release155_selfcheck
        return release155_selfcheck.run(window,folder)
    if phase.startswith('release154-'):
        import release154_selfcheck
        return release154_selfcheck.run(window,folder)
    if phase.startswith('release153-'):
        import release153_selfcheck
        return release153_selfcheck.run(window,folder)
    if phase.startswith('diagnostics-'):
        import diagnostic_selfcheck
        return diagnostic_selfcheck.run(window,folder)
    result=dict(ok=False,phase=phase,native_backend='edgechromium',checks=[])
    exe=Path(folder)/'MultiChatArchive-Test.exe';before_exe=sha(exe)
    source=path/'vault/sources/Claude';before_input=sha(source/'conversations.json')
    def check(value,label):
        if not value:raise AssertionError(label)
        result['checks'].append(label)
    def wait(expression,timeout=50):
        limit=time.monotonic()+timeout
        while time.monotonic()<limit:
            try:
                if window.evaluate_js('Boolean('+expression+')'):return
            except Exception:pass
            time.sleep(.1)
        raise TimeoutError(expression)
    def evaluate(body):
        window.evaluate_js('window.__t11Reply=null;(async()=>{try{window.__t11Reply={value:await(async()=>{'+body+'})()};}catch(e){window.__t11Reply={error:String(e),stack:e.stack};}})();')
        wait('window.__t11Reply!==null');reply=window.evaluate_js('window.__t11Reply')
        if reply.get('error'):raise AssertionError(reply)
        return reply.get('value')
    def click(selector):
        n='document.querySelector('+json.dumps(selector)+')';wait(n+' && !'+n+'.disabled')
        window.evaluate_js(n+'.click()')
    def idle():wait('document.querySelector(".settings-body")?.getAttribute("aria-busy")==="false"')
    def settings():
        click('#btn-settings');click('[data-settings-tab="compatibility"]');idle()
    def no_maintenance():
        check(window.evaluate_js('document.querySelectorAll("[data-compat]").length')==0,'diagnostics excludes maintenance controls')
    def apply(preview):
        check(bool(preview.get('token')),'rule preview available')
        reply=api.confirm_import_rule_change(preview['token'],confirmed=True,recovery=True)
        check(not reply.get('error_code'),'explicit frozen rule API confirmation')
    try:
        wait('window.pywebview?.api && document.querySelector("#btn-merge") && !document.querySelector("#btn-merge").disabled')
        check(app.ROOT==path/'vault','real startup adopted isolated vault')
        check(dict(packages.TRUSTED_KEYS)=={},'production trust table empty')
        api._pick_dir=lambda initial:source
        api._pick_dirs=lambda initial:[api._pick_dir(initial)]
        if phase=='write':
            original=app.DATA_JSON.read_bytes()
            rejected=api.scan_and_merge();check(rejected.get('error_code')=='unknownBlocks','builtin unknown rejection')
            check(app.DATA_JSON.read_bytes()==original,'rejection master unchanged')
            shared=api.get_import_report();check(shared['available'] and shared['report']['outcome']=='rejected','actual rejected report')
            check(shared['report']['software']['version']==compat_reports.SOFTWARE_VERSION,'report current software identity')
            settings();no_maintenance();check(not api.get_import_compatibility()['external_signing_ready'],'production external signing disabled')
            check('verified_counter' not in shared['markdown'],'anonymous report hides names')
            diagnostic=api.get_diagnostic_report();check(diagnostic['available'] and diagnostic['report_id'] in [r['report_id'] for r in api.list_diagnostic_reports()['reports']],'single MD persisted')
            check('verified_counter' in diagnostic['markdown'],'single MD includes structural type')
            api._pick_dir=lambda initial:path/'reports'
            saved=api.export_diagnostic_report(diagnostic['report_id'],diagnostic['digest'])
            check(saved.get('saved') and len(list((path/'reports').glob('*.md')))==1 and not list((path/'reports').glob('*.json')),'single MD only exported')
            use_test_store();check(api.get_import_compatibility()['external_signing_ready'],'isolated test store only')
            original_picker=window.create_file_dialog
            window.create_file_dialog=lambda *args,**kwargs:[str(path/'candidate.zip')]
            preview=api.preview_import_rule_package()
            check(_store.status()['rules'][0]['origin']=='builtin','package preview did not activate')
            apply(preview);check(_store.status()['rules'][0]['origin']=='signed','frozen signed install and child selftest')
            window.create_file_dialog=original_picker
            api._pick_dir=lambda initial:source
            committed=api.scan_and_merge();check(committed.get('added')==1,'same original accepted after rule update')
            check(api.scan_and_merge().get('skipped')==1,'same original repeat skipped')
            check(api.get_import_report()['report']['rules'][0]['origin']=='signed','actual report signed snapshot')
            pending=api.scan_import();check(pending.get('needs_accounts'),'actual account wait lease')
            check(bool(api.preview_import_rule_restore(builtin=True).get('error_code')),'pending import blocks rule API')
            api.cancel_import_plan(pending['token']);check(not api.get_import_compatibility()['busy'],'explicit pending cancellation releases lease')
            check(api.scan_and_merge().get('skipped')==1,'cancelled wait did not corrupt archive')
            write(path/'state.json',dict(master=sha(app.DATA_JSON),source=before_input,exe=before_exe))
        else:
            state=json.loads((path/'state.json').read_text(encoding='utf-8'))
            check(sha(app.DATA_JSON)==state['master'],'archive retained across restart/program change')
            check(not api.get_import_report()['available'],'legacy observer memory cleared across process')
            check(api.list_diagnostic_reports()['total']>=1,'diagnostic MD history retained across process')
            if phase=='read':
                check(api.get_import_compatibility()['rules'][0]['origin']=='signed','signed rule survives restart/program change')
                check(api.scan_and_merge().get('skipped')==1,'signed reimport after restart')
                settings()
                active = window.evaluate_js('document.querySelector("[data-settings-tab=compatibility]")?.getAttribute("aria-current")')
                check(active == 'true', 'frozen settings compatibility tab')
            elif phase=='production':
                status=api.get_import_compatibility();check(not status['external_signing_ready'] and status['rules'][0]['origin']=='builtin','ordinary production refuses persisted test signer')
                check(bool(status['notices']),'production fallback is visible')
                check(api.scan_and_merge().get('error_code')=='unknownBlocks','no test trust on production startup')
                settings();no_maintenance();check(not api.get_import_compatibility()['external_signing_ready'],'production signing stays not-ready')
            elif phase=='restore':
                check(api.get_import_compatibility()['rules'][0]['origin']=='signed','restore starts with signed mapping')
                preview=api.preview_import_rule_restore(builtin=True);check(_store.status()['rules'][0]['origin']=='signed','restore preview did not activate')
                apply(preview);check(_store.status()['rules'][0]['origin']=='builtin','frozen builtin restore')
                check(api.scan_and_merge().get('error_code')=='unknownBlocks','same original rejected after restore')
            elif phase=='restart-builtin':
                check(api.get_import_compatibility()['rules'][0]['origin']=='builtin','builtin restore persists restart')
                check(api.scan_and_merge().get('error_code')=='unknownBlocks','restart builtin rejects unknown')
                settings()
            check(sha(app.DATA_JSON)==state['master'],'no primary rewrite from skipped/rejected import')
        check(sha(exe)==before_exe,'EXE unchanged by rule/report operations')
        check(sha(source/'conversations.json')==before_input,'original input unchanged')
        check(not window.evaluate_js('window.__t_missing.length'),'no missing translations')
        result.update(ok=True,exe_sha256=before_exe,source_sha256=before_input,production_trust_empty=True,
                      production_keys_created=False,private_keys_written=False,report_format=1)
    except Exception:result['error']=traceback.format_exc()
    finally:
        (Path(folder)/('T11原生自检-'+phase+'.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        window.destroy()

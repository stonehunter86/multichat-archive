"""Signed synthetic packages only. Test private keys exist in memory, never files."""
import base64
import copy
from dataclasses import replace
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
import warnings
from unittest.mock import patch
import zipfile
from collections import Counter

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'v2'))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
import core
import import_engine as engine
import import_rules as rules
import rule_packages as packages
import test_import as fixtures


def raw_conversation():
    return dict(uuid='signed-fixture',name='Synthetic',chat_messages=[dict(sender='human',content=[
        dict(type='verified_counter',remaining=2,flags=None),dict(type='text',text='synthetic body')])])


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='mca-rule-')
        self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.private=Ed25519PrivateKey.generate()
        public=self.private.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)
        self.trust={'test-only':packages.TrustKey(public,frozenset(rules.PROFILES))}
        self.store=packages.Store(self.root/'compatibility',trust=self.trust)

    def rule(self):
        doc=rules.builtin_documents()[0]
        doc['metadata_rules'].append(dict(tag='reviewed-counter',type_value='verified_counter',
            fields={'remaining':'finite_number','flags':'null'},action='metadata_count'))
        return doc

    def package(self,version='1.0.1',rule=None,fixtures_doc=None,manifest_change=None,key_id='test-only'):
        rule=self.rule() if rule is None else rule
        base=engine.builtin_snapshot();docs=list(base.documents);docs[0]=rules.canonical(rule)
        try:
            candidate=replace(base,documents=tuple(docs))
            stats=Counter();normalized=engine.normalize('claude',raw_conversation(),stats,snapshot=candidate)
        except ValueError:
            stats=Counter();normalized={}
        if fixtures_doc is None:
            fixtures_doc=dict(fixture_format=1,cases=[dict(case_id='new-counter',operation='normalize_conversation',
                input=raw_conversation(),expect=dict(status='accepted',metadata=1,unknown=0,normalized=normalized))])
        data={'rules.json':rules.canonical(rule),'fixtures.json':rules.canonical(fixtures_doc)}
        manifest=dict(package_format=1,package_id='mca.claude.synthetic',provider='claude',package_version=version,
            engine_min='1.0.0',engine_max_exclusive='2.0.0',required_capabilities=['claude.web.v1'],
            files=[dict(path=name,role='rules' if name=='rules.json' else 'fixtures',size=len(value),
                        sha256=hashlib.sha256(value).hexdigest()) for name,value in data.items()])
        if manifest_change:manifest_change(manifest)
        data['manifest.json']=rules.canonical(manifest)
        sig=self.private.sign(packages.DOMAIN+data['manifest.json'])
        data['signature.json']=rules.canonical(dict(signature_format=1,algorithm='ed25519',key_id=key_id,
            manifest_sha256=hashlib.sha256(data['manifest.json']).hexdigest(),signature_base64=base64.b64encode(sig).decode()))
        return self.zip(data)

    def zip(self,data):
        stream=io.BytesIO()
        with zipfile.ZipFile(stream,'w',compression=zipfile.ZIP_DEFLATED) as archive:
            for name,value in data.items():archive.writestr(name,value)
        return stream.getvalue()

    def mutate(self,data,name,transform):
        members=packages.archive_members(data);members[name]=transform(members[name]);return self.zip(members)

    def install(self,data=None):
        preview=self.store.preview(self.package() if data is None else data)
        return self.store.install(preview,confirmed=True)

    def restore(self,builtin=False):
        preview=self.store.preview_restore(builtin=builtin)
        return self.store.restore(builtin=builtin,confirmed=True,expected_digest=preview['current_digest'],
                                  expected_target_digest=preview['target_digest'])

    def error(self,code,action):
        with self.assertRaises(packages.PackageError) as raised:action()
        self.assertEqual(raised.exception.code,code)

    def test_signed_package_and_exact_manifest_bytes(self):
        data=self.package();verified=packages.verify(data,self.trust)
        self.assertEqual((verified.provider,verified.version),('claude','1.0.1'))
        altered=self.mutate(data,'manifest.json',lambda b:json.dumps(json.loads(b),indent=2).encode())
        self.error('RULE_SIGNATURE_INVALID',lambda:packages.verify(altered,self.trust))

    def test_default_production_has_no_test_trust_or_external_install(self):
        self.assertEqual(dict(packages.TRUSTED_KEYS),{})
        store=packages.Store(self.root/'production')
        self.assertFalse(store.status()['external_signing_ready'])
        self.error('RULE_SIGNING_NOT_READY',lambda:store.preview(self.package()))
        self.assertFalse(store.home.exists())

    def test_signature_unknown_revoked_wrong_platform_and_invalid(self):
        data=self.package();key=self.trust['test-only']
        for trust in [{},{'test-only':replace(key,revoked=True)},
                      {'test-only':replace(key,providers=frozenset({'grok'}))}]:
            self.error('RULE_UNTRUSTED_KEY',lambda:packages.verify(data,trust))
        broken=self.mutate(data,'signature.json',lambda b:rules.canonical(dict(json.loads(b),signature_base64='!')))
        self.error('RULE_SIGNATURE_INVALID',lambda:packages.verify(broken,self.trust))

    def test_file_digest_and_extra_manifest_keys_refused(self):
        data=self.package();altered=self.mutate(data,'rules.json',lambda b:b+b' ')
        self.error('RULE_CONTENT_CHANGED',lambda:packages.verify(altered,self.trust))
        malformed=self.package(manifest_change=lambda d:d.update(public_key='not allowed'))
        self.error('RULE_PACKAGE_INVALID',lambda:packages.verify(malformed,self.trust))

    def test_engine_range_and_unknown_capability(self):
        for change in [lambda d:d.update(engine_min='2.0.0',engine_max_exclusive='3.0.0'),
                       lambda d:d.update(required_capabilities=['claude.web.v1','unknown.operation'])]:
            self.error('RULE_ENGINE_UPDATE_REQUIRED',lambda:self.store.preview(self.package(manifest_change=change)))

    def test_zip_extra_paths_duplicates_links_encryption_and_limits(self):
        members=packages.archive_members(self.package())
        for bad in ['../rules.json','C:/rules.json','RULES.json','folder/','rules\\x.json']:
            changed=dict(members);changed[bad]=b'{}'
            with self.subTest(name=bad):
                self.error('RULE_PACKAGE_INVALID',lambda:packages.archive_members(self.zip(changed)))
        stream=io.BytesIO()
        with zipfile.ZipFile(stream,'w') as z:
            for name,data in members.items():
                info=zipfile.ZipInfo(name)
                if name=='rules.json':info.create_system=3;info.external_attr=(stat.S_IFLNK|0o777)<<16
                z.writestr(info,data)
        self.error('RULE_PACKAGE_INVALID',lambda:packages.archive_members(stream.getvalue()))
        duplicate=io.BytesIO()
        with zipfile.ZipFile(duplicate,'w') as z,warnings.catch_warnings():
            warnings.simplefilter('ignore',UserWarning)
            for name,value in members.items():z.writestr(name,value)
            z.writestr('rules.json',members['rules.json'])
        self.error('RULE_PACKAGE_INVALID',lambda:packages.archive_members(duplicate.getvalue()))
        encrypted=bytearray(self.zip(members));central=encrypted.find(b'PK\x01\x02')
        encrypted[6]|=1;encrypted[central+8]|=1
        self.error('RULE_PACKAGE_INVALID',lambda:packages.archive_members(bytes(encrypted)))
        stored=io.BytesIO()
        with zipfile.ZipFile(stored,'w',compression=zipfile.ZIP_STORED) as z:
            for name,value in members.items():z.writestr(name,value)
        corrupt=bytearray(stored.getvalue());corrupt[30+len('rules.json')]=ord('!')
        self.error('RULE_ZIP_INVALID',lambda:packages.archive_members(bytes(corrupt)))
        expanded=dict(members);expanded['rules.json']=b' '*262145
        self.error('RULE_RESOURCE_LIMIT',lambda:packages.archive_members(self.zip(expanded)))
        self.error('RULE_RESOURCE_LIMIT',lambda:packages.archive_members(b' '*4194305))

    def test_bad_rule_and_fixture_claim_never_changes_active(self):
        self.install();before=(self.store.home/'active.json').read_bytes()
        rule=self.rule();rule['ignore_unknown']=True
        self.error('RULE_DATA_INVALID',lambda:self.store.preview(self.package('1.0.2',rule)))
        data=self.package('1.0.2')
        cases=json.loads(packages.archive_members(data)['fixtures.json'])
        cases['cases'][0]['expect']['normalized']['name']='false claim'
        self.error('RULE_SELFTEST_FAILED',lambda:self.store.preview(self.package('1.0.2',fixtures_doc=cases)))
        self.assertEqual(before,(self.store.home/'active.json').read_bytes())

    def test_engine_controls_reject_ambiguous_identification(self):
        rule=self.rule();rule['input']['required_keys']=[]
        self.error('RULE_SELFTEST_FAILED',lambda:self.store.preview(self.package(rule=rule)))
        self.assertFalse((self.store.home/'active.json').exists())

    def test_selftest_worker_timeout_is_a_rejection(self):
        with patch.object(packages.subprocess,'run',side_effect=subprocess.TimeoutExpired('synthetic',12)):
            self.error('RULE_SELFTEST_LIMIT',lambda:self.store.preview(self.package()))
        self.assertFalse((self.store.home/'active.json').exists())

    def test_preview_is_read_only_and_install_requires_review(self):
        preview=self.store.preview(self.package())
        self.assertEqual(preview.describe()['change'],'install')
        self.assertFalse((self.store.home/'active.json').exists())
        self.assertFalse((self.store.home/'packages').exists())
        self.error('RULE_CONFIRMATION_REQUIRED',lambda:self.store.install(preview))
        result=self.store.install(preview,confirmed=True)
        self.assertTrue(result['changed'])
        self.assertEqual(self.store.snapshot().describe()['rules'][0]['origin'],'signed')

    def test_rule_only_update_accepts_new_metadata_and_keeps_program_bytes(self):
        before={name:hashlib.sha256((ROOT/'v2'/name).read_bytes()).hexdigest()
                for name in ('core.py','import_engine.py','rule_packages.py')}
        stats=Counter();engine.normalize('claude',raw_conversation(),stats,snapshot=self.store.snapshot())
        self.assertTrue(core.unknown_blocks(stats))
        self.install();stats=Counter()
        result=engine.normalize('claude',raw_conversation(),stats,snapshot=self.store.snapshot())
        self.assertFalse(core.unknown_blocks(stats));self.assertEqual(stats['metadata:verified_counter'],1)
        self.assertEqual(result['messages'][0]['blocks'],[dict(t='text',text='synthetic body')])
        self.assertEqual(before,{name:hashlib.sha256((ROOT/'v2'/name).read_bytes()).hexdigest() for name in before})

    def test_installed_rule_is_shared_by_actual_gui_preflight_commit_and_cli(self):
        source=self.root/'actual-input';source.mkdir()
        (source/'conversations.json').write_bytes(rules.canonical([raw_conversation()]))
        helper=fixtures.ImportTests();helper.root=self.root;helper.src=source
        api,_=helper.api();self.addCleanup(api.cancel_pending_import)
        with patch.object(engine,'begin_import',self.store.begin_import):
            refused=api.scan_import(dict(source='claude',new_label='Synthetic signed'))
            self.assertEqual(refused.get('error_code'),'invalidBackup')
            self.assertFalse(api._library.__globals__['DATA_JSON'].exists())
            self.install()
            result=api.scan_import(dict(source='claude',new_label='Synthetic signed'))
            self.assertEqual(result.get('added'),1,result)
            repeated=api.scan_import(dict(source='claude',account_id=result['account_id']))
            self.assertEqual(repeated.get('skipped'),1,repeated)
            cli=helper.cli()
            with patch.object(sys,'argv',['cli.py','--src',str(source)]),patch.object(sys,'stdout',io.StringIO()):
                cli.main()
            archived=core.load_library(cli.DATA_JSON)
            self.assertEqual(len(archived),1)
            self.assertEqual(archived[0]['messages'][0]['blocks'],[dict(t='text',text='synthetic body')])

    def test_install_same_bytes_noop_conflict_after_restore_and_downgrade(self):
        data=self.package();self.install(data)
        preview=self.store.preview(data);self.assertEqual(preview.change,'unchanged')
        self.assertFalse(self.store.install(preview,confirmed=True)['changed'])
        self.install(self.package('1.0.2'))
        old=self.store.preview(data);self.assertEqual(old.change,'downgrade')
        self.error('RULE_DOWNGRADE_REQUIRES_RECOVERY',lambda:self.store.install(old,confirmed=True))
        self.store.install(old,confirmed=True,recovery=True)
        self.restore(builtin=True)
        rule=self.rule();rule['metadata_rules'][1]['tag']='other-tag'
        self.error('RULE_VERSION_CONFLICT',lambda:self.store.preview(self.package(rule=rule)))

    def test_stale_preview_does_not_replace_newer_mapping(self):
        old=self.store.preview(self.package())
        self.install(self.package('1.0.2'))
        before=(self.store.home/'active.json').read_bytes()
        self.error('RULE_PREVIEW_EXPIRED',lambda:self.store.install(old,confirmed=True))
        self.assertEqual(before,(self.store.home/'active.json').read_bytes())

    def test_restore_previous_and_builtin_are_atomic_whole_maps(self):
        self.install();v1=self.store.snapshot().digest
        self.install(self.package('1.0.2'));v2=self.store.snapshot().digest
        self.assertNotEqual(v1,v2)
        result=self.restore()
        self.assertEqual(result['snapshot']['snapshot'],v1)
        self.restore(builtin=True)
        self.assertEqual(self.store.snapshot().digest,engine.builtin_snapshot().digest)

    def test_restore_preview_shows_target_and_rejects_target_pointer_change(self):
        self.install();self.install(self.package('1.0.2'))
        preview=self.store.preview_restore()
        self.assertEqual(preview['from_rules'][0]['version'],'1.0.2')
        self.assertEqual(preview['to_rules'][0]['version'],'1.0.1')
        pointer=self.store.home/'active.json';doc=json.loads(pointer.read_bytes())
        doc['previous']={p:None for p in rules.PROFILES};pointer.write_bytes(rules.canonical(doc))
        self.error('RULE_PREVIEW_EXPIRED',lambda:self.store.restore(confirmed=True,
            expected_digest=preview['current_digest'],expected_target_digest=preview['target_digest']))
        self.assertEqual(self.store.snapshot().describe()['rules'][0]['version'],'1.0.2')

    def test_current_package_corruption_falls_back_visibly(self):
        self.install();v1=self.store.snapshot().digest
        self.install(self.package('1.0.2'));doc=json.loads((self.store.home/'active.json').read_bytes())
        digest=doc['active']['claude'];(self.store.home/'packages'/(digest+'.zip')).write_bytes(b'broken')
        snap=self.store.snapshot()
        self.assertEqual(snap.digest,v1);self.assertIn('RULE_FELL_BACK_PREVIOUS',snap.notices)

    def test_corrupt_pointer_uses_backup_and_missing_packages_use_builtin(self):
        self.install();v1=self.store.snapshot().digest;self.install(self.package('1.0.2'))
        (self.store.home/'active.json').write_bytes(b'broken')
        self.assertEqual(self.store.snapshot().digest,v1)
        self.assertIn('RULE_FELL_BACK_BACKUP',self.store.snapshot().notices)
        (self.store.home/'active.previous.json').write_bytes(b'broken')
        self.assertEqual(self.store.snapshot().digest,engine.builtin_snapshot().digest)
        self.assertIn('RULE_FELL_BACK_BUILTIN',self.store.snapshot().notices)

    def test_missing_active_pointer_recovers_whole_backup_map(self):
        self.install();expected=self.store.snapshot().digest;self.install(self.package('1.0.2'))
        (self.store.home/'active.json').unlink()
        restarted=packages.Store(self.store.home,trust=self.trust)
        self.assertEqual(restarted.snapshot().digest,expected)
        self.assertIn('RULE_FELL_BACK_BACKUP',restarted.snapshot().notices)

    def test_failure_before_pointer_commit_retains_old_map(self):
        self.install();before=(self.store.home/'active.json').read_bytes()
        preview=self.store.preview(self.package('1.0.2'));original=core.atomic_write
        def injected(path,data):
            if Path(path).name=='active.json':raise OSError('synthetic failure')
            return original(path,data)
        with patch.object(core,'atomic_write',side_effect=injected),self.assertRaises(OSError):
            self.store.install(preview,confirmed=True)
        self.assertEqual(before,(self.store.home/'active.json').read_bytes())
        self.assertEqual(self.store.snapshot().describe()['rules'][0]['version'],'1.0.1')

    def test_forced_install_termination_before_and_after_atomic_pointer(self):
        self.install();data=self.package('1.0.2');archive=self.root/'candidate.zip';archive.write_bytes(data)
        public=base64.b64encode(self.trust['test-only'].public_key).decode()
        code="""import sys,time,base64;from pathlib import Path
sys.path.insert(0,sys.argv[1]);import rule_packages,core
trust={'test-only':rule_packages.TrustKey(base64.b64decode(sys.argv[4]),frozenset({'claude'}))}
store=rule_packages.Store(sys.argv[2],trust=trust);preview=store.preview(Path(sys.argv[3]))
original=core.atomic_write
def injected(path,data):
    if Path(path).name=='active.json':
        if sys.argv[6]=='after':original(path,data)
        Path(sys.argv[5]).write_text('ready')
        while True:time.sleep(.1)
    return original(path,data)
core.atomic_write=injected;store.install(preview,confirmed=True)
"""
        import time
        for phase,expected in [('before','1.0.1'),('after','1.0.2')]:
            ready=self.root/(phase+'.ready')
            process=subprocess.Popen([sys.executable,'-X','utf8','-B','-c',code,str(ROOT/'v2'),str(self.store.home),
                str(archive),public,str(ready),phase],creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            try:
                end=time.monotonic()+10
                while not ready.exists() and process.poll() is None and time.monotonic()<end:time.sleep(.02)
                self.assertTrue(ready.exists(),phase)
            finally:
                if process.poll() is None:process.kill()
                process.wait(timeout=5)
            restarted=packages.Store(self.store.home,trust=self.trust)
            self.assertEqual(restarted.snapshot().describe()['rules'][0]['version'],expected)

    def test_worker_writes_verdict_without_stdout_and_cyclic_fixture_is_bounded(self):
        data=self.package();package=packages.verify(data,self.trust);base=engine.builtin_snapshot()
        docs=list(base.documents);docs[0]=package.rules;candidate=replace(base,documents=tuple(docs))
        request=self.root/'worker.json'
        request.write_bytes(rules.canonical(dict(documents=[json.loads(d) for d in candidate.documents],
            provider='claude',fixtures=json.loads(package.fixtures))))
        code="""import sys;sys.path.insert(0,sys.argv[1]);import rule_selftest
sys.stdout=None;sys.argv=['worker',sys.argv[2]];rule_selftest.main()
"""
        result=subprocess.run([sys.executable,'-X','utf8','-B','-c',code,str(ROOT/'v2'),str(request)],timeout=15)
        self.assertEqual(result.returncode,0);self.assertEqual(request.with_suffix('.result').read_bytes(),b'RULE_SELFTEST_OK')
        cyclic=dict(uuid='cyclic',chat_messages=[dict(uuid='loop',parent_message_uuid=None),
                                               dict(uuid='loop',parent_message_uuid='loop')])
        cases=json.loads(package.fixtures);cases['cases'][0]['input']=cyclic
        bad=self.package('1.0.2',fixtures_doc=cases)
        with self.assertRaises(packages.PackageError) as raised:self.store.preview(bad)
        self.assertIn(raised.exception.code,('RULE_SELFTEST_FAILED','RULE_SELFTEST_LIMIT'))
        self.assertFalse((self.store.home/'active.json').exists())

    def test_import_lease_blocks_install_restore_and_releases_on_close(self):
        preview=self.store.preview(self.package())
        with self.store.begin_import() as lease:
            self.error('RULE_BUSY',lambda:self.store.install(preview,confirmed=True))
            self.error('RULE_BUSY',lambda:self.store.restore(builtin=True,confirmed=True,expected_digest=lease.snapshot.digest))
        self.assertTrue(self.store.install(preview,confirmed=True)['changed'])

    def test_cross_process_lease_blocks_and_kill_releases(self):
        ready=self.root/'ready.txt'
        code="""import sys,time;from pathlib import Path
sys.path.insert(0,sys.argv[1]);import rule_packages
lease=rule_packages.Store(sys.argv[2]).begin_import()
Path(sys.argv[3]).write_text('ready');time.sleep(30)
"""
        process=subprocess.Popen([sys.executable,'-X','utf8','-B','-c',code,str(ROOT/'v2'),str(self.store.home),str(ready)],
                                 creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        self.addCleanup(lambda:process.poll() is None and process.kill())
        import time
        end=time.monotonic()+8
        while not ready.exists() and time.monotonic()<end:time.sleep(.02)
        self.assertTrue(ready.exists())
        self.error('RULE_BUSY',lambda:self.store.begin_import())
        process.kill();process.wait(timeout=5)
        with self.store.begin_import():pass

    def test_new_process_uses_same_shared_mapping_after_program_directory_change(self):
        self.install();expected=self.store.snapshot().digest
        payload=base64.b64encode(self.trust['test-only'].public_key).decode()
        code="""import sys,base64
sys.path.insert(0,sys.argv[1]);import rule_packages
trust={'test-only':rule_packages.TrustKey(base64.b64decode(sys.argv[3]),frozenset({'claude'}))}
print(rule_packages.Store(sys.argv[2],trust=trust).snapshot().digest)
"""
        elsewhere=self.root/'other-program';elsewhere.mkdir()
        got=subprocess.check_output([sys.executable,'-X','utf8','-B','-c',code,str(ROOT/'v2'),str(self.store.home),payload],
                                    cwd=elsewhere,text=True,encoding='utf-8').strip()
        self.assertEqual(got,expected)

    def test_source_fingerprint_rejects_edit_addition_and_has_no_main_writes(self):
        source=self.root/'input';source.mkdir();(source/'conversations.json').write_text('[]')
        (source/'auth.json').write_text('private');before=(source/'auth.json').read_bytes()
        with self.store.begin_import() as lease:
            lease.bind([source]);lease.verify()
            (source/'conversations.json').write_text('[ ]')
            self.error('SOURCE_CHANGED',lambda:lease.verify())
            (source/'conversations.json').write_text('[]');(source/'new.json').write_text('{}')
            self.error('SOURCE_CHANGED',lambda:lease.verify())
            lease.verify(additions=(str(source.resolve()),))
        self.assertEqual(before,(source/'auth.json').read_bytes())

    def test_extensionless_asset_and_author_named_supplement_are_fingerprinted(self):
        source=self.root/'input';source.mkdir()
        asset=source/'prod-mc-asset-server'/'synthetic'/'content';asset.parent.mkdir(parents=True)
        asset.write_bytes(b'asset-one')
        project=source/'projects';project.mkdir();(project/'author.json').write_text('{}')
        (project/'auth.json').write_text('{}');private=source/'prod-mc-auth-mgmt-api.json';private.write_text('never read')
        original=Path.open
        def guarded(path,*args,**kwargs):
            if path==private:raise AssertionError('Unrelated private metadata opened')
            return original(path,*args,**kwargs)
        with patch.object(Path,'open',guarded):
            fingerprint=packages.source_fingerprint(source)
        self.assertIsNotNone(fingerprint['projects/author.json'][1])
        self.assertIsNotNone(fingerprint['projects/auth.json'][1])
        with self.store.begin_import() as lease:
            lease.bind([source]);asset.write_bytes(b'asset-two')
            self.error('SOURCE_CHANGED',lambda:lease.verify())

    def test_linked_input_root_is_refused_before_resolving_it(self):
        source=self.root/'input';source.mkdir()
        with patch.object(Path,'is_junction',lambda p:p==source):
            self.error('SOURCE_LINKED',lambda:packages.source_fingerprint(source))


class ImportIntegrationTests(unittest.TestCase):
    setUp=fixtures.ImportTests.setUp
    json_file=fixtures.ImportTests.json_file
    api=fixtures.ImportTests.api
    snapshot=fixtures.ImportTests.snapshot
    assert_only_failure_record=fixtures.ImportTests.assert_only_failure_record

    def test_account_wait_holds_gate_and_cancel_invalidates_plan(self):
        self.json_file('conversations.json',[fixtures.claude()]);api,_=self.api()
        preview=api.scan_import();self.assertTrue(preview.get('needs_accounts'),preview)
        self.addCleanup(api.cancel_pending_import)
        store=packages.Store()
        with self.assertRaisesRegex(packages.PackageError,'RULE_BUSY'):store.begin_import()
        self.assertTrue(api.cancel_import_plan(preview['token'])['cancelled'])
        with store.begin_import():pass
        self.assertIn('error_code',api.commit_import_plan(preview['token'],[]))

    def test_changed_source_between_account_confirmation_and_commit_is_refused(self):
        path=self.json_file('conversations.json',[fixtures.claude()]);api,_=self.api()
        preview=api.scan_import();self.assertTrue(preview.get('needs_accounts'),preview)
        self.addCleanup(api.cancel_pending_import)
        row=fixtures.claude();row['name']='changed after preflight';path.write_text(json.dumps([row]))
        before=self.snapshot()
        result=api.commit_import_plan(preview['token'],[dict(key='0',account_id='')])
        self.assertEqual(result.get('error_code'),'invalidBackup',result)
        self.assertIn('SOURCE_CHANGED',result['detail']);self.assert_only_failure_record(before)


if __name__=='__main__':unittest.main()

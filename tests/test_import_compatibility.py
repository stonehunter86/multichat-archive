"""Reviewed Claude/Grok compatibility, actual API transactions and build identity."""
import ast
import copy
import json
from pathlib import Path
import re
import tempfile
import unittest
import zipfile

import test_import as fixtures
import test_catalog as materials
import test_grok_import as grok_fixture
import core
import catalog
import grok_import
import obsidian_export
from collections import Counter

ROOT=Path(__file__).resolve().parents[1]

class CompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.src=self.root/'input';self.src.mkdir()

    def legacy(self):
        return dict(account_uuid='PRIVATE_ACCOUNT',conversations_memory='Global legacy needle',
                    project_memories={'p':'Project legacy needle'})

    def mixed(self):
        return dict(self.legacy(),memory_files=[
            dict(path='/profile.md',content='Profile needle',updated_at='2026-08-19T00:00:00Z'),
            dict(path='/areas/synthetic.md',content='Area needle',updated_at='2026-09-03T00:00:00Z')])

    def write(self,obj,zipped=False):
        if zipped:
            path=self.src/'memories-000.zip'
            with zipfile.ZipFile(path,'w') as z:z.writestr('memories/synthetic.json',json.dumps(obj))
        else:
            path=self.src/'memories.json';path.write_text(json.dumps(obj),encoding='utf-8')
        return path

    def api(self):
        if not (self.src/'conversations.json').exists():
            (self.src/'conversations.json').write_text('[]',encoding='utf-8')
        f=fixtures.ImportTests();f.root=self.root;f.src=self.src
        api,_=f.api();lib,a=catalog.create_account(core.Archive(),'claude','Synthetic account')
        core.save_library(lib,api._library.__globals__['DATA_JSON'])
        return api,a

    def tree(self):
        return {p.relative_to(self.root).as_posix():p.read_bytes() for p in self.root.rglob('*') if p.is_file()
                and p.relative_to(self.root).parts[0] not in ('operations','diagnostics')}

    def test_legacy_array_json_and_zip_keep_both_memories_without_account_metadata(self):
        path=self.write([self.legacy()]);before=path.read_bytes()
        plain=catalog.load_supplements(self.src)
        self.assertEqual(len(plain['memories']),2);self.assertEqual(path.read_bytes(),before)
        self.assertEqual({m['scope'] for m in plain['memories']},{'global','project'})
        self.assertEqual({m['updated_at'] for m in plain['memories']},{''})
        self.assertNotIn('PRIVATE_ACCOUNT',json.dumps(plain))
        path.unlink();self.write([self.legacy()],True)
        zipped=catalog.load_supplements(self.src)
        self.assertEqual(plain['memories'],zipped['memories'])

    def test_reviewed_twelve_path_layouts_preserve_exact_content_time_and_path(self):
        paths=['/profile.md']+['/'+folder+'/synthetic-'+str(i)+'.md'
            for folder,count in [('areas',4),('people',3),('topics',4)] for i in range(count)]
        rows=[dict(path=p,content='Exact **text**\n\n'+str(i),updated_at='2026-09-03T01:02:03Z') for i,p in enumerate(paths)]
        self.write(dict(memory_files=rows));parsed=catalog.load_supplements(self.src)['memories']
        self.assertEqual([dict(path=m['path'],content=m['content'],updated_at=m['updated_at']) for m in parsed],rows)
        self.assertTrue(all(m['scope']=='global' and m['project_uuid']=='' for m in parsed))
        self.assertEqual([m['uuid'] for m in parsed],paths)

    def test_mixed_fields_have_separate_stable_identity_even_when_content_matches(self):
        obj=self.mixed();obj['memory_files'][0]['content']=obj['conversations_memory']
        self.write(obj);parsed=catalog.load_supplements(self.src)
        self.assertEqual(len(parsed['memories']),4)
        self.assertEqual(len({m['uuid'] for m in parsed['memories']}),4)
        lib,a=catalog.create_account(core.Archive(),'claude','A')
        lib,_=catalog.merge_supplements(lib,parsed,a['id']);before=copy.deepcopy(lib.catalog)
        repeated,counts=catalog.merge_supplements(lib,catalog.load_supplements(self.src),a['id'])
        self.assertEqual(counts['memories'],dict(added=0,updated=0,skipped=4))
        self.assertEqual(repeated.catalog,before)
        lib,b=catalog.create_account(lib,'claude','B')
        lib,_=catalog.merge_supplements(lib,parsed,b['id'])
        self.assertEqual(len(lib.catalog['memories']),8)
        self.assertEqual(len({catalog.identity('memories',m) for m in lib.catalog['memories']}),8)

    def test_actual_api_import_restart_search_export_and_repeat_keep_all_materials(self):
        self.write(self.mixed())
        (self.src/'conversations.json').write_text(json.dumps([fixtures.claude()]),encoding='utf-8')
        project=materials.supplements()['projects'][0]
        (self.src/'projects.json').write_text(json.dumps(project),encoding='utf-8')
        api,a=self.api();report=api.scan_and_merge(a['id'])
        self.assertNotIn('error_code',report,report)
        self.assertEqual(report['supplements']['memories']['added'],4)
        data=api._library.__globals__['DATA_JSON'];lib=core.load_library(data)
        self.assertEqual((len(lib),len(lib.catalog['projects']),len(lib.catalog['memories'])),(1,1,4))
        self.assertTrue(all(m['account_id']==a['id'] for m in lib.catalog['memories']))
        self.assertEqual(sum(m['orphan'] for m in catalog.overview(lib)['memories']),0)
        self.assertEqual(len([r for r in api.search_catalog('needle') if r['kind']=='memory']),4)
        files,counts=obsidian_export.plan(lib)
        self.assertEqual(counts['memories'],4)
        exported='\n'.join(str(content) for content in files.values())
        for m in lib.catalog['memories']:self.assertIn(m['content'],exported)
        before=data.read_bytes();again=api.scan_and_merge(a['id'])
        self.assertEqual(again['supplements']['memories']['skipped'],4)
        self.assertEqual(data.read_bytes(),before)

    def test_changed_legacy_content_updates_without_inventing_a_timestamp(self):
        obj=self.legacy();path=self.write([obj]);api,a=self.api()
        first=api.scan_and_merge(a['id']);self.assertNotIn('error_code',first,first)
        obj['conversations_memory']='Changed legacy needle';path.write_text(json.dumps([obj]),encoding='utf-8')
        changed=api.scan_and_merge(a['id']);self.assertNotIn('error_code',changed,changed)
        self.assertEqual(changed['supplements']['memories'],dict(added=0,updated=1,skipped=1))
        rows=api.get_catalog()['memories'];self.assertTrue(all(m['updated_at']=='' for m in rows))
        self.assertIn('Changed legacy needle',[m['content'] for m in rows])

    def test_unknown_or_unsafe_paths_and_conflicting_scope_still_refuse(self):
        invalid=['/unknown/a.md','/areas/a/b.md','/profile.txt','profile.md','/areas/../a.md','/people\\a.md','/topics/a\x00.md']
        for value in invalid:
            with self.subTest(path=value):
                self.write(dict(memory_files=[dict(path=value,content='text')]))
                with self.assertRaises(core.BackupValidationError):catalog.load_supplements(self.src)
        for scope in (None,'project','GLOBAL',{},[]):
            with self.subTest(scope=scope):
                self.write(dict(memory_files=[dict(path='/profile.md',scope=scope,content='text')]))
                with self.assertRaises(core.BackupValidationError):catalog.load_supplements(self.src)

    def test_invalid_legacy_records_refuse_before_api_writes(self):
        api,a=self.api()
        invalid=[dict(conversations_memory=None),dict(project_memories=[]),dict(project_memories={'p':{}}),
                 dict(project_memories={'':'text'}),[self.legacy(),self.legacy()],dict(self.legacy(),memory_files=None)]
        for obj in invalid:
            with self.subTest(obj_type=type(obj).__name__):
                self.write(obj);before=self.tree();cache=api._library()
                report=api.scan_and_merge(a['id'])
                self.assertEqual(report.get('error_code'),'invalidBackup',report)
                self.assertEqual(self.tree(),before);self.assertIs(api._library(),cache)

    def test_empty_legacy_content_does_not_create_empty_global_memory(self):
        for value in ([],dict(conversations_memory='',project_memories={}),[dict(conversations_memory='',project_memories={'p':''})]):
            self.write(value);self.assertEqual(catalog.load_supplements(self.src)['memories'],[])

    def test_duplicate_identity_remains_a_transaction_failure(self):
        obj=self.mixed();obj['memory_files'].append(copy.deepcopy(obj['memory_files'][0]))
        self.write(obj);api,a=self.api();before=self.tree()
        report=api.scan_and_merge(a['id']);self.assertEqual(report.get('error_code'),'invalidBackup',report)
        self.assertEqual(self.tree(),before)

    def test_precise_plan_is_read_only_and_commits_both_layouts_to_separate_accounts(self):
        api,_=self.api()
        for label,obj,amount in [('Legacy precise',[self.legacy()],2),('Mixed precise',self.mixed(),4)]:
            self.write(obj);before=self.tree()
            plan=api.scan_import();self.assertTrue(plan.get('needs_accounts'),plan)
            self.assertEqual(self.tree(),before)
            result=api.commit_import_plan(plan['token'],[dict(key=r['key'],new_label=label) for r in plan['folders']])
            self.assertNotIn('error_code',result,result)
            account=next(a for a in api.get_catalog()['accounts'] if a['label']==label)
            rows=[m for m in api.get_catalog()['memories'] if m['account_id']==account['id']]
            self.assertEqual(len(rows),amount)
            repeated=api.scan_import(dict(source='claude',account_id=account['id']))
            self.assertNotIn('error_code',repeated,repeated)
            self.assertEqual(repeated['supplements']['memories']['skipped'],amount)
        self.assertEqual(len(api.get_catalog()['memories']),6)

    def test_grok_small_case_assistant_keeps_messages_branches_and_old_alias(self):
        obj=grok_fixture.fixture();original=copy.deepcopy(obj)
        obj['conversations'][0]['responses'][1]['response']['sender']='assistant'
        old=grok_import.normalize(original['conversations'][0],Counter())
        new=grok_import.normalize(obj['conversations'][0],Counter())
        self.assertEqual(new,old)
        branch=copy.deepcopy(obj['conversations'][0]['responses'][1]);branch['response']['_id']='branch'
        obj['conversations'][0]['responses'].append(branch)
        normalized=grok_import.normalize(obj['conversations'][0],Counter())
        self.assertEqual(len(normalized['messages']),3)
        self.assertEqual([m['sender'] for m in normalized['messages']],['human','assistant','assistant'])
        for value in ('HUMAN','Assistant','tool','unknown',None,{},[],False):
            obj['conversations'][0]['responses'][0]['response']['sender']=value
            with self.assertRaises(core.BackupValidationError):grok_import.normalize(obj['conversations'][0],Counter())

    def test_grok_actual_api_lowercase_reimport_and_unknown_sender_protect_disk(self):
        fixture=grok_fixture
        case=fixture.GrokTests();case.root=self.root;case.src=self.src
        obj=fixture.fixture();obj['conversations'][0]['responses'][1]['response']['sender']='assistant'
        case.write_zip(obj);api,_=fixtures.ImportTests.api(case)
        first=api.scan_and_merge();self.assertNotIn('error_code',first,first)
        data=api._library.__globals__['DATA_JSON'];before=data.read_bytes()
        self.assertEqual([m['sender'] for m in api.get_conversation(api.get_conversations()[0]['id'])['messages']],['human','assistant'])
        case.write_zip(fixture.fixture());repeat=api.scan_and_merge()
        self.assertEqual(repeat['skipped'],1);self.assertEqual(data.read_bytes(),before)
        obj['conversations'][0]['responses'][1]['response']['sender']='unknown'
        case.write_zip(obj);tree=self.tree();failed=api.scan_and_merge()
        self.assertEqual(failed.get('error_code'),'invalidBackup');self.assertEqual(self.tree(),tree)

    def test_build_display_and_identity_match_frontend_backend_and_test_resource(self):
        tree=ast.parse((ROOT/'v2/app.py').read_text(encoding='utf-8'))
        constants={node.targets[0].id:ast.literal_eval(node.value) for node in tree.body if isinstance(node,ast.Assign)
                   and isinstance(node.targets[0],ast.Name) and node.targets[0].id in ('APP_VERSION','APP_BUILD_ID')}
        frontend=(ROOT/'v2/web/app.js').read_text(encoding='utf-8')
        self.assertEqual(constants['APP_VERSION'],'1.7.4')
        import backup_manager
        self.assertEqual(backup_manager.RELEASE,constants['APP_VERSION'])
        import compat_reports
        self.assertEqual(compat_reports.machine_version(constants['APP_VERSION']),compat_reports.SOFTWARE_VERSION)
        self.assertEqual(constants['APP_BUILD_ID'],compat_reports.SOFTWARE_BUILD)
        for key,value in constants.items():
            self.assertEqual(re.search(r'var '+key+r" = '([^']+)'",frontend)[1],value)
        resource=(ROOT/'v2/packaging/test_version_info.txt').read_text(encoding='utf-8')
        self.assertIn(constants['APP_BUILD_ID'],resource);self.assertIn('filevers=(1,7,4,0)',resource)
        self.assertIn("'1.7.4-test'",resource)
        self.assertIn('test_version_info.txt',(ROOT/'v2/packaging/MultiChatArchive-Test.spec').read_text(encoding='utf-8'))
        formal_ver=(ROOT/'v2/packaging/version_info.txt').read_text(encoding='utf-8')
        self.assertIn("'1.7.4'",formal_ver);self.assertIn('filevers=(1, 7, 4, 0)',formal_ver)
        self.assertIn(f'version: "{constants["APP_VERSION"]}"',(ROOT/'CITATION.cff').read_text(encoding='utf-8'))
        self.assertIn(f'**Version {constants["APP_VERSION"]}**',(ROOT/'README.md').read_text(encoding='utf-8'))
        for doc_name in ('使用说明.txt','更新记录.txt','诊断报告使用说明.md'):
            self.assertIn(constants['APP_VERSION'],(ROOT/'v2/packaging'/doc_name).read_text(encoding='utf-8'))
        formal_spec=(ROOT/'v2/packaging/MultiChatArchive.spec').read_text(encoding='utf-8')
        runtime_mods={p.stem for p in (ROOT/'v2').glob('*.py') if p.stem not in ('app','cli')}
        for mod in sorted(runtime_mods):
            self.assertIn(f"'{mod}'",formal_spec,f'Missing hiddenimport {mod} in MultiChatArchive.spec')
        self.assertIn("collect_data_files('webview', subdir='js')",formal_spec)

if __name__=='__main__':unittest.main()

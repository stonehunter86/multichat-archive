"""Transactional account/material tests; all content is synthetic."""
import copy
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import test_import as fixtures
import core
import catalog
import obsidian_export


def conversation(aid='', uid='same', source='claude'):
    return dict(uuid=uid, source=source, account_id=aid, name='Conversation',
        created_at='2026-10-01T00:00:00Z', updated_at='2026-10-01T00:00:00Z', messages=[])


def supplements(content='needle 城市 **note**'):
    return dict(projects=[dict(uuid='p', name='Project', description='', prompt_template='',
        created_at='', updated_at='2026-10-01T00:00:00Z', docs=[dict(uuid='d',
        filename='notes.docx', content=content, created_at='')])],
        memories=[dict(uuid='/projects/p/index.md', path='/projects/p/index.md', content=content,
            updated_at='2026-10-01T00:00:00Z', scope='project', project_uuid='p')], read=[])


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.path = self.root / 'data.json'
        self.lib, self.a = catalog.create_account(core.Archive(), 'claude', 'Claude 2号')
        self.lib, self.b = catalog.create_account(self.lib, 'claude', 'Other')

    def populated(self):
        lib = core.Archive([conversation(self.a['id']), conversation(self.b['id'])], copy.deepcopy(self.lib.catalog))
        for a in (self.a, self.b):
            lib, _ = catalog.merge_supplements(lib, supplements(), a['id'])
        return lib

    def api(self, lib=None):
        f = fixtures.ImportTests(); f.root = self.root; f.src = self.root / 'input'; f.src.mkdir(exist_ok=True)
        api, _ = f.api()
        if lib is not None:
            core.save_library(lib, api._library.__globals__['DATA_JSON'])
        return api

    def test_same_ids_are_isolated_everywhere(self):
        lib = self.populated()
        self.assertEqual(len({core.conversation_id(c) for c in lib}), 2)
        self.assertEqual(len({catalog.identity('projects', p) for p in lib.catalog['projects']}), 2)
        self.assertEqual(len({catalog.identity('memories', m) for m in lib.catalog['memories']}), 2)
        merged, count = core.merge_into_library([copy.deepcopy(lib[0])], lib)
        self.assertEqual((len(merged), count['skipped']), (2, 1))
        api = self.api(lib)
        for c in lib:
            self.assertEqual(api.get_conversation(core.conversation_id(c))['account_id'], c['account_id'])
        self.assertIsNone(api.get_conversation('same'))

    def test_rename_does_not_change_identity(self):
        lib = self.populated(); ids = [core.conversation_id(c) for c in lib]
        renamed = catalog.rename_account(lib, self.a['id'], 'Renamed')
        self.assertEqual(ids, [core.conversation_id(c) for c in renamed])
        self.assertEqual(catalog.account(lib, self.a['id'])['label'], 'Claude 2号')

    def test_legacy_read_is_zero_write_and_backup_preserves_exact_bytes(self):
        old = [conversation()]; old[0].pop('source')
        original = json.dumps(old, indent=3).encode()
        self.path.write_bytes(original)
        lib = core.load_library(self.path)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertFalse((self.root / 'backups').exists())
        oldid = core.conversation_id(lib[0])
        upgraded, _ = catalog.create_account(lib, 'claude', 'New')
        core.save_library(upgraded, self.path)
        self.assertEqual(core.conversation_id(upgraded[0]), oldid)
        import gzip
        self.assertEqual(gzip.decompress(list((self.root / 'backups').glob('*.json.gz'))[0].read_bytes()), original)
        core.atomic_write(self.path, original)
        self.assertEqual(len(core.load_library(self.path)), 1)

    def test_failed_migration_preserves_disk_and_cache(self):
        api = self.api(core.Archive([conversation()]))
        before = api._library(); disk = api._library.__globals__['DATA_JSON'].read_bytes()
        replace = core.os.replace
        def fail_archive(src, dst):
            if Path(dst).name == 'data.json': raise OSError('synthetic commit failure')
            return replace(src, dst)
        with patch.object(core.os, 'replace', side_effect=fail_archive):
            r = api.edit_catalog('create_account',dict(source='claude', label='New'))
        self.assertIn('error_code', r)
        self.assertIs(api._library(), before)
        self.assertEqual(api._library.__globals__['DATA_JSON'].read_bytes(), disk)

    def test_unknown_schema_and_invalid_catalog_are_rejected(self):
        for obj in ({}, {'schema_version':99,'conversations':[]},
                    {'schema_version':2,'conversations':[],'catalog':{}},
                    {'schema_version':2,'conversations':[],'catalog':{'accounts':[]}}):
            self.path.write_text(json.dumps(obj))
            with self.assertRaises(core.BackupValidationError): core.load_library(self.path)

    def test_plain_list_writer_cannot_discard_catalog(self):
        core.save_library(self.lib, self.path)
        before = self.path.read_bytes()
        with self.assertRaises(core.BackupValidationError):core.save_library([], self.path)
        self.assertEqual(self.path.read_bytes(), before)

    def test_assign_legacy_and_refuse_collision_atomically(self):
        lib = core.Archive([conversation(), conversation(self.a['id'])], self.lib.catalog)
        before = copy.deepcopy(lib)
        with self.assertRaises(core.BackupValidationError):
            catalog.assign_account(lib,[core.conversation_id(lib[0])],self.a['id'])
        self.assertEqual(lib,before)
        moved = catalog.assign_account(lib,[core.conversation_id(lib[0])],self.b['id'])
        self.assertEqual(moved[0]['account_id'],self.b['id'])

    def test_memberships_batch_cross_account_refused(self):
        lib=self.populated(); pid=catalog.identity('projects',lib.catalog['projects'][0]); before=copy.deepcopy(lib.catalog)
        with self.assertRaises(core.BackupValidationError):
            catalog.set_memberships(lib,[core.conversation_id(c) for c in lib],pid)
        self.assertEqual(lib.catalog,before)

    def test_local_override_survives_updates_restart_and_explicit_removal(self):
        lib=self.populated(); cid=core.conversation_id(lib[0]); pid=catalog.identity('projects',lib.catalog['projects'][0])
        lib=catalog.set_memberships(lib,[cid],pid)
        newer=copy.deepcopy(lib[0]); newer['updated_at']='2026-10-02T00:00:00Z'; newer['project_uuid']='other'
        lib,_=core.merge_into_library([newer],lib)
        self.assertEqual(catalog.project_for(lib,newer),pid)
        lib=catalog.set_memberships(lib,[cid],None);core.save_library(lib,self.path)
        self.assertIsNone(catalog.project_for(core.load_library(self.path),newer))

    def test_explicit_backup_relation_only(self):
        lib=self.populated();self.assertIsNone(catalog.project_for(lib,lib[0]))
        lib[0]['project_uuid']='p'
        self.assertEqual(catalog.project_for(lib,lib[0]),catalog.identity('projects',lib.catalog['projects'][0]))

    def test_missing_supplements_and_missing_document_do_not_delete(self):
        lib=self.populated(); original=copy.deepcopy(lib.catalog)
        new,_=catalog.merge_supplements(lib,dict(projects=[],memories=[]),self.a['id'])
        self.assertEqual(new.catalog,original)
        incoming=supplements();incoming['projects'][0]['docs']=[];incoming['projects'][0]['updated_at']='2026-10-02T00:00:00Z'
        new,_=catalog.merge_supplements(new,incoming,self.a['id'])
        self.assertEqual(len(new.catalog['projects'][0]['docs']),1)

    def test_reimport_no_rewrite_and_counts(self):
        lib=self.populated();core.save_library(lib,self.path);before=self.path.read_bytes()
        lib,counts=catalog.merge_supplements(lib,supplements(),self.a['id'])
        self.assertEqual(counts['projects']['skipped'],1)
        self.assertEqual(counts['documents']['skipped'],1)
        self.assertEqual(counts['memories']['skipped'],1)
        self.assertFalse(core.save_library(lib,self.path));self.assertEqual(self.path.read_bytes(),before)

    def test_parser_whitelists_private_metadata_and_scope(self):
        src=self.root/'input';src.mkdir();s=supplements()
        p=dict(s['projects'][0],creator={'full_name':'PRIVATE_CREATOR'},account={'id':'PRIVATE_ACCOUNT'})
        with zipfile.ZipFile(src/'projects-000.zip','w') as z:z.writestr('projects/p.json',json.dumps(p))
        memory={'memory_files':[dict(path='/projects/p/index.md',content='test',updated_at='')], 'account_uuid':'PRIVATE_ACCOUNT'}
        with zipfile.ZipFile(src/'memories-000.zip','w') as z:z.writestr('memories/fake.json',json.dumps(memory))
        obj=catalog.load_supplements(src);self.assertNotIn('PRIVATE_',json.dumps(obj))
        memory['memory_files'][0]['path']='/unknown/index.md'
        with zipfile.ZipFile(src/'memories-000.zip','w') as z:z.writestr('memories/fake.json',json.dumps(memory))
        with self.assertRaises(core.BackupValidationError):catalog.load_supplements(src)

    def test_malformed_supplement_api_zero_side_effects(self):
        api=self.api(self.lib);src=self.root/'input'
        (src/'conversations.json').write_text(json.dumps([fixtures.claude()]))
        with zipfile.ZipFile(src/'projects-000.zip','w') as z:z.writestr('../p.json','{}')
        before={str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.assertIn('error_code',api.scan_and_merge(self.a['id']))
        self.assertEqual(before,{str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file() and p.relative_to(self.root).parts[0] not in ('operations','diagnostics')})
        logs=list((self.root/'operations').glob('*.md'))
        self.assertEqual(len(logs),1);self.assertIn('Failed',logs[0].read_text(encoding='utf-8'))

    def test_search_types_and_accounts(self):
        api=self.api(self.populated());rows=api.search_catalog('城市')
        self.assertEqual({r['kind'] for r in rows},{'document','memory'})
        self.assertEqual({r['account_id'] for r in rows},{self.a['id'],self.b['id']})

    def test_account_export_and_selection_exclude_unrelated_material(self):
        lib=self.populated();api=self.api(lib)
        opts=dict(scope='account',src='claude',account_id=self.a['id'])
        sub=catalog.subset(lib,api._export_subset(lib,opts),opts)
        self.assertEqual(len(sub),1);self.assertEqual(len(sub.catalog['projects']),1)
        opts=dict(scope='selected',ids=[core.conversation_id(lib[0])])
        sub=catalog.subset(lib,api._export_subset(lib,opts),opts)
        self.assertEqual(sub.catalog['projects'],[]);self.assertEqual(sub.catalog['memories'],[])

    def test_export_links_collisions_and_no_mutation(self):
        from urllib.parse import unquote
        import re
        lib=self.populated();lib=catalog.rename_account(lib,self.b['id'],'Claude 2号')
        pid=catalog.identity('projects',lib.catalog['projects'][0]);lib=catalog.set_memberships(lib,[core.conversation_id(lib[0])],pid)
        before=copy.deepcopy(lib.catalog)
        result=obsidian_export.export_snapshot(lib,self.root/'exports')
        self.assertEqual((result['projects'],result['documents'],result['memories']),(2,2,2))
        root=Path(result['path'])
        self.assertFalse(any('全局记忆' in str(p) for p in root.rglob('*')))
        for path in root.rglob('*.md'):
            for target in re.findall(r'\]\(([^)]+)\)',path.read_text(encoding='utf-8')):
                self.assertTrue((path.parent/unquote(target)).is_file(),str(path)+': '+target)
        self.assertEqual(lib.catalog,before)
        self.assertEqual(len(list(root.glob('Claude/*/对话/*/*-对话.md'))),2)

    def test_account_with_materials_without_conversations_can_export(self):
        lib,_=catalog.merge_supplements(self.lib,supplements(),self.a['id'])
        api=self.api(lib);api._pick_dir=lambda initial:self.root/'exports'
        r=api.export_md(dict(scope='account',src='claude',account_id=self.a['id']))
        self.assertEqual(r['projects'],1)

    def test_explicit_global_memory_is_separate_and_selected_export_is_limited(self):
        src=self.root/'input';src.mkdir()
        memory=dict(memory_files=[dict(path='/memory.md',scope='global',content='Global text',updated_at='')])
        (src/'memories.json').write_text(json.dumps(memory))
        parsed=catalog.load_supplements(src)
        lib,_=catalog.merge_supplements(self.lib,parsed,self.a['id'])
        self.assertEqual(lib.catalog['memories'][0]['scope'],'global')
        files,counts=obsidian_export.plan(lib)
        self.assertEqual(counts['memories'],1)
        self.assertEqual(len([p for p in files if '全局记忆' in str(p)]),1)
        sub=catalog.subset(lib,[],dict(scope='selected',ids=[]))
        self.assertEqual(sub.catalog['memories'],[])

    def test_actual_cli_preserves_catalog_on_account_reimport(self):
        import io
        import sys
        f=fixtures.ImportTests();f.root=self.root;f.src=self.root/'input';f.src.mkdir()
        (f.src/'conversations.json').write_text(json.dumps([fixtures.claude()]))
        cli=f.cli();core.save_library(self.populated(),cli.DATA_JSON)
        before=copy.deepcopy(core.load_library(cli.DATA_JSON).catalog)
        output=io.StringIO()
        with patch.object(sys,'argv',['cli.py','--src',str(f.src),'--account-id',self.a['id']]),patch.object(sys,'stdout',output):
            cli.main()
        after=core.load_library(cli.DATA_JSON)
        self.assertEqual(after.catalog,before)
        self.assertEqual(len(after),3)

    def test_download_completion_keeps_the_original_account_selection(self):
        api=self.api(self.lib)
        f=fixtures.ImportTests();f.root=self.root;f.src=self.root/'input';f.manifest()
        pending=api.scan_and_merge(self.a['id']);self.assertTrue(pending['needs_download'])
        batch=api._backup_batch(0);batch.running=True
        self.assertEqual(api.scan_and_merge(self.b['id'])['error_code'],'downloadBusy')
        self.assertEqual(batch.account_id,self.a['id']);batch.running=False
        f.zip_file()
        api._import_account_id=self.b['id']  # A stale global selection cannot reclassify a pending batch.
        r=api.backup_check_and_import(0)
        self.assertEqual(r['added'],1)
        self.assertEqual(api._library()[0]['account_id'],self.a['id'])

    def test_new_account_import_commits_together_and_reimport_uses_same_identity(self):
        api=self.api();src=self.root/'input'
        (src/'conversations.json').write_text(json.dumps([fixtures.claude()]))
        r=api.scan_new_claude_account('1号')
        self.assertEqual(r['added'],1)
        cat=api.get_catalog();self.assertEqual(len(cat['accounts']),1)
        self.assertEqual(cat['accounts'][0]['label'],'1号')
        self.assertEqual(api._library()[0]['account_id'],r['account_id'])
        self.assertEqual(api.scan_and_merge(r['account_id'])['skipped'],1)
        self.assertEqual(len(api.get_catalog()['accounts']),1)

    def test_new_account_log_failure_keeps_committed_account_and_conversation(self):
        api = self.api()
        src = self.root / 'input'
        (src / 'conversations.json').write_text(json.dumps([fixtures.claude()]))
        self.assertEqual(api.get_catalog()['accounts'], [])
        # A directory at the log path exercises a real write failure after archive commit.
        api._library.__globals__['CHANGELOG'].mkdir(parents=True)
        result = api.scan_new_claude_account('1')
        self.assertNotIn('error_code', result)
        self.assertTrue(result['changelog_warning'])
        disk = core.load_library(api._library.__globals__['DATA_JSON'])
        self.assertEqual(len(disk), 1)
        self.assertEqual(len(disk.catalog['accounts']), 1)
        self.assertEqual(api.get_catalog()['accounts'][0]['id'], result['account_id'])
        self.assertEqual(api.get_conversations()[0]['account_id'], result['account_id'])
        again = api.scan_and_merge(result['account_id'])
        self.assertNotIn('error_code', again)
        self.assertEqual((again['added'], again['skipped']), (0, 1))
        self.assertEqual(len(api.get_catalog()['accounts']), 1)

    def test_new_account_cancel_and_invalid_input_leave_no_empty_account(self):
        api=self.api(self.lib);src=self.root/'input';disk=api._library.__globals__['DATA_JSON'];before=disk.read_bytes()
        api._pick_dir=lambda initial:None
        self.assertTrue(api.scan_new_claude_account('3号')['cancelled'])
        self.assertEqual(disk.read_bytes(),before)
        api._pick_dir=lambda initial:src
        (src/'conversations.json').write_text('{}')
        self.assertIn('error_code',api.scan_new_claude_account('3号'))
        self.assertEqual(disk.read_bytes(),before)
        self.assertEqual(len(api.get_catalog()['accounts']),2)

    def test_new_account_missing_packages_keep_draft_until_explicit_import(self):
        api=self.api();f=fixtures.ImportTests();f.root=self.root;f.src=self.root/'input';f.manifest()
        r=api.scan_new_claude_account('1号');self.assertTrue(r['needs_download'])
        self.assertEqual(api.get_catalog()['accounts'],[])
        self.assertFalse(api._library.__globals__['DATA_JSON'].exists())
        f.zip_file();api.backup_refresh(0)
        self.assertEqual(api.get_catalog()['accounts'],[])
        r=api.backup_check_and_import(0);self.assertEqual(r['added'],1)
        self.assertEqual(len(api.get_catalog()['accounts']),1)
        self.assertEqual(api.get_catalog()['accounts'][0]['id'],r['account_id'])

    def test_new_claude_account_rejects_foreign_provider_and_commit_failure(self):
        api=self.api(self.lib);src=self.root/'input';disk=api._library.__globals__['DATA_JSON'];before=disk.read_bytes()
        raw=fixtures.claude();raw.pop('chat_messages');raw['mapping']={}
        (src/'conversations.json').write_text(json.dumps([raw]))
        self.assertIn('error_code',api.scan_new_claude_account('3号'))
        self.assertEqual(disk.read_bytes(),before)
        (src/'conversations.json').write_text(json.dumps([fixtures.claude()]))
        with patch.object(core,'save_library',side_effect=OSError('commit failure')):
            self.assertIn('error_code',api.scan_new_claude_account('3号'))
        self.assertEqual(disk.read_bytes(),before)
        self.assertEqual(len(api.get_catalog()['accounts']),2)

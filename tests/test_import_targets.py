"""Explicit multi-provider import identities, transactions and pending-download snapshots."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import test_import as fixtures
import test_grok_import as grok_fixture
import core
import catalog


class ImportTargetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.src = self.root / 'input'
        self.src.mkdir()
        f = fixtures.ImportTests(); f.root, f.src = self.root, self.src
        self.f = f
        self.api, _ = f.api()
        self.addCleanup(self.api.cancel_pending_import)
        self.disk = self.api._library.__globals__['DATA_JSON']

    def add_backup(self, source, folder=None, uid='same'):
        folder = folder or self.src
        folder.mkdir(exist_ok=True)
        if source == 'grok':
            (folder / 'prod-grok-backend.json').write_text(json.dumps(grok_fixture.fixture()), encoding='utf-8')
        elif source == 'gpt':
            (folder / 'conversations.json').write_text(json.dumps([dict(id=uid,title='GPT',create_time=1,update_time=2,mapping={},current_node=None)]))
        elif source == 'deepseek':
            (folder / 'conversations.json').write_text(json.dumps([dict(id=uid,title='DeepSeek',inserted_at='2026-01-01T00:00:00Z',updated_at='2026-01-01T00:00:00Z',mapping={})]))
        else:
            (folder / 'conversations.json').write_text(json.dumps([fixtures.claude(uid=uid)]))
        return folder

    def test_precise_all_supported_platforms_create_reimport_and_empty_account(self):
        for source in ('claude', 'grok', 'gpt', 'deepseek'):
            with self.subTest(source=source):
                folder = self.root / source
                self.add_backup(source, folder)
                self.api._pick_dir = lambda initial, p=folder:p
                result = self.api.scan_import(dict(source=source,new_label='1'))
                self.assertNotIn('error_code', result, result)
                aid = result['account_id']
                self.assertTrue(aid)
                self.assertEqual(self.api.scan_import(dict(source=source,account_id=aid))['added'],0)
        library = core.load_library(self.disk)
        self.assertEqual(len(library.catalog['accounts']),4)
        library, empty = catalog.create_account(library,'claude','empty')
        core.save_library(library,self.disk)
        self.api._pick_dir = lambda initial:self.root/'claude'
        r = self.api.scan_import(dict(source='claude',account_id=empty['id']))
        self.assertNotIn('error_code',r,r)
        self.assertEqual(r['added'],1)
        self.assertEqual(len(core.load_library(self.disk).catalog['accounts']),5)

    def test_platform_mismatch_duplicate_display_name_and_cancel_are_zero_write(self):
        library, a = catalog.create_account(core.Archive(),'claude','Claude 2号')
        core.save_library(library,self.disk)
        before = self.disk.read_bytes()
        self.add_backup('grok')
        r = self.api.scan_import(dict(source='claude',account_id=a['id']))
        self.assertEqual(r['error_code'],'importPlatformMismatch')
        self.assertEqual(self.disk.read_bytes(),before)
        folder = self.root/'claude';self.add_backup('claude',folder)
        self.api._pick_dir=lambda initial:folder
        r=self.api.scan_import(dict(source='claude',new_label='1'))
        self.assertIn('error_code',r)
        self.assertEqual(self.disk.read_bytes(),before)
        self.api._pick_dir=lambda initial:None
        self.assertTrue(self.api.scan_import(dict(source='claude',new_label='2'))['cancelled'])
        self.assertEqual(self.disk.read_bytes(),before)

    def test_bulk_explicit_targets_share_precise_ids_and_invalid_target_is_atomic(self):
        self.add_backup('claude',self.src/'Claude')
        self.add_backup('grok',self.src/'Grok')
        plan=self.api.scan_import()
        self.assertTrue(plan['needs_accounts'])
        self.assertFalse(self.disk.exists())
        choices=[dict(key=r['key'],new_label='1') for r in plan['folders']]
        self.assertIn('error_code',self.api.commit_import_plan(plan['token'],choices[:-1]))
        self.assertFalse(self.disk.exists())
        r=self.api.commit_import_plan(plan['token'],choices)
        self.assertNotIn('error_code',r,r)
        before=self.disk.read_bytes()
        lib=core.load_library(self.disk)
        self.assertEqual(len(lib.catalog['accounts']),2)
        for account in lib.catalog['accounts']:
            folder=self.src/('Claude' if account['source']=='claude' else 'Grok')
            self.api._pick_dir=lambda initial,p=folder:p
            repeat=self.api.scan_import(dict(source=account['source'],account_id=account['id']))
            self.assertEqual(repeat['added'],0)
        self.assertEqual(self.disk.read_bytes(),before)

    def test_bulk_shared_new_account_requires_confirmation_and_expired_plan_is_rejected(self):
        self.add_backup('claude',self.src/'one','one')
        self.add_backup('claude',self.src/'two','two')
        plan=self.api.scan_import()
        choices=[dict(key=r['key'],new_label='1') for r in plan['folders']]
        self.assertIn('error_code',self.api.commit_import_plan(plan['token'],choices))
        self.assertFalse(self.disk.exists())
        result=self.api.commit_import_plan(plan['token'],choices,True)
        self.assertNotIn('error_code',result,result)
        lib=core.load_library(self.disk)
        self.assertEqual((len(lib),len(lib.catalog['accounts'])),(2,1))
        self.assertIn('error_code',self.api.commit_import_plan(plan['token'],choices,True))

    def test_changed_platform_and_failed_commit_leave_all_accounts_unwritten(self):
        folder=self.add_backup('claude')
        plan=self.api.scan_import()
        (folder/'conversations.json').write_text(json.dumps([dict(id='gpt',title='GPT',mapping={})]))
        choice=[dict(key='0',new_label='1')]
        result=self.api.commit_import_plan(plan['token'],choice)
        self.assertEqual(result['error_code'],'invalidBackup')
        self.assertIn('SOURCE_CHANGED',result['detail'])
        self.assertFalse(self.disk.exists())
        self.add_backup('claude')
        plan=self.api.scan_import()
        with patch.object(core,'save_library',side_effect=OSError('synthetic commit failure')):
            self.assertIn('error_code',self.api.commit_import_plan(plan['token'],choice))
        self.assertFalse(self.disk.exists())
        self.assertEqual(self.api.get_catalog()['accounts'],[])

    def test_pending_download_targets_and_other_folders_commit_together(self):
        claude=self.src/'Claude';claude.mkdir()
        f=fixtures.ImportTests();f.root=self.root;f.src=claude;f.manifest()
        self.add_backup('grok',self.src/'Grok')
        plan=self.api.scan_import()
        targets=[dict(key=r['key'],new_label='1') for r in plan['folders']]
        r=self.api.commit_import_plan(plan['token'],targets)
        self.assertTrue(r['needs_download'])
        self.assertFalse(self.disk.exists())
        self.assertTrue(self.api.backup_check_and_import(0)['needs_download'])
        self.assertFalse(self.disk.exists())
        f.zip_file()
        r=self.api.backup_check_and_import(0)
        self.assertNotIn('error_code',r,r)
        lib=core.load_library(self.disk)
        self.assertEqual(len(lib.catalog['accounts']),2)
        self.assertEqual({c['source'] for c in lib},{'claude','grok'})
        self.assertTrue(all(c.get('account_id') for c in lib))

    def test_pending_target_directory_change_keeps_original_account_snapshot(self):
        self.f.manifest()
        result=self.api.scan_import(dict(source='claude',new_label='1'))
        self.assertTrue(result['needs_download'])
        batch=self.api._backup_batches[0]
        original_id=batch.import_targets[str(self.src.resolve())]['account_id']
        target=self.root/'downloaded'
        target.mkdir()
        batch.choose_target(target)
        moved=fixtures.ImportTests();moved.root=self.root;moved.src=target;moved.zip_file()
        result=self.api.backup_check_and_import(0)
        self.assertNotIn('error_code',result,result)
        self.assertEqual(core.load_library(self.disk).catalog['accounts'][0]['id'],original_id)

    def test_new_name_conflict_during_download_rejects_without_archive_changes(self):
        self.f.manifest()
        self.assertTrue(self.api.scan_import(dict(source='claude',new_label='1'))['needs_download'])
        library,_=catalog.create_account(core.Archive(),'claude','1')
        core.save_library(library,self.disk)
        before=self.disk.read_bytes()
        self.f.zip_file()
        result=self.api.backup_check_and_import(0)
        self.assertIn('error_code',result)
        self.assertEqual(self.disk.read_bytes(),before)
        self.assertEqual(len(core.load_library(self.disk).catalog['accounts']),1)

    def test_multiple_manifests_import_only_explicitly_selected_batch(self):
        first=self.f.manifest(('conversations-000.zip',))
        first.rename(self.src/'manifest-one.json')
        second=self.f.manifest(('conversations-001.zip',))
        second.rename(self.src/'manifest-two.json')
        self.f.zip_file('conversations-000.zip',[fixtures.claude(uid='one')])
        self.f.zip_file('conversations-001.zip',[fixtures.claude(uid='two')])
        result=self.api.scan_import(dict(source='claude',new_label='1'))
        self.assertTrue(result['needs_download'])
        self.assertEqual(len(result['choices']),2)
        selected=next(i for i,b in enumerate(self.api._backup_batches) if b.manifest.name=='manifest-two.json')
        result=self.api.backup_check_and_import(selected)
        self.assertNotIn('error_code',result,result)
        lib=core.load_library(self.disk)
        self.assertEqual([c['uuid'] for c in lib],['two'])
        self.assertEqual(len(lib.catalog['accounts']),1)

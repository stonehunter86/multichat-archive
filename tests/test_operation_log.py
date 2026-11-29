"""Actual API audit results; all paths/archives synthetic, native opens mocked."""
import json
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from unittest.mock import patch

import test_import as imports
import test_archive_export as exports
import catalog
import core
import operation_log


class OperationLogTests(unittest.TestCase):
    setUp = exports.ArchiveTests.setUp
    api = exports.ArchiveTests.api

    def text(self, api):
        months = api.get_operation_months()['months']
        return '\n'.join(api.read_operation_month(month)['content'] for month in months)

    def test_empty_listing_and_read_are_readonly_and_month_is_validated(self):
        api = self.api(core.Archive())
        self.assertEqual(api.get_operation_months(), {'months': []})
        for month in ['../../secrets', '2026-13', '2026-1', None, [], '2026-01.md', '2026-01\n']:
            self.assertEqual(api.read_operation_month(month)['error_code'], 'operationLogUnavailable')
        self.assertFalse((self.root / 'operations').exists())

    def test_local_seconds_offset_month_rollover_and_retention(self):
        root = self.root / 'operations'
        for stamp in ['2026-09-30T23:59:59+08:00', '2026-10-01T00:00:00+08:00']:
            fixed = datetime.fromisoformat(stamp)
            with patch.object(operation_log, 'datetime') as clock:
                clock.now.return_value.astimezone.return_value = fixed
                operation_log.record(root, 'import', {'added': 2, 'total': 2})
        self.assertEqual(operation_log.months(root), ['2026-10', '2026-09'])
        self.assertIn('2026-09-30T23:59:59+08:00', operation_log.read(root, '2026-09'))
        self.assertIn('2026-10-01T00:00:00+08:00', operation_log.read(root, '2026-10'))
        self.assertEqual(len(list(root.iterdir())), 2)

    def test_concurrent_atomic_appends_do_not_lose_events(self):
        root = self.root / 'operations'
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda _: operation_log.record(root, 'export', {'md': 1}), range(60)))
        self.assertEqual(operation_log.read(root, operation_log.months(root)[0]).count('## '), 60)
        self.assertFalse(list(root.glob('.mca-*')))

    def test_no_bodies_names_urls_tokens_raw_details_or_paths(self):
        api = self.api(core.Archive())
        secret = 'https://private.invalid/?token=SECRET_SENTINEL\n## Forged <img src=x>'
        result = dict(error_code=secret, detail=secret, import_report=[secret], path=secret,
                      added=1, total=2, attachments=True, changelog_warning=secret)
        opts = dict(source=secret, account_id=secret, label=secret, new_label=secret, token=secret)
        api._operation_call('import', lambda: result, (), opts)
        text = self.text(api)
        for forbidden in ['private.invalid', 'SECRET_SENTINEL', 'Forged', '<img', 'attachments=True']:
            self.assertNotIn(forbidden, text)
        self.assertIn('Failed', text); self.assertIn('added=1', text)
        self.assertIn('legacy_changelog=warning', text)

    def test_import_success_failure_cancel_and_pending_not_success(self):
        case = imports.ImportTests();case.root = self.root;case.src = self.root/'input';case.src.mkdir()
        case.json_file('conversations.json', [imports.claude()])
        api, calls = case.api()
        pending = api.scan_import()
        self.assertTrue(pending['needs_accounts']);self.assertEqual(api.get_operation_months()['months'], [])
        self.assertTrue(api.cancel_import_plan(pending['token'])['cancelled'])
        self.assertIsNone(api._import_plan)
        success = api.scan_import({'source': 'claude', 'new_label': 'Private label'})
        self.assertEqual(success['added'], 1);self.assertEqual(len(api._library()), 1)
        case.json_file('conversations.json', [imports.claude(block='unknown-SECRET')])
        before = (self.root/'vault/data.json').read_bytes()
        self.assertIn('error_code', api.scan_import({'source':'claude','account_id':success['account_id']}))
        self.assertEqual((self.root/'vault/data.json').read_bytes(), before)
        api._pick_dir = lambda initial: None
        self.assertTrue(api.scan_import()['cancelled'])
        text = self.text(api)
        self.assertEqual(text.count('## '), 4)
        self.assertEqual(text.count('Success'), 1);self.assertEqual(text.count('Cancelled'), 2)
        self.assertNotIn('Private label', text);self.assertNotIn('unknown-SECRET', text)

    def test_export_success_failure_cancel_both_scopes(self):
        lib = core.Archive([exports.conv()]);api = self.api(lib)
        normal = api.export_md();self.assertIn('path', normal)
        self.assertIn('path', api.export_project_md([core.conversation_id(lib[0])] ))
        self.assertIn('error_code', api.export_project_md(['missing']))
        api._pick_dir = lambda initial: None
        self.assertTrue(api.export_md()['cancelled'])
        text = self.text(api)
        self.assertEqual(text.count('## '), 4);self.assertEqual(text.count('Success'), 2)
        self.assertIn('Search & Export Markdown', text);self.assertNotIn(normal['path'], text)

    def test_sidebar_actions_summarized_archive_unchanged(self):
        lib, account = catalog.create_account(core.Archive(), 'grok', 'Secret name')
        api = self.api(lib);disk=self.root/'vault/data.json';core.save_library(lib, disk);before=disk.read_bytes()
        for action, opts in [('create_group', {'label':'Restored'}), ('rename_group', {'label':'New'}),
                             ('rename_account', {'account_id':account['id'], 'label':'Other'}),
                             ('reorder_accounts', {'account_ids':[account['id']]}),
                             ('hide_account', {'account_id':account['id'], 'confirmed':True}),
                             ('hide_group', {'confirmed':True}), ('create_group', {'label':'Restore'})]:
            self.assertNotIn('error_code', api.edit_sidebar(action, dict(source='grok', **opts)))
        text=self.text(api);self.assertEqual(text.count('## '),7)
        for action in ['Create or restore group', 'Rename group', 'Rename account', 'Reorder accounts', 'Hide account', 'Hide group']:
            self.assertIn(action, text)
        self.assertIn(account['id'],text);self.assertIn('platform=grok',text);self.assertIn('accounts=1',text)
        self.assertEqual(disk.read_bytes(),before)
        self.assertNotIn('operation_log_warning',json.loads((disk.parent/'sidebar.json').read_text()))

    def test_log_failure_never_changes_success_or_primary_error(self):
        case=imports.ImportTests();case.root=self.root;case.src=self.root/'input';case.src.mkdir()
        case.json_file('conversations.json',[imports.claude()]);api,_=case.api()
        with patch.object(operation_log,'record',side_effect=OSError('TOKEN_SECRET')):
            result=api.scan_import({'source':'claude','new_label':'1'})
            self.assertEqual(result['added'],1);self.assertEqual(result['operation_log_warning'],'OSError')
            self.assertEqual(len(api._library()),1)
            api._pick_dir=lambda initial:self.root/'exports'
            self.assertIn('path',api.export_md())
            renamed=api.edit_sidebar('rename_group',{'source':'claude','label':'Changed'})
            self.assertNotIn('error_code',renamed);self.assertEqual(renamed['operation_log_warning'],'OSError')
            error=api.export_project_md([])
            self.assertEqual(error['error_code'],'exportScopeEmpty');self.assertEqual(error['operation_log_warning'],'OSError')
        self.assertNotIn('operation_log_warning',json.loads((self.root/'vault/sidebar.json').read_text()))

    def test_failed_atomic_replace_and_bad_old_log_preserve_original(self):
        root=self.root/'operations';operation_log.record(root,'export',{'md':1})
        path=root/(operation_log.months(root)[0]+'.md');before=path.read_bytes()
        with patch.object(core.os,'replace',side_effect=OSError('failure')):
            with self.assertRaises(OSError):operation_log.record(root,'export',{'md':2})
        self.assertEqual(path.read_bytes(),before);self.assertFalse(list(root.glob('.mca-*')))
        path.write_text('external file',encoding='utf-8')
        api=self.api(core.Archive());api._pick_dir=lambda initial:None
        result=api.export_md();self.assertTrue(result['cancelled']);self.assertIn('operation_log_warning',result)
        self.assertEqual(path.read_text(),'external file')

    def test_fresh_api_read_and_native_folder_target_not_user_supplied(self):
        first=self.api(core.Archive());first._pick_dir=lambda initial:None;first.export_md()
        fresh=self.api(core.Archive());self.assertEqual(self.text(first),self.text(fresh))
        with patch.object(os,'startfile',create=True) as opened:
            self.assertEqual(fresh.open_operation_folder(),{'ok':True})
            opened.assert_called_once_with(str(self.root/'operations'))
        with patch.object(os,'startfile',create=True,side_effect=OSError('failure')):
            self.assertEqual(fresh.open_operation_folder()['error_code'],'operationFolderOpenFailed')

    def test_redirected_log_file_rejected_without_touching_target(self):
        root=self.root/'operations';root.mkdir();outside=self.root/'outside.md';outside.write_text('private')
        month=datetime.now().astimezone().strftime('%Y-%m');link=root/(month+'.md')
        # Windows may disallow creating symlinks; resolution rejection is still exercised deterministically.
        resolve = operation_log.Path.resolve
        def redirected(path, *args, **kwargs):
            return outside if path == link else resolve(path, *args, **kwargs)
        with patch.object(operation_log.Path,'resolve',autospec=True,side_effect=redirected):
            with self.assertRaises(ValueError):operation_log.read(root,month)
        self.assertEqual(outside.read_text(),'private')

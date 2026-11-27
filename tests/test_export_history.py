"""Actual export/API directory lookups; synthetic archives, no native folder launches."""
import copy
import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

import test_archive_export as fixtures
import catalog
import core
import export_history
import obsidian_export
import test_catalog as materials


class ExportHistoryTests(unittest.TestCase):
    setUp = fixtures.ArchiveTests.setUp
    api = fixtures.ArchiveTests.api

    def library(self):
        lib = core.Archive()
        accounts = []
        for source, label in [('claude', 'Same'), ('claude', 'Same'), ('grok', 'Research'), ('gpt', 'Empty')]:
            lib, account = catalog.create_account(lib, source, label)
            accounts.append(account)
        for account in accounts[:3]:
            row = fixtures.conv(source=account['source'])
            row['account_id'] = account['id']
            lib.append(row)
        return lib, accounts

    @property
    def history(self):
        return self.root / 'vault/export-history.json'

    def test_normal_export_records_only_written_targets_and_opens_real_scoped_directories(self):
        lib, accounts = self.library(); before = copy.deepcopy(lib)
        api = self.api(lib); result = api.export_md()
        self.assertNotIn('export_history_warning', result)
        self.assertNotIn('locations', result)
        roots = []
        for account in accounts[:3]:
            location = api.get_export_locations(account['source'], account['id'])['locations'][0]
            self.assertTrue(location['available']); self.assertFalse(location['shared'])
            self.assertTrue(Path(location['path']).is_relative_to(Path(result['path'])))
            self.assertTrue(Path(location['path']).is_dir()); roots.append(location['path'])
            with patch.object(os, 'startfile', create=True) as opened:
                reply = api.open_export_folder(account['source'], account['id'], location['id'])
                self.assertTrue(reply['ok']); opened.assert_called_once_with(location['path'])
        self.assertEqual(len(set(roots)), 3)
        self.assertEqual(api.get_export_locations('gpt', accounts[3]['id']), {'locations': []})
        platform = api.get_export_locations('claude')['locations'][0]
        self.assertEqual(Path(platform['path']), Path(result['path']) / 'Claude')
        self.assertFalse(platform['shared'])
        self.assertEqual(lib, before); self.assertEqual(lib.catalog, before.catalog)
        self.assertFalse((self.history.parent / 'data.json').exists())
        self.assertFalse((self.history.parent / 'backups').exists())

    def test_flat_export_excludes_unselected_metadata_and_marks_shared_scopes(self):
        lib, accounts = self.library(); api = self.api(lib)
        result = api.export_project_md([core.conversation_id(lib[0]), core.conversation_id(lib[2])])
        for account in [accounts[0], accounts[2]]:
            location = api.get_export_locations(account['source'], account['id'])['locations'][0]
            self.assertEqual(location['path'], result['path']); self.assertTrue(location['shared'])
        self.assertTrue(api.get_export_locations('claude')['locations'][0]['shared'])
        self.assertEqual(api.get_export_locations('claude', accounts[1]['id'])['locations'], [])
        single = api.export_project_md([core.conversation_id(lib[0])])
        newest = api.get_export_locations('claude', accounts[0]['id'])['locations'][0]
        self.assertEqual(newest['path'], single['path']); self.assertFalse(newest['shared'])

    def test_materials_without_conversations_record_the_actual_account_folder(self):
        lib, accounts = self.library(); lib.clear()
        lib, _ = catalog.merge_supplements(lib, materials.supplements(), accounts[0]['id'])
        api = self.api(lib); result = api.export_md(dict(scope='account', src='claude', account_id=accounts[0]['id']))
        self.assertNotIn('error_code', result)
        row = api.get_export_locations('claude', accounts[0]['id'])['locations'][0]
        self.assertTrue(list(Path(row['path']).rglob('*.md')))
        self.assertEqual(api.get_export_locations('claude', accounts[1]['id'])['locations'], [])

    def test_legacy_unmarked_plain_archive_has_real_platform_location(self):
        api = self.api([fixtures.conv()]); result = api.export_md()
        row = api.get_export_locations('claude', '')['locations'][0]
        self.assertEqual(Path(row['path']), Path(result['path']) / 'Claude')
        self.assertFalse(row['shared'])

    def test_newest_first_rename_reload_and_missing_locations_never_fall_back(self):
        lib, accounts = self.library(); api = self.api(lib)
        first = api.export_project_md([core.conversation_id(lib[0])])
        second = api.export_project_md([core.conversation_id(lib[0])])
        api = self.api(lib)  # Fresh API instance reads persisted history.
        rows = api.get_export_locations('claude', accounts[0]['id'])['locations']
        self.assertEqual([r['path'] for r in rows], [second['path'], first['path']])
        lib.catalog['accounts'][0]['label'] = 'Renamed'
        self.assertEqual(api.get_export_locations('claude', accounts[0]['id'])['locations'], rows)
        before = self.history.read_bytes()
        Path(second['path']).rename(self.root / 'manually-moved-batch')
        changed = api.get_export_locations('claude', accounts[0]['id'])['locations']
        self.assertFalse(changed[0]['available']); self.assertTrue(changed[1]['available'])
        with patch.object(os, 'startfile', create=True) as opened:
            self.assertEqual(api.open_export_folder('claude', accounts[0]['id'], rows[0]['id'])['error_code'], 'exportLocationMissing')
            self.assertEqual(api.open_export_folder('grok', accounts[2]['id'], rows[1]['id'])['error_code'], 'exportLocationMissing')
            self.assertEqual(api.open_export_folder('claude', 'missing-account', rows[1]['id'])['error_code'], 'exportLocationMissing')
            opened.assert_not_called()
        self.assertEqual(self.history.read_bytes(), before)

    def test_cancel_failure_and_stale_selection_do_not_create_records(self):
        lib, _ = self.library(); api = self.api(lib)
        api._pick_dir = lambda initial: None
        self.assertEqual(api.export_md(), {'cancelled': True})
        self.assertEqual(api.export_project_md([core.conversation_id(lib[0])]), {'cancelled': True})
        self.assertFalse(self.history.exists())
        api._pick_dir = lambda initial: self.root / 'exports'
        self.assertIn('error_code', api.export_project_md(['missing']))
        with patch.object(obsidian_export, 'export_library', side_effect=OSError('synthetic export failure')):
            self.assertIn('error_code', api.export_md())
        self.assertFalse(self.history.exists())

    def test_history_atomic_failure_preserves_successful_files_and_old_index(self):
        lib, accounts = self.library(); api = self.api(lib)
        api.export_md(); before = self.history.read_bytes()
        with patch.object(export_history.core, 'atomic_write', side_effect=OSError('synthetic index full')):
            result = api.export_project_md([core.conversation_id(lib[0])])
        self.assertNotIn('error_code', result); self.assertIn('synthetic index full', result['export_history_warning'])
        self.assertTrue((Path(result['path']) / 'README.md').is_file())
        self.assertEqual(self.history.read_bytes(), before)
        self.assertEqual(len(api.get_export_locations('claude', accounts[0]['id'])['locations']), 1)

    def test_corrupt_index_is_not_overwritten_or_used_to_launch_anything(self):
        lib, accounts = self.library(); api = self.api(lib)
        self.history.parent.mkdir(); self.history.write_text('{broken', encoding='utf-8')
        before = self.history.read_bytes(); result = api.export_md()
        self.assertNotIn('error_code', result); self.assertIn('export_history_warning', result)
        self.assertEqual(self.history.read_bytes(), before)
        self.assertEqual(api.get_export_locations('claude', accounts[0]['id'])['error_code'], 'exportHistoryUnavailable')
        with patch.object(os, 'startfile', create=True) as opened:
            self.assertIn('error_code', api.open_export_folder('claude', accounts[0]['id'], 'unknown'))
            opened.assert_not_called()

    def test_parent_absolute_and_file_targets_are_not_opened(self):
        lib, accounts = self.library(); api = self.api(lib); api.export_md()
        original = json.loads(self.history.read_text('utf-8'))
        for relative in ['../outside', str(self.root), 'README.md']:
            with self.subTest(relative=relative):
                data = copy.deepcopy(original)
                item = next(item for item in data['exports'][0]['locations'] if item['account_id'] == accounts[0]['id'])
                item['relative'] = relative
                self.history.write_text(json.dumps(data), encoding='utf-8')
                with patch.object(os, 'startfile', create=True) as opened:
                    self.assertIn('error_code', api.open_export_folder('claude', accounts[0]['id'], data['exports'][0]['id']))
                    opened.assert_not_called()

    def test_no_history_lookup_is_read_only_and_native_open_error_is_reported(self):
        lib, accounts = self.library(); api = self.api(lib)
        self.assertEqual(api.get_export_locations('claude', accounts[0]['id']), {'locations': []})
        self.assertFalse(self.history.parent.exists())
        api.export_md(); row = api.get_export_locations('claude', accounts[0]['id'])['locations'][0]
        with patch.object(os, 'startfile', create=True, side_effect=OSError('synthetic explorer error')):
            self.assertEqual(api.open_export_folder('claude', accounts[0]['id'], row['id'])['error_code'], 'exportFolderOpenFailed')

    def test_current_export_open_survives_index_failure_without_reexport_or_extra_log(self):
        lib, _ = self.library(); api = self.api(lib)
        with patch.object(export_history.core, 'atomic_write', side_effect=OSError('synthetic disk failure')):
            # The exporter itself uses a separate atomic snapshot writer.
            result = api.export_md()
        self.assertIn('export_history_warning', result)
        self.assertTrue(Path(result['path']).is_dir())
        before = {str(p): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        with patch.object(os, 'startfile', create=True) as opened:
            self.assertTrue(api.open_export_result(result['export_token'])['ok'])
            opened.assert_called_once_with(result['path'])
        self.assertEqual(before, {str(p): p.read_bytes() for p in self.root.rglob('*') if p.is_file()})

    def test_current_export_shortcuts_are_exact_scoped_session_only_capabilities(self):
        lib, _ = self.library(); api = self.api(lib)
        first = api.export_md(); second = api.export_project_md([core.conversation_id(lib[0])])
        with patch.object(os, 'startfile', create=True) as opened:
            for result in (first, second):
                self.assertEqual(api.open_export_result(result['export_token'])['path'], result['path'])
                self.assertEqual(opened.call_args.args, (result['path'],))
            opened.reset_mock()
            for bad in (first['path'], '../', None, {}, [first['export_token']]):
                self.assertEqual(api.open_export_result(bad)['error_code'], 'exportResultUnavailable')
            restarted = self.api(lib)
            self.assertEqual(restarted.open_export_result(first['export_token'])['error_code'], 'exportResultUnavailable')
            opened.assert_not_called()
            rows = restarted.get_export_locations('claude')['locations']
            self.assertEqual(len(rows), 2)
            self.assertTrue(restarted.open_export_folder('claude', None, rows[0]['id'])['ok'])

    def test_current_export_open_failure_can_retry_without_changing_output_or_index(self):
        lib, _ = self.library(); api = self.api(lib); result = api.export_md()
        before = self.history.read_bytes()
        with patch.object(os, 'startfile', create=True, side_effect=OSError('synthetic shell error')):
            reply = api.open_export_result(result['export_token'])
            self.assertEqual(reply['error_code'], 'exportFolderOpenFailed')
            self.assertEqual(reply['path'], result['path'])
        with patch.object(os, 'startfile', create=True) as opened:
            self.assertTrue(api.open_export_result(result['export_token'])['ok'])
            opened.assert_called_once()
        Path(result['path']).rename(self.root / 'moved')
        with patch.object(os, 'startfile', create=True) as opened:
            self.assertEqual(api.open_export_result(result['export_token'])['error_code'], 'exportLocationMissing')
            opened.assert_not_called()
        self.assertEqual(self.history.read_bytes(), before)

    def test_corrupt_history_open_is_distinct_from_shell_failure(self):
        lib, accounts = self.library(); api = self.api(lib); result = api.export_md()
        self.history.write_text('{broken', encoding='utf-8')
        with patch.object(os, 'startfile', create=True) as opened:
            self.assertEqual(api.open_export_folder('claude', accounts[0]['id'], 'unknown')['error_code'], 'exportHistoryUnavailable')
            opened.assert_not_called()
            self.assertTrue(api.open_export_result(result['export_token'])['ok'])


if __name__ == '__main__':
    unittest.main()

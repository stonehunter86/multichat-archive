"""Presentation writes are isolated from archive data; all fixtures are synthetic."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import test_import as fixtures
import core
import catalog
import sidebar


class SidebarTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.src = self.root / 'input'
        self.src.mkdir()
        harness = fixtures.ImportTests()
        harness.root, harness.src = self.root, self.src
        self.api, _ = harness.api()
        self.lib, self.a = catalog.create_account(core.Archive(), 'grok', '1')
        self.lib.append(dict(uuid='same', source='grok', account_id=self.a['id'], name='needle',
                             created_at='', updated_at='', messages=[]))
        self.disk = self.api._library.__globals__['DATA_JSON']
        core.save_library(self.lib, self.disk)
        self.before = self.disk.read_bytes()
        self.path = self.disk.parent / 'sidebar.json'

    def test_empty_library_has_no_default_platform_groups(self):
        self.assertEqual(sidebar.load(self.path, core.Archive())['groups'], [])

    def test_create_append_rename_hide_and_restore_without_archive_writes(self):
        initial = self.api.get_sidebar()
        self.assertEqual([g['source'] for g in initial['groups']], ['grok'])
        self.assertFalse(self.path.exists())
        result = self.api.edit_sidebar('create_group', dict(source='gpt', label='GPT'))
        self.assertEqual([g['source'] for g in result['groups']], ['grok', 'gpt'])
        self.api.edit_sidebar('rename_account', dict(source='grok', account_id=self.a['id'], label='Work'))
        self.api.edit_sidebar('hide_account', dict(source='grok', account_id=self.a['id'], confirmed=True))
        self.api.edit_sidebar('hide_group', dict(source='grok', confirmed=True))
        self.assertTrue(self.api.get_sidebar()['accounts'][self.a['id']]['hidden'])
        self.assertTrue(sidebar.load(self.path, self.lib)['groups'][0]['hidden'])
        restored = self.api.edit_sidebar('create_group', dict(source='grok', label='Restored'))
        self.assertEqual(len(restored['groups']), 2)
        self.assertFalse(restored['groups'][0]['hidden'])
        self.assertFalse(restored['accounts'][self.a['id']]['hidden'])
        self.assertEqual(restored['accounts'][self.a['id']]['label'], 'Work')
        self.assertEqual(self.disk.read_bytes(), self.before)
        self.assertEqual(self.api.search('needle'), [core.conversation_id(self.lib[0])])
        self.assertEqual(len(self.api.project_search('needle')), 1)
        self.assertFalse((self.disk.parent / 'backups').exists())

    def test_invalid_actions_confirmation_and_foreign_identity_are_zero_write(self):
        for action, opts in [('create_group', dict(source='unknown', label='x')),
                             ('rename_group', dict(source='grok', label=' ')),
                             ('hide_group', dict(source='grok')),
                             ('hide_account', dict(source='grok', account_id=self.a['id'])),
                             ('rename_account', dict(source='claude', account_id=self.a['id'], label='x')),
                             ('rename_account', dict(source='grok', account_id='missing', label='x'))]:
            with self.subTest(action=action, opts=opts):
                self.assertIn('error_code', self.api.edit_sidebar(action, opts))
                self.assertFalse(self.path.exists())
                self.assertEqual(self.disk.read_bytes(), self.before)

    def test_failed_save_retains_previous_display_state_and_data(self):
        self.api.edit_sidebar('rename_group', dict(source='grok', label='Before'))
        before = self.path.read_bytes()
        replace = core.os.replace
        def fail(src, dst):
            if Path(dst) == self.path:
                raise OSError('synthetic sidebar write failure')
            return replace(src, dst)
        with patch.object(core.os, 'replace', side_effect=fail):
            self.assertIn('error_code', self.api.edit_sidebar('hide_group', dict(source='grok', confirmed=True)))
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.disk.read_bytes(), self.before)

    def test_corrupt_display_state_is_reported_and_not_overwritten(self):
        self.path.write_text('{broken', encoding='utf-8')
        before = self.path.read_bytes()
        self.assertIn('error_code', self.api.get_sidebar())
        self.assertIn('error_code', self.api.edit_sidebar('create_group', dict(source='gpt', label='GPT')))
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.disk.read_bytes(), self.before)

    def test_discovery_keeps_hidden_groups_and_appends_new_source(self):
        self.api.edit_sidebar('hide_group', dict(source='grok', confirmed=True))
        state = sidebar.load(self.path, self.lib)
        changed = copy.deepcopy(self.lib)
        changed.append(dict(uuid='other', source='deepseek', messages=[]))
        found = sidebar.load(self.path, changed)
        self.assertEqual(found['groups'][:len(state['groups'])], state['groups'])
        self.assertEqual(found['groups'][-1]['source'], 'deepseek')

    def add_accounts(self):
        self.lib, second = catalog.create_account(self.lib, 'grok', '2')
        self.lib, third = catalog.create_account(self.lib, 'grok', '3')
        self.lib, foreign = catalog.create_account(self.lib, 'gpt', '1')
        core.save_library(self.lib, self.disk)
        self.before = self.disk.read_bytes()
        self.api._lib = None
        return second['id'], third['id'], foreign['id']

    def test_old_config_read_only_and_reorder_persists_without_identity_changes(self):
        second, third, _ = self.add_accounts()
        old = self.api.get_sidebar()
        old.pop('account_order')
        self.path.write_text(json.dumps(old), encoding='utf-8')
        prior = self.path.read_bytes()
        self.assertEqual(self.api.get_sidebar()['account_order'], {})
        self.assertEqual(self.path.read_bytes(), prior)
        backups = {str(p.relative_to(self.disk.parent)): p.read_bytes() for p in (self.disk.parent / 'backups').rglob('*') if p.is_file()}
        order = [third, self.a['id'], second]
        result = self.api.edit_sidebar('reorder_accounts', dict(source='grok', account_ids=order))
        self.assertEqual(result['account_order']['grok'], order)
        self.assertEqual(sidebar.load(self.path, core.load_library(self.disk))['account_order']['grok'], order)
        self.assertEqual(self.disk.read_bytes(), self.before)
        self.assertEqual([a['label'] for a in core.load_library(self.disk).catalog['accounts'] if a['source'] == 'grok'], ['1', '2', '3'])
        self.assertEqual({str(p.relative_to(self.disk.parent)): p.read_bytes() for p in (self.disk.parent / 'backups').rglob('*') if p.is_file()}, backups)

    def test_hidden_slots_restore_and_new_accounts_append(self):
        second, third, _ = self.add_accounts()
        self.api.edit_sidebar('reorder_accounts', dict(source='grok', account_ids=[third, self.a['id'], second]))
        self.api.edit_sidebar('rename_account', dict(source='grok', account_id=self.a['id'], label='Work'))
        self.api.edit_sidebar('hide_account', dict(source='grok', account_id=self.a['id'], confirmed=True))
        result = self.api.edit_sidebar('reorder_accounts', dict(source='grok', account_ids=[second, third]))
        self.assertEqual(result['account_order']['grok'], [second, self.a['id'], third])
        restored = self.api.edit_sidebar('create_group', dict(source='grok', label='Restored'))
        self.assertEqual(restored['account_order']['grok'], [second, self.a['id'], third])
        self.assertEqual(restored['accounts'][self.a['id']], dict(label='Work', hidden=False))
        self.assertEqual(self.disk.read_bytes(), self.before)
        self.lib, new = catalog.create_account(self.lib, 'grok', '4')
        core.save_library(self.lib, self.disk)
        self.api._lib = None
        updated = self.disk.read_bytes()
        result = self.api.edit_sidebar('reorder_accounts', dict(source='grok', account_ids=[second, self.a['id'], third, new['id']]))
        self.assertEqual(result['account_order']['grok'], [second, self.a['id'], third, new['id']])
        self.assertEqual(self.disk.read_bytes(), updated)

    def test_reorder_rejects_invalid_foreign_partial_hidden_and_stale_targets_without_writes(self):
        second, third, foreign = self.add_accounts()
        self.api.edit_sidebar('rename_group', dict(source='grok', label='Original'))
        prior = self.path.read_bytes()
        for order in [None, 'all', [], [self.a['id'], second], [self.a['id'], second, second],
                      [self.a['id'], second, foreign], [self.a['id'], second, 'missing'], [self.a['id'], second, []]]:
            with self.subTest(order=order):
                self.assertIn('error_code', self.api.edit_sidebar('reorder_accounts', dict(source='grok', account_ids=order)))
                self.assertEqual(self.path.read_bytes(), prior)
                self.assertEqual(self.disk.read_bytes(), self.before)
        self.api.edit_sidebar('hide_account', dict(source='grok', account_id=third, confirmed=True))
        prior = self.path.read_bytes()
        self.assertIn('error_code', self.api.edit_sidebar('reorder_accounts', dict(source='grok', account_ids=[self.a['id'], second, third])))
        self.assertEqual(self.path.read_bytes(), prior)
        self.api.edit_sidebar('hide_group', dict(source='grok', confirmed=True))
        prior = self.path.read_bytes()
        self.assertIn('error_code', self.api.edit_sidebar('reorder_accounts', dict(source='grok', account_ids=[second, self.a['id']])))
        self.assertEqual(self.path.read_bytes(), prior)

    def test_reorder_save_failure_and_corrupt_order_preserve_prior_bytes(self):
        second, third, foreign = self.add_accounts()
        self.api.edit_sidebar('rename_group', dict(source='grok', label='Original'))
        prior = self.path.read_bytes()
        with patch.object(core.os, 'replace', side_effect=OSError('synthetic order write failure')):
            self.assertIn('error_code', self.api.edit_sidebar('reorder_accounts', dict(source='grok', account_ids=[third, second, self.a['id']])))
        self.assertEqual(self.path.read_bytes(), prior)
        old = json.loads(prior)
        for orders in [None, [], {'grok': [second, second]}, {'grok': [foreign]}, {'grok': [1]}, {'grok': [[]]}]:
            with self.subTest(orders=orders):
                self.path.write_text(json.dumps(dict(old, account_order=orders)), encoding='utf-8')
                corrupt = self.path.read_bytes()
                self.assertIn('error_code', self.api.get_sidebar())
                self.assertIn('error_code', self.api.edit_sidebar('reorder_accounts', dict(source='grok', account_ids=[third, second, self.a['id']])))
                self.assertEqual(self.path.read_bytes(), corrupt)
                self.assertEqual(self.disk.read_bytes(), self.before)

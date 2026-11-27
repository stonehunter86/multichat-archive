"""Synthetic Grok step-one regressions; no private data or network."""
import copy
import json
import sys
import tempfile
import unittest
import zipfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'v2'))
import core
import grok_import
import test_import


def fixture():
    def message(mid, sender, parent=''):
        return {'response': {'_id': mid, 'conversation_id': 'one', 'message': '正文 ' + mid,
                'sender': sender, 'create_time': {'$date': {'$numberLong': '1735689600123'}},
                'parent_response_id': parent, 'file_attachments': ['asset-id'],
                'xai_user_id': 'PRIVATE_SENTINEL', 'metadata': {'memoryReferences': [
                    {'summary': 'reference', 'conversationId': 'other'}]}}}
    return {'conversations': [{'conversation': {'id': 'one', 'title': 'Synthetic Grok',
            'create_time': '2025-01-01T00:00:00Z', 'modify_time': '2025-01-02T00:00:00Z',
            'user_id': 'PRIVATE_SENTINEL'},
            'responses': [message('a', 'human'), message('b', 'ASSISTANT', 'a')]}],
            'projects': [], 'user': {'name': 'PRIVATE_SENTINEL'}}


class GrokTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.src = self.root / 'input'
        self.src.mkdir()

    def write_zip(self, data=None, name='export.zip', member='ttl/30d/export_data/batch/' + grok_import.BACKEND):
        with zipfile.ZipFile(self.src / name, 'w') as z:
            z.writestr(member, json.dumps(fixture() if data is None else data))
            z.writestr('prod-mc-auth-mgmt-api.json', 'not valid JSON; must not be read')

    def load(self):
        return core.load_backup_folder(self.src, Counter())

    def test_zip_role_time_references_and_privacy(self):
        self.write_zip()
        cs = self.load()
        self.assertEqual(core.find_backup_folders(self.src), [self.src])
        self.assertEqual([m['sender'] for m in cs[0]['messages']], ['human', 'assistant'])
        self.assertEqual(cs[0]['messages'][0]['created_at'], '2025-01-01T00:00:00.123000Z')
        self.assertEqual(cs[0]['messages'][1]['parent_uuid'], 'a')
        self.assertEqual(cs[0]['messages'][0]['grok']['attachment_ids'], ['asset-id'])
        self.assertIn('memoryReferences', cs[0]['messages'][0]['grok'])
        self.assertNotIn('PRIVATE_SENTINEL', json.dumps(cs))
        self.assertEqual(core.annotate_attachments(cs), {})

    def test_unpacked_nested_and_zip_have_same_records(self):
        data = fixture()
        self.write_zip(data)
        zipped = self.load()
        (self.src / 'export.zip').unlink()
        p = self.src / 'ttl/30d/export_data/batch' / grok_import.BACKEND
        p.parent.mkdir(parents=True)
        p.write_text(json.dumps(data), encoding='utf-8')
        self.assertEqual(self.load(), zipped)

    def test_ambiguous_and_mixed_batches_rejected(self):
        self.write_zip()
        self.write_zip(name='other.zip')
        with self.assertRaises(core.BackupValidationError): self.load()
        (self.src / 'other.zip').unlink()
        (self.src / 'conversations.json').write_text('[]')
        with self.assertRaises(core.BackupValidationError): self.load()

    def test_malformed_records_fail_before_write(self):
        mutations = [lambda d: d['conversations'][0]['responses'][0]['response'].update(sender='TOOL'),
                     lambda d: d['conversations'][0]['responses'][0]['response'].update(create_time={'$date': {}}),
                     lambda d: d['conversations'][0]['responses'][0]['response'].update(parent_response_id='b'),
                     lambda d: d['conversations'][0]['responses'][1]['response'].update(parent_response_id='missing'),
                     lambda d: d['conversations'][0]['responses'][1]['response'].update(_id='a'),
                     lambda d: d['conversations'][0]['responses'][1]['response'].update(conversation_id='other')]
        for mutate in mutations:
            with self.subTest(mutate=mutate):
                data = fixture(); mutate(data); self.write_zip(data)
                before = (self.src / 'export.zip').read_bytes()
                with self.assertRaises(core.BackupValidationError): self.load()
                self.assertEqual((self.src / 'export.zip').read_bytes(), before)

    def test_branch_preserved_not_silently_dropped(self):
        data = fixture()
        third = copy.deepcopy(data['conversations'][0]['responses'][1])
        third['response']['_id'] = 'c'
        data['conversations'][0]['responses'].append(third)
        self.write_zip(data)
        self.assertEqual([m['uuid'] for m in self.load()[0]['messages']], ['a', 'b', 'c'])

    def test_duplicate_and_corrupt_zip_members(self):
        self.write_zip(member='../' + grok_import.BACKEND)
        with self.assertRaises(core.BackupValidationError): self.load()
        self.write_zip()
        with zipfile.ZipFile(self.src / 'export.zip', 'a') as z:
            z.writestr('other/' + grok_import.BACKEND, '{}')
        with self.assertRaises(core.BackupValidationError): self.load()
        (self.src / 'export.zip').unlink()
        (self.src / 'grok-broken.zip').write_bytes(b'broken')
        with self.assertRaises(core.BackupValidationError): self.load()

    def test_merge_persistence_skip_and_update(self):
        self.write_zip(); rows = self.load()
        library, result = core.merge_into_library(rows, [])
        self.assertEqual(result['added'], 1)
        dest = self.root / 'library/data.json'
        core.save_library(library, dest); before = dest.read_bytes()
        library, result = core.merge_into_library(self.load(), core.load_library(dest))
        self.assertEqual(result['skipped'], 1)
        self.assertFalse(core.save_library(library, dest))
        self.assertEqual(dest.read_bytes(), before)
        data = fixture(); data['conversations'][0]['conversation']['modify_time'] = '2025-01-03T00:00:00Z'
        data['conversations'][0]['responses'][0]['response']['message'] = 'updated'
        self.write_zip(data)
        library, result = core.merge_into_library(self.load(), library)
        self.assertEqual(result['updated'], 1)
        self.assertEqual(library[0]['messages'][0]['blocks'][0]['text'], 'updated')

    def test_actual_api_merge_and_repeat(self):
        self.write_zip()
        api, _ = test_import.ImportTests.api(self)
        first = api.scan_and_merge()
        self.assertNotIn('error_code', first, first)
        self.assertEqual(first['added'], 1)
        self.assertEqual(first['attachments'], 0)
        self.assertEqual(api.scan_and_merge()['skipped'], 1)
        cs = core.load_library(self.root / 'vault/data.json')
        self.assertEqual(len(cs[0]['messages']), 2)
        public = api.get_conversations()
        self.assertEqual(public[0]['source'], 'grok')
        self.assertEqual(api.get_conversation(public[0]['id'])['messages'], cs[0]['messages'])
        self.assertEqual(api.search('正文'), [public[0]['id']])
        self.assertEqual(api.search('not-present'), [])
        before = (self.root / 'vault/data.json').read_bytes()
        invalid = fixture()
        invalid['conversations'][0]['responses'][0]['response']['sender'] = 'UNKNOWN'
        self.write_zip(invalid)
        self.assertIn('error_code', api.scan_and_merge())
        self.assertEqual((self.root / 'vault/data.json').read_bytes(), before)

    def test_grok_does_not_inherit_selected_claude_tab(self):
        import catalog
        self.write_zip()
        lib, account = catalog.create_account(core.Archive(), 'claude', '1号')
        dest = self.root / 'vault/data.json'
        core.save_library(lib, dest)
        api, _ = test_import.ImportTests.api(self)
        result = api.scan_and_merge(account['id'])
        self.assertNotIn('error_code', result, result)
        self.assertEqual(result['account_id'], '')
        self.assertFalse(core.load_library(dest)[0].get('account_id'))
        self.assertEqual(core.load_library(dest).catalog['accounts'], lib.catalog['accounts'])


if __name__ == '__main__': unittest.main()

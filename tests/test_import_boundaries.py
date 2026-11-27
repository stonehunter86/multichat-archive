"""Synthetic export boundaries and project collections through the actual API."""
import copy
import itertools
import json
import tempfile
import unittest
import zipfile
from collections import Counter
from pathlib import Path

import test_import as fixtures
import test_catalog as materials
import test_grok_import as grok_fixtures
import core
import catalog
import grok_import
import obsidian_export


class BoundaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.src = self.root / 'input'
        self.src.mkdir()

    def write(self, name, obj):
        path = self.src / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(obj), encoding='utf-8')
        return path

    def api(self, source='claude'):
        f = fixtures.ImportTests()
        f.root, f.src = self.root, self.src
        api, calls = f.api()
        lib, a = catalog.create_account(core.Archive(), source, 'Synthetic A')
        lib, b = catalog.create_account(lib, source, 'Synthetic B')
        core.save_library(lib, api._library.__globals__['DATA_JSON'])
        return api, a, b, calls

    def stable(self):
        return {p.relative_to(self.root).as_posix(): p.read_bytes()
                for p in self.root.rglob('*') if p.is_file()
                and p.relative_to(self.root).parts[0] not in ('operations','diagnostics')}

    def boundary(self):
        obj = grok_fixtures.fixture()
        obj['conversations'][0]['responses'][0]['response']['parent_response_id'] = 'outside-export'
        obj['conversations'][0]['responses'][1]['response']['sender'] = 'assistant'
        return obj

    def normalize(self, obj):
        return grok_import.normalize(obj['conversations'][0], Counter())

    def test_one_external_human_root_keeps_all_branches_and_original_references_regardless_of_order(self):
        obj = self.boundary()
        branch = copy.deepcopy(obj['conversations'][0]['responses'][1])
        branch['response']['_id'] = 'branch'
        obj['conversations'][0]['responses'].append(branch)
        original = copy.deepcopy(obj)
        expected = None
        for order in itertools.permutations(obj['conversations'][0]['responses']):
            candidate = copy.deepcopy(obj)
            candidate['conversations'][0]['responses'] = list(order)
            stats = Counter()
            row = grok_import.normalize(candidate['conversations'][0], stats)
            self.assertEqual(stats['grok.boundary_roots'], 1)
            self.assertEqual([m['uuid'] for m in row['messages']], ['a', 'b', 'branch'])
            self.assertEqual([m['parent_uuid'] for m in row['messages']], ['outside-export', 'a', 'a'])
            self.assertEqual(row, expected or row)
            expected = row
        self.assertEqual(obj, original)

    def test_external_parent_rejects_nonhuman_nonroot_multiple_disconnected_or_cyclic_shapes(self):
        def change(obj, index, **values):
            obj['conversations'][0]['responses'][index]['response'].update(values)
        cases = [
            lambda d: change(d, 0, sender='assistant'),
            lambda d: change(d, 0, parent_response_id=''),
            lambda d: change(d, 1, parent_response_id='another-missing'),
            lambda d: change(d, 1, parent_response_id='outside-export'),
            lambda d: change(d, 1, parent_response_id=''),
            lambda d: change(d, 1, parent_response_id='b'),
            lambda d: change(d, 0, create_time='2026-01-01T00:00:00Z'),
        ]
        for index, mutate in enumerate(cases):
            obj = self.boundary()
            mutate(obj)
            if index == 1:
                change(obj, 1, parent_response_id='missing-interior', sender='human')
            with self.subTest(index=index), self.assertRaises(core.BackupValidationError):
                self.normalize(obj)
        obj = self.boundary()
        # An unrelated internal cycle must not be hidden by the valid boundary.
        for mid, parent in [('c', 'd'), ('d', 'c')]:
            extra = copy.deepcopy(obj['conversations'][0]['responses'][1])
            extra['response'].update(_id=mid, parent_response_id=parent)
            obj['conversations'][0]['responses'].append(extra)
        with self.assertRaises(core.BackupValidationError):
            self.normalize(obj)

    def test_parent_types_duplicate_ids_and_normal_internal_cycles_still_refuse(self):
        for value in (False, 0, [], {}, True, ['a']):
            obj = self.boundary()
            obj['conversations'][0]['responses'][0]['response']['parent_response_id'] = value
            with self.subTest(value=value), self.assertRaises(core.BackupValidationError):
                self.normalize(obj)
        for mid, parent in [('a', 'outside-export'), ('b', 'b')]:
            obj = self.boundary()
            obj['conversations'][0]['responses'][1]['response'].update(_id=mid, parent_response_id=parent)
            with self.assertRaises(core.BackupValidationError):
                self.normalize(obj)
        obj = grok_fixtures.fixture()
        obj['conversations'][0]['responses'][0]['response']['parent_response_id'] = 'b'
        with self.assertRaises(core.BackupValidationError):
            self.normalize(obj)

    def test_boundary_api_restart_repeat_account_isolation_and_failure_no_main_data_writes(self):
        path = self.write(grok_import.BACKEND, self.boundary())
        api, a, b, calls = self.api('grok')
        first = api.scan_import(dict(source='grok', account_id=a['id']))
        self.assertNotIn('error_code', first, first)
        self.assertEqual(first['added'], 1)
        data = api._library.__globals__['DATA_JSON']
        imported = core.load_library(data)
        self.assertEqual(imported[0]['messages'][0]['parent_uuid'], 'outside-export')
        before = data.read_bytes()
        repeat = api.scan_import(dict(source='grok', account_id=a['id']))
        self.assertEqual(repeat['skipped'], 1)
        self.assertEqual(data.read_bytes(), before)
        second = api.scan_import(dict(source='grok', account_id=b['id']))
        self.assertEqual(second['added'], 1)
        self.assertEqual(len(core.load_library(data)), 2)
        invalid = self.boundary()
        invalid['conversations'][0]['responses'][1]['response']['parent_response_id'] = 'missing'
        path.write_text(json.dumps(invalid), encoding='utf-8')
        before_tree, cache, before_calls = self.stable(), api._library(), list(calls)
        failed = api.scan_import(dict(source='grok', account_id=a['id']))
        self.assertEqual(failed.get('error_code'), 'invalidBackup', failed)
        self.assertEqual(self.stable(), before_tree)
        self.assertEqual(calls, before_calls)
        self.assertIs(api._library(), cache)

    def projects(self):
        first = copy.deepcopy(materials.supplements()['projects'][0])
        second = copy.deepcopy(first)
        second.update(uuid='p2', name='Project 2')
        second['docs'][0].update(uuid='d2', content='Second document needle')
        return [first, second]

    def test_project_object_array_empty_and_zip_preserve_fields_documents_without_source_mutation(self):
        rows = self.projects()
        for obj, expected in [(rows[0], rows[:1]), (rows, rows), ([], [])]:
            path = self.write('projects.json', obj)
            before = path.read_bytes()
            parsed = catalog.load_supplements(self.src)
            self.assertEqual(parsed['projects'], expected)
            self.assertEqual(path.read_bytes(), before)
            path.unlink()
            archive = self.src / 'projects-000.zip'
            with zipfile.ZipFile(archive, 'w') as z:
                z.writestr('projects/synthetic.json', json.dumps(obj))
            zipped = catalog.load_supplements(self.src)
            self.assertEqual(zipped['projects'], expected)
            archive.unlink()

    def test_project_collection_api_relationships_restart_export_and_accounts(self):
        conv = fixtures.claude()
        conv['project_uuid'] = 'p'
        self.write('conversations.json', [conv])
        self.write('projects.json', self.projects())
        self.write('memories.json', [dict(conversations_memory='Global needle',
            project_memories={'p': 'First project memory', 'p2': 'Second project memory'})])
        api, a, b, _ = self.api()
        for account in (a, b):
            first = api.scan_import(dict(source='claude', account_id=account['id']))
            self.assertNotIn('error_code', first, first)
            self.assertEqual(first['supplements']['projects']['added'], 2)
            self.assertEqual(first['supplements']['documents']['added'], 2)
            self.assertEqual(first['supplements']['memories']['added'], 3)
        data = api._library.__globals__['DATA_JSON']
        lib = core.load_library(data)
        self.assertEqual((len(lib), len(lib.catalog['projects']), len(lib.catalog['memories'])), (2, 4, 6))
        self.assertEqual(len({catalog.identity('projects', p) for p in lib.catalog['projects']}), 4)
        for conv in lib:
            project = next(p for p in lib.catalog['projects'] if catalog.identity('projects', p) == catalog.project_for(lib, conv))
            self.assertEqual(project['account_id'], conv['account_id'])
        self.assertFalse(any(m['orphan'] for m in catalog.overview(lib)['memories']))
        files, counts = obsidian_export.plan(lib)
        self.assertEqual((counts['projects'], counts['documents'], counts['memories']), (4, 4, 6))
        exported = '\n'.join(v for v in files.values() if isinstance(v, str))
        self.assertIn('Second document needle', exported)
        self.assertIn('Second project memory', exported)
        before = data.read_bytes()
        repeat = api.scan_import(dict(source='claude', account_id=a['id']))
        self.assertEqual(repeat['skipped'], 1)
        self.assertEqual(repeat['supplements']['projects']['skipped'], 2)
        self.assertEqual(data.read_bytes(), before)

    def test_project_collection_invalid_row_or_late_duplicate_rejects_whole_transaction(self):
        self.write('conversations.json', [fixtures.claude()])
        api, a, _, calls = self.api()
        good = self.projects()[0]
        bad_docs = dict(copy.deepcopy(good), uuid='bad', docs=None)
        duplicate_docs = copy.deepcopy(good)
        duplicate_docs['docs'] *= 2
        for obj in (None, 'invalid', 2, [good, None], [good, []], [[good]],
                    {'projects': [good]}, [good, good], [good, bad_docs], [duplicate_docs]):
            with self.subTest(shape=type(obj).__name__):
                self.write('projects.json', obj)
                before, cache, before_calls = self.stable(), api._library(), list(calls)
                result = api.scan_import(dict(source='claude', account_id=a['id']))
                self.assertEqual(result.get('error_code'), 'invalidBackup', result)
                self.assertEqual(self.stable(), before)
                self.assertIs(api._library(), cache)
                self.assertEqual(calls, before_calls)

    def test_project_array_does_not_bypass_unknown_conversation_block_refusal(self):
        self.write('projects.json', self.projects())
        self.write('conversations.json', [fixtures.claude(block='synthetic_unknown_block')])
        api, a, _, calls = self.api()
        before, cache = self.stable(), api._library()
        result = api.scan_import(dict(source='claude', account_id=a['id']))
        self.assertEqual(result.get('error_code'), 'invalidBackup', result)
        self.assertIn('Unknown content blocks', result['detail'])
        self.assertEqual(api.scan_and_merge(a['id']).get('error_code'), 'unknownBlocks')
        self.assertEqual(self.stable(), before)
        self.assertIs(api._library(), cache)
        self.assertEqual(calls, [])


if __name__ == '__main__':
    unittest.main()

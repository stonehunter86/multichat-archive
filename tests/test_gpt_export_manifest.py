"""Observed export inventory, exact batch/size validation, source leases and real API."""
import copy
from collections import Counter
import json
from pathlib import Path
import unittest

import core
import import_engine
import rule_packages
import test_import as fixture


class GptManifestTests(unittest.TestCase):
    setUp = fixture.ImportTests.setUp
    json_file = fixture.ImportTests.json_file
    api = fixture.ImportTests.api

    def gpt(self, uid='one'):
        cases = json.loads((Path(__file__).parent / 'fixtures/t11-adapters.json').read_text(encoding='utf-8'))['cases']
        row = copy.deepcopy(next(case['input'] for case in cases if case['provider'] == 'gpt' and case['expect']['accepted']))
        row['id'] = uid
        row['conversation_id'] = uid
        return row

    def layout(self, shards=2, resources=0):
        for number in range(shards):
            self.json_file(f'conversations-{number:03}.json', [self.gpt(str(number))])
        for number in range(resources):
            path = self.src / f'file_{number:04}.bin'
            path.write_bytes(b'synthetic bytes')
        self.json_file('metadata/export_manifest.json', dict(artifacts=[], omissions=[], incomplete_corpora=[],
            inventory_warnings=[], redactions=[], requested_at='synthetic'))
        paths = sorted(path for path in self.src.rglob('*') if path.is_file())
        doc = dict(version=1, manifest_file='export_manifest.json',
            export_files=[dict(path=path.relative_to(self.src).as_posix(), size_bytes=path.stat().st_size) for path in paths],
            logical_files={'conversations': dict(files=[f'conversations-{n:03}.json' for n in range(shards)],
                sharded=True, shard_count=shards)})
        self.json_file('export_manifest.json', doc)
        return doc

    def load(self):
        return import_engine.load_conversations(self.src, Counter(), snapshot=import_engine.builtin_snapshot())

    def test_16_shards_and_628_resources_are_a_single_complete_644_file_inventory(self):
        doc = self.layout(16, 627)
        self.assertEqual(len(doc['export_files']), 644)
        rows = self.load()
        self.assertEqual(len(rows), 16)
        self.assertEqual({row['source'] for row in rows}, {'gpt'})

    def test_actual_api_import_reimport_restart_and_account_are_preserved(self):
        self.layout(3)
        api, _ = self.api()
        result = api.scan_and_merge()
        self.assertEqual(result.get('added'), 3, result)
        self.assertEqual(api.scan_and_merge().get('added'), 0)
        self.assertEqual(len(api._library()), 3)
        self.assertEqual(len(core.load_library(api._library.__globals__['DATA_JSON'])), 3)
        api.cancel_pending_import()
        other, _ = self.api()
        self.assertEqual(other.scan_and_merge().get('added'), 0)

    def test_original_two_field_groups_remain_supported(self):
        doc = self.layout()
        del doc['logical_files']['conversations']['shard_count']
        self.json_file('export_manifest.json', doc)
        self.assertEqual(len(self.load()), 2)

    def test_mixed_groups_with_optional_count_and_single_file_are_supported(self):
        doc = self.layout(1)
        doc['logical_files']['conversations']['sharded'] = False
        doc['logical_files']['metadata'] = dict(files=['metadata/export_manifest.json'], sharded=False)
        self.json_file('export_manifest.json', doc)
        self.assertEqual(len(self.load()), 1)

    def test_count_types_conflicts_and_unknown_group_fields_reject(self):
        doc = self.layout()
        for count in (True, False, None, '2', 2.0, 2.5, -1, 0, 1, 3, [], {}):
            with self.subTest(count=count):
                bad = copy.deepcopy(doc)
                bad['logical_files']['conversations']['shard_count'] = count
                self.json_file('export_manifest.json', bad)
                with self.assertRaises(core.BackupValidationError) as caught:
                    self.load()
                self.assertEqual(caught.exception.report_reason, 'MANIFEST_LOGICAL_INVALID')
        doc['logical_files']['conversations']['future'] = 1
        self.json_file('export_manifest.json', doc)
        with self.assertRaises(core.BackupValidationError) as caught:
            self.load()
        self.assertEqual(caught.exception.report_reason, 'MANIFEST_LOGICAL_INVALID')

    def test_zero_count_matches_empty_group_without_inventing_sharded_semantics(self):
        doc = self.layout()
        doc['logical_files']['empty'] = dict(files=[], sharded=False, shard_count=0)
        self.json_file('export_manifest.json', doc)
        self.assertEqual(len(self.load()), 2)

    def test_count_conflict_preserves_existing_archive_and_reports_reason(self):
        doc = self.layout()
        api, _ = self.api()
        self.assertEqual(api.scan_and_merge().get('added'), 2)
        data = Path(api._library.__globals__['DATA_JSON'])
        attachment = data.parent / 'md/attachments/synthetic-existing.bin'
        attachment.parent.mkdir(parents=True, exist_ok=True)
        attachment.write_bytes(b'existing attachment')
        before = {p: p.read_bytes() for p in data.parent.rglob('*') if p.is_file()}
        doc['logical_files']['conversations']['shard_count'] = 3
        self.json_file('export_manifest.json', doc)
        source_before = {p: p.read_bytes() for p in self.src.rglob('*') if p.is_file()}
        result = api.scan_and_merge()
        self.assertIn('error_code', result)
        self.assertEqual({p: p.read_bytes() for p in data.parent.rglob('*') if p.is_file()}, before)
        self.assertEqual({p: p.read_bytes() for p in self.src.rglob('*') if p.is_file()}, source_before)
        report = api.get_diagnostic_report()['report']
        self.assertEqual(report['structure']['coverage']['rejection']['reason'], 'MANIFEST_LOGICAL_INVALID')

    def test_full_shape_still_rejects_missing_declared_shard(self):
        self.layout()
        (self.src / 'conversations-001.json').unlink()
        with self.assertRaises(core.BackupValidationError) as caught:
            self.load()
        self.assertEqual(caught.exception.report_reason, 'MANIFEST_DECLARED_FILE_MISSING')

    def test_missing_size_mismatch_undeclared_shard_and_unknown_top_keys_reject(self):
        doc = self.layout()
        for mutate in (
            lambda d: d['export_files'][0].update(size_bytes=-1),
            lambda d: d['export_files'][0].update(size_bytes=True),
            lambda d: d['export_files'][0].update(size_bytes=999999),
            lambda d: d['export_files'][0].update(path='missing.bin'),
            lambda d: d.update(future_schema={}),
            lambda d: d['export_files'].append(copy.deepcopy(d['export_files'][0])),
            lambda d: d['logical_files']['conversations']['files'].append('missing.json'),
        ):
            bad = copy.deepcopy(doc)
            mutate(bad)
            self.json_file('export_manifest.json', bad)
            with self.assertRaises(core.BackupValidationError):
                self.load()
        self.json_file('export_manifest.json', doc)
        self.json_file('conversations-999.json', [self.gpt('extra')])
        with self.assertRaises(core.BackupValidationError):
            self.load()

    def test_paths_cannot_escape_or_use_windows_aliases(self):
        doc = self.layout()
        for name in ('../outside.json', '/absolute.json', 'C:/outside.json', 'a\\b.json',
                     'a/../b.json', 'a//b.json', 'CON.json', 'a/nul', 'a./b', 'a/b:stream'):
            bad = copy.deepcopy(doc)
            bad['export_files'][0]['path'] = name
            self.json_file('export_manifest.json', bad)
            with self.assertRaises(core.BackupValidationError):
                self.load()

    def test_rejected_manifest_does_not_change_primary_or_attachments(self):
        doc = self.layout()
        doc['export_files'][0]['size_bytes'] += 1
        self.json_file('export_manifest.json', doc)
        api, _ = self.api()
        data = api._library.__globals__['DATA_JSON']
        before = Path(data).read_bytes() if Path(data).exists() else None
        result = api.scan_and_merge()
        self.assertIn('error_code', result)
        self.assertEqual(Path(data).read_bytes() if Path(data).exists() else None, before)
        self.assertFalse((self.root / 'library/attachments').exists())
        report = api.get_diagnostic_report()['report']
        self.assertEqual(report['structure']['coverage']['rejection']['reason'], 'MANIFEST_SIZE_MISMATCH')

    def test_source_fingerprint_still_detects_same_size_changes(self):
        self.layout()
        before = rule_packages.source_fingerprint(self.src)
        path = self.src / 'conversations-000.json'
        raw = path.read_bytes()
        path.write_bytes(raw.replace(b'hello', b'HELLO') if b'hello' in raw else b' ' + raw[1:])
        self.assertNotEqual(rule_packages.source_fingerprint(self.src), before)

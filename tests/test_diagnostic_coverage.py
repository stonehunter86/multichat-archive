"""Independent directory/content budgets, priority, report compatibility and privacy."""
import copy
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import zipfile

import test_import as fixture
import diagnostic_inventory as inventory
import diagnostic_scan as scan
import diagnostic_reports as reports
import import_engine


class CoverageTests(unittest.TestCase):
    setUp = fixture.ImportTests.setUp
    json_file = fixture.ImportTests.json_file
    api = fixture.ImportTests.api

    def examine(self, rejection=None):
        result = scan.examine([self.src], import_engine.builtin_snapshot(), rejection=rejection)
        reports.audit_structure(result)
        return result

    def test_650_resources_registered_before_first_conversation_exhausts_nodes(self):
        self.json_file('conversations-000.json', [fixture.claude()] * 30)
        self.json_file('export_manifest.json', {'unrecognized_layout': {'nested': []}})
        for number in range(650):
            (self.src / f'PRIVATE_RESOURCE_{number}.bin').write_bytes(b'PRIVATE_BODY')
        with patch.object(scan, 'MAX_NODES', 25):
            result = self.examine()
        self.assertEqual(result['coverage']['registered'], 653)
        self.assertEqual(result['coverage']['inventory_status'], 'complete')
        self.assertEqual(result['status'], 'limited')
        self.assertEqual(result['files'][0]['role'], 'manifest')
        self.assertEqual(sum(r['content'] == 'uninspected' for r in result['coverage']['entries']), 650)
        self.assertIn('export_manifest.json', json.dumps(result))
        self.assertNotIn('PRIVATE', json.dumps(result))

    def test_actual_import_rejection_has_stable_reason_and_anonymous_file(self):
        self.json_file('conversations-000.json', [fixture.claude()])
        self.json_file('export_manifest.json', {'version': 1, 'PRIVATE_KEY': 'PRIVATE_SECRET'})
        before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.src.iterdir()}
        api, _ = self.api()
        outcome = api.scan_and_merge()
        self.assertIn('error_code', outcome)
        preview = api.get_diagnostic_report()
        coverage = preview['report']['structure']['coverage']
        self.assertEqual(coverage['rejection']['reason'], 'MANIFEST_FILE_LIST_ABSENT')
        manifest = next(r for r in coverage['entries'] if r['format_name'] == 'export_manifest.json')
        self.assertEqual(coverage['rejection']['entry'], manifest['entry'])
        self.assertEqual(preview['report']['import_report']['transaction']['master'], 'unchanged')
        self.assertNotIn('PRIVATE', preview['markdown'])
        self.assertNotIn(str(self.src), preview['markdown'])
        self.assertEqual(before, {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.src.iterdir()})
        self.assertEqual(reports.parse(preview['markdown'].encode())['diagnostic_format'], 3)

    def test_directory_limit_is_separate_and_explicit(self):
        for number in range(16):
            self.json_file(f'conversations-{number:03}.json', [fixture.claude()])
        with patch.object(inventory, 'MAX_ENTRIES', 8):
            result = self.examine()
        self.assertEqual(result['coverage']['registered'], 8)
        self.assertEqual(result['coverage']['inventory_status'], 'limited')
        self.assertIn('resource_limit', result['coverage']['reasons'])

    def test_content_budget_does_not_stop_registration_of_later_files(self):
        for number in range(16):
            self.json_file(f'conversations-{number:03}.json', [fixture.claude()])
        with patch.object(scan, 'MAX_FILES', 2):
            result = self.examine()
        self.assertEqual(result['coverage']['registered'], 17)
        self.assertEqual(len(result['files']), 2)
        self.assertEqual(result['coverage']['inventory_status'], 'complete')
        self.assertEqual(result['status'], 'limited')

    def test_zip_members_registered_before_content_limit(self):
        with zipfile.ZipFile(self.src / 'PRIVATE_BATCH.zip', 'w') as archive:
            archive.writestr('export_manifest.json', '{}')
            archive.writestr('conversations-000.json', json.dumps([fixture.claude()] * 30))
            for number in range(50):
                archive.writestr(f'PRIVATE_{number}.bin', 'PRIVATE')
        with patch.object(scan, 'MAX_NODES', 20):
            result = self.examine()
        self.assertEqual(result['coverage']['registered'], 54)
        self.assertEqual(result['files'][0]['role'], 'manifest')
        self.assertNotIn('PRIVATE', json.dumps(result))

    def test_excluded_auth_values_never_opened_and_permission_failure_reported(self):
        self.json_file('export_manifest.json', {})
        self.json_file('auth.json', {'PRIVATE': 'PRIVATE'})
        self.json_file('conversations.json', [fixture.claude()])
        original = Path.open
        def opened(path, *args, **kwargs):
            self.assertNotEqual(path.name, 'auth.json')
            if path.name == 'conversations.json':
                raise PermissionError('PRIVATE_EXCEPTION')
            return original(path, *args, **kwargs)
        with patch.object(Path, 'open', opened):
            result = self.examine()
        self.assertEqual(result['coverage']['counts']['unreadable'], 1)
        self.assertEqual(result['coverage']['counts']['excluded'], 1)
        self.assertNotIn('PRIVATE', json.dumps(result))

    def test_oversized_control_is_not_partially_parsed_as_complete(self):
        self.json_file('export_manifest.json', {'data': 'synthetic' * 20})
        with patch.object(scan, 'MAX_CONTROL', 30):
            result = self.examine()
        self.assertEqual(result['files'][0]['status'], 'limited')
        self.assertEqual(result['coverage']['counts']['partial'], 1)
        self.assertEqual(result['shapes'], [])

    def test_closed_coverage_rejects_private_names_wrong_counts_and_extra_keys(self):
        self.json_file('export_manifest.json', {})
        result = self.examine()
        for mutate in (
            lambda value: value['coverage']['entries'][0].update(format_name='PRIVATE.json'),
            lambda value: value['coverage'].update(counts={'checked': 999}),
            lambda value: value['coverage']['rejection'].update(reason='PRIVATE'),
            lambda value: value['coverage'].update(body='PRIVATE'),
        ):
            changed = copy.deepcopy(result)
            mutate(changed)
            with self.assertRaises(ValueError):
                reports.audit_structure(changed)

    def test_inventory_timeout_is_explicit_and_does_not_spend_content_nodes(self):
        self.json_file('conversations.json', [fixture.claude()])
        with patch.object(inventory, 'MAX_SECONDS', -1):
            result = self.examine()
        self.assertEqual(result['coverage']['registered'], 0)
        self.assertEqual(result['coverage']['inventory_status'], 'limited')
        self.assertEqual(result['nodes'], 0)

    def test_source_changed_between_registration_and_content_is_not_checked(self):
        self.json_file('conversations.json', [fixture.claude()])
        collect = inventory.Inventory.collect
        def changed(scanner, roots):
            result = collect(scanner, roots)
            self.json_file('conversations.json', [fixture.claude()] * 2)
            return result
        with patch.object(inventory.Inventory, 'collect', changed):
            result = self.examine()
        self.assertEqual(result['coverage']['counts']['source_changed'], 1)
        self.assertEqual(result['shapes'], [])

    def test_very_long_numbered_filename_does_not_escape_report_name_limit(self):
        self.json_file('conversations-' + '1' * 100 + '.json', [])
        result = self.examine()
        self.assertTrue(all(row['format_name'] is None for row in result['coverage']['entries']))

    def test_old_format_one_and_scan_two_still_render_and_parse_byte_identically(self):
        self.json_file('conversations.json', [fixture.claude()])
        api, _ = self.api()
        api.scan_and_merge()
        doc = copy.deepcopy(api.get_diagnostic_report()['report'])
        doc['diagnostic_format'] = 1
        doc['structure']['scan_format'] = 2
        del doc['structure']['coverage']
        doc['structure']['details'].pop('reference_summary', None)
        doc['structure']['details'].pop('tool_uses', None)
        for item in doc['structure']['details']['inventory']:
            item.pop('ext', None)
        doc['structure']['shapes'] = [
            dict(r, json_type='array_length_1') if r['json_type'].startswith('array_len_') else r
            for r in doc['structure']['shapes']
        ]
        old_bytes = reports.render(doc)
        self.assertEqual(reports.render(reports.parse(old_bytes)), old_bytes)


if __name__ == '__main__':
    unittest.main()

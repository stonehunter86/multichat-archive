"""Synthetic import regression tests. Never reads a real archive or the network."""
import ast
import copy
import importlib.util
import io
import json
import os
import sys
import tempfile
import threading
import unittest
import zipfile
from collections import Counter
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'v2'))
import core
import backup_download


def claude(uid='synthetic-one', block='text'):
    return {'uuid': uid, 'name': 'Synthetic', 'created_at': '2026-01-01T00:00:00Z',
            'updated_at': '2026-01-01T00:00:00Z', 'account': {'id': 'PRIVATE_SENTINEL'},
            'chat_messages': [{'uuid': 'msg-one', 'sender': 'human',
                               'content': [{'type': block, 'text': 'hello', 'prompt': 'SYNTHETIC'}],
                               'attachments': [{'file_name': 'note.txt',
                                                'extracted_content': 'PRIVATE_ATTACHMENT'}]}]}


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='mca-import-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.src = self.root / 'input'
        self.src.mkdir()

    def json_file(self, name, data):
        p = self.src / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data), encoding='utf-8')
        return p

    def zip_file(self, name='conversations-000.zip', data=None, member='conversations.json'):
        with zipfile.ZipFile(self.src / name, 'w') as z:
            z.writestr(member, json.dumps([claude()] if data is None else data))

    def manifest(self, names=('conversations-000.zip',)):
        return self.json_file('manifest-synthetic.json', {
            'version': 'synthetic', 'total_files': len(names),
            'data_files': [{'filename': n, 'category': n.split('-')[0], 'part': 0,
                            'batch_index': i, 'export_url': 'https://example.invalid/PRIVATE_TOKEN'}
                           for i, n in enumerate(names)]})

    def load(self):
        st = Counter()
        cs = core.load_backup_folder(self.src, st)
        return cs, st

    def snapshot(self):
        return {str(p.relative_to(self.root)): p.read_bytes()
                for p in self.root.rglob('*') if p.is_file()}

    def assert_only_failure_record(self, before):
        after = self.snapshot()
        logs = {k: v for k, v in after.items() if Path(k).parts[0] == 'operations'}
        diagnostics={k:v for k,v in after.items() if k not in before and Path(k).parts[0]=='diagnostics'}
        # Failed imports may now append audited diagnostics, never archive/source writes.
        import diagnostic_reports
        self.assertEqual(len(diagnostics),1)
        for value in diagnostics.values():
            doc=diagnostic_reports.parse(value)
            self.assertEqual(doc['import_report']['transaction']['master'],'unchanged')
        self.assertEqual(before, {k: v for k, v in after.items() if k not in logs and k not in diagnostics})
        self.assertEqual(len(logs), 1)
        self.assertIn(b'Failed', next(iter(logs.values())))

    def api(self):
        # Compile actual API class without importing WebView2/winreg or starting a window.
        tree = ast.parse((ROOT / 'v2/app.py').read_text(encoding='utf-8'))
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'Api')
        vault = self.root / 'vault'
        calls = []
        env = {'core': core, 'backup_download': backup_download, 'Path': Path, 'Counter': Counter, 'json': json,
               'threading': threading, 'os': os, 'ROOT': self.root,
               'SRC_ROOT': self.src, 'LIBRARY': vault, 'DATA_JSON': vault / 'data.json',
               'MD_DIR': vault / 'md', 'ATTACH_DIR': vault / 'md/attachments',
               'CHANGELOG': vault / 'CHANGELOG.md', 'rotate_bak': lambda: calls.append('backup')}
        constants = [n for n in tree.body if isinstance(n, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id in {'IMAGE_EXT', 'MD_EXT', 'TEXT_EXT', 'TEXT_MAX_BYTES','APP_VERSION','APP_BUILD_ID'} for t in n.targets)]
        exec(compile(ast.Module(body=constants + [cls], type_ignores=[]), '<actual-api>', 'exec'), env)
        api = env['Api']()
        self.addCleanup(api.cancel_pending_import)
        api._pick_dir = lambda initial, source=self.src: source
        def pick_dirs(initial):
            chosen = api._pick_dir(initial)
            return [chosen] if chosen is not None else []
        api._pick_dirs = pick_dirs
        return api, calls

    def test_official_manifest_and_zip(self):
        self.zip_file(data=[claude(block='injected_prompt_block')])
        self.manifest()
        before = self.snapshot()
        cs, st = self.load()
        self.assertEqual(len(cs), 1)
        self.assertEqual(core.ignored_blocks(st), {'injected_prompt_block': 1})
        self.assertEqual(core.unknown_blocks(st), {})
        self.assertEqual(st['manifest:ok'], 1)
        self.assertEqual(before, self.snapshot())
        self.assertNotIn('PRIVATE_SENTINEL', json.dumps(cs))
        self.assertNotIn('PRIVATE_ATTACHMENT', json.dumps(cs))

    def test_declared_shards_override_stale_root_json(self):
        self.json_file('conversations.json', [claude('stale')])
        self.zip_file(data=[claude('one')])
        self.zip_file('conversations-001.zip', [claude('two')])
        self.manifest(('conversations-000.zip', 'conversations-001.zip'))
        cs, st = self.load()
        self.assertEqual({c['uuid'] for c in cs}, {'one', 'two'})
        self.assertEqual(st['skip:conversations.json'], 1)

    def test_missing_declared_shard_even_with_root_json(self):
        self.json_file('conversations.json', [claude()])
        self.manifest()
        with self.assertRaises(ValueError):
            self.load()

    def test_missing_nonconversation_package(self):
        self.zip_file()
        self.manifest(('conversations-000.zip', 'projects-000.zip'))
        with self.assertRaises(ValueError):
            self.load()

    def test_wrong_type_in_zip_rejected(self):
        self.zip_file(data={})
        self.manifest()
        with self.assertRaises(ValueError):
            self.load()

    def test_wrong_type_in_json_shard_rejected(self):
        self.json_file('conversations-000.json', {})
        with self.assertRaises(ValueError):
            self.load()

    def test_empty_array_is_valid(self):
        self.zip_file(data=[])
        self.manifest()
        cs, st = self.load()
        self.assertEqual(cs, [])
        self.assertEqual(st['manifest:ok'], 1)

    def test_multiple_matching_zip_members_rejected(self):
        self.zip_file()
        with zipfile.ZipFile(self.src / 'conversations-000.zip', 'a') as z:
            z.writestr('nested/conversations.json', json.dumps([claude('two')]))
        with self.assertRaises(ValueError):
            self.load()

    def test_zip_member_suffix_is_not_exact_match(self):
        self.zip_file(member='not-conversations.json')
        with self.assertRaises(ValueError):
            self.load()

    def test_corrupt_zip_rejected(self):
        (self.src / 'conversations-000.zip').write_bytes(b'not a ZIP')
        with self.assertRaises(ValueError):
            self.load()

    def test_nested_zip_member_allowed_without_extraction(self):
        self.zip_file(member='export/conversations.json')
        before = self.snapshot()
        self.assertEqual(len(self.load()[0]), 1)
        self.assertEqual(self.snapshot(), before)

    def test_mixed_input_layout_without_manifest_rejected(self):
        self.json_file('conversations.json', [claude('stale')])
        self.zip_file()
        with self.assertRaises(ValueError):
            self.load()

    def test_manifest_duplicate_filename_rejected(self):
        self.zip_file()
        self.manifest(('conversations-000.zip', 'conversations-000.zip'))
        with self.assertRaises(ValueError):
            self.load()

    def test_unsupported_manifest_rejected_without_token_leak(self):
        self.zip_file()
        self.json_file('manifest.json', {'unexpected': 'https://example.invalid/PRIVATE_TOKEN'})
        with self.assertRaises(ValueError) as cm:
            self.load()
        self.assertNotIn('PRIVATE_TOKEN', str(cm.exception))

    def test_manifest_path_escape_rejected(self):
        self.zip_file()
        self.manifest(('../conversations-000.zip',))
        with self.assertRaises(ValueError):
            self.load()

    def test_undeclared_conversation_shard_rejected(self):
        self.zip_file()
        self.zip_file('conversations-001.zip')
        self.manifest()
        with self.assertRaises(ValueError):
            self.load()

    def test_multiple_manifests_rejected(self):
        self.zip_file()
        self.manifest()
        self.json_file('manifest-other.json', {'files': ['conversations-000.zip']})
        with self.assertRaises(ValueError):
            self.load()

    def test_three_platform_detection_unchanged(self):
        gpt_msg = {'author': {'role': 'user'}, 'content': {'content_type': 'text', 'parts': ['hello']}}
        ds_msg = {'fragments': [{'type': 'REQUEST', 'content': 'hello'}]}
        cases = [(claude(), 'claude'),
                 ({'id': 'gpt-one', 'mapping': {'m': {'message': gpt_msg}}, 'current_node': 'm'}, 'gpt'),
                 ({'id': 'ds-one', 'mapping': {'root': {'message': ds_msg}}}, 'deepseek')]
        for raw, provider in cases:
            with self.subTest(provider=provider):
                self.json_file('conversations.json', [raw])
                cs, st = self.load()
                self.assertEqual(cs[0]['source'], provider)
                self.assertEqual(cs[0]['messages'][0]['blocks'], [{'t': 'text', 'text': 'hello'}])
                self.assertEqual(st['manifest:unchecked'], 1)

    def test_gpt_json_shards_and_asset_mapping(self):
        node = {'message': {'author': {'role': 'user'}, 'content': {'content_type': 'multimodal_text',
                 'parts': [{'content_type': 'image_asset_pointer', 'asset_pointer': 'file-service://file-one'}]}}}
        for i in range(2):
            self.json_file(f'conversations-{i:03}.json', [{'id': f'gpt-{i}', 'mapping': {'m': node}, 'current_node': 'm'}])
        self.json_file('conversation_asset_file_names.json', {'file-one.dat': 'synthetic.png'})
        cs, st = self.load()
        self.assertEqual(len(cs), 2)
        self.assertEqual(cs[0]['messages'][0]['atts'], ['synthetic.png'])
        self.assertNotIn('skip:conversation_asset_file_names.json', st)

    def test_unknowns_in_later_batch_prevent_all_writes(self):
        self.json_file('batch-a/conversations.json', [claude()])
        self.json_file('batch-b/conversations.json', [claude(block='unknown-later')])
        api, calls = self.api()
        before = self.snapshot()
        r = api.scan_and_merge()
        self.assertEqual(r['error_code'], 'unknownBlocks')
        self.assert_only_failure_record(before)
        self.assertEqual(calls, [])

    def test_malformed_manifest_does_not_expose_source_text(self):
        self.zip_file()
        (self.src / 'manifest.json').write_text('{"token": "PRIVATE_TOKEN",', encoding='utf-8')
        with self.assertRaises(ValueError) as cm:
            self.load()
        self.assertNotIn('PRIVATE_TOKEN', str(cm.exception))

    def test_manifest_total_files_mismatch(self):
        self.zip_file()
        p = self.manifest()
        data = json.loads(p.read_text(encoding='utf-8'))
        data['total_files'] = 9
        p.write_text(json.dumps(data), encoding='utf-8')
        with self.assertRaises(ValueError):
            self.load()

    def test_old_synthetic_manifest_still_supported(self):
        self.zip_file()
        self.json_file('manifest.json', {'files': [{'name': 'conversations-000.zip'}]})
        cs, st = self.load()
        self.assertEqual(len(cs), 1)
        self.assertEqual(st['manifest:ok'], 1)

    def test_mixed_platform_records_rejected(self):
        self.json_file('conversations.json', [claude(), {'mapping': {}, 'current_node': None}])
        with self.assertRaises(ValueError):
            self.load()

    def test_selected_root_precedes_cleaned_child(self):
        self.json_file('conversations.json', [claude()])
        self.json_file('cleaned/conversations.json', [claude('cleaned')])
        self.assertEqual(core.find_backup_folders(self.src), [self.src])

    def test_unknown_block_api_refuses_before_any_write(self):
        self.json_file('conversations.json', [claude(block='unknown-synthetic')])
        api, calls = self.api()
        before = self.snapshot()
        r = api.scan_and_merge()
        self.assertEqual(r['error_code'], 'unknownBlocks')
        self.assert_only_failure_record(before)
        self.assertEqual(calls, [])

    def test_missing_shard_api_refuses_before_any_write(self):
        self.manifest()
        api, calls = self.api()
        before = self.snapshot()
        r = api.scan_and_merge()
        self.assertTrue(r['needs_download'])
        self.assertEqual(before, self.snapshot())
        self.assertEqual(calls, [])

    def test_privacy_failure_precedes_attachments_and_backup(self):
        self.json_file('conversations.json', [claude()])
        api, calls = self.api()
        bad = {'source': 'claude', 'uuid': 'old', 'account': {}, 'messages': []}
        with patch.object(core, 'load_library', return_value=[bad]):
            before = self.snapshot()
            r = api.scan_and_merge()
        self.assertIn('error_code', r)
        self.assert_only_failure_record(before)
        self.assertEqual(calls, [])

    def test_api_success_reports_ignored_paths_and_manifest(self):
        self.zip_file(data=[claude(block='injected_prompt_block')])
        self.manifest()
        (self.src / 'users.json').write_text('not read as JSON', encoding='utf-8')
        api, calls = self.api()
        r = api.scan_and_merge()
        self.assertNotIn('error_code', r)
        self.assertEqual(r['added'], 1)
        self.assertEqual(r['ignored_blocks'], {'injected_prompt_block': 1})
        self.assertEqual(r['import_report'][0]['path'], str(self.src.resolve()))
        self.assertEqual(r['import_report'][0]['manifest'], 'checked')
        self.assertIn('users.json', r['import_report'][0]['skipped'])
        self.assertEqual(r['changelog_warning'], '')

    def test_log_failure_reports_committed_import_and_refreshes_cache_before_logging(self):
        self.json_file('conversations.json', [claude()])
        api, _ = self.api()
        self.assertEqual(api.get_conversations(), [])  # Prime the old cache.
        data_path = api._library.__globals__['DATA_JSON']

        def fail_log(*args):
            self.assertEqual(len(api.get_conversations()), 1)
            self.assertEqual(len(core.load_library(data_path)), 1)
            raise OSError('synthetic log write failure')

        with patch.object(core, 'append_changelog', side_effect=fail_log):
            result = api.scan_and_merge()
        self.assertNotIn('error_code', result)
        self.assertEqual((result['added'], result['total']), (1, 1))
        self.assertIn('synthetic log write failure', result['changelog_warning'])
        cid = api.get_conversations()[0]['id']
        self.assertEqual(api.get_conversation(cid)['uuid'], 'synthetic-one')
        self.assertEqual(api.search('hello'), [cid])
        committed = data_path.read_bytes()
        retry = api.scan_and_merge()
        self.assertEqual((retry['added'], retry['skipped'], retry['total']), (0, 1, 1))
        self.assertEqual(retry['changelog_warning'], '')
        self.assertEqual(data_path.read_bytes(), committed)
        self.assertFalse((data_path.parent / 'backups').exists())

    def test_archive_commit_failure_keeps_old_cache_and_does_not_attempt_log(self):
        self.json_file('conversations.json', [claude()])
        api, _ = self.api()
        self.assertNotIn('error_code', api.scan_and_merge())
        before = api._library()
        data_path = api._library.__globals__['DATA_JSON']
        disk = data_path.read_bytes()
        changed = claude()
        changed['updated_at'] = '2026-01-02T00:00:00Z'
        self.json_file('conversations.json', [changed])
        with patch.object(core, 'save_library', side_effect=OSError('synthetic commit failure')), \
                patch.object(core, 'append_changelog') as log:
            result = api.scan_and_merge()
        self.assertEqual(result['error_code'], 'internal')
        self.assertNotIn('changelog_warning', result)
        self.assertIs(api._library(), before)
        self.assertEqual(data_path.read_bytes(), disk)
        log.assert_not_called()

    def cli(self):
        spec = importlib.util.spec_from_file_location('test_cli', ROOT / 'v2/cli.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.LIBRARY = self.root / 'cli-vault'
        module.ROOT = self.root / 'cli-vault'
        module.DATA_JSON = module.LIBRARY / 'data.json'
        module.MD_DIR = module.LIBRARY / 'md'
        module.CHANGELOG = module.LIBRARY / 'CHANGELOG.md'
        return module

    def test_cli_zip_success_uses_isolated_output(self):
        self.zip_file(data=[claude(block='injected_prompt_block')])
        self.manifest()
        cli = self.cli()
        output = io.StringIO()
        with patch.object(sys, 'argv', ['cli.py', '--src', str(self.src)]), patch.object(sys, 'stdout', output):
            cli.main()
        self.assertEqual(len(core.load_library(cli.DATA_JSON)), 1)
        self.assertIn(str(self.src.resolve()), output.getvalue())
        self.assertNotIn('PRIVATE_TOKEN', output.getvalue())

    def test_cli_invalid_manifest_no_output_files(self):
        self.manifest()
        cli = self.cli()
        before = self.snapshot()
        with patch.object(sys, 'argv', ['cli.py', '--src', str(self.src)]), self.assertRaises(SystemExit):
            cli.main()
        self.assertEqual(before, self.snapshot())


if __name__ == '__main__':
    unittest.main()

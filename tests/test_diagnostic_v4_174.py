"""v1.7.4 diagnostic v4/format-3 tests: compact size, native tool_use clues, MCP privacy & ext."""
import json
import unittest

import test_import as fixture
import diagnostic_reports as reports
import diagnostic_scan as scan
import import_engine


class DiagnosticV4Tests(unittest.TestCase):
    setUp = fixture.ImportTests.setUp
    json_file = fixture.ImportTests.json_file
    api = fixture.ImportTests.api

    def test_native_tool_uses_captured_and_mcp_tools_anonymized(self):
        row = fixture.claude()
        row['chat_messages'][0]['content'] = [
            {'type': 'text', 'text': 'PRIVATE_PROMPT'},
            {'type': 'tool_use', 'id': 't1', 'name': 'Write',
             'input': {'file_path': '/mnt/user-data/outputs/PRIVATE.md', 'content': 'PRIVATE_REPORT'},
             'mcp_server_url': None, 'integration_name': None, 'is_mcp_app': None},
            {'type': 'tool_use', 'id': 't2', 'name': 'SendUserFile',
             'input': {'files': ['/mnt/user-data/outputs/PRIVATE.md']},
             'mcp_server_url': None, 'integration_name': None, 'is_mcp_app': None},
            {'type': 'tool_use', 'id': 't3', 'name': 'PRIVATE_COMPANY_CRM_LOOKUP',
             'input': {'customer_id': 'PRIVATE_CUST'},
             'mcp_server_url': 'https://internal.private.example/mcp',
             'integration_name': 'PrivateCorpCRM', 'is_mcp_app': True},
            {'type': 'tool_use', 'id': 't4', 'name': 'mcp__secret_server__read',
             'input': {'query': 'PRIVATE_Q'}},
        ]
        self.json_file('conversations.json', [row])
        self.json_file('projects.json', [])
        self.json_file('memories.json', {'conversations_memory': 'PRIVATE_MEM'})
        self.json_file('user.json', {'email': 'PRIVATE_EMAIL'})
        (self.src / 'PRIVATE_IMG.png').write_bytes(b'PRIVATE_BYTES')

        api, _ = self.api()
        api.scan_and_merge()
        preview = api.get_diagnostic_report()
        md = preview['markdown']
        doc = preview['report']
        details = doc['structure']['details']

        self.assertEqual(doc['diagnostic_format'], 3)
        self.assertEqual(doc['structure']['scan_format'], 4)
        self.assertEqual(reports.render(reports.parse(md.encode())), md.encode())

        tools = {r['name']: r for r in details['tool_uses']}
        self.assertIn('Write', tools)
        self.assertFalse(tools['Write']['mcp'])
        self.assertEqual({f['name'] for f in tools['Write']['input_fields']}, {'file_path', 'content'})
        self.assertIn('SendUserFile', tools)
        self.assertEqual({f['name'] for f in tools['SendUserFile']['input_fields']}, {'files'})

        mcp_tools = [r for r in details['tool_uses'] if r['mcp']]
        self.assertEqual(len(mcp_tools), 2)
        self.assertTrue(all(r['name'].startswith('mcp_tool_') for r in mcp_tools))

        # Check whitelist format_name & safe ext without exposing excluded files
        cov = {r['entry']: r for r in doc['structure']['coverage']['entries']}
        inv = details['inventory']
        self.assertTrue(any(cov[r['entry']]['format_name'] == 'projects.json' and r['ext'] == '.json' for r in inv))
        self.assertTrue(any(cov[r['entry']]['format_name'] == 'memories.json' and r['ext'] == '.json' for r in inv))
        self.assertTrue(any(r['ext'] == '.png' and r['hint'] == 'unrecognized' for r in inv))
        excluded_rows = [r for r in inv if r['hint'] == 'excluded']
        self.assertTrue(excluded_rows)
        self.assertTrue(all(r['ext'] is None and cov[r['entry']]['format_name'] is None for r in excluded_rows))

        # Privacy check
        for secret in ('PRIVATE', 'PrivateCorpCRM', 'secret_server', 'internal.private.example'):
            self.assertNotIn(secret, md)
        self.assertIn('## 二、待关注差异与升级线索', md)
        self.assertIn('| Write | 原生内置 |', md)

    def test_large_archive_report_stays_compact_with_merged_array_lengths(self):
        rows = []
        for c in range(40):
            msgs = []
            prev = None
            for m in range(25):
                uid = f'msg-{c}-{m}'
                msgs.append({
                    'uuid': uid, 'parent_message_uuid': prev,
                    'sender': 'human' if m % 2 == 0 else 'assistant',
                    'created_at': '2026-11-29T00:00:00Z',
                    'content': [{'type': 'text', 'text': 'synthetic'} for _ in range((m % 5) + 1)],
                })
                prev = uid
            rows.append({
                'uuid': f'conv-{c}', 'name': 'PRIVATE_TITLE',
                'created_at': '2026-11-29T00:00:00Z', 'updated_at': '2026-11-29T00:00:00Z',
                'chat_messages': msgs,
            })
        self.json_file('conversations.json', rows)
        api, _ = self.api()
        api.scan_and_merge()
        preview = api.get_diagnostic_report()
        md_bytes = preview['markdown'].encode('utf-8')
        structure = preview['report']['structure']

        # Formerly >500 KB due to references + array_length_* explosion; now compact.
        self.assertLess(len(md_bytes), 40 * 1024)
        self.assertLessEqual(len(structure['details']['references']), 128)
        ref_sum = {r['field']: r for r in structure['details']['reference_summary']}
        self.assertGreaterEqual(ref_sum['uuid']['occurrences'], 1000)
        self.assertTrue(any(r['json_type'] == 'array_len_1..5' for r in structure['shapes']))
        self.assertFalse(any(r['json_type'].startswith('array_length_') for r in structure['shapes']))


if __name__ == '__main__':
    unittest.main()

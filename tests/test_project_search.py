"""Actual read-only bridge methods with synthetic conversations; no native UI."""
import ast
import copy
import sys
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'v2'))
import core


class ProjectSearchTests(unittest.TestCase):
    def setUp(self):
        tree = ast.parse((ROOT / 'v2/app.py').read_text(encoding='utf-8'))
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'Api')
        methods = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in ('project_search', 'search')]
        # These extracted methods model an already bound synthetic archive.
        env = {'core': core, 'ROOT': Path('synthetic-vault')}
        exec(compile(ast.Module(body=methods, type_ignores=[]), '<actual-search-methods>', 'exec'), env)
        self.rows = [dict(uuid='same', source=s, account_id=a, name=name, summary='', created_at=date,
                          messages=[dict(blocks=blocks)]) for s, a, name, date, blocks in [
            ('claude', 'a', 'Needle title', '2026-10-01T00:00:00Z', [dict(t='text', text='needle NEEDLE'), dict(t='thinking', text='needle')]),
            ('claude', 'b', 'Other account', '2026-10-02T00:00:00Z', [dict(t='text', text='needle')]),
            ('grok', '', 'Other platform', '', [dict(t='text', text='针眼 城市规划针眼')]),
            ('gpt', '', 'Excluded fields', '', [dict(t='tool', name='needle'), dict(t='file', name='needle', file_text='needle')])]]
        self.api = type('Api', (), {name: env[name] for name in ('search', 'project_search')})()
        self.api._context_id = 'synthetic-context'
        self.api._context_guard = threading.RLock()
        self.api._library = lambda: self.rows

    def test_counts_accounts_platform_identity_and_no_mutation(self):
        before = copy.deepcopy(self.rows)
        found = self.api.project_search('  NEEDLE  ')
        self.assertEqual([r['hits'] for r in found], [4, 1])
        self.assertNotEqual(found[0]['id'], found[1]['id'])
        self.assertEqual([r['account_id'] for r in found], ['a', 'b'])
        self.assertTrue(all('messages' not in r and 'file_text' not in r for r in found))
        self.assertEqual(self.rows, before)
        self.assertEqual([r['id'] for r in found], self.api.search('needle'))

    def test_literal_phrase_cjk_no_regex_and_nonoverlapping(self):
        self.rows[0]['summary'] = 'a+b a+b aaaa'
        self.assertEqual(self.api.project_search('a+b')[0]['hits'], 2)
        self.assertEqual(self.api.project_search('aa')[0]['hits'], 2)
        self.assertEqual(self.api.project_search('针眼')[0]['hits'], 2)
        self.assertEqual(self.api.project_search('城市规划')[0]['source'], 'grok')
        self.assertEqual(self.api.project_search('needle title')[0]['hits'], 1)

    def test_empty_invalid_and_bounded_plain_snippet(self):
        for value in ('', '  ', None, 12, {}):
            self.assertEqual(self.api.project_search(value), [])
        self.assertEqual(self.api.project_search('not found'), [])
        self.rows[0]['name'] = 'Long conversation'
        self.rows[0]['messages'] = [dict(blocks=[dict(t='text', text='x' * 5000 + 'needle' + 'y' * 5000)])]
        found = self.api.project_search('needle')[0]
        self.assertLessEqual(len(found['snippet']), 151)
        self.assertIn('needle', found['snippet'])


if __name__ == '__main__':
    unittest.main()

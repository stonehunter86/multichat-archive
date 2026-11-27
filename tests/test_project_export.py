"""Selected cross-provider exports; synthetic data and isolated output directories."""
import copy
import re
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import unquote

import test_archive_export as fixtures
import catalog
import core
import grok_import


class ProjectExportTests(unittest.TestCase):
    setUp = fixtures.ArchiveTests.setUp
    api = fixtures.ArchiveTests.api

    def library(self):
        lib, a = catalog.create_account(core.Archive(), 'claude', 'Account A')
        lib, b = catalog.create_account(lib, 'claude', 'Account B')
        rows = [fixtures.conv(source=source, text='needle') for source in ('claude', 'claude', 'grok')]
        rows[0]['account_id'], rows[1]['account_id'] = a['id'], b['id']
        png = b'\x89PNG\r\n\x1a\nsynthetic-image'
        url = 'https://example.invalid/image.png'
        rows[2]['messages'][0]['blocks'][0]['text'] += '\n[image](' + url + ')'
        grok_import.confirm_local_link(rows[2]['messages'][0], url, 'image.png', png)
        lib.extend(rows + [fixtures.conv(uid='excluded', text='MUST_NOT_EXPORT')])
        return lib, rows, png, url

    def test_exact_identity_flat_names_links_and_binary_fidelity(self):
        lib, rows, png, url = self.library();before = copy.deepcopy(lib)
        api = self.api(lib);ids = [core.conversation_id(c) for c in rows]
        report = api.export_project_md(ids + ids[:1])
        self.assertNotIn('error_code', report);self.assertEqual(report['conversations'], 3)
        root = Path(report['path']);conversations = list(root.glob('*-对话.md'))
        self.assertEqual(len(conversations), 3)
        self.assertEqual(len(list(root.rglob('*-对话.md'))), 3)
        names = [str(p.relative_to(root)).casefold() for p in root.rglob('*') if p.is_file()]
        self.assertEqual(len(names), len(set(names)))
        text = '\n'.join(p.read_text('utf-8') for p in root.glob('*.md'))
        self.assertNotIn('MUST_NOT_EXPORT', text);self.assertNotIn(url, text)
        self.assertIn('Account A', text);self.assertIn('Account B', text)
        self.assertIn('原件未包含', text)
        self.assertIn(png, [p.read_bytes() for p in (root / '_files').iterdir()])
        for md in root.glob('*.md'):
            for target in re.findall(r'\]\(([^)]+)\)', md.read_text('utf-8')):
                self.assertTrue((md.parent / unquote(target)).is_file(), target)
        self.assertEqual(lib, before);self.assertEqual(lib.catalog, before.catalog)

    def test_cancel_empty_and_stale_selection_do_not_publish(self):
        lib, rows, _, _ = self.library();api = self.api(lib)
        for value in ([], None, 'not-a-list', [None], ['']):
            self.assertEqual(api.export_project_md(value)['error_code'], 'exportScopeEmpty')
        api._pick_dir = lambda initial: None
        self.assertEqual(api.export_project_md([core.conversation_id(rows[0])]), {'cancelled': True})
        api._pick_dir = lambda initial: self.root / 'exports'
        self.assertEqual(api.export_project_md(['c/missing'])['error_code'], 'exportSelectionMissing')
        self.assertFalse((self.root / 'exports').exists())

    def test_snapshots_preserve_old_files_and_failed_export_leaves_no_partial(self):
        lib, rows, _, _ = self.library();api = self.api(lib);ids = [core.conversation_id(rows[0])]
        first = api.export_project_md(ids);readme = Path(first['path']) / 'README.md';readme.write_text('user edit')
        second = api.export_project_md(ids)
        self.assertNotEqual(first['path'], second['path']);self.assertEqual(readme.read_text(), 'user edit')
        parent = self.root / 'exports';before = {str(p.relative_to(parent)):p.read_bytes() for p in parent.rglob('*') if p.is_file()}
        with patch.object(Path, 'write_text', side_effect=OSError('disk full')):
            self.assertEqual(api.export_project_md(ids)['error_code'], 'internal')
        self.assertEqual(before, {str(p.relative_to(parent)):p.read_bytes() for p in parent.rglob('*') if p.is_file()})
        self.assertFalse(list(parent.glob('.mca-*')));self.assertFalse(list(parent.glob('.*.lock')))

    def test_flat_conversation_export_does_not_export_account_memories(self):
        lib, rows, _, _ = self.library()
        lib.catalog['memories'] = [dict(content='PRIVATE_MEMORY_MUST_NOT_EXPORT')]
        api = self.api(lib);report = api.export_project_md([core.conversation_id(rows[0])])
        self.assertNotIn('error_code', report)
        text = '\n'.join(p.read_text('utf-8') for p in Path(report['path']).rglob('*.md'))
        self.assertNotIn('PRIVATE_MEMORY_MUST_NOT_EXPORT', text)
        self.assertFalse(list(Path(report['path']).rglob('记忆索引.md')))


if __name__ == '__main__':
    unittest.main()

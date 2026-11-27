"""Read-only export plans and checked publication; all data is synthetic."""
import copy
import unittest
from unittest.mock import patch

import test_archive_export as f
import test_catalog as m
import catalog
import core


class ExportPreviewTests(unittest.TestCase):
    setUp = f.ArchiveTests.setUp
    api = f.ArchiveTests.api

    def library(self):
        lib = core.Archive()
        accounts = []
        for src in ('claude', 'grok', 'deepseek'):
            lib, a = catalog.create_account(lib, src, 'Synthetic')
            accounts.append(a)
            lib, _ = catalog.merge_supplements(lib, m.supplements(), a['id'], source=src)
        for i, a in enumerate(accounts[:2]):
            c = f.conv(uid=str(i), source=a['source'], date='2026-10-03T00:00:00Z')
            c['account_id'] = a['id']
            lib.append(c)
        return lib

    def snapshot(self):
        return {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}

    def test_preview_is_readonly_without_picker_and_keeps_library(self):
        lib = self.library();api = self.api(lib)
        data = api._library.__globals__['DATA_JSON'];core.save_library(lib, data)
        before, original = self.snapshot(), copy.deepcopy(lib)
        api._pick_dir = lambda _: self.fail('Preview must not open a picker')
        for opts in ({'scope': 'all'}, {'scope': 'source', 'src': 'deepseek'},
                     {'scope': 'month', 'src': 'claude', 'ym': '2026-10'}):
            self.assertNotIn('error_code', api.preview_export(opts))
        self.assertNotIn('error_code', api.preview_project_export([core.conversation_id(lib[0])]))
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(lib, original);self.assertEqual(lib.catalog, original.catalog)

    def test_materials_only_source_preview_and_export_have_same_counts(self):
        api = self.api(self.library());opts = {'scope': 'source', 'src': 'deepseek'}
        preview = api.preview_export(opts)
        self.assertEqual([preview[k] for k in ('conversations','projects','documents','memories')], [0,1,1,1])
        result = api.export_md(dict(opts, preview_fingerprint=preview['fingerprint']))
        for key in ('conversations','projects','documents','memories','attachments','attachment_notes','md'):
            self.assertEqual(preview[key], result[key], key)

    def test_flat_preview_excludes_materials_and_matches_actual_files(self):
        lib = self.library();api = self.api(lib);ids = [core.conversation_id(c) for c in lib]
        preview = api.preview_project_export(ids + ids[:1])
        self.assertEqual([preview[k] for k in ('conversations','projects','documents','memories')], [2,0,0,0])
        self.assertEqual((preview['platforms'], preview['accounts']), (2,2))
        result = api.export_project_md(ids, preview['fingerprint'])
        for key in ('conversations','attachments','attachment_notes','md'):
            self.assertEqual(preview[key], result[key], key)

    def test_month_preview_obeys_existing_project_link_rules(self):
        lib = self.library();a = lib.catalog['projects'][0]
        lib = catalog.set_memberships(lib, [core.conversation_id(lib[0])], catalog.identity('projects', a))
        api = self.api(lib)
        result = api.preview_export({'scope':'month','src':'claude','ym':'2026-10'})
        self.assertEqual([result[k] for k in ('conversations','projects','documents','memories')], [1,1,1,1])
        result = api.preview_export({'scope':'month','src':'grok','ym':'2026-10'})
        self.assertEqual([result[k] for k in ('conversations','projects','memories')], [1,0,0])

    def test_changed_content_or_selection_is_not_silently_published(self):
        lib = self.library();api = self.api(lib);opts = {'scope':'all'}
        preview = api.preview_export(opts)
        lib[0]['messages'][0]['blocks'][0]['text'] = 'Changed after preview'
        self.assertEqual(api.export_md(dict(opts,preview_fingerprint=preview['fingerprint']))['error_code'], 'exportPreviewChanged')
        ids = [core.conversation_id(lib[0])];preview = api.preview_project_export(ids)
        self.assertEqual(api.export_project_md([core.conversation_id(lib[1])],preview['fingerprint'])['error_code'], 'exportPreviewChanged')
        self.assertFalse((self.root/'exports').exists())
        records = '\n'.join(p.read_text('utf-8') for p in (self.root/'operations').glob('*.md'))
        self.assertIn('error=exportPreviewChanged', records)
        self.assertNotIn(preview['fingerprint'], records)

    def test_invalid_empty_and_stale_previews_write_nothing(self):
        api = self.api(self.library());before = self.snapshot()
        self.assertEqual(api.preview_project_export([])['error_code'], 'exportScopeEmpty')
        self.assertEqual(api.preview_project_export(['missing'])['error_code'], 'exportSelectionMissing')
        self.assertEqual(api.preview_export({'scope':'source','src':'missing'})['error_code'], 'exportScopeEmpty')
        self.assertEqual(api.preview_export({'scope':'bad'})['error_code'], 'internal')
        with patch('obsidian_export.plan',side_effect=OSError('Synthetic failure')):
            self.assertEqual(api.preview_export()['error_code'], 'internal')
        self.assertEqual(self.snapshot(), before)

    def test_preview_is_deterministic_and_picker_cancel_does_not_publish(self):
        lib = self.library();api = self.api(lib)
        ids = [core.conversation_id(c) for c in lib]
        self.assertEqual(api.preview_project_export(ids)['fingerprint'],api.preview_project_export(ids[::-1])['fingerprint'])
        preview = api.preview_export();api._pick_dir = lambda _: None
        self.assertTrue(api.export_md({'preview_fingerprint':preview['fingerprint']})['cancelled'])
        self.assertFalse((self.root/'exports').exists())


if __name__ == '__main__':
    unittest.main()

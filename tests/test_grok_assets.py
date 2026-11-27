"""Grok binary fidelity, old-import enrichment and export safety."""
import copy
import base64
import json
import unittest
import zipfile
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import test_grok_import as base
import test_import
import core
import grok_import
import obsidian_export

PDF = b'%PDF-1.3\nsynthetic binary\x00\xff'
PNG = b'\x89PNG\r\n\x1a\nsynthetic unlinked image'


class GrokAssetTests(unittest.TestCase):
    setUp = base.GrokTests.setUp
    load = base.GrokTests.load

    def image_rows(self):
        url = 'https://example.invalid/chart.png'
        rows = core.Archive([dict(uuid='local-images', source='grok', name='Local images',
            messages=[dict(sender='assistant', blocks=[
                dict(t='text', text='[chart](' + url + ' "Chart")\n\n![chart][pic]\n\n[pic]: <' + url + '>\n\n`[code](' + url + ')`'),
                dict(t='file', name='chart.png', source_url=url,
                     data_b64=base64.b64encode(data).decode('ascii'))]) for data in (PNG, PNG+b'2')])])
        return rows, url

    def test_local_image_links_are_message_scoped_in_both_exports(self):
        rows, url = self.image_rows()
        before = copy.deepcopy(rows)
        for flat in (False, True):
            files, counts = obsidian_export.plan(rows, flat=flat)
            body = next(v for p,v in files.items() if isinstance(v,str) and '## Grok' in v)
            self.assertEqual(counts['attachments'], 2)
            targets = [p for p,v in files.items() if isinstance(v,bytes)]
            from urllib.parse import quote
            for part,target in zip(body.split('## Grok')[1:], targets):
                relative = quote(str(target.relative_to(next(p.parent for p,v in files.items() if v == body))).replace('\\','/'), safe='/')
                self.assertIn('[chart]('+relative+' "Chart")', part)
                self.assertIn('[pic]: <'+relative+'>', part)
                self.assertIn('![chart]('+relative+')', part)
                self.assertIn('`[code]('+url+')`', part)
        self.assertEqual(rows, before)

    def test_reader_local_image_map_checks_file_and_ambiguity_without_mutation(self):
        rows, url = self.image_rows()
        api, _ = test_import.ImportTests.api(self)
        writes=core.annotate_attachments(rows)
        attach=self.root/'vault/md/attachments';attach.mkdir(parents=True)
        for saved,data in writes.items():
            (attach/saved).write_bytes(data)
        api._lib=rows
        before=copy.deepcopy(rows)
        detail=api.get_conversation(core.conversation_id(rows[0]))
        for message in detail['messages']:
            saved=next(b['saved'] for b in message['blocks'] if b['t']=='file')
            self.assertEqual(message['local_images'], {url:saved})
            self.assertEqual(api.read_attachment(saved)['kind'],'image')
        second=rows[0]['messages'][1]['blocks'][1]
        (attach/second['saved']).unlink()
        detail=api.get_conversation(core.conversation_id(rows[0]))
        self.assertEqual(detail['messages'][1]['local_images'], {})
        self.assertEqual(rows,before)
        rows[0]['messages'][0]['blocks'].append(dict(second,saved='../escape.png'))
        self.assertEqual(api.get_conversation(core.conversation_id(rows[0]))['messages'][0]['local_images'],
                         {url:rows[0]['messages'][0]['blocks'][1]['saved']})
        other=copy.deepcopy(second)
        other['saved']='other.png'
        (attach/'other.png').write_bytes(PNG+b'other')
        rows[0]['messages'][0]['blocks'].append(other)
        self.assertEqual(api.get_conversation(core.conversation_id(rows[0]))['messages'][0]['local_images'],{})

    def test_conflicting_or_missing_image_associations_do_not_rewrite_exports(self):
        rows,url=self.image_rows()
        msg=rows[0]['messages'][0]
        msg['blocks'].append(copy.deepcopy(rows[0]['messages'][1]['blocks'][1]))
        rows[0]['messages']= [msg,dict(sender='assistant',blocks=[dict(t='text',text='[unrelated]('+url+')')])]
        files,_=obsidian_export.plan(rows)
        body=next(v for v in files.values() if isinstance(v,str) and '## Grok' in v)
        self.assertIn('[chart]('+url+' "Chart")',body)
        self.assertIn('[unrelated]('+url+')',body)

    def package(self, pdf=PDF):
        data = base.fixture()
        data['conversations'][0]['responses'][1]['response']['file_attachments'] = ['missing-id']
        data['conversations'][0]['responses'][0]['response']['cited_web_search_results'] = [
            {'url': 'https://example.invalid/a(b)', 'title': 'Title [safe]'},
            {'url': 'javascript:alert(1)', 'title': 'unsafe'}]
        base.GrokTests.write_zip(self, data)
        with zipfile.ZipFile(self.src / 'export.zip', 'a') as z:
            prefix = 'ttl/30d/export_data/batch/prod-mc-asset-server//'
            if pdf is not None: z.writestr(prefix + 'asset-id/content', pdf)
            z.writestr(prefix + 'orphan-id/content', PNG)
            z.writestr(prefix + 'profile-picture.webp', b'avatar not imported')
        return data

    def test_binary_and_missing_and_orphan_are_distinct(self):
        self.package(); stats = Counter()
        rows = core.load_backup_folder(self.src, stats)
        blocks = [b for m in rows[0]['messages'] for b in m['blocks'] if b['t'] == 'file']
        self.assertEqual(grok_import.file_bytes(blocks[0]), PDF)
        self.assertEqual(grok_import.file_bytes(blocks[1]), None)
        self.assertTrue(blocks[0]['name'].endswith('.pdf'))
        self.assertEqual(list(rows.asset_writes.values()), [PNG])
        self.assertEqual(core.import_report(self.src, stats)['grok_assets'], dict(recovered=1, missing=1, unlinked=1))

    def test_api_binary_read_repeat_and_slim_response(self):
        self.package(); api, _ = test_import.ImportTests.api(self)
        first = api.scan_and_merge()
        self.assertNotIn('error_code', first, first)
        self.assertEqual(first['attachments'], 2)  # PDF and separately retained PNG.
        stored = core.load_library(self.root / 'vault/data.json')
        detail = api.get_conversation(core.conversation_id(stored[0]))
        self.assertNotIn('data_b64', json.dumps(detail))
        saved = next(b['saved'] for m in detail['messages'] for b in m['blocks'] if b.get('saved'))
        self.assertEqual(api.read_attachment(saved)['kind'], 'binary')
        self.assertEqual((self.root / 'vault/md/attachments' / saved).read_bytes(), PDF)
        self.assertEqual(len(list((self.root / 'vault/md/attachments/unlinked').glob('*.png'))), 1)
        before = (self.root / 'vault/data.json').read_bytes()
        repeat = api.scan_and_merge()
        self.assertEqual(repeat['skipped'], 1)
        self.assertEqual(repeat['attachments'], 0)
        self.assertEqual((self.root / 'vault/data.json').read_bytes(), before)

    def test_prior_step_import_enriches_without_revision_change(self):
        data = self.package()
        old = [grok_import.normalize(data['conversations'][0], Counter())]
        core.save_library(core.Archive(old), self.root / 'vault/data.json')
        api, _ = test_import.ImportTests.api(self)
        result = api.scan_and_merge()
        self.assertEqual(result['updated'], 1)
        self.assertEqual(api.scan_and_merge()['skipped'], 1)
        old[0]['messages'][0]['blocks'][0]['text'] = 'different text must not be replaced at equal revision'
        _, merge = core.merge_into_library(self.load(), old)
        self.assertEqual(merge['skipped'], 1)

    def test_binary_export_fidelity_and_missing_note_and_safe_references(self):
        self.package(); rows = self.load(); before = copy.deepcopy(rows)
        files, counts = obsidian_export.plan(rows)
        self.assertEqual(counts['attachment_notes'], 2)
        self.assertEqual(counts['attachments'], 1)
        self.assertEqual([v for v in files.values() if isinstance(v, bytes)], [PDF])
        text = '\n'.join(v for v in files.values() if isinstance(v, str))
        self.assertIn('原件未包含', text)
        self.assertIn('https://example.invalid/a%28b%29', text)
        self.assertNotIn('javascript:', text)
        dest = self.root / 'export'
        obsidian_export.export_library(rows, dest)
        self.assertEqual(next(dest.rglob('*.pdf')).read_bytes(), PDF)
        self.assertFalse(list(dest.rglob('*.png')))  # No fabricated conversation association.
        self.assertEqual(rows, before)

    def test_unpacked_assets_match_zip(self):
        self.package(); zipped = self.load()
        target = self.root / 'unpacked'; target.mkdir()
        with zipfile.ZipFile(self.src / 'export.zip') as z:
            z.extractall(target)  # Only this test's fixed synthetic names.
        plain = core.load_backup_folder(target, Counter())
        self.assertEqual(plain, zipped)
        self.assertEqual(plain.asset_writes, zipped.asset_writes)

    def test_asset_path_duplicate_size_and_corrupt_data_rejected(self):
        self.package()
        with zipfile.ZipFile(self.src / 'export.zip', 'a') as z:
            z.writestr('ttl/30d/export_data/batch/prod-mc-asset-server/../content', b'bad')
        with self.assertRaises(core.BackupValidationError): self.load()
        self.package()
        with patch.object(grok_import, 'MAX_BACKEND_BYTES', 4):
            with self.assertRaises(core.BackupValidationError): self.load()
        with self.assertRaises(core.BackupValidationError): grok_import.file_bytes({'data_b64':'!not-base64'})

    def test_binary_repair_and_later_missing_export_does_not_remove_restored_file(self):
        self.package(None); old = self.load()
        self.package(); new = self.load()
        enriched, stats = core.merge_into_library(new, old)
        self.assertEqual(stats['updated'], 1)
        self.package(None)
        kept, stats = core.merge_into_library(self.load(), enriched)
        self.assertEqual(stats['skipped'], 1)
        self.assertEqual(kept, enriched)

    def test_explicit_image_confirmation_rewrites_export_not_source_and_survives_reimport(self):
        self.package()
        original = self.load()
        rows = copy.deepcopy(original)
        url = 'https://example.invalid/chart.png'
        for data in (original, rows):
            data[0]['messages'][0]['blocks'][0]['text'] += '\n[chart](' + url + ')'
        text = rows[0]['messages'][0]['blocks'][0]['text']
        grok_import.confirm_local_link(rows[0]['messages'][0], url, 'chart.png', PNG)
        core.annotate_attachments(rows)
        files, counts = obsidian_export.plan(rows)
        self.assertEqual(counts['attachments'], 2)
        self.assertNotIn(url, '\n'.join(v for v in files.values() if isinstance(v, str)))
        self.assertEqual(rows[0]['messages'][0]['blocks'][0]['text'], text)
        repeated, stats = core.merge_into_library(copy.deepcopy(original), core.Archive(rows))
        self.assertEqual(stats['skipped'], 1)
        newer = copy.deepcopy(original)
        newer[0]['updated_at'] = '2025-01-04T00:00:00Z'
        merged, stats = core.merge_into_library(newer, repeated)
        self.assertEqual(stats['updated'], 1)
        self.assertTrue(any(b.get('source_url') == url for b in merged[0]['messages'][0]['blocks']))
        with self.assertRaises(core.BackupValidationError):
            grok_import.confirm_local_link(rows[0]['messages'][0], 'https://other.invalid/', 'other.png', PNG)


if __name__ == '__main__': unittest.main()

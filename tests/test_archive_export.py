"""Correctness and portable export regressions, exclusively synthetic data."""
import copy
import json
import re
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import unquote

import test_import as fixtures
import core
import obsidian_export as export


def conv(uid='same', source='claude', date='2026-10-16T12:00:00Z', text='hello'):
    return dict(uuid=uid, source=source, name='A [title] #测试', created_at=date,
                updated_at=date, summary='', messages=[dict(sender='human', created_at=date,
                blocks=[dict(t='text', text=text), dict(t='created_file', path='folder/report.py',
                file_text='print("first")')], atts=['missing.pdf'])])


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def api(self, library):
        # Compile the actual desktop Api without launching native WebView.
        fixture = fixtures.ImportTests()
        fixture.root = self.root
        fixture.src = self.root / 'input'
        api, calls = fixture.api()
        api._lib = library
        api._pick_dir = lambda initial: self.root / 'exports'
        return api

    def test_time_fraction_and_timezone(self):
        old = conv(date='2026-01-01T00:00:00Z')
        new = conv(date='2026-01-01T00:00:00.100Z')
        merged, stats = core.merge_into_library([new], [old])
        self.assertEqual(stats['updated'], 1)
        equivalent = conv(date='2026-01-01T08:00:00.100+08:00')
        self.assertEqual(core.merge_into_library([equivalent], merged)[1]['skipped'], 1)

    def test_invalid_update_rejects_without_mutation(self):
        old, new = conv(), conv()
        new['updated_at'] = 'bad'
        before = copy.deepcopy(old)
        with self.assertRaises(core.BackupValidationError):
            core.merge_into_library([new], [old])
        self.assertEqual(old, before)

    def test_empty_identity_refused(self):
        with self.assertRaises(core.BackupValidationError):
            core.merge_into_library([conv(uid='')], [])

    def test_full_identity_reaches_api_and_search(self):
        a, b = conv(text='Claude needle'), conv(source='gpt', text='GPT needle')
        api = self.api([a, b])
        ids = [c['id'] for c in api.get_conversations()]
        self.assertEqual(len(set(ids)), 2)
        for c in (a, b):
            key = core.conversation_id(c)
            self.assertEqual(api.get_conversation(key)['source'], c['source'])
        self.assertIsNone(api.get_conversation('same'))
        self.assertEqual(api.search('gpt needle'), [core.conversation_id(b)])
        api._lib = [a]
        self.assertEqual(api.get_conversation('same')['source'], 'claude')

    def test_attachment_stable_across_subset_order_and_source(self):
        a, b = conv(), conv(source='gpt')
        full = core.annotate_attachments([a, b])
        sub = core.annotate_attachments([copy.deepcopy(b)])
        reverse = core.annotate_attachments([b, a])
        self.assertEqual(full, reverse)
        self.assertEqual(len(full), 2)
        self.assertTrue(sub.keys() <= full.keys())

    def test_updated_attachment_has_distinct_content_identity(self):
        a = conv()
        first = core.annotate_attachments([a])
        a['messages'][0]['blocks'][1]['file_text'] = 'new content'
        second = core.annotate_attachments([a])
        self.assertNotEqual(set(first), set(second))
        self.assertEqual(list(second.values()), ['new content'])

    def test_corrupt_internal_attachment_repaired_and_legacy_readable(self):
        api = self.api([conv()])
        env = api._write_attachments.__globals__
        env['ATTACH_DIR'] = self.root / 'library/attachments'
        env['MD_DIR'] = self.root / 'library/md'
        self.assertEqual(api._write_attachments({'a.txt': 'good'}), 1)
        self.assertEqual(api._write_attachments({'a.txt': 'good'}), 0)
        (env['ATTACH_DIR'] / 'a.txt').write_text('broken')
        self.assertEqual(api._write_attachments({'a.txt': 'good'}), 1)
        legacy = env['MD_DIR'] / 'attachments/old.txt'
        legacy.parent.mkdir(parents=True)
        legacy.write_text('legacy')
        self.assertEqual(api._resolve_attachment('old.txt'), (legacy.resolve(), None))
        self.assertEqual(api._resolve_attachment('../data.json')[1], 'attachmentEscape')

    def test_atomic_failure_preserves_original_and_cleans_temp(self):
        p = self.root / 'data.json'
        core.save_library([conv()], p)
        before = p.read_bytes()
        with patch.object(core.os, 'replace', side_effect=OSError('simulated')):
            with self.assertRaises(OSError):
                core.atomic_write(p, b'broken')
        self.assertEqual(p.read_bytes(), before)
        self.assertEqual(list(self.root.glob('.mca-*')), [])

    def test_changed_only_deduplicated_backups_and_restore(self):
        p = self.root / 'data.json'
        a, b, c = conv(text='a'), conv(text='b'), conv(text='c')
        self.assertTrue(core.save_library([a], p))
        self.assertFalse(core.save_library([a], p))
        self.assertFalse((self.root / 'backups').exists())
        core.save_library([b], p)
        core.save_library([c], p)
        import backup_codec
        backups = list((self.root / 'backups').glob('*.json.gz'))
        self.assertEqual(len(backups), 2)
        self.assertEqual({backup_codec.load(x,x.name[5:-8])[2][0]['messages'][0]['blocks'][0]['text'] for x in backups}, {'a', 'b'})
        restore = next(x for x in backups if backup_codec.load(x,x.name[5:-8])[2][0]['messages'][0]['blocks'][0]['text'] == 'a')
        core.atomic_write(p, backup_codec.load(restore,restore.name[5:-8])[0])
        self.assertEqual(core.load_library(p), [a])

    def test_export_never_mutates_archive(self):
        library = [conv(), conv(source='gpt')]
        core.annotate_attachments(library)
        before = copy.deepcopy(library)
        report = export.export_snapshot(library, self.root)
        self.assertEqual(library, before)
        self.assertEqual(report['conversations'], 2)
        self.assertEqual(report['attachment_notes'], 4)
        self.assertEqual(report['attachments'], 2)
        self.assertEqual(report['md'], 6)

    def test_order_missing_original_links_and_moved_snapshot(self):
        report = export.export_snapshot([conv()], self.root)
        dest = Path(report['path'])
        moved = self.root / 'moved'
        dest.rename(moved)
        month = moved / 'Claude/2026-10'
        notes = sorted(month.glob('*.md'))
        self.assertIn('-00-对话', notes[0].name)
        self.assertIn('-01-附件-', notes[1].name)
        self.assertIn('-02-附件-', notes[2].name)
        self.assertIn('原件未包含', notes[2].read_text(encoding='utf-8'))
        self.assertEqual(len(list((month / '_files').iterdir())), 1)
        for md in moved.rglob('*.md'):
            for target in re.findall(r'\]\(([^\n)]*)\)', md.read_text(encoding='utf-8')):
                self.assertTrue((md.parent / unquote(target)).is_file(), target)

    def test_export_all_scopes_share_platform_month_shape(self):
        library = [conv(), conv(source='gpt'), conv(uid='older', date='2025-01-02T00:00:00Z')]
        api = self.api(library)
        for opts, expected in (({}, 3), ({'scope': 'source', 'src': 'claude'}, 2),
                ({'scope': 'year', 'src': 'claude', 'year': '2026'}, 1),
                ({'scope': 'month', 'src': 'claude', 'ym': '2026-10'}, 1)):
            report = api.export_md(opts)
            self.assertNotIn('error_code', report)
            self.assertEqual(report['conversations'], expected)
            for md in Path(report['path']).rglob('*-对话.md'):
                self.assertEqual(len(md.relative_to(report['path']).parts), 3)

    def test_snapshot_never_overwrites_user_changes(self):
        first = export.export_snapshot([conv()], self.root)
        readme = Path(first['path']) / 'README.md'
        readme.write_text('user edit')
        second = export.export_snapshot([conv()], self.root)
        self.assertNotEqual(first['path'], second['path'])
        self.assertEqual(readme.read_text(), 'user edit')
        with self.assertRaises(FileExistsError):
            export.export_library([conv()], first['path'])

    def test_failed_export_leaves_no_partial_snapshot(self):
        with patch.object(Path, 'write_text', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                export.export_snapshot([conv()], self.root)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_same_prefix_ids_same_title_and_case_do_not_collide(self):
        library = [conv(uid='abcdefgh1'), conv(uid='abcdefgh2'), conv(uid='ABCDEFGH1')]
        files, report = export.plan(library)
        self.assertEqual(report['conversations'], 3)
        self.assertEqual(len({str(p).casefold() for p in files}), len(files))

    def test_unique_names_have_no_generated_digest_or_collision_suffix(self):
        a = conv()
        a['name'] = '研究方案'
        files, _ = export.plan([a])
        names = {str(p) for p in files}
        self.assertIn(str(Path('Claude/2026-10/2026-10-16-研究方案-00-对话.md')), names)
        self.assertIn(str(Path('Claude/2026-10/2026-10-16-研究方案-01-附件-report.py.md')), names)
        self.assertIn(str(Path('Claude/2026-10/_files/附件-2026-10-16-研究方案-01-report.py')), names)
        self.assertFalse(any(re.search(r'-[0-9a-f]{16}-|重名', p.name) for p in files))

    def test_collision_numbers_deterministic_and_reserved_titles_not_overwritten(self):
        a, b, natural = conv(uid='a'), conv(uid='b'), conv(uid='natural')
        a['name'] = b['name'] = 'Same'
        natural['name'] = 'Same-重名01'
        forward = export.plan([a, b, natural])[0]
        reverse = export.plan([natural, b, a])[0]
        self.assertEqual(forward, reverse)
        conversations = [p.name for p in forward if p.name.endswith('-对话.md')]
        self.assertEqual(set(conversations), {'2026-10-16-Same-重名01-00-对话.md',
                         '2026-10-16-Same-重名02-00-对话.md', '2026-10-16-Same-重名03-00-对话.md'})

    def test_case_cleaned_and_truncated_titles_allocate_numbers(self):
        for titles in [('Case', 'case'), ('Same?', 'Same*'), ('x' * 45 + 'first', 'x' * 45 + 'second')]:
            a, b = conv(uid='a'), conv(uid='b')
            a['name'], b['name'] = titles
            files, counts = export.plan([a, b])
            self.assertEqual(counts['conversations'], 2)
            conversations = [p.name for p in files if p.name.endswith('-对话.md')]
            self.assertTrue(all('重名' in n for n in conversations))
            self.assertEqual(len({str(p).casefold() for p in files}), len(files))

    def test_different_platform_month_or_day_needs_no_collision_number(self):
        library = [conv(uid='a'), conv(uid='b', source='gpt'),
                   conv(uid='c', date='2026-11-16T12:00:00Z'), conv(uid='d', date='2026-10-17T12:00:00Z')]
        files, counts = export.plan(library)
        self.assertEqual(counts['conversations'], 4)
        self.assertFalse(any('重名' in p.name for p in files))

    def test_attachment_filename_cannot_overwrite_another_conversation(self):
        a, b = conv(uid='a'), conv(uid='b')
        a['name'] = 'A'
        a['messages'][0]['atts'] = ['f-00-对话']
        b['name'] = 'A-02-附件-f'
        files, counts = export.plan([a, b])
        self.assertEqual(counts['conversations'], 2)
        self.assertEqual(counts['attachment_notes'], 4)
        self.assertEqual(len({str(p).casefold() for p in files}), len(files))
        bodies = [text for text in files.values() if text.startswith('---\n')]
        self.assertEqual(len(bodies), 2)
        self.assertTrue(any('重名' in p.name for p in files))
        for path, text in files.items():
            if path.suffix == '.md':
                for target in re.findall(r'\]\(([^\n)]*)\)', text):
                    self.assertIn(path.parent / unquote(target), files)

    def test_duplicate_identity_still_rejected_with_readable_names(self):
        with self.assertRaises(core.BackupValidationError):
            export.plan([conv(), conv()])

    def test_unknown_dates_and_utc_month_boundary(self):
        library = [conv(date='bad'), conv(uid='utc', date='2026-11-01T00:30:00+08:00')]
        files, _ = export.plan(library)
        self.assertTrue(any(str(p).startswith(str(Path('Claude/unknown'))) for p in files))
        self.assertTrue(any('2026-10-31-' in p.name for p in files))
        api = self.api(library)
        self.assertEqual(len(api._export_subset(library, {'scope':'month','src':'claude','ym':'2026-10'})), 1)

    def test_gpt_known_marks_preserve_code_and_unknown_syntax(self):
        marker = '\ue200cite\ue202turn0\ue201'
        text = 'answer' + marker + '\n:::writing{subject="Mail"}\nbody\n:::\n'
        code = '```text\n' + marker + '\n:::writing\n```\n'
        inline = '`' + marker + '`'
        result = export.readable(text + code + inline + '\n:::custom\n:::')
        self.assertIn('answer\n', result)
        self.assertIn('主题：Mail', result)
        self.assertIn(code, result)
        self.assertIn(inline, result)
        self.assertIn(':::custom\n:::', result)
        self.assertEqual(export.readable('\ue200unknown\ue202value\ue201'), '\ue200unknown\ue202value\ue201')

    def test_code_fence_in_attachment_is_escaped_with_longer_fence(self):
        a = conv()
        a['messages'][0]['blocks'][1]['file_text'] = '```\nunsafe\n```'
        files, _ = export.plan([a])
        note = next(text for p, text in files.items() if '-01-附件-' in p.name)
        self.assertIn('````\n```\nunsafe\n```\n````', note)

    def test_context_directive_keeps_body_and_unrecognized_metadata(self):
        text = ':::contextList\n【{"image_fetch":"synthetic"}】\nReadable title\n【{"other":"keep"}】\n:::\n'
        cleaned = export.readable(text)
        self.assertNotIn('image_fetch', cleaned)
        self.assertIn('Readable title', cleaned)
        self.assertIn('other', cleaned)
        self.assertEqual(export.readable(':::writing\nnot closed'), ':::writing\nnot closed')

    def test_first_import_invalid_update_refused(self):
        a = conv()
        a['updated_at'] = 'bad'
        with self.assertRaises(core.BackupValidationError):
            core.merge_into_library([a], [])

    def test_save_failure_after_backup_keeps_previous_archive(self):
        p = self.root / 'data.json'
        core.save_library([conv(text='previous')], p)
        previous = p.read_bytes()
        real_replace = core.os.replace
        def replace(src, dst):
            if Path(dst) == p:
                raise OSError('simulated archive commit failure')
            real_replace(src, dst)
        with patch.object(core.os, 'replace', side_effect=replace):
            with self.assertRaises(OSError):
                core.save_library([conv(text='next')], p)
        self.assertEqual(p.read_bytes(), previous)
        import gzip
        backup = list((self.root / 'backups').glob('*.json.gz'))
        self.assertEqual(len(backup), 1)
        self.assertEqual(gzip.decompress(backup[0].read_bytes()), previous)

    def test_vault_root_selection_defaults_to_exports(self):
        api = self.api([conv()])
        api.export_md.__globals__['ROOT'] = self.root
        api._pick_dir = lambda initial: self.root
        report = api.export_md()
        self.assertEqual(Path(report['path']).parent, self.root / 'exports')

    def test_entity_display_name_survives_gpt_cleanup(self):
        text = '\ue200entity\ue202["organization","Synthetic Org","description"]\ue201'
        self.assertEqual(export.readable(text), 'Synthetic Org')
        self.assertEqual(export.readable('\ue200entity\ue202unrecognized\ue201'), '\ue200entity\ue202unrecognized\ue201')

    def test_corrupt_existing_backup_blocks_next_commit_and_is_preserved(self):
        p = self.root / 'data.json'
        a, b = [conv(text='a')], [conv(text='b')]
        core.save_library(a, p)
        core.save_library(b, p)
        backup = next((self.root / 'backups').glob('*.json.gz'))
        backup.write_bytes(b'broken')
        core.save_library(a, p)
        previous = p.read_bytes()
        with self.assertRaises(ValueError):
            core.save_library(b, p)
        self.assertEqual(p.read_bytes(), previous)
        self.assertEqual(backup.read_bytes(), b'broken')

    def test_list_dates_use_same_precision_and_utc_month_as_export(self):
        early = conv(uid='early', date='2026-10-01T00:00:00Z')
        later = conv(uid='later', date='2026-10-01T08:00:00.100+08:00')
        boundary = conv(uid='boundary', date='2026-10-01T00:01:00+08:00')
        metadata = self.api([early, later, boundary]).get_conversations()
        self.assertEqual([c['uuid'] for c in metadata], ['later', 'early', 'boundary'])
        self.assertEqual(metadata[1]['created_at'], '2026-10-01T00:00:00.000000Z')
        self.assertTrue(metadata[2]['created_at'].startswith('2026-09-30'))

    def test_multiline_inline_code_and_writing_around_fence(self):
        marker = '\ue200cite\ue202turn0\ue201'
        inline = '``code ` literal\n' + marker + '\n:::writing\n``'
        self.assertEqual(export.readable(inline), inline)
        code = '```text\n' + marker + '\n```\n'
        text = ':::writing{subject="Mail"}\n' + code + 'body\n:::\n'
        cleaned = export.readable(text)
        self.assertIn(code, cleaned)
        self.assertIn('主题：Mail', cleaned)
        self.assertNotIn(':::writing', cleaned)

    @unittest.skipUnless(os.name == 'nt', 'Windows ACL inheritance')
    def test_export_inherits_explicit_parent_user_permission(self):
        identity = subprocess.run(['whoami.exe', '/user', '/fo', 'csv', '/nh'],
                                  capture_output=True, check=True, text=True)
        sid = re.search(r'S-1-5-[0-9-]+', identity.stdout).group(0)
        subprocess.run(['icacls.exe', str(self.root), '/grant', '*' + sid + ':(OI)(CI)R', '/Q'],
                       capture_output=True, check=True)
        root_acl = self.root / 'root-acl.txt'
        subprocess.run(['icacls.exe', str(self.root), '/save', str(root_acl), '/Q'],
                       capture_output=True, check=True)
        if sid not in root_acl.read_text(encoding='utf-16-le'):
            self.skipTest('Explicit SID ACL grant is restricted in this sandbox')
        root_acl.unlink()
        report = export.export_snapshot([conv()], self.root)
        acl_file = self.root / 'acl-check.txt'
        subprocess.run(['icacls.exe', report['path'], '/save', str(acl_file), '/T', '/Q'],
                       capture_output=True, check=True)
        records = acl_file.read_text(encoding='utf-16-le').lstrip('\ufeff').splitlines()
        descriptors = [line for line in records if line.startswith('D:')]
        self.assertGreater(len(descriptors), 2)
        self.assertTrue(all(sid in descriptor for descriptor in descriptors))

    @unittest.skipUnless(os.name == 'nt', 'Windows ACL inheritance')
    def test_acl_setup_failure_does_not_publish_snapshot(self):
        with patch.object(export.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1)):
            with self.assertRaises(OSError):
                export.export_snapshot([conv()], self.root)
        self.assertEqual(list(self.root.iterdir()), [])


if __name__ == '__main__':
    unittest.main()

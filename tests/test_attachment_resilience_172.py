"""v1.7.2 Batch 1 regression tests: S2 (corrupted attachment resilience),
S3 (skip re-reading externalized attachments), O1 (export fallback & honest notes),
and missing-attachment self-healing on reimport.
"""
import base64
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'v2'))
import core  # noqa: E402
import grok_import  # noqa: E402
import obsidian_export  # noqa: E402

PNG = b'\x89PNG\r\n\x1a\n' + b'\x11\x22\x33\x44' * 32


def _grok_conv(uid, asset_id, data=PNG, updated='2026-10-01T01:00:00Z'):
    blk = dict(t='file', name='pic.png', asset_id=asset_id)
    if data is not None:
        blk['data_b64'] = base64.b64encode(data).decode('ascii')
    return dict(
        source='grok', uuid=uid, name='Grok ' + uid, summary='',
        created_at='2026-10-01T00:00:00Z', updated_at=updated,
        grok={'import_version': 3},
        messages=[dict(uuid='m1', parent_uuid=None, sender='human',
                       created_at='2026-10-01T00:00:00Z',
                       blocks=[dict(t='text', text='hello'), blk])],
    )


class AttachmentResilience172Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.data_json = self.root / 'library' / 'data.json'
        self.attach_dir = self.root / 'library' / 'attachments'

    def test_s3_annotate_skips_reading_already_externalized_attachments(self):
        lib = core.Archive([_grok_conv('g1', 'a1')], attachments_dir=self.attach_dir)
        core.save_library(lib, self.data_json, reason='import', attachments_dir=self.attach_dir)
        loaded = core.load_library(self.data_json)
        reads = []
        orig_read = Path.read_bytes
        def spy(p):
            reads.append(p)
            return orig_read(p)
        with patch.object(Path, 'read_bytes', spy):
            writes = core.annotate_attachments(loaded)
        self.assertEqual(writes, {})
        self.assertEqual(reads, [])

    def test_s2_corrupted_attachment_does_not_block_subsequent_import(self):
        lib = core.Archive([_grok_conv('g1', 'a1')], attachments_dir=self.attach_dir)
        core.save_library(lib, self.data_json, reason='import', attachments_dir=self.attach_dir)
        victim = next(self.attach_dir.iterdir())
        victim.write_bytes(victim.read_bytes()[:-1] + b'X')

        loaded = core.load_library(self.data_json)
        new_conv = dict(
            source='claude', uuid='c1', name='New Claude', summary='',
            created_at='2026-10-02T00:00:00Z', updated_at='2026-10-02T00:00:00Z',
            messages=[dict(sender='human', created_at='2026-10-02T00:00:00Z',
                           blocks=[dict(t='text', text='still works')])],
        )
        merged, stats = core.merge_into_library([new_conv], loaded)
        self.assertEqual(stats['added'], 1)
        writes = core.annotate_attachments(merged)
        self.assertEqual(writes, {})
        core.save_library(merged, self.data_json, reason='import', attachments_dir=self.attach_dir)
        self.assertEqual(len(core.load_library(self.data_json)), 2)

    def test_missing_external_attachment_self_heals_on_reimport(self):
        lib = core.Archive([_grok_conv('g1', 'a1')], attachments_dir=self.attach_dir)
        core.save_library(lib, self.data_json, reason='import', attachments_dir=self.attach_dir)
        blob = next(self.attach_dir.iterdir())
        blob.unlink()

        loaded = core.load_library(self.data_json)
        merged, stats = core.merge_into_library([_grok_conv('g1', 'a1')], loaded)
        self.assertEqual(stats['updated'], 1)
        writes = core.annotate_attachments(merged)
        self.assertEqual(len(writes), 1)
        for fn, raw in writes.items():
            core.atomic_write(self.attach_dir / fn, raw)
        core.save_library(merged, self.data_json, reason='import', attachments_dir=self.attach_dir)
        self.assertTrue(blob.is_file())
        self.assertEqual(blob.read_bytes(), PNG)

    def test_o1_export_degrades_gracefully_on_corrupted_and_missing_external_attachments(self):
        lib = core.Archive([
            _grok_conv('g1', 'a1', PNG),
            _grok_conv('g2', 'a2', PNG + b'2'),
        ], attachments_dir=self.attach_dir)
        core.save_library(lib, self.data_json, reason='import', attachments_dir=self.attach_dir)
        loaded = core.load_library(self.data_json)

        b1 = loaded[0]['messages'][0]['blocks'][1]['saved']
        b2 = loaded[1]['messages'][0]['blocks'][1]['saved']
        (self.attach_dir / b1).write_bytes((self.attach_dir / b1).read_bytes()[:-1] + b'Z')
        (self.attach_dir / b2).unlink()

        files, counts = obsidian_export.plan(loaded, flat=True)
        self.assertEqual(counts['conversations'], 2)
        self.assertEqual(counts['attachments'], 0)
        self.assertEqual(counts.get('corrupted_attachments'), 1)
        all_notes = '\n'.join(v for k, v in files.items() if '附件' in str(k))
        self.assertIn('校验失败（文件已损坏）', all_notes)
        self.assertIn('本地外置附件原件已缺失', all_notes)

    def test_s1_history_restore_copies_external_blobs_and_materializes_created_files(self):
        import backup_manager
        import backup_restore
        import vault_registry

        vault_a = self.root / 'vault_a'
        data_a = vault_a / 'library' / 'data.json'
        attach_a = vault_a / 'library' / 'attachments'
        reg_home = self.root / 'reg_home'
        dest_parent = self.root / 'restored_parent'
        dest_parent.mkdir()

        c_grok1 = _grok_conv('g1', 'a1', PNG)
        c_grok2 = _grok_conv('g2', 'a2', PNG + b'SECOND')
        c_claude = dict(
            source='claude', uuid='c1', name='With Write', summary='',
            created_at='2026-10-01T00:00:00Z', updated_at='2026-10-01T01:00:00Z',
            messages=[dict(sender='assistant', created_at='2026-10-01T00:01:00Z', blocks=[
                dict(t='created_file', path='/mnt/user-data/outputs/report.md',
                     description='', file_text='# Report\nRestored OK'),
            ])],
        )
        cat = dict(accounts=[], projects=[], memories=[], links={})
        lib = core.Archive([c_grok1, c_grok2, c_claude], catalog=cat, attachments_dir=attach_a)
        writes = core.annotate_attachments(lib)
        for fn, content in writes.items():
            raw = content if isinstance(content, bytes) else content.encode('utf-8')
            core.atomic_write(attach_a / fn, raw)
        core.save_library(lib, data_a, reason='import', attachments_dir=attach_a)

        # Trigger a history snapshot of the first state
        lib2 = core.load_library(data_a)
        lib2[0]['name'] = 'Modified'
        core.save_library(lib2, data_a, reason='import', attachments_dir=attach_a)

        # Simulate one external attachment missing in source vault before restore
        b2_saved = lib2[1]['messages'][0]['blocks'][1]['saved']
        (attach_a / b2_saved).unlink()

        row = backup_manager.status(data_a)['rows'][0]
        plan, _ = backup_restore.preview(data_a, row['id'])
        self.assertTrue(plan['attachments_copied'])
        self.assertEqual(plan['attachments_count'], 2)   # 1 Grok PNG + 1 Claude created_file
        self.assertEqual(plan['attachments_missing'], 1) # 1 missing Grok PNG

        registry = vault_registry.Registry(reg_home)
        res = backup_restore.restore(data_a, row['id'], plan, dest_parent, 'Restored172', registry)
        self.assertTrue(res.get('ok'), res)
        self.assertTrue(res['attachments_copied'])
        self.assertEqual(res['attachments_count'], 2)
        self.assertEqual(res['attachments_missing'], 1)

        restored_dir = Path(res['path'])
        restored_lib = core.load_library(restored_dir / 'library' / 'data.json')
        restored_g1 = next(c for c in restored_lib if c['uuid'] == 'g1')
        restored_c1 = next(c for c in restored_lib if c['uuid'] == 'c1')
        self.assertEqual(grok_import.file_bytes(restored_g1['messages'][0]['blocks'][1], restored_lib.attachments_dir), PNG)
        cf_saved = restored_c1['messages'][0]['blocks'][0]['saved']
        self.assertEqual((restored_dir / 'library' / 'attachments' / cf_saved).read_text(encoding='utf-8'), '# Report\nRestored OK')

    def test_i1_conversation_file_rejects_oversized_zip_member(self):
        import zipfile
        zpath = self.root / 'conversations-000.zip'
        with zipfile.ZipFile(zpath, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr('conversations.json', b'[' + b' ' * 2048 + b']')
        with patch.object(core, 'MAX_CONVERSATION_BYTES', 1024):
            with self.assertRaises(core.BackupValidationError) as ctx:
                core._read_conversation_file(zpath)
            self.assertEqual(ctx.exception.report_code, 'RESOURCE_LIMIT')

    def test_i2_clean_filename_strips_control_chars_and_trailing_dots(self):
        self.assertEqual(core.clean_filename('null\x00byte\x07.md'), 'nullbyte.md')
        self.assertEqual(core.clean_filename('trailing.. '), 'trailing')
        self.assertEqual(core.clean_filename('...   '), 'untitled')

    def test_o2_export_attachment_paths_stay_short_and_collision_free(self):
        convs = [
            dict(source='claude', uuid=f'c-{i}', name='L' * 80 + str(i), summary='',
                 created_at='2026-10-01T00:00:00Z', updated_at='2026-10-01T00:00:00Z',
                 messages=[dict(sender='assistant', created_at='2026-10-01T00:00:00Z', blocks=[
                     dict(t='created_file', path='/mnt/user-data/outputs/' + 'F' * 80 + '.md',
                          description='', file_text=f'body {i}')
                 ])])
            for i in range(2)
        ]
        lib = core.Archive(convs, attachments_dir=self.attach_dir)
        files, counts = obsidian_export.plan(lib, flat=False)
        self.assertEqual(counts['attachments'], 2)
        orig_paths = [str(p) for p in files if '_files' in p.parts]
        self.assertEqual(len(orig_paths), 2)
        self.assertEqual(len({p.casefold() for p in orig_paths}), 2)
        self.assertTrue(all(len(p) < 110 for p in orig_paths), orig_paths)

    def test_x2_x3_open_attachment_blocks_executables_and_open_external_accepts_uppercase_https(self):
        import types
        sys.modules.setdefault('webview', types.ModuleType('webview'))
        import app as app_mod
        self.attach_dir.mkdir(parents=True, exist_ok=True)
        (self.attach_dir / 'evil.bat').write_text('@echo off\n', encoding='utf-8')
        api = app_mod.Api()
        opened = []
        with patch.object(app_mod, 'ROOT', self.root), \
             patch.object(app_mod, 'ATTACH_DIR', self.attach_dir), \
             patch.object(app_mod, 'MD_DIR', self.root / 'exports'), \
             patch.object(app_mod.os, 'startfile', side_effect=lambda x: opened.append(x)):
            res_bat = api.open_attachment('evil.bat')
            self.assertEqual(res_bat.get('error_code'), 'attachmentBlockedExecutable')
            self.assertEqual(opened, [])
            res_url = api.open_external('HTTPS://EXAMPLE.COM/path')
            self.assertTrue(res_url.get('ok'), res_url)
            self.assertEqual(opened, ['HTTPS://EXAMPLE.COM/path'])


if __name__ == '__main__':
    unittest.main()

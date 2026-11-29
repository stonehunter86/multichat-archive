"""Compressed identities, crash recovery, source-preserving restore and storage totals."""
import copy
import gzip
import hashlib
import json
import os
from pathlib import Path
import time
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_import as fixture
import backup_codec as codec
import backup_history as history
import backup_manager as manager
import backup_restore
import catalog
import core
import storage_usage
import vault_registry


class StorageHistoryTests(unittest.TestCase):
    def setUp(self):
        fixture.ImportTests.setUp(self)
        self.base = self.root
        self.root = self.base / 'source'
        self.root.mkdir()
        self.src = self.root / 'input'
        self.src.mkdir()
        self.bridge, _ = fixture.ImportTests.api(self)
        self.disk = self.bridge._library.__globals__['DATA_JSON']
        self.library, self.account = catalog.create_account(core.Archive(), 'gpt', 'Synthetic')
        self.library.append(dict(uuid='history-one', source='gpt', account_id=self.account['id'], name='Synthetic', messages=[]))
        core.save_library(self.library, self.disk)
        self.registry = vault_registry.Registry(self.base / 'registration')
        self.bridge._vault_registry = self.registry
        self.destination = self.base / 'destinations'
        self.destination.mkdir()

    def save(self, count):
        self.library[0]['name'] = 'Synthetic ' + str(count)
        return core.save_library(self.library, self.disk, reason='import')

    def snapshot(self):
        return {path.relative_to(self.root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in self.root.rglob('*') if path.is_file()}

    def plain(self, count, corrupt=False):
        value = copy.deepcopy(self.library)
        value[0]['name'] = 'Legacy ' + str(count)
        raw = json.dumps(dict(schema_version=2, catalog=self.library.catalog, conversations=value)).encode()
        digest = hashlib.sha256(raw).hexdigest()
        path = self.disk.parent / 'backups' / ('data-' + digest + '.json')
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b'broken' if corrupt else raw)
        return digest, path

    def test_new_saves_keep_identity_and_only_five_ordinary_plus_upgrade(self):
        for count in range(16):
            self.save(count)
        state = manager.status(self.disk)
        self.assertEqual((state['count'], state['protected']), (6, 1))
        for row in state['rows']:
            path = self.disk.parent / 'backups' / row['representations'][0]['name']
            self.assertTrue(path.name.endswith('.gz'))
            self.assertEqual(hashlib.sha256(gzip.decompress(path.read_bytes())).hexdigest(), row['id'])
            self.assertIsInstance(row['conversation_count'], int)
            self.assertEqual(row['reason'], 'import')

    def test_failed_compression_or_primary_commit_leaves_current_bytes(self):
        before = self.disk.read_bytes()
        with patch.object(codec, 'publish', side_effect=OSError('synthetic')):
            with self.assertRaises(OSError):
                self.save(1)
        self.assertEqual(self.disk.read_bytes(), before)
        original = core.atomic_write
        def fail(path, data):
            if Path(path) == self.disk:
                raise OSError('synthetic')
            return original(path, data)
        with patch.object(core, 'atomic_write', fail):
            with self.assertRaises(OSError):
                self.save(2)
        self.assertEqual(self.disk.read_bytes(), before)
        history.recover_save(self.disk)
        self.assertIsNone(history.journal(self.disk)['save'])

    def test_committed_primary_with_pending_intent_is_reconciled(self):
        original = history.recover_save
        calls = []
        def interrupted(path):
            calls.append(1)
            if len(calls) == 2:
                raise OSError('synthetic interruption after primary')
            return original(path)
        with patch.object(history, 'recover_save', interrupted), self.assertLogs('backup_manager', level='WARNING'):
            self.assertTrue(self.save(1))
        self.assertEqual(core.load_library(self.disk)[0]['name'], 'Synthetic 1')
        self.assertIsNotNone(history.journal(self.disk)['save'])
        history.recover_save(self.disk)
        self.assertIsNone(history.journal(self.disk)['save'])
        self.assertEqual(manager.status(self.disk)['count'], 1)

    def test_24_valid_conversions_and_two_skipped_files_preserve_policy(self):
        for count in range(24):
            self.plain(count)
        _, bad = self.plain(100, True)
        unrelated = self.disk.parent / 'backups/notes.txt'
        unrelated.write_bytes(b'keep')
        manager.set_keep(self.disk, 20)
        pin = manager.status(self.disk)['rows'][0]['id']
        if pin == bad.name[5:-5]:
            pin = manager.status(self.disk)['rows'][1]['id']
        manager.protect(self.disk, pin, True)
        policy = (self.disk.parent / manager.STATE).read_bytes()
        plan = history.conversion_preview(self.disk)
        self.assertEqual(plan['count'], 24)
        self.assertGreaterEqual(plan['skipped'], 2)
        done = history.conversion_execute(self.disk, plan)
        self.assertEqual(done['converted'], 24)
        self.assertFalse(done['warning'])
        self.assertEqual(len(list(bad.parent.glob('*.json.gz'))), 24)
        self.assertEqual(bad.read_bytes(), b'broken')
        self.assertEqual(unrelated.read_bytes(), b'keep')
        self.assertEqual((self.disk.parent / manager.STATE).read_bytes(), policy)

    def test_confirmation_expires_and_unconfirmed_duplicates_are_not_removed(self):
        digest, path = self.plain(1)
        plan = history.conversion_preview(self.disk)
        manager.set_keep(self.disk, 20)
        with self.assertRaises(manager.BackupError):
            history.conversion_execute(self.disk, plan)
        codec.publish(path.parent, digest, path.read_bytes())
        history.recover(self.disk)
        self.assertTrue(path.exists())
        self.assertEqual(manager.status(self.disk)['count'], 1)
        self.assertEqual(manager.status(self.disk)['bytes'], sum(p.stat().st_size for p in path.parent.iterdir()))

    def test_conversion_process_interruption_then_recovery_never_loses_both(self):
        digest, path = self.plain(1)
        plan = history.conversion_preview(self.disk)
        original = Path.unlink
        def interrupted(item, *args, **kwargs):
            if item == path:
                raise SystemExit('simulated process death before removing plain')
            return original(item, *args, **kwargs)
        with patch.object(Path, 'unlink', interrupted), self.assertRaises(SystemExit):
            history.conversion_execute(self.disk, plan)
        self.assertTrue(path.exists())
        zipped = path.with_suffix('.json.gz')
        self.assertTrue(zipped.exists())
        history.recover(self.disk)
        self.assertFalse(path.exists())
        self.assertEqual(hashlib.sha256(gzip.decompress(zipped.read_bytes())).hexdigest(), digest)

    def test_history_metadata_unknown_and_list_does_not_decompress(self):
        self.plain(1)
        self.save(1)
        with patch.object(codec, 'consume', side_effect=AssertionError('List must not decompress')):
            rows = manager.status(self.disk)['rows']
        legacy = next(row for row in rows if row['legacy'])
        self.assertIsNone(legacy['created_at'])
        self.assertIsNone(legacy['conversation_count'])
        self.assertEqual(len(manager.status(self.disk, 0, 1)['rows']), 1)
        self.assertEqual(manager.status(self.disk, 0, 1)['more'], 1)

    def test_restore_preserves_source_bytes_and_registers_without_switching(self):
        self.library[0]['messages'] = [dict(sender='assistant', blocks=[dict(t='file', name='Synthetic.pdf', saved='C:/outside/private.pdf'), dict(t='text', text='Independent searchable body')])]
        self.save(1)
        self.save(2)
        row = next(row for row in manager.status(self.disk)['rows'] if not row['upgrade'])
        plan, _ = backup_restore.preview(self.disk, row['id'])
        self.assertEqual(plan['cleared_local_paths'], 1)
        before = self.snapshot()
        result = backup_restore.restore(self.disk, row['id'], plan, self.destination, 'Restored', self.registry)
        self.assertTrue(result.get('ok'), result)
        self.assertEqual(self.snapshot(), before)
        self.assertIsNone(self.registry.current)
        target = Path(result['path'])
        restored = core.load_library(target / 'library/data.json')
        self.assertEqual(len(restored), 1)
        self.assertNotIn('saved', restored[0]['messages'][0]['blocks'][0])
        self.assertFalse((target / 'library/backups').exists())
        self.assertFalse((target / 'library/attachments').exists())
        text = next((target / 'operations').glob('*.md')).read_text(encoding='utf-8')
        self.assertIn(row['id'][:12], text)
        self.assertNotIn(str(self.root), text)
        independent, _ = fixture.ImportTests.api(self)
        env = independent._library.__globals__
        env.update(ROOT=target, LIBRARY=target/'library', DATA_JSON=target/'library/data.json',
                   ATTACH_DIR=target/'library/attachments', SRC_ROOT=target/'sources',
                   CHANGELOG=target/'operations/CHANGELOG.md', MD_DIR=target/'exports')
        conversations = independent.get_conversations()
        self.assertEqual(len(conversations), plan['conversations'])
        self.assertEqual(independent.search('searchable'), [conversations[0]['id']])
        body = independent.get_conversation(conversations[0]['id'])
        self.assertTrue(body['messages'][0]['blocks'][0]['history_reference'])
        exported = self.base / 'independent-markdown'
        exported.mkdir()
        independent._pick_dir = lambda initial: exported
        result = independent.export_md()
        self.assertNotIn('error_code', result, result)
        markdown = '\n'.join(path.read_text(encoding='utf-8') for path in exported.rglob('*.md'))
        self.assertIn('Independent searchable body', markdown)
        self.assertIn('Synthetic.pdf', markdown)
        self.assertEqual(before, self.snapshot())

    def test_legacy_and_schema_one_are_not_restorable_and_targets_are_guarded(self):
        digest, _ = self.plain(1)
        self.assertFalse(backup_restore.details(self.disk, digest)['restorable'])
        self.save(1)
        row = manager.status(self.disk)['rows'][0]
        plan, _ = backup_restore.preview(self.disk, row['id'])
        with self.assertRaises(ValueError):
            backup_restore.restore(self.disk, row['id'], plan, self.root, 'Nested', self.registry)
        (self.destination / 'Existing').mkdir()
        with self.assertRaises(ValueError):
            backup_restore.restore(self.disk, row['id'], plan, self.destination, 'Existing', self.registry)

    def test_restore_failure_retains_path_and_never_registers(self):
        self.save(1)
        row = manager.status(self.disk)['rows'][0]
        plan, _ = backup_restore.preview(self.disk, row['id'])
        before = self.snapshot()
        with patch.object(self.registry, 'register_new', side_effect=OSError('synthetic')):
            result = backup_restore.restore(self.disk, row['id'], plan, self.destination, 'Failed', self.registry)
        self.assertEqual(result['error_code'], 'backupRestoreFailed')
        self.assertTrue(Path(result['retained_path']).exists())
        self.assertEqual(self.registry.snapshot()['vaults'], [])
        self.assertEqual(before, self.snapshot())

    def test_storage_categories_hardlinks_and_external_exports_have_honest_totals(self):
        root = self.base / 'statistics'
        for name, raw in [('library/data.json', b'current'), ('library/attachments/a.bin', b'asset'),
                          ('sources/gpt/original.zip', b'original'), ('library/backups/history.gz', b'history'), ('other.txt', b'other')]:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        try:
            os.link(root / 'library/data.json', root / 'duplicate.txt')
        except PermissionError:
            self.skipTest('Hardlinks are not permitted in this sandbox')
        result = storage_usage.scan(root)
        self.assertTrue(result['complete'], result)
        self.assertEqual(result['bytes'], sum(map(len, [b'current', b'asset', b'original', b'history', b'other'])))
        self.assertEqual(result['files'], 5)
        self.assertEqual(result['aliases'], 1)
        self.assertEqual(sum(row['bytes'] for row in result['categories']), result['bytes'])
        with patch.object(storage_usage, 'MAX_ENTRIES', 1):
            self.assertFalse(storage_usage.scan(root)['complete'])

    def test_storage_background_result_does_not_cross_vault_contexts(self):
        from threading import Event
        entered, release = Event(), Event()
        def blocked(root, cancelled):
            entered.set()
            release.wait(5)
            return dict(bytes=123)
        with patch.object(storage_usage, 'scan', blocked):
            started = self.bridge.start_storage_scan()
            self.assertTrue(entered.wait(2))
            self.bridge._context_id = 'another-context'
            release.set()
            self.assertEqual(self.bridge.get_storage_scan(started['token'])['error_code'], 'vaultContextExpired')

    def test_real_process_exit_after_third_conversion_recovers_all_twenty_five(self):
        files = [self.plain(n) for n in range(25)]
        manager.set_keep(self.disk, 20)
        policy = (self.disk.parent / manager.STATE).read_bytes()
        primary = self.disk.read_bytes()
        script = '''
import os,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
import backup_history as history
disk=Path(sys.argv[2])
original=Path.unlink
count=0
def crash(path,*args,**kwargs):
    global count
    result=original(path,*args,**kwargs)
    if path.name.startswith('data-') and path.suffix=='.json':
        count+=1
        if count==3:os._exit(73)
    return result
Path.unlink=crash
history.conversion_execute(disk,history.conversion_preview(disk))
'''
        result = subprocess.run([sys.executable, '-B', '-c', script, str(Path(core.__file__).parent), str(self.disk)],
                                timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
        self.assertEqual(result.returncode, 73)
        self.assertEqual(sum(path.exists() for _, path in files), 22)
        history.recover(self.disk)
        self.assertEqual(sum(path.exists() for _, path in files), 0)
        for digest, path in files:
            self.assertEqual(hashlib.sha256(gzip.decompress(path.with_suffix('.json.gz').read_bytes())).hexdigest(), digest)
        self.assertEqual((self.disk.parent / manager.STATE).read_bytes(), policy)
        self.assertEqual(self.disk.read_bytes(), primary)

    def test_cancel_revokes_restart_conversion_of_remaining_files(self):
        files = [self.plain(n) for n in range(6)]
        processed = []
        result = history.conversion_execute(self.disk, history.conversion_preview(self.disk),
            lambda: len(processed) == 2, lambda row: processed.append(row))
        self.assertTrue(result['cancelled'])
        self.assertEqual(result['converted'], 2)
        self.assertIsNone(history.journal(self.disk)['conversion'])
        history.recover(self.disk)
        self.assertEqual(sum(path.exists() for _, path in files), 4)

    def test_conversion_background_job_has_progress_cancel_and_blocks_switch(self):
        from threading import Event
        entered, release = Event(), Event()
        self.plain(1)
        plan = self.bridge.preview_history_conversion()
        original = history.conversion_execute
        def blocked(data, plan, cancel, progress):
            entered.set()
            release.wait(3)
            return original(data, plan, cancel, progress)
        with patch.object(history, 'conversion_execute', blocked):
            started = self.bridge.confirm_history_conversion(plan['token'])
            self.assertTrue(entered.wait(2))
            self.assertEqual(self.bridge.get_history_conversion(started['token'])['state'], 'running')
            self.assertTrue(self.bridge._vault_busy())
            self.assertTrue(self.bridge.cancel_history_conversion(started['token'])['ok'])
            release.set()
            for _ in range(100):
                job = self.bridge.get_history_conversion(started['token'])
                if job['state'] != 'running':
                    break
                time.sleep(.02)
            self.assertEqual(job['state'], 'complete', job)
            self.assertTrue(job['result']['cancelled'])
            self.assertEqual(job['result']['converted'], 0)

    def test_managed_schema_one_and_bad_crc_are_never_restored(self):
        raw = json.dumps(dict(schema_version=1, conversations=[dict(uuid='one', source='gpt', messages=[])])).encode()
        digest = hashlib.sha256(raw).hexdigest()
        codec.publish(self.disk.parent / 'backups', digest, raw)
        state = manager._load(self.disk)
        state['managed'] = [digest]
        manager._store(self.disk, state)
        self.assertFalse(backup_restore.details(self.disk, digest)['restorable'])
        path = self.disk.parent / 'backups' / ('data-'+digest+'.json.gz')
        broken = bytearray(path.read_bytes())
        broken[-8] ^= 255
        path.write_bytes(broken)
        with self.assertRaises(ValueError):
            codec.load(path, digest)
        self.assertEqual(manager.status(self.disk)['count'], 1)

    def test_same_content_does_not_add_history_and_bad_gzip_blocks_primary_change(self):
        self.save(1)
        count = manager.status(self.disk)['count']
        self.assertFalse(core.save_library(self.library, self.disk))
        self.assertEqual(manager.status(self.disk)['count'], count)
        current = self.disk.read_bytes()
        digest = hashlib.sha256(current).hexdigest()
        folder = self.disk.parent / 'backups'
        (folder / ('data-'+digest+'.json.gz')).write_bytes(b'not gzip')
        with self.assertRaises((OSError, ValueError)):
            self.save(2)
        self.assertEqual(self.disk.read_bytes(), current)

    def test_external_export_locations_are_separate_and_deleted_location_is_unavailable(self):
        import export_history
        export = self.base / 'registered-export'
        export.mkdir()
        exported = export / 'large.bin'
        exported.write_bytes(b'outside total')
        root = self.base / 'statistics-export'
        (root/'library').mkdir(parents=True)
        export_history.record(root/'library/export-history.json', export,
                              [dict(source='gpt', account_id='', relative='.')])
        result = storage_usage.scan(root)
        self.assertEqual(result['bytes'], (root/'library/export-history.json').stat().st_size)
        self.assertEqual(result['external'], [dict(path=str(export), exists=True)])
        exported.unlink()
        export.rmdir()
        self.assertFalse(storage_usage.scan(root)['external'][0]['exists'])

    def test_155_management_reads_current_archive_without_deleting_compressed_history(self):
        import types
        import zipfile
        snapshot = Path(core.__file__).parent.parent/'build/20261120-v17-t743-04/before-step04-source.zip'
        if not snapshot.is_file():
            self.skipTest('Requires the preserved pre-step04 source for the 1.5.5 compatibility check')
        with zipfile.ZipFile(snapshot) as archive:
            source = archive.read('v2/backup_manager.py').decode('utf-8')
        old = types.ModuleType('historical_backup_manager_155')
        exec(compile(source, 'historical-155-backup-manager', 'exec'), old.__dict__)
        self.assertEqual(old.RELEASE, '1.5.5')
        manager.set_keep(self.disk, 20)
        self.save(1)
        zipped = {path.name:path.read_bytes() for path in (self.disk.parent/'backups').glob('*.gz')}
        self.assertTrue(zipped)
        state = old.status(self.disk)
        self.assertEqual(state['count'], 0)
        self.assertEqual(len(core.load_library(self.disk)), 1)
        digest, path = self.plain(1)
        old.after_save(self.disk, digest)
        self.assertEqual({path.name:path.read_bytes() for path in path.parent.glob('*.gz')}, zipped)
        self.assertEqual(manager.status(self.disk)['keep'], 20)

    def test_bad_temporary_gzip_is_removed_before_primary_write(self):
        original = codec.consume
        primary = self.disk.read_bytes()
        def corrupt(path, digest, retain=False):
            if str(path).endswith('.tmp'):
                value = bytearray(Path(path).read_bytes())
                value[-8] ^= 255
                Path(path).write_bytes(value)
            return original(path, digest, retain)
        with patch.object(codec, 'consume', corrupt), self.assertRaises(ValueError):
            self.save(1)
        self.assertEqual(self.disk.read_bytes(), primary)
        self.assertEqual(list((self.disk.parent/'backups').iterdir()), [])

    def test_owned_bad_gzip_is_recreated_but_unknown_bad_duplicate_is_preserved(self):
        digest, plain = self.plain(1)
        original = Path.unlink
        def interrupted(path, *args, **kwargs):
            if path == plain:
                raise SystemExit('synthetic interruption')
            return original(path, *args, **kwargs)
        with patch.object(Path, 'unlink', interrupted), self.assertRaises(SystemExit):
            history.conversion_execute(self.disk, history.conversion_preview(self.disk))
        zipped = plain.with_suffix('.json.gz')
        info = zipped.stat()
        value = bytearray(zipped.read_bytes())
        value[-8] ^= 255
        zipped.write_bytes(value)
        os.utime(zipped, ns=(info.st_atime_ns, info.st_mtime_ns))
        history.recover(self.disk)
        self.assertFalse(plain.exists())
        self.assertEqual(hashlib.sha256(gzip.decompress(zipped.read_bytes())).hexdigest(), digest)
        digest, plain = self.plain(2)
        zipped = plain.with_suffix('.json.gz')
        zipped.write_bytes(b'unknown broken duplicate')
        preview = history.conversion_preview(self.disk)
        self.assertEqual(preview['count'], 0)
        self.assertTrue(plain.exists())
        self.assertEqual(zipped.read_bytes(), b'unknown broken duplicate')

    def test_drive_relative_unc_and_unknown_attachment_locators_do_not_restore(self):
        for index, (kind, location) in enumerate([('file','C:relative.pdf'), ('file',r'\\server\share\file.pdf'), ('text','C:/unknown')]):
            self.library[0]['messages'] = [dict(sender='human', blocks=[dict(t=kind, saved=location)])]
            self.save(index * 2 + 1)
            self.save(index * 2 + 2)
            # Save once more so the exact value under inspection becomes a managed preimage.
            self.save(index * 2 + 3)
            # The most recent preimage uses the same unsupported locator.
            newest = manager._load(self.disk)['managed'][-1]
            self.assertFalse(backup_restore.details(self.disk, newest)['restorable'])

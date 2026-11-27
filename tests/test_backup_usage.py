"""Read-only archive snapshot storage through the actual API, synthetic vaults."""
import unittest
from pathlib import Path
from unittest.mock import patch

import test_import as f
import core


class BackupUsageTests(unittest.TestCase):
    setUp=f.ImportTests.setUp
    api=f.ImportTests.api

    def test_actual_archive_save_creates_counted_snapshot(self):
        api,_=self.api();disk=api._library.__globals__['DATA_JSON']
        core.save_library(core.Archive(),disk);before=disk.read_bytes()
        core.save_library(core.Archive([dict(uuid='synthetic-usage',source='claude',name='Synthetic',messages=[])]),disk)
        import gzip
        paths = list((disk.parent/'backups').glob('*.json.gz'))
        self.assertEqual(len(paths),1)
        self.assertEqual(gzip.decompress(paths[0].read_bytes()),before)
        self.assertEqual(api.get_backup_usage(),dict(count=1,bytes=paths[0].stat().st_size,skipped=0,complete=True))

    def test_empty_and_exact_snapshot_sizes_without_reading_content(self):
        api,_=self.api();self.assertEqual(api.get_backup_usage(),dict(count=0,bytes=0,skipped=0,complete=True))
        vault=api._library.__globals__['DATA_JSON'].parent;backup=vault/'backups';backup.mkdir(parents=True)
        for i,data in enumerate((b'a'*17,b'b'*31)):(backup/('data-'+format(i,'064x')+'.json')).write_bytes(data)
        before={p:p.stat().st_mtime_ns for p in backup.iterdir()}
        with patch.object(Path,'read_bytes',side_effect=AssertionError('Must not read backup contents')):
            self.assertEqual(api.get_backup_usage(),dict(count=2,bytes=48,skipped=0,complete=True))
        self.assertEqual(before,{p:p.stat().st_mtime_ns for p in backup.iterdir()})

    def test_unrelated_nested_and_linked_items_are_not_counted(self):
        api,_=self.api();backup=api._library.__globals__['DATA_JSON'].parent/'backups';backup.mkdir(parents=True)
        good=backup/('data-'+'a'*64+'.json');good.write_bytes(b'good')
        (backup/'other.json').write_bytes(b'not a snapshot');(backup/'nested').mkdir()
        fake=backup/('data-'+'b'*64+'.json');fake.write_bytes(b'linked')
        original=Path.is_symlink
        with patch.object(Path,'is_symlink',lambda p:p==fake or original(p)):
            self.assertEqual(api.get_backup_usage(),dict(count=1,bytes=4,skipped=3,complete=False))

    def test_linked_backup_directory_refused(self):
        api,_=self.api();backup=api._library.__globals__['DATA_JSON'].parent/'backups'
        original=Path.is_symlink
        with patch.object(Path,'is_symlink',lambda p:p==backup or original(p)):
            self.assertEqual(api.get_backup_usage()['error_code'],'backupUsageUnavailable')

    def test_unreadable_directory_not_reported_as_empty(self):
        api,_=self.api();backup=api._library.__globals__['DATA_JSON'].parent/'backups';backup.mkdir(parents=True)
        with patch.object(Path,'iterdir',side_effect=PermissionError('synthetic')):
            self.assertEqual(api.get_backup_usage()['error_code'],'backupUsageUnavailable')

    def test_vault_context_and_no_vault_guard(self):
        api,_=self.api()
        self.assertEqual(api.vault_request('stale','get_backup_usage',[])['error_code'],'vaultContextExpired')
        self.assertEqual(api.vault_request(api._context_id,'get_backup_usage',[])['count'],0)
        env=api._library.__globals__
        with patch.dict(env,ROOT=None):self.assertEqual(api.get_backup_usage()['error_code'],'vaultRequired')

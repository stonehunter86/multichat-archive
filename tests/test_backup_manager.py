"""Retention and explicit cleanup use only isolated synthetic archive snapshots."""
import hashlib,json,os,unittest
from pathlib import Path
from unittest.mock import patch
import test_import as fixture
import core
import backup_manager as manager


class BackupManagerTests(unittest.TestCase):
    setUp=fixture.ImportTests.setUp
    api=fixture.ImportTests.api

    def init(self):
        self.bridge,_=self.api()
        self.disk=self.bridge._library.__globals__['DATA_JSON']
        core.save_library(core.Archive(),self.disk)
        return self.disk

    def save(self,n):
        return core.save_library(core.Archive([dict(uuid='synthetic',source='claude',name=str(n),messages=[])]),self.disk)

    def legacy(self,n):
        data=json.dumps(dict(schema_version=1,conversations=[dict(uuid='legacy-'+str(n),source='claude',name='Synthetic',messages=[])])).encode()
        digest=hashlib.sha256(data).hexdigest()
        p=self.disk.parent/'backups'/('data-'+digest+'.json');p.parent.mkdir(exist_ok=True);p.write_bytes(data)
        os.utime(p,(1000+n,1000+n))
        return digest,p

    def test_default_keeps_five_ordinary_plus_upgrade_point(self):
        self.init();initial=self.disk.read_bytes()
        for n in range(18):self.save(n)
        result=manager.status(self.disk)
        self.assertEqual((result['keep'],result['count'],result['protected']),(5,6,1))
        upgrade=next(r for r in result['rows'] if r['upgrade'])
        self.assertEqual(upgrade['id'],hashlib.sha256(initial).hexdigest())
        import gzip
        path = self.disk.parent/'backups'/('data-'+upgrade['id']+'.json.gz')
        self.assertEqual(gzip.decompress(path.read_bytes()),initial)
        self.assertEqual(hashlib.sha256(gzip.decompress(path.read_bytes())).hexdigest(),upgrade['id'])
        self.assertEqual(core.load_library(self.disk)[0]['name'],'17')

    def test_unlimited_then_preview_and_confirm_do_not_touch_primary(self):
        self.init();manager.set_keep(self.disk,0)
        for n in range(16):self.save(n)
        before=self.disk.read_bytes();self.assertEqual(manager.status(self.disk)['count'],16)
        manager.set_keep(self.disk,5)
        self.assertEqual(manager.status(self.disk)['count'],16)
        plan=self.bridge.preview_backup_cleanup();self.assertEqual(plan['count'],10)
        self.assertEqual(manager.status(self.disk)['count'],16)
        result=self.bridge.confirm_backup_cleanup(plan['token'])
        self.assertEqual(result['deleted'],10)
        self.assertEqual(manager.status(self.disk)['count'],6)
        self.assertEqual(self.disk.read_bytes(),before)
        self.assertIn('error_code',self.bridge.confirm_backup_cleanup(plan['token']))

    def test_legacy_snapshots_not_automatically_pruned(self):
        self.init();digest,path=self.legacy(1)
        for n in range(20):self.save(n)
        self.assertTrue(path.exists())
        self.assertEqual(manager.status(self.disk)['legacy'],1)
        self.assertFalse(any(r['id']==digest for r in manager.preview(self.disk)['candidates']))

    def test_manual_legacy_requires_opt_in_and_preserves_unrelated_and_bad_files(self):
        self.init()
        for n in range(16):self.legacy(n)
        folder=self.disk.parent/'backups';other=folder/'notes.txt';other.write_bytes(b'keep')
        bad=folder/('data-'+'0'*64+'.json');bad.write_bytes(b'invalid');os.utime(bad,(1,1))
        nested=folder/'nested';nested.mkdir();(nested/'keep.json').write_bytes(b'keep')
        self.assertEqual(manager.preview(self.disk)['count'],0)
        plan=manager.preview(self.disk,True)
        self.assertEqual(plan['count'],11)
        self.assertGreaterEqual(plan['skipped'],3)
        self.assertEqual(manager.execute(self.disk,plan)['deleted'],11)
        self.assertTrue(other.exists() and bad.exists() and (nested/'keep.json').exists())

    def test_user_protection_is_additional_and_upgrade_cannot_be_unprotected(self):
        self.init();manager.set_keep(self.disk,0)
        for n in range(8):self.save(n)
        state=manager.status(self.disk)
        pin=next(r['id'] for r in state['rows'] if not r['protected'])
        manager.protect(self.disk,pin,True);manager.set_keep(self.disk,5)
        for n in range(8,20):self.save(n)
        rows=manager.status(self.disk)['rows']
        self.assertTrue(any(r['id']==pin and r['protected'] for r in rows))
        self.assertEqual(len(rows),7)
        baseline=next(r['id'] for r in rows if r['upgrade'])
        with self.assertRaises(manager.BackupError):manager.protect(self.disk,baseline,False)

    def test_preview_expires_on_primary_or_policy_or_inventory_change(self):
        self.init()
        for n in range(15):self.legacy(n)
        for mutation in ('policy','primary','inventory'):
            plan=manager.preview(self.disk,True)
            if mutation=='policy':manager.set_keep(self.disk,10)
            elif mutation=='primary':self.save(99)
            else:self.legacy(50)
            with self.assertRaisesRegex(manager.BackupError,'backupPreviewExpired'):manager.execute(self.disk,plan)

    def test_changed_candidate_same_size_same_timestamp_expires(self):
        self.init()
        for n in range(15):self.legacy(n)
        plan=manager.preview(self.disk,True);row=plan['candidates'][0]
        path=self.disk.parent/'backups'/('data-'+row['id']+'.json')
        info=path.stat();path.write_bytes(b'x'*info.st_size);os.utime(path,ns=(info.st_atime_ns,info.st_mtime_ns))
        with self.assertRaisesRegex(manager.BackupError,'backupPreviewExpired'):manager.execute(self.disk,plan)
        self.assertTrue(path.exists())

    def test_cleanup_failure_cannot_change_successful_primary_save(self):
        self.init()
        for n in range(12):self.save(n)
        with patch.object(manager,'execute',side_effect=PermissionError('synthetic')),self.assertLogs('backup_manager',level='WARNING'):
            self.assertTrue(self.save(100))
        self.assertEqual(core.load_library(self.disk)[0]['name'],'100')
        self.assertTrue(manager.status(self.disk)['warning'])

    def test_corrupt_management_state_is_preserved_without_deletion(self):
        self.init();self.save(1)
        path=self.disk.parent/manager.STATE;path.write_bytes(b'{broken')
        with self.assertLogs('backup_manager',level='WARNING'):self.assertTrue(self.save(2))
        self.assertEqual(path.read_bytes(),b'{broken')
        self.assertEqual(self.bridge.get_backup_management()['error_code'],'backupManagementUnavailable')

    def test_linked_backup_folder_and_snapshot_are_never_cleaned(self):
        self.init();digest,path=self.legacy(1);original=Path.is_symlink
        with patch.object(Path,'is_symlink',lambda p:p==path or original(p)):
            self.assertEqual(manager.status(self.disk)['count'],0)
            with self.assertRaises(manager.BackupError):manager.protect(self.disk,digest,True)
        folder=path.parent
        with patch.object(Path,'is_symlink',lambda p:p==folder or original(p)):
            with self.assertRaises(manager.BackupError):manager.preview(self.disk,True)
        self.assertTrue(path.exists())

    def test_api_context_expiry_and_invalid_inputs(self):
        self.init()
        self.assertIn('error_code',self.bridge.vault_request('old','get_backup_management',[]))
        for keep in (True,1,-1,'10',None):self.assertIn('error_code',self.bridge.set_backup_retention(keep))
        for digest in ('../data','A'*64,'x'*64):self.assertIn('error_code',self.bridge.protect_backup(digest,True))
        plan=self.bridge.preview_backup_cleanup();self.bridge._context_id='different'
        self.assertEqual(self.bridge.confirm_backup_cleanup(plan['token'])['error_code'],'backupPreviewExpired')


if __name__=='__main__':unittest.main()

"""Actual files, API, same/cross-volume moves and abrupt-process recovery."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
import test_vault_registry as fixture
import core
import export_history
import vault_registry as vr
import vault_moves as moves


class ManagementTests(unittest.TestCase):
    setUp=fixture.VaultRegistryTests.setUp
    app=fixture.VaultApiTests.app

    def make(self,name='Source'):
        root=vr.create(self.root,name)
        (root/'empty-folder').mkdir();(root/'library/attachments').mkdir()
        (root/'library/attachments/original.bin').write_bytes(b'synthetic\x00original')
        (root/'operations').mkdir();(root/'operations/2026-10.md').write_text('# original historical path '+str(root))
        inside=root/'exports/batch';inside.mkdir(parents=True)
        external=self.root/('external-'+name);external.mkdir()
        for batch in (inside,external):
            (batch/'note.md').write_text('Original text '+str(root))
            export_history.record(root/'library/export-history.json',batch,[dict(source='grok',account_id='',relative='.')])
        return root

    def test_rename_remove_only_registration_and_reopen_keeps_archive(self):
        root=self.make();before=fixture.tree(root);row=self.reg.activate(root)
        result=self.reg.manage('rename',row['id'],'Renamed display')
        self.assertEqual(result['vault']['id'],row['id']);self.assertEqual(result['vault']['path'],str(root))
        self.assertEqual(self.reg.current['name'],'Renamed display');self.assertEqual(fixture.tree(root),before)
        with self.assertRaises(vr.VaultError):self.reg.manage('rename',row['id'],' ')
        self.reg.manage('remove',row['id']);self.assertEqual(self.reg.snapshot()['vaults'],[])
        self.assertIsNone(self.reg.resume());self.assertEqual(fixture.tree(root),before)
        self.assertTrue(self.reg.activate(root)['id'])

    def test_move_exact_copy_then_only_internal_history_paths_change(self):
        root=self.make();before=moves.tree(root);row=self.reg.activate(root)
        parent=self.root/'destination';parent.mkdir()
        self.reg.manage('rename',row['id'],'Display only')
        result=self.reg.manage('move',row['id'],parent);target=parent/root.name
        self.assertEqual(result['vault']['path'],str(target));self.assertEqual(result['vault']['id'],row['id'])
        self.assertEqual(result['vault']['name'],'Display only');self.assertEqual(result['retained_path'],str(root))
        self.assertEqual(moves.tree(root),before)
        after=moves.tree(target)
        self.assertEqual({n:h for n,h in before['files'].items() if n!='library/export-history.json'},
                         {n:h for n,h in after['files'].items() if n!='library/export-history.json'})
        history=export_history.load(target/'library/export-history.json')
        self.assertEqual(history['exports'][0]['path'],str(target/'exports/batch'))
        self.assertEqual(history['exports'][1]['path'],str(self.root/'external-Source'))
        self.assertEqual(len(result['path_changes']),1)
        with self.assertRaises(vr.VaultError) as cm:self.reg.activate(root)
        self.assertEqual(cm.exception.code,'vaultMoved')
        self.reg.close();r=vr.Registry(self.home);self.addCleanup(r.close)
        self.assertEqual(r.resume()['id'],row['id']);self.assertEqual(r.current['path'],str(target))

    def test_move_rejects_existing_nested_invalid_or_occupied_without_changes(self):
        root=self.make();row=self.reg.activate(root);before=fixture.tree(root);registry=self.reg.path.read_bytes()
        for parent in (self.root,root,root/'empty-folder'):
            with self.assertRaises(vr.VaultError):self.reg.manage('move',row['id'],parent)
        parent=self.root/'target';parent.mkdir();(parent/root.name).mkdir()
        with self.assertRaises(vr.VaultError):self.reg.manage('move',row['id'],parent)
        challenger=vr.Registry(self.home);self.addCleanup(challenger.close)
        newparent=self.root/'newparent';newparent.mkdir()
        with self.assertRaises(vr.VaultError):challenger.manage('move',row['id'],newparent)
        self.assertEqual(fixture.tree(root),before);self.assertEqual(self.reg.path.read_bytes(),registry)

    def test_failed_copy_or_registry_commit_keeps_source_lease_and_blocks_orphan(self):
        for mode in ('copy','registry'):
            with self.subTest(mode=mode):
                root=self.make(mode);row=self.reg.activate(root);before=moves.tree(root);registry=self.reg.path.read_bytes()
                parent=self.root/('target-'+mode);parent.mkdir()
                write=core.atomic_write
                def fail(path,data):
                    if Path(path)==self.reg.path:raise OSError('Synthetic registry commit failure')
                    return write(path,data)
                context=patch.object(moves.shutil,'copyfileobj',side_effect=OSError('Synthetic copy failure')) if mode=='copy' else patch.object(core,'atomic_write',side_effect=fail)
                with context:
                    with self.assertRaises(OSError):self.reg.manage('move',row['id'],parent)
                self.assertEqual(moves.tree(root),before);self.assertEqual(self.reg.path.read_bytes(),registry)
                self.assertEqual(self.reg.current['path'],str(root))
                other=vr.Registry(self.home);self.addCleanup(other.close)
                with self.assertRaises(vr.VaultError):other.activate(root)
                if mode=='registry':
                    with self.assertRaises(vr.VaultError) as cm:other.activate(parent/root.name)
                    self.assertEqual(cm.exception.code,'vaultMoveCopy')
                self.reg.close()

    def test_post_commit_journal_failure_is_success_and_recovers_new_location(self):
        root=self.make();row=self.reg.activate(root);parent=self.root/'new';parent.mkdir();write=moves._write
        def fail(reg,j):
            if j['phase']=='registered':raise OSError('Synthetic journal failure after commit')
            return write(reg,j)
        with patch.object(moves,'_write',side_effect=fail):result=self.reg.manage('move',row['id'],parent)
        self.assertTrue(result['committed']);self.assertIn('recovery_warning',result)
        self.reg.close();r=vr.Registry(self.home);self.addCleanup(r.close)
        self.assertEqual(r.resume()['path'],str(parent/root.name))
        self.assertEqual(json.loads(next((self.home/'moves').glob('*.json')).read_text(encoding='utf-8'))['phase'],'completed')

    def test_abrupt_exit_at_each_stage_uses_registration_as_commit_point(self):
        code='''import sys,os
from pathlib import Path
sys.path.insert(0,sys.argv[1])
import vault_registry as vr,vault_moves as moves
r=vr.Registry(Path(sys.argv[2]));row=r.resume()
with r._guard,r._transaction():
 moves.move(r,row['id'],Path(sys.argv[3]),lambda phase:os._exit(77) if phase==sys.argv[4] else None)
'''
        for phase in ('prepared','copying','verified','ready','committed','registered'):
            root=self.make('crash-'+phase);home=self.home/phase;r=vr.Registry(home);row=r.activate(root);r.close()
            parent=self.root/('new-'+phase);parent.mkdir();before=moves.tree(root)
            reply=subprocess.run([sys.executable,'-X','utf8','-B','-c',code,str(fixture.V2),str(home),str(parent),phase],capture_output=True,text=True,timeout=20)
            self.assertEqual(reply.returncode,77,reply.stderr)
            restarted=vr.Registry(home);self.addCleanup(restarted.close);loaded=restarted.resume()
            committed=phase in {'committed','registered'}
            self.assertEqual(loaded['path'],str(parent/root.name if committed else root));self.assertEqual(loaded['id'],row['id'])
            self.assertEqual(moves.tree(root),before)
            if committed:
                with self.assertRaises(vr.VaultError):restarted.activate(root)
            elif phase in {'verified','ready'}:
                with self.assertRaises(vr.VaultError):restarted.activate(parent/root.name)
            restarted.close()

    def test_committed_destination_damage_does_not_fall_back_to_source(self):
        root=self.make();row=self.reg.activate(root);parent=self.root/'target';parent.mkdir();write=moves._write
        with patch.object(moves,'_write',side_effect=lambda reg,j: (_ for _ in ()).throw(OSError()) if j['phase']=='registered' else write(reg,j)):
            self.reg.manage('move',row['id'],parent)
        self.reg.close();(parent/root.name/'library/attachments/original.bin').write_bytes(b'changed')
        r=vr.Registry(self.home);self.addCleanup(r.close)
        with self.assertRaises(vr.VaultError) as cm:r.resume()
        self.assertEqual(cm.exception.code,'vaultMoveRecovery');self.assertEqual(json.loads(r.path.read_text(encoding='utf-8'))['vaults'][0]['path'],str(parent/root.name))

    def test_real_cross_volume_copy(self):
        output=Path(__file__).resolve().parents[2]/'测试输出/当前运行/test_vault_management/cross-volume'
        output.mkdir(parents=True,exist_ok=True)
        temp=tempfile.TemporaryDirectory(prefix='destination-',dir=output);self.addCleanup(temp.cleanup);parent=Path(temp.name).resolve()
        self.assertTrue(parent.is_relative_to(output.resolve()))
        if parent.stat().st_dev==self.root.stat().st_dev:self.skipTest('No distinct test volumes available')
        root=self.make();row=self.reg.activate(root);before=moves.tree(root)
        result=self.reg.manage('move',row['id'],parent)
        self.assertTrue(result['committed']);self.assertEqual(moves.tree(root),before)
        self.assertEqual((parent/root.name/'library/attachments/original.bin').read_bytes(),b'synthetic\x00original')

    def test_api_confirmation_busy_show_and_remove_unique_vault_no_implicit_creation(self):
        app,api=self.app();root=self.make();api._pick_dir=lambda _:root;row=api.open_vault()['vault'];before=fixture.tree(root);token=api._context_id
        self.assertTrue(api.manage_vault('remove',row['id'],confirmed=False,context=token)['cancelled'])
        api._backup_batches=[types.SimpleNamespace(running=True)]
        self.assertEqual(api.manage_vault('remove',row['id'],confirmed=True,context=token)['error_code'],'vaultBusy');api._backup_batches=[]
        opened=[]
        with patch.object(app.os,'startfile',side_effect=lambda p:opened.append(p)):
            self.assertTrue(api.show_vault_folder(row['id'],token)['ok'])
        self.assertEqual(opened,[str(root)])
        result=api.manage_vault('rename',row['id'],'Display name',context=token)
        self.assertTrue(result['updated']);self.assertEqual(api.get_settings()['vault_name'],'Display name');self.assertEqual(app.ROOT,root)
        result=api.manage_vault('remove',row['id'],confirmed=True,context=token)
        self.assertTrue(result['changed']);self.assertIsNone(app.ROOT);self.assertEqual(api.get_vault_state()['vaults'],[])
        self.assertEqual(api.ensure_vault(),{'needs_vault':True});self.assertEqual(api.get_conversations(),{'error_code':'vaultRequired'})
        self.assertEqual(fixture.tree(root),before)
        api._pick_dir=lambda _:root;self.assertTrue(api.open_vault()['ok'])

    def test_api_move_current_updates_binding_context_and_preserves_display_name(self):
        app,api=self.app();root=self.make();api._pick_dir=lambda _:root;opened=api.open_vault();row=opened['vault']
        api.manage_vault('rename',row['id'],'Display only',context=opened['context'])
        parent=self.root/'new';parent.mkdir();api._pick_dir=lambda _:parent;before=moves.tree(root)
        result=api.manage_vault('move',row['id'],confirmed=True,context=opened['context'])
        self.assertTrue(result['ok']);self.assertTrue(result['changed']);self.assertEqual(app.ROOT,parent/root.name)
        self.assertEqual(api.get_settings()['vault_name'],'Display only');self.assertNotEqual(result['context'],opened['context'])
        self.assertEqual(api.vault_request(opened['context'],'get_conversations',[])['error_code'],'vaultContextExpired')
        self.assertEqual(moves.tree(root),before)

    def test_changed_source_and_invalid_auxiliary_index_never_commit(self):
        for mode in ('changed','history'):
            root=self.make(mode);row=self.reg.activate(root);parent=self.root/('target-'+mode);parent.mkdir();registry=self.reg.path.read_bytes()
            if mode=='history':
                (root/'library/export-history.json').write_bytes(b'{bad synthetic history')
                with self.assertRaises(ValueError):self.reg.manage('move',row['id'],parent)
            else:
                copy=moves.shutil.copyfileobj;changed=False
                def concurrent_write(src,dst):
                    nonlocal changed
                    copy(src,dst)
                    if not changed:(root/'new-user-content.txt').write_bytes(b'keep latest user content');changed=True
                with patch.object(moves.shutil,'copyfileobj',side_effect=concurrent_write):
                    with self.assertRaises(vr.VaultError):self.reg.manage('move',row['id'],parent)
                self.assertEqual((root/'new-user-content.txt').read_bytes(),b'keep latest user content')
            self.assertEqual(self.reg.path.read_bytes(),registry);self.assertEqual(self.reg.current['path'],str(root));self.reg.close()

    @unittest.skipUnless(os.name=='nt','Windows junction check')
    def test_nested_junction_is_rejected_before_copying_external_contents(self):
        import _winapi
        root=self.make();row=self.reg.activate(root);external=self.root/'outside';external.mkdir();(external/'keep.txt').write_bytes(b'untouched')
        link=root/'junction'
        try:
            _winapi.CreateJunction(str(external),str(link))
        except PermissionError:
            self.skipTest('Directory junctions are not permitted in this sandbox')
        parent=self.root/'target';parent.mkdir()
        with self.assertRaises(vr.VaultError):self.reg.manage('move',row['id'],parent)
        self.assertFalse((parent/root.name).exists());self.assertEqual((external/'keep.txt').read_bytes(),b'untouched')

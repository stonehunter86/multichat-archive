"""Real filesystem/API checks with synthetic vaults and participating processes."""
import importlib.util
import inspect
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

V2 = Path(__file__).resolve().parents[1] / 'v2'
sys.path.insert(0, str(V2))
import core
import vault_registry as vr


def tree(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob('*') if p.is_file()}


class VaultRegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='mca-vault-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / 'user-settings'
        self.reg = vr.Registry(self.home)
        self.addCleanup(self.reg.close)

    def vault(self, name='Synthetic vault', data=None):
        root = vr.create(self.root, name)
        if data is not None:
            (root / 'library/data.json').write_text(json.dumps(data), encoding='utf-8')
        for name, value in {'library/attachments/synthetic.txt': b'original attachment',
                            'library/sidebar.json': b'{"retained":"hidden"}',
                            'library/export-history.json': b'{"retained":"location"}',
                            'operations/2026-10.md': b'# Synthetic monthly record',
                            'unknown-file.bin': b'unknown retained bytes'}.items():
            p = root / name;p.parent.mkdir(parents=True, exist_ok=True);p.write_bytes(value)
        return root

    def test_open_supported_formats_preserves_entire_tree_and_identity_across_restart(self):
        for i, data in enumerate([[], {'schema_version': 1, 'conversations': []},
                                  {'schema_version': 2, 'conversations': [], 'catalog': {'accounts': [], 'projects': [], 'memories': [], 'links': {}}}]):
            root = self.vault('format'+str(i), data);before = tree(root)
            r = vr.Registry(self.home / str(i));row = r.activate(root, 'Multichat Vault');r.close()
            restarted = vr.Registry(self.home / str(i));self.addCleanup(restarted.close)
            self.assertEqual(restarted.resume(), row)
            self.assertEqual(tree(root), before)
            self.assertEqual(len(restarted.snapshot()['vaults']), 1)

    def test_default_test_folder_name_is_display_only_and_explicit_names_survive_restart(self):
        root=self.vault('测试库');before=tree(root)
        row=self.reg.activate(root)
        self.assertEqual(row['name'],'Multichat Vault')
        # Emulate registration written by the previous build, before customization tracking.
        raw=self.reg.snapshot();raw['vaults'][0]['name']='测试库';raw['vaults'][0].pop('name_customized',None)
        self.reg.close();self.reg._write(raw)
        migrated=self.reg.resume()
        self.assertEqual(migrated['name'],'Multichat Vault');self.assertEqual(migrated['id'],row['id'])
        self.assertEqual(migrated['path'],str(root));self.assertEqual(tree(root),before)
        for name in ('My chosen name','测试库','multichat vault'):
            self.reg.manage('rename',row['id'],name);self.reg.close()
            self.assertEqual(self.reg.resume()['name'],name)
        self.reg.close()
        explicit=vr.Registry(self.home/'explicit');self.addCleanup(explicit.close)
        self.assertEqual(explicit.activate(root,'测试库')['name'],'测试库')
        explicit.close();self.assertEqual(explicit.resume()['name'],'测试库')
        explicit.close()
        adoption=vr.Registry(self.home/'adoption');self.addCleanup(adoption.close)
        self.assertEqual(adoption.resume(legacy_vault=root)['name'],'Multichat Vault')
        self.assertEqual(tree(root),before)

    def test_previous_automatic_lowercase_default_is_corrected_without_touching_explicit_name(self):
        root=self.vault('测试库');before=tree(root);row=self.reg.activate(root)
        raw=self.reg.snapshot();raw['vaults'][0]['name']='multichat vault'
        self.reg.close();self.reg._write(raw)
        corrected=self.reg.resume()
        self.assertEqual(corrected['name'],'Multichat Vault')
        self.assertEqual(corrected['id'],row['id']);self.assertEqual(corrected['path'],str(root))
        self.assertEqual(tree(root),before)
        self.reg.manage('rename',row['id'],'multichat vault');self.reg.close()
        self.assertEqual(self.reg.resume()['name'],'multichat vault')
        self.assertEqual(tree(root),before)

    def test_invalid_missing_unknown_and_duplicate_identities_never_register_or_initialize(self):
        for i, data in enumerate(['broken', '{}', '{"schema_version":99}',
                '{"schema_version":1,"conversations":[{"uuid":"a"},{"uuid":"a"}]}']):
            root = self.root / ('bad'+str(i));(root / 'library').mkdir(parents=True)
            (root / 'library/data.json').write_text(data)
            before = tree(root)
            with self.assertRaises((vr.VaultError, ValueError)):
                self.reg.activate(root)
            self.assertEqual(tree(root), before);self.assertFalse(self.reg.path.exists())
        root = self.root / 'empty';root.mkdir()
        with self.assertRaises(vr.VaultError):self.reg.activate(root)
        self.assertEqual(list(root.iterdir()), [])
        with self.assertRaises(FileNotFoundError):self.reg.activate(self.root / 'absent')

    def test_create_refuses_existing_empty_or_nonempty_and_invalid_names(self):
        root = self.root / 'existing';root.mkdir();before = tree(self.root)
        for name in ('existing', '../escape', '.', 'CON', 'x/y', 'x:y'):
            with self.assertRaises((vr.VaultError, FileExistsError)):vr.create(self.root, name)
        self.assertEqual(tree(self.root), before)
        created = vr.create(self.root, 'Multichat Vault')
        self.assertEqual(vr.validate(created), created)
        self.assertEqual(len(core.load_library(created / 'library/data.json')), 0)

    def test_duplicate_alias_same_path_reuses_id_but_same_names_different_paths_do_not(self):
        root = self.vault();first = self.reg.activate(root, 'same')
        self.assertEqual(self.reg.activate(root / '..' / root.name), first)
        self.reg.close()
        self.assertEqual(self.reg.activate(str(root).upper() if os.name == 'nt' else root), first)
        self.reg.close()
        other = self.vault('other');second = self.reg.activate(other, 'same')
        self.assertNotEqual(second['id'], first['id'])
        self.assertEqual(len(self.reg.snapshot()['vaults']), 2)

    def test_create_platform_folders_and_find_nested_backup(self):
        import import_plan
        import import_engine
        from test_import import claude

        sources = vr.create(self.root, 'New synthetic vault') / 'sources'
        self.assertEqual({p.name for p in sources.iterdir()}, {'ChatGPT', 'Claude', 'DeepSeek', 'Grok', 'Gemini'})
        self.assertTrue(all(p.is_dir() and not list(p.iterdir()) for p in sources.iterdir()))
        self.assertEqual(import_plan.find_folders(sources), [])
        batch = sources / 'Claude' / 'Synthetic batch'
        batch.mkdir()
        (batch / 'conversations.json').write_text(json.dumps([claude()]), encoding='utf-8')
        folders = import_plan.find_folders(sources)
        self.assertEqual(folders, [batch])
        inspected = import_plan.inspect(folders, [], import_engine.builtin_snapshot())
        self.assertEqual([row['source'] for row in inspected], ['claude'])

    def test_open_existing_vault_does_not_create_platform_folders(self):
        root = self.root / 'Existing synthetic vault'
        sources = root / 'sources'
        sources.mkdir(parents=True)
        core.save_library(core.Archive(), root / 'library/data.json')
        before = sorted(root.rglob('*'))
        self.reg.activate(root)
        self.assertEqual(sorted(root.rglob('*')), before)
        self.assertEqual(list(sources.iterdir()), [])

    def test_present_shared_config_has_priority_and_missing_current_never_falls_back(self):
        first = self.vault();old = self.vault('old');row = self.reg.activate(first);self.reg.close()
        legacy = self.root / 'config.json';legacy.write_text(json.dumps({'vault_path':str(old)}))
        self.assertEqual(self.reg.resume(legacy), row);self.reg.close()
        before = self.reg.path.read_bytes();(first / 'library/data.json').rename(first / 'library/retained.json')
        with self.assertRaises(vr.VaultError):self.reg.resume(legacy, old)
        self.assertEqual(self.reg.path.read_bytes(), before)

    def test_legacy_config_or_current_test_vault_adoption_is_read_only(self):
        root = self.vault();before = tree(root)
        legacy = self.root / 'legacy.json';legacy.write_text(json.dumps({'vault_path':str(root)}))
        row = self.reg.resume(legacy);self.assertEqual(row['path'], str(root));self.reg.close()
        self.assertEqual(tree(root), before)
        other = vr.Registry(self.home / 'test-edition');self.addCleanup(other.close)
        self.assertEqual(other.resume(self.root / 'absent.json', root)['path'], str(root))
        self.assertEqual(tree(root), before)

    def test_corrupt_registration_is_preserved_and_requires_explicit_recovery(self):
        root = self.vault();self.home.mkdir();bad=b'{synthetic corrupt original';self.reg.path.write_bytes(bad)
        with self.assertRaises(vr.VaultError) as cm:self.reg.resume(None, root)
        self.assertEqual(cm.exception.code, 'vaultRegistryInvalid')
        with self.assertRaises(vr.VaultError):self.reg.activate(root)
        self.assertEqual(self.reg.path.read_bytes(), bad)
        backup=Path(self.reg.recover());self.assertEqual(backup.read_bytes(), bad)
        self.assertIsNone(self.reg.resume(None, root))  # Existing empty registration overrides old config.
        self.assertEqual(self.reg.activate(root)['path'], str(root))

    def test_atomic_registration_failure_keeps_previous_current_and_releases_candidate_lock(self):
        first=self.vault();row=self.reg.activate(first);self.reg.close();before=self.reg.path.read_bytes()
        other=self.vault('other');write=core.atomic_write
        def fail(path, data):
            if Path(path)==self.reg.path:raise OSError('Synthetic registry commit failure')
            return write(path,data)
        with patch.object(core, 'atomic_write', side_effect=fail):
            with self.assertRaises(OSError):self.reg.activate(other)
        self.assertEqual(self.reg.path.read_bytes(),before);self.assertIsNone(self.reg.current)
        self.assertEqual((self.home/'vaults.previous.json').read_bytes(), before)
        self.assertEqual(self.reg.activate(other)['path'],str(other))

    def test_settings_adopt_once_and_preserve_bytes_without_archive_changes(self):
        legacy=self.root/'old-settings.json';legacy.write_bytes(b'{"theme":"celadon", "lang":"en"}\n')
        self.reg.initialize_settings(legacy)
        self.assertEqual((self.home/'settings.json').read_bytes(),legacy.read_bytes())
        legacy.write_bytes(b'{"lang":"zh"}');self.reg.initialize_settings(legacy)
        self.assertEqual(json.loads((self.home/'settings.json').read_bytes())['lang'],'en')

    def test_creation_io_failure_keeps_partial_folder_and_registration_unchanged(self):
        with patch.object(core, 'atomic_write', side_effect=OSError('Synthetic write denied')):
            with self.assertRaises(vr.VaultError) as cm:vr.create(self.root,'retained partial')
        self.assertEqual(cm.exception.code,'vaultCreateFailed')
        self.assertEqual(cm.exception.created_path,str(self.root/'retained partial'))
        self.assertTrue((self.root/'retained partial').is_dir());self.assertFalse(self.reg.path.exists())
        with self.assertRaises(vr.VaultError):vr.validate(self.root/'retained partial')

    @unittest.skipUnless(os.name=='nt','Windows sharing protocol')
    def test_known_open_archive_handle_is_rejected_without_writes(self):
        root=self.vault();before=tree(root)
        with (root/'library/data.json').open('rb'):
            with self.assertRaises(vr.VaultError) as cm:self.reg.activate(root)
            self.assertEqual(cm.exception.code,'vaultBusy')
        self.assertEqual(tree(root),before);self.assertFalse(self.reg.path.exists())
        self.assertEqual(self.reg.activate(root)['path'],str(root))

    def child(self, root, mode='hold'):
        code='''import sys,os,json
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from vault_registry import Registry
r=Registry(Path(sys.argv[2]));row=r.activate(sys.argv[3]);print(json.dumps(row),flush=True)
if sys.argv[4]=='hold':sys.stdin.readline()
r.close()
'''
        return subprocess.Popen([sys.executable,'-X','utf8','-B','-u','-c',code,str(V2),str(self.home),str(root),mode],
                                stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8')

    def test_cross_process_same_vault_lock_normal_exit_and_forced_termination(self):
        root=self.vault();before=tree(root)
        for crash in (False,True):
            child=self.child(root)
            try:
                self.assertTrue(json.loads(child.stdout.readline())['id'])
                with self.assertRaises(vr.VaultError) as cm:self.reg.activate(root)
                self.assertEqual(cm.exception.code,'vaultBusy')
                if crash:child.kill()
                else:child.stdin.write('\n');child.stdin.flush()
                child.communicate(timeout=10)
                self.assertEqual(self.reg.activate(root)['path'],str(root));self.reg.close()
            finally:
                if child.poll() is None:child.kill()
                child.communicate(timeout=10)
        self.assertEqual(tree(root),before)

    def test_parallel_registration_keeps_both_rows(self):
        one=self.vault('one');two=self.vault('two')
        children=[self.child(one,'exit'),self.child(two,'exit')]
        for child in children:
            stdout,stderr=child.communicate(timeout=15)
            self.assertEqual(child.returncode,0,stderr);self.assertTrue(json.loads(stdout)['id'])
        self.assertEqual({v['path'] for v in self.reg.snapshot()['vaults']},{str(one),str(two)})


class VaultApiTests(unittest.TestCase):
    setUp = VaultRegistryTests.setUp
    vault = VaultRegistryTests.vault
    def app(self):
        self.env=patch.dict(os.environ,MCA_CONFIG_HOME=str(self.home));self.env.start();self.addCleanup(self.env.stop)
        spec=importlib.util.spec_from_file_location('synthetic_vault_app',V2/'app.py')
        app=importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, webview=types.SimpleNamespace(),
                        winreg=types.SimpleNamespace(HKEY_LOCAL_MACHINE=1,HKEY_CURRENT_USER=2)):
            spec.loader.exec_module(app)
        self.assertIsNone(app.ROOT);self.assertFalse(self.home.exists())
        api=app.Api();self.addCleanup(api._close_vault)
        app.CONFIG_JSON=self.root/'legacy.json';app.LEGACY_SETTINGS_JSON=self.root/'legacy-settings.json'
        return app,api

    def test_api_startup_cancel_invalid_open_and_data_guard(self):
        app,api=self.app()
        self.assertEqual(api.ensure_vault(),{'needs_vault':True})
        self.assertEqual(api.get_conversations(),{'error_code':'vaultRequired'})
        self.assertEqual(api.scan_import(),{'error_code':'vaultRequired'})
        api._pick_dir=lambda _:None
        self.assertTrue(api.create_vault()['cancelled']);self.assertTrue(api.open_vault()['cancelled'])
        self.assertIsNone(app.ROOT);self.assertFalse(api._registry().path.exists())
        bad=self.root/'bad';bad.mkdir();api._pick_dir=lambda _:bad
        self.assertIn('error_code',api.open_vault());self.assertEqual(list(bad.iterdir()),[])
        api._window=Mock();api.exit_vault_selection();api._window.destroy.assert_called_once()

    def test_all_data_bridges_guard_no_vault_and_keep_native_argument_signatures(self):
        app,api=self.app();allowed={'ensure_vault','create_vault','open_vault','recover_vault_registry',
                                  'exit_vault_selection','get_settings','save_settings','get_vault_state','switch_vault','vault_request','manage_vault','show_vault_folder','get_diagnostic_status'}
        count=0
        for name in dir(api):
            method=getattr(api,name)
            if name.startswith('_') or name in allowed or not callable(method):continue
            signature=inspect.signature(method)
            args=[None for p in signature.parameters.values() if p.default is inspect.Parameter.empty]
            self.assertEqual(method(*args),{'error_code':'vaultRequired'},name);count+=1
        self.assertEqual(count,73);self.assertFalse(self.home.exists())
        self.assertEqual(api.get_diagnostic_status(),{'state':'idle'})
        self.assertEqual(inspect.getfullargspec(api.scan_import).args,['self','options'])
        self.assertEqual(inspect.getfullargspec(api.open_attachment).args,['self','saved'])

    def test_legacy_language_is_read_before_initial_window_and_adopted_without_rewrite(self):
        app,api=self.app();old=app.LEGACY_SETTINGS_JSON;old.write_bytes(b'{"lang":"en","theme":"celadon"}\n')
        self.assertEqual(app.load_settings()['lang'],'en');self.assertFalse(self.home.exists())
        self.assertTrue(api.ensure_vault()['needs_vault'])
        self.assertEqual(app.SETTINGS_JSON.read_bytes(),old.read_bytes())

    def test_api_create_open_restore_from_another_program_directory(self):
        app,api=self.app();api._pick_dir=lambda _:self.root
        self.assertTrue(api.create_vault('Multichat Vault')['ok']);root=app.ROOT;before=tree(root)
        self.assertEqual(api.get_conversations(),[])
        settings=api.get_settings();self.assertEqual(settings['vault_name'],'Multichat Vault')
        api._pick_dir=lambda _:None
        self.assertTrue(api.create_vault('another')['cancelled'])
        self.assertFalse((self.root/'another').exists())
        api._close_vault();app._bind_vault(root)  # Existing active data remains until process exits.
        # Fresh module import models another application directory using the same user home.
        spec=importlib.util.spec_from_file_location('synthetic_next_app',V2/'app.py');next_app=importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules,webview=types.SimpleNamespace(),winreg=types.SimpleNamespace(HKEY_LOCAL_MACHINE=1,HKEY_CURRENT_USER=2)):
            spec.loader.exec_module(next_app)
        next_app.APP_DIR=self.root/'next-version';next_app.CONFIG_JSON=next_app.APP_DIR/'config.json'
        next_api=next_app.Api();self.addCleanup(next_api._close_vault)
        self.assertTrue(next_api.ensure_vault()['ok']);self.assertEqual(next_app.ROOT,root)
        self.assertEqual(tree(root),before);self.assertFalse(next_app.APP_DIR.exists())




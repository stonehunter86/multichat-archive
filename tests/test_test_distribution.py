"""Daily startup adopts external registration; self-checks isolate before app import."""
import importlib.util
import builtins
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'v2'))

class TestDistributionTests(unittest.TestCase):
    def test_t11_configuration_is_isolated_before_app_import(self):
        path=Path(__file__).resolve().parents[1]/'v2/packaging/test_entry.py'
        (self.root/'synthetic-only.txt').write_text('T11 isolated checks',encoding='utf-8')
        spec=importlib.util.spec_from_file_location('t11_isolated_entry',path)
        entry=importlib.util.module_from_spec(spec);original=builtins.__import__;seen=[]
        def importing(name,*args,**kwargs):
            if name=='app':seen.append(os.environ.get('MCA_CONFIG_HOME'))
            return original(name,*args,**kwargs)
        with (patch.dict(os.environ,MCA_T11_CHECK_ROOT=str(self.root),MCA_T11_CHECK_HOME=str(self.root/'config'),
                         MCA_T11_PHASE='production',MCA_CONFIG_HOME=str(self.root/'daily-user-home')),
              patch.object(sys,'argv',['test.exe','--t11-selfcheck']),
              patch.dict(sys.modules,app=self.app,webview=self.webview),
              patch.object(builtins,'__import__',side_effect=importing)):
            spec.loader.exec_module(entry)
        self.assertEqual(seen,[str(self.root/'config')]);self.assertFalse((self.root/'daily-user-home').exists())

    def test_t11_rejects_unmarked_root_before_importing_app(self):
        path=Path(__file__).resolve().parents[1]/'v2/packaging/test_entry.py'
        spec=importlib.util.spec_from_file_location('t11_unmarked_entry',path)
        entry=importlib.util.module_from_spec(spec)
        with (patch.dict(os.environ,MCA_T11_CHECK_ROOT=str(self.root),MCA_T11_CHECK_HOME=str(self.root/'config'),MCA_T11_PHASE='write'),
              patch.object(sys,'argv',['test.exe','--t11-selfcheck'])):
            with self.assertRaises(FileNotFoundError):spec.loader.exec_module(entry)

    def test_compat_search_markers_exclude_generic_word_collisions(self):
        import core,test_import
        from collections import Counter
        spec=importlib.util.spec_from_file_location('compat_marker_fixture',Path(__file__).resolve().parents[1]/'v2/packaging/compat_selfcheck.py')
        helper=importlib.util.module_from_spec(spec);spec.loader.exec_module(helper)
        (self.root/'compat-check-marker.txt').write_text(helper.MARKER,encoding='utf-8')
        vault=self.root/'Compat原生隔离库';helper.prepare(self.root,vault)
        data=vault/'library/data.json';lib=core.load_library(data)
        for label in ('Legacy','Mixed','Grok'):
            lib.extend(core.load_backup_folder(vault/'sources'/label,Counter()))
        lib.append(dict(uuid='generic-collision',source='gpt',name='Native conversation',messages=[dict(sender='human',blocks=[dict(t='text',text='Native conversation')])]))
        core.save_library(lib,data)
        case=test_import.ImportTests();case.root=self.root;case.src=vault/'sources';api,_=case.api()
        api._library.__globals__['DATA_JSON']=data
        self.assertGreater(len(api.search('conversation')),2)
        self.assertEqual(len(api.search('mca142-searchpath')),5)
        self.assertEqual(len(api.search('mca142-claudebody')),2)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.window = Mock()
        self.webview = types.SimpleNamespace(start=Mock())
        self.app = types.SimpleNamespace(APP_VERSION='1.7.0测试版', APP_DIR=self.root, SETTINGS_JSON=self.root/'shared/settings.json',
                                         _bind_vault=Mock(), create_window=Mock(return_value=self.window))
        path = Path(__file__).resolve().parents[1] / 'v2/packaging/test_entry.py'
        spec = importlib.util.spec_from_file_location('test_distribution_entry', path)
        self.entry = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, app=self.app, webview=self.webview):
            spec.loader.exec_module(self.entry)

    def test_normal_launch_adopts_only_current_legacy_vault_without_forced_binding(self):
        data = self.root / '测试库/library/data.json'
        data.parent.mkdir(parents=True)
        data.write_text('synthetic existing archive')
        with patch.object(sys, 'argv', ['test.exe']):
            self.assertEqual(self.entry.main(), 0)
        self.app._bind_vault.assert_not_called()
        self.assertEqual(self.app.LEGACY_VAULT, self.root/'测试库')
        self.assertEqual(data.read_text(), 'synthetic existing archive')
        self.assertIn('测试版', self.app.APP_NAME)
        self.assertEqual(self.app.CONFIG_JSON.name, 'test-config.json')
        self.assertEqual(self.app.SETTINGS_JSON, self.root/'shared/settings.json')
        self.assertEqual(self.app.LEGACY_SETTINGS_JSON.name, 'test-settings.json')
        self.assertFalse((self.root / 'config.json').exists())
        self.webview.start.assert_called_once_with(gui='edgechromium', debug=False, http_server=False,
                                                  storage_path=str(self.root / '运行缓存'))

    def test_compatibility_flags_require_smoke_and_marked_fixture(self):
        with patch.object(sys,'argv',['test.exe','--compat-write-check']):
            self.assertEqual(self.entry._compat_phase(),'')
            self.assertEqual(self.entry.main(),0)
        self.app._bind_vault.assert_not_called()
        self.assertFalse((self.root/'Compat原生隔离库').exists())
        with patch.object(sys,'argv',['test.exe','--smoke-test','--compat-read-check']):
            self.assertEqual(self.entry._compat_phase(),'read')
            self.assertEqual(self.entry._result_file(self.root).name,'Compat原生自检-read.json')

    def test_compatibility_prepare_refuses_unmarked_or_existing_data(self):
        spec=importlib.util.spec_from_file_location('compatibility_fixture',Path(__file__).resolve().parents[1]/'v2/packaging/compat_selfcheck.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        vault=self.root/'Compat原生隔离库';(vault/'library').mkdir(parents=True)
        with self.assertRaises((RuntimeError,OSError)):module.prepare(self.root,vault)
        (self.root/'compat-check-marker.txt').write_text(module.MARKER,encoding='utf-8')
        data=vault/'library/data.json';data.write_bytes(b'existing data retained')
        with self.assertRaises(RuntimeError):module.prepare(self.root,vault)
        self.assertEqual(data.read_bytes(),b'existing data retained')

    def test_empty_normal_launch_does_not_create_a_default_vault(self):
        with patch.object(sys, 'argv', ['test.exe']):self.entry.main()
        self.app._bind_vault.assert_not_called()
        self.assertFalse((self.root/'测试库').exists())

    def test_smoke_configuration_is_isolated_before_app_import(self):
        path=Path(__file__).resolve().parents[1]/'v2/packaging/test_entry.py'
        spec=importlib.util.spec_from_file_location('isolated_smoke_entry',path)
        entry=importlib.util.module_from_spec(spec);original=builtins.__import__;seen=[]
        def importing(name,*args,**kwargs):
            if name=='app':seen.append(os.environ.get('MCA_CONFIG_HOME'))
            return original(name,*args,**kwargs)
        with (patch.dict(os.environ,MCA_CONFIG_HOME=str(self.root/'untouched-user-config')),
             patch.object(sys,'argv',['test.exe','--smoke-test']),
             patch.dict(sys.modules,app=self.app,webview=self.webview),
             patch.object(builtins,'__import__',side_effect=importing)):
            spec.loader.exec_module(entry)
        self.assertEqual(seen,[str(path.parent/'自检用户配置')])
        self.assertFalse((self.root/'untouched-user-config').exists())

    def test_t10_configuration_is_isolated_before_app_import(self):
        path=Path(__file__).resolve().parents[1]/'v2/packaging/test_entry.py'
        (self.root/'synthetic-only.txt').write_text('T10 isolated checks',encoding='utf-8')
        spec=importlib.util.spec_from_file_location('t10_isolated_entry',path)
        entry=importlib.util.module_from_spec(spec);original=builtins.__import__;seen=[]
        def importing(name,*args,**kwargs):
            if name=='app':seen.append(os.environ.get('MCA_CONFIG_HOME'))
            return original(name,*args,**kwargs)
        with (patch.dict(os.environ,MCA_T10_CHECK_ROOT=str(self.root),MCA_T10_CHECK_HOME=str(self.root/'config'),
                         MCA_CONFIG_HOME=str(self.root/'daily-user-home')),
              patch.object(sys,'argv',['test.exe','--t10-selfcheck']),
              patch.dict(sys.modules,app=self.app,webview=self.webview),
              patch.object(builtins,'__import__',side_effect=importing)):
            spec.loader.exec_module(entry)
        self.assertEqual(seen,[str(self.root/'config')])
        self.assertFalse((self.root/'daily-user-home').exists())

    def test_t10_rejects_unmarked_or_escaping_configuration_before_import(self):
        path=Path(__file__).resolve().parents[1]/'v2/packaging/test_entry.py'
        for marked in (False,True):
            if marked:(self.root/'synthetic-only.txt').write_text('T10 isolated checks',encoding='utf-8')
            spec=importlib.util.spec_from_file_location('t10_rejected_entry',path)
            with (patch.dict(os.environ,MCA_T10_CHECK_ROOT=str(self.root),MCA_T10_CHECK_HOME=str(self.root.parent/'outside-config')),
                  patch.object(sys,'argv',['test.exe','--t10-selfcheck'])):
                with self.assertRaises((RuntimeError,FileNotFoundError)):
                    spec.loader.exec_module(importlib.util.module_from_spec(spec))

    def test_smoke_checks_native_bridge_and_frontend_before_success(self):
        payload = dict(ok=True, conversations=0, markdown_renderer=True, backup_dialog=True,
                       home_rendered=True, search_navigation=True, catalog=True, settings_dialog=True,
                       project_search=True, sidebar_management=True, import_accounts=True, sidebar_restart=True, t9_features=True)
        self.window.events.loaded.wait.return_value = True
        self.window.evaluate_js.side_effect = lambda script: payload if script == 'window.__testBuildSmoke' else True
        self.entry._smoke(self.window, self.root)
        result = json.loads((self.root / '启动自检结果.json').read_text(encoding='utf-8'))
        self.assertTrue(result['ok'])
        self.window.destroy.assert_called_once()

    def test_smoke_timeout_records_failure_and_closes_owned_window(self):
        self.window.events.loaded.wait.return_value = False
        self.entry._smoke(self.window, self.root)
        result = json.loads((self.root / '启动自检结果.json').read_text(encoding='utf-8'))
        self.assertFalse(result['ok'])
        self.assertIn('Frontend did not load', result['error'])
        self.window.destroy.assert_called_once()

    def test_smoke_missing_t9_bridge_features_is_not_success(self):
        payload = dict(ok=True, conversations=0, markdown_renderer=True, backup_dialog=True,
                       home_rendered=True, search_navigation=True, catalog=True, settings_dialog=True,
                       project_search=True, sidebar_management=True, import_accounts=True, sidebar_restart=True)
        self.window.events.loaded.wait.return_value = True
        self.window.evaluate_js.side_effect = lambda script: payload if script == 'window.__testBuildSmoke' else True
        self.entry._smoke(self.window, self.root)
        self.assertFalse(json.loads((self.root/'启动自检结果.json').read_text(encoding='utf-8'))['ok'])

    def test_t9_check_binds_only_its_own_fixture_and_ignores_flags_without_smoke(self):
        data = self.root/'测试库/library/data.json'
        data.parent.mkdir(parents=True);data.write_bytes(b'private data sentinel')
        self.window.events.loaded = MagicMock()
        self.webview.start.side_effect = lambda *a, **k: self.entry._result_file(self.root).write_text('{"ok":true}', encoding='utf-8')
        with patch.object(sys, 'argv', ['test.exe', '--smoke-test', '--t9-write-check']):
            self.assertEqual(self.entry.main(), 0)
        self.webview.start.side_effect = None
        count=self.app._bind_vault.call_count
        self.assertEqual(self.app._bind_vault.call_args.args, (self.root/'T9原生隔离库',))
        fixture = self.root/'T9原生隔离库/library/data.json'
        before = fixture.read_bytes()
        with self.assertRaises(RuntimeError):
            self.entry._prepare_t9_fixture(fixture.parent.parent)
        self.assertEqual(fixture.read_bytes(), before)
        with patch.object(sys, 'argv', ['test.exe', '--t9-write-check']):
            self.assertEqual(self.entry.main(), 0)
        self.assertEqual(self.app._bind_vault.call_count,count)
        self.assertEqual(self.app.LEGACY_VAULT,self.root/'测试库')
        self.assertEqual(data.read_bytes(), b'private data sentinel')

    def test_t7_check_keeps_daily_vault_and_refuses_existing_fixture(self):
        data=self.root/'测试库/library/data.json';data.parent.mkdir(parents=True);data.write_bytes(b'private sentinel')
        self.window.events.loaded=MagicMock()
        self.webview.start.side_effect=lambda *a,**k:self.entry._result_file(self.root).write_text('{"ok":true}',encoding='utf-8')
        with patch.object(sys,'argv',['test.exe','--smoke-test','--t7-write-check']):
            self.assertEqual(self.entry.main(),0)
        self.assertEqual(self.app._bind_vault.call_args.args,(self.root/'T7原生隔离库',))
        fixture=self.root/'T7原生隔离库/library/data.json';before=fixture.read_bytes()
        obj=json.loads(before);self.assertEqual(len(obj['conversations']),0)
        with self.assertRaises(RuntimeError):self.entry._prepare_t7_fixture(fixture.parent.parent)
        self.assertEqual(fixture.read_bytes(),before)
        self.webview.start.side_effect=None
        count=self.app._bind_vault.call_count
        with patch.object(sys,'argv',['test.exe','--t7-write-check']):self.assertEqual(self.entry.main(),0)
        self.assertEqual(self.app._bind_vault.call_count,count)
        self.assertEqual(self.app.LEGACY_VAULT,self.root/'测试库')
        self.assertEqual(data.read_bytes(),b'private sentinel')

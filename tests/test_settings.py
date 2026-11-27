"""Actual settings methods, isolated filesystem; no WebView or private vault."""
import ast
import concurrent.futures
import json
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import test_import
import core


class SettingsTests(unittest.TestCase):
    setUp = test_import.ImportTests.setUp

    def api(self):
        api, _ = test_import.ImportTests.api(self)
        env = api.save_settings.__func__.__globals__
        tree = ast.parse((test_import.ROOT / 'v2/app.py').read_text(encoding='utf-8'))
        names = {'SETTINGS_KEYS', 'DEFAULT_SETTINGS', 'APP_NAME', 'APP_NAME_EN'}
        nodes = [n for n in tree.body if (isinstance(n, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id in names for t in n.targets)) or
            (isinstance(n, ast.FunctionDef) and n.name == 'load_settings')]
        env['SETTINGS_JSON'] = self.root / 'settings.json'
        exec(compile(ast.Module(body=nodes, type_ignores=[]), '<actual-settings>', 'exec'), env)
        return api

    def test_persistence_reload_and_title(self):
        api = self.api();api._window = Mock()
        values = dict(theme='celadon', fontsize='large', lang='en')
        self.assertEqual(api.save_settings(values), {'ok': True})
        api._window.set_title.assert_called_once_with('MultiChat Archive')
        new_api = self.api()
        self.assertEqual({k:new_api.get_settings()[k] for k in values}, values)

    def test_failed_atomic_replace_preserves_existing_settings(self):
        api = self.api();values = dict(theme='warm', fontsize='medium', lang='zh')
        api.save_settings(values);before = (self.root / 'settings.json').read_bytes()
        with patch.object(core.os, 'replace', side_effect=OSError('Synthetic failure')):
            self.assertIn('error_code', api.save_settings(dict(theme='celadon', fontsize='large', lang='en')))
        self.assertEqual((self.root / 'settings.json').read_bytes(), before)
        self.assertFalse(list(self.root.glob('.mca-*')))

    def test_corrupt_and_invalid_values_fall_back_without_archive_write(self):
        api = self.api();(self.root / 'settings.json').write_text('broken')
        self.assertEqual(api.get_settings()['lang'], 'zh')
        api.save_settings(dict(theme='unsafe', fontsize='huge', lang='unknown', account='must-not-save'))
        self.assertEqual(json.loads((self.root / 'settings.json').read_text()), dict(theme='warm', fontsize='medium', lang='zh'))
        self.assertFalse((self.root / 'vault').exists())

    def test_parallel_bridge_writes_are_serialized(self):
        api = self.api();original = core.atomic_write;active = 0;maximum = 0;guard = threading.Lock()
        def write(*args):
            nonlocal active, maximum
            with guard:active += 1;maximum = max(maximum, active)
            try:time.sleep(.01);return original(*args)
            finally:
                with guard:active -= 1
        with patch.object(core, 'atomic_write', side_effect=write):
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(api.save_settings, [dict(theme=v, fontsize='large', lang='en') for v in ('warm','celadon','almond','mistblue')]))
        self.assertTrue(all(r == {'ok': True} for r in results));self.assertEqual(maximum, 1)
        self.assertIn(json.loads((self.root / 'settings.json').read_text())['theme'], ('warm','celadon','almond','mistblue'))

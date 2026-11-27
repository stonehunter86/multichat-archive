"""Real API transactions, colliding identities, busy calls and old capabilities."""
import concurrent.futures
import copy
import json
from pathlib import Path
import threading
import types
import unittest
from unittest.mock import patch
import test_vault_registry as fixture
import core
import catalog
import vault_registry as vr


class VaultSwitchTests(unittest.TestCase):
    setUp=fixture.VaultRegistryTests.setUp
    app=fixture.VaultApiTests.app

    def prepare(self):
        app,api=self.app()
        a=vr.create(self.root,'A');b=vr.create(self.root,'B')
        lib,account=catalog.create_account(core.Archive(),'grok','1')
        lib.append(dict(uuid='same',source='grok',account_id=account['id'],name='A conversation',messages=[]))
        core.save_library(lib,a/'library/data.json')
        other=copy.deepcopy(lib);other[0]['name']='B conversation';core.save_library(other,b/'library/data.json')
        api._pick_dir=lambda _:a;first=api.open_vault();self.assertTrue(first['ok'])
        # Another participant can register a different vault without sharing either lease.
        r=vr.Registry(self.home);second=r.activate(b);r.close()
        return app,api,a,b,first,second

    def test_switch_resets_colliding_ids_context_and_session_capabilities_read_only(self):
        app,api,a,b,first,second=self.prepare();beforeA=fixture.tree(a);beforeB=fixture.tree(b)
        rows=api.get_conversations();self.assertEqual(rows[0]['name'],'A conversation')
        old=first['context'];api._export_results['old-result']={'path':str(a)}
        preview=api.preview_import_rule_restore(True)
        api._last_import_report=object()
        api._backup_batches=[types.SimpleNamespace(running=False)]
        result=api.switch_vault(second['id'],old)
        self.assertTrue(result['ok']);self.assertNotEqual(result['context'],old);self.assertEqual(app.ROOT,b)
        self.assertEqual(api.get_conversations()[0]['id'],rows[0]['id'])
        self.assertEqual(api.get_conversations()[0]['name'],'B conversation')
        self.assertEqual(api._backup_batches,[]);self.assertEqual(api._export_results,{})
        self.assertIsNone(api._last_import_report);self.assertIsNone(api._compatibility_preview)
        self.assertEqual(api.confirm_import_rule_change(preview['token'],True),{'error_code':'RULE_PREVIEW_EXPIRED'})
        self.assertIn('error_code',api.open_export_result('old-result'))
        self.assertEqual(api.vault_request(old,'get_conversations',[]),{'error_code':'vaultContextExpired'})
        self.assertEqual(api.vault_request(old,'edit_catalog',['create_account',{'source':'gpt','label':'wrong'}]),{'error_code':'vaultContextExpired'})
        self.assertEqual(api.vault_request(result['context'],'get_conversations',[])[0]['name'],'B conversation')
        self.assertEqual(fixture.tree(a),beforeA);self.assertEqual(fixture.tree(b),beforeB)
        state=api.get_vault_state();self.assertEqual(state['current'],second['id']);self.assertEqual(len(state['vaults']),2)
        # Old lease released only after successful commit, new lease remains exclusive.
        other=vr.Registry(self.home);self.addCleanup(other.close)
        self.assertEqual(other.activate(a)['id'],first['vault']['id'])
        other.close()
        with self.assertRaises(vr.VaultError):other.activate(b)

    def test_cancel_invalid_and_registration_failure_preserve_active_context_tree_and_lease(self):
        app,api,a,b,first,second=self.prepare();before=self.reg.path.read_bytes();context=first['context']
        api._pick_dir=lambda _:None;self.assertTrue(api.open_vault(context)['cancelled'])
        self.assertEqual(app.ROOT,a);self.assertEqual(api._context_id,context)
        (b/'library/data.json').write_text('{synthetic invalid')
        self.assertIn('error_code',api.switch_vault(second['id'],context));self.assertEqual(self.reg.path.read_bytes(),before)
        core.save_library(core.Archive(),b/'library/new.json');(b/'library/data.json').write_bytes((b/'library/new.json').read_bytes())
        write=core.atomic_write
        def fail(path,data):
            if Path(path)==self.reg.path:raise OSError('Synthetic registration commit failure')
            return write(path,data)
        with patch.object(core,'atomic_write',side_effect=fail):self.assertIn('error_code',api.switch_vault(second['id'],context))
        self.assertEqual(app.ROOT,a);self.assertEqual(api._context_id,context);self.assertEqual(self.reg.path.read_bytes(),before)
        challenger=vr.Registry(self.home);self.addCleanup(challenger.close)
        with self.assertRaises(vr.VaultError):challenger.activate(a)
        self.assertEqual(challenger.activate(b)['id'],second['id'])

    def test_backend_rejects_switch_create_open_while_request_or_download_or_import_plan_is_busy(self):
        app,api,a,b,first,second=self.prepare();context=first['context']
        for mode in ('download','plan'):
            api._backup_batches=[types.SimpleNamespace(running=mode=='download')]
            api._import_plan={'token':'pending'} if mode=='plan' else None
            self.assertEqual(api.switch_vault(second['id'],context),{'error_code':'vaultBusy'})
            self.assertEqual(api.create_vault('must-not-exist',context),{'error_code':'vaultBusy'})
            self.assertEqual(api.open_vault(context),{'error_code':'vaultBusy'})
            self.assertFalse((self.root/'must-not-exist').exists())
        api._backup_batches=[];api._import_plan=None
        started=threading.Event();release=threading.Event()
        def operation(*args):started.set();self.assertTrue(release.wait(5));return {'cancelled':True}
        with patch.object(api,'_scan_import',side_effect=operation):
            with concurrent.futures.ThreadPoolExecutor() as pool:
                future=pool.submit(api.vault_request,context,'scan_import',[])
                self.assertTrue(started.wait(5))
                self.assertEqual(api.switch_vault(second['id'],context),{'error_code':'vaultBusy'})
                release.set();self.assertTrue(future.result()['cancelled'])
        self.assertTrue(list((a/'operations').glob('*.md')));self.assertFalse((b/'operations').exists())
        self.assertTrue(api.switch_vault(second['id'],context)['ok'])

    def test_switch_occupied_target_preserves_previous_and_same_current_is_noop(self):
        app,api,a,b,first,second=self.prepare();context=first['context']
        r=vr.Registry(self.home);r.activate(b);self.addCleanup(r.close)
        before=self.reg.path.read_bytes()
        self.assertEqual(api.switch_vault(second['id'],context)['error_code'],'vaultBusy')
        self.assertEqual(app.ROOT,a);self.assertEqual(api._context_id,context);self.assertEqual(self.reg.path.read_bytes(),before)
        result=api.switch_vault(first['vault']['id'],context);self.assertFalse(result['changed']);self.assertEqual(result['context'],context)
        self.assertEqual(api.switch_vault(first['vault']['id'],'expired')['error_code'],'vaultContextExpired')

    def test_dispatch_rejects_private_unknown_and_control_methods(self):
        app,api,a,b,first,second=self.prepare()
        for name in ('_bind_vault','_close_vault','switch_vault','vault_request','missing'):
            self.assertEqual(api.vault_request(first['context'],name,[])['error_code'],'vaultContextExpired')

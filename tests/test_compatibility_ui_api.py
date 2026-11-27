"""Visible compatibility bridges, isolated signing and report -> retry rehearsal."""
import copy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import test_import as f
import test_rule_packages as signed
import rule_packages as packages


class CompatibilityApiTests(unittest.TestCase):
    setUp=f.ImportTests.setUp
    api=f.ImportTests.api
    json_file=f.ImportTests.json_file

    def signed_api(self):
        helper=signed.PackageTests();helper.setUp();self.addCleanup(helper.doCleanups)
        api,_=self.api()
        real_store=packages.Store
        store=real_store(self.root/'isolated-rule-store',trust=helper.trust)
        data=helper.package();archive=self.root/'synthetic-rule.zip';archive.write_bytes(data)
        api._window=SimpleNamespace(create_file_dialog=lambda *a,**k:[str(archive)])
        api._library.__globals__['webview']=SimpleNamespace(FileDialog=SimpleNamespace(OPEN=1))
        self.enterContext(patch.object(packages,'Store',return_value=store))
        return api,store,helper

    def test_production_status_explicit_not_ready_and_picker_not_opened(self):
        api,_=self.api();api._window=SimpleNamespace(create_file_dialog=lambda *a,**k:self.fail('No production picker'))
        self.assertFalse(api.get_import_compatibility()['external_signing_ready'])
        self.assertEqual(api.preview_import_rule_package(),{'error_code':'RULE_SIGNING_NOT_READY'})

    def test_preview_cancel_confirmation_and_stale_token(self):
        api,store,_=self.signed_api();before=store.snapshot().digest
        r=api.preview_import_rule_package();self.assertEqual(r['kind'],'install');self.assertEqual(store.snapshot().digest,before)
        self.assertEqual(api.confirm_import_rule_change(r['token'])['error_code'],'RULE_CONFIRMATION_REQUIRED')
        api.discard_import_rule_preview(r['token']);self.assertEqual(api.confirm_import_rule_change(r['token'],True)['error_code'],'RULE_PREVIEW_EXPIRED')
        self.assertEqual(store.snapshot().digest,before)
        api._window.create_file_dialog=lambda *a,**k:None
        self.assertEqual(api.preview_import_rule_package(),{'cancelled':True})

    def test_signed_install_restore_and_confirmation_are_real_store_operations(self):
        api,store,_=self.signed_api();r=api.preview_import_rule_package()
        self.assertTrue(api.confirm_import_rule_change(r['token'],True)['changed'])
        self.assertEqual(store.status()['rules'][0]['origin'],'signed')
        r=api.preview_import_rule_restore(True);self.assertEqual(r['from_rules'][0]['origin'],'signed')
        self.assertEqual(r['to_rules'][0]['origin'],'builtin')
        self.assertTrue(api.confirm_import_rule_change(r['token'],True)['changed'])
        r=api.preview_import_rule_restore(False)
        self.assertTrue(api.confirm_import_rule_change(r['token'],True)['changed'])
        self.assertEqual(store.status()['rules'][0]['origin'],'signed')

    def test_busy_plan_blocks_preview_and_confirmation_then_explicit_cancel(self):
        api,store,_=self.signed_api();preview=api.preview_import_rule_package()
        self.json_file('conversations.json',[f.claude()])
        result=api.scan_import();self.assertTrue(result['needs_accounts'])
        self.assertTrue(api.get_import_compatibility()['busy'])
        self.assertEqual(api.preview_import_rule_restore(True)['error_code'],'RULE_BUSY')
        self.assertEqual(api.confirm_import_rule_change(preview['token'],True)['error_code'],'RULE_BUSY')
        api.cancel_pending_import();self.assertFalse(api.get_import_compatibility()['busy'])
        self.assertTrue(api.confirm_import_rule_change(preview['token'],True)['changed'])

    def test_expired_mapping_preview_refused_without_switching_again(self):
        api,store,helper=self.signed_api();r=api.preview_import_rule_restore(True)
        store.install(store.preview(helper.package()),confirmed=True)
        digest=store.snapshot().digest
        self.assertEqual(api.confirm_import_rule_change(r['token'],True)['error_code'],'RULE_PREVIEW_EXPIRED')
        self.assertEqual(store.snapshot().digest,digest)

    def test_invalid_package_fixed_error_no_private_exception(self):
        api,store,_=self.signed_api();api._window.create_file_dialog=lambda *a,**k:[str(self.root/'PRIVATE-path-does-not-exist')]
        self.assertEqual(api.preview_import_rule_package(),{'error_code':'RULE_OPERATION_FAILED'})

    def test_report_to_candidate_signed_activation_original_retry_and_builtin_restore(self):
        api,store,helper=self.signed_api();self.json_file('conversations.json',[signed.raw_conversation()])
        original=(self.src/'conversations.json').read_bytes();program=Path(__file__).parents[1]/'v2/app.py';program_hash=hashlib.sha256(program.read_bytes()).hexdigest()
        self.assertEqual(api.scan_and_merge()['error_code'],'unknownBlocks')
        r=api.get_import_report();self.assertEqual(r['report']['issues'][0]['code'],'UNKNOWN_CONTENT')
        self.assertNotIn('verified_counter',json.dumps(r['report']))
        local=api.get_import_compatibility_details(r['token']);self.assertEqual(local['items'][0]['type_name'],'verified_counter')
        items=[{k:copy.deepcopy(item[k]) for k in ('issue_index','type_name','fields')} for item in local['items']]
        appendix=api.preview_import_report_appendix(r['token'],items)
        self.assertFalse(appendix['appendix']['reviewed_by_user'])
        self.assertTrue(api.confirm_import_report_appendix(r['token'],appendix['review_token'])['confirmed'])
        # The synthetic fixture establishes that this exact shape is only metadata.
        # A report alone does not authorize dropping an arbitrary unknown block.
        selected=items[0];self.assertEqual(selected['type_name'],'verified_counter')
        field_types={field['name']:field['json_type'] for field in selected['fields'] if field['name']!='type'}
        self.assertEqual(field_types,{'remaining':'number','flags':'null'})
        candidate=helper.rule();candidate['metadata_rules'][-1]=dict(tag='reviewed-counter',
            type_value=selected['type_name'],fields={name:('finite_number' if kind=='number' else kind)
                for name,kind in field_types.items()},action='metadata_count')
        (self.root/'synthetic-rule.zip').write_bytes(helper.package(rule=candidate))
        preview=api.preview_import_rule_package();self.assertTrue(api.confirm_import_rule_change(preview['token'],True)['changed'])
        self.assertEqual(api.scan_and_merge()['added'],1)
        after=api.get_import_report()['report'];self.assertEqual(after['outcome'],'committed');self.assertEqual(after['rules'][0]['origin'],'signed')
        self.assertEqual(api.scan_and_merge()['skipped'],1)
        preview=api.preview_import_rule_restore(True);self.assertTrue(api.confirm_import_rule_change(preview['token'],True)['changed'])
        self.assertEqual(api.scan_and_merge()['error_code'],'unknownBlocks')
        self.assertEqual((self.src/'conversations.json').read_bytes(),original)
        self.assertEqual(hashlib.sha256(program.read_bytes()).hexdigest(),program_hash)

    def test_close_discards_preview_and_report(self):
        api,_,_=self.signed_api();r=api.preview_import_rule_package();api._close_vault()
        self.assertEqual(api.confirm_import_rule_change(r['token'],True)['error_code'],'RULE_PREVIEW_EXPIRED')
        self.assertFalse(api.get_import_report()['available'])

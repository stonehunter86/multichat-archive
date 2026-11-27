"""Context-safe live progress and exact preview-to-export binding."""
import copy
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import unittest
from unittest.mock import patch
import test_import as f
import compat_reports
import diagnostic_reports as reports
import import_engine

class DiagnosticUiApiTests(unittest.TestCase):
    setUp=f.ImportTests.setUp
    api=f.ImportTests.api
    json_file=f.ImportTests.json_file

    def test_progress_snapshot_does_not_block_behind_import_context_lock(self):
        api,_=self.api();api._diagnostic_status={'state':'generating','context':api._context_id,'operation_id':'synthetic'}
        with ThreadPoolExecutor(max_workers=1) as pool:
            with api._context_guard:
                future=pool.submit(api.vault_request,api._context_id,'get_diagnostic_status',[])
                self.assertEqual(future.result(timeout=2)['state'],'generating')
        self.assertEqual(api.vault_request('old-context','get_diagnostic_status',[])['error_code'],'vaultContextExpired')
        self.assertEqual(api.vault_request(api._context_id,'get_diagnostic_status',['unexpected'])['error_code'],'vaultContextExpired')

    def imported(self):
        self.json_file('conversations.json',[f.claude(block='new_counter')]);api,_=self.api();api.scan_and_merge()
        return api,api.get_diagnostic_report()

    def test_preview_digest_mismatch_does_not_open_picker(self):
        api,preview=self.imported();api._pick_dir=lambda _:self.fail('Stale preview must not open picker')
        result=api.export_diagnostic_report(preview['report_id'],'0'*64)
        self.assertEqual(result['error_code'],'diagnosticPreviewExpired')

    def test_report_changed_during_picker_is_not_exported(self):
        api,preview=self.imported();out=self.root/'chosen';out.mkdir()
        report_path=next((self.root/'diagnostics').rglob('*'+preview['report_id']+'.md'))
        def choose(_):
            doc=copy.deepcopy(preview['report']);doc['structure']['notes']['resource_limited']=1
            report_path.write_bytes(reports.render(doc));return out
        api._pick_dir=choose
        result=api.export_diagnostic_report(preview['report_id'],preview['digest'])
        self.assertEqual(result['error_code'],'diagnosticPreviewExpired')
        self.assertEqual(list(out.iterdir()),[])

    def test_successful_progress_metadata_binds_own_operation_and_report(self):
        api,preview=self.imported();status=api.get_diagnostic_status()
        self.assertTrue(status['import_failed'])
        self.assertEqual(status['report_id'],preview['report_id'])
        self.assertEqual(len(status['operation_id']),32)
        first=status['operation_id'];api.scan_and_merge()
        self.assertNotEqual(first,api.get_diagnostic_status()['operation_id'])

    def test_cancelled_imports_keep_old_reports_and_real_failure_still_saves(self):
        backup = self.json_file('conversations.json', [f.claude()])
        api, _ = self.api()
        snapshot = import_engine.builtin_snapshot()
        collector = compat_reports.Collector(snapshot)
        bundle = collector.finish({'cancelled': True})
        old = reports.History(self.root).persist(reports.build(bundle, snapshot, []))
        old_path = next((self.root / 'diagnostics').rglob('*.md'))
        old_bytes = old_path.read_bytes()

        api._pick_dir = lambda _: None
        self.assertEqual(api.scan_import(), {'cancelled': True})
        api._pick_dir = lambda _: self.src
        preview = api.scan_import()
        self.assertTrue(preview['needs_accounts'])
        self.assertEqual(api.cancel_import_plan(preview['token']), {'cancelled': True})

        self.assertEqual(api.get_diagnostic_status(), {'state': 'idle'})
        self.assertEqual(api.list_diagnostic_reports()['total'], 1)
        previous = api.get_diagnostic_report(old['report_id'])
        self.assertEqual(previous['report']['import_report']['outcome'], 'cancelled')
        self.assertEqual(old_path.read_bytes(), old_bytes)

        backup.write_text('{synthetic invalid JSON', encoding='utf-8')
        failed = api.scan_import()
        self.assertEqual(failed['error_code'], 'invalidBackup')
        self.assertEqual(failed['diagnostic_report']['state'], 'saved')
        self.assertTrue(failed['diagnostic_report']['import_failed'])
        self.assertEqual(api.list_diagnostic_reports()['total'], 2)
        self.assertEqual(old_path.read_bytes(), old_bytes)
        month, = api.get_operation_months()['months']
        log = api.read_operation_month(month)['content']
        self.assertEqual(log.count('取消 / Cancelled'), 2)
        self.assertEqual(log.count('失败 / Failed'), 1)

    def test_cancel_pending_records_only_one_cancel_without_diagnostics(self):
        self.json_file('conversations.json', [f.claude()])
        api, _ = self.api()
        self.assertTrue(api.scan_import()['needs_accounts'])
        self.assertEqual(api.cancel_pending_import(), {'cancelled': True})
        self.assertEqual(api.cancel_pending_import(), {'cancelled': True})
        self.assertEqual(api.get_diagnostic_status(), {'state': 'idle'})
        self.assertFalse((self.root / 'diagnostics').exists())
        month, = api.get_operation_months()['months']
        self.assertEqual(api.read_operation_month(month)['content'].count('取消 / Cancelled'), 1)

    def blocked(self):
        self.json_file('conversations.json',[f.claude(block='new_counter')])
        (self.root/'diagnostics').write_bytes(b'synthetic occupied directory')
        api,_=self.api();result=api.scan_and_merge()
        self.assertEqual(result['diagnostic_report']['error_code'],'diagnosticSaveFailed')
        return api,api.get_diagnostic_report()

    def test_unreadable_history_draft_exports_without_claiming_retention(self):
        api,draft=self.blocked();self.assertTrue(draft['available']);self.assertFalse(draft['saved'])
        self.assertEqual(api.list_diagnostic_reports()['error_code'],'diagnosticUnavailable')
        out=self.root/'chosen';out.mkdir();api._pick_dir=lambda _:out
        result=api.export_diagnostic_report(draft['report_id'],draft['digest'])
        self.assertTrue(result['saved'])
        self.assertEqual((out/draft['filename']).read_text(encoding='utf-8'),draft['markdown'])
        self.assertEqual((self.root/'diagnostics').read_bytes(),b'synthetic occupied directory')
        self.assertEqual(api.get_diagnostic_status()['state'],'failed')
        self.assertFalse(api.get_diagnostic_report()['saved'])

    def test_history_guard_failure_cannot_block_current_draft_read_or_export(self):
        self.json_file('conversations.json',[f.claude(block='new_counter')]);api,_=self.api()
        out=self.root/'chosen';out.mkdir()
        with patch.object(reports,'History',side_effect=ValueError('synthetic inaccessible history')) as history:
            api.scan_and_merge();draft=api.get_diagnostic_report()
            self.assertTrue(draft['available']);self.assertFalse(draft['saved'])
            api._pick_dir=lambda _:out
            self.assertTrue(api.export_diagnostic_report(draft['report_id'],draft['digest'])['saved'])
            self.assertEqual(history.call_count,1,'Only the failed retention attempted history access')
        self.assertEqual((out/draft['filename']).read_text(encoding='utf-8'),draft['markdown'])

    def test_blocked_history_without_draft_remains_unavailable(self):
        api,_=self.blocked();api._diagnostic_draft=None
        self.assertEqual(api.get_diagnostic_report()['error_code'],'diagnosticUnavailable')
        api._pick_dir=lambda _:self.fail('No draft must not open an export picker')
        self.assertEqual(api.export_diagnostic_report('0'*32)['error_code'],'diagnosticUnavailable')

    def test_blocked_history_stale_preview_and_cancel_do_not_write(self):
        api,draft=self.blocked();api._pick_dir=lambda _:self.fail('Mismatched preview must not open picker')
        self.assertEqual(api.export_diagnostic_report(draft['report_id'],'0'*64)['error_code'],'diagnosticPreviewExpired')
        api._pick_dir=lambda _:None
        self.assertTrue(api.export_diagnostic_report(draft['report_id'],draft['digest'])['cancelled'])
        self.assertEqual((self.root/'diagnostics').read_bytes(),b'synthetic occupied directory')

    def test_blocked_history_draft_does_not_leak_to_another_context(self):
        api,draft=self.blocked();old=api._context_id;api._context_id='other-context'
        self.assertEqual(api.vault_request(old,'get_diagnostic_report',[])['error_code'],'vaultContextExpired')
        self.assertEqual(api.get_diagnostic_report()['error_code'],'diagnosticUnavailable')
        api._pick_dir=lambda _:self.fail('Other context must not export old draft')
        self.assertEqual(api.export_diagnostic_report(draft['report_id'],draft['digest'])['error_code'],'diagnosticUnavailable')

if __name__=='__main__':unittest.main()

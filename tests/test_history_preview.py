"""History checks are read-only jobs, with responsive cancellation and vault isolation."""
import threading
import time
import unittest
from unittest.mock import patch

import test_storage_history as fixture
import backup_history as history
import backup_manager as manager


class HistoryPreviewTests(unittest.TestCase):
    setUp = fixture.StorageHistoryTests.setUp
    plain = fixture.StorageHistoryTests.plain
    snapshot = fixture.StorageHistoryTests.snapshot

    def request(self, method, *args):
        return self.bridge.vault_request(self.bridge._context_id, method, list(args))

    def wait(self, token):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            job = self.request('get_history_preview', token)
            if job.get('state') != 'running':
                return job
            time.sleep(.01)
        self.fail('History preview did not finish')

    def blocked_check(self, action):
        self.plain(1)
        entered, release = threading.Event(), threading.Event()
        original = manager._valid
        def slow(*args):
            entered.set()
            if not release.wait(5):
                raise RuntimeError('Synthetic check timeout')
            return original(*args)
        with patch.object(manager, '_valid', slow):
            started = self.request('start_history_preview', 'conversion', False)
            self.assertTrue(entered.wait(2))
            try:
                action(started['token'])
            finally:
                release.set()
                result = self.wait(started['token'])
        return result

    def test_slow_validation_keeps_status_cancel_and_busy_replies_responsive(self):
        before = None
        def check(token):
            nonlocal before
            before = self.snapshot()
            started = time.monotonic()
            job = self.request('get_history_preview', token)
            self.assertEqual(job['state'], 'running')
            self.assertEqual(job['total'], 1)
            self.assertNotIn('_cancel', job)
            self.assertEqual(self.request('start_history_preview', 'cleanup', False)['error_code'], 'vaultBusy')
            self.assertEqual(self.request('set_backup_retention', 20)['error_code'], 'vaultBusy')
            self.assertTrue(self.request('cancel_history_preview', token)['ok'])
            self.assertLess(time.monotonic() - started, .5)
        job = self.blocked_check(check)
        self.assertEqual(job['state'], 'cancelled')
        self.assertNotIn('error_code', job)
        self.assertEqual(self.snapshot(), before)
        self.assertIsNone(self.bridge._history_conversion_preview)

    def test_conversion_preview_progress_and_bad_files_do_not_change_any_source_bytes(self):
        for count in range(5):
            self.plain(count)
        self.plain(9, corrupt=True)
        before = self.snapshot()
        job = self.wait(self.request('start_history_preview', 'conversion', False)['token'])
        self.assertEqual(job['state'], 'complete')
        self.assertEqual(job['processed'], job['total'])
        self.assertEqual(job['result']['count'], 5)
        self.assertEqual(job['result']['skipped'], 1)
        self.assertNotIn('binding', job['result'])
        self.assertEqual(self.snapshot(), before)

    def test_empty_cleanup_has_explicit_completed_result_without_writes(self):
        before = self.snapshot()
        job = self.wait(self.request('start_history_preview', 'cleanup', False)['token'])
        self.assertEqual(job['state'], 'complete')
        self.assertEqual(job['result']['count'], 0)
        self.assertEqual(self.snapshot(), before)

    def test_cancel_completed_preview_revokes_confirmation(self):
        self.plain(1)
        job = self.wait(self.request('start_history_preview', 'cleanup', True)['token'])
        self.request('cancel_history_preview', job['token'])
        self.assertEqual(self.request('get_history_preview', job['token'])['state'], 'cancelled')
        self.assertEqual(self.request('confirm_backup_cleanup', job['result']['token'])['error_code'], 'backupPreviewExpired')

    def test_stale_context_discards_completed_worker_and_does_not_publish_a_plan(self):
        def change(token):
            with self.bridge._context_guard:
                self.bridge._context_id = 'synthetic-other-context'
        job = self.blocked_check(change)
        self.assertEqual(job['error_code'], 'vaultContextExpired')
        # wait() above correctly rejects the old context; worker may still be completing.
        deadline = time.monotonic() + 2
        while self.bridge._history_preview_job['state'] == 'running' and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertEqual(self.bridge._history_preview_job['state'], 'cancelled')
        self.assertIsNone(self.bridge._history_conversion_preview)

    def test_backend_failure_is_reported_without_exception_paths(self):
        with patch.object(history, 'conversion_preview', side_effect=OSError('PRIVATE_PATH')):
            job = self.wait(self.request('start_history_preview', 'conversion', False)['token'])
        self.assertEqual(job['state'], 'failed')
        self.assertEqual(job['error_code'], 'backupManagementUnavailable')
        self.assertNotIn('PRIVATE_PATH', str(job))

    def test_bad_tokens_and_invalid_request_types_are_rejected(self):
        self.assertEqual(self.request('start_history_preview', 'unknown', False)['error_code'], 'backupManagementUnavailable')
        self.assertEqual(self.request('start_history_preview', 'cleanup', 1)['error_code'], 'backupManagementUnavailable')
        self.assertEqual(self.request('get_history_preview', 'wrong')['error_code'], 'vaultContextExpired')
        self.assertEqual(self.request('cancel_history_preview', 'wrong')['error_code'], 'vaultContextExpired')

    def test_direct_cancelled_checks_stop_without_creating_plans_or_writing(self):
        self.plain(1)
        before = self.snapshot()
        for invoke in (lambda: history.conversion_preview(self.disk, lambda: True),
                       lambda: manager.preview(self.disk, True, lambda: True)):
            with self.assertRaisesRegex(manager.BackupError, 'historyPreviewCancelled'):
                invoke()
        self.assertEqual(self.snapshot(), before)

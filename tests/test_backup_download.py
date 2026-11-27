"""Synthetic download tests. Every network boundary is replaced; no real URLs used."""
import io
import json
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request

import test_import as fixtures
import backup_download as dl

claude = fixtures.claude


def zip_bytes(name='conversations-000.zip'):
    result = io.BytesIO()
    with zipfile.ZipFile(result, 'w') as z:
        if name.startswith('projects-'):
            z.writestr('projects/synthetic-project.json', json.dumps(dict(uuid='synthetic-project',
                name='Project', description='', prompt_template='', created_at='', updated_at='', docs=[])))
        else:
            z.writestr('conversations.json', json.dumps([claude()]))
    return result.getvalue()


class Response(io.BytesIO):
    def __init__(self, body=None, length=None, status=200):
        body = zip_bytes() if body is None else body
        super().__init__(body)
        self.headers = {'Content-Length': str(len(body) if length is None else length)}
        self.status = status


class DownloadTests(unittest.TestCase):
    def setUp(self):
        # Reuse only fixture helpers, not inherited test cases.
        self.fixture = fixtures.ImportTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.root = self.fixture.root
        self.src = self.fixture.src
        self.state_dir = self.root / 'private-state'

    def manifest(self, names=('conversations-000.zip', 'projects-000.zip'), filename='manifest-synthetic.json'):
        p = self.fixture.manifest(names)
        d = json.loads(p.read_text(encoding='utf-8'))
        for i, item in enumerate(d['data_files']):
            item['export_url'] = f'https://claude.ai/synthetic/{i}?token=PRIVATE_TOKEN'
        p.write_text(json.dumps(d), encoding='utf-8')
        if p.name != filename:
            new = p.with_name(filename)
            p.rename(new)
            p = new
        return p

    def batch(self, names=('conversations-000.zip', 'projects-000.zip')):
        return dl.DownloadBatch(self.manifest(names), self.state_dir)

    def test_discovery_and_manual_choice_never_request_or_write(self):
        self.manifest()
        before = self.fixture.snapshot()
        with patch.object(dl, '_open_export_url') as network:
            batches = dl.find_batches([self.src], self.state_dir)
            self.assertEqual(len(batches), 1)
            self.assertFalse(batches[0].view()['complete'])
            self.assertTrue(batches[0].view()['files'][0]['url'].startswith('https://'))
            self.assertEqual(before, self.fixture.snapshot())
            network.assert_not_called()

    def test_serial_success_and_no_repeat_when_complete(self):
        b = self.batch()
        responses = []
        def request(url):
            self.assertTrue(all(r.closed for r in responses))
            name = b.items[len(responses)]['name']
            self.assertIn(name, b._attempts())  # persisted BEFORE sending request
            r = Response(); responses.append(r); return r
        with patch.object(dl, '_open_export_url', side_effect=request) as network:
            self.assertTrue(b.start())
            b.run()
            self.assertTrue(b.view()['complete'])
            self.assertEqual(network.call_count, 2)
            self.assertFalse(b.start())
            self.assertEqual(network.call_count, 2)
        self.assertFalse(list(self.src.glob('*.part')))
        self.assertEqual(b.view()['error'], '')
        self.assertNotIn('PRIVATE_TOKEN', b._journal().read_text(encoding='utf-8'))

    def test_names_urls_and_count_come_from_selected_manifest(self):
        names = ('conversations-007.zip', 'future-assets-042.zip', 'project-docs-009.zip',
                 'preferences-003.zip', 'feedback-v2.zip', 'memory-notes-008.zip', 'extra-package.zip')
        manifest = self.manifest(names)
        doc = json.loads(manifest.read_text(encoding='utf-8'))
        urls = [f'https://claude.ai/synthetic/v2/package?download_id=FAKE_{i}' for i in range(7)]
        for item, url in zip(doc['data_files'], urls):
            item['export_url'] = url
        manifest.write_text(json.dumps(doc), encoding='utf-8')
        b = dl.DownloadBatch(manifest, self.state_dir)
        self.assertEqual([(row['name'], row['url']) for row in b.view()['files']], list(zip(names, urls)))
        with patch.object(dl, '_open_export_url', side_effect=lambda url: Response()) as net:
            b.start(); b.run()
            self.assertEqual([call.args[0] for call in net.call_args_list], urls)
        self.assertTrue(b.view()['complete'])
        self.assertEqual({p.name for p in self.src.glob('*.zip')}, set(names))

    def test_first_failure_stops_queue_and_restart_cannot_retry(self):
        b = self.batch(('conversations-000.zip', 'projects-000.zip', 'memories-000.zip'))
        with patch.object(dl, '_open_export_url', side_effect=[Response(), OSError('PRIVATE_TOKEN')]) as net:
            b.start(); b.run()
            self.assertEqual(net.call_count, 2)
            self.assertEqual(b.view()['error'], 'requestFailed')
            self.assertTrue((self.src/'conversations-000.zip').exists())
            self.assertFalse((self.src/'memories-000.zip').exists())
            with self.assertRaises(dl.DownloadError): b.start()
            restarted = dl.DownloadBatch(b.manifest, self.state_dir)
            target = self.root/'another'; target.mkdir()
            restarted.choose_target(target)
            with self.assertRaises(dl.DownloadError): restarted.start()
            self.assertEqual(net.call_count, 2)

    def test_manual_completion_after_failure_can_import(self):
        self.manifest()
        api, calls = self.fixture.api()
        with patch.object(dl, '_open_export_url', side_effect=OSError('PRIVATE_TOKEN')) as net:
            r = api.scan_and_merge()
            self.assertTrue(r['needs_download'])
            b = api._backup_batch(0)
            b.start(); b.run()
            for item in b.items:
                (self.src/item['name']).write_bytes(zip_bytes(item['name']))
            refreshed = api.backup_refresh(0)
            self.assertTrue(refreshed['batch']['complete'])
            self.assertEqual(refreshed['batch']['error'], '')
            imported = api.backup_check_and_import(0)
            self.assertEqual(imported['added'], 1)
            self.assertEqual(net.call_count, 1)

    def test_complete_manifest_uses_normal_import_without_popup_or_network(self):
        self.manifest()
        for name in ('conversations-000.zip', 'projects-000.zip'):
            (self.src/name).write_bytes(zip_bytes(name))
        api, _ = self.fixture.api()
        with patch.object(dl, '_open_export_url') as net:
            r = api.scan_and_merge()
            self.assertNotIn('needs_download', r)
            self.assertEqual(r['added'], 1)
            net.assert_not_called()

    def test_old_json_uses_normal_import(self):
        self.fixture.json_file('conversations.json', [claude()])
        api, _ = self.fixture.api()
        with patch.object(dl, '_open_export_url') as net:
            self.assertEqual(api.scan_and_merge()['added'], 1)
            net.assert_not_called()

    def test_short_response_is_not_published_or_retried(self):
        b = self.batch()
        with patch.object(dl, '_open_export_url', return_value=Response(length=999999)) as net:
            b.start(); b.run()
            self.assertEqual(b.view()['error'], 'incompleteResponse')
            self.assertFalse((self.src/'conversations-000.zip').exists())
            self.assertTrue((self.src/'conversations-000.zip.part').exists())
            with self.assertRaises(dl.DownloadError): b.start()
            self.assertEqual(net.call_count, 1)

    def test_html_response_is_not_published(self):
        b = self.batch()
        with patch.object(dl, '_open_export_url', return_value=Response(b'<html>login</html>')):
            b.start(); b.run()
            self.assertEqual(b.view()['error'], 'invalidZip')
            self.assertFalse((self.src/'conversations-000.zip').exists())

    def test_failed_http_status_stops_without_retry(self):
        b = self.batch()
        with patch.object(dl, '_open_export_url', return_value=Response(status=403)) as net:
            b.start(); b.run()
            self.assertEqual(b.view()['error'], 'requestFailed')
            self.assertEqual(net.call_count, 1)

    def test_valid_existing_file_is_reused(self):
        b = self.batch()
        existing = self.src/'conversations-000.zip'
        existing.write_bytes(zip_bytes()); before = existing.read_bytes()
        with patch.object(dl, '_open_export_url', return_value=Response()) as net:
            b.start(); b.run()
            self.assertEqual(net.call_count, 1)
            self.assertEqual(net.call_args.args[0], b.items[1]['url'])
            self.assertEqual(existing.read_bytes(), before)

    def test_invalid_existing_file_requires_manual_without_overwriting(self):
        b = self.batch()
        p = self.src/'conversations-000.zip'; p.write_bytes(b'keep this original')
        with patch.object(dl, '_open_export_url') as net:
            with self.assertRaises(dl.DownloadError): b.start()
            net.assert_not_called()
            self.assertEqual(p.read_bytes(), b'keep this original')

    def test_partial_file_prevents_request(self):
        b = self.batch()
        (self.src/'conversations-000.zip.part').write_bytes(b'partial')
        with patch.object(dl, '_open_export_url') as net:
            with self.assertRaises(dl.DownloadError): b.start()
            net.assert_not_called()

    def test_cancel_prevents_later_requests(self):
        b = self.batch()
        response = Response()
        original_read = response.read
        def read(n):
            data = original_read(n); b.cancel(); return data
        response.read = read
        with patch.object(dl, '_open_export_url', return_value=response) as net:
            b.start(); b.run()
            self.assertEqual(b.view()['error'], 'cancelled')
            self.assertEqual(net.call_count, 1)

    def test_existing_file_race_never_overwrites_user_file(self):
        b = self.batch()
        def request(url):
            (self.src/'conversations-000.zip').write_bytes(b'USER_FILE')
            return Response()
        with patch.object(dl, '_open_export_url', side_effect=request):
            b.start(); b.run()
        self.assertEqual((self.src/'conversations-000.zip').read_bytes(), b'USER_FILE')
        self.assertEqual(b.view()['error'], 'requestFailed')

    def test_changed_manifest_refuses_before_request(self):
        b = self.batch()
        b.manifest.write_text('{}', encoding='utf-8')
        with patch.object(dl, '_open_export_url') as net:
            with self.assertRaises(dl.DownloadError): b.start()
            net.assert_not_called()

    def test_changing_target_copies_manifest_and_ready_zip(self):
        b = self.batch()
        ready = self.src/'conversations-000.zip'; ready.write_bytes(zip_bytes())
        target = self.root/'chosen'; target.mkdir()
        original = self.fixture.snapshot()
        with patch.object(dl, '_open_export_url') as net:
            b.choose_target(target)
            self.assertEqual((target/b.manifest.name).read_bytes(), b.manifest.read_bytes())
            self.assertEqual((target/ready.name).read_bytes(), ready.read_bytes())
            self.assertEqual(b.view()['files'][0]['state'], 'ready')
            net.assert_not_called()
        for name, data in original.items(): self.assertEqual((self.root/name).read_bytes(), data)

    def test_target_manifest_conflict_is_not_overwritten(self):
        b = self.batch(); target = self.root/'chosen'; target.mkdir()
        dst = target/b.manifest.name; dst.write_text('KEEP', encoding='utf-8')
        with self.assertRaises(dl.DownloadError): b.choose_target(target)
        self.assertEqual(dst.read_text(encoding='utf-8'), 'KEEP')

    def test_corrupt_attempt_ledger_requires_manual(self):
        b = self.batch(); b._journal().parent.mkdir(parents=True)
        b._journal().write_text('PRIVATE_TOKEN', encoding='utf-8')
        with patch.object(dl, '_open_export_url') as net:
            self.assertEqual(b.view()['error'], 'stateInvalid')
            with self.assertRaises(dl.DownloadError): b.start()
            net.assert_not_called()

    def test_reformatting_manifest_does_not_reset_attempts(self):
        b = self.batch()
        with patch.object(dl, '_open_export_url', side_effect=OSError('failed')):
            b.start(); b.run()
        data = json.loads(b.manifest.read_text(encoding='utf-8'))
        data['created_at'] = '2026-10-18'
        b.manifest.write_text(json.dumps(data, indent=4), encoding='utf-8')
        reloaded = dl.DownloadBatch(b.manifest, self.state_dir)
        self.assertEqual(reloaded.identity, b.identity)
        with self.assertRaises(dl.DownloadError): reloaded.start()

    def test_duplicate_one_use_url_rejected_before_any_request(self):
        b = self.batch()
        b.items[1]['url'] = b.items[0]['url']
        with patch.object(dl, '_open_export_url') as net:
            with self.assertRaises(dl.DownloadError): b.start()
            net.assert_not_called()

    def test_only_explicit_start_can_create_worker(self):
        self.manifest(); api, _ = self.fixture.api()
        with patch.object(dl, '_open_export_url') as net, patch('threading.Thread') as worker:
            r = api.scan_and_merge()
            api.backup_select(0); api.backup_poll(0)
            worker.assert_not_called(); net.assert_not_called()
            self.assertTrue(r['needs_download'])
            api.backup_start(0)
            worker.assert_called_once()
            self.assertTrue(api.backup_poll(0)['batch']['running'])
            self.assertEqual(api.backup_start(0)['error_code'], 'backupDownload')
            api._backup_batch(0).running = False

    def test_real_background_worker_finishes_with_fake_transport(self):
        self.manifest(); api, _ = self.fixture.api(); api.scan_and_merge()
        b = api._backup_batch(0); original_run = b.run
        done = threading.Event()
        def worker():
            try: original_run()
            finally: done.set()
        with patch.object(b, 'run', side_effect=worker), patch.object(dl, '_open_export_url', side_effect=lambda url: Response()) as net:
            api.backup_start(0)
            self.assertTrue(done.wait(3), 'serial worker did not finish')
            self.assertTrue(api.backup_poll(0)['batch']['complete'])
            self.assertEqual(net.call_count, 2)

    def test_incomplete_manual_check_does_not_write_archive(self):
        self.manifest(); api, calls = self.fixture.api()
        api.scan_and_merge(); before = self.fixture.snapshot()
        self.assertTrue(api.backup_check_and_import(0)['needs_download'])
        self.assertEqual(before, self.fixture.snapshot()); self.assertEqual(calls, [])

    def test_multiple_complete_manifests_explicitly_select_one(self):
        self.manifest(('conversations-000.zip',), 'manifest-a.json')
        self.manifest(('conversations-001.zip',), 'manifest-b.json')
        for n in ('conversations-000.zip', 'conversations-001.zip'):
            (self.src/n).write_bytes(zip_bytes())
        api, _ = self.fixture.api()
        r = api.scan_and_merge()
        self.assertEqual(len(r['choices']), 2)
        r = api.backup_check_and_import(1)
        self.assertEqual(r['added'], 1)
        self.assertEqual(r['import_report'][0]['files'], ['conversations-001.zip'])

    def test_refresh_five_manual_downloads_does_not_import_or_request(self):
        names = ('conversations-000.zip', 'projects-000.zip', 'memories-000.zip',
                 'light_metadata-000.zip', 'feedback-000.zip')
        self.manifest(names); api, calls = self.fixture.api()
        self.assertTrue(api.scan_and_merge()['needs_download'])
        for name in names:
            (self.src/name).write_bytes(zip_bytes())
        before = self.fixture.snapshot()
        with patch.object(dl, '_open_export_url') as net:
            r = api.backup_refresh(0)
            self.assertTrue(r['batch']['complete'])
            self.assertEqual(len(r['batch']['files']), 5)
            self.assertEqual(before, self.fixture.snapshot())
            self.assertEqual(calls, [])
            net.assert_not_called()

    def test_refresh_rechecks_zip_even_if_size_and_mtime_unchanged(self):
        b = self.batch(('conversations-000.zip',))
        p = self.src/'conversations-000.zip'; p.write_bytes(zip_bytes())
        self.assertTrue(b.view()['complete'])
        stat = p.stat(); p.write_bytes(b'X' * stat.st_size)
        import os
        os.utime(p, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.assertFalse(b.refresh()['complete'])

    def test_url_rules_and_redirect_loop(self):
        for url in ('http://claude.ai/file', 'file:///etc/passwd', 'https://claude.ai:bad/file',
                    'https://user:pass@claude.ai/file', 'https://127.0.0.1/file',
                    'https://claude.ai.evil.invalid/file', 'https://claude.ai/\nfile'):
            with self.subTest(url=url), self.assertRaises(dl.DownloadError):
                dl._safe_url(url, automatic=True)
        url = 'https://claude.ai/synthetic'
        h = dl._ExportRedirects(url); req = Request(url)
        with self.assertRaises(dl.DownloadError): h.redirect_request(req, None, 302, '', {}, url)
        with self.assertRaises(dl.DownloadError):
            h.redirect_request(req, None, 302, '', {}, 'http://127.0.0.1/file')
        redirected = h.redirect_request(req, None, 302, '', {}, 'https://bucket.s3.amazonaws.com/synthetic')
        self.assertEqual(redirected.get_method(), 'GET')

    def test_request_is_get_with_timeout_and_no_online_probe(self):
        with patch.object(dl, 'build_opener') as factory:
            dl._open_export_url('https://claude.ai/synthetic')
            args, kwargs = factory.return_value.open.call_args
            self.assertEqual(args[0].get_method(), 'GET')
            self.assertEqual(kwargs['timeout'], 30)
            factory.return_value.open.assert_called_once()


if __name__ == '__main__': unittest.main()

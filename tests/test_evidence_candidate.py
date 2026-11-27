"""Candidate generation is read-only, identifiable and saves only by explicit choice."""
import hashlib
from pathlib import Path
import sys
import unittest

import test_import as fixture
import compat_report_audit
import compat_reports
import diagnostic_reports
import import_engine

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'v2/packaging'))
import evidence_entry as tool


class EvidenceCandidateTests(unittest.TestCase):
    setUp = fixture.ImportTests.setUp
    json_file = fixture.ImportTests.json_file

    def test_candidate_does_not_import_or_change_originals_and_is_identifiable(self):
        self.json_file('export_manifest.json', {'PRIVATE_SECRET': 'PRIVATE_BODY'})
        self.json_file('conversations-000.json', [fixture.claude()])
        before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.src.iterdir()}
        doc, raw = tool.generate(self.src)
        self.assertEqual(doc['software'], dict(version='1.5.6-diagnostic', build='20261120-t743-evidence-02'))
        self.assertEqual(doc['structure']['coverage']['rejection']['reason'], 'MANIFEST_FILE_LIST_ABSENT')
        self.assertNotIn(b'PRIVATE', raw)
        self.assertEqual(before, {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.src.iterdir()})
        self.assertEqual(doc['import_report']['transaction']['master'], 'unchanged')
        self.assertEqual(diagnostic_reports.parse(raw), doc)

    def test_save_rejects_source_directory_existing_filename_and_wrong_extension(self):
        self.json_file('conversations.json', [])
        _, raw = tool.generate(self.src)
        for path in (self.src / 'report.md', self.root / 'report.json'):
            with self.assertRaises(ValueError):
                tool.save(self.src, path, raw)
            self.assertFalse(path.exists())
        path = self.root / 'new-report.md'
        tool.save(self.src, path, raw)
        with self.assertRaises(FileExistsError):
            tool.save(self.src, path, raw)
        self.assertEqual(path.read_bytes(), raw)

    def test_successful_selector_means_no_formal_import_not_a_success_claim(self):
        self.json_file('conversations.json', [fixture.claude()])
        doc, _ = tool.generate(self.src)
        self.assertEqual(doc['import_report']['outcome'], 'cancelled')
        self.assertEqual(doc['import_report']['transaction']['master'], 'unchanged')

    def test_custom_identity_is_not_accepted_by_regular_app_collector(self):
        with self.assertRaises(compat_report_audit.ReportError):
            compat_reports.Collector(import_engine.builtin_snapshot(), '1.5.6-diagnostic', '20261120-t743-evidence-01')

    def test_dialog_buffers_construct_without_opening_ui_and_old_assignment_fails(self):
        import ctypes
        with self.assertRaises(TypeError):
            tool.Browse(None, None, ctypes.create_unicode_buffer(32768), 'synthetic', 65, None, 0, 0)
        self.assertEqual(tool.dialog_selfcheck(), dict(browse_constructed=True, save_dialog_constructed=True))

    def test_errors_are_distinct_and_never_relay_private_exception_paths(self):
        samples = [tool.EvidenceError('报告扩展名必须是.md。'), FileExistsError('PRIVATE_PATH'),
                   PermissionError('PRIVATE_PATH'), FileNotFoundError('PRIVATE_PATH'),
                   OSError('PRIVATE_PATH'), TypeError('PRIVATE_PATH'), RuntimeError('PRIVATE_PATH')]
        messages = [tool.error_message(error, '保存报告') for error in samples]
        self.assertEqual(len(set(messages)), len(samples))
        self.assertNotIn('PRIVATE_PATH', '\n'.join(messages))

    def test_case_alias_is_accepted_and_actual_junction_is_rejected(self):
        from unittest.mock import patch
        self.json_file('conversations.json', [])
        doc, _ = tool.generate(str(self.src).swapcase())
        self.assertEqual(doc['import_report']['outcome'], 'cancelled')
        original = Path.is_junction
        def linked(path):
            return path == self.src or original(path)
        with patch.object(Path, 'is_junction', linked):
            with self.assertRaises(tool.EvidenceError):
                tool.generate(self.src)

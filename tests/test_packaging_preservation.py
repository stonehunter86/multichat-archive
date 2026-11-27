"""Run the real preservation script on synthetic package layouts, including T8 metadata."""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[2] / '工作记录/历史任务/02-项目与记忆展示/保留测试库到简化版-20261017.py'


@unittest.skipUnless(SCRIPT.exists(), f'historical preservation script not present: {SCRIPT}')
class PackagingPreservationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.script = self.root / '工作记录/历史任务/02-项目与记忆展示/copy.py'
        self.script.parent.mkdir(parents=True)
        shutil.copy2(SCRIPT, self.script)
        self.edition = getattr(self, 'edition', 't8-experience')
        source = '20261018-t8-experience' if self.edition == 't9-experience' else '20261018-sidebar-import'
        target = '20261019-t9-experience' if self.edition == 't9-experience' else '20261018-t8-experience'
        if self.edition == 't7-fixes':
            source, target = '20261019-t9-feedback2', '20261020-t7-fixes'
        if self.edition == 't7-feedback':
            source, target = '20261020-t7-fixes', '20261020-t7-feedback'
        self.source = self.root / ('测试版/MultiChatArchive-Test-'+source+'/测试库')
        self.dest = self.root / ('测试版/MultiChatArchive-Test-'+target+'/测试库')
        self.dest.mkdir(parents=True)
        files = {'library/data.json': json.dumps({'conversations': []}),
                 'library/sidebar.json': json.dumps({'groups': [], 'accounts': {}, 'account_order': {'grok': ['opaque']}}),
                 'library/export-history.json': json.dumps({'schema_version': 1, 'exports': []}),
                 'operations/2026-09.md': '# Older month\n', 'operations/2026-10.md': '# Current month\n',
                 'exports/retained-batch/README.md': '# Retained export\n', 'library/attachments/original.png': b'\x89PNG\x00sentinel'}
        for name, value in files.items():
            path = self.source / name;path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(value if isinstance(value, bytes) else value.encode('utf-8'))
        (self.source.parent / 'test-settings.json').write_text('{"lang":"en","theme":"celadon"}', encoding='utf-8')
        self.archive = self.root / '测试版/clean.zip'
        with zipfile.ZipFile(self.archive, 'x') as archive:archive.writestr('empty/library/', b'')
        self.zip_hash = hashlib.sha256(self.archive.read_bytes()).hexdigest()
        self.build = self.root / ('测试输出/打包/'+target.replace('-', '-testbuild-', 1))
        self.build.mkdir(parents=True)
        self.report = self.build / 'delivery-report.json'
        self.report.write_text(json.dumps(dict(ok=True, private_archive_included=False,
                                              archive=str(self.archive), sha256=self.zip_hash)), encoding='utf-8')

    def hashes(self, root):
        return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in root.rglob('*') if p.is_file()}

    def run_copy(self):
        return subprocess.run([sys.executable, '-X', 'utf8', '-B', str(self.script), '--edition', self.edition],
                              capture_output=True, text=True, encoding='utf-8', timeout=20)

    def test_entire_vault_and_settings_preserved_with_clean_archive_unchanged(self):
        before = self.hashes(self.source)
        reply = self.run_copy();self.assertEqual(reply.returncode, 0, reply.stderr)
        self.assertEqual(self.hashes(self.source), before);self.assertEqual(self.hashes(self.dest), before)
        self.assertEqual((self.dest.parent/'test-settings.json').read_bytes(), (self.source.parent/'test-settings.json').read_bytes())
        self.assertEqual(hashlib.sha256(self.archive.read_bytes()).hexdigest(), self.zip_hash)
        summary = json.loads((self.build/'data-preservation.json').read_text(encoding='utf-8'))
        self.assertTrue(summary['sidebar_preserved']);self.assertTrue(summary['export_history_preserved'])
        self.assertEqual(summary['operation_files_preserved'], 2);self.assertTrue(summary['vault_copied_entirely'])

    def test_existing_destination_is_refused_without_overwrite(self):
        marker = self.dest/'keep.txt';marker.write_text('retained', encoding='utf-8')
        before = self.hashes(self.root)
        self.assertNotEqual(self.run_copy().returncode, 0)
        self.assertEqual(self.hashes(self.root), before)

    def test_changed_clean_zip_is_refused_before_any_data_copy(self):
        self.archive.write_bytes(b'changed archive')
        before = self.hashes(self.root)
        self.assertNotEqual(self.run_copy().returncode, 0)
        self.assertEqual(self.hashes(self.root), before);self.assertFalse(any(self.dest.iterdir()))


class T9PackagingPreservationTests(PackagingPreservationTests):
    """Run the same real copy/refusal checks across the new delivery date."""
    edition = 't9-experience'


class T7PackagingPreservationTests(PackagingPreservationTests):
    """Protect the current vault/settings across the T7 delivery date."""
    edition = 't7-fixes'


class T7FeedbackPackagingPreservationTests(PackagingPreservationTests):
    """Preserve the current T7 vault and refuse overwritten targets or changed ZIPs."""
    edition = 't7-feedback'

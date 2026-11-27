"""1.7.0 data slimming, lossless legacy 1.6.3 migration, deduplication and smart backup retention."""
import base64
import gzip
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'v2'))

import backup_manager
import catalog
import core
import gemini_files as gf
import gemini_import as gi
import gemini_store as gs
import grok_import
import obsidian_export


LARGE_PNG = b'\x89PNG\r\n\x1a\n' + bytes(range(256)) * 200  # ~51 KB incompressible-ish synthetic payload
LARGE_PDF = b'%PDF-1.4\n' + (b'synthetic-binary-chunk-' * 1500)


def _legacy_163_vault_bytes():
    """Build a realistic 1.6.3 schema-3 data.json with indent=1, embedded data_b64 and provider_data."""
    b64_png = base64.b64encode(LARGE_PNG).decode('ascii')
    b64_pdf = base64.b64encode(LARGE_PDF).decode('ascii')
    png_sha = hashlib.sha256(LARGE_PNG).hexdigest()
    gemini_aid = 'g' * 32
    raw_gemini = dict(
        header='Gemini Apps',
        title='Prompted Analyze diagram',
        time='2026-02-01T10:00:00.000Z',
        products=['Gemini Apps'],
        activityControls=['Gemini Apps Activity'],
        details=[dict(name='https://gemini.google.com/app/00000000000000aa', url='https://gemini.google.com/app/00000000000000aa')],
        safeHtmlItem=[dict(html='<p>Gemini detailed response</p>')],
        attachedFiles=['diagram.png'],
        subtitles=[dict(name='Attached 1 file.'), dict(name='diagram.png', url='diagram.png')],
    )
    raw_hash = gi.digest(raw_gemini)
    src_hash = hashlib.sha256(b'legacy-takeout-json').hexdigest()
    dep_hash = hashlib.sha256(b'legacy-takeout-deps').hexdigest()
    act_id = 'a' * 32
    account = gs.empty_account()
    account['sources'][src_hash] = dict(
        parser_version=gi.PARSER_VERSION,
        activity_count=1,
        dependency_digests=[dep_hash],
        orphan_files=[],
    )
    account['activities'][act_id] = dict(
        versions=[dict(raw_sha256=raw_hash, raw_record=raw_gemini)],
        preferred_version=raw_hash,
        source_occurrences=[dict(json_sha256=src_hash, index=0)],
        attachment_relation_ids=[],
        identity_state='established',
        conflict_candidates=[],
    )
    gs.index(account)
    rid = account['activities'][act_id]['attachment_relation_ids'][0]
    account['attachments'][rid].update(
        status='resolved',
        resolution=dict(
            entity='diagram.png',
            display_name='diagram.png',
            format='png',
            mime='image/png',
            sha256=png_sha,
            bytes=len(LARGE_PNG),
            data_b64=b64_png,
            method='exact',
            source_sha256=src_hash,
            saved=gf.saved_name(gemini_aid, act_id, 'diagram.png', png_sha, 'png'),
        ),
    )
    gs.index(account)
    gemini_convs = gs.projection(account, gemini_aid, [], version=2)

    claude_conv = dict(
        source='claude',
        uuid='claude-conv-1',
        name='Claude with PDF and shared PNG',
        summary='',
        created_at='2026-02-02T10:00:00.000Z',
        updated_at='2026-02-02T10:00:00.000Z',
        messages=[dict(
            sender='human',
            created_at='2026-02-02T10:00:00.000Z',
            blocks=[
                dict(t='text', text='Check these files'),
                dict(t='file', asset_id='c-pdf', name='report.pdf', data_b64=b64_pdf, saved='old-claude-pdf.pdf', claude_reference=dict(kind='document', id='c-pdf')),
                dict(t='file', asset_id='c-png', name='shared.png', data_b64=b64_png, saved='old-claude-png.png', claude_reference=dict(kind='image', id='c-png')),
            ],
            atts=[],
        )],
    )
    grok_conv = dict(
        source='grok',
        uuid='grok-conv-1',
        name='Grok with identical PNG',
        summary='',
        created_at='2026-02-03T10:00:00.000Z',
        updated_at='2026-02-03T10:00:00.000Z',
        messages=[dict(
            sender='human',
            created_at='2026-02-03T10:00:00.000Z',
            blocks=[
                dict(t='text', text='Same image'),
                dict(t='file', asset_id='g-png', name='shared.png', data_b64=b64_png, saved='old-grok-png.png'),
            ],
            atts=[],
        )],
    )

    payload = dict(
        schema_version=3,
        conversations=[grok_conv, claude_conv] + gemini_convs,
        catalog=dict(
            accounts=[dict(id=gemini_aid, source='gemini', label='Main Gemini')],
            projects=[],
            memories=[],
            links={},
        ),
        provider_data=dict(gemini=dict(format_version=1, accounts={gemini_aid: account})),
    )
    return json.dumps(payload, ensure_ascii=False, indent=1).encode('utf-8'), gemini_aid


class SlimMigration170Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.disk = self.root / 'library' / 'data.json'
        self.attach_dir = self.root / 'library' / 'attachments'
        self.disk.parent.mkdir(parents=True, exist_ok=True)

    def test_legacy_163_schema3_vault_loads_readonly_then_migrates_losslessly_and_shrinks(self):
        legacy_bytes, gemini_aid = _legacy_163_vault_bytes()
        self.disk.write_bytes(legacy_bytes)
        legacy_digest = hashlib.sha256(legacy_bytes).hexdigest()

        # 1. Read-only load performs zero disk writes and exports intact attachments.
        loaded = core.load_library(self.disk)
        self.assertEqual(self.disk.read_bytes(), legacy_bytes)
        self.assertFalse(self.attach_dir.exists())
        self.assertEqual(len(loaded), 3)
        pre_files, _ = obsidian_export.plan(loaded)
        pre_binaries = sorted(v for v in pre_files.values() if isinstance(v, bytes))
        self.assertEqual(pre_binaries, sorted([LARGE_PDF, LARGE_PNG, LARGE_PNG, LARGE_PNG]))

        # 2. Saving migrates to compact schema 2, externalizes data_b64, strips provider_data, and saves protected pre-migration backup.
        self.assertTrue(core.save_library(loaded, self.disk, reason='other'))
        migrated_bytes = self.disk.read_bytes()
        self.assertNotIn(b'data_b64', migrated_bytes)
        self.assertNotIn(b'provider_data', migrated_bytes)
        self.assertLess(len(migrated_bytes), len(legacy_bytes) * 0.15)  # >85% reduction on binary-heavy vault

        migrated_doc = json.loads(migrated_bytes.decode('utf-8'))
        self.assertEqual(migrated_doc['schema_version'], 2)
        self.assertNotIn('provider_data', migrated_doc)
        # Compact JSON: no pretty-print newlines.
        self.assertNotIn(b'\n ', migrated_bytes)

        # Protected pre-migration .json.gz backup preserves exact legacy 1.6.3 bytes.
        gz_path = self.disk.parent / 'backups' / ('data-' + legacy_digest + '.json.gz')
        self.assertTrue(gz_path.is_file())
        self.assertEqual(gzip.decompress(gz_path.read_bytes()), legacy_bytes)
        state = backup_manager._load(self.disk)
        self.assertIn(legacy_digest, state['upgrades'])
        self.assertIn(legacy_digest, state['protected'])

        # 3. Content-addressed attachments deduplicate identical PNG between Claude & Grok.
        written_files = sorted(p.name for p in self.attach_dir.iterdir() if p.is_file())
        blob_pngs = [name for name in written_files if name.startswith('blob-') and name.endswith('shared.png')]
        self.assertEqual(len(blob_pngs), 1)

        # 4. Reloaded slim vault exports byte-identical attachments to Obsidian.
        reloaded = core.load_library(self.disk)
        self.assertEqual(reloaded.schema_version, 2)
        self.assertEqual(reloaded.provider_data, {})
        post_files, _ = obsidian_export.plan(reloaded)
        post_binaries = sorted(v for v in post_files.values() if isinstance(v, bytes))
        self.assertEqual(post_binaries, pre_binaries)

        # 5. Pure account rename on migrated schema-2 vault does NOT create a redundant full-library backup snapshot.
        before_backups = sorted(p.name for p in (self.disk.parent / 'backups').iterdir())
        renamed = catalog.rename_account(reloaded, gemini_aid, 'Renamed Gemini')
        self.assertTrue(core.save_library(renamed, self.disk, reason='account_change'))
        after_backups = sorted(p.name for p in (self.disk.parent / 'backups').iterdir())
        self.assertEqual(after_backups, before_backups)
        self.assertEqual(catalog.account(core.load_library(self.disk), gemini_aid)['label'], 'Renamed Gemini')

    def test_legacy_schema1_account_creation_still_creates_pre_upgrade_backup(self):
        legacy = json.dumps(dict(schema_version=1, conversations=[dict(uuid='c1', source='claude', name='One', messages=[])])).encode('utf-8')
        self.disk.write_bytes(legacy)
        lib = core.load_library(self.disk)
        upgraded, _ = catalog.create_account(lib, 'claude', 'Work')
        self.assertTrue(core.save_library(upgraded, self.disk, reason='account_change'))
        digest = hashlib.sha256(legacy).hexdigest()
        gz_path = self.disk.parent / 'backups' / ('data-' + digest + '.json.gz')
        self.assertTrue(gz_path.is_file())
        self.assertEqual(gzip.decompress(gz_path.read_bytes()), legacy)

    def test_externalized_blocks_readable_via_file_bytes_and_digest(self):
        b64 = base64.b64encode(LARGE_PNG).decode('ascii')
        conv = dict(
            source='claude',
            uuid='c-ext',
            name='Ext',
            created_at='2026-02-04T00:00:00Z',
            updated_at='2026-02-04T00:00:00Z',
            messages=[dict(sender='human', created_at='2026-02-04T00:00:00Z', blocks=[
                dict(t='file', asset_id='a1', name='img.png', data_b64=b64, claude_reference=dict(kind='image', id='a1'))
            ])],
        )
        lib = core.Archive([conv], attachments_dir=self.attach_dir)
        core.save_library(lib, self.disk)
        loaded = core.load_library(self.disk)
        blk = loaded[0]['messages'][0]['blocks'][0]
        self.assertNotIn('data_b64', blk)
        self.assertEqual(blk['sha256'], hashlib.sha256(LARGE_PNG).hexdigest())
        self.assertEqual(blk['bytes'], len(LARGE_PNG))
        self.assertEqual(grok_import.file_bytes(blk, loaded.attachments_dir), LARGE_PNG)
        self.assertEqual(grok_import.file_digest(blk, loaded.attachments_dir), blk['sha256'])


if __name__ == '__main__':
    unittest.main()

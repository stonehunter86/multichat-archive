"""Synthetic duplicate export copies, asset differences and transaction guards."""
import base64
import copy
import json
import unittest
import zipfile
from unittest.mock import patch

import test_import as fixtures
import test_import_targets as targets_fixture
import core
import import_engine
import import_plan


class DuplicateBackupTests(unittest.TestCase):
    setUp = targets_fixture.ImportTargetTests.setUp

    def pair(self, record=None, third=False):
        record = record or fixtures.claude()
        loose = self.src / 'conversations-000'
        packed = self.src / '归档'
        loose.mkdir()
        packed.mkdir()
        (loose / 'conversations.json').write_text(json.dumps([record]), encoding='utf-8')
        with zipfile.ZipFile(packed / 'conversations-000.zip', 'w') as archive:
            archive.writestr('conversations.json', json.dumps([record]))
        if third:
            extra = self.src / 'copy'
            extra.mkdir()
            (extra / 'conversations.json').write_bytes((loose / 'conversations.json').read_bytes())
        return loose, packed

    def choices(self, plan, label='1'):
        return [dict(key=row['key'], new_label=label) for row in plan['folders']]

    def image_pair(self):
        record = fixtures.claude()
        record['chat_messages'][0]['content'] = [dict(
            type='image', file_uuid='SYNTHETIC_IMAGE', source=None, flags=None,
            start_timestamp=None, stop_timestamp=None)]
        return self.pair(record)

    def test_identical_zip_and_loose_have_one_choice_commit_and_reimport(self):
        self.pair()
        before = {str(p.relative_to(self.src)): p.read_bytes() for p in self.src.rglob('*') if p.is_file()}
        plan = self.api.scan_import()
        self.assertEqual(len(plan['folders']), 1, plan)
        self.assertEqual(len(plan['folders'][0]['duplicate_names']), 1)
        self.assertNotIn('PRIVATE_SENTINEL', json.dumps(plan))
        self.assertFalse(self.disk.exists())
        result = self.api.commit_import_plan(plan['token'], self.choices(plan))
        self.assertNotIn('error_code', result, result)
        self.assertEqual((result['added'], result['duplicate_backups']), (1, 1))
        library = core.load_library(self.disk)
        self.assertEqual((len(library), len(library.catalog['accounts'])), (1, 1))
        aid = library.catalog['accounts'][0]['id']
        result = self.api.scan_import(dict(source='claude', account_id=aid))
        self.assertEqual((result['added'], result['duplicate_backups']), (0, 1))
        self.assertEqual(before, {str(p.relative_to(self.src)): p.read_bytes() for p in self.src.rglob('*') if p.is_file()})

    def test_three_copies_one_choice_cancel_writes_no_archive(self):
        self.pair(third=True)
        plan = self.api.scan_import()
        self.assertEqual(len(plan['folders']), 1)
        self.assertEqual(len(plan['folders'][0]['duplicate_names']), 2)
        self.assertTrue(self.api.cancel_import_plan(plan['token'])['cancelled'])
        self.assertFalse(self.disk.exists())

    def test_discarded_copy_changed_in_account_dialog_is_rejected(self):
        self.pair()
        plan = self.api.scan_import()
        representative = self.api._import_plan['rows'][0]['folder']
        alias = next(p for p in self.src.iterdir() if p != representative)
        next(p for p in alias.iterdir() if p.is_file()).write_bytes(b'changed')
        result = self.api.commit_import_plan(plan['token'], self.choices(plan))
        self.assertIn('SOURCE_CHANGED', result['detail'])
        self.assertFalse(self.disk.exists())

    def test_discarded_copy_changed_during_merge_is_rejected(self):
        self.pair()
        plan = self.api.scan_import()
        representative = self.api._import_plan['rows'][0]['folder']
        alias = next(p for p in self.src.iterdir() if p != representative)
        load = import_engine.load_conversations

        def mutate(*args, **kwargs):
            rows = load(*args, **kwargs)
            next(p for p in alias.iterdir() if p.is_file()).write_bytes(b'changed during merge')
            return rows

        with patch.object(import_engine, 'load_conversations', side_effect=mutate):
            result = self.api.commit_import_plan(plan['token'], self.choices(plan))
        self.assertIn('SOURCE_CHANGED', result['detail'])
        self.assertFalse(self.disk.exists())

    def test_same_uuid_different_text_remains_separate(self):
        loose, _ = self.pair()
        record = fixtures.claude()
        record['chat_messages'][0]['content'][0]['text'] = 'different text'
        (loose / 'conversations.json').write_text(json.dumps([record]))
        plan = self.api.scan_import()
        self.assertEqual(len(plan['folders']), 2)
        self.assertTrue(all(not r.get('duplicate_names') for r in plan['folders']))

        self.assertTrue(all(r['different_copy'] for r in plan['folders']))

    def test_different_original_account_metadata_is_not_collapsed(self):
        loose, _ = self.pair()
        record = fixtures.claude()
        record['account']['id'] = 'OTHER_SYNTHETIC_ACCOUNT'
        (loose / 'conversations.json').write_text(json.dumps([record]))
        plan = self.api.scan_import()
        self.assertEqual(len(plan['folders']), 2)
        self.assertNotIn('OTHER_SYNTHETIC_ACCOUNT', json.dumps(plan))

    def test_identical_recovered_images_group_across_zip_and_directory(self):
        loose, packed = self.image_pair()
        png = b'\x89PNG\r\n\x1a\nsynthetic'
        (loose / 'SYNTHETIC_IMAGE.png').write_bytes(png)
        with zipfile.ZipFile(packed / 'conversations-000.zip', 'a') as archive:
            archive.writestr('SYNTHETIC_IMAGE.png', png)
        plan = self.api.scan_import()
        self.assertEqual(len(plan['folders']), 1, plan)
        result = self.api.commit_import_plan(plan['token'], self.choices(plan))
        self.assertNotIn('error_code', result, result)
        lib = core.load_library(self.disk)
        block = lib[0]['messages'][0]['blocks'][0]
        import grok_import
        self.assertNotIn('data_b64', block)
        self.assertEqual(grok_import.file_bytes(block, lib.attachments_dir), png)

    def test_missing_image_copy_not_collapsed_and_available_bytes_preserved(self):
        loose, _ = self.image_pair()
        png = b'\x89PNG\r\n\x1a\nsynthetic'
        (loose / 'SYNTHETIC_IMAGE.png').write_bytes(png)
        plan = self.api.scan_import()
        self.assertEqual(len(plan['folders']), 2)
        self.assertTrue(all(r['different_copy'] for r in plan['folders']))
        result = self.api.commit_import_plan(plan['token'], self.choices(plan), True)
        self.assertNotIn('error_code', result, result)
        lib = core.load_library(self.disk)
        block = lib[0]['messages'][0]['blocks'][0]
        import grok_import
        self.assertNotIn('data_b64', block)
        self.assertEqual(grok_import.file_bytes(block, lib.attachments_dir), png)

    def test_conflicting_images_remain_separate_and_same_target_rejects_atomically(self):
        loose, packed = self.image_pair()
        (loose / 'SYNTHETIC_IMAGE.png').write_bytes(b'\x89PNG\r\n\x1a\nfirst')
        with zipfile.ZipFile(packed / 'conversations-000.zip', 'a') as archive:
            archive.writestr('SYNTHETIC_IMAGE.png', b'\x89PNG\r\n\x1a\nsecond')
        plan = self.api.scan_import()
        self.assertEqual(len(plan['folders']), 2)
        self.assertTrue(all(r['different_copy'] for r in plan['folders']))
        result = self.api.commit_import_plan(plan['token'], self.choices(plan), True)
        self.assertIn('error_code', result, result)
        self.assertFalse(self.disk.exists())
        self.assertFalse(list(self.disk.parent.glob('attachments/**/*.*')))

    def test_supplement_difference_not_discarded(self):
        loose, _ = self.pair()
        memory = dict(conversations_memory='Synthetic memory')
        (loose / 'memories.json').write_text(json.dumps(memory))
        plan = self.api.scan_import()
        self.assertEqual(len(plan['folders']), 2, plan)
        self.assertTrue(all(r['different_copy'] for r in plan['folders']))
        result = self.api.commit_import_plan(plan['token'], self.choices(plan), True)
        self.assertNotIn('error_code', result, result)
        self.assertEqual(len(core.load_library(self.disk).catalog['memories']), 1)

    def test_record_order_does_not_make_two_export_identities(self):
        loose, packed = self.pair()
        records = [fixtures.claude(uid='one'), fixtures.claude(uid='two')]
        (loose / 'conversations.json').write_text(json.dumps(records))
        with zipfile.ZipFile(packed / 'conversations-000.zip', 'w') as archive:
            archive.writestr('conversations.json', json.dumps(list(reversed(records))))
        self.assertEqual(len(self.api.scan_import()['folders']), 1)

    def test_pending_download_does_not_preemptively_group_complete_copies(self):
        self.pair()
        pending = self.src / 'pending'
        pending.mkdir()
        helper = fixtures.ImportTests()
        helper.root, helper.src = self.root, pending
        helper.manifest()
        plan = self.api.scan_import()
        self.assertEqual(len(plan['folders']), 3, plan)
        self.assertTrue(all(not r.get('duplicate_names') for r in plan['folders']))


    def test_identical_project_and_memory_content_group_across_representations(self):
        loose, packed = self.pair()
        project = dict(uuid='project-one', name='Synthetic project', description='',
                       prompt_template='', created_at='', updated_at='', docs=[])
        memory = dict(conversations_memory='Synthetic memory')
        (loose/'projects.json').write_text(json.dumps([project]))
        (loose/'memories.json').write_text(json.dumps(memory))
        with zipfile.ZipFile(packed/'projects-000.zip','w') as archive:
            archive.writestr('projects/one.json',json.dumps(project))
        with zipfile.ZipFile(packed/'memories-000.zip','w') as archive:
            archive.writestr('memories/one.json',json.dumps(memory))
        plan = self.api.scan_import()
        self.assertEqual(len(plan['folders']),1,plan)
        result = self.api.commit_import_plan(plan['token'],self.choices(plan))
        self.assertNotIn('error_code',result,result)
        library = core.load_library(self.disk)
        self.assertEqual((len(library.catalog['projects']),len(library.catalog['memories'])),(1,1))

    def test_unknown_block_in_other_copy_cannot_be_hidden_by_deduplication(self):
        loose, _ = self.pair()
        record = fixtures.claude(block='unknown-synthetic')
        (loose/'conversations.json').write_text(json.dumps([record]))
        self.assertIn('error_code',self.api.scan_import())
        self.assertFalse(self.disk.exists())

    def test_second_identity_read_does_not_report_original_rows_twice(self):
        self.pair()
        snapshot=import_engine.builtin_snapshot()
        observer=core._reports.Collector(snapshot,is_fixture=True)
        with core._reports.bind(observer):
            rows=import_plan.inspect(list(self.src.iterdir()),[],snapshot)
        self.assertEqual(len(rows),1)
        self.assertEqual(observer.counts['conversations'],2)

    def test_same_size_extensionless_attachment_change_in_discarded_copy_rejected(self):
        loose, packed = self.image_pair()
        data=b'first-synthetic-bytes'
        (loose/'SYNTHETIC_IMAGE').write_bytes(data)
        (packed/'SYNTHETIC_IMAGE').write_bytes(data)
        plan=self.api.scan_import()
        self.assertEqual(len(plan['folders']),1)
        representative=self.api._import_plan['rows'][0]['folder']
        alias=next(p for p in self.src.iterdir() if p!=representative)
        (alias/'SYNTHETIC_IMAGE').write_bytes(b'other-synthetic-bytes')
        result=self.api.commit_import_plan(plan['token'],self.choices(plan))
        self.assertIn('SOURCE_CHANGED',result['detail'])
        self.assertFalse(self.disk.exists())

    def test_copy_recheck_does_not_inflate_diagnostic_counts(self):
        self.pair()
        snapshot=import_engine.builtin_snapshot()
        rows=import_plan.inspect(list(self.src.iterdir()),[],snapshot)
        observer=core._reports.Collector(snapshot,is_fixture=True)
        with core._reports.bind(observer):
            import_plan.verify_copies(rows,snapshot)
        self.assertIsNone(observer.counts['conversations'])


if __name__ == '__main__':
    unittest.main()

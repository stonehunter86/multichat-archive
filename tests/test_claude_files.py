"""Report-driven Claude references; synthetic inputs and isolated vaults only."""
import copy
import json
import unittest
import zipfile
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import test_import as fixture
import core
import claude_files
import grok_import
import obsidian_export

PNG = b'\x89PNG\r\n\x1a\nsynthetic image\x00\xff'
PDF = b'%PDF-1.7\nsynthetic document\x00\xff'


def reference(kind='image', uid='PRIVATE_FILE', **extra):
    result = dict(type=kind, file_uuid=uid, flags=None, start_timestamp=None, stop_timestamp=None)
    if kind == 'image': result['source'] = None
    result.update(extra)
    return result


class ClaudeFileTests(unittest.TestCase):
    setUp = fixture.ImportTests.setUp
    json_file = fixture.ImportTests.json_file
    zip_file = fixture.ImportTests.zip_file
    manifest = fixture.ImportTests.manifest
    load = fixture.ImportTests.load
    api = fixture.ImportTests.api
    snapshot = fixture.ImportTests.snapshot
    assert_only_failure_record = fixture.ImportTests.assert_only_failure_record

    def package(self, content=None):
        row = fixture.claude()
        row['chat_messages'][0]['attachments'] = []
        row['chat_messages'][0]['content'] = content if content is not None else [
            dict(type='text', text='PRIVATE_BODY'), reference(),
            reference('document', 'PRIVATE_DOCUMENT', title='PRIVATE_TITLE.pdf'),
            reference('document', 'PRIVATE_MISSING')]
        self.json_file('conversations.json', [row])
        return row

    def file_blocks(self, rows):
        return [block for row in rows for block in claude_files.blocks(row)]

    def test_report_replay_31_images_two_documents_preserves_order_and_every_reference(self):
        refs = [reference(uid='PRIVATE_IMG_'+str(i)) for i in range(31)] + [
            reference('document', 'PRIVATE_DOC_1'), reference('document', 'PRIVATE_DOC_2', title='PRIVATE_TITLE')]
        self.package([dict(type='text', text='before'), *refs, dict(type='text', text='after')])
        before = self.snapshot(); rows, stats = self.load(); blocks = self.file_blocks(rows)
        self.assertEqual(core.unknown_blocks(stats), {})
        self.assertEqual(stats['claude.file_refs'], 33)
        self.assertEqual(stats['claude.assets.missing'], 33)
        self.assertEqual([b['claude_reference'] for b in blocks], refs)
        self.assertEqual([rows[0]['messages'][0]['blocks'][i]['text'] for i in (0,-1)], ['before','after'])
        self.assertEqual(before, self.snapshot())

    def test_extra_fields_nonnull_values_unsafe_ids_and_incomplete_shapes_remain_unknown(self):
        variants = [dict(type='image'), reference(source={}), reference(flags=[]),
            reference(start_timestamp=1), reference(stop_timestamp='PRIVATE'), reference(extra='PRIVATE'),
            reference(uid='../PRIVATE'), reference(uid=''), reference(uid=None),
            reference('document', title=None), reference('document', source=None)]
        for ref in variants:
            with self.subTest(ref=ref):
                self.package([ref]); _, stats = self.load()
                self.assertEqual(sum(core.unknown_blocks(stats).values()), 1)
        # Unknown main-chain content blocks all attachment reads and all archive writes.
        self.package([reference(), reference(extra='PRIVATE')]); asset=self.src/'PRIVATE_FILE.png';asset.write_bytes(PNG)
        opened=[]; original=Path.open
        def record(path,*args,**kwargs): opened.append(path);return original(path,*args,**kwargs)
        with patch.object(Path,'open',record): self.load()
        self.assertNotIn(asset,opened)
        api,calls=self.api();before=self.snapshot();result=api.scan_and_merge()
        self.assertEqual(result['error_code'],'unknownBlocks');self.assertEqual(calls,[])
        self.assert_only_failure_record(before)

    def test_local_bytes_exact_id_not_title_and_missing_export_notes(self):
        self.package();(self.src/'files').mkdir()
        (self.src/'files/PRIVATE_FILE.png').write_bytes(PNG)
        (self.src/'PRIVATE_DOCUMENT').write_bytes(PDF)
        # A title and an unrelated filename never manufacture a UUID association.
        (self.src/'PRIVATE_TITLE.pdf').write_bytes(b'not matched by title')
        before=self.snapshot();rows,stats=self.load();blocks=self.file_blocks(rows)
        self.assertEqual([grok_import.file_bytes(b) for b in blocks],[PNG,PDF,None])
        self.assertEqual((stats['claude.assets.recovered'],stats['claude.assets.missing']),(2,1))
        for flat in (False,True):
            files,counts=obsidian_export.plan(rows,flat=flat)
            self.assertEqual(counts['attachments'],2)
            self.assertEqual(sorted(v for v in files.values() if isinstance(v,bytes)),sorted([PNG,PDF]))
            text='\n'.join(v for v in files.values() if isinstance(v,str))
            self.assertIn('引用信息已保留',text)
            for uid in ('PRIVATE_FILE','PRIVATE_DOCUMENT','PRIVATE_MISSING'):self.assertIn(uid,text)
            self.assertIn('PRIVATE_TITLE.pdf',text)
        self.assertEqual(before,self.snapshot())

    def test_title_is_preserved_but_does_not_grant_executable_suffix(self):
        self.package([reference('document','PRIVATE_FILE',title='../PRIVATE.exe')])
        (self.src/'PRIVATE_FILE').write_bytes(b'MZsynthetic')
        rows,_=self.load();block=self.file_blocks(rows)[0]
        self.assertTrue(block['name'].endswith('.bin'))
        self.assertEqual(block['claude_reference']['title'],'../PRIVATE.exe')
        writes=core.annotate_attachments(rows)
        self.assertEqual(list(writes.values()),[b'MZsynthetic'])
        self.assertTrue(all(Path(name).name==name and name.endswith('.bin') for name in writes))
        files,_=obsidian_export.plan(rows)
        self.assertTrue(all('..' not in path.parts and not path.is_absolute() for path in files))
        self.package([reference('document','PRIVATE_FILE',title='x'*46+'.exe')])
        rows,_=self.load();writes=core.annotate_attachments(rows)
        self.assertTrue(all(name.endswith('.bin') for name in writes))

    def test_selected_and_manifest_declared_zip_assets_only(self):
        row=self.package();(self.src/'conversations.json').unlink()
        self.zip_file(data=[row])
        with zipfile.ZipFile(self.src/'conversations-000.zip','a') as archive:
            archive.writestr('files/PRIVATE_FILE.png',PNG)
        with zipfile.ZipFile(self.src/'attachments-000.zip','w') as archive:
            archive.writestr('PRIVATE_DOCUMENT.pdf',PDF)
        # Broken unrelated archive is deliberately never opened by asset recovery.
        (self.src/'unrelated.zip').write_bytes(b'not a zip')
        self.manifest(('conversations-000.zip','attachments-000.zip'))
        rows,_=self.load()
        self.assertEqual([grok_import.file_bytes(b) for b in self.file_blocks(rows)],[PNG,PDF,None])
        # Without a declaration the supplementary ZIP does not supply bytes.
        (self.src/'manifest-synthetic.json').unlink();rows,_=self.load()
        self.assertEqual([grok_import.file_bytes(b) for b in self.file_blocks(rows)],[PNG,None,None])

    def test_conflicting_duplicates_fail_and_identical_copies_are_readonly(self):
        self.package();(self.src/'PRIVATE_FILE.png').write_bytes(PNG)
        (self.src/'copies').mkdir();other=self.src/'copies/PRIVATE_FILE.bin';other.write_bytes(PNG)
        before=self.snapshot();_,stats=self.load();self.assertEqual(stats['claude.assets.duplicate'],1)
        self.assertEqual(before,self.snapshot());other.write_bytes(PNG+b'different')
        with self.assertRaises(core.BackupValidationError) as cm:self.load()
        self.assertEqual(cm.exception.report_code,'AMBIGUOUS_FORMAT')

    def test_size_total_entry_and_depth_limits(self):
        self.package();(self.src/'PRIVATE_FILE.png').write_bytes(PNG)
        for field,value in (('MAX_FILE',4),('MAX_BYTES',4),('MAX_ENTRIES',1)):
            with self.subTest(field=field),patch.object(claude_files,field,value):
                with self.assertRaises(core.BackupValidationError) as cm:self.load()
                self.assertEqual(cm.exception.report_code,'RESOURCE_LIMIT')
        (self.src/'PRIVATE_FILE.png').unlink();deep=self.src/'a/b/c/d';deep.mkdir(parents=True)
        (deep/'PRIVATE_FILE.png').write_bytes(PNG)
        rows,stats=self.load();self.assertIsNone(grok_import.file_bytes(self.file_blocks(rows)[0]))
        self.assertEqual(stats['claude.assets.uninspected'],1)

    def test_private_directories_and_linked_inputs_do_not_supply_assets(self):
        self.package();private=self.src/'users';private.mkdir();(private/'PRIVATE_FILE.png').write_bytes(PNG)
        rows,_=self.load();self.assertIsNone(grok_import.file_bytes(self.file_blocks(rows)[0]))
        original=Path.is_symlink
        with patch.object(Path,'is_symlink',lambda path: path==private or original(path)):
            with self.assertRaises(core.BackupValidationError):self.load()

    def test_zip_traversal_link_and_size_are_rejected_before_writes(self):
        row=self.package();(self.src/'conversations.json').unlink()
        for member,linked in (('../PRIVATE_FILE.png',False),('PRIVATE_FILE.png',True),('PRIVATE_FILE.png',False)):
            with self.subTest(member=member,linked=linked):
                self.zip_file(data=[row])
                with zipfile.ZipFile(self.src/'conversations-000.zip','a') as archive:
                    info=zipfile.ZipInfo(member)
                    if linked:info.create_system=3;info.external_attr=0o120777<<16
                    archive.writestr(info,PNG)
                with patch.object(claude_files,'MAX_FILE',4 if not linked and member[0]!='.' else claude_files.MAX_FILE):
                    with self.assertRaises(core.BackupValidationError):self.load()

    def test_api_read_reload_reimport_and_diagnostic_privacy(self):
        self.package();(self.src/'PRIVATE_FILE.png').write_bytes(PNG)
        (self.src/'PRIVATE_DOCUMENT').write_bytes(PDF)
        api,_=self.api();result=api.scan_and_merge();self.assertNotIn('error_code',result,result)
        disk=self.root/'vault/data.json';stored=core.load_library(disk)
        detail=api.get_conversation(core.conversation_id(stored[0]))
        self.assertNotIn('data_b64',json.dumps(detail))
        for block in self.file_blocks([detail])[:2]:
            self.assertEqual((self.root/'vault/md/attachments'/block['saved']).read_bytes(),PNG if block['asset_id']=='PRIVATE_FILE' else PDF)
        self.assertEqual(api.read_attachment(self.file_blocks([detail])[0]['saved'])['kind'],'image')
        self.assertEqual(api.read_attachment(self.file_blocks([detail])[1]['saved'])['kind'],'binary')
        before=disk.read_bytes();api2,_=self.api()
        self.assertEqual(api2.scan_and_merge()['skipped'],1);self.assertEqual(disk.read_bytes(),before)
        # Removing incoming originals must not remove already archived bytes.
        (self.src/'PRIVATE_FILE.png').unlink();(self.src/'PRIVATE_DOCUMENT').unlink()
        self.assertEqual(api2.scan_and_merge()['skipped'],1);self.assertEqual(disk.read_bytes(),before)
        report=api2.get_diagnostic_report()['markdown'];self.assertNotIn('PRIVATE',report)

    def test_equal_revision_enriches_only_same_body_and_later_missing_keeps_bytes(self):
        self.package();old,_=self.load();(self.src/'PRIVATE_FILE.png').write_bytes(PNG);new,_=self.load()
        merged,stats=core.merge_into_library(new,old);self.assertEqual(stats['updated'],1)
        changed=copy.deepcopy(old);changed[0]['messages'][0]['blocks'][0]['text']='different body'
        _,stats=core.merge_into_library(copy.deepcopy(new),changed);self.assertEqual(stats['skipped'],1)
        (self.src/'PRIVATE_FILE.png').unlink();later,_=self.load();later[0]['updated_at']='2026-01-02T00:00:00Z'
        kept,stats=core.merge_into_library(later,merged);self.assertEqual(stats['updated'],1)
        self.assertEqual(grok_import.file_bytes(self.file_blocks(kept)[0]),PNG)
        (self.src/'PRIVATE_FILE.png').write_bytes(PNG+b'conflict');conflict,_=self.load()
        with self.assertRaises(core.BackupValidationError):core.merge_into_library(conflict,kept)

    def test_accounts_with_same_conversation_and_file_uuid_cannot_borrow_bytes(self):
        self.package();missing,_=self.load();(self.src/'PRIVATE_FILE.png').write_bytes(PNG);available,_=self.load()
        available[0]['account_id']='one';missing[0]['account_id']='two'
        merged,stats=core.merge_into_library(missing,available);self.assertEqual(stats['added'],1)
        other=next(c for c in merged if c['account_id']=='two')
        self.assertIsNone(grok_import.file_bytes(next(claude_files.blocks(other))))

    def test_attachment_changed_after_account_plan_blocks_commit(self):
        self.package();asset=self.src/'PRIVATE_FILE.png';asset.write_bytes(PNG)
        api,calls=self.api();plan=api.scan_import();self.assertTrue(plan['needs_accounts'])
        asset.write_bytes(PNG+b'changed')
        result=api.commit_import_plan(plan['token'],[dict(key='0',new_label='1')])
        self.assertIn('SOURCE_CHANGED',result.get('detail',''))
        self.assertFalse((self.root/'vault/data.json').exists());self.assertEqual(calls,[])

    def test_conflicting_reimport_keeps_existing_archive_and_attachment_bytes(self):
        self.package();asset=self.src/'PRIVATE_FILE.png';asset.write_bytes(PNG)
        api,_=self.api();self.assertNotIn('error_code',api.scan_and_merge())
        disk=self.root/'vault/data.json';before=disk.read_bytes()
        saved=list((self.root/'vault/md/attachments').iterdir());original={p:p.read_bytes() for p in saved}
        asset.write_bytes(PNG+b'conflicting');result=api.scan_and_merge()
        self.assertIn('error_code',result);self.assertEqual(disk.read_bytes(),before)
        self.assertEqual(original,{p:p.read_bytes() for p in saved})


if __name__ == '__main__': unittest.main()

"""Report-driven discovery and replay; all input values are synthetic."""
import copy
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import zipfile

import test_import as fixture
import diagnostic_reports as reports
import diagnostic_scan as scan
import import_engine


class DiscoveryTests(unittest.TestCase):
    setUp = fixture.ImportTests.setUp
    json_file = fixture.ImportTests.json_file
    api = fixture.ImportTests.api

    def examine(self, baseline=None):
        result=scan.examine([self.src],import_engine.builtin_snapshot(),baseline)
        reports.audit_structure(result)
        return result

    def unknown_layout(self):
        self.json_file('manifest.json',dict(export_format_version=1))
        self.json_file('index.json',['PRIVATE_FILENAME'])
        self.json_file('user.json',dict(email='PRIVATE_EMAIL',password='PRIVATE_PASSWORD'))
        for index in range(26):
            self.json_file('data/PRIVATE_NAME_'+str(index)+'.json',dict(id='PRIVATE_CHAT_'+str(index),
                title='PRIVATE_TITLE',pinned=False,current_message_id=2,
                inserted_at='PRIVATE_TIME',updated_at='PRIVATE_TIME',messages=[
                    dict(id=1,parent_id=None,role='user',content='PRIVATE_BODY'),
                    dict(id=2,parent_id=1,role='assistant',content='PRIVATE_BODY')]))

    def test_early_rejection_discovers_26_nested_records_without_private_values(self):
        self.unknown_layout()
        api,_=self.api();result=api.scan_and_merge()
        self.assertEqual(result['error_code'],'invalidBackup')
        preview=api.get_diagnostic_report();structure=preview['report']['structure']
        self.assertEqual(structure['scan_format'],4)
        self.assertEqual(len([r for r in structure['files'] if r['role']=='candidate']),27)
        self.assertEqual(len([r for r in structure['details']['input_schemas'] if r['json_type']=='object']),27)
        self.assertIn('MANIFEST_FILE_LIST_ABSENT',structure['details']['reasons'])
        self.assertEqual(structure['status'],'partial')
        self.assertNotIn('PRIVATE',preview['markdown'])
        self.assertEqual(preview['report']['import_report']['transaction']['master'],'unchanged')
        self.assertEqual(reports.render(reports.parse(preview['markdown'].encode())),preview['markdown'].encode())

    def test_controls_and_anonymous_numeric_relationships_can_replay_failure(self):
        self.unknown_layout();result=self.examine();evidence=result['details']
        self.assertEqual(evidence['controls'][0]['value'],1)
        nested=[s for s in evidence['input_schemas'] if any(f['name']=='messages' for f in s['fields'])]
        refs=[r for r in evidence['references'] if r['input']==nested[0]['input']]
        root=next(r for r in refs if r['field']=='current_message_id')
        nodes={r['object'] for r in refs if r['path']=='$.messages[]'}
        messages=[]
        for obj in sorted(nodes):
            rows=[r for r in refs if r['object']==obj]
            messages.append(dict(id=next(r['target'] for r in rows if r['field']=='id'),
                parent_id=next(r['target'] for r in rows if r['field']=='parent_id'),role=rows[0]['role'],content='synthetic'))
        self.assertEqual(messages[1]['parent_id'],messages[0]['id'])
        self.assertEqual(root['target'],messages[1]['id'])
        # Recreate the failing manifest solely from the exported whitelist control.
        self.json_file('manifest.json',{evidence['controls'][0]['field']:evidence['controls'][0]['value']})
        from collections import Counter
        with self.assertRaisesRegex(Exception,'Unsupported or ambiguous manifest file list'):
            import_engine.load_conversations(self.src,Counter(),snapshot=import_engine.builtin_snapshot())

    def test_image_document_types_keep_exact_field_combinations_and_file_links(self):
        row=fixture.claude()
        base=dict(flags=None,start_timestamp=None,stop_timestamp=None)
        row['chat_messages'][0]['content']=[dict(base,type='image',file_uuid='PRIVATE_FILE',source=None) for _ in range(31)]
        row['chat_messages'][0]['content'] += [dict(base,type='document',file_uuid='PRIVATE_FILE'),
            dict(base,type='document',file_uuid='PRIVATE_FILE',title='PRIVATE_TITLE')]
        self.json_file('conversations.json',[row])
        structure=self.examine();types=structure['details']['typed_objects']
        self.assertEqual(sorted((r['name'],r['occurrences']) for r in types),[('document',1),('document',1),('image',31)])
        image=next(r for r in types if r['name']=='image')
        self.assertEqual({f['name']:f['json_type'] for f in image['fields']}['source'],'null')
        ref_sum={r['field']:r for r in structure['details']['reference_summary']}
        self.assertEqual(ref_sum['file_uuid']['occurrences'],33)
        self.assertEqual(ref_sum['file_uuid']['unique_targets'],1)
        refs=[r for r in structure['details']['references'] if r['field']=='file_uuid']
        self.assertGreater(len(refs),0);self.assertEqual(len({r['target'] for r in refs}),1)
        self.assertIn('image',{r['type'] for r in refs})
        self.assertEqual(structure['validation']['selected_unknown_blocks'],0)
        self.assertNotIn('PRIVATE',json.dumps(structure))

    def test_zip_and_extracted_copies_have_one_set_of_statistics(self):
        raw=json.dumps([fixture.claude(block='image')]).encode()
        (self.src/'conversations.json').write_bytes(raw)
        with zipfile.ZipFile(self.src/'conversations-001.zip','w') as archive:
            archive.writestr('conversations.json',raw)
        structure=self.examine()
        self.assertEqual(structure['validation']['normalized_records'],1)
        self.assertEqual(structure['validation']['selected_unknown_blocks'],1)
        self.assertEqual(len(structure['details']['duplicates']),1)
        self.assertIn('DUPLICATE_INPUT',structure['details']['reasons'])

    def test_attachment_filename_matches_anonymous_reference_without_opening_body(self):
        row=fixture.claude();row['chat_messages'][0]['content']=[dict(type='image',file_uuid='PRIVATE_FILE_ID')]
        self.json_file('conversations.json',[row])
        attachment=self.src/'PRIVATE_FILE_ID.png';attachment.write_bytes(b'PRIVATE_ATTACHMENT_BODY')
        opened=[];original=Path.open
        def record(path,*args,**kwargs):opened.append(path);return original(path,*args,**kwargs)
        with patch.object(Path,'open',record):structure=self.examine()
        self.assertNotIn(attachment,opened)
        self.assertEqual(structure['validation']['file_uuid_inventory_matches'],1)
        self.assertEqual(structure['validation']['file_uuid_not_observed'],0)
        self.assertNotIn('PRIVATE',json.dumps(structure))

    def test_selected_roots_have_separate_references_and_duplicate_statistics(self):
        raw=[fixture.claude(block='image')]
        self.json_file('conversations.json',raw)
        second=self.root/'another';second.mkdir()
        (second/'conversations.json').write_text(json.dumps(raw),encoding='utf-8')
        result=scan.examine([self.src,second],import_engine.builtin_snapshot())
        reports.audit_structure(result)
        self.assertEqual(result['validation']['normalized_records'],2)
        self.assertEqual(result['details']['duplicates'],[])
        refs=[r for r in result['details']['references'] if r['field']=='uuid']
        first={r['target'] for r in refs if r['input']==1}
        other={r['target'] for r in refs if r['input']==2}
        self.assertFalse(first & other)

    def test_changed_known_input_stays_rejected_while_new_layout_is_observed(self):
        self.unknown_layout()
        baseline={str(self.src.resolve()):{'manifest.json':(1,'0'*64)}}
        structure=self.examine(baseline)
        self.assertEqual(next(r['status'] for r in structure['files'] if r['role']=='manifest'),'source_changed')
        self.assertEqual(structure['notes']['additional_input_observed'],27)
        self.assertEqual(len([r for r in structure['files'] if r['role']=='candidate']),27)

    def test_nested_zip_discovery_rejects_traversal_private_and_excess_depth(self):
        with zipfile.ZipFile(self.src/'backup.zip','w') as archive:
            archive.writestr('manifest.json','{"export_format_version":1}')
            archive.writestr('data/a.json','{"id":"PRIVATE_ID","messages":[]}')
            archive.writestr('users/profile.json','{"type":"PRIVATE_USER"}')
            archive.writestr('../data/a.json','{"type":"PRIVATE_TRAVERSAL"}')
            archive.writestr('C:/data/a.json','{"type":"PRIVATE_ABSOLUTE"}')
            archive.writestr('a/b/c/d/hidden.json','{"type":"PRIVATE_DEEP"}')
        structure=self.examine()
        self.assertEqual(len([r for r in structure['files'] if r['role']=='candidate']),1)
        self.assertEqual(structure['status'],'partial')
        self.assertEqual(structure['notes']['unsupported_zip_member'],2)
        self.assertNotIn('PRIVATE',json.dumps(structure))

    def test_discovery_budget_and_evidence_budget_are_explicit(self):
        self.unknown_layout()
        with patch.object(scan,'MAX_FILES',10):structure=self.examine()
        self.assertEqual(structure['status'],'limited')
        import diagnostic_details
        with patch.object(diagnostic_details,'LIMIT',1):
            result=scan.examine([self.src],import_engine.builtin_snapshot())
        self.assertGreater(result['notes']['evidence_limited'],0)
        self.assertNotEqual(result['status'],'complete')

    def test_closed_extension_rejects_private_extra_fields_and_invalid_references(self):
        self.unknown_layout();structure=self.examine()
        for mutate in (lambda s:s['details'].update(body='PRIVATE'),
            lambda s:s['details']['references'][0].update(target='https://PRIVATE'),
            lambda s:s['details']['controls'][0].update(value='PRIVATE'),
            lambda s:s['details']['inventory'][0].update(parent=True),
            lambda s:s['details']['references'][0].update(input=9999)):
            value=copy.deepcopy(structure);mutate(value)
            with self.assertRaises((ValueError,TypeError)):reports.audit_structure(value)

    def test_uuid_like_structure_names_are_anonymous(self):
        identity='abcdefab-abcd-abcd-abcd-abcdefabcdef'
        self.json_file('conversations.json',[{'uuid':identity,identity:{'type':identity}}])
        self.assertNotIn(identity,json.dumps(self.examine()))

    def test_loose_chat_entry_without_manifest_has_honest_unknown_layout(self):
        self.json_file('chats.json',[{'messages':[dict(role='user',content='PRIVATE_BODY')]}])
        result=self.examine()
        self.assertEqual(result['files'][0]['role'],'candidate')
        self.assertEqual(result['status'],'partial')
        self.assertIn('UNKNOWN_DATA_LAYOUT',result['details']['reasons'])
        self.assertNotIn('PRIVATE',json.dumps(result))

    def test_manifest_does_not_follow_linked_declared_file(self):
        self.json_file('manifest.json',{'data_files':['conversations-999.json']})
        target=self.src/'conversations-999.json'
        original_link=Path.is_symlink;original_file=Path.is_file
        def linked(path):return path==target or original_link(path)
        def checked_file(path):
            self.assertNotEqual(path,target)
            return original_file(path)
        with patch.object(Path,'is_symlink',linked),patch.object(Path,'is_file',checked_file):result=self.examine()
        self.assertEqual(result['notes']['linked_input'],1)
        self.assertEqual(result['status'],'partial')


    def test_format_controls_never_export_long_identifiers_or_arbitrary_text(self):
        for value in ('12345678901','PRIVATE_VERSION',True,1001,2.5):
            self.json_file('manifest.json',dict(export_format_version=value))
            result=self.examine()
            self.assertEqual(result['details']['controls'],[])
            self.assertIn('CONTROL_VALUE_NOT_RECORDED',result['details']['reasons'])
            self.assertNotIn('12345678901',json.dumps(result))
            self.assertNotIn('PRIVATE_VERSION',json.dumps(result))


if __name__=='__main__':unittest.main()

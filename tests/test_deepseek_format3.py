"""Synthetic replay of anonymous format-3 structure; never imports received data."""
import copy
import json
import unittest
from collections import Counter
from unittest.mock import patch

import test_import as fixture
import core
import catalog
import deepseek_import as ds
import import_engine
import diagnostic_scan
import diagnostic_reports
import compat_reports

TIME='2026-01-01T00:00:00Z'


def message(mid,parent,role,fragments):
    return dict(id=mid,parent_id=parent,role=role,inserted_at=TIME,
        thinking_enabled=True,search_enabled=True,status='FINISHED',fragments=fragments)


def conversation(uid='synthetic-chat'):
    return dict(id=uid,title='Synthetic',pinned=False,inserted_at=TIME,updated_at=TIME,
        current_message_id=2,messages=[
            message(1,None,'USER',[dict(type='REQUEST',content='Question')]),
            message(2,1,'ASSISTANT',[dict(type='THINK',content='Reasoning',elapsed_secs=1),
                dict(type='TOOL_SEARCH',queries=['synthetic'],results=[],status='DONE'),
                dict(type='TOOL_OPEN',url='https://example.invalid',title='Synthetic',snippet='Tool metadata'),
                dict(type='READ_LINK',results=[]),dict(type='CONTENT_RISK',content='Notice text',style='info'),
                dict(type='RESPONSE',content='Answer')])])


class Format3Tests(unittest.TestCase):
    setUp = fixture.ImportTests.setUp
    json_file = fixture.ImportTests.json_file
    api = fixture.ImportTests.api
    load = fixture.ImportTests.load
    def batch(self, convs=None):
        convs=convs if convs is not None else [conversation()]
        self.json_file('manifest.json',dict(export_format_version=3))
        self.json_file('index.json',[dict({k:v for k,v in c.items() if k in ds.INDEX_FIELDS},
            message_count=len(c['messages'])) for c in convs])
        for i,c in enumerate(convs):self.json_file(f'data/synthetic-{i}.json',c)
        return convs

    def test_roundtrip_content_tools_notice_and_private_profile_not_read(self):
        self.batch();self.json_file('user.json',{'password':'PRIVATE'})
        self.json_file('prod-grok-auth.json',{'password':'PRIVATE'})
        original=type(self.src).read_bytes
        def guarded(path):
            self.assertNotIn(path.name,('user.json','prod-grok-auth.json'))
            return original(path)
        with patch('pathlib.Path.read_bytes',guarded):rows,stats=self.load()
        self.assertEqual(stats['deepseek:format3'],1)
        self.assertFalse(core.unknown_blocks(stats))
        self.assertEqual(rows[0]['messages'][0]['sender'],'human')
        blocks=rows[0]['messages'][1]['blocks']
        self.assertEqual([b['text'] for b in blocks if 'text' in b],['Reasoning','Notice text','Answer'])
        self.assertEqual([b['name'] for b in blocks if b['t']=='tool'],['tool_search','tool_open','read_link'])
        self.assertEqual(catalog.load_supplements(self.src),dict(projects=[],memories=[],read=[]))

    def test_current_message_selects_branch_and_reports_use_same_chain(self):
        c=conversation();c['messages'].append(message(3,1,'ASSISTANT',[dict(type='RESPONSE',content='Other branch')]))
        self.batch([c]);observer=compat_reports.Collector(import_engine.builtin_snapshot())
        with compat_reports.bind(observer):rows,_=self.load()
        self.assertEqual(rows[0]['messages'][-1]['blocks'][-1]['text'],'Answer')
        self.assertEqual(observer.counts['messages'],dict(tree=3,selected=2,branch=1,unclassified=0))

    def test_all_26_report_shaped_records_load(self):
        self.batch([conversation('synthetic-'+str(i)) for i in range(26)])
        rows,stats=self.load();self.assertEqual(len(rows),26)
        self.assertEqual(len({r['uuid'] for r in rows}),26)
        self.assertFalse(core.unknown_blocks(stats))

    def test_missing_detail_refused(self):
        self.batch();(self.src/'data/synthetic-0.json').unlink()
        with self.assertRaises(core.BackupValidationError):self.load()

    def test_unindexed_extra_or_duplicate_details_refused(self):
        for duplicate in (False,True):
            with self.subTest(duplicate=duplicate):
                self.batch();self.json_file('data/extra.json',conversation('synthetic-chat' if duplicate else 'extra'))
                with self.assertRaises(core.BackupValidationError):self.load()

    def test_index_metadata_and_message_count_must_agree(self):
        self.batch();path=self.src/'index.json';row=json.loads(path.read_bytes())
        for key,value in [('message_count',99),('title','different'),('pinned',True),('updated_at','different')]:
            modified=copy.deepcopy(row);modified[0][key]=value;path.write_text(json.dumps(modified))
            with self.subTest(key=key),self.assertRaises(core.BackupValidationError):self.load()

    def test_duplicate_index_refused(self):
        self.batch();p=self.src/'index.json';rows=json.loads(p.read_bytes());p.write_text(json.dumps(rows+rows))
        with self.assertRaises(core.BackupValidationError):self.load()

    def test_invalid_graphs_roles_fragments_refused(self):
        mutations=[lambda c:c.update(current_message_id=99),
            lambda c:c['messages'][1].update(parent_id=99),
            lambda c:c['messages'][0].update(parent_id=2),
            lambda c:c['messages'][1].update(id=1),
            lambda c:c['messages'][1].update(role='UNRECOGNIZED'),
            lambda c:c['messages'][1]['fragments'][0].update(content=123),
            lambda c:c['messages'][0].update(role='ASSISTANT')]
        for i,mutate in enumerate(mutations):
            c=conversation();mutate(c);self.batch([c])
            with self.subTest(i=i),self.assertRaises(core.BackupValidationError):self.load()

    def test_detached_branch_cycle_refused(self):
        c=conversation();c['messages'] += [message(3,4,'USER',[]),message(4,3,'ASSISTANT',[])]
        self.batch([c])
        with self.assertRaisesRegex(core.BackupValidationError,'cycle'):self.load()

    def test_unknown_fragments_still_block_actual_api_without_archive_write(self):
        c=conversation();c['messages'][1]['fragments'].append(dict(type='FUTURE_CONTENT',content='keep private'))
        self.batch([c]);api,_=self.api();api._pick_dir=lambda initial:self.src
        result=api.scan_import(dict(source='deepseek',new_label='1'))
        self.assertEqual(result['error_code'],'invalidBackup')
        self.assertFalse(api._library.__globals__['DATA_JSON'].exists())

    def test_actual_api_import_reload_and_reimport(self):
        self.batch();api,_=self.api();api._pick_dir=lambda initial:self.src
        result=api.scan_import(dict(source='deepseek',new_label='1'))
        self.assertNotIn('error_code',result,result);self.assertEqual(result['added'],1)
        disk=api._library.__globals__['DATA_JSON'];stored=core.load_library(disk)
        self.assertEqual(len(stored),1);self.assertEqual(stored[0]['source'],'deepseek')
        self.assertEqual(api.scan_import(dict(source='deepseek',account_id=result['account_id']))['added'],0)
        self.assertEqual(api.get_diagnostic_report()['report']['import_report']['counts']['messages']['selected'],2)

    def test_mixed_extra_index_and_shard_and_multiple_detail_dirs_refused(self):
        self.batch();p=self.json_file('conversations-000.json',[fixture.claude()])
        with self.assertRaises(core.BackupValidationError):self.load()
        p.unlink();p=self.json_file('second/synthetic.json',conversation())
        with self.assertRaises(core.BackupValidationError):self.load()

    def test_unknown_format_marker_does_not_enable_new_layout(self):
        self.batch()
        for version in (4,True,'3'):
            self.json_file('manifest.json',dict(export_format_version=version))
            with self.subTest(version=version),self.assertRaises(core.BackupValidationError):self.load()

    def test_read_limits_refuse(self):
        self.batch()
        with patch.object(ds,'MAX_FILE',30),self.assertRaises(core.BackupValidationError):self.load()

    def test_missing_file_content_preserves_attachment_name(self):
        c=conversation();c['messages'][0]['fragments'].append(dict(type='FILE',files=[dict(file_name='synthetic.txt',export_path=None)]))
        self.batch([c]);rows,_=self.load();self.assertEqual(rows[0]['messages'][0]['atts'],['synthetic.txt'])
        c['messages'][0]['fragments'][-1]['files'][0]['export_path']='../outside'
        self.batch([c])
        with self.assertRaises(core.BackupValidationError):self.load()

    def test_fixed_labels_are_visible_and_unknown_uppercase_stays_anonymous(self):
        self.batch();self.json_file('sample.json',dict(type='PRIVATE_VALUE'))
        r=diagnostic_scan.examine([self.src.resolve()],import_engine.builtin_snapshot())
        diagnostic_reports.audit_structure(r)
        labels={row['name'] for row in r['details']['typed_objects']}
        self.assertTrue({'READ_LINK','CONTENT_RISK','REQUEST'}.issubset(labels))
        self.assertNotIn('PRIVATE_VALUE',json.dumps(r))

    def test_diagnostic_flat_structure_has_same_selected_branch_counts(self):
        c=conversation();c['messages'].append(message(3,1,'ASSISTANT',[dict(type='RESPONSE',content='Other')]))
        self.batch([c]);r=diagnostic_scan.examine([self.src.resolve()],import_engine.builtin_snapshot())
        diagnostic_reports.audit_structure(r)
        self.assertEqual(r['validation']['normalized_records'],1)
        self.assertEqual(r['message_scopes']['selected'],2)
        self.assertEqual(r['message_scopes']['branch'],1)
        self.assertNotIn('UNKNOWN_DATA_LAYOUT',r['details']['reasons'])

    def test_linked_detail_refused_before_read(self):
        self.batch();original=type(self.src).is_symlink
        with patch('pathlib.Path.is_symlink',lambda p:p.name=='synthetic-0.json' or original(p)):
            with self.assertRaisesRegex(core.BackupValidationError,'linked'):self.load()

    def test_nested_compressed_detail_is_not_silently_ignored(self):
        self.batch();(self.src/'data/extra.zip').write_bytes(b'synthetic')
        with self.assertRaises(core.BackupValidationError):self.load()

    def test_new_fragment_variants_are_not_silently_accepted(self):
        for t in ('CONTENT_RISK','READ_LINK'):
            c=conversation();block=next(f for f in c['messages'][1]['fragments'] if f['type']==t)
            block['future_content']='synthetic'
            self.batch([c])
            with self.subTest(t=t),self.assertRaises(core.BackupValidationError):self.load()



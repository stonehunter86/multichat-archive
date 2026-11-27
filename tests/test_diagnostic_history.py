"""Real API/single-MD/history/privacy/bounded scanning, synthetic data only."""
import copy,json,os
from pathlib import Path
import unittest
from unittest.mock import patch
import zipfile
import test_import as fixture
import diagnostic_reports as reports
import diagnostic_scan as scan
import import_engine

class DiagnosticTests(unittest.TestCase):
    setUp=fixture.ImportTests.setUp
    json_file=fixture.ImportTests.json_file
    api=fixture.ImportTests.api

    def run_import(self,raw=None):
        self.json_file('conversations.json',[fixture.claude(block='future_budget')] if raw is None else raw)
        api,_=self.api();result=api.scan_and_merge()
        self.assertEqual(result['diagnostic_report']['state'],'saved',result)
        preview=api.get_diagnostic_report();self.assertTrue(preview.get('available'),preview)
        return api,result,preview

    def test_auto_saved_single_md_nested_names_without_private_values(self):
        row=fixture.claude(block='future_budget')
        row['chat_messages'][0]['content'][0].update(attributes={'enabled':True,'tags':['PRIVATE_BODY']},remaining=7)
        row['name']='PRIVATE_TITLE';row['chat_messages'][0]['content'][0]['text']='PRIVATE_BODY'
        api,result,preview=self.run_import([row]);md=preview['markdown']
        self.assertEqual(result['error_code'],'unknownBlocks')
        for word in ('future_budget','attributes','enabled','remaining','tags'):self.assertIn(word,md)
        for word in ('PRIVATE_BODY','PRIVATE_TITLE','PRIVATE_ATTACHMENT','PRIVATE_SENTINEL',str(self.src)):self.assertNotIn(word,md)
        self.assertEqual(len(list((self.root/'diagnostics').rglob('*.md'))),1)
        self.assertEqual(list((self.root/'diagnostics').rglob('*.json')),[])
        self.assertEqual(preview['report']['import_report']['transaction']['master'],'unchanged')
        self.assertEqual(api.get_diagnostic_status()['state'],'saved')
        self.assertEqual(reports.parse(md.encode())['report_id'],preview['report_id'])

    def test_repeated_unknown_does_not_hide_later_structure_or_shard(self):
        row=fixture.claude(block='future_many')
        row['chat_messages'][0]['content']=[{'type':'future_many','text':'PRIVATE'} for _ in range(140)]
        row['chat_messages'][0]['content'].append({'type':'different_later','details':{'count':3}})
        self.json_file('conversations-000.json',[row])
        self.json_file('conversations-001.json',[fixture.claude('next',block='future_last_shard')])
        api,_=self.api();result=api.scan_and_merge();self.assertIn('error_code',result)
        structure=api.get_diagnostic_report()['report']['structure']
        labels={r['name']:r['occurrences'] for r in structure['labels']}
        self.assertEqual(labels['future_many'],140)
        self.assertEqual(labels['different_later'],1);self.assertEqual(labels['future_last_shard'],1)

    def test_bad_json_continues_later_file_with_partial_status(self):
        (self.src/'conversations-000.json').write_text('{"PRIVATE":',encoding='utf-8')
        self.json_file('conversations-001.json',[fixture.claude(block='later_type')])
        api,_=self.api();result=api.scan_and_merge();preview=api.get_diagnostic_report()
        self.assertEqual(result['diagnostic_report']['state'],'saved')
        self.assertEqual(preview['report']['structure']['status'],'partial')
        self.assertIn('later_type',preview['markdown'])

    def test_changed_source_not_examined_as_original(self):
        self.json_file('conversations.json',[fixture.claude()])
        baseline={str(self.src.resolve()):{'conversations.json':(1,'0'*64)}}
        result=scan.examine([self.src],import_engine.builtin_snapshot(),baseline)
        self.assertEqual(result['status'],'partial');self.assertEqual(result['notes']['source_changed'],1)
        self.assertEqual(result['shapes'],[])

    def test_unrelated_and_auth_json_never_opened(self):
        self.json_file('conversations.json',[fixture.claude()])
        for name in ('auth.json','billing.json','unrelated.json','prod-mc-auth.json'):self.json_file(name,{'PRIVATE_FILE_CONTENT':'PRIVATE'})
        opened=[];original=Path.open
        def record(path,*args,**kwargs):opened.append(path.name);return original(path,*args,**kwargs)
        with patch.object(Path,'open',record):result=scan.examine([self.src],import_engine.builtin_snapshot())
        self.assertEqual([n for n in opened if n.endswith('.json')],['conversations.json'])
        self.assertNotIn('PRIVATE',json.dumps(result))

    def test_zip_without_extraction_auth_or_traversal(self):
        with zipfile.ZipFile(self.src/'conversations-000.zip','w') as z:
            z.writestr('conversations.json',json.dumps([fixture.claude(block='zip_kind')]))
            z.writestr('auth.json','{"password":"PRIVATE_PASSWORD"}')
            z.writestr('../conversations.json','{"PRIVATE":"PRIVATE"}')
        before=set(self.src.iterdir());structure=scan.examine([self.src],import_engine.builtin_snapshot())
        self.assertIn('zip_kind',json.dumps(structure));self.assertNotIn('PRIVATE',json.dumps(structure))
        self.assertEqual(set(self.src.iterdir()),before);self.assertGreater(structure['notes']['unsupported_zip_member'],0)

    def test_limits_produce_saved_honest_report(self):
        with patch.object(scan,'MAX_NODES',8):api,_,preview=self.run_import()
        self.assertEqual(preview['report']['structure']['status'],'limited');self.assertIn('resource_limited',preview['markdown'])

    def test_all_history_retained_latest_first_and_same_time_unique(self):
        api,_,first=self.run_import();api.scan_and_merge();second=api.get_diagnostic_report()
        self.assertNotEqual(first['report_id'],second['report_id'])
        listing=api.list_diagnostic_reports();self.assertEqual(listing['total'],2)
        self.assertEqual(listing['reports'][0]['report_id'],second['report_id'])
        self.assertEqual(api.get_diagnostic_report(first['report_id'])['report_id'],first['report_id'])
        doc=copy.deepcopy(first['report']);doc['created_at']='2026-01-01T00:00:00.000000Z'
        doc['report_id']='a'*32;reports.History(self.root).persist(doc)
        doc['report_id']='b'*32;reports.History(self.root).persist(doc)
        self.assertEqual(api.list_diagnostic_reports()['total'],4);self.assertTrue(api.list_diagnostic_reports(limit=1)['more'])

    def test_restart_and_separate_vault_histories(self):
        api,_,preview=self.run_import();api._close_vault();other,_=self.api()
        self.assertEqual(other.get_diagnostic_report()['report_id'],preview['report_id'])
        new_root=self.root/'another';new_root.mkdir()
        with patch.dict(other.get_diagnostic_report.__globals__,ROOT=new_root):
            self.assertEqual(other.list_diagnostic_reports()['total'],0)
            self.assertEqual(other.get_diagnostic_report(),{'available':False})
        self.assertEqual(other.list_diagnostic_reports()['total'],1)

    def test_old_report_export_one_md_after_source_removed(self):
        api,_,first=self.run_import();api.scan_and_merge()
        before={p.name:p.read_bytes() for p in (self.root/'diagnostics').rglob('*.md')}
        (self.src/'conversations.json').unlink();out=self.root/'chosen';out.mkdir();api._pick_dir=lambda _:out
        result=api.export_diagnostic_report(first['report_id']);self.assertTrue(result['saved'],result)
        self.assertEqual(len(list(out.iterdir())),1)
        self.assertEqual(Path(result['path']).read_text(encoding='utf-8'),first['markdown'])
        self.assertEqual(before,{p.name:p.read_bytes() for p in (self.root/'diagnostics').rglob('*.md')})

    def test_corrupt_record_isolated_and_export_no_overwrite(self):
        api,_,first=self.run_import();api.scan_and_merge()
        path=next(p for p in (self.root/'diagnostics').rglob('*.md') if first['report_id'] in p.name)
        path.write_text('tampered PRIVATE',encoding='utf-8');listing=api.list_diagnostic_reports()
        self.assertEqual(listing['total'],2);self.assertEqual(sum(not r['available'] for r in listing['reports']),1)
        self.assertIn('error_code',api.get_diagnostic_report(first['report_id']))
        out=self.root/'out';out.mkdir();second=api.get_diagnostic_report()
        (out/second['filename']).write_text('protected',encoding='utf-8')
        with self.assertRaises(ValueError):reports.History(self.root).export(second['report_id'],out)
        self.assertEqual((out/second['filename']).read_text(),'protected')

    def test_save_failure_does_not_change_successful_import(self):
        self.json_file('conversations.json',[fixture.claude()]);api,_=self.api()
        with patch.object(reports.History,'persist',side_effect=PermissionError('PRIVATE_ERROR')):result=api.scan_and_merge()
        self.assertEqual(result['added'],1);self.assertEqual(result['diagnostic_report']['state'],'failed')
        self.assertTrue(api.get_import_report()['available']);self.assertNotIn('PRIVATE_ERROR',json.dumps(result))

    def test_open_current_folder_or_missing_without_fabricating_reports(self):
        api,_=self.api();self.assertEqual(api.open_diagnostic_folder()['error_code'],'diagnosticFolderMissing')
        self.assertFalse((self.root/'diagnostics').exists());api,_,_=self.run_import()
        with patch.object(os,'startfile') as opened:self.assertEqual(api.open_diagnostic_folder(),{'ok':True})
        opened.assert_called_once_with(str(self.root.resolve()/'diagnostics'))

    def test_path_traversal_and_redirect_refused(self):
        api,_,_=self.run_import();self.assertIn('error_code',api.get_diagnostic_report('../data.json'))
        with patch.object(Path,'is_symlink',return_value=True):self.assertIn('error_code',api.list_diagnostic_reports())

    def test_unsaved_report_can_still_export_one_md(self):
        self.json_file('conversations.json',[fixture.claude()]);api,_=self.api()
        with patch.object(reports.History,'persist',side_effect=OSError('PRIVATE')):api.scan_and_merge()
        preview=api.get_diagnostic_report();self.assertFalse(preview['saved'])
        self.assertEqual(api.list_diagnostic_reports()['total'],0)
        out=self.root/'manual';out.mkdir();api._pick_dir=lambda _:out
        self.assertTrue(api.export_diagnostic_report(preview['report_id'])['saved'])
        self.assertEqual(len(list(out.glob('*.md'))),1)

    def test_missing_shard_count_without_manifest_url(self):
        self.json_file('conversations.json',[fixture.claude()])
        self.json_file('manifest-synthetic.json',{'data_files':[{'filename':'conversations-000.zip','export_url':'PRIVATE_URL'}]})
        structure=scan.examine([self.src],import_engine.builtin_snapshot())
        self.assertEqual(structure['notes']['declared_file_missing'],1)
        self.assertNotIn('PRIVATE_URL',json.dumps(structure))
        api,_=self.api();result=api.scan_and_merge()
        self.assertTrue(result['needs_download'])
        self.assertFalse(api.get_diagnostic_report()['available'])

    def test_distinct_field_combinations_not_only_union(self):
        self.json_file('conversations.json',[{'future':[{'x':1},{'x':1,'y':None},{'x':'PRIVATE'}]}])
        result=scan.examine([self.src],import_engine.builtin_snapshot())
        self.assertEqual(len([r for r in result['objects'] if r['path']=='$[].future[]']),3)
        self.assertNotIn('PRIVATE',json.dumps(result))

    def test_budget_label_kept_private_dynamic_names_anonymized(self):
        row=fixture.claude(block='token_budget')
        row['chat_messages'][0]['content']=[dict(type='token_budget',remaining=1,flags=None)]
        row['mapping']={'PRIVATE_UUID':{'PRIVATE_DYNAMIC_KEY':'PRIVATE_BODY'}}
        self.json_file('conversations.json',[row]);text=json.dumps(scan.examine([self.src],import_engine.builtin_snapshot()))
        self.assertIn('token_budget',text);self.assertNotIn('PRIVATE',text)

    def test_project_memory_document_relationships_counted(self):
        row=fixture.claude();row['project_uuid']='PRIVATE_PROJECT_ID'
        self.json_file('conversations.json',[row])
        self.json_file('projects.json',[{'uuid':'PRIVATE_PROJECT_ID','docs':[{'uuid':'PRIVATE_DOC_ID'}]}])
        self.json_file('memories.json',{'project_memories':{'PRIVATE_PROJECT_ID':'PRIVATE_MEMORY'}})
        result=scan.examine([self.src],import_engine.builtin_snapshot())
        self.assertEqual(result['validation']['project_records'],1)
        self.assertEqual(result['validation']['project_documents'],1)
        self.assertEqual(result['validation']['project_references'],2)
        self.assertEqual(result['validation']['project_references_unresolved'],0)
        self.assertNotIn('PRIVATE',json.dumps(result))

    def test_four_platforms_use_current_engine(self):
        cases=json.loads((fixture.ROOT/'tests/fixtures/t11-adapters.json').read_text(encoding='utf-8'))['cases']
        for provider in ('claude','gpt','deepseek'):
            raw=next(c['input'] for c in cases if c['provider']==provider and c['expect']['accepted'])
            self.json_file('conversations.json',[raw]);result=scan.examine([self.src],import_engine.builtin_snapshot())
            self.assertGreater(result['validation'].get('normalized_records',0),0,(provider,result['validation']))
        import test_grok_import as gf
        (self.src/'conversations.json').unlink();self.json_file('prod-grok-backend.json',gf.fixture())
        result=scan.examine([self.src],import_engine.builtin_snapshot())
        self.assertEqual(result['validation']['normalized_records'],1)
        self.assertGreater(result['validation']['attachment_references'],0)

    def test_closed_audit_refuses_arbitrary_notes(self):
        _,_,preview=self.run_import();doc=copy.deepcopy(preview['report'])
        doc['structure']['notes']['PRIVATE_DYNAMIC_FIELD']=1
        with self.assertRaises(ValueError):reports.render(doc)

    def test_read_and_reexport_do_not_add_diagnosis(self):
        api,_,preview=self.run_import();out=self.root/'chosen';out.mkdir();api._pick_dir=lambda _:out
        for _ in range(2):api.get_diagnostic_report(preview['report_id']);api.export_diagnostic_report(preview['report_id'])
        self.assertEqual(api.list_diagnostic_reports()['total'],1)
        self.assertEqual(len(list(out.iterdir())),1)

    def test_failed_relationship_graph_has_anonymous_edges_without_original_ids(self):
        row=fixture.claude();row['chat_messages']=[dict(uuid='PRIVATE_NODE_A',parent_message_uuid=None,sender='human'),
            dict(uuid='PRIVATE_NODE_A',parent_message_uuid='PRIVATE_NODE_A',sender='assistant')]
        api,result,preview=self.run_import([row]);structure=preview['report']['structure']
        self.assertIn('error_code',result)
        self.assertGreater(len(structure['graphs']),0)
        self.assertEqual(structure['graphs'][0]['nodes'][1]['parent'],'ambiguous')
        self.assertNotIn('PRIVATE_NODE',preview['markdown'])

    def test_report_generator_error_is_explicit_and_import_still_succeeds(self):
        self.json_file('conversations.json',[fixture.claude()]);api,_=self.api()
        import compat_reports
        with patch.object(compat_reports.Collector,'finish',side_effect=ValueError('PRIVATE_EXCEPTION')):result=api.scan_and_merge()
        self.assertEqual(result['added'],1)
        self.assertEqual(result['diagnostic_report']['error_code'],'diagnosticGenerateFailed')
        self.assertNotIn('PRIVATE_EXCEPTION',json.dumps(result))

    def test_structure_generator_error_is_not_saved_success(self):
        self.json_file('conversations.json',[fixture.claude()]);api,_=self.api()
        with patch.object(reports,'build',side_effect=ValueError('PRIVATE_EXCEPTION')):result=api.scan_and_merge()
        self.assertEqual(result['added'],1)
        self.assertEqual(result['diagnostic_report']['error_code'],'diagnosticGenerateFailed')
        self.assertEqual(api.list_diagnostic_reports()['total'],0)

if __name__=='__main__':unittest.main()

"""Actual import/report/privacy evidence, with synthetic paths, names and faults."""
import copy
import hashlib
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from collections import Counter

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'v2'))
import core,catalog,import_engine,compat_reports as reports,compat_report_audit as audit
import rule_packages
import test_import as f
import test_grok_import as gf
import test_rule_packages as signed


class ReportTests(unittest.TestCase):
    setUp=f.ImportTests.setUp
    json_file=f.ImportTests.json_file
    api=f.ImportTests.api
    snapshot=f.ImportTests.snapshot
    cli=f.ImportTests.cli
    assert_only_failure_record=f.ImportTests.assert_only_failure_record

    def report(self,api):
        preview=api.get_import_report();self.assertTrue(preview.get('available'),preview)
        return preview['report']

    def run_api(self,raw=None,filename='conversations.json',options=None):
        self.json_file(filename,[f.claude()] if raw is None else raw)
        api,_=self.api();self.addCleanup(api.cancel_pending_import)
        result=api.scan_import(options) if options is not None else api.scan_and_merge()
        return api,result,self.report(api)

    def test_default_output_has_no_body_names_account_ids_paths_or_exceptions(self):
        secret='PRIVATE_BODY_6f8b'
        row=f.claude();row.update(name=secret,summary=secret,uuid=secret,account={'id':secret})
        row['chat_messages'][0].update(uuid=secret,content=[{'type':secret,secret:{'body':secret},'text':secret}])
        api,result,doc=self.run_api([row])
        self.assertEqual(result['error_code'],'unknownBlocks')
        preview=api.get_import_report();shared=json.dumps(doc,ensure_ascii=False)+preview['markdown']
        for value in (secret,str(self.root),'PRIVATE_SENTINEL','PRIVATE_ATTACHMENT'):
            self.assertNotIn(value,shared)
        details=api.get_import_compatibility_details(preview['token'])
        self.assertEqual(details['items'][0]['type_name'],secret)
        self.assertEqual(doc['transaction']['master'],'unchanged')
        self.assertEqual(doc['counts']['blocks']['selected_unknown'],1)

    def test_preflight_unknown_uses_exact_code_current_snapshot_and_no_primary_writes(self):
        self.json_file('conversations.json',[f.claude(block='future-kind')]);api,_=self.api();before=self.snapshot()
        result=api.scan_import();self.assertEqual(result['error_code'],'invalidBackup')
        self.assert_only_failure_record(before);doc=self.report(api)
        self.assertEqual((doc['outcome'],doc['stage']),('rejected','preflight'))
        self.assertIn('UNKNOWN_CONTENT',[i['code'] for i in doc['issues']])
        self.assertIn('NEED_RULE_REVIEW',doc['next_actions'])
        self.assertEqual(doc['engine']['digest'],import_engine.capture().engine_digest)
        self.assertEqual({r['provider'] for r in doc['rules']},set(__import__('import_rules').PROFILES))

    def test_branch_unknown_is_not_a_main_chain_blocker_and_metadata_covers_all_scanned(self):
        budget=dict(type='token_budget',remaining=2,start_timestamp=None,stop_timestamp=None,flags=None)
        row=dict(uuid='synthetic',chat_messages=[dict(uuid='r',sender='human',text='root'),
            dict(uuid='old',parent_message_uuid='r',sender='assistant',content=[{'type':'private_branch'},budget]),
            dict(uuid='last',parent_message_uuid='r',sender='assistant',text='selected')])
        api,result,doc=self.run_api([row])
        self.assertEqual(result['added'],1)
        self.assertEqual(doc['outcome'],'committed')
        self.assertEqual(doc['counts']['messages'],dict(tree=3,selected=2,branch=1,unclassified=0))
        self.assertEqual(doc['counts']['blocks'],dict(selected_unknown=0,branch_unknown=1,unclassified_unknown=0,known_metadata=1))
        self.assertTrue(doc['scan']['counts_complete'])
        self.assertEqual(doc['issues'][0]['location']['scope'],'branch')

    def test_gpt_and_deepseek_use_current_fixed_chain_and_cleaners(self):
        fixtures=json.loads((ROOT/'tests/fixtures/t11-adapters.json').read_text(encoding='utf-8'))['cases']
        for provider in ('gpt','deepseek'):
            raw=copy.deepcopy(next(c['input'] for c in fixtures if c['provider']==provider and c['expect']['accepted']))
            self.json_file('conversations.json',[raw]);api,_=self.api()
            result=api.scan_and_merge();self.assertNotIn('error_code',result,result)
            doc=self.report(api)
            self.assertEqual(doc['provider'],provider)
            self.assertEqual(doc['counts']['messages']['tree'],3)
            self.assertEqual(doc['counts']['messages']['selected'],2)
            self.assertEqual(doc['counts']['blocks']['branch_unknown'],1)
            api.cancel_pending_import()

    def test_grok_keeps_all_messages_unclassified_without_inventing_selected_leaf(self):
        api,result,doc=self.run_api(gf.fixture(), 'prod-grok-backend.json')
        self.assertNotIn('error_code',result,result)
        messages=doc['counts']['messages']
        self.assertEqual(messages['tree'],messages['unclassified'])
        self.assertEqual((messages['selected'],messages['branch']),(0,0))
        self.assertEqual(doc['counts']['assets'],0)

    def test_grok_unknown_role_local_details_and_chain_failure_are_private(self):
        raw=gf.fixture();raw['conversations'][0]['responses'][0]['response']['sender']='PRIVATE_ROLE'
        api,result,doc=self.run_api(raw,'prod-grok-backend.json')
        self.assertEqual(result['error_code'],'invalidBackup')
        self.assertEqual(doc['provider'],'grok');self.assertNotIn('PRIVATE_ROLE',json.dumps(doc))
        details=api.get_import_compatibility_details(api.get_import_report()['token'])
        self.assertEqual(details['items'][0]['type_name'],'PRIVATE_ROLE')

    def test_unknown_provider_does_not_default_to_claude_or_invent_counts(self):
        api,_,doc=self.run_api([{'future-root':{'PRIVATE_ID':'PRIVATE_BODY'}}])
        self.assertEqual(doc['provider'],'unknown')
        self.assertIn('UNSUPPORTED_FORMAT',[i['code'] for i in doc['issues']])
        self.assertIsNone(doc['counts']['messages']['tree'])
        self.assertFalse(doc['scan']['counts_complete'])

    def test_bad_json_partial_shards_keep_unknown_unread_counts(self):
        self.json_file('conversations-000.json',[f.claude()])
        (self.src/'conversations-001.json').write_text('{"PRIVATE":')
        api,_=self.api();result=api.scan_and_merge();doc=self.report(api)
        self.assertEqual(result['error_code'],'invalidBackup')
        self.assertEqual(doc['scan']['files_read'],2)
        self.assertEqual(doc['counts']['conversations'],1)
        self.assertIsNone(doc['counts']['messages']['selected'])
        self.assertEqual(doc['scan']['status'],'interrupted')
        self.assertFalse(doc['scan']['truncated'])

    def test_corrupt_zip_permission_and_resource_are_separate_codes(self):
        path=self.src/'conversations-000.zip';path.write_bytes(b'not zip')
        api,_=self.api();api.scan_and_merge();doc=self.report(api)
        self.assertEqual(doc['stage'],'decompress');self.assertIn('ZIP_INVALID',[i['code'] for i in doc['issues']])
        path.unlink();path=self.json_file('conversations.json',[f.claude()])
        original=Path.read_bytes
        def denied(p):
            if p==path:raise PermissionError('PRIVATE_EXCEPTION')
            return original(p)
        with patch.object(Path,'read_bytes',denied):api.scan_and_merge()
        doc=self.report(api);self.assertIn('READ_ERROR',[i['code'] for i in doc['issues']]);self.assertNotIn('PRIVATE_EXCEPTION',json.dumps(doc))
        with patch.object(rule_packages,'source_fingerprint',side_effect=rule_packages.PackageError('SOURCE_RESOURCE_LIMIT')):
            api.scan_import()
        self.assertIn('RESOURCE_LIMIT',[i['code'] for i in self.report(api)['issues']])
        with self.assertRaises(audit.ReportError):api._last_import_report.save(self.src)

    def test_cycle_is_rejected_and_reported_instead_of_hanging(self):
        raw=dict(uuid='PRIVATE_GRAPH',chat_messages=[dict(uuid='loop',parent_message_uuid=None),
                                                   dict(uuid='loop',parent_message_uuid='loop')])
        api,result,doc=self.run_api([raw])
        self.assertEqual(result['error_code'],'invalidBackup')
        self.assertIn('CHAIN_INVALID',[i['code'] for i in doc['issues']])
        self.assertEqual(doc['stage'],'chain')
        self.assertNotIn('PRIVATE_GRAPH',json.dumps(doc))

    def test_projects_memories_success_counts_and_malformed_supplement_stage(self):
        self.json_file('conversations.json',[f.claude()])
        self.json_file('projects.json',[dict(uuid='p',name='PRIVATE_PROJECT',docs=[dict(uuid='d',filename='PRIVATE_DOC',content='PRIVATE_BODY')])])
        self.json_file('memories.json',dict(conversations_memory='PRIVATE_MEMORY',project_memories={'p':'PRIVATE_BODY'}))
        api,_=self.api();result=api.scan_and_merge();self.assertNotIn('error_code',result,result)
        doc=self.report(api);self.assertEqual((doc['counts']['projects'],doc['counts']['documents'],doc['counts']['memories']),(1,1,2))
        self.assertNotIn('PRIVATE_',json.dumps(doc))
        self.json_file('projects.json',[dict(uuid='p',docs='invalid')]);api.scan_import()
        doc=self.report(api);self.assertEqual(doc['stage'],'supplements')
        self.assertIn('SUPPLEMENT_INVALID',[i['code'] for i in doc['issues']])

    def test_issue_and_shape_limits_are_independent_of_complete_counting(self):
        row=f.claude();block={'type':'private_kind',**{f'PRIVATE_FIELD_{i}':i for i in range(25)}}
        row['chat_messages'][0]['content']=[block for _ in range(150)]
        _,_,doc=self.run_api([row])
        self.assertEqual(doc['counts']['blocks']['selected_unknown'],150)
        self.assertEqual(len(doc['issues']),100);self.assertTrue(doc['scan']['truncated'])
        self.assertTrue(doc['scan']['counts_complete']);self.assertGreaterEqual(doc['scan']['issues_omitted'],50)
        self.assertTrue(all(len(i['shape'])<=16 for i in doc['issues']))
        self.assertNotIn('PRIVATE_FIELD',json.dumps(doc))

    def test_scan_limit_marks_lower_bounds_and_unknown_omissions(self):
        row=f.claude();row['chat_messages'][0]['content']=[dict(type='future-kind') for _ in range(10)]
        with patch.object(reports,'MAX_BLOCKS',2):api,_,doc=self.run_api([row])
        self.assertEqual(doc['scan']['status'],'limited');self.assertFalse(doc['scan']['counts_complete'])
        self.assertIsNone(doc['scan']['issues_omitted']);self.assertEqual(doc['counts']['blocks']['selected_unknown'],2)

    def test_cancelled_picker_discards_report_session(self):
        api,_=self.api();api._pick_dir=lambda _:None
        self.assertEqual(api.scan_import(), {'cancelled': True})
        self.assertEqual(api.get_import_report(), {'available': False})
        self.assertIsNone(api._report_session)

    def test_account_confirmation_collects_only_for_completed_import(self):
        self.json_file('conversations.json',[f.claude()]);api,_=self.api()
        preview=api.scan_import();self.assertFalse(api.get_import_report()['available'])
        api.commit_import_plan(preview['token'],[dict(key='0',new_label='Synthetic')])
        doc=self.report(api);self.assertEqual(doc['outcome'],'committed');self.assertEqual(doc['counts']['conversations'],1)
        second=api.scan_import()
        self.assertEqual(api.cancel_import_plan(second['token']), {'cancelled': True})
        self.assertEqual(api.get_import_report(), {'available': False})
        self.assertIsNone(api._rule_session)

    def test_source_changed_clears_stale_preflight_counts(self):
        path=self.json_file('conversations.json',[f.claude()]);api,_=self.api();preview=api.scan_import()
        path.write_text('[]');api.commit_import_plan(preview['token'],[dict(key='0',account_id='')])
        doc=self.report(api);self.assertIn('SOURCE_CHANGED',[i['code'] for i in doc['issues']])
        self.assertIsNone(doc['counts']['conversations']);self.assertFalse(doc['scan']['counts_complete'])

    def test_rule_busy_is_not_claimed_as_format_or_rule_change(self):
        self.json_file('conversations.json',[f.claude()]);api,_=self.api()
        with rule_packages.Store().begin_import():api.scan_import()
        doc=self.report(api);self.assertEqual(doc['outcome'],'failed')
        self.assertEqual([i['code'] for i in doc['issues']],['RULE_BUSY'])
        self.assertEqual(doc['scan']['status'],'not_started')

    def test_commit_failure_without_writes_does_not_claim_recovery_or_committed(self):
        self.json_file('conversations.json',[f.claude()]);api,_=self.api()
        with patch.object(core,'save_library',side_effect=OSError('PRIVATE_SAVE')):api.scan_and_merge()
        doc=self.report(api);self.assertEqual(doc['outcome'],'failed')
        self.assertEqual(doc['transaction']['master'],'unchanged')
        self.assertIn('COMMIT_FAILED',[i['code'] for i in doc['issues']])

    def test_attachment_write_then_failed_primary_is_recovery_required(self):
        row=f.claude();row['chat_messages'][0]['content']=[dict(type='tool_use',name='create_file',input=dict(path='synthetic.txt',file_text='PRIVATE_FILE_BODY'))]
        self.json_file('conversations.json',[row]);api,_=self.api()
        with patch.object(core,'save_library',side_effect=OSError('PRIVATE_SAVE')):api.scan_and_merge()
        doc=self.report(api);self.assertEqual(doc['outcome'],'recovery_required')
        self.assertEqual(doc['transaction']['attachments'],'partial')
        self.assertEqual(doc['transaction']['master'],'unchanged');self.assertNotIn('PRIVATE_',json.dumps(doc))

    def test_primary_changed_then_exception_is_unknown_not_zero_write(self):
        self.json_file('conversations.json',[f.claude()]);api,_=self.api();original=core.save_library
        def failed_after(*args,**kwargs):original(*args,**kwargs);raise OSError('PRIVATE_AFTER_REPLACE')
        with patch.object(core,'save_library',side_effect=failed_after):api.scan_and_merge()
        doc=self.report(api);self.assertEqual(doc['outcome'],'recovery_required')
        self.assertEqual(doc['transaction']['master'],'unknown')

    def test_failed_evidence_probe_never_claims_attachments_unchanged(self):
        row=f.claude();row['chat_messages'][0]['content']=[dict(type='tool_use',name='create_file',input=dict(path='synthetic.txt',file_text='body'))]
        self.json_file('conversations.json',[row]);api,_=self.api();original=reports._file_hash
        def denied(path):
            if 'attachments' in Path(path).parts:raise PermissionError('PRIVATE_EVIDENCE')
            return original(path)
        with patch.object(reports,'_file_hash',denied),patch.object(core,'save_library',side_effect=OSError('failed save')):
            api.scan_and_merge()
        doc=self.report(api);self.assertEqual(doc['outcome'],'recovery_required')
        self.assertEqual(doc['transaction']['attachments'],'unknown');self.assertNotIn('PRIVATE_EVIDENCE',json.dumps(doc))

    def test_ancillary_log_failure_keeps_primary_committed(self):
        import operation_log
        self.json_file('conversations.json',[f.claude()]);api,_=self.api()
        with patch.object(operation_log,'record',side_effect=OSError('PRIVATE_LOG')):result=api.scan_and_merge()
        self.assertEqual(result['added'],1);doc=self.report(api)
        self.assertEqual((doc['outcome'],doc['stage']),('committed','auxiliary'))
        self.assertEqual(doc['transaction']['operation_log'],'failed');self.assertEqual(doc['transaction']['master'],'committed')
        self.assertNotIn('PRIVATE_LOG',json.dumps(doc))

    def test_observer_or_report_failure_does_not_change_import_result(self):
        self.json_file('conversations.json',[f.claude()]);api,_=self.api()
        with patch.object(reports.Collector,'observe',side_effect=ValueError('PRIVATE_OBSERVER')):result=api.scan_and_merge()
        self.assertEqual(result['added'],1);doc=self.report(api);self.assertFalse(doc['scan']['counts_complete'])
        self.assertNotIn('PRIVATE_OBSERVER',json.dumps(doc))
        with patch.object(audit,'audit_shared',side_effect=audit.ReportError('PRIVATE_AUDIT')):result=api.scan_and_merge()
        self.assertEqual(result['skipped'],1);self.assertFalse(api.get_import_report()['available'])

    def test_save_uses_same_audited_bytes_and_independent_per_file_status(self):
        api,_,_=self.run_api();bundle=api._last_import_report;before=bundle.shared_bytes
        directory=self.root/'reports';directory.mkdir();original=reports._atomic_new
        def fail_markdown(path,data):
            if Path(path).suffix=='.md':raise OSError('PRIVATE_SAVE_LOCATION')
            return original(path,data)
        with patch.object(reports,'_atomic_new',side_effect=fail_markdown):saved=bundle.save(directory)
        self.assertEqual([r['format'] for r in saved['saved']],['json']);self.assertEqual(saved['failed'][0]['format'],'markdown')
        path=Path(saved['saved'][0]['path']);self.assertEqual(path.read_bytes(),before)
        self.assertEqual(bundle.shared_bytes,before);self.assertEqual(bundle.digest,hashlib.sha256(before).hexdigest())
        self.assertNotIn('PRIVATE_',json.dumps(saved))

    def test_save_does_not_overwrite_existing_files_or_write_into_source(self):
        api,_,_=self.run_api();bundle=api._last_import_report;directory=self.root/'reports';directory.mkdir()
        filename=directory/('MultiChatArchive-import-report-'+bundle.token+'.json');filename.write_bytes(b'protected existing bytes')
        result=bundle.save(directory,['json']);self.assertTrue(result['failed']);self.assertEqual(filename.read_bytes(),b'protected existing bytes')
        with self.assertRaises(audit.ReportError):bundle.save(self.src)

    def test_appendix_requires_selection_preview_confirmation_and_matches_shared_digest(self):
        api,_,_=self.run_api([f.claude(block='future-name')]);preview=api.get_import_report();token=preview['token']
        local=api.get_import_compatibility_details(token)['items'][0]
        selection=[{k:local[k] for k in ('issue_index','type_name','fields')}]
        review=api.preview_import_report_appendix(token,selection);self.assertFalse(review['confirmed'])
        self.assertFalse(review['appendix']['reviewed_by_user'])
        out=self.root/'reports';out.mkdir();api._pick_dir=lambda _:out
        self.assertIn('error_code',api.save_import_report(token,['appendix_json'],review['review_token']))
        self.assertEqual(list(out.iterdir()),[])
        confirmed=api.confirm_import_report_appendix(token,review['review_token'])
        saved=api.save_import_report(token,['json','markdown','appendix_json'],confirmed['appendix_token'])
        files={r['format']:Path(r['path']) for r in saved['saved']};appendix=json.loads(files['appendix_json'].read_bytes())
        self.assertEqual(appendix['report_digest'],hashlib.sha256(files['json'].read_bytes()).hexdigest())
        self.assertEqual(appendix['items'][0]['type_name'],'future-name')
        self.assertTrue(appendix['reviewed_by_user'])
        self.assertNotIn('future-name',files['json'].read_text());self.assertNotIn('future-name',files['markdown'].read_text())

    def test_appendix_payload_values_forged_review_and_stale_report_are_refused(self):
        api,_,_=self.run_api([f.claude(block='future-name')]);token=api.get_import_report()['token']
        local=api.get_import_compatibility_details(token)['items'][0]
        selection=[{k:local[k] for k in ('issue_index','type_name','fields')}]
        selection[0]['fields'][0]['value']='PRIVATE_VALUE'
        self.assertIn('error_code',api.preview_import_report_appendix(token,selection))
        self.assertIn('error_code',api.confirm_import_report_appendix(token,'forged-token'))
        api.dismiss_import_report(token)
        self.assertEqual(api.get_import_report(),{'available':False})
        self.assertIn('error_code',api.get_import_compatibility_details(token));self.assertIsNone(api._report_session)

    def test_markdown_names_are_fenced_and_never_active_html_or_links(self):
        api,_,_=self.run_api([f.claude(block='future')]);bundle=api._last_import_report
        local=bundle.local_details()['items'][0]
        item={k:local[k] for k in ('issue_index','type_name','fields')};item['type_name']='~~~<img src=x>[private](https://example.invalid)'
        review=bundle.preview_appendix([item]);lines=review['markdown'].splitlines()
        self.assertEqual(lines[2],'~~~~json');self.assertEqual(lines[-1],'~~~~')
        self.assertFalse(review['confirmed'])

    def test_audit_rejects_extra_keys_arbitrary_strings_and_false_transaction_claims(self):
        api,_,doc=self.run_api();trusted=api._last_import_report
        observer=reports.Collector(import_engine.capture())
        for path,value in [(['private'],'PRIVATE'),(['software','build'],'PRIVATE_LOOKS_SAFE'),
            (['counts','conversations'],True),(['transaction','state'],'not_started'),
            (['issues'],[dict(code='PRIVATE',provider='claude',location={},shape=[],occurrences=1,type_group=None)])]:
            bad=copy.deepcopy(doc);target=bad
            for key in path[:-1]:target=target[key]
            target[path[-1]]=value
            with self.subTest(path=path),self.assertRaises((audit.ReportError,TypeError,KeyError)):
                audit.audit_shared(bad,observer.trusted)
        copy_view=trusted.preview();copy_view['report']['private']='PRIVATE'
        self.assertNotIn('PRIVATE',trusted.shared_bytes.decode())

    def test_cli_failure_preview_and_explicit_anonymous_save(self):
        self.json_file('conversations.json',[f.claude(block='PRIVATE_CLI_TYPE')]);cli=self.cli();out=self.root/'report-output';out.mkdir()
        with patch.object(sys,'argv',['cli.py','--src',str(self.src),'--report-dir',str(out)]),patch.object(sys,'stdout',io.StringIO()),self.assertRaises(SystemExit):
            cli.main()
        self.assertIsNotNone(cli.LAST_REPORT);doc=cli.LAST_REPORT.preview()['report']
        self.assertEqual(doc['outcome'],'rejected');self.assertIn('UNKNOWN_CONTENT',[i['code'] for i in doc['issues']])
        self.assertFalse(cli.DATA_JSON.exists());self.assertEqual(len(list(out.iterdir())),2)
        for p in out.iterdir():self.assertNotIn('PRIVATE_CLI_TYPE',p.read_text())

    def test_cli_post_commit_export_failure_is_not_reported_as_zero_write(self):
        self.json_file('conversations.json',[f.claude()]);cli=self.cli()
        with patch.object(sys,'argv',['cli.py','--src',str(self.src)]),patch.object(sys,'stdout',io.StringIO()),\
             patch.object(cli.obsidian_export,'export_snapshot',side_effect=OSError('PRIVATE_EXPORT')),self.assertRaises(OSError):
            cli.main()
        doc=cli.LAST_REPORT.preview()['report'];self.assertEqual(doc['outcome'],'recovery_required')
        self.assertEqual(doc['transaction']['master'],'committed');self.assertEqual(doc['transaction']['md'],'unknown')


class SignedReportTests(unittest.TestCase):
    setUp=signed.PackageTests.setUp
    rule=signed.PackageTests.rule
    package=signed.PackageTests.package
    zip=signed.PackageTests.zip
    install=signed.PackageTests.install

    def test_reports_use_actual_signed_rule_snapshot_not_builtin_or_old_diagnostic(self):
        self.install();source=self.root/'input';source.mkdir()
        (source/'conversations.json').write_bytes(__import__('import_rules').canonical([signed.raw_conversation()]))
        helper=f.ImportTests();helper.root=self.root;helper.src=source;api,_=helper.api();self.addCleanup(api.cancel_pending_import)
        with patch.object(import_engine,'begin_import',self.store.begin_import):result=api.scan_and_merge()
        self.assertEqual(result['added'],1,result);doc=api.get_import_report()['report']
        self.assertEqual(doc['rules'][0]['origin'],'signed');self.assertEqual(doc['rules'][0]['version'],'1.0.1')
        self.assertEqual(doc['counts']['blocks']['known_metadata'],1)
        self.assertNotIn('key_id',doc['rules'][0]);self.assertEqual(doc['engine']['digest'],self.store.snapshot().engine_digest)


if __name__=='__main__':unittest.main()

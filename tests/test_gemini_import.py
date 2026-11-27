"""Clean schema-2 Gemini acceptance: real persistence, import APIs and rejected transactions."""
from collections import Counter
import copy
import gzip
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import core
import catalog
import gemini_import as gi
import gemini_store as gs
import import_engine
import import_plan
import rule_packages
import compat_reports
import compat_report_audit as audit

def row(title='Prompted Synthetic question',ids=('0000000000000001',),html=('<p>Synthetic answer</p>',)):
    value=dict(header='Gemini Apps',title=title,time='2026-01-02T03:04:05.123Z',products=['Gemini Apps'],activityControls=['Gemini Apps Activity'])
    if ids:value['details']=[dict(name='https://gemini.google.com/app/'+v,url='https://gemini.google.com/app/'+v) for v in ids]
    if html is not None:value['safeHtmlItem']=[dict(html=v) for v in html]
    return value

class GeminiTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.input=self.root/'Takeout'/'My Activity'/'Gemini Apps';self.input.mkdir(parents=True)
        self.path=self.input/'localized-activity.json';self.disk=self.root/'library/data.json'
        self.lib,self.account=catalog.create_account(core.Archive(),'gemini','Synthetic Gemini')
        self.aid=self.account['id'];self.snap=import_engine.builtin_snapshot()
    def source(self,rows):
        self.path.write_text(json.dumps(rows,ensure_ascii=False),encoding='utf-8');return self.path
    def batch(self,rows):
        self.source(rows);return import_engine.load_conversations(self.path,Counter(),snapshot=self.snap)
    def merge(self,rows,base=None):return core.merge_into_library(self.batch(rows),self.lib if base is None else base,account_id=self.aid)
    def api(self):
        import test_import as fixtures
        fixture=fixtures.ImportTests();fixture.root=self.root;fixture.src=self.input
        api,_=fixture.api();self.addCleanup(api.cancel_pending_import)
        self.disk=api._library.__globals__['DATA_JSON'];return api

    def test_takeout_root_directory_and_explicit_json_discovery(self):
        self.source([row()])
        ai=self.root/'Takeout'/'My Activity'/'AI Mode';ai.mkdir();(ai/'localized-activity.json').write_text(json.dumps([dict(row(),header='AI Mode',products=['AI Mode'])]))
        for selected in (self.root/'Takeout',self.input,self.path):
            self.assertEqual(import_plan.find_selected_folders([selected]),[self.path])
        self.assertEqual(import_plan.inspect([self.path],[],self.snap)[0]['source'],'gemini')

    def test_multiple_candidates_remain_explicit(self):
        self.source([row()]);other=self.input/'other.json';other.write_bytes(self.path.read_bytes())
        self.assertEqual(set(import_plan.find_folders(self.input)),{self.path,other})
        with self.assertRaises(core.BackupValidationError):gi.selected(self.input)
        self.assertEqual(len(import_engine.load_conversations(self.path,Counter(),snapshot=self.snap)),1)

    def test_schema2_roundtrip_preserves_converted_blocks_without_provider_data(self):
        raw=row(html=('<pre>  x\n    y</pre>','<p>&amp; second</p>'))
        lib,counts=self.merge([raw]);self.assertEqual(counts['added'],1)
        core.save_library(lib,self.disk);loaded=core.load_library(self.disk)
        self.assertEqual(loaded.schema_version,2);self.assertEqual(loaded.provider_data,{})
        self.assertNotIn(b'provider_data',self.disk.read_bytes())
        self.assertEqual(len(loaded[0]['messages']),2)
        self.assertEqual(loaded[0]['messages'][1]['gemini']['html_blocks'],2)
        self.assertEqual(len(loaded[0]['messages'][1]['blocks']),2)
        self.assertIn('x',loaded[0]['messages'][1]['blocks'][0]['text'])
        self.assertEqual(loaded[0]['gemini']['projection_version'],2)

    def test_legacy_formats_upgrade_only_on_success_and_keep_preimage(self):
        for version in (0,1,2):
            with self.subTest(version=version):
                disk=self.root/str(version)/'data.json';disk.parent.mkdir()
                legacy=dict(uuid='legacy',source='claude',name='Legacy',messages=[])
                envelope=[legacy] if version==0 else dict(schema_version=version,conversations=[legacy])
                if version==2:envelope['catalog']=dict(accounts=[],projects=[],memories=[],links={})
                old=json.dumps(envelope,indent=3).encode();disk.write_bytes(old)
                base=core.load_library(disk);self.assertEqual(disk.read_bytes(),old)
                base,account=catalog.create_account(base,'gemini','Test')
                merged,_=core.merge_into_library(self.batch([row()]),base,account_id=account['id'])
                core.save_library(merged,disk)
                loaded=core.load_library(disk)
                self.assertEqual(loaded.schema_version,2)
                self.assertEqual(len(loaded),2)
                digest=hashlib.sha256(old).hexdigest()
                self.assertEqual(gzip.decompress((disk.parent/'backups'/('data-'+digest+'.json.gz')).read_bytes()),old)
                import backup_manager
                state=backup_manager._load(disk);self.assertIn(digest,state['protected'])

    def test_repeat_is_disk_byte_idempotent_and_reorder_keeps_activity_ids(self):
        a=row();b=row('Prompted Second');b['time']='2026-01-01T00:00:00Z'
        lib,_=self.merge([a,b]);core.save_library(lib,self.disk);before=self.disk.read_bytes()
        repeated,m=self.merge([a,b],core.load_library(self.disk));self.assertEqual(m,dict(added=0,updated=0,skipped=2))
        self.assertFalse(core.save_library(repeated,self.disk));self.assertEqual(before,self.disk.read_bytes())
        reordered,m=self.merge([b,a],repeated);self.assertEqual(m['added'],0)
        self.assertEqual(set(reordered[0]['gemini']['activity_ids']),set(lib[0]['gemini']['activity_ids']))

    def test_unique_reply_enrichment_keeps_id_and_missing_later_does_not_erase(self):
        initial=row(html=None);base,_=self.merge([initial]);aid=base[0]['gemini']['activity_ids'][0]
        rich,m=self.merge([row()],base);self.assertEqual(m['updated'],1);self.assertEqual(rich[0]['gemini']['activity_ids'],[aid])
        later,_=self.merge([initial],rich);self.assertEqual(len(later[0]['messages']),2)
        core.save_library(later,self.disk);self.assertEqual(len(core.load_library(self.disk)[0]['messages']),2)

    def test_nonempty_conflict_keeps_original_and_is_repeatable(self):
        base,_=self.merge([row()]);original=copy.deepcopy(base[0]['messages'])
        variant=row(html=('<p>Different nonempty answer</p>',));merged,m=self.merge([variant],base)
        self.assertEqual(m['added'],1)
        regular=next(c for c in merged if c['gemini']['kind']=='conversation')
        pending=[c for c in merged if c['gemini']['kind']=='pending']
        self.assertEqual(regular['messages'],original);self.assertEqual(len(pending),1)
        repeated,m=self.merge([variant],merged);self.assertEqual(m['added'],0);self.assertEqual(len(repeated),2)

    def test_same_anchor_duplicates_preserve_multiplicity(self):
        raw=row();base,m=self.merge([raw,raw]);self.assertEqual(m['added'],2)
        repeated,m=self.merge([raw,raw],base);self.assertEqual(m['added'],0)
        self.assertEqual(len(repeated[0]['gemini']['activity_ids']),2)
        conflicting=row(html=('<p>candidate cannot be established</p>',))
        newer,_=self.merge([conflicting],base)
        self.assertEqual(sum(c['gemini']['kind']=='pending' for c in newer),1)

    def test_multi_id_all_edges_preserved_without_choosing_first(self):
        multi=row(ids=('0000000000000002','0000000000000001'))
        lib,_=self.merge([multi,row()])
        pending=[c for c in lib if c['gemini']['kind']=='pending'];self.assertEqual(len(pending),1)
        self.assertEqual(set(pending[0]['gemini']['related_ids']),{'0000000000000001','0000000000000002'})
        self.assertEqual(len(pending[0]['messages']),2)
        self.assertEqual(sum(len(c['messages']) for c in lib),4)

    def test_association_change_keeps_original_without_overwriting(self):
        lib,_=self.merge([row()]);aid=lib[0]['gemini']['activity_ids'][0]
        newer,_=self.merge([row(ids=('0000000000000002',))],lib)
        self.assertEqual(len(newer),2)
        first=next(c for c in newer if c['uuid']=='0000000000000001')
        self.assertEqual(first['gemini']['activity_ids'],[aid])

    def test_accounts_and_platforms_remain_separate(self):
        lib,_=self.merge([row()]);lib,b=catalog.create_account(lib,'gemini','B')
        newer,_=core.merge_into_library(self.batch([row()]),lib,account_id=b['id'])
        self.assertEqual({c['account_id'] for c in newer if c['source']=='gemini'},{self.aid,b['id']})
        other=dict(uuid='0000000000000001',source='claude',name='Legacy',messages=[])
        final,_=core.merge_into_library([other],newer)
        core.save_library(final,self.disk);self.assertEqual(len(core.load_library(self.disk)),3)

    def test_empty_prompt_and_aux_refs_survive_while_non_chat_omitted(self):
        upload=row('Prompted ');upload.update(attachedFiles=['one.png'],imageFile='one.png',subtitles=[dict(name='Attached 1 file.'),dict(name='input.png',url='one.png')])
        communication=row('Prompted a Communications query.',html=None)
        operation=row('Cleared previous feedback',ids=(),html=None)
        lib,m=self.merge([upload,communication,operation])
        self.assertEqual(m['added'],1);self.assertEqual(len(lib),1)
        self.assertFalse(any(b['t']=='text' for b in lib[0]['messages'][0]['blocks']))
        self.assertEqual(lib[0]['messages'][0]['blocks'][0]['gemini_reference']['status'],'missing')
        self.assertEqual(len(lib[0]['messages']),2)

    def test_clone_account_edit_other_platform_merge_and_readonly_subset(self):
        lib,_=self.merge([row()]);renamed=catalog.rename_account(lib,self.aid,'New label')
        self.assertEqual(len(renamed),1)
        merged,_=core.merge_into_library([dict(uuid='other',source='claude',messages=[])],renamed)
        self.assertEqual(len(merged),2)
        view=catalog.subset(merged,list(merged)[:1],dict(scope='selected'))
        with self.assertRaises(core.BackupValidationError):core.save_library(view,self.disk)
        self.assertFalse(self.disk.exists())

    def test_deletion_of_gemini_conversations_is_rejected_before_side_effects(self):
        lib,_=self.merge([row()]);core.save_library(lib,self.disk);before=self.disk.read_bytes()
        with self.assertRaises(core.BackupValidationError):core.save_library(core.Archive([],copy.deepcopy(lib.catalog)),self.disk)
        self.assertEqual(self.disk.read_bytes(),before)

    def test_corrupt_schema_and_missing_account_are_rejected(self):
        lib,_=self.merge([row()]);value=json.loads(core.serialize_library(lib))
        for mutation in ('schema','account','provider_on_v2'):
            damaged=copy.deepcopy(value)
            if mutation=='schema':damaged['schema_version']=4
            elif mutation=='account':damaged['catalog']['accounts']=[]
            else:damaged['provider_data']={'unreviewed':{}}
            with self.subTest(mutation=mutation),self.assertRaises(core.BackupValidationError):core._load_archive_value(damaged)

    def test_unknown_fields_bad_urls_time_and_paths_refuse(self):
        variations=[dict(row(),future={'private':'not accepted'}),dict(row(),time='2026-01-01T00:00:00'),dict(row(),attachedFiles=['../outside']),dict(row(),safeHtmlItem=[dict(html='x',onclick='x')])]
        invalid=row();invalid['details'][0]['url']='https://gemini.google.com.evil.example/app/0000000000000001';variations.append(invalid)
        for raw in variations:
            with self.subTest(raw=list(raw)),self.assertRaises(core.BackupValidationError):self.merge([raw])
        self.assertFalse(self.disk.exists())

    def test_duplicate_json_fields_and_resource_limits_refuse(self):
        self.path.write_text('[{"header":"Gemini Apps","header":"Gemini Apps"}]')
        with self.assertRaises(core.BackupValidationError):gi.load(self.path,Counter())
        self.source([row()])
        with patch.object(gi,'MAX_JSON',1),self.assertRaises(core.BackupValidationError):gi.load(self.path,Counter())

    def test_same_json_later_assets_resolve_without_new_activity(self):
        raw=row();raw['attachedFiles']=['later.mp4'];lib,_=self.merge([raw])
        (self.input/'later.mp4').write_bytes(b'AAAA');newer,m=self.merge([raw],lib)
        self.assertEqual(m['added'],0);self.assertEqual(m['updated'],1)
        self.assertEqual(len(newer[0]['gemini']['activity_ids']),1)
        self.assertEqual(newer[0]['gemini']['unassigned_files'][0]['gemini_reference']['status'],'resolved')
        before=rule_packages.source_fingerprint(self.path);(self.input/'later.mp4').write_bytes(b'BBBB')
        self.assertNotEqual(before,rule_packages.source_fingerprint(self.path))

    def test_zip_explicit_rejection_and_link_never_followed(self):
        archive=self.root/'takeout.zip'
        with zipfile.ZipFile(archive,'w') as z:z.writestr('Takeout/My Activity/Gemini Apps/activity.json',json.dumps([row()]))
        with self.assertRaises(core.BackupValidationError):import_plan.find_selected_folders([archive])
        self.source([row()])
        with patch.object(Path,'is_symlink',return_value=True),self.assertRaises(core.BackupValidationError):gi.load(self.path,Counter())

    def test_rule_mapping_legacy_read_is_zero_write_and_snapshot_has_five(self):
        home=self.root/'rules';home.mkdir();path=home/'active.json'
        old={key:None for key in ('claude','gpt','deepseek','grok')}
        before=json.dumps(dict(mapping_format=1,active=old,previous=old)).encode();path.write_bytes(before)
        store=rule_packages.Store(home);snapshot=store.snapshot()
        self.assertEqual(len(snapshot.documents),5);self.assertEqual(path.read_bytes(),before)
        self.assertIn('gemini.takeout.v1',import_engine.CAPABILITIES)

    def test_shared_report_contains_counts_not_raw_html_urls_or_titles(self):
        self.source([row('Prompted PRIVATE_SENTINEL')]);collector=compat_reports.Collector(self.snap)
        with compat_reports.bind(collector):import_engine.load_conversations(self.path,Counter(),snapshot=self.snap)
        bundle=collector.finish({});doc=json.loads(bundle.shared_bytes);data=audit.audit_shared(doc,collector.trusted)
        self.assertEqual(doc['report_format'],2);self.assertEqual(doc['provider'],'gemini')
        self.assertEqual(doc['counts']['gemini']['activities'],1)
        for secret in (b'PRIVATE_SENTINEL',b'gemini.google.com',b'<p>',self.aid.encode()):self.assertNotIn(secret,data)

    def test_api_precise_import_restart_repeat_is_idempotent(self):
        self.source([row()]);api=self.api();api._pick_dir=lambda initial:self.input
        result=api.scan_import(dict(source='gemini',new_label='Gemini A'))
        self.assertNotIn('error_code',result,result);self.assertEqual(result['added'],1)
        aid=result['account_id'];before=self.disk.read_bytes();api._lib=None
        again=api.scan_import(dict(source='gemini',account_id=aid));self.assertNotIn('error_code',again,again)
        self.assertEqual(again['added'],0);self.assertEqual(self.disk.read_bytes(),before)
        self.assertEqual(len(api.get_conversations()),1)

    def test_api_bulk_plan_cancel_unknown_and_source_change_are_zero_primary_write(self):
        self.source([row()]);api=self.api();api._pick_dirs=lambda initial:[self.input]
        plan=api.scan_import();self.assertTrue(plan['needs_accounts']);self.assertFalse(self.disk.exists())
        api.cancel_pending_import();self.assertFalse(self.disk.exists())
        plan=api.scan_import();(self.input/'later.mp4').write_bytes(b'AAAA')
        result=api.commit_import_plan(plan['token'],[dict(key=r['key'],new_label='A') for r in plan['folders']])
        self.assertIn('error_code',result);self.assertFalse(self.disk.exists())
        api.cancel_pending_import();self.source([dict(row(),unknown='unsafe')]);result=api.scan_import()
        self.assertIn('error_code',result);self.assertFalse(self.disk.exists());self.assertFalse((self.disk.parent/'attachments').exists())

    def test_api_commit_failure_preserves_old_master(self):
        self.source([row()]);api=self.api();core.save_library(self.lib,self.disk);before=self.disk.read_bytes();api._pick_dir=lambda initial:self.input
        original=core.os.replace
        def fail(src,dst):
            if Path(dst)==self.disk:raise OSError('synthetic primary failure')
            return original(src,dst)
        with patch.object(core.os,'replace',side_effect=fail):result=api.scan_import(dict(source='gemini',account_id=self.aid))
        self.assertIn('error_code',result);self.assertEqual(self.disk.read_bytes(),before)
        self.assertEqual(core.load_library(self.disk).schema_version,2)

    def test_operation_only_api_import_succeeds_without_storing_non_chat_noise(self):
        self.source([row('Selected preferred draft',ids=(),html=None)]);api=self.api();api._pick_dir=lambda initial:self.input
        result=api.scan_import(dict(source='gemini',new_label='Events'))
        self.assertNotIn('error_code',result,result);self.assertEqual(result['added'],0)
        loaded=core.load_library(self.disk);self.assertEqual(len(loaded),0);self.assertEqual(loaded.schema_version,2)
        self.assertEqual(api.preview_export(dict(scope='source', src='gemini'))['error_code'], 'exportScopeEmpty')
        self.assertEqual(api.preview_export(dict(scope='source', src='grok'))['error_code'], 'exportScopeEmpty')

    def test_reading_links_are_bidirectional_and_account_scoped(self):
        a, b = '0000000000000001', '0000000000000002'
        self.source([row('Prompted Regular A', ids=(a,)),
                     row('Prompted Regular B', ids=(b,)),
                     row('Prompted Multi-ID', ids=(a,b), html=('<p>First</p>', '<p>Second</p>'))])
        api = self.api()
        api._pick_dir = lambda _: self.input
        first = api.scan_import(dict(source='gemini', new_label='First'))['account_id']
        second = api.scan_import(dict(source='gemini', new_label='Second'))['account_id']
        convs = [c for c in api.get_conversations() if c['account_id'] == first]
        pending_row = next(c for c in convs if c['uuid'].startswith('pending/'))
        pending = api.get_conversation(pending_row['id'])
        self.assertEqual({r['key'] for r in pending['gemini_links']}, {a, b})
        for related in pending['gemini_links']:
            reader = api.get_conversation(related['id'])
            self.assertEqual(reader['account_id'], first)
            self.assertEqual([link['id'] for link in reader['gemini_links']], [pending['id']])
        second_convs = {c['id'] for c in api.get_conversations() if c['account_id'] == second}
        self.assertFalse({c['id'] for c in convs} & second_convs)

    def test_precise_multiple_and_zip_rejection_then_explicit_file_with_diagnostics(self):
        import diagnostic_reports

        self.source([row('Prompted Private Sentinel'), row('Prompted Missing reply', html=None)])
        other = self.input/'another.json'
        other.write_bytes(self.path.read_bytes())
        api = self.api()
        api._pick_dir = lambda _: self.input
        opts = dict(source='gemini', new_label='Test')
        self.assertEqual(api.scan_import(opts)['error_code'], 'geminiMultipleInputs')
        self.assertFalse(self.disk.exists())
        archive = self.input/'takeout.zip'
        with zipfile.ZipFile(archive, 'w') as stream:
            stream.write(self.path, self.path.name)
        api._pick_gemini_file = lambda: archive
        self.assertEqual(api.scan_import(dict(opts,input_kind='file'))['error_code'], 'geminiExtractZip')
        self.assertFalse(self.disk.exists())
        api._pick_gemini_file = lambda: self.path
        imported = api.scan_import(dict(opts,input_kind='file'))
        self.assertNotIn('error_code', imported, imported)
        report = api.get_diagnostic_report()
        self.assertEqual(imported['diagnostic_report']['state'], 'saved')
        self.assertTrue(report['available'], report)
        self.assertNotIn('Private Sentinel', report['markdown'])
        self.assertIn('Gemini 导入计数', report['markdown'])
        doc = diagnostic_reports.parse(report['markdown'].encode('utf-8'))
        self.assertEqual(doc['structure']['validation']['gemini_activity_records'], 2)
        self.assertEqual(doc['import_report']['counts']['gemini']['without_html'], 1)
        self.assertEqual(doc['import_report']['counts']['gemini']['html_replies'], 1)

    def test_schema2_history_restore_keeps_gemini_conversations(self):
        lib,_=self.merge([row()]);core.save_library(lib,self.disk)
        newer,_=self.merge([row(),dict(row('Prompted New'),time='2026-01-03T00:00:00Z')],lib);core.save_library(newer,self.disk)
        import backup_manager,backup_restore
        state=backup_manager._load(self.disk);digest=hashlib.sha256(core.serialize_library(lib)).hexdigest()
        self.assertIn(digest,state['managed']);preview,restored=backup_restore.preview(self.disk,digest)
        self.assertEqual(restored.schema_version,2);self.assertEqual(len(restored),1)

    def test_fractional_and_offset_times_sort_by_instant(self):
        earlier=dict(row('Prompted earlier'),time='2026-01-02T03:04:05Z')
        later=dict(row('Prompted later'),time='2026-01-02T04:04:05.100+01:00')
        lib,_=self.merge([later,earlier]);messages=lib[0]['messages']
        self.assertEqual([m['blocks'][0]['text'] for m in messages if m['sender']=='human'],['earlier','later'])

    def test_old_report_format_remains_closed_and_readable(self):
        self.source([row()]);collector=compat_reports.Collector(self.snap)
        bundle=collector.finish({});doc=json.loads(bundle.shared_bytes)
        doc['report_format']=1;doc['counts'].pop('gemini')
        doc['rules']=[r for r in doc['rules'] if r['provider']!='gemini']
        trusted={k:copy.deepcopy(doc[k]) for k in ('software','engine','rules')}
        audit.audit_shared(doc,trusted)
        doc['provider']='gemini'
        with self.assertRaises(audit.ReportError):audit.audit_shared(doc,trusted)

    def test_scoped_views_do_not_pass_unrelated_account_conversations_to_export(self):
        lib,_=self.merge([row()]);lib,b=catalog.create_account(lib,'gemini','B')
        lib,_=core.merge_into_library(self.batch([row('Prompted PRIVATE_OTHER_ACCOUNT')]),lib,account_id=b['id'])
        chosen=[c for c in lib if c.get('account_id')==self.aid]
        view=catalog.subset(lib,chosen,dict(scope='selected'))
        self.assertEqual({c['account_id'] for c in view},{self.aid})
        self.assertNotIn('PRIVATE_OTHER_ACCOUNT',json.dumps(list(view)))
        other,_=core.merge_into_library([dict(uuid='claude',source='claude',messages=[])],lib)
        view=catalog.subset(other,[c for c in other if c['source']=='claude'],dict(scope='source',src='claude'))
        self.assertEqual({c['source'] for c in view},{'claude'})

    def test_long_activity_group_is_complete_and_raw_input_is_unchanged(self):
        rows=[dict(row('Prompted long '+str(n)),time=f'2026-01-02T03:{n//60:02}:{n%60:02}Z') for n in range(121)]
        self.source(rows);before=self.path.read_bytes();lib,_=core.merge_into_library(gi.load(self.path,Counter()),self.lib,account_id=self.aid)
        core.save_library(lib,self.disk);loaded=core.load_library(self.disk)
        self.assertEqual(len(loaded[0]['messages']),242);self.assertEqual(self.path.read_bytes(),before)

    def test_candidate_unknown_schema_is_not_silently_downgraded(self):
        for version in (4,True):
            lib=core.Archive(schema_version=version)
            with self.assertRaises(core.BackupValidationError):core.preflight_save(lib,self.disk)
        self.assertFalse(self.disk.exists())

    def test_rejected_known_product_has_private_safe_diagnostic_identity(self):
        self.source([dict(row('Prompted SECRET_ON_FAILURE'),unknown='PRIVATE_UNKNOWN')])
        collector=compat_reports.Collector(self.snap)
        with compat_reports.bind(collector):
            try:import_engine.load_conversations(self.path,Counter(),snapshot=self.snap)
            except core.BackupValidationError:pass
        doc=json.loads(collector.finish({}).shared_bytes)
        self.assertEqual(doc['provider'],'gemini')
        self.assertNotIn('PRIVATE_UNKNOWN',json.dumps(doc));self.assertNotIn('SECRET_ON_FAILURE',json.dumps(doc))

    def test_actual_cli_explicit_json_reimport_is_byte_idempotent(self):
        import cli
        self.source([row()]);core.save_library(self.lib,self.disk)
        changes=dict(ROOT=self.root,SRC_ROOT=self.root/'Takeout',LIBRARY=self.disk.parent,
                     DATA_JSON=self.disk,CHANGELOG=self.root/'CHANGELOG.md')
        with patch.multiple(cli,**changes),patch('sys.argv',['cli','--src',str(self.path),'--account-id',self.aid]):cli.main()
        before=self.disk.read_bytes()
        with patch.multiple(cli,**changes),patch('sys.argv',['cli','--src',str(self.path),'--account-id',self.aid]):cli.main()
        self.assertEqual(self.disk.read_bytes(),before);self.assertEqual(len(core.load_library(self.disk)),1)

    def test_reply_enrichment_without_repeated_file_metadata_keeps_attachment_evidence(self):
        before=dict(row(html=None),attachedFiles=['old.png']);lib,_=self.merge([before])
        rich,m=self.merge([row()],lib);self.assertEqual(m['updated'],1)
        self.assertEqual(len(rich[0]['messages']),2)
        self.assertEqual({b['gemini_reference']['reference'] for b in rich[0]['gemini']['unassigned_files']},{'old.png'})
        core.save_library(rich,self.disk);self.assertEqual(len(core.load_library(self.disk)[0]['gemini']['unassigned_files']),1)

if __name__=='__main__':unittest.main()

"""Synthetic privacy, corruption and bounded read-only behavior regressions."""
import copy
import json
from pathlib import Path
import socket
import stat
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import diagnostics as D

SECRET='PRIVATE_CANARY_person@example.invalid_C:/Users/PRIVATE_NAME/PRIVATE_TITLE'


def legacy():return [dict(account_uuid=SECRET,conversations_memory=SECRET,project_memories={SECRET:SECRET})]
def grok(senders=('human','ASSISTANT')):
    return dict(conversations=[dict(conversation=dict(id=SECRET,title=SECRET),responses=[
        dict(response=dict(sender=s,message=SECRET,_id=SECRET,conversation_id=SECRET,metadata={SECRET:SECRET})) for s in senders])],
        user={SECRET:SECRET},**{SECRET:SECRET})


class Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)

    def write(self,obj,name='PRIVATE_SOURCE.json'):
        p=self.root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(obj,ensure_ascii=False),encoding='utf-8');return p

    def check(self,p,provider='claude'):
        before={str(f):f.read_bytes() for f in self.root.rglob('*') if f.is_file()}
        with patch.object(socket,'socket',side_effect=AssertionError('Network forbidden')):
            r=D.diagnose(p,provider)
        text=D.report_text(r)
        self.assertNotIn('PRIVATE',text);self.assertNotIn('example.invalid',text);self.assertNotIn('C:/Users',text)
        self.assertNotIn('INTERNAL_DIAGNOSTIC_ERROR',r['issue_counts'])
        self.assertEqual(before,{str(f):f.read_bytes() for f in self.root.rglob('*') if f.is_file()})
        return r

    def test_legacy_private_text_and_dynamic_project_keys_are_never_emitted(self):
        r=self.check(self.write(legacy()))
        self.assertEqual(r['sections'][0]['legacy']['project_values'],1)
        self.assertEqual(r['sections'][0]['compatibility'],'supported_structure')
        self.assertNotIn('UNSUPPORTED_CLAUDE_MEMORY',r['issue_counts'])

    def test_modern_memories_private_names_paths_and_values(self):
        obj=dict(account_uuid=SECRET,memory_files=[dict(path='/projects/'+SECRET+'/index.md',content=SECRET),
            dict(path='/'+SECRET,scope='global',content=SECRET)],**{SECRET:SECRET})
        r=self.check(self.write(obj));self.assertEqual(r['sections'][0]['memory_files'],2)
        self.assertEqual(r['sections'][0]['scope_counts'],{'project':1,'global':1})

    def test_empty_memory_array_is_not_incorrectly_called_a_conversation_file(self):
        r=self.check(self.write([],name='memories.json'));self.assertEqual(r['sections'][0]['compatibility'],'supported_structure')

    def test_wrong_memory_files_type(self):
        r=self.check(self.write(dict(memory_files=SECRET)));self.assertIn('INVALID_MEMORY_FILE_LIST',r['issue_counts'])

    def test_modern_memory_nonobjects_unknown_scope_and_types(self):
        r=self.check(self.write(dict(memory_files=[SECRET,None,dict(path=None,content=12),dict(path='/memory.md',content=SECRET)])))
        self.assertEqual(r['sections'][0]['scope_counts'],{'non_object':2,'unknown':2})
        self.assertEqual(r['issue_counts']['UNKNOWN_CLAUDE_MEMORY_SCOPE'],2)
        self.assertEqual(r['issue_counts']['INVALID_MEMORY_RECORD'],2)
        self.assertEqual(r['issue_counts']['INVALID_MEMORY_PATH'],1)

    def test_project_and_memory_directory_hints_match_zip_members(self):
        project=dict(uuid=SECRET,name=SECRET,docs=[])
        memory=dict(memory_files=[dict(path='/projects/PRIVATE_PROJECT/memory.md',content=SECRET)])
        folder=self.root/'selected'
        a=self.write(project,'selected/projects/PRIVATE_PROJECT.json')
        b=self.write(memory,'selected/memories/PRIVATE_ACCOUNT.json')
        archive=self.root/'PRIVATE.zip'
        with zipfile.ZipFile(archive,'w') as z:
            z.writestr('projects/PRIVATE_PROJECT.json',a.read_bytes())
            z.writestr('memories/PRIVATE_ACCOUNT.json',b.read_bytes())
        directory=self.check(folder);zipped=self.check(archive)
        normalize=lambda r:sorted(({k:v for k,v in s.items() if k!='file_number'} for s in r['sections']),key=lambda s:s['kind'])
        self.assertEqual(normalize(directory),normalize(zipped))
        self.assertEqual(directory['issue_counts'],{})
        self.assertEqual(zipped['issue_counts'],{})
        self.assertEqual(self.check(a)['sections'][0]['kind'],'claude_projects')
        self.assertEqual(self.check(b)['sections'][0]['kind'],'claude_memories')

    def test_root_project_collections_match_direct_folder_and_zip_without_private_values(self):
        project=dict(uuid=SECRET,name=SECRET,description=SECRET,docs=[dict(uuid=SECRET,filename=SECRET,content=SECRET)])
        for obj,amount in ((project,1),([project,project],2),([],0)):
            with self.subTest(amount=amount,root=type(obj).__name__):
                p=self.write(obj,'selected/projects.json')
                direct=self.check(p);folder=self.check(p.parent)
                archive=self.root/'PRIVATE.zip'
                with zipfile.ZipFile(archive,'w') as z:z.writestr('projects.json',p.read_bytes())
                zipped=self.check(archive)
                self.assertEqual(direct['sections'],folder['sections'])
                self.assertEqual(direct['sections'],zipped['sections'])
                section=direct['sections'][0]
                self.assertEqual(section['kind'],'claude_projects')
                self.assertEqual(section['records'],amount)
                self.assertEqual(section['documents'],amount)
                self.assertEqual(direct['issue_counts'],{})
                if amount:
                    self.assertEqual(section['known_fields']['uuid'],{'string':amount})
                    self.assertEqual(section['document_fields']['content'],{'string':amount})

    def test_project_root_invalid_records_and_documents_are_visible_in_fixed_categories(self):
        for obj in (None,SECRET,2,[None],[[{}]],dict(uuid=SECRET,docs=SECRET),
                    dict(uuid=SECRET,docs=[SECRET])):
            with self.subTest(root=type(obj).__name__):
                r=self.check(self.write(obj,'selected/projects.json'))
                self.assertEqual(r['sections'][0]['kind'],'claude_projects')
                self.assertIn('INVALID_CLAUDE_PROJECTS',r['issue_counts'])

    def test_project_hint_takes_precedence_over_memory_lookalikes_and_empty_conversation_detection(self):
        obj=dict(uuid=SECRET,docs=[],memory_files=[])
        r=self.check(self.write(obj,'selected/projects.json'))
        self.assertEqual(r['sections'][0]['kind'],'claude_projects')
        self.assertNotIn('legacy',r['sections'][0])
        for name in ('projects.json','projects-000.json','nested/projects/PRIVATE.json'):
            self.assertEqual(D.select(name,'claude'),'claude_projects')
        self.assertIsNone(D.select('users.json','claude'))

    def test_memory_shapes_distinguish_layouts_without_original_paths(self):
        paths=['/projects/PRIVATE_PROJECT/index.md','projects/PRIVATE_PROJECT/raw.json',
               '/memories/PRIVATE_PROJECT.md','conversations/PRIVATE_CONVERSATION/data.txt',
               '/PRIVATE_TITLE.md','private/PRIVATE_TITLE.md','private/PRIVATE_NO_SUFFIX',
               'C:\\PRIVATE_NAME\\PRIVATE_TITLE.md','//PRIVATE_SERVER/PRIVATE_SHARE/file', '', None]
        obj=dict(project_memories={'PRIVATE_PROJECT':SECRET},memory_files=[dict(path=p,content=SECRET) for p in paths])
        r=self.check(self.write(obj));s=r['sections'][0]['memory_structure']
        self.assertEqual(s['path_layout_counts'],dict(project_markdown=1,projects_other=1,memories_prefix=1,
            conversations_prefix=1,root_markdown=1,other_markdown=1,other_path=1,windows_path=2,empty=1,non_string=1))
        self.assertEqual(s['path_root_counts'],dict(posix_absolute=3,relative=4,windows_drive=1,unc=1,empty=1,non_string=1))
        self.assertEqual(s['project_key_relation_counts']['path_segment_match'],2)
        self.assertEqual(s['project_key_relation_counts']['path_stem_match'],1)
        self.assertEqual(sum(s['path_segment_counts'].values()),len(paths))
        self.assertEqual(s['record_fields']['path'],{'string':10,'null':1})

    def test_memory_scope_categories_are_explicit_and_do_not_guess(self):
        values=['global','project','GLOBAL',None,False,1,[],{SECRET:SECRET}]
        rows=[dict(path='/PRIVATE.md',content=SECRET,scope=s) for s in values]+[dict(path='/PRIVATE.md',content=SECRET)]
        r=self.check(self.write(dict(memory_files=rows)))
        self.assertEqual(r['sections'][0]['scope_counts'],{'global':1,'unknown':8})
        self.assertEqual(r['issue_counts']['UNKNOWN_CLAUDE_MEMORY_SCOPE'],8)
        self.assertEqual(r['sections'][0]['memory_structure']['scope_value_counts'],
            {'global':1,'project':1,'other_string':1,'null':1,'boolean':1,'number':1,'array':1,'object':1,'missing':1})

    def test_memory_path_validation_never_exposes_bad_path(self):
        rows=[dict(path=p,content=SECRET,scope='global') for p in
              ('../PRIVATE.md','/projects/PRIVATE/../PRIVATE.md','PRIVATE\\memory.md','PRIVATE\x00.md',None,'')]
        r=self.check(self.write(dict(memory_files=rows)))
        self.assertEqual(r['issue_counts']['INVALID_MEMORY_PATH'],len(rows))
        self.assertNotIn('UNKNOWN_CLAUDE_MEMORY_SCOPE',r['issue_counts'])

    def test_project_key_correlations_use_only_fixed_relation_counters(self):
        obj=dict(project_memories={'PRIVATE_PROJECT':SECRET},memory_files=[
            dict(path='/projects/PRIVATE_PROJECT/PRIVATE_PROJECT.md',content=SECRET,project_id='PRIVATE_PROJECT'),
            dict(path='/memories/PRIVATE_PROJECT.md',content=SECRET,project_uuid='PRIVATE_PROJECT')])
        r=self.check(self.write(obj));s=r['sections'][0]['memory_structure']
        self.assertEqual(s['project_key_relation_counts'],dict(both_matches=1,path_stem_match=1))
        self.assertEqual(s['record_fields']['project_id'],{'string':1})
        self.assertEqual(s['record_fields']['project_uuid'],{'string':1})

    def test_unknown_scope_has_visible_issue_and_saves_current_format(self):
        p=self.write(dict(memory_files=[dict(path='/memories/PRIVATE_PROJECT.md',content=SECRET)]))
        r=self.check(p);self.assertEqual(r['tool_version'],'0.1.2');self.assertEqual(r['report_format'],4)
        self.assertEqual(r['status'],'concerns_found')
        self.assertEqual(r['issue_counts'],{'UNKNOWN_CLAUDE_MEMORY_SCOPE':1,'UNSUPPORTED_CLAUDE_MEMORY':1})
        target=self.root/'saved.json';D.save_report(r,target,p)
        self.assertEqual(json.loads(target.read_text(encoding='utf-8')),r)

    def test_memory_shape_audit_refuses_raw_keys_and_path_values(self):
        r=self.check(self.write(dict(memory_files=[dict(path='/PRIVATE.md',content=SECRET)])))
        for key in ('path_layout_counts','project_key_relation_counts'):
            broken=copy.deepcopy(r);broken['sections'][0]['memory_structure'][key][SECRET]=1
            with self.assertRaises(ValueError):D.report_text(broken)
        broken=copy.deepcopy(r);broken['sections'][0]['memory_structure']['path_layout_counts']={'other_path':SECRET}
        with self.assertRaises(ValueError):D.report_text(broken)

    def test_claude_conversation_private_block_type_is_hidden(self):
        obj=[dict(uuid=SECRET,name=SECRET,chat_messages=[dict(sender='human',content=[dict(type=SECRET,text=SECRET),dict(type={},text=SECRET)])])]
        r=self.check(self.write(obj));self.assertEqual(r['sections'][0]['block_type_counts'],{'other':2})

    def test_claude_messages_must_be_array(self):
        r=self.check(self.write([dict(chat_messages=SECRET)],'conversations.json'))
        self.assertIn('INVALID_CLAUDE_MESSAGES',r['issue_counts'])

    def test_grok_original_roles(self):
        r=self.check(self.write(grok()),'grok');self.assertEqual(r['status'],'structure_checked')
        self.assertEqual(r['sections'][0]['role_counts'],{'human':1,'ASSISTANT':1})

    def test_grok_aliases_and_unknown_role_literals(self):
        r=self.check(self.write(grok(('human','assistant','HUMAN',SECRET))),'grok')
        self.assertEqual(r['issue_counts']['UNKNOWN_GROK_SENDER'],2)
        self.assertEqual(r['sections'][0]['role_counts']['other_string'],1)
        self.assertEqual(r['issues'][0]['conversation_number'],1);self.assertEqual(r['issues'][0]['message_number'],3)

    def test_grok_unexpected_role_value_types(self):
        r=self.check(self.write(grok((None,[],{SECRET:SECRET},1,False))),'grok')
        self.assertEqual(r['issue_counts']['UNKNOWN_GROK_SENDER'],5)
        self.assertEqual(r['sections'][0]['role_counts'],{'null':1,'array':1,'object':1,'number':1,'boolean':1})

    def test_grok_other_shapes_and_missing_fields_are_reported(self):
        obj=dict(conversations=[None,dict(conversation={},responses=None),dict(conversation={},responses=[None,dict(response=[])])])
        r=self.check(self.write(obj),'grok');self.assertIn('INVALID_GROK_CONVERSATION',r['issue_counts'])
        self.assertIn('INVALID_GROK_RESPONSE',r['issue_counts'])

    def test_invalid_root_reports_only_fixed_error(self):
        r=self.check(self.write({SECRET:SECRET}),'grok');self.assertIn('UNSUPPORTED_GROK_ROOT',r['issue_counts'])

    def test_json_parse_errors_do_not_expose_exception_context(self):
        p=self.root/'PRIVATE_BAD.json';p.write_text('{"PRIVATE_NAME":"PRIVATE_BODY',encoding='utf-8')
        r=self.check(p);self.assertIn('INVALID_JSON',r['issue_counts'])

    def test_duplicate_keys_and_nan_are_refused(self):
        p=self.root/'PRIVATE_BAD.json'
        p.write_text('{"PRIVATE":1,"PRIVATE":2}',encoding='utf-8')
        self.assertIn('JSON_DUPLICATE_KEYS',self.check(p)['issue_counts'])
        p.write_text('{"PRIVATE":NaN}',encoding='utf-8');self.assertIn('INVALID_JSON',self.check(p)['issue_counts'])

    def test_utf8_bom(self):
        p=self.root/'memories.json';p.write_text(json.dumps(legacy()),encoding='utf-8-sig')
        self.assertEqual(self.check(p)['sections'][0]['compatibility'],'supported_structure')

    def test_zip_selected_json_crc_only_and_no_extraction(self):
        p=self.root/'PRIVATE_ARCHIVE.zip'
        with zipfile.ZipFile(p,'w') as z:
            z.writestr('memories/PRIVATE_ACCOUNT.json',json.dumps(dict(memory_files=[])))
            z.writestr('users.json',b'PRIVATE_ACCOUNT invalid JSON')
            z.writestr('login_history.json',b'PRIVATE_LOGIN invalid JSON')
        r=self.check(p);self.assertEqual(r['counts']['files_examined'],1)
        self.assertEqual(len(list(self.root.iterdir())),1)

    def test_grok_zip_and_nested_folder_are_equivalent(self):
        folder=self.root/'selected';p=self.write(grok(), 'selected/nested/prod-grok-backend.json')
        zipped=self.root/'PRIVATE.zip'
        with zipfile.ZipFile(zipped,'w') as z:z.writestr('ttl/30d/PRIVATE_BATCH/prod-grok-backend.json',p.read_bytes())
        a=self.check(folder,'grok');b=self.check(zipped,'grok')
        self.assertEqual(a['sections'],b['sections'])

    def test_multiple_grok_backends_in_folder_are_visible(self):
        self.write(grok(),'selected/a/prod-grok-backend.json');self.write(grok(),'selected/b/prod-grok-backend.json')
        r=self.check(self.root/'selected','grok');self.assertIn('MULTIPLE_GROK_BACKENDS',r['issue_counts'])

    def test_zip_traversal_and_symbolic_member_are_refused(self):
        p=self.root/'PRIVATE.zip'
        for name in ('../prod-grok-backend.json','C:/PRIVATE/prod-grok-backend.json'):
            with zipfile.ZipFile(p,'w') as z:z.writestr(name,json.dumps(grok()))
            self.assertIn('ZIP_LAYOUT_REFUSED',self.check(p,'grok')['issue_counts'])
        member=zipfile.ZipInfo('prod-grok-backend.json');member.external_attr=(stat.S_IFLNK|0o777)<<16
        with zipfile.ZipFile(p,'w') as z:z.writestr(member,'PRIVATE_LINK')
        self.assertIn('ZIP_LAYOUT_REFUSED',self.check(p,'grok')['issue_counts'])

    def test_corrupt_archive_and_selected_member_crc(self):
        p=self.root/'PRIVATE.zip';p.write_bytes(b'PRIVATE_INVALID_ZIP')
        self.assertIn('INVALID_ZIP',self.check(p,'grok')['issue_counts'])
        body=json.dumps(grok()).encode()
        with zipfile.ZipFile(p,'w',compression=zipfile.ZIP_STORED) as z:z.writestr('prod-grok-backend.json',body)
        raw=p.read_bytes();offset=raw.index(body);p.write_bytes(raw[:offset]+bytes([raw[offset]^1])+raw[offset+1:])
        self.assertIn('INVALID_ZIP',self.check(p,'grok')['issue_counts'])

    def test_selected_input_link_and_remote_input_refused(self):
        p=self.write(grok())
        with patch.object(D,'linked',return_value=True):self.assertIn('INPUT_LINK_REFUSED',D.diagnose(p,'grok')['issue_counts'])
        self.assertIn('INPUT_REMOTE_REFUSED',D.diagnose('\\\\PRIVATE_SERVER/PRIVATE_SHARE','grok')['issue_counts'])

    def test_size_total_file_and_entry_limits(self):
        p=self.write(grok())
        with patch.object(D,'MAX_JSON',1):self.assertIn('FILE_TOO_LARGE',self.check(p,'grok')['issue_counts'])
        with patch.object(D,'MAX_TOTAL',1):self.assertIn('TOTAL_LIMIT_REACHED',self.check(p,'grok')['issue_counts'])
        with patch.object(D,'MAX_FILES',0):self.assertIn('FILE_LIMIT_REACHED',self.check(p,'grok')['issue_counts'])
        self.write(grok(),'selected/prod-grok-backend.json')
        with patch.object(D,'MAX_ENTRIES',0):self.assertIn('ENTRY_LIMIT_REACHED',self.check(self.root/'selected','grok')['issue_counts'])

    def test_issue_output_is_bounded(self):
        r=self.check(self.write(grok((SECRET,)*90)),'grok')
        self.assertEqual(r['counts']['issues'],90);self.assertEqual(len(r['issues']),D.MAX_ISSUES)

    def test_report_audit_rejects_new_keys_or_values(self):
        r=self.check(self.write(grok()),'grok')
        for mutate in (lambda d:d.update({SECRET:1}),lambda d:d.update(privacy=SECRET)):
            broken=copy.deepcopy(r);mutate(broken)
            with self.assertRaises(ValueError):D.report_text(broken)

    def test_save_exact_preview_no_overwrite_and_not_inside_source_folder(self):
        p=self.write(grok(),'selected/prod-grok-backend.json');folder=p.parent;r=self.check(folder,'grok')
        report=self.root/'report.json';D.save_report(r,report,folder)
        self.assertEqual(report.read_text(encoding='utf-8'),D.report_text(r))
        with self.assertRaises(FileExistsError):D.save_report(r,report,folder)
        with self.assertRaises(ValueError):D.save_report(r,folder/'report.json',folder)
        other=self.root/'other';other.mkdir()
        with self.assertRaises(ValueError):D.save_report(r,other/'../selected/report.json',folder)
        self.assertFalse((folder/'report.json').exists())

    def test_no_relevant_files_or_missing_input(self):
        folder=self.root/'empty';folder.mkdir();(folder/'users.json').write_text('PRIVATE',encoding='utf-8')
        self.assertIn('NO_RELEVANT_JSON',self.check(folder)['issue_counts'])
        self.assertIn('INPUT_UNREADABLE',self.check(self.root/'PRIVATE_MISSING.json')['issue_counts'])


if __name__=='__main__':unittest.main()

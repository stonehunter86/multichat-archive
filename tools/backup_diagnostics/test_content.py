"""Unknown/main-chain fidelity, fixed report privacy, bounded local-only details."""
import ast
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import socket
import diagnostics as D
import claude_content as C
import baseline_141 as B

BODY='BODY_PRIVATE_NEVER_DISPLAY'
TYPE='unreviewed_synthetic_type'

def msg(uid,parent=None,typ='text',**extra):
    return dict(uuid=uid,parent_message_uuid=parent,sender='human',content=[dict(type=typ,text=BODY,**extra)])
def conv(messages):return [dict(uuid='PRIVATE_CONVERSATION',name=BODY,chat_messages=messages)]

class ContentTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
    def run_case(self,obj,name='conversations.json'):
        source=self.root/name;source.write_text(json.dumps(obj),encoding='utf-8');original=source.read_bytes();local=[]
        with patch.object(socket,'socket',side_effect=AssertionError('No network')):report=D.diagnose(source,'claude',local)
        serialized=D.report_text(report);self.assertNotIn(BODY,serialized);self.assertNotIn(TYPE,serialized)
        self.assertNotIn('PRIVATE_CONVERSATION',serialized);self.assertNotIn('INTERNAL_DIAGNOSTIC_ERROR',report['issue_counts'])
        self.assertEqual(source.read_bytes(),original)
        return report,local
    def analysis(self,r):return r['sections'][0]['content_analysis']

    def test_reviewed_function_asts_and_manifest_match_delivered_main_sources(self):
        folder=Path(D.__file__).parent;repo=folder.parents[1]
        manifest=json.loads((folder/'baseline_manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(manifest['build_id'],'20261028-import-ui-141')
        self.assertEqual(hashlib.sha256((folder/'baseline_141.py').read_bytes()).hexdigest(),manifest['baseline_sha256'])
        baseline=ast.parse((folder/'baseline_141.py').read_text(encoding='utf-8'))
        for filename,names in [('v2/core.py',['_build_main_chain','_clean_message']),('v2/catalog.py',['text','_memory_rows'])]:
            source=ast.parse((repo/filename).read_text(encoding='utf-8'))
            self.assertEqual(hashlib.sha256((repo/filename).read_bytes()).hexdigest(),manifest['source_sha256'][filename])
            for name in names:
                original=next(n for n in source.body if isinstance(n,ast.FunctionDef) and n.name==name)
                frozen=next(n for n in baseline.body if isinstance(n,ast.FunctionDef) and n.name==name)
                self.assertEqual(ast.dump(original),ast.dump(frozen))
        catalog=ast.parse((repo/'v2/catalog.py').read_text(encoding='utf-8'))
        loader=next(n for n in catalog.body if isinstance(n,ast.FunctionDef) and n.name=='load_supplements')
        loop=next(n for n in ast.walk(loader) if isinstance(n,ast.For) and isinstance(n.target,ast.Name) and n.target.id=='obj')
        frozen=next(n for n in baseline.body if isinstance(n,ast.FunctionDef) and n.name=='project_rows')
        self.assertEqual(ast.dump(loop),ast.dump(next(n for n in frozen.body if isinstance(n,ast.For))))

    def test_all_main_branch_counts_and_positions_match_selected_last_child(self):
        messages=[msg('root'),msg('old','root',TYPE),msg('selected','root',TYPE)]
        r,local=self.run_case(conv(messages));a=self.analysis(r)
        self.assertEqual((a['unknown_all'],a['unknown_main'],a['unknown_branch'],a['blocking_unknown']),(2,1,1,1))
        self.assertEqual((a['messages_main'],a['messages_branch']),(2,1))
        self.assertEqual(a['groups'][0]['positions'],[dict(conversation_number=1,message_number=2,block_number=1,chain='branch'),dict(conversation_number=1,message_number=3,block_number=1,chain='main')])
        self.assertIn(TYPE,C.local_text(r,local));self.assertNotIn(BODY,C.local_text(r,local))
        self.assertIn('UNKNOWN_CLAUDE_MAIN_BLOCK',r['issue_counts'])

    def test_unknown_branch_alone_is_not_main_unknown_block(self):
        r,_=self.run_case(conv([msg('root'),msg('old','root',TYPE),msg('selected','root')]))
        a=self.analysis(r);self.assertEqual(a['blocking_unknown'],0);self.assertEqual(a['unknown_branch'],1)
        self.assertNotIn('UNKNOWN_CLAUDE_MAIN_BLOCK',r['issue_counts']);self.assertIn('UNKNOWN_CLAUDE_BRANCH_BLOCK',r['issue_counts'])

    def test_last_root_and_short_chain_full_fallback_follow_original(self):
        cases=[[msg('first',None,TYPE),msg('child','first'),msg('last',None)],
               [dict(sender='human',content=[dict(type=TYPE)]),dict(sender='assistant',content=[dict(type=TYPE)])],[]]
        for rows in cases:
            with self.subTest(size=len(rows)):
                chosen,mode=C.selected_messages(rows);self.assertEqual(chosen,B._build_main_chain(rows))
                r,_=self.run_case(conv(rows));a=self.analysis(r)
                counts=D.Counter()
                for m in chosen:B._clean_message(m,counts)
                expected=sum(v for k,v in counts.items() if isinstance(k,str) and k.startswith('unknown:'))
                self.assertEqual(a['blocking_unknown'],expected)

    def test_cycle_from_duplicate_uuid_is_bounded_and_unclassified_not_declared_branch(self):
        rows=[msg('a'),msg('b','a',TYPE),msg('a','b',TYPE)]
        r,_=self.run_case(conv(rows));a=self.analysis(r)
        self.assertEqual(a['selection_counts'],{'unavailable':1});self.assertEqual(a['unknown_unclassified'],2)
        self.assertEqual(a['blocking_unknown'],0);self.assertIn('CLAUDE_CHAIN_UNAVAILABLE',r['issue_counts'])

    def test_unhashable_parent_and_nonobject_messages_do_not_crash_or_leak(self):
        for rows in ([msg('a',[])],[BODY,msg('a',None,TYPE)]):
            r,_=self.run_case(conv(rows));self.assertIn('CLAUDE_CHAIN_UNAVAILABLE',r['issue_counts'])

    def test_invalid_content_and_type_are_distinguished_from_successful_unknown_validation(self):
        for content in ({'type':TYPE},[dict(type={BODY:BODY})],[BODY]):
            m=msg('a');m['content']=content;r,_=self.run_case(conv([m]));a=self.analysis(r)
            self.assertEqual(a['normalization_errors'],1);self.assertIn('INVALID_CLAUDE_CONTENT',r['issue_counts'])
            self.assertNotIn('UNKNOWN_CLAUDE_MAIN_BLOCK',r['issue_counts'])

    def test_fixed_field_types_and_private_dynamic_keys_only_local(self):
        r,local=self.run_case(conv([msg('a',None,TYPE,**{'PRIVATE_DYNAMIC_FIELD':{'secret':BODY},'input':[BODY]})]))
        group=self.analysis(r)['groups'][0]
        self.assertEqual(group['known_fields']['text'],{'string':1});self.assertEqual(group['known_fields']['input'],{'array':1})
        self.assertEqual(group['other_field_types'],{'object':1})
        public=D.report_text(r);self.assertNotIn('PRIVATE_DYNAMIC_FIELD',public)
        preview=C.local_text(r,local);self.assertIn('PRIVATE_DYNAMIC_FIELD',preview);self.assertNotIn(BODY,preview);self.assertNotIn('"secret"',preview)

    def test_unknown_type_control_characters_are_escaped_in_local_display(self):
        typ=TYPE+'\n<script>\x00';r,local=self.run_case(conv([msg('a',None,typ)]));display=C.local_text(r,local)
        self.assertIn('\\n',display);self.assertNotIn('\x00',display);self.assertNotIn(typ,D.report_text(r))

    def test_unknown_groups_locations_and_local_fields_have_bounds_without_losing_totals(self):
        blocks=[dict(type=TYPE+str(i),**{'field'+str(k):BODY for k in range(50)}) for i in range(90)]
        row=msg('a');row['content']=blocks;r,local=self.run_case(conv([row]));a=self.analysis(r)
        self.assertEqual(a['unknown_all'],90);self.assertEqual(a['blocking_unknown'],90)
        self.assertEqual(len(a['groups']),C.MAX_GROUPS);self.assertEqual(a['unlisted_unknown_blocks'],90-C.MAX_GROUPS)
        self.assertEqual(sum(len(g['positions']) for g in a['groups']),C.MAX_POSITIONS)
        self.assertTrue(all(len(d['fields'])<=C.MAX_FIELDS for d in local));self.assertTrue(local[0]['fields_truncated'])

    def test_local_group_limit_applies_across_files_and_report_remains_safe(self):
        folder=self.root/'selected';folder.mkdir()
        for i in range(3):
            messages=[msg('m'+str(j),None,TYPE+str(j)) for j in range(50)]
            (folder/('conversations-'+str(i)+'.json')).write_text(json.dumps(conv(messages)),encoding='utf-8')
        local=[];r=D.diagnose(folder,'claude',local);self.assertEqual(len(local),C.MAX_GROUPS)
        self.assertNotIn(TYPE,D.report_text(r));self.assertIn('最多显示64组',C.local_text(r,local))

    def test_known_ignorable_and_tool_blocks_are_not_new_unknowns(self):
        rows=[msg('a',None,'injected_prompt_block'),msg('b','a','tool_use',name='create_file',input=dict(path='synthetic.txt',file_text=BODY))]
        r,_=self.run_case(conv(rows));self.assertEqual(self.analysis(r)['blocking_unknown'],0)

    def test_reviewed_legacy_and_classified_memories_do_not_get_obsolete_incompatibility(self):
        cases=[[dict(conversations_memory=BODY,project_memories={'p':BODY})],[],
               dict(memory_files=[dict(path='/profile.md',content=BODY),dict(path='/areas/synthetic.md',content=BODY)])]
        for obj in cases:
            r,_=self.run_case(obj,'memories.json');self.assertEqual(r['sections'][0]['compatibility'],'supported_structure')
            self.assertNotIn('UNSUPPORTED_CLAUDE_MEMORY',r['issue_counts']);self.assertNotIn('UNKNOWN_CLAUDE_MEMORY_SCOPE',r['issue_counts'])

    def test_project_baseline_rejects_missing_uuid_invalid_document_and_malformed_collection(self):
        for obj in ([dict(uuid='p',docs=[dict(uuid='d',content=12)])],dict(docs=[]),{'projects':[]}):
            r,_=self.run_case(obj,'projects.json');self.assertEqual(r['sections'][0]['compatibility'],'rejected_structure')
            self.assertIn('INVALID_CLAUDE_PROJECTS',r['issue_counts'])

    def test_saved_report_is_identical_with_or_without_local_detail_collection(self):
        obj=conv([msg('a',None,TYPE)]);r,local=self.run_case(obj)
        no_local=D.diagnose(self.root/'conversations.json','claude');self.assertEqual(r,no_local)
        target=self.root/'report.json';D.save_report(r,target,self.root/'conversations.json')
        self.assertNotIn(TYPE,target.read_text(encoding='utf-8'));self.assertEqual(json.loads(target.read_text(encoding='utf-8')),r)

    def test_stages_separate_missing_project_coverage_and_unknown_content(self):
        r,_=self.run_case(conv([msg('a',None,TYPE)]));checks=r['claude_checks']
        self.assertEqual(checks['content'],'blocked_by_unknown');self.assertEqual(checks['blocking_unknown'],1)
        self.assertEqual(checks['projects'],'not_examined');self.assertEqual(checks['memories'],'not_examined')
        self.assertEqual(checks['read_status'],'read_completed')

    def test_branch_only_and_incomplete_chain_are_not_claimed_as_unknown_main_failure(self):
        r,_=self.run_case(conv([msg('root'),msg('branch','root',TYPE),msg('last','root')]))
        self.assertEqual(r['claude_checks']['content'],'supported_structure');self.assertEqual(r['claude_checks']['unknown_branch'],1)
        r,_=self.run_case(conv([msg('a'),msg('b','a'),msg('a','b',TYPE)]))
        self.assertEqual(r['claude_checks']['content'],'incomplete')

if __name__=='__main__':unittest.main()

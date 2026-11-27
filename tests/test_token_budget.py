"""Exact reviewed metadata and shared preflight/transaction boundaries."""
import io,json,sys,unittest
from unittest.mock import patch
from collections import Counter
import core,import_plan
import test_import as f
from pathlib import Path

def budget(value=123.5):
    return dict(type='token_budget',remaining=value,start_timestamp=None,stop_timestamp=None,flags=None)

class TokenBudgetTests(unittest.TestCase):
    setUp=f.ImportTests.setUp
    json_file=f.ImportTests.json_file
    snapshot=f.ImportTests.snapshot
    api=f.ImportTests.api
    cli=f.ImportTests.cli
    assert_only_failure_record=f.ImportTests.assert_only_failure_record

def mixed(blocks):
    row=f.claude();row['chat_messages'][0]['content']=blocks;return row

def test_exact_numeric_metadata_and_mixed_content(self):
    for value in [0,-1,1.25,10**1000]:
        st=Counter();row=core.normalize_claude(mixed([dict(type='text',text='before'),budget(value),dict(type='thinking',thinking='thought'),dict(type='tool_use',name='tool'),dict(type='tool_result'),dict(type='text',text='after')]),st)
        self.assertEqual([b['t'] for b in row['messages'][0]['blocks']],['text','thinking','tool','text'])
        self.assertEqual(st['metadata:token_budget'],1);self.assertFalse(core.unknown_blocks(st))

def test_metadata_only_and_504_count_no_body_fabrication(self):
    st=Counter();row=core.normalize_claude(mixed([budget() for _ in range(504)]),st)
    self.assertEqual(row['messages'][0]['blocks'],[]);self.assertEqual(st['metadata:token_budget'],504)
    self.assertFalse(core.unknown_blocks(st));self.assertNotIn('token_budget',json.dumps(row))

def variants():
    result=[budget(v) for v in [True,False,None,'1',[],{},float('nan'),float('inf'),-float('inf')]]
    for key in budget():
        b=budget();del b[key];result.append(b)
    result += [dict(budget(),text='must not be discarded'),dict(budget(),future=None)]
    for key in ['start_timestamp','stop_timestamp','flags']:
        for v in [False,0,'',[],{}]:result.append(dict(budget(),**{key:v}))
    return result

def test_all_unverified_variants_and_other_unknown_remain_blocking(self):
    for b in variants()+[dict(type='future_metadata')]:
        with self.subTest(block=b):
            st=Counter();core.normalize_claude(mixed([b]),st);self.assertTrue(core.unknown_blocks(st))
    st=Counter();core.normalize_claude(mixed([budget(),dict(type='future_metadata')]),st)
    self.assertEqual(core.unknown_blocks(st),{'future_metadata':1})

def test_branch_and_both_fallback_chains_preserve_selection(self):
    row=mixed([]);root=dict(uuid='root',sender='human',content=[budget(),dict(type='text',text='root')])
    old=dict(uuid='old',parent_message_uuid='root',sender='assistant',content=[dict(type='future')])
    new=dict(uuid='new',parent_message_uuid='root',sender='assistant',content=[budget(),dict(type='text',text='selected')])
    row['chat_messages']=[root,old,new];st=Counter();clean=core.normalize_claude(row,st)
    self.assertEqual(len(clean['messages']),2);self.assertFalse(core.unknown_blocks(st));self.assertEqual(st['metadata:token_budget'],2)
    for messages in [[dict(root,parent_message_uuid='new'),dict(new,parent_message_uuid='root')],[dict(root),dict(new,parent_message_uuid=None)]]:
        row['chat_messages']=messages;st=Counter();clean=core.normalize_claude(row,st)
        self.assertEqual(len(clean['messages']),2);self.assertEqual(st['metadata:token_budget'],2)

def test_actual_plan_commit_repeat_restart_and_source_unchanged(self):
    self.json_file('conversations.json',[mixed([budget() for _ in range(504)]+[dict(type='text',text='budget needle')])])
    before=(self.src/'conversations.json').read_bytes();api,calls=self.api();plan=api.scan_import()
    self.assertNotIn('error_code',plan,plan)
    result=api.commit_import_plan(plan['token'],[dict(key=r['key'],new_label='Reviewed') for r in plan['folders']])
    self.assertNotIn('error_code',result,result);self.assertEqual(result['added'],1)
    data=api._library.__globals__['DATA_JSON'];saved=data.read_bytes();account=api.get_catalog()['accounts'][0];again=api.scan_and_merge(account['id'])
    self.assertNotIn('error_code',again,again);self.assertEqual(again['skipped'],1)
    self.assertEqual(data.read_bytes(),saved);self.assertEqual((self.src/'conversations.json').read_bytes(),before)
    fresh,_=self.api();self.assertEqual(len(fresh.search('budget needle')),1)
    self.assertEqual(core.load_library(data)[0]['messages'][0]['blocks'],[dict(t='text',text='budget needle')])

def test_invalid_plan_and_direct_import_no_archive_or_accounts_written(self):
    for b in variants():
        self.json_file('conversations.json',[mixed([budget(),b])]);api,calls=self.api();before=self.snapshot()
        self.assertIn('error_code',api.scan_import())
        before={k:v for k,v in self.snapshot().items() if Path(k).parts[0] not in ('operations','diagnostics')}
        result=api.scan_and_merge();self.assertEqual(result.get('error_code'),'unknownBlocks',result)
        self.assertEqual({k:v for k,v in self.snapshot().items() if Path(k).parts[0] not in ('operations','diagnostics')},before);self.assertFalse(calls)
        self.assertEqual(result['diagnostic_report']['state'],'saved')

def test_cli_shared_rule_success_and_refusal_without_output_writes(self):
    self.json_file('conversations.json',[mixed([budget(),dict(type='text',text='cli body')])]);cli=self.cli()
    with patch.object(sys,'argv',['cli.py','--src',str(self.src)]),patch.object(sys,'stdout',io.StringIO()):cli.main()
    self.assertEqual(core.load_library(cli.DATA_JSON)[0]['messages'][0]['blocks'],[dict(t='text',text='cli body')])
    self.json_file('conversations.json',[mixed([dict(budget(),extra='body')])]);before=self.snapshot()
    with patch.object(sys,'argv',['cli.py','--src',str(self.src)]),patch.object(sys,'stdout',io.StringIO()),self.assertRaises(SystemExit):cli.main()
    self.assertEqual(self.snapshot(),before)

for fn in [test_exact_numeric_metadata_and_mixed_content,test_metadata_only_and_504_count_no_body_fabrication,test_all_unverified_variants_and_other_unknown_remain_blocking,test_branch_and_both_fallback_chains_preserve_selection,test_actual_plan_commit_repeat_restart_and_source_unchanged,test_invalid_plan_and_direct_import_no_archive_or_accounts_written,test_cli_shared_rule_success_and_refusal_without_output_writes]:
    setattr(TokenBudgetTests,fn.__name__,fn)

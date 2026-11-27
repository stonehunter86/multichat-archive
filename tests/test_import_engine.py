"""T11 fixed operations: full legacy outputs, restricted data, shared snapshots."""
import copy
import itertools
import json
import os
import subprocess
import sys
import unittest
from collections import Counter
from dataclasses import FrozenInstanceError, replace
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'v2'))
import core
import grok_import
import import_engine as engine
import import_rules as rules
import import_plan
import test_import as fixtures


def candidate(provider, change):
    snapshot = engine.capture()
    docs = [json.loads(data) for data in snapshot.documents]
    change(next(d for d in docs if d['provider'] == provider))
    return replace(snapshot, documents=tuple(rules.canonical(d) for d in docs))


class EngineTests(unittest.TestCase):
    def test_full_four_platform_baseline(self):
        fixture = json.loads((ROOT/'tests/fixtures/t11-adapters.json').read_text(encoding='utf-8'))
        for case, old in zip(fixture['cases'], fixture['results']):
            with self.subTest(case=case['case_id']):
                stats = Counter(); result = None; code = None; accepted = True
                try:
                    result = engine.normalize(case['provider'], copy.deepcopy(case['input']), stats)
                    if core.unknown_blocks(stats):
                        accepted = False; code = 'UNKNOWN_CONTENT'
                except core.BackupValidationError:
                    accepted = False; code = 'INPUT_REJECTED'
                self.assertEqual(result, old['normalized'])
                self.assertEqual(dict(stats), old['stats'])
                self.assertEqual((accepted, code), (old['accepted'], old['error_code']))

    def test_provider_priority_all_presence_combinations(self):
        for flags in itertools.product((False, True), repeat=3):
            row = {k:None for k, present in zip(('chat_messages','mapping','current_node'),flags) if present}
            if flags[0]: expected = 'claude'
            elif flags[1]: expected = 'gpt' if flags[2] else 'deepseek'
            else:
                with self.assertRaises(core.BackupValidationError): engine.identify(row)
                continue
            self.assertEqual(engine.identify(row), expected)

    def test_snapshot_is_immutable_detached_and_complete(self):
        snapshot = engine.capture()
        with self.assertRaises(FrozenInstanceError): snapshot.engine_version = 'changed'
        with self.assertRaises(TypeError): snapshot.rule('claude')['field_map']['title'] = ('x',)
        with self.assertRaises(TypeError): snapshot.rule('claude')['metadata_rules'][0]['fields']['flags'] = 'boolean'
        doc = snapshot.describe(); doc['rules'][0]['digest'] = 'changed'
        self.assertNotEqual(snapshot.describe(), doc)
        self.assertEqual(len(snapshot.engine_digest), 64)
        self.assertEqual(snapshot.digest, engine.capture().digest)
        with self.assertRaises(rules.RuleValidationError): replace(snapshot, documents=snapshot.documents[:3])
        with self.assertRaises(rules.RuleValidationError): replace(snapshot, documents=snapshot.documents[::-1])

    def test_strict_json_refuses_duplicates_nonfinite_bom_limits_depth(self):
        for data in (b'{"x":1,"x":2}',b'{"x":NaN}',b'{"x":Infinity}',b'{"x":1e9999}',
                     b'\xef\xbb\xbf{}', b'\xff', b'['*33+b'0'+b']'*33, b' '*262145):
            with self.subTest(data=data[:30]), self.assertRaises(rules.RuleValidationError):
                rules.strict_json(data)

    def test_rule_rejects_executable_or_unknown_fields(self):
        base = rules.builtin_documents()[0]
        variants = []
        def altered(path, value):
            doc = copy.deepcopy(base); target = doc
            for key in path[:-1]: target = target[key]
            target[path[-1]] = value; variants.append(doc)
        for name in ('script','regex','ignore','network','capabilities'):
            altered([name], 'synthetic')
        altered(['rule_format'], True)
        altered(['profile'], 'grok.web.v1')
        altered(['input','unwrap_path'], ['x']*5)
        altered(['input','required_keys'], ['x','x'])
        altered(['input','forbidden_keys'], ['chat_messages'])
        altered(['field_map'], {'account_id':['private']})
        altered(['metadata_rules',0,'fields'], {'remaining':'string'})
        altered(['metadata_rules',0,'fields'], {'type':'null'})
        for content_type in ('text','image','document'):
            altered(['metadata_rules',0,'type_value'], content_type)
        altered(['metadata_rules',0,'action'], 'drop')
        altered(['role_aliases'], [dict(source='human',target='assistant')])
        for doc in variants:
            with self.subTest(doc=doc), self.assertRaises(rules.RuleValidationError):
                rules.compile_rule(rules.canonical(doc))

    def test_unsupported_semantics_do_not_accept_ineffective_rules(self):
        for provider in ('gpt','deepseek','grok'):
            with self.subTest(provider=provider), self.assertRaises(rules.RuleValidationError):
                candidate(provider, lambda d:d.update(metadata_rules=rules.builtin_documents()[0]['metadata_rules']))
        for provider in ('gpt','deepseek'):
            with self.subTest(provider=provider), self.assertRaises(rules.RuleValidationError):
                candidate(provider,lambda d:d.update(role_aliases=[dict(source='new-user',target='human')]))

    def test_literal_field_paths_and_role_alias_preserve_raw(self):
        snapshot = candidate('claude',lambda d:d.update(
            field_map={'conversation_id':['alternate','id'],'title':['alternate','title'],
                       'messages':['alternate','messages']},
            role_aliases=[dict(source='verified-user',target='human')]))
        raw = dict(chat_messages=[], alternate=dict(id='new-id',title='new-title',
            messages=[dict(sender='verified-user',text='body')]))
        old = copy.deepcopy(raw)
        result = engine.normalize('claude',raw,Counter(),snapshot=snapshot)
        self.assertEqual((result['uuid'],result['name']),('new-id','new-title'))
        self.assertEqual(result['messages'][0]['sender'],'human')
        self.assertEqual(raw,old)
        self.assertEqual(core.normalize_claude(raw,Counter())['messages'],[])

    def test_missing_explicit_mapping_uses_fixed_empty_contract(self):
        snapshot=candidate('gpt',lambda d:d.update(field_map={'conversation_id':['missing'],'title':['missing']}))
        raw=dict(conversation_id='old',id='fallback',title='old',mapping={},current_node=None)
        result=engine.normalize('gpt',raw,Counter(),snapshot=snapshot)
        self.assertEqual((result['uuid'],result['name']),('','无标题'))

    def test_ambiguity_is_rejected_without_trying_another_parser(self):
        snapshot=candidate('gpt',lambda d:d['input'].update(required_keys=['chat_messages'],forbidden_keys=[]))
        with self.assertRaisesRegex(core.BackupValidationError,'Ambiguous'):
            engine.identify(dict(chat_messages=[]),snapshot)

    def test_metadata_shape_only_never_discards_payload(self):
        snapshot=candidate('claude',lambda d:d['metadata_rules'].append(dict(
            tag='verified-flag',type_value='verified_flag',fields={'flag':'boolean'},action='metadata_count')))
        for block, count in [(dict(type='verified_flag',flag=False),1),
                             (dict(type='verified_flag',flag=0),0),
                             (dict(type='verified_flag',flag=False,text='private payload'),0)]:
            stats=Counter()
            result=engine.normalize('claude',dict(chat_messages=[dict(content=[block])]),stats,snapshot=snapshot)
            self.assertEqual(stats['metadata:verified_flag'],count)
            self.assertEqual(sum(core.unknown_blocks(stats).values()),1-count)
            self.assertEqual(result['messages'][0]['blocks'],[])


class IntegrationTests(unittest.TestCase):
    setUp=fixtures.ImportTests.setUp
    json_file=fixtures.ImportTests.json_file
    api=fixtures.ImportTests.api
    snapshot=fixtures.ImportTests.snapshot
    assert_only_failure_record=fixtures.ImportTests.assert_only_failure_record

    def test_container_unwrap_is_bounded_and_uses_same_normalizer(self):
        snapshot=candidate('claude',lambda d:d['input'].update(unwrap_path=['export','items']))
        self.json_file('conversations.json',dict(export=dict(items=[fixtures.claude()])))
        before=self.snapshot()
        rows=engine.load_conversations(self.src,Counter(),snapshot=snapshot)
        self.assertEqual(rows,[core.normalize_claude(fixtures.claude(),Counter())])
        self.assertEqual(before,self.snapshot())
        with self.assertRaises(core.BackupValidationError): core.load_backup_folder(self.src,Counter())

    def test_preflight_and_commit_share_the_exact_snapshot(self):
        self.json_file('conversations.json',[fixtures.claude()])
        api,_=self.api()
        seen=[]; original=engine.load_conversations
        def observe(*args,**kwargs):
            seen.append(kwargs.get('snapshot',args[3] if len(args)>3 else None))
            return original(*args,**kwargs)
        with patch.object(engine,'load_conversations',side_effect=observe):
            preview=api.scan_import()
            self.assertTrue(preview.get('needs_accounts'),preview)
            token=preview['token']; snapshot=api._import_plan['rule_snapshot']
            result=api.commit_import_plan(token,[dict(key='0',account_id='')])
            self.assertNotIn('error_code',result)
        self.assertGreaterEqual(len(seen),2)
        self.assertTrue(all(s is snapshot for s in seen))

    def test_unknown_preflight_keeps_main_data_unchanged(self):
        self.json_file('conversations.json',[fixtures.claude(block='synthetic_unknown')])
        api,_=self.api(); before=self.snapshot()
        result=api.scan_import()
        self.assertEqual(result.get('error_code'),'invalidBackup')
        self.assert_only_failure_record(before)

    def test_grok_aliases_go_through_fixed_ancestry_validation(self):
        fixture=json.loads((ROOT/'tests/fixtures/t11-adapters.json').read_text(encoding='utf-8'))
        raw=copy.deepcopy(next(c['input'] for c in fixture['cases'] if c['case_id']=='grok-reviewed-external-root'))
        raw['responses'][0]['response']['sender']='verified-user'
        snapshot=candidate('grok',lambda d:d.update(role_aliases=[dict(source='verified-user',target='human')]))
        result=engine.normalize('grok',raw,Counter(),snapshot=snapshot)
        self.assertEqual(result['messages'][0]['sender'],'human')
        with self.assertRaises(core.BackupValidationError): grok_import.normalize(raw,Counter())
        raw['responses'][1]['response']['parent_response_id']='another-external'
        with self.assertRaises(core.BackupValidationError): engine.normalize('grok',raw,Counter(),snapshot=snapshot)

    def test_four_platform_commit_reimport_and_process_restart(self):
        fixture=json.loads((ROOT/'tests/fixtures/t11-adapters.json').read_text(encoding='utf-8'))
        selected={p:next(c['input'] for c in fixture['cases'] if c['provider']==p and c['expect']['accepted'])
                  for p in ('claude','gpt','deepseek','grok')}
        folders=[]
        for provider, raw in selected.items():
            folder=self.src/provider; folder.mkdir(); folders.append(folder)
            name=grok_import.BACKEND if provider=='grok' else 'conversations.json'
            data={'conversations':[raw]} if provider=='grok' else [raw]
            (folder/name).write_text(json.dumps(data),encoding='utf-8')
        api,_=self.api()
        first=api._merge_backup_folders(folders)
        self.assertNotIn('error_code',first,first)
        self.assertEqual(first['added'],4,first)
        namespace=api._library.__globals__; path=namespace['DATA_JSON']
        before=path.read_bytes()
        second=api._merge_backup_folders(folders)
        self.assertEqual(second['skipped'],4,second)
        self.assertEqual(path.read_bytes(),before)
        code="""import sys,json;from pathlib import Path
sys.path.insert(0,sys.argv[1]);import core,import_engine
p=Path(sys.argv[2]);before=p.read_bytes();lib=core.load_library(p)
assert len(lib)==4 and {c['source'] for c in lib}=={'claude','gpt','deepseek','grok'}
assert p.read_bytes()==before
print(import_engine.capture().digest)
"""
        result=subprocess.check_output([sys.executable,'-X','utf8','-B','-c',code,str(ROOT/'v2'),str(path)],
                                       env=os.environ.copy(),text=True,encoding='utf-8').strip()
        self.assertEqual(result,engine.capture().digest)
        self.assertEqual(path.read_bytes(),before)


if __name__=='__main__':
    unittest.main()

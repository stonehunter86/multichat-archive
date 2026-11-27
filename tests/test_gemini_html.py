"""HTML fidelity/security plus actual import/read/search/export and legacy projection compatibility."""
import copy
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import test_gemini_import as f
import test_gemini_files as files
import core
import catalog
import gemini_html as gh
import gemini_store as gs
import obsidian_export as export

STRUCTURES='<h1>Heading</h1><section><p>Paragraph &amp; entities<br>new line <strong>Strong</strong> <em>Emphasis</em> <sup>2</sup></p><h2>Two</h2><h3>Three</h3><h4>Four</h4><hr><blockquote>Quote</blockquote><ul><li>Top<ol><li>Nested</li></ol></li></ul><pre><code>  if a &lt; b:\n    x = `ticks`</code></pre><table><thead><tr><th align="left">Name</th><th align="right">Value</th></tr></thead><tbody><tr><td>A | B</td><td><code>x</code></td></tr></tbody></table><a href="https://example.invalid/a(b)">Reference</a></section>'
HOSTILE='<script>window.__pwned=true</script><img src="https://invalid.example/remote.png" onerror="window.__pwned=true"><iframe src="file:///outside"></iframe><a href="javascript:alert(1)">Bad link</a><p>SafeVisibleNeedle</p>'

class HTMLTests(unittest.TestCase):
    setUp=f.GeminiTests.setUp;source=f.GeminiTests.source;batch=f.GeminiTests.batch
    merge=f.GeminiTests.merge;api=f.GeminiTests.api
    def test_all_24_reported_tags_preserve_structure_and_text(self):
        result=gh.convert(STRUCTURES)
        self.assertFalse(result['issues']);md=result['markdown'];text=result['text']
        for value in ('# Heading','**Strong**','*Emphasis*','> Quote','- Top','1. Nested','| Name | Value |',':---','---:'):
            self.assertIn(value,md)
        self.assertIn('  if a < b:\n    x = `ticks`',md);self.assertIn('A | B',text)
        self.assertIn('a%28b%29',md);self.assertIn('Paragraph & entities',text)

    def test_entities_decode_once_and_source_markdown_is_literal(self):
        source='<p>&amp;lt; &lt;tag&gt; ![attack](https://invalid.example/x) **literal** \\(x\\)</p>'
        result=gh.convert(source)
        self.assertIn('&lt; <tag>',result['text']);self.assertIn('&amp;lt;',result['markdown'])
        self.assertIn('\\![',result['markdown'].replace('\\[','['))
        self.assertIn('\\*\\*literal\\*\\*',result['markdown'])

    def test_code_fences_backticks_indent_blank_lines_and_multiblock_order(self):
        source='<pre><code>  x\n\n    ```\n    y &amp; z</code></pre>'
        converted=gh.convert(source);self.assertIn('````',converted['markdown']);self.assertIn('  x\n\n    ```\n    y & z',converted['text'])
        blocks,visible=gh.blocks(f.row(html=('<p>First</p>',source,'<p>Last</p>')))
        self.assertTrue(visible);self.assertEqual([b['gemini_html']['index'] for b in blocks],[0,1,2])

    def test_malicious_html_is_only_inert_evidence_and_links_are_restricted(self):
        result=gh.convert(HOSTILE)
        self.assertIn('inactive_resource',result['issues']);self.assertIn('blocked_link',result['issues'])
        self.assertIn(gh.fence(HOSTILE,'html'),result['markdown']);self.assertIn('SafeVisibleNeedle',result['text'])
        for value in ('[Bad link](javascript:','![','<iframe'):
            self.assertNotIn(value,result['markdown'].split('> 原始 HTML')[0])
        for url in ('data:text/html,x','file:///outside','javascript:alert(1)','//host/path','https://user:pass@example.invalid/x'):
            self.assertIn('blocked_link',gh.convert('<a href="'+url+'">Visible</a>')['issues'])

    def test_relative_footnotes_unknown_attributes_math_and_complex_tables_preserve_raw(self):
        source='<p><a href="#fn1">Footnote</a> \\(x+y\\)</p><math><mi>x</mi></math><table><tr><td rowspan="2">A<br>B</td></tr><tr><td>C</td><td>D</td></tr></table>'
        result=gh.convert(source)
        self.assertIn('missing_anchor',result['issues']);self.assertIn('complex_table',result['issues'])
        for text in ('A','B','C','D','Footnote','\\(x+y\\)'):self.assertIn(text,result['text'])
        self.assertIn(gh.fence(source,'html'),result['markdown']);self.assertNotIn('](#fn1)',result['markdown'])

    def test_malformed_comments_duplicate_attributes_and_budget(self):
        for source in ('<p><strong>x</p>','<p>x','<!-- retained --><p>x</p>','<a href="https://example.invalid" href="javascript:x">x</a>'):
            result=gh.convert(source);self.assertTrue(result['issues']);self.assertIn(gh.fence(source,'html'),result['markdown'])
        with patch.object(gh,'MAX_CHARS',1),self.assertRaises(core.BackupValidationError):gh.convert('<p>x</p>')
        with self.assertRaises(core.BackupValidationError):gh.convert('<section>'*60+'x'+'</section>'*60)

    def test_actual_read_search_both_exports_and_repeat_idempotency(self):
        raw=f.row(html=('<p>FirstBlockNeedle</p>',STRUCTURES+'<p>SecondBlockNeedle</p>'))
        raw['attachedFiles']=['MissingOriginalNeedle.bin']
        self.source([raw]);before=self.path.read_bytes();api=self.api();api._pick_dir=lambda _:self.input
        imported=api.scan_import(dict(source='gemini',new_label='HTML'));self.assertNotIn('error_code',imported,imported)
        lib=core.load_library(self.disk);conv=lib[0];cid=core.conversation_id(conv)
        self.assertIn(cid,api.search('firstblockneedle'));self.assertIn(cid,api.search('secondblockneedle'))
        self.assertTrue(api.project_search('secondblockneedle'))
        for needle in ('missingoriginalneedle','未找到本地原件'):
            self.assertIn(cid,api.search(needle));self.assertTrue(api.project_search(needle))
        slim=api.get_conversation(cid);self.assertEqual(len(slim['messages'][1]['blocks']),2)
        for flat in (False,True):
            output,counts=export.plan(catalog.subset(lib,list(lib),dict(scope='all')),flat=flat)
            text='\n'.join(v for v in output.values() if isinstance(v,str))
            self.assertIn('FirstBlockNeedle',text);self.assertIn('SecondBlockNeedle',text);self.assertIn('  if a < b:',text)
        self.assertEqual(self.path.read_bytes(),before)
        self.assertEqual(lib.schema_version,2);self.assertEqual(lib.provider_data,{})
        api._lib=None;again=api.scan_import(dict(source='gemini',account_id=imported['account_id']));self.assertEqual(again['added'],0)

    def test_legacy_schema3_v1_projection_load_upgrades_in_memory_only(self):
        import gemini_import as gi
        raw=f.row(html=('<p>PreviouslyHiddenNeedle</p>',))
        raw_hash=gi.digest(raw)
        src_hash=hashlib.sha256(b'legacy-source').hexdigest()
        dep_hash=hashlib.sha256(b'legacy-dep').hexdigest()
        aid='a'*32
        account=gs.empty_account()
        account['sources'][src_hash]=dict(parser_version=gi.PARSER_VERSION,activity_count=1,dependency_digests=[dep_hash])
        account['activities'][aid]=dict(
            versions=[dict(raw_sha256=raw_hash,raw_record=raw)],
            preferred_version=raw_hash,
            source_occurrences=[dict(json_sha256=src_hash,index=0)],
            attachment_relation_ids=[],
            identity_state='established',
            conflict_candidates=[],
        )
        gs.index(account)
        convs=gs.projection(account,self.aid,[],version=1)
        payload=dict(schema_version=3,conversations=convs,catalog=self.lib.catalog,provider_data=dict(gemini=dict(format_version=1,accounts={self.aid:account})))
        self.disk.parent.mkdir(exist_ok=True);original=json.dumps(payload,indent=3).encode();self.disk.write_bytes(original)
        loaded=core.load_library(self.disk);self.assertEqual(self.disk.read_bytes(),original)
        self.assertEqual(loaded[0]['gemini']['projection_version'],2);self.assertIn('PreviouslyHiddenNeedle',loaded[0]['messages'][1]['blocks'][0]['text'])

    def test_missing_empty_media_states_and_no_fabricated_special_input(self):
        a=f.row('Prompted missing',html=None);b=dict(f.row('Prompted empty',html=('<p></p>',)),time='2026-01-03T00:00:00Z')
        special=dict(f.row('Prompted a Communications query.',html=None),time='2026-01-04T00:00:00Z')
        lib,_=self.merge([a,b,special]);messages=lib[0]['messages']
        self.assertIn('not_exported',[m['gemini'].get('reply_state') for m in messages]);self.assertIn('no_visible_content',[m['gemini'].get('reply_state') for m in messages])
        self.assertFalse(any('Communications' in b.get('text','') for m in messages for b in m['blocks']))

    def test_selected_alias_includes_pending_activity_once_and_excludes_other_account(self):
        regular=f.row('Prompted regular',ids=('0000000000000001',))
        multi=f.row('Prompted pending',ids=('0000000000000001','0000000000000002'),html=('<p>PendingReplyNeedle</p>',))
        lib,_=self.merge([regular,multi]);selected=[c for c in lib if c['uuid'] in ('0000000000000001','0000000000000002')]
        view=catalog.subset(lib,selected,dict(scope='selected'));self.assertEqual(sum(c['gemini']['kind']=='pending' for c in view),1)
        planned,_=export.plan(view,flat=True);self.assertEqual(sum('PendingReplyNeedle' in v for p,v in planned.items() if isinstance(v,str) and p.name.endswith('对话.md')),1)

    def test_unknown_sender_files_export_without_non_chat_evidence_clutter(self):
        (self.input/'unknown.bin').write_bytes(b'Synthetic original')
        ordinary=f.row();ordinary['attachedFiles']=['unknown.bin']
        event=f.row('Selected preferred draft',ids=(),html=None)
        lib,_=self.merge([ordinary,event]);self.assertTrue(lib[0]['gemini']['unassigned_files'])
        for flat in (False,True):
            planned,counts=export.plan(catalog.subset(lib,list(lib),dict(scope='all')),flat=flat)
            content='\n'.join(v for v in planned.values() if isinstance(v,str))
            self.assertIn('发送者未确定的附件',content)
            self.assertNotIn('Selected preferred draft',content)
            self.assertFalse(any('Gemini活动证据' in str(p) for p in planned))
            self.assertTrue(any(v==b'Synthetic original' for v in planned.values()))

    def test_long_conversation_all_blocks_search_export_and_latex_unchanged(self):
        rows=[dict(f.row('Prompted long '+str(n),html=('<p>blockA'+str(n)+'</p>','<pre>  blockB'+str(n)+' \\(x+y\\)</pre>')),time=f'2026-01-02T03:{n//60:02}:{n%60:02}Z') for n in range(121)]
        lib,_=self.merge(rows);core.save_library(lib,self.disk);loaded=core.load_library(self.disk)
        self.assertEqual(sum(len(m['blocks']) for m in loaded[0]['messages'] if m['sender']=='assistant'),242)
        planned,_=export.plan(loaded,flat=True);text='\n'.join(v for v in planned.values() if isinstance(v,str))
        for n in range(121):self.assertIn('blockA'+str(n),text);self.assertIn('blockB'+str(n),text)
        self.assertIn('\\(x+y\\)',text)

if __name__=='__main__':unittest.main()

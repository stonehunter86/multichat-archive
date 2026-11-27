"""Real file matching, externalized persistence and binary protection for Gemini (synthetic inputs only)."""
import base64
from collections import Counter
import copy
import hashlib
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import zipfile

import test_gemini_import as f
import core
import gemini_files as gf
import gemini_import as gi
import grok_import
import obsidian_export

PNG=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=')
JPEG=b'\xff\xd8\xff\xe0synthetic-format-header'
MP4=b'\x00\x00\x00\x18ftypisom\x00\x00\x00\x00isommp42'
KML=b'<?xml version="1.0"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document/></kml>'
def archive(entries):
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w',zipfile.ZIP_DEFLATED) as z:
        for name,data in entries.items():z.writestr(name,data)
    return stream.getvalue()

def _all_file_blocks(conv):
    blocks = [b for m in conv.get('messages', []) for b in m.get('blocks', []) if b.get('t') == 'file']
    blocks.extend((conv.get('gemini') or {}).get('unassigned_files') or [])
    return blocks

class FileTests(unittest.TestCase):
    setUp=f.GeminiTests.setUp;source=f.GeminiTests.source;batch=f.GeminiTests.batch
    merge=f.GeminiTests.merge;api=f.GeminiTests.api
    def upload(self,refs,html=('<p></p>',)):
        row=f.row('Prompted ',html=html);row.update(attachedFiles=refs,subtitles=[dict(name='Attached 1 file.')]+[dict(name='Original '+ref,url=ref) for ref in refs]);return row
    def entities(self,mapping):
        for name,data in mapping.items():(self.input/name).write_bytes(data)
    def roundtrip(self,rows):
        lib,m=self.merge(rows);writes=core.annotate_attachments(lib)
        for name,data in writes.items():core.atomic_write(self.disk.parent/'attachments'/name,data)
        core.save_library(lib,self.disk);return core.load_library(self.disk),m

    def test_seven_anomaly_matrix_one_to_one_and_original_bytes(self):
        refs=['a.png','b.png','video.mp4','c.png','map.kml','special.xl-0000000000000001.kmz','special.xl-0000000000000001.kml']
        files={'a.jpg':PNG,'b.jpeg':JPEG,'video.3gp':MP4,'c':PNG,'map':KML,
            'special.xl-0000000000000001':archive({'doc.kml':KML}),'special.xl-0000000000000001(1)':KML}
        self.entities(files);raw=self.upload(refs);lib,_=self.roundtrip([raw])
        blocks=_all_file_blocks(lib[0]);self.assertEqual(len(blocks),7)
        self.assertNotIn(b'data_b64',self.disk.read_bytes())
        expected_hashes={hashlib.sha256(v).hexdigest() for v in files.values()}
        actual_hashes=set()
        for blk in blocks:
            self.assertEqual(blk['gemini_reference']['status'],'resolved')
            on_disk=(self.disk.parent/'attachments'/blk['saved']).read_bytes()
            self.assertEqual(hashlib.sha256(on_disk).hexdigest(),blk['sha256'])
            self.assertEqual(grok_import.file_bytes(blk,lib.attachments_dir),on_disk)
            actual_hashes.add(blk['sha256'])
        self.assertEqual(actual_hashes,expected_hashes)
        # Identical PNGs (a.jpg and c) deduplicate to the same content-addressed attachment file.
        saved_names={blk['saved'] for blk in blocks}
        self.assertLess(len(saved_names),7)
        for name,data in files.items():self.assertEqual((self.input/name).read_bytes(),data)

    def test_exact_preferred_and_auxiliary_references_are_not_duplicated(self):
        self.entities({'one.png':PNG,'one.jpg':JPEG})
        row=self.upload(['one.png']);row['imageFile']='one.png';row['subtitles'].append(dict(name='extra',url='additional.bin'))
        lib,_=self.merge([row]);blocks=_all_file_blocks(lib[0])
        self.assertEqual(len(blocks),2)
        exact=next(b for b in blocks if b['gemini_reference']['reference']=='one.png')
        self.assertEqual(exact['sha256'],hashlib.sha256(PNG).hexdigest())
        self.assertEqual(next(b for b in blocks if b['gemini_reference']['reference']=='additional.bin')['gemini_reference']['status'],'missing')

    def test_ambiguous_unsupported_and_orphan_are_distinct(self):
        self.entities({'image.jpg':PNG,'image.jpeg':JPEG,'map':PNG,'orphan.bin':b'unrelated'})
        batch=self.batch([self.upload(['image.png','map.kml','missing.pdf'])])
        self.assertIn('orphan.bin',batch.orphan_files)
        lib,_=core.merge_into_library(batch,self.lib,account_id=self.aid)
        blocks=_all_file_blocks(lib[0])
        self.assertEqual({b['gemini_reference']['reference']:b['gemini_reference']['status'] for b in blocks},
                         {'image.png':'ambiguous','map.kml':'unsupported','missing.pdf':'missing'})
        self.assertFalse(core.annotate_attachments(lib))

    def test_reserved_exact_entity_cannot_satisfy_another_reference(self):
        self.entities({'map(1)':KML})
        lib,_=self.merge([self.upload(['map(1)','map.kml'])])
        by_ref={b['gemini_reference']['reference']:b['gemini_reference']['status'] for b in _all_file_blocks(lib[0])}
        self.assertEqual(by_ref['map(1)'],'resolved');self.assertEqual(by_ref['map.kml'],'ambiguous')

    def test_global_unique_constraint_and_literal_parentheses(self):
        self.entities({'item(1)':KML,'item(2)':archive({'doc.kml':KML}),'literal(9)':KML})
        lib,_=self.merge([self.upload(['item.kml','item.kmz','literal(9).kml'])])
        blocks=_all_file_blocks(lib[0])
        self.assertTrue(all(b['gemini_reference']['status']=='resolved' for b in blocks))
        self.assertEqual({b['sha256'] for b in blocks},{hashlib.sha256(KML).hexdigest(),hashlib.sha256(archive({'doc.kml':KML})).hexdigest()})

    def test_mixed_media_upload_and_generated_reply_keep_separate_roles(self):
        self.entities({'input.jpg':JPEG,'output.png':PNG})
        row=f.row(html=('<p></p>',));row.update(attachedFiles=['input.jpg','output.png'],subtitles=[dict(name='Attached 1 file.'),dict(name='Input',url='input.jpg'),dict(name='1 generated image.')])
        lib,_=self.roundtrip([row]);messages=lib[0]['messages']
        self.assertEqual([b['name'] for b in messages[0]['blocks'] if b['t']=='file'],['Input.jpg'])
        self.assertEqual([b['name'] for b in messages[1]['blocks'] if b['t']=='file'],['output.png'])
        asst_blk=next(b for b in messages[1]['blocks'] if b['t']=='file')
        self.assertNotIn('data_b64',asst_blk)
        self.assertEqual(grok_import.file_bytes(asst_blk,lib.attachments_dir),PNG)

    def test_missing_later_filled_same_json_and_repeat_keeps_ids_and_bytes(self):
        row=self.upload(['one.png']);lib,_=self.merge([row]);aid=lib[0]['gemini']['activity_ids'][0]
        self.entities({'one.png':PNG});filled,m=self.merge([row],lib)
        self.assertEqual(m['added'],0);self.assertEqual(m['updated'],1);self.assertEqual(filled[0]['gemini']['activity_ids'],[aid])
        core.annotate_attachments(filled);core.save_library(filled,self.disk);before=self.disk.read_bytes()
        loaded=core.load_library(self.disk)
        repeated,_=self.merge([row],loaded);core.annotate_attachments(repeated)
        self.assertFalse(core.save_library(repeated,self.disk));self.assertEqual(self.disk.read_bytes(),before)
        (self.input/'one.png').unlink();later,_=self.merge([row],core.load_library(self.disk))
        blk=_all_file_blocks(later[0])[0]
        self.assertEqual(blk['gemini_reference']['status'],'resolved')
        self.assertEqual(blk['sha256'],hashlib.sha256(PNG).hexdigest())

    def test_conflicting_bytes_refuse_before_api_attachment_or_master_write(self):
        self.entities({'one.png':PNG});self.source([self.upload(['one.png'])]);api=self.api();api._pick_dir=lambda _:self.input
        result=api.scan_import(dict(source='gemini',new_label='A'));self.assertNotIn('error_code',result,result)
        assets_dir=api._library.__globals__['ATTACH_DIR']
        before=self.disk.read_bytes();assets={p.name:p.read_bytes() for p in assets_dir.iterdir()}
        self.entities({'one.png':PNG+b'different'})
        with patch.object(api,'_write_attachments',wraps=api._write_attachments) as writer:
            result=api.scan_import(dict(source='gemini',account_id=result['account_id']));self.assertIn('error_code',result);writer.assert_not_called()
        self.assertEqual(self.disk.read_bytes(),before);self.assertEqual({p.name:p.read_bytes() for p in assets_dir.iterdir()},assets)

    def test_same_reference_other_account_is_isolated(self):
        self.entities({'one.png':PNG});lib,_=self.merge([self.upload(['one.png'])])
        import catalog
        lib,other=catalog.create_account(lib,'gemini','B');self.entities({'one.png':JPEG})
        newer,_=core.merge_into_library(self.batch([self.upload(['one.png'])]),lib,account_id=other['id'])
        a=_all_file_blocks(next(c for c in newer if c['account_id']==self.aid))[0]
        b=_all_file_blocks(next(c for c in newer if c['account_id']==other['id']))[0]
        self.assertNotEqual(a['sha256'],b['sha256']);self.assertNotEqual(a['saved'],b['saved'])

    def test_unknown_role_is_retained_and_archived_without_fabricated_sender(self):
        self.entities({'file.bin':b'unknown payload'});row=f.row();row['attachedFiles']=['file.bin']
        batch=self.batch([row]);lib,_=core.merge_into_library(batch,self.lib,account_id=self.aid)
        self.assertEqual(len(lib[0]['gemini']['unassigned_files']),1)
        self.assertEqual(lib[0]['gemini']['unassigned_files'][0]['gemini_reference']['status'],'resolved')
        self.assertTrue(batch.asset_writes);self.assertFalse(any(b['t']=='file' for m in lib[0]['messages'] for b in m['blocks']))

    def test_format_detection_office_unknown_and_dangerous_zip(self):
        for kind,entries in [('docx',{'[Content_Types].xml':b'<Types/>','word/document.xml':b'<document/>'}),('xlsx',{'[Content_Types].xml':b'<Types/>','xl/workbook.xml':b'<workbook/>'})]:
            self.assertEqual(gf.identify(archive(entries)),kind)
        self.assertEqual(gf.identify(b'plain arbitrary data'),'unknown')
        for data in (archive({'../escape':b'x'}),b'PKbroken',archive({'doc.kml':b'x'*1000000})):
            with self.assertRaises(core.BackupValidationError):gf.identify(data)

    def test_replaced_confirmed_bytes_are_rejected(self):
        self.entities({'one.png':PNG});lib,_=self.roundtrip([self.upload(['one.png'])]);before=self.disk.read_bytes()
        damaged=copy.deepcopy(lib)
        blk=_all_file_blocks(damaged[0])[0]
        blk['sha256']=hashlib.sha256(b'changed').hexdigest()
        blk['data_b64']=base64.b64encode(b'changed').decode()
        with self.assertRaises(core.BackupValidationError):core.save_library(damaged,self.disk)
        self.assertEqual(self.disk.read_bytes(),before)

    def test_portable_export_contains_original_file_bytes(self):
        self.entities({'one.png':PNG});lib,_=self.roundtrip([self.upload(['one.png'])])
        result=obsidian_export.export_snapshot(lib,self.root/'export')
        files=[p for p in Path(result['path']).rglob('*') if p.is_file() and p.suffix=='.png']
        self.assertTrue(files);self.assertTrue(all(p.read_bytes()==PNG for p in files))

    def test_source_change_cancel_limits_and_parent_link_refuse(self):
        self.entities({'one.png':PNG});self.source([self.upload(['one.png'])])
        with patch.object(gi,'MAX_FILE',1),self.assertRaises(core.BackupValidationError):gi.load(self.path,Counter())
        with patch.object(Path,'is_junction',return_value=True),self.assertRaises(core.BackupValidationError):gi.load(self.path,Counter())
        self.assertFalse(self.disk.exists())

    def test_generated_media_without_html_and_known_role_survives_metadata_omission(self):
        self.entities({'generated.png':PNG});raw=f.row(html=None);raw.update(attachedFiles=['generated.png'],subtitles=[dict(name='1 generated image.')])
        lib,_=self.merge([raw]);self.assertEqual(lib[0]['messages'][1]['gemini']['reply_state'],'media_only')
        newer=dict(raw);newer.pop('subtitles');merged,_=self.merge([newer],lib)
        self.assertEqual(len([b for b in merged[0]['messages'][1]['blocks'] if b['t']=='file']),1)
        self.assertEqual(merged[0]['gemini']['unassigned_files'],[])

    def test_destination_collision_and_link_are_rejected(self):
        directory=self.root/'targets';directory.mkdir();name='gemini-test.png';(directory/name).write_bytes(b'changed')
        with self.assertRaises(core.BackupValidationError):core.validate_attachment_targets({name:PNG},directory)
        with patch.object(Path,'is_symlink',return_value=True),self.assertRaises(core.BackupValidationError):core.validate_attachment_targets({name:PNG},directory)

    def test_shared_file_counts_do_not_include_private_names(self):
        import compat_reports
        self.entities({'PRIVATE_FILE.png':PNG,'PRIVATE_ORPHAN.bin':b'other'})
        self.source([self.upload(['PRIVATE_FILE.png','PRIVATE_MISSING.pdf'])]);collector=compat_reports.Collector(self.snap)
        with compat_reports.bind(collector):gi.load(self.path,Counter())
        doc=json.loads(collector.finish({}).shared_bytes);counts=doc['counts']['gemini_files']
        self.assertEqual((counts['exact'],counts['missing'],counts['orphan']),(1,1,1))
        self.assertNotIn('PRIVATE_',json.dumps(doc))

    def test_generated_description_does_not_assign_unknown_document_to_assistant(self):
        self.entities({'map.kml':KML});raw=f.row();raw.update(attachedFiles=['map.kml'],subtitles=[dict(name='1 generated image.')])
        lib,_=self.merge([raw])
        self.assertEqual(len(lib[0]['gemini']['unassigned_files']),1)
        self.assertFalse(any(b['t']=='file' for b in lib[0]['messages'][1]['blocks']))

if __name__=='__main__':unittest.main()

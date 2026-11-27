import json,socket,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backup_diagnostics'))
import path_reader as R

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
    def write(self,obj):
        path=self.root/'memory.json';path.write_text(json.dumps(obj),encoding='utf-8');return path
    def test_extracts_only_direct_memory_paths_and_never_other_paths_or_body(self):
        path=self.write(dict(path='DISTRACTOR',memory_files=[dict(path='/a.md',content='PRIVATE_BODY',meta={'path':'DISTRACTOR'})],
                            conversations=[dict(path='DISTRACTOR')]))
        before=path.read_bytes()
        with patch.object(socket,'socket',side_effect=AssertionError('Network forbidden')):
            self.assertEqual(R.read_memory_paths(path),['/a.md'])
        self.assertEqual(path.read_bytes(),before);self.assertEqual(len(list(self.root.iterdir())),1)
    def test_many_distractors_do_not_change_twelve_results(self):
        expected=['/private/'+str(i)+'.md' for i in range(12)]
        obj=dict(memory_files=[dict(path=p,content={'path':'DISTRACTOR'}) for p in expected],
                 data=[dict(path='DISTRACTOR') for _ in range(5000)])
        self.assertEqual(R.read_memory_paths(self.write(obj)),expected)
    def test_representatives_choose_root_and_two_segments(self):
        self.assertEqual(R.representative_paths(['/a/b/c.md','/project/file.md','/root.md']),['/root.md','/project/file.md'])
        self.assertEqual(R.representative_paths(['/a/b/c.md']),['/a/b/c.md'])
    def test_wrong_json_and_legacy_memory_are_fixed_errors(self):
        for obj in ([],[dict(memory_files=[])],{},dict(memory_files=[]),dict(memory_files='PRIVATE')):
            with self.assertRaises(R.PathReadError) as caught:R.read_memory_paths(self.write(obj))
            self.assertNotIn('PRIVATE',str(caught.exception))
    def test_invalid_path_types_and_limits_refuse_instead_of_partial_output(self):
        for value in (None,False,1,[],{},'', 'x'*4097):
            with self.assertRaises(R.PathReadError):R.read_memory_paths(self.write(dict(memory_files=[dict(path=value)])))
        with patch.object(R,'MAX_PATHS',1):
            with self.assertRaises(R.PathReadError):R.read_memory_paths(self.write(dict(memory_files=[dict(path='/a'),dict(path='/b')])))
    def test_duplicate_keys_and_oversize_refused(self):
        path=self.root/'memory.json';path.write_text('{"memory_files":[],"memory_files":[]}',encoding='utf-8')
        with self.assertRaises(R.PathReadError):R.read_memory_paths(path)
        path=self.write(dict(memory_files=[dict(path='/a.md')]))
        with patch.object(R.D,'MAX_JSON',1):
            with self.assertRaises(R.PathReadError):R.read_memory_paths(path)
    def test_link_and_non_json_are_refused(self):
        path=self.write(dict(memory_files=[dict(path='/a.md')]))
        with patch.object(R.D,'linked',return_value=True):
            with self.assertRaises(R.PathReadError):R.read_memory_paths(path)
        with self.assertRaises(R.PathReadError):R.read_memory_paths(self.root)
    def test_utf8_bom_and_unicode_paths_preserved_locally(self):
        path=self.root/'memory.json';path.write_text(json.dumps(dict(memory_files=[dict(path='/私人目录/记忆.md')])),encoding='utf-8-sig')
        self.assertEqual(R.read_memory_paths(path),['/私人目录/记忆.md'])

if __name__=='__main__':unittest.main()

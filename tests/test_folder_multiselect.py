"""Explicit synthetic roots: native picker contract and atomic API integration."""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
import test_import as fixtures
import test_import_targets as targets_fixture
import core
import import_plan


class FolderMultiselectTests(unittest.TestCase):
    setUp = targets_fixture.ImportTargetTests.setUp
    add_backup = targets_fixture.ImportTargetTests.add_backup

    def choose(self, *roots):
        self.api._pick_dirs = lambda initial: list(roots)

    def choices(self, preview):
        return [dict(key=r['key'], new_label='1') for r in preview['folders']]

    def test_native_picker_preserves_multiple_paths_and_cancel(self):
        other=self.src/'目录 with spaces';other.mkdir()
        dialog=Mock(return_value=(str(self.src),str(other)))
        self.api._window=SimpleNamespace(create_file_dialog=dialog)
        self.api._library.__globals__['webview']=SimpleNamespace(FileDialog=SimpleNamespace(FOLDER='folder'))
        self.assertEqual(type(self.api)._pick_dirs(self.api,self.src),[self.src,other])
        dialog.assert_called_once_with('folder',directory=str(self.src),allow_multiple=True)
        dialog.return_value=None
        self.assertEqual(type(self.api)._pick_dirs(self.api,self.src),[])
        self.assertFalse(self.disk.exists())

    def test_single_picker_unchanged_and_multiselect_missing_initial_falls_back(self):
        dialog=Mock(return_value=(str(self.src),))
        self.api._window=SimpleNamespace(create_file_dialog=dialog)
        self.api._library.__globals__['webview']=SimpleNamespace(FileDialog=SimpleNamespace(FOLDER='folder'))
        self.assertEqual(type(self.api)._pick_dir(self.api,self.src),self.src)
        self.assertNotIn('allow_multiple',dialog.call_args.kwargs)
        type(self.api)._pick_dirs(self.api,self.root/'missing')
        self.assertEqual(dialog.call_args.kwargs['directory'],str(self.root))

    def test_two_explicit_platforms_commit_once_together(self):
        one=self.add_backup('claude',self.src/'one');two=self.add_backup('grok',self.src/'two')
        self.choose(one,two)
        self.api._pick_dir=Mock(side_effect=AssertionError('Home must use multiple picker'))
        preview=self.api.scan_import()
        self.assertEqual(len(preview['folders']),2,preview)
        self.assertFalse(self.disk.exists())
        with patch.object(core,'save_library',wraps=core.save_library) as save:
            result=self.api.commit_import_plan(preview['token'],self.choices(preview))
        self.assertNotIn('error_code',result,result);self.assertEqual(save.call_count,1)
        lib=core.load_library(self.disk)
        self.assertEqual((len(lib),len(lib.catalog['accounts'])),(2,2))
        self.assertEqual({c['source'] for c in lib},{'claude','grok'})

    def test_duplicate_and_parent_container_choices_do_not_repeat_actual_folders(self):
        one=self.add_backup('claude',self.src/'one');self.add_backup('grok',self.src/'two')
        self.choose(self.src,one,self.src,one)
        preview=self.api.scan_import()
        self.assertEqual(len(preview['folders']),2,preview)
        self.assertEqual({r['name'] for r in preview['folders']},{'one','two'})

    def test_explicit_nested_different_batch_not_discarded_by_ancestry(self):
        parent=self.add_backup('claude',self.src/'parent',uid='parent-record')
        child=self.add_backup('claude',parent/'nested',uid='child-record')
        self.assertEqual(import_plan.find_selected_folders([parent,child]),[parent,child])

    def test_content_deduplication_still_applies_across_selected_roots(self):
        one=self.add_backup('claude',self.src/'one');two=self.add_backup('claude',self.src/'two')
        self.choose(one,two);preview=self.api.scan_import()
        self.assertEqual(len(preview['folders']),1,preview)
        result=self.api.commit_import_plan(preview['token'],self.choices(preview))
        self.assertEqual((result['added'],result['duplicate_backups']),(1,1))

    def test_equal_folder_names_with_different_content_stay_separate(self):
        left=self.src/'left';right=self.src/'right';left.mkdir();right.mkdir()
        one=self.add_backup('claude',left/'backup',uid='left')
        two=self.add_backup('claude',right/'backup',uid='right')
        self.choose(one,two);preview=self.api.scan_import()
        self.assertEqual([r['name'] for r in preview['folders']],['backup','backup'])
        result=self.api.commit_import_plan(preview['token'],self.choices(preview),True)
        self.assertNotIn('error_code',result,result);self.assertEqual(len(core.load_library(self.disk)),2)

    def test_empty_selected_root_prevents_partial_import(self):
        good=self.add_backup('claude',self.src/'good');empty=self.src/'empty';empty.mkdir()
        self.choose(good,empty)
        self.assertEqual(self.api.scan_import()['error_code'],'noSourceDir')
        self.assertFalse(self.disk.exists());self.assertEqual(self.api.get_catalog()['accounts'],[])

    def test_invalid_later_root_does_not_import_valid_first_root(self):
        good=self.add_backup('claude',self.src/'good');bad=self.src/'bad';bad.mkdir()
        (bad/'conversations.json').write_text(json.dumps([fixtures.claude(block='unknown-synthetic')]))
        self.choose(good,bad)
        self.assertEqual(self.api.scan_import()['error_code'],'invalidBackup')
        self.assertFalse(self.disk.exists())

    def test_later_root_changes_block_entire_transaction(self):
        one=self.add_backup('claude',self.src/'one',uid='one')
        two=self.add_backup('claude',self.src/'two',uid='two')
        self.choose(one,two);preview=self.api.scan_import()
        (two/'conversations.json').write_text(json.dumps([fixtures.claude(uid='changed')]))
        result=self.api.commit_import_plan(preview['token'],self.choices(preview),True)
        self.assertIn('SOURCE_CHANGED',result['detail']);self.assertFalse(self.disk.exists())

    def test_cancel_multiple_picker_creates_no_archive_or_diagnostic(self):
        self.choose()
        self.assertTrue(self.api.scan_import()['cancelled'])
        self.assertFalse(self.disk.exists());self.assertFalse(list(self.root.rglob('diagnostics/*.md')))

    def test_precise_platform_import_still_uses_single_picker(self):
        folder=self.add_backup('claude');self.api._pick_dir=lambda initial:folder
        self.api._pick_dirs=Mock(side_effect=AssertionError('Precise import must stay single'))
        result=self.api.scan_import(dict(source='claude',new_label='1'))
        self.assertNotIn('error_code',result,result);self.assertEqual(result['added'],1)

    def test_selection_limit_checked_before_scan(self):
        with patch.object(import_plan,'find_folders',side_effect=AssertionError('Reject before scan')):
            with self.assertRaises(core.BackupValidationError) as caught:
                import_plan.find_selected_folders([self.src]*129)
        self.assertEqual(caught.exception.report_code,'RESOURCE_LIMIT')


if __name__=='__main__':unittest.main()

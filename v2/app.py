# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 Hanbai Han
# SPDX-License-Identifier: GPL-3.0-or-later
"""
Claude 备份工具 · B1 app 壳(pywebview)
========================================
双击开窗 → 浏览/搜索对话 → 两个按钮(扫描合并/导出 md)。
本文件负责建窗、Api 桥和写盘编排；纯逻辑在 core、下载和导出模块。

启动:v2\run.bat(项目 .venv 的 pythonw,无黑框);打包后双击 exe。
资源锚 APP_DIR(源码 = 本文件目录,冻结 = exe 目录);
用户登记/外观设置在 LOCALAPPDATA/MultiChatArchive，数据层 ROOT 绑定已校验的外部库。
本地界面:不起 http server,js_api 桥 + 本地文件;marked 本地引入。
可选联网:用户明确启动 Claude 备份串行下载后,由独立模块处理。
"""
import ctypes
import json
import os
import sys
import tempfile
import threading
import traceback
import winreg
from collections import Counter
from datetime import datetime
from pathlib import Path

import webview

import core
import backup_download
import vault_registry

IS_FROZEN = bool(getattr(sys, "frozen", False))   # B3:PyInstaller 冻结态探测
APP_DIR = (Path(sys.executable).resolve().parent if IS_FROZEN
           else Path(__file__).resolve().parent)   # 资源/配置锚(G1:APP_DIR 桶)
APP_VERSION = "1.7.4"   # Matched by the frontend and Windows release resources.
APP_BUILD_ID = "20261129-174"

# Data paths remain unbound until a validated vault and its external lease exist.
# Synthetic/native checks can explicitly bind their isolated fixture.
ROOT = None
LIBRARY = None
MD_DIR = None
ATTACH_DIR = None
DATA_JSON = None
CHANGELOG = None
SRC_ROOT = None


def _bind_vault(root):
    r"""绑定 vault 根,派生数据层全家。G1 已证:全部消费点读模块全局,
    绑定后自动全对,零逐点改动。CHANGELOG 随库走(G1 假说获证:合并史记录对象是库)。
    ★ 输入区双轨(v0.9 批C尾 问题1 甲案,Stone 2026-07-12):新库英文 sources\,
    老库/源码态项目根中文 源文件\——SRC_ROOT 绑**实际存在者**(sources 优先),
    都无则默认 sources(新库建区前的短暂窗口,建区后即存在)。
    cli.py 零 diff 冻结件硬编码 源文件,一刀切改名必破冻结或口径分叉——双轨是唯一解。"""
    global ROOT, LIBRARY, MD_DIR, ATTACH_DIR, DATA_JSON, CHANGELOG, SRC_ROOT
    ROOT = Path(root)
    LIBRARY = ROOT / "library"
    MD_DIR = LIBRARY / "md"
    ATTACH_DIR = LIBRARY / "attachments"
    DATA_JSON = LIBRARY / "data.json"
    CHANGELOG = ROOT / "CHANGELOG.md"
    _src_en = ROOT / "sources"
    _src_zh = ROOT / "源文件"
    SRC_ROOT = _src_en if _src_en.is_dir() else (_src_zh if _src_zh.is_dir() else _src_en)


CONFIG_JSON = APP_DIR / "config.json"  # Legacy adoption only, never rewritten.

WEB_INDEX = APP_DIR / "web" / "index.html"

# 附件阅读分档(read_attachment):扩展名 → 阅读方式
MD_EXT = {".md", ".markdown"}
TEXT_EXT = {".txt", ".log", ".json", ".py", ".js", ".ts", ".css", ".html", ".htm",
            ".xml", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".csv", ".tsv", ".bat", ".ps1", ".sh"}
# .html/.xml 归 text:只显示源码,绝不渲染;.svg 归 image:<img> 上下文脚本不执行
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg"}
TEXT_MAX_BYTES = 2 * 1024 * 1024   # 文本超 2MB 降级 binary,交外部程序

# 界面设置为用户级配置；程序旁旧设置只在新配置缺失时采用一次。
# V0.3 收尾轮:theme 值集改六浅色方案(旧 light/dark 经白名单校验自动回默认 warm)
LEGACY_SETTINGS_JSON = APP_DIR / "settings.json"
SETTINGS_JSON = vault_registry.config_home() / "settings.json"
SETTINGS_KEYS = {"theme": {"warm", "coolgray", "celadon", "almond", "mistblue", "mauve"},
                 "fontsize": {"small", "medium", "large"},
                 "lang": {"zh", "en"}}   # i18n 2b:白名单值 zh/en,与 BCP 47(zh-CN)不同域,不直写 <html lang>
DEFAULT_SETTINGS = {"theme": "warm", "fontsize": "medium", "lang": "zh"}

# 窗口标题双语常量(决策 4-C:标题由后端自选,不接受前端传任意串——
# lang 值域受控 {zh,en},零任意串入口;与 web/app.js 的同名常量语义须一致)
APP_NAME = "多平台AI对话归档工具"
APP_NAME_EN = "MultiChat Archive"


def load_settings():
    """读界面设置(损坏/缺失回默认;旧 settings.json 无 lang 键自动回默认 zh)。
    模块级单一来源:Api.get_settings 与 create_window 启动时序(开窗前定初始标题)共用。"""
    s = dict(DEFAULT_SETTINGS)
    try:
        path = SETTINGS_JSON
        legacy = globals().get('LEGACY_SETTINGS_JSON')
        if not path.exists() and legacy is not None:
            path = legacy  # Initial window language, before one-time adoption; read only.
        if path.is_file():
            raw = json.loads(path.read_text(encoding="utf-8"))
            for k, allowed in SETTINGS_KEYS.items():
                if raw.get(k) in allowed:
                    s[k] = raw[k]
    except Exception:
        pass   # 设置文件损坏 → 用默认,不崩
    return s


class Api:
    """暴露给前端的桥。方法只做「调 core + 组返回值」,不含业务逻辑。
    js_api 非线程安全:前端按钮点击即禁用是第一道,这里的锁是第二道。"""

    def __init__(self):
        self._lib = None                 # 内存缓存(含 file_text 完整本体)
        self._backup_batches = []
        self._import_plan = None
        self._rule_session = None
        self._report_session = None
        self._last_import_report = None
        self._diagnostic_status = {'state': 'idle'}
        self._diagnostic_draft = None
        self._diagnostic_operation = None
        self._compatibility_preview = None
        self._lock = threading.Lock()
        self._backup_cleanup_preview = None
        self._history_conversion_preview = None
        self._history_conversion_job = None
        self._history_preview_job = None
        self._history_restore_preview = None
        self._restored_history_vaults = set()
        self._storage_scan = None
        self._settings_lock = threading.Lock()
        self._window = None              # create_window 注入;set_title 切标题用(决策 4-C)
        self._export_results = {}         # Session-only capabilities for successful output folders.
        self._vault_registry = None
        self._vault_guard = threading.RLock()
        self._context_guard = threading.RLock()
        import uuid
        self._context_id = uuid.uuid4().hex

    def _registry(self):
        if self._vault_registry is None:
            import atexit
            import vault_registry
            self._vault_registry = vault_registry.Registry()
            # Hold through background work after the window closes; release at process exit.
            atexit.register(self._vault_registry.close)
        return self._vault_registry

    def _vault_failure(self, exc):
        result = {'error_code': getattr(exc, 'code', 'vaultInvalid'),
                  'detail': f'{type(exc).__name__}: {exc}', 'needs_vault': ROOT is None}
        if getattr(exc, 'created_path', None):
            result['created_path'] = exc.created_path
        return result

    def _activate_vault(self, path, name=None):
        previous = self._registry().current
        row = self._registry().activate(path, name)
        changed = previous is None or previous['id'] != row['id']
        if not changed:
            return {'ok': True, 'vault': row, 'context': self._context_id, 'changed': False}
        _bind_vault(row['path'])
        try:
            import backup_history
            backup_history.recover(DATA_JSON)
        except Exception:
            import backup_manager
            backup_manager._warnings.add(str(DATA_JSON))
        self._storage_scan = None
        self._history_conversion_preview = None
        self._history_restore_preview = None
        self._restored_history_vaults.clear()
        self._history_conversion_job = None
        self._history_preview_job = None
        self._lib = None
        self._backup_batches = []
        self._import_plan = None
        self._export_results = {}
        self._report_session = None
        self._last_import_report = None
        self._compatibility_preview = None
        import uuid
        self._context_id = uuid.uuid4().hex
        return {'ok': True, 'vault': row, 'context': self._context_id, 'changed': True}

    def _vault_busy(self):
        return (self._rule_session is not None or self._import_plan is not None
                or (self._history_preview_job is not None and self._history_preview_job['state'] == 'running')
                or (self._history_conversion_job is not None and self._history_conversion_job['state'] == 'running')
                or any(getattr(batch, 'running', False) for batch in self._backup_batches))

    def get_vault_state(self):
        try:
            with self._context_guard:
                raw = self._registry().snapshot()
                return {'vaults': raw['vaults'], 'current': self._registry().current['id'] if self._registry().current else None,
                        'context': self._context_id, 'has_vault': ROOT is not None,
                        'version': APP_VERSION, 'build_id': APP_BUILD_ID}
        except Exception as exc:
            return self._vault_failure(exc)

    def switch_vault(self, vault_id, context=None):
        if not self._context_guard.acquire(blocking=False):
            return {'error_code': 'vaultBusy'}
        try:
            if context is not None and context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if self._vault_busy():
                return {'error_code': 'vaultBusy'}
            rows = self._registry().snapshot()['vaults']
            row = next((r for r in rows if r['id'] == vault_id), None)
            if row is None:
                return {'error_code': 'vaultInvalid'}
            return self._activate_vault(row['path'])
        except Exception as exc:
            return self._vault_failure(exc)
        finally:
            self._context_guard.release()

    def vault_request(self, context, method, args=None):
        """Bind the full bridge call, including its auxiliary results, to one vault."""
        blocked = {'vault_request', 'get_vault_state', 'switch_vault', 'open_vault', 'create_vault',
                   'ensure_vault', 'recover_vault_registry', 'exit_vault_selection', 'get_settings', 'save_settings',
                   'manage_vault', 'show_vault_folder'}
        if not isinstance(method, str) or method.startswith('_') or method in blocked or not isinstance(args, list):
            return {'error_code': 'vaultContextExpired'}
        if method=='get_diagnostic_status':
            # This immutable status snapshot must remain readable while the
            # import holds the context lock. No paths, file I/O or mutations.
            if context!=self._context_id or ROOT is None or args:return {'error_code':'vaultContextExpired'}
            result=self.get_diagnostic_status()
            return result if context==self._context_id else {'error_code':'vaultContextExpired'}
        with self._context_guard:
            if context != self._context_id or ROOT is None:
                return {'error_code': 'vaultContextExpired'}
            preview = self._history_preview_job
            if preview is not None and preview['state'] == 'running' and method not in {
                    'get_history_preview', 'cancel_history_preview', 'start_storage_scan', 'get_storage_scan',
                    'open_storage_folder', 'open_storage_export', 'get_conversations', 'get_conversation', 'search', 'get_catalog'}:
                return {'error_code': 'vaultBusy'}
            job = self._history_conversion_job
            if job is not None and job['state'] == 'running' and method not in {
                    'get_history_conversion', 'cancel_history_conversion', 'start_storage_scan', 'get_storage_scan',
                    'open_storage_folder', 'open_storage_export', 'get_conversations', 'get_conversation', 'search', 'get_catalog'}:
                return {'error_code': 'vaultBusy'}
            function = getattr(self, method, None)
            if not callable(function):
                return {'error_code': 'vaultContextExpired'}
            return function(*args)

    def manage_vault(self, action, vault_id, value=None, confirmed=False, context=None):
        if not self._context_guard.acquire(blocking=False):return {'error_code': 'vaultBusy'}
        try:
            if context is not None and context != self._context_id:return {'error_code': 'vaultContextExpired'}
            if self._vault_busy():return {'error_code': 'vaultBusy'}
            if action not in {'rename', 'remove', 'move'}:return {'error_code': 'vaultInvalid'}
            if action in {'remove', 'move'} and confirmed is not True:return {'cancelled': True}
            row=next((r for r in self._registry().snapshot()['vaults'] if r['id']==vault_id),None)
            if row is None:return {'error_code': 'vaultInvalid'}
            was_current=self._registry().current is not None and self._registry().current['id']==vault_id
            if action=='move':
                parent=self._pick_dir(Path(row['path']).parent)
                if parent is None:return {'cancelled': True}
                value=parent
            result=self._registry().manage(action,vault_id,value)
            changed=was_current and action in {'remove','move'}
            if changed:
                global ROOT, LIBRARY, MD_DIR, ATTACH_DIR, DATA_JSON, CHANGELOG, SRC_ROOT
                if action=='remove':ROOT=LIBRARY=MD_DIR=ATTACH_DIR=DATA_JSON=CHANGELOG=SRC_ROOT=None
                else:
                    _bind_vault(result['vault']['path'])
                    if result.get('recovery_warning'):
                        try:self._registry().snapshot()
                        except Exception:ROOT=LIBRARY=MD_DIR=ATTACH_DIR=DATA_JSON=CHANGELOG=SRC_ROOT=None
                self._lib=None;self._backup_batches=[];self._import_plan=None;self._export_results={}
                self._report_session=None;self._last_import_report=None;self._compatibility_preview=None
                import uuid
                self._context_id=uuid.uuid4().hex
            return dict(result,ok=True,changed=changed,updated=not changed,context=self._context_id)
        except Exception as exc:return self._vault_failure(exc)
        finally:self._context_guard.release()

    def show_vault_folder(self, vault_id, context=None):
        with self._context_guard:
            if context is not None and context != self._context_id:return {'error_code': 'vaultContextExpired'}
            try:
                row=next((r for r in self._registry().snapshot()['vaults'] if r['id']==vault_id),None)
                if row is None:return {'error_code': 'vaultInvalid'}
                path=Path(row['path']).resolve(strict=True)
                if not path.is_dir():return {'error_code': 'vaultInvalid'}
                os.startfile(str(path));return {'ok': True,'updated': True,'path': str(path)}
            except Exception as exc:return {'error_code': 'vaultFolderOpenFailed','detail': str(exc)}

    def open_vault(self, context=None):
        if not self._context_guard.acquire(blocking=False):
            return {'error_code': 'vaultBusy'}
        try:
            if context is not None and context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if self._vault_busy():
                return {'error_code': 'vaultBusy'}
            try:
                chosen = self._pick_dir(APP_DIR)
                if chosen is None:
                    return {'cancelled': True, 'needs_vault': True}
                return self._activate_vault(chosen)
            except Exception as exc:
                return self._vault_failure(exc)
        finally:
            self._context_guard.release()

    def create_vault(self, name='Multichat Vault', context=None):
        if not self._context_guard.acquire(blocking=False):
            return {'error_code': 'vaultBusy'}
        try:
            if context is not None and context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if self._vault_busy():
                return {'error_code': 'vaultBusy'}
            try:
                import vault_registry
                name = vault_registry.display_name(name)
                # Check registration before any new vault directory is created.
                self._registry().snapshot()
                parent = self._pick_dir(APP_DIR)
                if parent is None:
                    return {'cancelled': True, 'needs_vault': True}
                root = vault_registry.create(parent, name)
                try:
                    return self._activate_vault(root, name)
                except Exception as exc:
                    result = self._vault_failure(exc)
                    result['created_path'] = str(root)  # Keep the recoverable folder on failure.
                    return result
            except Exception as exc:
                return self._vault_failure(exc)
        finally:
            self._context_guard.release()

    def recover_vault_registry(self, confirmed=False):
        if confirmed is not True:
            return {'cancelled': True}
        with self._vault_guard:
            try:
                return {'needs_vault': True, 'preserved_path': self._registry().recover()}
            except Exception as exc:
                return self._vault_failure(exc)

    def exit_vault_selection(self):
        if ROOT is None and self._window is not None:
            self._window.destroy()
        return {'cancelled': True}

    def _close_vault(self):
        self._compatibility_preview=None
        self._report_session=None;self._last_import_report=None
        self._diagnostic_draft=None;self._diagnostic_status={'state':'idle'}
        if not any(b.running for b in self._backup_batches):
            self._release_import_rules()
        if self._vault_registry is not None:
            self._vault_registry.close()

    def _ensure_import_rules(self):
        import import_engine
        import compat_reports
        if self._rule_session is None:
            self._rule_session = import_engine.begin_import()
        compat_reports.event('set_snapshot',self._rule_session.snapshot)
        return self._rule_session

    def _release_import_rules(self):
        if self._rule_session is not None:
            self._rule_session.close()
            self._rule_session = None

    def _replace_import_rules(self, folders):
        self._release_import_rules()
        self._import_plan = None
        self._backup_batches = []
        import compat_reports
        compat_reports.event('bind_inputs',folders)
        session = self._ensure_import_rules()
        session.bind(folders)
        compat_reports.event('source_identity',session.sources)
        return session

    def cancel_pending_import(self):
        with self._context_guard, self._lock:
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            if any(b.running for b in self._backup_batches):
                return {'error_code': 'downloadBusy'}
            if (self._import_plan is None and not self._backup_batches
                    and self._report_session is None and self._rule_session is None):
                return {'cancelled': True}
            return self._operation_call('import', self._cancel_pending_import, ())

    def _cancel_pending_import(self):
        self._import_plan = None
        self._backup_batches = []
        return {'cancelled': True}

    def _library(self):
        if self._lib is None:
            self._lib = core.load_library(DATA_JSON)
            if ATTACH_DIR is not None:
                self._lib.attachments_dir = Path(ATTACH_DIR)
        return self._lib

    def _operation_call(self, action, function, args, options=None):
        import compat_reports as reports
        observer=None
        if action=='import':
            fresh=getattr(function,'__name__','') in ('_scan_import','_scan_and_merge','_scan_new_claude_account')
            if fresh or self._report_session is None:
                self._last_import_report=None
                self._diagnostic_draft=None
                import secrets
                self._diagnostic_operation=secrets.token_hex(16)
                self._diagnostic_status={'state':'collecting','context':self._context_id,'operation_id':self._diagnostic_operation}
                try:
                    import import_engine
                    self._report_session=reports.Collector(import_engine.capture(),APP_VERSION,APP_BUILD_ID)
                except Exception:self._report_session=None
            observer=self._report_session
        with reports.bind(observer):
            try:result=function(*args)
            except Exception as error:
                reports.event('failed',error)
                result={'error_code':'internal','detail':f'{type(error).__name__}: {error}'}
            if action=='import' and isinstance(result,dict) and not (result.get('needs_accounts') or result.get('needs_download')):
                if not result.get('error_code') or (self._import_plan is None and not self._backup_batches):
                    self._release_import_rules()
            if not isinstance(result,dict) or result.get('needs_accounts') or result.get('needs_download'):return result
            log_status='written'
            try:
                import operation_log
                operation_log.record(ROOT/'operations',action,result,options)
            except Exception as error:
                log_status='failed';result['operation_log_warning']=type(error).__name__
            if action == 'import' and result.get('cancelled') and not result.get('error_code'):
                # Finish the operation log only. Saved diagnostic history is independent.
                self._report_session = None
                self._last_import_report = None
                self._diagnostic_draft = None
                self._diagnostic_operation = None
                self._diagnostic_status = {'state': 'idle'}
                return result
            if observer is not None:
                try:
                    self._last_import_report=observer.finish(result,operation_log=log_status)
                    result['diagnostic_report']=self._retain_diagnostic(observer)
                except Exception:
                    self._last_import_report=None
                    self._diagnostic_status={'state':'failed','context':self._context_id,'error_code':'diagnosticGenerateFailed'}
                    result['diagnostic_report']=dict(self._diagnostic_status)
                self._report_session=None
            elif action=='import':
                self._diagnostic_status={'state':'failed','context':self._context_id,'error_code':'diagnosticGenerateFailed'}
                result['diagnostic_report']=dict(self._diagnostic_status)
            return result

    def _retain_diagnostic(self,observer):
        """Independent evidence/storage failures must never rewrite an import result."""
        import diagnostic_reports as diagnostics
        old=json.loads(self._last_import_report.shared_bytes)
        info=dict(context=self._context_id,operation_id=self._diagnostic_operation,
                  import_failed=old['outcome'] in ('rejected','failed','recovery_required'),
                  import_issue=old['issues'][0]['code'] if old['issues'] else 'INPUT_INVALID')
        self._diagnostic_status=dict(state='generating',**info)
        doc=None
        try:
            doc=diagnostics.build(self._last_import_report,observer.snapshot,observer.roots,observer.source_baseline,observer.rejection)
            self._diagnostic_draft=(self._context_id,str(Path(ROOT).resolve()),doc)
            result=diagnostics.History(ROOT).persist(doc)
            self._diagnostic_status=dict(state='saved',**info,**result)
        except Exception:
            self._diagnostic_status=dict(state='failed',**info,
                                     error_code='diagnosticSaveFailed' if doc is not None else 'diagnosticGenerateFailed')
        return dict(self._diagnostic_status)

    def get_diagnostic_status(self):
        # A short immutable snapshot remains readable during the context-locked scan.
        status=dict(self._diagnostic_status)
        return status if status.get('context',self._context_id)==self._context_id else {'state':'idle'}

    def _diagnostic_action(self,action,*,with_history=True):
        context=self._context_id
        with self._context_guard:
            if ROOT is None:return {'error_code':'vaultRequired'}
            if context!=self._context_id:return {'error_code':'vaultContextExpired'}
            try:
                import diagnostic_reports
                return action(diagnostic_reports.History(ROOT) if with_history else None)
            except Exception as exc:return {'error_code':'diagnosticPreviewExpired' if str(exc)=='diagnosticPreviewExpired' else 'diagnosticUnavailable'}

    def list_diagnostic_reports(self,offset=0,limit=100):
        return self._diagnostic_action(lambda history:history.list(offset,limit))

    def get_diagnostic_report(self,report_id=None):
        def read(_):
            draft=self._diagnostic_draft
            if self._diagnostic_status.get('state')=='failed' and draft is not None and draft[:2]==(self._context_id,str(Path(ROOT).resolve())):
                doc=draft[2]
                if report_id is None or report_id==doc['report_id']:
                    import diagnostic_reports
                    import hashlib
                    data=diagnostic_reports.render(doc)
                    return dict(available=True,saved=False,report_id=doc['report_id'],report=doc,
                        markdown=data.decode('utf-8'),filename=diagnostic_reports.filename(doc),digest=hashlib.sha256(data).hexdigest())
            import diagnostic_reports
            history=diagnostic_reports.History(ROOT)
            if report_id is None:
                rows=history.list(limit=1)['reports']
                if not rows:return {'available':False}
                chosen=rows[0]['report_id']
            else:chosen=report_id
            return dict(available=True,**history.read(chosen))
        return self._diagnostic_action(read,with_history=False)

    def get_diagnostic_folder(self):
        return self._diagnostic_action(lambda history:dict(path=str(history.root),exists=history.root.is_dir()))

    def open_diagnostic_folder(self):
        def open_folder(history):
            history.guard(history.root)
            if not history.root.is_dir():return {'error_code':'diagnosticFolderMissing'}
            try:os.startfile(str(history.root))
            except OSError:return {'error_code':'diagnosticFolderOpenFailed','path':str(history.root)}
            return {'ok':True}
        return self._diagnostic_action(open_folder)

    def export_diagnostic_report(self,report_id,expected_digest=None):
        def export(_):
            # Check selection before opening a dialog; no source backup is reread.
            preview=self.get_diagnostic_report(report_id)
            if not preview.get('available'):return {'error_code':'diagnosticUnavailable'}
            if expected_digest is not None and expected_digest!=preview['digest']:return {'error_code':'diagnosticPreviewExpired'}
            selected=self._pick_dir(ROOT)
            if selected is None:return {'cancelled':True}
            if preview.get('saved') is False:
                directory=Path(selected)
                if directory.is_symlink() or directory.is_junction():return {'error_code':'diagnosticUnavailable'}
                directory=directory.resolve(strict=True)
                history_root=Path(ROOT).resolve()/'diagnostics'
                if not directory.is_dir() or directory.is_relative_to(history_root):return {'error_code':'diagnosticUnavailable'}
                import compat_reports
                path=directory/preview['filename']
                compat_reports._atomic_new(path,preview['markdown'].encode('utf-8'))
                return dict(saved=True,report_id=report_id,path=str(path))
            import diagnostic_reports
            return diagnostic_reports.History(ROOT).export(report_id,selected,expected_digest)
        return self._diagnostic_action(export,with_history=False)

    def _report_bundle(self,token):
        if self._last_import_report is None or not isinstance(token,str) or token!=self._last_import_report.token:
            raise ValueError('REPORT_EXPIRED')
        return self._last_import_report

    def _compatibility_action(self, action, *, mutable=False):
        if ROOT is None:return {'error_code':'vaultRequired'}
        context=self._context_id
        if not self._context_guard.acquire(blocking=False):return {'error_code':'RULE_BUSY'}
        try:
            if context!=self._context_id:return {'error_code':'vaultContextExpired'}
            if mutable and self._vault_busy():return {'error_code':'RULE_BUSY'}
            return action()
        except Exception as exc:
            from rule_packages import PackageError
            return {'error_code':exc.code if isinstance(exc,PackageError) else 'RULE_OPERATION_FAILED'}
        finally:self._context_guard.release()

    def get_import_compatibility(self):
        def read():
            from rule_packages import Store
            return dict(busy=self._vault_busy(),**Store().status())
        return self._compatibility_action(read)

    def preview_import_rule_package(self):
        def preview():
            from rule_packages import Store, PackageError
            self._compatibility_preview=None
            store=Store()
            if not store.trust:raise PackageError('RULE_SIGNING_NOT_READY')
            selected=self._window.create_file_dialog(webview.FileDialog.OPEN,allow_multiple=False,
                                                     file_types=('Rule package (*.zip)',)) if self._window else None
            if not selected:return {'cancelled':True}
            candidate=store.preview(selected[0])
            import secrets
            token=secrets.token_hex(16)
            self._compatibility_preview=(token,'install',candidate)
            return dict(token=token,kind='install',**candidate.describe())
        return self._compatibility_action(preview,mutable=True)

    def preview_import_rule_restore(self, builtin=False):
        def preview():
            from rule_packages import Store
            self._compatibility_preview=None
            candidate=Store().preview_restore(builtin=builtin)
            import secrets
            token=secrets.token_hex(16)
            self._compatibility_preview=(token,'restore',candidate)
            return dict(token=token,kind='restore',**candidate)
        return self._compatibility_action(preview,mutable=True)

    def confirm_import_rule_change(self, token, confirmed=False, recovery=False):
        def commit():
            from rule_packages import Store, PackageError
            preview=self._compatibility_preview
            if not preview or type(token) is not str or preview[0]!=token:
                raise PackageError('RULE_PREVIEW_EXPIRED')
            if confirmed is not True:raise PackageError('RULE_CONFIRMATION_REQUIRED')
            self._compatibility_preview=None
            _,kind,candidate=preview
            if kind=='install':return Store().install(candidate,confirmed=True,recovery=recovery)
            return Store().restore(builtin=candidate['builtin'],confirmed=True,
                expected_digest=candidate['current_digest'],expected_target_digest=candidate['target_digest'])
        return self._compatibility_action(commit,mutable=True)

    def discard_import_rule_preview(self, token):
        def discard():
            if self._compatibility_preview and self._compatibility_preview[0]==token:
                self._compatibility_preview=None
            return {'ok':True}
        return self._compatibility_action(discard)

    def get_import_report(self):
        with self._context_guard:
            if ROOT is None:return {'error_code':'vaultRequired'}
            if self._last_import_report is None:return {'available':False}
            return dict(available=True,**self._last_import_report.preview())

    def dismiss_import_report(self,token):
        with self._context_guard:
            if ROOT is None:return {'error_code':'vaultRequired'}
            try:self._report_bundle(token)
            except ValueError:return {'error_code':'reportExpired'}
            self._last_import_report=None;self._report_session=None
            return {'ok':True}

    def get_import_compatibility_details(self,token):
        with self._context_guard:
            if ROOT is None:return {'error_code':'vaultRequired'}
            try:return self._report_bundle(token).local_details()
            except ValueError:return {'error_code':'reportExpired'}

    def preview_import_report_appendix(self,token,selections):
        with self._context_guard:
            if ROOT is None:return {'error_code':'vaultRequired'}
            try:return self._report_bundle(token).preview_appendix(selections)
            except Exception:return {'error_code':'reportInvalidSelection'}

    def confirm_import_report_appendix(self,token,review_token):
        with self._context_guard:
            if ROOT is None:return {'error_code':'vaultRequired'}
            try:return self._report_bundle(token).confirm_appendix(review_token)
            except Exception:return {'error_code':'reportExpired'}

    def save_import_report(self,token,formats=None,appendix_token=None):
        with self._context_guard:
            if ROOT is None:return {'error_code':'vaultRequired'}
            try:bundle=self._report_bundle(token)
            except ValueError:return {'error_code':'reportExpired'}
            try:chosen=self._pick_dir(ROOT)
            except Exception:return {'error_code':'reportSaveFailed'}
            if chosen is None:return {'cancelled':True}
            try:return bundle.save(chosen,formats if formats is not None else ['json','markdown'],appendix_token)
            except Exception:return {'error_code':'reportSaveFailed'}

    def get_operation_months(self):
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            try:
                import operation_log
                return {'months': operation_log.months(ROOT / 'operations')}
            except Exception as error:
                return {'error_code': 'operationLogUnavailable', 'detail': type(error).__name__}

    def read_operation_month(self, month):
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            try:
                import operation_log
                return {'month': month, 'content': operation_log.read(ROOT / 'operations', month)}
            except Exception as error:
                return {'error_code': 'operationLogUnavailable', 'detail': type(error).__name__}

    def open_operation_folder(self):
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            try:
                import operation_log
                path = operation_log.directory(ROOT / 'operations')
                path.mkdir(parents=True, exist_ok=True)
                os.startfile(str(path))
                return {'ok': True}
            except Exception as error:
                return {'error_code': 'operationFolderOpenFailed', 'detail': type(error).__name__}

    def cancel_import_plan(self, token):
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            return self._operation_call('import', self._cancel_import_plan, (token,))

    def _cancel_import_plan(self, token):
        with self._lock:
            if self._import_plan is None or not isinstance(token, str) or token != self._import_plan['token']:
                return {'error_code': 'invalidBackup'}
            self._import_plan = None
            return {'cancelled': True}

    def get_catalog(self):
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            import catalog
            return catalog.overview(self._library())

    def get_sidebar(self):
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            import sidebar
            with self._lock:
                try:
                    return sidebar.load(DATA_JSON.parent / 'sidebar.json', self._library())
                except Exception as e:
                    return {'error_code': 'internal', 'detail': f'{type(e).__name__}: {e}'}

    def edit_sidebar(self, action, options=None):
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            return self._operation_call(action if isinstance(action, str) else 'catalog', self._edit_sidebar, (action, options), options)

    def _edit_sidebar(self, action, options=None):
        import sidebar
        with self._lock:
            try:
                return sidebar.change(DATA_JSON.parent / 'sidebar.json', core.load_library(DATA_JSON),
                                      action, options if isinstance(options, dict) else {})
            except core.BackupValidationError as e:
                return {'error_code': 'invalidBackup', 'detail': str(e)}
            except Exception as e:
                return {'error_code': 'internal', 'detail': f'{type(e).__name__}: {e}'}

    def edit_catalog(self, action, options=None):
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            return self._operation_call('catalog', self._edit_catalog, (action, options), options)

    def _edit_catalog(self, action, options=None):
        """Prepare an independent snapshot; commit once, then publish the new cache."""
        import catalog
        options = options if isinstance(options, dict) else {}
        with self._lock:
            try:
                lib = core.load_library(DATA_JSON)
                if ATTACH_DIR is not None:
                    lib.attachments_dir = Path(ATTACH_DIR)
                extra = {}
                if action == 'create_account':
                    lib, row = catalog.create_account(lib, options.get('source'), options.get('label'))
                    extra['account_id'] = row['id']
                elif action == 'rename_account':
                    lib = catalog.rename_account(lib, options.get('account_id'), options.get('label'))
                elif action == 'assign_account':
                    lib = catalog.assign_account(lib, options.get('ids'), options.get('account_id'))
                elif action == 'memberships':
                    lib = catalog.set_memberships(lib, options.get('ids'), options.get('project_id'))
                else:
                    raise core.BackupValidationError('Unsupported catalog operation')
                core.save_library(lib, DATA_JSON, reason='account_change', attachments_dir=ATTACH_DIR)
                self._lib = lib
                return {'ok': True, **extra}
            except core.BackupValidationError as e:
                return {'error_code': 'invalidBackup', 'detail': str(e)}
            except Exception as e:
                return {'error_code': 'internal', 'detail': type(e).__name__ + ': ' + str(e)}

    def search_catalog(self, q):
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            import catalog
            if not isinstance(q, str) or not q.strip():
                return []
            q = q.lower()
            cat = catalog.overview(self._library())
            out = []
            for p in cat['projects']:
                if q in '\n'.join(p.get(k) or '' for k in ('name', 'description', 'prompt_template')).lower():
                    out.append({'id': p['id'], 'kind': 'project', 'name': p['name'],
                                'account_id': p['account_id'], 'source': p['source'], 'project_id': p['id']})
                for doc in p['docs']:
                    if q in (doc['filename'] + '\n' + doc['content']).lower():
                        out.append({'id': p['id'], 'document_uuid': doc['uuid'], 'kind': 'document',
                            'name': doc['filename'], 'account_id': p['account_id'],
                            'source': p['source'], 'project_id': p['id']})
            for m in cat['memories']:
                if q in (m['path'] + '\n' + m['content']).lower():
                    out.append({'id': m['id'], 'kind': 'memory', 'name': m['path'],
                                'account_id': m['account_id'], 'source': m['source'], 'project_id': m['project_id']})
            return out

    # ---- 启动链第一环(B3 甲案,Stone 拍板 2026-07-11) ----

    def ensure_vault(self):
        """Resume a validated external vault, or return a selectable no-vault state."""
        with self._context_guard:
            if ROOT is not None:  # Explicit isolated fixture, or already initialized instance.
                return {"ok": True, "context": self._context_id}
            with self._vault_guard:
                try:
                    registry = self._registry()
                    registry.initialize_settings(LEGACY_SETTINGS_JSON)
                    row = registry.resume(CONFIG_JSON, globals().get('LEGACY_VAULT'))
                    if row is None:
                        return {'needs_vault': True}
                    _bind_vault(row['path'])
                    return {'ok': True, 'vault': row, 'context': self._context_id}
                except Exception as exc:
                    return self._vault_failure(exc)

    # ---- 浏览(只读) ----

    def get_conversations(self):
        """列表元数据含复合 id；从零构造新 dict，缓存本体不碰。
        正文按需走 get_conversation;搜索走 search——全库拼接文本不再下发
        (启动大 payload 3.02s 的元凶)。updated_at 列表侧现无读者,保留系有意
        (真消费点在 get_conversation 返回值的对话头行)。"""
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            out = []
            for c in self._library():
                out.append({
                    "id": core.conversation_id(c),
                    "uuid": c.get("uuid") or "",
                    "source": c.get("source") or "claude",   # 前端 source 分组即此生效
                    "account_id": c.get('account_id') or '',
                    "name": c.get("name") or "",
                    "created_at": (core.creation_time(c).isoformat(timespec="microseconds").replace("+00:00", "Z")
                                   if core.calendar_date(c) else ""),
                    "updated_at": c.get("updated_at") or "",
                })
            out.sort(key=core.creation_time, reverse=True)
            return out

    def get_conversation(self, uuid):
        """单篇完整块。剥 file_text/input 的是返回给前端的深拷贝副本——
        缓存本体保持完整,否则之后 export_md 会丢附件内容。"""
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            library = self._library()
            candidates = [c for c in library if core.conversation_id(c) == uuid]
            if not candidates:
                candidates = [c for c in library if c.get("uuid") == uuid]
            if len(candidates) != 1:
                return None
            c = candidates[0]
            slim = json.loads(json.dumps(c, ensure_ascii=False))
            slim["id"] = core.conversation_id(c)
            if c.get('source') == 'gemini':
                import gemini_store
                slim['gemini_links'] = gemini_store.reading_links(library, c)
            restored_history = (Path(ROOT) / 'library/.restored-history.json').is_file()
            for block in slim.get('gemini',{}).get('unassigned_files',[]):block.pop('data_b64',None)
            for m in slim.get("messages") or []:
                # Only explicit relationships in this message, with a usable local image.
                # Never borrow a same-named file or another message's association.
                images, ambiguous = {}, set()
                for b in m.get("blocks") or []:
                    url, saved = b.get('source_url'), b.get('saved')
                    if restored_history and b.get('t') in ('file', 'created_file', 'artifact'):
                        try:
                            target, error = self._resolve_attachment(saved) if isinstance(saved, str) and saved else (None, 'attachmentMissing')
                        except (OSError, ValueError):
                            target, error = None, 'attachmentMissing'
                        if error:
                            # Display-only marker: original archive fields and references stay intact.
                            b['history_reference'] = True
                            b.pop('saved', None)
                            saved = None
                    if b.get('t') == 'file' and isinstance(url, str) and url and isinstance(saved, str) and saved:
                        try:
                            target, error = self._resolve_attachment(saved)
                        except (OSError, ValueError):
                            target, error = None, 'attachmentMissing'
                        if not error and target.suffix.lower() in IMAGE_EXT:
                            if url in images and images[url] != saved:
                                ambiguous.add(url)
                            images[url] = saved
                    b.pop("file_text", None)
                    b.pop("input", None)
                    b.pop('data_b64', None)
                m.pop('local_images', None)
                if any(b.get('t') == 'file' and b.get('source_url') for b in m.get('blocks') or []):
                    m['local_images'] = {url: saved for url, saved in images.items() if url not in ambiguous}
            return slim

    def search(self, q):
        """后端搜索：返回命中复合 id 列表，空查询返回 None。
        匹配语义与旧前端逐字节等价——干草堆构造同源于旧 get_conversations:
          在范围:name / summary / 一切含 text 的块(thinking 在内);
          不在范围:tool 块名 / 附件名 atts / created_file.file_text / artifact.input。
        针由前端 trim().toLowerCase() 生成、原样传入,后端只 lower 干草堆(旧分工不变)。
        不进 _lock:scan_and_merge 全程在新对象图上工作、最后整体替换 self._lib,
        读旧引用始终是一致快照；导出不修改缓存或 saved。
        异常不接:经桥 reject 为 JS Error,前端 catch 走 status 报错(甲案)。
        ★ 逐块现走,不建 search_text 缓存。
          理由:正文已驻留内存,建缓存 +~30MB;且 scan_and_merge 后缓存必须重建
          (一整类 staleness bug)。50ms 防抖后无感(真实往返 ≈52ms)。
          重开条件:库涨到约 10k 篇(50ms → ~350ms)时再议。
          加缓存是本方法内部的局部改动,不动前端契约——可逆。"""
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            if not isinstance(q, str) or not q:
                return None
            out = []
            library=self._library()
            for c in library:
                buf = [c.get("name") or "", c.get("summary") or ""]
                for m in c.get("messages") or []:
                    for b in m.get("blocks") or []:
                        if b.get("text"):
                            buf.append(b["text"])
                if c.get('source')=='gemini':
                    import gemini_store
                    buf.extend(gemini_store.search_parts(library,c))
                if q in "\n".join(buf).lower():
                    out.append(core.conversation_id(c))
            return out

    def project_search(self, q):
        """Read-only all-account phrase search, with literal non-overlapping counts.

        Uses the ordinary search fields, but keeps its response contract separate.
        No conversation bodies or attachment contents are sent to the result list.
        """
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            if not isinstance(q, str) or not q.strip():
                return []
            needle = q.strip().lower()
            out = []
            library=self._library()
            for c in library:
                parts = [c.get('name') or '', c.get('summary') or '']
                for message in c.get('messages') or []:
                    parts.extend(block['text'] for block in message.get('blocks') or []
                                 if block.get('text'))
                if c.get('source')=='gemini':
                    import gemini_store
                    parts.extend(gemini_store.search_parts(library,c))
                text = '\n'.join(parts)
                folded = text.lower()
                hits = folded.count(needle)
                if not hits:
                    continue
                pos = folded.find(needle)
                snippet = text[max(0, pos - 45):pos + min(len(needle), 100) + 90]
                out.append(dict(id=core.conversation_id(c), name=c.get('name') or '',
                                source=c.get('source') or 'claude',
                                account_id=c.get('account_id') or '',
                                created_at=c.get('created_at') or '', hits=hits,
                                snippet=' '.join(snippet.split())))
            return out

    # ---- 两个按钮(写库,锁内;弹框在锁外) ----

    def _pick_dir(self, initial):
        r"""弹目录框(独立封装,便于测试中桩掉);取消返回 None。只作两按钮方法体第一动作、进 _lock
        之前——不持锁弹框(D0-Q2),阻塞在用户身上;零副作用是它能排在全部守卫之前的
        条件(CLAUDE.md §5.9)。初始目录不存在时回退 ROOT:window.py:541-542 会把
        不存在的 directory 静默清空(后端落 HOMEPATH),B3 打包后首跑(无 源文件\)会命中。
        返回形态取证自 winforms 真码(非 docstring):FOLDER 确认 = tuple[str](:726),
        取消 = None(:728)。ROOT 冻结态语义挂 B3(路线图挂账 #14)。"""
        initial = initial if Path(initial).is_dir() else ROOT
        r = self._window.create_file_dialog(webview.FileDialog.FOLDER, directory=str(initial))
        return Path(r[0]) if r else None

    def _pick_dirs(self, initial):
        """首页专用原生目录多选；不影响账号页、导出和仓库的单选入口。"""
        initial = initial if Path(initial).is_dir() else ROOT
        selected = self._window.create_file_dialog(
            webview.FileDialog.FOLDER, directory=str(initial), allow_multiple=True)
        return [Path(path) for path in selected] if selected else []

    def _pick_gemini_file(self):
        initial = SRC_ROOT if SRC_ROOT.is_dir() else ROOT
        selected = self._window.create_file_dialog(
            webview.FileDialog.OPEN, directory=str(initial), allow_multiple=False,
            file_types=('Takeout (*.json;*.zip)',))
        return Path(selected[0]) if selected else None

    def scan_and_merge(self, account_id=''):
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            return self._operation_call('import', self._scan_and_merge, (account_id,), {'account_id': account_id})

    def _scan_and_merge(self, account_id=''):
        chosen = self._pick_dir(SRC_ROOT)    # 弹框=第一动作,锁外零副作用(§5.9 / D0-Q2)
        if chosen is None:
            return {"cancelled": True}       # 归档/附件/备份不变；外层仅记取消摘要。
        with self._lock:
            try:
                import catalog
                catalog.account(self._library(), account_id)
                if any(b.running for b in self._backup_batches):
                    return {"error_code": "downloadBusy"}
                import import_plan
                src_dirs = import_plan.find_folders(chosen)
                if not src_dirs:
                    return {"error_code": "noSourceDir", "detail": str(chosen)}
                pending = backup_download.find_batches(src_dirs, LIBRARY / 'download-state')
                self._replace_import_rules(src_dirs)
                if pending:
                    for batch in pending:
                        batch.account_id = account_id or ''
                    self._backup_batches = pending
                    return {"needs_download": True, **self._backup_view(0)}
                return self._merge_backup_folders(src_dirs, account_id=account_id)
            except (core.BackupValidationError, backup_download.DownloadError) as e:
                return {"error_code": "invalidBackup", "detail": str(e)}
            except Exception:
                return {"error_code": "invalidBackup", "detail": "Cannot inspect backup files"}

    def scan_new_claude_account(self, label):
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            return self._operation_call('import', self._scan_new_claude_account, (label,), {'source': 'claude'})

    def _scan_new_claude_account(self, label):
        """Commit a new local account only together with its validated Claude import."""
        chosen = self._pick_dir(SRC_ROOT)
        if chosen is None:
            return {'cancelled': True}
        with self._lock:
            try:
                import catalog
                if any(b.running for b in self._backup_batches):
                    return {'error_code': 'downloadBusy'}
                library = core.load_library(DATA_JSON)
                if any(a['source'] == 'claude' and a['label'] == str(label).strip()
                       for a in catalog.registry(library).get('accounts', [])):
                    raise core.BackupValidationError('Account label already exists')
                _, draft = catalog.create_account(library, 'claude', label)
                src_dirs = core.find_backup_folders(chosen)
                if not src_dirs:
                    return {'error_code': 'noSourceDir', 'detail': str(chosen)}
                pending = backup_download.find_batches(src_dirs, LIBRARY / 'download-state')
                self._replace_import_rules(src_dirs)
                if pending:
                    for batch in pending:
                        batch.account_id = draft['id']
                        batch.new_account = draft
                    self._backup_batches = pending
                    return {'needs_download': True, **self._backup_view(0)}
                return self._merge_backup_folders(src_dirs, account_id=draft['id'], new_account=draft)
            except (core.BackupValidationError, backup_download.DownloadError) as e:
                return {'error_code': 'invalidBackup', 'detail': str(e)}
            except Exception:
                return {'error_code': 'invalidBackup', 'detail': 'Cannot inspect backup files'}

    def scan_import(self, options=None):
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            return self._operation_call('import', self._scan_import, (options,), options)

    def _scan_import(self, options=None):
        """Precise source/account import, or inspect a batch before choosing its targets."""
        import catalog
        import import_plan
        import import_engine
        import secrets
        opts = options if isinstance(options, dict) else {}
        source = opts.get('source') or ''
        if source:
            chosen = (self._pick_gemini_file() if source == 'gemini' and opts.get('input_kind') == 'file'
                      else self._pick_dir(SRC_ROOT))
            selected = [chosen] if chosen is not None else []
        else:
            selected = self._pick_dirs(SRC_ROOT)
        if not selected:
            return {'cancelled': True}
        if source == 'gemini' and selected[0].suffix.lower() == '.zip' and selected[0].is_file():
            return {'error_code': 'geminiExtractZip'}
        with self._lock:
            try:
                if any(b.running for b in self._backup_batches):
                    return {'error_code': 'downloadBusy'}
                if source and source not in core.SOURCE_LABEL_MD:
                    raise core.BackupValidationError('Unsupported platform')
                if source == 'gemini':
                    import gemini_import
                    root = selected[0]
                    if root.is_symlink() or root.is_junction():
                        raise core.BackupValidationError('Linked backup input refused')
                    folders = gemini_import.candidates(root)
                    if len(folders) > 1:
                        return {'error_code': 'geminiMultipleInputs'}
                    if not folders:
                        return {'error_code': 'importPlatformMismatch'}
                else:
                    folders = import_plan.find_selected_folders(selected)
                if not folders:
                    return {'error_code': 'noSourceDir', 'detail': ', '.join(str(path) for path in selected)}
                pending = backup_download.find_batches(folders, LIBRARY / 'download-state')
                session = self._replace_import_rules(folders)
                rule_snapshot = session.snapshot
                rows = import_plan.inspect(folders, pending, rule_snapshot)
                session.verify()
                if source and any(r['source'] != source for r in rows):
                    return {'error_code': 'importPlatformMismatch'}
                plan = dict(token=secrets.token_hex(16), rows=rows, pending=pending,
                            rule_snapshot=rule_snapshot)
                if source:
                    choice = {'new_label': opts['new_label']} if 'new_label' in opts else {'account_id': opts.get('account_id', '')}
                    choices = [dict(choice, key=r['key']) for r in rows]
                    return self._start_import_plan(plan, choices, True)
                self._import_plan = plan
                return {'needs_accounts': True, 'token': plan['token'],
                        'folders': [{k: r[k] for k in ('key', 'name', 'source', 'duplicate_names', 'different_copy') if k in r} for r in rows]}
            except (core.BackupValidationError, backup_download.DownloadError) as e:
                import compat_reports
                compat_reports.event('failed',e,'INPUT_INVALID','preflight')
                return {'error_code': 'invalidBackup', 'detail': str(e)}
            except Exception as e:
                return {'error_code': 'invalidBackup', 'detail': f'{type(e).__name__}: {e}'}

    def commit_import_plan(self, token, choices, shared_confirmed=False):
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            return self._operation_call('import', self._commit_import_plan, (token, choices, shared_confirmed), None)

    def _commit_import_plan(self, token, choices, shared_confirmed=False):
        with self._lock:
            try:
                if any(b.running for b in self._backup_batches):
                    return {'error_code': 'downloadBusy'}
                plan = self._import_plan
                if plan is None or not isinstance(token, str) or token != plan['token']:
                    raise core.BackupValidationError('Import selection expired; choose the backup again')
                result = self._start_import_plan(plan, choices, shared_confirmed is True)
                if not result.get('error_code'):
                    self._import_plan = None
                return result
            except Exception as e:
                import compat_reports
                compat_reports.event('failed',e,'INPUT_INVALID','preflight')
                return {'error_code': 'invalidBackup', 'detail': str(e)}

    def _start_import_plan(self, plan, choices, shared_confirmed):
        import import_plan
        import sidebar
        session = self._ensure_import_rules()
        if plan.get('rule_snapshot') is not None and plan['rule_snapshot'].digest != session.snapshot.digest:
            raise core.BackupValidationError('RULE_CHANGED')
        session.verify()
        library = core.load_library(DATA_JSON)
        state = sidebar.load(DATA_JSON.parent / 'sidebar.json', library)
        import compat_reports
        compat_reports.event('stage','preflight')
        try:targets = import_plan.targets(library, plan['rows'], choices, state, shared_confirmed)
        except core.BackupValidationError:
            compat_reports.event('problem','ACCOUNT_CONFLICT','preflight');raise
        expected = {str(r['folder'].resolve()): r['source'] for r in plan['rows']}
        folders = [r['folder'] for r in plan['rows']]
        if plan['pending']:
            selections = {}
            for batch in plan['pending']:
                batch.import_key = str(batch.manifest.parent.resolve())
                batch.import_targets = targets
                batch.import_sources = expected
                batch.import_folders = folders
                batch.import_selections = selections
                batch.rule_snapshot = plan.get('rule_snapshot')
            self._backup_batches = plan['pending']
            return {'needs_download': True, **self._backup_view(0)}
        result = self._merge_backup_folders(folders, targets=targets, expected_sources=expected,
                                          rule_snapshot=plan.get('rule_snapshot'), copy_checks=plan['rows'])
        if not result.get('error_code'):
            result['duplicate_backups'] = sum(len(r.get('duplicate_names', [])) for r in plan['rows'])
        return result

    def _backup_batch(self, index):
        if type(index) is not int or not 0 <= index < len(self._backup_batches):
            raise backup_download.DownloadError('invalidSelection')
        return self._backup_batches[index]

    def _backup_view(self, index):
        batch = self._backup_batch(index)
        return {'selected': index, 'batch': batch.view(),
                'choices': [{'name': b.manifest.name, 'folder': str(b.manifest.parent),
                             'created_at': b.created_at} for b in self._backup_batches]}

    def _backup_error(self, exc):
        code = str(exc) if isinstance(exc, backup_download.DownloadError) else 'localError'
        return {'error_code': 'backupDownload', 'detail': code}

    def backup_select(self, index):
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            with self._lock:
                try:
                    if any(b.running for b in self._backup_batches):
                        raise backup_download.DownloadError('busy')
                    return self._backup_view(index)
                except Exception as e:
                    return self._backup_error(e)

    def backup_choose_target(self, index):
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            try:
                batch = self._backup_batch(index)
                chosen = self._pick_dir(batch.target)
                if chosen is None:
                    return {'cancelled': True}
                with self._lock:
                    batch.choose_target(chosen)
                    return self._backup_view(index)
            except Exception as e:
                return self._backup_error(e)

    def backup_open_folder(self, index):
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            try:
                folder = self._backup_batch(index).target
                if not folder.is_dir():
                    raise backup_download.DownloadError('invalidFolder')
                os.startfile(str(folder))
                return {'ok': True}
            except Exception as e:
                return self._backup_error(e)

    def backup_start(self, index):
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            with self._lock:
                try:
                    batch = self._backup_batch(index)
                    if any(b.running for b in self._backup_batches):
                        raise backup_download.DownloadError('busy')
                    if batch.start():
                        try:
                            threading.Thread(target=batch.run, daemon=True).start()
                        except Exception:
                            batch.running = False
                            raise backup_download.DownloadError('localError') from None
                    return self._backup_view(index)
                except Exception as e:
                    return self._backup_error(e)

    def backup_poll(self, index):
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            try:
                return self._backup_view(index)
            except Exception as e:
                return self._backup_error(e)

    def backup_refresh(self, index):
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            with self._lock:
                try:
                    self._backup_batch(index).refresh()
                    return self._backup_view(index)
                except Exception as e:
                    return self._backup_error(e)

    def backup_stop(self, index):
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            try:
                self._backup_batch(index).cancel()
                return {'ok': True}
            except Exception as e:
                return self._backup_error(e)

    def backup_check_and_import(self, index):
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            return self._operation_call('import', self._backup_check_and_import, (index,), None)

    def _backup_check_and_import(self, index):
        with self._lock:
            try:
                batch = self._backup_batch(index)
                if batch.running:
                    raise backup_download.DownloadError('busy')
                if hasattr(batch, 'import_targets'):
                    if any(b.running for b in self._backup_batches):
                        raise backup_download.DownloadError('busy')
                    # A click on Import explicitly chooses this manifest. Other manifests
                    # in its folder are alternatives, never additional shards or accounts.
                    batch.import_selections[batch.import_key] = batch
                    groups = {}
                    for i, item in enumerate(self._backup_batches):
                        groups.setdefault(item.import_key, []).append((i, item))
                    active = []
                    for key, alternatives in groups.items():
                        item = batch.import_selections.get(key)
                        if item is None:
                            if len(alternatives) > 1:
                                return {'needs_download': True, **self._backup_view(alternatives[0][0])}
                            item = alternatives[0][1]
                        active.append(item)
                    for item in active:
                        i = self._backup_batches.index(item)
                        item.check_manifest()
                        if not item.refresh()['complete']:
                            return {'needs_download': True, **self._backup_view(i)}
                    moved = {b.import_key: b for b in active}
                    folders, targets, sources, manifests = [], {}, {}, {}
                    for original in batch.import_folders:
                        key = str(original.resolve())
                        item = moved.get(key)
                        folder = item.target if item else original
                        effective = str(folder.resolve())
                        if effective in targets:
                            raise core.BackupValidationError('Import targets share the same backup folder')
                        folders.append(folder)
                        targets[effective] = batch.import_targets[key]
                        sources[effective] = batch.import_sources[key]
                        if item:
                            manifests[folder] = item.check_manifest()
                    if self._rule_session is not None:
                        remap = {str(original.resolve()): (moved[str(original.resolve())].target
                                 if str(original.resolve()) in moved else original) for original in batch.import_folders}
                        selected_inputs={key:set(core._manifest_files(item.manifest))|{item.manifest.name}
                                         for key,item in moved.items()}
                        self._rule_session.verify(remap=remap, additions=tuple(moved),selections=selected_inputs)
                        self._rule_session.bind(folders)
                    return self._merge_backup_folders(folders, manifests, targets=targets, expected_sources=sources,
                                                      rule_snapshot=getattr(batch, 'rule_snapshot', None))
                manifest = batch.check_manifest()
                if not batch.refresh()['complete']:
                    return {'needs_download': True, **self._backup_view(index)}
                if self._rule_session is not None:
                    self._rule_session.verify(remap={str(batch.manifest.parent.resolve()): batch.target},
                                              additions=(str(batch.manifest.parent.resolve()),),
                                              selections={str(batch.manifest.parent.resolve()):
                                                  set(core._manifest_files(batch.manifest))|{batch.manifest.name}})
                    self._rule_session.bind([batch.target])
                # Explicit manifest selection imports this batch only, not sibling exports.
                return self._merge_backup_folders([batch.target], {batch.target: manifest},
                                                 account_id=getattr(batch, 'account_id', ''),
                                                 new_account=getattr(batch, 'new_account', None))
            except Exception as e:
                return self._backup_error(e)

    def _merge_backup_folders(self, src_dirs, manifests=None, account_id='', new_account=None,
                              targets=None, expected_sources=None, rule_snapshot=None, copy_checks=None):
        import catalog
        import import_engine
        import compat_reports as reports_observer
        owns_session = self._rule_session is None
        try:
            reports_observer.event('start_scan',src_dirs)
            session = self._ensure_import_rules()
            if rule_snapshot is not None and rule_snapshot.digest != session.snapshot.digest:
                raise core.BackupValidationError('RULE_CHANGED')
            rule_snapshot = session.snapshot
            if not session.sources:
                session.bind(src_dirs)
            session.verify(src_dirs)
            stats = Counter()
            batches = []
            reports = []
            supplements = []
            for d in src_dirs:
                folder_stats = Counter()
                batches.append((d.name, import_engine.load_conversations(
                    d, folder_stats, (manifests or {}).get(d), rule_snapshot)))
                reports.append(core.import_report(d, folder_stats))
                stats.update(folder_stats)
                supplements.append(import_engine.load_supplements(d, (manifests or {}).get(d), rule_snapshot))
                if expected_sources:
                    expected = expected_sources[str(d.resolve())]
                    if (any(c.get('source') != expected for c in batches[-1][1])
                            or (expected != 'claude' and (supplements[-1]['projects'] or supplements[-1]['memories']))):
                        return {'error_code': 'importPlatformMismatch'}
            unknown = core.unknown_blocks(stats)
            if unknown:   # §5.3 硬停止:不写任何文件(detail=块类型清单,数据不译)
                reports_observer.event('problem','UNKNOWN_CONTENT','preflight')
                return {"error_code": "unknownBlocks",
                        "detail": ", ".join(f"{k}×{v}" for k, v in sorted(unknown.items()))}

            session.verify()
            reports_observer.event('stage','preflight')
            library = core.load_library(DATA_JSON)
            if ATTACH_DIR is not None:
                library.attachments_dir = Path(ATTACH_DIR)
            if targets:
                drafts = {t['new_account']['id']: t['new_account'] for t in targets.values() if t.get('new_account')}
                if drafts:
                    import import_plan
                    import sidebar
                    display = sidebar.load(DATA_JSON.parent / 'sidebar.json', library)
                    for draft in drafts.values():
                        if not any(a['id'] == draft['id'] for a in catalog.registry(library).get('accounts', [])):
                            if any(draft['label'] in (a['label'], a['original']) for a in import_plan.display_accounts(library, draft['source'], display)):
                                raise core.BackupValidationError('Account name changed while waiting; choose the target again')
                    library = catalog.clone(library)
                    for draft in drafts.values():
                        if not any(a['id'] == draft['id'] for a in library.catalog['accounts']):
                            library.catalog['accounts'].append(dict(draft))
            if new_account is not None:
                if not any(cleaned or getattr(cleaned,'records',[]) for _, cleaned in batches) and not any(s['projects'] or s['memories'] for s in supplements):
                    raise core.BackupValidationError('No Claude records to import')
                library = catalog.clone(library)
                if not any(a['id'] == new_account['id'] for a in library.catalog['accounts']):
                    library.catalog['accounts'].append(dict(new_account))
            merge_logs = []
            supplement_counts = {k: dict(added=0, updated=0, skipped=0) for k in ('projects', 'documents', 'memories')}
            aid = account_id or ''
            # Claude's sidebar tab is a reimport target only for Claude records.
            # An independently detected Grok batch must never inherit that tab.
            if not targets and aid and new_account is None and any(cleaned for _, cleaned in batches) and all(
                    c.get('source') == 'grok' for _, cleaned in batches for c in cleaned):
                if catalog.account(library, aid)['source'] == 'claude':
                    aid = ''
            for d, (label, cleaned), supplement in zip(src_dirs, batches, supplements):
                if targets:
                    target = targets[str(d.resolve())]
                    aid = target['account_id']
                    if target.get('new_account') and not cleaned and not getattr(cleaned,'records',[]) and not (supplement['projects'] or supplement['memories']):
                        raise core.BackupValidationError('No records for the new account')
                for c in cleaned:
                    catalog.account(library, aid, c.get('source') or 'claude')
                    if aid:
                        c['account_id'] = aid
                library, m = core.merge_into_library(cleaned, library,account_id=aid)
                merge_logs.append((label, m))
                if supplement['projects'] or supplement['memories']:
                    if any(c.get('source') != 'claude' for c in cleaned):
                        raise core.BackupValidationError('Claude supplements in another platform export')
                    catalog.account(library, aid, 'claude')
                    library, counts = catalog.merge_supplements(library, supplement, aid)
                    for kind, values in counts.items():
                        for key, value in values.items():
                            supplement_counts[kind][key] += value
            if getattr(library, 'catalog', {}):
                catalog.validate(library)
            # All rejection checks precede attachments, backup rotation, and archive writes.
            core.assert_library_privacy(library)
            writes = core.annotate_attachments(library)   # saved 字段齐全再落盘(D1b-1 接返回值)
            core.preflight_save(library,DATA_JSON)
            for _, cleaned in batches:
                writes.update(getattr(cleaned, 'asset_writes', None) or {})
            # Include duplicate aliases bound during inspection. A discarded copy
            # changing during the account dialog or merge invalidates the decision.
            session.verify()
            if copy_checks:
                import import_plan
                import_plan.verify_copies(copy_checks, rule_snapshot)
                session.verify()
            core.validate_attachment_targets(writes,ATTACH_DIR)
            n_attach = self._write_attachments(writes)
            # ↑ 甲案(Stone 拍板):附件先落盘,data.json 后写——中途失败只留零现症孤儿,
            #   下次扫描 if not exists 自愈;反序残留正是「saved 在库、文件缺失」的病
            reports_observer.event('before_primary',DATA_JSON,bool(getattr(library,'catalog',{})))
            core.save_library(library, DATA_JSON, reason='import', attachments_dir=ATTACH_DIR)
            reports_observer.event('primary_committed')
            self._lib = library                  # Commit succeeded: publish before ancillary logging.
            changelog_warning = ''
            try:
                core.append_changelog(CHANGELOG, merge_logs, len(library))
            except Exception as e:
                # The archive is already committed; a log failure must not report import failure.
                changelog_warning = f'{type(e).__name__}: {e}'
            known_projects = {catalog.identity('projects', p) for p in catalog.registry(library).get('projects', [])}
            return {
                "added": sum(m["added"] for _, m in merge_logs),
                "updated": sum(m["updated"] for _, m in merge_logs),
                "skipped": sum(m["skipped"] for _, m in merge_logs),
                "total": len(library),
                "attachments": n_attach,   # 本次新写入/更新的附件文件数（全平台通用）
                "ignored_blocks": core.ignored_blocks(stats),
                "import_report": reports,
                "supplements": supplement_counts,
                "unmatched_projects": sum(bool(c.get('project_uuid') and catalog.identity('projects', dict(c, uuid=c['project_uuid'])) not in known_projects) for c in library),
                "unmatched_memories": sum(m['orphan'] for m in catalog.overview(library)['memories']),
                "account_id": aid if not targets or len(targets) == 1 else '',
                "changelog_warning": changelog_warning,
            }
        except core.BackupValidationError as e:
            reports_observer.event('failed',e)
            return {"error_code": "invalidBackup", "detail": str(e)}
        except Exception as e:   # 透传通道:统一外框;core.py:465 中文 message 经 detail 透出
            reports_observer.event('failed',e,'COMMIT_FAILED')
            return {"error_code": "internal", "detail": f"{type(e).__name__}: {e}"}
        finally:
            if owns_session:
                self._release_import_rules()

    def _write_attachments(self, writes):
        """Materialize stable attachment content before committing its archive reference."""
        n = 0
        import compat_reports
        compat_reports.event('begin_commit')
        for fname, text in writes.items():
            path = ATTACH_DIR / fname
            data = text if isinstance(text, bytes) else text.encode("utf-8")
            if not path.is_file() or path.read_bytes() != data:
                compat_reports.event('before_artifact',path)
                core.atomic_write(path, data)
                n += 1
        return n

    # v0.9 批D:导出粒度白名单(Stone 拍板:甲后端筛——前端只传意图,子集由后端从
    # 真相源自筛,「整篇对话切」的雷 2 前提由结构保证,信任边界最小)。
    # by-source(全库按平台分夹)已剥净(Stone 2026-07-12 更正:与范围选择重复)。
    EXPORT_SCOPES = {"all", "source", "year", "month", "account", "selected"}

    def _export_subset(self, lib, opts):
        r"""按意图参数筛整篇子集(单集合)。
        UNKNOWN_YM 哨兵('__unknown__',与前端 buildTree 同口径):筛 created_at 为空者。"""
        scope = opts.get("scope") or "all"
        if scope == "all":
            return lib
        if scope == 'selected':
            import catalog
            ids = set(opts.get('ids') or [])
            pids = set(opts.get('project_ids') or [])
            mids = set(opts.get('memory_ids') or [])
            cat = catalog.overview(lib)
            if not ids <= {core.conversation_id(c) for c in lib} or not pids <= {p['id'] for p in cat['projects']} or not mids <= {m['id'] for m in cat['memories']}:
                raise core.BackupValidationError('Invalid export selection')
            return [c for c in lib if core.conversation_id(c) in ids or catalog.project_for(lib, c) in pids]
        src = str(opts.get("src") or "")
        sub = [c for c in lib if (c.get("source") or "claude") == src]
        if scope == 'account':
            return [c for c in sub if (c.get('account_id') or '') == (opts.get('account_id') or '')]
        if scope == "source":
            return sub
        if scope == "year":
            y = str(opts.get("year") or "")
            if y == "__unknown__":
                return [c for c in sub if not core.calendar_date(c)]
            return [c for c in sub if core.calendar_date(c).startswith(y + "-")]
        ym = str(opts.get("ym") or "")   # scope == "month"(白名单已保证)
        if ym == "__unknown__":
            return [c for c in sub if not core.calendar_date(c)]
        return [c for c in sub if core.calendar_date(c).startswith(ym + "-")]

    def _export_selection(self, lib, opts=None, ids=None, flat=False):
        import catalog
        if flat:
            if not isinstance(ids, list) or not ids or any(not isinstance(i, str) or not i for i in ids):
                return {'error_code': 'exportScopeEmpty'}
            selected = set(ids)
            if not selected <= {core.conversation_id(c) for c in lib}:
                return {'error_code': 'exportSelectionMissing'}
            conversations=[c for c in lib if core.conversation_id(c) in selected]
            if any(c.get('source')=='gemini' for c in lib):
                import gemini_store
                return gemini_store.export_view(lib,conversations,getattr(lib,'catalog',{}),dict(scope='selected'))
            return core.archive_copy(lib,conversations,read_only=True)
        opts = opts if isinstance(opts, dict) else {}
        if (opts.get('scope') or 'all') not in self.EXPORT_SCOPES:
            return {'error_code': 'internal', 'detail': 'bad scope'}
        if not lib and not catalog.registry(lib):
            return {'error_code': 'emptyLibrary'}
        subset = catalog.subset(lib, self._export_subset(lib, opts), opts)
        cat = catalog.registry(subset)
        if not subset and not cat.get('projects') and not cat.get('memories'):
            return {'error_code': 'exportScopeEmpty'}
        return subset

    def _export_preview_result(self, subset, flat=False):
        import hashlib
        import obsidian_export
        files, counts = obsidian_export.plan(subset, keep_thinking=True, flat=flat)
        digest = hashlib.sha256()
        for name in sorted(files, key=str):
            for value in (str(name).encode('utf-8'), files[name]):
                value = value.encode('utf-8') if isinstance(value, str) else value
                digest.update(len(value).to_bytes(8, 'big'))
                digest.update(value)
        rows = list(subset)
        if not flat:
            cat = getattr(subset, 'catalog', {})
            rows += cat.get('projects', []) + cat.get('memories', [])
        result = {key: counts.get(key, 0) for key in
                  ('conversations', 'attachment_notes', 'attachments', 'projects', 'documents', 'memories', 'indexes', 'md')}
        result.update(platforms=len({r.get('source') or 'claude' for r in rows}),
                      accounts=len({r['account_id'] for r in rows if r.get('account_id')}),
                      fingerprint=digest.hexdigest())
        return result

    def preview_export(self, opts=None):
        """Read the exact export plan without a picker, writes or operation records."""
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            return self._preview_export(opts=opts)

    def preview_project_export(self, ids):
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            return self._preview_export(ids=ids, flat=True)

    def _preview_export(self, opts=None, ids=None, flat=False):
        with self._lock:
            try:
                subset = self._export_selection(self._library(), opts=opts, ids=ids, flat=flat)
                if isinstance(subset, dict):
                    return subset
                return self._export_preview_result(subset, flat=flat)
            except Exception as error:
                return {'error_code': 'internal', 'detail': f'{type(error).__name__}: {error}'}

    def _export_preview_matches(self, subset, expected, flat=False):
        return expected is None or (isinstance(expected, str) and
            self._export_preview_result(subset, flat=flat)['fingerprint'] == expected)

    def export_md(self, opts=None):
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            return self._operation_call('export', self._export_md, (opts,), opts)

    def _export_md(self, opts=None):
        """All scopes select conversations; every snapshot shares the platform/month layout."""
        import obsidian_export
        opts = opts if isinstance(opts, dict) else {}
        if (opts.get("scope") or "all") not in self.EXPORT_SCOPES:
            return {"error_code": "internal", "detail": "bad scope"}
        chosen = self._pick_dir(ROOT / "exports")
        if chosen is None:
            return {"cancelled": True}
        with self._lock:
            try:
                sub = self._export_selection(self._library(), opts=opts)
                if isinstance(sub, dict):
                    return sub
                if not self._export_preview_matches(sub, opts.get('preview_fingerprint')):
                    return {'error_code': 'exportPreviewChanged'}
                destination = ROOT / "exports" if Path(chosen).resolve() == ROOT.resolve() else chosen
                return self._export_with_history(sub, destination)
            except Exception as e:
                return {"error_code": "internal", "detail": f"{type(e).__name__}: {e}"}

    def export_project_md(self, ids, preview_fingerprint=None):
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            return self._operation_call('project_export', self._export_project_md, (ids, preview_fingerprint), None)

    def _export_project_md(self, ids, preview_fingerprint=None):
        """Export exactly the selected compound identities, with a flat conversation layout."""
        import obsidian_export
        if not isinstance(ids, list) or not ids or any(not isinstance(i, str) or not i for i in ids):
            return {'error_code': 'exportScopeEmpty'}
        chosen = self._pick_dir(ROOT / 'exports')
        if chosen is None:
            return {'cancelled': True}
        with self._lock:
            try:
                subset = self._export_selection(self._library(), ids=ids, flat=True)
                if isinstance(subset, dict):
                    return subset
                if not self._export_preview_matches(subset, preview_fingerprint, flat=True):
                    return {'error_code': 'exportPreviewChanged'}
                destination = ROOT / 'exports' if Path(chosen).resolve() == ROOT.resolve() else chosen
                return self._export_with_history(subset, destination, flat=True)
            except Exception as error:
                return {'error_code': 'internal', 'detail': f'{type(error).__name__}: {error}'}

    def _export_with_history(self, subset, destination, flat=False):
        import obsidian_export
        result = obsidian_export.export_snapshot(subset, destination, keep_thinking=True,
                                                flat=flat, with_locations=True)
        locations = result.pop('locations')
        try:
            import export_history
            export_history.record(DATA_JSON.parent / 'export-history.json', result['path'], locations, flat=flat)
        except Exception as error:
            result['export_history_warning'] = f'{type(error).__name__}: {error}'
        import uuid
        token = uuid.uuid4().hex
        self._export_results[token] = str(Path(result['path']).resolve())
        if len(self._export_results) > 64:
            del self._export_results[next(iter(self._export_results))]
        result['export_token'] = token
        return result

    def get_export_locations(self, source, account_id=None):
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            import export_history
            with self._lock:
                try:
                    return {'locations': export_history.locations(DATA_JSON.parent / 'export-history.json', source, account_id)}
                except Exception as error:
                    return {'error_code': 'exportHistoryUnavailable', 'detail': f'{type(error).__name__}: {error}'}

    def open_export_folder(self, source, account_id, record_id):
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            import export_history
            with self._lock:
                try:
                    row = export_history.resolve(DATA_JSON.parent / 'export-history.json', source, account_id, record_id)
                except export_history.LocationError as error:
                    return {'error_code': error.code}
                except Exception as error:
                    return {'error_code': 'exportHistoryUnavailable', 'detail': f'{type(error).__name__}: {error}'}
                return self._open_export_path(row['path'], row['shared'])

    def open_export_result(self, token):
        """Open only a successful output from this session, even if index saving failed."""
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            with self._lock:
                path = self._export_results.get(token) if isinstance(token, str) else None
                if path is None:
                    return {'error_code': 'exportResultUnavailable'}
                return self._open_export_path(path)

    def _open_export_path(self, path, shared=False):
        try:
            if not Path(path).is_dir():
                return {'error_code': 'exportLocationMissing', 'path': path}
            os.startfile(path)
            return dict(ok=True, path=path, shared=shared)
        except Exception as error:
            return {'error_code': 'exportFolderOpenFailed', 'path': path,
                    'detail': f'{type(error).__name__}: {error}'}

    # ---- 界面设置(仅 theme/fontsize 白名单键;不碰数据 Api) ----

    def get_backup_usage(self):
        """Read physical bytes and logical history count without opening contents."""
        with self._context_guard:
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            try:
                import backup_manager
                rows, skipped = backup_manager._inventory(DATA_JSON)
                return dict(count=len(rows), bytes=sum(row['bytes'] for row in rows),
                            skipped=skipped, complete=skipped == 0)
            except Exception:
                return {'error_code': 'backupUsageUnavailable'}

    def _backup_action(self, action, *args):
        import backup_manager as backups
        with self._context_guard, self._lock:
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            try:
                if action == 'status':
                    return backups.status(DATA_JSON, *args)
                if action == 'keep':
                    self._backup_cleanup_preview = None
                    backups.set_keep(DATA_JSON, *args)
                    return {'ok': True}
                if action == 'protect':
                    self._backup_cleanup_preview = None
                    backups.protect(DATA_JSON, *args)
                    return {'ok': True}
                if action == 'preview':
                    import secrets
                    plan = backups.preview(DATA_JSON, *args)
                    token = secrets.token_hex(16)
                    self._backup_cleanup_preview = (self._context_id, token, plan)
                    return {k: plan[k] for k in ('count', 'bytes', 'skipped', 'candidates')} | {'token': token}
                if action == 'confirm':
                    cached = self._backup_cleanup_preview
                    if cached is None or cached[0] != self._context_id or cached[1] != args[0]:
                        return {'error_code': 'backupPreviewExpired'}
                    self._backup_cleanup_preview = None
                    return dict(ok=True, **backups.execute(DATA_JSON, cached[2]))
                raise backups.BackupError('backupManagementUnavailable')
            except Exception as error:
                code = str(error) if isinstance(error, backups.BackupError) else ''
                return {'error_code': code if code in ('backupPreviewExpired', 'backupManagementUnavailable') else 'backupManagementUnavailable'}

    def get_backup_management(self, offset=0):
        return self._backup_action('status', offset)

    def get_history_details(self, digest):
        with self._context_guard, self._lock:
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            try:
                import backup_restore
                return backup_restore.details(DATA_JSON, digest)
            except Exception as error:
                code = str(error)
                return {'error_code': code if code in ('historyCompressedInvalid', 'historyDigestMismatch', 'historyChanged', 'historyFormatInvalid') else 'backupManagementUnavailable'}

    def preview_history_conversion(self):
        with self._context_guard, self._lock:
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            try:
                import backup_history
                import secrets
                plan = backup_history.conversion_preview(DATA_JSON)
                token = secrets.token_hex(16)
                self._history_conversion_preview = (self._context_id, token, plan)
                return {key: value for key, value in plan.items() if key != 'binding'} | {'token': token}
            except Exception:
                return {'error_code': 'backupManagementUnavailable'}

    def start_history_preview(self, kind, include_legacy=False):
        """Only capture a vault and start work here; content checks never hold the context lock."""
        with self._context_guard:
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            if kind not in ('conversion', 'cleanup') or type(include_legacy) is not bool:
                return {'error_code': 'backupManagementUnavailable'}
            if self._vault_busy():
                return {'error_code': 'vaultBusy'}
            import secrets
            job = dict(token=secrets.token_hex(16), context=self._context_id, state='running',
                       processed=0, total=0)
            cancel = threading.Event()
            guard = threading.Lock()
            job['_cancel'], job['_guard'] = cancel, guard
            self._history_preview_job = job
            self._backup_cleanup_preview = None
            self._history_conversion_preview = None
            data = Path(DATA_JSON)
            def progress(value):
                with guard:
                    job.update(value)
            def run():
                try:
                    import backup_history
                    import backup_manager as backups
                    with self._lock:
                        if kind == 'conversion':
                            plan = backup_history.conversion_preview(data, cancel.is_set, progress)
                        else:
                            plan = backups.preview(data, include_legacy, cancel.is_set, progress)
                    # The library lock is released before taking the context lock.
                    with self._context_guard, guard:
                        if cancel.is_set() or job['context'] != self._context_id or self._history_preview_job is not job:
                            job['state'] = 'cancelled'
                            return
                        token = secrets.token_hex(16)
                        cached = (job['context'], token, plan)
                        if kind == 'conversion':
                            self._history_conversion_preview = cached
                            result = {k: v for k, v in plan.items() if k != 'binding'}
                        else:
                            self._backup_cleanup_preview = cached
                            result = {k: plan[k] for k in ('count', 'bytes', 'skipped', 'candidates')}
                        job.update(state='complete', result=dict(result, token=token))
                except Exception:
                    with guard:
                        job['state'] = 'cancelled' if cancel.is_set() else 'failed'
                        if not cancel.is_set():
                            job['error_code'] = 'backupManagementUnavailable'
            try:
                threading.Thread(target=run, daemon=True).start()
            except Exception:
                job['state'] = 'failed'
                return {'error_code': 'backupManagementUnavailable'}
            return dict(token=job['token'], state='running')

    def get_history_preview(self, token):
        with self._context_guard:
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            job = self._history_preview_job
            if job is None or job['token'] != token or job['context'] != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            with job['_guard']:
                return {key: value for key, value in job.items() if not key.startswith('_')}

    def cancel_history_preview(self, token):
        with self._context_guard:
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            job = self._history_preview_job
            if job is None or job['token'] != token or job['context'] != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            job['_cancel'].set()
            with job['_guard']:
                if job['state'] == 'complete':
                    job.pop('result', None)
                    job['state'] = 'cancelled'
                    self._backup_cleanup_preview = None
                    self._history_conversion_preview = None
            return {'ok': True}

    def confirm_history_conversion(self, token):
        with self._context_guard, self._lock:
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            cached = self._history_conversion_preview
            self._history_conversion_preview = None
            if cached is None or cached[0] != self._context_id or cached[1] != token:
                return {'error_code': 'backupPreviewExpired'}
            try:
                import backup_history
                import secrets
                job = dict(token=secrets.token_hex(16), context=self._context_id, state='running',
                           processed=0, total=cached[2]['count'], converted=0, skipped=0)
                cancel = threading.Event()
                job['_cancel'] = cancel
                self._history_conversion_job = job
                data = Path(DATA_JSON)
                def progress(value):
                    job.update(value)
                def run():
                    try:
                        with self._lock:
                            result = backup_history.conversion_execute(data, cached[2], cancel.is_set, progress)
                        job['result'] = dict(ok=True, **result)
                        job['state'] = 'complete'
                    except Exception as error:
                        job['error_code'] = 'backupPreviewExpired' if str(error) == 'backupPreviewExpired' else 'backupManagementUnavailable'
                        job['state'] = 'failed'
                threading.Thread(target=run, daemon=True).start()
                return dict(ok=True, token=job['token'], state='running')
            except Exception as error:
                return {'error_code': 'backupPreviewExpired' if str(error) == 'backupPreviewExpired' else 'backupManagementUnavailable'}

    def get_history_conversion(self, token):
        with self._context_guard:
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            job = self._history_conversion_job
            if job is None or job['token'] != token or job['context'] != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            return {key: value for key, value in job.items() if key != '_cancel'}

    def cancel_history_conversion(self, token):
        with self._context_guard:
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            job = self._history_conversion_job
            if job is None or job['token'] != token or job['context'] != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            job['_cancel'].set()
            return {'ok': True}

    def preview_history_restore(self, digest):
        with self._context_guard, self._lock:
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            try:
                import backup_restore
                import secrets
                plan, _ = backup_restore.preview(DATA_JSON, digest)
                token = secrets.token_hex(16)
                self._history_restore_preview = (self._context_id, token, digest, plan)
                return {key: value for key, value in plan.items() if key != 'binding'} | {'token': token}
            except Exception:
                return {'error_code': 'backupManagementUnavailable'}

    def confirm_history_restore(self, token, name):
        with self._context_guard, self._lock:
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            cached = self._history_restore_preview
            self._history_restore_preview = None
            if cached is None or cached[0] != self._context_id or cached[1] != token:
                return {'error_code': 'backupPreviewExpired'}
            parent = self._pick_dir('选择新仓库的父文件夹 / Choose parent folder for new vault')
            if parent is None:
                return {'cancelled': True}
            try:
                import backup_restore
                result = backup_restore.restore(DATA_JSON, cached[2], cached[3], parent, name, self._registry())
                if result.get('ok'):
                    self._restored_history_vaults.add(result['vault']['id'])
                return result
            except Exception as error:
                return {'error_code': 'backupPreviewExpired' if str(error) == 'backupPreviewExpired' else 'backupRestoreTargetInvalid'}

    def open_restored_history(self, vault_id):
        with self._context_guard:
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            if vault_id not in self._restored_history_vaults:
                return {'error_code': 'vaultContextExpired'}
            return self.switch_vault(vault_id, self._context_id)

    def start_storage_scan(self):
        with self._context_guard:
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            import secrets
            import storage_usage
            import threading
            token = secrets.token_hex(16)
            context = self._context_id
            root = Path(ROOT)
            self._storage_scan = dict(token=token, context=context, state='scanning')
            def cancelled():
                current = self._storage_scan
                return self._context_id != context or current is None or current['token'] != token
            def run():
                try:
                    result = storage_usage.scan(root, cancelled)
                    value = dict(token=token, context=context, state='complete', result=result)
                except Exception:
                    value = dict(token=token, context=context, state='failed', error_code='storageUnavailable')
                with self._context_guard:
                    if not cancelled():
                        self._storage_scan = value
            threading.Thread(target=run, daemon=True).start()
            return dict(token=token, state='scanning')

    def get_storage_scan(self, token):
        with self._context_guard:
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            value = self._storage_scan
            if value is None or value['token'] != token or value['context'] != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            return dict(value)

    def open_storage_folder(self, category):
        with self._context_guard:
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            paths = {'archive': 'library', 'attachments': 'library/attachments', 'sources': 'sources', 'history': 'library/backups', 'other': '.'}
            if category not in paths:
                return {'error_code': 'storageUnavailable'}
            path = Path(ROOT) / paths[category]
            if not path.is_dir() or any(item.is_symlink() or item.is_junction() for item in (path, *path.parents)):
                return {'error_code': 'storageUnavailable'}
            try:
                os.startfile(str(path))
                return {'opened': True}
            except OSError:
                return {'error_code': 'storageUnavailable'}

    def open_storage_export(self, token, index):
        with self._context_guard:
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            scan = self._storage_scan
            if (scan is None or scan['token'] != token or scan['context'] != self._context_id
                    or scan['state'] != 'complete' or type(index) is not int):
                return {'error_code': 'vaultContextExpired'}
            rows = scan['result']['external']
            if index < 0 or index >= len(rows):
                return {'error_code': 'storageUnavailable'}
            path = Path(rows[index]['path'])
            try:
                if not path.is_dir() or any(item.is_symlink() or item.is_junction() for item in (path, *path.parents)):
                    return {'error_code': 'storageUnavailable'}
                os.startfile(str(path))
                return {'opened': True}
            except OSError:
                return {'error_code': 'storageUnavailable'}

    def set_backup_retention(self, keep):
        return self._backup_action('keep', keep)

    def protect_backup(self, digest, enabled):
        return self._backup_action('protect', digest, enabled)

    def preview_backup_cleanup(self, include_legacy=False):
        return self._backup_action('preview', include_legacy)

    def confirm_backup_cleanup(self, token):
        return self._backup_action('confirm', token)

    def get_settings(self):
        """User settings and registered display name; isolated fixtures use folder name."""
        with self._context_guard:
            s = load_settings()
            s["vault_name"] = (self._vault_registry.current["name"] if self._vault_registry is not None and self._vault_registry.current else ROOT.name if ROOT is not None else "")
            return s

    def save_settings(self, settings):
        """写界面设置。白名单过滤:只收 theme/fontsize/lang 的合法值,其余键丢弃。
        lang 落盘后即时切窗口标题(决策 4-C;标题取后端自有常量,零任意串入口)。"""
        try:
            src = settings if isinstance(settings, dict) else {}
            s = {k: (src.get(k) if src.get(k) in allowed else DEFAULT_SETTINGS[k])
                 for k, allowed in SETTINGS_KEYS.items()}
            with self._settings_lock:
                core.atomic_write(SETTINGS_JSON, json.dumps(s, ensure_ascii=False, indent=1).encode('utf-8'))
                if self._window is not None:
                    self._window.set_title(APP_NAME if s["lang"] == "zh" else APP_NAME_EN)
            return {"ok": True}
        except Exception as e:
            return {"error_code": "internal", "detail": f"{type(e).__name__}: {e}"}

    # ---- 附件 ----

    def _resolve_attachment(self, saved):
        """附件路径安全校验(open/read 共用同一份,不是两处复制):
        resolve 后必须仍在 附件/ 之内,防构造 .. 越界变成任意文件读取/打开。
        返回 (Path, None) 或 (None, error_code);tuple 第二元素一处改动覆盖
        read/open 两个调用方,文案在前端 i18n 表(error.<code>)。"""
        for base in (ATTACH_DIR, MD_DIR / "attachments"):
            target = (base / str(saved)).resolve()
            if not target.is_relative_to(base.resolve()):
                return None, "attachmentEscape"
            if target.is_file():
                return target, None
        return None, "attachmentMissing"

    BLOCKED_OPEN_EXTS = frozenset({
        '.exe', '.com', '.bat', '.cmd', '.msi', '.msp', '.scr', '.hta',
        '.vbs', '.vbe', '.js', '.jse', '.wsf', '.wsh', '.ps1', '.lnk',
        '.reg', '.dll', '.cpl',
    })

    def open_attachment(self, saved):
        """系统默认程序打开附件(二进制/未知格式的兜底,B1 行为保留;拦截高危可执行/脚本扩展名)。"""
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            try:
                target, err = self._resolve_attachment(saved)
                if err:
                    return {"error_code": err}
                if target.suffix.lower() in self.BLOCKED_OPEN_EXTS:
                    return {"error_code": "attachmentBlockedExecutable"}
                os.startfile(str(target))
                return {"ok": True}
            except Exception as e:
                return {"error_code": "internal", "detail": f"{type(e).__name__}: {e}"}

    def open_external(self, url):
        """正文外链交系统默认浏览器(挂账 #15 甲案)。只放行 http/https——
        其余 scheme(file:/javascript:/mailto: 等)一律拒绝:os.startfile 对任意
        字符串都走 ShellExecute,不设闸等于把「经正文链接打开任意本地文件/协议」
        暴露给库内容(外部导入的对话,内容不可信)。正文外链的联网方是
        用户默认浏览器,与附件外开(open_attachment)同一先例。"""
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            try:
                u = str(url or "").strip()
                if not u.lower().startswith(("http://", "https://")):
                    return {"error_code": "linkBlocked"}
                os.startfile(u)
                return {"ok": True}
            except Exception as e:
                return {"error_code": "internal", "detail": f"{type(e).__name__}: {e}"}

    def read_attachment(self, saved):
        """app 内阅读附件:校验 + 读文件 + 判类型 + 组返回。纯读,不写任何文件。
        文本超 2MB 或编码异常 → 降级 binary,前端转走 open_attachment。"""
        request_context = self._context_id
        with self._context_guard:
            if request_context != self._context_id:
                return {'error_code': 'vaultContextExpired'}
            if ROOT is None:
                return {'error_code': 'vaultRequired'}
            try:
                target, err = self._resolve_attachment(saved)
                if err:
                    return {"error_code": err}
                ext = target.suffix.lower()
                name = target.name
                if ext in IMAGE_EXT:
                    # file:// 直链(拍板 1):src 由校验过的路径生成,前端不拼路径
                    return {"kind": "image", "name": name, "src": target.as_uri()}
                if ext in MD_EXT or ext in TEXT_EXT:
                    if target.stat().st_size > TEXT_MAX_BYTES:
                        return {"kind": "binary", "name": name}
                    try:
                        content = target.read_text(encoding="utf-8")
                    except UnicodeDecodeError:
                        return {"kind": "binary", "name": name}
                    return {"kind": "markdown" if ext in MD_EXT else "text",
                            "name": name, "content": content}
                return {"kind": "binary", "name": name}
            except Exception as e:
                return {"error_code": "internal", "detail": f"{type(e).__name__}: {e}"}


def create_window():
    """建窗参数的唯一来源:main() 与真实开窗测试共用,防止测试配置与实际漂移。
    启动时序(i18n 2b §7.6):开窗前 load_settings 取 lang 定初始标题,
    否则英文用户开 app 任务栏是中文标题;窗口引用注入 Api(切语言 set_title 用)。
    用 file:// URI 直载而非本地路径:pywebview 收到路径会起内置 http server,
    其根目录是 web/,../vendor/ 在根之外必 404(B1 验收踩过的坑)。"""
    lang = load_settings()["lang"]
    api = Api()
    win = webview.create_window(
        APP_NAME if lang == "zh" else APP_NAME_EN,
        WEB_INDEX.resolve().as_uri(), js_api=api,
        width=1150, height=800, min_size=(760, 500))
    api._window = win
    return win


# ---- 1.3.1 · 启动失败处置 ---------------------------------------------------
# 面①:失败兜底(防线③=清理+指引,④=弹窗+日志;②=exe.config 随包,①=README 前置)。
#   自重启已移除(Q-3R 裁定③):冻结产物 Popen 的子进程会换 CLR 后端(T-2 实测,
#   坏掉的自愈比没有更糟),故清标记后只指引用户手动重开。
# 面②:WebView2 缺席态检测与提示(防线⑤,D-5;只提示、绝不阻断)。
# 弹窗一律 ctypes+user32(产物无 _tkinter.pyd,tkinter 不可用);文案双语并列——
# 此时 i18n 未加载、语言偏好未读取,什么都不能依赖。

WEBVIEW2_URL = "https://developer.microsoft.com/en-us/microsoft-edge/webview2/"  # 与 README 同源(F-9)
_WEBVIEW2_KEYS = (
    (winreg.HKEY_LOCAL_MACHINE,
     r"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"),
    (winreg.HKEY_CURRENT_USER,
     r"Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"),
)

# 弹窗文案三支(Q-3R §2-4):归因句在弹窗出现那一刻必须仍成立,判定优先序 =
# 甲(failed>0:有标记清不动,解锁指引成立)→ 丙(removed>0 且 failed=0:已清净,
# 请手动重开)→ 乙(双零:与标记无关,指路 issue)。四格穷举无歧义,(>0,>0) 落甲
# ——未清掉的那部分标记使解锁指引仍为真。末两行三支通用。
_FAIL_TEXT_MARK = (
    "MultiChat Archive could not start\n"
    "The app failed to load a required runtime component.\n\n"
    "Most likely cause: Windows marked the downloaded files as \"from the internet\".\n"
    "How to fix: right-click the downloaded .zip -> Properties -> if an \"Unblock\"\n"
    "checkbox is shown, tick it -> OK -> unpack again.\n"
    "If you already unblocked it and it still fails, please open an issue on GitHub\n"
    "and attach the details below or the log file.\n\n"
    "MultiChat Archive 无法启动\n"
    "程序未能加载所需的运行时组件。\n\n"
    "最常见的原因:Windows 把下载的文件标记为\"来自网络\"。\n"
    "解决方法:右键下载的 .zip → 属性 → 若出现\"解除锁定\"复选框则勾选 → 确定 → 重新解压。\n"
    "若已解除锁定仍然失败,请到 GitHub 提交 issue,并附上下方的错误详情或日志文件。\n\n"
    "Details / 错误详情: {details}\n"
    "Full log / 完整日志: {log}"
)
_FAIL_TEXT_OTHER = (
    "MultiChat Archive could not start\n"
    "The app failed to load a required runtime component.\n\n"
    "The app checked its own folder for the \"downloaded from the internet\" mark\n"
    "and already handled it — that was not the cause, so the problem is probably\n"
    "something else.\n"
    "Please open an issue on GitHub and attach the details below or the log file.\n\n"
    "MultiChat Archive 无法启动\n"
    "程序未能加载所需的运行时组件。\n\n"
    "程序已检查并处理过自身文件夹的\"来自网络\"标记,那不是本次的原因,问题可能在别处。\n"
    "请到 GitHub 提交 issue,并附上下方的错误详情或日志文件。\n\n"
    "Details / 错误详情: {details}\n"
    "Full log / 完整日志: {log}"
)
_FAIL_TEXT_CLEARED = (
    "MultiChat Archive could not start\n"
    "The app failed to load a required runtime component.\n\n"
    "Windows had marked the downloaded files as \"from the internet\";\n"
    "the app has now removed that mark from the files in its folder.\n"
    "Please close this message and start the app again.\n"
    "If it still fails after reopening, please open an issue on GitHub\n"
    "and attach the details below or the log file.\n\n"
    "MultiChat Archive 无法启动\n"
    "程序未能加载所需的运行时组件。\n\n"
    "Windows 曾把下载的文件标记为\"来自网络\";程序现已清除自身文件夹内文件上的该标记。\n"
    "请关闭本提示后,重新打开程序。\n"
    "若重新打开后仍然失败,请到 GitHub 提交 issue,并附上下方的错误详情或日志文件。\n\n"
    "Details / 错误详情: {details}\n"
    "Full log / 完整日志: {log}"
)

_WEBVIEW2_TEXT = (
    "WebView2 Runtime may be missing\n"
    "MultiChat Archive uses Microsoft Edge WebView2 to render its interface.\n"
    "It was not detected on this system.\n"
    "If the window appears blank, install the WebView2 Runtime from:\n"
    "{url}\n"
    "The app will continue starting.\n\n"
    "可能缺少 WebView2 运行时\n"
    "MultiChat Archive 使用微软 Edge WebView2 显示界面,本机未检测到它。\n"
    "若窗口显示为空白,请从以下地址安装 WebView2 运行时:\n"
    "{url}\n"
    "程序将继续启动。"
).format(url=WEBVIEW2_URL)


def _msgbox(text, utype):
    """兜底弹窗。自身容错——异常处理器内绝不再抛(§六 要点 5)。
    utype:0x00010010=OK|ICONERROR|SETFOREGROUND,0x00010040=OK|ICONINFORMATION|SETFOREGROUND。"""
    try:
        ctypes.windll.user32.MessageBoxW(None, text, APP_NAME_EN, utype)
    except Exception:
        pass


def _write_startup_log(text):
    """启动日志:先 exe 同级(与 settings.json 同址),失败降级 %TEMP%,再失败返回 None。"""
    for base in (APP_DIR, Path(tempfile.gettempdir())):
        try:
            path = Path(base) / "startup-error.log"
            with open(path, "a", encoding="utf-8") as f:
                f.write(text)
            return path
        except OSError:
            continue
    return None


def _strip_motw(root):
    """清 root 树内全部文件的 Zone.Identifier 流(MOTW,阻断 .NET 加载托管程序集)。
    只在捕获启动异常后被调,正常路径不动用户文件(HS-14);作用面=全目录——托管件
    散布 pythonnet\\ 与 webview\\lib 等多处,按目录收窄不可靠(E-2 实测);逐件独立
    容错、单件失败不中断,已加载件的流亦可删(E-3 占用态实测)。
    返回 (removed, failed, dir_errors):removed=实际删除数;failed=清不掉的
    (文件级流删除失败 + 目录级列举失败,合并计——判定只认"有没有清不掉的",
    不分层级,Q-3R §3-3);dir_errors=其中目录级条数,供日志。
    ★ os.walk 必须带 onerror——默认 None 会把无权限子树静默跳过,其内标记
    既清不到也数不到,failed 便是假的(T-3 实测:removed=55 failed=0 而 99 件仍在)。"""
    removed = failed = 0
    walk_errors = []
    def _on_walk_error(err):
        walk_errors.append(getattr(err, "filename", None) or "?")
    for dirpath, _dirs, names in os.walk(root, onerror=_on_walk_error):
        for name in names:
            try:
                os.remove(os.path.join(dirpath, name) + ":Zone.Identifier")
                removed += 1
            except FileNotFoundError:
                pass              # 无该流:此件本就无标记
            except OSError:
                failed += 1       # 流在场但删除失败:标记仍在
    failed += len(walk_errors)    # 目录级失败并入 failed:那棵子树内的标记状态未知且未清
    return removed, failed, len(walk_errors)


def _handle_start_failure(exc):
    """启动失败处置(D-1 宽捕获):防线③=清理+指引(Q-3R 裁定③)。自重启已移除
    ——冻结产物 Popen 的子进程会换 CLR 后端而换一个更看不懂的错(T-2 实测),
    坏掉的自愈比没有更糟;清净标记后只给一句真话 + 一个可执行动作(手动重开)。
    文案三支按 (removed, failed) 判定,优先序:甲 failed>0 → 丙 removed>0 →
    乙 双零;(>0,>0) 落甲——未清掉的那部分使解锁指引仍为真。
    全程不得再抛异常;strip 与日志各自自护。"""
    removed = failed = direrrs = 0
    try:
        removed, failed, direrrs = _strip_motw(APP_DIR)
    except Exception:
        removed = failed = direrrs = 0
    if failed > 0:
        branch = "strip-failed"   # 支甲:有标记清不掉(只读子树等,含目录级失败)
    elif removed > 0:
        branch = "cleared"        # 支丙:标记已清净,指引手动重开
    else:
        branch = "no-mark"        # 支乙:全目录零标记,与 MOTW 无关
    entry = "[%s] MultiChat Archive %s startup failure branch=%s removed=%d failed=%d direrrs=%d\n%s\n" % (
        datetime.now().isoformat(), APP_VERSION, branch, removed, failed, direrrs,
        "".join(traceback.format_exception(exc)))
    log_path = _write_startup_log(entry)
    msg = str(exc).splitlines()[0] if str(exc) else ""
    log_note = str(log_path) if log_path else "(could not write log / 未能写入日志)"
    if branch == "strip-failed":
        text = _FAIL_TEXT_MARK
    elif branch == "cleared":
        text = _FAIL_TEXT_CLEARED
    else:
        text = _FAIL_TEXT_OTHER
    _msgbox(text.format(
        details="%s: %s" % (type(exc).__name__, msg), log=log_note), 0x00010010)
    sys.exit(1)


def _webview2_state():
    """三态判读(§6-B 约束二 + 开工前补充裁定①):present=pv 非空且非 0.0.0.0;
    missing=键/值不存在或为空;unknown=读取机制本身失效,或 pv=0.0.0.0(卸载残留
    形态)——坏判据不下结论;漏报只回到现状,误报是新增伤害,故 unknown 不弹。"""
    absent = unknown = False
    for root, sub in _WEBVIEW2_KEYS:
        try:
            with winreg.OpenKey(root, sub) as key:
                pv = winreg.QueryValueEx(key, "pv")[0]
        except FileNotFoundError:
            absent = True
            continue
        except Exception:
            unknown = True
            continue
        if not isinstance(pv, str) or pv == "":
            absent = True
        elif pv == "0.0.0.0":
            unknown = True
        else:
            return "present"
    if unknown:
        return "unknown"
    return "missing" if absent else "unknown"


def _warn_if_webview2_missing():
    """面②(防线⑤):只提示、绝不阻断(HS-16)——任何分支都正常返回并继续
    webview.start();检测全程自护(约束三),unknown 不弹、仅记日志。"""
    try:
        state = _webview2_state()
        if state == "missing":
            _msgbox(_WEBVIEW2_TEXT, 0x00010040)
        elif state == "unknown":
            _write_startup_log("[%s] webview2 check inconclusive; continuing\n"
                               % datetime.now().isoformat())
    except Exception:
        pass


def main():
    if '--rule-selftest' in sys.argv:
        import rule_selftest
        idx = sys.argv.index('--rule-selftest')
        sys.argv = [sys.argv[0], sys.argv[idx + 1]] if idx + 1 < len(sys.argv) else [sys.argv[0]]
        rule_selftest.main()
        return
    _warn_if_webview2_missing()   # 面②:检测 + 提示,绝不阻断
    try:                          # 面①:包住建窗与 start(故障实测崩在 start,§一 堆栈)
        create_window()
        # http_server=False:显式零端口(任务书 §八.5),file:// 下 ../vendor 相对引用可达
        webview.start(debug=False, http_server=False)  # B3 收口:交付形态,尺寸 HUD 除役(挂账 #4)
    except Exception as exc:      # D-1 宽:其他启动失败形态同样需要人类可读提示
        _handle_start_failure(exc)


if __name__ == "__main__":
    main()

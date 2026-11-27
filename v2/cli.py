# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 Hanbai Han
# SPDX-License-Identifier: GPL-3.0-or-later
"""
Claude 备份工具 · v2 命令行壳(B0 验收工具 + 开发期后备入口)
==========================================================
当前入口使用严格导入、内部附件、安全保存和独立导出批次；不生成 viewer.html。
纯逻辑在 core.py 和 obsidian_export.py，本文件只做:
参数解析、路径默认值、硬停止策略、打印。

用法(在项目根目录运行):
    python v2/cli.py                   # 扫描合并 源文件/ 下所有备份子文件夹
    python v2/cli.py --src <目录>      # 只处理指定目录(测试/单独合并用)
    python v2/cli.py --no-thinking     # md 里不输出 thinking 折叠块
"""
import argparse
import sys
from collections import Counter
from pathlib import Path

import core
import catalog
import import_engine
import compat_reports
import obsidian_export

# 数据层在项目根(v2/ 的上一级);将来 app 用 config.json 指 vault,这里是 CLI 默认值
ROOT = Path(__file__).resolve().parent.parent
SRC_ROOT = ROOT / "源文件"
LIBRARY = ROOT / "library"
MD_DIR = LIBRARY / "md"
DATA_JSON = LIBRARY / "data.json"
CHANGELOG = ROOT / "CHANGELOG.md"
LAST_REPORT = None


def main():
    global LAST_REPORT
    args=_arguments();LAST_REPORT=None
    try:observer=compat_reports.Collector(import_engine.capture())
    except Exception:observer=None
    failure=None;cancelled=False
    with compat_reports.bind(observer):
        if args.src:compat_reports.event('bind_inputs',[Path(args.src)])
        try:
            with import_engine.begin_import() as session:
                compat_reports.event('set_snapshot',session.snapshot)
                return _main(session,args)
        except BaseException as error:
            failure=error;cancelled=isinstance(error,KeyboardInterrupt)
            if not cancelled:compat_reports.event('failed',error,'COMMIT_FAILED' if observer and observer.commit_started else 'INPUT_INVALID')
            raise
        finally:
            if observer is not None:
                try:LAST_REPORT=observer.finish({'cancelled':True} if cancelled else {},error=failure)
                except Exception:LAST_REPORT=None
            if args.report_dir:
                try:
                    if LAST_REPORT is None:raise ValueError('REPORT_UNAVAILABLE')
                    formats=['json','markdown'] if args.report_format=='both' else [args.report_format]
                    saved=LAST_REPORT.save(args.report_dir,formats)
                    print('REPORT_SAVE_FAILED' if saved['failed'] else 'REPORT_SAVED')
                except Exception:print('REPORT_SAVE_FAILED')


def _arguments():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Claude 备份还原(v2 核心):解析→去重合并→md")
    ap.add_argument("--src", default=None,
                    help="只处理指定目录(含 conversations.json);"
                         "缺省则扫描 源文件/ 下所有备份子文件夹")
    ap.add_argument("--no-thinking", action="store_true",
                    help="md 中不输出 thinking 折叠块(data.json 始终保留)")
    ap.add_argument('--account-id', default='', help='本地账号 ID；缺省保留未标记账号')
    ap.add_argument('--report-dir',default=None,help='主动将本次匿名导入报告另存到已有目录')
    ap.add_argument('--report-format',choices=['json','markdown','both'],default='both')
    return ap.parse_args()


def _main(session,args):

    if args.src:
        import import_plan
        src_dirs = import_plan.find_selected_folders([Path(args.src)])
    else:
        if not SRC_ROOT.is_dir():
            compat_reports.event('problem','READ_ERROR','read')
            sys.exit(f"⚠️ 找不到总文件夹 {SRC_ROOT},按 §5.4 停止。")
        import import_plan
        src_dirs = import_plan.find_folders(SRC_ROOT)
        if not src_dirs:
            compat_reports.event('problem','READ_ERROR','read')
            sys.exit(f"⚠️ {SRC_ROOT} 下没有含 conversations.json 的备份子文件夹。")

    # 先全部解析清洗,统一过未知块检查,确认安全后才写任何文件
    stats = Counter()
    compat_reports.event('bind_inputs',src_dirs)
    session.bind(src_dirs)
    rule_snapshot = session.snapshot
    batches = []
    for d in src_dirs:
        try:
            cleaned = import_engine.load_conversations(d, stats, snapshot=rule_snapshot)
        except FileNotFoundError:
            sys.exit(f"⚠️ 找不到对话 JSON/ZIP: {d}")
        except core.BackupValidationError as e:
            sys.exit(f"⚠️ {e}")
        batches.append((d.name, cleaned))
        print(f"读入 {len(cleaned)} 篇对话(读取目录:{d.resolve()})")

    unknown = core.unknown_blocks(stats)
    if unknown:  # §5.3 硬停止:未知块类型可能丢正文,不写任何输出
        compat_reports.event('problem','UNKNOWN_CONTENT','preflight')
        print("⚠️ 发现未知 content 块类型,已停止、未写任何文件,等 Stone 决定:")
        for k, v in sorted(unknown.items()):
            print(f"   {k}: {v} 个")
        sys.exit(1)

    ignored = core.ignored_blocks(stats)
    if ignored:
        print("已知可忽略块（已丢弃）：" + ", ".join(f"{k}×{v}" for k, v in sorted(ignored.items())))
    for k in sorted(stats):
        if k.startswith("read:"):
            print("读取对话文件: " + k[5:])
        elif k.startswith("skip:"):
            print("未作为对话读取: " + k[5:])
    print(f"清单: 已核对 {stats['manifest:ok']} 份 / 未核对 {stats['manifest:unchecked']} 份")

    # 逐文件夹合并;顺序不影响结果(同 uuid 永远 updated_at 新者胜)
    library = core.load_library(DATA_JSON)
    library.attachments_dir = LIBRARY / "attachments"
    merge_logs = []
    for label, cleaned in batches:
        for c in cleaned:
            catalog.account(library, args.account_id, c.get('source') or 'claude')
            if args.account_id:
                c['account_id'] = args.account_id
        library, m = core.merge_into_library(cleaned, library,account_id=args.account_id)
        merge_logs.append((label, m))
    for d in src_dirs:
        supplemental = import_engine.load_supplements(d, snapshot=rule_snapshot)
        if supplemental['projects'] or supplemental['memories']:
            library, counts = catalog.merge_supplements(library, supplemental, args.account_id)
            print('项目/文档/记忆: ' + str(counts))

    # 先标注附件文件名再落 data.json,保证 saved 字段齐全
    session.verify()
    core.assert_library_privacy(library)
    compat_reports.event('begin_commit')
    writes = core.annotate_attachments(library)
    core.preflight_save(library,DATA_JSON)
    for _, cleaned in batches:
        writes.update(getattr(cleaned, 'asset_writes', None) or {})
    core.validate_attachment_targets(writes,LIBRARY / 'attachments')
    for name, text in writes.items():
        path = LIBRARY / "attachments" / name
        data = text if isinstance(text, bytes) else text.encode("utf-8")
        if not path.is_file() or path.read_bytes() != data:
            compat_reports.event('before_artifact',path)
            core.atomic_write(path, data)
    compat_reports.event('before_primary',DATA_JSON,bool(getattr(library,'catalog',{})))
    core.save_library(library, DATA_JSON, attachments_dir=LIBRARY / "attachments")
    compat_reports.event('primary_committed')
    compat_reports.event('export_started')
    result = obsidian_export.export_snapshot(library, ROOT / "exports", keep_thinking=not args.no_thinking)
    compat_reports.event('export_committed')
    n_md, n_attach = result["md"], result["attachments"]
    compat_reports.event('stage','auxiliary')
    core.append_changelog(CHANGELOG, merge_logs, len(library))
    compat_reports.event('operation_logged','written')

    print(f"块统计: text {stats.get('text', 0)} · thinking {stats.get('thinking', 0)}"
          f" · tool_use {stats.get('tool_use', 0)}(其中 create_file {stats.get('created_file', 0)})"
          f" · tool_result 丢弃 {stats.get('tool_result', 0)}"
          f" · text兜底 {stats.get('fallback_text', 0)}")
    for label, m in merge_logs:
        print(f"合并[{label}]: 新增 {m['added']} / 更新 {m['updated']} / 跳过 {m['skipped']}")
    print(f"输出: data.json({len(library)} 篇) · md {n_md} 个 · 附件 {n_attach} 个 → {result['path']}")


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 Hanbai Han
# SPDX-License-Identifier: GPL-3.0-or-later
"""
Claude 备份工具 · v2 命令行壳(B0 验收工具 + 开发期后备入口)
==========================================================
参数与行为和 v1/restore.py 一致(不生成 viewer.html——那是 v1 静态方案的
产物,B1 起前端走运行时取数)。全部逻辑在 core.py,本文件只做:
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

# 数据层在项目根(v2/ 的上一级);将来 app 用 config.json 指 vault,这里是 CLI 默认值
ROOT = Path(__file__).resolve().parent.parent
SRC_ROOT = ROOT / "源文件"
LIBRARY = ROOT / "library"
MD_DIR = LIBRARY / "md"
DATA_JSON = LIBRARY / "data.json"
CHANGELOG = ROOT / "CHANGELOG.md"


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Claude 备份还原(v2 核心):解析→去重合并→md")
    ap.add_argument("--src", default=None,
                    help="只处理指定目录(含 conversations.json);"
                         "缺省则扫描 源文件/ 下所有备份子文件夹")
    ap.add_argument("--no-thinking", action="store_true",
                    help="md 中不输出 thinking 折叠块(data.json 始终保留)")
    args = ap.parse_args()

    if args.src:
        src_dirs = [Path(args.src)]
    else:
        if not SRC_ROOT.is_dir():
            sys.exit(f"⚠️ 找不到总文件夹 {SRC_ROOT},按 §5.4 停止。")
        src_dirs = core.find_backup_folders(SRC_ROOT)
        if not src_dirs:
            sys.exit(f"⚠️ {SRC_ROOT} 下没有含 conversations.json 的备份子文件夹。")

    # 先全部解析清洗,统一过未知块检查,确认安全后才写任何文件
    stats = Counter()
    batches = []
    for d in src_dirs:
        try:
            cleaned = core.load_backup_folder(d, stats)
        except FileNotFoundError:
            sys.exit(f"⚠️ 找不到 {d / 'conversations.json'},按 §5.4 停止。"
                     "请用 --src 指定含 conversations.json 的目录。")
        batches.append((d.name, cleaned))
        print(f"读入 {len(cleaned)} 篇对话(源:{d.name})")

    unknown = core.unknown_blocks(stats)
    if unknown:  # §5.3 硬停止:未知块类型可能丢正文,不写任何输出
        print("⚠️ 发现未知 content 块类型,已停止、未写任何文件,等 Stone 决定:")
        for k, v in sorted(unknown.items()):
            print(f"   {k}: {v} 个")
        sys.exit(1)

    # 逐文件夹合并;顺序不影响结果(同 uuid 永远 updated_at 新者胜)
    library = core.load_library(DATA_JSON)
    merge_logs = []
    for label, cleaned in batches:
        library, m = core.merge_into_library(cleaned, library)
        merge_logs.append((label, m))

    # 先标注附件文件名再落 data.json,保证 saved 字段齐全
    core.annotate_attachments(library)
    core.save_library(library, DATA_JSON)
    n_md, n_attach = core.export_md(library, MD_DIR, keep_thinking=not args.no_thinking)
    core.append_changelog(CHANGELOG, merge_logs, len(library))

    print(f"块统计: text {stats.get('text', 0)} · thinking {stats.get('thinking', 0)}"
          f" · tool_use {stats.get('tool_use', 0)}(其中 create_file {stats.get('created_file', 0)})"
          f" · tool_result 丢弃 {stats.get('tool_result', 0)}"
          f" · text兜底 {stats.get('fallback_text', 0)}")
    for label, m in merge_logs:
        print(f"合并[{label}]: 新增 {m['added']} / 更新 {m['updated']} / 跳过 {m['skipped']}")
    print(f"输出: data.json({len(library)} 篇) · md {n_md} 个 · 附件 {n_attach} 个 → {LIBRARY}")


if __name__ == "__main__":
    main()

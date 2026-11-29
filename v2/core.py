# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 Hanbai Han
# SPDX-License-Identifier: GPL-3.0-or-later
"""
Claude 备份工具 · v2 核心模块(B0 产物)
=======================================
可被 import 的纯逻辑层:解析(adapter)→ 合并 → 导出 md。
历史 B0 与 v1 对齐；当前版本增加严格导入、安全保存及独立 Obsidian 导出。

- 所有函数用参数接收路径,无模块级 ROOT 常量 —— 将来 Api / config.json
  可把 vault 指到任意位置。
- Claude 专属解析(chat_messages 树、content 块方言)全部隔离在
  [adapter 层];合并/导出只见公共 schema。加 GPT/Gemini = 只加
  normalize_gpt()/normalize_gemini(),其余层零改动(迁移计划 §十)。

公共 schema(data.json 里的一篇对话):
    { uuid, name, summary, created_at, updated_at,
      messages: [ { sender, created_at,
                    blocks: [ {t: text|thinking|tool|created_file|artifact, ...} ],
                    atts: [文件名] } ] }

标准库 only,离线。调用方(cli.py / 将来的 Api)负责硬停止策略与打印。
"""
import json
import copy
import math
import base64
import hashlib
import os
import re
import tempfile
import zipfile
import compat_reports as _reports
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 2   # Compact catalog + externalized binary attachments; legacy v3 migrates on save.

# artifact 类工具名(留接口,现网数据未出现);create_file 与新版 Write 单独处理
ARTIFACT_TOOL_NAMES = {"artifacts", "artifact"}
# Claude 新版文件工具 Write(file_path, content):
# 收所有路径下的文档/数据类文件,以及显式写入交付目录 /mnt/user-data/outputs/ 的任意文件;
# 过滤 /home/claude 或 /tmp 下的一次性临时辅助脚本(.py/.sh 等),避免对话与导出目录刷屏。
CLAUDE_WRITE_DOC_EXTS = frozenset({
    ".md", ".markdown", ".txt", ".html", ".htm",
    ".csv", ".tsv", ".svg", ".json", ".yaml", ".yml", ".xml",
})


def _is_claude_write_attachment(path: str) -> bool:
    norm = str(path or "").replace("\\", "/")
    if not norm:
        return False
    ext = Path(norm).suffix.lower()
    return ext in CLAUDE_WRITE_DOC_EXTS or "/mnt/user-data/outputs/" in norm


def _delivered_tool_label(name: str, inp: dict) -> str:
    key = "files" if name == "SendUserFile" else "filepaths"
    raw = inp.get(key)
    if not isinstance(raw, list):
        return name
    names = []
    for item in raw:
        if isinstance(item, str) and item.strip():
            base = item.replace("\\", "/").rstrip("/").split("/")[-1]
            if base:
                names.append(base)
    return (name + " · " + ", ".join(names)) if names else name

# Explicitly reviewed provider metadata, separate from unknown content.
CLAUDE_KNOWN_IGNORABLE = frozenset({"injected_prompt_block"})
PRIVACY_FORBIDDEN_KEYS = frozenset({"account", "extracted_content"})


class BackupValidationError(ValueError):
    """Invalid/ambiguous source data; callers must reject before writing."""
    def __init__(self,message,*,code=None,stage=None,reason=None,input_path=None):
        super().__init__(message)
        self.report_code=code;self.report_stage=stage
        self.report_reason = reason
        self.report_input = str(input_path) if input_path is not None else None

# md 发言人标签:与 web/app.js 的 SOURCE_LABEL 是两份独立常量,语义须一致、
# 改一处须同步另一处——有意的重复(core 不依赖前端),不是可消除的坏味道。
# 未知 source 回退原串。
# i18n 边界:md 导出文案不进 i18n——export_md 的输出必须只由 data.json 决定;
# 若 md 内容随 settings.json 的界面语言变化,同一 vault 在不同语言下会导出
# 不同字节的 md,归档产物不得耦合界面偏好。
SOURCE_LABEL_MD = {"claude": "Claude", "deepseek": "DeepSeek", "gpt": "ChatGPT", "grok": "Grok", "gemini": "Gemini"}

ILLEGAL_FN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


# ================================================================ 工具函数

def clean_filename(name: str, max_len: int = 50) -> str:
    """清洗文件名非法字符,压缩空白,去尾随空格与点,超长截断。"""
    name = ILLEGAL_FN.sub("", name or "")
    name = re.sub(r"\s+", " ", name).strip()[:max_len].rstrip(" .")
    return name if name else "untitled"


def date8(iso: str) -> str:
    """'2026-07-04T17:01:11.948550Z' → '20260704';解析失败返回 '00000000'。"""
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", iso or "")
    return "".join(m.groups()) if m else "00000000"


def to_utc_iso(iso: str) -> str:
    """带时区 ISO → UTC 'Z' 风格(与 Claude 导出同风格,保证跨平台字符串可比)。
    无时区视为 UTC;解析失败原样返回(宽容)。Claude 值已是 Z/UTC,不经此函数。"""
    if not iso:
        return ""
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f") + "Z"
    except ValueError:
        return iso


def attach_filename(conv_uuid: str, path: str, used: set) -> str:
    """附件文件名 = {对话uuid前8}-{basename清洗};重名追加 -2/-3。"""
    base = clean_filename(Path(path or "file").name, 80)
    stem, dot, ext = base.rpartition(".")
    if not dot:
        stem, ext = base, ""
    cand = f"{conv_uuid[:8]}-{base}"
    i = 1
    while cand in used:
        i += 1
        cand = f"{conv_uuid[:8]}-{stem}-{i}{dot}{ext}" if dot else f"{conv_uuid[:8]}-{base}-{i}"
    used.add(cand)
    return cand


# ================================================================ adapter 层
# Claude 专属:导出格式的一切方言只活在本段。

def _build_main_chain(chat_messages: list) -> list:
    """按 parent_message_uuid 从根走到叶,分叉时每层取最后一个子节点。
    链走不通(缺根/断链)时回退原始顺序。"""
    if not chat_messages:
        return []
    by_uuid = {m.get("uuid"): m for m in chat_messages}
    children = {}  # parent_uuid -> [child, ...] 保持原始顺序
    roots = []
    for m in chat_messages:
        p = m.get("parent_message_uuid")
        if p in by_uuid:
            children.setdefault(p, []).append(m)
        else:
            roots.append(m)
    if not roots:
        return list(chat_messages)  # 断链兜底
    chain = []
    seen=set()
    node = roots[-1]
    while node is not None:
        if id(node) in seen:
            raise BackupValidationError('Cyclic selected Claude chain',code='CHAIN_INVALID',stage='chain')
        seen.add(id(node))
        chain.append(node)
        kids = children.get(node.get("uuid"))
        node = kids[-1] if kids else None
    # 链明显短于总数且无分叉解释时,宁可保守回退全量
    return chain if len(chain) >= 2 or len(chat_messages) <= 1 else list(chat_messages)


def _clean_message(msg: dict, stats: Counter) -> dict:
    import import_engine
    return import_engine.clean_claude(msg, stats)


def _clean_message_v1(msg: dict, stats: Counter, rule) -> dict:
    """把一条 Claude 消息清洗成公共 schema 消息,content 缺失回退 text。
    tool_result 丢弃;未知类型计数(调用方决定硬停止)。"""
    import import_rules
    out = {
        "sender": msg.get("sender") or "unknown",
        "created_at": msg.get("created_at") or "",
        "blocks": [],
    }
    for alias in rule['role_aliases']:
        if out['sender'] == alias['source']:
            out['sender'] = alias['target']
            break
    content = msg.get("content")
    if not content:
        stats["fallback_text"] += 1
        txt = msg.get("text") or ""
        if txt:
            out["blocks"].append({"t": "text", "text": txt})
    else:
        for blk in content:
            btype = blk.get("type")
            stats[str(btype)] += 1
            if btype == "text":
                txt = blk.get("text") or ""
                if txt:
                    out["blocks"].append({"t": "text", "text": txt})
            elif btype == "thinking":
                txt = blk.get("thinking") or ""
                if txt:
                    out["blocks"].append({"t": "thinking", "text": txt})
            elif btype == "tool_use":
                name = blk.get("name") or "tool"
                inp = blk.get("input") or {}
                if name == "create_file":
                    out["blocks"].append({
                        "t": "created_file",
                        "path": inp.get("path") or "",
                        "description": inp.get("description") or "",
                        "file_text": inp.get("file_text") or "",
                    })
                    stats["created_file"] += 1
                elif (name == "Write"
                      and isinstance(inp.get("file_path"), str)
                      and isinstance(inp.get("content"), str)
                      and _is_claude_write_attachment(inp["file_path"])):
                    out["blocks"].append({
                        "t": "created_file",
                        "path": inp["file_path"],
                        "description": "",
                        "file_text": inp["content"],
                    })
                    stats["created_file"] += 1
                elif name in ("SendUserFile", "present_files"):
                    out["blocks"].append({"t": "tool", "name": _delivered_tool_label(name, inp)})
                elif name in ARTIFACT_TOOL_NAMES:
                    out["blocks"].append({"t": "artifact", "name": name, "input": inp})
                    stats["artifact"] += 1
                else:
                    out["blocks"].append({"t": "tool", "name": name})
            elif btype == "tool_result":
                pass  # 中间产物,丢弃
            elif btype in ('image','document'):
                import claude_files
                reference=claude_files.reference(blk)
                if reference is None:
                    stats['unknown:'+btype]+=1
                else:
                    out['blocks'].append(reference)
                    stats['claude.file_refs']+=1
            elif import_rules.metadata_type(blk, rule) is not None:
                stats["metadata:%s" % btype] += 1
            elif btype in CLAUDE_KNOWN_IGNORABLE:
                stats["ignore:%s" % btype] += 1
            else:
                stats["unknown:%s" % btype] += 1
    # 附件/文件只记名字
    atts = []
    for key in ("attachments", "files"):
        for f in msg.get(key) or []:
            n = f.get("file_name") if isinstance(f, dict) else str(f)
            if n:
                atts.append(n)
    if atts:
        out["atts"] = atts
    return out


def normalize_claude(raw_conv: dict, stats: Counter) -> dict:
    import import_engine
    return import_engine.normalize('claude', raw_conv, stats)


def _normalize_claude_v1(raw_conv: dict, stats: Counter, rule) -> dict:
    """Claude 原始 conversation → 公共 schema 对话。
    时间字段原样保留(Claude 导出本就是 UTC 'Z' 风格 ISO)。"""
    _reports.event('stage','chain')
    chain = _build_main_chain(raw_conv.get("chat_messages") or [])
    _reports.event('stage','normalize')
    result = {
        "source": "claude",
        "uuid": raw_conv.get("uuid") or "",
        "name": raw_conv.get("name") or "无标题",
        "summary": raw_conv.get("summary") or "",
        "created_at": raw_conv.get("created_at") or "",
        "updated_at": raw_conv.get("updated_at") or "",
        "messages": [_clean_message_v1(m, stats, rule) for m in chain],
    }
    if raw_conv.get('project_uuid') is not None:
        value = raw_conv['project_uuid']
        if not isinstance(value, str):
            raise BackupValidationError('Invalid explicit conversation project identity')
        result['project_uuid'] = value
    return result


# ---------------- DeepSeek adapter(依 2026-07-07 对真实导出数据的探测,schema 已锁) ----------------

# DeepSeek fragments type → 公共块映射。
# ⚠️ SEARCH/TOOL_OPEN/TOOL_SEARCH 折叠成 tool 时的 name(web_search/tool_open/
#    tool_search)是本 adapter 的语义映射产物,不是 DeepSeek 源字段里的值。
_DS_TOOL_NAMES = {"SEARCH": "web_search", "TOOL_OPEN": "tool_open",
                  "TOOL_SEARCH": "tool_search", "READ_LINK": "read_link"}


def _ds_selected_chain(raw_conv):
    mapping = raw_conv.get('mapping') or {}
    if '_ds_current_node' not in raw_conv:
        return _ds_main_chain(mapping)
    selected, seen = [], set()
    key = raw_conv['_ds_current_node']
    while key is not None:
        if key not in mapping or key in seen:
            raise BackupValidationError('Invalid DeepSeek current-message chain')
        seen.add(key);node=mapping[key];selected.append(node);key=node.get('parent')
    return list(reversed(selected))


def _ds_main_chain(mapping: dict) -> list:
    """DeepSeek mapping 树重建主链:root 起、分叉每层取最后一个子节点(同 Claude 规则)。
    两层兜底(同 Claude _build_main_chain):无 root / 断链,或链明显短于消息节点总数
    且无分叉解释 → 保守回退全部消息节点(按 mapping 原始顺序),数据保全优先。"""
    if not mapping:
        return []
    all_msg_nodes = [n for n in mapping.values() if n and n.get("message")]
    root = mapping.get("root")
    if root is None:   # 兜底一:没有名为 root 的节点,找 parent 为空的
        root = next((n for n in mapping.values()
                     if n and n.get("parent") is None), None)
    if root is None:
        return all_msg_nodes
    chain, seen = [], set()
    node = root
    while node is not None and id(node) not in seen:   # seen 防环
        seen.add(id(node))
        if node.get("message"):
            chain.append(node)
        kids = node.get("children") or []
        node = mapping.get(kids[-1]) if kids else None
    # 兜底二:链明显短于总数且无分叉解释时,宁可保守回退全量
    if len(chain) >= 2 or len(all_msg_nodes) <= 1:
        return chain
    return all_msg_nodes


def _ds_clean_message(node: dict, stats: Counter) -> dict:
    """DeepSeek message 节点 → 公共 schema 消息。
    sender 判定依共现统计:REQUEST 与 RESPONSE 零混现,含 REQUEST 即 human。"""
    msg = node.get("message") or {}
    frags = msg.get("fragments") or []
    types = {f.get("type") for f in frags}
    out = {
        "sender": ("human" if msg.get('role') == 'USER' else "assistant") if msg.get('role') in ('USER','ASSISTANT') else ("human" if "REQUEST" in types else "assistant"),
        "created_at": to_utc_iso(msg.get("inserted_at") or ""),
        "blocks": [],
    }
    atts = []
    for f in frags:
        t = f.get("type")
        stats["ds.%s" % t] += 1
        if t in ("REQUEST", "RESPONSE", "CONTENT_RISK"):
            if t == 'CONTENT_RISK' and (set(f) != {'type','content','style'} or
                    not isinstance(f.get('content'),str) or not isinstance(f.get('style'),str)):
                stats['unknown:CONTENT_RISK'] += 1
                continue
            txt = f.get("content") or ""
            if txt:
                out["blocks"].append({"t": "text", "text": txt})
        elif t == "THINK":
            txt = f.get("content") or ""
            if txt:
                out["blocks"].append({"t": "thinking", "text": txt})
        elif t in _DS_TOOL_NAMES:
            if t == 'READ_LINK' and (set(f) != {'type','results'} or not isinstance(f.get('results'),list)):
                stats['unknown:READ_LINK'] += 1
                continue
            # results[]({title,url})是搜索中间产物,等价 tool_result,丢弃
            out["blocks"].append({"t": "tool", "name": _DS_TOOL_NAMES[t]})
        elif t == "FILE":
            for fi in f.get("files") or []:
                n = fi.get("file_name")
                if n:
                    atts.append(n)
        else:   # 未知 fragment 类型 → 走既有硬停止闸(§5.3)
            stats["unknown:%s" % t] += 1
    if atts:
        out["atts"] = atts
    return out


def normalize_deepseek(raw_conv: dict, stats: Counter) -> dict:
    import import_engine
    return import_engine.normalize('deepseek', raw_conv, stats)


def _normalize_deepseek_v1(raw_conv: dict, stats: Counter) -> dict:
    """DeepSeek 原始 conversation → 公共 schema。时间转 UTC 'Z' 风格;
    user.json(含手机号)不经此路径——load_backup_folder 只读 conversations.json。"""
    _reports.event('stage','chain')
    chain = _ds_selected_chain(raw_conv)
    _reports.event('stage','normalize')
    return {
        "source": "deepseek",
        "uuid": raw_conv.get("id") or "",
        "name": raw_conv.get("title") or "无标题",
        "summary": "",
        "created_at": to_utc_iso(raw_conv.get("inserted_at") or ""),
        "updated_at": to_utc_iso(raw_conv.get("updated_at") or ""),
        "messages": [_ds_clean_message(n, stats) for n in chain],
    }


# ---------------- GPT adapter(依 2026-07-08 对真实 GPT 导出数据的探测,schema 已锁) ----------------

def _gpt_utc(ts) -> str:
    """GPT 时间是 epoch 秒(float 带毫秒)→ UTC 'Z' 风格 ISO。
    None/非数字返回 ''(实测数据中 message.create_time 存在 null,不得崩)。"""
    if not isinstance(ts, (int, float)) or isinstance(ts, bool):
        return ""
    try:
        return datetime.fromtimestamp(ts, tz=timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%S.%f") + "Z"
    except (OverflowError, OSError, ValueError):
        return ""


def _gpt_asset_map(folder) -> dict:
    """conversation_asset_file_names.json → {指针id: 文件名}(168 条量级)。
    缺失/损坏返回 {},标名走兜底,不崩。"""
    p = Path(folder) / "conversation_asset_file_names.json"
    if not p.is_file():
        return {}
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _gpt_asset_name(pointer, asset_map: dict) -> str:
    """'file-service://file-Xxx' 类指针 → 人类可读文件名(仅标名,DAT 不还原)。
    映射键带 .dat 后缀,先试 '<id>.dat' 再试原 id;查不到回指针末段 id 兜底。"""
    fid = (pointer or "").rsplit("/", 1)[-1]
    for k in (fid + ".dat", fid):
        n = asset_map.get(k)
        if n:
            return str(n)
    return fid or "未知附件"


def _gpt_main_chain(mapping: dict, current_node) -> list:
    """GPT mapping 是纯 parent 链表(本导出无 children 字段):
    从 current_node 顺 parent 上溯到根,反转为根→叶。visited 防环。
    兜底(承 _ds_main_chain 精神):current_node 缺失/断链 →
    全部 message 节点按 message.create_time 升序回退,数据保全优先。"""
    if not mapping:
        return []
    chain, seen = [], set()
    node_id = current_node
    while node_id is not None and node_id in mapping and node_id not in seen:
        seen.add(node_id)
        node = mapping[node_id] or {}
        chain.append(node)
        node_id = node.get("parent")
    if chain:
        chain.reverse()
        return chain
    nodes = [n for n in mapping.values() if n and n.get("message")]
    nodes.sort(key=lambda n: (n.get("message") or {}).get("create_time") or 0)
    return nodes


def _gpt_clean_message(node: dict, stats: Counter, asset_map: dict,
                       conv_created: str) -> dict:
    """GPT message 节点 → 公共 schema 消息(依探测报告 §8 分派表 + 两处 Stone 拍板:
    audio_transcription 语音转写入正文;thoughts 的 summary 非空作首行)。"""
    msg = node.get("message") or {}
    role = (msg.get("author") or {}).get("role")
    out = {
        "sender": "human" if role == "user" else "assistant",
        # message.create_time 为 null(实测 2 条)→ 回退对话级 create_time
        "created_at": _gpt_utc(msg.get("create_time")) or conv_created,
        "blocks": [],
    }
    content = msg.get("content") or {}
    ctype = content.get("content_type")
    stats["gpt.%s" % ctype] += 1
    atts = []
    if ctype == "text":
        txt = "\n\n".join(p for p in content.get("parts") or []
                          if isinstance(p, str) and p)
        if txt:
            out["blocks"].append({"t": "text", "text": txt})
    elif ctype == "thoughts":
        for th in content.get("thoughts") or []:
            body = th.get("content") or ""
            head = th.get("summary") or ""
            txt = (head + "\n\n" + body).strip() if head else body
            if txt:
                out["blocks"].append({"t": "thinking", "text": txt})
    elif ctype == "reasoning_recap":
        pass   # 「思考了 X 秒」类 UI 提示,内容已在 thoughts,丢弃(报告 §8)
    elif ctype == "multimodal_text":
        texts = []
        for p in content.get("parts") or []:
            if isinstance(p, str):
                if p:
                    texts.append(p)
                continue
            if not isinstance(p, dict):
                continue
            pt = p.get("content_type")
            stats["gpt.part.%s" % pt] += 1
            if pt == "audio_transcription":
                # 语音转写是正文(Stone 拍板:数据保真,入 text 不归附件)
                t = p.get("text") or ""
                if t:
                    texts.append(t)
            elif pt in ("image_asset_pointer", "audio_asset_pointer"):
                atts.append(_gpt_asset_name(p.get("asset_pointer"), asset_map))
            elif pt == "real_time_user_audio_video_asset_pointer":
                ptr = (p.get("audio_asset_pointer") or {}).get("asset_pointer")
                atts.append(_gpt_asset_name(ptr, asset_map))
            else:   # 未知 dict part → 走既有硬停止闸(§5.3)
                stats["unknown:gpt-part:%s" % pt] += 1
        txt = "\n\n".join(texts)
        if txt:
            out["blocks"].append({"t": "text", "text": txt})
    else:   # 未知 content_type → 硬停止闸
        stats["unknown:gpt:%s" % ctype] += 1
    # 上传附件只标名(承 Claude attachments 先例)
    for a in (msg.get("metadata") or {}).get("attachments") or []:
        n = a.get("name") if isinstance(a, dict) else None
        if n:
            atts.append(n)
    if atts:
        out["atts"] = atts
    return out


def normalize_gpt(raw_conv: dict, stats: Counter, asset_map: dict = None) -> dict:
    import import_engine
    return import_engine.normalize('gpt', raw_conv, stats, asset_map)


def _normalize_gpt_v1(raw_conv: dict, stats: Counter, asset_map: dict = None) -> dict:
    """GPT 原始 conversation → 公共 schema。uuid 取 conversation_id(缺则 id;
    两者相等性由自测在真实数据上全量断言,不在运行时硬停)。
    主链上过滤 message=null 根节点与 is_visually_hidden 隐藏节点(本批 0,防御)。"""
    asset_map = asset_map or {}
    created = _gpt_utc(raw_conv.get("create_time"))
    _reports.event('stage','chain')
    chain = _gpt_main_chain(raw_conv.get("mapping") or {},
                            raw_conv.get("current_node"))
    _reports.event('stage','normalize')
    msgs = []
    for node in chain:
        msg = node.get("message")
        if not isinstance(msg, dict):
            continue
        if (msg.get("metadata") or {}).get(
                "is_visually_hidden_from_conversation") is True:
            continue
        msgs.append(_gpt_clean_message(node, stats, asset_map, created))
    return {
        "source": "gpt",
        "uuid": raw_conv.get("conversation_id") or raw_conv.get("id") or "",
        "name": raw_conv.get("title") or "无标题",
        "summary": "",
        "created_at": created,
        "updated_at": _gpt_utc(raw_conv.get("update_time")),
        "messages": msgs,
    }


# ---------------- 平台分派 ----------------

def _conversation_file(name: str) -> bool:
    return (name == "conversations.json" or
            bool(re.fullmatch(r"conversations-\d+\.(json|zip)", name)))


def _manifest_paths(folder: Path) -> list:
    if folder.is_file():return []
    return sorted(p for p in folder.iterdir()
                  if p.is_file() and "manifest" in p.name.lower()
                  and p.suffix.lower() == ".json")


def _read_json(data: bytes, label: str):
    _reports.event('stage','read')
    try:
        return json.loads(data.decode("utf-8-sig"))
    except (UnicodeError, ValueError):
        # JSONDecodeError may contain source excerpts; never expose URL tokens/content.
        raise BackupValidationError(f"Invalid UTF-8 JSON: {label}", reason='JSON_INVALID') from None


def _manifest_files(path: Path) -> list:
    """Read only filenames, never access or log download URLs. Strict for present manifests."""
    _reports.event('stage','read')
    data=path.read_bytes();_reports.event('file_read',path)
    doc = _read_json(data, path.name)
    if not isinstance(doc, dict):
        raise BackupValidationError("Manifest must be an object", reason='MANIFEST_TOPLEVEL_INVALID', input_path=path)
    import gpt_manifest
    if gpt_manifest.matches(doc):
        if path.name.casefold() != 'export_manifest.json':
            raise BackupValidationError('Unsupported GPT inventory filename', reason='MANIFEST_ENTRY_INVALID', input_path=path)
        names = gpt_manifest.read(doc, path)
        if not any(_conversation_file(name) for name in names):
            raise BackupValidationError('GPT inventory has no supported conversation files', reason='MANIFEST_CONVERSATIONS_ABSENT', input_path=path)
        return names
    # data_files is the real 2026-10 Claude layout; remaining keys support old fixtures.
    keys = [k for k in ("data_files", "files", "shards", "conversation_files", "conversations")
            if k in doc]
    if len(keys) != 1 or not isinstance(doc[keys[0]], list) or not doc[keys[0]]:
        reason = 'MANIFEST_FILE_LIST_ABSENT' if not keys else 'MANIFEST_FILE_LIST_AMBIGUOUS'
        raise BackupValidationError("Unsupported or ambiguous manifest file list", reason=reason, input_path=path)
    items = doc[keys[0]]
    if "total_files" in doc and (type(doc["total_files"]) is not int or doc["total_files"] != len(items)):
        raise BackupValidationError("Manifest total_files does not match its file list", reason='MANIFEST_TOTAL_INVALID', input_path=path)
    names, seen = [], set()
    for item in items:
        n = (item.get("filename") or item.get("name")) if isinstance(item, dict) else item
        if (not isinstance(n, str) or not n or n in (".", "..") or
                re.search(r'[<>:"/\\|?*\x00-\x1f]', n) or n.endswith((" ", "."))):
            raise BackupValidationError("Invalid filename in manifest", reason='MANIFEST_NAME_INVALID', input_path=path)
        if n.casefold() in seen:
            raise BackupValidationError("Duplicate filename in manifest", reason='MANIFEST_NAME_DUPLICATE', input_path=path)
        if re.fullmatch(r'(con|prn|aux|nul|com[1-9]|lpt[1-9])', n.split('.')[0], re.I):
            raise BackupValidationError("Reserved filename in manifest", reason='MANIFEST_NAME_INVALID', input_path=path)
        seen.add(n.casefold())
        names.append(n)
    if not any(_conversation_file(n) for n in names):
        raise BackupValidationError("Manifest does not declare conversation files", reason='MANIFEST_CONVERSATIONS_ABSENT', input_path=path)
    return names


def _selected_input_files(folder: Path, stats: Counter, manifest_path=None) -> list:
    available = sorted(p for p in folder.iterdir() if p.is_file() and _conversation_file(p.name))
    manifests = _manifest_paths(folder)
    if manifest_path is not None:
        selected_manifest = Path(manifest_path).resolve()
        if selected_manifest not in [p.resolve() for p in manifests]:
            raise BackupValidationError("Selected manifest is not in this export folder")
        manifests = [selected_manifest]
    if len(manifests) > 1:
        raise BackupValidationError("Multiple manifests: select a folder containing one export batch",code='AMBIGUOUS_FORMAT',stage='identify')
    if manifests:
        declared = _manifest_files(manifests[0])
        missing = [n for n in declared if not (folder / n).is_file()]
        if missing:
            raise BackupValidationError("Missing manifest files: " + ", ".join(missing), reason='MANIFEST_DECLARED_FILE_MISSING', input_path=manifests[0])
        names = [n for n in declared if _conversation_file(n)]
        # Stale, unpacked root JSON may coexist with declared ZIPs; it is explicitly skipped.
        extras = [p.name for p in available if p.name not in names and p.name != "conversations.json"]
        if extras and manifest_path is None:
            raise BackupValidationError("Undeclared conversation shards: " + ", ".join(extras), reason='MANIFEST_UNDECLARED_SHARD', input_path=manifests[0])
        selected = [folder / n for n in sorted(names)]
        stats["manifest:ok"] += 1
    else:
        stats["manifest:unchecked"] += 1
        kinds = {"root" if p.name == "conversations.json" else p.suffix for p in available}
        if len(kinds) > 1:
            raise BackupValidationError("Ambiguous JSON/ZIP layouts: separate export batches or provide a manifest",code='AMBIGUOUS_FORMAT',stage='identify',reason='INPUT_LAYOUT_AMBIGUOUS')
        selected = available
    if not selected:
        raise FileNotFoundError(folder / "conversations.json")
    # Reject a manifest that itself mixes independently exported representations.
    kinds = {"root" if p.name == "conversations.json" else p.suffix for p in selected}
    if len(kinds) > 1:
        raise BackupValidationError("Manifest mixes JSON/ZIP conversation layouts",code='AMBIGUOUS_FORMAT',stage='identify',reason='INPUT_LAYOUT_AMBIGUOUS')
    selected_names = {p.name for p in selected} | {p.name for p in _manifest_paths(folder)}
    for p in sorted(folder.iterdir()):
        if p.name not in selected_names:
            stats["skip:" + p.name] += 1
    return selected


MAX_CONVERSATION_BYTES = 256 * 1024 * 1024


def _read_conversation_file(path: Path, snapshot=None) -> list:
    import stat
    _reports.event('stage','decompress' if path.suffix=='.zip' else 'read')
    if path.suffix == ".zip":
        try:
            with zipfile.ZipFile(path) as z:
                members = [i for i in z.infolist() if not i.is_dir() and
                           i.filename.replace("\\", "/").split("/")[-1] == "conversations.json"]
                if len(members) != 1:
                    raise BackupValidationError(f"Expected exactly one conversations.json in {path.name}",code='ZIP_INVALID',stage='decompress')
                member = members[0]
                parts = member.filename.replace("\\", "/").split("/")
                if len(parts) > 2 or any(p in ("", ".", "..") for p in parts):
                    raise BackupValidationError(f"Invalid conversation member path in {path.name}")
                if member.flag_bits & 1 or stat.S_ISLNK(member.external_attr >> 16):
                    raise BackupValidationError(f"Encrypted or linked ZIP member refused: {path.name}",code='ZIP_INVALID',stage='decompress')
                if member.file_size > MAX_CONVERSATION_BYTES:
                    raise BackupValidationError(f"Conversation file exceeds read limit: {path.name}",code='RESOURCE_LIMIT',stage='decompress')
                with z.open(member) as stream:
                    data = stream.read(MAX_CONVERSATION_BYTES + 1)
                if len(data) > MAX_CONVERSATION_BYTES:
                    raise BackupValidationError(f"Conversation file exceeds read limit: {path.name}",code='RESOURCE_LIMIT',stage='decompress')
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError):
            raise BackupValidationError(f"Unreadable or corrupt ZIP: {path.name}",code='ZIP_INVALID',stage='decompress') from None
    else:
        if path.stat().st_size > MAX_CONVERSATION_BYTES:
            raise BackupValidationError(f"Conversation file exceeds read limit: {path.name}",code='RESOURCE_LIMIT',stage='read')
        data = path.read_bytes()
        if len(data) > MAX_CONVERSATION_BYTES:
            raise BackupValidationError(f"Conversation file exceeds read limit: {path.name}",code='RESOURCE_LIMIT',stage='read')
    _reports.event('file_read',path)
    raw = _read_json(data, path.name)
    import import_engine
    try:
        rows=import_engine.conversation_rows(raw, snapshot)
        _reports.event('raw_rows',rows)
        return rows
    except BackupValidationError as exc:
        raise BackupValidationError(f"{exc}: {path.name}", reason='CONVERSATION_TOPLEVEL_INVALID', input_path=path) from None


def _detect_provider(c: dict) -> str:
    import import_engine
    return import_engine.identify(c)


def load_backup_folder(folder: Path, stats: Counter, manifest_path=None) -> list:
    import import_engine
    return import_engine.load_conversations(folder, stats, manifest_path)


def _load_backup_folder_v1(folder: Path, stats: Counter, manifest_path, snapshot) -> list:
    """Read one batch in memory; a present manifest selects and validates all input files.

    Without a manifest, exactly one layout (root JSON, JSON shards, or ZIP shards)
    is allowed. Unsupported/ambiguous data is rejected before the caller writes.
    """
    folder = Path(folder)
    import import_engine
    import grok_import
    import deepseek_import
    import gemini_import
    if manifest_path is None and (folder.is_file() or not (
            any(p.is_file() and _conversation_file(p.name) for p in folder.iterdir())
            or _manifest_paths(folder) or (folder/grok_import.BACKEND).is_file()
            or deepseek_import.selected(folder, manifest_path))):
        if gemini_import.selected(folder) is not None:
            return gemini_import.load(folder, stats)
    if deepseek_import.selected(folder, manifest_path):
        if grok_import.candidates(folder):
            raise BackupValidationError('Mixed DeepSeek and Grok layouts',code='AMBIGUOUS_FORMAT',stage='identify')
        raw = deepseek_import.load(folder, stats)
        _reports.event('raw_rows',raw)
        _reports.event('provider',folder,'deepseek')
        return [import_engine.normalize('deepseek', c, stats, snapshot=snapshot) for c in raw]
    grok = grok_import.candidates(folder)
    if grok:
        _reports.event('provider',folder,'grok')
        if manifest_path is not None or _manifest_paths(folder) or any(
                p.is_file() and _conversation_file(p.name) for p in folder.iterdir()):
            raise BackupValidationError('Mixed Grok and other export layouts',code='AMBIGUOUS_FORMAT',stage='identify')
        return grok_import.load(grok[0], stats, snapshot)
    raw = []
    selected_inputs = _selected_input_files(folder, stats, manifest_path)
    for path in selected_inputs:
        raw.extend(_read_conversation_file(path, snapshot))
        stats["read:" + path.name] += 1
    if not raw:
        return []
    providers = {import_engine.identify(c, snapshot) for c in raw}
    if len(providers) != 1:
        raise BackupValidationError("Mixed providers in a single export batch",code='AMBIGUOUS_FORMAT',stage='identify')
    provider = providers.pop()
    _reports.event('provider',folder,provider)
    try:
        if provider == "claude":
            import claude_files
            rows=[import_engine.normalize('claude', c, stats, snapshot=snapshot) for c in raw]
            return claude_files.attach(rows,folder,selected_inputs,stats,manifest_path)
        if provider == "gpt":
            assets = _gpt_asset_map(folder)
            if (folder / "conversation_asset_file_names.json").is_file():
                stats.pop("skip:conversation_asset_file_names.json", None)
            return [import_engine.normalize('gpt', c, stats, assets, snapshot) for c in raw]
        return [import_engine.normalize('deepseek', c, stats, snapshot=snapshot) for c in raw]
    except (TypeError, AttributeError, KeyError):
        raise BackupValidationError("Malformed conversation or message structure") from None


def _is_backup_dir(d: Path) -> bool:
    """A direct backup or manifest-only batch (so missing files produce a real error)."""
    if not d.is_dir():
        return False
    if (any(p.is_file() and _conversation_file(p.name) for p in d.iterdir())
            or bool(_manifest_paths(d))):
        return True
    import grok_import
    return bool(grok_import.candidates(d))


def find_backup_folders(src_root: Path) -> list:
    """Prefer the selected backup itself; otherwise scan children/grandchildren.

    A recognized batch is never scanned for cleaned or other derivative subfolders.
    """
    root = Path(src_root)
    if not root.is_dir():
        return []
    if _is_backup_dir(root):
        return [root]
    out = []
    for d in sorted(root.iterdir()):
        if not d.is_dir():
            continue
        if _is_backup_dir(d):
            out.append(d)
            continue
        for dd in sorted(d.iterdir()):
            if dd.is_dir() and _is_backup_dir(dd):
                out.append(dd)
    return out


def unknown_blocks(stats: Counter) -> dict:
    """未知 content 块类型统计。非空时调用方应硬停止、不写任何文件(§5.3)。"""
    return {k[8:]: v for k, v in stats.items() if k.startswith("unknown:")}


def ignored_blocks(stats: Counter) -> dict:
    return {k[7:]: v for k, v in stats.items() if k.startswith("ignore:")}


def import_report(folder: Path, stats: Counter) -> dict:
    """Structured UI/CLI report; never includes manifest URL values or source content."""
    return {"path": str(Path(folder).resolve()),
            "manifest": "checked" if stats["manifest:ok"] else "unchecked",
            "files": sorted(k[5:] for k in stats if k.startswith("read:")),
            "skipped": sorted(k[5:] for k in stats if k.startswith("skip:")),
            "ignored": ignored_blocks(stats),
            "grok_assets": {k: stats['grok.' + k] for k in ('recovered', 'missing', 'unlinked')}
            if stats['grok.conversations'] else None}


def assert_library_privacy(obj):
    """Reject prohibited structural metadata, not words inside conversation text."""
    if isinstance(obj, dict):
        if PRIVACY_FORBIDDEN_KEYS.intersection(obj):
            raise BackupValidationError("Prohibited metadata fields in archive structure")
        for value in obj.values():
            assert_library_privacy(value)
    elif isinstance(obj, list):
        for value in obj:
            assert_library_privacy(value)


# ================================================================ 合并层
# provider 中立:只见公共 schema。

class Archive(list):
    """Conversation-list compatibility while retaining the complete transactional catalog."""

    def __init__(self, conversations=(), catalog=None, *, provider_data=None, schema_version=None, read_only=False, attachments_dir=None):
        super().__init__(conversations)
        self.catalog = catalog if catalog is not None else {}
        self.provider_data = provider_data if provider_data is not None else {}
        has_gemini = any(c.get('source') == 'gemini' for c in self)
        self.schema_version = schema_version if schema_version is not None else (3 if self.provider_data else 2 if (self.catalog or has_gemini) else 1)
        self.read_only = read_only
        self.attachments_dir = Path(attachments_dir) if attachments_dir is not None else None


def archive_copy(library, conversations=None, catalog=None, *, read_only=None):
    """Explicitly carry extension state through full clones and read-only export views."""
    return Archive(list(library) if conversations is None else conversations,
        copy.deepcopy(getattr(library,'catalog',{})) if catalog is None else catalog,
        provider_data=copy.deepcopy(getattr(library,'provider_data',{})),
        schema_version=getattr(library,'schema_version',None),
        read_only=getattr(library,'read_only',False) if read_only is None else read_only,
        attachments_dir=getattr(library,'attachments_dir',None))


def load_library(data_json: Path) -> list:
    """读 data.json,返回对话列表。已入库对话的真相源只在这里,不在源文件夹——
    data.json 不可删;源子文件夹入库后可删/可移,不影响已入库内容。
    兼容多代格式:v0 裸数组 → 内存升级;v1/v2 标准格式;v3 历史 Gemini 账本只读兼容并在下次保存时无损迁移至 v2。"""
    p = Path(data_json)
    attach_dir = p.parent / "attachments"
    if not p.is_file():
        return Archive(attachments_dir=attach_dir)
    raw = json.loads(p.read_text(encoding="utf-8"))
    library = _load_archive_value(raw)
    library.attachments_dir = attach_dir
    return library


def _load_archive_value(raw):
    """Validate already-decoded archive data without temporary files or writes."""
    if isinstance(raw, list):
        convs, catalog = raw, {}
    elif isinstance(raw, dict) and type(raw.get('schema_version')) is int and raw['schema_version'] in (1, 2, 3):
        convs, catalog = raw.get('conversations'), raw.get('catalog', {})
        if raw['schema_version'] in (2,3) and 'catalog' not in raw:
            raise BackupValidationError('Missing archive catalog')
        if raw['schema_version']==3 and set(raw)!={'schema_version','conversations','catalog','provider_data'}:
            raise BackupValidationError('Invalid extended archive envelope')
        if raw['schema_version']!=3 and 'provider_data' in raw:
            raise BackupValidationError('Provider data requires schema 3')
    else:
        raise BackupValidationError('Unsupported archive schema')
    if not isinstance(convs, list) or any(not isinstance(c, dict) for c in convs):
        raise BackupValidationError('Invalid archive conversations')
    if not isinstance(catalog, dict):
        raise BackupValidationError('Invalid archive catalog')
    for c in convs:
        c.setdefault("source", "claude")   # v0 时代全部是 Claude
        _merge_key(c)
    if len({_merge_key(c) for c in convs}) != len(convs):
        raise BackupValidationError('Duplicate archive identities')
    library = Archive(convs, catalog,provider_data=raw.get('provider_data',{}) if isinstance(raw,dict) else {},
                      schema_version=raw['schema_version'] if isinstance(raw,dict) else 1)
    if catalog or (isinstance(raw, dict) and raw.get('schema_version') in (2,3)):
        import catalog as catalog_module
        catalog_module.validate(library)
    elif any(c.get('account_id') for c in convs):
        raise BackupValidationError('Missing account registry')
    if library.schema_version==3:
        import gemini_store
        gemini_store.validate(library)
        gemini_store.refresh_projections(library)
        gemini_store.attach_legacy_links(library)
    elif any(c.get('source')=='gemini' for c in library):
        if library.schema_version < 2 or any(not c.get('account_id') for c in library if c.get('source')=='gemini'):
            raise BackupValidationError('Gemini requires schema 2 account catalog')
    return library


def _merge_key(c: dict) -> tuple:
    """复合去重键 (source, uuid):跨平台 uuid 体系可撞,单 uuid 不再安全。"""
    source, uid = c.get("source") or "claude", c.get("uuid")
    if not isinstance(source, str) or not isinstance(uid, str) or not uid.strip():
        raise BackupValidationError("Conversation requires a nonempty source and uuid")
    account_id = c.get('account_id', '')
    if not isinstance(account_id, str):
        raise BackupValidationError('Invalid account identity')
    return (source, account_id, uid) if account_id else (source, uid)


def conversation_id(c):
    payload = json.dumps(_merge_key(c), ensure_ascii=False, separators=(",", ":"))
    return "c/" + base64.urlsafe_b64encode(payload.encode()).decode().rstrip("=")


def parse_timestamp(value):
    if not value:
        return datetime.min.replace(tzinfo=timezone.utc)
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.replace(tzinfo=dt.tzinfo or timezone.utc).astimezone(timezone.utc)
    except (ValueError, TypeError, AttributeError, OverflowError):
        raise BackupValidationError("Invalid conversation timestamp") from None


def creation_time(c):
    try:
        return parse_timestamp(c.get("created_at"))
    except BackupValidationError:
        return datetime.min.replace(tzinfo=timezone.utc)


def calendar_date(c):
    dt = creation_time(c)
    return dt.strftime("%Y-%m-%d") if dt.year > 1 else ""


def atomic_write(path, data):
    """Replace a single owned file only after flush; a failed replace preserves the old file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".mca-", delete=False) as f:
            tmp = Path(f.name)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if tmp is not None and tmp.exists():
            tmp.unlink()


def merge_into_library(new_convs: list, base: list, account_id='') -> tuple:
    """把 new_convs 按 (source,uuid) 合并进 base,updated_at 新者胜。
    返回 (合并后列表, 统计)。"""
    import gemini_import
    if isinstance(new_convs,gemini_import.Batch):
        import gemini_store
        return gemini_store.merge(new_convs,base,account_id or next((c.get('account_id') for c in new_convs if c.get('account_id')),''))
    if any(c.get('source')=='gemini' for c in new_convs):
        raise BackupValidationError('Gemini requires an activity batch')
    lib = {_merge_key(c): c for c in base}
    attach_dir = getattr(base, 'attachments_dir', None)
    added = updated = skipped = 0
    for c in new_convs:
        k = _merge_key(c)
        if k in lib and c.get('source') == 'grok':
            import grok_import
            grok_import.carry_confirmed_links(c, lib[k], attach_dir)
        if k in lib and c.get('source') == 'claude':
            import claude_files
            claude_files.carry_available(c, lib[k], attach_dir)
        parse_timestamp(c.get("updated_at"))
        if k not in lib:
            lib[k] = c
            added += 1
        elif parse_timestamp(c.get("updated_at")) > parse_timestamp(lib[k].get("updated_at")):
            lib[k] = c
            updated += 1
        elif c.get('source') == 'claude' and parse_timestamp(c.get('updated_at')) == parse_timestamp(lib[k].get('updated_at')):
            import claude_files
            if claude_files.can_enrich(c,lib[k],attach_dir):
                lib[k]=c;updated+=1
            else:skipped+=1
        elif c.get('source') == 'grok' and parse_timestamp(c.get('updated_at')) == parse_timestamp(lib[k].get('updated_at')):
            import grok_import
            if grok_import.can_enrich(c, lib[k], attach_dir):
                lib[k] = c
                updated += 1
            else:
                skipped += 1
        else:
            skipped += 1
    merged = archive_copy(base,sorted(lib.values(), key=creation_time, reverse=True))
    return merged, {"added": added, "updated": updated, "skipped": skipped}


def _strip_b64_for_storage(conversations):
    """Return a storage view of conversations with transient file data_b64 stripped."""
    out = []
    for conv in conversations:
        has_b64 = any(
            blk.get('t') == 'file' and 'data_b64' in blk
            for msg in (conv.get('messages') or [])
            for blk in (msg.get('blocks') or [])
        ) or any(
            blk.get('t') == 'file' and 'data_b64' in blk
            for blk in ((conv.get('gemini') or {}).get('unassigned_files') or [])
        )
        if not has_b64:
            out.append(conv)
            continue
        cloned = copy.deepcopy(conv)
        for msg in cloned.get('messages') or []:
            for blk in msg.get('blocks') or []:
                if blk.get('t') == 'file':
                    blk.pop('data_b64', None)
        for blk in (cloned.get('gemini') or {}).get('unassigned_files') or []:
            if blk.get('t') == 'file':
                blk.pop('data_b64', None)
        out.append(cloned)
    return out


def _file_block_saved_name(blk, data, digest):
    """Pure content-addressed filename so identical attachments deduplicate across conversations."""
    if blk.get('gemini_reference'):
        import gemini_files
        import gemini_import
        kind = gemini_files.identify(data)
        fn = gemini_files.saved_name_from_digest(digest, kind)
        return gemini_import.reference(fn)
    return 'blob-' + digest[:24] + '-' + clean_filename(blk.get('name') or 'file.bin')


def _externalize_file_blocks(library, attachments_dir):
    """Write any embedded data_b64 file blocks to attachments_dir and strip data_b64 in place."""
    import grok_import
    target_dir = Path(attachments_dir)
    writes = {}
    blocks_to_strip = []
    for conv in library:
        candidates = [
            blk for msg in (conv.get('messages') or [])
            for blk in (msg.get('blocks') or [])
            if blk.get('t') == 'file' and isinstance(blk.get('data_b64'), str) and blk.get('data_b64')
        ]
        candidates.extend(
            blk for blk in ((conv.get('gemini') or {}).get('unassigned_files') or [])
            if blk.get('t') == 'file' and isinstance(blk.get('data_b64'), str) and blk.get('data_b64')
        )
        for blk in candidates:
            data = grok_import.file_bytes(blk, target_dir)
            if data is None:
                continue
            digest = hashlib.sha256(data).hexdigest()
            blk['sha256'] = digest
            blk['bytes'] = len(data)
            fn = _file_block_saved_name(blk, data, digest)
            blk['saved'] = fn
            writes[fn] = data
            blocks_to_strip.append(blk)
    if writes:
        validate_attachment_targets(writes, target_dir)
        for name, raw_bytes in writes.items():
            path = target_dir / name
            if not path.is_file() or path.read_bytes() != raw_bytes:
                atomic_write(path, raw_bytes)
        for blk in blocks_to_strip:
            blk.pop('data_b64', None)
    if hasattr(library, 'attachments_dir'):
        library.attachments_dir = target_dir
    return len(writes)


def serialize_library(library):
    """Pure preflight shared by API/CLI, before attachment or history writes."""
    if getattr(library,'read_only',False):raise BackupValidationError('Cannot save an archive projection')
    version_marker=getattr(library,'schema_version',1)
    if type(version_marker) is not int or version_marker not in (1,2,3):raise BackupValidationError('Unsupported archive schema')
    if getattr(library,'provider_data',{}) and version_marker!=3:raise BackupValidationError('Provider data requires schema 3')
    assert_library_privacy(library)
    catalog=getattr(library,'catalog',{})
    keys=[_merge_key(c) for c in library]
    if len(set(keys))!=len(keys):raise BackupValidationError('Duplicate conversation identities')
    has_gemini=any(c.get('source')=='gemini' for c in library)
    if catalog:
        import catalog as catalog_module
        catalog_module.validate(library)
    elif any(c.get('account_id') for c in library) or has_gemini:raise BackupValidationError('Missing account registry')
    if has_gemini and any(not c.get('account_id') for c in library if c.get('source')=='gemini'):
        raise BackupValidationError('Gemini requires an explicit account')
    version=2 if (catalog or has_gemini) else 1
    payload=dict(schema_version=version,conversations=_strip_b64_for_storage(library))
    if catalog or version==2:
        payload['catalog']=catalog or {'accounts':[],'projects':[],'memories':[],'links':{}}
    return json.dumps(payload,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode('utf-8')


def preflight_save(library,data_json):
    """Validate both candidate and existing format/evidence before any caller writes assets."""
    data=serialize_library(library)
    p=Path(data_json)
    if p.is_file():
        existing=load_library(p)
        if existing.catalog and not getattr(library,'catalog',{}):raise BackupValidationError('Refusing to discard archive catalog')
        if existing.schema_version==3 or any(c.get('source')=='gemini' for c in existing):
            import gemini_store
            gemini_store.ensure_preserved(existing,library)
    return data


def save_library(library: list, data_json: Path, reason='other', attachments_dir=None):
    """写 data.json(紧凑 schema 1/2 格式;落盘前先将内联二进制 data_b64 外置到 attachments_dir)。"""
    preflight_save(library, data_json)
    p = Path(data_json)
    target_attach_dir = Path(attachments_dir) if attachments_dir is not None else (getattr(library, 'attachments_dir', None) or p.parent / 'attachments')
    catalog = getattr(library, 'catalog', {})
    existing = None
    old = None
    is_migration = False
    if p.is_file():
        existing = load_library(p)
        if existing.catalog and not catalog:
            raise BackupValidationError('Refusing to discard archive catalog')
        if existing.schema_version == 3 or any(c.get('source') == 'gemini' for c in existing):
            import gemini_store
            gemini_store.ensure_preserved(existing, library)
        old = p.read_bytes()
        is_migration = (existing.schema_version == 3) or (b'"data_b64"' in old)
    _externalize_file_blocks(library, target_attach_dir)
    data = serialize_library(library)
    has_gemini = any(c.get('source') == 'gemini' for c in library)
    target_schema = 2 if (catalog or has_gemini) else 1
    if is_migration:
        reason = 'upgrade'
    old_digest = None
    if p.is_file():
        import backup_history
        backup_history.recover_save(p)
        if old == data:
            if isinstance(library, Archive):
                library.schema_version = target_schema
                library.provider_data = {}
            return False
        skip_backup = (
            reason == 'account_change'
            and not is_migration
            and existing is not None
            and existing.schema_version == target_schema
            and _strip_b64_for_storage(existing) == _strip_b64_for_storage(library)
        )
        if not skip_backup:
            old_digest = backup_history.prepare_save(p, old, data, reason)
    atomic_write(p, data)
    if isinstance(library, Archive):
        library.schema_version = target_schema
        library.provider_data = {}
    if old_digest is not None:
        try:
            backup_history.recover_save(p)
        except Exception:
            import backup_manager
            backup_manager._warnings.add(str(p))
            import logging
            logging.getLogger('backup_manager').warning('Archive saved; history metadata remains pending')
    return True


# ================================================================ 导出层
# provider 中立。

def validate_attachment_targets(writes, directory):
    """Content-addressed attachment files cannot follow links or replace different bytes."""
    for name,value in writes.items():
        if not (name.startswith('gemini-') or name.startswith('blob-')):continue
        import gemini_import
        gemini_import.reference(name)
        path=Path(directory)/name
        for item in (path,*path.parents):
            if item.is_symlink() or item.is_junction():raise BackupValidationError('Linked attachment target refused')
        if path.exists():
            raw = value if isinstance(value, bytes) else value.encode('utf-8')
            if not path.is_file() or path.stat().st_size!=len(raw) or path.read_bytes()!=raw:
                raise BackupValidationError('Existing attachment bytes conflict')


def annotate_attachments(library: list) -> dict:
    """为 file / created_file / artifact 块计算落盘文件名并写进 blk['saved'],
    返回 {文件名: 内容}。二进制 file 块按内容哈希命名,跨对话自动去重;
    已外置且无新 data_b64 的旧 file 块跳过重读,避免重复 I/O 与单个坏文件阻断导入。"""
    writes = {}
    attach_dir = getattr(library, 'attachments_dir', None)
    def _collect_file(blk):
        if blk.get('data_b64') is None and blk.get('saved') and blk.get('sha256'):
            return
        import grok_import
        try:
            data = grok_import.file_bytes(blk, attach_dir)
        except BackupValidationError:
            if blk.get('data_b64') is None:
                return
            raise
        if data is not None:
            digest = hashlib.sha256(data).hexdigest()
            blk['sha256'] = digest
            blk['bytes'] = len(data)
            fn = _file_block_saved_name(blk, data, digest)
            blk['saved'] = fn
            writes[fn] = data
    for conv in library:
        u = hashlib.sha256(conversation_id(conv).encode()).hexdigest()[:16]
        for msg in conv.get("messages") or []:
            for blk in msg.get("blocks") or []:
                t = blk.get("t")
                if t == 'file':
                    _collect_file(blk)
                elif t == "created_file":
                    content = blk.get("file_text") or ""
                    base = str(blk.get("path") or "file.txt").replace("\\", "/").split("/")[-1]
                    digest = hashlib.sha256(json.dumps([t, base, content], ensure_ascii=False).encode()).hexdigest()[:24]
                    fn = u + "-" + digest + "-" + clean_filename(base)
                    blk["saved"] = fn
                    writes[fn] = content
                elif t == "artifact":
                    content = json.dumps(blk.get("input"), ensure_ascii=False, indent=2)
                    digest = hashlib.sha256(content.encode()).hexdigest()[:24]
                    fn = u + "-" + digest + "-artifact.txt"
                    blk["saved"] = fn
                    writes[fn] = content
        for blk in (conv.get('gemini') or {}).get('unassigned_files') or []:
            if blk.get('t') == 'file':
                _collect_file(blk)
    return writes


def export_md(library: list, md_dir: Path, keep_thinking: bool = True) -> tuple:
    """Compatibility entry: export to a new independent directory, never delete old notes."""
    import obsidian_export
    result = obsidian_export.export_library(library, md_dir, keep_thinking)
    return result["conversations"], result["attachments"]


def append_changelog(changelog: Path, merge_logs: list, total: int):
    """按备份文件夹逐行追加合并统计。merge_logs = [(label, {added,updated,skipped}), ...]"""
    p = Path(changelog)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = "".join(
        f"- {stamp} · 源: {label} · 新增 {m['added']} / "
        f"更新 {m['updated']} / 跳过 {m['skipped']} · 库共 {total} 篇\n"
        for label, m in merge_logs)
    if p.is_file():
        p.write_text(p.read_text(encoding="utf-8") + lines, encoding="utf-8")
    else:
        p.write_text("# 合并日志\n\n" + lines, encoding="utf-8")

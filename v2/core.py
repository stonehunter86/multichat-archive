# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 Hanbai Han
# SPDX-License-Identifier: GPL-3.0-or-later
"""
Claude 备份工具 · v2 核心模块(B0 产物)
=======================================
可被 import 的纯逻辑层:解析(adapter)→ 合并 → 导出 md。
逻辑与 v1/restore.py 完全一致(B0 验收:输出逐字节一致),仅组织方式不同:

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
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 1   # data.json 包裹层版本;v0 = 历史裸数组(load 时自动内存升级)

# artifact 类工具名(留接口,现网数据未出现);create_file 单独处理
ARTIFACT_TOOL_NAMES = {"artifacts", "artifact"}

# md 发言人标签:与 web/app.js 的 SOURCE_LABEL 是两份独立常量,语义须一致、
# 改一处须同步另一处——有意的重复(core 不依赖前端),不是可消除的坏味道。
# 未知 source 回退原串。
# i18n 边界:md 导出文案不进 i18n——export_md 的输出必须只由 data.json 决定;
# 若 md 内容随 settings.json 的界面语言变化,同一 vault 在不同语言下会导出
# 不同字节的 md,归档产物不得耦合界面偏好。
SOURCE_LABEL_MD = {"claude": "Claude", "deepseek": "DeepSeek", "gpt": "ChatGPT"}

ILLEGAL_FN = re.compile(r'[<>:"/\\|?*\r\n\t]')


# ================================================================ 工具函数

def clean_filename(name: str, max_len: int = 50) -> str:
    """清洗文件名非法字符,压缩空白,超长截断。"""
    name = ILLEGAL_FN.sub("", name or "")
    name = re.sub(r"\s+", " ", name).strip()
    return name[:max_len] if name else "untitled"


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
    node = roots[-1]
    while node is not None:
        chain.append(node)
        kids = children.get(node.get("uuid"))
        node = kids[-1] if kids else None
    # 链明显短于总数且无分叉解释时,宁可保守回退全量
    return chain if len(chain) >= 2 or len(chat_messages) <= 1 else list(chat_messages)


def _clean_message(msg: dict, stats: Counter) -> dict:
    """把一条 Claude 消息清洗成公共 schema 消息,content 缺失回退 text。
    tool_result 丢弃;未知类型计数(调用方决定硬停止)。"""
    out = {
        "sender": msg.get("sender") or "unknown",
        "created_at": msg.get("created_at") or "",
        "blocks": [],
    }
    content = msg.get("content")
    if not content:
        stats["fallback_text"] += 1
        txt = msg.get("text") or ""
        if txt:
            out["blocks"].append({"t": "text", "text": txt})
    else:
        for blk in content:
            btype = blk.get("type")
            stats[btype] += 1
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
                elif name in ARTIFACT_TOOL_NAMES:
                    out["blocks"].append({"t": "artifact", "name": name, "input": inp})
                    stats["artifact"] += 1
                else:
                    out["blocks"].append({"t": "tool", "name": name})
            elif btype == "tool_result":
                pass  # 中间产物,丢弃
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
    """Claude 原始 conversation → 公共 schema 对话。
    时间字段原样保留(Claude 导出本就是 UTC 'Z' 风格 ISO)。"""
    chain = _build_main_chain(raw_conv.get("chat_messages") or [])
    return {
        "source": "claude",
        "uuid": raw_conv.get("uuid") or "",
        "name": raw_conv.get("name") or "无标题",
        "summary": raw_conv.get("summary") or "",
        "created_at": raw_conv.get("created_at") or "",
        "updated_at": raw_conv.get("updated_at") or "",
        "messages": [_clean_message(m, stats) for m in chain],
    }


# ---------------- DeepSeek adapter(依 探针/schema探测报告-20260707,schema 已锁) ----------------

# DeepSeek fragments type → 公共块映射。
# ⚠️ SEARCH/TOOL_OPEN/TOOL_SEARCH 折叠成 tool 时的 name(web_search/tool_open/
#    tool_search)是本 adapter 的语义映射产物,不是 DeepSeek 源字段里的值。
_DS_TOOL_NAMES = {"SEARCH": "web_search", "TOOL_OPEN": "tool_open",
                  "TOOL_SEARCH": "tool_search"}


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
        "sender": "human" if "REQUEST" in types else "assistant",
        "created_at": to_utc_iso(msg.get("inserted_at") or ""),
        "blocks": [],
    }
    atts = []
    for f in frags:
        t = f.get("type")
        stats["ds.%s" % t] += 1
        if t in ("REQUEST", "RESPONSE"):
            txt = f.get("content") or ""
            if txt:
                out["blocks"].append({"t": "text", "text": txt})
        elif t == "THINK":
            txt = f.get("content") or ""
            if txt:
                out["blocks"].append({"t": "thinking", "text": txt})
        elif t in _DS_TOOL_NAMES:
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
    """DeepSeek 原始 conversation → 公共 schema。时间转 UTC 'Z' 风格;
    user.json(含手机号)不经此路径——load_backup_folder 只读 conversations.json。"""
    chain = _ds_main_chain(raw_conv.get("mapping") or {})
    return {
        "source": "deepseek",
        "uuid": raw_conv.get("id") or "",
        "name": raw_conv.get("title") or "无标题",
        "summary": "",
        "created_at": to_utc_iso(raw_conv.get("inserted_at") or ""),
        "updated_at": to_utc_iso(raw_conv.get("updated_at") or ""),
        "messages": [_ds_clean_message(n, stats) for n in chain],
    }


# ---------------- GPT adapter(依 探针/GPT schema探测报告-20260708,schema 已锁) ----------------

def _gpt_utc(ts) -> str:
    """GPT 时间是 epoch 秒(float 带毫秒)→ UTC 'Z' 风格 ISO。
    None/非数字返回 ''(探针实测 message.create_time 有 2 个 null,不得崩)。"""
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
    """GPT 原始 conversation → 公共 schema。uuid 取 conversation_id(缺则 id;
    两者相等性由自测在真实数据上全量断言,不在运行时硬停)。
    主链上过滤 message=null 根节点与 is_visually_hidden 隐藏节点(本批 0,防御)。"""
    asset_map = asset_map or {}
    created = _gpt_utc(raw_conv.get("create_time"))
    chain = _gpt_main_chain(raw_conv.get("mapping") or {},
                            raw_conv.get("current_node"))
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

def load_backup_folder(folder: Path, stats: Counter) -> list:
    """读备份文件夹的对话数据,按结构嗅探平台后走对应 adapter。
    装载:单文件 conversations.json(Claude/DeepSeek,老路径原样)或
    分片 conversations-*.json 按名序拼接(GPT 大导出,新分支)。
    嗅探三态(依 GPT 探测报告 §5,判定顺序不能变):
      chat_messages → claude;mapping+current_node → gpt;mapping → deepseek。
    文件不存在抛 FileNotFoundError;无法识别抛 ValueError,由调用方报错。"""
    folder = Path(folder)
    src = folder / "conversations.json"
    if src.is_file():
        raw = json.loads(src.read_text(encoding="utf-8"))
    else:
        shards = sorted(folder.glob("conversations-*.json"))
        if not shards:
            raise FileNotFoundError(src)
        raw = []
        for sh in shards:
            part = json.loads(sh.read_text(encoding="utf-8"))
            raw.extend(part if isinstance(part, list) else [])
    if not isinstance(raw, list) or not raw:
        return []
    first = raw[0] if isinstance(raw[0], dict) else {}
    if "chat_messages" in first:
        return [normalize_claude(c, stats) for c in raw]
    if "mapping" in first and "current_node" in first:   # ★必须先于 deepseek 判
        return [normalize_gpt(c, stats, _gpt_asset_map(folder)) for c in raw]
    if "mapping" in first:
        return [normalize_deepseek(c, stats) for c in raw]
    raise ValueError(f"无法识别备份平台(既无 chat_messages 也无 mapping):{folder}")


def _is_backup_dir(d: Path) -> bool:
    """备份夹判定:单文件 conversations.json(Claude/DeepSeek)
    或分片 conversations-*.json(GPT 大导出)。"""
    return (d / "conversations.json").is_file() or any(d.glob("conversations-*.json"))


def find_backup_folders(src_root: Path) -> list:
    """含对话数据(单文件或分片)的备份文件夹。支持两种布局(排序保证确定性):
    源文件/<备份夹>(现状) 与 源文件/<平台>/<备份夹>(产品定义 §四目标形态)。"""
    root = Path(src_root)
    if not root.is_dir():
        return []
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


# ================================================================ 合并层
# provider 中立:只见公共 schema。

def load_library(data_json: Path) -> list:
    """读 data.json,返回对话列表。已入库对话的真相源只在这里,不在源文件夹——
    data.json 不可删;源子文件夹入库后可删/可移,不影响已入库内容。
    兼容两代格式:v0 裸数组 → 内存升级(补 source="claude",时间字段不动,
    下次 save 落 v1 包裹格式);v1 = {"schema_version":1,"conversations":[...]}。"""
    p = Path(data_json)
    if not p.is_file():
        return []
    raw = json.loads(p.read_text(encoding="utf-8"))
    convs = raw if isinstance(raw, list) else (raw.get("conversations") or [])
    for c in convs:
        c.setdefault("source", "claude")   # v0 时代全部是 Claude
    return convs


def _merge_key(c: dict) -> tuple:
    """复合去重键 (source, uuid):跨平台 uuid 体系可撞,单 uuid 不再安全。"""
    return (c.get("source") or "claude", c.get("uuid") or "")


def merge_into_library(new_convs: list, base: list) -> tuple:
    """把 new_convs 按 (source,uuid) 合并进 base,updated_at 新者胜。
    返回 (合并后列表, 统计)。"""
    lib = {_merge_key(c): c for c in base}
    added = updated = skipped = 0
    for c in new_convs:
        k = _merge_key(c)
        if k not in lib:
            lib[k] = c
            added += 1
        elif (c.get("updated_at") or "") > (lib[k].get("updated_at") or ""):
            lib[k] = c
            updated += 1
        else:
            skipped += 1
    merged = sorted(lib.values(), key=lambda c: c.get("created_at") or "", reverse=True)
    return merged, {"added": added, "updated": updated, "skipped": skipped}


def save_library(library: list, data_json: Path):
    """写 data.json(v1 包裹格式,含 schema_version;
    先确保 annotate_attachments 已跑,saved 字段才齐)。"""
    p = Path(data_json)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(
        {"schema_version": SCHEMA_VERSION, "conversations": library},
        ensure_ascii=False, indent=1), encoding="utf-8")


# ================================================================ 导出层
# provider 中立。

def annotate_attachments(library: list) -> dict:
    """为 created_file / artifact 块计算落盘文件名并写进 blk['saved'],
    返回 {文件名: 内容}。幂等:每次全量重算,library 已排序,结果确定。"""
    used, writes = set(), {}
    for conv in library:
        u = conv.get("uuid") or ""
        for msg in conv.get("messages") or []:
            for blk in msg.get("blocks") or []:
                t = blk.get("t")
                if t == "created_file":
                    fn = attach_filename(u, blk.get("path"), used)
                    blk["saved"] = fn
                    writes[fn] = blk.get("file_text") or ""
                elif t == "artifact":
                    fn = attach_filename(u, "artifact.txt", used)
                    blk["saved"] = fn
                    writes[fn] = json.dumps(blk.get("input"), ensure_ascii=False, indent=2)
    return writes


def _render_message_md(msg: dict, keep_thinking: bool) -> str:
    parts = []
    for blk in msg["blocks"]:
        t = blk["t"]
        if t == "text":
            parts.append(blk["text"])
        elif t == "thinking":
            if keep_thinking:
                parts.append("<details><summary>💭 Thinking</summary>\n\n"
                             + blk["text"] + "\n\n</details>")
        elif t == "tool":
            parts.append(f"> 🔧 {blk['name']}")
        elif t == "created_file":
            fn = blk.get("saved") or ""
            desc = f" —— {blk['description']}" if blk.get("description") else ""
            parts.append(f"> 📎 Generated file: {Path(blk['path'] or fn).name} → [attachments/{fn}](attachments/{fn}){desc}")
        elif t == "artifact":
            fn = blk.get("saved") or ""
            parts.append(f"> 🎨 artifact → [attachments/{fn}](attachments/{fn})")
    for n in msg.get("atts") or []:
        parts.append(f"> [Attachment: {n}]")
    return "\n\n".join(p for p in parts if p)


def _render_conversation_md(conv: dict, keep_thinking: bool) -> tuple:
    """返回 (文件名, md 文本)。附件文件名已由 annotate_attachments 标注。"""
    fname = f"{date8(conv['created_at'])}-{clean_filename(conv['name'])}-{conv['uuid'][:8]}.md"
    src = conv.get("source") or "claude"
    lines = [
        "---",
        # title 是自由文本,裸写进 YAML 会被 ': ' / 换行 / '#' / 首字符 / 隐式类型化破坏。
        # json.dumps 输出是合法的 YAML flow scalar(YAML 1.2 ⊃ JSON),一次性安全序列化。
        # 取完全忠实口径:json.loads(该值) 可一字不差还原 data.json 的 name——
        # md 作为派生物,忠实度不应低于真相源。不单行化、不截断。
        f"title: {json.dumps(conv['name'], ensure_ascii=False)}",
        f"uuid: {conv['uuid']}",
        f"source: {src}",
        f"created_at: {conv['created_at']}",
        f"updated_at: {conv['updated_at']}",
        "---",
        "",
    ]
    for msg in conv["messages"]:
        body = _render_message_md(msg, keep_thinking)
        if not body:
            continue
        lines.append("## Me" if msg["sender"] == "human"
                     else "## " + SOURCE_LABEL_MD.get(src, src))
        lines.append("")
        lines.append(body)
        lines.append("")
    return fname, "\n".join(lines)


def export_md(library: list, md_dir: Path, keep_thinking: bool = True) -> tuple:
    """从库全量重生成 md + 附件,清理改名残留(不碰 附件/ 里的既有文件)。
    内部自跑 annotate_attachments(幂等),单独调用也安全。返回 (md 数, 附件数)。"""
    md_dir = Path(md_dir)
    md_dir.mkdir(parents=True, exist_ok=True)
    attach_writes = annotate_attachments(library)

    target = {}
    for conv in library:
        fname, text = _render_conversation_md(conv, keep_thinking)
        target[fname] = text
    for fname, text in target.items():
        (md_dir / fname).write_text(text, encoding="utf-8")
    for old in md_dir.glob("*.md"):
        if old.name not in target:
            old.unlink()

    if attach_writes:
        attach_dir = md_dir / "attachments"
        attach_dir.mkdir(exist_ok=True)
        for fname, text in attach_writes.items():
            (attach_dir / fname).write_text(text, encoding="utf-8")
    return len(target), len(attach_writes)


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

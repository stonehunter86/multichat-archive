# -*- coding: utf-8 -*-
# SPDX-FileCopyrightText: 2026 Hanbai Han
# SPDX-License-Identifier: GPL-3.0-or-later
"""
Claude 备份工具 · B1 app 壳(pywebview)
========================================
双击开窗 → 浏览/搜索对话 → 两个按钮(扫描合并/导出 md)。
core.py / cli.py 逻辑一行不改,本文件只做:建窗 + Api 桥(调 core + 组返回值)。

启动:v2\run.bat(项目 .venv 的 pythonw,无黑框);打包后双击 exe。
路径两锚(B3,G1 归桶):资源/配置锚 APP_DIR(源码 = 本文件目录,冻结 = exe 目录);
数据层锚 ROOT(源码 = 项目根即 v2 上一级,冻结 = config.json 的 vault_path)。
离线:不起 http server,js_api 桥 + 本地文件;marked 本地引入。
"""
import ctypes
import json
import os
import subprocess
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

IS_FROZEN = bool(getattr(sys, "frozen", False))   # B3:PyInstaller 冻结态探测
APP_DIR = (Path(sys.executable).resolve().parent if IS_FROZEN
           else Path(__file__).resolve().parent)   # 资源/配置锚(G1:APP_DIR 桶)
APP_VERSION = "1.3.1"   # 公开发行版(2026-07-28:附件英文化 + 时区处理;1.0.0 为存证基线专用名不复用);与 web/app.js 同名常量同值,两侧须一致

# ---- 数据层锚(G1:vault_path 桶)。ROOT 家族由 _bind_vault 一次性绑定:
# 源码态 = v2 上一级(现状,Z3 零变);冻结态 = config.json 的 vault_path;
# 冻结态无有效 config 时保持 None,由前端启动链第一环 ensure_vault 弹框补齐——
# 绑定前任何数据 Api 都不该被调(链序前端保证;违反此序属缺陷,不得沉默失败)。----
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
    ATTACH_DIR = MD_DIR / "attachments"
    DATA_JSON = LIBRARY / "data.json"
    CHANGELOG = ROOT / "CHANGELOG.md"
    _src_en = ROOT / "sources"
    _src_zh = ROOT / "源文件"
    SRC_ROOT = _src_en if _src_en.is_dir() else (_src_zh if _src_zh.is_dir() else _src_en)


CONFIG_JSON = APP_DIR / "config.json"   # vault 定位,唯一键 vault_path(拍板:exe 旁,便携式)


def _config_vault():
    """读 config.json 的 vault_path。缺失/损坏/目录已不存在一律返 None——
    「无效 config ≈ 无 config」:重走 vault 选择器,自愈不硬死(vault 被移走的病同型)。"""
    try:
        if CONFIG_JSON.is_file():
            p = Path(json.loads(CONFIG_JSON.read_text(encoding="utf-8"))["vault_path"])
            if p.is_dir():
                return p
    except Exception:
        pass
    return None


if IS_FROZEN:
    _cfg_vault = _config_vault()
    if _cfg_vault is not None:
        _bind_vault(_cfg_vault)
else:
    _bind_vault(Path(__file__).resolve().parent.parent)   # 源码态 = 现状(Z3)

WEB_INDEX = APP_DIR / "web" / "index.html"

# 附件阅读分档(read_attachment):扩展名 → 阅读方式
MD_EXT = {".md", ".markdown"}
TEXT_EXT = {".txt", ".log", ".json", ".py", ".js", ".ts", ".css", ".html", ".htm",
            ".xml", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".csv", ".bat", ".ps1", ".sh"}
# .html/.xml 归 text:只显示源码,绝不渲染;.svg 归 image:<img> 上下文脚本不执行
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg"}
TEXT_MAX_BYTES = 2 * 1024 * 1024   # 文本超 2MB 降级 binary,交外部程序

# 界面设置(UI 重构轮):存 v2/settings.json,白名单键,与数据层完全无关
# V0.3 收尾轮:theme 值集改六浅色方案(旧 light/dark 经白名单校验自动回默认 warm)
SETTINGS_JSON = APP_DIR / "settings.json"   # B3:改锚 APP_DIR,源码态与旧路径逐字节同(G5)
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
        if SETTINGS_JSON.is_file():
            raw = json.loads(SETTINGS_JSON.read_text(encoding="utf-8"))
            for k, allowed in SETTINGS_KEYS.items():
                if raw.get(k) in allowed:
                    s[k] = raw[k]
    except Exception:
        pass   # 设置文件损坏 → 用默认,不崩
    return s


def rotate_bak():
    """滚动备份 data.json(保留最近 3 份)。只做文件滚动,不碰 core 合并逻辑;
    必须在 save_library 写盘之前调用(先备份旧库再覆盖)。"""
    if not DATA_JSON.is_file():
        return
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    (LIBRARY / f"data.json.{stamp}.bak").write_bytes(DATA_JSON.read_bytes())
    for old in sorted(LIBRARY.glob("data.json.*.bak"))[:-3]:
        old.unlink()


class Api:
    """暴露给前端的桥。方法只做「调 core + 组返回值」,不含业务逻辑。
    js_api 非线程安全:前端按钮点击即禁用是第一道,这里的锁是第二道。"""

    def __init__(self):
        self._lib = None                 # 内存缓存(含 file_text 完整本体)
        self._lock = threading.Lock()
        self._window = None              # create_window 注入;set_title 切标题用(决策 4-C)

    def _library(self):
        if self._lib is None:
            self._lib = core.load_library(DATA_JSON)
        return self._lib

    # ---- 启动链第一环(B3 甲案,Stone 拍板 2026-07-11) ----

    def ensure_vault(self):
        r"""vault 就位保证:前端 pywebviewready 链第一调,先于一切数据 Api。
        源码态 / 冻结态已有有效 config → 直接 ok(现行为零变,Z3)。
        冻结态无有效 config(首跑或 config 失效)→ 弹 vault 位置选择框:
          取消 → destroy 退出 app(首跑无库可看,空壳违反 §5.7;拍板:取消=退出);
          确认 → 定根(位置\MultiChatVault 默认新建;既有根经采用判定直接用,C-1)
               → 建两区(sources\ 输入区[老根沿用既有 源文件\,不建第二输入区]
                 + library\ 写区,结构约束不合成一锅)
               → 写 config → 绑定 ROOT 家族。
        ★ 半态纪律(Stone 2026-07-11):config.json 是提交点,恒最后写——
          建区中途失败时 config 不存在,下次启动重走选择器,mkdir(exist_ok=True)
          吸收已建目录;半态被下次启动干净识别、自愈,不留模糊态(此性质有断言把守)。
        §5.9:mkdir(不可逆副作用)排在用户确认之后;取消路径零副作用。
        初始目录传 APP_DIR:恒存在(exe/源码自身目录),不落 _pick_dir 的 ROOT
        fallback——此刻 ROOT 可能未绑定。"""
        if ROOT is not None:
            return {"ok": True}
        chosen = self._pick_dir(APP_DIR)
        if chosen is None:
            self._window.destroy()   # 首跑取消 = 退出;窗已销毁,返回值仅防御
            return {"cancelled": True}
        # v0.9 批C C-1(Stone 拍板根名):用户选的是**位置**,根 = 位置\MultiChatVault
        # (与 exe 名 MultiChatArchive 天然区分:程序叫 Archive,库叫 Vault)。
        # ★ 采用判定(超字面分支,自带断言 §5.8):所选目录自身名为 MultiChatVault,
        #   或已同时含两区(输入区双轨认 sources\ 或 源文件\ + library\,vault 形状)
        #   → 直接当根——否则自愈路径(config 丢失/vault 搬家后重选既有根)会错误
        #   嵌套出 MultiChatVault\MultiChatVault\。
        if chosen.name == "MultiChatVault" or (
                ((chosen / "sources").is_dir() or (chosen / "源文件").is_dir())
                and (chosen / "library").is_dir()):
            root = chosen
        else:
            root = chosen / "MultiChatVault"
        try:
            root.mkdir(parents=True, exist_ok=True)
            # 新建区用英文 sources(批C尾 问题1 甲案);既有 源文件\ 的老根经采用判定
            # 直接用、不再建 sources——exist_ok 下建了也无害,但双输入区会歧义,不建
            if not (root / "源文件").is_dir():
                (root / "sources").mkdir(exist_ok=True)
            (root / "library").mkdir(exist_ok=True)
            CONFIG_JSON.write_text(
                json.dumps({"vault_path": str(root)}, ensure_ascii=False, indent=1),
                encoding="utf-8")   # 官方序列化器,不手拼(宪法 §四)
        except Exception as e:   # 例:MultiChatVault 处有同名文件挡道 → 报错;config 未写,半态自愈
            return {"error_code": "internal", "detail": f"{type(e).__name__}: {e}"}
        _bind_vault(root)
        return {"ok": True}

    # ---- 浏览(只读) ----

    def get_conversations(self):
        """列表元数据(D1a 减字段:恰好 5 键,画树所需;从零构造新 dict,缓存本体不碰)。
        正文按需走 get_conversation;搜索走 search——全库拼接文本不再下发
        (启动大 payload 3.02s 的元凶)。updated_at 列表侧现无读者,保留系有意
        (真消费点在 get_conversation 返回值的对话头行)。"""
        out = []
        for c in self._library():
            out.append({
                "uuid": c.get("uuid") or "",
                "source": c.get("source") or "claude",   # 前端 source 分组即此生效
                "name": c.get("name") or "",
                "created_at": c.get("created_at") or "",
                "updated_at": c.get("updated_at") or "",
            })
        out.sort(key=lambda x: x["created_at"], reverse=True)
        return out

    def get_conversation(self, uuid):
        """单篇完整块。剥 file_text/input 的是返回给前端的深拷贝副本——
        缓存本体保持完整,否则之后 export_md 会丢附件内容。"""
        for c in self._library():
            if c.get("uuid") == uuid:
                slim = json.loads(json.dumps(c, ensure_ascii=False))
                for m in slim.get("messages") or []:
                    for b in m.get("blocks") or []:
                        b.pop("file_text", None)
                        b.pop("input", None)
                return slim
        return None

    def search(self, q):
        """后端搜索(D1a):返回命中 uuid 列表(空查询前端不发,此处返 None 仅防御)。
        匹配语义与旧前端逐字节等价——干草堆构造同源于旧 get_conversations:
          在范围:name / summary / 一切含 text 的块(thinking 在内);
          不在范围:tool 块名 / 附件名 atts / created_file.file_text / artifact.input。
        针由前端 trim().toLowerCase() 生成、原样传入,后端只 lower 干草堆(旧分工不变)。
        不进 _lock:scan_and_merge 全程在新对象图上工作、最后整体替换 self._lib,
        读旧引用始终是一致快照;export_md 会原地重标 saved(幂等),但本方法从不读
        saved、不迭代块 dict 本身,dict 读写各自 GIL 内原子——动了结构也读得对。
        异常不接:经桥 reject 为 JS Error,前端 catch 走 status 报错(甲案)。
        ★ 逐块现走,不建 search_text 缓存。
          理由:正文已驻留内存,建缓存 +~30MB;且 scan_and_merge 后缓存必须重建
          (一整类 staleness bug)。50ms 防抖后无感(真实往返 ≈52ms)。
          重开条件:库涨到约 10k 篇(50ms → ~350ms)时再议。
          加缓存是本方法内部的局部改动,不动前端契约——可逆。"""
        if not isinstance(q, str) or not q:
            return None
        out = []
        for c in self._library():
            buf = [c.get("name") or "", c.get("summary") or ""]
            for m in c.get("messages") or []:
                for b in m.get("blocks") or []:
                    if b.get("text"):
                        buf.append(b["text"])
            if q in "\n".join(buf).lower():
                out.append(c.get("uuid") or "")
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

    def _export_target(self, chosen):
        # (v0.9 批D 收尾:本方法回归仅服务 all 档——非 all 走 _export_named_target
        #  语义命名,天然不触 MD_DIR 原样分支,雷 1 对子集的活口就此焊死)
        r"""丁案(Stone 拍板 2026-07-10):导出目标目录的确定性选取。
        ★ 只在锁内、emptyLibrary 守卫之后调用(§5.9)——② 的 mkdir 是不可逆副作用,
          守卫前跑会让空库点导出在用户磁盘留空目录,连点 N 次静默逼近 99 上限,
          exportDirExhausted 报「均被占用」而占用者是它自己。
        ① 所选/md 合成路径(或所选自身)== library\md → 返回 MD_DIR 原样、不建:
           默认路径(初始目录 library\ 一路确认)逐字节同位;直选 library\md 同走原样,
           否则会在正典目录里再建一层 md(第二真相源)。口径 normcase(str(resolve())),
           显式大小写不敏感。
        ② 否则原子新建 md / md-2 / …:mkdir(parents=True, exist_ok=False) 捕
           FileExistsError 续试——空目录由创建操作的原子性保证,不由 exists() 探测
           保证(TOCTOU);core 侧 mkdir(exist_ok=True) 幂等无害,零 diff。
           core.py:642 的 unlink 因此恒跑在 MD_DIR 或刚建的空目录上,删除集恒为 ∅
           (数学性质,非概率)。⚠️ 别把本方法"优化"成直用所选目录——unlink 雷与
           core.py:648 附件覆写雷都会上用户磁盘(铁律 15 / §5.8)。
        ③ md 至 md-99 全被占 → None(exportDirExhausted,拒绝导出,零写入)。
        代价如实:重复导出堆叠 md-2/md-3(含中途失败留下的空目录),旧的用户自删(挂账 #13)。"""
        canon = os.path.normcase(str(MD_DIR.resolve()))
        if os.path.normcase(str(Path(chosen).resolve())) == canon \
           or os.path.normcase(str((Path(chosen) / "md").resolve())) == canon:
            return MD_DIR
        for i in range(1, 100):
            target = Path(chosen) / ("md" if i == 1 else f"md-{i}")
            try:
                target.mkdir(parents=True, exist_ok=False)
                return target
            except FileExistsError:
                continue
        return None

    def scan_and_merge(self):
        chosen = self._pick_dir(SRC_ROOT)    # 弹框=第一动作,锁外零副作用(§5.9 / D0-Q2)
        if chosen is None:
            return {"cancelled": True}       # 取消=什么都不做(D1b-2 契约,整树快照为证)
        with self._lock:
            try:
                src_dirs = core.find_backup_folders(chosen)
                if not src_dirs and core._is_backup_dir(chosen):
                    # D1b-2 补丁(Stone 批 2026-07-10):所选目录自身就是叶子备份夹时当单份
                    # 处理——find_backup_folders 只遍历子/孙目录,从不判入参自身(core.py:474)。
                    # ★ 判定必须调 core._is_backup_dir(单文件 + GPT 分片两布局,core.py:468),
                    #   不许自写「conversations.json 存在」检查——GPT 备份是分片,会漏。
                    src_dirs = [chosen]
                if not src_dirs:
                    return {"error_code": "noSourceDir", "detail": str(chosen)}
                stats = Counter()
                batches = []
                for d in src_dirs:
                    batches.append((d.name, core.load_backup_folder(d, stats)))
                unknown = core.unknown_blocks(stats)
                if unknown:   # §5.3 硬停止:不写任何文件(detail=块类型清单,数据不译)
                    return {"error_code": "unknownBlocks",
                            "detail": ", ".join(f"{k}×{v}" for k, v in sorted(unknown.items()))}

                library = core.load_library(DATA_JSON)
                merge_logs = []
                for label, cleaned in batches:
                    library, m = core.merge_into_library(cleaned, library)
                    merge_logs.append((label, m))
                writes = core.annotate_attachments(library)   # saved 字段齐全再落盘(D1b-1 接返回值)
                n_attach = self._write_attachments(writes)
                # ↑ 甲案(Stone 拍板):附件先落盘,data.json 后写——中途失败只留零现症孤儿,
                #   下次扫描 if not exists 自愈;反序残留正是「saved 在库、文件缺失」的病
                rotate_bak()                         # 先备份旧库,再覆盖
                core.save_library(library, DATA_JSON)
                core.append_changelog(CHANGELOG, merge_logs, len(library))
                self._lib = library                  # 刷新缓存
                return {
                    "added": sum(m["added"] for _, m in merge_logs),
                    "updated": sum(m["updated"] for _, m in merge_logs),
                    "skipped": sum(m["skipped"] for _, m in merge_logs),
                    "total": len(library),
                    "attachments": n_attach,   # 加性字段:前端忽略,供自动化检查/报告消费
                }
            except Exception as e:   # 透传通道:统一外框;core.py:465 中文 message 经 detail 透出
                return {"error_code": "internal", "detail": f"{type(e).__name__}: {e}"}

    # ★ 写盘段复制自 core.py:644-648(D1b-1 取证 G2)。
    #   为什么复制不提取:宪法「加不改」的两条例外不含「新增 helper」——
    #   在 core.py 里抽 helper 是 core diff,不允许。提取不了,只能复制。
    #   ⚠️ 真相源在 core.py:644-648,改那边必须同步改这边,两份代码从此可能分叉。
    #   与原文唯一差异:mkdir 加 parents=True(扫描可能先于 md\ 存在;export 侧已先建 md_dir)。
    # ★ writes 是全量(当前 121 项),本方法只写磁盘上缺失的(当前 9 个)。
    #   「返回全量、按需落盘」是 app.py 侧策略,不是 core 的语义——
    #   看到全量项只写了少数不是漏写。(铁律 15:谁在吃这个副产品?)
    #   只写缺失、不比内容:全量覆写会 touch 全部文件的 mtime,废掉「md/** 零变」验收基线。
    # ★ export_md 内部仍会再算一遍 annotate_attachments 并再写一遍(core.py:632)。
    #   附件因此写两次,幂等无害。停止它需要改 core.py——「加不改」两条例外都不沾。
    #   这不是 bug,别去「优化」它。
    def _write_attachments(self, writes):
        """扫描侧附件落盘(D1b-1):只写磁盘缺失项,返回实际写入数。
        失败硬停止:异常上抛给 scan_and_merge 统一外框,不吞、不重试、不回滚已写文件——
        文件名确定性保证下次扫描 if not exists 跳过,自然一致。"""
        n = 0
        if writes:
            ATTACH_DIR.mkdir(parents=True, exist_ok=True)
            for fname, text in writes.items():
                if not (ATTACH_DIR / fname).exists():
                    (ATTACH_DIR / fname).write_text(text, encoding="utf-8")
                    n += 1
        return n

    # v0.9 批D:导出粒度白名单(Stone 拍板:甲后端筛——前端只传意图,子集由后端从
    # 真相源自筛,「整篇对话切」的雷 2 前提由结构保证,信任边界最小)。
    # by-source(全库按平台分夹)已剥净(Stone 2026-07-12 更正:与范围选择重复)。
    EXPORT_SCOPES = {"all", "source", "year", "month"}

    def _export_subset(self, lib, opts):
        r"""按意图参数筛整篇子集(单集合)。
        UNKNOWN_YM 哨兵('__unknown__',与前端 buildTree 同口径):筛 created_at 为空者。"""
        scope = opts.get("scope") or "all"
        if scope == "all":
            return lib
        src = str(opts.get("src") or "")
        sub = [c for c in lib if (c.get("source") or "claude") == src]
        if scope == "source":
            return sub
        if scope == "year":
            y = str(opts.get("year") or "")
            if y == "__unknown__":
                return [c for c in sub if not (c.get("created_at") or "")]
            return [c for c in sub if (c.get("created_at") or "").startswith(y + "-")]
        ym = str(opts.get("ym") or "")   # scope == "month"(白名单已保证)
        if ym == "__unknown__":
            return [c for c in sub if not (c.get("created_at") or "")]
        return [c for c in sub if (c.get("created_at") or "").startswith(ym)]

    @staticmethod
    def _ym_dirname(ym):
        """'2026-06' → '2026.06'(Stone 形式修正:目录名用时间语义);未知哨兵 → 'unknown'。"""
        return "unknown" if ym == "__unknown__" else ym.replace("-", ".")

    def _export_named_target(self, chosen, name):
        """语义名原子新建(name / name-2 / … / name-99;雷 1 中和与丁案同机制:
        创建原子性保证目录空,unlink 删除集恒 ∅)。全被占 → None(exportDirExhausted)。"""
        for i in range(1, 100):
            cand = Path(chosen) / (name if i == 1 else f"{name}-{i}")
            try:
                cand.mkdir(parents=True, exist_ok=False)
                return cand
            except FileExistsError:
                continue
        return None

    def export_md(self, opts=None):
        r"""导出编排(v0.9 批D)。opts=None/{} 兼容旧调用 = 完整导出(Z 回归)。
        雷 1 中和:core.export_md 恒喂原子新建空目录——非 all 走 _export_named_target
        语义命名,结构上触不到「MD_DIR 原样」分支(正典 md 只许全量镜像)。雷 2 中和:
        子集恒整篇(本类 _export_subset 结构保证),annotate 重算 saved 与全量逐字节一致(d7)。
        §5.9 顺序:空库守卫 → 子集非空守卫 → _export_target(首个 mkdir 副作用)。
        99 上限:一次导出一次 _export_target = 恰一个 md-N(d9 断言)。"""
        opts = opts if isinstance(opts, dict) else {}
        scope = opts.get("scope") or "all"
        if scope not in self.EXPORT_SCOPES:
            return {"error_code": "internal", "detail": f"bad scope: {scope}"}
        chosen = self._pick_dir(ROOT)        # 弹框=第一动作,锁外零副作用;初始 vault 根(C-2)
        if chosen is None:
            return {"cancelled": True}
        with self._lock:
            try:
                lib = self._library()
                if not lib:
                    return {"error_code": "emptyLibrary"}
                sub = self._export_subset(lib, opts)
                if not sub:
                    return {"error_code": "exportScopeEmpty"}
                # ↓ §5.9:原子 mkdir 是首个不可逆副作用,排在空库+空子集双守卫之后。
                # 产物形态(Stone 形式修正 2026-07-12):all = 现状 md 丁案(全量镜像用途);
                # month = 单夹 `2026.06`;year = 母夹 `2026` + 月子夹 `01..12`;
                # source = 母夹平台名 + 年月子夹 `2025.06`(推广口径,报备)。
                # 分组恒按整篇对话(雷 2 前提);每子夹在刚原子新建的母夹内,天然空(雷 1)。
                if scope == "all":
                    target = self._export_target(chosen)
                    if target is None:
                        return {"error_code": "exportDirExhausted", "detail": str(chosen)}
                    n_md, n_attach = core.export_md(sub, target, keep_thinking=True)
                else:
                    if scope == "month":
                        base = self._ym_dirname(str(opts.get("ym") or ""))
                        parts = [(None, sub)]
                    elif scope == "year":
                        y = str(opts.get("year") or "")
                        base = "unknown" if y == "__unknown__" else y
                        groups = {}
                        for c in sub:
                            # 子夹用年月全名 '2026.06'(Stone 二次更正:非 '06')
                            ym = (c.get("created_at") or "")[:7] or "__unknown__"
                            groups.setdefault(self._ym_dirname(ym), []).append(c)
                        parts = [(m, groups[m]) for m in sorted(groups)]
                    else:   # source
                        base = str(opts.get("src") or "")
                        groups = {}
                        for c in sub:
                            ym = (c.get("created_at") or "")[:7] or "__unknown__"
                            groups.setdefault(self._ym_dirname(ym), []).append(c)
                        parts = [(d, groups[d]) for d in sorted(groups)]
                    target = self._export_named_target(chosen, base)
                    if target is None:
                        return {"error_code": "exportDirExhausted", "detail": str(chosen)}
                    n_md = n_attach = 0
                    for rel, g in parts:
                        dest = target if rel is None else target / rel
                        if rel is not None:
                            dest.mkdir(exist_ok=True)   # 母夹刚原子新建,子夹天然空
                        m, a = core.export_md(g, dest, keep_thinking=True)
                        n_md += m
                        n_attach += a
                # path=真实目标(G1 第二消费点):statusbar {path} 不许报旧路径;前端读 r.path 零改动
                return {"md": n_md, "attachments": n_attach, "path": str(target)}
            except Exception as e:
                return {"error_code": "internal", "detail": f"{type(e).__name__}: {e}"}

    # ---- 界面设置(仅 theme/fontsize 白名单键;不碰数据 Api) ----

    def get_settings(self):
        """读界面设置(逻辑在模块级 load_settings,单一来源),顺带返回
        vault 名 = 项目根目录名(动态取,项目整体搬移/改名不出错)。"""
        s = load_settings()
        s["vault_name"] = ROOT.name
        return s

    def save_settings(self, settings):
        """写界面设置。白名单过滤:只收 theme/fontsize/lang 的合法值,其余键丢弃。
        lang 落盘后即时切窗口标题(决策 4-C;标题取后端自有常量,零任意串入口)。"""
        try:
            src = settings if isinstance(settings, dict) else {}
            s = {k: (src.get(k) if src.get(k) in allowed else DEFAULT_SETTINGS[k])
                 for k, allowed in SETTINGS_KEYS.items()}
            SETTINGS_JSON.write_text(
                json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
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
        target = (ATTACH_DIR / str(saved)).resolve()
        if not target.is_relative_to(ATTACH_DIR.resolve()):
            return None, "attachmentEscape"
        if not target.is_file():
            return None, "attachmentMissing"
        return target, None

    def open_attachment(self, saved):
        """系统默认程序打开附件(二进制/未知格式的兜底,B1 行为保留)。"""
        try:
            target, err = self._resolve_attachment(saved)
            if err:
                return {"error_code": err}
            os.startfile(str(target))
            return {"ok": True}
        except Exception as e:
            return {"error_code": "internal", "detail": f"{type(e).__name__}: {e}"}

    def open_external(self, url):
        """正文外链交系统默认浏览器(挂账 #15 甲案)。只放行 http/https——
        其余 scheme(file:/javascript:/mailto: 等)一律拒绝:os.startfile 对任意
        字符串都走 ShellExecute,不设闸等于把「经正文链接打开任意本地文件/协议」
        暴露给库内容(外部导入的对话,内容不可信)。app 自身零联网:联网的是
        用户默认浏览器,与附件外开(open_attachment)同一先例。"""
        try:
            u = str(url or "")
            if not (u.startswith("http://") or u.startswith("https://")):
                return {"error_code": "linkBlocked"}
            os.startfile(u)
            return {"ok": True}
        except Exception as e:
            return {"error_code": "internal", "detail": f"{type(e).__name__}: {e}"}

    def read_attachment(self, saved):
        """app 内阅读附件:校验 + 读文件 + 判类型 + 组返回。纯读,不写任何文件。
        文本超 2MB 或编码异常 → 降级 binary,前端转走 open_attachment。"""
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


# ---- 1.3.1 段一 · 启动失败处置 ----------------------------------------------
# 面①:启动自愈 + 失败兜底(四道防线之③④;②=exe.config 随包,①=README 前置)。
# 面②:WebView2 缺席态检测与提示(防线⑤,D-5;只提示、绝不阻断)。
# 弹窗一律 ctypes+user32(产物无 _tkinter.pyd,tkinter 不可用);文案双语并列——
# 此时 i18n 未加载、语言偏好未读取,什么都不能依赖。

RETRY_ENV = "MCA_MOTW_RETRY"   # 防重入闸:置位后再失败不再自愈/重启,否则无限重启循环
WEBVIEW2_URL = "https://developer.microsoft.com/en-us/microsoft-edge/webview2/"  # 与 README 同源(F-9)
_WEBVIEW2_KEYS = (
    (winreg.HKEY_LOCAL_MACHINE,
     r"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"),
    (winreg.HKEY_CURRENT_USER,
     r"Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"),
)

# 弹窗文案二分支(S-① 补充裁定改动 1):归因句在弹窗出现那一刻必须仍成立——
# 支甲=标记在场且清不动(strip 失败态),解锁指引成立;支乙=已清过/本就无标记/
# 源码态,归因句已被程序自己刚测出的删除数证伪,改为指路 issue。末两行两支通用。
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
    返回 (removed, failed):removed=实际删除数;failed=流在场却删不掉(只读目录等)。
    二者必须分计——「无标记」与「有标记但清不动」决定弹窗文案走哪一支(S-① 补充裁定改动 1)。"""
    removed = failed = 0
    for dirpath, _dirs, names in os.walk(root):
        for name in names:
            try:
                os.remove(os.path.join(dirpath, name) + ":Zone.Identifier")
                removed += 1
            except FileNotFoundError:
                pass              # 无该流:此件本就无标记
            except OSError:
                failed += 1       # 流在场但删除失败:标记仍在
    return removed, failed


def _recheck_motw(root):
    """乙案 recheck(1.3.1 段二 Q-0):仅在 retry 分支、弹窗之前调用。**纯观测,
    不做任何删除**——再删即构成第二次自愈,需另一套防重入闸(HS-14 同源)。
    归因句在弹窗显示那一刻必须仍成立,故以此刻直证代替起草时推断:
    流仍在→'marks-present'(支甲);已无→'marks-gone'(支乙);观测本身失败→
    'recheck-failed'(支乙——不用失效判据下结论,漏报只回到现状)。"""
    try:
        marks = 0
        for dirpath, _dirs, names in os.walk(root):
            for name in names:
                try:
                    with open(os.path.join(dirpath, name) + ":Zone.Identifier", "rb"):
                        marks += 1
                except OSError:
                    pass
        return "marks-present" if marks > 0 else "marks-gone"
    except Exception:
        return "recheck-failed"


def _handle_start_failure(exc):
    """启动失败处置(D-1 宽捕获):自愈③ → 兜底④。防重入闸只在再次捕获到启动
    异常时生效——变量已置位则不 strip、不重启、直接弹窗;置位而启动成功则正常
    运行,不弹任何东西。清除数为 0 说明故障与 MOTW 无关,重启必然无效,跳过
    自重启直接弹窗——只在真的有标记时才动用户文件。全程不得再抛异常。
    分支:retry / source / restarting / restart-failed / strip-failed / no-mark;
    支甲(标记在场未清)= strip-failed,或 retry 且 recheck 直证流仍在(乙案);
    余走支乙。日志记分支、两计数与 recheck 结果。"""
    retry = os.environ.get(RETRY_ENV) == "1"
    branch = "retry" if retry else ("source" if not IS_FROZEN else None)
    removed = failed = 0
    if branch is None:
        try:
            removed, failed = _strip_motw(APP_DIR)
        except Exception:
            removed = failed = 0
        if removed > 0:
            try:
                env = dict(os.environ)
                env[RETRY_ENV] = "1"
                subprocess.Popen([sys.executable], env=env, cwd=str(APP_DIR))
                branch = "restarting"
            except OSError:
                branch = "restart-failed"   # 标记已清但交棒失败:归因句不再成立,走支乙
        elif failed > 0:
            branch = "strip-failed"         # 支甲:标记在场且清不动(只读目录等)
        else:
            branch = "no-mark"              # 全目录零标记:与 MOTW 无关,走支乙
    recheck = "n/a"
    if branch == "retry":
        recheck = _recheck_motw(APP_DIR)    # 乙案:仅此分支观测,其余分支不执行
    entry = "[%s] MultiChat Archive %s startup failure branch=%s removed=%d failed=%d retry_env=%r recheck=%s\n%s\n" % (
        datetime.now().isoformat(), APP_VERSION, branch, removed, failed,
        os.environ.get(RETRY_ENV, ""), recheck, "".join(traceback.format_exception(exc)))
    log_path = _write_startup_log(entry)
    if branch == "restarting":
        sys.exit(0)   # 自重启一次:交棒新进程,本进程静退
    msg = str(exc).splitlines()[0] if str(exc) else ""
    log_note = str(log_path) if log_path else "(could not write log / 未能写入日志)"
    use_mark = branch == "strip-failed" or recheck == "marks-present"
    text = _FAIL_TEXT_MARK if use_mark else _FAIL_TEXT_OTHER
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
            if os.environ.get(RETRY_ENV) == "1":
                # retry 态不弹(S-① 补充裁定改动 2):MOTW 与 WebView2 双缺的用户
                # 会在重启前后连看两遍同一个框,仅记日志
                _write_startup_log("[%s] webview2 missing; prompt suppressed on retry\n"
                                   % datetime.now().isoformat())
            else:
                _msgbox(_WEBVIEW2_TEXT, 0x00010040)
        elif state == "unknown":
            _write_startup_log("[%s] webview2 check inconclusive; continuing\n"
                               % datetime.now().isoformat())
    except Exception:
        pass


def main():
    _warn_if_webview2_missing()   # 面②:检测 + 提示,绝不阻断
    try:                          # 面①:包住建窗与 start(故障实测崩在 start,§一 堆栈)
        create_window()
        # http_server=False:显式零端口(任务书 §八.5),file:// 下 ../vendor 相对引用可达
        webview.start(debug=False, http_server=False)  # B3 收口:交付形态,尺寸 HUD 除役(挂账 #4)
    except Exception as exc:      # D-1 宽:其他启动失败形态同样需要人类可读提示
        _handle_start_failure(exc)


if __name__ == "__main__":
    main()

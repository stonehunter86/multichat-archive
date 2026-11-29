// SPDX-FileCopyrightText: 2026 Hanbai Han
// SPDX-License-Identifier: GPL-3.0-or-later
/* i18n.js · UI 文案唯一真相源(多平台AI对话归档工具 / MultiChat Archive)
   ============================================================
   来源:《i18n-译文审定表》v1.2(62 key = 静态 41 + 模板 16 + error 5;error.internal
   计入静态)。审定表落码后冻结为历史——未来加词/改词只改本文件。
   v0.9 批A 增补(Stone 逐条审定 2026-07-11,《v0.9-批A-审定表增补清单-v1》):
   改值 7 key(导入/导出改名族 + attachmentMissing 死名连带 + brandLine en 去中文
   + about.desc en 乙案注解)/ 新增 scan.tip / about.slot 退役(§5.7 删空壳)。
   ★ slogan 不互译纪律:en slogan 全文以 lockup-mark-eng.svg 图形为唯一真相源
   与唯一显示点(无句点,不进本表、不在别处复写——防口径漂移);zh 副题维持
   「多平台AI对话归档工具」——中英各写,禁止互译回填。
   字节口径(Stone 裁决,零行为变更合同):zh 列 = 原码逐字节(半角标点照旧;仅
   新增串取审定表);en 列 = 审定表逐字节。「zh 标点全角化」另挂 v7 单立一轮。
   唯一结构转换项:about.desc 的 md 反引号按原意转 <code>(全表唯一 data-i18n-html 键)。
   规格(2b 任务书 v1.2 §7.1):
   - t(key, params):{name} 占位符模板;调用方禁止 t('a')+n+t('b') 式拼接(手拼必漏)。
   - t() 不做转义:参数由调用方 esc()。conv.createdFile 的 {link} 是 <a> 片段,
     tree.noMatch 的 {q} 是已 esc 的输入——t() 内部转义会把链接打成字面 HTML。
   - 缺 key 三级回退:当前语言缺 → zh + console.warn;zh 也缺 → error.* 前缀回
     error.internal(未知 code 兜底,§7.5),其余返回 key 名;缺 key 一律记
     window.__t_missing(验收钩子,断言其长度为 0;曾引 window.__demo_source 作先例,B3 已剥)。
   - 不进表(判死):SOURCE_LABEL / APP_NAME / APP_NAME_EN / Markdown /
     语言自称「中文」「English」/ md 导出层文案 / cli.py 中文串 / error_code 本身。
   原则:凡进入比较、拼接键、或落盘的字符串,一律不进 i18n;显示层需本地化另起显示 key。 */
(function(){
'use strict';

var I18N = {
  zh: {
    'gemini.not_exported': '回复未包含在导出数据中。',
    'gemini.no_visible_content': '导出提供了回复内容块，但没有可见正文。',
    'gemini.media_only': '回复仅含媒体或媒体引用；是否有本地原件见附件状态。',
    'gemini.unassigned': '发送者未确定的附件',
    'gemini.import': "导入 Gemini",
    'gemini.importScope': "选择已解压的 Takeout 根目录、Gemini Apps 目录或活动 JSON。同级附件会一并检查。一个账号页一次导入一份输入。",
    'gemini.pickFile': "选择活动文件",
    'gemini.activity': "Gemini 活动记录",
    'gemini.overview': "归档概况",
    'gemini.archivedActivities': '已归档活动',
    'gemini.details': "详细统计",
    'gemini.matched': "附件已匹配",
    'gemini.viewConversation': "查看对话",
    'gemini.conversationUnavailable': "该对话暂时无法打开。",
    'gemini.backToActivities': "返回 Gemini 活动记录",
    'gemini.account': "Gemini 账号",
    'gemini.noAccounts': "导入 Gemini 活动后可在这里查看。",
    'gemini.archiveFiles': "附件关系：已匹配 {resolved} · 缺失 {missing} · 多个候选 {ambiguous} · 格式无法匹配 {unsupported} · 待匹配 {unresolved}",
    'gemini.pending': "关联待定",
    'gemini.specialTitle': "特殊活动",
    'gemini.none': "暂无记录。",
    'gemini.rawIds': "原始会话 ID（{n}）",
    'gemini.relatedIds': "关联的原始会话 ID",
    'gemini.event.operation': "Gemini 历史操作",
    'gemini.event.communications': "Communications 查询",
    'gemini.event.unclassified': "类别未确定",
    'gemini.file.resolved': "有本地原件",
    'gemini.file.missing': "未找到本地原件",
    'gemini.file.ambiguous': "有多个匹配候选",
    'gemini.file.unsupported': "附件格式无法匹配",
    'gemini.file.unresolved': "原件待匹配",
    'gemini.diagnosticCounts': "Gemini 输入计数。每份输入分别统计后相加。HTML 回复和 HTML 块分别计数，无 HTML 回复的输入可能含媒体。",
    'gemini.exportEvents': 'Gemini 特殊活动证据 {n} 份',
    'error.geminiExtractZip': "请先解压 Takeout ZIP，再选择目录或活动 JSON。",
    'error.geminiMultipleInputs': "所选目录含多份 Gemini 活动 JSON，请直接选择要导入的文件。",
    'gemini.count.activity.activities': "活动",
    'gemini.count.activity.multi_id': "多 ID 活动",
    'gemini.count.activity.raw_ids': "原始会话 ID",
    'gemini.count.activity.operations': "操作",
    'gemini.count.activity.unclassified': "类别未确定",
    'gemini.count.activity.communications': "Communications 查询",
    'gemini.count.activity.html_blocks': "HTML 块",
    'gemini.count.activity.prompts': "用户输入",
    'gemini.count.activity.no_id': "无 ID 活动",
    'gemini.count.activity.html_replies': "HTML 回复",
    'gemini.count.activity.without_html': "无 HTML 回复的输入",
    'gemini.count.activity.pending': "待定活动",
    'gemini.count.activity.conversations': "常规会话",
    'gemini.count.files.references': "不同附件引用",
    'gemini.count.files.exact': "精确匹配",
    'gemini.count.files.special': "特殊匹配",
    'gemini.count.files.missing': "附件缺失",
    'gemini.count.files.ambiguous': "附件匹配歧义",
    'gemini.count.files.unsupported': "格式无法匹配",
    'gemini.count.files.orphan': "未关联实体",
    'gemini.count.files.unknown_format': "匹配后格式未知",
    'gemini.count.files.auxiliary_only': "仅辅助引用",
    'gemini.count.files.extension_mismatch': "扩展名与格式不一致",
    "vault.actions": "管理仓库 {name}",
    "vault.rename": "重命名仓库",
    "vault.move": "移动仓库",
    "vault.show": "在资源管理器中显示",
    "vault.remove": "从仓库列表中移除",
    "vault.removeNote": "只从列表中移除“{name}”。文件夹里的内容会全部保留。移除当前仓库后会返回选择界面。",
    "vault.moveNote": "选择新的父文件夹，沿用原文件夹名创建目标。完整校验后更新位置，原目录保留为恢复副本；库外MD不会搬动。当前：{path}",
    "vault.moveDone": "仓库已移动。原位置恢复副本保留：{path}。库外MD位置保持。",
    "error.vaultMoveInvalid": "移动目标无效，请选择不重叠且没有同名目录的位置。",
    "error.vaultMoveChanged": "移动时发现资料或副本发生变化。仓库列表仍指向原位置。",
    "error.vaultMoveRecovery": "已提交的移动需要检查，请核对新位置后重试。",
    "error.vaultMoved": "这是仓库移动前留下的副本，请打开移动后的新位置。",
    "error.vaultMoveCopy": "这是未提交的移动副本，已保留供检查，请继续原仓库。",
    "error.vaultFolderOpenFailed": "无法在资源管理器中显示仓库目录。",

    "vault.manage": "管理仓库…",
    "vault.count": "{count} 个仓库",
    "vault.none": "还没有仓库",
    "vault.new": "新建仓库",
    "vault.newDescription": "在指定文件夹创建一个新的仓库。",
    "vault.createShort": "创建",
    "vault.openLocal": "打开本地仓库",
    "vault.openDescription": "将一个本地文件夹作为仓库在 MultiChat Archive 中打开。",
    "vault.openShort": "打开",
    "vault.cancel": "取消",
    "vault.chooseLocation": "选择保存位置并创建",
    "error.vaultContextExpired": "仓库上下文已变化，请重新操作。",

    "vault.legacyWriter": "请先关闭正在使用这个仓库的旧版程序或命令行工具。用 1.5 或更新版本保存过的仓库，请勿再用 1.3.x 打开。旧版保存时可能丢失账号和项目目录。",
    "error.vaultCreateFailed": "未能完成创建，仓库列表保持原样。",
    "vault.startup": "请选择仓库。新建会在所选位置创建新文件夹；打开仅采用有效的已有仓库。",
    "vault.name": "新仓库名称",
    "vault.create": "创建新仓库",
    "vault.open": "打开已有仓库",
    "vault.retry": "重试",
    "vault.exit": "退出",
    "vault.recover": "重新选择仓库",
    "vault.recoverConfirm": "仓库列表读取失败。要备份原列表并清空列表，再重新选择仓库吗？仓库里的文件会全部保留。",
    "vault.createdKept": "创建目录已保留，请检查其内容后处理：{path}",
    "vault.preserved": "原仓库列表已另存备份（{path}）。请创建或打开仓库。",
    "error.vaultInvalid": "仓库不可用。请检查所选目录、主库格式或名称。",
    "error.vaultRegistryInvalid": "无法读取仓库列表。可以重试，或重新选择仓库。",
    "error.vaultLegacyInvalid": "旧配置或设置无法采用，原件已保留。请检查后重试，或手动打开仓库。",
    "error.vaultBusy": "另一个窗口或正在进行的操作占用了仓库或仓库列表。请关闭相关窗口或等操作结束后重试。",
    "error.vaultRequired": "请先创建或打开仓库。",
    "error.vaultChangeUnavailable": "当前步骤暂不提供运行中切换仓库，请重新启动后选择。",

    'settings.operations': '操作记录',
    'operations.note': '这里记录导入、导出等操作的结果。记录按月保存在当前仓库里，不包含对话内容。',
    'operations.month': '时间',
    'operations.filter': '结果',
    'operations.all': '全部',
    'operations.completed': '只看成功和失败',
    'operations.noCompleted': '本月没有成功或失败的记录。',
    "operations.title": "操作记录 · {month}",
    "operations.details": "原始记录 · {zone}",
    "operations.action.import": "导入",
    "operations.action.export": "MD导出",
    "operations.action.project_export": "项目MD导出",
    "operations.action.create_group": "新建或恢复分组",
    "operations.action.rename_group": "分组改名",
    "operations.action.hide_group": "移除分组显示",
    "operations.action.rename_account": "账号改名",
    "operations.action.hide_account": "移除账号显示",
    "operations.action.reorder_accounts": "账号排序",
    "operations.action.catalog": "目录管理",
    "operations.outcome.success": "成功",
    "operations.outcome.failed": "失败",
    "operations.outcome.cancelled": "取消",
    'operations.refresh': '刷新',
    'operations.open': '打开记录目录',
    'operations.readonly': '只读MD操作记录',
    'operations.loading': '正在读取操作记录…',
    'operations.empty': '尚无操作记录。完成导入、导出或侧栏管理后会从本月开始记录。',
    'operations.opened': '已打开操作记录目录。',
    'operations.warning': '操作结果已返回，但操作记录未能保存（{error}）。已完成的操作无需重做。',
    'error.operationLogUnavailable': '无法读取操作记录，请检查记录目录后刷新。',
    'error.operationFolderOpenFailed': '无法打开操作记录目录。',

    /* ---- 静态(审定表 §一) ---- */
    'nav.home': '首页',
    'search.placeholder': '搜索对话',
    'search.hitCount': '命中 {n} 篇',
    'search.filterAll': '全部',
    'search.filterPlatform': '按平台筛选搜索结果',
    'search.refreshWarning': '资料已导入，但搜索结果刷新失败，请重新输入关键词重试。',
    'search.matches': '对话内匹配',
    'search.position': '匹配 {current} / {total}',
    'search.previous': '上一处',
    'search.next': '下一处',
    'search.summary': '命中的对话摘要',
    'search.noMatch': '当前对话中没有可定位的匹配。',
    'search.rawOnly': '关键词出现在原始内容里，当前页面没有可以跳转的位置。',
    'side.collapse': '收起侧栏',
    'side.expand': '展开侧栏',
    'fold.collapseAll': '全部折叠',
    'fold.expandAll': '全部展开',
    'sort.desc': '倒序',
    'sort.asc': '正序',
    'locator.title': '按时间定位',
    'app.connecting': '正在连接后端…',
    'common.loading': '加载中…',
    'common.noBackend': '后端无响应',
    'common.cancelled': '已取消,未做任何更改',
    'common.dismiss': '关闭本条消息',
    'tree.unknownTime': '未知时间',
    'conv.thinking': '💭 思考过程',
    'conv.copyMarkdown': '复制全文',
    'conv.copied': '已复制本篇对话 Markdown',
    'conv.copyFailed': '未能复制到剪贴板',
    'conv.exportSingle': '导出本篇',
    'conv.imageNotLoaded': '[图片未自动加载：{name}]',
    'conv.writingSubject': '主题：',
    'attach.back': '← 返回对话',
    'attach.kindText': '文本',
    'attach.kindImage': '图片',
    'scan.button': '导入文件',
    'scan.running': '导入中…',
    'scan.refreshWarning': '资料已导入，但{parts}刷新失败，无需重新导入。',
    'scan.refreshList': '对话列表',
    'scan.refreshCatalog': '项目资料与记忆',
    'scan.refreshSearch': '搜索结果',
    'scan.refreshSidebar': '侧栏显示',
    'scan.refreshView': '界面',
    'scan.refreshSeparator': '、',
    'scan.refreshRetry': '重新加载界面',
    'scan.refreshing': '正在重新加载…',
    'scan.tip': '选择备份文件夹,自动扫描合并导入',
    'export.button': '导出文件',
    'export.running': '导出中…',
    /* v0.9 批D 导出粒度(清单 v3;甲案胶囊选择流,bySource 两 key 已随功能剥净) */
    'export.tip': '导出{scope}为 md 文件,请选择保存位置',
    'export.pickTip': '选择导出范围并导出为 md 文件',
    'export.rangeLabel': '导出范围:',
    'export.rangeAll': '全部',
    'export.start': '开始导出',
    'export.cancelSel': '取消',
    'export.scopeAll': '全部资料',
    'export.previewLoading': '正在核对导出内容…',
    'export.previewScope': '本次：{scope}',
    'export.previewSelected': '勾选对话（{platforms}个平台 · {accounts}个账号）',
    'export.previewItems': '对话{conversations}篇 · 项目{projects}个 · 文档{documents}份 · 记忆{memories}条',
    'export.previewAttachments': '附件说明{notes}篇 · 附件原件{attachments}个',
    'error.exportPreviewChanged': '资料已变化，请核对更新后的数量，再次点击导出。',
    'export.scopeYear': '{label} · {year} 年',
    'export.scopeMonth': '{label} · {ym}',
    'about.title': '关于',
    'about.desc': '浏览、搜索及本地导入导出离线运行；仅主动启动自动下载时联网获取 Claude 备份。数据 <code>library/data.json</code>；内部附件 <code>library/attachments/</code>；独立导出批次建议放在 <code>exports/</code>。导出按平台、月份分组，可在 Obsidian 中按名称升序排列对话与附件说明。时间显示随系统时区；年月分组与导出目录按 UTC。',
    'settings.general': '通用',
    'settings.other': '其他',
    'settings.appearance': '外观',
    'settings.memories': '记忆',
    'settings.platform': '平台',
    'project.title': '跨库筛选导出',
    'error.exportSelectionMissing': '部分已选对话已不存在，请重新搜索并选择。',
    'project.export': '导出勾选对话',
    'project.exporting': '正在导出…',
    'project.readQuery': '跨库筛选：{q}',
    'project.missing': '此对话已不在归档中，请重新搜索。',
    'project.busy': '当前正在导入或导出，请稍后再试。',

    'project.placeholder': '搜索全部平台与账号的对话',
    'project.clear': '清空搜索和选择',
    'project.sort': '结果排序',
    'project.timeDesc': '时间：从新到旧，点击切换',
    'project.timeAsc': '时间：从旧到新，点击切换',
    'project.hitsDesc': '命中次数：从多到少，点击切换',
    'project.hitsAsc': '命中次数：从少到多，点击切换',

    'project.time': '时间',
    'project.byHits': '命中次数',
    'project.loading': '正在搜索…',
    'project.results': '找到 {n} 篇对话',
    'project.hits': '命中 {n} 次',
    'project.selected': '已选 {n} 篇',
    'project.outside': '其中 {n} 篇不在当前结果中',
    'project.choose': '选择对话：{name}',
    'project.selectAll': '全选当前结果',
    'project.deselect': '取消选择',
    'project.untitled': '未命名对话',
    'project.failed': '搜索失败，按回车重试：{error}',

    'catalog.internalSources': '记忆标记与头部信息',
    'catalog.showSources': '显示标记',
    'catalog.hideSources': '隐藏标记',
    'settings.title': '设置',
    'settings.theme': '配色',
    'settings.fontsize': '字号',
    'settings.language': '语言',
    'theme.warm': '暖纸',
    'theme.coolgray': '冷灰',
    'theme.celadon': '青瓷',
    'theme.almond': '杏仁',
    'theme.mistblue': '雾霭灰蓝',
    'theme.mauve': '藕荷灰',
    'fontsize.small': '小',
    'fontsize.medium': '中',
    'fontsize.large': '大',
    'help.title': '版本信息',
    'vault.tooltipFallback': '数据文件夹',
    /* ---- 模板(审定表 §二) ---- */
    'tree.emptyLib': '库为空,点「{button}」',
    'tree.noConversations': '暂无对话',
    'tree.emptyScope': '当前范围暂无对话',
    'tree.noMatch': '没有匹配「{q}」的对话',
    'home.emptyGuide': '点下方「{button}」导入你的第一批对话',
    'home.materialsGuide': '已导入项目资料或记忆，暂无对话',
    'conv.updatedAt': '· 更新于 {date}',
    'conv.createdFile': '📎 生成文件:{link}{desc}',
    'conv.attachment': '[附件: {name}]',
    'attach.openedExternal': '已用系统默认程序打开:{name}',
    'attach.meta': '附件 · {kind}',
    'about.brandLine': '{nameZh}({nameEn})',
    'about.version': '版本:{version}',
    'settings.saveFailed': '设置保存失败:{error}',
    'scan.failed': '{error}',
    'sidebar.create': '新建平台分组',
    'sidebar.summary': '摘要',
    'sidebar.summaryTitle': '{name} 摘要',
    'sidebar.summaryCounts': '账号{accounts}个 · 对话{conversations}篇',
    'sidebar.summaryMaterials': '项目{projects}个 · 文档{documents}份 · 记忆{memories}条',
    'sidebar.rename': '重命名',
    'sidebar.remove': '移除',
    'sidebar.displayName': '显示名称',
    'sidebar.cancel': '取消',
    'sidebar.save': '保存',
    'sidebar.confirm': '确认移除',
    'sidebar.unavailable': '侧栏显示配置读取失败，请重新加载侧栏后重试。',
    'sidebar.loadFailed': '侧栏显示配置读取失败',
    'sidebar.loadKept': '原配置与资料保留，侧栏暂时无法显示。',
    'sidebar.reload': '重新加载侧栏',
    'sidebar.reason': '查看原因',
    'sidebar.importFromHome': '请从首页“导入文件”选择备份。',
    'sidebar.confirmGroup': '仅从左侧栏移除此平台分组及其账号显示，不删除归档数据、附件或已导出的文件。已导出文件如需删除，请前往保存位置手动删除。',
    'sidebar.confirmAccount': '仅从左侧栏移除此账号显示，不删除归档数据、附件或已导出的文件。已导出文件如需删除，请前往保存位置手动删除。',
    'import.title': '导入 {platform} 账号',
    'sidebar.dragAccount': '拖动可调整同平台账号顺序',
    'sidebar.openExports': '查看备份导出位置',
    'export.noHistory': '尚无MD导出位置。导入对话不会自动生成MD，请先导出；早期导出位置不会自动补记。',
    'export.openThis': '打开本次目录',
    'export.path': '导出路径（点击后可复制）',
    'error.exportResultUnavailable': '本次目录入口已失效，请从侧栏查看备份导出位置，或使用导出成功时显示的路径。',
    'export.locationsTitle': '选择MD导出位置',
    'export.locationsHint': '按最近导出顺序排列。共享目录含其他账号或平台的文件。',
    'export.kindArchive': '分层导出',
    'export.kindProject': '导出勾选对话',
    'export.shared': '共享目录：含其他账号或平台的文件',
    'export.opened': '已打开MD导出目录：{path}',
    'export.openedShared': '已打开共享MD导出目录（含其他账号或平台）：{path}',
    'export.historyWarning': 'MD已导出，但目录记录保存失败：{error}。请使用上方实际路径，无需重复导出。',
    'error.exportLocationMissing': '此MD导出位置已失效或不属于当前范围，请检查文件夹是否被移动或删除。',
    'error.exportHistoryUnavailable': '无法读取MD导出目录记录：{detail}',
    'error.exportFolderOpenFailed': '无法打开MD导出目录：{detail}',
    'import.back': '← 返回',
    'import.hint': '先选择资料要存入的账号，再选择该账号的官方备份。已有账号会补充、更新并去重；新账号仅在导入成功后保存。',
    'import.accountOption': '{name}（{detail}）',
    'import.conversationCount': '{n}篇对话',
    'import.emptyAccount': '空账号',
    'import.hiddenAccount': '已从侧栏隐藏',
    'import.target': '导入目标',
    'import.new': '新建账号',
    'import.existing': '导入已有账号',
    'import.choose': '请选择目标账号',
    'import.pick': '选择备份导入',
    'import.nameRequired': '请填写账号名称。',
    'import.accountExists': '账号名称“{name}”已存在。是否导入到以下已有账号？',
    'import.confirmExisting': '确认导入此账号',
    'import.batchTitle': '确认各备份的导入账号',
    'import.batchHint': '请为每份备份选择目标。同名或相似内容不会自动归入账号。',
    'import.legacy': '未标记旧资料（不指定账号）',
    'import.commit': '确认目标并导入',
    'import.chooseAll': '请为每份备份选择目标账号。',
    'import.shared': '同一平台的多份备份选择了同名新账号。确认后将共用一个新账号。',
    'import.confirmShared': '确认共用账号并导入',
    'error.importPlatformMismatch': '所选备份与当前平台不一致，请选择对应平台的备份。',
    'scan.result': '合并完成:新增 {added} / 更新 {updated} / 跳过 {skipped} · 库共 {total} 篇',
    'scan.attachments': '写入附件：{n} 个',
    'scan.changelogWarning': '归档已保存，合并日志写入失败：{error}。本次导入已完成，无需重新导入。',
    'grok.missingFile': '原件未包含在备份中',
    'grok.references': '搜索引用',
    'grok.assets': 'Grok 附件：已关联 {recovered} / 缺失 {missing} / 未关联另存 {unlinked}',
    'scan.source': '读取目录：{path}',
    'scan.manifestChecked': '清单：声明文件齐全，对话分片已全部读取',
    'scan.manifestUnchecked': '清单：无清单，未核对文件完整性',
    'scan.files': '对话文件：{files}',
    'scan.skippedFiles': '未作为对话读取：{files}',
    'scan.ignored': '已知可忽略块（已丢弃）：{blocks}',
    'backup.title': 'Claude 备份文件待补齐',
    'backup.intro': '识别到新版下载清单。请选择本次处理的一份清单，其余批次稍后导入。',
    'backup.manifest': '下载清单',
    'backup.folder': '本批备份保存位置',
    'backup.change': '更改位置',
    'backup.copyFolder': '复制保存位置',
    'backup.openFolder': '打开文件夹',
    'backup.method': '下载方式',
    'backup.manual': '手动下载（默认）',
    'backup.auto': '自动下载',
    'backup.manualHelp': '复制链接，在浏览器中下载未完成的压缩包。保留原文件名，放入上方目录，点击“刷新状态”；文件齐全后点击“开始导入”。一次性链接若已失效，需要重新获取官方导出。',
    'backup.autoHelp': '点击后逐个下载，复用已完成文件。失败即暂停，不自动重试；文件齐全后点击“开始导入”。',
    'backup.file': '压缩包',
    'backup.status': '本地状态',
    'backup.link': '下载链接',
    'backup.copy': '复制链接',
    'backup.noLink': '无可用链接，请重新获取官方导出',
    'backup.close': '关闭备份窗口',
    'backup.stop': '停止下载',
    'backup.start': '开始自动下载',
    'backup.refresh': '刷新状态',
    'backup.import': '开始导入',
    'backup.filesCount': '清单共 {total} 个文件，已就绪 {ready} 个',
    'backup.copied': '已复制',
    'backup.copyFallback': '无法自动复制，已选中文字，请按 Ctrl+C。',
    'backup.progress': '正在下载：{file}，已接收 {bytes} 字节',
    'backup.complete': '压缩包已齐全且检查通过，请点击“开始导入”。',
    'backup.incomplete': '文件尚未齐全或未通过检查，请补齐后刷新状态。',
    'backup.deferred': '已关闭本次备份窗口，现有文件保留；可再次选择该目录导入。',
    'backup.state.ready': '已完成并检查通过',
    'backup.state.missing': '未下载',
    'backup.state.invalid': '文件损坏或不是 ZIP',
    'backup.state.partial': '存在未完成文件',
    'backup.state.attempted': '已尝试，请手动补齐',
    'backup.issue.invalidUrl': '下载链接格式不支持，请重新获取清单或手动下载。',
    'backup.issue.invalidManifest': '清单文件或下载链接重复，自动下载已停止，请检查清单或手动补齐。',
    'backup.issue.unsupportedHost': '此下载域名暂不支持自动下载，请使用手动下载。',
    'backup.issue.redirectBlocked': '下载跳转不受支持，已暂停，请手动下载。',
    'backup.issue.pathBlocked': '文件路径不安全，操作已停止，请选择新的备份目录。',
    'backup.issue.stateInvalid': '下载尝试记录无法读取，已停止自动下载，请手动补齐。',
    'backup.issue.busy': '正在处理下载，请等待或先停止下载。',
    'backup.issue.invalidFolder': '保存目录不可用，请重新选择。',
    'backup.issue.manifestConflict': '目标目录有不同的同名清单，请选择独立批次目录。',
    'backup.issue.manualRequired': '存在失败、未完成或损坏文件，自动下载已停止，请手动补齐。',
    'backup.issue.manifestChanged': '清单在操作期间发生变化，请重新选择备份目录。',
    'backup.issue.cancelled': '下载已停止，已保存文件保留，请手动补齐后继续导入。',
    'backup.issue.requestFailed': '下载失败，队列已暂停且不会自动重试。请复制链接尝试手动下载；链接失效时重新获取导出。',
    'backup.issue.incompleteResponse': '下载未接收完整，队列已暂停，请手动补齐。',
    'backup.issue.invalidZip': '下载结果不是完整有效的 ZIP，队列已暂停，请手动补齐。',
    'backup.issue.saveFailed': '无法保存下载文件，已暂停，请检查位置并手动补齐。',
    'backup.issue.invalidSelection': '清单选择已失效，请关闭窗口后重新导入。',
    'backup.issue.localError': '无法完成此操作，请检查本地文件和保存位置。',
    'export.failed': '{error}',
    'export.result': '导出完成：对话 {conversations} 篇 · 附件说明 {notes} 篇 · 附件原件 {attachments} 个 → {path}',
    'export.materialResult': '导出完成：对话 {conversations} 篇 · 项目 {projects} 个 · 文档 {documents} 份 · 记忆 {memories} 条 · 附件说明 {notes} 篇 · 附件原件 {attachments} 个 → {path}',
    'vault.tooltip': '数据文件夹:{name}',
    /* ---- error(审定表 §二·补;code 与 key 后缀一一对应,零变换) ---- */
    'error.noSourceDir': '所选目录及其下两层目录中没有对话 JSON、ZIP 或导出清单: {detail}',
    'error.invalidBackup': '备份校验失败，未写入归档：{detail}',
    'error.downloadBusy': '备份下载尚未停止，请先在备份窗口停止下载。',
    'error.exportDirExhausted': '无法在所选目录创建导出子目录(md 至 md-99 均被占用): {detail}',
    'error.linkBlocked': '已拦截非 http/https 链接(离线档案馆不跟随此类链接)',
    'error.unknownBlocks': '发现未知 content 块类型,未写任何文件: {detail}',
    'error.emptyLibrary': 'library/data.json 为空,请先点「{button}」',
    'error.attachmentEscape': '路径越界,拒绝打开',
    'error.attachmentBlockedExecutable': '安全拦截：出于安全考虑，禁止直接运行可执行或脚本类附件。如需查看，请在「设置 → 存储管理」中打开附件文件夹。',
    // D1b-1:硬编码按钮名(不带 {button};app.js ERROR_BUTTON 的 attachmentMissing 映射成死映射,
    // 备案见《D1b-1-前置取证 v1》G6)。scan.button 改名时此串须同步(v0.9 批A 已兑现一次)。
    'error.attachmentMissing': '找不到本地附件原件（可能已被外部移动/删除，或尚未导入含原件的备份）',
    'error.exportScopeEmpty': '所选范围内没有对话',
    'error.internal': '发生意外错误'
  },
  en: {
    'gemini.not_exported': 'The reply was not included in the export.',
    'gemini.no_visible_content': 'Reply blocks were exported without visible text.',
    'gemini.media_only': 'The reply contains media or media references only; see attachment status for originals.',
    'gemini.unassigned': 'Attachments with unconfirmed sender',
    'gemini.import': "Import Gemini",
    'gemini.importScope': "Select an extracted Takeout folder, a Gemini Apps folder, or an activity JSON file. Adjacent attachments are checked. The account page imports one input at a time.",
    'gemini.pickFile': "Choose activity file",
    'gemini.activity': "Gemini activities",
    'gemini.overview': "Archive overview",
    'gemini.archivedActivities': 'Archived activities',
    'gemini.details': "Detailed statistics",
    'gemini.matched': "Matched files",
    'gemini.viewConversation': "View conversation",
    'gemini.conversationUnavailable': "This conversation is unavailable.",
    'gemini.backToActivities': "Back to Gemini activities",
    'gemini.account': "Gemini account",
    'gemini.noAccounts': "Import Gemini activities to view them here.",
    'gemini.archiveFiles': "Attachment relationships: matched {resolved} · missing {missing} · ambiguous {ambiguous} · unsupported {unsupported} · unresolved {unresolved}",
    'gemini.pending': "Pending associations",
    'gemini.specialTitle': "Special activities",
    'gemini.none': "No records.",
    'gemini.rawIds': "Original conversation IDs ({n})",
    'gemini.relatedIds': "Related original conversation IDs",
    'gemini.event.operation': "Gemini historical actions",
    'gemini.event.communications': "Communications query",
    'gemini.event.unclassified': "Unclassified",
    'gemini.file.resolved': "Local original available",
    'gemini.file.missing': "Local original missing",
    'gemini.file.ambiguous': "Multiple matching candidates",
    'gemini.file.unsupported': "Attachment format could not be matched",
    'gemini.file.unresolved': "Original pending match",
    'gemini.diagnosticCounts': "Gemini input counts are computed per input and added. HTML replies and blocks are counted separately. Inputs without HTML replies may include media.",
    'gemini.exportEvents': 'Gemini special activity records: {n}',
    'error.geminiExtractZip': "Extract the Takeout ZIP, then select a folder or activity JSON file.",
    'error.geminiMultipleInputs': "The folder contains more than one Gemini activity JSON file. Choose the file to import directly.",
    'gemini.count.activity.activities': "Activities",
    'gemini.count.activity.multi_id': "Multi-ID activities",
    'gemini.count.activity.raw_ids': "Original conversation IDs",
    'gemini.count.activity.operations': "Operations",
    'gemini.count.activity.unclassified': "Unclassified",
    'gemini.count.activity.communications': "Communications queries",
    'gemini.count.activity.html_blocks': "HTML blocks",
    'gemini.count.activity.prompts': "Prompts",
    'gemini.count.activity.no_id': "Activities without IDs",
    'gemini.count.activity.html_replies': "HTML replies",
    'gemini.count.activity.without_html': "Prompts without HTML replies",
    'gemini.count.activity.pending': "Pending activities",
    'gemini.count.activity.conversations': "Regular conversations",
    'gemini.count.files.references': "Distinct file references",
    'gemini.count.files.exact': "Exact matches",
    'gemini.count.files.special': "Special matches",
    'gemini.count.files.missing': "Missing files",
    'gemini.count.files.ambiguous': "Ambiguous matches",
    'gemini.count.files.unsupported': "Unsupported matches",
    'gemini.count.files.orphan': "Unlinked files",
    'gemini.count.files.unknown_format': "Matched unknown formats",
    'gemini.count.files.auxiliary_only': "Auxiliary-only references",
    'gemini.count.files.extension_mismatch': "Extension and format mismatches",
    "vault.actions": "Manage vault {name}",
    "vault.rename": "Rename vault",
    "vault.move": "Move vault",
    "vault.show": "Show in File Explorer",
    "vault.remove": "Remove from vault list",
    "vault.removeNote": "Remove “{name}” from the list and keep all files in its folder. Removing the current vault returns you to vault selection.",
    "vault.moveNote": "Choose a new parent folder. The folder name stays the same. The verified copy becomes active and the original remains as a recovery copy. External Markdown stays in place. Current: {path}",
    "vault.moveDone": "Vault moved. Original recovery copy retained: {path}. External Markdown remains in place.",
    "error.vaultMoveInvalid": "Invalid move target. Choose a non-overlapping location without an existing folder of this name.",
    "error.vaultMoveChanged": "Files changed during the move. The vault list still points to the original location.",
    "error.vaultMoveRecovery": "A committed move needs inspection. Check the new location and retry.",
    "error.vaultMoved": "This is the copy kept before moving the vault. Open the vault in its new location.",
    "error.vaultMoveCopy": "This is an uncommitted move copy retained for inspection. Continue using the original vault.",
    "error.vaultFolderOpenFailed": "Could not show the vault folder in File Explorer.",

    "vault.manage": "Manage vaults…",
    "vault.count": "{count} vaults",
    "vault.none": "No vaults yet",
    "vault.new": "Create a new vault",
    "vault.newDescription": "Create a new vault in the selected folder.",
    "vault.createShort": "Create",
    "vault.openLocal": "Open a local vault",
    "vault.openDescription": "Open a local folder as a vault in MultiChat Archive.",
    "vault.openShort": "Open",
    "vault.cancel": "Cancel",
    "vault.chooseLocation": "Choose a location and create",
    "error.vaultContextExpired": "The vault context changed. Please try again.",

    "vault.legacyWriter": "Close any older version or command-line tool using this vault first. If version 1.5 or later has saved to a vault, do not open it in 1.3.x. Saving in 1.3.x can remove the account and project catalog.",
    "error.vaultCreateFailed": "The vault could not be created. The vault list stayed the same.",
    "vault.startup": "Choose a vault. Create makes a new folder at the selected location; Open validates an existing vault.",
    "vault.name": "New vault name",
    "vault.create": "Create a vault",
    "vault.open": "Open an existing vault",
    "vault.retry": "Retry",
    "vault.exit": "Exit",
    "vault.recover": "Choose a vault again",
    "vault.recoverConfirm": "The vault list could not be read. Back up and clear the list, then choose a vault again? All files in your vaults are kept.",
    "vault.createdKept": "The created folder was retained; check its contents before reopening: {path}",
    "vault.preserved": "The original vault list was backed up to {path}. Create or open a vault.",
    "error.vaultInvalid": "Vault unavailable. Check the selected folder, archive format or name.",
    "error.vaultRegistryInvalid": "The vault list could not be read. Retry or choose a vault again.",
    "error.vaultLegacyInvalid": "Legacy configuration or settings could not be adopted. The original was retained. Retry after checking it, or open a vault manually.",
    "error.vaultBusy": "Another window or an operation is using the vault or vault list. Close that window or wait for the operation to finish, then retry.",
    "error.vaultRequired": "Create or open a vault first.",
    "error.vaultChangeUnavailable": "Switching an active vault is not available in this step. Restart to choose a vault.",

    'settings.operations': 'Operation records',
    'operations.note': 'See the results of imports, exports, and other operations. Records are saved monthly in this vault and omit conversation content.',
    'operations.month': 'Time',
    'operations.filter': 'Result',
    'operations.all': 'All',
    'operations.completed': 'Successes and failures only',
    'operations.noCompleted': 'No successful or failed operations this month.',
    "operations.title": "Operation records · {month}",
    "operations.details": "Original record · {zone}",
    "operations.action.import": "Import",
    "operations.action.export": "Markdown export",
    "operations.action.project_export": "Project Markdown export",
    "operations.action.create_group": "Create or restore group",
    "operations.action.rename_group": "Rename group",
    "operations.action.hide_group": "Hide group",
    "operations.action.rename_account": "Rename account",
    "operations.action.hide_account": "Hide account",
    "operations.action.reorder_accounts": "Reorder accounts",
    "operations.action.catalog": "Catalog management",
    "operations.outcome.success": "Success",
    "operations.outcome.failed": "Failed",
    "operations.outcome.cancelled": "Cancelled",
    'operations.refresh': 'Refresh',
    'operations.open': 'Open records folder',
    'operations.readonly': 'Read-only Markdown operation records',
    'operations.loading': 'Loading operation records…',
    'operations.empty': 'No operation records yet. Imports, exports and sidebar management will start recording in the current month.',
    'operations.opened': 'Operation records folder opened.',
    'operations.warning': 'The operation result is final, but its record could not be saved ({error}). Do not repeat an operation that completed.',
    'error.operationLogUnavailable': 'Cannot read operation records. Check the records folder and refresh.',
    'error.operationFolderOpenFailed': 'Cannot open the operation records folder.',

    /* ---- static ---- */
    'nav.home': 'Home',
    'search.placeholder': 'Search conversations',
    'search.hitCount': '{n} matches',
    'search.filterAll': 'All',
    'search.filterPlatform': 'Filter search results by platform',
    'search.refreshWarning': 'The import succeeded, but search results could not be refreshed. Re-enter the keyword to retry.',
    'search.matches': 'Matches in this conversation',
    'search.position': 'Match {current} / {total}',
    'search.previous': 'Previous',
    'search.next': 'Next',
    'search.summary': 'Matching conversation summary',
    'search.noMatch': 'No matching text to locate in this conversation.',
    'search.rawOnly': 'The keyword appears in the original content, but there is no match to jump to on this page.',
    'side.collapse': 'Collapse sidebar',
    'side.expand': 'Expand sidebar',
    'fold.collapseAll': 'Collapse all',
    'fold.expandAll': 'Expand all',
    'sort.desc': 'Newest first',
    'sort.asc': 'Oldest first',
    'locator.title': 'Browse by date',
    'app.connecting': 'Connecting to backend…',
    'common.loading': 'Loading…',
    'common.noBackend': 'Backend not responding',
    'common.cancelled': 'Cancelled — nothing was changed',
    'common.dismiss': 'Dismiss this message',
    'tree.unknownTime': 'Unknown date',
    'conv.thinking': '💭 Thinking',
    'conv.copyMarkdown': 'Copy Markdown',
    'conv.copied': 'Conversation Markdown copied',
    'conv.copyFailed': 'Could not copy to clipboard',
    'conv.exportSingle': 'Export Markdown',
    'conv.imageNotLoaded': '[Image not loaded automatically: {name}]',
    'conv.writingSubject': 'Subject: ',
    'attach.back': '← Back to conversation',
    'attach.kindText': 'Text',
    'attach.kindImage': 'Image',
    'scan.button': 'Import Files',
    'scan.running': 'Importing…',
    'scan.refreshWarning': 'The import succeeded, but {parts} could not be refreshed. No need to import again.',
    'scan.refreshList': 'the conversation list',
    'scan.refreshCatalog': 'project materials and memories',
    'scan.refreshSearch': 'search results',
    'scan.refreshSidebar': 'sidebar display',
    'scan.refreshView': 'the display',
    'scan.refreshSeparator': ', ',
    'scan.refreshRetry': 'Reload display',
    'scan.refreshing': 'Reloading…',
    'scan.tip': 'Choose a backup folder — scans and imports automatically',
    'export.button': 'Export Files',
    'export.running': 'Exporting…',
    /* v0.9 batch D export granularity (pill range selector) */
    'export.tip': 'Export {scope} as Markdown — choose where to save',
    'export.pickTip': 'Choose what to export as Markdown',
    'export.rangeLabel': 'Export range:',
    'export.rangeAll': 'All',
    'export.start': 'Export',
    'export.cancelSel': 'Cancel',
    'export.scopeAll': 'all data',
    'export.previewLoading': 'Checking export contents…',
    'export.previewScope': 'This export: {scope}',
    'export.previewSelected': 'Selected conversations ({platforms} platforms · {accounts} accounts)',
    'export.previewItems': 'Conversations: {conversations} · Projects: {projects} · Documents: {documents} · Memories: {memories}',
    'export.previewAttachments': 'Attachment notes: {notes} · Original files: {attachments}',
    'error.exportPreviewChanged': 'Data has changed. Review the updated counts, then export again.',
    'export.scopeYear': '{label} · {year}',
    'export.scopeMonth': '{label} · {ym}',
    'about.title': 'About',
    'about.desc': 'Browsing, search and local imports/exports work offline. Only explicitly starting automatic downloads connects to retrieve Claude backups. Data: <code>library/data.json</code>. Internal attachments: <code>library/attachments/</code>. Independent export batches can be kept under <code>exports/</code>, grouped by platform/month; sort files by name ascending in Obsidian. Times follow your system time zone; year/month grouping and export folders use UTC.',
    'settings.general': 'General',
    'settings.other': 'Other',
    'settings.appearance': 'Appearance',
    'settings.memories': 'Memories',
    'settings.platform': 'Platform',
    'project.title': 'Search & Export',
    'error.exportSelectionMissing': 'Some selected conversations no longer exist. Search and select again.',
    'project.export': 'Export selected conversations',
    'project.exporting': 'Exporting…',
    'project.readQuery': 'Search & Export: {q}',
    'project.missing': 'This conversation is no longer in the archive. Search again.',
    'project.busy': 'An import or export is in progress. Please try again shortly.',

    'project.placeholder': 'Search conversations across all platforms and accounts',
    'project.clear': 'Clear search and selection',
    'project.sort': 'Result order',
    'project.timeDesc': 'Time: newest first; click to reverse',
    'project.timeAsc': 'Time: oldest first; click to reverse',
    'project.hitsDesc': 'Matches: most first; click to reverse',
    'project.hitsAsc': 'Matches: fewest first; click to reverse',

    'project.time': 'Time',
    'project.byHits': 'Matches',
    'project.loading': 'Searching…',
    'project.results': '{n} conversations found',
    'project.hits': '{n} matches',
    'project.selected': '{n} selected',
    'project.outside': '{n} outside current results',
    'project.choose': 'Select conversation: {name}',
    'project.selectAll': 'Select all results',
    'project.deselect': 'Deselect all',
    'project.untitled': 'Untitled conversation',
    'project.failed': 'Search failed. Press Enter to retry: {error}',

    'catalog.internalSources': 'Memory markers and metadata',
    'catalog.showSources': 'Show markers',
    'catalog.hideSources': 'Hide markers',
    'settings.title': 'Settings',
    'settings.theme': 'Theme',
    'settings.fontsize': 'Font size',
    'settings.language': 'Language',
    'theme.warm': 'Warm Paper',
    'theme.coolgray': 'Cool Gray',
    'theme.celadon': 'Celadon',
    'theme.almond': 'Almond',
    'theme.mistblue': 'Mist Blue',
    'theme.mauve': 'Mauve',
    'fontsize.small': 'Small',
    'fontsize.medium': 'Medium',
    'fontsize.large': 'Large',
    'help.title': 'About',
    'vault.tooltipFallback': 'Data folder',
    /* ---- templates ---- */
    'tree.emptyLib': 'Library is empty — click "{button}"',
    'tree.noConversations': 'No conversations yet',
    'tree.emptyScope': 'No conversations in the current view',
    'tree.noMatch': 'No conversations matching "{q}"',
    'home.emptyGuide': 'Click "{button}" below to import your first conversations',
    'home.materialsGuide': 'Project materials or memories are available; no conversations yet.',
    'conv.updatedAt': '· Updated {date}',
    'conv.createdFile': '📎 Created file: {link}{desc}',
    'conv.attachment': '[Attachment: {name}]',
    'attach.openedExternal': 'Opened with default app: {name}',
    'attach.meta': 'Attachment · {kind}',
    'about.brandLine': '{nameEn}',   // v0.9 批A A-2:英文版去括号中文名(zh 版保留双名不动)
    'about.version': 'Version {version}',
    'settings.saveFailed': 'Failed to save settings: {error}',
    'scan.failed': '{error}',
    'sidebar.create': 'New platform group',
    'sidebar.summary': 'Summary',
    'sidebar.summaryTitle': '{name} summary',
    'sidebar.summaryCounts': 'Accounts: {accounts} · Conversations: {conversations}',
    'sidebar.summaryMaterials': 'Projects: {projects} · Documents: {documents} · Memories: {memories}',
    'sidebar.rename': 'Rename',
    'sidebar.remove': 'Remove',
    'sidebar.displayName': 'Display name',
    'sidebar.cancel': 'Cancel',
    'sidebar.save': 'Save',
    'sidebar.confirm': 'Confirm removal',
    'sidebar.unavailable': 'Sidebar display settings could not be read. Reload the sidebar and try again.',
    'sidebar.loadFailed': 'Sidebar display settings could not be read',
    'sidebar.loadKept': 'Settings and archive data are kept. The sidebar is temporarily unavailable.',
    'sidebar.reload': 'Reload sidebar',
    'sidebar.reason': 'Show reason',
    'sidebar.importFromHome': 'Choose a backup with Import files on the home page.',
    'sidebar.confirmGroup': 'Only remove this platform group and its accounts from the sidebar. Archive data, attachments and exported files are kept. To delete exported files, open their saved location and remove them manually.',
    'sidebar.confirmAccount': 'Only remove this account from the sidebar. Archive data, attachments and exported files are kept. To delete exported files, open their saved location and remove them manually.',
    'import.title': 'Import {platform} account',
    'sidebar.dragAccount': 'Drag to reorder accounts within this platform',
    'sidebar.openExports': 'View backup export locations',
    'export.noHistory': 'No recorded Markdown export location. Importing conversations does not create Markdown; export first. Earlier locations are not added automatically.',
    'export.openThis': 'Open this export folder',
    'export.path': 'Export path (click to select and copy)',
    'error.exportResultUnavailable': 'This export shortcut has expired. View backup export locations in the sidebar or use the path shown after export.',
    'export.locationsTitle': 'Choose a Markdown export location',
    'export.locationsHint': 'Most recent exports first. Shared folders include other accounts or providers.',
    'export.kindArchive': 'Structured export',
    'export.kindProject': 'Export selected conversations',
    'export.shared': 'Shared folder: includes other accounts or providers',
    'export.opened': 'Opened Markdown export folder: {path}',
    'export.openedShared': 'Opened shared Markdown export folder (includes other accounts or providers): {path}',
    'export.historyWarning': 'Markdown was exported, but its location record could not be saved: {error}. Use the path above; no need to export again.',
    'error.exportLocationMissing': 'This export location is unavailable or outside this scope. Check whether it was moved or deleted.',
    'error.exportHistoryUnavailable': 'Cannot read Markdown export locations: {detail}',
    'error.exportFolderOpenFailed': 'Cannot open Markdown export folder: {detail}',
    'import.back': '← Back',
    'import.hint': 'Choose the account to store the data in, then select its official backup. Existing accounts are updated without duplicates; new accounts are saved only after a successful import.',
    'import.accountOption': '{name} ({detail})',
    'import.conversationCount': '{n} conversations',
    'import.emptyAccount': 'empty account',
    'import.hiddenAccount': 'hidden from sidebar',
    'import.target': 'Import target',
    'import.new': 'New account',
    'import.existing': 'Existing account',
    'import.choose': 'Choose an account',
    'import.pick': 'Choose backup to import',
    'import.nameRequired': 'Enter an account name.',
    'import.accountExists': 'The name “{name}” already exists. Import into the following existing account?',
    'import.confirmExisting': 'Confirm this account',
    'import.batchTitle': 'Choose an account for each backup',
    'import.batchHint': 'Choose each target explicitly. Similar names or content never assign an account automatically.',
    'import.legacy': 'Unmarked legacy data (no account)',
    'import.commit': 'Confirm targets and import',
    'import.chooseAll': 'Choose a target for every backup.',
    'import.shared': 'Multiple backups from one provider use the same new account name. Confirm to share a single new account.',
    'import.confirmShared': 'Confirm shared account and import',
    'error.importPlatformMismatch': 'The selected backup does not match this provider. Choose a backup for the selected provider.',
    'scan.result': 'Merged: {added} new / {updated} updated / {skipped} skipped · {total} total',
    'scan.attachments': 'Attachments saved: {n}',
    'scan.changelogWarning': 'Archive saved, but the merge log could not be written: {error}. This import completed; no reimport is needed.',
    'grok.missingFile': 'Original file not included in backup',
    'grok.references': 'Search references',
    'grok.assets': 'Grok files: linked {recovered} / missing {missing} / stored unlinked {unlinked}',
    'scan.source': 'Source folder: {path}',
    'scan.manifestChecked': 'Manifest: declared files present; all conversation shards read',
    'scan.manifestUnchecked': 'No manifest: file completeness not checked',
    'scan.files': 'Conversation files: {files}',
    'scan.skippedFiles': 'Not read as conversations: {files}',
    'scan.ignored': 'Known ignorable blocks (discarded): {blocks}',
    'backup.title': 'Complete your Claude backup',
    'backup.intro': 'Download manifests found. Choose one batch for this import; import other batches later.',
    'backup.manifest': 'Download manifest',
    'backup.folder': 'Save this backup batch in',
    'backup.change': 'Change folder',
    'backup.copyFolder': 'Copy folder path',
    'backup.openFolder': 'Open folder',
    'backup.method': 'Download method',
    'backup.manual': 'Manual download (default)',
    'backup.auto': 'Automatic download',
    'backup.manualHelp': 'Copy each link into your browser. Keep the original filenames and save ZIPs in the folder above. Refresh status, then click Start import when complete. If a one-use link no longer works, request a new export.',
    'backup.autoHelp': 'Download one file at a time and reuse completed files. Stop on the first failure without retrying. Click Start import when complete.',
    'backup.file': 'Package',
    'backup.status': 'Local status',
    'backup.link': 'Download link',
    'backup.copy': 'Copy link',
    'backup.noLink': 'No usable link; request a new export',
    'backup.close': 'Close backup dialog',
    'backup.stop': 'Stop download',
    'backup.start': 'Start automatic download',
    'backup.refresh': 'Refresh status',
    'backup.import': 'Start import',
    'backup.filesCount': '{total} files in manifest; {ready} ready',
    'backup.copied': 'Copied',
    'backup.copyFallback': 'Copy unavailable. Text is selected; press Ctrl+C.',
    'backup.progress': 'Downloading {file}: {bytes} bytes received',
    'backup.complete': 'All ZIPs are present and checked. Click Start import.',
    'backup.incomplete': 'Files are missing or invalid. Complete them, then refresh status.',
    'backup.deferred': 'Backup dialog closed. Existing files are kept; select this folder again to import.',
    'backup.state.ready': 'Complete and checked',
    'backup.state.missing': 'Not downloaded',
    'backup.state.invalid': 'Corrupt file or not a ZIP',
    'backup.state.partial': 'Incomplete local file',
    'backup.state.attempted': 'Attempted; complete manually',
    'backup.issue.invalidUrl': 'Unsupported download URL. Request a new manifest or download manually.',
    'backup.issue.invalidManifest': 'Invalid manifest or duplicate download links. Check the manifest or complete manually.',
    'backup.issue.unsupportedHost': 'Automatic download does not support this host. Use manual download.',
    'backup.issue.redirectBlocked': 'Unsupported download redirect. Paused; download manually.',
    'backup.issue.pathBlocked': 'Unsafe file path. Stopped; choose a new backup folder.',
    'backup.issue.stateInvalid': 'Download attempt record is unreadable. Automatic download stopped; complete manually.',
    'backup.issue.busy': 'A download operation is active. Wait or stop it first.',
    'backup.issue.invalidFolder': 'Save folder is unavailable. Choose another folder.',
    'backup.issue.manifestConflict': 'A different manifest has this filename. Choose a separate batch folder.',
    'backup.issue.manualRequired': 'Failed, partial, or invalid files exist. Complete them manually.',
    'backup.issue.manifestChanged': 'The manifest changed during this operation. Select the backup folder again.',
    'backup.issue.cancelled': 'Download stopped. Saved files are kept; complete manually before importing.',
    'backup.issue.requestFailed': 'Download failed. Queue paused without retrying. Try the link manually; request a new export if it no longer works.',
    'backup.issue.incompleteResponse': 'Incomplete download response. Queue paused; complete manually.',
    'backup.issue.invalidZip': 'Downloaded file is not a valid complete ZIP. Queue paused; complete manually.',
    'backup.issue.saveFailed': 'Cannot save the download. Paused; check the folder and complete manually.',
    'backup.issue.invalidSelection': 'Manifest selection is no longer valid. Close this dialog and import again.',
    'backup.issue.localError': 'Operation could not finish. Check local files and the save folder.',
    'export.failed': '{error}',
    'export.result': 'Exported: {conversations} conversations · {notes} attachment notes · {attachments} original files → {path}',
    'export.materialResult': 'Exported: {conversations} conversations · {projects} projects · {documents} documents · {memories} memories · {notes} attachment notes · {attachments} original files → {path}',
    'vault.tooltip': 'Data folder: {name}',
    /* ---- error ---- */
    'error.noSourceDir': 'No conversation JSON, ZIP, or manifest in the selected folder or its two subfolder levels: {detail}',
    'error.invalidBackup': 'Backup validation failed; archive unchanged: {detail}',
    'error.downloadBusy': 'A backup download is still active. Stop it in the backup dialog first.',
    'error.exportDirExhausted': 'Could not create an export subfolder (md through md-99 all taken): {detail}',
    'error.linkBlocked': 'Non-http(s) link blocked (this offline archive does not follow it)',
    'error.unknownBlocks': 'Unknown content block type found. No files were written: {detail}',
    'error.emptyLibrary': 'library/data.json is empty — click "{button}" first',
    'error.attachmentEscape': 'Path outside the attachments folder — refused',
    'error.attachmentBlockedExecutable': 'Blocked for security: executable or script attachments cannot be launched directly. Open the attachments folder from Settings → Storage if needed.',
    // D1b-1: hardcoded button name (no {button}); keep in sync with scan.button
    'error.attachmentMissing': 'Local attachment file is missing (it may have been moved/removed outside the app, or not yet imported with original files)',
    'error.exportScopeEmpty': 'No conversations in the selected range',
    'error.internal': 'Unexpected error'
  }
};

var LANG = 'zh';   // 兜底语言;pywebviewready 后由 app.js 按 settings 覆盖(首屏中文闪烁已裁决接受)

var catalogWords = {
  unmarked:['未标记账号','Unmarked account'], allAccounts:['全部账号','All accounts'],
  addAccount:['新增账号','Add account'], results:['资料搜索结果','Material search results'],
  memories:['记忆','Memories'], global:['全局／主记忆','Global memory'],
  projectMemories:['项目记忆','Project memories'], notProvided:['本批备份未提供','Not provided in this backup'],
  projects:['项目','Projects'], expand:['展开所属对话','Expand conversations'],
  allConversations:['全部对话','All conversations'], unassigned:['未归入项目的对话','Conversations without a project'],
  project:['项目','Project'], memory:['记忆','Memory'], document:['文档','Document'],
  documents:['知识库文档','Knowledge documents'], orphan:['未匹配的项目归属','Unmatched project'],
  cancel:['取消','Cancel'], confirm:['确定','Confirm'], importAccount:['选择本次导入账号','Choose account for this import'],
  importNote:['同次扫描只选择一个账号；多个账号请分别导入。未标记旧资料不会自动移动。','Use one account per scan. Import separate accounts separately. Existing unmarked records stay in place.'],
  platform:['平台','Platform'],newLabel:['新账号名称（选填，填写后新建）','New account label (optional; creates a new account)'],
  labelRequired:['请填写账号名称','Enter an account label'],selectAll:['全选','Select all'],
  removeProject:['移出项目','Remove from project'],applyProject:['应用到所选对话','Apply to selected conversations'],
  chooseAccount:['选择目标账号','Choose target account'],assignAccount:['将所选旧对话归入账号','Assign selected legacy conversations'],
  exportSelection:['导出所选对话','Export selected conversations'],exportAccount:['导出此账号','Export this account'],
  rename:['修改账号显示名','Rename account'],exportItem:['导出此资料','Export this material'],
  saved:['本地整理已保存','Local changes saved'],notFound:['资料不存在或已变化','Material not found or changed'],
  created:['创建时间','Created'],updated:['更新时间','Updated'],description:['项目说明','Description'],
  instructions:['项目指令','Project instructions'],empty:['（空）','(Empty)'],
  textOnly:['只读显示备份中的文档文字。','Read-only document text from the backup.'],
  conversations:['项目内对话','Project conversations'],
  unmatched:['未匹配项目归属：对话 {conversations}／记忆 {memories}','Unmatched project references: {conversations} conversations / {memories} memories'],
  viewMemories:['查看{account}的记忆','View memories for {account}'],
  close:['关闭','Close'],searchMemories:['搜索记忆','Search memories'],
  noMemories:['本批备份未提供记忆。','No memories provided in this backup.'],
  noMemoryMatch:['没有匹配的记忆。','No matching memories.'],
  belongsToProject:['所属项目：{name}','Project: {name}'],
  claudeAccounts:['Claude 账号标签','Claude account tabs'],
  importNewClaude:['导入 Claude 新账号','Import a new Claude account'],
  accountName:['账号名称','Account name'],
  pickClaudeBackup:['选择备份并导入','Choose backup and import'],
  duplicateName:['此账号名称已存在，请使用另一个名称。','This account name already exists. Choose another name.'],
  importCounts:['{kind}：新增 {added}／更新 {updated}／未变化 {skipped}','{kind}: {added} added / {updated} updated / {skipped} unchanged']
};
Object.keys(catalogWords).forEach(function(k){ I18N.zh['catalog.'+k]=catalogWords[k][0]; I18N.en['catalog.'+k]=catalogWords[k][1]; });

var compatibilityWords = {
  "settings.compatibility": [
    "诊断",
    "Diagnostics"
  ],
  "compat.note": [
    "查看当前导入规则、离线规则包与本次运行报告。操作仅在本机进行。",
    "View active import rules, offline packages and reports from this run. Actions stay on this computer."
  ],
  "compat.refresh": [
    "刷新",
    "Refresh"
  ],
  "compat.install": [
    "导入规则包…",
    "Import rule package…"
  ],
  "compat.previous": [
    "恢复上一套规则…",
    "Restore previous rules…"
  ],
  "compat.builtin": [
    "恢复内置规则…",
    "Restore built-in rules…"
  ],
  "compat.cancelImport": [
    "取消待处理导入",
    "Cancel pending import"
  ],
  "compat.notReady": [
    "外部规则签发尚未就绪：当前只使用内置规则，暂不能导入外部规则包。",
    "External signing is not ready. Only built-in rules are available; external packages cannot be installed yet."
  ],
  "compat.ready": [
    "外部规则包须通过内置信任、公钥验签和自测后才能预览启用。",
    "External packages require built-in trust, signature verification and self-tests before activation."
  ],
  "compat.engine": [
    "导入引擎 {version}",
    "Import engine {version}"
  ],
  "compat.signed": [
    "已签名",
    "Signed"
  ],
  "compat.builtinOrigin": [
    "内置",
    "Built-in"
  ],
  "compat.loading": [
    "正在处理…",
    "Working…"
  ],
  "compat.loaded": [
    "已读取当前有效规则。",
    "Active rules loaded."
  ],
  "compat.busy": [
    "有待处理导入。请先完成或明确取消，再更改规则。",
    "An import is pending. Finish it or explicitly cancel it before changing rules."
  ],
  "compat.report": [
    "本次运行报告",
    "Report from this run"
  ],
  "compat.noReport": [
    "本次运行暂无已完成报告。导入结束、拒绝或取消后可在这里查看；退出或切库后清除。",
    "No completed report in this run. Reports become available after an import finishes, is rejected or cancelled. They clear on exit or vault change."
  ],
  "compat.privacy": [
    "下方为匿名分享报告，不含正文、账号、标题、路径或未知类型原名。仅保留本次导入的结构和实际结果；信息不足时需核验，不能据此猜测根因。",
    "This anonymous report excludes content, accounts, titles, paths and unknown type names. It records structure and actual outcomes. Limited evidence requires review; it cannot establish a cause by itself."
  ],
  "compat.summary": [
    "导入结果：{outcome}；阶段：{stage}；扫描：{scan}",
    "Import outcome: {outcome}; stage: {stage}; scan: {scan}"
  ],
  "compat.view": [
    "查看报告",
    "View report"
  ],
  "compat.save": [
    "另存匿名报告…",
    "Save anonymous report…"
  ],
  "compat.local": [
    "查看本机名称详情",
    "View local name details"
  ],
  "compat.dismiss": [
    "丢弃本次报告",
    "Discard this report"
  ],
  "compat.localNote": [
    "仅本机名称详情：类型名和字段名也可能含隐私。默认不附入分享报告。请逐项勾选，可修改名称、取消字段；预览并确认后单独另存，不含字段值。",
    "Local name details: type and field names may contain private information. They are excluded from the anonymous report. Select items, edit names or uncheck fields, then preview and confirm before saving a separate appendix. Field values are excluded."
  ],
  "compat.item": [
    "项目 {n}",
    "Item {n}"
  ],
  "compat.include": [
    "附入此项名称",
    "Include this item"
  ],
  "compat.typeName": [
    "类型名称（可修改）",
    "Type name (editable)"
  ],
  "compat.fieldName": [
    "字段名称（可修改）",
    "Field name (editable)"
  ],
  "compat.noNames": [
    "本次报告没有可选名称。匿名报告不足以定位时，请按接手说明继续核验。",
    "No optional names in this report. Follow the handoff guide if the anonymous evidence is insufficient."
  ],
  "compat.previewNames": [
    "预览自选名称附录",
    "Preview selected-name appendix"
  ],
  "compat.confirmNames": [
    "我已审阅，确认这些名称",
    "I reviewed and confirm these names"
  ],
  "compat.saveNames": [
    "单独另存名称附录…",
    "Save name appendix separately…"
  ],
  "compat.reviewRequired": [
    "这是尚未确认的附录预览。请阅读后明确确认；继续编辑会取消确认。",
    "This appendix preview is unconfirmed. Read it and explicitly confirm. Editing clears confirmation."
  ],
  "compat.namesConfirmed": [
    "自选名称已确认，可单独另存。匿名报告保持不变。",
    "Selected names confirmed. The appendix can be saved separately; the anonymous report is unchanged."
  ],
  "compat.localOpened": [
    "已显示仅本机名称，尚未附入或保存。",
    "Local names displayed. Nothing has been appended or saved."
  ],
  "compat.saved": [
    "报告已保存 {saved} 份。导入结果保持上述结论。",
    "Saved {saved} report files. The import outcome above remains authoritative."
  ],
  "compat.savePartial": [
    "报告保存：{saved} 份成功，{failed} 份失败。可重试；导入结果保持上述结论。",
    "Report save: {saved} succeeded, {failed} failed. You can retry; the import outcome above is unchanged."
  ],
  "compat.cancelled": [
    "已取消，未应用本次更改。",
    "Cancelled. This change was not applied."
  ],
  "compat.discarded": [
    "本次报告已从内存丢弃。",
    "This report was discarded from memory."
  ],
  "compat.changeNote": [
    "规则仅影响之后的导入，不修改已归档资料。请核对目标版本和摘要，再确认应用。",
    "Rules affect future imports and leave existing archives intact. Check target versions and digests before applying."
  ],
  "compat.from": [
    "当前规则",
    "Current rules"
  ],
  "compat.to": [
    "目标规则",
    "Target rules"
  ],
  "compat.package": [
    "{platform}：{from} → {to}",
    "{platform}: {from} → {to}"
  ],
  "compat.reviewChange": [
    "我已核对规则变更",
    "I reviewed this rule change"
  ],
  "compat.downgrade": [
    "我已核对，明确恢复此较旧版本",
    "I reviewed and explicitly restore this older version"
  ],
  "compat.apply": [
    "确认应用规则",
    "Apply rule change"
  ],
  "compat.checkChange": [
    "请先勾选已核对规则变更。",
    "First confirm that you reviewed the rule change."
  ],
  "compat.previewChange": [
    "已准备变更预览，尚未应用。",
    "Change preview ready. It has not been applied."
  ],
  "compat.applied": [
    "规则更改已完成。下次导入会重新预检。",
    "Rule change applied. The next import requires a fresh preflight."
  ],
  "compat.unchanged": [
    "目标与当前规则相同，无需更改。",
    "Target rules match the active rules. No change was needed."
  ],
  "compat.importCancelled": [
    "待处理导入已取消，可重新选择备份或更改规则。",
    "Pending import cancelled. You can choose a backup again or change rules."
  ],
  "compat.failed": [
    "操作未完成，请刷新后重试。导入结果以报告为准。",
    "The action did not complete. Refresh and retry. Use the report for the import outcome."
  ],
  "compat.fallback": [
    "规则读取时发生回退，请核对当前实际版本。",
    "Rule loading fell back. Check the actual active versions."
  ],
  "compat.code.UNSUPPORTED_FORMAT": [
    "当前规则无法识别此格式，需核验结构。",
    "Active rules do not recognize this format. Review its structure."
  ],
  "compat.code.AMBIGUOUS_FORMAT": [
    "结构匹配不唯一，未猜测平台。",
    "The format is ambiguous. No platform was guessed."
  ],
  "compat.code.INPUT_INVALID": [
    "输入结构无效。",
    "Invalid input structure."
  ],
  "compat.code.READ_ERROR": [
    "读取输入失败。",
    "Input could not be read."
  ],
  "compat.code.ZIP_INVALID": [
    "ZIP结构或完整性检查未通过。",
    "ZIP structure or integrity check failed."
  ],
  "compat.code.RESOURCE_LIMIT": [
    "输入达到处理限制。",
    "The input reached a processing limit."
  ],
  "compat.code.UNKNOWN_CONTENT": [
    "选定内容含未知结构，已停止；需先核验语义。",
    "Selected content has unknown structure. Import stopped; semantics need review."
  ],
  "compat.code.CHAIN_INVALID": [
    "消息关系链无效。",
    "Invalid message relationships."
  ],
  "compat.code.SUPPLEMENT_INVALID": [
    "项目、文档或记忆结构未通过检查。",
    "Projects, documents or memories failed validation."
  ],
  "compat.code.ACCOUNT_CONFLICT": [
    "导入账号选择需要重新核对。",
    "Review the import account selection."
  ],
  "compat.code.SOURCE_CHANGED": [
    "源文件已变化，请重新预检。",
    "Source files changed. Run a fresh preflight."
  ],
  "compat.code.RULE_CHANGED": [
    "规则已变化，请重新预检。",
    "Rules changed. Run a fresh preflight."
  ],
  "compat.code.COMMIT_FAILED": [
    "写入阶段失败，请查看事务结果。",
    "Commit failed. Check the transaction state."
  ],
  "compat.code.RECOVERY_REQUIRED": [
    "写入结果需恢复核验，请勿盲目重导。",
    "The write state requires recovery review before retrying."
  ],
  "compat.code.AUXILIARY_FAILED": [
    "主数据已保存，附属操作未全部完成。",
    "Master data was saved; an auxiliary action failed."
  ],
  "compat.code.CANCELLED": [
    "导入已取消。",
    "Import cancelled."
  ],
  "compat.code.RULE_BUSY": [
    "导入或规则操作正在占用。请先完成或取消待处理导入，再重试。",
    "An import or rule operation holds the lock. Finish or cancel pending imports, then retry."
  ],
  "compat.code.RULE_SIGNING_NOT_READY": [
    "外部规则签发尚未就绪：当前只使用内置规则，暂不能导入外部规则包。",
    "External signing is not ready. Only built-in rules are available; external packages cannot be installed yet."
  ],
  "compat.code.RULE_PREVIEW_EXPIRED": [
    "规则预览已过期，请重新预览。",
    "Rule preview expired. Preview again."
  ],
  "compat.code.RULE_CONFIRMATION_REQUIRED": [
    "请明确确认规则变更。",
    "Explicitly confirm the rule change."
  ],
  "compat.code.RULE_DOWNGRADE_REQUIRES_RECOVERY": [
    "较旧规则需要明确的恢复确认。",
    "Older rules require explicit recovery confirmation."
  ],
  "compat.code.RULE_FELL_BACK_BUILTIN": [
    "规则读取异常，当前已回退内置规则。",
    "Rule loading failed and fell back to built-in rules."
  ],
  "compat.code.RULE_FELL_BACK_PREVIOUS": [
    "当前规则读取异常，已回退上一套有效规则。",
    "Active rule loading failed and fell back to the previous valid rules."
  ],
  "compat.code.RULE_POINTER_RECOVERED": [
    "规则指针异常，已采用有效备份。",
    "The rule pointer was invalid. A valid backup is in use."
  ],
  "compat.code.reportExpired": [
    "报告已过期或切换了仓库，请刷新。",
    "The report expired or the vault changed. Refresh."
  ],
  "compat.code.reportInvalidSelection": [
    "名称选择无效，请检查名称长度、字段与类型后重新预览。",
    "Invalid name selection. Check names, fields and types, then preview again."
  ],
  "compat.code.reportSaveFailed": [
    "报告未保存，请选择备份源之外的现有目录。导入结果不变。",
    "Report not saved. Choose an existing directory outside the backup source. The import outcome is unchanged."
  ],
  "compat.code.RULE_ZIP_INVALID": [
    "规则包未通过验证或自测，当前有效规则保留。",
    "The rule package failed verification or self-tests. Active rules are retained."
  ],
  "compat.code.RULE_PACKAGE_INVALID": [
    "规则包未通过验证或自测，当前有效规则保留。",
    "The rule package failed verification or self-tests. Active rules are retained."
  ],
  "compat.code.RULE_SIGNATURE_INVALID": [
    "规则包未通过验证或自测，当前有效规则保留。",
    "The rule package failed verification or self-tests. Active rules are retained."
  ],
  "compat.code.RULE_KEY_UNKNOWN": [
    "规则包未通过验证或自测，当前有效规则保留。",
    "The rule package failed verification or self-tests. Active rules are retained."
  ],
  "compat.code.RULE_KEY_REVOKED": [
    "规则包未通过验证或自测，当前有效规则保留。",
    "The rule package failed verification or self-tests. Active rules are retained."
  ],
  "compat.code.RULE_PLATFORM_DENIED": [
    "规则包未通过验证或自测，当前有效规则保留。",
    "The rule package failed verification or self-tests. Active rules are retained."
  ],
  "compat.code.RULE_CRYPTO_UNAVAILABLE": [
    "规则包未通过验证或自测，当前有效规则保留。",
    "The rule package failed verification or self-tests. Active rules are retained."
  ],
  "compat.code.RULE_DATA_INVALID": [
    "规则包未通过验证或自测，当前有效规则保留。",
    "The rule package failed verification or self-tests. Active rules are retained."
  ],
  "compat.code.RULE_ENGINE_INCOMPATIBLE": [
    "规则包未通过验证或自测，当前有效规则保留。",
    "The rule package failed verification or self-tests. Active rules are retained."
  ],
  "compat.code.RULE_CAPABILITY_UNSUPPORTED": [
    "规则包未通过验证或自测，当前有效规则保留。",
    "The rule package failed verification or self-tests. Active rules are retained."
  ],
  "compat.code.RULE_SELFTEST_FAILED": [
    "规则包未通过验证或自测，当前有效规则保留。",
    "The rule package failed verification or self-tests. Active rules are retained."
  ],
  "compat.code.RULE_SELFTEST_LIMIT": [
    "规则包未通过验证或自测，当前有效规则保留。",
    "The rule package failed verification or self-tests. Active rules are retained."
  ],
  "compat.code.RULE_VERSION_CONFLICT": [
    "规则包未通过验证或自测，当前有效规则保留。",
    "The rule package failed verification or self-tests. Active rules are retained."
  ],
  "compat.code.RULE_CONTENT_CHANGED": [
    "规则包未通过验证或自测，当前有效规则保留。",
    "The rule package failed verification or self-tests. Active rules are retained."
  ],
  "compat.code.RULE_STORE_INVALID": [
    "规则包未通过验证或自测，当前有效规则保留。",
    "The rule package failed verification or self-tests. Active rules are retained."
  ],
  "compat.code.RULE_OPERATION_FAILED": [
    "规则包未通过验证或自测，当前有效规则保留。",
    "The rule package failed verification or self-tests. Active rules are retained."
  ],
  "compat.code.RULE_RESOURCE_LIMIT": [
    "规则包未通过验证或自测，当前有效规则保留。",
    "The rule package failed verification or self-tests. Active rules are retained."
  ],
  "compat.outcome.rejected": [
    "已拒绝",
    "Rejected"
  ],
  "compat.outcome.failed": [
    "失败",
    "Failed"
  ],
  "compat.outcome.committed": [
    "已提交",
    "Committed"
  ],
  "compat.outcome.recovery_required": [
    "需要恢复核验",
    "Recovery required"
  ],
  "compat.outcome.cancelled": [
    "已取消",
    "Cancelled"
  ],
  "compat.stage.identify": [
    "识别",
    "Identification"
  ],
  "compat.stage.read": [
    "读取",
    "Read"
  ],
  "compat.stage.decompress": [
    "解压",
    "Decompression"
  ],
  "compat.stage.normalize": [
    "规范化",
    "Normalization"
  ],
  "compat.stage.chain": [
    "关系链",
    "Relationships"
  ],
  "compat.stage.supplements": [
    "补充资料",
    "Supplements"
  ],
  "compat.stage.preflight": [
    "预检",
    "Preflight"
  ],
  "compat.stage.commit": [
    "提交",
    "Commit"
  ],
  "compat.stage.auxiliary": [
    "附属操作",
    "Auxiliary"
  ],
  "compat.stage.cancel": [
    "取消",
    "Cancel"
  ],
  "compat.scan.not_started": [
    "尚未开始",
    "Not started"
  ],
  "compat.scan.complete": [
    "完整",
    "Complete"
  ],
  "compat.scan.interrupted": [
    "中断，仅有下界",
    "Interrupted; lower bounds only"
  ],
  "compat.scan.limited": [
    "达到限制，仅有下界",
    "Limited; lower bounds only"
  ]
};
Object.keys(compatibilityWords).forEach(function(k){I18N.zh[k]=compatibilityWords[k][0];I18N.en[k]=compatibilityWords[k][1];});

var compatibilityExtraWords={
  'compat.full':['查看完整匿名报告（JSON/Markdown）','View complete anonymous report (JSON/Markdown)'],
  'compat.unknown':['未统计／未知','Not measured / unknown'],
  'compat.counts':['对话 {conversations}；全树消息 {messages}；主链未知块 {selected}；分支未知块 {branch}。','Conversations: {conversations}; tree messages: {messages}; selected unknown blocks: {selected}; branch unknown blocks: {branch}.'],
  'compat.transaction':['主库：{master}；附件：{attachments}；操作记录：{log}。','Master: {master}; attachments: {attachments}; operation log: {log}.'],
  'compat.state.unchanged':['未改动','Unchanged'],'compat.state.committed':['已提交','Committed'],
  'compat.state.rolled_back':['已回滚','Rolled back'],'compat.state.partial':['部分写入','Partially written'],
  'compat.state.unknown':['结果未知','Unknown'],'compat.state.not_attempted':['未尝试','Not attempted'],
  'compat.state.written':['已写入','Written'],'compat.state.failed':['失败','Failed'],
  'compat.handoff':['交给AI时，请先核对版本、扫描和事务结论；名称不足或语义未核实，应建立合成复现并说明缺口。AI准备候选，所有者验证签发；程序不会自动更改规则或发送报告。','For AI handoff, first check versions, scan and transaction state. If names or semantics are uncertain, create a synthetic reproduction and state the evidence gaps. AI prepares candidates; the owner validates and signs. The program never changes rules or sends reports automatically.'],
  'compat.namesTruncated':['名称详情已截断，不能作为完整原结构；请按接手说明核验。','Name details are truncated and do not represent the complete structure. Follow the handoff guide.'],
  'compat.code.RULE_UNTRUSTED_KEY':['签发公钥未知、已撤销或无此平台许可，未启用该包。','The signing key is unknown, revoked or lacks permission for this platform. The package was not activated.'],
  'compat.code.RULE_ENGINE_UPDATE_REQUIRED':['此规则需要升级导入引擎，当前有效规则保留。','This package requires an import engine update. Active rules are retained.'],
  'compat.code.RULE_FELL_BACK_BACKUP':['规则指针异常，已采用有效备份，请核对实际版本。','The rule pointer was invalid. A valid backup is in use; check the active versions.']
};
Object.keys(compatibilityExtraWords).forEach(function(k){I18N.zh[k]=compatibilityExtraWords[k][0];I18N.en[k]=compatibilityExtraWords[k][1];});
window.__t_missing = [];   // 验收钩子:缺 key 收集,断言其长度为 0

function t(key, params){
  var cur = I18N[LANG] || I18N.zh;
  var s = cur[key];
  if (s == null){
    window.__t_missing.push(LANG + ':' + key);
    console.warn('[i18n] missing key in "' + LANG + '": ' + key);
    s = I18N.zh[key];
    if (s == null){
      if (key.indexOf('error.') === 0 && key !== 'error.internal'){
        return t('error.internal', params);   // 未知 code 兜底:不让用户看见字面 key 名
      }
      return key;   // 非 error.* 双表全缺:返回 key 名(已 warn + 记录)
    }
  }
  if (!params) return s;
  return s.replace(/\{(\w+)\}/g, function(m, k){
    return params[k] != null ? String(params[k]) : m;   // 参数缺失保留占位符,便于查错
  });
}

window.t = t;
window.i18nSetLang = function(lang){ LANG = (lang === 'en') ? 'en' : 'zh'; };
window.i18nGetLang = function(){ return LANG; };
window.i18nHas = function(key){ return I18N.zh[key] != null; };   // 未知 error code 判定用
var diagnosticWords={
note:['查看历史诊断，导出一份报告交给AI分析。','View diagnostic history and export one report for AI analysis.'],
choose:['诊断报告','Diagnostic report'],folder:['打开报告文件夹','Open report folder'],total:['共 {n} 份报告 · 最新在前','{n} saved reports · Newest first'],
latest:['最新','Latest'],importKind:['导入诊断','Import diagnosis'],unsaved:['尚未保存','Not saved'],unknownTime:['时间未知','Unknown time'],badOption:['报告不可读取 · {id}','Unreadable report · {id}'],
selected:['所选报告','Selected report'],outcome:['导入结果：{outcome}','Import result: {outcome}'],scan:['结构检查：{status}','Structure scan: {status}'],
'scan.complete':['已完成支持的数据结构检查','Supported structure checks completed'],'scan.partial':['检查不完整','Partially checked'],'scan.limited':['达到检查限额','Scan limit reached'],'scan.not_started':['尚未检查','Not checked'],
inputCounts:['检查涉及 {files} 个数据文件，共 {nodes} 个检查项。','The check covers {files} data files and {nodes} items.'],coverageNote:['报告中已注明未检查或不能确定的部分。','Unchecked or uncertain information is identified in the report.'],
unsavedNote:['本次报告未能自动保存，可先导出到其他位置；关闭后未保存的结果将丢失。','Automatic saving failed. Export elsewhere before closing or this unsaved result will be lost.'],
view:['查看诊断','View diagnosis'],export:['导出诊断报告…','Export diagnostic report…'],privacy:['导出一个MD文件，包含问题说明和备份结构，不含对话正文；不会自动上传。','Export one MD with findings and structure, without conversation text. Nothing uploads automatically.'],
retention:['所有已保存报告保留在当前数据仓库，重启后仍可查看。导出另存到你选择的位置，历史原报告不变。','Saved reports remain in this vault after restart. Export saves a copy to your chosen folder; originals are unchanged.'],
loading:['正在读取诊断报告…','Loading diagnostic reports…'],empty:['暂无诊断报告。导入结束后，形成的报告会保存在这里。','No diagnostic reports yet. Reports generated after an import ends are saved here.'],badReport:['这份报告已损坏、丢失或不可读取，请选择其他报告。','This report is damaged, missing or unreadable. Select another report.'],newReport:['有新的诊断报告，当前选择已保留。','A new report is available. Your current selection was retained.'],
details:['诊断报告详情','Diagnostic report details'],exportPreview:['导出前预览','Preview before export'],review:['请核对将分享的内容。下方为完整MD；确认后选择保存位置。','Review the complete MD below before sharing. Confirm to choose a destination.'],confirmExport:['确认并导出MD','Confirm and export MD'],closePreview:['关闭预览','Close preview'],saving:['请选择保存位置…','Choose a destination folder…'],saved:['所选诊断报告已导出，历史原报告保持不变。','The selected report was exported. The original is unchanged.'],cancelled:['已取消导出，未保存副本。','Export cancelled. No copy was saved.'],folderOpened:['已打开诊断报告文件夹。','Diagnostic report folder opened.'],folderPath:['报告文件夹路径，可复制','Report folder path, available to copy'],failed:['操作未完成，请重试。报告保存不影响实际导入结果。','The action did not complete. Try again. Report saving does not change the import result.'],
'error.diagnosticUnavailable':['报告暂不可读取或保存，请重试或选择其他报告。','The report cannot be read or saved. Try again or select another report.'],'error.diagnosticFolderMissing':['尚未创建诊断报告文件夹，请先完成一次诊断。','No report folder yet. Complete a diagnosis first.'],'error.diagnosticFolderOpenFailed':['无法打开报告文件夹，可复制下方路径。','The report folder could not be opened. Copy its path below.'],
homeGenerating:['正在生成诊断报告…','Generating diagnostic report…'],homeSaved:['诊断报告已生成，在设置-诊断中查看','Diagnostic report generated. View it in Settings - Diagnostics.'],homeGenerateFailed:['诊断报告生成失败，原导入结果不变。','Report generation failed. The import result is unchanged.'],homeSaveFailed:['诊断报告自动保存失败，可在设置-诊断中尝试导出。','Automatic report saving failed. Try exporting it in Settings - Diagnostics.']
};
Object.keys(diagnosticWords).forEach(function(k){I18N.zh['diag.'+k]=diagnosticWords[k][0];I18N.en['diag.'+k]=diagnosticWords[k][1];});
var diagnosticExtra={
 historyUnavailable:['诊断历史暂时无法读取，历史文件未被改动。','Diagnostic history is currently unreadable. History files were not changed.'],
 loadedTotal:['已载入 {n} 份报告 · 历史列表不完整','{n} reports loaded · History list is incomplete'],
 noDraft:['当前没有可查看或导出的未保存报告。','No unsaved report is currently available to view or export.'],
 draftExported:['报告已导出到所选位置。软件仍未能将这份报告保存到仓库。','The report was exported to the selected folder. The app still could not save it in the vault.'],
 unknownSource:['未识别平台','Unrecognized platform'],
 noWrites:['此次未写入归档，已有资料未改动。','Nothing was written to the archive. Existing data was unchanged.'],
 written:['此次归档已写入。','This import was written to the archive.'],
 writeUnknown:['资料可能部分写入或结果未确认，请先查看报告并核验。','Data may have been partially written or its state is uncertain. Review the report before proceeding.'],
 writeDetails:['请以报告中记录的实际写入情况为准。','Refer to the report for the actual write state.'],
 'error.diagnosticPreviewExpired':['报告在预览后发生变化，请重新查看再导出。','The report changed after preview. Review it again before exporting.']
};
Object.keys(diagnosticExtra).forEach(function(k){I18N.zh['diag.'+k]=diagnosticExtra[k][0];I18N.en['diag.'+k]=diagnosticExtra[k][1];});
var usabilityWords={
  'claude.referenceMissing':['未找到可对应的本地原件（引用已保留）','No matching local original found (reference retained)'],
  'import.changeTarget':['更改导入方式…','Change import destination…'],
  'import.batchTitle':['选择导入账号','Choose import account'],
  'import.legacyOptions':['旧资料兼容选项','Legacy compatibility options'],
  'import.legacyHint':['仅在需要沿用未标记旧资料时选择。导入已有账号请使用上方的账号选择。','Use this only for unmarked legacy data. To update an account, select it above.'],
  'import.legacySelected':['当前目标：未标记旧资料，不指定账号。','Current target: unmarked legacy data, without an account.'],
  'sidebar.accountSummary':['{name} · {n}篇对话','{name} · {n} conversations'],
  'diag.filter':['筛选结果','Filter results'],
  'diag.filter.all':['全部结果','All results'],
  'diag.filter.attention':['需要关注','Needs attention'],
  'diag.filter.committed':['归档已提交','Archive committed'],
  'diag.filter.cancelled':['已取消（历史）','Cancelled (history)'],
  'diag.noMatch':['当前筛选没有报告，可切换到全部结果。','No reports match this filter. Choose All results.'],
  'diag.filterCount':['显示 {n} / {total} 份报告 · 最新在前','Showing {n} of {total} reports · Newest first'],
  'diag.retention':['成功、失败等已形成并保存的报告均保留在当前仓库，重启后仍可查看。筛选只改变显示，导出另存副本。主动取消导入只记操作记录。','Generated and saved reports, including successful and failed imports, remain in this vault after restart. Filters change only the view; export saves a copy. Active cancellation is recorded only in the operation log.'],
  'settings.backupUsage':['归档备份占用','Archive backup storage'],
  'settings.backupScope':['统计当前仓库自动保存的归档备份，不含平台原始备份和导出文件。','Storage used by automatic archive snapshots in this vault, excluding original platform backups and exported files.'],
  'settings.backupRefresh':['刷新统计','Refresh storage'],
  'settings.backupLoading':['正在统计…','Calculating…'],
  'settings.backupTotal':['{n} 份备份 · {size}','{n} backups · {size}'],
  'settings.backupPartial':['已统计 {n} 份备份 · {size}；部分条目未计入。','Counted {n} backups · {size}; some entries were not included.'],
  'settings.backupUnavailable':['暂时无法统计，请刷新重试。','Storage could not be calculated. Refresh to try again.'],
  'error.pathInDetails':['（路径见错误详情）','(path in error details)'],
  'error.showDetails':['查看完整错误与路径','View full error and path'],
  'error.fullDetails':['完整错误与路径，可选择复制','Full error and path; select to copy'],
  'import.duplicateCopies':['另有 {n} 份相同副本，已合并为一个导入条目。其他来源文件夹：{names}','Grouped {n} identical copies into this import entry. Other source folders: {names}'],
  'import.differentCopies':['这些备份包含相同编号的对话，但内容、账号信息、附件、项目或记忆不完全一致，已分别列出。请核对各自的导入账号。','These backups contain matching conversation IDs, but their content, account information, files, projects or memories differ. They remain separate; check each target account.'],
  'import.duplicateResult':['已合并 {n} 份相同备份副本，原文件保持不变。','Grouped {n} identical backup copies. Original files were kept.'],
  'backups.title':['保留与清理','Retention and cleanup'],
  'backups.scope':['普通快照在成功保存归档后按规则清理；保护点额外保留，旧版快照不自动清理。这些是归档数据快照，附件与整库备份需另行保存。','Ordinary snapshots are pruned after a successful archive save. Protected points are kept in addition; legacy snapshots are never pruned automatically. These are archive-data snapshots, not complete vault or attachment backups.'],
  'backups.keep':['普通快照保留','Keep ordinary snapshots'],
  'backups.keepN':['最近 {n} 份','Latest {n}'],
  'backups.unlimited':['不限','Unlimited'],
  'backups.summary':['共 {n} 份，其中保护 {p} 份、旧版 {old} 份。','{n} snapshots; {p} protected, {old} legacy.'],
  'backups.warning':['备份清理或管理记录更新未完成，请刷新检查。','Backup cleanup or its management record was not fully updated. Refresh to check.'],
  'backups.skipped':['另有 {n} 个无关、损坏或未核实条目保持不动。','{n} unrelated, damaged or unverified items are left untouched.'],
  'backups.points':['查看恢复点与保护','View recovery points and protection'],
  'backups.upgrade':['升级保护点（额外保留）','Upgrade protection point (kept in addition)'],
  'backups.protected':['用户保护点','User-protected point'],
  'backups.legacy':['旧版快照（不自动清理）','Legacy snapshot (no automatic cleanup)'],
  'backups.ordinary':['普通快照','Ordinary snapshot'],
  'backups.protect':['保护','Protect'],
  'backups.unprotect':['取消保护','Unprotect'],
  'backups.empty':['暂无归档快照。','No archive snapshots yet.'],
  'backups.more':['还有 {n} 份未列出；清理预览会按完整清单核对。','{n} more snapshots are not listed. Cleanup previews check the full inventory.'],
  'backups.includeLegacy':['清理预览同时包括旧版快照','Include legacy snapshots in the cleanup preview'],
  'backups.preview':['预览可清理快照','Preview eligible snapshots'],
  'backups.previewCount':['本次可清理 {n} 份 · {size}；确认后才删除。','Eligible: {n} snapshots · {size}. Nothing is deleted until confirmation.'],
  'backups.files':['本次拟清理文件','Files proposed for cleanup'],
  'backups.confirm':['确认清理这 {n} 份快照','Confirm cleanup of these {n} snapshots'],
  'backups.done':['已清理 {n} 份快照 · {size}。','Removed {n} snapshots · {size}.'],
  'error.backupManagementUnavailable':['备份管理暂不可用，未核实的快照不会清理。','Backup management is unavailable. Unverified snapshots will not be removed.'],
  'error.backupPreviewExpired':['备份、归档或保留设置已变化，请重新预览。','The backups, archive or retention settings changed. Preview again.'],
  'import.destination':['导入到','Import into'],
  'import.createAccount':['＋新建账号','+ Create account'],
  'import.sourceFolder':['来源文件夹：{name}','Source folder: {name}'],
  'import.advanced':['高级选项（旧资料兼容）','Advanced options (legacy data)'],
  'import.legacyFor':['{platform} · {name}：导入未标记旧资料','{platform} · {name}: use unmarked legacy data'],
  'import.applyPlatform':['将此设置用于其他 {platform} 备份','Apply this choice to other {platform} backups'],
  'import.appliedPlatform':['{n} 份 {platform} 备份已使用相同设置，可逐项调整。','Applied to {n} {platform} backups. You can still adjust each one.'],
  'import.batchHint':['请选择导入账号；只有新建账号时才需要填写名称。多份同平台备份可统一设置，也可分别选择。','Choose the destination account, or create one and enter its name. Backups from the same platform can share a choice or be set individually.']
};
Object.keys(usabilityWords).forEach(function(k){I18N.zh[k]=usabilityWords[k][0];I18N.en[k]=usabilityWords[k][1];});
var storageWords={
  'backups.preview':['预览可清理历史版本','Preview eligible history versions'],
  'backups.more':['还有 {n} 份历史版本未列出。','{n} more history versions are not listed.'],
  'history.clearedPaths':['新仓库中会清除 {n} 个旧的绝对附件定位，原引用与正文保留。','The new vault will clear {n} old absolute attachment locations while retaining references and message text.'],
  'backups.preview':['预览可清理历史版本','Preview eligible history versions'],
  'backups.more':['还有 {n} 份历史版本未列出。','{n} more history versions are not listed.'],
  'history.clearedPaths':['新仓库中会清除 {n} 个旧的绝对附件定位，原引用与正文保留。','The new vault will clear {n} old absolute attachment locations while retaining references and message text.'],
  'history.restoreReason.legacy':['原因：这是未纳入新版管理的旧版历史版本。','Reason: this legacy history version is outside managed history.'],
  'history.restoreReason.schema':['原因：原始归档格式不是当前的 schema 2。','Reason: the original archive is not in the current schema 2 format.'],
  'history.restoreReason.incompatible':['原因：当前程序无法确认目录关系或附件定位兼容。','Reason: catalog relationships or attachment locations could not be verified as compatible.'],
  'conv.attachmentLabel':['附件','Attachment'],
  'error.historyCompressedInvalid':['压缩文件不完整或校验失败，原文件保持不动。','The compressed file is incomplete or failed verification. The original is kept.'],
  'error.historyDigestMismatch':['内容摘要与文件名不符，无法核实此版本。','The content digest does not match the filename. This version cannot be verified.'],
  'error.historyChanged':['读取期间文件发生变化，请重新检查。','The file changed while reading. Check again.'],
  'error.historyFormatInvalid':['内容格式与当前程序不兼容。','The contents are incompatible with this application.'],
  'backups.empty':['暂无自动保存的历史版本。','No automatically saved history versions yet.'],
  'history.progress':['正在转换：{n} / {total} 份','Converting: {n} / {total} versions'],
  'history.cancelConversion':['完成当前文件后取消','Cancel after the current file'],
  'history.skip.unrelated':['无关文件或链接，跳过','Unrelated file or link; skipped'],
  'history.skip.limited':['超出本次处理上限，跳过','Exceeds this conversion limit; skipped'],
  'history.skip.unreadable':['内容或摘要无法核实，跳过','Contents or digest could not be verified; skipped'],
  'backups.includeLegacy':['清理预览同时包括旧版历史版本','Include legacy history versions in cleanup preview'],
  'backups.previewCount':['本次可清理 {n} 份历史版本 · {size}；确认后才删除。','Eligible: {n} history versions · {size}. Nothing is deleted until confirmation.'],
  'backups.confirm':['确认清理这 {n} 份历史版本','Confirm cleanup of these {n} history versions'],
  'backups.done':['已清理 {n} 份历史版本 · {size}。','Removed {n} history versions · {size}.'],
  'error.backupManagementUnavailable':['历史版本管理暂不可用，无法核实的文件保持不动。','History management is unavailable. Unverified files are kept.'],
  'settings.storage':['存储管理','Storage'],
  'storage.total':['当前仓库占用','Current vault storage'],
  'storage.scope':['仅统计仓库内已观察的文件长度，硬链接只计一次；不是磁盘分配空间，也不是完整性检查。','Observed file lengths inside this vault; hardlinks count once. This is not allocated disk space or an integrity check.'],
  'storage.refresh':['刷新统计','Refresh usage'],
  'storage.scanning':['正在统计，可继续使用界面……','Measuring storage; the interface remains available…'],
  'storage.complete':['已统计：{size}，{n} 个文件','Measured: {size}, {n} files'],
  'storage.partial':['统计不完整，已观察：{size}，{n} 个文件','Incomplete measurement; observed: {size}, {n} files'],
  'storage.measured':['统计时间','Measured at'],
  'storage.open':['打开所在文件夹','Open folder'],
  'storage.files':['{n} 个文件','{n} files'],
  'storage.category.archive':['当前归档数据','Current archive data'],
  'storage.category.attachments':['对话附件','Conversation attachments'],
  'storage.category.sources':['仓库内的平台原始备份','Platform backups inside this vault'],
  'storage.category.history':['自动保存的历史版本','Automatically saved history versions'],
  'storage.category.other':['其他库内文件','Other vault files'],
  'storage.purpose.archive':['当前使用的对话、账号及项目数据。','Current conversations, accounts and projects.'],
  'storage.purpose.attachments':['已保存在此仓库内的图片、文档等附件。','Images, documents and other attachments stored in this vault.'],
  'storage.purpose.sources':['sources目录内保存的平台原始资料。','Original platform exports stored under sources.'],
  'storage.purpose.history':['程序修改归档数据前留下的版本，不包含附件本体。','Versions kept before archive changes; attachment files are not included.'],
  'storage.purpose.other':['说明、诊断、导出及其他未归入上述类别的库内文件。','Notes, diagnostics, local exports and other files outside the categories above.'],
  'storage.external':['仓库外已登记的导出位置','Registered exports outside this vault'],
  'storage.externalScope':['只核对已登记位置是否存在，不计入仓库占用，不扫描其他文件夹。位置存在不代表内容完整。','Only registered locations are probed. They are excluded from vault totals; no other folders are searched. An existing location does not prove completeness.'],
  'storage.exists':['位置存在','Location exists'],
  'storage.inaccessible':['无法访问','Unavailable'],
  'storage.noExternal':['没有已登记的仓库外导出位置。','No registered export locations outside this vault.'],
  'history.title':['自动保存的历史版本','Automatically saved history versions'],
  'history.scope':['程序修改对话数据前自动保存的版本，用于出错后找回。不包含图片、文档附件，不能代替整个仓库的备份。','Versions saved before archive changes for later recovery. Images and document attachments are not included; these cannot replace a complete vault backup.'],
  'history.summary':['共 {n} 份，占用 {size}。','{n} versions using {size}.'],
  'history.list':['查看历史版本','View history versions'],
  'history.keepNote':['保留份数沿用你的设置；升级前的版本和已标记保留的版本额外保留，旧版不会自动淘汰。','Your retention setting is preserved. Pre-upgrade and marked versions are kept in addition; legacy versions are never automatically pruned.'],
  'history.more':['加载更多历史版本','Load more versions'],
  'history.unknown':['未知','Unknown'],
  'history.notRead':['对话数：未读取','Conversations: not read'],
  'history.notVerified':['尚未校验内容','Contents not verified'],
  'history.verified':['内容已校验','Contents verified'],
  'history.savedAt':['保存时间：','Saved at:'],
  'history.compressed':['已压缩','Compressed'],
  'history.plain':['未压缩','Uncompressed'],
  'history.details':['详情','Details'],
  'history.checking':['正在按需校验这一份版本……','Verifying this version on demand…'],
  'history.previewChecking':['正在检查历史版本，尚未修改文件……','Checking history. No files have been changed…'],
  'history.previewProgress':['已检查 {n} / {total} 份历史版本，尚未修改文件。','Checked {n} / {total} history versions. No files have been changed.'],
  'history.cancelPreview':['取消检查','Cancel check'],
  'history.previewCancelling':['正在取消；当前文件检查结束后停止，不会压缩或删除文件。','Cancelling after the current file check. No files will be compressed or deleted.'],
  'history.previewCancelled':['检查已取消，未修改文件；可重新预览。','Check cancelled. No files were changed. You can preview again.'],
  'history.noCleanup':['暂无可清理的历史版本。','There are no history versions to clean up.'],
  'history.noConversion':['没有需要压缩的历史版本；已压缩或无法校验的版本不会再次处理。','There are no history versions to compress. Compressed or unverifiable versions are excluded.'],
  'history.previewChecking':['正在检查历史版本，尚未修改文件……','Checking history. No files have been changed…'],
  'history.previewProgress':['已检查 {n} / {total} 份历史版本，尚未修改文件。','Checked {n} / {total} history versions. No files have been changed.'],
  'history.cancelPreview':['取消检查','Cancel check'],
  'history.previewCancelling':['正在取消；当前文件检查结束后停止，不会压缩或删除文件。','Cancelling after the current file check. No files will be compressed or deleted.'],
  'history.previewCancelled':['检查已取消，未修改文件；可重新预览。','Check cancelled. No files were changed. You can preview again.'],
  'history.noCleanup':['暂无可清理的历史版本。','There are no history versions to clean up.'],
  'history.noConversion':['没有需要压缩的历史版本；已压缩或无法校验的版本不会再次处理。','There are no history versions to compress. Compressed or unverifiable versions are excluded.'],
  'history.detailCount':['对话数：{n}','Conversations: {n}'],
  'history.projects':['项目数：{n}','Projects: {n}'],
  'history.noAttachments':['不包含附件本体；缺少的附件仅保留引用。','Attachment files are not included; missing attachments remain references.'],
  'history.attachmentsRestored':['已复制 {n} 个附件。','{n} attachment(s) copied.'],
  'history.attachmentsMissing':['另有 {n} 个附件因原库缺失未能复制（保留引用）。','{n} attachment(s) missing in the source vault (references retained).'],
  'history.cannotRestore':['此版本属于旧版、格式不兼容或无法核实，不提供还原入口。','Restoration is unavailable for this legacy, incompatible or unverified version.'],
  'history.restore':['预览还原为新仓库','Preview restore as new vault'],
  'history.restoreScope':['当前仓库保持不变；被引用的可用附件将一并复制到新仓库（原库缺失的保留引用）。请选择其他位置的新文件夹，新库的历史版本从空开始。','The current vault remains unchanged. Available referenced attachments are copied into the new vault (missing ones remain references). Choose a new folder elsewhere; its history starts empty.'],
  'history.newName':['新仓库名称','New vault name'],
  'history.defaultName':['还原仓库','Restored Vault'],
  'history.chooseAndRestore':['选择位置并还原为新仓库','Choose location and restore as new vault'],
  'history.cancelled':['已取消；如需重试，请重新预览。','Cancelled. Preview again to retry.'],
  'history.retained':['还原未完成，未登记仓库；已创建的目录保持在：','Restoration did not complete and was not registered. The created directory remains at:'],
  'history.restored':['新仓库已建立，当前仓库未改变。位置：','The new vault is ready; the current vault was not changed. Location:'],
  'history.openNew':['是否立即打开新仓库？点击打开','Open the new vault now'],
  'history.unreadable':['无法读取此版本。','This version cannot be read.'],
  'history.unprotectConfirm':['取消后，这份将按普通版本参与自动淘汰。确定取消标记保留？','After removing this mark, the version becomes eligible for ordinary automatic retention. Remove the keep mark?'],
  'history.convert':['压缩未压缩的版本','Compress uncompressed versions'],
  'history.conversionPreview':['涉及 {n} 份，当前 {before}，估算压缩后 {after}（按合成数据估算，实际可能不同）；跳过 {skip} 项。验证压缩内容后才替换原表示。','{n} versions, currently {before}, estimated {after} after compression (synthetic estimate; actual results vary); {skip} skipped. Original representations are replaced only after verification.'],
  'history.confirmConvert':['确认无损压缩这些版本','Confirm lossless compression'],
  'history.working':['正在处理，请稍候……','Working, please wait…'],
  'history.converted':['已压缩 {n} 份，跳过 {skip} 份；{change}。','Compressed {n} versions; {skip} skipped; {change}.'],
  'history.less':['实际占用减少 {size}','Actual storage reduced by {size}'],
  'history.moreBytes':['实际占用增加 {size}','Actual storage increased by {size}'],
  'history.reason.import':['导入前','Before import'],
  'history.reason.account_change':['账号或资料调整前','Before account or catalog changes'],
  'history.reason.upgrade':['升级前','Before upgrade'],
  'history.reason.other':['保存归档前','Before archive save'],
  'error.storageUnavailable':['统计或位置暂不可用，请刷新检查。','Storage measurement or location is unavailable. Refresh to retry.'],
  'error.backupRestoreTargetInvalid':['请选择当前仓库和其他已登记仓库之外、尚不存在的新文件夹名称。','Choose a new folder outside the current and all registered vaults.'],
  'error.backupRestoreFailed':['还原未完成，仓库未登记。','Restoration did not complete; the vault was not registered.'],
  'operations.action.restore_history':['还原为新仓库','Restore as new vault'],
  'backups.title':['自动保存的历史版本','Automatically saved history versions'],
  'backups.scope':['程序修改归档前留下的历史版本，不包含附件本体。','Archive versions saved before changes; attachment files are not included.'],
  'backups.keep':['普通历史版本保留','Keep ordinary history versions'],
  'backups.summary':['共 {n} 份，其中已标记保留 {p} 份、旧版 {old} 份。','{n} versions; {p} marked to keep, {old} legacy.'],
  'backups.points':['查看历史版本','View history versions'],
  'backups.upgrade':['升级前的版本（额外保留）','Pre-upgrade version (kept in addition)'],
  'backups.protected':['已标记保留','Marked to keep'],
  'backups.legacy':['旧版（不自动淘汰）','Legacy (never automatically pruned)'],
  'backups.ordinary':['普通版本','Ordinary version'],
  'backups.protect':['标记保留','Mark to keep'],
  'backups.unprotect':['取消标记保留','Remove keep mark']
};
Object.keys(storageWords).forEach(function(k){I18N.zh[k]=storageWords[k][0];I18N.en[k]=storageWords[k][1];});
})();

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
    /* ---- 静态(审定表 §一) ---- */
    'nav.home': '首页',
    'search.placeholder': '搜索对话',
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
    'conv.writingSubject': '主题：',
    'attach.back': '← 返回对话',
    'attach.kindText': '文本',
    'attach.kindImage': '图片',
    'scan.button': '导入文件',
    'scan.running': '导入中…',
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
    'export.scopeAll': '全部对话',
    'export.scopeYear': '{label} · {year} 年',
    'export.scopeMonth': '{label} · {ym}',
    'about.title': '关于',
    'about.desc': '纯本地离线运行;数据层 <code>library/data.json</code>;附件 <code>library/md/attachments/</code>。时间显示随系统时区;年月分组与导出目录按 UTC。',
    'settings.title': '设置',
    'settings.theme': '配色',
    'settings.fontsize': '字号',
    'settings.language': '语言',
    'settings.note': '即时生效,自动保存,重开 app 保持。',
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
    'tree.noMatch': '没有匹配「{q}」的对话',
    'home.emptyGuide': '点下方「{button}」导入你的第一批对话',
    'conv.updatedAt': '· 更新于 {date}',
    'conv.createdFile': '📎 生成文件:{link}{desc}',
    'conv.attachment': '[附件: {name}]',
    'attach.openedExternal': '已用系统默认程序打开:{name}',
    'attach.meta': '附件 · {kind}',
    'about.brandLine': '{nameZh}({nameEn})',
    'about.version': '版本:{version}',
    'settings.saveFailed': '设置保存失败:{error}',
    'scan.failed': '{error}',
    'scan.result': '合并完成:新增 {added} / 更新 {updated} / 跳过 {skipped} · 库共 {total} 篇',
    'export.failed': '{error}',
    'export.result': '导出完成:md {md} 个 · 附件 {attachments} 个 → {path}',
    'vault.tooltip': '数据文件夹:{name}',
    /* ---- error(审定表 §二·补;code 与 key 后缀一一对应,零变换) ---- */
    'error.noSourceDir': '所选目录下没有含 conversations.json 的备份子文件夹: {detail}',
    'error.exportDirExhausted': '无法在所选目录创建导出子目录(md 至 md-99 均被占用): {detail}',
    'error.linkBlocked': '已拦截非 http/https 链接(离线档案馆不跟随此类链接)',
    'error.unknownBlocks': '发现未知 content 块类型,未写任何文件: {detail}',
    'error.emptyLibrary': 'library/data.json 为空,请先点「{button}」',
    'error.attachmentEscape': '路径越界,拒绝打开',
    // D1b-1:硬编码按钮名(不带 {button};app.js ERROR_BUTTON 的 attachmentMissing 映射成死映射,
    // 备案见《D1b-1-前置取证 v1》G6)。scan.button 改名时此串须同步(v0.9 批A 已兑现一次)。
    'error.attachmentMissing': '附件不存在(可能是旧版本目录结构,或尚未点「导入文件」导入)',
    'error.exportScopeEmpty': '所选范围内没有对话',
    'error.internal': '发生意外错误'
  },
  en: {
    /* ---- static ---- */
    'nav.home': 'Home',
    'search.placeholder': 'Search conversations',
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
    'conv.writingSubject': 'Subject: ',
    'attach.back': '← Back to conversation',
    'attach.kindText': 'Text',
    'attach.kindImage': 'Image',
    'scan.button': 'Import Files',
    'scan.running': 'Importing…',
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
    'export.scopeAll': 'all conversations',
    'export.scopeYear': '{label} · {year}',
    'export.scopeMonth': '{label} · {ym}',
    'about.title': 'About',
    'about.desc': 'Runs fully offline and locally. Data layer: <code>library/data.json</code>. Attachments: <code>library/md/attachments/</code>. Times follow your system time zone; year/month grouping and export folders use UTC.',
    'settings.title': 'Settings',
    'settings.theme': 'Theme',
    'settings.fontsize': 'Font size',
    'settings.language': 'Language',
    'settings.note': 'Applied instantly, saved automatically, persists across restarts.',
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
    'tree.noMatch': 'No conversations matching "{q}"',
    'home.emptyGuide': 'Click "{button}" below to import your first conversations',
    'conv.updatedAt': '· Updated {date}',
    'conv.createdFile': '📎 Created file: {link}{desc}',
    'conv.attachment': '[Attachment: {name}]',
    'attach.openedExternal': 'Opened with default app: {name}',
    'attach.meta': 'Attachment · {kind}',
    'about.brandLine': '{nameEn}',   // v0.9 批A A-2:英文版去括号中文名(zh 版保留双名不动)
    'about.version': 'Version {version}',
    'settings.saveFailed': 'Failed to save settings: {error}',
    'scan.failed': '{error}',
    'scan.result': 'Merged: {added} new / {updated} updated / {skipped} skipped · {total} total',
    'export.failed': '{error}',
    'export.result': 'Exported: {md} Markdown files · {attachments} attachments → {path}',
    'vault.tooltip': 'Data folder: {name}',
    /* ---- error ---- */
    'error.noSourceDir': 'No backup folder containing conversations.json found in: {detail}',
    'error.exportDirExhausted': 'Could not create an export subfolder (md through md-99 all taken): {detail}',
    'error.linkBlocked': 'Non-http(s) link blocked (this offline archive does not follow it)',
    'error.unknownBlocks': 'Unknown content block type found. No files were written: {detail}',
    'error.emptyLibrary': 'library/data.json is empty — click "{button}" first',
    'error.attachmentEscape': 'Path outside the attachments folder — refused',
    // D1b-1: hardcoded button name (no {button}); keep in sync with scan.button
    'error.attachmentMissing': 'Attachment not found (older folder layout, or run "Import Files" first)',
    'error.exportScopeEmpty': 'No conversations in the selected range',
    'error.internal': 'Unexpected error'
  }
};

var LANG = 'zh';   // 兜底语言;pywebviewready 后由 app.js 按 settings 覆盖(首屏中文闪烁已裁决接受)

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
})();

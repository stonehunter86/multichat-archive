// SPDX-FileCopyrightText: 2026 Hanbai Han
// SPDX-License-Identifier: GPL-3.0-or-later
/* 多平台AI对话归档工具(MultiChat Archive) · 前端
   三区布局:左侧 source→年月→对话 折叠树(前端派生,不写库) + 右侧主区。
   纪律:一切 window.pywebview.api 调用只发生在 pywebviewready 之后。 */
(function(){
'use strict';
var APP_VERSION = '1.7.4';   // Matched by app.py; independent of archive schema.
var APP_BUILD_ID = '20261129-174';
var APP_NAME = '多平台AI对话归档工具';
var APP_NAME_EN = 'MultiChat Archive';
var COPYRIGHT = '© 2026 Hanbai Han';   // 法定名(决策点 3,2026-07-28 落地;不译常量,零 i18n key):与 LICENSE/CITATION.cff/CIPO 全链同名(CIPO 表单体例 HAN, HANBAI 为同名异排)
var SOURCE_LABEL = { claude: 'Claude', deepseek: 'DeepSeek', gpt: 'ChatGPT', gemini: 'Gemini', grok: 'Grok' };   // 组头官方原名;未知 source 回退原串
function sourceLabel(source){return SOURCE_LABEL[source] || source;}
var UNKNOWN_YM = '__unknown__';   // 时间兜底哨兵:进 data-key/treeOpen/值比较,标识不进 i18n(显示走 t('tree.unknownTime'))

var layout = document.getElementById('layout');
var mainEl = document.getElementById('main');
var app = document.getElementById('app');
var tree = document.getElementById('tree');
var input = document.getElementById('search');
var searchMeta = document.getElementById('search-meta');
var statusbar = document.getElementById('statusbar');
var statusMsg = document.getElementById('statusbar-msg');
var btnCollapse = document.getElementById('btn-collapse');
var btnExpand = document.getElementById('btn-expand');

var LIST = [], byId = {};
var q = '';
var statusSeq = 0; // A dismissed/replaced operation notice cannot be revived by a late retry.
var importRefreshRetry = null;
var searchHits = null;   // 后端搜索命中集(uuid→1);null = 无过滤/全集(空查询或命中集未到)
var searchHitsQuery = '';
var searchSrc = '';      // 侧栏搜索态平台快捷筛选(纯内存,清空搜索即归零)
var searchSeq = 0;       // 请求编号:丢弃过期响应/过期错误(正确性不押概率)
var searchTimer = null;  // 防抖 50ms
var treeOpen = {};                       // 折叠状态,会话内记忆(不持久)
var searchTreeOpen = {}, searchTreeQuery = ''; // Search folding never changes the browsing tree.
var sortDesc = true;                     // 排序 toggle:仅内存,每次开 app 回倒序
var locSrc = null, locYear = null;       // 定位器选择态:跨 renderHome 重绘保留,重绘时校验(拍板③)
var locMonth = null;                     // 月选中高亮(补丁③)
var locLastChain = [];                   // 定位器自有链(上次定位展开的整条 key 集);收旧链只碰此数组内 key(隔离硬约束)
var currentUuid = null;                  // 主区当前对话
var currentConv = null;
var currentSummary = '', viewSeq = 0;
var projectRead = null; // A project-result keyword never replaces the ordinary sidebar query.
var conversationSearch = ConversationSearch.create(app, mainEl, t);
var backCtx = { uuid: null, scroll: 0 }; // 附件页「返回对话」的现场
var importReturn=null,importRestore=null;
var SETTINGS = { theme: 'warm', fontsize: 'medium', lang: 'zh' };   // 六浅色方案,默认暖纸;lang 供 i18n.js 消费
var catalogUI = CatalogUI.create({app:app,main:mainEl,esc:esc,t:t,md:renderMd,source:sourceLabel,platforms:Object.keys(SOURCE_LABEL),
  busy:function(){return busy;},list:function(){return LIST;}, query:function(){return q;}, tree:renderTree,
  search:conversationSearch,status:status,error:errMsg,export:catalogExport,refresh:refreshArchive,
  openMemory:function(state){settingsUI.open({memory:state});},refreshSettings:function(){settingsUI.refresh();},
  home:function(){if(location.hash)location.hash='';else route();},importNew:onNewClaudeAccount,importTarget:onImportTarget,
  importHome:function(){
    if(!isImportRoute(decodeURIComponent(location.hash.replace(/^#/,''))))return;
    // pushState emits no later hashchange: finish routing before showing this import's result.
    history.pushState(null,'',location.pathname+location.search);route();
  },
  enterImport:captureImportReturn,returnImport:returnFromImport});

var settingsLastRoute='';
var settingsUI=SettingsUI.create({esc:esc,t:t,values:function(){return SETTINGS;},
  memories:function(root,state){return catalogUI.mountMemories(root,state);},
  compatibility:function(root,state){return DiagnosticUI.mount(root,{esc:esc,t:t,busy:function(){return busy;},source:sourceLabel,geminiCounts:geminiCounts,
    context:function(){return vaultUI?vaultUI.context():'';},language:function(){return SETTINGS.lang==='en'?'en-US':'zh-CN';}},state);},
  active:function(v){document.getElementById('btn-settings').classList.toggle('active',v);},
  change:function(k,v){SETTINGS[k]=v;applySettings();saveSettings();if(k==='lang')applyLang();else settingsUI.refresh();}});

var projectSearchUI=ProjectSearchUI.create({esc:esc,t:t,
  search:function(query){return window.pywebview.api.project_search(query);},
  source:function(source){return SOURCE_LABEL[source] || source;},
  account:function(id){return catalogUI.accountName(id);},date:fmtDate,
  openConversation:function(id,query){
    if(!byId[id])return false;
    projectRead={id:id,query:query};backCtx={uuid:null,scroll:0};
    if(decodeURIComponent(location.hash.slice(1))===id)route();else location.hash=id;
    return true;
  },
  clearReading:function(){projectRead=null;refreshConversationSearch(false);},
  previewSelected:function(ids){return window.pywebview.api.preview_project_export(ids);},previewText:formatExportPreview,
  exportSelected:function(ids,fingerprint){
    if(busy)return Promise.reject(new Error(t('project.busy')));
    lockButtons(true);
    return Promise.resolve().then(function(){return window.pywebview.api.export_project_md(ids,fingerprint);}).finally(function(){lockButtons(false);});
   },error:errMsg,openExportResult:openExportResult,
  active:function(value){document.getElementById('btn-project-search').classList.toggle('active',value);}});

async function refreshArchive(){
  if(searchTimer){clearTimeout(searchTimer);searchTimer=null;}
  ++searchSeq; // Replies from before the committed archive refresh are no longer valid.
  var warnings=[];
  try{setList(await window.pywebview.api.get_conversations());}catch(error){warnings.push('list');}
  try{await catalogUI.reload();}catch(error){warnings.push('catalog');}
  if(catalogUI.sidebarError())warnings.push('sidebar');
  renderTree();if(document.getElementById('export-range'))loadExportPreview();
  if(q){var result=await doSearch(q,true);if(result && result.search_warning)warnings.push('search');}
  return {warnings:warnings};
}
function catalogExport(opts){
  if (busy) return;
  lockButtons(true);
  window.pywebview.api.export_md(opts).then(function(r){
    if (r && r.cancelled){status(t('common.cancelled')+operationWarning(r));return;}
    if (!r || r.error_code){status(errMsg(r),true);return;}
    showExportResult(r);
  }).catch(function(err){status(String(err),true);}).finally(function(){lockButtons(false);});
}

function esc(s){
  return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;')
                  .replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

/* Markdown only creates image placeholders, never an automatic image resource.
   Explicit, verified local image links use the attachment reader on click. */
var localImageLinks = null; // Synchronous render context; never shared across messages.
marked.use({
  gfm: true,
  breaks: true,
  renderer: {
    html: function(token){
      if (typeof token === 'string') return esc(token);
      return esc((token && (token.raw != null ? token.raw : token.text)) || '');
    },
    link: function(token){
      var href = String(token.href || '').trim();
      var saved = localImageLinks && localImageLinks[token.href];
      if (saved) return '<a href="#" class="att" data-saved="'+esc(saved)+'">'+this.parser.parseInline(token.tokens)+'</a>';
      if (!/^https?:\/\//i.test(href) && href.charAt(0) !== '#'){
        return '<span>'+this.parser.parseInline(token.tokens)+'</span>';
      }
      return false;
    },
    image: function(token){
      var label=esc(t('conv.imageNotLoaded',{name:token.text || t('attach.kindImage')}));
      var href=String(token.href || '');
      var saved=localImageLinks && localImageLinks[href];
      if(saved)return '<a class="att image-placeholder" href="#" data-saved="'+esc(saved)+'">'+esc(token.text || t('attach.kindImage'))+'</a>';
      return /^https?:\/\//i.test(href)
        ? '<a class="image-placeholder" href="'+esc(href)+'">'+label+'</a>'
        : '<span class="image-placeholder">'+label+'</span>';
    }
  }
});
/* GPT 行内标记清理(甲案,Stone 2026-07-11):ChatGPT 导出用私用区字符做行内引用
   标记,导出后渲染上下文丢失、类型标签裸露正文(375/1378 GPT 篇受影响)。
   字符语义(源文件逐字节取证,任务书《GPT行内标记清理 v1》§一):
   · \uE200 类型 \uE202 显示文字 \uE202 URL \uE201 —— url 类还原 markdown 链接
     (还原出的 <a> 自动落入外链总闸,两轮闭环);cite/entity/filecite 等其余类型
     指向不在导出里的目标,纯噪音,抹除。
   · \uE203 … \uE204 是"被引述正文"的包裹符——内文是正常回答内容,只脱壳不删文!
   · \uE206 及未配对残片扫尾统一抹除。两段顺序不可换(先扫尾会拆出裸标签)。
   ★ 只在显示层清理:data.json 忠实保存原始标记(宪法数据保真),md 导出仍带
     原始标记(挂账 #16)。别把本函数挪进适配器——那会改写真相源。
   ★ 源码一律用 \uXXXX 显式转义——私用区字符在编辑器里不可见,裸写=不可目视的雷。 */
function cleanGptMarks(s){
  if (!/[\uE200-\uE2FF]/.test(s)) return s;   // 快路径:无标记零开销(Claude/DeepSeek 全走这)
  return s.replace(/\uE200([^\uE200\uE201]*)\uE201/g, function(_, body){
    var parts = body.split('\uE202');
    var type = parts[0] || '';
    if (type === 'url' || type === 'link_title' || type === 'link'){
      var url = '', texts = [];
      for (var i = 1; i < parts.length; i++){
        if (!url && /^https?:\/\//i.test(parts[i])) url = parts[i];
        else if (parts[i]) texts.push(parts[i]);
      }
      var label = texts.join(' ') || url;
      return url ? '[' + label + '](' + url + ')' : label;
    }
    return '';
  }).replace(/[\uE200-\uE2FF]/g, '');
}
/* GPT 指令围栏清理(同批甲案,Stone 2026-07-11):ChatGPT「画布/写作卡片」的
   :::writing{variant=… subject=…} / :::contextList 指令语法,导出后裸露。
   围栏内是真正的正文(歌词/邮件/文档)——只清三种"行":
   ① :::writing 开栏行:subject 有信息价值(邮件主题)→ 还原为加粗「主题:」行
     (标签走 t('conv.writingSubject'),conv.thinking 显示层先例);无 subject 整行删。
   ② :::contextList 开栏行删;其内部『【{"image_fetch":…}】』取图指令元数据行删
     (只删严格【{…}】整行形态,后随的标题/说明是可读内容,保留)。
   ③ 裸 ::: 闭栏行删。
   ★ 同 cleanGptMarks:只在显示层,data.json/md 不动(挂账 #16)。 */
function cleanGptDirectives(s){
  if (s.indexOf(':::') === -1) return s;
  return s
    .replace(/^:{3,}\s*writing\s*(\{[^}\n]*\})?\s*$/gm, function(_, attrs){
      var m = /subject="([^"]*)"/.exec(attrs || '');
      return (m && m[1]) ? '**' + t('conv.writingSubject') + m[1] + '**' : '';
    })
    .replace(/^:{3,}\s*contextList\s*(\{[^}\n]*\})?\s*$/gm, '')
    .replace(/^【\{[^\n]*\}】\s*$/gm, '')
    .replace(/^:{3,}\s*$/gm, '');
}
function renderMd(src, images, preserve){
  var previous=localImageLinks;
  localImageLinks=Object.assign(Object.create(null),images || {});
  try{return marked.parse(preserve ? String(src == null ? '' : src) : cleanGptDirectives(cleanGptMarks(String(src == null ? '' : src))));}
  finally{localImageLinks=previous;}
}

function fmtDate(iso){   // 屏幕日期转本地时区;年月分组/落盘目录仍 UTC(口径句在 about.desc)
  if (!iso) return '';
  var d = new Date(iso);
  if (isNaN(d.getTime())) return String(iso).slice(0, 10);   // 非法串回退旧口径
  var m = d.getMonth() + 1, dd = d.getDate();
  return d.getFullYear() + '-' + (m < 10 ? '0' + m : '' + m) + '-' + (dd < 10 ? '0' + dd : '' + dd);
}
function fmtMD(iso){ var s = fmtDate(iso); return s ? s.slice(5) : ''; }   // 侧栏树 MM-DD,与 fmtDate 同口径
function basename(p){ return String(p || '').split('/').pop(); }
function status(msg, isErr, keepSequence){
  if(!keepSequence)++statusSeq;importRefreshRetry=null;
  statusbar.hidden = !msg;
  // ⚠️ 是状态类型标记非文案,由本渲染层按 kind 加,不进任何译文串(审定表 §三.1)
  // D1b-2:写点改到 #statusbar-msg——容器 textContent 会把 × 按钮节点连根抹掉(取证 H6);
  // 单一写点不变,12 个调用点零改动
  statusMsg.textContent = msg ? ((isErr ? '⚠️ ' : '') + msg) : '';
  if(isErr && /[A-Za-z]:[\\/]/.test(msg || '')){
    var raw=String(msg),short=raw.replace(/['"]?[A-Za-z]:[\\/][^\r\n]+/g,t('error.pathInDetails'));
    statusMsg.textContent='⚠️ '+short;
    var details=document.createElement('details'),summary=document.createElement('summary'),text=document.createElement('textarea');
    details.className='status-error-details';summary.textContent=t('error.showDetails');text.value=raw;text.readOnly=true;text.setAttribute('aria-label',t('error.fullDetails'));details.append(summary,text);statusMsg.appendChild(details);
  }
  statusbar.className = 'statusbar' + (isErr ? ' err' : '');
}
// statusbar ×:只藏不清,下一条 status() 整体覆盖;title 走 data-i18n-title 由 applyI18nDom 重译
document.getElementById('statusbar-close').addEventListener('click', function(){
  ++statusSeq;importRefreshRetry=null;
  statusbar.hidden = true;
});
/* 外链总闸(挂账 #15 甲案):#main 内一切 <a> 的整窗导航一律拦截。
   hash 路由(#…)放行给既有 handler(附件 a.att/返回 .back);http/https 交系统
   默认浏览器(后端 open_external,与附件外开同一先例);其余 scheme 拦截并提示。
   renderMd 三个消费点(正文/thinking/附件预览)全在 #main 内,一个委托全覆盖。 */
mainEl.addEventListener('click', function(ev){
  var a = ev.target.closest('a');
  if (!a) return;
  var href = a.getAttribute('href') || '';
  if (!href || href.charAt(0) === '#') return;   // 路由/附件链接走既有机制
  ev.preventDefault();                            // 此外一律不许整窗导航
  if (/^https?:\/\//i.test(href)){
    window.pywebview.api.open_external(href).then(function(r){
      if (r && r.error_code) status(errMsg(r), true);
    }).catch(function(e){ status(String(e), true); });
  } else {
    status(t('error.linkBlocked'), true);
  }
});
// 写库锁:busy 是模块级真相,按钮随 renderHome 重建时以它定 disabled——
// scan/export 进行中跳走再回首页,按钮依然锁着,不因重渲染复活
var busy = true;   // 初始 true = 连接后端前禁用(原 HTML disabled 语义保留)
function lockButtons(v){
  busy = v;
  window.dispatchEvent(new CustomEvent('mca-busy',{detail:v}));
  var bm = document.getElementById('btn-merge');
  var be = document.getElementById('btn-export');
  if (bm) bm.disabled = v;
  if (be) be.disabled = v;
  var sidebarRetry=tree.querySelector('.sidebar-load-retry');if(sidebarRetry)sidebarRetry.disabled=v;
  var convExport=app.querySelector('[data-conv-export]');if(convExport)convExport.disabled=v;
  updateExportPreview();
  app.querySelectorAll('.new-account-page button,.new-account-page input,.new-account-page select').forEach(function(n){n.disabled=v;});
}
function isImportRoute(id){
  try{return id.slice(0,2)==='r/' && JSON.parse(id.slice(2)).kind==='new-account';}catch(ignore){return false;}
}
function captureImportReturn(source){
  var id=decodeURIComponent(location.hash.slice(1));
  if(isImportRoute(id))return;
  importReturn={id:id,hash:location.hash,scroll:mainEl.scrollTop,treeScroll:tree.scrollTop,source:source,
    project:projectRead,attachment:{uuid:backCtx.uuid,scroll:backCtx.scroll},query:q,input:input.value,hits:searchHits,hitsQuery:searchHitsQuery};
}
function returnFromImport(){
  if(busy)return;
  var saved=importReturn;importReturn=null;
  if(!saved){location.hash='';return;}
  if(searchTimer){clearTimeout(searchTimer);searchTimer=null;}++searchSeq;
  q=saved.query;input.value=saved.input;searchHits=saved.hits;searchHitsQuery=saved.hitsQuery;
  projectRead=saved.project;backCtx=saved.attachment;treeScrollRestore=saved.treeScroll;
  importRestore=saved;location.hash=saved.hash;
}
function restoreImportPosition(id){
  if(!importRestore || importRestore.id!==id)return;
  var saved=importRestore;importRestore=null;mainEl.scrollTop=saved.scroll;
  var target=Array.from(tree.querySelectorAll('[data-account-add]')).find(function(n){return n.dataset.accountAdd===saved.source;});
  if(target)target.focus({preventScroll:true});
}
function setList(list){
  LIST = list || [];
  exportPreview=null;++exportPreviewSeq;
  projectSearchUI.invalidate();
  byId = Object.create(null);
  LIST.forEach(function(l){ byId[l.id || l.uuid] = l; });
  var counts = Object.create(null);
  LIST.forEach(function(l){ counts[l.uuid] = (counts[l.uuid] || 0) + 1; });
  LIST.forEach(function(l){ if (counts[l.uuid] === 1) byId[l.uuid] = l; });
}

/* ---------- 设置 ---------- */
function applySettings(){
  document.documentElement.setAttribute('data-theme', SETTINGS.theme);
  document.documentElement.setAttribute('data-fontsize', SETTINGS.fontsize);
}
var settingsSaveQueue=Promise.resolve(),settingsSaveVersion=0;
function saveSettings(){
  var snapshot={theme:SETTINGS.theme,fontsize:SETTINGS.fontsize,lang:SETTINGS.lang},version=++settingsSaveVersion;
  settingsUI.setError('');
  settingsSaveQueue=settingsSaveQueue.then(function(){return window.pywebview.api.save_settings(snapshot);}).then(function(r){
    if(r && r.error_code)throw new Error(errMsg(r));
    if(version===settingsSaveVersion)settingsUI.setError('');
  }).catch(function(err){
    if(version!==settingsSaveVersion)return;
    var message=t('settings.saveFailed',{error:String(err.message || err)});settingsUI.setError(message);if(!settingsUI.isOpen())status(message,true);
  });
  return settingsSaveQueue;
}

/* ---------- i18n(2b 轮):error_code → 文案 + 语言切换 ---------- */
var ERROR_BUTTON = { emptyLibrary: 'scan.button', attachmentMissing: 'export.button' };
var vaultName = '';             // 启动时收下;applyLang 重写真实 tooltip 用
function setVaultName(name){
  vaultName = name;
  var launcher = document.getElementById('vault-name');
  launcher.querySelector('.vault-label').textContent = name || '…';
  launcher.title = t('vault.tooltip', { name: vaultName });
}
var treeScrollRestore = null;   // 一次性滚动恢复:renderTree 消费(每条 route 路径都会走到)
var mainScrollRestore = null;   // 同步视图(home/about/settings)的主区滚动恢复
var langScrollRestore = null;   // 附件视图(异步渲染)的主区滚动恢复,renderAttachView 消费

/* 后端 {error_code, detail} → 本地化文案(B 案)。未知 code 回 error.internal、
   原 code 并入 detail(§7.5 兜底,不让用户看见字面 key 名);
   返回纯文本:statusbar 走 textContent 天然安全,innerHTML 场景由调用方 esc()。 */
function errMsg(r){
  if (!r || !r.error_code) return t('common.noBackend');
  var code = String(r.error_code);
  var detail = r.detail != null ? String(r.detail) : '';
  var key = 'error.' + code;
  if (!i18nHas(key)){
    detail = detail ? detail + ' [' + code + ']' : code;
    key = 'error.internal';
  }
  var params = { detail: detail };
  if (ERROR_BUTTON[code]) params.button = t(ERROR_BUTTON[code]);
  var msg = t(key, params);
  if (key === 'error.internal' && detail) msg += ': ' + detail;   // 透传外框:detail 原样附下
  return msg+operationWarning(r);
}

/* 遍历四种 data-i18n* 属性。data-i18n 一律 textContent;
   data-i18n-html 仅 about.desc 一键,值只来自 I18N 常量表、永不拼运行时数据(XSS 闸)。 */
function applyI18nDom(){
  document.querySelectorAll('[data-i18n]').forEach(function(el){
    el.textContent = t(el.getAttribute('data-i18n'));
  });
  document.querySelectorAll('[data-i18n-title]').forEach(function(el){
    el.title = t(el.getAttribute('data-i18n-title'));
  });
  document.getElementById('btn-project-search').setAttribute('aria-label',t('project.title'));
  document.querySelectorAll('[data-i18n-placeholder]').forEach(function(el){
    el.placeholder = t(el.getAttribute('data-i18n-placeholder'));
  });
  document.querySelectorAll('[data-i18n-html]').forEach(function(el){
    el.innerHTML = t(el.getAttribute('data-i18n-html'));
  });
  // vault tooltip:兜底键会覆掉真实 vault 名,启动后以运行时值重写
  if (vaultName) document.getElementById('vault-name').title = t('vault.tooltip', { name: vaultName });
}

/* 语言切换总入口(§7.2):译 chrome、重渲染树与当前视图。状态保护:treeOpen /
   locLastChain / locSrc/locYear/locMonth / currentUuid / sortDesc / q 均为模块
   变量、一律不重置;滚动显式存取——对话视图复用 backCtx「返回现场」机制,
   附件视图走 langScrollRestore,同步视图 route 返回即赋回,树由 renderTree 消费。
   statusbar 历史消息是已发生事件的记录,不重译、不存参数。 */
function applyLang(){
  i18nSetLang(SETTINGS.lang);
  applyI18nDom();
  catalogUI.sidebar();
  syncFoldBtn();
  syncSortBtn();
  var id = decodeURIComponent(location.hash.replace(/^#/, ''));
  treeScrollRestore = tree.scrollTop;
  if (currentUuid) backCtx = { uuid: currentUuid, scroll: mainEl.scrollTop };
  else if (id.slice(0, 2) === 'a/') langScrollRestore = mainEl.scrollTop;
  else mainScrollRestore = mainEl.scrollTop;
  route();
  if (mainScrollRestore != null){ mainEl.scrollTop = mainScrollRestore; mainScrollRestore = null; }
  if(settingsUI.isOpen())settingsUI.refresh();
  projectSearchUI.refresh();
}

/* ---------- 左栏时间树 ---------- */
function buildTree(list){
  var by = {};
  list.forEach(function(c){
    var src = c.source || 'claude';   // ★ source 留缝:无字段默认 claude,
    var ym = (c.created_at || '').slice(0, 7) || UNKNOWN_YM;   // 多平台时自动多组
    var y = ym === UNKNOWN_YM ? ym : ym.slice(0, 4);
    if (!by[src]) by[src] = {};
    if (!by[src][y]) by[src][y] = {};
    if (!by[src][y][ym]) by[src][y][ym] = [];
    by[src][y][ym].push(c);
  });
  return by;
}
function openAncestors(uuid){   // active 祖先自动展开:进对话时写开 treeOpen,可再手动收
  var c = byId[uuid];
  if (!c) return;
  var src = c.source || 'claude';
  var ym = (c.created_at || '').slice(0, 7) || UNKNOWN_YM;
  var y = ym === UNKNOWN_YM ? ym : ym.slice(0, 4);
  var opened = q ? searchTreeOpen : treeOpen;
  opened['s|' + src] = true;
  opened['y|' + src + '|' + y] = true;
  opened[src + '|' + ym] = true;
}
function locateLevel(src, year, ym){   // 定位器→侧栏逐级联动:只写开选到的层,不清其他展开态,不动主区
  if (q){                              // 拍板①:定位隐式清空搜索(只清 q 与输入框)
    q = '';
    input.value = '';
    ++searchSeq;                       // 作废在飞搜索,防旧响应回刷过滤态
    searchHits = null;
    searchSrc = '';
    searchTreeOpen = {};searchTreeQuery = '';
  }
  setCollapsed(false);                 // 侧栏收起(手动/窄窗)时先展开,滚动高亮才有落点
  var newChain = ['s|' + src];         // 钻取式:链只开到所选层,深度严格对应(点平台不露月)
  var targetKey = 's|' + src;
  if (year != null){
    newChain.push('y|' + src + '|' + year);
    targetKey = 'y|' + src + '|' + year;
  }
  if (ym != null){
    var y = ym === UNKNOWN_YM ? ym : ym.slice(0, 4);
    if (newChain.indexOf('y|' + src + '|' + y) < 0) newChain.push('y|' + src + '|' + y);
    newChain.push(src + '|' + ym);
    targetKey = src + '|' + ym;
  }
  // ★收旧链:只碰定位器自己上次展开的 key,绝不遍历/清空 treeOpen(隔离硬约束)
  locLastChain.forEach(function(k){ treeOpen[k] = false; });
  newChain.forEach(function(k){ treeOpen[k] = true; });   // 先折后开,新旧重合键以开为准
  locLastChain = newChain;
  renderTree();                        // 同步重建,返回即可查 DOM
  var head = tree.querySelector('.t-group[data-key="' + targetKey + '"]>.t-head');
  if (!head && year != null && ym == null){
    // 单年平台(claude/deepseek)侧栏无年层:优雅降级到平台组头(其孩子即该年全部月)
    head = tree.querySelector('.t-group[data-key="s|' + src + '"]>.t-head');
  }
  if (!head) return;
  head.scrollIntoView({ block: 'start' });   // 滚到 #tree 视口顶部起点(补丁②);滚动容器是 #tree,主区不动
  head.classList.add('loc-flash');
  head.addEventListener('animationend', function(){
    head.classList.remove('loc-flash');
  }, { once: true });
}
function renderSearchMeta(baseHits){
  if (!searchMeta) return;
  if (!q || searchHits === null){
    searchSrc = '';
    searchMeta.hidden = true;
    searchMeta.replaceChildren();
    return;
  }
  var counts = {};
  baseHits.forEach(function(l){
    var s = l.source || 'claude';
    counts[s] = (counts[s] || 0) + 1;
  });
  if (searchSrc && !counts[searchSrc]) searchSrc = '';
  var srcs = Object.keys(counts).sort();
  var html = '<span class="search-hit-count">' + esc(t('search.hitCount', { n: baseHits.length })) + '</span>';
  if (srcs.length > 1){
    html += '<div class="search-filter-pills" role="group" aria-label="' + esc(t('search.filterPlatform')) + '">' +
      '<button type="button" class="search-pill' + (!searchSrc ? ' active' : '') + '" data-search-src="" aria-pressed="' + String(!searchSrc) + '">' +
      esc(t('search.filterAll')) + ' ' + baseHits.length + '</button>' +
      srcs.map(function(s){
        var active = searchSrc === s;
        return '<button type="button" class="search-pill' + (active ? ' active' : '') + '" data-search-src="' + esc(s) + '" aria-pressed="' + String(active) + '">' +
          esc(sourceLabel(s)) + ' ' + counts[s] + '</button>';
      }).join('') + '</div>';
  }
  searchMeta.innerHTML = html;
  searchMeta.hidden = false;
  searchMeta.querySelectorAll('[data-search-src]').forEach(function(btn){
    btn.onclick = function(){
      searchSrc = btn.dataset.searchSrc || '';
      renderTree();
    };
  });
}
function renderTree(){
  var sidebarError=catalogUI.sidebarError();
  if(sidebarError){
    if(searchMeta){searchMeta.hidden=true;searchMeta.replaceChildren();}
    tree.innerHTML='<section class="t-empty sidebar-load-error" role="alert"><p>'+esc(t('sidebar.loadFailed'))+'</p><p>'+esc(t('sidebar.loadKept'))+'</p><button type="button" class="set-btn sidebar-load-retry"'+(busy?' disabled':'')+'>'+esc(t('sidebar.reload'))+'</button><details><summary>'+esc(t('sidebar.reason'))+'</summary><pre class="sidebar-load-reason">'+esc(sidebarError)+'</pre></details></section>';
    tree.querySelector('.sidebar-load-retry').onclick=function(){
      if(busy)return;
      if(importRefreshRetry){importRefreshRetry();return;}
      var focused=document.activeElement===this,route=location.hash;
      lockButtons(true);renderTree();
      Promise.resolve().then(catalogUI.reloadSidebar).catch(function(){status(t('sidebar.loadFailed'),true);}).finally(function(){
        var restore=focused&&location.hash===route&&document.activeElement===document.body;
        lockButtons(false);renderTree();
        if(restore)(tree.querySelector('.sidebar-load-retry') || input).focus({preventScroll:true});
      });
    };
    return;
  }
  var baseHits = LIST.filter(function(l){
    // null 放行全集:窗口期(q 非空∧命中集在飞)q 的每个读者(:220 展开/:270 noMatch/本行)
    // 行为都恰好正确——「刚敲字、结果未到」本就该是全集;不押 renderTree 谁在窗口期调
    return catalogUI.filter(l) && (!q || searchHits === null || searchHits[l.id || l.uuid] === 1);
  });
  renderSearchMeta(baseHits);
  var flt = (q && searchSrc)
    ? baseHits.filter(function(l){ return (l.source || 'claude') === searchSrc; })
    : baseHits;
  var by = buildTree(flt);
  var srcs = catalogUI.sources(Object.keys(by));
  srcs.forEach(function(src){if(!by[src])by[src]={};});      // 平台组恒字母序,不随排序 toggle 翻
  // v0.9 批C尾 问题2 甲案(Stone 2026-07-12):single 特例已删——单平台也渲染组头。
  // 旧行为(单 source 省组头)曾造成:单独导入一家无平台大条目(现象)+ 定位器平台钮
  // 联动静默空操作(locateLevel 查 s| 组头 null 即 return)+ 侧栏/定位器行为矛盾,一改治三。
  var dir = sortDesc ? -1 : 1;            // 年/月/对话三层同源同向,不会错乱
  function cmp(a, b){ return a < b ? -dir : a > b ? dir : 0; }
  function isOpen(key){
    return q ? (searchTreeOpen[key] !== false) // 独立搜索折叠；新有效关键词重新展开。
             : (treeOpen[key] === true);   // 非搜索态:默认全收,手动展开才开
  }
  var h = '';
  srcs.forEach(function(src){
    var years = Object.keys(by[src]).sort(cmp);
    var multiYear = years.length > 1;     // 仅跨年组出「年」层(GPT 出,claude/deepseek 不出)
    var inner = '';
    years.forEach(function(y){
      var months = '';
      var yCnt = 0;
      Object.keys(by[src][y]).sort(cmp).forEach(function(ym){
        var key = src + '|' + ym;
        var items = by[src][y][ym].slice().sort(function(a, b){
          return cmp(a.created_at || '', b.created_at || '');
        });
        yCnt += items.length;
        months += '<div class="t-group' + (isOpen(key) ? '' : ' closed') + '" data-key="' + esc(key) + '">' +
          '<div class="t-head"><span class="t-arrow">▾</span>' +
          esc(ym === UNKNOWN_YM ? t('tree.unknownTime') : ym) +
          ' <span class="t-cnt">' + items.length + '</span></div><div class="t-items">';
        items.forEach(function(c){
          months += '<div class="t-item' + ((c.id || c.uuid) === currentUuid ? ' active' : '') +
            '" data-id="' + esc(c.id || c.uuid) + '" title="' + esc(c.name) + '">' +
            '<span class="t-date">' + esc(fmtMD(c.created_at)) + '</span>' +
            '<span class="t-name">' + esc(c.name) + '</span></div>';
        });
        months += '</div></div>';
      });
      if (multiYear){
        var ykey = 'y|' + src + '|' + y;
        inner += '<div class="t-group t-year' + (isOpen(ykey) ? '' : ' closed') + '" data-key="' + esc(ykey) + '">' +
          '<div class="t-head"><span class="t-arrow">▾</span>' +
          esc(y === UNKNOWN_YM ? t('tree.unknownTime') : y) +
          ' <span class="t-cnt">' + yCnt + '</span></div>' +
          '<div class="t-items">' + months + '</div></div>';
      } else {
        inner += months;
      }
    });
    var skey = 's|' + src;
    h += '<div class="t-group t-src' + (isOpen(skey) ? '' : ' closed') + '" data-key="' + esc(skey) + '">' +
      '<div class="t-head"><span class="t-arrow">▾</span>' +
      ('<button type="button" class="source-base'+(src==='claude'?' claude-base':'')+(catalogUI.allSelected(src)?' active':'')+'" aria-pressed="'+String(catalogUI.allSelected(src))+'" data-source-base="'+esc(src)+'"'+(src==='claude'?' data-claude-base':'')+'>' + esc(catalogUI.sourceName(src)) + '</button>' + catalogUI.tabs(src)) + '</div>' +
      '<div class="t-items">' + inner + '</div></div>';
  });
  if (!flt.length){
    var content = catalogUI.hasContent();
    var emptyKey = content === null ? 'common.loading' : q ? 'tree.noMatch'
      : !content ? 'tree.emptyLib' : LIST.length ? 'tree.emptyScope' : 'tree.noConversations';
    h += '<div class="t-empty">' + t(emptyKey, {q:esc(q),button:t('scan.button')}) + '</div>';
  }
  tree.innerHTML = h;
  catalogUI.bindTabs(tree);
  tree.querySelectorAll('.t-head').forEach(function(el){
    el.addEventListener('click', function(){
      var g = el.parentElement;
      var closed = !g.classList.contains('closed');
      g.classList.toggle('closed', closed);
      (q ? searchTreeOpen : treeOpen)[g.getAttribute('data-key')] = !closed;
      syncFoldBtn();
    });
  });
  tree.querySelectorAll('.t-item').forEach(function(el){
    el.addEventListener('click', function(){
      projectRead=null;refreshConversationSearch(false);
      location.hash = el.getAttribute('data-id');
    });
  });
  syncFoldBtn();
  if (treeScrollRestore != null){   // applyLang 的一次性滚动恢复(重渲染会清零)
    tree.scrollTop = treeScrollRestore;
    treeScrollRestore = null;
  }
}
/* ---------- 首页时间轴定位器(平台→年→月,数据与侧栏同源 buildTree 全量现算) ---------- */
function renderLocator(){
  if (!LIST.length) return '';
  var by = buildTree(LIST);
  var srcs = catalogUI.sources(Object.keys(by));
  srcs.forEach(function(src){if(!by[src])by[src]={};});   // 动态生成:有几个平台长几个,零占位
  if (locSrc && !by[locSrc]){ locSrc = null; locYear = null; locMonth = null; }   // 拍板③:重绘校验,切片失效即重置
  if (locYear && (!locSrc || !by[locSrc][locYear])) locYear = null;
  if (locMonth && (!locSrc || !locYear || !by[locSrc][locYear] || !by[locSrc][locYear][locMonth])) locMonth = null;
  var h = '<div class="home-locator"><div class="hc-title">' + esc(t('locator.title')) + '</div>' +
          '<div class="loc-row">';
  srcs.forEach(function(src){
    var n = 0;
    Object.keys(by[src]).forEach(function(y){
      Object.keys(by[src][y]).forEach(function(ym){ n += by[src][y][ym].length; });
    });
    h += '<button class="loc-btn' + (src === locSrc ? ' on' : '') + '" data-loc-src="' + esc(src) + '">' +
         esc(SOURCE_LABEL[src] || src) + ' <span class="loc-cnt">' + n + '</span></button>';
  });
  h += '</div>';
  if (locSrc){                          // 拍板②:单选项也仍需点一下,无跳级分支
    h += '<div class="loc-row">';
    Object.keys(by[locSrc]).sort().reverse().forEach(function(y){
      var n = 0;
      Object.keys(by[locSrc][y]).forEach(function(ym){ n += by[locSrc][y][ym].length; });
      h += '<button class="loc-btn' + (y === locYear ? ' on' : '') + '" data-loc-year="' + esc(y) + '">' +
           esc(y === UNKNOWN_YM ? t('tree.unknownTime') : y) + ' <span class="loc-cnt">' + n + '</span></button>';
    });
    h += '</div>';
  }
  if (locSrc && locYear){
    h += '<div class="loc-row">';
    // 月份固定正序 01→12(日历直觉),与侧栏 ⇅ 排序互相独立;年份行维持倒序不动
    Object.keys(by[locSrc][locYear]).sort().forEach(function(ym){
      var m = ym === UNKNOWN_YM ? t('tree.unknownTime') : ym.slice(5);
      h += '<button class="loc-btn' + (ym === locMonth ? ' on' : '') + '" data-loc-ym="' + esc(ym) + '">' +
           esc(m) + ' <span class="loc-cnt">' + by[locSrc][locYear][ym].length + '</span></button>';
    });
    h += '</div>';
  }
  return h + '</div>';
}
function bindLocator(){
  app.querySelectorAll('[data-loc-src]').forEach(function(b){
    b.addEventListener('click', function(){
      var s = b.getAttribute('data-loc-src');
      var cancel = (locSrc === s);   // 再点同平台=取消回一级;取消不联动侧栏(细则①)
      locSrc = cancel ? null : s;
      locYear = null;
      locMonth = null;
      renderHome();
      if (!cancel) locateLevel(locSrc);
    });
  });
  app.querySelectorAll('[data-loc-year]').forEach(function(b){
    b.addEventListener('click', function(){
      var y = b.getAttribute('data-loc-year');
      var cancel = (locYear === y);
      locYear = cancel ? null : y;
      locMonth = null;
      renderHome();
      if (!cancel) locateLevel(locSrc, locYear);
    });
  });
  app.querySelectorAll('[data-loc-ym]').forEach(function(b){
    b.addEventListener('click', function(){
      var ym = b.getAttribute('data-loc-ym');
      if (locMonth === ym){          // 细则②:再点同月=撤销定位(收月一键,链记录降级为平台+年)
        locMonth = null;
        treeOpen[locSrc + '|' + ym] = false;
        locLastChain = ['s|' + locSrc, 'y|' + locSrc + '|' + locYear];
        renderTree();
        renderHome();
        return;
      }
      locMonth = ym;
      renderHome();
      locateLevel(locSrc, locYear, ym);
    });
  });
}

/* ---------- 主区视图 ---------- */
function renderHome(){
  currentUuid = null;
  // ↓ 定稿 lockup(唯一引用点):合成 SVG,M 墨金 + 文字全 outline,色值烘死不随主题变
  // v0.9 批A A-4:按当前语言切中英两版(en 版含 slogan,全文唯一真相源在 SVG 内、
  // 无句点;applyLang→route→renderHome 已保证切语言即重绘,零新钩子)
  var lockup = i18nGetLang() === 'en' ? 'assets/lockup-mark-eng.svg' : 'assets/lockup-mark.svg';
  var h = '<div class="home">' +
    '<div class="home-lockup">' +
    '<img id="app-logo" src="' + lockup + '" alt="' + APP_NAME_EN + ' ' + APP_NAME + '">' +
    '</div>';
  if (!LIST.length){
    var content = catalogUI.hasContent();
    h += '<div class="home-card">' + t(content === null ? 'common.loading'
      : content ? 'home.materialsGuide' : 'home.emptyGuide', {button:t('scan.button')}) + '</div>';
  }
  h += renderLocator();   // 时间轴定位器:馆藏卡与操作台之间(空库时自身返回空串)
  // 首页操作台(V0.3 二批搬家;v0.9 批D 甲案:导出钮开合胶囊选择行,每级可停)
  h += '<div class="home-actions">' +
       '<button id="btn-merge" class="toolbtn" title="' + esc(t('scan.tip')) + '"' + (busy ? ' disabled' : '') + '>' + t('scan.button') + '</button>' +
       '<button id="btn-export" class="toolbtn" title="' + esc(t('export.pickTip')) + '"' + (busy ? ' disabled' : '') + '>' + t('export.button') + '</button>' +
       '</div>';
  if (exportSel){
    // 导出区 = 定位器同款 panel(1.1 复用 .home-locator/.hc-title/.loc-row 三类,
    // 不新造样式,防两框日后漂移);三排纵向且左缘同缩进(1.2,.loc-row 天然左对齐);
    // 月胶囊只显 MM(面板年月不重复;data-exp-ym 值仍全名,后端参数与目录编码不动)
    h += '<div class="home-locator export-range" id="export-range">' +
         '<div class="hc-title">' + t('export.rangeLabel') + '</div>' +
         '<div class="loc-row">' +
         '<button class="loc-btn' + (!exportSel.src ? ' on' : '') + '" data-exp-all="1">' + t('export.rangeAll') + '</button>';
    catalogUI.exportSources().forEach(function(s){
      h += '<button class="loc-btn' + (exportSel.src === s ? ' on' : '') + '" data-exp-src="' + esc(s) + '">' +
           esc(SOURCE_LABEL[s] || s) + '</button>';
    });
    h += '</div>';
    if (exportSel.src){
      h += '<div class="loc-row">';
      expYears(exportSel.src).forEach(function(y){
        h += '<button class="loc-btn' + (exportSel.year === y ? ' on' : '') + '" data-exp-year="' + esc(y) + '">' +
             esc(y === UNKNOWN_YM ? t('tree.unknownTime') : y) + '</button>';
      });
      h += '</div>';
    }
    if (exportSel.src && exportSel.year && exportSel.year !== UNKNOWN_YM){
      h += '<div class="loc-row">';
      expMonths(exportSel.src, exportSel.year).forEach(function(m){
        h += '<button class="loc-btn' + (exportSel.month === m ? ' on' : '') + '" data-exp-ym="' + esc(m) + '">' + esc(m.slice(5)) + '</button>';
      });
      h += '</div>';
    }
    h += '<p class="export-preview" id="export-preview" aria-live="polite"></p><div class="loc-row">' +
         '<button id="btn-export-go" class="toolbtn" disabled title="' + esc(t('export.tip', { scope: selScopeLabel() })) + '">' + t('export.start') + '</button>' +
         '<button id="btn-export-cancel" class="toolbtn">' + t('export.cancelSel') + '</button></div></div>';
  }
  app.innerHTML = h + '</div>';
  document.getElementById('btn-merge').addEventListener('click', onMerge);
  document.getElementById('btn-export').addEventListener('click', onExport);
  if (exportSel){
    // 选择行事件(重绘式交互,与定位器同族:改 exportSel → renderHome)
    app.querySelectorAll('[data-exp-all]').forEach(function(b){
      b.addEventListener('click', function(){
        exportSel = { src: null, year: null, month: null };
        renderHome();
      });
    });
    app.querySelectorAll('[data-exp-src]').forEach(function(b){
      b.addEventListener('click', function(){
        var s = b.getAttribute('data-exp-src');
        exportSel = { src: exportSel.src === s ? null : s, year: null, month: null };
        renderHome();
      });
    });
    app.querySelectorAll('[data-exp-year]').forEach(function(b){
      b.addEventListener('click', function(){
        var y = b.getAttribute('data-exp-year');
        exportSel.year = exportSel.year === y ? null : y;
        exportSel.month = null;
        renderHome();
      });
    });
    app.querySelectorAll('[data-exp-ym]').forEach(function(b){
      b.addEventListener('click', function(){
        var m = b.getAttribute('data-exp-ym');
        exportSel.month = exportSel.month === m ? null : m;
        renderHome();
      });
    });
    document.getElementById('btn-export-go').addEventListener('click', function(){
      doExport(selOpts());
    });
    document.getElementById('btn-export-cancel').addEventListener('click', function(){
      exportSel = null;
      exportPreview=null;++exportPreviewSeq;
      renderHome();
    });
    loadExportPreview();
  }
  bindLocator();
}

function hasGeminiUI(){return true;}
function geminiTime(value){
  var date=new Date(value);
  var text=Number.isNaN(date.getTime())?value:date.toLocaleString(SETTINGS.lang==='en'?'en-US':'zh-CN',{hour12:false});
  return '<time datetime="'+esc(value)+'" title="'+esc(value)+'">'+esc(text)+'</time>';
}
function geminiCounts(counts,group){
  var keys=Object.keys(counts || {});
  return keys.filter(function(key){return Number.isSafeInteger(counts[key]);}).map(function(key){
    return t('gemini.count.'+group+'.'+key)+' '+counts[key];
  }).join(' · ');
}
function geminiFile(b){
  var state=b.gemini_reference.status;
  var label=esc(b.name);
  return '<div class="attach">📎 '+(b.saved?'<a href="#" class="att" data-saved="'+esc(b.saved)+'">'+label+'</a>':label)+
    ' · '+esc(t('gemini.file.'+state))+'</div>';
}
function geminiLinks(links){
  return links.map(function(link){
    return '<li><a href="#'+esc(link.id)+'" data-gemini-conversation>'+esc(link.key)+'</a></li>';
  }).join('');
}
function bindAttachmentLinks(routeId){
  app.querySelectorAll('a.att').forEach(function(a){
    a.onclick=function(ev){
      ev.preventDefault();backCtx={uuid:routeId,scroll:mainEl.scrollTop};
      location.hash='a/'+encodeURIComponent(a.dataset.saved);
    };
  });
}

function convToMarkdown(c){
  var lines = ['# ' + (c.name || t('project.untitled'))];
  var meta = [sourceLabel(c.source || 'claude') + ' · ' + catalogUI.accountName(c.account_id)];
  if (c.created_at) meta.push(fmtDate(c.created_at));
  if (c.updated_at && c.updated_at !== c.created_at) meta.push(fmtDate(c.updated_at));
  lines.push('', '> ' + meta.join(' · '), '');
  (c.messages || []).forEach(function(m){
    var heading = m.sender === 'human' ? '## Me' : '## ' + sourceLabel(c.source || 'claude');
    var parts = [];
    (m.blocks || []).forEach(function(b){
      if (b.t === 'text'){
        var txt = b.gemini_html ? b.gemini_html.markdown : b.text;
        if (txt) parts.push(txt);
      } else if (b.t === 'thinking' && b.text){
        parts.push('<details>\n<summary>' + t('conv.thinking') + '</summary>\n\n' + b.text + '\n</details>');
      } else if (b.t === 'tool'){
        parts.push('> 🔧 ' + (b.name || 'tool'));
      } else if (b.t === 'created_file'){
        parts.push('> 📎 ' + (basename(b.path) || b.saved || 'file') + (b.description ? ' — ' + b.description : ''));
      } else if (b.t === 'artifact'){
        parts.push('> 🎨 artifact: ' + (b.saved || b.name || 'artifact'));
      } else if (b.t === 'file'){
        parts.push('> 📎 ' + (b.name || b.saved || 'file'));
      }
    });
    (m.atts || []).forEach(function(n){ parts.push('> 📎 ' + n); });
    if (parts.length) lines.push(heading, '', parts.join('\n\n'), '');
  });
  return lines.join('\n').trim() + '\n';
}
function fallbackCopyText(text){
  var ta = document.createElement('textarea');
  ta.value = text;
  ta.style.position = 'fixed';
  ta.style.opacity = '0';
  document.body.appendChild(ta);
  ta.select();
  var ok = false;
  try { ok = document.execCommand('copy'); } catch (ignore) {}
  ta.remove();
  return ok;
}
function copyConvMarkdown(c){
  var md = convToMarkdown(c);
  var done = function(ok){ status(t(ok ? 'conv.copied' : 'conv.copyFailed'), !ok); };
  if (navigator.clipboard && navigator.clipboard.writeText){
    navigator.clipboard.writeText(md).then(function(){ done(true); }, function(){ done(fallbackCopyText(md)); });
  } else {
    done(fallbackCopyText(md));
  }
}
function exportSingleConversation(id){
  if (busy || !id || !window.pywebview || typeof window.pywebview.api.export_project_md !== 'function') return;
  lockButtons(true);
  status(t('export.running'));
  window.pywebview.api.export_project_md([id]).then(function(r){
    lockButtons(false);
    if (r && r.cancelled){ status(t('common.cancelled') + operationWarning(r)); return; }
    if (!r || r.error_code){ status(t('export.failed', { error: errMsg(r) }), true); return; }
    showExportResult(r);
  }).catch(function(err){ lockButtons(false); status(String(err), true); });
}

function renderConvBody(c){
  var dates=[];
  if(c.created_at)dates.push(fmtDate(c.created_at));
  if(c.updated_at)dates.push(t('conv.updatedAt', { date: fmtDate(c.updated_at) }).replace(/^·\s*/,''));
  var h = '<header class="conv-header"><h1 class="conv-title' + (c.source==='gemini'?' gemini-title':'') + '">' + esc(c.name) + '</h1>' +
          '<div class="conv-meta">' + (dates.length?'<span class="conv-dates">'+dates.join(' · ')+'</span>':'') +
          '<span class="reader-source">' + catalogUI.badge(c) + '</span>' +
          '<span class="conv-actions"><button type="button" class="set-btn conv-copy-btn" data-conv-copy>' + esc(t('conv.copyMarkdown')) + '</button>' +
          '<button type="button" class="set-btn conv-export-btn" data-conv-export' + (busy ? ' disabled' : '') + '>' + esc(t('conv.exportSingle')) + '</button></span></div></header>';
  (c.messages || []).forEach(function(m){
    var body = '';
    var images=m.local_images || {};
    (m.blocks || []).forEach(function(b){
      if (b.t === 'text') {
        var text = c.source === 'gemini' && !b.gemini_html
          ? '<p class="gemini-plain">' + esc(b.text) + '</p>'
          : renderMd(b.gemini_html ? b.gemini_html.markdown : b.text, images, c.source === 'gemini');
        body += '<div class="conv-text">' + text + '</div>';
      }
      else if (b.t === 'thinking')
        body += '<details class="think"><summary>' + t('conv.thinking') + '</summary><div class="conv-text">' +
                renderMd(b.text, images) + '</div></details>';
      else if (b.t === 'tool') body += '<div class="tool">🔧 ' + esc(b.name) + '</div>';
      else if (b.history_reference)
        body += '<div class="attach">📎 ' + esc(b.name || basename(b.path) || t('conv.attachmentLabel')) + ' · ' + esc(t('claude.referenceMissing')) + '</div>';
      else if (b.t === 'created_file'){
        // {link} 是 <a> HTML 片段、{desc} 已内嵌 esc——t() 不转义正是为了这里(§7.1.1)
        var fLink = '<a href="#" class="att" data-saved="' + esc(b.saved || '') + '">' +
                    esc(basename(b.path) || b.saved || '') + '</a>';
        var fDesc = b.description ? '<span class="attach-desc"> —— ' + esc(b.description) + '</span>' : '';
        body += '<div class="attach">' + t('conv.createdFile', { link: fLink, desc: fDesc }) + '</div>';
      }
      else if (b.t === 'artifact')
        body += '<div class="attach">🎨 artifact → <a href="#" class="att" data-saved="' +
                esc(b.saved || '') + '">' + esc(b.saved || '') + '</a></div>';
      else if (b.t === 'file'){
        if(b.user_confirmed && images[b.source_url]===b.saved && b.saved)return;
        if(b.gemini_reference)body+=geminiFile(b);
        else body += '<div class="attach">📎 ' + (b.saved ? '<a href="#" class="att" data-saved="' + esc(b.saved) + '">' + esc(b.name) + '</a>' :
          esc(b.name) + ' · ' + esc(t(b.claude_reference?'claude.referenceMissing':'grok.missingFile'))) + '</div>';
      }
    });
    (m.atts || []).forEach(function(n){
      body += '<div class="attach">' + t('conv.attachment', { name: esc(n) }) + '</div>';
    });
    var refs = (m.grok && m.grok.cited_web_search_results || []).filter(function(r){return r && typeof r.url === 'string' && /^https?:\/\//i.test(r.url);});
    if(refs.length)body += '<details class="grok-references"><summary>' + t('grok.references') + '</summary><ul>' + refs.map(function(r){
      return '<li><a href="' + esc(r.url) + '">' + esc(r.title || r.url) + '</a></li>';
    }).join('') + '</ul></details>';
    if(c.source==='gemini' && m.gemini && ['not_exported','no_visible_content','media_only'].includes(m.gemini.reply_state))body+='<p class="gemini-state">'+esc(t('gemini.'+m.gemini.reply_state))+'</p>';
    if (body) h += '<div class="msg ' + (m.sender === 'human' ? 'human' : 'assistant') + '">' + body + '</div>';
  });
  if(c.source==='gemini'){
    var metadata=c.gemini || {};
    if((metadata.unassigned_files || []).length)h+='<section class="gemini-evidence"><h2>'+esc(t('gemini.unassigned'))+'</h2>'+metadata.unassigned_files.map(geminiFile).join('')+'</section>';
  }
  return h;
}

function renderConvView(uuid){
  var request = ++viewSeq;
  currentUuid = null; currentConv = null; currentSummary = '';
  app.innerHTML = '<div class="empty">' + t('common.loading') + '</div>';
  window.pywebview.api.get_conversation(uuid).then(function(c){
    if (request !== viewSeq) return;
    if (!c){ renderHome(); return; }
    if (c.error_code){app.textContent=errMsg(c);return;}
    currentUuid = uuid;
    currentConv = c;
    if(!projectRead || projectRead.id!==uuid)catalogUI.reveal(c);
    currentSummary = c.summary || '';
    openAncestors(uuid);
    app.innerHTML = renderConvBody(c);
    // 📎 → 记下现场,跳附件页(#a/ 路由)
    bindAttachmentLinks(uuid);
    var copyBtn = app.querySelector('[data-conv-copy]');
    if (copyBtn) copyBtn.onclick = function(){ copyConvMarkdown(c); };
    var exportBtn = app.querySelector('[data-conv-export]');
    if (exportBtn) exportBtn.onclick = function(){ exportSingleConversation(c.id || uuid); };
    // 从附件页返回 → 恢复离开时的阅读位置;否则回顶
    var returning = backCtx.uuid === uuid;
    var returnScroll = returning ? backCtx.scroll : 0;
    if (returning){
      backCtx = { uuid: null, scroll: 0 };
    } else {
      mainEl.scrollTop = 0;
    }
    refreshConversationSearch(!returning);
    if(returning)mainEl.scrollTop=returnScroll;
    renderTree();   // 刷新左栏高亮
    restoreImportPosition(uuid);
  });
}

function refreshConversationSearch(scroll){
  if (!currentUuid || !app.querySelector('.conv-title')) return;
  var project=projectRead && projectRead.id===currentUuid;
  conversationSearch.update(project?projectRead.query:q, {id:currentUuid, summary:currentSummary,
    label:project?t('project.readQuery',{q:projectRead.query}):'',
    hit:project || (searchHitsQuery === q && searchHits && searchHits[currentUuid] === 1),
    scroll:scroll});
}

function renderAttachView(saved){
  var request = ++viewSeq;
  app.innerHTML = '<div class="empty">' + t('common.loading') + '</div>';
  window.pywebview.api.read_attachment(saved).then(function(r){
    if (request !== viewSeq) return;
    var backHref = '#' + (backCtx.uuid || '');
    var head = '<a class="back" href="' + esc(backHref) + '">' + t(backCtx.geminiAccount?'gemini.backToActivities':'attach.back') + '</a>';
    if (!r){ app.innerHTML = head + '<div class="att-err">⚠️ ' + t('common.noBackend') + '</div>'; return; }
    if (r.error_code){
      app.innerHTML = head + '<div class="att-err" style="margin-top:14px">⚠️ ' +
                      esc(errMsg(r)) + '</div>';
      return;
    }
    if (r.kind === 'binary'){   // 不占主区:外部打开并自动退回对话
      window.pywebview.api.open_attachment(saved).then(function(r2){
        if(request!==viewSeq)return;
        if (r2 && r2.error_code) status(errMsg(r2), true);
        else status(t('attach.openedExternal', { name: r.name || saved }));
        history.back();
      });
      return;
    }
    var h = head + '<h1 class="att-title">📎 ' + esc(r.name || '') + '</h1>' +
            '<div class="att-meta">' +
            t('attach.meta', { kind: r.kind === 'markdown' ? 'Markdown'
                                   : r.kind === 'text' ? t('attach.kindText') : t('attach.kindImage') }) +
            '</div>';
    if (r.kind === 'markdown') h += '<div class="att-md">' + renderMd(r.content) + '</div>';
    else if (r.kind === 'text') h += '<pre class="att-pre">' + esc(r.content) + '</pre>';
    else if (r.kind === 'image') h += '<img class="att-img" src="' + esc(r.src) + '">';
    app.innerHTML = h;
    mainEl.scrollTop = langScrollRestore != null ? langScrollRestore : 0;   // 语言切换时保留阅读位置
    langScrollRestore = null;
    currentUuid = null;
    renderTree();
    restoreImportPosition('a/'+saved);
  });
}

function renderAbout(){
  currentUuid = null;
  app.innerHTML =
    '<div class="panel"><h2>' + t('about.title') + '</h2>' +
    // 品牌行不译但模板化:两名恒定,语序随语言变(zh 中文名在前 / en 英文名在前)
    '<p>' + t('about.brandLine', { nameZh: APP_NAME, nameEn: APP_NAME_EN }) +
    '<br>' + t('about.version', { version: esc(APP_VERSION) }) +
    '<br>' + esc(COPYRIGHT) + '</p></div>';
    // about-slot 已删(v0.9 批A A-3:§5.7 不摆空壳——为不存在的功能占位,删除是回归宪法)
  renderTree();
}

/* ---------- 路由(四种 hash:空/uuid/a/附件/about/settings) ---------- */
function route(){
  if(vaultUI && vaultUI.context()){
    var token=vaultUI.context(),saved=history.state;
    if(saved && saved.vaultContext && saved.vaultContext!==token)
      history.replaceState({vaultContext:token},'',location.pathname+location.search);
    else history.replaceState(Object.assign({},saved||{},{vaultContext:token}),'',location.href);
  }
  if (!window.pywebview) return;
  var requested=decodeURIComponent(location.hash.replace(/^#/,''));
  // Old 1.6 activity routes redirect cleanly to home.
  if(requested.slice(0,2)==='g/'){
    requested='';
    history.replaceState(history.state,'',location.pathname+location.search);
  }
  if(requested==='settings'){
    history.replaceState(vaultUI && vaultUI.context()?{vaultContext:vaultUI.context()}:null,'','#'+settingsLastRoute);
    if(!app.children.length){renderHome();renderTree();}
    settingsUI.open();return;
  }
  settingsLastRoute=requested;
  if(!isImportRoute(requested))importReturn=null;
  if(importRestore && importRestore.id!==requested)importRestore=null;
  ++viewSeq;
  currentUuid = null; currentConv = null; currentSummary = '';
  // v0.9 批D 收尾(Stone 形式修正 3):视图切换即收提示条——首页的导入/导出结果条
  // 不跟进阅读/设置视图(点 × 之外的第二条出路;同一视图内的 status() 不受影响)
  ++statusSeq;importRefreshRetry=null;statusbar.hidden = true;
  var id = requested;
  if(projectRead && id!==projectRead.id && id.slice(0,2)!=='a/')projectRead=null;
  catalogUI.leave(id);
  if (catalogUI.render(id,q)) { /* Catalog views reuse the same Markdown and search navigator. */ }
  else if (id === 'about') renderAbout();
  else if (id.slice(0, 2) === 'a/') renderAttachView(id.slice(2));
  else if (id && byId[id]) renderConvView(byId[id].id || id);
  else { renderHome(); renderTree(); }
  if(id.slice(0,2)!=='a/' && !(id && byId[id]))restoreImportPosition(id);
  // 高亮同步:首页导航项 + ?/⚙(toggle 关闭时随之熄灭)
  document.getElementById('nav-home').classList.toggle('active', !id);
  document.getElementById('btn-help').classList.toggle('active', id === 'about');
  document.getElementById('btn-settings').classList.toggle('active', settingsUI.isOpen());
}

/* ---------- 侧栏收缩(手动 + 窄窗自动) ---------- */
function setCollapsed(v){
  layout.classList.toggle('collapsed', v);
  btnExpand.hidden = !v;
}
btnCollapse.addEventListener('click', function(){ setCollapsed(true); });
btnExpand.addEventListener('click', function(){ setCollapsed(false); });
// 断点 700:高缩放屏(如 210%)下 1150 物理宽仅约 811 CSS px,900 会导致进门即收
var mq = window.matchMedia('(max-width: 700px)');
if (mq.addEventListener) mq.addEventListener('change', function(e){ setCollapsed(e.matches); });
setCollapsed(mq.matches);

/* ---------- 左栏交互 ---------- */
/* 搜索(D1a):后端 Api.search 接管匹配,前端只产针(trim+toLowerCase,旧分工不变)。
   非空键入不立即重渲染,响应到达才重渲(防抖 50ms + 往返 ≈52ms);
   失败规格:searchHits 保持原值、树不动,statusbar 报错,下一次击键自愈。 */
function doSearch(qq,quiet){
  if(searchTimer){clearTimeout(searchTimer);searchTimer=null;}
  var seq = ++searchSeq;
  catalogUI.search(qq);
  return window.pywebview.api.search(qq).then(function(uuids){
    if (seq !== searchSeq || qq !== q) return;   // 旧归档或旧关键词的响应不覆盖当前结果。
    if (searchTreeQuery !== qq){searchTreeOpen = {};searchTreeQuery = qq;}
    searchHits = {};
    searchHitsQuery = qq;
    (uuids || []).forEach(function(u){ searchHits[u] = 1; });
    renderTree();
    refreshConversationSearch(false);
    catalogUI.highlight(qq,false);
  }).catch(function(e){
    if (seq !== searchSeq || qq !== q) return;   // 过期错误同样丢弃
    if(!quiet)status(String(e), true);
    return {search_warning:true};    // A failed search never reverses a completed import.
  });
}
input.addEventListener('input', function(){
  projectRead=null;
  q = input.value.trim().toLowerCase();
  refreshConversationSearch(true);
  catalogUI.highlight(q,true);
  if (searchTimer) clearTimeout(searchTimer);
  if (!q){                 // 空查询:不发请求,本地即时回全集(与旧行为同构)
    ++searchSeq;           // 作废在飞请求
    searchHits = null;
    searchHitsQuery = '';
    searchSrc = '';
    searchTreeOpen = {};searchTreeQuery = '';
    catalogUI.search('');
    renderTree();
    return;
  }
  searchTimer = setTimeout(function(){
    if (!window.pywebview) return;   // 纪律:api 只在 pywebviewready 后
    doSearch(q);
  }, 50);
});
input.addEventListener('keydown', function(ev){
  if (ev.key === 'Enter' && q && (currentUuid || location.hash.indexOf('r%2F') !== -1 || location.hash.indexOf('#r/') === 0) && conversationSearch.move(ev.shiftKey ? -1 : 1)){
    ev.preventDefault();
  }
});
document.getElementById('nav-home').addEventListener('click', function(){
  location.hash = '';
});

/* 树顶两 toggle(侧栏打磨轮):全折叠/展开 + 排序方向,均纯内存不持久 */
var btnFold = document.getElementById('btn-fold');
var btnSort = document.getElementById('btn-sort');
var SVG_FOLD = '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m7 20 5-5 5 5"/><path d="m7 4 5 5 5-5"/></svg>';
var SVG_UNFOLD = '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m7 9 5-5 5 5"/><path d="m7 15 5 5 5-5"/></svg>';
function syncFoldBtn(){
  var anyOpen = !!tree.querySelector('.t-group:not(.closed)');
  btnFold.innerHTML = anyOpen ? SVG_FOLD : SVG_UNFOLD;
  btnFold.title = anyOpen ? t('fold.collapseAll') : t('fold.expandAll');
}
btnFold.addEventListener('click', function(){
  if (tree.querySelector('.t-group:not(.closed)')){   // 有展开 → 全折叠
    if (q){   // B 案:搜索态写显式 false,才能压过「搜索默认展开」真收起
      tree.querySelectorAll('.t-group').forEach(function(g){
        searchTreeOpen[g.getAttribute('data-key')] = false;
      });
    } else {  // 非搜索态:清空≡默认全收,不留 false 残留污染后续搜索的默认展开
      treeOpen = {};
    }
  } else {                                            // 全折叠 → 全展开(1426 全铺,预期行为)
    tree.querySelectorAll('.t-group').forEach(function(g){
      (q ? searchTreeOpen : treeOpen)[g.getAttribute('data-key')] = true;
    });
  }
  renderTree();
});
// 排序图标(口径表,任务书样例作废):正序=左上右下 ↑↓;倒序=左下右上 ↓↑
var SVG_SORT_ASC = '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M8 4v16"/><path d="m4 8 4-4 4 4"/><path d="M16 4v16"/><path d="m12 16 4 4 4-4"/></svg>';
//  ↑↓ = 左列竖线 / 左列顶部▲向上 / 右列竖线 / 右列底部▼向下
var SVG_SORT_DESC = '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M8 4v16"/><path d="m4 16 4 4 4-4"/><path d="M16 4v16"/><path d="m12 8 4-4 4 4"/></svg>';
//  ↓↑ = 左列竖线 / 左列底部▼向下 / 右列竖线 / 右列顶部▲向上
function syncSortBtn(){
  btnSort.innerHTML = sortDesc ? SVG_SORT_DESC : SVG_SORT_ASC;
  btnSort.title = sortDesc ? t('sort.desc') : t('sort.asc');
}
syncSortBtn();   // 页面加载即同步;HTML 里的 ⇅ 仅作 JS 失效兜底
btnSort.addEventListener('click', function(){
  sortDesc = !sortDesc;
  syncSortBtn();
  renderTree();
});

/* ?/⚙ toggle(V0.3 二批):已在该面板时再点同钮 → 关闭并回打开前的视图。
   用「记来源 hash」而非 history.back():来源确定,不依赖历史栈。 */
var panelReturn = '';
function togglePanel(name){
  var cur = decodeURIComponent(location.hash.replace(/^#/, ''));
  if (cur === name){
    location.hash = panelReturn;
    return;
  }
  if (cur !== 'about' && cur !== 'settings') panelReturn = cur;  // 面板互切不覆盖来源
  location.hash = name;
}
document.getElementById('btn-help').addEventListener('click', function(){
  togglePanel('about');
});
document.getElementById('btn-settings').addEventListener('click', function(){
  settingsUI.open();
});
document.getElementById('btn-project-search').addEventListener('click', function(){
  if(window.pywebview)projectSearchUI.open();
});

/* 扫描合并 / 导出 md(V0.3 二批:挂载点搬到首页,逻辑原样;写库锁见 lockButtons) */
function onNewClaudeAccount(label){
  if (busy) return;
  lockButtons(true);
  var button = app.querySelector('.new-account-form button');
  if (button) button.disabled = true;
  status(t('scan.running'));
  diagnosticCall('scan_new_claude_account',[label]).then(importResultHandler())
    .catch(function(e){status(String(e),true);lockButtons(false);})
    .finally(function(){if(button && button.isConnected)button.disabled=busy;});
}
function onImportTarget(options){
  if(busy)return;
  lockButtons(true);status(t('scan.running'));
  diagnosticCall('scan_import',[options]).then(importResultHandler())
    .catch(function(e){status(String(e),true);lockButtons(false);});
}
function onMerge(){
  lockButtons(true);   // 写库期间双按钮全锁
  status(t('scan.running'));
  if(typeof window.pywebview.api.scan_import==='function'){
    diagnosticCall('scan_import',[]).then(importResultHandler()).catch(function(e){status(String(e),true);lockButtons(false);});return;
  }
  catalogUI.chooseImport().then(function(aid){
    if (aid === null){lockButtons(false);status(t('common.cancelled'));return;}
    return diagnosticCall('scan_and_merge',[aid]).then(importResultHandler());
  }).catch(function(e){ status(String(e), true); lockButtons(false); });
}

function importResultHandler(){
  var version=statusSeq,origin=location.hash;
  function current(){return version===statusSeq && origin===location.hash;}
  return function handleMergeResult(r){
    if(r && r.needs_accounts){
      return catalogUI.chooseTargets(r).then(function(result){
        if(!result){
          var api=window.pywebview.api;
          return (typeof api.cancel_import_plan==='function'?api.cancel_import_plan(r.token):Promise.resolve({cancelled:true})).then(function(report){status(report.error_code?errMsg(report):t('common.cancelled')+operationWarning(report));lockButtons(false);});
        }
        return diagnosticCall('commit_import_plan',[r.token,result.choices,result.shared_confirmed]).then(handleMergeResult);
      }).catch(function(e){status(String(e),true);lockButtons(false);});
    }
    if (r && r.needs_download){
      window.BackupDialog.open(r, handleMergeResult, function(){ lockButtons(false); status(t('backup.deferred')); });
      return;
    }
    if (r && r.cancelled){ status(t('common.cancelled')+operationWarning(r)); lockButtons(false); return; }
    if (!r || r.error_code){
      if(current()){
        status(t('scan.failed', { error: errMsg(r) }), true);
        showDiagnosticNotice(r && r.diagnostic_report);
      }
      lockButtons(false);
      return;
    }
    return refreshArchive().then(function(refresh){
      // A partial refresh keeps its import page/target until the user chooses what to do next.
      // A dismissed notice or a user route change also cancels automatic navigation.
      if(current()){
        if(!refresh.warnings.length)catalogUI.finishImport(r.account_id || '');
        showImportResult(r,refresh);
      }
      lockButtons(false);
      if (!location.hash) renderHome();   // 馆藏卡数字与按钮态一并刷新
    }).catch(function(e){if(current())showImportResult(r,{warnings:['view']});lockButtons(false);});
  };
}

function showDiagnosticNotice(value){
  var previous=statusMsg.querySelector('.diagnostic-notice');if(previous)previous.remove();
  if(!value)return;
  var key=value.state==='saved' && value.saved===true && value.report_id?'homeSaved':
    value.state==='generating'?'homeGenerating':
    value.state==='failed'?(value.error_code==='diagnosticSaveFailed'?'homeSaveFailed':'homeGenerateFailed'):null;
  if(!key)return;
  var note=document.createElement('span');note.className='diagnostic-notice'+(key==='homeSaved'?' saved':value.state==='failed'?' failed':'');
  note.setAttribute('role','status');note.textContent=t('diag.'+key);statusMsg.appendChild(note);
}
var activeDiagnosticWatch=null;
function diagnosticContext(){return vaultUI?vaultUI.context():'';}
function diagnosticCall(method,args){
  return window.DiagnosticProgress.run(function(){var api=window.pywebview.api;return api[method].apply(api,args || []);});
}
window.DiagnosticProgress={run:function(invoke){
  if(activeDiagnosticWatch)activeDiagnosticWatch.stop();
  var watch={version:statusSeq,origin:location.hash,context:diagnosticContext(),operation:null,inflight:false,active:true,timer:null};
  watch.current=function(){return watch.active && watch.version===statusSeq && watch.origin===location.hash && watch.context===diagnosticContext();};
  watch.stop=function(){watch.active=false;clearInterval(watch.timer);if(activeDiagnosticWatch===watch)activeDiagnosticWatch=null;};
  activeDiagnosticWatch=watch;
  async function poll(){
    if(!watch.current()){watch.stop();return;}if(watch.inflight)return;
    var api=window.pywebview.api;if(typeof api.get_diagnostic_status!=='function')return;
    watch.inflight=true;
    try{
      var s=await api.get_diagnostic_status();if(!watch.current() || !s || !s.operation_id)return;
      if(!watch.operation && (s.state==='collecting' || s.state==='generating'))watch.operation=s.operation_id;
      if(watch.operation!==s.operation_id || s.state!=='generating' || !s.import_failed)return;
      var key='compat.code.'+s.import_issue;
      status(t('scan.failed',{error:window.i18nHas(key)?t(key):t('error.invalidBackup')}),true,true);
      showDiagnosticNotice(s);
    }catch(ignore){}finally{watch.inflight=false;}
  }
  watch.timer=setInterval(poll,180);
  return Promise.resolve().then(invoke).then(function(r){
    if(watch.current() && r && r.error_code){status(t('scan.failed',{error:errMsg(r)}),true,true);showDiagnosticNotice(r.diagnostic_report);}
    watch.stop();
    if(r && r.diagnostic_report)window.dispatchEvent(new Event('mca-diagnostics-changed'));
    return r;
  },function(error){watch.stop();throw error;});
}};

function showImportResult(report,refresh){
  var warnings=refresh.warnings || [],parts=warnings.map(function(kind){return t('scan.refresh'+kind[0].toUpperCase()+kind.slice(1));});
  var message=formatImportResult(report);
  if(!warnings.length){status(message);return;}
  var split=message.indexOf('\n'),summary=split<0?message:message.slice(0,split),details=split<0?'':message.slice(split+1);
  status(summary+'\n'+t('scan.refreshWarning',{parts:parts.join(t('scan.refreshSeparator'))}),true);
  var version=statusSeq,button=document.createElement('button');button.type='button';button.className='set-btn import-refresh-retry';
  button.textContent=t('scan.refreshRetry');statusMsg.appendChild(document.createElement('br'));statusMsg.appendChild(button);
  if(details)statusMsg.appendChild(document.createTextNode('\n'+details));
  importRefreshRetry=button.onclick=function(){
    if(busy || version!==statusSeq || !button.isConnected)return;
    button.disabled=true;button.textContent=t('scan.refreshing');lockButtons(true);
    // Only read APIs are used here. The committed import report stays authoritative.
    refreshArchive().then(function(result){if(version===statusSeq)showImportResult(report,result);})
      .catch(function(){if(version===statusSeq)showImportResult(report,{warnings:['view']});})
      .finally(function(){lockButtons(false);});
  };
}

function formatImportResult(r){
  var lines = [t('scan.result', r)+operationWarning(r)];
  if (Number.isSafeInteger(r.attachments) && r.attachments > 0) lines.push(t('scan.attachments', { n: r.attachments }));
  if(r.duplicate_backups)lines.push(t('import.duplicateResult',{n:r.duplicate_backups}));
    if (r.changelog_warning) lines.push(t('scan.changelogWarning', { error: r.changelog_warning }));
  (r.import_report || []).forEach(function(report){
    if(report.grok_assets)lines.push(t('grok.assets',report.grok_assets));
    lines.push(t('scan.source', { path: report.path }));
    lines.push(t(report.manifest === 'checked' ? 'scan.manifestChecked' : 'scan.manifestUnchecked'));
    if (report.files && report.files.length) lines.push(t('scan.files', { files: report.files.join(', ') }));
    if (report.skipped && report.skipped.length) lines.push(t('scan.skippedFiles', { files: report.skipped.join(', ') }));
  });
  var ignored = r.ignored_blocks || {};
  if (r.supplements) Object.keys(r.supplements).forEach(function(kind){
    lines.push(t('catalog.importCounts',{kind:t('catalog.' + kind),added:r.supplements[kind].added,updated:r.supplements[kind].updated,skipped:r.supplements[kind].skipped}));
  });
  if (r.unmatched_projects || r.unmatched_memories) lines.push(t('catalog.unmatched',{conversations:r.unmatched_projects || 0,memories:r.unmatched_memories || 0}));
  var counts = Object.keys(ignored).sort().map(function(k){ return k + '×' + ignored[k]; });
  if (counts.length) lines.push(t('scan.ignored', { blocks: counts.join(', ') }));
  return lines.join('\n');
}
function operationWarning(r){
  return r && r.operation_log_warning?'\n'+t('operations.warning',{error:r.operation_log_warning}):'';
}
function formatExportResult(r){
  function count(key){var value=r[key];return Number.isSafeInteger(value) && value>=0?value:0;}
  var text=t('export.materialResult',{conversations:count('conversations'),projects:count('projects'),
    documents:count('documents'),memories:count('memories'),notes:count('attachment_notes'),
    attachments:count('attachments'),path:r.path || ''});
  return text+(count('gemini_events')?'\n'+t('gemini.exportEvents',{n:r.gemini_events}):'')+
    operationWarning(r)+(r.export_history_warning?'\n'+t('export.historyWarning',{error:r.export_history_warning}):'');
}
function openExportResult(report){
  return window.pywebview.api.open_export_result(report.export_token).then(function(r){
    if(!r || r.error_code)throw new Error(errMsg(r));return r;
  });
}
function showExportResult(report,message){
  status(formatExportResult(report)+(message?'\n'+message:''));
  if(!report.export_token)return;
  var button=document.createElement('button');button.type='button';button.className='set-btn export-open-result';button.textContent=t('export.openThis');
  button.onclick=function(){button.disabled=true;openExportResult(report).then(function(r){showExportResult(report,t('export.opened',{path:r.path}));})
    .catch(function(error){showExportResult(report,String(error));});};
  statusMsg.appendChild(document.createElement('br'));statusMsg.appendChild(button);
}
/* v0.9 批D(Stone 更正后规格 2026-07-12):单一「导出文件」按钮 + 胶囊选择流(甲案)。
   点导出钮展开范围行(复用定位器 loc-btn 胶囊语言):全部/平台 → 年 → 月,每级可停;
   「开始导出」才弹保存框,「取消」收起零动作。exportSel 与定位器选中态完全解耦。
   后端甲案不变:前端只传意图,子集由后端从真相源自筛。 */
var exportSel = null;   // null=选择行收起;{src,year,month} 每级可 null(=该级全量)
var exportPreview=null,exportPreviewSeq=0;
function formatExportPreview(value,scope){
  return t('export.previewScope',{scope:scope})+'\n'+t('export.previewItems',value)+
    (value.gemini_events?'\n'+t('gemini.exportEvents',{n:value.gemini_events}):'')+
    ((value.attachment_notes || value.attachments)?'\n'+t('export.previewAttachments',{notes:value.attachment_notes,attachments:value.attachments}):'');
}
function updateExportPreview(){
  var node=document.getElementById('export-preview'),button=document.getElementById('btn-export-go');if(!node || !exportSel)return;
  var p=exportPreview,ready=p && p.key===JSON.stringify(selOpts()) && !p.pending && !p.error;
  node.textContent=!p || p.pending?t('export.previewLoading'):p.error || formatExportPreview(p.value,selScopeLabel());
  button.disabled=busy || !ready;
}
function loadExportPreview(){
  var opts=selOpts(),key=JSON.stringify(opts);
  if(exportPreview && exportPreview.key===key){updateExportPreview();return;}
  var seq=++exportPreviewSeq;exportPreview={key:key,pending:true};updateExportPreview();
  Promise.resolve().then(function(){return window.pywebview.api.preview_export(opts);}).then(function(r){
    if(seq!==exportPreviewSeq || !exportSel)return;
    exportPreview={key:key,pending:false,value:r,error:!r || r.error_code?errMsg(r):''};updateExportPreview();
  }).catch(function(error){if(seq===exportPreviewSeq && exportSel){exportPreview={key:key,pending:false,error:String(error)};updateExportPreview();}});
}
function selOpts(){
  if (!exportSel || !exportSel.src) return { scope: 'all' };
  if (exportSel.month) return { scope: 'month', src: exportSel.src, ym: exportSel.month };
  if (exportSel.year) return { scope: 'year', src: exportSel.src, year: exportSel.year };
  return { scope: 'source', src: exportSel.src };
}
function selScopeLabel(){
  if (!exportSel || !exportSel.src) return t('export.scopeAll');
  var lb = SOURCE_LABEL[exportSel.src] || exportSel.src;
  if (exportSel.month) return t('export.scopeMonth',
    { label: lb, ym: exportSel.month === UNKNOWN_YM ? t('tree.unknownTime') : exportSel.month });
  if (exportSel.year) return exportSel.year === UNKNOWN_YM
    ? t('export.scopeMonth', { label: lb, ym: t('tree.unknownTime') })
    : t('export.scopeYear', { label: lb, year: exportSel.year });
  return lb;
}
function expYears(src){   // 选项集与 buildTree 同口径(created_at 前缀;空 → 未知哨兵)
  var set = {};
  LIST.forEach(function(c){
    if ((c.source || 'claude') !== src) return;
    var ym = (c.created_at || '').slice(0, 7) || UNKNOWN_YM;
    set[ym === UNKNOWN_YM ? ym : ym.slice(0, 4)] = 1;
  });
  return Object.keys(set).sort();   // 升序:旧在前(Stone 2026-07-12 顺序排列;未知哨兵 '__' 恒排最后)
}
function expMonths(src, year){
  var set = {};
  LIST.forEach(function(c){
    if ((c.source || 'claude') !== src) return;
    var ym = (c.created_at || '').slice(0, 7) || UNKNOWN_YM;
    if (year === UNKNOWN_YM ? ym === UNKNOWN_YM : ym.slice(0, 4) === year) set[ym] = 1;
  });
  return Object.keys(set).sort();
}
function onExport(){   // 导出钮 = 开合选择行
  exportSel = exportSel ? null : { src: null, year: null, month: null };
  exportPreview=null;++exportPreviewSeq;
  renderHome();
}
function doExport(opts){
  if(busy || !exportPreview || exportPreview.pending || exportPreview.error || exportPreview.key!==JSON.stringify(opts))return;
  opts=Object.assign({},opts,{preview_fingerprint:exportPreview.value.fingerprint});
  exportPreview=null;++exportPreviewSeq;
  exportSel = null;      // 开始导出即收起选择行(renderHome 在 then 分支之外先行重绘)
  renderHome();
  lockButtons(true);
  status(t('export.running'));
  window.pywebview.api.export_md(opts).then(function(r){
    lockButtons(false);
    // 取消片段与 onMerge 同型(少一处分叉);上行已先解锁,此处 lockButtons(false) 为幂等重复
    if (r && r.cancelled){ status(t('common.cancelled')+operationWarning(r)); lockButtons(false); return; }
    if (!r || r.error_code){
      if(r && r.error_code==='exportPreviewChanged'){exportSel={src:opts.src || null,year:opts.year || (opts.ym?(opts.ym===UNKNOWN_YM?UNKNOWN_YM:opts.ym.slice(0,4)):null),month:opts.ym || null};renderHome();}
      status(t('export.failed', { error: errMsg(r) }), true); return;
    }
    showExportResult(r);
  }).catch(function(e){ status(String(e), true); lockButtons(false); });
}

/* ---------- 启动 ---------- */
window.addEventListener('hashchange', route);
var vaultUI=VaultUI.create({t:t,esc:esc,error:errMsg,status:status,version:APP_VERSION,busy:function(){return busy;},
  renamed:setVaultName,
  changed:function(result){
    // A new document discards all reader/search/import/selection state and old promises.
    if(result.retained_path)sessionStorage.setItem('vault-move-notice',JSON.stringify({context:result.context,path:result.retained_path}));
    vaultUI.retire(result.context);
    history.replaceState({vaultContext:result.context},'',location.pathname+location.search);
    location.reload();
  }});
function chooseStartupVault(initial){
  lockButtons(true);
  return window.pywebview.api.get_settings().then(function(prefs){
    if(prefs){['theme','fontsize','lang'].forEach(function(key){if(prefs[key])SETTINGS[key]=prefs[key];});}
    applySettings();i18nSetLang(SETTINGS.lang);
    return vaultUI.open({required:true,initial:initial});
  });
}
window.addEventListener('pywebviewready', function(){
  vaultUI.install();
  // vault 就位是一切数据 Api 的前置(链序即契约,违反即缺陷)。
  // 源码态/已有 config → 后端直返 ok,现行为零变;冻结态首跑 → 后端弹框:
  // 取消时后端已 destroy 关窗(本链静默终止);建区失败如实报 statusbar 后停,不摆空壳数据。
  window.pywebview.api.ensure_vault().then(function(v){
    if(v && v.needs_vault)return chooseStartupVault(v);
    return v;
  }).then(function(v){
    if(v && v.context)vaultUI.use(v.context);
    if (!v || v.ok !== true){
      if (v && v.error_code) status(errMsg(v), true);
      return null;   // cancelled:窗口已被后端销毁,链到此为止
    }
  return window.pywebview.api.get_settings().then(function(s){
    if (s){
      if (s.theme) SETTINGS.theme = s.theme;
      if (s.fontsize) SETTINGS.fontsize = s.fontsize;
      if (s.lang) SETTINGS.lang = s.lang;
      setVaultName(s.vault_name || '');
    }
    applySettings();
    i18nSetLang(SETTINGS.lang);
    applyI18nDom();          // HTML 中文兜底至此被覆盖(首屏闪烁已裁决接受)
    syncFoldBtn();
    syncSortBtn();
    return window.pywebview.api.get_conversations();
  }).then(function(list){
    setList(list);
    return catalogUI.reload();
  }).then(function(){
    lockButtons(false);
    renderTree();
    route();
    var moved=sessionStorage.getItem('vault-move-notice');if(moved){sessionStorage.removeItem('vault-move-notice');try{var notice=JSON.parse(moved);if(notice.context===vaultUI.context())status(t('vault.moveDone',{path:notice.path}));}catch(ignore){}}
  });
  }).catch(function(err){status(String(err),true);lockButtons(true);});   // Archive errors remain visible; never continue as an empty library.
});
})();

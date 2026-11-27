// Offline Node verification for 1.7.0 Batch 2 (T4) frontend UX & info architecture changes.
'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const webDir = path.resolve(__dirname, '..', 'v2', 'web');
const read = (name) => fs.readFileSync(path.join(webDir, name), 'utf8');

// 1. i18n zh/en parity and renamed labels (zero missing keys).
const i18nCtx = { window: {}, console };
vm.runInNewContext(read('i18n.js'), i18nCtx);
const { t, i18nSetLang, i18nHas } = i18nCtx.window;
const requiredKeys = [
  'project.title', 'project.readQuery',
  'settings.general',
  'search.hitCount', 'search.filterAll', 'search.filterPlatform',
  'conv.copyMarkdown', 'conv.copied', 'conv.copyFailed', 'conv.exportSingle',
];
for (const lang of ['zh', 'en']) {
  i18nSetLang(lang);
  for (const key of requiredKeys) {
    assert.equal(i18nHas(key), true, `Missing i18n key ${key} in ${lang}`);
    assert.ok(t(key, { n: 3, q: 'test' }), `Empty i18n value for ${key} in ${lang}`);
  }
}
i18nSetLang('zh');
assert.equal(t('project.title'), '跨库筛选导出');
assert.equal(t('settings.general'), '通用');
assert.equal(t('search.hitCount', { n: 5 }), '命中 5 篇');
i18nSetLang('en');
assert.equal(t('project.title'), 'Search & Export');
assert.equal(t('settings.general'), 'General');
assert.equal(t('search.hitCount', { n: 5 }), '5 matches');
assert.deepEqual(Array.from(i18nCtx.window.__t_missing), []);

// 2. index.html: dead #catalog-panel removed, #search-meta present, renamed fallback title.
const html = read('index.html');
assert.equal(html.includes('id="catalog-panel"'), false, '#catalog-panel should be removed');
assert.equal(html.includes('id="search-meta"'), true, '#search-meta should exist');
assert.equal(html.includes('按项目导出'), false, 'Old "按项目导出" label should not remain in index.html');
assert.equal(html.includes('跨库筛选导出'), true);

// 3. settings.js: merged to 5 tabs (general includes language + theme + fontsize; no standalone appearance or other).
const settingsSrc = read('settings.js');
assert.match(settingsSrc, /\['general','storage','memories','operations','compatibility'\]/);
assert.equal(settingsSrc.includes("'appearance'"), false, 'Standalone appearance tab should be merged into general');
assert.equal(settingsSrc.includes("'other'"), false, 'Removed other tab should not reappear');
assert.ok(settingsSrc.includes("settings.language") && settingsSrc.includes("settings.theme") && settingsSrc.includes("settings.fontsize"));

// 4. Unified dialog button order: Confirm/Primary on LEFT, Cancel/Close on RIGHT across all dialogs.
const importAccSrc = read('import-accounts.js');
const commitPos = importAccSrc.indexOf("t('import.commit')");
const cancelPos = importAccSrc.indexOf('data-cancel>', commitPos);
assert.ok(commitPos > 0 && cancelPos > commitPos, 'import-accounts.js must place Confirm before Cancel');

const sidebarSrc = read('sidebar.js');
const sbSubmit = sidebarSrc.indexOf('<div class="sidebar-dialog-actions"><button type="submit"');
const sbCancel = sidebarSrc.indexOf('<button type="button" data-cancel>', sbSubmit);
assert.ok(sbSubmit > 0 && sbCancel > sbSubmit, 'sidebar.js must place Confirm before Cancel');

const vaultSrc = read('vault-manager.js');
for (const marker of ["t('vault.chooseLocation')", "class=\"vault-danger\""]) {
  const pos = vaultSrc.indexOf(marker);
  const cpos = vaultSrc.indexOf('data-cancel', pos);
  assert.ok(pos > 0 && cpos > pos, `vault-manager.js must place Confirm before Cancel (${marker})`);
}

const diagSrc = read('diagnostics.js');
assert.ok(diagSrc.includes('tools.append(save,close)'), 'diagnostics.js must place Confirm Export before Close');

// 5. catalog.js: account tab & source base clicks do NOT unconditionally kick user home.
const catalogSrc = read('catalog.js');
assert.equal(catalogSrc.includes("getElementById('catalog-panel')"), false);
assert.equal(catalogSrc.includes('ctx.tree();ctx.home();'), false, 'Tab click must not unconditionally call ctx.home()');
assert.ok(catalogSrc.includes('if(newAccountView)ctx.home();'));

// 6. app.js: empty vault does not force-inject Claude/Gemini; sidebar search meta + reader copy/export hooks present.
const appSrc = read('app.js');
assert.equal(appSrc.includes('catalogUI.hasClaude()'), false, 'Empty vault must not force-inject Claude group');
assert.equal(appSrc.includes('hasGeminiUI() && !by.gemini'), false, 'Empty vault must not force-inject Gemini group');
assert.ok(appSrc.includes('function renderSearchMeta('));
assert.ok(appSrc.includes('function convToMarkdown('));
assert.ok(appSrc.includes('function copyConvMarkdown('));
assert.ok(appSrc.includes('function exportSingleConversation('));
assert.ok(appSrc.includes('data-conv-copy') && appSrc.includes('data-conv-export'));

// 7. style.css & sidebar.py: dead .catalog-panel removed, 1.6.3 vault launcher preserved, no backend default claude group.
const css = read('style.css');
assert.equal(css.includes('.catalog-panel'), false, 'Dead .catalog-panel CSS should be removed');
assert.ok(css.includes('.vault-icon{width:18px;height:auto;flex:none;}'), 'Vault launcher icon should match 1.6.3 layout');
assert.ok(html.includes('<span class="vault-label">'), 'Vault text label should remain visible as in 1.6.3');
assert.ok(css.includes('.side-search-meta') && css.includes('.search-pill') && css.includes('.conv-actions'));

const sidebarPy = fs.readFileSync(path.join(__dirname, '..', 'v2', 'sidebar.py'), 'utf8');
assert.equal(sidebarPy.includes("sources.add('claude')"), false, 'sidebar.py must not force-inject claude into empty vault');

console.log('T4 UX & info architecture checks: PASS');

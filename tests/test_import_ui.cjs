// Headless checks for actual import-report formatter and bilingual messages.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const web = path.resolve(__dirname, '../v2/web');
const context = vm.createContext({window: {}, console});
vm.runInContext(fs.readFileSync(path.join(web, 'i18n.js'), 'utf8'), context);
context.t = context.window.t;
const source = fs.readFileSync(path.join(web, 'app.js'), 'utf8');
const start = source.indexOf('function formatImportResult(');
const end = source.indexOf('/* v0.9 批D', start);
assert.ok(start > 0 && end > start);
vm.runInContext(source.slice(start, end), context);
const report = {added: 1, updated: 0, skipped: 0, total: 1,
  import_report: [{path: 'synthetic/<folder>', manifest: 'checked',
    files: ['conversations-000.zip'], skipped: ['users.json']}],
  ignored_blocks: {injected_prompt_block: 4}};
for (const lang of ['zh', 'en']) {
  context.window.i18nSetLang(lang);
  const text = context.formatImportResult(report);
  assert.ok(text.includes('synthetic/<folder>'));
  assert.ok(text.includes('conversations-000.zip'));
  assert.ok(text.includes('users.json'));
  assert.ok(text.includes('injected_prompt_block×4'));
  assert.ok(!text.includes(lang === 'zh' ? '写入附件' : 'Attachments saved'));
  const withAtt = context.formatImportResult({...report, attachments: 16});
  assert.ok(withAtt.includes(lang === 'zh' ? '写入附件：16 个' : 'Attachments saved: 16'));
  assert.ok(!/\{\w+\}/.test(withAtt));
  assert.ok(!context.formatImportResult({...report, attachments: 0}).includes(lang === 'zh' ? '写入附件' : 'Attachments saved'));
  assert.ok(!/\{\w+\}/.test(text));
  const warned = context.formatImportResult({...report, changelog_warning:'OSError: synthetic log failure'});
  assert.ok(warned.startsWith(text.split('\n')[0]));
  assert.ok(warned.includes('OSError: synthetic log failure'));
  assert.ok(warned.includes(lang === 'zh' ? '归档已保存' : 'Archive saved'));
  assert.ok(warned.includes(lang === 'zh' ? '无需重新导入' : 'no reimport is needed'));
  assert.ok(!/\{\w+\}/.test(warned));
  const exported=context.formatExportResult({conversations:2,attachment_notes:1,attachments:1,path:'synthetic/export',export_history_warning:'OSError: synthetic index failure'});
  assert.ok(exported.includes(lang==='zh'?'项目 0 个 · 文档 0 份 · 记忆 0 条':'0 projects · 0 documents · 0 memories'));
  const materials=context.formatExportResult({conversations:0,projects:2,documents:3,memories:4,attachment_notes:0,attachments:0,path:'synthetic/materials'});
  assert.ok(materials.includes(lang==='zh'?'对话 0 篇 · 项目 2 个 · 文档 3 份 · 记忆 4 条':'0 conversations · 2 projects · 3 documents · 4 memories'));
  const defaults=context.formatExportResult({path:'synthetic/legacy'});
  assert.ok(!/undefined|NaN|\{\w+\}/.test(defaults));
  assert.ok(exported.includes('synthetic/export'));assert.ok(exported.includes('OSError: synthetic index failure'));
  assert.ok(exported.includes(lang==='zh'?'MD已导出':'Markdown was exported'));
  assert.ok(exported.includes(lang==='zh'?'无需重复导出':'no need to export again'));assert.ok(!/\{\w+\}/.test(exported));
  for(const text of [context.formatImportResult({...report,operation_log_warning:'OSError'}),context.formatExportResult({md:1,conversations:1,attachment_notes:0,attachments:0,path:'synthetic/export',operation_log_warning:'OSError'})]){
    assert.ok(text.includes(lang==='zh'?'操作记录未能保存':'record could not be saved'));
    assert.ok(text.includes(lang==='zh'?'无需重做':'Do not repeat'));assert.ok(!/\{\w+\}/.test(text));
  }
  const unchecked = structuredClone(report);
  unchecked.import_report[0].manifest = 'unchecked';
  assert.notEqual(context.formatImportResult(unchecked), text);
  assert.ok(context.window.i18nHas('error.invalidBackup'));
}
assert.equal(context.window.__t_missing.length, 0);
console.log('Import report formatter and zh/en messages: PASS');

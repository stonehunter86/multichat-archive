/* Manual by default. URLs are displayed/copied as text; never navigated or prefetched. */
(function(){
'use strict';
var dialog = document.getElementById('backup-dialog');
var state, mode, working = false, timer = null, onDone, onLater;
function esc(s){
  return String(s == null ? '' : s).replace(/&/g,'&amp;').replace(/</g,'&lt;')
    .replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;');
}
function tr(key){ return esc(t('backup.' + key)); }
function issue(code){
  var key = 'backup.issue.' + String(code || 'localError');
  return t(i18nHas(key) ? key : 'backup.issue.localError');
}
function showMessage(text, error){
  var el = dialog.querySelector('#backup-message');
  if (el){ el.textContent = text; el.className = error ? 'backup-message err' : 'backup-message'; }
}
function render(){
  var b = state.batch, disabled = working || b.running;
  var options = state.choices.map(function(c, index){
    return '<option value="' + index + '"' + (index === state.selected ? ' selected' : '') + '>' +
      esc(c.name + (c.created_at ? ' · ' + c.created_at : '') + ' · ' + c.folder) + '</option>';
  }).join('');
  var rows = b.files.map(function(file, index){
    var link = file.state === 'ready' ? '—' : file.url
      ? '<div class="backup-url-row"><input class="backup-url" readonly aria-label="' + tr('link') +
        '" value="' + esc(file.url) + '"><button type="button" data-copy="' + index + '"' +
        (disabled ? ' disabled' : '') + '>' + tr('copy') + '</button></div>'
      : tr('noLink');
    return '<tr><td>' + esc(file.name) + '</td><td>' + tr('state.' + file.state) +
      '</td><td>' + link + '</td></tr>';
  }).join('');
  dialog.innerHTML = '<button id="backup-close" class="backup-close" aria-label="' + tr('close') +
    '" title="' + tr('close') + '"' + (disabled ? ' disabled' : '') + '>×</button>' +
    '<h2 id="backup-title">' + tr('title') + '</h2>' +
    '<p>' + tr('intro') + '</p><label class="backup-field">' + tr('manifest') +
    '<select id="backup-choice"' + (disabled ? ' disabled' : '') + '>' + options + '</select></label>' +
    '<label class="backup-field">' + tr('folder') + '<input id="backup-folder" readonly value="' + esc(b.folder) + '"></label>' +
    '<div class="backup-tools"><button id="backup-change"' + (disabled ? ' disabled' : '') + '>' + tr('change') + '</button>' +
    '<button id="backup-copy-folder"' + (disabled ? ' disabled' : '') + '>' + tr('copyFolder') + '</button>' +
    '<button id="backup-open">' + tr('openFolder') + '</button></div>' +
    '<fieldset' + (disabled ? ' disabled' : '') + '><legend>' + tr('method') + '</legend>' +
    '<label><input type="radio" name="backup-method" value="manual"' + (mode === 'manual' ? ' checked' : '') + '>' + tr('manual') + '</label>' +
    '<label><input type="radio" name="backup-method" value="auto"' + (mode === 'auto' ? ' checked' : '') + '>' + tr('auto') + '</label></fieldset>' +
    '<p class="backup-help">' + tr(mode === 'manual' ? 'manualHelp' : 'autoHelp') + '</p>' +
    '<p class="backup-help">' + esc(t('backup.filesCount', {total:b.files.length,
      ready:b.files.filter(function(f){return f.state === 'ready';}).length})) + '</p>' +
    '<div class="backup-table"><table><thead><tr><th>' + tr('file') + '</th><th>' + tr('status') + '</th><th>' +
    tr('link') + '</th></tr></thead><tbody>' + rows + '</tbody></table></div>' +
    '<p id="backup-message" role="status" aria-live="polite"></p><div class="backup-actions">' +
    (b.running ? '<button id="backup-stop">' + tr('stop') + '</button>' : '') +
    (mode === 'auto' ? '<button id="backup-start"' + (disabled || b.complete ? ' disabled' : '') + '>' + tr('start') + '</button>' : '') +
    '<button id="backup-refresh"' + (disabled ? ' disabled' : '') + '>' + tr('refresh') + '</button>' +
    '<button id="backup-import"' + (disabled || !b.complete ? ' disabled' : '') + '>' + tr('import') + '</button></div>';
  dialog.querySelector('#backup-choice').onchange = function(e){
    invoke('backup_select', Number(e.target.value)).then(function(r){ if (r){ state = r; mode = 'manual'; render(); } });
  };
  dialog.querySelectorAll('[name="backup-method"]').forEach(function(el){
    el.onchange = function(){ mode = el.value; render(); };
  });
  dialog.querySelectorAll('[data-copy]').forEach(function(el){
    el.onclick = function(){ copyText(state.batch.files[Number(el.dataset.copy)].url, el.previousElementSibling); };
  });
  dialog.querySelector('#backup-copy-folder').onclick = function(){ copyText(b.folder, dialog.querySelector('#backup-folder')); };
  dialog.querySelector('#backup-change').onclick = function(){
    invoke('backup_choose_target', state.selected).then(function(r){ if (r && !r.cancelled){ state = r; render(); } });
  };
  dialog.querySelector('#backup-open').onclick = function(){ invoke('backup_open_folder', state.selected); };
  dialog.querySelector('#backup-close').onclick = defer;
  dialog.querySelector('#backup-refresh').onclick = function(){
    invoke('backup_refresh', state.selected).then(function(r){
      if (r){ state = r; render(); if (!r.batch.complete) showMessage(t('backup.incomplete'), false); }
    });
  };
  dialog.querySelector('#backup-import').onclick = checkAndImport;
  var start = dialog.querySelector('#backup-start');
  if (start) start.onclick = function(){
    invoke('backup_start', state.selected).then(function(r){
      if (r){
        state = r;
        if (!r.batch.running && r.batch.error) mode = 'manual';
        render(); if (r.batch.running) schedulePoll();
      }
    });
  };
  var stop = dialog.querySelector('#backup-stop');
  if (stop) stop.onclick = function(){ invoke('backup_stop', state.selected); };
  if (b.error) showMessage(issue(b.error), true);
  else if (b.running) showMessage(t('backup.progress', { file: b.current || '…', bytes: b.bytes_received }), false);
  else if (b.complete) showMessage(t('backup.complete'), false);
}
function invoke(method, index){
  if (working) return Promise.resolve(null);
  working = true;
  render();
  var invokeBackend=function(){return window.pywebview.api[method](index);};
  var request=method==='backup_check_and_import' && window.DiagnosticProgress?window.DiagnosticProgress.run(invokeBackend):invokeBackend();
  return request.then(function(r){
    working = false;
    render();
    if (!r || r.error_code){
      if(method==='backup_check_and_import' && r && r.error_code && r.diagnostic_report){clearTimeout(timer);dialog.close();onDone(r);return null;}
      if (r && r.error_code === 'backupDownload' && ['manualRequired','requestFailed'].indexOf(r.detail) >= 0){
        mode = 'manual'; render();
      }
      var key = r && ('error.' + r.error_code);
      showMessage(r && r.error_code === 'backupDownload' ? issue(r.detail)
        : key && i18nHas(key) ? t(key, {detail:r.detail || ''}) : issue('localError'), true);
      return null;
    }
    return r;
  }).catch(function(){ working = false; render(); showMessage(issue('localError'), true); return null; });
}
function schedulePoll(){
  clearTimeout(timer);
  timer = setTimeout(function(){
    invoke('backup_poll', state.selected).then(function(r){
      if (!r){ schedulePoll(); return; }
      state = r;
      if (!r.batch.running && r.batch.error) mode = 'manual';
      render();
      if (r.batch.running) schedulePoll();
    });
  }, 700);
}
function checkAndImport(){
  invoke('backup_check_and_import', state.selected).then(function(r){
    if (!r) return;
    if (r.needs_download){ state = r; render(); showMessage(t('backup.incomplete'), true); return; }
    clearTimeout(timer); dialog.close(); onDone(r);
  });
}
function defer(){
  if (working || state.batch.running) return;
  clearTimeout(timer); dialog.close(); onLater();
}
function copyText(text, input){
  function fallback(){
    input.focus(); input.select();
    var ok = false;
    try { ok = document.execCommand('copy'); } catch (_) {}
    showMessage(t(ok ? 'backup.copied' : 'backup.copyFallback'), false);
  }
  if (navigator.clipboard && navigator.clipboard.writeText){
    navigator.clipboard.writeText(text).then(function(){ showMessage(t('backup.copied'), false); }, fallback);
  } else fallback();
}
dialog.addEventListener('cancel', function(e){
  e.preventDefault();
  if (state && state.batch.running) invoke('backup_stop', state.selected);
  else defer();
});
window.BackupDialog = {open: function(result, done, later){
  clearTimeout(timer); state = result; mode = 'manual'; working = false; onDone = done; onLater = later;
  render(); if (!dialog.open) dialog.showModal();
}};
})();

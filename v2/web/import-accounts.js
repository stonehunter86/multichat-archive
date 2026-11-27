// SPDX-License-Identifier: GPL-3.0-or-later
(function () {
  'use strict';
  window.ImportAccounts = {create: function (ctx) {
    var e = ctx.esc, t = ctx.t, draft = null;
    var accountPrefix = 'account:';

    // 显示名称不充当身份；同名账号保留内部ID辨别。
    function nextName(source) {
      var rows = ctx.accounts(source), n = rows.length + 1;
      rows.forEach(function (a) {
        if (/^\d+$/.test(a.label)) n = Math.max(n, Number(a.label) + 1);
      });
      return String(n);
    }
    function matches(source, label) {
      return ctx.accounts(source).filter(function (a) { return a.label === label || a.original === label; });
    }
    function description(a) {
      return t('import.accountOption', {name: a.label, detail: a.count ? t('import.conversationCount', {n: a.count}) : t('import.emptyAccount')}) +
        (a.hidden ? ' · ' + t('import.hiddenAccount') : '');
    }
    function accountText(a, rows) {
      var text = description(a), same = rows.filter(function (b) { return description(b) === text; });
      if (same.length > 1) {
        var n = 6;
        while (n < a.id.length && same.some(function (b) { return b.id !== a.id && b.id.slice(-n) === a.id.slice(-n); })) n++;
        text += ' · ' + a.id.slice(-n);
      }
      return text;
    }
    // 一个框直接选择已有账号或新建；前缀避免与真实账号ID碰撞。
    function targetOptions(source) {
      var rows = ctx.accounts(source);
      return '<option value="" disabled hidden selected>' + e(t('import.choose')) + '</option>' +
        rows.map(function (a) {
          return '<option value="' + e(accountPrefix + a.id) + '">' + e(accountText(a, rows)) + '</option>';
        }).join('') + '<option value="new">' + e(t('import.createAccount')) + '</option>';
    }
    function accountId(value) {
      return value.startsWith(accountPrefix) ? value.slice(accountPrefix.length) : '';
    }
    function busy() { return ctx.busy ? ctx.busy() : false; }

    // 只有新名称撞名时才展开额外确认，不猜测账号归属。
    function confirmExisting(root, rows, label, done, state, cancel) {
      state = state || {selected: rows.length === 1 ? rows[0].id : ''};
      root.innerHTML = '<p>' + e(t('import.accountExists', {name: label})) + '</p>' +
        '<select class="import-confirm-account"><option value="" disabled hidden selected>' + e(t('import.choose')) + '</option>' +
        rows.map(function (a) { return '<option value="' + e(a.id) + '">' + e(accountText(a, rows)) + '</option>'; }).join('') +
        '</select><button type="button" data-confirm-target>' + e(t('import.confirmExisting')) + '</button>' +
        '<button type="button" data-cancel-target>' + e(t('sidebar.cancel')) + '</button>';
      var select = root.querySelector('select');
      select.value = state.selected;
      select.onchange = function () { state.selected = this.value; };
      root.querySelector('[data-cancel-target]').onclick = function () {
        root.replaceChildren();
        if (cancel) cancel();
      };
      root.querySelector('[data-confirm-target]').onclick = function () {
        var aid = select.value;
        if (rows.some(function (a) { return a.id === aid; })) done(aid);
      };
    }

    // 平台入口保留草稿和语言切换状态，仅新建时显示名称。
    function render(root, source) {
      if (!draft || draft.source !== source) draft = {source: source, mode: 'new', label: nextName(source), account: '', confirm: null};
      var state = draft;
      root.innerHTML = '<section class="new-account-page"><div class="import-heading">' +
        '<button type="button" class="toolbtn import-back">' + e(t('import.back')) + '</button><h1>' + e(t('import.title', {platform: ctx.source(source)})) +
        '</h1></div><p class="import-hint">' + e(t(source === 'gemini' ? 'gemini.importScope' : 'import.hint')) + '</p><form class="new-account-form">' +
        '<label>' + e(t('import.destination')) + '<select name="target">' + targetOptions(source) + '</select></label>' +
        '<label class="import-new-label">' + e(t('catalog.accountName')) + '<input name="label" maxlength="80" value="' + e(state.label) + '"></label>' +
        '<div class="import-input-actions"><button type="submit" class="toolbtn">' + e(t('import.pick')) + '</button>' +
        (source === 'gemini' ? '<button type="submit" class="toolbtn" data-input-kind="file">' + e(t('gemini.pickFile')) + '</button>' : '') +
        '</div><p class="new-account-error" role="alert"></p><div class="import-confirm"></div></form></section>';
      var form = root.querySelector('form');
      function sync() {
        form.elements.target.value = state.mode === 'new' ? 'new' : accountPrefix + state.account;
        form.querySelector('.import-new-label').hidden = state.mode !== 'new';
      }
      function clearConfirm() {
        state.confirm = null;
        form.querySelector('.import-confirm').replaceChildren();
        form.querySelector('[role=alert]').textContent = '';
      }
      function start(options, kind) {
        if (kind) options.input_kind = kind;
        ctx.start(options);
      }
      function showConfirm() {
        if (!state.confirm) return;
        var candidates = matches(source, state.confirm.label);
        if (!candidates.length || state.label.trim() !== state.confirm.label) { clearConfirm(); return; }
        confirmExisting(form.querySelector('.import-confirm'), candidates, state.confirm.label, function (aid) {
          if (busy()) return;
          var kind = state.confirm.inputKind;
          state.mode = 'existing';
          state.account = aid;
          clearConfirm();
          sync();
          start({source: source, account_id: aid}, kind);
        }, state.confirm, clearConfirm);
      }
      root.querySelector('.import-back').onclick = function () {
        if (!busy()) { draft = null; if (ctx.back) ctx.back(); }
      };
      form.elements.target.onchange = function () {
        state.mode = this.value === 'new' ? 'new' : 'existing';
        state.account = accountId(this.value);
        clearConfirm();
        sync();
      };
      form.elements.label.oninput = function () { state.label = this.value; clearConfirm(); };
      form.onsubmit = function (ev) {
        ev.preventDefault();
        if (busy()) return;
        var kind = ev.submitter && ev.submitter.dataset.inputKind;
        if (state.mode === 'existing') {
          if (!ctx.accounts(source).some(function (a) { return a.id === state.account; })) {
            form.querySelector('[role=alert]').textContent = t('import.choose');
            return;
          }
          start({source: source, account_id: state.account}, kind);
          return;
        }
        var name = form.elements.label.value.trim();
        if (!name) { form.querySelector('[role=alert]').textContent = t('import.nameRequired'); return; }
        var existing = matches(source, name);
        if (existing.length) {
          state.confirm = {label: name, selected: existing.length === 1 ? existing[0].id : '', inputKind: kind};
          showConfirm();
          return;
        }
        start({source: source, new_label: name}, kind);
      };
      sync();
      showConfirm();
      root.querySelectorAll('button,input,select').forEach(function (n) { n.disabled = n.disabled || busy(); });
    }

    // 每份备份只有一个普通选择框，兼容入口集中在底部。
    function chooseTargets(report) {
      return new Promise(function (resolve) {
        var dialog = document.createElement('dialog'), focus = document.activeElement, result = null;
        dialog.className = 'sidebar-dialog import-target-dialog';
        dialog.setAttribute('aria-label', t('import.batchTitle'));
        dialog.innerHTML = '<form><h2>' + e(t('import.batchTitle')) + '</h2><p>' + e(t('import.batchHint')) + '</p>' +
          report.folders.map(function (row) {
            return '<fieldset data-import-key="' + e(row.key) + '" data-target-mode=""><legend>' + e(ctx.source(row.source)) + '</legend>' +
              '<p class="import-source-folder">' + e(t('import.sourceFolder', {name: row.name})) + '</p>' +
              '<label>' + e(t('import.destination')) + '<select name="target">' + targetOptions(row.source) + '</select></label>' +
              '<label class="batch-new" hidden>' + e(t('catalog.accountName')) + '<input name="label" maxlength="80" value="' + e(nextName(row.source)) + '"></label>' +
              '<button type="button" class="set-btn import-apply-target" data-apply-target hidden>' + e(t('import.applyPlatform', {platform: ctx.source(row.source)})) + '</button>' +
              '<p class="import-target-summary" hidden>' + e(t('import.legacySelected')) + '</p><div class="import-confirm"></div></fieldset>';
          }).join('') + '<p class="import-applied" role="status"></p><details class="import-legacy"><summary>' + e(t('import.advanced')) +
          '</summary><p>' + e(t('import.legacyHint')) + '</p><div class="import-legacy-targets">' + report.folders.map(function (row) {
            return '<button type="button" data-legacy-target="' + e(row.key) + '" aria-pressed="false">' +
              e(t('import.legacyFor', {platform: ctx.source(row.source), name: row.name})) + '</button>';
          }).join('') + '</div></details><p role="alert"></p><div class="import-shared"></div>' +
          '<div class="sidebar-dialog-actions"><button type="submit" class="primary-btn">' + e(t('import.commit')) + '</button>' +
          '<button type="button" data-cancel>' + e(t('sidebar.cancel')) + '</button></div></form>';
        var fields = Array.from(dialog.querySelectorAll('fieldset'));
        var legacyButtons = Array.from(dialog.querySelectorAll('[data-legacy-target]'));
        var error = dialog.querySelector('[role=alert]');
        function clear(field) {
          field.querySelector('.import-confirm').replaceChildren();
          dialog.querySelector('.import-shared').replaceChildren();
          error.textContent = '';
        }
        function hideApply() {
          fields.forEach(function (field) { field.querySelector('[data-apply-target]').hidden = true; });
        }
        function sync(field, value) {
          var mode = value === 'new' ? 'new' : value === 'legacy' ? 'legacy' : value.startsWith(accountPrefix) ? 'existing' : '';
          field.dataset.targetMode = mode;
          field.querySelector('[name=target]').value = mode === 'legacy' ? '' : value;
          field.querySelector('[name=target]').options[0].textContent = t(mode === 'legacy' ? 'import.legacySelected' : 'import.choose');
          field.querySelector('.batch-new').hidden = mode !== 'new';
          field.querySelector('.import-target-summary').hidden = mode !== 'legacy';
          legacyButtons[fields.indexOf(field)].setAttribute('aria-pressed', String(mode === 'legacy'));
          clear(field);
        }
        function changed(field, row) {
          hideApply();
          dialog.querySelector('.import-applied').textContent = '';
          if (field.dataset.targetMode !== 'legacy' && field.dataset.targetMode && report.folders.filter(function (r) { return r.source === row.source; }).length > 1) {
            field.querySelector('[data-apply-target]').hidden = false;
          }
        }
        fields.forEach(function (field, index) {
          var row = report.folders[index];
          if (row.duplicate_names && row.duplicate_names.length) {
            var note = document.createElement('p');
            note.className = 'import-copy-note';
            note.textContent = t('import.duplicateCopies', {n: row.duplicate_names.length, names: row.duplicate_names.join('、')});
            field.insertBefore(note, field.querySelector('label'));
          }
          if (row.different_copy) {
            var difference = document.createElement('p');
            difference.className = 'import-copy-note';
            difference.textContent = t('import.differentCopies');
            field.insertBefore(difference, field.querySelector('label'));
          }
          field.querySelector('[name=target]').onchange = function () { sync(field, this.value); changed(field, row); };
          field.querySelector('input').oninput = function () { clear(field); changed(field, row); };
          // 主动应用才复制同平台设置，后续单条修改不传播。
          field.querySelector('[data-apply-target]').onclick = function () {
            var value = field.querySelector('[name=target]').value, label = field.querySelector('input').value;
            if (value === 'new' && !label.trim()) { error.textContent = t('import.nameRequired'); return; }
            if (value !== 'new' && !ctx.accounts(row.source).some(function (a) { return a.id === accountId(value); })) {
              error.textContent = t('import.chooseAll');
              return;
            }
            var n = 0;
            report.folders.forEach(function (other, i) {
              if (other.source !== row.source) return;
              if (value === 'new') fields[i].querySelector('input').value = label;
              sync(fields[i], value);
              n++;
            });
            hideApply();
            dialog.querySelector('.import-applied').textContent = t('import.appliedPlatform', {n: n, platform: ctx.source(row.source)});
          };
          legacyButtons[index].onclick = function () {
            hideApply();
            dialog.querySelector('.import-applied').textContent = '';
            sync(field, 'legacy');
          };
        });
        dialog.querySelector('[data-cancel]').onclick = function () { dialog.close(); };
        dialog.addEventListener('keydown', function (ev) {
          if (ev.key !== 'Tab') return;
          var nodes = Array.from(dialog.querySelectorAll('button,input,select,summary')).filter(function (n) { return !n.disabled && n.getClientRects().length; });
          var first = nodes[0], last = nodes[nodes.length - 1];
          if (ev.shiftKey && document.activeElement === first) { ev.preventDefault(); last.focus(); }
          else if (!ev.shiftKey && document.activeElement === last) { ev.preventDefault(); first.focus(); }
        });
        dialog.addEventListener('close', function () {
          dialog.remove();
          if (focus && focus.isConnected) focus.focus({preventScroll: true});
          resolve(result);
        });
        dialog.querySelector('form').onsubmit = function (ev) {
          ev.preventDefault();
          var choices = [], seen = new Set(), shared = false;
          error.textContent = '';
          for (var i = 0; i < report.folders.length; i++) {
            var row = report.folders[i], field = fields[i], mode = field.dataset.targetMode;
            var choice = {key: row.key};
            if (!mode) { error.textContent = t('import.chooseAll'); return; }
            if (mode === 'new') {
              var label = field.querySelector('input').value.trim();
              if (!label) { error.textContent = t('import.nameRequired'); return; }
              var existing = matches(row.source, label);
              if (existing.length) {
                // 确认撞名后仍由用户点击最终导入，不自动提交其他条目。
                (function (selectedField) {
                  confirmExisting(selectedField.querySelector('.import-confirm'), existing, label, function (aid) { sync(selectedField, accountPrefix + aid); });
                })(field);
                return;
              }
              choice.new_label = label;
              var key = JSON.stringify([row.source, label]);
              if (seen.has(key)) shared = true;
              seen.add(key);
            } else {
              var aid = accountId(field.querySelector('[name=target]').value);
              if (mode !== 'legacy' && !ctx.accounts(row.source).some(function (a) { return a.id === aid; })) {
                error.textContent = t('import.chooseAll');
                return;
              }
              choice.account_id = mode === 'legacy' ? '' : aid;
            }
            choices.push(choice);
          }
          function finish(confirmed) { result = {choices: choices, shared_confirmed: confirmed}; dialog.close(); }
          if (shared) {
            var confirmation = dialog.querySelector('.import-shared');
            confirmation.innerHTML = '<p>' + e(t('import.shared')) + '</p><button type="button" data-confirm-shared>' + e(t('import.confirmShared')) + '</button>';
            confirmation.querySelector('button').onclick = function () { finish(true); };
          } else finish(false);
        };
        document.body.appendChild(dialog);
        dialog.showModal();
      });
    }
    return {render: render, chooseTargets: chooseTargets, reset: function () { draft = null; }};
  }};
})();

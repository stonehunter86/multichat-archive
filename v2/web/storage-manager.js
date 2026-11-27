(function () {
  'use strict';
  window.StorageUI = {mount: function (root, ctx) {
    var api = window.pywebview.api;
    var t = ctx.t;
    var e = ctx.esc;
    var alive = true;
    var sequence = 0;
    var timer;
    var box = document.createElement('section');
    box.className = 'storage-management';
    box.innerHTML = '<h4>'+e(t('storage.total'))+'</h4><p class="settings-note">'+e(t('storage.scope'))+'</p>'+
      '<button class="set-btn" data-storage-refresh>'+e(t('storage.refresh'))+'</button>'+
      '<p class="storage-status" role="status"></p><div class="storage-categories"></div><div class="storage-external"></div>';
    root.appendChild(box);
    var status = box.querySelector('.storage-status');
    function size(n) {
      if (n < 1024) return n+' B';
      if (n < 1048576) return (n/1024).toFixed(1)+' KiB';
      if (n < 1073741824) return (n/1048576).toFixed(1)+' MiB';
      return (n/1073741824).toFixed(1)+' GiB';
    }
    function check(result) {
      if (!result || result.error_code) throw new Error(t('error.'+(result && result.error_code || 'storageUnavailable')));
      return result;
    }
    function opening(button, invoke) {
      button.onclick = async function () {
        try { check(await invoke()); }
        catch (error) { if (alive) status.textContent = error.message; }
      };
    }
    function render(result, token) {
      status.textContent = t(result.complete?'storage.complete':'storage.partial', {size:size(result.bytes), n:result.files})+
        ' · '+t('storage.measured')+' '+new Date(result.measured_at).toLocaleString();
      var categories = box.querySelector('.storage-categories');
      categories.replaceChildren();
      result.categories.forEach(function (row) {
        var card = document.createElement('article');
        card.className = 'storage-category';
        card.innerHTML = '<h4>'+e(t('storage.category.'+row.name))+'</h4><p>'+e(size(row.bytes))+' · '+e(t('storage.files',{n:row.files}))+'</p>'+
          '<p class="settings-note">'+e(t('storage.purpose.'+row.name))+'</p><p class="storage-path">'+e(row.path)+'</p>'+
          '<button class="set-btn">'+e(t('storage.open'))+'</button>';
        opening(card.querySelector('button'), function () { return api.open_storage_folder(row.name); });
        categories.appendChild(card);
      });
      var external = box.querySelector('.storage-external');
      external.innerHTML = '<h4>'+e(t('storage.external'))+'</h4><p class="settings-note">'+e(t('storage.externalScope'))+'</p>';
      if (!result.external.length) external.insertAdjacentHTML('beforeend','<p>'+e(t('storage.noExternal'))+'</p>');
      result.external.forEach(function (row, index) {
        var card = document.createElement('article');
        card.className = 'storage-category';
        card.innerHTML = '<p class="storage-path">'+e(row.path)+'</p><p>'+e(t(row.exists?'storage.exists':'storage.inaccessible'))+'</p>';
        if (row.exists) {
          var open = document.createElement('button');
          open.className = 'set-btn';
          open.textContent = t('storage.open');
          opening(open, function () { return api.open_storage_export(token,index); });
          card.appendChild(open);
        }
        external.appendChild(card);
      });
    }
    async function refresh() {
      if (typeof api.start_storage_scan !== 'function') return;
      var request = ++sequence;
      clearTimeout(timer);
      status.textContent = t('storage.scanning');
      try {
        var started = check(await api.start_storage_scan());
        async function poll() {
          try {
            var value = check(await api.get_storage_scan(started.token));
            if (!alive || request !== sequence) return;
            if (value.state === 'scanning') timer = setTimeout(poll,180);
            else if (value.state === 'complete') render(value.result,started.token);
            else status.textContent = t('error.storageUnavailable');
          } catch (error) { if (alive && request === sequence) status.textContent = error.message; }
        }
        if (alive && request === sequence) await poll();
      } catch (error) { if (alive && request === sequence) status.textContent = error.message; }
    }
    box.querySelector('[data-storage-refresh]').onclick = refresh;
    var disposeHistory = window.BackupManager.mount(root,{t:t,esc:e,refreshUsage:refresh});
    refresh();
    return function () {
      alive = false;
      sequence++;
      clearTimeout(timer);
      disposeHistory();
    };
  }};
})();

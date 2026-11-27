// SPDX-License-Identifier: GPL-3.0-or-later
(function(){
'use strict';
window.VaultUI={create:function(ctx){
  var raw=null,context=null,retired=false,menu=null,dialog=null,child=null,state=null,working=false,loading=false,required=false,ready=null;
  var t=ctx.t,e=ctx.esc,launcher=document.getElementById('vault-name');
  var menuSeq=0,openingMenu=false,loadSeq=0,more=null,moreReturn=null;
  var controls=new Set(['ensure_vault','get_vault_state','switch_vault','create_vault','open_vault',
    'recover_vault_registry','exit_vault_selection','get_settings','save_settings','manage_vault','show_vault_folder']);
  function abandoned(){return new Promise(function(){});}
  function install(){
    if(raw===window.pywebview.api)return;
    if(window.pywebview.api.__vaultBridge===true)return;
    raw=window.pywebview.api;
    window.pywebview.api=new Proxy(raw,{get:function(target,name){
      if(name==='__vaultBridge')return true;
      var value=target[name];if(typeof value!=='function')return value;
      if(controls.has(name))return value.bind(target);
      return function(){
        var args=Array.from(arguments),origin=context;
        if(retired)return abandoned();
        // Old synthetic bridges without a context remain compatible with existing checks.
        if(!origin || typeof raw.vault_request!=='function')return value.apply(target,args);
        return Promise.resolve().then(function(){return raw.vault_request(origin,name,args);}).then(function(result){
          if(origin!==context || result && result.error_code==='vaultContextExpired')return abandoned();
          return result;
        },function(error){if(origin!==context)return abandoned();throw error;});
      };
    }});
  }
  function use(value){if(value)context=value;}
  function api(){return window.pywebview.api;}
  function closeMenu(){++menuSeq;openingMenu=false;if(menu){menu.remove();menu=null;}launcher.setAttribute('aria-expanded','false');}
  function message(result){
    if(!dialog){if(result && result.error_code)ctx.status(ctx.error(result),true);return;}
    var box=dialog.querySelector('.vault-error');box.textContent=result && result.notice?result.notice:result && result.error_code?ctx.error(result)+(result.detail?'\n'+result.detail:''):'';
    if(result && result.created_path)box.textContent+='\n'+t('vault.createdKept',{path:result.created_path});
    if(result && result.preserved_path)box.textContent=t('vault.preserved',{path:result.preserved_path});
    dialog.querySelector('[data-vault-recover]').hidden=!(result && result.error_code==='vaultRegistryInvalid');
  }
  function setWorking(value){
    working=value;
    var disabled=value||loading;
    if(dialog)dialog.querySelectorAll('button,input').forEach(function(n){n.disabled=disabled;});
    if(child)child.querySelectorAll('button,input').forEach(function(n){n.disabled=disabled;});
    launcher.disabled=disabled;
  }
  function close(){
    if(working)return;
    if(more){closeMore();return;}
    if(child){child.close();return;}
    if(dialog){
      if(required){api().exit_vault_selection();return;}
      dialog.close();
    }
  }
  function complete(result){
    use(result.context);
    if(required){
      var resolve=ready;ready=null;required=false;
      if(child)child.close();if(dialog)dialog.close();if(resolve)resolve(result);
    }else if(result.changed){ctx.changed(result);}
    else{if(child)child.close();if(dialog)dialog.close();closeMenu();}
  }
  function run(method,args){
    if(working || loading || (!required && ctx.busy())){message({error_code:'vaultBusy'});return;}
    setWorking(true);
    Promise.resolve().then(function(){return api()[method].apply(api(),args||[]);}).then(function(result){
      if(result && result.ok && result.updated){
        if(child)child.close();
        if(result.was_current && result.vault && ctx.renamed)ctx.renamed(result.vault.name);
        load().then(function(){if(result.retained_path)message({notice:t('vault.moveDone',{path:result.retained_path})});});
        return;
      }
      if(result && result.ok){complete(result);return;}
      message(result);
      if(child && result && result.error_code)child.querySelector('[role="alert"]').textContent=ctx.error(result);
      if(result && result.preserved_path)load(result);
    }).catch(function(error){message({error_code:'vaultInvalid',detail:String(error)});})
      .finally(function(){setWorking(false);});
  }
  function choose(id){
    if(working || loading || (!required && ctx.busy())){message({error_code:'vaultBusy'});return;}
    if(state && id===state.current){closeMenu();if(dialog)close();return;}
    closeMenu();run('switch_vault',[id,context]);
  }
  function rows(root){
    root.textContent='';var list=state && state.vaults || [];
    if(!list.length){var empty=document.createElement('p');empty.className='vault-none';empty.textContent=t('vault.none');root.appendChild(empty);}
    list.forEach(function(row){
      var button=document.createElement('button');button.type='button';button.className='vault-row'+(row.id===state.current?' current':'');
      button.setAttribute('data-vault-id',row.id);button.setAttribute('aria-current',row.id===state.current?'true':'false');
      var managed=root.classList.contains('vault-list');
      button.title=managed?row.path:row.name;
      button.innerHTML='<span class="vault-row-info"><span class="vault-row-name">'+e(row.name)+'</span>'+(managed?'<span class="vault-row-path">'+e(row.path)+'</span>':'')+'</span><span class="vault-check">'+(row.id===state.current?'✓':'')+'</span>';
      button.onclick=function(){choose(row.id);};
      if(root.classList.contains('vault-list')){
        var entry=document.createElement('div');entry.className='vault-entry';entry.appendChild(button);
        var moreButton=document.createElement('button');moreButton.type='button';moreButton.className='vault-more';
        moreButton.dataset.vaultMore=row.id;moreButton.textContent='⋮';moreButton.setAttribute('aria-label',t('vault.actions',{name:row.name}));moreButton.setAttribute('aria-haspopup','menu');
        moreButton.onclick=function(event){event.stopPropagation();showMore(row,moreButton);};entry.appendChild(moreButton);root.appendChild(entry);
      }else root.appendChild(button);
    });
  }
  function closeMore(){if(more){more.remove();more=null;}if(moreReturn && moreReturn.isConnected)moreReturn.focus();}
  function bindChildBackdrop(own){
    var down=false;
    function outside(event){var r=own.getBoundingClientRect();return event.clientX<r.left || event.clientX>r.right || event.clientY<r.top || event.clientY>r.bottom;}
    own.addEventListener('pointerdown',function(event){down=event.target===own && outside(event);});
    own.addEventListener('click',function(event){if(down && event.target===own && outside(event) && !working)own.close();down=false;});
  }
  function actionForm(action,row){
    closeMore();if(working)return;
    child=document.createElement('dialog');child.className='vault-create-dialog vault-action-dialog';
    var title=t('vault.'+action),body=action==='rename'?'<label>'+e(t('vault.name'))+'<input maxlength="120" required value="'+e(row.name)+'"></label>':'<p>'+e(t(action==='remove'?'vault.removeNote':'vault.moveNote',{name:row.name,path:row.path}))+'</p>';
    child.innerHTML='<form><h2>'+e(title)+'</h2>'+body+'<p role="alert"></p><footer><button type="submit"'+(action==='remove'?' class="vault-danger"':'')+'>'+e(title)+'</button><button type="button" data-cancel>'+e(t('vault.cancel'))+'</button></footer></form>';
    child.querySelector('form').onsubmit=function(event){event.preventDefault();run('manage_vault',[action,row.id,action==='rename'?child.querySelector('input').value:null,true,context]);};
    child.querySelector('[data-cancel]').onclick=function(){if(!working)child.close();};
    child.oncancel=function(event){if(working)event.preventDefault();};
    var own=child;child.addEventListener('close',function(){own.remove();if(child===own)child=null;var button=dialog && Array.from(dialog.querySelectorAll('[data-vault-more]')).find(function(n){return n.dataset.vaultMore===row.id;});if(button)button.focus();});
    bindChildBackdrop(child);document.body.appendChild(child);child.showModal();(child.querySelector('input')||child.querySelector('[data-cancel]')).focus();
  }
  function showMore(row,button){
    closeMore();moreReturn=button;more=document.createElement('div');more.className='vault-more-menu';more.setAttribute('role','menu');
    ['rename','move','show','remove'].forEach(function(action){
      var b=document.createElement('button');b.type='button';b.dataset.vaultAction=action;b.setAttribute('role','menuitem');b.textContent=t('vault.'+action);if(action==='remove')b.className='vault-danger';
      b.onclick=function(){if(action==='show'){closeMore();run('show_vault_folder',[row.id,context]);}else actionForm(action,row);};more.appendChild(b);
    });
    dialog.appendChild(more);var r=button.getBoundingClientRect(),d=dialog.getBoundingClientRect();
    more.style.left=Math.max(8,Math.min(r.right-d.left,dialog.clientWidth-more.offsetWidth-8))+'px';
    more.style.top=Math.max(8,Math.min(r.top-d.top,dialog.clientHeight-more.offsetHeight-8))+'px';
    more.onkeydown=function(event){
      if(event.key==='Escape'){event.preventDefault();event.stopPropagation();closeMore();}
      if(event.key==='ArrowDown'||event.key==='ArrowUp'||event.key==='Tab'){
        event.preventDefault();var nodes=Array.from(more.querySelectorAll('button')),i=nodes.indexOf(document.activeElement);nodes[(i+(event.key==='ArrowUp'||event.shiftKey?-1:1)+nodes.length)%nodes.length].focus();
      }
    };more.querySelector('button').focus();
  }
  function createForm(){
    if(working)return;
    child=document.createElement('dialog');child.className='vault-create-dialog';
    child.innerHTML='<form><h2>'+e(t('vault.new'))+'</h2><label>'+e(t('vault.name'))+'<input maxlength="120" required value="Multichat Vault"></label><p role="alert"></p><footer><button type="submit">'+e(t('vault.chooseLocation'))+'</button><button type="button" data-cancel>'+e(t('vault.cancel'))+'</button></footer></form>';
    child.querySelector('form').onsubmit=function(event){event.preventDefault();run('create_vault',[child.querySelector('input').value,context]);};
    child.querySelector('[data-cancel]').onclick=function(){if(!working)child.close();};
    child.oncancel=function(event){if(working)event.preventDefault();};
    var own=child;child.addEventListener('close',function(){own.remove();if(child===own)child=null;if(dialog)dialog.querySelector('[data-vault-create]').focus();});
    bindChildBackdrop(child);document.body.appendChild(child);child.showModal();child.querySelector('input').focus();
  }
  function render(){
    if(!dialog)return;
    dialog.innerHTML='<button type="button" class="vault-close" aria-label="'+e(t(required?'vault.exit':'catalog.close'))+'">×</button>'+
      '<aside class="vault-list-panel"><h2>'+e(t('vault.count',{count:(state && state.vaults || []).length}))+'</h2><div class="vault-list"></div></aside>'+
      '<main class="vault-manager-main"><header><img src="assets/logo-mark.svg" alt=""><h1>MultiChat Archive</h1><p class="vault-version">'+e(state && state.version || ctx.version)+'</p></header>'+
      '<section class="vault-action"><div><h2>'+e(t('vault.new'))+'</h2><p>'+e(t('vault.newDescription'))+'</p></div><button type="button" data-vault-create>'+e(t('vault.createShort'))+'</button></section>'+
      '<section class="vault-action"><div><h2>'+e(t('vault.openLocal'))+'</h2><p>'+e(t('vault.openDescription'))+'</p></div><button type="button" data-vault-open>'+e(t('vault.openShort'))+'</button></section>'+
      '<p class="vault-legacy-note">'+e(t('vault.legacyWriter'))+'</p><p class="vault-error" role="alert"></p><div class="vault-recovery"><button type="button" data-vault-retry>'+e(t('vault.retry'))+'</button><button type="button" data-vault-recover hidden>'+e(t('vault.recover'))+'</button></div></main>';
    rows(dialog.querySelector('.vault-list'));
    dialog.querySelector('.vault-close').onclick=close;
    dialog.querySelector('[data-vault-create]').onclick=createForm;
    dialog.querySelector('[data-vault-open]').onclick=function(){run('open_vault',[context]);};
    dialog.querySelector('[data-vault-retry]').onclick=function(){run('ensure_vault');};
    dialog.querySelector('[data-vault-recover]').onclick=function(){if(window.confirm(t('vault.recoverConfirm')))run('recover_vault_registry',[true]);};
    dialog.querySelector('.vault-recovery').hidden=!required;
    setWorking(working);
  }
  function load(initial){
    var request=++loadSeq,owner=dialog;
    loading=true;if(owner)owner.setAttribute('aria-busy','true');setWorking(working);
    return api().get_vault_state().then(function(result){
      if(request!==loadSeq || owner!==dialog)return;
      if(result && !result.error_code){state=result;use(result.context);}else state={vaults:[],current:null};
      var feedback=initial && initial.error_code?initial:result;
      if(initial && initial.preserved_path && result && !result.error_code)feedback=initial;
      render();message(feedback);
    }).catch(function(error){if(request!==loadSeq || owner!==dialog)return;render();message({error_code:'vaultInvalid',detail:String(error)});})
      .finally(function(){if(request===loadSeq){loading=false;if(dialog)dialog.setAttribute('aria-busy','false');setWorking(working);}});
  }
  function open(options){
    closeMenu();if(dialog)return;
    required=!!(options && options.required);
    var promise=new Promise(function(resolve){ready=required?resolve:null;});
    dialog=document.createElement('dialog');dialog.className='vault-manager';dialog.setAttribute('aria-label',t('vault.manage'));
    var own=dialog,backdropDown=false;
    function outside(event){var r=own.getBoundingClientRect();return event.clientX<r.left || event.clientX>r.right || event.clientY<r.top || event.clientY>r.bottom;}
    own.addEventListener('pointerdown',function(event){backdropDown=event.target===own && outside(event);if(backdropDown && more){closeMore();backdropDown=false;}});
    own.addEventListener('click',function(event){if(backdropDown && event.target===own && outside(event))close();backdropDown=false;});
    own.addEventListener('cancel',function(event){event.preventDefault();close();});
    own.addEventListener('close',function(){closeMore();own.remove();if(dialog===own)dialog=null;launcher.focus({preventScroll:true});});
    document.body.appendChild(own);render();own.showModal();load(options && options.initial);
    return promise;
  }
  function toggle(){
    if(menu || openingMenu){closeMenu();return;}if(!raw)return;
    openingMenu=true;var request=++menuSeq;
    api().get_vault_state().then(function(result){
      if(request!==menuSeq)return;openingMenu=false;
      if(!result || result.error_code){open({initial:result});return;}
      state=result;use(result.context);menu=document.createElement('div');menu.className='vault-switcher';menu.setAttribute('role','menu');rows(menu);
      var manage=document.createElement('button');manage.type='button';manage.className='vault-manage-link';manage.textContent=t('vault.manage');manage.onclick=function(){open();};menu.appendChild(manage);
      document.body.appendChild(menu);var r=launcher.getBoundingClientRect();menu.style.left=Math.max(8,Math.min(r.left,innerWidth-menu.offsetWidth-8))+'px';menu.style.bottom=(innerHeight-r.top+6)+'px';
      menu.onkeydown=function(event){
        var nodes=Array.from(menu.querySelectorAll('button')),i=nodes.indexOf(document.activeElement);
        if(['ArrowDown','ArrowUp','Tab','Home','End'].includes(event.key)){
          event.preventDefault();var next=event.key==='Home'?0:event.key==='End'?nodes.length-1:i+(event.key==='ArrowUp'||event.shiftKey?-1:1);
          nodes[(next+nodes.length)%nodes.length].focus();
        }
      };
      launcher.setAttribute('aria-expanded','true');menu.querySelector('button').focus();
    }).catch(function(error){if(request!==menuSeq)return;openingMenu=false;message({error_code:'vaultInvalid',detail:String(error)});});
  }
  launcher.onclick=toggle;
  document.addEventListener('pointerdown',function(event){if(more && !more.contains(event.target) && !event.target.closest('[data-vault-more]'))closeMore();if((menu || openingMenu) && !(menu && menu.contains(event.target)) && !launcher.contains(event.target))closeMenu();});
  document.addEventListener('keydown',function(event){if((menu || openingMenu) && event.key==='Escape'){event.preventDefault();closeMenu();launcher.focus();}});
  return {install:install,use:use,open:open,retire:function(value){use(value);retired=true;},context:function(){return context;}};
}};
})();


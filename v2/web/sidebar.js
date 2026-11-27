// SPDX-License-Identifier: GPL-3.0-or-later
(function(){'use strict';
window.SidebarUI={create:function(ctx){
  var state={groups:[],accounts:{}},menu=null,dialog=null,failed=false,saving=false;
  var loadFailure='',loadSeq=0;
  var dragging=null,suppressClickUntil=0;
  var exportLoading=false,exportDialog=null,summaryDialog=null;
  var e=ctx.esc,t=ctx.t;
  function api(){return window.pywebview.api;}
  function closeMenu(){if(menu){menu.remove();menu=null;}}
  function group(s){return state.groups.find(function(g){return g.source===s;});}
  function groupName(s){return (group(s)||{}).label || ctx.source(s);}
  function hidden(s,aid){return failed || !!((group(s)||{}).hidden || (aid && (state.accounts[aid]||{}).hidden));}
  function orderedAccounts(source,rows){
    var ids=(state.account_order || {})[source] || [],result=[];
    ids.forEach(function(id){var row=rows.find(function(a){return a.id===id;});if(row)result.push(row);});
    rows.forEach(function(a){if(result.indexOf(a)===-1)result.push(a);});return result;
  }
  function clearDrag(){
    document.querySelectorAll('.account-dragging,.account-drop-before,.account-drop-after').forEach(function(n){n.classList.remove('account-dragging','account-drop-before','account-drop-after');});
    if(dragging)suppressClickUntil=Date.now()+250;dragging=null;
  }
  function bindDrag(root){
    root.querySelectorAll('[data-account-tab]').forEach(function(button){
      button.addEventListener('click',function(ev){if(dragging || Date.now()<suppressClickUntil){ev.preventDefault();ev.stopImmediatePropagation();}},{capture:true});
      button.ondragstart=function(ev){
        if(failed || saving || ctx.busy()){ev.preventDefault();return;}
        closeMenu();dragging={source:button.dataset.source,id:button.dataset.accountTab};
        button.classList.add('account-dragging');ev.stopPropagation();
        if(ev.dataTransfer){ev.dataTransfer.effectAllowed='move';ev.dataTransfer.setData('text/plain',dragging.id);}
      };
      button.ondragend=function(){clearDrag();};
      button.ondragover=function(ev){
        if(!dragging || dragging.source!==button.dataset.source || saving || ctx.busy())return;
        ev.preventDefault();ev.stopPropagation();if(ev.dataTransfer)ev.dataTransfer.dropEffect='move';
        root.querySelectorAll('.account-drop-before,.account-drop-after').forEach(function(n){n.classList.remove('account-drop-before','account-drop-after');});
        var box=button.getBoundingClientRect(),after=ev.clientX>box.left+box.width/2;
        button.classList.add(after?'account-drop-after':'account-drop-before');
        var strip=button.closest('.account-tabs'),bounds=strip.getBoundingClientRect();
        if(ev.clientX<bounds.left+20)strip.scrollLeft-=15;else if(ev.clientX>bounds.right-20)strip.scrollLeft+=15;
      };
      button.ondragleave=function(){button.classList.remove('account-drop-before','account-drop-after');};
      button.ondrop=function(ev){
        if(!dragging)return;
        ev.preventDefault();ev.stopPropagation();
        var moving=dragging,box=button.getBoundingClientRect(),after=ev.clientX>box.left+box.width/2;clearDrag();
        if(moving.source!==button.dataset.source || moving.id===button.dataset.accountTab || saving || ctx.busy())return;
        var rows=orderedAccounts(moving.source,ctx.accounts().filter(function(a){return a.source===moving.source && !hidden(moving.source,a.id);}));
        var ids=rows.map(function(a){return a.id;}),next=ids.filter(function(id){return id!==moving.id;});
        if(next.length===ids.length)return;
        var index=next.indexOf(button.dataset.accountTab);if(index<0)return;
        next.splice(index+(after?1:0),0,moving.id);
        if(next.join('\n')!==ids.join('\n'))commit('reorder_accounts',{source:moving.source,account_ids:next});
      };
    });
  }
  async function reload(){
    if(typeof api().get_sidebar!=='function')return;
    var request=++loadSeq;
    try{
      var r=await api().get_sidebar();if(request!==loadSeq)return;
      if(!r || r.error_code)throw new Error(ctx.error(r));state=r;failed=false;loadFailure='';
    }catch(err){if(request!==loadSeq)return;failed=true;loadFailure=String(err);closeMenu();clearDrag();}
    return {sidebar_warning:failed};
  }
  async function commit(action,opts){
    if(saving || ctx.busy())return false;
    saving=true;var buttons=dialog?Array.from(dialog.querySelectorAll('button,input,select')):[];
    buttons.forEach(function(b){b.disabled=true;});
    try{
      if(failed)throw new Error(t('sidebar.unavailable'));
      var r=await api().edit_sidebar(action,opts);
      if(!r || r.error_code)throw new Error(ctx.error(r));
      state=r;ctx.changed();if(r.operation_log_warning)ctx.status(t('operations.warning',{error:r.operation_log_warning}));return true;
    }catch(err){if(dialog)dialog.querySelector('[role="alert"]').textContent=String(err);else ctx.status(String(err),true);return false;}
    finally{saving=false;buttons.forEach(function(b){b.disabled=false;});}
  }
  function openForm(action,s,aid){
    closeMenu();if(ctx.busy()){ctx.status(t('project.busy'),true);return;}
    if(failed){ctx.status(t('sidebar.unavailable'),true);return;}
    var focus=document.activeElement,creating=action==='create_group',removing=action.indexOf('hide_')===0;
    var title=t(creating?'sidebar.create':removing?'sidebar.remove':'sidebar.rename');
    var value=aid?ctx.accountName(aid):groupName(s);
    dialog=document.createElement('dialog');dialog.className='sidebar-dialog';dialog.setAttribute('aria-label',title);
    var body=creating?'<label>'+e(t('settings.platform'))+'<select name="source">'+ctx.platforms.map(function(k){
      return '<option value="'+e(k)+'">'+e(ctx.source(k))+'</option>';
    }).join('')+'</select></label>':'';
    body+=removing?'<p>'+e(t(aid?'sidebar.confirmAccount':'sidebar.confirmGroup'))+'</p>':'<label>'+e(t('sidebar.displayName'))+'<input name="label" maxlength="80" required></label>';
    dialog.innerHTML='<form><h2>'+e(title)+'</h2>'+body+'<p role="alert"></p><div class="sidebar-dialog-actions"><button type="submit"'+(removing?' class="sidebar-remove"':' class="primary-btn"')+'>'+e(t(removing?'sidebar.confirm': 'sidebar.save'))+'</button><button type="button" data-cancel>'+e(t('sidebar.cancel'))+'</button></div></form>';
    var form=dialog.querySelector('form'),input=form.elements.label;
    if(input)input.value=creating?groupName('claude'):value;
    if(creating)form.elements.source.onchange=function(){input.value=groupName(this.value);};
    dialog.querySelector('[data-cancel]').onclick=function(){dialog.close();};
    dialog.addEventListener('cancel',function(ev){if(saving)ev.preventDefault();});
    dialog.addEventListener('keydown',function(ev){
      if(ev.key!=='Tab')return;var nodes=Array.from(dialog.querySelectorAll('button,input,select')).filter(function(n){return !n.disabled;});
      if(!nodes.length){ev.preventDefault();return;}var first=nodes[0],last=nodes[nodes.length-1];
      if(ev.shiftKey && document.activeElement===first){ev.preventDefault();last.focus();}
      else if(!ev.shiftKey && document.activeElement===last){ev.preventDefault();first.focus();}
    });
    dialog.addEventListener('close',function(){dialog.remove();dialog=null;(focus && focus.isConnected?focus:document.getElementById('search')).focus({preventScroll:true});});
    form.onsubmit=async function(ev){ev.preventDefault();var opts={source:creating?form.elements.source.value:s};
      if(aid)opts.account_id=aid;if(removing)opts.confirmed=true;else opts.label=input.value.trim();
      if(await commit(action,opts))dialog.close();
    };
    document.body.appendChild(dialog);dialog.showModal();if(input){input.focus();input.select();}
  }
  function openSummary(source,returnFocus){
    closeMenu();if(summaryDialog || dialog || exportDialog || saving || ctx.busy())return;
    var counts=ctx.summary(source),view=document.createElement('dialog'),backdropDown=false;
    summaryDialog=view;view.className='sidebar-dialog sidebar-summary-dialog';
    var title=t('sidebar.summaryTitle',{name:groupName(source)});
    view.setAttribute('aria-label',title);
    view.innerHTML='<div class="sidebar-summary-heading"><h2>'+e(title)+'</h2><button type="button" data-summary-close aria-label="'+e(t('catalog.close'))+'">×</button></div><p class="sidebar-summary-body">'+
      e(t('sidebar.summaryCounts',counts))+'\n'+e(t('sidebar.summaryMaterials',counts))+'</p>';
    var close=view.querySelector('[data-summary-close]');close.onclick=function(){view.close();};
    function outside(ev){var r=view.getBoundingClientRect();return ev.clientX<r.left || ev.clientX>r.right || ev.clientY<r.top || ev.clientY>r.bottom;}
    view.addEventListener('pointerdown',function(ev){backdropDown=outside(ev);});
    view.addEventListener('click',function(ev){if(backdropDown && outside(ev))view.close();backdropDown=false;});
    view.addEventListener('keydown',function(ev){if(ev.key==='Tab'){ev.preventDefault();close.focus();}});
    view.addEventListener('close',function(){
      view.remove();summaryDialog=null;
      var focus=returnFocus && returnFocus.isConnected?returnFocus:Array.from(document.querySelectorAll('[data-source-base]')).find(function(n){return n.dataset.sourceBase===source;});
      (focus || document.getElementById('search')).focus({preventScroll:true});
    });
    document.body.appendChild(view);view.showModal();close.focus();
  }
  async function openExports(source,aid,returnFocus){
    closeMenu();if(exportLoading || exportDialog || saving || ctx.busy())return;
    exportLoading=true;
    async function open(row){
      var result=await api().open_export_folder(source,aid,row.id);
      if(!result || result.error_code){if(result && result.error_code==='exportLocationMissing')row.available=false;throw new Error(ctx.error(result));}
      ctx.status(t(result.shared?'export.openedShared':'export.opened',{path:result.path}));
    }
    function show(rows,message){
      var focus=returnFocus || document.activeElement,view=document.createElement('dialog'),backdropDown=false;exportDialog=view;
      view.className='sidebar-dialog export-locations-dialog';view.setAttribute('aria-label',t('export.locationsTitle'));
      view.innerHTML='<h2>'+e(t('export.locationsTitle'))+'</h2><p>'+e(groupName(source)+(aid?' · '+ctx.accountName(aid):''))+'</p><p class="export-locations-hint">'+e(rows.length?t('export.locationsHint'):message?'':t('export.noHistory'))+'</p><div class="export-locations-list"></div><p role="alert">'+e(message || '')+'</p><div class="sidebar-dialog-actions"><button type="button" data-export-close>'+e(t('catalog.close'))+'</button></div>';
      var list=view.querySelector('.export-locations-list');
      rows.forEach(function(row){
        var item=document.createElement('div');item.className='export-location-item';
        var button=document.createElement('button');button.type='button';button.className='export-location';button.disabled=!row.available;
        button.innerHTML='<strong>'+e(row.created_at.replace('T',' ')+' · '+t(row.kind==='project'?'export.kindProject':'export.kindArchive'))+'</strong>'+(row.shared?'<span class="export-location-shared">'+e(t('export.shared'))+'</span>':'')+(!row.available?'<span>'+e(t('error.exportLocationMissing'))+'</span>':'');
        var path=document.createElement('textarea');path.className='export-location-path';path.rows=2;path.readOnly=true;path.value=row.path;path.setAttribute('aria-label',t('export.path'));path.onclick=function(){path.select();};
        button.onclick=async function(){
          var buttons=Array.from(view.querySelectorAll('button'));buttons.forEach(function(n){n.disabled=true;});
          try{await open(row);if(view.open)view.close();}
          catch(error){if(view.isConnected)view.querySelector('[role=alert]').textContent=String(error);else ctx.status(String(error),true);}
          finally{buttons.forEach(function(n){n.disabled=n.classList.contains('export-location')?!rows[Array.from(list.children).indexOf(n.parentNode)].available:false;});}
        };item.appendChild(button);item.appendChild(path);list.appendChild(item);
      });
      view.querySelector('[data-export-close]').onclick=function(){view.close();};
      function outside(ev){var r=view.getBoundingClientRect();return ev.clientX<r.left || ev.clientX>r.right || ev.clientY<r.top || ev.clientY>r.bottom;}
      view.addEventListener('pointerdown',function(ev){backdropDown=outside(ev);});
      view.addEventListener('click',function(ev){if(backdropDown && outside(ev))view.close();backdropDown=false;});
      view.addEventListener('keydown',function(ev){
        if(ev.key!=='Tab')return;var nodes=Array.from(view.querySelectorAll('button,textarea')).filter(function(n){return !n.disabled;});
        if(!nodes.length)return;var first=nodes[0],last=nodes[nodes.length-1];
        if(ev.shiftKey && document.activeElement===first){ev.preventDefault();last.focus();}else if(!ev.shiftKey && document.activeElement===last){ev.preventDefault();first.focus();}
      });
      view.addEventListener('close',function(){view.remove();exportDialog=null;
        var target=focus && focus.isConnected?focus:Array.from(document.querySelectorAll(aid?'[data-account-tab]':'[data-source-base]')).find(function(n){return aid?n.dataset.accountTab===aid:n.dataset.sourceBase===source;});
        (target || document.getElementById('search')).focus({preventScroll:true});});
      document.body.appendChild(view);view.showModal();
      view.querySelectorAll('.export-location-path').forEach(function(n){n.style.height=Math.min(120,n.scrollHeight+2)+'px';});
    }
    var rows=[];
    try{
      var result=typeof api().get_export_locations==='function'?await api().get_export_locations(source,aid):{locations:[]};
      if(!result || result.error_code)throw new Error(ctx.error(result));
      rows=result.locations || [];
      if(!rows.length){ctx.status(t('export.noHistory'));show(rows);return;}
      if(rows.length===1 && rows[0].available){await open(rows[0]);if(returnFocus && returnFocus.isConnected)returnFocus.focus({preventScroll:true});return;}
      if(rows.length===1)ctx.status(t('error.exportLocationMissing'),true);
      show(rows);
    }catch(error){ctx.status(String(error),true);show(rows,String(error));}
    finally{exportLoading=false;}
  }
  document.getElementById('side').addEventListener('contextmenu',function(ev){
    if(!window.pywebview || saving)return;
    var account=ev.target.closest('[data-account-tab]'),base=ev.target.closest('[data-source-base]');
    if(!account && !base && ev.target.closest('button,input,a,.t-item,.t-head,.side-brand,.side-bottom'))return;
    ev.preventDefault();closeMenu();
    if(failed)return;
    var s=account?account.dataset.source:base?base.dataset.sourceBase:null,aid=account?account.dataset.accountTab:null;
    var entries=s?[['sidebar.rename',aid?'rename_account':'rename_group'],['sidebar.openExports','open_exports'],['sidebar.remove',aid?'hide_account':'hide_group']]:[['sidebar.create','create_group']];
    if(base && !account)entries.unshift(['sidebar.summary','summary']);
    menu=document.createElement('div');menu.className='sidebar-menu';menu.setAttribute('role','menu');
    entries.forEach(function(entry){var b=document.createElement('button');b.type='button';b.setAttribute('role','menuitem');b.textContent=t(entry[0]);if(entry[0]==='sidebar.remove')b.className='sidebar-remove';b.onclick=function(){if(entry[1]==='summary')openSummary(s,base);else if(entry[1]==='open_exports')openExports(s,aid,account || base);else openForm(entry[1],s,aid);};menu.appendChild(b);});
    menu.onkeydown=function(event){var buttons=Array.from(menu.querySelectorAll('button')),i=buttons.indexOf(document.activeElement);
      if(event.key==='ArrowDown' || event.key==='ArrowUp'){event.preventDefault();buttons[(i+(event.key==='ArrowDown'?1:-1)+buttons.length)%buttons.length].focus();}
      if(event.key==='Escape'){closeMenu();document.getElementById('search').focus();}
    };
    document.body.appendChild(menu);var rect=menu.getBoundingClientRect();menu.style.left=Math.max(0,Math.min(ev.clientX,innerWidth-rect.width))+'px';menu.style.top=Math.max(0,Math.min(ev.clientY,innerHeight-rect.height))+'px';menu.querySelector('button').focus();
  });
  document.addEventListener('pointerdown',function(ev){if(menu && !menu.contains(ev.target))closeMenu();});
  document.addEventListener('keydown',function(ev){if(ev.key==='Escape')closeMenu();});
  return {reload:reload,loadError:function(){return failed?loadFailure || t('sidebar.loadFailed'):'';},name:groupName,hidden:hidden,orderedAccounts:orderedAccounts,bindDrag:bindDrag,
    accountLabel:function(aid,fallback){return (state.accounts[aid]||{}).label || fallback;},
    sources:function(available){
      var all=Array.from(new Set(state.groups.map(function(g){return g.source;}).concat(available)));
      return all.filter(function(s){return !hidden(s);}).sort(function(a,b){
        var first=ctx.source(a).toLowerCase(),second=ctx.source(b).toLowerCase();
        return first<second?-1:first>second?1:(a<b?-1:a>b?1:0);
      });
    }
  };
}};
})();

// SPDX-License-Identifier: GPL-3.0-or-later
(function(){
'use strict';
window.SettingsUI={create:function(ctx){
  var dialog=null,tab='general',memory={},operations={month:'',scroll:0,onlyCompleted:false},compatibility={scroll:0},dispose=null,saveError='',returnFocus=null;
  var e=ctx.esc,t=ctx.t;
  // Recognize only the application's fixed legacy Markdown event vocabulary.
  // Sort recognized events by their full offset time; keep original text inert.
  function operationView(content,raw,onlyCompleted){
    var actions={'导入 / Import':'import','MD导出 / Markdown export':'export',
      '项目MD导出 / Project Markdown export':'project_export','新建或恢复分组 / Create or restore group':'create_group',
      '分组改名 / Rename group':'rename_group','移除分组显示 / Hide group':'hide_group',
      '账号改名 / Rename account':'rename_account','移除账号显示 / Hide account':'hide_account',
      '账号排序 / Reorder accounts':'reorder_accounts','目录管理 / Catalog management':'catalog',
      '还原为新仓库 / Restore as new vault':'restore_history'};
    var outcomes={'成功 / Success':'success','失败 / Failed':'failed','取消 / Cancelled':'cancelled'};
    function node(tag,cls,text){var n=document.createElement(tag);n.className=cls;n.textContent=text;return n;}
    function original(text){if(text.trim())content.appendChild(node('pre','operation-raw',text));}
    content.replaceChildren();
    var chunks=String(raw).split(/(?=^## )/m);
    function eventTime(chunk){
      var match=chunk.match(/^## (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})) \| (.+) \| (.+)\r?$/m);
      return match && actions[match[2]] && outcomes[match[3]] ? Date.parse(match[1]) : NaN;
    }
    // Unknown sections retain their exact slots; recognized chunks move with their body.
    var events=chunks.map(function(chunk,index){return {chunk:chunk,index:index,time:eventTime(chunk)};})
      .filter(function(item){return Number.isFinite(item.time);})
      .sort(function(a,b){return b.time-a.time || a.index-b.index;});
    var next=0;
    chunks.map(function(chunk){return Number.isFinite(eventTime(chunk)) ? events[next++].chunk : chunk;}).forEach(function(chunk){
      var lines=chunk.split('\n'),head=lines[0].replace(/\r$/,''),match=head.match(/^## (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(Z|[+-]\d{2}:\d{2}) \| (.+) \| (.+)$/);
      if(match && actions[match[3]] && outcomes[match[4]]){
        if(onlyCompleted && outcomes[match[4]]==='cancelled')return;
        var article=node('article','operation-event',''),row=node('div','operation-event-line','');
        var time=node('time','operation-time',match[1].replace('T',' '));time.dateTime=match[1]+match[2];
        row.append(time,node('span','operation-action',' · '+t('operations.action.'+actions[match[3]])),node('span','operation-outcome',' · '+t('operations.outcome.'+outcomes[match[4]])));
        article.appendChild(row);
        var details=node('details','operation-details','');details.appendChild(node('summary','',t('operations.details',{zone:match[2]==='Z'?'UTC':'UTC'+match[2]})));
        details.appendChild(node('pre','operation-original',chunk));article.appendChild(details);
        // Unrecognized appended text stays visible as inert text, also retained verbatim above.
        var body=lines.slice(1).filter(function(line){return line.trim();});
        if(body.length && /^(?:—|(?:[a-z_]+=[a-zA-Z0-9_-]+)(?:; [a-z_]+=[a-zA-Z0-9_-]+)*)$/.test(body[0]))body.shift();
        if(body.length)article.appendChild(node('pre','operation-raw',body.join('\n')));
        content.appendChild(article);
      }else{
        var title=head.match(/^# 操作记录 \/ Operation records — (\d{4}-\d{2})$/);
        if(title){content.appendChild(node('h4','operation-month-title',t('operations.title',{month:title[1]})));original(lines.slice(1).join('\n'));}
        else original(chunk);
      }
    });
  }
  function clear(){if(dispose){dispose();dispose=null;}}
  function removeClosedDialog(closed){
    if(dialog!==closed)return;
    clear();
    closed.remove();
    dialog=null;
    ctx.active(false);
    if(returnFocus && returnFocus.isConnected)returnFocus.focus({preventScroll:true});
  }
  function button(k,v,label){return '<button type="button" class="set-btn'+(ctx.values()[k]===v?' on':'')+'" data-k="'+k+'" data-v="'+v+'" aria-pressed="'+String(ctx.values()[k]===v)+'">'+e(label)+'</button>';}
  function render(){
    if(!dialog)return;
    var focused=document.activeElement,focusKey=focused && (focused.dataset.focus || (focused.dataset.k ? focused.dataset.k+':'+focused.dataset.v : ''));
    clear();dialog.setAttribute('aria-label',t('settings.title'));dialog.lang=ctx.values().lang;
    dialog.innerHTML='<header class="settings-heading"><h2>'+e(t('settings.title'))+'</h2><button type="button" class="icobtn settings-close" aria-label="'+e(t('catalog.close'))+'">×</button></header>'+
      '<div class="settings-layout"><nav class="settings-nav" aria-label="'+e(t('settings.title'))+'">'+['general','storage','memories','operations','compatibility'].map(function(id){return '<button type="button" data-settings-tab="'+id+'" aria-current="'+String(tab===id)+'" class="'+(tab===id?'active':'')+'">'+e(t('settings.'+id))+'</button>';}).join('')+'</nav><section class="settings-content"><h3>'+e(t('settings.'+tab))+'</h3><div class="settings-body"></div></section></div><p class="settings-error" role="alert"></p>';
    var body=dialog.querySelector('.settings-body');
    if(tab==='general'){body.innerHTML='<div class="set-row"><span class="set-label">'+e(t('settings.language'))+'</span>'+button('lang','zh','中文')+button('lang','en','English')+'</div><div class="set-row"><span class="set-label">'+e(t('settings.theme'))+'</span>'+['warm','coolgray','celadon','almond','mistblue','mauve'].map(function(v){return button('theme',v,t('theme.'+v));}).join('')+'</div><div class="set-row"><span class="set-label">'+e(t('settings.fontsize'))+'</span>'+['small','medium','large'].map(function(v){return button('fontsize',v,t('fontsize.'+v));}).join('')+'</div>';}
    if(tab==='storage')dispose=window.StorageUI ? window.StorageUI.mount(body,{t:t,esc:e}) : function(){};
    if(tab==='memories')dispose=ctx.memories(body,memory);
    else if(tab==='operations')dispose=mountOperations(body);
    else if(tab==='compatibility')dispose=ctx.compatibility(body,compatibility);
    dialog.querySelector('.settings-error').textContent=saveError;
    dialog.querySelector('.settings-close').onclick=function(){dialog.close();};
    dialog.querySelectorAll('[data-settings-tab]').forEach(function(b){b.onclick=function(){tab=b.dataset.settingsTab;render();dialog.querySelector('[data-settings-tab="'+tab+'"]').focus();};});
    dialog.querySelectorAll('[data-k]').forEach(function(b){b.onclick=function(){ctx.change(b.dataset.k,b.dataset.v);};});
    if(focusKey){
      var target=Array.from(dialog.querySelectorAll('[data-focus],[data-k]')).find(function(n){return (n.dataset.focus || n.dataset.k+':'+n.dataset.v)===focusKey;});
      if(target)target.focus({preventScroll:true});
    }
  }
  function mountOperations(root){
    var alive=true,request=0,loading=false,raw=null;
    root.innerHTML='<p class="settings-note">'+e(t('operations.note'))+'</p><div class="operation-controls"><label>'+e(t('operations.month'))+' <select data-focus="operation-month" class="operation-month" disabled></select></label>'+
      '<label>'+e(t('operations.filter'))+' <select data-focus="operation-filter" class="operation-filter"><option value="all">'+e(t('operations.all'))+'</option><option value="completed">'+e(t('operations.completed'))+'</option></select></label>'+
      '<button type="button" class="set-btn operation-refresh" data-focus="operation-refresh">'+e(t('operations.refresh'))+'</button><button type="button" class="set-btn operation-open" data-focus="operation-open">'+e(t('operations.open'))+'</button></div><p class="operation-status" role="status"></p><div class="operation-content" tabindex="0" data-focus="operation-content" aria-label="'+e(t('operations.readonly'))+'"></div>';
    var select=root.querySelector('.operation-month'),filter=root.querySelector('.operation-filter');
    var content=root.querySelector('.operation-content'),message=root.querySelector('[role=status]');
    filter.value=operations.onlyCompleted?'completed':'all';
    var bridge=function(){return window.pywebview.api;};
    function check(r){if(!r || r.error_code)throw new Error(t('error.operationLogUnavailable'));return r;}
    function showRecords(scroll){
      operationView(content,raw,operations.onlyCompleted);
      message.textContent=operations.onlyCompleted && !content.querySelector('.operation-event') ? t('operations.noCompleted') : '';
      content.scrollTop=scroll;
      operations.scroll=content.scrollTop;
    }
    async function load(restore){
      var current=++request,month=select.value,scroll=typeof restore==='number'?restore:0;operations.month=month;loading=true;content.textContent='';message.textContent=t('operations.loading');
      raw=null;
      try{
        var r=check(await bridge().read_operation_month(month));
        if(!alive || current!==request)return;
        raw=r.content;
        showRecords(scroll);
      }catch(error){if(alive && current===request)message.textContent=String(error);}
      finally{if(alive && current===request)loading=false;}
    }
    async function refresh(){
      var current=++request,scroll=operations.scroll;loading=true;select.disabled=true;message.textContent=t('operations.loading');content.textContent='';
      raw=null;
      try{
        var r=check(await bridge().get_operation_months());
        if(!alive || current!==request)return;
        select.replaceChildren();r.months.forEach(function(month){var option=document.createElement('option');option.value=month;option.textContent=month;select.appendChild(option);});
        if(!r.months.length){message.textContent=t('operations.empty');operations.month='';operations.scroll=0;loading=false;return;}
        select.value=r.months.includes(operations.month)?operations.month:r.months[0];select.disabled=false;
        await load(scroll);
      }catch(error){if(alive && current===request){message.textContent=String(error);loading=false;}}
    }
    select.onchange=load;content.onscroll=function(){if(alive && !loading && content.getClientRects().length)operations.scroll=content.scrollTop;};
    filter.onchange=function(){
      operations.onlyCompleted=filter.value==='completed';
      operations.scroll=0;
      if(raw!==null)showRecords(0);
    };
    root.querySelector('.operation-refresh').onclick=refresh;
    root.querySelector('.operation-open').onclick=async function(){
      var button=this;button.disabled=true;
      try{var r=await bridge().open_operation_folder();if(!r || r.error_code)throw new Error(t('error.operationFolderOpenFailed'));if(alive)message.textContent=t('operations.opened');}
      catch(error){if(alive)message.textContent=String(error);}
      finally{if(alive){button.disabled=false;button.focus({preventScroll:true});}}
    };
    refresh();
    return function(){if(!loading && content.getClientRects().length)operations.scroll=content.scrollTop;alive=false;++request;};
  }
  return {
    open:function(options){
      if(options && options.memory){tab='memories';memory=options.memory;}
      if(options && options.tab==='compatibility')tab='compatibility';
      if(dialog && dialog.open){render();return;}
      // The close event is queued. A route can reopen settings before it fires.
      if(dialog)removeClosedDialog(dialog);
      if(operations.onlyCompleted)operations.scroll=0;
      operations.onlyCompleted=false;
      compatibility.selected='';
      compatibility.filter='all';
      returnFocus=document.activeElement;
      dialog=document.createElement('dialog');dialog.className='settings-dialog';dialog.setAttribute('aria-label',t('settings.title'));
      var backdropDown=false;
      function outside(ev){var r=dialog.getBoundingClientRect();return ev.clientX<r.left || ev.clientX>r.right || ev.clientY<r.top || ev.clientY>r.bottom;}
      dialog.addEventListener('pointerdown',function(ev){backdropDown=ev.target===dialog && outside(ev);});
      dialog.addEventListener('click',function(ev){if(backdropDown && ev.target===dialog && outside(ev))dialog.close();backdropDown=false;});
      dialog.addEventListener('keydown',function(ev){
        if(ev.key!=='Tab')return;
        var nodes=Array.from(dialog.querySelectorAll('button,input,select,textarea,a[href],details > summary,[tabindex]')).filter(function(n){return !n.disabled && (n.tabIndex>=0 || n.matches('summary')) && n.getClientRects().length;});
        if(!nodes.length){ev.preventDefault();return;}
        var first=nodes[0],last=nodes[nodes.length-1];
        if(ev.shiftKey && document.activeElement===first){ev.preventDefault();last.focus();}
        else if(!ev.shiftKey && document.activeElement===last){ev.preventDefault();first.focus();}
      });
      var opened=dialog;
      opened.addEventListener('close',function(){removeClosedDialog(opened);});
      document.body.appendChild(dialog);render();dialog.showModal();ctx.active(true);
    },
    close:function(){if(dialog)dialog.close();},
    refresh:render,
    setError:function(value){saveError=value || '';if(dialog)dialog.querySelector('.settings-error').textContent=saveError;},
    isOpen:function(){return !!dialog;}
  };
}};
})();

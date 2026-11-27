// SPDX-License-Identifier: GPL-3.0-or-later
(function(){
'use strict';
window.ProjectSearchUI={create:function(ctx){
  var dialog=null,returnFocus=null,timer=null,seq=0,exporting=false,exportNotice='';
  var preview=null,previewSeq=0,exportReport=null,opening=false;
  var state={query:'',sort:'time',direction:'desc',rows:[],selected:new Set(),scroll:0,pending:false,error:'',dirty:false};
  var e=ctx.esc,t=ctx.t;
  function saveScroll(){var list=dialog && dialog.querySelector('.project-results');if(list)state.scroll=list.scrollTop;}
  function ordered(){
    function time(row){var n=Date.parse(row.created_at);return isNaN(n)?-Infinity:n;}
    return state.rows.slice().sort(function(a,b){
      if(state.sort==='hits' && a.hits!==b.hits)return state.direction==='desc'?b.hits-a.hits:a.hits-b.hits;
      var x=time(a),y=time(b);
      if(x!==y){
        if(x===-Infinity)return 1;if(y===-Infinity)return -1;
        return state.sort==='time' && state.direction==='asc'?(x<y?-1:1):(x>y?-1:1);
      }
      return a.id.localeCompare(b.id);
    });
  }
  function sortControls(){
    var root=dialog.querySelector('.project-sort');root.dataset.order=state.direction;
    root.innerHTML=['time','hits'].map(function(key){
      var active=state.sort===key,label=t(key==='time'?'project.time':'project.byHits');
      var detail=t('project.'+key+(state.direction==='desc'?'Desc':'Asc'));
      var arrow=active?'<svg class="project-sort-arrow" width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="'+(state.direction==='desc'?'M12 4v16m-5-5 5 5 5-5':'M12 20V4m-5 5 5-5 5 5')+'"/></svg>':'';
      return '<button type="button" data-project-sort="'+key+'" class="project-sort-key'+(active?' active':'')+'" aria-pressed="'+String(active)+'" title="'+e(active?detail:label)+'">'+e(label)+arrow+'</button>';
    }).join('');
    root.querySelectorAll('[data-project-sort]').forEach(function(button){button.onclick=function(){
      var key=button.dataset.projectSort;
      state.direction=state.sort===key?(state.direction==='desc'?'asc':'desc'):'desc';state.sort=key;state.scroll=0;
      sortControls();results();root.querySelector('[data-project-sort="'+key+'"]').focus({preventScroll:true});
    };});
  }
  function loadPreview(){
    var ids=Array.from(state.selected).sort(),key=JSON.stringify(ids);
    if(!ids.length){if(preview){preview=null;++previewSeq;}return;}
    if(preview && preview.key===key)return;
    var request=++previewSeq;preview={key:key,pending:true};
    Promise.resolve().then(function(){return ctx.previewSelected(ids);}).then(function(r){
      if(request!==previewSeq)return;
      preview={key:key,pending:false,value:r,error:!r || r.error_code?ctx.error(r):''};footer();
    }).catch(function(error){if(request===previewSeq){preview={key:key,pending:false,error:String(error)};footer();}});
  }
  function footer(){
    if(!dialog)return;
    loadPreview();
    var visible=new Set(state.rows.map(function(row){return row.id;}));
    var outside=state.pending?0:Array.from(state.selected).filter(function(id){return !visible.has(id);}).length;
    dialog.querySelector('.project-selection').textContent=t('project.selected',{n:state.selected.size})+(outside?' · '+t('project.outside',{n:outside}):'');
    dialog.querySelector('.project-select-all').disabled=state.pending || !state.rows.length;
    dialog.querySelector('.project-deselect').disabled=!state.selected.size;
    dialog.querySelector('.project-export').disabled=exporting || !state.selected.size || !preview || preview.pending || !!preview.error;
    dialog.querySelector('.project-export').textContent=t(exporting?'project.exporting':'project.export');
    dialog.querySelector('.project-export-status').textContent=exportNotice?' · '+exportNotice:'';
    var openButton=dialog.querySelector('.project-export-open');openButton.hidden=!exportReport || !exportReport.export_token;
    openButton.disabled=opening || exporting;openButton.textContent=t('export.openThis');
    dialog.querySelector('.project-preview').textContent=!preview?'':preview.pending?t('export.previewLoading'):preview.error || ctx.previewText(preview.value,t('export.previewSelected',preview.value));
  }
  function results(){
    if(!dialog)return;
    var list=dialog.querySelector('.project-results');
    dialog.querySelector('.project-message').textContent=state.error || (state.pending?t('project.loading'):(!state.query.trim()?'':t('project.results',{n:state.rows.length})));
    list.setAttribute('aria-busy',String(state.pending));
    list.innerHTML=ordered().map(function(row){
      var source=ctx.source(row.source),account=ctx.account(row.account_id);
      return '<div class="project-result"><input type="checkbox" data-project-id="'+e(row.id)+'" aria-label="'+e(t('project.choose',{name:row.name}))+'"'+(state.selected.has(row.id)?' checked':'')+'><span class="project-result-text"><button type="button" class="project-result-title" data-open-project-id="'+e(row.id)+'">'+e(row.name || t('project.untitled'))+'</button><small>'+e(source+' · '+account+' · '+ctx.date(row.created_at)+' · '+t('project.hits',{n:row.hits}))+'</small><span class="project-snippet">'+e(row.snippet)+'</span></span></div>';
    }).join('');
    list.querySelectorAll('[data-project-id]').forEach(function(box){box.onchange=function(){if(box.checked)state.selected.add(box.dataset.projectId);else state.selected.delete(box.dataset.projectId);footer();};});
    list.querySelectorAll('[data-open-project-id]').forEach(function(button){button.onclick=function(){
      saveScroll();
      if(ctx.openConversation(button.dataset.openProjectId,state.query.trim()))dialog.close();
      else{state.error=t('project.missing');results();}
    };});
    list.scrollTop=state.scroll;footer();
  }
  function search(){
    if(timer){clearTimeout(timer);timer=null;}
    var request=++seq,query=state.query.trim();
    state.error='';state.dirty=false;
    if(!query){state.pending=false;state.rows=[];results();return;}
    state.pending=true;results();
    Promise.resolve().then(function(){return ctx.search(query);}).then(function(rows){
      if(request!==seq)return;
      state.rows=rows;state.pending=false;results();
    }).catch(function(error){
      if(request!==seq)return;
      state.pending=false;state.error=t('project.failed',{error:String(error)});results();
    });
  }
  function reset(){
    ++seq;if(timer){clearTimeout(timer);timer=null;}
    state={query:'',sort:'time',direction:'desc',rows:[],selected:new Set(),scroll:0,pending:false,error:'',dirty:false};
    exportNotice='';exportReport=null;ctx.clearReading();render();dialog.querySelector('.project-query').focus();
  }
  function render(){
    if(!dialog)return;
    dialog.setAttribute('aria-label',t('project.title'));
    dialog.innerHTML='<header class="project-heading"><h2>'+e(t('project.title'))+'</h2><button type="button" class="icobtn project-close" aria-label="'+e(t('catalog.close'))+'">×</button></header><div class="project-toolbar"><div class="project-query-wrap"><input type="text" class="project-query" aria-label="'+e(t('project.title'))+'" placeholder="'+e(t('project.placeholder'))+'"><button type="button" class="project-clear" aria-label="'+e(t('project.clear'))+'" title="'+e(t('project.clear'))+'"><svg width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="10" fill="currentColor"/><path class="project-clear-cross" d="m9 9 6 6m0-6-6 6" fill="none" stroke-width="2" stroke-linecap="round"/></svg></button></div><div class="project-sort" role="group" aria-label="'+e(t('project.sort'))+'"></div></div><p class="project-message" role="status"></p><div class="project-results"></div><p class="project-preview" aria-live="polite"></p><footer class="project-footer"><div class="project-selection-status"><span class="project-selection" aria-live="polite"></span><span class="project-export-status" role="status"></span></div><button type="button" class="set-btn project-select-all">'+e(t('project.selectAll'))+'</button><button type="button" class="set-btn project-deselect">'+e(t('project.deselect'))+'</button><button type="button" class="set-btn project-export">'+e(t('project.export'))+'</button></footer>';
    var input=dialog.querySelector('.project-query');input.value=state.query;
    var openButton=document.createElement('button');openButton.type='button';openButton.className='set-btn project-export-open';
    dialog.querySelector('.project-footer').appendChild(openButton);openButton.onclick=function(){
      if(opening || exporting || !exportReport)return;opening=true;var report=exportReport,notice=exportNotice;footer();
      Promise.resolve().then(function(){return ctx.openExportResult(report);}).then(function(r){if(exportReport===report)exportNotice=notice+'\n'+t('export.opened',{path:r.path});})
        .catch(function(error){if(exportReport===report)exportNotice=notice+'\n'+String(error);}).finally(function(){opening=false;footer();});
    };
    sortControls();
    input.oninput=function(){
      state.query=input.value;state.scroll=0;state.rows=[];state.error='';++seq;
      if(timer)clearTimeout(timer);
      state.pending=!!state.query.trim();results();
      timer=setTimeout(search,160);
    };
    input.onkeydown=function(ev){if(ev.key==='Enter'){ev.preventDefault();search();}};
    dialog.querySelector('.project-clear').onclick=reset;
    dialog.querySelector('.project-close').onclick=function(){saveScroll();dialog.close();};
    dialog.querySelector('.project-select-all').onclick=function(){state.rows.forEach(function(row){state.selected.add(row.id);});saveScroll();results();};
    dialog.querySelector('.project-deselect').onclick=function(){state.selected.clear();saveScroll();results();};
    dialog.querySelector('.project-export').onclick=function(){
      if(exporting || !state.selected.size || !preview || preview.pending || preview.error)return;
      var ids=Array.from(state.selected),fingerprint=preview.value.fingerprint;exporting=true;exportNotice='';exportReport=null;footer();
      Promise.resolve().then(function(){return ctx.exportSelected(ids,fingerprint);}).then(function(report){
        if(report && report.cancelled){exportNotice=t('common.cancelled');if(report.operation_log_warning)exportNotice+='\n'+t('operations.warning',{error:report.operation_log_warning});return;}
        exportNotice=!report || report.error_code?ctx.error(report):t('export.result',{conversations:report.conversations,notes:report.attachment_notes,attachments:report.attachments,path:report.path});
        if(report && !report.error_code)exportReport=report;
        if(report && report.error_code==='exportPreviewChanged'){preview=null;++previewSeq;}
        if(report && !report.error_code && report.operation_log_warning)exportNotice+='\n'+t('operations.warning',{error:report.operation_log_warning});
        if(report && !report.error_code && report.export_history_warning)exportNotice+='\n'+t('export.historyWarning',{error:report.export_history_warning});
      }).catch(function(error){exportNotice=String(error);}).finally(function(){exporting=false;footer();});
    };
    results();
  }
  return {
    open:function(){
      if(dialog){dialog.querySelector('.project-query').focus();return;}
      returnFocus=document.activeElement;preview=null;++previewSeq;
      dialog=document.createElement('dialog');dialog.className='project-dialog';
      var backdropDown=false;
      function outside(ev){var r=dialog.getBoundingClientRect();return ev.clientX<r.left || ev.clientX>r.right || ev.clientY<r.top || ev.clientY>r.bottom;}
      dialog.addEventListener('pointerdown',function(ev){backdropDown=ev.target===dialog && outside(ev);});
      dialog.addEventListener('click',function(ev){if(backdropDown && ev.target===dialog && outside(ev)){saveScroll();dialog.close();}backdropDown=false;});
      document.body.appendChild(dialog);render();dialog.showModal();ctx.active(true);
      dialog.addEventListener('keydown',function(ev){
        if(ev.key!=='Tab')return;
        var nodes=Array.from(dialog.querySelectorAll('button,input,select')).filter(function(n){return !n.disabled && n.getClientRects().length;});
        var first=nodes[0],last=nodes[nodes.length-1];
        if(ev.shiftKey && document.activeElement===first){ev.preventDefault();last.focus();}
        else if(!ev.shiftKey && document.activeElement===last){ev.preventDefault();first.focus();}
      });
      dialog.addEventListener('cancel',saveScroll);
      dialog.addEventListener('close',function(){dialog.remove();dialog=null;ctx.active(false);if(returnFocus && returnFocus.isConnected)returnFocus.focus({preventScroll:true});});
      if(state.dirty)search();
      dialog.querySelector('.project-query').focus();
      dialog.querySelector('.project-results').scrollTop=state.scroll;
    },
    refresh:function(){if(dialog){saveScroll();render();}},
    invalidate:function(){state.dirty=true;preview=null;++previewSeq;if(dialog)footer();},
    isOpen:function(){return !!dialog;}
  };
}};
})();

// SPDX-License-Identifier: GPL-3.0-or-later
(function(){'use strict';
window.DiagnosticUI={mount:function(root,ctx,state){
  var alive=true,sequence=0,listSequence=0,working=false,loading=false,rows=[],allRows=[],selected='',bundle=null,previewId='',historyFailed=false;
  var t=ctx.t,e=ctx.esc,origin=ctx.context?ctx.context():'';
  function valid(){return alive && (!ctx.context || origin===ctx.context());}
  function api(){return window.pywebview.api;}
  function node(tag,cls,text){var n=document.createElement(tag);n.className=cls;n.textContent=text;return n;}
  function checked(r){if(!r || r.error_code)throw new Error(r && r.error_code || 'diagnosticUnavailable');return r;}
  function error(error){var key='diag.error.'+(error.message || error);return window.i18nHas(key)?t(key):t('diag.failed');}
  function time(value){var d=new Date(value);return Number.isNaN(d.getTime())?t('diag.unknownTime'):d.toLocaleString(ctx.language?ctx.language():'zh-CN',{hour12:false});}
  function source(value){return ['claude','gpt','deepseek','gemini','grok'].includes(value)?ctx.source(value):t('diag.unknownSource');}
  root.innerHTML='<p class="settings-note">'+e(t('diag.note'))+'</p><div class="diagnostic-picker"><label for="diagnostic-history">'+e(t('diag.choose'))+'</label><select id="diagnostic-history" data-diagnostic="history" data-focus="diagnostic-history" disabled></select><div class="diagnostic-history-tools"><span class="diagnostic-count"></span><button type="button" class="set-btn" data-diagnostic="folder">'+e(t('diag.folder'))+'</button></div></div><p class="diagnostic-status" role="status"></p><section class="diagnostic-result" aria-live="polite"></section><div class="diagnostic-actions"><button type="button" class="set-btn" data-diagnostic="view">'+e(t('diag.view'))+'</button><button type="button" class="set-btn diagnostic-primary" data-diagnostic="export">'+e(t('diag.export'))+'</button></div><p class="settings-note">'+e(t('diag.privacy'))+'</p><p class="settings-note diagnostic-retention">'+e(t('diag.retention'))+'</p><section class="diagnostic-preview" hidden></section>';
  var select=root.querySelector('[data-diagnostic=history]'),message=root.querySelector('.diagnostic-status'),result=root.querySelector('.diagnostic-result'),preview=root.querySelector('.diagnostic-preview');
  var filterLabel=node('label','diagnostic-filter',t('diag.filter')),filter=document.createElement('select');filter.dataset.diagnostic='filter';filter.dataset.focus='diagnostic-filter';
  ['all','attention','committed','cancelled'].forEach(function(k){var option=document.createElement('option');option.value=k;option.textContent=t('diag.filter.'+k);filter.appendChild(option);});
  filter.value=['all','attention','committed','cancelled'].includes(state.filter)?state.filter:'all';filterLabel.appendChild(filter);root.querySelector('.diagnostic-picker').prepend(filterLabel);
  var historyWarning=node('p','diagnostic-history-warning','');historyWarning.setAttribute('role','alert');historyWarning.hidden=true;message.before(historyWarning);
  function say(key){message.textContent=t('diag.'+key);}
  function controls(){
    select.disabled=working || loading || !rows.length;
    filter.disabled=working || loading;
    root.querySelector('[data-diagnostic=folder]').disabled=working;
    ['view','export'].forEach(function(k){root.querySelector('[data-diagnostic='+k+']').disabled=working || loading || !bundle || ctx.busy();});
    preview.querySelectorAll('button').forEach(function(b){b.disabled=working || ctx.busy();});
    root.setAttribute('aria-busy',String(working || loading));
  }
  function clearPreview(){preview.hidden=true;preview.replaceChildren();previewId='';}
  function label(row,index){if(!row.available)return t('diag.badOption',{id:row.report_id.slice(0,8)});return time(row.created_at)+' · '+t('diag.importKind')+' · '+source(row.provider)+' · '+t('compat.outcome.'+row.outcome)+(index===0?' · '+t('diag.latest'):'')+(row.saved===false?' · '+t('diag.unsaved'):'');}
  function showResult(){
    result.replaceChildren();
    if(!bundle){result.appendChild(node('p','',rows.length?t('diag.badReport'):t(allRows.length?'diag.noMatch':historyFailed?'diag.noDraft':'diag.empty')));return;}
    var doc=bundle.report,old=doc.import_report,structure=doc.structure;
    result.appendChild(node('h4','diagnostic-result-title',t('diag.selected')));
    result.appendChild(node('p','diagnostic-meta',time(doc.created_at)+' · '+source(old.provider)));
    result.appendChild(node('p','diagnostic-outcome',t('diag.outcome',{outcome:t('compat.outcome.'+old.outcome)})));
    result.appendChild(node('p','',t('diag.scan',{status:t('diag.scan.'+structure.status)})));
    result.appendChild(node('p','diagnostic-counts',t('diag.inputCounts',{files:structure.files.length,nodes:structure.nodes})));
    if(old.counts && old.counts.gemini && ctx.geminiCounts){
      result.appendChild(node('p','',t('gemini.diagnosticCounts')));
      result.appendChild(node('p','diagnostic-gemini-counts',ctx.geminiCounts(old.counts.gemini,'activity')));
      if(old.counts.gemini_files)result.appendChild(node('p','diagnostic-gemini-files',ctx.geminiCounts(old.counts.gemini_files,'files')));
    }
    var unchanged=['master','attachments','accounts','md'].every(function(k){return old.transaction[k]==='unchanged';});
    var unsafe=['master','attachments','accounts','md'].some(function(k){return ['partial','unknown'].includes(old.transaction[k]);});
    result.appendChild(node('p',unsafe?'diagnostic-warning':'diagnostic-transaction',t(unsafe?'diag.writeUnknown':unchanged?'diag.noWrites':old.transaction.master==='committed'?'diag.written':'diag.writeDetails')));
    if(structure.status!=='complete')result.appendChild(node('p','diagnostic-warning',t('diag.coverageNote')));
    if(bundle.saved===false)result.appendChild(node('p','diagnostic-warning',t('diag.unsavedNote')));
  }
  async function load(id){
    var request=++sequence;selected=id;state.selected=id;bundle=null;clearPreview();loading=true;say('loading');controls();
    var row=rows.find(function(r){return r.report_id===id;});
    try{
      if(!row || !row.available){if(valid() && request===sequence){message.textContent=row?t('diag.badReport'):t('diag.empty');showResult();}return;}
      var r=checked(await api().get_diagnostic_report(id));
      if(!valid() || request!==sequence)return;
      if(!r.available || r.report_id!==id)throw new Error('diagnosticUnavailable');
      bundle=r;showResult();message.textContent='';
    }catch(err){if(valid() && request===sequence){message.textContent=error(err);showResult();}}
    finally{if(valid() && request===sequence){loading=false;controls();}}
  }
  async function applyFilter(old){
    state.filter=filter.value;
    rows=allRows.filter(function(row){return filter.value==='all' || filter.value==='attention' && (!row.available || row.saved===false || ['rejected','failed','recovery_required'].includes(row.outcome)) || row.outcome===filter.value;});
    select.replaceChildren();rows.forEach(function(row,index){var option=document.createElement('option');option.value=row.report_id;option.textContent=label(row,index);select.appendChild(option);});
    root.querySelector('.diagnostic-count').textContent=t('diag.filterCount',{n:rows.length,total:allRows.length});
    if(!rows.length){++sequence;selected='';state.selected='';bundle=null;loading=false;clearPreview();message.textContent='';showResult();controls();return;}
    selected=rows.some(function(row){return row.report_id===old;})?old:rows[0].report_id;select.value=selected;await load(selected);
  }
  async function refresh(preserve){
    var request=++listSequence,old=preserve?selected:state.selected,oldNewest=allRows[0] && allRows[0].report_id;
    loading=true;++sequence;bundle=null;result.replaceChildren();clearPreview();say('loading');controls();
    try{
      var all=[],offset=0,seen=new Set(),batch={total:0},failed=false;
      try{
        do{
          batch=checked(await api().list_diagnostic_reports(offset,100));
          if(!valid() || request!==listSequence)return;
          batch.reports.forEach(function(row){if(!seen.has(row.report_id)){seen.add(row.report_id);all.push(row);}});
          if(batch.more && !batch.reports.length)throw new Error('diagnosticUnavailable');
          offset+=batch.reports.length;
        }while(batch.more);
      }catch(historyError){failed=true;}
      // A history failure must not prevent reading a valid in-memory draft.
      try{
        var draft=checked(await api().get_diagnostic_report());
        if(!valid() || request!==listSequence)return;
        if(draft && draft.available && draft.saved===false && !seen.has(draft.report_id))all.unshift({report_id:draft.report_id,created_at:draft.report.created_at,kind:'import',provider:draft.report.import_report.provider,outcome:draft.report.import_report.outcome,available:true,saved:false});
      }catch(draftError){}
      if(!valid() || request!==listSequence)return;
      historyFailed=failed;historyWarning.hidden=!failed;historyWarning.textContent=failed?t('diag.historyUnavailable'):'';
      allRows=all;await applyFilter(old);
      if(valid() && request===listSequence && oldNewest && allRows.length && oldNewest!==allRows[0].report_id && selected && selected!==allRows[0].report_id)say('newReport');
    }catch(err){if(valid() && request===listSequence){message.textContent=error(err);loading=false;controls();}}
  }
  function showPreview(exporting){
    if(!bundle || working)return;
    previewId=bundle.report_id;preview.replaceChildren();preview.hidden=false;
    preview.appendChild(node('h4','',t(exporting?'diag.exportPreview':'diag.details')));
    preview.appendChild(node('p','settings-note',t('diag.review')));
    preview.appendChild(node('p','diagnostic-filename',bundle.filename));
    var text=node('pre','diagnostic-md',bundle.markdown);text.tabIndex=0;text.setAttribute('aria-label',t('diag.details'));preview.appendChild(text);
    var tools=node('div','diagnostic-actions',''),save=node('button','set-btn diagnostic-primary',t('diag.confirmExport')),close=node('button','set-btn',t('diag.closePreview'));
    save.type=close.type='button';save.dataset.diagnostic='confirm';close.dataset.diagnostic='closePreview';tools.append(save,close);preview.appendChild(tools);
    save.onclick=saveSelected;close.onclick=function(){clearPreview();root.querySelector('[data-diagnostic=view]').focus();};
    controls();preview.scrollIntoView({block:'nearest'});
  }
  async function saveSelected(){
    var id=previewId;
    if(!bundle || id!==bundle.report_id || working || ctx.busy())return;
    working=true;controls();say('saving');
    try{var r=checked(await api().export_diagnostic_report(id,bundle.digest));if(!valid())return;if(r.cancelled)say('cancelled');else if(r.saved && r.report_id===id)say(bundle.saved===false?'draftExported':'saved');else throw new Error('diagnosticUnavailable');}
    catch(err){if(valid())message.textContent=error(err);}
    finally{if(valid()){working=false;controls();}}
  }
  select.onchange=function(){load(select.value);};
  filter.onchange=function(){applyFilter(selected);};
  root.querySelector('[data-diagnostic=view]').onclick=function(){showPreview(false);};
  root.querySelector('[data-diagnostic=export]').onclick=function(){showPreview(true);};
  root.querySelector('[data-diagnostic=folder]').onclick=async function(){
    if(working)return;working=true;controls();
    try{var r=await api().open_diagnostic_folder();if(!valid())return;if(r && !r.error_code)say('folderOpened');else{message.textContent=error(new Error(r && r.error_code || 'diagnosticUnavailable'));if(r && r.path){var path=node('textarea','diagnostic-folder-path',r.path);path.readOnly=true;path.setAttribute('aria-label',t('diag.folderPath'));message.appendChild(path);}}}
    catch(err){if(valid())message.textContent=error(err);}
    finally{if(valid()){working=false;controls();}}
  };
  function changed(){if(valid() && !working)refresh(true);}
  function busyChanged(){if(valid())controls();}
  window.addEventListener('mca-diagnostics-changed',changed);window.addEventListener('mca-busy',busyChanged);
  refresh(false);
  return function(){alive=false;++sequence;++listSequence;window.removeEventListener('mca-diagnostics-changed',changed);window.removeEventListener('mca-busy',busyChanged);};
}};
})();

// History lists are metadata-only; verification and restore happen only on demand.
(function () {
  'use strict';
  window.BackupManager = {
    mount: function (root, ctx) {
      var api=window.pywebview.api, t=ctx.t, e=ctx.esc, alive=true, sequence=0, offset=0, cleanupToken=null, conversionToken=null;
      var previewBusy=false, cancelPreview=null;
      if (typeof api.get_backup_management !== 'function') return function () {
      };
      var box=document.createElement('section');
      box.className='backup-management';
      box.innerHTML='<h4>'+e(t('history.title'))+'</h4><p class="settings-note">'+e(t('history.scope'))+'</p><p class="backup-management-status" role="status"></p>'+
      '<button class="set-btn" data-history-open>'+e(t('storage.open'))+'</button>'+
      '<details class="backup-points"><summary>'+e(t('history.list'))+'</summary>'+
      '<label>'+e(t('backups.keep'))+' <select data-backup="keep">'+[5,10,20,0].map(function(n){
        return '<option value="'+n+'">'+e(n?t('backups.keepN',{
          n:n
        }):t('backups.unlimited'))+'</option>';
      }).join('')+'</select></label>'+
      '<p class="settings-note">'+e(t('history.keepNote'))+'</p><div class="backup-points-list"></div><button class="set-btn" data-history-more hidden>'+e(t('history.more'))+'</button>'+
      '<button class="set-btn" data-history-convert>'+e(t('history.convert'))+'</button><div class="history-conversion-preview" hidden></div>'+
      '<label class="backup-legacy-choice"><input type="checkbox" data-backup="legacy"> '+e(t('backups.includeLegacy'))+'</label>'+
      '<button class="set-btn" data-backup="preview">'+e(t('backups.preview'))+'</button><div class="backup-cleanup-preview" hidden></div></details>'+
      '<p class="backup-management-message" role="alert"></p>';
      root.appendChild(box);
      var keep=box.querySelector('[data-backup=keep]'), message=box.querySelector('.backup-management-message'), area=box.querySelector('.backup-cleanup-preview'), conversion=box.querySelector('.history-conversion-preview');
      function size(n){
        return n<1024?n+' B':n<1048576?(n/1024).toFixed(1)+' KiB':n<1073741824?(n/1048576).toFixed(1)+' MiB':(n/1073741824).toFixed(1)+' GiB';
      }
      function check(r){
        if(!r || r.error_code)throw new Error(t('error.'+(r && r.error_code || 'backupManagementUnavailable')));
        return r;
      }
      function controls(disabled){
        box.querySelectorAll('button,input,select').forEach(function(n){
          if(!n.hasAttribute('data-history-preview-cancel'))n.disabled=disabled || previewBusy || n.dataset.upgrade==='true';
        });
      }
      function reveal(holder){
        holder.hidden=false;
        holder.tabIndex=-1;
        holder.setAttribute('role','status');
        holder.scrollIntoView({block:'nearest'});
      }
      async function preview(kind, holder, includeLegacy){
        if(previewBusy)return null;
        previewBusy=true;
        controls(true);
        message.textContent='';
        holder.replaceChildren();
        holder.setAttribute('aria-busy','true');
        var status=document.createElement('p');
        status.textContent=t('history.previewChecking');
        holder.appendChild(status);
        var cancel=document.createElement('button'), token=null, requested=false;
        cancel.type='button';
        cancel.className='set-btn';
        cancel.setAttribute('data-history-preview-cancel','');
        cancel.textContent=t('history.cancelPreview');
        holder.appendChild(cancel);
        reveal(holder);
        async function requestCancel(){
          requested=true;
          cancel.disabled=true;
          if(alive)status.textContent=t('history.previewCancelling');
          if(token)check(await api.cancel_history_preview(token));
        }
        cancelPreview=requestCancel;
        cancel.onclick=function(){requestCancel().catch(function(error){if(alive)status.textContent=error.message;});};
        try{
          if(typeof api.start_history_preview!=='function' || typeof api.get_history_preview!=='function' || typeof api.cancel_history_preview!=='function'){
            throw new Error(t('error.backupManagementUnavailable'));
          }
          var started=check(await api.start_history_preview(kind,!!includeLegacy));
          token=started.token;
          if(!alive || requested)await requestCancel();
          while(alive){
            var job=check(await api.get_history_preview(token));
            if(!alive)return null;
            if(job.state==='failed')throw new Error(t('error.'+(job.error_code || 'backupManagementUnavailable')));
            if(job.state==='cancelled' || (job.state==='complete' && requested)){
              status.textContent=t('history.previewCancelled');
              return null;
            }
            if(job.state==='complete')return check(job.result);
            if(job.state!=='running')throw new Error(t('error.backupManagementUnavailable'));
            status.textContent=requested?t('history.previewCancelling'):job.total?t('history.previewProgress',{n:job.processed,total:job.total}):t('history.previewChecking');
            await new Promise(function(resolve){setTimeout(resolve,180);});
          }
          return null;
        }catch(error){
          if(alive){status.textContent=error.message;reveal(holder);}
          return null;
        }finally{
          cancel.remove();
          holder.removeAttribute('aria-busy');
          cancelPreview=null;
          previewBusy=false;
        }
      }
      function discard(){
        cleanupToken=null;
        conversionToken=null;
        area.hidden=true;
        conversion.hidden=true;
        area.replaceChildren();
        conversion.replaceChildren();
      }
      async function details(button){
        var row=button.closest('.backup-point'), holder=row.querySelector('.history-details');
        holder.textContent=t('history.checking');
        try {
          var detail=check(await api.get_history_details(button.dataset.historyDetail));
          if(!alive)return;
          row.querySelector('.history-validation').textContent=t('history.verified');
          row.querySelector('.history-count').textContent=t('history.detailCount',{
            n:detail.conversations
          });
          holder.innerHTML='<p>'+e(t('history.detailCount',{
            n:detail.conversations
          }))+'</p><p class="settings-note">'+e(t('history.noAttachments'))+'</p>';
          if(!detail.restorable){
            holder.insertAdjacentHTML('beforeend','<p>'+e(t('history.cannotRestore'))+' '+e(t('history.restoreReason.'+(detail.restore_reason || 'incompatible')))+'</p>');
            return;
          }
          var previewButton=document.createElement('button');
          previewButton.className='set-btn';
          previewButton.textContent=t('history.restore');
          holder.appendChild(previewButton);
          var restoreArea=document.createElement('div');
          holder.appendChild(restoreArea);
          previewButton.onclick=async function(){
            try {
              var plan=check(await api.preview_history_restore(detail.id));
              if(!alive)return;
              restoreArea.innerHTML='<p>'+e(t('history.savedAt'))+' '+e(plan.created_at?new Date(plan.created_at).toLocaleString():t('history.unknown'))+'</p><p>'+e(t('history.detailCount',{
                n:plan.conversations
              }))+' · '+e(Object.keys(plan.accounts).map(function(k){
                return ({gpt:'ChatGPT',claude:'Claude',grok:'Grok',deepseek:'DeepSeek',gemini:'Gemini'}[k] || k)+': '+plan.accounts[k];
              }).join(', '))+' · '+e(t('history.projects',{
                n:plan.projects
              }))+'</p>'+
              '<p>'+e(t('history.restoreScope'))+'</p><label>'+e(t('history.newName'))+' <input maxlength="120" data-history-name value="'+e(t('history.defaultName'))+'"></label>'+
              '<button class="set-btn" data-history-restore-confirm>'+e(t('history.chooseAndRestore'))+'</button><p class="history-restore-result" role="status"></p>';
              if(plan.cleared_local_paths)restoreArea.insertAdjacentHTML('afterbegin','<p>'+e(t('history.clearedPaths',{n:plan.cleared_local_paths}))+'</p>');
              restoreArea.querySelector('[data-history-restore-confirm]').onclick=async function(){
                var chosen=plan.token, confirm=this, feedback=restoreArea.querySelector('.history-restore-result');
                confirm.disabled=true;
                feedback.textContent=t('history.working');
                try {
                  var result=await api.confirm_history_restore(chosen,restoreArea.querySelector('[data-history-name]').value);
                  if(!alive)return;
                  if(result && result.cancelled){
                    feedback.textContent=t('history.cancelled');
                    return;
                  }
                  if(result && result.error_code && result.retained_path){
                    feedback.textContent=t('history.retained')+' '+result.retained_path;
                    return;
                  }
                  result=check(result);
                  var attSummary=[];
                  if(result.attachments_count)attSummary.push(t('history.attachmentsRestored',{n:result.attachments_count}));
                  if(result.attachments_missing)attSummary.push(t('history.attachmentsMissing',{n:result.attachments_missing}));
                  feedback.textContent=t('history.restored')+' '+result.path+(attSummary.length?' · '+attSummary.join(' '):'');
                  var open=document.createElement('button');
                  open.className='set-btn';
                  open.textContent=t('history.openNew');
                  restoreArea.appendChild(open);
                  open.onclick=async function(){
                    try {
                      check(await api.open_restored_history(result.vault.id));
                      if(alive)window.location.reload();
                    }
                    catch(error){
                      if(alive)feedback.textContent=error.message;
                    }
                  };
                } catch(error){
                  if(alive)feedback.textContent=error.message;
                }
              };
            } catch(error){
              if(alive)message.textContent=error.message;
            }
          };
        } catch(error){
          if(alive){
            holder.textContent=t('history.unreadable')+' '+error.message;
            row.querySelector('.history-validation').textContent=t('history.unreadable');
          }
        }
      }
      async function load(more){
        var request=++sequence;
        if(!more)offset=0;
        controls(true);
        try{
          var result=check(await api.get_backup_management(offset));
          if(!alive || request!==sequence)return;
          keep.value=String(result.keep);
          box.querySelector('.backup-management-status').textContent=t('history.summary',{
            n:result.count,size:size(result.bytes)
          })+
          (result.warning?' '+t('backups.warning'):'')+(result.skipped?' '+t('backups.skipped',{
            n:result.skipped
          }):'');
          var list=box.querySelector('.backup-points-list');
          if(!more)list.replaceChildren();
          result.rows.forEach(function(row){
            var node=document.createElement('article');
            node.className='backup-point';
            var state=t(row.upgrade?'backups.upgrade':row.protected?'backups.protected':row.legacy?'backups.legacy':'backups.ordinary');
            var reason=row.upgrade?t('history.reason.upgrade'):row.reason?t('history.reason.'+row.reason):t('history.unknown');
            var date=row.created_at?new Date(row.created_at).toLocaleString():t('history.unknown');
            node.innerHTML='<div class="history-row-main"><p>'+e(t('history.savedAt'))+' '+e(date)+' · '+e(reason)+'</p>'+
            '<p>'+e(size(row.bytes))+' · '+e(row.id.slice(0,12))+' · '+e(row.compressed?t('history.compressed'):t('history.plain'))+'</p>'+
            '<p>'+e(state)+' · <span class="history-count">'+e(row.conversation_count===null || row.conversation_count===undefined?t('history.notRead'):t('history.detailCount',{
              n:row.conversation_count
            }))+'</span> · <span class="history-validation">'+e(t('history.notVerified'))+'</span></p>'+
            '<button class="set-btn" data-history-detail="'+e(row.id)+'">'+e(t('history.details'))+'</button>'+
            '<button class="set-btn" data-pin="'+e(row.id)+'" data-protected="'+String(row.protected)+'" data-upgrade="'+String(row.upgrade)+'"'+(row.upgrade?' disabled':'')+'>'+e(t(row.protected?'backups.unprotect':'backups.protect'))+'</button><div class="history-details"></div></div>';
            node.querySelector('[data-history-detail]').onclick=function(){
              details(this);
            };
            node.querySelector('[data-pin]').onclick=function(){
              if(this.dataset.protected==='true' && !window.confirm(t('history.unprotectConfirm')))return;
              var button=this;
              change(function(){
                return api.protect_backup(button.dataset.pin,button.dataset.protected!=='true');
              });
            };
            list.appendChild(node);
          });
          if(!list.children.length)list.textContent=t('backups.empty');
          offset+=result.rows.length;
          box.querySelector('[data-history-more]').hidden=!result.more;
        }catch(error){
          if(alive && request===sequence)message.textContent=error.message;
        }
        finally{
          if(alive && request===sequence)controls(false);
        }
      }
      async function change(invoke){
        discard();
        message.textContent='';
        controls(true);
        try{
          check(await invoke());
        }catch(error){
          if(alive)message.textContent=error.message;
        }
        if(alive)await load(false);
      }
      keep.onchange=function(){
        change(function(){
          return api.set_backup_retention(Number(keep.value));
        });
      };
      box.querySelector('[data-history-more]').onclick=function(){
        load(true);
      };
      box.querySelector('[data-history-open]').onclick=async function(){
        try{
          check(await api.open_storage_folder('history'));
        }catch(error){
          if(alive)message.textContent=error.message;
        }
      };
      box.querySelector('[data-backup=legacy]').onchange=discard;
      box.querySelector('[data-backup=preview]').onclick=async function(){
        if(previewBusy)return;
        discard();
        controls(true);
        try{
          var result=await preview('cleanup',area,box.querySelector('[data-backup=legacy]').checked);
          if(!alive || !result)return;
          cleanupToken=result.token;
          area.hidden=false;
          area.innerHTML='<p>'+e(t('backups.previewCount',{
            n:result.count,size:size(result.bytes)
          }))+'</p>';
          if(!result.count)area.insertAdjacentHTML('afterbegin','<p>'+e(t('history.noCleanup'))+'</p>');
          if(result.skipped)area.insertAdjacentHTML('beforeend','<p>'+e(t('backups.skipped',{
            n:result.skipped
          }))+'</p>');
          if(result.count){
            var files=document.createElement('textarea');
            files.readOnly=true;
            files.value=result.candidates.map(function(row){
              return row.id.slice(0,12)+' · '+size(row.bytes);
            }).join('\n');
            area.appendChild(files);
            var button=document.createElement('button');
            button.className='set-btn';
            button.dataset.backup='confirm';
            button.textContent=t('backups.confirm',{
              n:result.count
            });
            area.appendChild(button);
            button.onclick=async function(){
              var token=cleanupToken;
              discard();
              controls(true);
              try{
                var done=check(await api.confirm_backup_cleanup(token));
                if(alive)message.textContent=t('backups.done',{
                  n:done.deleted,size:size(done.bytes)
                })+(done.warning?' '+t('backups.warning'):'');
              }
              catch(error){
                if(alive)message.textContent=error.message;
              }
              if(alive){
                await load(false);
                if(ctx.refreshUsage)ctx.refreshUsage();
              }
            };
          }
          reveal(area);
        }catch(error){
          if(alive)message.textContent=error.message;
        }
        finally{
          if(alive)controls(false);
        }
      };
      box.querySelector('[data-history-convert]').onclick=async function(){
        if(previewBusy)return;
        discard();
        controls(true);
        try{
          var result=await preview('conversion',conversion,false);
          if(!alive || !result)return;
          conversionToken=result.token;
          conversion.hidden=false;
          conversion.innerHTML='<p>'+e(t('history.conversionPreview',{
            n:result.count,before:size(result.bytes),after:size(result.estimated_bytes),skip:result.skipped
          }))+'</p>';
          if(!result.count)conversion.insertAdjacentHTML('afterbegin','<p>'+e(t('history.noConversion'))+'</p>');
          var names=document.createElement('textarea');
          names.readOnly=true;
          names.value=result.candidates.map(function(row){
            return row.id.slice(0,12)+' · '+size(row.bytes);
          }).concat((result.skipped_entries||[]).map(function(row){
            return row.name+' · '+t('history.skip.'+row.reason);
          })).join('\n');
          conversion.appendChild(names);
          if(result.count){
            var button=document.createElement('button');
            button.className='set-btn';
            button.setAttribute('data-history-conversion-confirm','');
            button.textContent=t('history.confirmConvert');
            conversion.appendChild(button);
            button.onclick=async function(){
              var token=conversionToken;
              discard();
              controls(true);
              message.textContent=t('history.working');
              try{
                var started=check(await api.confirm_history_conversion(token));
                var cancel=document.createElement('button');
                cancel.className='set-btn';
                cancel.textContent=t('history.cancelConversion');
                message.after(cancel);
                cancel.onclick=async function(){
                  cancel.disabled=true;
                  try{
                    check(await api.cancel_history_conversion(started.token));
                  }catch(error){
                    if(alive)message.textContent=error.message;
                  }
                };
                var done;
                while(true){
                  var job=check(await api.get_history_conversion(started.token));
                  if(!alive){
                    cancel.remove();
                    return;
                  }
                  if(job.state==='failed')throw new Error(t('error.'+job.error_code));
                  if(job.state==='complete'){
                    done=job.result;
                    break;
                  }
                  message.textContent=t('history.progress',{
                    n:job.processed,total:job.total
                  });
                  await new Promise(function(resolve){
                    setTimeout(resolve,180);
                  });
                }
                cancel.remove();
                if(alive)message.textContent=(done.cancelled?t('history.cancelled')+' ':'')+t('history.converted',{
                  n:done.converted,skip:done.skipped,change:t(done.saved_bytes>=0?'history.less':'history.moreBytes',{
                    size:size(Math.abs(done.saved_bytes))
                  })
                })+(done.warning?' '+t('backups.warning'):'');
                if(alive && done.skipped_entries && done.skipped_entries.length){
                  var skipped=document.createElement('p');
                  skipped.textContent=done.skipped_entries.map(function(row){
                    return row.name+' · '+t('history.skip.'+row.reason);
                  }).join('\n');
                  message.appendChild(skipped);
                }
              }
              catch(error){
                if(cancel)cancel.remove();
                if(alive)message.textContent=error.message;
              }
              if(alive){
                await load(false);
                if(ctx.refreshUsage)ctx.refreshUsage();
              }
            };
          }
          reveal(conversion);
        }catch(error){
          if(alive)message.textContent=error.message;
        }
        finally{
          if(alive)controls(false);
        }
      };
      load(false);
      return function(){
        alive=false;
        sequence++;
        if(cancelPreview)cancelPreview().catch(function(){});
        discard();
      };
    }
  };
})();

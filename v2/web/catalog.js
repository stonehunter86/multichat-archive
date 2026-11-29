// SPDX-License-Identifier: GPL-3.0-or-later
(function(){
'use strict';
window.CatalogUI = {
  create: function(ctx){
    var data = {accounts:[], projects:[], memories:[], memberships:{}};
    var selections = {}, importSource = 'claude', requestSeq = 0, newAccountView = false, loaded = false;
    var e = ctx.esc, t = ctx.t;
    var materialMarkdown = new marked.Marked({gfm:true, breaks:true, renderer:{
      html:function(token){return e(typeof token === 'string' ? token : token.raw || token.text || '');},
      link:function(token){
        var href = String(token.href || '').trim();
        if (!/^https?:\/\//i.test(href) && href.charAt(0) !== '#') return '<span>' + this.parser.parseInline(token.tokens) + '</span>';
        return false;
      },
      image:function(token){return '<span>' + e(token.text || '') + '</span>';}
    }});
    function md(value){return materialMarkdown.parse(value);}
    function withoutSourceRefs(value){return value.replace(/\[s:[0-9a-f]{16}\]|\[stated\]/g,'');}
    function memoryParts(value){
      var match=/^---\r?\n([\s\S]*?)\r?\n---(?:\r?\n|$)/.exec(value);
      if(!match)return {body:value,header:'',description:'',aliases:''};
      var fields=Object.create(null),lines=match[1].split(/\r?\n/);
      // Parse only the flat metadata actually supported; unfamiliar YAML stays visible.
      for(var i=0;i<lines.length;i++){
        var line=/^(name|description|sources|aliases):[ \t]*(.*)$/.exec(lines[i]);
        if(!line || Object.prototype.hasOwnProperty.call(fields,line[1]) || /^[>|]/.test(line[2]))return {body:value,header:'',description:'',aliases:''};
        fields[line[1]]=line[2];
      }
      var description=fields.description || '';
      if(/^".*"$/.test(description)){try{description=JSON.parse(description);}catch(ignore){}}
      else if(/^'.*'$/.test(description))description=description.slice(1,-1).replace(/''/g,"'");
      return {body:value.slice(match[0].length),header:match[0].trim(),description:description,aliases:fields.aliases || ''};
    }
    function memoryTime(value){
      if(!/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/.test(value || ''))return value || '';
      var date=new Date(value);if(isNaN(date.getTime()))return value;
      function pad(n){return String(n).padStart(2,'0');}
      return date.getFullYear()+'-'+pad(date.getMonth()+1)+'-'+pad(date.getDate())+' '+pad(date.getHours())+':'+pad(date.getMinutes());
    }
    function api(){ return window.pywebview.api; }
    function summary(source){
      function matches(row){return (row.source || 'claude')===source;}
      var projects=data.projects.filter(matches);
      return {accounts:data.accounts.filter(matches).length,conversations:ctx.list().filter(matches).length,
        projects:projects.length,documents:projects.reduce(function(n,p){return n+(p.docs || []).length;},0),
        memories:data.memories.filter(matches).length};
    }
    var management=SidebarUI.create({esc:e,t:t,list:ctx.list,accounts:function(){return data.accounts;},accountName:name,summary:summary,
      source:ctx.source,platforms:ctx.platforms,
      error:ctx.error,status:ctx.status,busy:ctx.busy,changed:function(){
        Object.keys(selections).forEach(function(src){if(management.hidden(src,selections[src]))delete selections[src];});ctx.tree();
      }});
    function accounts(src){
      var rows = data.accounts.filter(function(a){return a.source === src;});
      var counts = Object.create(null),conversationCounts=Object.create(null);
      ctx.list().forEach(function(c){if((c.source || 'claude')===src && c.account_id)conversationCounts[c.account_id]=(conversationCounts[c.account_id] || 0)+1;});
      rows.forEach(function(a){counts[a.label]=(counts[a.label] || 0)+1;});
      var result=rows.map(function(a,i){
        var label = counts[a.label]>1 || /^(?:Claude|Grok|ChatGPT|DeepSeek|Gemini)\s*\d+号$/i.test(a.label) ? String(i+1) : a.label.replace(/^(\d+)号$/,'$1');
        return {id:a.id, label:management.accountLabel(a.id,label), original:a.label, source:src,count:conversationCounts[a.id] || 0,hidden:management.hidden(src,a.id)};
      });
      return management.orderedAccounts(src,result);
    }
    function name(aid){
      var original=data.accounts.find(function(a){return a.id===aid;});
      var a=original && accounts(original.source).find(function(a){return a.id===aid;});
      return a ? a.label : t('catalog.unmarked');
    }
    function source(s){ return ctx.source(s); }
    function route(value){ return 'r/' + JSON.stringify(value); }
    function badge(row){ return '<small class="account-badge">' + e(source(row.source) + ' · ' + name(row.account_id)) + '</small>'; }
    function matching(row, group){ return row.source === group.source && (row.account_id || '') === group.aid; }
    function projectName(id){ var p = data.projects.find(function(p){ return p.id === id; }); return p ? p.name : t('catalog.orphan'); }
    function sidebar(){}
    function tabLabel(){
      var names=accounts('claude').map(function(a){return a.label;});
      var n=names.length+1;
      names.forEach(function(label){var m=/^(\d+)$/.exec(label);if(m)n=Math.max(n,Number(m[1])+1);});
      return String(n);
    }
    function tabs(src){
      var h='';
      accounts(src).filter(function(a){return !management.hidden(src,a.id);}).forEach(function(a){
        h+='<button type="button" class="account-tab'+(selections[src]===a.id?' active':'')+'" data-source="'+e(src)+'" data-account-tab="'+e(a.id)+'" draggable="true" title="'+e(t('sidebar.accountSummary',{name:a.label,n:a.count})+' · '+t('sidebar.dragAccount'))+'" role="tab" aria-selected="'+String(selections[src]===a.id)+'">'+e(a.label)+'</button>';
      });
      return '<span class="account-tabs" data-account-source="'+e(src)+'" role="tablist" aria-label="'+e(management.name(src))+'">'+h+
        '<button type="button" class="account-add" data-account-add="'+e(src)+'" aria-label="'+e(t(src==='claude'?'catalog.importNewClaude':src==='gemini'?'gemini.import':'scan.button'))+'">＋</button></span>';
    }
    function bindTabs(root){
      management.bindDrag(root);
      root.querySelectorAll('[data-account-tab]').forEach(function(b){b.onclick=function(ev){
        ev.stopPropagation();importSource=b.dataset.source;selections[importSource]=b.dataset.accountTab;ctx.tree();
        if(newAccountView)ctx.home();
      };});
      root.querySelectorAll('[data-account-add]').forEach(function(add){add.onclick=function(ev){
        ev.stopPropagation();importSource=add.dataset.accountAdd;
        if(ctx.enterImport)ctx.enterImport(importSource);
        if(typeof api().scan_import==='function' || importSource==='claude')location.hash=encodeURIComponent(route({kind:'new-account',source:importSource}));
        else{ctx.home();ctx.status(t('sidebar.importFromHome'));}
      };});
      root.querySelectorAll('[data-source-base]').forEach(function(base){base.onclick=function(ev){
        ev.stopPropagation();importSource=base.dataset.sourceBase;delete selections[importSource];ctx.tree();
        if(newAccountView)ctx.home();
      };});
    }
    function memoryTitle(m){return m.path.replace(/^\/?projects\/[^/]+\//,'').replace(/^\//,'');}
    function memoryListLabels(rows){
      var titles = new Map();
      var labels = new Map();
      var labelCounts = new Map();
      rows.forEach(function(m){
        var key = memoryTitle(m).toLowerCase();
        titles.set(key, (titles.get(key) || 0) + 1);
      });
      rows.forEach(function(m){
        var label = memoryTitle(m);
        if(titles.get(label.toLowerCase()) > 1 && m.scope === 'project'){
          label = projectName(m.project_id) + ' / ' + label;
        }
        labels.set(m.id, label);
        var key = label.toLowerCase();
        labelCounts.set(key, (labelCounts.get(key) || 0) + 1);
      });
      rows.forEach(function(m){
        var title = memoryTitle(m).toLowerCase();
        if(titles.get(title) > 1 && labelCounts.get(labels.get(m.id).toLowerCase()) > 1){
          // Different projects can have the same display name.
          labels.set(m.id, m.path);
        }
      });
      return labels;
    }
    function mountMemories(root,state){
      var sources=Array.from(new Set(data.accounts.concat(data.memories,data.projects,ctx.list()).map(function(r){return r.source;}).filter(Boolean))).sort();
      if(!sources.length)sources=['claude'];
      if(sources.indexOf(state.source)===-1)state.source=(data.memories[0] || {}).source || sources[0];
      var groups=data.accounts.filter(function(a){return a.source===state.source;}).map(function(a){return {id:a.id,label:name(a.id)};});
      if(!groups.length || data.memories.some(function(m){return m.source===state.source && !m.account_id;}))groups.push({id:'',label:t('catalog.unmarked')});
      if(!groups.some(function(a){return a.id===state.aid;})){
        var preferred=groups.find(function(a){return a.id===selections.claude;}) || groups.find(function(a){return data.memories.some(function(m){return m.source===state.source && (m.account_id || '')===a.id;});}) || groups[0];
        state.aid=preferred.id;
      }
      root.innerHTML='<div class="memory-controls"><label>'+e(t('settings.platform'))+'<select data-focus="memory-source" class="memory-source">'+sources.map(function(v){return '<option value="'+e(v)+'"'+(v===state.source?' selected':'')+'>'+e(source(v))+'</option>';}).join('')+'</select></label><label>'+e(t('catalog.accountName'))+'<select data-focus="memory-account" class="memory-account">'+groups.map(function(a){return '<option value="'+e(a.id)+'"'+(a.id===state.aid?' selected':'')+'>'+e(a.label)+'</option>';}).join('')+'</select></label><input class="memory-search" data-focus="memory-query" type="search" aria-label="'+e(t('catalog.searchMemories'))+'" placeholder="'+e(t('catalog.searchMemories'))+'"><button type="button" class="set-btn memory-source-toggle" data-focus="memory-source-toggle" title="'+e(t('catalog.internalSources'))+'" aria-pressed="'+String(!!state.showSources)+'">'+e(t(state.showSources?'catalog.hideSources':'catalog.showSources'))+'</button></div><div class="memory-layout"><aside class="memory-index"><div class="memory-list"></div></aside><section class="memory-reader" tabindex="0"></section></div>';
      var rows=data.memories.filter(function(m){return matching(m,{source:state.source,aid:state.aid});}).slice().sort(function(a,b){
        var globalOrder=Number(b.scope==='global')-Number(a.scope==='global');
        return globalOrder || (a.path < b.path ? -1 : a.path > b.path ? 1 : a.id.localeCompare(b.id));
      });
      var labels=memoryListLabels(rows);
      var reader=root.querySelector('.memory-reader'),list=root.querySelector('.memory-list'),input=root.querySelector('.memory-search');
      var nav=ConversationSearch.create(reader,reader,t),restoring=true;
      input.value=state.query || '';
      function read(m){
        state.current=m.id;
        var parts=memoryParts(m.content || '');
        reader.innerHTML='<h3 class="conv-title">'+e(memoryTitle(m))+'</h3>'+(m.scope==='project'?'<p class="memory-project conv-text">'+e(t('catalog.belongsToProject',{name:projectName(m.project_id)}))+'</p>':'')+'<p class="conv-meta">'+e(t('catalog.updated'))+': <time title="'+e(m.updated_at || '')+'" datetime="'+e(m.updated_at || '')+'">'+e(memoryTime(m.updated_at))+'</time></p><div class="conv-text memory-content">'+(state.showSources && parts.header?'<pre class="memory-metadata">'+e(parts.header)+'</pre>':(!state.showSources && parts.description?'<p class="memory-description">'+e(parts.description)+'</p>':''))+md(parts.body || (parts.description?'':t('catalog.empty')))+'</div>';
        if(!state.showSources){
          var walker=document.createTreeWalker(reader.querySelector('.memory-content'),NodeFilter.SHOW_TEXT),node;
          while((node=walker.nextNode()))node.nodeValue=withoutSourceRefs(node.nodeValue);
        }
        list.querySelectorAll('button').forEach(function(b){var active=b.dataset.memoryId===m.id;b.classList.toggle('active',active);b.setAttribute('aria-pressed',String(active));});
        reader.scrollTop=restoring ? state.scroll || 0 : 0;
        nav.update(state.query || '',{id:m.id,scroll:!restoring});
        if(restoring)reader.scrollTop=state.scroll || 0;
      }
      function filter(){
        var q=(state.query || '').trim().toLowerCase();
        var visible=rows.filter(function(m){var parts=memoryParts(m.content || '');return !q || (labels.get(m.id)+'\n'+(state.showSources?m.content:withoutSourceRefs(parts.description+'\n'+parts.body+'\n'+parts.aliases))+'\n'+(m.project_id?projectName(m.project_id):'')).toLowerCase().includes(q);});
        list.innerHTML='';
        visible.forEach(function(m){var b=document.createElement('button');b.type='button';b.dataset.memoryId=m.id;b.textContent=labels.get(m.id);b.onclick=function(){state.scroll=0;read(m);};list.appendChild(b);});
        if(visible.length)read(visible.find(function(m){return m.id===state.current;}) || visible[0]);
        else{nav.clear();state.current='';reader.innerHTML='<p class="empty">'+e(t(rows.length?'catalog.noMemoryMatch':'catalog.noMemories'))+'</p>';}
      }
      root.querySelector('.memory-source-toggle').onclick=function(){
        state.scroll=reader.scrollTop;state.showSources=!state.showSources;
        this.textContent=t(state.showSources?'catalog.hideSources':'catalog.showSources');
        this.setAttribute('aria-pressed',String(state.showSources));
        restoring=true;filter();restoring=false;
      };
      input.oninput=function(){state.query=input.value;state.scroll=0;filter();};
      input.onkeydown=function(ev){if(ev.key==='Enter' && nav.move(ev.shiftKey?-1:1))ev.preventDefault();};
      reader.onclick=function(ev){var a=ev.target.closest('a');if(!a)return;ev.preventDefault();var href=a.getAttribute('href') || '';if(/^https?:\/\//i.test(href))api().open_external(href).then(function(r){if(r && r.error_code)ctx.status(ctx.error(r),true);}).catch(function(err){ctx.status(String(err),true);});else ctx.status(t('error.linkBlocked'),true);};
      var active=true;
      function switchGroup(key,value){state[key]=value;if(key==='source')delete state.aid;state.query='';state.current='';state.scroll=0;nav.clear();active=false;ctx.refreshSettings();}
      root.querySelector('.memory-source').onchange=function(ev){switchGroup('source',ev.target.value);};
      root.querySelector('.memory-account').onchange=function(ev){switchGroup('aid',ev.target.value);};
      filter();restoring=false;
      return function(){if(!active)return;state.scroll=reader.scrollTop;nav.clear();};
    }
    function openMemories(group,selectedId,initialQuery){ctx.openMemory({source:group.source,aid:group.aid,current:selectedId,query:initialQuery || ''});}
    async function reload(){
      loaded = false;
      if (typeof api().get_catalog !== 'function'){loaded = true;return;}
      var seq = ++requestSeq, r = await api().get_catalog();
      if (seq !== requestSeq) return;
      data = r; await management.reload();
      if (seq !== requestSeq) return;
      loaded = true; sidebar();
    }
    var importAccounts=ImportAccounts.create({esc:e,t:t,accounts:accounts,source:management.name,busy:ctx.busy,start:ctx.importTarget,back:ctx.returnImport});
    function renderNewAccount(source){
      newAccountView=true;
      if(typeof api().scan_import==='function'){importAccounts.render(ctx.app,source || 'claude');ctx.main.scrollTop=0;return;}
      var label=tabLabel();
      ctx.app.innerHTML='<section class="new-account-page"><h1>'+e(t('catalog.importNewClaude'))+'</h1><form class="new-account-form">'+
        '<label>'+e(t('catalog.accountName'))+'<input name="label" maxlength="80" required value="'+e(label)+'"></label>'+
        '<button type="submit" class="toolbtn">'+e(t('catalog.pickClaudeBackup'))+'</button><p class="new-account-error" role="alert"></p></form></section>';
      ctx.main.scrollTop=0;
      ctx.app.querySelector('form').onsubmit=function(ev){
        ev.preventDefault();var value=ev.target.elements.label.value.trim();
        if(!value)return;
        if(accounts('claude').some(function(a){return a.label===value;})){
          ctx.app.querySelector('[role="alert"]').textContent=t('catalog.duplicateName');return;
        }
        ctx.importNew(value);
      };
    }
    return {
      chooseTargets:importAccounts.chooseTargets, reload:reload, sidebar:sidebar, tabs:tabs, bindTabs:bindTabs, mountMemories:mountMemories, accountName:name,
      sidebarError:management.loadError,reloadSidebar:management.reload,
      sources:function(available){data.accounts.forEach(function(a){if(available.indexOf(a.source)===-1)available.push(a.source);});return management.sources(available);},
      exportSources:function(){
        var sources=ctx.list().concat(data.projects,data.memories).map(function(r){return r.source || 'claude';});
        return Array.from(new Set(sources)).sort(function(a,b){return source(a).localeCompare(source(b),'en');});
      },
      // Empty accounts/groups are presentation; project records include their documents.
      hasContent:function(){return ctx.list().length ? true : loaded ? !!(data.projects.length || data.memories.length) : null;},
      geminiAccounts:function(){return accounts('gemini');},
      geminiSelection:function(){return selections.gemini || '';},
      sourceName:management.name,allSelected:function(src){return !selections[src];},
      hasClaude:function(){return typeof api().get_catalog==='function' || data.accounts.some(function(a){return a.source==='claude';});},
      select:function(aid){var a=data.accounts.find(function(a){return a.id===aid;});if(a)selections[a.source]=aid;else delete selections.claude;},
      allClaudeSelected:function(){return !selections.claude;},
      finishImport:function(aid){if(aid){var a=data.accounts.find(function(a){return a.id===aid;});if(a && !management.hidden(a.source,aid))selections[a.source]=aid;}if(newAccountView)(ctx.importHome || ctx.home)();ctx.tree();},
      chooseImport:function(){return Promise.resolve(selections[importSource] || '');},
      filter:function(row){var src=row.source || 'claude';return !management.hidden(src,row.account_id) && (!selections[src] || (row.account_id || '')===selections[src]);},
      reveal:function(row){var src=row.source || 'claude';if(selections[src] && (row.account_id || '')!==selections[src])delete selections[src];},
      badge:badge,
      render:function(id){
        if(id.indexOf('r/')!==0)return false;
        try{
          var value=JSON.parse(id.slice(2));
          if(value.kind==='new-account')renderNewAccount(value.source);
          else if(value.id && value.id.indexOf('memories/')===0){
            var m=data.memories.find(function(m){return m.id===value.id;});
            if(m)openMemories({source:m.source,aid:m.account_id || ''},m.id);
            ctx.home();
          } else ctx.home();
        }catch(err){ctx.status(String(err),true);}
        return true;
      },
      leave:function(id){
        newAccountView=false;
        try{if(id && id.indexOf('r/')===0 && JSON.parse(id.slice(2)).kind==='new-account')return;}catch(ignore){}
        importAccounts.reset();
      },highlight:function(){},search:async function(){}
    };
  }
};
})();

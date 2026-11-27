// SPDX-License-Identifier: GPL-3.0-or-later
// Highlight rendered text nodes only. Archive text and existing Markdown elements stay intact.
(function(){
'use strict';
window.ConversationSearch = {
  create: function(root, container, t){
    var groups = [], active = -1, lastId = '', lastQuery = '', opened = new Set();
    var bar = null, counter = null;
    function manualToggle(ev){
      var summary = ev.target.closest && ev.target.closest('summary');
      if (summary && summary.parentElement.tagName === 'DETAILS') opened.delete(summary.parentElement);
    }
    root.addEventListener('click', manualToggle);
    root.addEventListener('keydown', function(ev){
      if (ev.key === 'Enter' || ev.key === ' ') manualToggle(ev);
    });

    function clean(){
      root.querySelectorAll('mark.search-hit').forEach(function(mark){
        var parent = mark.parentNode;
        parent.replaceChild(document.createTextNode(mark.textContent), mark);
        parent.normalize();
      });
      root.querySelectorAll('.search-nav,.search-summary').forEach(function(node){ node.remove(); });
      opened.forEach(function(details){ details.open = false; });
      opened.clear();
      groups = []; bar = counter = null;
    }

    function folded(text){
      var starts = [], ends = [], offset = 0;
      // Keep original UTF-16 positions when lowercasing expands a character (e.g. İ).
      for (var ch of text){
        for (var i = 0; i < ch.toLowerCase().length; i++){
          starts.push(offset); ends.push(offset + ch.length);
        }
        offset += ch.length;
      }
      return {text:text.toLowerCase(), starts:starts, ends:ends};
    }

    function find(scope, query, apply){
      var walker = document.createTreeWalker(scope, NodeFilter.SHOW_TEXT, {
        acceptNode: function(node){
          return node.parentElement.closest('script,style,button,textarea')
            ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT;
        }
      });
      var nodes = [], text = '', node;
      while ((node = walker.nextNode())){
        nodes.push({node:node, start:text.length, end:text.length + node.data.length, ops:[]});
        text += node.data;
      }
      var f = folded(text), position = 0, matches = [];
      while ((position = f.text.indexOf(query, position)) !== -1){
        matches.push({start:f.starts[position], end:f.ends[position + query.length - 1]});
        position += query.length;
      }
      if (!apply) return matches.length;
      matches.forEach(function(match){
        var group = [];
        groups.push(group);
        nodes.forEach(function(part){
          var start = Math.max(part.start, match.start), end = Math.min(part.end, match.end);
          if (start < end) part.ops.push({start:start - part.start, end:end - part.start, group:group});
        });
      });
      nodes.forEach(function(part){
        part.ops.reverse().forEach(function(op){
          part.node.splitText(op.end);
          var selected = part.node.splitText(op.start);
          var mark = document.createElement('mark');
          mark.className = 'search-hit';
          mark.textContent = selected.data;
          selected.parentNode.replaceChild(mark, selected);
          op.group.push(mark);
        });
      });
      return matches.length;
    }

    function navigate(index, scroll){
      if (!groups.length) return false;
      active = (index + groups.length) % groups.length;
      groups.forEach(function(parts, i){
        parts.forEach(function(mark){ mark.classList.toggle('is-current', i === active); });
      });
      counter.textContent = t('search.position', {current:active + 1, total:groups.length});
      var target = groups[active][0];
      for (var parent = target.parentElement; parent && parent !== root; parent = parent.parentElement){
        if (parent.tagName === 'DETAILS' && !parent.open){ opened.add(parent); parent.open = true; }
      }
      if (scroll){
        var rect = target.getBoundingClientRect(), viewport = container.getBoundingClientRect();
        container.scrollTop += rect.top - viewport.top - container.clientHeight / 2 + rect.height / 2;
      }
      return true;
    }

    return {
      clear: function(){ clean(); active = -1; lastId = lastQuery = ''; },
      move: function(delta){ return navigate(active + delta, true); },
      update: function(query, opts){
        opts = opts || {};
        query = String(query || '').trim().toLowerCase();
        var previous = lastId === opts.id && lastQuery === query ? active : 0;
        clean();
        lastId = opts.id || ''; lastQuery = query;
        if (!query){ active = -1; return; }
        var scopes = Array.from(root.querySelectorAll('.conv-title,.conv-text'));
        var visibleCount = scopes.reduce(function(sum, scope){ return sum + find(scope, query, false); }, 0);
        if (!visibleCount && String(opts.summary || '').toLowerCase().indexOf(query) !== -1){
          var summary = document.createElement('section'); summary.className = 'search-summary';
          var heading = document.createElement('h2'); heading.textContent = t('search.summary');
          var body = document.createElement('div'); body.className = 'search-summary-text';
          body.textContent = opts.summary;
          summary.append(heading, body);
          var meta = root.querySelector('.conv-meta');
          meta.insertAdjacentElement('afterend', summary);
          scopes.push(body);
        }
        scopes.forEach(function(scope){ find(scope, query, true); });
        bar = document.createElement('div'); bar.className = 'search-nav';
        bar.setAttribute('role', 'region'); bar.setAttribute('aria-label', t('search.matches'));
        if(opts.label){var label=document.createElement('span');label.className='search-query-label';label.textContent=opts.label;bar.appendChild(label);}
        counter = document.createElement('span'); counter.className = 'search-match-count';
        counter.setAttribute('aria-live', 'polite');
        counter.textContent = opts.hit ? t('search.rawOnly') : t('search.noMatch');
        bar.appendChild(counter);
        var controls = document.createElement('span'); controls.className = 'search-match-buttons';
        [-1, 1].forEach(function(delta){
          var button = document.createElement('button'); button.type = 'button';
          button.textContent = t(delta < 0 ? 'search.previous' : 'search.next');
          button.disabled = !groups.length;
          button.addEventListener('click', function(){ navigate(active + delta, true); });
          controls.appendChild(button);
        });
        bar.appendChild(controls); root.prepend(bar);
        if (groups.length) navigate(Math.max(0, Math.min(previous, groups.length - 1)), opts.scroll !== false);
        else active = -1;
      }
    };
  }
};
})();

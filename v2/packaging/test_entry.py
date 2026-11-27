# SPDX-FileCopyrightText: 2026 Hanbai Han
# SPDX-License-Identifier: GPL-3.0-or-later
"""Daily startup uses external registration; smoke startup is isolated before app import."""
import json
import logging
from logging.handlers import RotatingFileHandler
import sys
import os
import time
import traceback
from pathlib import Path

# Isolation must precede importing app and calculating any shared configuration path.
if '--rule-selftest' in sys.argv:
    import rule_selftest
    sys.argv = [sys.argv[0], sys.argv[sys.argv.index('--rule-selftest')+1]]
    rule_selftest.main()
    raise SystemExit(0)

if '--t11-selfcheck' in sys.argv:
    _check_root=Path(os.environ['MCA_T11_CHECK_ROOT']).resolve(strict=True)
    if (_check_root/'synthetic-only.txt').read_text(encoding='utf-8')!='T11 isolated checks':
        raise RuntimeError('T11 explicitly marked root required')
    _check_home=Path(os.environ['MCA_T11_CHECK_HOME']).resolve()
    if not _check_home.is_relative_to(_check_root):raise RuntimeError('T11 isolated config required')
    if os.environ.get('MCA_T11_PHASE') not in ('write','read','production','restore','restart-builtin','diagnostics-write','diagnostics-read','diagnostics-switch','diagnostics-storage','release153-write','release153-read','release154-write','release154-read','release155-write','release155-read','release155-picker','release156-write','release156-read','release156-restored','release160-write','release160-read'):
        raise RuntimeError('T11 known phase required')
    os.environ['MCA_CONFIG_HOME']=str(_check_home)
elif '--t10-selfcheck' in sys.argv:
    # Explicit native check roots are separate from both daily and older smoke config.
    _check_root = Path(os.environ['MCA_T10_CHECK_ROOT']).resolve(strict=True)
    if (_check_root / 'synthetic-only.txt').read_text(encoding='utf-8') != 'T10 isolated checks':
        raise RuntimeError('T10 check root must be explicitly prepared')
    _check_home = Path(os.environ['MCA_T10_CHECK_HOME']).resolve()
    if not _check_home.is_relative_to(_check_root):
        raise RuntimeError('Check configuration must stay inside its isolated root')
    os.environ['MCA_CONFIG_HOME'] = str(_check_home)
elif '--smoke-test' in sys.argv:
    _smoke_home = (Path(sys.executable).resolve().parent if getattr(sys, 'frozen', False)
                   else Path(__file__).resolve().parent) / '自检用户配置'
    os.environ['MCA_CONFIG_HOME'] = str(_smoke_home)

import app
import webview

TEST_LABEL = app.APP_VERSION + ' · 2026-11-26'


def _prepare_local_images_fixture(vault):
    import base64
    import core
    data = vault / 'library/data.json'
    if data.exists():
        raise RuntimeError('Existing local image fixture retained')
    png = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a3ioAAAAASUVORK5CYII=')
    url = 'https://example.invalid/same.png'
    messages = [dict(sender='assistant', blocks=[
        dict(t='text', text='[image '+str(i)+']('+url+' "Local")\n\n![preview '+str(i)+'][p]\n\n[p]: '+url),
        dict(t='thinking', text='![thought '+str(i)+']('+url+')'),
        dict(t='file', name='image-'+str(i)+'.png', source_url=url,
             data_b64=base64.b64encode(png + b' '*i).decode('ascii'))]) for i in range(2)]
    messages.append(dict(sender='assistant', blocks=[dict(t='text',text='[unassociated]('+url+')')]))
    lib=core.Archive([dict(uuid='native-local-images',source='grok',name='Native local images',messages=messages)])
    attach=vault/'library/attachments';attach.mkdir()
    for saved,content in core.annotate_attachments(lib).items():(attach/saved).write_bytes(content)
    core.save_library(lib,data)


def _local_images_checks(window):
    before=app.DATA_JSON.read_bytes()
    window.evaluate_js(r'''
      window.__imageCheck=null;
      (async()=>{try{
        async function wait(fn){for(let n=0;n<250;n++){if(fn())return;await new Promise(r=>setTimeout(r,20));}throw Error('Local image UI timeout');}
        function check(value,label){if(!value)throw Error(label);}
        const api=window.pywebview.api;
        const c=(await api.get_conversations())[0],detail=await api.get_conversation(c.id);
        const saved=detail.messages.slice(0,2).map(m=>m.local_images['https://example.invalid/same.png']);
        check(saved[0] && saved[1] && saved[0]!==saved[1],'separate explicit local images');
        const raw=Object.getOwnPropertyDescriptor(api,'vault_request').value;
        const external=[];
        api.vault_request=(context,method,args)=>{if(method==='open_external'){external.push(args);return Promise.resolve({ok:true});}return raw(context,method,args);};
        document.querySelector('.t-item').click();await wait(()=>document.querySelector('.conv-title'));
        check(!document.querySelector('.conv-text img'),'no automatic image request');
        check(document.querySelector('a[href="https://example.invalid/same.png"]')?.textContent==='unassociated','message isolation');
        for(let i=0;i<2;i++){
          const a=Array.from(document.querySelectorAll('a.att')).find(a=>a.textContent==='image '+i);
          check(a?.dataset.saved===saved[i],'correct local image link');
          a.click();await wait(()=>document.querySelector('.att-img')?.naturalWidth===1);
          check(decodeURIComponent(location.hash).endsWith(saved[i]),'local attachment route');
          document.querySelector('.back').click();await wait(()=>document.querySelector('.conv-title'));
          check(Array.from(document.querySelectorAll('a.att')).some(a=>a.textContent==='preview '+i && a.dataset.saved===saved[i]),'reference image localized');
        }
        check(external.length===0,'no external browser opened');
        window.__imageCheck={ok:true,messageIsolation:true,referenceImages:true,localPixels:true,externalOpens:external.length};
      }catch(error){window.__imageCheck={ok:false,error:String(error)};}})();
    ''')
    for _ in range(300):
        result=window.evaluate_js('window.__imageCheck')
        if result is not None:break
        time.sleep(.1)
    else:raise TimeoutError('Local image check incomplete')
    result['archive_unchanged']=app.DATA_JSON.read_bytes()==before
    result['ok']=bool(result['ok'] and result['archive_unchanged'])
    return result


def _t7_phase():
    if '--smoke-test' not in sys.argv:
        return ''
    return 'write' if '--t7-write-check' in sys.argv else 'read' if '--t7-read-check' in sys.argv else ''


def _compat_phase():
    if '--smoke-test' not in sys.argv:
        return ''
    return 'write' if '--compat-write-check' in sys.argv else 'read' if '--compat-read-check' in sys.argv else ''


def _t9_phase():
    if '--smoke-test' not in sys.argv:
        return ''
    return 'write' if '--t9-write-check' in sys.argv else 'read' if '--t9-read-check' in sys.argv else ''


def _t8_phase():
    return 'write' if '--t8-write-check' in sys.argv else 'read' if '--t8-read-check' in sys.argv else ''


def _result_file(folder):
    if _compat_phase():
        return folder / ('Compat原生自检-'+_compat_phase()+'.json')
    if _t7_phase():
        return folder / ('T7原生自检-'+_t7_phase()+'.json')
    if _t9_phase():
        return folder / ('T9原生自检-'+_t9_phase()+'.json')
    phase = _t8_phase()
    return folder / (f'T8原生自检-{phase}.json' if phase else '启动自检结果.json')


def _prepare_t8_fixture(vault):
    import catalog
    import core
    data = vault / 'library/data.json'
    if data.exists():
        raise RuntimeError('Existing native fixture retained; use a fresh check directory')
    lib = core.Archive()
    for label in ('native-one', 'native-two'):
        lib, account = catalog.create_account(lib, 'grok', label)
        lib.append(dict(uuid=label, source='grok', account_id=account['id'], name=label,
                        created_at='2026-10-18T00:00:00Z', updated_at='2026-10-18T00:00:00Z',
                        messages=[dict(sender='human', blocks=[dict(t='text', text='T8 synthetic native fixture')])]))
    core.save_library(lib, data)


def _t8_checks(window, phase):
    """Exercise real frozen modules, persistent synthetic state and real ShellExecute opens."""
    import os
    import core
    api = window._js_api
    api._pick_dir = lambda initial: app.ROOT / 'exports'
    original_open = os.startfile
    opened = []

    def open_directory(path):
        target = Path(path).resolve()
        if not target.is_relative_to(app.ROOT.resolve()) or not target.is_dir():
            raise RuntimeError('Native check can only open its own fixture directories')
        original_open(str(target))
        opened.append(str(target))

    before = app.DATA_JSON.read_bytes()
    os.startfile = open_directory
    try:
        window.evaluate_js(r'''
          window.__t8Smoke=null;
          (async function(){try{
            const api=window.pywebview.api,phase=__T8_PHASE__;
            const cat=await api.get_catalog(),accounts=cat.accounts.filter(a=>a.source==='grok');
            const ids=accounts.map(a=>a.id),reverse=ids.slice().reverse();
            if(ids.length!==2)throw Error('Synthetic fixture accounts missing');
            let restart=true,exported=true,opened=true,settings=true;
            if(phase==='write'){
              const ordered=await api.edit_sidebar('reorder_accounts',{source:'grok',account_ids:reverse});
              const renamed=await api.edit_sidebar('rename_account',{source:'grok',account_id:ids[0],label:'Native renamed'});
              const hidden=await api.edit_sidebar('hide_group',{source:'grok',confirmed:true});
              const saved=await api.save_settings({theme:'celadon',fontsize:'large',lang:'en'});
              const normal=await api.export_md({scope:'all'});
              const conversations=await api.get_conversations();
              const flat=await api.export_project_md(conversations.map(c=>c.id));
              restart=!ordered.error_code && !renamed.error_code && !hidden.error_code;
              settings=saved.ok===true;
              exported=Boolean(normal.path && flat.path && !normal.export_history_warning && !flat.export_history_warning && !normal.operation_log_warning && !flat.operation_log_warning);
            }else{
              const state=await api.get_sidebar(),prefs=await api.get_settings();
              restart=JSON.stringify(state.account_order.grok)===JSON.stringify(reverse) &&
                state.accounts[ids[0]].label==='Native renamed' && state.groups.some(g=>g.source==='grok' && g.hidden) && !document.querySelector('[data-source-base="grok"]');
              settings=prefs.theme==='celadon' && prefs.fontsize==='large' && prefs.lang==='en';
              const locations=await api.get_export_locations('grok',ids[0]);
              exported=locations.locations.length===2 && locations.locations.every(row=>row.available) && locations.locations[0].shared;
              if(exported){const result=await api.open_export_folder('grok',ids[0],locations.locations[0].id);opened=result.ok===true;}
              else opened=false;
              const folder=await api.open_operation_folder();opened=opened && folder.ok===true;
              const restore=await api.edit_sidebar('create_group',{source:'grok',label:'Grok restored'});
              window.dispatchEvent(new Event('pywebviewready'));
              for(let i=0;i<100 && !document.querySelector('[data-source-base="grok"]');i++)await new Promise(r=>setTimeout(r,20));
              const visible=Array.from(document.querySelectorAll('[data-account-tab][data-source="grok"]')).map(n=>n.dataset.accountTab);
              restart=restart && !restore.error_code && JSON.stringify(visible)===JSON.stringify(reverse);
            }
            const months=await api.get_operation_months();
            const log=months.months.length?await api.read_operation_month(months.months[0]):{};
            const logs=typeof log.content==='string' && log.content.includes('Reorder accounts') && log.content.includes('Markdown export');
            document.getElementById('btn-settings').click();
            document.querySelector('[data-settings-tab="operations"]').click();
            for(let i=0;i<100 && !document.querySelector('.operation-event');i++)await new Promise(r=>setTimeout(r,20));
            const panel=!!document.querySelector('.operation-event time') && document.querySelector('.operation-original').textContent.includes('## ') && document.querySelector('.operation-event-line').textContent.includes(' · ');
            document.querySelector('.settings-close').click();
            window.__t8Smoke={t8_restart:restart,t8_exports:exported,t8_settings_restart:settings,t8_operation_records:logs && panel,t8_folder_api:opened,t8_phase:phase};
          }catch(error){window.__t8Smoke={error:String(error)};}})();
        '''.replace('__T8_PHASE__', json.dumps(phase)))
        for _ in range(180):
            result = window.evaluate_js('window.__t8Smoke')
            if result is not None:
                break
            time.sleep(.2)
        else:
            raise TimeoutError('T8 native checks did not complete')
        result['native_folder_opens'] = opened
        result['fixture_archive_unchanged'] = app.DATA_JSON.read_bytes() == before
        result['ok'] = all(result.get(key) for key in ('t8_restart', 't8_exports', 't8_settings_restart',
                            't8_operation_records', 't8_folder_api', 'fixture_archive_unchanged'))
        if phase == 'read':
            result['ok'] = result['ok'] and len(opened) == 2
        return result
    finally:
        os.startfile = original_open


def _prepare_t9_fixture(vault):
    import catalog
    import core
    data = vault / 'library/data.json'
    if data.exists():
        raise RuntimeError('Existing T9 fixture retained; use a fresh check directory')
    lib = core.Archive()
    for source, label in [('claude', '1'), ('claude', '2'), ('grok', '1'), ('gpt', '1'), ('deepseek', '1')]:
        lib, account = catalog.create_account(lib, source, label)
        if source in ('claude', 'grok'):
            lib.append(dict(uuid='synthetic-'+source+label, source=source, account_id=account['id'],
                            name='needle native '+source+label, created_at='2026-10-19T00:00:00Z',
                            updated_at='2026-10-19T00:00:00Z', messages=[dict(sender='human',
                            blocks=[dict(t='text', text='needle synthetic native directory check')])]))
    core.save_library(lib, data)


def _t9_checks(window, phase):
    """Frozen T9 UI, persistent synthetic index/settings, real restricted ShellExecute."""
    import os
    api = window._js_api
    api._pick_dir = lambda initial: app.ROOT / 'exports'
    original_open = os.startfile
    opened = []
    before = app.DATA_JSON.read_bytes()

    def real_open(value):
        target = Path(value).resolve(strict=True)
        if not target.is_relative_to(app.ROOT.resolve()) or not target.is_dir():
            raise RuntimeError('Only fixture export directories may open')
        original_open(str(target))
        opened.append(str(target))

    os.startfile = real_open
    try:
        window.evaluate_js(r'''
          window.__t9Smoke=null;
          (async()=>{try{
            const api=window.pywebview.api,phase=__PHASE__;
            const pause=()=>new Promise(r=>setTimeout(r,50));
            async function wait(fn){for(let n=0;n<200;n++){if(fn())return;await pause();}throw Error('T9 UI timeout: '+fn.toString());}
            function check(value,label){if(!value)throw Error('T9 check failed: '+label);}
            async function menu(source,key){
              document.querySelector('[data-source-base="'+source+'"]').dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true,clientX:140,clientY:160}));
              const items=Array.from(document.querySelectorAll('[role=menuitem]'));
              check(items.at(-1).textContent===t('sidebar.remove') && getComputedStyle(items.at(-1)).color==='rgb(164, 91, 94)','remove last and muted red');
              items.find(n=>n.textContent===t(key)).click();
            }
            await wait(()=>document.querySelectorAll('[data-source-base]').length===5 && !document.querySelector('#btn-export').disabled);
            check(getComputedStyle(document.querySelector('[data-source-base="gemini"]')).color==='rgb(108, 59, 168)', 'color gemini');
            const colors={claude:'rgb(182, 83, 53)',deepseek:'rgb(54, 89, 217)',gpt:'rgb(35, 45, 109)',grok:'rgb(15, 20, 25)'};
            for(const source of Object.keys(colors)){
              check(getComputedStyle(document.querySelector('[data-source-base="'+source+'"]')).color===colors[source], 'color '+source);
              await menu(source,'sidebar.summary');await wait(()=>document.querySelector('.sidebar-summary-dialog[open]'));
              const expected={accounts:source==='claude'?2:1,conversations:source==='claude'?2:source==='grok'?1:0};
              check(document.querySelector('.sidebar-summary-body').textContent.includes(t('sidebar.summaryCounts',expected)),'summary '+source);
              document.querySelector('[data-summary-close]').click();await wait(()=>!document.querySelector('.sidebar-summary-dialog'));
            }
            await menu('gpt','sidebar.remove');await wait(()=>document.querySelector('.sidebar-dialog[open] button.sidebar-remove'));
            check(getComputedStyle(document.querySelector('.sidebar-dialog[open] button.sidebar-remove')).color==='rgb(164, 91, 94)','remove confirmation muted red');
            document.querySelector('.sidebar-dialog [data-cancel]').click();await wait(()=>!document.querySelector('.sidebar-dialog'));
            let empty=true,normal=true,flat=true,restarted=true,settings=true;
            if(phase==='write'){
              for(const source of Object.keys(colors)){
                await menu(source,'sidebar.openExports');await wait(()=>document.querySelector('.export-locations-dialog[open]'));
                empty=empty && document.querySelector('.export-locations-dialog').textContent.includes(t('export.noHistory')) && (await api.get_export_locations(source)).locations.length===0;
                document.querySelector('[data-export-close]').click();await wait(()=>!document.querySelector('.export-locations-dialog'));
              }
              const run=api.export_md;api.export_md=async(...args)=>{window.__normal=await run(...args);return window.__normal;};
              document.querySelector('#btn-export').click();await wait(()=>!document.querySelector('#btn-export-go').disabled);
              check(document.querySelector('#export-preview').textContent.length>0,'ordinary preview');
              document.querySelector('#btn-export-go').click();await wait(()=>document.querySelector('.export-open-result'));
              document.querySelector('.export-open-result').click();await wait(()=>document.querySelector('#statusbar-msg').textContent.includes(t('export.opened',{path:window.__normal.path})));
              normal=window.__normal.conversations===3 && !window.__normal.export_history_warning && !window.__normal.operation_log_warning;
              const exportFlat=api.export_project_md;api.export_project_md=async(...args)=>{window.__flat=await exportFlat(...args);return window.__flat;};
              document.querySelector('#btn-project-search').click();
              const query=document.querySelector('.project-query');query.value='needle';query.dispatchEvent(new Event('input',{bubbles:true}));
              await wait(()=>document.querySelectorAll('[data-project-id]').length===3);
              const conversations=await api.get_conversations();
              const ids=['claude','grok'].map(source=>conversations.find(c=>c.source===source).id);
              for(const id of ids)document.querySelector('[data-project-id="'+id+'"]').click();
              await wait(()=>!document.querySelector('.project-export').disabled);
              check(document.querySelector('.project-preview').textContent.length>0,'selected preview');
              document.querySelector('.project-export').click();await wait(()=>!document.querySelector('.project-export-open').hidden);
              check(document.querySelector('.project-selection').nextElementSibling===document.querySelector('.project-export-status'),'export notice after selection');
              document.querySelector('.project-export-open').click();await wait(()=>document.querySelector('.project-export-status').textContent.includes(t('export.opened',{path:window.__flat.path})));
              flat=window.__flat.conversations===2 && !window.__flat.export_history_warning && !window.__flat.operation_log_warning;
              document.querySelector('.project-close').click();
              settings=(await api.save_settings({theme:'mistblue',fontsize:'large',lang:'en'})).ok===true;
            }else{
              const prefs=await api.get_settings();settings=prefs.theme==='mistblue' && prefs.fontsize==='large' && prefs.lang==='en';
              for(const source of ['claude','grok']){
                const locations=await api.get_export_locations(source);
                restarted=restarted && locations.locations.length===2 && locations.locations.every(row=>row.available);
                await menu(source,'sidebar.openExports');await wait(()=>document.querySelector('.export-locations-dialog[open]'));
                document.querySelectorAll('.export-location')[source==='grok'?1:0].click();await wait(()=>!document.querySelector('.export-locations-dialog'));
              }
              for(const source of ['gpt','deepseek']){
                await menu(source,'sidebar.openExports');await wait(()=>document.querySelector('.export-locations-dialog[open]'));
                empty=empty && document.querySelector('.export-locations-dialog').textContent.includes(t('export.noHistory'));
                document.querySelector('[data-export-close]').click();await wait(()=>!document.querySelector('.export-locations-dialog'));
              }
            }
            window.__t9Smoke={empty,normal,flat,restarted,settings,colors:true,summary:true,phase};
          }catch(error){window.__t9Smoke={error:String(error),phase:__PHASE__};}})();
        '''.replace('__PHASE__', json.dumps(phase)))
        for _ in range(300):
            result = window.evaluate_js('window.__t9Smoke')
            if result is not None:
                break
            time.sleep(.2)
        else:
            raise TimeoutError('T9 native checks did not complete')
        result['real_shell_opens'] = opened
        result['archive_unchanged'] = app.DATA_JSON.read_bytes() == before
        result['ok'] = all(result.get(key) for key in ('empty', 'normal', 'flat', 'restarted', 'settings', 'colors', 'summary', 'archive_unchanged')) and len(opened) == 2
        return result
    finally:
        os.startfile = original_open


def _prepare_t7_fixture(vault):
    import catalog
    import core
    data = vault / 'library/data.json'
    if data.exists():
        raise RuntimeError('Existing T7 fixture retained; use a fresh check directory')
    lib, account = catalog.create_account(core.Archive(), 'claude', 'Native material account')
    supplements = dict(projects=[dict(uuid='native-project', name='Synthetic project',
        description='', prompt_template='', created_at='', updated_at='',
        docs=[dict(uuid='native-doc', filename='notes.txt', content='Synthetic notes', created_at='')])],
        memories=[dict(uuid='/memory.md', path='/memory.md', content='Synthetic memory', scope='global', updated_at='')])
    lib, _ = catalog.merge_supplements(lib, supplements, account['id'])
    core.save_library(lib, data)


def _t7_checks(window, phase):
    """Only the explicit self-check fixture may import synthetic local backups."""
    api = window._js_api
    before = app.DATA_JSON.read_bytes()
    picks = 0

    def pick(initial):
        nonlocal picks
        if Path(initial).name == 'exports':
            return app.ROOT / 'exports'
        picks += 1
        source = app.ROOT / 'native-input'
        source.mkdir(exist_ok=True)
        rows = []
        for i in range(min(picks, 2)):
            rows.append(dict(uuid='native-search-'+str(i), name='needle native '+str(i),
                created_at='2026-10-20T00:00:00Z', updated_at='2026-10-20T00:00:00Z',
                chat_messages=[dict(uuid='message-'+str(i), sender='human',
                    content=[dict(type='text', text='needle ![remote](https://example.invalid/native.png)\n\n<img src="https://example.invalid/raw.png">')])]))
        (source / 'conversations.json').write_text(json.dumps(rows), encoding='utf-8')
        return source

    api._pick_dir = pick
    window.evaluate_js(r'''
      window.__t7Smoke=null;
      (async()=>{try{
        const api=window.pywebview.api,phase=__PHASE__;
        async function wait(fn){for(let n=0;n<250;n++){if(fn())return;await new Promise(r=>setTimeout(r,40));}throw Error('T7 UI timeout: '+fn.toString());}
        function check(value,label){if(!value)throw Error('T7 check failed: '+label);}
        await wait(()=>document.querySelector('#btn-merge') && !document.querySelector('#btn-merge').disabled);
        const account=(await api.get_catalog()).accounts[0].id;
        let materialsOnly=true,completion=true,searchRefresh=true,visibleCompletion=true,feedbackRefresh=true,feedbackSidebar=true,retryNoReimport=true;
        if(phase==='write'){
          check(document.querySelector('.t-empty').textContent===t('tree.noConversations'),'materials tree');
          check(document.querySelector('.home-card').textContent===t('home.materialsGuide'),'materials home');
          const run=api.export_md;api.export_md=async(...args)=>{window.__t7Export=await run(...args);return window.__t7Export;};
          document.querySelector('#btn-export').click();await wait(()=>!document.querySelector('#btn-export-go').disabled);
          document.querySelector('#btn-export-go').click();await wait(()=>document.querySelector('.export-open-result'));
          const r=window.__t7Export;
          completion=r.conversations===0 && r.projects===1 && r.documents===1 && r.memories===1 &&
            document.querySelector('#statusbar-msg').textContent.includes(t('export.materialResult',{...r,notes:r.attachment_notes}));
          check(completion,'materials completion');
          const query=document.querySelector('#search');query.value='needle';query.dispatchEvent(new Event('input',{bubbles:true}));
          await wait(()=>document.querySelector('.t-empty')?.textContent.includes('needle'));
          for(let count=1;count<=2;count++){
            document.querySelector('[data-account-add="claude"]').click();await wait(()=>document.querySelector('.new-account-form'));
            const target=document.querySelector('[name=target]');target.value='account:'+account;target.dispatchEvent(new Event('change',{bubbles:true}));
            document.querySelector('.new-account-form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));
            await wait(()=>document.querySelectorAll('.t-item').length===count && document.querySelector('#btn-merge') && !document.querySelector('#btn-merge').disabled);
            check(document.querySelector('#search').value==='needle','keyword preserved');
            await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
            check(!document.querySelector('#statusbar').hidden && document.querySelector('#statusbar-msg').textContent.includes(t('scan.result',{added:1,updated:0,skipped:count-1,total:count})),'visible completion after automatic home');
          }
          // Real frozen commits, controlled bridge read failures, production retry/navigation.
          const original=name=>Object.getOwnPropertyDescriptor(api,name)?.value || api[name];
          const scan=original('scan_import'),list=original('get_conversations'),cat=original('get_catalog'),side=original('get_sidebar');
          let fault='',imports=0;
          api.scan_import=async(...args)=>{const report=await scan(...args);imports++;fault=window.__nativeFault;return report;};
          api.get_conversations=(...args)=>fault==='refresh'?Promise.reject(Error('Synthetic native list read failure')):list(...args);
          api.get_catalog=(...args)=>fault==='refresh'?Promise.reject(Error('Synthetic native catalog read failure')):cat(...args);
          api.get_sidebar=(...args)=>fault==='sidebar'?Promise.reject(Error('Synthetic native sidebar read failure')):side(...args);
          for(const kind of ['refresh','sidebar']){
            window.__nativeFault=kind;
            document.querySelector('[data-account-add="claude"]').click();await wait(()=>document.querySelector('.new-account-form'));
            const target=document.querySelector('[name=target]');target.value='account:'+account;target.dispatchEvent(new Event('change',{bubbles:true}));
            document.querySelector('.new-account-form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));
            await wait(()=>document.querySelector('.import-refresh-retry') && !document.querySelector('.import-refresh-retry').disabled && !document.querySelector('.new-account-form button[type=submit]').disabled);
            check(!document.querySelector('#statusbar').hidden && document.querySelector('#statusbar-msg').textContent.includes(t('scan.result',{added:0,updated:0,skipped:2,total:2})),'committed summary plus read warning');
            if(kind==='sidebar')check(document.querySelector('.sidebar-load-error') && !document.querySelector('.t-item'),'persistent protected sidebar error');
            const before=JSON.stringify(await list()),calls=imports;
            const retry=document.querySelector(kind==='sidebar'?'.sidebar-load-retry':'.import-refresh-retry');
            fault='';retry.click();
            await wait(()=>!document.querySelector('.import-refresh-retry') && !document.querySelector('.sidebar-load-error') && !document.querySelector('.new-account-form button[type=submit]').disabled);
            check(imports===calls && JSON.stringify(await list())===before,'read-only retry without reimport');
            check(!document.querySelector('#statusbar').hidden,'recovered completion stays visible');
            document.querySelector('.import-back').click();await wait(()=>document.querySelector('#btn-merge'));
            check(document.querySelector('#statusbar').hidden,'manual navigation hides old notice');
          }
          api.scan_import=scan;api.get_conversations=list;api.get_catalog=cat;api.get_sidebar=side;
        }else{
          check((await api.get_conversations()).length===2,'restart conversations');
          const cat=await api.get_catalog();check(cat.projects.length===1 && cat.memories.length===1,'restart materials');
          const query=document.querySelector('#search');query.value='needle';query.dispatchEvent(new Event('input',{bubbles:true}));
          await wait(()=>document.querySelectorAll('.t-item').length===2);
        }
        document.querySelector('.t-item').click();await wait(()=>document.querySelector('.image-placeholder'));
        const safeImages=!document.querySelector('.conv-text img,.conv-text iframe,.conv-text svg') && document.querySelector('.image-placeholder').tagName==='A';
        check(safeImages,'no automatic remote image element');
        window.__t7Smoke={ok:true,phase,materialsOnly,completion,searchRefresh,safeImages,visibleCompletion,feedbackRefresh,feedbackSidebar,retryNoReimport,restarted:phase==='read'};
      }catch(error){window.__t7Smoke={ok:false,error:String(error),phase:__PHASE__};}})();
    '''.replace('__PHASE__', json.dumps(phase)))
    for _ in range(300):
        result = window.evaluate_js('window.__t7Smoke')
        if result is not None:
            break
        time.sleep(.2)
    else:
        raise TimeoutError('T7 native checks did not complete')
    result['import_picks'] = picks
    result['archive_unchanged'] = app.DATA_JSON.read_bytes() == before
    result['ok'] = bool(result['ok'] and (result['archive_unchanged'] if phase == 'read' else picks == 4))
    return result


def _smoke(window, folder):
    result = {'ok': False, 'native_backend': 'edgechromium'}
    phase = 'write' if '--sidebar-write-check' in sys.argv else 'read' if '--sidebar-read-check' in sys.argv else ''
    try:
        import grok_import
        import export_history
        import operation_log
        result['grok_importer'] = callable(grok_import.normalize)
        result['t8_features'] = callable(export_history.record) and callable(operation_log.record)
        if not window.events.loaded.wait(45):
            if getattr(window, 'native', None) is not None:
                result['cache_folder'] = str(window.native.browser.user_data_folder)
                result['webview_initialized'] = window.native.browser.webview.CoreWebView2 is not None
            raise TimeoutError('Frontend did not load')
        for _ in range(150):
            if window.evaluate_js('Boolean(window.pywebview && window.pywebview.api && document.getElementById("btn-merge") && !document.getElementById("btn-merge").disabled)'):
                break
            time.sleep(0.2)
        else:
            raise TimeoutError('Python bridge or rendered home page unavailable')
        if '--local-image-check' in sys.argv:
            result.update(_local_images_checks(window))
            return
        if _compat_phase():
            import compat_selfcheck
            result.update(compat_selfcheck.run(window, folder, _compat_phase()))
            return
        # Historical native checks wrap individual JS methods to capture actual
        # committed results or inject read faults. The context Proxy deliberately
        # dispatches by name; intercept its raw dispatcher only in this self-check.
        window.evaluate_js(r'''
          (()=>{
            const api=window.pywebview.api,raw=Object.getOwnPropertyDescriptor(api,'vault_request');
            if(!raw || typeof raw.value!=='function')return;
            const originals=new Map(Object.keys(api).map(k=>[k,Object.getOwnPropertyDescriptor(api,k)?.value]));
            const active=new Set(),dispatch=raw.value;
            api.vault_request=async(context,method,args)=>{
              const current=Object.getOwnPropertyDescriptor(api,method)?.value;
              if(typeof current==='function' && current!==originals.get(method) && !active.has(method)){
                active.add(method);try{return await current(...args);}finally{active.delete(method);}
              }
              return dispatch(context,method,args);
            };
          })();
        ''')
        window.evaluate_js(r'''
            window.__testBuildSmoke = null;
            (async function(){
              try {
                async function waitFor(condition,label){
                  for(let attempt=0;attempt<150;attempt++){
                    if(condition())return;
                    await new Promise(resolve=>setTimeout(resolve,20));
                  }
                  throw Error('Native UI condition timed out: '+label);
                }
                const v = await window.pywebview.api.ensure_vault();
                const list = await window.pywebview.api.get_conversations();
                const settings = await window.pywebview.api.get_settings();
                const materials = await window.pywebview.api.get_catalog();
                let sidebarState = await window.pywebview.api.get_sidebar();
                let sidebarOK = Boolean(window.SidebarUI && Array.isArray(sidebarState.groups));
                const importOK = Boolean(window.ImportAccounts && typeof window.pywebview.api.scan_import === 'function' && typeof window.pywebview.api.commit_import_plan === 'function');
                const phase = __SIDEBAR_PHASE__;
                let restartOK = true;
                if(phase === 'write'){
                  const created = await window.pywebview.api.edit_catalog('create_account',{source:'grok',label:'native-self-check'});
                  const renamed = await window.pywebview.api.edit_sidebar('rename_account',{source:'grok',account_id:created.account_id,label:'Native account'});
                  const hidden = await window.pywebview.api.edit_sidebar('hide_group',{source:'grok',confirmed:true});
                  restartOK = Boolean(!created.error_code && !renamed.error_code && hidden.groups.some(g=>g.source==='grok' && g.hidden));
                }else if(phase === 'read'){
                  const accounts = materials.accounts.filter(a=>a.source==='grok' && a.label==='native-self-check');
                  restartOK = Boolean(accounts.length===1 && sidebarState.groups.some(g=>g.source==='grok' && g.hidden) &&
                    sidebarState.accounts[accounts[0].id].label==='Native account' && !document.querySelector('[data-source-base="grok"]'));
                  const restored = await window.pywebview.api.edit_sidebar('create_group',{source:'grok',label:'Native restored'});
                  const unchanged = await window.pywebview.api.get_catalog();
                  restartOK = restartOK && !restored.error_code && restored.groups.some(g=>g.source==='grok' && !g.hidden) &&
                    unchanged.accounts.some(a=>a.id===accounts[0].id) && unchanged.accounts.length===1;
                }
                const box = document.createElement('div');
                box.innerHTML = '<div class="conv-title">Sample</div><div class="conv-meta"></div><div class="conv-text">Needle and needle</div>';
                const nav = ConversationSearch.create(box, box, t);
                nav.update('needle', {id:'self-check', scroll:false});
                const markedHits = box.querySelectorAll('mark.search-hit').length === 2;
                nav.move(1);
                const moved = /2\s*\/\s*2$/.test(box.querySelector('.search-match-count').textContent);
                nav.clear();
                const searchOK = markedHits && moved && !box.querySelector('mark.search-hit');
                document.getElementById('btn-settings').click();
                const settingsDialog = document.querySelector('.settings-dialog[open]');
                const settingsOK = Boolean(settingsDialog && Array.from(settingsDialog.querySelectorAll('[data-settings-tab]'), button => button.dataset.settingsTab).join(',') === 'general,appearance,storage,memories,operations,compatibility,other' && settingsDialog.querySelector('[data-settings-tab="operations"]') && settingsDialog.querySelectorAll('[data-k="lang"]').length === 2 && settingsDialog.querySelector('[data-settings-tab="storage"]'));
                let settingsOutside=false;
                if(settingsDialog){
                  const bounds=settingsDialog.getBoundingClientRect(),point={bubbles:true,clientX:bounds.left-3,clientY:bounds.top+10};
                  settingsDialog.dispatchEvent(new PointerEvent('pointerdown',point));
                  settingsDialog.dispatchEvent(new MouseEvent('click',point));
                  settingsOutside=!settingsDialog.open;
                }
                await waitFor(()=>!document.querySelector('.settings-dialog'),'settings closed');
                const projectRows = await window.pywebview.api.project_search('native project check');
                const emptyExport = await window.pywebview.api.export_project_md([]);
                document.getElementById('btn-project-search').click();
                await waitFor(()=>document.querySelector('.project-dialog[open]'),'project opened');
                let projectDialog = document.querySelector('.project-dialog[open]');
                const projectInput = projectDialog.querySelector('.project-query');
                projectInput.value='native project check';
                projectInput.dispatchEvent(new Event('input'));
                projectInput.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter'}));
                for(let attempt=0;attempt<100 && projectDialog.querySelector('.project-results').getAttribute('aria-busy')==='true';attempt++)await new Promise(r=>setTimeout(r,20));
                const projectOK = Array.isArray(projectRows) && !projectRows.length &&
                  emptyExport.error_code==='exportScopeEmpty' &&
                  projectDialog.querySelector('.project-results').getAttribute('aria-busy')==='false' &&
                  projectDialog.querySelector('.project-message').textContent===t('project.results',{n:0}) &&
                  projectDialog.querySelector('.project-export').disabled;
                projectDialog.querySelector('[data-project-sort="hits"]').click();
                projectDialog.querySelector('[data-project-sort="hits"]').click();
                const bounds=projectDialog.getBoundingClientRect(),point={bubbles:true,clientX:bounds.left-3,clientY:bounds.top+10};
                projectDialog.dispatchEvent(new PointerEvent('pointerdown',point));
                projectDialog.dispatchEvent(new MouseEvent('click',point));
                await waitFor(()=>!document.querySelector('.project-dialog'),'project backdrop closed');
                document.getElementById('btn-project-search').click();
                await waitFor(()=>document.querySelector('.project-dialog[open]'),'project reopened');
                projectDialog=document.querySelector('.project-dialog[open]');
                const projectRestored=projectDialog.querySelector('.project-query').value==='native project check' &&
                  projectDialog.querySelector('.project-sort').dataset.order==='asc' &&
                  projectDialog.querySelector('[data-project-sort="hits"]').getAttribute('aria-pressed')==='true';
                projectDialog.querySelector('.project-clear').click();
                projectDialog.querySelector('.project-close').click();
                await waitFor(()=>!document.querySelector('.project-dialog'),'project reset closed');
                window.__testBuildSmoke = {
                  ok: v.ok === true && Array.isArray(list),
                  conversations: list.length,
                  settings_dialog: settingsOK && settingsOutside,
                  project_search: projectOK && projectRestored,
                  sidebar_management: sidebarOK,
                  import_accounts: importOK,
                  t9_features: typeof window.pywebview.api.preview_export==='function' &&
                    typeof window.pywebview.api.preview_project_export==='function' &&
                    typeof window.pywebview.api.open_export_result==='function' && i18nHas('export.openThis') && i18nHas('sidebar.summary'),
                  sidebar_restart: restartOK,
                  sidebar_phase: phase,
                  markdown_renderer: typeof marked.parse === 'function',
                  backup_dialog: Boolean(document.getElementById('backup-dialog')),
                  home_rendered: Boolean(document.getElementById('btn-merge')),
                  search_navigation: searchOK,
                  catalog: Boolean(window.CatalogUI && document.getElementById('catalog-panel') && Array.isArray(materials.projects) && Array.isArray(materials.memories)),
                  vault_name: settings.vault_name
                };
              } catch(e) {window.__testBuildSmoke = {ok:false, error:String(e), stack:e.stack};}
            })();
        '''.replace('__SIDEBAR_PHASE__', json.dumps(phase)))
        for _ in range(150):
            payload = window.evaluate_js('window.__testBuildSmoke')
            if payload is not None:
                result.update(payload)
                break
            time.sleep(0.2)
        else:
            raise TimeoutError('Native bridge round trip did not complete')
        result['ok'] = bool(result['ok'] and result.get('markdown_renderer') and
                            result.get('backup_dialog') and result.get('home_rendered') and
                            result.get('search_navigation') and result.get('catalog') and
                            result.get('grok_importer') and result.get('settings_dialog') and
                            result.get('project_search') and result.get('sidebar_management') and
                            result.get('import_accounts') and result.get('sidebar_restart') and result.get('t8_features') and result.get('t9_features'))
        if _t8_phase():
            base_ok = result['ok']
            result.update(_t8_checks(window, _t8_phase()))
            result['ok'] = base_ok and result['ok']
        if _t9_phase():
            base_ok = result['ok']
            result.update(_t9_checks(window, _t9_phase()))
            result['ok'] = base_ok and result['ok']
        if _t7_phase():
            base_ok = result['ok']
            result.update(_t7_checks(window, _t7_phase()))
            result['ok'] = base_ok and result['ok']
    except Exception:
        result['error'] = traceback.format_exc()
    finally:
        _result_file(folder).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        window.destroy()


def main():
    folder = app.APP_DIR
    logger = logging.getLogger('pywebview')
    handler = RotatingFileHandler(folder / '测试版运行.log', maxBytes=200000, backupCount=1, encoding='utf-8')
    handler.setFormatter(logging.Formatter('%(levelname)s: %(message)s'))
    logger.addHandler(handler)
    try:
        return _run(folder)
    finally:
        logger.removeHandler(handler)
        handler.close()


def _run(folder):
    smoke = '--smoke-test' in sys.argv
    cache = folder / '运行缓存'
    cache.mkdir(exist_ok=True)
    if smoke:
        vault = folder / ('Compat原生隔离库' if _compat_phase() else 'T7原生隔离库' if _t7_phase() else 'T9原生隔离库' if _t9_phase() else 'T8原生隔离库' if _t8_phase() else '启动自检库')
        for name in ('sources', 'library', 'exports'):
            (vault / name).mkdir(parents=True, exist_ok=True)
        app._bind_vault(vault)
        if _compat_phase() == 'write':
            import compat_selfcheck
            compat_selfcheck.prepare(folder, vault)
        if _t8_phase() == 'write':
            _prepare_t8_fixture(vault)
        if _t9_phase() == 'write':
            _prepare_t9_fixture(vault)
        if _t7_phase() == 'write':
            _prepare_t7_fixture(vault)
        if '--local-image-check' in sys.argv:
            _prepare_local_images_fixture(vault)
    app.CONFIG_JSON = folder / 'test-config.json'
    if smoke:
        app.SETTINGS_JSON = folder / '启动自检设置.json'
    elif '--t11-selfcheck' in sys.argv:
        import t11_selfcheck
        t11_selfcheck.prepare()
    else:
        app.LEGACY_VAULT = folder / '测试库'  # First adoption only, never scan other versions.
        app.LEGACY_SETTINGS_JSON = folder / 'test-settings.json'
    app.APP_NAME = app.APP_NAME_EN = 'MultiChat Archive · ' + TEST_LABEL
    window = app.create_window()
    if '--t11-selfcheck' in sys.argv:
        import t11_selfcheck
        window.events.loaded += window.hide
        webview.start(t11_selfcheck.run,(window,folder),gui='edgechromium',debug=False,
                      http_server=False,storage_path=str(cache))
        result=json.loads((folder/('T11原生自检-'+os.environ['MCA_T11_PHASE']+'.json')).read_text(encoding='utf-8'))
        return 0 if result['ok'] else 1
    if '--t10-selfcheck' in sys.argv:
        import t10_selfcheck
        window.events.loaded += window.hide
        webview.start(t10_selfcheck.run, (window, folder), gui='edgechromium', debug=False,
                      http_server=False, storage_path=str(cache))
        result = json.loads((folder / ('T10原生自检-' + os.environ['MCA_T10_PHASE'] + '.json')).read_text(encoding='utf-8'))
        return 0 if result['ok'] else 1
    if smoke:
        window.events.loaded += window.hide
        webview.start(_smoke, (window, folder), gui='edgechromium', debug=False, http_server=False,
                      storage_path=str(cache))
        result = json.loads(_result_file(folder).read_text(encoding='utf-8'))
        return 0 if result['ok'] else 1
    webview.start(gui='edgechromium', debug=False, http_server=False, storage_path=str(cache))
    return 0


if __name__ == '__main__':
    try:
        code = main()
    except Exception as exc:
        log = app.APP_DIR / '测试版启动错误.log'
        log.write_text(traceback.format_exc(), encoding='utf-8')
        if '--smoke-test' not in sys.argv and '--t10-selfcheck' not in sys.argv and '--t11-selfcheck' not in sys.argv:
            app._msgbox('测试版启动失败。\n请查看：' + str(log) + '\n\n' + str(exc), 0x00010010)
        code = 1
    sys.exit(code)


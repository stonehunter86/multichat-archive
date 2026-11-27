"""Opt-in Gemini acceptance on frozen WebView2 and a marked synthetic vault."""
import base64
import json
import os
from pathlib import Path
import time
import traceback

from t11_selfcheck import root, sha, write

PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=')
IDS = ('0000000000000001', '0000000000000002')


def activity(title, ids=(), blocks=None, **files):
    item = dict(header='Gemini Apps', title=title, time='2026-11-12T02:00:00Z',
                products=['Gemini Apps'], activityControls=['Gemini Apps Activity'], **files)
    if ids:
        item['details'] = [dict(name='Gemini', url='https://gemini.google.com/app/'+value) for value in ids]
    if blocks is not None:
        item['safeHtmlItem'] = [dict(html=block) for block in blocks]
    return item


def prepare():
    import app
    import catalog
    import core
    import vault_registry

    base = root()
    if os.environ['MCA_T11_PHASE'] == 'release160-write':
        vault = vault_registry.create(base, 'vault')
        legacy, _ = catalog.create_account(core.Archive(), 'claude', 'Synthetic legacy account')
        core.save_library(legacy, vault/'library/data.json')
        source = vault/'sources/Gemini/Takeout/My Activity/Gemini Apps'
        source.mkdir(parents=True)
        write(source/'activities.json', [
            activity('Prompted Legacy-compatible sample', IDS[:1], ['<p>Native first block</p>']),
            activity('Prompted Native shared', IDS, ['<p>Shared first</p>', '<pre>  native second block</pre>'],
                     attachedFiles=['later.png']),
            activity('Selected preferred draft'),
        ])
    app.LEGACY_VAULT = base/'vault'


def run(window, folder):
    import app
    import core
    import gemini_files
    import obsidian_export

    base = root()
    phase = os.environ['MCA_T11_PHASE']
    api = window._js_api
    source = base/'vault/sources/Gemini/Takeout/My Activity/Gemini Apps/activities.json'
    state = base/'release160-state.json'
    result = dict(ok=False, phase=phase, native_backend='edgechromium', synthetic_only=True, checks=[])

    def check(value, label):
        if not value:
            raise AssertionError(label)
        result['checks'].append(label)

    def wait(expression):
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            try:
                if window.evaluate_js('Boolean('+expression+')'):
                    return
            except Exception:
                pass
            time.sleep(.08)
        raise TimeoutError(expression)

    def click(selector):
        node = 'document.querySelector(' + json.dumps(selector) + ')'
        wait(node + ' && !' + node + '.disabled')
        window.evaluate_js(node + '.click()')

    try:
        wait('document.querySelector("#btn-merge") && !document.querySelector("#btn-merge").disabled')
        check(app.ROOT == base/'vault', 'isolated marked vault')
        check(app.APP_VERSION == '1.6.3测试版' and app.APP_BUILD_ID == '20261126-vault-launcher-163', 'frozen identity')
        check(window.evaluate_js('!document.querySelector("#btn-gemini-import") && '
                                 'document.querySelectorAll(".home-actions > button").length === 2'),
              'homepage has only the shared import and export buttons')
        source_before = sha(source)
        if phase == 'release160-write':
            check(core.load_library(app.DATA_JSON).schema_version == 2, 'schema 2 vault opens before import')
            api._pick_dir = lambda _: source.parents[2]
            click('[data-account-add="gemini"]')
            wait('document.querySelector(".new-account-form input[name=label]")')
            window.evaluate_js('''const box=document.querySelector(".new-account-form input[name=label]");
                box.value="Gemini native";box.dispatchEvent(new Event("input"));''')
            click('.import-input-actions button:first-child')
            wait('!location.hash && !document.querySelector("#btn-merge")?.disabled && document.querySelector(".account-tab[data-source=gemini]")')
            library = core.load_library(app.DATA_JSON)
            check(library.schema_version == 3 and len(library) == 3, 'sidebar import writes schema 3 and all related views')
            aid = next(c['account_id'] for c in library if c['source'] == 'gemini')
            overview = api.get_gemini_overview(aid)
            check(overview['counts']['raw_ids'] == 2 and len(overview['pending']) == 1, 'multi-ID activity once and both originals addressable')
            check(overview['attachment_counts'] == {'missing':1}, 'missing attachment remains visible')
            click('#btn-settings')
            click('[data-settings-tab=other]')
            wait('document.querySelector("#gemini-overview-result")?.textContent.includes("Selected preferred draft")')
            pending = overview['pending'][0]['id']
            click('[data-gemini-section=pending] > summary')
            click('[data-gemini-section=pending] .gemini-related > summary')
            check(window.evaluate_js('document.querySelectorAll("[data-gemini-section=pending] .gemini-related a").length') == 2,
                  'settings show both linked original IDs')
            click('[data-gemini-section=pending] li > a[data-gemini-conversation]')
            wait('!document.querySelector(".settings-dialog") && '
                 'document.querySelector(".conv-text pre")?.textContent.includes("native second block")')
            check(window.evaluate_js('Boolean(document.querySelector(".conv-header") && !document.querySelector(".conv-header a"))'),
                  'settings opens the standard reader with its ordered reply')
            write(state, dict(aid=aid, pending=pending, master=sha(app.DATA_JSON)))
        else:
            previous = json.loads(state.read_text(encoding='utf-8'))
            aid = previous['aid']
            check(sha(app.DATA_JSON) == previous['master'], 'native restart retains master bytes')
            api._pick_gemini_file = lambda: source
            options = dict(source='gemini', account_id=aid, input_kind='file')
            check(api.scan_import(options).get('skipped') == 3, 'explicit JSON repeat deduplicates each activity')
            check(sha(app.DATA_JSON) == previous['master'], 'repeat writes no new master')
            (source.parent/'later.png').write_bytes(PNG)
            imported = api.scan_import(options)
            check(not imported.get('error_code'), 'later attachment accepted')
            library = core.load_library(app.DATA_JSON)
            overview = api.get_gemini_overview(aid)
            check(overview['attachment_counts'] == {'resolved':1}, 'missing relation becomes resolved')
            relation = next(iter(library.provider_data['gemini']['accounts'][aid]['attachments'].values()))
            check(gemini_files.decode(relation['resolution']) == PNG, 'backfilled original bytes retained')
            check(previous['pending'] in api.search('native second block'), 'search finds second HTML block')
            for flat in (False, True):
                target = base / ('flat' if flat else 'markdown')
                selected = api._export_selection(library, ids=[previous['pending']], flat=True) if flat else library
                obsidian_export.export_library(selected, target, flat=flat)
                files = [path.read_bytes() for path in target.rglob('*') if path.is_file()]
                check(PNG in files and any(b'native second block' in item for item in files), 'Markdown and original exported')
            master = sha(app.DATA_JSON)
            (source.parent/'later.png').write_bytes(PNG+b'conflict')
            try:
                check(bool(api.scan_import(options).get('error_code')), 'conflicting original rejected')
                check(sha(app.DATA_JSON) == master, 'rejection preserves archive')
            finally:
                (source.parent/'later.png').write_bytes(PNG)
        report = api.get_diagnostic_report()
        check(report.get('report', {}).get('software') ==
              dict(version='1.6.3-test', build='20261126-vault-launcher-163'), 'diagnostic software identity')
        check(sha(source) == source_before, 'synthetic activity JSON retained')
        check(not window.evaluate_js('window.__t_missing.length'), 'native translations complete')
        result.update(ok=True, exe_sha256=sha(Path(folder)/'MultiChatArchive-Test.exe'))
    except Exception:
        result['error'] = traceback.format_exc()
    finally:
        write(Path(folder)/('T11原生自检-'+phase+'.json'), result)
        window.destroy()

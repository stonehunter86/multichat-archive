# SPDX-License-Identifier: GPL-3.0-or-later
"""Opt-in frozen integration checks; ordinary startup never imports this module."""
import hashlib
import json
import os
from pathlib import Path
import time
import traceback


def hashes(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}


def run(window, folder):
    import app
    import core
    import catalog
    root = Path(os.environ['MCA_T10_CHECK_ROOT']).resolve(strict=True)
    phase = os.environ['MCA_T10_PHASE']
    result = dict(ok=False, phase=phase, native_backend='edgechromium', checks=[], real_shell_opens=[])
    api = window._js_api
    original_open = os.startfile

    def check(value, label):
        if not value:
            raise AssertionError(label)
        result['checks'].append(label)

    def wait(expression, timeout=25):
        limit = time.monotonic() + timeout
        last = None
        while time.monotonic() < limit:
            try:
                last = window.evaluate_js('Boolean(' + expression + ')')
                if last:
                    return
            except Exception as exc:
                last = str(exc)
            time.sleep(.1)
        raise TimeoutError(expression + ': ' + str(last))

    def evaluate(body):
        window.evaluate_js('window.__t10Reply=null;(async()=>{try{window.__t10Reply={value:await (async()=>{' + body + '})()};}catch(e){window.__t10Reply={error:String(e),stack:e.stack};}})();')
        wait('window.__t10Reply!==null')
        reply = window.evaluate_js('window.__t10Reply')
        if reply.get('error'):
            raise AssertionError(reply)
        return reply.get('value')

    def click(selector):
        node = 'document.querySelector(' + json.dumps(selector) + ')'
        wait(node + ' && !' + node + '.disabled')
        window.evaluate_js('document.querySelector(' + json.dumps(selector) + ').click()')

    def home():
        wait('document.querySelector("#btn-merge") && !document.querySelector("#btn-merge").disabled && !document.querySelector(".vault-manager")')

    def manager():
        click('#vault-name')
        click('.vault-manage-link')
        wait('document.querySelector(".vault-manager") && document.querySelector("[data-vault-open]") && !document.querySelector("[data-vault-open]").disabled')

    def devtools(method, params):
        from System import Action
        control = window.native.browser.webview
        pending = []
        control.Invoke(Action(lambda: pending.append(
            control.CoreWebView2.CallDevToolsProtocolMethodAsync(method, json.dumps(params)))))
        return json.loads(pending[0].GetAwaiter().GetResult() or '{}')

    def action(vault_id, name):
        click('[data-vault-more="' + vault_id + '"]')
        click('[data-vault-action="' + name + '"]')

    def changed(old):
        limit = time.monotonic() + 30
        while api._context_id == old and time.monotonic() < limit:
            time.sleep(.1)
        check(api._context_id != old, 'context changes for successful selection')
        home()

    def real_open(path):
        target = Path(path).resolve(strict=True)
        if not target.is_relative_to(root) or not target.is_dir():
            raise RuntimeError('Native checks may only open their isolated directories')
        original_open(str(target))
        result['real_shell_opens'].append(str(target))

    os.startfile = real_open
    try:
        if not window.events.loaded.wait(45):
            raise TimeoutError('Native document did not load')
        wait('window.pywebview && window.pywebview.api && document.querySelector("#vault-name")')
        if phase == 'launcher':
            home()
            check(app.APP_VERSION == '1.6.3测试版' and app.APP_BUILD_ID == '20261126-vault-launcher-163',
                  'frozen 1.6.3 identity')
            button = 'document.querySelector("#vault-name")'
            icon_ready = (button + '.querySelector("img.vault-icon").naturalWidth > 0 && '
                          + button + '.querySelector("img.vault-icon").getBoundingClientRect().width === 18')
            wait(icon_ready)
            check(window.evaluate_js(button + '.querySelector(".vault-label").textContent') == 'Launcher A',
                  'packaged C icon loads at 18 pixels beside active vault name')
            background = 'getComputedStyle(' + button + ').backgroundColor'
            resting = window.evaluate_js(background)
            devtools('DOM.enable', {})
            devtools('CSS.enable', {})
            document = devtools('DOM.getDocument', {})['root']['nodeId']
            node = devtools('DOM.querySelector', {'nodeId': document, 'selector': '#vault-name'})['nodeId']
            devtools('CSS.forcePseudoState', {'nodeId': node, 'forcedPseudoClasses': ['hover']})
            wait(background + ' !== ' + json.dumps(resting))
            check(window.evaluate_js(button + '.getAttribute("aria-expanded")') == 'false',
                  'WebView2 applies hover highlight while menu is closed')
            devtools('CSS.forcePseudoState', {'nodeId': node, 'forcedPseudoClasses': []})
            wait(background + ' === ' + json.dumps(resting))
            click('#vault-name')
            wait(button + '.getAttribute("aria-expanded") === "true"')
            check(window.evaluate_js(background) != resting, 'expanded menu retains highlight')
            other = next(row for row in api.get_vault_state()['vaults'] if row['name'] == 'Launcher B')
            old = api._context_id
            click('.vault-switcher [data-vault-id="' + other['id'] + '"]')
            changed(old)
            wait(icon_ready)
            check(window.evaluate_js(button + '.querySelector(".vault-label").textContent') == 'Launcher B',
                  'actual vault switch reloads the packaged icon and new name')
            check(window.evaluate_js(button + '.getAttribute("aria-expanded")') == 'false',
                  'switch ends with menu closed')
        elif phase == 'recovery':
            wait('document.querySelector("[data-vault-recover]") && !document.querySelector("[data-vault-recover]").hidden')
            check(app.ROOT is None, 'damaged registration keeps data operations protected')
            config=app.vault_registry.config_home()
            original=(config/'vaults.json').read_bytes()
            window.evaluate_js('window.confirm=()=>true;document.querySelector("[data-vault-recover]").click()')
            wait('document.querySelector(".vault-manager").getAttribute("aria-busy")==="false" && document.querySelector("[data-vault-recover]").hidden')
            preserved=list(config.glob('vaults.damaged-*.json'))
            check(len(preserved)==1 and preserved[0].read_bytes()==original, 'native recovery preserves damaged registration bytes')
            check('was backed up' in window.evaluate_js('document.querySelector(".vault-error").textContent'),
                  'native recovery notice survives completed list refresh')
            check(api.get_vault_state()['vaults']==[] and api.get_conversations().get('error_code')=='vaultRequired', 'recovery neither creates a vault nor reads another archive')
        elif phase == 'manage':
            wait('document.querySelector(".vault-manager") && document.querySelector(".vault-none")')
            check(app.ROOT is None and api.get_conversations().get('error_code') == 'vaultRequired', 'clean no-vault startup protects data operations')
            parent = root / 'external'; parent.mkdir()
            api._pick_dir = lambda initial: parent
            click('[data-vault-create]')
            wait('document.querySelector(".vault-create-dialog input")')
            check(window.evaluate_js('document.querySelector(".vault-create-dialog input").value') == 'Multichat Vault', 'native default create name is capitalized')
            window.evaluate_js('document.querySelector(".vault-create-dialog input").value="Native A";document.querySelector(".vault-create-dialog form").requestSubmit()')
            home()
            a = api.get_vault_state()['vaults'][0]
            check(Path(a['path']) == parent / 'Native A', 'UI creation uses external selected parent')
            platforms=sorted((app.ROOT/'sources').iterdir())
            check({folder.name for folder in platforms}=={'ChatGPT','Claude','DeepSeek','Gemini','Grok'}
                  and all(folder.is_dir() and not list(folder.iterdir()) for folder in platforms),
                  'new vault has five empty platform folders')
            # Seed only the just-created synthetic vault using the production data writer.
            lib, account = catalog.create_account(core.Archive(), 'grok', 'Native account')
            lib.append(dict(uuid='native-t10', source='grok', account_id=account['id'], name='needle T10 native',
                created_at='2026-10-20T00:00:00Z', updated_at='2026-10-20T00:00:00Z',
                messages=[dict(sender='human', blocks=[dict(t='text', text='needle isolated native fixture')])]))
            core.save_library(lib, app.DATA_JSON); api._lib = None
            (app.ROOT / 'unknown.md').write_bytes(b'Unchanged original path text and unknown Markdown\n')
            prefs = dict(theme='celadon', fontsize='large', lang='en')
            check(api.save_settings(prefs)['ok'], 'shared settings write')
            window.evaluate_js('location.reload()'); home()
            wait('document.querySelector(".t-item")')
            api._pick_dir = lambda initial: app.ROOT / 'exports'
            exported = evaluate('return await pywebview.api.export_md({scope:"all"});')
            check(exported.get('conversations') == 1 and not exported.get('error_code'), 'native bridged export writes valid index and log')
            original_a = Path(a['path']); before = hashes(original_a)
            manager(); api._pick_dir = lambda initial: parent
            click('[data-vault-create]')
            wait('document.querySelector(".vault-create-dialog input")')
            old = api._context_id
            window.evaluate_js('document.querySelector(".vault-create-dialog input").value="Native B";document.querySelector(".vault-create-dialog form").requestSubmit()')
            changed(old)
            check(not api.get_conversations(), 'new vault has separate archive and empty reader')
            click('#vault-name'); old = api._context_id
            click('.vault-switcher [data-vault-id="' + a['id'] + '"]'); changed(old)
            check(len(api.get_conversations()) == 1 and hashes(original_a) == before, 'switch back preserves complete archive bytes')
            manager(); action(a['id'], 'rename')
            window.evaluate_js('document.querySelector(".vault-action-dialog input").value="Display A";document.querySelector(".vault-action-dialog form").requestSubmit()')
            wait('!document.querySelector(".vault-action-dialog") && document.querySelector("#vault-name").textContent.includes("Display A")')
            check(app.ROOT == original_a and hashes(original_a) == before, 'display rename leaves folder and archive unchanged')
            action(a['id'], 'show')
            wait('!document.querySelector("[data-vault-open]").disabled')
            check(result['real_shell_opens'] == [str(original_a)], 'Explorer uses real registered folder')
            destination = root / 'moved'; destination.mkdir()
            api._pick_dir = lambda initial: destination
            action(a['id'], 'move'); old = api._context_id
            click('.vault-action-dialog button[type=submit]'); changed(old)
            moved = destination / original_a.name
            check(app.ROOT == moved and hashes(original_a) == before, 'native move commits new root and preserves original recovery copy')
            check((moved / 'unknown.md').read_bytes() == (original_a / 'unknown.md').read_bytes(), 'unknown content retained during move')
            locations = api.get_export_locations('grok')
            check(locations['locations'] and all(row['available'] for row in locations['locations']), 'moved internal export index points to valid new directory')
            manager(); action(a['id'], 'remove'); old = api._context_id
            click('.vault-action-dialog button[type=submit]')
            wait('document.querySelector(".vault-manager") && !document.querySelector(".vault-action-dialog") && document.querySelector(".vault-list")')
            limit = time.monotonic() + 25
            while api._context_id == old and time.monotonic() < limit: time.sleep(.1)
            wait('document.querySelectorAll("[data-vault-more]").length===1')
            check(app.ROOT is None, 'removing current vault leaves selection instead of choosing another')
            b = api.get_vault_state()['vaults'][0]
            action(b['id'], 'remove'); click('.vault-action-dialog button[type=submit]')
            wait('document.querySelector(".vault-none") && !document.querySelector(".vault-action-dialog")')
            check(not api.get_vault_state()['vaults'] and moved.is_dir(), 'last registration removal preserves archive')
            api._pick_dir = lambda initial: moved
            click('[data-vault-open]'); home()
            check(len(api.get_conversations()) == 1 and app.ROOT == moved, 'native UI reopens removed archive')
            state = dict(path=str(moved), vault_id=api.get_vault_state()['current'], tree=hashes(moved), prefs=prefs)
            (root / 'managed-state.json').write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding='utf-8')
        elif phase in ('restart', 'upgrade', 'legacy', 'legacy-upgrade'):
            home()
            state = json.loads((root / ('legacy-state.json' if phase.startswith('legacy') else 'managed-state.json')).read_text(encoding='utf-8'))
            check(str(app.ROOT) == state['path'], 'program directory change resumes identical external library')
            before = hashes(app.ROOT)
            check(before == state['tree'], 'complete external tree survives restart and upgrade')
            check(api.get_vault_state()['current'] == state['vault_id'] or phase == 'legacy', 'shared stable registration identity preserved')
            prefs = api.get_settings()
            check(all(prefs[k] == v for k, v in state['prefs'].items()), 'shared appearance and language survive program replacement')
            check(evaluate('const a=pywebview.api;return Array.isArray(await a.get_conversations()) && Array.isArray((await a.get_catalog()).memories);'), 'frozen bridged archive and materials remain readable')
            if phase.startswith('legacy') and app.ROOT.name == '测试库':
                check(window.evaluate_js('document.querySelector("#vault-name").textContent.trim().endsWith("Multichat Vault")'), 'legacy default display name is Multichat Vault')
            click('#vault-name')
            wait('document.querySelector(".vault-switcher")')
            check(window.evaluate_js('document.querySelectorAll(".vault-switcher .vault-row-path").length') == 0, 'switcher omits folder address')
            click('.vault-manage-link')
            wait('document.querySelector(".vault-manager .vault-row-path")')
            check(window.evaluate_js('document.querySelectorAll(".vault-manager .vault-row-path").length') == 1, 'manager retains actual folder path')
            check(window.evaluate_js('document.querySelectorAll("[data-vault-more]").length') == 1, 'one real vault without fictitious second default')
            click('.vault-close')
            check(hashes(app.ROOT) == before, 'read-only native startup and management do not modify archive')
            if phase == 'legacy':
                state['vault_id'] = api.get_vault_state()['current']
                (root / 'legacy-state.json').write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding='utf-8')
        else:
            raise ValueError('Unknown isolated native phase: ' + phase)
        time.sleep(.5)
        result.update(ok=True, active_path=str(app.ROOT) if app.ROOT else None,
                      config_home=str(app.vault_registry.config_home()), frozen=app.IS_FROZEN)
    except Exception:
        result['error'] = traceback.format_exc()
    finally:
        os.startfile = original_open
        (folder / ('T10原生自检-' + phase + '.json')).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        window.destroy()


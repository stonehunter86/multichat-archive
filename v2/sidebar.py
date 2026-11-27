"""Local sidebar presentation only; archive identities and data are never written."""
import copy
import json

import core


def load(path, library):
    state = {'groups': [], 'accounts': {}, 'account_order': {}}
    if path.is_file():
        state = json.loads(path.read_text(encoding='utf-8'))
        if (not isinstance(state, dict) or set(state) not in ({'groups', 'accounts'}, {'groups', 'accounts', 'account_order'})
                or not isinstance(state['groups'], list) or not isinstance(state['accounts'], dict)):
            raise core.BackupValidationError('Invalid sidebar settings')
        seen = set()
        for row in state['groups']:
            if (not isinstance(row, dict) or set(row) != {'source', 'label', 'hidden'}
                    or not isinstance(row['source'], str) or not row['source'] or row['source'] in seen
                    or not isinstance(row['label'], str) or len(row['label']) > 80
                    or type(row['hidden']) is not bool):
                raise core.BackupValidationError('Invalid sidebar group')
            seen.add(row['source'])
        for aid, row in state['accounts'].items():
            if (not isinstance(row, dict) or set(row) != {'label', 'hidden'}
                    or not isinstance(row['label'], str) or len(row['label']) > 80
                    or type(row['hidden']) is not bool):
                raise core.BackupValidationError('Invalid sidebar account')
    orders = state.setdefault('account_order', {})
    if not isinstance(orders, dict):
        raise core.BackupValidationError('Invalid sidebar account order')
    account_sources = {a['id']: a['source'] for a in getattr(library, 'catalog', {}).get('accounts', [])}
    for source, ids in orders.items():
        if (not isinstance(source, str) or not source or not isinstance(ids, list)
                or any(not isinstance(aid, str) or not aid for aid in ids)
                or len(set(ids)) != len(ids)
                or any(aid in account_sources and account_sources[aid] != source for aid in ids)):
            raise core.BackupValidationError('Invalid sidebar account order')
    sources = {c.get('source') or 'claude' for c in library}
    cat = getattr(library, 'catalog', {})
    for kind in ('accounts', 'projects', 'memories'):
        sources.update(row['source'] for row in cat.get(kind, []))
    known = {g['source'] for g in state['groups']}
    state['groups'].extend({'source': s, 'label': '', 'hidden': False} for s in sorted(sources - known))
    return state


def change(path, library, action, options):
    state = copy.deepcopy(load(path, library))
    source = options.get('source')
    group = next((g for g in state['groups'] if g['source'] == source), None)
    if action == 'create_group':
        if source not in core.SOURCE_LABEL_MD:
            raise core.BackupValidationError('Unsupported platform')
        label = _label(options)
        if group is None:
            group = {'source': source, 'label': label, 'hidden': False}
            state['groups'].append(group)
        else:
            group.update(label=label, hidden=False)
        # Explicit re-creation restores existing identities, including hidden tabs.
        for a in getattr(library, 'catalog', {}).get('accounts', []):
            if a['source'] == source and a['id'] in state['accounts']:
                state['accounts'][a['id']]['hidden'] = False
    elif action in ('rename_group', 'hide_group'):
        if group is None:
            raise core.BackupValidationError('Sidebar group not found')
        if action == 'rename_group':
            group['label'] = _label(options)
        else:
            _confirmed(options)
            group['hidden'] = True
    elif action == 'reorder_accounts':
        if group is None or group['hidden']:
            raise core.BackupValidationError('Visible sidebar group required')
        accounts = [a['id'] for a in getattr(library, 'catalog', {}).get('accounts', []) if a['source'] == source]
        current = [aid for aid in state['account_order'].get(source, []) if aid in accounts]
        current.extend(aid for aid in accounts if aid not in current)
        visible = [aid for aid in current if not state['accounts'].get(aid, {}).get('hidden', False)]
        requested = options.get('account_ids')
        if (not isinstance(requested, list) or not visible
                or any(not isinstance(aid, str) for aid in requested)
                or len(requested) != len(visible) or set(requested) != set(visible)):
            raise core.BackupValidationError('Order must contain each visible account of this platform exactly once')
        # Hidden slots stay in place; newly imported identities append in catalog order.
        iterator = iter(requested)
        state['account_order'][source] = [next(iterator) if aid in visible else aid for aid in current]
    elif action in ('rename_account', 'hide_account'):
        aid = options.get('account_id')
        accounts = getattr(library, 'catalog', {}).get('accounts', [])
        if not any(a['id'] == aid and a['source'] == source for a in accounts):
            raise core.BackupValidationError('Account not found or belongs to another platform')
        row = state['accounts'].setdefault(aid, {'label': '', 'hidden': False})
        if action == 'rename_account':
            row['label'] = _label(options)
        else:
            _confirmed(options)
            row['hidden'] = True
    else:
        raise core.BackupValidationError('Unsupported sidebar operation')
    core.atomic_write(path, json.dumps(state, ensure_ascii=False, indent=1).encode('utf-8'))
    return state


def _label(options):
    label = options.get('label')
    if not isinstance(label, str) or not label.strip() or len(label.strip()) > 80:
        raise core.BackupValidationError('Invalid sidebar display name')
    return label.strip()


def _confirmed(options):
    if options.get('confirmed') is not True:
        raise core.BackupValidationError('Removal confirmation required')

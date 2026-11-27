"""Versioned fixed import operations sharing immutable, data-only rule snapshots.

Signed activation is provided by rule_packages; built-in operations stay fixed.
"""
import copy
import hashlib
import importlib.util
import marshal
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import import_rules
import compat_reports as _reports

ENGINE_VERSION = '1.1.0'
CAPABILITIES = frozenset((*import_rules.PROFILES.values(), 'claude.supplements.v1'))


@dataclass(frozen=True)
class Snapshot:
    engine_version: str
    engine_digest: str
    # Validated canonical bytes are immutable and have no caller-owned containers.
    documents: tuple
    origins: tuple = ()
    notices: tuple = ()

    def __post_init__(self):
        if type(self.documents) is not tuple or len(self.documents) != len(import_rules.PROFILES):
            raise import_rules.RuleValidationError('Incomplete import snapshot')
        for provider, data in zip(import_rules.PROFILES, self.documents):
            if type(data) is not bytes:
                raise import_rules.RuleValidationError('Invalid snapshot rule bytes')
            if _compiled(data)['provider'] != provider:
                raise import_rules.RuleValidationError('Invalid snapshot platform mapping')
        if self.origins and (type(self.origins) is not tuple or len(self.origins) != len(import_rules.PROFILES)
                or any(type(r) is not tuple or len(r) != 6 or r[0] != p
                       for p,r in zip(import_rules.PROFILES,self.origins))):
            raise import_rules.RuleValidationError('Invalid snapshot identities')

    @property
    def digest(self):
        return hashlib.sha256(self.engine_version.encode() + self.engine_digest.encode()
                              + b''.join(self.documents)
                              + import_rules.canonical(self.identities())).hexdigest()

    def identities(self):
        return self.origins or tuple((p, 'builtin', 'mca.'+p+'.builtin', '1.0.0',
                                     hashlib.sha256(data).hexdigest(), '')
                                    for p,data in zip(import_rules.PROFILES,self.documents))

    def rule(self, provider):
        for data in self.documents:
            rule = _compiled(data)
            if rule['provider'] == provider:
                return rule
        raise ValueError('Missing platform rule')

    def describe(self):
        return dict(version=self.engine_version, digest=self.engine_digest, snapshot=self.digest,
                    notices=list(self.notices),
                    rules=[dict(zip(('provider','origin','package_id','version','digest','key_id'), row))
                           for row in self.identities()])


@lru_cache(maxsize=32)
def _compiled(data):
    return import_rules.compile_rule(data)


@lru_cache(maxsize=1)
def builtin_snapshot():
    # Hash the fixed operation modules, including their constants. The loader can
    # provide code for source and frozen modules without shared user settings.
    digest = hashlib.sha256()
    for module in ('import_rules', 'import_engine', 'core', 'grok_import', 'deepseek_import', 'claude_files', 'gemini_import', 'gemini_store', 'gemini_files', 'gemini_html', 'catalog', 'rule_packages', 'rule_selftest', 'compat_reports', 'compat_report_audit', 'diagnostic_scan', 'diagnostic_reports', 'diagnostic_details', 'diagnostic_inventory', 'gpt_manifest'):
        spec = importlib.util.find_spec(module)
        code = spec.loader.get_code(module)
        digest.update(module.encode('ascii') + marshal.dumps(code))
    documents = tuple(import_rules.canonical(d) for d in import_rules.builtin_documents())
    for data in documents:
        _compiled(data)
    return Snapshot(ENGINE_VERSION, digest.hexdigest(), documents)


def capture():
    import rule_packages
    return rule_packages.Store().snapshot()


def begin_import():
    import rule_packages
    return rule_packages.Store().begin_import()


def _snapshot(snapshot):
    return snapshot if snapshot is not None else capture()


def _error(message):
    import core
    return core.BackupValidationError(message)


def _path(value, path):
    for name in path:
        if not isinstance(value, dict) or name not in value:
            return None
        value = value[name]
    return value


def _matches(row, rule):
    return (isinstance(row, dict) and all(k in row for k in rule['input']['required_keys'])
            and not any(k in row for k in rule['input']['forbidden_keys']))


def identify(row, snapshot=None):
    snapshot = _snapshot(snapshot)
    providers = [p for p in ('claude', 'gpt', 'deepseek') if _matches(row, snapshot.rule(p))]
    if not providers:
        _reports.event('problem','UNSUPPORTED_FORMAT','identify')
        raise _error('Unrecognized conversation provider')
    if len(providers) != 1:
        _reports.event('problem','AMBIGUOUS_FORMAT','identify')
        raise _error('Ambiguous conversation provider')
    return providers[0]


def conversation_rows(data, snapshot=None):
    """Unwrap only bounded literal paths; fixed reader retains ZIP/batch checks."""
    snapshot = _snapshot(snapshot)
    matches = {}
    for provider in ('claude', 'gpt', 'deepseek'):
        rule = snapshot.rule(provider)
        rows = _path(data, rule['input']['unwrap_path'])
        if isinstance(rows, list) and all(isinstance(row, dict) for row in rows):
            if not rows or any(_matches(row, rule) for row in rows):
                matches[tuple(rule['input']['unwrap_path'])] = rows
    if len(matches) > 1:
        _reports.event('problem','AMBIGUOUS_FORMAT','identify')
        raise _error('Ambiguous conversation container')
    if matches:
        return next(iter(matches.values()))
    # Legacy arrays keep their original provider error, rather than becoming a
    # different structural error merely because no rule identified their rows.
    if isinstance(data, list) and all(isinstance(row, dict) for row in data):
        return data
    raise _error('Conversation file must contain an array of objects')


_NATIVE = {
    'claude': dict(conversation_id=('uuid',), title=('name',), summary=('summary',),
                   created_at=('created_at',), updated_at=('updated_at',), messages=('chat_messages',)),
    'gpt': dict(conversation_id=('conversation_id',), title=('title',), created_at=('create_time',),
                updated_at=('update_time',), messages=('mapping',)),
    'deepseek': dict(conversation_id=('id',), title=('title',), created_at=('inserted_at',),
                     updated_at=('updated_at',), messages=('mapping',)),
    'grok': dict(conversation_id=('conversation','id'), title=('conversation','title'),
                 summary=('conversation','summary'), created_at=('conversation','create_time'),
                 updated_at=('conversation','modify_time'), messages=('responses',)),
}


def _mapped(raw, provider, rule):
    if not rule['field_map']:
        return raw
    result = copy.deepcopy(raw)
    for slot, path in rule['field_map'].items():
        # summary is not a supported source field for GPT/DeepSeek's fixed v1
        # operation; handled as an explicit output slot after normalization.
        native = _NATIVE[provider].get(slot)
        if native is None:
            continue
        target = result
        for key in native[:-1]:
            if not isinstance(target.get(key), dict):
                target[key] = {}
            target = target[key]
        target[native[-1]] = _path(raw, path)
        if provider == 'gpt' and slot == 'conversation_id':
            result['id'] = None  # explicit missing mapping must not use old id
    return result


def clean_claude(message, stats, snapshot=None):
    import core
    return core._clean_message_v1(message, stats, _snapshot(snapshot).rule('claude'))


def normalize(provider, raw, stats, asset_map=None, snapshot=None):
    _reports.event('stage','normalize')
    value=None
    try:
        snapshot=_snapshot(snapshot)
        value=_mapped(raw,provider,snapshot.rule(provider))
        result=_normalize(provider,raw,stats,asset_map,snapshot,mapped=value)
    except Exception as error:
        if value is not None:_reports.event('observe',provider,raw,value,None,asset_map)
        _reports.event('failed',error,'INPUT_INVALID','normalize')
        raise
    _reports.event('observe',provider,raw,value,result,asset_map)
    return result


def _normalize(provider, raw, stats, asset_map=None, snapshot=None,*,mapped=None):
    import core
    import grok_import
    snapshot = _snapshot(snapshot)
    rule = snapshot.rule(provider)
    value = mapped if mapped is not None else _mapped(raw, provider, rule)
    if provider == 'claude':
        result = core._normalize_claude_v1(value, stats, rule)
    elif provider == 'gpt':
        result = core._normalize_gpt_v1(value, stats, asset_map)
    elif provider == 'deepseek':
        result = core._normalize_deepseek_v1(value, stats)
    elif provider == 'grok':
        result = grok_import._normalize_v1(value, stats, rule)
    else:
        raise _error('Unsupported fixed import operation')
    if provider in ('gpt', 'deepseek') and 'summary' in rule['field_map']:
        result['summary'] = _path(raw, rule['field_map']['summary']) or ''
    return result


def grok_backend(data, snapshot=None):
    rule = _snapshot(snapshot).rule('grok')
    value = _path(data, rule['input']['unwrap_path'])
    if not _matches(value, rule) or not isinstance(value.get('conversations'), list):
        raise _error('Invalid Grok backend structure')
    return value['conversations']


def load_conversations(folder, stats, manifest_path=None, snapshot=None):
    import core
    _reports.event('input_started',folder)
    try:result=core._load_backup_folder_v1(Path(folder), stats, manifest_path, _snapshot(snapshot))
    except Exception as error:
        _reports.event('failed',error,'INPUT_INVALID');raise
    _reports.event('batch_result',folder,result,stats)
    return result


def load_supplements(folder, manifest_path=None, snapshot=None):
    import catalog
    # Supplement recognition/ownership is a fixed versioned operation. It is
    # deliberately not exposed as arbitrary field mappings or scope inference.
    _snapshot(snapshot).rule('claude')
    _reports.event('input_started',folder)
    _reports.event('stage','supplements')
    try:result=catalog._load_supplements_v1(folder, manifest_path)
    except Exception as error:
        _reports.event('failed',error,'SUPPLEMENT_INVALID','supplements');raise
    _reports.event('supplements',folder,result)
    return result

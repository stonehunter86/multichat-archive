"""Restricted import configuration. Data only; no expressions or executable hooks."""
import json
import math
import re
from types import MappingProxyType

PROFILES = MappingProxyType({**{p: p + '.web.v1' for p in ('claude', 'gpt', 'deepseek', 'grok')},'gemini':'gemini.takeout.v1'})
PROTECTED_TYPES = frozenset({'text', 'thinking', 'tool_use', 'tool_result', 'injected_prompt_block', 'image', 'document'})
SLOTS = frozenset({'conversation_id', 'title', 'summary', 'created_at', 'updated_at', 'messages'})
MAX_RULE_BYTES = 256 * 1024


class RuleValidationError(ValueError):
    """Invalid rule data; never include source values in the error."""


def _require(ok):
    if not ok:
        raise RuleValidationError('Invalid or unsupported import rule')


def _object(value, keys):
    _require(type(value) is dict and set(value) == set(keys.split()))


def _name(value):
    _require(type(value) is str and 0 < len(value) <= 64
             and not any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in value))


def _sequence(value, limit):
    _require(type(value) is list and len(value) <= limit)


def _names(value, limit, unique=True):
    _sequence(value, limit)
    for item in value:
        _name(item)
    if unique:
        _require(len(set(value)) == len(value))


def strict_json(data, max_bytes=MAX_RULE_BYTES):
    """Strict UTF-8, finite JSON, duplicate rejection, bounded size/depth."""
    _require(type(data) is bytes and len(data) <= max_bytes and not data.startswith(b'\xef\xbb\xbf'))
    def pairs(rows):
        result = {}
        for key, value in rows:
            _require(key not in result)
            result[key] = value
        return result
    def constant(_):
        raise RuleValidationError('Nonfinite rule number')
    def finite(value):
        result = float(value)
        _require(math.isfinite(result))
        return result
    try:
        result = json.loads(data.decode('utf-8'), object_pairs_hook=pairs,
                            parse_constant=constant, parse_float=finite)
        pending = [(result, 1)]
        while pending:
            value, depth = pending.pop()
            _require(depth <= 32)
            children = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
            pending.extend((child, depth + 1) for child in children)
        return result
    except (UnicodeError, ValueError, RecursionError):
        raise RuleValidationError('Invalid import rule JSON') from None


def validate(doc):
    _object(doc, 'rule_format provider profile input field_map role_aliases metadata_rules')
    _require(type(doc['rule_format']) is int and doc['rule_format'] == 1)
    _require(type(doc['provider']) is str and doc['provider'] in PROFILES)
    provider = doc['provider']
    _require(doc['profile'] == PROFILES[provider])
    node = doc['input']
    _object(node, 'container unwrap_path required_keys forbidden_keys')
    _require(type(node['container']) is str and node['container'] in ('array', 'object'))
    _names(node['unwrap_path'], 4, unique=False)
    for key in ('required_keys', 'forbidden_keys'):
        _names(node[key], 16)
    _require(not set(node['required_keys']) & set(node['forbidden_keys']))
    # Fixed operations consume conversation arrays, or Grok's backend object.
    _require(node['container'] == ('object' if provider == 'grok' else 'array'))
    _require(type(doc['field_map']) is dict and set(doc['field_map']) <= SLOTS)
    if provider=='gemini':
        _require(not doc['field_map'] and not doc['role_aliases'] and not doc['metadata_rules'])
        _require(node==dict(container='array',unwrap_path=[],required_keys=['header','products','time','title'],forbidden_keys=[]))
    for path in doc['field_map'].values():
        _names(path, 4, unique=False)
        _require(bool(path))
    _sequence(doc['role_aliases'], 16)
    seen = set()
    for row in doc['role_aliases']:
        _object(row, 'source target')
        _name(row['source'])
        _require(row['target'] in ('human', 'assistant') and row['source'] not in seen)
        seen.add(row['source'])
        # GPT's fallback maps every non-user role to assistant. DeepSeek roles
        # are inferred from fragment semantics, not a configurable sender field.
        existing = {'user': 'human'} if provider == 'gpt' else {'human': 'human', 'assistant': 'assistant'}
        if provider == 'grok':
            existing['ASSISTANT'] = 'assistant'
        _require(row['source'] not in existing or row['target'] == existing[row['source']])
        if provider == 'gpt':
            _require(row['target'] == ('human' if row['source'] == 'user' else 'assistant'))
        _require(provider != 'deepseek')
    _sequence(doc['metadata_rules'], 32)
    _require(provider == 'claude' or not doc['metadata_rules'])
    tags, types = set(), set()
    for row in doc['metadata_rules']:
        _object(row, 'tag type_value fields action')
        _name(row['tag']); _name(row['type_value'])
        _require(re.fullmatch(r'[a-z0-9][a-z0-9.-]{0,63}', row['tag']) is not None)
        _require(row['tag'] not in tags and row['type_value'] not in types | PROTECTED_TYPES)
        tags.add(row['tag']); types.add(row['type_value'])
        _require(row['action'] == 'metadata_count' and type(row['fields']) is dict
                 and len(row['fields']) <= 16 and 'type' not in row['fields'])
        for name, kind in row['fields'].items():
            _name(name)
            _require(kind in ('finite_number', 'boolean', 'null'))
    return doc


def freeze(value):
    if isinstance(value, dict):
        return MappingProxyType({k: freeze(v) for k, v in value.items()})
    if isinstance(value, list):
        return tuple(freeze(v) for v in value)
    return value


def compile_rule(data):
    return freeze(validate(strict_json(data)))


def canonical(doc):
    return json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def builtin_documents():
    """Fresh objects; callers cannot mutate the built-in definitions."""
    docs = []
    for provider in PROFILES:
        required = {'claude': ['chat_messages'], 'gpt': ['mapping', 'current_node'],
                    'deepseek': ['mapping'], 'grok': ['conversations'], 'gemini':['header','products','time','title']}[provider]
        forbidden = {'gpt': ['chat_messages'], 'deepseek': ['chat_messages', 'current_node']}.get(provider, [])
        docs.append(dict(rule_format=1, provider=provider, profile=PROFILES[provider],
                         input=dict(container='object' if provider == 'grok' else 'array',
                                    unwrap_path=[], required_keys=required, forbidden_keys=forbidden),
                         field_map={}, role_aliases=[], metadata_rules=[]))
    docs[0]['metadata_rules'] = [dict(tag='token-budget-v1', type_value='token_budget',
        fields=dict(remaining='finite_number', start_timestamp='null', stop_timestamp='null', flags='null'),
        action='metadata_count')]
    return docs


def metadata_type(block, rule):
    for row in rule['metadata_rules']:
        if block.get('type') != row['type_value'] or set(block) != {'type', *row['fields']}:
            continue
        def matches(value, kind):
            if kind == 'null':
                return value is None
            if kind == 'boolean':
                return type(value) is bool
            return type(value) is int or (type(value) is float and math.isfinite(value))
        if all(matches(block[key], kind) for key, kind in row['fields'].items()):
            return row['type_value']
    return None

"""Closed, anonymous diagnostic evidence for input discovery and structure replay."""
import re

import compat_report_audit as audit

LIMIT = 4096
FIXED_LABELS = frozenset(('USER', 'ASSISTANT', 'REQUEST', 'RESPONSE', 'THINK',
    'SEARCH', 'TOOL_OPEN', 'TOOL_SEARCH', 'FILE', 'READ_LINK', 'CONTENT_RISK'))
ROLES = frozenset(('conversations', 'projects', 'memories', 'manifest', 'grok', 'archive', 'candidate'))
REASONS = frozenset(('MANIFEST_FILE_LIST_ABSENT', 'UNKNOWN_DATA_LAYOUT', 'DUPLICATE_INPUT',
                     'UNINSPECTED_ENTRIES', 'FORMAT_VERSION_PRESENT','ATTACHMENT_TARGET_NOT_OBSERVED','CONTROL_VALUE_NOT_RECORDED'))
REFERENCE_FIELDS = frozenset(('id', 'uuid', 'file_uuid', 'parent_id', 'parent_uuid',
    'parent_message_id', 'parent_message_uuid', 'current_message_id', 'message_id',
    'parent_response_id', 'response_id', 'tool_use_id', 'asset_id', 'project_uuid'))
DIRECTORY_HINTS = frozenset(('root', 'chat', 'chats', 'conversations', 'projects',
                            'memories', 'other'))


def safe_path(value):
    audit.require(isinstance(value, str) and len(value) <= 4096
                  and re.fullmatch(r'\$(?:(?:\.[a-z][A-Za-z0-9_-]{0,63})|\[\])*', value))


def word(value):
    audit.require(isinstance(value, str) and (value in FIXED_LABELS or
                  re.fullmatch(r'[a-z][A-Za-z0-9_-]{0,63}', value)))


def format_version(value):
    return ((type(value) is int and 0 <= value <= 1000) or
        (type(value) is str and re.fullmatch(r'[0-9]{1,4}(?:\.[0-9]{1,4}){0,3}',value)
         and all(int(part)<=1000 for part in value.split('.'))))


def check(details, inventory_limit=LIMIT):
    audit.obj(details, 'inventory input_schemas typed_objects controls references duplicates reasons')
    audit.sequence(details['inventory'], inventory_limit)
    known = {0}
    for row in details['inventory']:
        audit.obj(row, 'entry parent kind hint bytes input reference')
        audit.number(row['entry'], False, 1)
        audit.number(row['parent'], False)
        audit.require(row['entry'] not in known and row['parent'] in known)
        known.add(row['entry'])
        audit.require(row['kind'] in ('directory', 'json', 'zip', 'other', 'linked'))
        audit.require(row['hint'] in DIRECTORY_HINTS | ROLES | {'excluded', 'unrecognized'})
        audit.number(row['bytes'])
        audit.number(row['input'], True, 1)
        audit.require(row['reference'] is None or (isinstance(row['reference'],str) and re.fullmatch(r'ref_\d+',row['reference'])))
    audit.sequence(details['input_schemas'], LIMIT)
    for row in details['input_schemas']:
        audit.obj(row, 'input json_type fields')
        audit.number(row['input'], False, 1)
        audit.require(row['json_type'] in audit.JSON_TYPES)
        audit.sequence(row['fields'],32)
        for field in row['fields']:
            audit.obj(field,'name json_type');word(field['name'])
            audit.require(field['json_type'] in audit.JSON_TYPES)
    audit.sequence(details['typed_objects'], 512)
    for row in details['typed_objects']:
        audit.obj(row, 'path name fields occurrences')
        safe_path(row['path']); word(row['name'])
        audit.number(row['occurrences'], False, 1)
        audit.sequence(row['fields'], 32)
        for field in row['fields']:
            audit.obj(field, 'name json_type')
            word(field['name'])
            audit.require(field['json_type'] in audit.JSON_TYPES)
    audit.sequence(details['controls'], LIMIT)
    for row in details['controls']:
        audit.obj(row, 'input field value')
        audit.number(row['input'], False, 1)
        audit.require(row['field'] == 'export_format_version')
        value = row['value']
        audit.require(format_version(value))
    audit.sequence(details['references'], LIMIT)
    for row in details['references']:
        audit.obj(row, 'input object path field target type role')
        audit.number(row['input'], False, 1)
        audit.number(row['object'], False, 1)
        safe_path(row['path'])
        for key in ('type','role'):
            if row[key] is not None and row[key]!='ASSISTANT':word(row[key])
        audit.require(row['field'] in REFERENCE_FIELDS)
        audit.require(row['target'] is None or
                      (isinstance(row['target'], str) and re.fullmatch(r'ref_\d+', row['target'])))
    audit.sequence(details['duplicates'], LIMIT)
    for row in details['duplicates']:
        audit.obj(row, 'input same_as')
        audit.number(row['same_as'], False, 1)
        audit.number(row['input'], False, row['same_as'] + 1)
    audit.sequence(details['reasons'], len(REASONS))
    audit.require(len(set(details['reasons'])) == len(details['reasons']))
    audit.require(all(reason in REASONS for reason in details['reasons']))


class Evidence:
    def __init__(self):
        self.inventory = []
        self.schemas = []
        self.typed = {}
        self.controls = []
        self.references = []
        self.duplicates = []
        self.reasons = set()
        self.identities = {}
        self.objects = 0
        self.input = 1
        self.group = 0
        self.incomplete = False

    def append(self, rows, row):
        if len(rows) < LIMIT:
            rows.append(row)
        else:
            self.incomplete = True

    def object(self, value, path, fields, name):
        self.objects += 1
        label = value.get('type', value.get('content_type'))
        if isinstance(label, str):
            key = (path, name(label), fields)
            if key in self.typed or len(self.typed) < 512:
                self.typed[key] = self.typed.get(key, 0) + 1
            else:
                self.incomplete = True
        for field in sorted(REFERENCE_FIELDS.intersection(value)):
            target = value[field]
            if target is None:
                token = None
            elif isinstance(target, str) or type(target) is int:
                key = (self.group, type(target).__name__, target)
                if key not in self.identities:
                    if len(self.identities) >= LIMIT:
                        self.incomplete = True
                        continue
                    self.identities[key] = 'ref_' + str(len(self.identities) + 1)
                token = self.identities[key]
            else:
                continue
            role=value.get('role',value.get('sender'))
            self.append(self.references, dict(input=self.input, object=self.objects, path=path,
                field=field, target=token,type=name(label) if isinstance(label,str) else None,
                role=('ASSISTANT' if role=='ASSISTANT' else name(role)) if isinstance(role,str) else None))

    def document(self, value, input_id, role, name):
        from compat_reports import json_type
        self.input = input_id
        self.append(self.schemas,dict(input=input_id,json_type=json_type(value),fields=
            [dict(name=name(k),json_type=json_type(v)) for k,v in list(value.items())[:32]] if isinstance(value,dict) else []))
        if not isinstance(value, dict):
            return
        version = value.get('export_format_version')
        if format_version(version):
            self.append(self.controls, dict(input=input_id, field='export_format_version', value=version))
            self.reasons.add('FORMAT_VERSION_PRESENT')
        elif 'export_format_version' in value:
            self.reasons.add('CONTROL_VALUE_NOT_RECORDED')
        if role == 'manifest' and not any(isinstance(value.get(k), list) and value[k]
                for k in ('data_files', 'files', 'shards', 'conversation_files', 'conversations', 'export_files')):
            self.reasons.add('MANIFEST_FILE_LIST_ABSENT')

    def export(self):
        return dict(inventory=self.inventory,input_schemas=self.schemas,
            typed_objects=[dict(path=p, name=n, fields=[dict(name=k, json_type=t) for k,t in fields],
                                occurrences=count) for (p,n,fields),count in sorted(self.typed.items())],
            controls=self.controls, references=self.references, duplicates=self.duplicates,
            reasons=sorted(self.reasons))

"""Local lookup of actual successful Markdown outputs, separate from archive data."""
# SPDX-License-Identifier: GPL-3.0-or-later
import json
import os
import uuid
from datetime import datetime
from pathlib import Path

import core


class LocationError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _relative(value):
    if not isinstance(value, str) or not value:
        raise core.BackupValidationError('Invalid export relative directory')
    path = Path(value)
    if path.is_absolute() or path.drive or '..' in path.parts:
        raise core.BackupValidationError('Invalid export relative directory')
    return path


def _target(root, relative):
    base = Path(root).resolve()
    target = (base / _relative(relative)).resolve()
    if not target.is_relative_to(base):
        raise LocationError('exportLocationMissing')
    return target


def load(path):
    if not path.exists():
        return {'schema_version': 1, 'exports': []}
    return _validate(json.loads(path.read_text(encoding='utf-8')))


def _validate(data):
    if (not isinstance(data, dict) or set(data) != {'schema_version', 'exports'}
            or type(data['schema_version']) is not int or data['schema_version'] != 1
            or not isinstance(data['exports'], list)):
        raise core.BackupValidationError('Invalid export history')
    seen = set()
    for row in data['exports']:
        if (not isinstance(row, dict) or set(row) != {'id', 'created_at', 'path', 'kind', 'locations'}
                or not isinstance(row['id'], str) or not row['id'] or row['id'] in seen
                or not isinstance(row['created_at'], str)
                or not isinstance(row['path'], str) or not Path(row['path']).is_absolute()
                or row['kind'] not in ('archive', 'project')
                or not isinstance(row['locations'], list) or not row['locations']):
            raise core.BackupValidationError('Invalid export history row')
        seen.add(row['id'])
        if datetime.fromisoformat(row['created_at']).utcoffset() is None:
            raise core.BackupValidationError('Export time must include offset')
        targets = set()
        for item in row['locations']:
            if (not isinstance(item, dict) or set(item) != {'source', 'account_id', 'relative'}
                    or not isinstance(item['source'], str) or not item['source']
                    or not isinstance(item['account_id'], str)):
                raise core.BackupValidationError('Invalid export target')
            _relative(item['relative'])
            key = (item['source'], item['account_id'])
            if key in targets:
                raise core.BackupValidationError('Duplicate export target')
            targets.add(key)
    return data


def record(path, batch, locations, flat=False):
    data = load(path)
    root = Path(batch).resolve(strict=True)
    if not root.is_dir() or not locations:
        raise core.BackupValidationError('No actual export locations')
    for item in locations:
        if not _target(root, item['relative']).is_dir():
            raise core.BackupValidationError('Export target directory missing')
    data['exports'].append(dict(id=uuid.uuid4().hex,
                                created_at=datetime.now().astimezone().isoformat(timespec='seconds'),
                                path=str(root), kind='project' if flat else 'archive', locations=locations))
    # Validate the complete structure before atomic replacement without writing archive data.
    _validate(data)
    encoded = json.dumps(data, ensure_ascii=False, indent=1).encode('utf-8')
    core.atomic_write(path, encoded)


def locations(path, source, account_id=None):
    if not isinstance(source, str) or not source or (account_id is not None and not isinstance(account_id, str)):
        raise LocationError('exportLocationMissing')
    results = []
    for row in reversed(load(path)['exports']):
        matches = [item for item in row['locations'] if item['source'] == source
                   and (account_id is None or item['account_id'] == account_id)]
        if not matches:
            continue
        relative = os.path.commonpath([str(_relative(item['relative'])) for item in matches]) or '.'
        shared = any(item not in matches and _relative(item['relative']).is_relative_to(_relative(relative))
                     for item in row['locations'])
        try:
            target = _target(row['path'], relative)
            available = target.is_dir()
        except (OSError, LocationError):
            target = Path(row['path']) / relative
            available = False
        results.append(dict(id=row['id'], path=str(target), created_at=row['created_at'],
                            kind=row['kind'], shared=shared, available=available))
    return results


def resolve(path, source, account_id, record_id):
    row = next((row for row in locations(path, source, account_id) if row['id'] == record_id), None)
    if not row or not row['available']:
        raise LocationError('exportLocationMissing')
    return row

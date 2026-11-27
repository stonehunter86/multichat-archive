"""The observed GPT export inventory contract; no downloads or guessed asset types."""
from pathlib import PurePosixPath
import re
import stat

FIELDS = {'export_files', 'logical_files', 'manifest_file', 'version'}
MAX_ENTRIES = 50000


def fail(path, reason):
    import core
    raise core.BackupValidationError('Invalid GPT export inventory', reason=reason, input_path=path)


def relative(value, manifest):
    if not isinstance(value, str) or not value or len(value) > 4096 or '\\' in value:
        fail(manifest, 'MANIFEST_NAME_INVALID')
    parts = value.split('/')
    if (len(parts) > 24 or any(part in ('', '.', '..') or part.endswith((' ', '.'))
            or re.search(r'[<>:"\\|?*\x00-\x1f]', part)
            or re.fullmatch(r'(con|prn|aux|nul|com[1-9]|lpt[1-9])', part.split('.')[0], re.I) for part in parts)):
        fail(manifest, 'MANIFEST_NAME_INVALID')
    return PurePosixPath(*parts).as_posix()


def matches(doc):
    return isinstance(doc, dict) and 'export_files' in doc


def structure(doc, manifest):
    """Validate only the observed closed shape; logical names remain private."""
    if (set(doc) != FIELDS or type(doc['version']) is not int or not 1 <= doc['version'] <= 1000
            or not isinstance(doc['logical_files'], dict) or len(doc['logical_files']) > MAX_ENTRIES
            or not isinstance(doc['export_files'], list) or not 0 < len(doc['export_files']) <= MAX_ENTRIES):
        fail(manifest, 'MANIFEST_ENTRY_INVALID')
    relative(doc['manifest_file'], manifest)
    declared = {}
    folded = set()
    for row in doc['export_files']:
        if (not isinstance(row, dict) or set(row) != {'path', 'size_bytes'}
                or type(row['size_bytes']) is not int or row['size_bytes'] < 0):
            fail(manifest, 'MANIFEST_ENTRY_INVALID')
        name = relative(row['path'], manifest)
        if name.casefold() in folded:
            fail(manifest, 'MANIFEST_NAME_DUPLICATE')
        folded.add(name.casefold())
        declared[name] = row['size_bytes']
    for name, group in doc['logical_files'].items():
        if (not isinstance(name, str) or not name or len(name) > 4096 or not isinstance(group, dict)
                or set(group) not in ({'files', 'sharded'}, {'files', 'sharded', 'shard_count'})
                or type(group['sharded']) is not bool
                or not isinstance(group['files'], list) or len(group['files']) > MAX_ENTRIES):
            fail(manifest, 'MANIFEST_LOGICAL_INVALID')
        if 'shard_count' in group:
            # Optional observed count; bool and integral-looking floats are not integers.
            count = group['shard_count']
            if type(count) is not int or count < 0 or count != len(group['files']):
                fail(manifest, 'MANIFEST_LOGICAL_INVALID')
        seen = set()
        for item in group['files']:
            member = relative(item, manifest)
            if member not in declared or member.casefold() in seen:
                fail(manifest, 'MANIFEST_LOGICAL_INVALID')
            seen.add(member.casefold())
    return declared


def read(doc, manifest):
    """Bind each declared relative path and byte size to a real, unlinked file."""
    declared = structure(doc, manifest)
    root = manifest.parent
    for name, size in declared.items():
        current = root
        for part in name.split('/'):
            current = current / part
            try:
                info = current.lstat()
            except OSError:
                fail(manifest, 'MANIFEST_DECLARED_FILE_MISSING')
            if current.is_symlink() or current.is_junction() or bool(getattr(info, 'st_file_attributes', 0) & 0x400):
                fail(manifest, 'MANIFEST_SOURCE_LINKED')
        if not stat.S_ISREG(info.st_mode):
            fail(manifest, 'MANIFEST_ENTRY_INVALID')
        if info.st_size != size:
            fail(manifest, 'MANIFEST_SIZE_MISMATCH')
    return list(declared)

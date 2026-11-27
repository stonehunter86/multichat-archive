"""Bounded content-addressed history representations; no primary archive writes."""
import gzip
import hashlib
import os
from pathlib import Path
import stat
import uuid
import zlib

MAX_FILE = 512 * 1024 * 1024


def regular(path):
    path = Path(path)
    for item in (path, path.parent, path.parent.parent):
        if item.is_symlink() or item.is_junction():
            raise ValueError('backupManagementUnavailable')
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError('backupManagementUnavailable')
    return info


def token(path):
    info = regular(path)
    return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns]


def consume(path, digest, retain=False):
    try:
        return _consume(path, digest, retain)
    except (EOFError, zlib.error, gzip.BadGzipFile) as error:
        raise ValueError('historyCompressedInvalid') from error


def _consume(path, digest, retain=False):
    before = token(path)
    if before[2] > MAX_FILE:
        raise ValueError('backupManagementUnavailable')
    total = 0
    hashed = hashlib.sha256()
    chunks = []
    opening = gzip.open if str(path).endswith('.gz') or str(path).endswith('.tmp') else open
    with opening(path, 'rb') as stream:
        while block := stream.read(1024 * 1024):
            total += len(block)
            if total > MAX_FILE:
                raise ValueError('backupManagementUnavailable')
            hashed.update(block)
            if retain:
                chunks.append(block)
    if hashed.hexdigest() != digest:
        raise ValueError('historyDigestMismatch')
    if before != token(path):
        raise ValueError('historyChanged')
    return b''.join(chunks) if retain else total


def load(path, digest):
    import json
    import core
    try:
        raw = consume(path, digest, True)
    except (EOFError, zlib.error) as error:
        raise ValueError('backupManagementUnavailable') from error
    try:
        value = json.loads(raw)
        library = core._load_archive_value(value)
    except (ValueError, TypeError, KeyError, UnicodeError) as error:
        raise ValueError('historyFormatInvalid') from error
    return raw, value, library


def publish(folder, digest, raw):
    """Exclusive gzip publication; verify the complete decompressed stream first."""
    folder = Path(folder)
    for path in (folder, folder.parent):
        if path.is_symlink() or path.is_junction():
            raise ValueError('backupManagementUnavailable')
    folder.mkdir(exist_ok=True)
    target = folder / ('data-' + digest + '.json.gz')
    if target.exists() or target.is_symlink() or target.is_junction():
        consume(target, digest)
        return target
    temporary = folder / ('.mca-history-' + uuid.uuid4().hex + '.tmp')
    try:
        with temporary.open('xb') as stream:
            with gzip.GzipFile(filename='', mode='wb', fileobj=stream, compresslevel=1, mtime=0) as compressed:
                for offset in range(0, len(raw), 1024 * 1024):
                    compressed.write(raw[offset:offset + 1024 * 1024])
            stream.flush()
            os.fsync(stream.fileno())
        consume(temporary, digest)
        if os.name == 'nt':
            os.rename(temporary, target)  # Windows rename refuses any existing target.
        else:
            os.link(temporary, target)
            temporary.unlink()
        return target
    finally:
        # Only our unique temporary file is eligible for this cleanup.
        if temporary.exists() and not temporary.is_symlink() and not temporary.is_junction():
            temporary.unlink()

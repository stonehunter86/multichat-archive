"""Metadata-only vault totals; observed bytes are never a completeness guarantee."""
from datetime import datetime, timezone
import os
from pathlib import Path
import stat
import time

MAX_ENTRIES = 100000
MAX_DEPTH = 48
MAX_SECONDS = 30
CATEGORIES = ('archive', 'attachments', 'sources', 'history', 'other')


def category(relative):
    if relative == 'library/data.json':
        return 'archive'
    if relative.startswith('library/attachments/'):
        return 'attachments'
    if relative.startswith('sources/'):
        return 'sources'
    if relative.startswith('library/backups/'):
        return 'history'
    return 'other'


def scan(root, cancelled=lambda: False):
    root = Path(root).resolve()
    deadline = time.monotonic() + MAX_SECONDS
    reasons = set()
    observed = []
    directories = []
    pending = [(root, 0)]
    visited = skipped = aliases = 0
    while pending:
        if cancelled() or time.monotonic() >= deadline or visited >= MAX_ENTRIES:
            reasons.add('limited')
            break
        directory, depth = pending.pop()
        try:
            if directory.is_symlink() or directory.is_junction():
                reasons.add('linked')
                skipped += 1
                continue
            directories.append((directory, directory.stat().st_mtime_ns))
            with os.scandir(directory) as stream:
                for entry in stream:
                    visited += 1
                    if visited > MAX_ENTRIES or cancelled() or time.monotonic() >= deadline:
                        reasons.add('limited')
                        break
                    path = Path(entry.path)
                    try:
                        # Windows DirEntry.stat can omit file IDs; lstat supplies stable hardlink identity.
                        info = path.lstat()
                        if entry.is_symlink() or path.is_junction() or getattr(info, 'st_file_attributes', 0) & 0x400:
                            reasons.add('linked')
                            skipped += 1
                        elif stat.S_ISDIR(info.st_mode):
                            if depth < MAX_DEPTH:
                                pending.append((path, depth + 1))
                            else:
                                reasons.add('depth_limited')
                        elif stat.S_ISREG(info.st_mode):
                            observed.append((category(path.relative_to(root).as_posix()), path, info))
                        else:
                            skipped += 1
                            reasons.add('unsupported')
                    except OSError:
                        skipped += 1
                        reasons.add('unavailable')
        except OSError:
            reasons.add('unavailable')
    totals = {name: dict(bytes=0, files=0) for name in CATEGORIES}
    seen = set()
    for name, path, info in sorted(observed, key=lambda row: (CATEGORIES.index(row[0]), str(row[1]))):
        identity = (info.st_dev, info.st_ino) if info.st_ino else ('path', str(path))
        if not info.st_ino and info.st_nlink > 1:
            reasons.add('identity_unknown')
        if identity in seen:
            aliases += 1
            continue
        seen.add(identity)
        totals[name]['bytes'] += info.st_size
        totals[name]['files'] += 1
        if time.monotonic() < deadline:
            try:
                after = path.stat()
                if (after.st_size, after.st_mtime_ns, after.st_ino) != (info.st_size, info.st_mtime_ns, info.st_ino):
                    reasons.add('source_changed')
            except OSError:
                reasons.add('source_changed')
        else:
            reasons.add('limited')
    for directory, modified in directories:
        if time.monotonic() >= deadline:
            reasons.add('limited')
            break
        try:
            if directory.stat().st_mtime_ns != modified:
                reasons.add('source_changed')
        except OSError:
            reasons.add('source_changed')
    external = []
    try:
        import export_history
        history = root / 'library/export-history.json'
        if history.is_symlink() or history.is_junction():
            raise ValueError('linked')
        if history.exists() and history.stat().st_size > 16 * 1024 * 1024:
            raise ValueError('limited')
        exports = export_history.load(history)['exports']
        registered = sorted({row['path'] for row in exports})
        for value in registered[:1000]:
            path = Path(value)
            if path.resolve().is_relative_to(root):
                continue
            # Probe only the registered location, never recursively enumerate it.
            try:
                exists = path.is_dir() and os.access(path, os.R_OK)
            except OSError:
                exists = False
            external.append(dict(path=value, exists=exists))
        if len(registered) > 1000:
            reasons.add('exports_limited')
    except (OSError, ValueError, TypeError, KeyError):
        reasons.add('exports_unavailable')
    locations = dict(archive='library', attachments='library/attachments', sources='sources', history='library/backups', other='.')
    return dict(categories=[dict(name=name, **totals[name], path=str(root / locations[name])) for name in CATEGORIES],
                bytes=sum(row['bytes'] for row in totals.values()), files=sum(row['files'] for row in totals.values()),
                complete=not reasons, reasons=sorted(reasons), skipped=skipped, aliases=aliases,
                measured_at=datetime.now(timezone.utc).isoformat(timespec='seconds'), external=external)

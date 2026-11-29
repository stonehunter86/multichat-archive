"""Bounded metadata-only discovery, independent of JSON content budgets."""
from itertools import islice
from pathlib import Path
import re
import stat
import time
import zipfile

MAX_ENTRIES = 10000
MAX_DEPTH = 24
MAX_SECONDS = 10
FORMAT = re.compile(
    r'(?:export_manifest|manifest|conversation_asset_file_names|index|conversations(?:-\d+)?|'
    r'projects(?:-\d+)?|memories(?:-\d+)?|shared_conversations|prod-grok-backend|MyActivity)\.json\Z|'
    r'(?:MyActivity|chat)\.html\Z'
)
SAFE_EXT = re.compile(r'\.[a-z0-9]{1,12}\Z')


def format_name(name):
    return name if len(name) <= 96 and FORMAT.fullmatch(name) else None


def safe_ext(name):
    if not name:
        return None
    suffix = Path(name).suffix.lower()
    return suffix if SAFE_EXT.fullmatch(suffix) else None


class InventoryLimit(Exception):
    pass


class Inventory:
    def __init__(self, scan):
        self.scan = scan
        self.deadline = time.monotonic() + MAX_SECONDS
        self.jobs = []
        self.coverage = []
        self.limited = False
        self.reasons = set()
        self.identities = {}

    def check(self):
        if time.monotonic() > self.deadline or len(self.coverage) >= MAX_ENTRIES:
            self.limited = True
            raise InventoryLimit()

    def add(self, parent, category, hint, *, size=None, name=None):
        self.check()
        ext = None if (category in ('directory', 'linked') or hint == 'excluded') else safe_ext(name or '')
        item = dict(entry=len(self.coverage) + 1, parent=parent, kind=category,
                    hint=hint, bytes=size, input=None, reference=None, ext=ext)
        self.scan.evidence.inventory.append(item)
        self.coverage.append(dict(entry=item['entry'], format_name=format_name(name or '') if hint != 'excluded' else None,
                                  content='excluded' if hint == 'excluded' else
                                  'not_applicable' if category == 'directory' else 'uninspected'))
        if name is not None and hint != 'excluded':
            self.scan.entry_names.append((self.scan.root_group, item, name))
        return item

    def queue(self, root, path, role, item, member=None):
        self.jobs.append((self.scan.root_group, root, path, role, item, member))

    def excluded(self, path):
        scan = self.scan
        return any(scan.private_name.fullmatch(part) or scan.private_file.fullmatch(part) for part in path)

    def archive(self, root, path, owner):
        scan = self.scan
        try:
            if path.is_symlink() or path.is_junction() or path.resolve() != path:
                self.reasons.add('linked')
                return
            before = path.stat()
            with zipfile.ZipFile(path) as archive:
                infos = archive.infolist()
                self.check()
                self.identities[str(path)] = (before.st_size, before.st_mtime_ns)
                discovery = any(scan.role(i.filename.replace('\\', '/').split('/')[-1]) == 'manifest' for i in infos)
                directories = {(): owner}
                # Sort the bounded prefix only; unvisited members remain explicitly unknown.
                for entry in infos:
                    self.check()
                    parts = entry.filename.replace('\\', '/').split('/')
                    if entry.is_dir():
                        parts = parts[:-1]
                    if (not parts or any(p in ('', '.', '..') or ':' in p or '\x00' in p for p in parts)
                            or entry.flag_bits & 1 or stat.S_ISLNK(entry.external_attr >> 16)):
                        scan.notes['unsupported_zip_member'] += 1
                        self.reasons.add('unsupported_member')
                        continue
                    if len(parts) > MAX_DEPTH + 1:
                        self.reasons.add('depth_limit')
                        continue
                    parent = owner
                    for depth in range(1, len(parts) if not entry.is_dir() else len(parts) + 1):
                        prefix = tuple(parts[:depth])
                        if prefix not in directories:
                            hint = 'excluded' if self.excluded(prefix) else prefix[-1] if prefix[-1] in scan.directory_hints else 'other'
                            directories[prefix] = self.add(parent, 'directory', hint)['entry']
                        parent = directories[prefix]
                    if entry.is_dir():
                        continue
                    excluded = self.excluded(parts)
                    role = None if excluded else scan.role(parts[-1], parts[:-1])
                    content_depth = len(parts) - 1 <= scan.discovery_depth
                    if not excluded and role is None and parts[-1].endswith('.json') and content_depth and (discovery or any(p in ('chat', 'chats', 'conversations') for p in parts[:-1])):
                        role = 'candidate'
                    item = self.add(parent, 'json' if parts[-1].endswith('.json') else 'other',
                                    'excluded' if excluded else role or 'unrecognized', size=entry.file_size, name=parts[-1])
                    if role and content_depth:
                        self.queue(root, path, role, item, entry)
                    elif not excluded:
                        scan.notes['unread_members'] += 1
                        scan.evidence.reasons.add('UNINSPECTED_ENTRIES')
                after = path.stat()
                if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                    self.reasons.add('source_changed')
        except (OSError, ValueError, zipfile.BadZipFile, RuntimeError, NotImplementedError):
            scan.notes['unreadable_zip_directory'] += 1
            self.reasons.add('unreadable')

    def root(self, folder):
        scan = self.scan
        root = Path(folder).absolute()
        if root.is_symlink() or root.is_junction() or root.resolve() != root:
            scan.notes['unavailable_root'] += 1
            self.reasons.add('unreadable')
            return
        if root.is_file() and root.suffix.lower() == '.json' and not self.excluded((root.name,)):
            info = root.stat()
            item = self.add(0, 'json', 'candidate', size=info.st_size, name=root.name)
            self.identities[str(root)] = (info.st_size, info.st_mtime_ns)
            self.queue(root, root, 'candidate', item)
            return
        if not root.is_dir():
            scan.notes['unavailable_root'] += 1
            self.reasons.add('unreadable')
            return
        owner = self.add(0, 'directory', 'root')['entry']
        pending = [(root, owner, 0)]
        while pending:
            self.check()
            current, parent, depth = pending.pop()
            try:
                if current.is_symlink() or current.is_junction() or current.resolve() != current:
                    self.reasons.add('linked')
                    continue
                paths = list(islice(current.iterdir(), MAX_ENTRIES - len(self.coverage) + 1))
                discovery = any(scan.role(p.name) == 'manifest' for p in paths)
                for path in sorted(paths):
                    self.check()
                    try:
                        info = path.lstat()
                        reparse = bool(getattr(info, 'st_file_attributes', 0) & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400))
                        if path.is_symlink() or path.is_junction() or reparse:
                            self.add(parent, 'linked', 'excluded')
                            scan.notes['linked_input'] += 1
                            self.reasons.add('linked')
                            continue
                        excluded = self.excluded((path.name,))
                        if stat.S_ISDIR(info.st_mode):
                            hint = 'excluded' if excluded else path.name if path.name in scan.directory_hints else 'other'
                            item = self.add(parent, 'directory', hint)
                            if not excluded:
                                if depth < MAX_DEPTH:
                                    pending.append((path, item['entry'], depth + 1))
                                else:
                                    self.reasons.add('depth_limit')
                            continue
                        role = None if excluded else scan.role(path.name, path.relative_to(root).parts[:-1])
                        if not stat.S_ISREG(info.st_mode):
                            self.add(parent, 'other', 'excluded')
                            self.reasons.add('unsupported_member')
                            continue
                        if role is None and not excluded and path.suffix.lower() == '.json' and depth <= scan.discovery_depth and (discovery or depth > 0):
                            role = 'candidate'
                        is_zip = path.suffix.lower() == '.zip' and not excluded
                        parts = path.relative_to(root).parts
                        if not excluded and parts[-1] == 'content' and 'prod-mc-asset-server' in parts[:-1] and len(parts) >= 2:
                            scan.asset_ids.add((scan.root_group, parts[-2]))
                        item = self.add(parent, 'zip' if is_zip else 'json' if path.suffix.lower() == '.json' else 'other',
                                        'excluded' if excluded else role or ('archive' if is_zip else 'unrecognized'),
                                        size=info.st_size, name=path.name)
                        self.identities[str(path)] = (info.st_size, info.st_mtime_ns)
                        if is_zip:
                            self.archive(root, path, item['entry'])
                        elif role and (depth <= scan.discovery_depth or
                                       (role == 'grok' and path.relative_to(root).as_posix() in scan.baseline.get(str(root), {}))):
                            self.queue(root, path, role, item)
                        elif not excluded:
                            scan.evidence.reasons.add('UNINSPECTED_ENTRIES')
                    except OSError:
                        self.add(parent, 'other', 'excluded')
                        self.reasons.add('unreadable')
            except OSError:
                scan.notes['unavailable_root'] += 1
                self.reasons.add('unreadable')

    def collect(self, roots):
        try:
            for number, root in enumerate(sorted(set(map(str, roots))), 1):
                self.scan.root_group = number
                self.root(root)
        except InventoryLimit:
            self.reasons.add('resource_limit')
        return self

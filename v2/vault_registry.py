# SPDX-FileCopyrightText: 2026 Hanbai Han
# SPDX-License-Identifier: GPL-3.0-or-later
"""External vault registration. Opening never writes to the selected vault.

Locks are advisory OS locks held by an open handle, outside the vault. Only
instances using this protocol participate; old EXEs and the CLI do not.
"""
import hashlib
import json
import os
from pathlib import Path
import threading
import time
import uuid

import core

DEFAULT_VAULT_NAME = 'Multichat Vault'


class VaultError(ValueError):
    def __init__(self, code, detail=''):
        self.code = code
        super().__init__(detail or code)


def config_home():
    override = os.environ.get('MCA_CONFIG_HOME')
    if override:
        return Path(override).expanduser().resolve()
    return Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'MultiChatArchive'


def canonical(path):
    if not isinstance(path, (str, os.PathLike)) or not str(path).strip():
        raise VaultError('vaultInvalid', 'A local vault folder is required')
    return Path(path).expanduser().resolve(strict=True)


def path_key(path):
    return os.path.normcase(str(path))


def _check_open_handle(data):
    """Reject a known Windows sharing conflict; idle legacy writers remain undetectable."""
    if os.name != 'nt':
        return
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    opening = kernel.CreateFileW
    opening.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    opening.restype = wintypes.HANDLE
    handle = opening(str(data), 0x80000000, 0, None, 3, 0x80, None)
    if handle == ctypes.c_void_p(-1).value:
        error = ctypes.get_last_error()
        if error in (32, 33):
            raise VaultError('vaultBusy', 'Archive file is open in another program; close it and retry')
        raise ctypes.WinError(error)
    closing = kernel.CloseHandle
    closing.argtypes = [wintypes.HANDLE]
    closing.restype = wintypes.BOOL
    closing(handle)


def validate(path):
    root = canonical(path)
    library = root / 'library'
    data = library / 'data.json'
    if not root.is_dir() or not library.is_dir() or not data.is_file():
        raise VaultError('vaultInvalid', 'Missing library/data.json; use Create for a new vault')
    # Root aliases are allowed, but data directories cannot escape the root.
    for relative in ('library', 'library/data.json', 'library/attachments', 'library/md', 'sources', '源文件', 'operations'):
        p = root / relative
        if p.is_symlink() or (p.exists() and p.resolve() != p):
            raise VaultError('vaultInvalid', 'Linked vault contents are not supported: ' + relative)
    _check_open_handle(data)
    core.load_library(data)  # Supported legacy arrays and schemas 1/2, no migration writes.
    return root


def display_name(name):
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 120 or any(ord(c) < 32 for c in name):
        raise VaultError('vaultInvalid', 'Enter a name of 1–120 characters')
    return name.strip()


def folder_name(name):
    name = display_name(name)
    if name in ('.', '..') or name.endswith(('.', ' ')) or any(c in name for c in '<>:"/\\|?*'):
        raise VaultError('vaultInvalid', 'Invalid folder name')
    if name.split('.')[0].upper() in {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10))}:
        raise VaultError('vaultInvalid', 'Reserved folder name')
    return name


def create(parent, name):
    name = folder_name(name)
    parent = canonical(parent)
    if not parent.is_dir():
        raise VaultError('vaultInvalid', 'Choose an existing parent folder')
    root = parent / name
    # Exclusive mkdir: even an existing empty directory is never adopted by Create.
    root.mkdir()
    try:
        sources = root / 'sources'
        sources.mkdir()
        for platform in core.SOURCE_LABEL_MD.values():
            (sources / platform).mkdir()
        (root / 'library').mkdir()
        core.save_library(core.Archive(), root / 'library/data.json')
    except Exception as exc:
        error = VaultError('vaultCreateFailed', str(exc))
        error.created_path = str(root)
        raise error from exc
    return validate(root)


class FileLock:
    def __init__(self, path):
        self.path = Path(path)
        self.handle = None

    def acquire(self, timeout=0):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        f = self.path.open('a+b')
        if f.seek(0, 2) == 0:
            f.write(b'\0'); f.flush()
        end = time.monotonic() + timeout
        while True:
            try:
                f.seek(0)
                if os.name == 'nt':
                    import msvcrt
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                self.handle = f
                return self
            except OSError:
                if time.monotonic() >= end:
                    f.close()
                    raise VaultError('vaultBusy', 'Vault or registration is in use by another instance') from None
                time.sleep(.025)

    def close(self):
        if self.handle is not None:
            self.handle.close()  # Kernel releases the lock, including after process termination.
            self.handle = None

    def __enter__(self):
        return self.acquire(5)

    def __exit__(self, *args):
        self.close()


class Registry:
    def __init__(self, home=None):
        self.home = Path(home) if home is not None else config_home()
        self.path = self.home / 'vaults.json'
        self.current = None
        self.lease = None
        self._guard = threading.RLock()

    def _transaction(self):
        return FileLock(self.home / 'locks/registry.lock')

    def _read(self):
        if not self.path.exists():
            return dict(version=1, current=None, vaults=[])
        try:
            raw = json.loads(self.path.read_text(encoding='utf-8'))
            if not isinstance(raw, dict) or type(raw.get('version')) is not int or raw['version'] != 1 or not isinstance(raw.get('vaults'), list) or 'current' not in raw:
                raise ValueError('Unsupported registration schema')
            ids, paths = set(), set()
            for row in raw['vaults']:
                if not isinstance(row, dict) or not isinstance(row.get('id'), str) or not row['id'] or row['id'] in ids:
                    raise ValueError('Invalid vault identity')
                display_name(row.get('name'))
                if not isinstance(row.get('path'), str) or not Path(row['path']).is_absolute():
                    raise ValueError('Invalid registered path')
                key = path_key(Path(row['path']))
                if key in paths:
                    raise ValueError('Duplicate registered path')
                ids.add(row['id']); paths.add(key)
            if raw.get('current') is not None and raw['current'] not in ids:
                raise ValueError('Invalid current vault')
            return raw
        except (ValueError, TypeError, KeyError) as exc:
            raise VaultError('vaultRegistryInvalid', str(exc)) from exc

    def _write(self, raw):
        data = json.dumps(raw, ensure_ascii=False, indent=2).encode('utf-8')
        if self.path.exists():
            core.atomic_write(self.home / 'vaults.previous.json', self.path.read_bytes())
        core.atomic_write(self.path, data)

    def snapshot(self):
        with self._guard, self._transaction():
            raw = self._read()
            import vault_moves
            vault_moves.reconcile(self, raw)
            return raw

    def _lease(self, root):
        stat = root.stat()
        identity = f'{stat.st_dev}:{stat.st_ino}' if stat.st_ino else path_key(root)
        digest = hashlib.sha256(identity.encode('utf-8')).hexdigest()
        return FileLock(self.home / 'locks' / (digest + '.lock')).acquire()

    def register_new(self, path, name):
        """Register a verified new vault without switching or writing to the current vault."""
        with self._guard, self._transaction():
            raw = self._read()
            root = validate(path)
            for old in raw['vaults']:
                previous = Path(old['path']).resolve()
                if root.is_relative_to(previous) or previous.is_relative_to(root):
                    raise VaultError('vaultInvalid', 'Nested or existing registered vault')
            row = dict(id=uuid.uuid4().hex, name=display_name(name), path=str(root), name_customized=True)
            raw['vaults'].append(row)
            self._write(raw)
            return row

    def activate(self, path, name=None):
        with self._guard, self._transaction():
            raw = self._read()
            import vault_moves
            vault_moves.reconcile(self, raw)
            root = validate(path)
            vault_moves.guard_path(self, root)
            if self.current is not None:
                current_path = Path(self.current['path'])
                if path_key(root) == path_key(current_path) or (current_path.exists() and current_path.samefile(root)):
                    return dict(self.current)
            lease = self._lease(root)
            try:
                def same(row):
                    old = Path(row['path'])
                    return path_key(old.resolve()) == path_key(root) or (old.exists() and old.samefile(root))
                row = next((r for r in raw['vaults'] if same(r)), None)
                if row is None:
                    automatic = DEFAULT_VAULT_NAME if root.name == '测试库' or root.name.casefold() == DEFAULT_VAULT_NAME.casefold() else root.name
                    row = dict(id=uuid.uuid4().hex, name=display_name(name or automatic), path=str(root),
                               name_customized=name is not None)
                    raw['vaults'].append(row)
                elif (row['name'] in {'测试库', 'multichat vault'} and not row.get('name_customized')
                      and (root.name == '测试库' or root.name.casefold() == DEFAULT_VAULT_NAME.casefold())):
                    # Compatibility for the previous package's folder-derived default.
                    # A subsequent explicit rename, even back to 测试库, must persist.
                    row['name'] = DEFAULT_VAULT_NAME
                raw['current'] = row['id']
                self._write(raw)
                previous_lease = self.lease
                self.current, self.lease = dict(row), lease
                if previous_lease is not None:
                    previous_lease.close()
                return dict(row)
            except Exception:
                lease.close()
                raise

    def resume(self, legacy_config=None, legacy_vault=None):
        # A present-but-invalid shared registration never falls back to old packages.
        with self._guard, self._transaction():
            exists = self.path.exists()
            raw = self._read()
            import vault_moves
            vault_moves.reconcile(self, raw)
        if exists:
            row = next((r for r in raw['vaults'] if r['id'] == raw['current']), None)
            return self.activate(row['path']) if row else None
        if legacy_config is not None and Path(legacy_config).exists():
            try:
                legacy = json.loads(Path(legacy_config).read_text(encoding='utf-8'))
                path = legacy['vault_path']
                if not isinstance(path, str) or not Path(path).is_absolute():
                    raise ValueError('Invalid legacy vault path')
            except (ValueError, TypeError, KeyError) as exc:
                raise VaultError('vaultLegacyInvalid', str(exc)) from exc
            return self.activate(path)
        if legacy_vault is not None and Path(legacy_vault).exists():
            return self.activate(legacy_vault)
        return None

    def manage(self, action, vault_id, value=None):
        with self._guard, self._transaction():
            import vault_moves
            raw = self._read();vault_moves.reconcile(self, raw)
            row = next((r for r in raw['vaults'] if r['id'] == vault_id), None)
            if row is None:raise VaultError('vaultInvalid')
            if action == 'move':return vault_moves.move(self, vault_id, value)
            own = self.current is not None and self.current['id'] == vault_id
            path = Path(row['path'])
            lease = self._lease(canonical(path)) if not own and path.is_dir() else None
            try:
                if action == 'rename':
                    row['name'] = display_name(value)
                    row['name_customized'] = True
                elif action == 'remove':
                    raw['vaults'] = [r for r in raw['vaults'] if r['id'] != vault_id]
                    if own or raw['current'] == vault_id:raw['current'] = None
                else:raise VaultError('vaultInvalid')
                self._write(raw)
                if own:
                    if action == 'remove':self.close()
                    else:self.current = dict(row)
                return dict(vault=dict(row),was_current=own)
            finally:
                if lease is not None:lease.close()

    def initialize_settings(self, legacy):
        target = self.home / 'settings.json'
        with self._guard, self._transaction():
            if target.exists() or legacy is None or not Path(legacy).is_file():
                return
            data = Path(legacy).read_bytes()
            try:
                if not isinstance(json.loads(data.decode('utf-8')), dict):
                    raise ValueError('Invalid legacy settings')
            except (ValueError, UnicodeError) as exc:
                raise VaultError('vaultLegacyInvalid', str(exc)) from exc
            core.atomic_write(target, data)

    def recover(self):
        """Explicit UI confirmation only; preserve the damaged bytes before reset."""
        with self._guard, self._transaction():
            if self.current is not None:
                raise VaultError('vaultBusy')
            try:
                self._read()
            except VaultError as exc:
                if exc.code != 'vaultRegistryInvalid':
                    raise
                backup = self.home / ('vaults.damaged-' + uuid.uuid4().hex + '.json')
                core.atomic_write(backup, self.path.read_bytes())
                core.atomic_write(self.path, b'{"version":1,"current":null,"vaults":[]}')
                return str(backup)
            raise VaultError('vaultInvalid', 'Registration does not require recovery')

    def close(self):
        with self._guard:
            if self.lease is not None:
                self.lease.close()
            self.current = self.lease = None


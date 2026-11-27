"""User-triggered Claude export downloads. No network on discovery or import.

The UI owns the manual/automatic choice. An attempted one-use URL is never
automatically requested again, even after restarting the application.
"""
import hashlib
import json
import os
import shutil
import tempfile
import threading
import zipfile
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

import core


class DownloadError(ValueError):
    """Only a fixed, non-secret error code may cross the UI bridge."""


def _safe_url(url, automatic=False):
    if not isinstance(url, str) or any(ord(c) <= 32 for c in url):
        raise DownloadError('invalidUrl')
    try:
        parts = urlsplit(url)
        if (parts.scheme != 'https' or not parts.hostname or parts.username or
                parts.password or parts.fragment or parts.port not in (None, 443)):
            raise DownloadError('invalidUrl')
    except ValueError:
        raise DownloadError('invalidUrl') from None
    host = parts.hostname.lower()
    # Actual manifest uses claude.ai. Restrict redirect destinations as well.
    allowed = (host == 'claude.ai' or host.endswith('.claude.ai') or
               host == 'anthropic.com' or host.endswith('.anthropic.com') or
               host.endswith('.amazonaws.com') or host.endswith('.cloudfront.net'))
    if automatic and not allowed:
        raise DownloadError('unsupportedHost')
    return url


class _ExportRedirects(HTTPRedirectHandler):
    def __init__(self, initial):
        self.seen = {initial}

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _safe_url(newurl, automatic=True)
        if newurl in self.seen or len(self.seen) >= 4:
            raise DownloadError('redirectBlocked')
        self.seen.add(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open_export_url(url):
    _safe_url(url, automatic=True)
    opener = build_opener(_ExportRedirects(url))
    return opener.open(Request(url, headers={'User-Agent': 'MultiChatArchive',
                                             'Accept': 'application/zip'}), timeout=30)


def _zip_ok(path):
    try:
        with zipfile.ZipFile(path) as z:
            return z.testzip() is None
    except (OSError, ValueError, RuntimeError, NotImplementedError, zipfile.BadZipFile):
        return False


class DownloadBatch:
    def __init__(self, manifest, state_dir=None):
        self.manifest = Path(manifest).resolve()
        self._manifest_bytes = self.manifest.read_bytes()
        doc = core._read_json(self._manifest_bytes, self.manifest.name)
        if not isinstance(doc, dict) or 'data_files' not in doc:
            raise DownloadError('notDownloadManifest')
        # Reuse the strict local import validator; URL values are deliberately separate.
        names = core._manifest_files(self.manifest)
        by_name = {item.get('filename'): item for item in doc['data_files'] if isinstance(item, dict)}
        if set(names) != set(by_name) or any(not n.endswith('.zip') for n in names):
            raise DownloadError('invalidManifest')
        self.items = [{'name': n, 'url': by_name[n].get('export_url', '')} for n in names]
        self.created_at = doc.get('created_at') if isinstance(doc.get('created_at'), str) else ''
        self.target = self.manifest.parent
        # Formatting/date changes must not make the same set of one-use links reusable.
        identity_data = sorted((i['name'], i['url']) for i in self.items)
        self.identity = hashlib.sha256(json.dumps(identity_data, sort_keys=True).encode('utf-8')).hexdigest()
        self._state_dir = Path(state_dir).resolve() if state_dir is not None else None
        self._lock = threading.RLock()
        self.running = False
        self.failed = ''
        self.current = ''
        self.bytes_received = 0
        self._cancel = threading.Event()
        self._cache = {}
        self._blocked = False

    def _path(self, name):
        path = self.target / name
        if path.is_symlink() or path.resolve().parent != self.target.resolve():
            raise DownloadError('pathBlocked')
        return path

    def _journal(self):
        name = '.multichat-download-' + self.identity[:16] + '.json'
        if self._state_dir is None:
            return self._path(name)
        path = self._state_dir / name
        if path.is_symlink() or path.resolve().parent != self._state_dir:
            raise DownloadError('pathBlocked')
        return path

    def _attempts(self):
        path = self._journal()
        if not path.exists():
            return set()
        try:
            doc = json.loads(path.read_text(encoding='utf-8'))
            attempted = doc['attempted']
            if (doc['batch_sha256'] != self.identity or not isinstance(attempted, list)
                    or any(n not in {i['name'] for i in self.items} for n in attempted)):
                raise ValueError()
            return set(attempted)
        except (OSError, ValueError, KeyError, TypeError):
            raise DownloadError('stateInvalid') from None

    def _record_attempt(self, name):
        attempted = self._attempts() | {name}
        # Write before the GET; after a crash, uncertainty must never trigger another GET.
        data = {'batch_sha256': self.identity, 'attempted': sorted(attempted)}
        tmp = None
        try:
            self._journal().parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=self._journal().parent,
                                             prefix='.mca-state-', delete=False) as f:
                tmp = Path(f.name)
                json.dump(data, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self._journal())
        finally:
            if tmp is not None and tmp.exists():
                tmp.unlink()

    def _status(self, item, attempted):
        path = self._path(item['name'])
        if path.exists():
            if not path.is_file():
                return 'invalid'
            stat = path.stat()
            key = (str(path), stat.st_mtime_ns, stat.st_size)
            if key not in self._cache:
                self._cache[key] = _zip_ok(path)
            return 'ready' if self._cache[key] else 'invalid'
        if item['name'] in attempted:
            return 'attempted'
        if self._path(item['name'] + '.part').exists():
            return 'partial'
        return 'missing'

    def view(self, include_urls=True):
        with self._lock:
            error = self.failed
            try:
                attempted = self._attempts()
            except DownloadError as e:
                attempted = {i['name'] for i in self.items}
                error = str(e)
            rows = []
            for item in self.items:
                state = self._status(item, attempted)
                row = {'name': item['name'], 'state': state}
                if include_urls:
                    try:
                        row['url'] = _safe_url(item['url'])
                    except DownloadError:
                        row['url'] = ''
                rows.append(row)
            return {'manifest': self.manifest.name, 'created_at': self.created_at,
                    'folder': str(self.target), 'files': rows,
                    'complete': all(i['state'] == 'ready' for i in rows),
                    'running': self.running, 'current': self.current,
                    'bytes_received': self.bytes_received, 'error': error}

    def refresh(self):
        with self._lock:
            if self.running:
                raise DownloadError('busy')
            self.check_manifest()
            self._cache.clear()
            if self.view(False)['complete']:
                self.failed = ''
            return self.view()

    def choose_target(self, chosen):
        with self._lock:
            if self.running or self._blocked:
                raise DownloadError('busy')
            target = Path(chosen).resolve()
            if not target.is_dir():
                raise DownloadError('invalidFolder')
            # A new target is a new batch folder: keep all original source files untouched.
            destination = target / self.manifest.name
            if destination.is_symlink():
                raise DownloadError('pathBlocked')
            if destination.exists():
                if not destination.is_file() or destination.read_bytes() != self._manifest_bytes:
                    raise DownloadError('manifestConflict')
            else:
                with destination.open('xb') as f:
                    f.write(self._manifest_bytes)
            for item in self.items:
                source = self._path(item['name'])
                dest = target / item['name']
                if dest.is_symlink() or dest.resolve().parent != target:
                    raise DownloadError('pathBlocked')
                if source != dest and source.is_file() and _zip_ok(source) and not dest.exists():
                    with source.open('rb') as src, dest.open('xb') as dst:
                        shutil.copyfileobj(src, dst)
            self.target = target
            self._cache.clear()
            return self.view()

    def start(self):
        with self._lock:
            if self.running:
                raise DownloadError('busy')
            self.check_manifest()
            view = self.view()
            if view['complete']:
                return False
            # Do not request any URLs if any unresolved file may already have consumed one.
            if self._blocked or view['error'] or any(i['state'] in ('attempted', 'partial', 'invalid') for i in view['files']):
                raise DownloadError('manualRequired')
            for item in self.items:
                if next(i for i in view['files'] if i['name'] == item['name'])['state'] != 'ready':
                    _safe_url(item['url'], automatic=True)
            urls = [i['url'] for i in self.items]
            if len(set(urls)) != len(urls):
                raise DownloadError('invalidManifest')
            self.running = True
            self.failed = ''
            self._cancel.clear()
            return True

    def check_manifest(self):
        path = self._path(self.manifest.name)
        if not path.is_file() or path.read_bytes() != self._manifest_bytes:
            raise DownloadError('manifestChanged')
        return path

    def cancel(self):
        self._cancel.set()

    def run(self):
        """One serial worker; no retries, parallel connections, or online preflight."""
        try:
            for item in self.items:
                with self._lock:
                    if self._cancel.is_set():
                        raise DownloadError('cancelled')
                    if self._status(item, self._attempts()) == 'ready':
                        continue
                    if self._status(item, self._attempts()) != 'missing':
                        raise DownloadError('manualRequired')
                    final = self._path(item['name'])
                    part = self._path(item['name'] + '.part')
                    # Open/save failures occur before consuming the URL.
                    stream = part.open('xb')
                    try:
                        self._record_attempt(item['name'])
                    except Exception:
                        stream.close()
                        part.unlink()
                        raise
                    self.current = item['name']
                    self.bytes_received = 0
                try:
                    with stream, _open_export_url(item['url']) as response:
                        if getattr(response, 'status', 200) != 200:
                            raise DownloadError('requestFailed')
                        expected = response.headers.get('Content-Length')
                        expected = int(expected) if expected is not None else None
                        count = 0
                        while True:
                            if self._cancel.is_set():
                                raise DownloadError('cancelled')
                            chunk = response.read(256 * 1024)
                            if not chunk:
                                break
                            stream.write(chunk)
                            count += len(chunk)
                            with self._lock:
                                self.bytes_received = count
                        stream.flush()
                        os.fsync(stream.fileno())
                    if expected is not None and count != expected:
                        raise DownloadError('incompleteResponse')
                    if not _zip_ok(part):
                        raise DownloadError('invalidZip')
                    # Atomic publication without replacing an existing user file.
                    if os.name == 'nt':
                        # Windows rename refuses an existing destination, including on exFAT.
                        os.rename(part, final)
                    else:
                        os.link(part, final)
                        part.unlink()
                except DownloadError:
                    raise
                except Exception:
                    # urllib errors often include a signed URL. Never expose their text.
                    raise DownloadError('requestFailed') from None
            with self._lock:
                self.current = ''
        except DownloadError as e:
            with self._lock:
                self.failed = str(e)
                self._blocked = True
        except Exception:
            with self._lock:
                self.failed = 'saveFailed'
                self._blocked = True
        finally:
            with self._lock:
                self.running = False


def find_batches(folders, state_dir=None):
    """Discover only real download manifests. Complete single batches need no dialog."""
    batches = []
    needs_choice = False
    for folder in folders:
        manifests = core._manifest_paths(folder)
        for manifest in manifests:
            doc = core._read_json(manifest.read_bytes(), manifest.name)
            if isinstance(doc, dict) and 'data_files' in doc:
                batch = DownloadBatch(manifest, state_dir)
                batches.append(batch)
                needs_choice |= not batch.view(False)['complete'] or len(manifests) > 1
    return batches if needs_choice else []

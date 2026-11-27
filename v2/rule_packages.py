"""Offline signed rule packages, atomic mapping commits and import leases.

Production trust is compiled into the program. No package, environment variable
or configuration file can add keys. Tests inject trust into isolated Store objects.
"""
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from types import MappingProxyType
import zipfile
import zlib

import core
import import_rules
import vault_registry

DOMAIN = b'MultiChatArchive.RulePackage.v1\n'
PROVIDERS = tuple(import_rules.PROFILES)
LIMITS = {'manifest.json': 64*1024, 'signature.json': 4*1024,
          'rules.json': 256*1024, 'fixtures.json': 4*1024*1024}
MAX_ARCHIVE = 4*1024*1024
MAX_EXPANDED = 8*1024*1024
HASH = re.compile(r'[0-9a-f]{64}\Z')
LABEL = re.compile(r'[a-z0-9][a-z0-9.-]{0,63}\Z')
SEMVER = re.compile(r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\Z')


class PackageError(core.BackupValidationError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


class _HeldGate:
    def __init__(self, lock):
        self.lock = lock

    def close(self):
        self.lock.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


@dataclass(frozen=True)
class TrustKey:
    public_key: bytes
    providers: frozenset
    revoked: bool = False


# Owner-supplied release keys will be added only by an explicit EXE release.
TRUSTED_KEYS = MappingProxyType({})


def _check(ok, code='RULE_PACKAGE_INVALID'):
    if not ok:
        raise PackageError(code)


def _object(value, fields):
    _check(type(value) is dict and set(value) == set(fields.split()))


def _label(value):
    _check(type(value) is str and LABEL.fullmatch(value) is not None)


def _digest(value):
    _check(type(value) is str and HASH.fullmatch(value) is not None)


def _version(value):
    _check(type(value) is str and len(value) <= 64 and SEMVER.fullmatch(value) is not None)
    return tuple(map(int, value.split('.')))


def _load(data, maximum):
    try:
        return import_rules.strict_json(data, max_bytes=maximum)
    except import_rules.RuleValidationError:
        raise PackageError('RULE_PACKAGE_INVALID') from None


def _read_limited(path, maximum):
    with Path(path).open('rb') as stream:
        data=stream.read(maximum+1)
    _check(len(data)<=maximum,'RULE_RESOURCE_LIMIT')
    return data


def archive_members(data):
    _check(type(data) is bytes and len(data) <= MAX_ARCHIVE, 'RULE_RESOURCE_LIMIT')
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            infos = archive.infolist()
            _check(len(infos) == 4 and {i.filename for i in infos} == set(LIMITS))
            result = {}; total = 0
            for info in infos:
                mode = (info.external_attr >> 16) & 0xF000
                _check(info.filename == info.orig_filename and not info.is_dir() and not info.flag_bits & 1 and mode in (0, stat.S_IFREG)
                       and not info.external_attr & 0x10
                       and info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED))
                limit = LIMITS[info.filename]
                _check(0 <= info.file_size <= limit, 'RULE_RESOURCE_LIMIT')
                chunks = []; size = 0
                with archive.open(info) as member:
                    while True:
                        block = member.read(min(65536, limit-size+1))
                        if not block:
                            break
                        size += len(block); total += len(block)
                        _check(size <= limit and total <= MAX_EXPANDED, 'RULE_RESOURCE_LIMIT')
                        chunks.append(block)
                _check(size == info.file_size)
                result[info.filename] = b''.join(chunks)
            return result
    except PackageError:
        raise
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError, zlib.error, ValueError):
        raise PackageError('RULE_ZIP_INVALID') from None


@dataclass(frozen=True)
class Package:
    archive: bytes
    digest: str
    provider: str
    package_id: str
    version: str
    key_id: str
    rules: bytes
    fixtures: bytes


def verify(data, trust=None):
    """Verify exact signed manifest bytes, then contents, capabilities and data."""
    import import_engine
    trust = TRUSTED_KEYS if trust is None else trust
    members = archive_members(data)
    manifest = _load(members['manifest.json'], LIMITS['manifest.json'])
    signature = _load(members['signature.json'], LIMITS['signature.json'])
    _object(manifest, 'package_format package_id provider package_version engine_min engine_max_exclusive required_capabilities files')
    _check(type(manifest['package_format']) is int and manifest['package_format'] == 1)
    _label(manifest['package_id']); _version(manifest['package_version'])
    provider = manifest['provider']
    _check(type(provider) is str and provider in PROVIDERS)
    low, high = _version(manifest['engine_min']), _version(manifest['engine_max_exclusive'])
    _check(low < high)
    _object(signature, 'signature_format algorithm key_id manifest_sha256 signature_base64')
    _check(type(signature['signature_format']) is int and signature['signature_format'] == 1
           and signature['algorithm'] == 'ed25519')
    _label(signature['key_id']); _digest(signature['manifest_sha256'])
    key = trust.get(signature['key_id'])
    _check(key is not None and not key.revoked and provider in key.providers, 'RULE_UNTRUSTED_KEY')
    _check(type(key.public_key) is bytes and len(key.public_key) == 32, 'RULE_UNTRUSTED_KEY')
    _check(hashlib.sha256(members['manifest.json']).hexdigest() == signature['manifest_sha256'], 'RULE_SIGNATURE_INVALID')
    try:
        _check(type(signature['signature_base64']) is str)
        raw_signature = base64.b64decode(signature['signature_base64'], validate=True)
        _check(len(raw_signature) == 64, 'RULE_SIGNATURE_INVALID')
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        try:
            Ed25519PublicKey.from_public_bytes(key.public_key).verify(raw_signature, DOMAIN+members['manifest.json'])
        except InvalidSignature:
            raise PackageError('RULE_SIGNATURE_INVALID') from None
    except (ValueError, TypeError):
        raise PackageError('RULE_SIGNATURE_INVALID') from None
    except ImportError:
        raise PackageError('RULE_CRYPTO_UNAVAILABLE') from None
    _check(low <= _version(import_engine.ENGINE_VERSION) < high, 'RULE_ENGINE_UPDATE_REQUIRED')
    caps = manifest['required_capabilities']
    _check(type(caps) is list and len(caps) <= 16 and all(type(c) is str for c in caps))
    _check(len(set(caps)) == len(caps) and import_rules.PROFILES[provider] in caps)
    _check(set(caps) <= import_engine.CAPABILITIES, 'RULE_ENGINE_UPDATE_REQUIRED')
    rows = manifest['files']
    _check(type(rows) is list and len(rows) == 2)
    paths = set()
    for row in rows:
        _object(row, 'path role size sha256')
        _check(type(row['path']) is str and row['path'] in ('rules.json', 'fixtures.json') and row['path'] not in paths)
        paths.add(row['path']); _digest(row['sha256'])
        content = members[row['path']]
        _check(row['role'] == ('rules' if row['path'] == 'rules.json' else 'fixtures')
               and type(row['size']) is int and row['size'] == len(content)
               and hashlib.sha256(content).hexdigest() == row['sha256'], 'RULE_CONTENT_CHANGED')
    try:
        rule = import_rules.compile_rule(members['rules.json'])
    except import_rules.RuleValidationError:
        raise PackageError('RULE_DATA_INVALID') from None
    _check(rule['provider'] == provider)
    fixtures = _load(members['fixtures.json'], LIMITS['fixtures.json'])
    validate_fixtures(fixtures, provider)
    return Package(data, hashlib.sha256(data).hexdigest(), provider, manifest['package_id'],
                   manifest['package_version'], signature['key_id'], members['rules.json'], members['fixtures.json'])


def validate_fixtures(doc, provider):
    _object(doc, 'fixture_format cases')
    _check(type(doc['fixture_format']) is int and doc['fixture_format'] == 1)
    _check(type(doc['cases']) is list and 0 < len(doc['cases']) <= 32)
    seen = set()
    for row in doc['cases']:
        _object(row, 'case_id operation input expect')
        _label(row['case_id']); _check(row['case_id'] not in seen); seen.add(row['case_id'])
        _check(row['operation'] in ('clean_message', 'normalize_conversation'))
        _check(row['operation'] != 'clean_message' or provider == 'claude')
        _check(type(row['input']) is dict and len(import_rules.canonical(row['input'])) <= 65536)
        expect = row['expect']; _object(expect, 'status metadata unknown normalized')
        _check(expect['status'] in ('accepted', 'rejected'))
        _check(all(type(expect[k]) is int and expect[k] >= 0 for k in ('metadata', 'unknown')))
        _check((expect['status'] == 'accepted' and type(expect['normalized']) is dict and expect['unknown'] == 0)
               or (expect['status'] == 'rejected' and expect['normalized'] is None))


def run_selftests(snapshot, package, scratch):
    """Fixed worker; untrusted fixtures never provide code and have a hard timeout."""
    import import_engine
    scratch.mkdir(parents=True, exist_ok=True)
    request = dict(documents=[json.loads(d) for d in snapshot.documents], provider=package.provider,
                   fixtures=json.loads(package.fixtures))
    with tempfile.TemporaryDirectory(prefix='rule-check-', dir=scratch) as temp:
        path = Path(temp)/'request.json'
        path.write_bytes(import_rules.canonical(request))
        if getattr(sys, 'frozen', False):
            command = [sys.executable, '--rule-selftest', str(path)]
        else:
            command = [sys.executable, '-X', 'utf8', '-B', str(Path(__file__).with_name('rule_selftest.py')), str(path)]
        env = dict(os.environ, MCA_CONFIG_HOME=str(Path(temp)/'config'), TEMP=temp, TMP=temp,
                   PYTHONDONTWRITEBYTECODE='1')
        try:
            result = subprocess.run(command, env=env, cwd=temp, capture_output=True, timeout=12,
                                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except subprocess.TimeoutExpired:
            raise PackageError('RULE_SELFTEST_LIMIT') from None
        verdict=path.with_suffix('.result')
        _check(result.returncode == 0 and verdict.is_file()
               and _read_limited(verdict,64)==b'RULE_SELFTEST_OK', 'RULE_SELFTEST_FAILED')


def _empty_mapping():
    return {p: None for p in PROVIDERS}


@dataclass(frozen=True)
class Preview:
    package: Package
    expected_mapping: tuple
    snapshot_digest: str
    change: str
    previous_version: str

    def describe(self):
        p = self.package
        return dict(provider=p.provider, package_id=p.package_id, version=p.version,
                    digest=p.digest, key_id=p.key_id, previous_version=self.previous_version,
                    change=self.change, engine_version=__import__('import_engine').ENGINE_VERSION)


class Store:
    def __init__(self, home=None, *, trust=None):
        self.home = Path(home) if home is not None else vault_registry.config_home()/'compatibility'
        self.trust = TRUSTED_KEYS if trust is None else MappingProxyType(dict(trust))

    def _safe(self, path):
        path = Path(path)
        _check(path.is_relative_to(self.home), 'RULE_STORE_INVALID')
        for item in (path, *path.parents):
            if item == self.home.parent:
                break
            _check(not item.is_symlink() and not item.is_junction(), 'RULE_STORE_INVALID')
        return path

    def _gate(self):
        self._safe(self.home)
        try:
            return _HeldGate(vault_registry.FileLock(self.home/'active.lock').acquire())
        except vault_registry.VaultError:
            raise PackageError('RULE_BUSY') from None

    def _mapping(self, value):
        _check(type(value) is dict and set(value) in (set(PROVIDERS),set(PROVIDERS)-{'gemini'}),'RULE_STORE_INVALID')
        for digest in value.values():
            if digest is not None:
                _digest(digest)
        return dict(value,gemini=value.get('gemini'))

    def _pointer(self, path):
        raw = _read_limited(self._safe(path),64*1024)
        doc = _load(raw, 64*1024)
        _object(doc, 'mapping_format active previous')
        _check(type(doc['mapping_format']) is int and doc['mapping_format'] in (1,2), 'RULE_STORE_INVALID')
        if doc['mapping_format']==2:
            _check(set(doc['active'])==set(PROVIDERS) and set(doc['previous'])==set(PROVIDERS),'RULE_STORE_INVALID')
        doc['active']=self._mapping(doc['active']); doc['previous']=self._mapping(doc['previous'])
        return doc

    def _package(self, digest, provider):
        path = self._safe(self.home/'packages'/(digest+'.zip'))
        _check(path.stat().st_size <= MAX_ARCHIVE, 'RULE_RESOURCE_LIMIT')
        data = _read_limited(path,MAX_ARCHIVE)
        _check(hashlib.sha256(data).hexdigest() == digest, 'RULE_CONTENT_CHANGED')
        package = verify(data, self.trust)
        _check(package.provider == provider, 'RULE_STORE_INVALID')
        return package

    def _snapshot(self, mapping, notices=()):
        import import_engine
        base = import_engine.builtin_snapshot()
        documents = list(base.documents); origins = list(base.identities())
        for i, provider in enumerate(PROVIDERS):
            if mapping[provider] is None:
                continue
            package = self._package(mapping[provider], provider)
            documents[i] = package.rules
            origins[i] = (provider, 'signed', package.package_id, package.version, package.digest, package.key_id)
        return import_engine.Snapshot(base.engine_version, base.engine_digest, tuple(documents), tuple(origins), tuple(notices))

    def _state(self):
        """Read an entire immutable map. Recovery is visible and makes no writes."""
        path = self.home/'active.json'
        if not path.exists():
            backup=self.home/'active.previous.json'
            if not backup.exists():
                return _empty_mapping(), _empty_mapping(), ()
            try:
                previous=self._pointer(backup);self._snapshot(previous['active'])
                return previous['active'],previous['previous'],('RULE_FELL_BACK_BACKUP',)
            except (OSError,ValueError):
                return _empty_mapping(),_empty_mapping(),('RULE_FELL_BACK_BUILTIN',)
        try:
            pointer = self._pointer(path)
        except (OSError, ValueError):
            pointer = None
        if pointer is not None:
            try:
                self._snapshot(pointer['active'])
                return pointer['active'], pointer['previous'], ()
            except (OSError, ValueError):
                try:
                    self._snapshot(pointer['previous'])
                    return pointer['previous'], _empty_mapping(), ('RULE_FELL_BACK_PREVIOUS',)
                except (OSError, ValueError):
                    pass
        try:
            backup = self._pointer(self.home/'active.previous.json')
            self._snapshot(backup['active'])
            return backup['active'], backup['previous'], ('RULE_FELL_BACK_BACKUP',)
        except (OSError, ValueError):
            return _empty_mapping(), _empty_mapping(), ('RULE_FELL_BACK_BUILTIN',)

    def snapshot(self):
        mapping, _, notices = self._state()
        return self._snapshot(mapping, notices)

    def status(self):
        snapshot = self.snapshot()
        return dict(external_signing_ready=bool(self.trust), **snapshot.describe())

    def begin_import(self):
        gate = self._gate()
        try:
            return ImportLease(self, gate, self.snapshot())
        except BaseException:
            gate.close(); raise

    def preview(self, archive):
        _check(bool(self.trust), 'RULE_SIGNING_NOT_READY')
        if isinstance(archive, (str, os.PathLike)):
            path = Path(archive)
            _check(path.stat().st_size <= MAX_ARCHIVE, 'RULE_RESOURCE_LIMIT')
            archive = _read_limited(path,MAX_ARCHIVE)
        package = verify(archive, self.trust)
        with self._gate():
            self._check_version(package)
            mapping, _, _ = self._state()
            current = self._snapshot(mapping)
            old = current.identities()[PROVIDERS.index(package.provider)]
            same = mapping[package.provider] == package.digest
            if old[1] == 'signed' and old[3] == package.version and not same:
                raise PackageError('RULE_VERSION_CONFLICT')
            change = ('unchanged' if same else 'downgrade' if old[1] == 'signed' and
                      _version(package.version) < _version(old[3]) else 'install')
            candidate = dict(mapping); candidate[package.provider] = package.digest
            # Do not write a candidate to packages merely to preview it.
            import import_engine
            docs = list(current.documents); origins = list(current.identities())
            index = PROVIDERS.index(package.provider); docs[index] = package.rules
            origins[index] = (package.provider, 'signed', package.package_id, package.version, package.digest, package.key_id)
            proposed = import_engine.Snapshot(current.engine_version, current.engine_digest, tuple(docs), tuple(origins))
            run_selftests(proposed, package, self._safe(self.home/'scratch'))
            return Preview(package, tuple(mapping.items()), current.digest, change, old[3])

    def _commit(self, mapping, old):
        payload = import_rules.canonical(dict(mapping_format=2, active=mapping, previous=old))
        # The backup is a whole previous committed map, never a partial provider set.
        backup = import_rules.canonical(dict(mapping_format=2, active=old, previous=_empty_mapping()))
        core.atomic_write(self._safe(self.home/'active.previous.json'), backup)
        core.atomic_write(self._safe(self.home/'active.json'), payload)

    def _versions(self):
        path=self._safe(self.home/'versions.json')
        if not path.exists():
            return {}
        doc=_load(_read_limited(path,1024*1024),1024*1024)
        _object(doc,'ledger_format releases')
        _check(type(doc['ledger_format']) is int and doc['ledger_format']==1
               and type(doc['releases']) is list and len(doc['releases'])<=4096,'RULE_STORE_INVALID')
        rows={}
        for row in doc['releases']:
            _object(row,'provider version digest')
            _check(type(row['provider']) is str and row['provider'] in PROVIDERS)
            _version(row['version']);_digest(row['digest'])
            key=(row['provider'],row['version']);_check(key not in rows,'RULE_STORE_INVALID')
            rows[key]=row['digest']
        return rows

    def _check_version(self, package):
        versions=self._versions(); key=(package.provider,package.version)
        _check(key not in versions or versions[key]==package.digest,'RULE_VERSION_CONFLICT')
        return versions

    def install(self, preview, *, confirmed=False, recovery=False):
        _check(type(preview) is Preview and confirmed is True, 'RULE_CONFIRMATION_REQUIRED')
        _check(preview.change != 'downgrade' or recovery is True, 'RULE_DOWNGRADE_REQUIRES_RECOVERY')
        package = verify(preview.package.archive, self.trust)
        with self._gate():
            mapping, _, _ = self._state(); current = self._snapshot(mapping)
            _check(tuple(mapping.items()) == preview.expected_mapping and current.digest == preview.snapshot_digest, 'RULE_PREVIEW_EXPIRED')
            old=current.identities()[PROVIDERS.index(package.provider)]
            same=mapping[package.provider]==package.digest
            _check(not (old[1]=='signed' and old[3]==package.version and not same),'RULE_VERSION_CONFLICT')
            downgrade=old[1]=='signed' and _version(package.version)<_version(old[3])
            _check(not downgrade or recovery is True,'RULE_DOWNGRADE_REQUIRES_RECOVERY')
            versions=self._check_version(package)
            if same:
                return dict(changed=False, snapshot=current.describe())
            # Re-run against the current engine; a Preview is not an authorization token.
            import import_engine
            docs = list(current.documents); origins = list(current.identities()); index = PROVIDERS.index(package.provider)
            docs[index] = package.rules
            origins[index] = (package.provider, 'signed', package.package_id, package.version, package.digest, package.key_id)
            proposed = import_engine.Snapshot(current.engine_version, current.engine_digest, tuple(docs), tuple(origins))
            run_selftests(proposed, package, self._safe(self.home/'scratch'))
            directory = self._safe(self.home/'packages'); directory.mkdir(parents=True, exist_ok=True)
            target = self._safe(directory/(package.digest+'.zip'))
            if target.exists():
                _check(_read_limited(target,MAX_ARCHIVE) == package.archive, 'RULE_CONTENT_CHANGED')
            else:
                core.atomic_write(target, package.archive)
            versions[(package.provider,package.version)]=package.digest
            _check(len(versions)<=4096,'RULE_RESOURCE_LIMIT')
            ledger=dict(ledger_format=1,releases=[dict(provider=p,version=v,digest=d)
                        for (p,v),d in sorted(versions.items())])
            core.atomic_write(self._safe(self.home/'versions.json'),import_rules.canonical(ledger))
            changed = dict(mapping); changed[package.provider] = package.digest
            self._commit(changed, mapping)
            return dict(changed=True, snapshot=proposed.describe())

    def preview_restore(self, *, builtin=False):
        _check(type(builtin) is bool,'RULE_PACKAGE_INVALID')
        with self._gate():
            mapping,previous,notices=self._state();current=self._snapshot(mapping)
            target=_empty_mapping() if builtin else previous;proposed=self._snapshot(target)
            return dict(builtin=builtin,current_digest=current.digest,target_digest=proposed.digest,
                        changed=target!=mapping,from_rules=current.describe()['rules'],
                        to_rules=proposed.describe()['rules'],notices=list(notices))

    def restore(self, *, builtin=False, confirmed=False, expected_digest=None, expected_target_digest=None):
        _check(confirmed is True and type(builtin) is bool, 'RULE_CONFIRMATION_REQUIRED')
        with self._gate():
            mapping, previous, _ = self._state(); current = self._snapshot(mapping)
            _check(type(expected_digest) is str and expected_digest == current.digest, 'RULE_PREVIEW_EXPIRED')
            target = _empty_mapping() if builtin else previous
            proposed = self._snapshot(target)
            _check(type(expected_target_digest) is str and expected_target_digest==proposed.digest,'RULE_PREVIEW_EXPIRED')
            if target == mapping:
                return dict(changed=False, snapshot=proposed.describe())
            self._commit(target, mapping)
            return dict(changed=True, snapshot=proposed.describe())


def source_fingerprint(folder):
    """Only supported input/asset kinds are opened; auth/billing are never read."""
    folder = Path(folder)
    if folder.is_file():
        import gemini_import
        return gemini_import.fingerprint(folder)
    _check(not folder.is_symlink() and not folder.is_junction(),'SOURCE_LINKED')
    folder = folder.resolve()
    _check(folder.is_dir(), 'SOURCE_CHANGED')
    result = {}; total = 0; count = 0
    for current, dirs, files in os.walk(folder, followlinks=False):
        for name in sorted(dirs+files):
            path = Path(current)/name
            _check(not path.is_symlink() and not path.is_junction(), 'SOURCE_LINKED')
        for name in sorted(files):
            path = Path(current)/name
            # Partial download artifacts are not input dependencies.
            if name.endswith(('.part', '.tmp')) or name.startswith('.mca-'):
                continue
            relative = path.relative_to(folder).as_posix(); count += 1
            _check(count <= 50000, 'SOURCE_RESOURCE_LIMIT')
            size = path.stat().st_size
            parts=path.relative_to(folder).parts
            relevant = (path.suffix.lower() in ('.json','.zip','.png','.jpg','.jpeg','.gif','.webp','.svg','.pdf')
                        or (name=='content' and 'prod-mc-asset-server' in parts[:-1]))
            supplemental=any(re.fullmatch(r'(projects|memories)(-\d+)?',p) for p in parts[:-1])
            private = (not supplemental and (name.lower() in ('auth.json','billing.json') or
                       re.fullmatch(r'prod-(mc|grok)-(auth|billing)([-_][a-z0-9_-]+)?\.json',name.lower()) is not None))
            if relevant and not private:
                total += size; _check(total <= 1024*1024*1024, 'SOURCE_RESOURCE_LIMIT')
                digest = hashlib.sha256()
                actual_size=0
                with path.open('rb') as stream:
                    while block := stream.read(1024*1024):
                        actual_size+=len(block)
                        _check(actual_size<=size,'SOURCE_CHANGED')
                        digest.update(block)
                _check(actual_size==size,'SOURCE_CHANGED')
                result[relative] = (size, digest.hexdigest())
            else:
                result[relative] = (size, None)
    return result


class ImportLease:
    def __init__(self, store, gate, snapshot):
        self.store, self.gate, self.snapshot = store, gate, snapshot
        self.sources = {}

    def bind(self, folders):
        _check(self.gate is not None, 'RULE_PLAN_EXPIRED')
        self.sources = {str(Path(f).resolve()): source_fingerprint(f) for f in folders}

    def verify(self, folders=None, *, remap=None, additions=(), selections=None):
        _check(self.gate is not None, 'RULE_PLAN_EXPIRED')
        _check(self.store.snapshot().digest == self.snapshot.digest, 'RULE_CHANGED')
        remap = remap or {}; additions = set(additions)
        keys = list(self.sources) if folders is None else [str(Path(f).resolve()) for f in folders]
        for key in keys:
            _check(key in self.sources, 'SOURCE_CHANGED')
            actual = source_fingerprint(remap.get(key, key)); old = self.sources[key]
            if selections and key in selections:
                allowed=set(selections[key])
                actual={p:v for p,v in actual.items() if p in allowed}
                old={p:v for p,v in old.items() if p in allowed}
            _check(all(actual.get(p) == value for p, value in old.items()), 'SOURCE_CHANGED')
            _check(key in additions or actual == old, 'SOURCE_CHANGED')

    def close(self):
        if self.gate is not None:
            self.gate.close(); self.gate = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def __del__(self):
        self.close()

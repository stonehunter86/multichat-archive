# SPDX-License-Identifier: GPL-3.0-or-later
"""Copy/verify/register moves; never recursively delete a vault or recovery copy."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import uuid

import core
import export_history
import vault_registry as vr


def identity(path):
    s=Path(path).stat()
    return [s.st_dev,s.st_ino]


def tree(root):
    root=vr.canonical(root);files={};directories=[]
    for base,dirs,names in os.walk(root,followlinks=False,onerror=lambda error:(_ for _ in ()).throw(error)):
        directory=Path(base);directories.append(directory.relative_to(root).as_posix())
        for name in dirs+names:
            p=directory/name
            if p.is_symlink() or p.resolve()!=p:
                raise vr.VaultError('vaultMoveInvalid','Linked contents cannot be moved: '+str(p.relative_to(root)))
        for name in names:
            p=directory/name
            if not stat.S_ISREG(p.stat().st_mode):raise vr.VaultError('vaultMoveInvalid','Unsupported file type')
            with p.open('rb') as f:files[p.relative_to(root).as_posix()]=hashlib.file_digest(f,'sha256').hexdigest()
    return dict(files=files,directories=sorted(directories))


def _write(reg,journal):
    core.atomic_write(reg.home/'moves'/(journal['transaction']+'.json'),json.dumps(journal,ensure_ascii=False,indent=2).encode('utf-8'))


def _journals(reg):
    for p in sorted((reg.home/'moves').glob('*.json')):
        try:
            j=json.loads(p.read_text(encoding='utf-8'))
            if (j['version']!=1 or p.stem!=j['transaction'] or not isinstance(j['vault_id'],str)
                    or j['phase'] not in {'prepared','copying','verified','ready','registered','completed','aborted'}
                    or not Path(j['source']).is_absolute() or not Path(j['destination']).is_absolute()
                    or len(j['source_identity'])!=2):raise ValueError('Invalid move journal')
            source=Path(j['source']);dest=Path(j['destination'])
            if source==dest or source.is_relative_to(dest) or dest.is_relative_to(source):raise ValueError('Nested move journal')
            yield j
        except (ValueError,TypeError,KeyError) as exc:
            raise vr.VaultError('vaultMoveRecovery','Invalid move journal: '+p.name) from exc


def reconcile(reg,raw):
    for j in _journals(reg):
        if j['phase'] in {'completed','aborted'}:continue
        row=next((r for r in raw['vaults'] if r['id']==j['vault_id']),None)
        if row is not None and vr.path_key(Path(row['path']))==vr.path_key(Path(j['destination'])):
            try:
                if 'expected' not in j or tree(j['destination'])!=j['expected']:raise ValueError('Integrity mismatch')
                vr.validate(j['destination'])
            except (OSError,ValueError) as exc:
                raise vr.VaultError('vaultMoveRecovery','Committed destination needs inspection: '+j['destination']) from exc
            j['phase']='completed';_write(reg,j)
        else:
            j['uncertain_copy']=j['phase']=='prepared' and Path(j['destination']).exists()
            j['phase']='aborted';_write(reg,j)


def guard_path(reg,root):
    for j in _journals(reg):
        if (root==Path(j['source']) and j['phase'] in {'registered','completed'}
                and identity(root)==j['source_identity']):
            raise vr.VaultError('vaultMoved','Retained recovery copy; active location: '+j['destination'])
        if root==Path(j['destination']) and j['phase'] not in {'registered','completed'} and (j.get('created') or j.get('uncertain_copy') or j['phase']=='prepared'):
            raise vr.VaultError('vaultMoveCopy','Uncommitted move copy retained for inspection: '+str(root))


def _patch_history(root,source,destination):
    path=root/'library/export-history.json'
    if not path.exists():return []
    data=export_history.load(path);changes=[]
    for row in data['exports']:
        old=Path(row['path']).resolve()
        if old.is_relative_to(source):
            value=str(destination/old.relative_to(source))
            changes.append(dict(id=row['id'],before=row['path'],after=value));row['path']=value
    if changes:
        export_history._validate(data)
        core.atomic_write(path,json.dumps(data,ensure_ascii=False,indent=1).encode('utf-8'))
    return changes


def move(reg,vault_id,parent,checkpoint=None):
    """Called under Registry's guard and interprocess transaction lock."""
    checkpoint=checkpoint or (lambda phase:None)
    raw=reg._read();reconcile(reg,raw)
    row=next((r for r in raw['vaults'] if r['id']==vault_id),None)
    if row is None:raise vr.VaultError('vaultInvalid')
    source=vr.validate(row['path']);guard_path(reg,source)
    parent=vr.canonical(parent);dest=parent/source.name
    if (not parent.is_dir() or dest.exists() or dest.is_symlink() or source==dest
            or source.is_relative_to(dest) or dest.is_relative_to(source)):
        raise vr.VaultError('vaultMoveInvalid','Target must be a new, non-nested folder')
    owned=reg.current is not None and reg.current['id']==vault_id
    source_lease=None if owned else reg._lease(source);target_lease=None
    j=None;committed=False
    try:
        before=tree(source)
        j=dict(version=1,transaction=uuid.uuid4().hex,vault_id=vault_id,source=str(source),destination=str(dest),
               source_identity=identity(source),phase='prepared',created=False,before=before)
        _write(reg,j);checkpoint('prepared')
        dest.mkdir();j['created']=True;j['phase']='copying';_write(reg,j);checkpoint('copying')
        # Copy the validated inventory, with exclusive target creation and no link following.
        for relative in sorted(before['directories'],key=lambda value:len(Path(value).parts)):
            if relative=='.':continue
            original=source/relative
            if original.is_symlink() or original.resolve()!=original:raise vr.VaultError('vaultMoveChanged')
            (dest/relative).mkdir()
        for relative in before['files']:
            original=source/relative;target=dest/relative
            if original.is_symlink() or original.resolve()!=original:raise vr.VaultError('vaultMoveChanged')
            with original.open('rb') as src,target.open('xb') as dst:
                shutil.copyfileobj(src,dst);dst.flush();os.fsync(dst.fileno())
            shutil.copystat(original,target,follow_symlinks=False)
        if tree(source)!=before or tree(dest)!=before:raise vr.VaultError('vaultMoveChanged','Source or copy changed during move')
        j['phase']='verified';_write(reg,j);checkpoint('verified')
        j['path_changes']=_patch_history(dest,source,dest);j['expected']=tree(dest)
        allowed={'library/export-history.json'} if j['path_changes'] else set()
        if (j['expected']['directories']!=before['directories'] or set(j['expected']['files'])!=set(before['files'])
                or any(h!=j['expected']['files'][n] for n,h in before['files'].items() if n not in allowed)):
            raise vr.VaultError('vaultMoveChanged','Unexpected auxiliary change')
        vr.validate(dest)
        if tree(source)!=before:raise vr.VaultError('vaultMoveChanged','Source changed before commit')
        j['phase']='ready';_write(reg,j);checkpoint('ready')
        target_lease=reg._lease(dest)
        row['path']=str(dest);reg._write(raw);committed=True
        if owned:
            previous=reg.lease;reg.current=dict(row);reg.lease=target_lease;target_lease=None
            previous.close()
        checkpoint('committed')
        j['phase']='registered';_write(reg,j);checkpoint('registered')
        j['phase']='completed';_write(reg,j);checkpoint('completed')
        return dict(vault=dict(row),retained_path=str(source),path_changes=j['path_changes'],committed=True)
    except Exception as exc:
        if committed:
            # Registration is authoritative even if the final journal update failed.
            return dict(vault=dict(row),retained_path=str(source),committed=True,recovery_warning=type(exc).__name__)
        if j is not None:
            j['phase']='aborted'
            try:_write(reg,j)
            except OSError:pass
            if j.get('created'):exc.created_path=str(dest)
        raise
    finally:
        if source_lease is not None:source_lease.close()
        if target_lease is not None:target_lease.close()

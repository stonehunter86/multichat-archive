"""Promote only verified release bytes. No external vault or network access."""
import ast
import ctypes
from ctypes import wintypes
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import zipfile

out = Path(__file__).resolve().parent
repo = out.parents[1]
root = repo.parent
regression = out
previous = root/'工作记录/源码保全/20261125/T7-46-1.6.2-delivered'

def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))

def write(path, value):
    with Path(path).open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)

def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

def tree(path):
    return {name.relative_to(path).as_posix():sha(name) for name in path.rglob('*') if name.is_file()}

def git(*args):
    return subprocess.check_output(['git','-c','safe.directory='+repo.as_posix(),
        '-c','core.excludesFile=','--no-optional-locks',*args],cwd=repo).decode()

def verified_phases(result, count):
    assert len(result) == count and all(v['ok'] and v['exit_code']==0 for v in result.values())

python = read(regression/'python-modules-r2-result.json')
frontend = read(out/'frontend-final-r2-result.json')
assert python['ok'] and python['modules'] == len(list((repo/'tests').glob('test_*.py')))
assert frontend['ok'] and frontend['suites'] == len(list((repo/'tests').glob('test_*.cjs')))
assert all('test_real_cross_volume_copy' in row['test'] for row in python['skipped'])
native = read(out/'native-launcher-result.json')
verified_phases(native['results'], 2)
assert set(native['results']) == {'exe', 'actual_zip'}
assert all(row['phase']=='launcher' and row['frozen'] and len(row['checks'])==7
           for row in native['results'].values())

package = out/'candidate-release/MultiChatArchive-Test-1.6.3-20261126'
exe = package/'MultiChatArchive-Test.exe'
archive_path = package.with_name(package.name+'-Win64.zip')
manifest = read(out/'frozen-build/distribution-manifest.json')
assert tree(package) == manifest
assert sha(archive_path) == native['zip_sha256']
assert all(row['exe_sha256'] == sha(exe) for row in native['results'].values())
icon = 'web/assets/multichat-vault-C-v2.svg'
assert manifest[icon] == sha(root/'修改建议/右下角logo-20261126/multichat-vault-C-v2.svg')
source_inputs = read(out/'frozen-build/source-at-build.json')
assert all(sha(repo/name)==digest for name,digest in source_inputs.items())
info = read(package/'测试版构建信息.json')
assert info['numeric_version']=='1.6.3-test' and info['build_id']=='20261126-vault-launcher-163'
assert info['source_sha256']==source_inputs and not info['private_archive_included']
assert read(package/'交付文件SHA256.json')['files']=={name:digest for name,digest in manifest.items()
                                                    if name!='交付文件SHA256.json'}
with zipfile.ZipFile(archive_path) as archive:
    assert archive.testzip() is None
    assert set(archive.namelist())=={package.name+'/'+name for name in manifest}
    assert all(hashlib.sha256(archive.read(package.name+'/'+name)).hexdigest()==digest for name,digest in manifest.items())
version=ctypes.WinDLL('version',use_last_error=True)
version.GetFileVersionInfoSizeW.argtypes=[wintypes.LPCWSTR,ctypes.POINTER(wintypes.DWORD)]
version.GetFileVersionInfoW.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,ctypes.c_void_p]
version.VerQueryValueW.argtypes=[ctypes.c_void_p,wintypes.LPCWSTR,ctypes.POINTER(ctypes.c_void_p),ctypes.POINTER(wintypes.UINT)]
length=version.GetFileVersionInfoSizeW(str(exe),None)
data=ctypes.create_string_buffer(length)
assert version.GetFileVersionInfoW(str(exe),0,length,data)
pointer=ctypes.c_void_p()
size=wintypes.UINT()
assert version.VerQueryValueW(data,'\\',ctypes.byref(pointer),ctypes.byref(size))
fixed=ctypes.cast(pointer,ctypes.POINTER(wintypes.DWORD*13)).contents
assert fixed[2]==(1<<16|6) and fixed[3]==(3<<16) and fixed[4]==(1<<16|6) and fixed[5]==(3<<16)

original = read(previous/'git-state.json')
assert sha(repo/'.git/index')==original['index']
assert git('rev-parse','HEAD')==original['head'] and git('show-ref')==original['refs']
assert sha(previous/'MultiChatArchive-1.6.2-T7-46-source.zip') == read(previous/'verification.json')['source_zip_sha256']
old_data=read(previous/'verification.json')
old_zip=root/'测试版/主程序/1.6.2/MultiChatArchive-Test-1.6.2-20261125-Win64.zip'
old_exe=old_zip.parent/'MultiChatArchive-Test-1.6.2-20261125/MultiChatArchive-Test.exe'
assert sha(old_zip)==old_data['zip_sha256'] and sha(old_exe)==old_data['exe_sha256']

names={name for name in read(previous/'source-manifest.json') if not name.startswith('release-scripts/')}
for directory in ('v2','tests','tools'):
    for file in (repo/directory).rglob('*'):
        relative=file.relative_to(repo)
        if file.is_file() and not {'__pycache__','build','dist','.pytest_cache'}.intersection(relative.parts):
            names.add(relative.as_posix())
sources={name:repo/name for name in names}
for name in ('package.py','native_launcher.py','finish.py','python_modules.py','run_frontend.py'):
    sources['release-scripts/'+name]=out/name
source_manifest={name:sha(sources[name]) for name in sorted(sources)}
source_dest=previous.parent.parent/'20261126/T7-47-1.6.3-delivered'
source_dest.mkdir(parents=True,exist_ok=False)
source_zip=source_dest/'MultiChatArchive-1.6.3-T7-47-source.zip'
with zipfile.ZipFile(source_zip,'x',zipfile.ZIP_DEFLATED) as archive:
    for name in source_manifest:
        archive.write(sources[name],name)
restore=out/'source-restore'
restore.mkdir(exist_ok=False)
with zipfile.ZipFile(source_zip) as archive:
    assert archive.testzip() is None and sorted(archive.namelist())==list(source_manifest)
    archive.extractall(restore)
assert tree(restore)==source_manifest
pyfiles=[restore/name for name in source_manifest if name.endswith('.py')]
for file in pyfiles:
    ast.parse(file.read_text(encoding='utf-8-sig'), filename=str(file))
write(source_dest/'source-manifest.json',source_manifest)
write(source_dest/'git-state.json',dict(head=original['head'],refs=original['refs'],index=original['index'],status=git('status','--porcelain','--untracked-files=all')))

dest = root/'测试版/主程序/1.6.3'
dest.mkdir(exist_ok=False)
delivered = dest/package.name
shutil.copytree(package,delivered)
release_zip=dest/archive_path.name
shutil.copy2(archive_path,release_zip)
shutil.copy2(archive_path.with_suffix('.zip.sha256'),release_zip.with_suffix('.zip.sha256'))
assert tree(delivered)==manifest and sha(release_zip)==native['zip_sha256']
result=dict(ok=True, version='1.6.3-test', build='20261126-vault-launcher-163', windows_file_version='1.6.3.0',
    python_passed=python['tests']-len(python['skipped']), python_modules=python['modules'],
    skipped=python['skipped'], frontend=frontend['suites'], native_exe=1, actual_zip=1, native_scope='vault launcher',
    source_inputs=len(source_inputs), distribution_files=len(manifest), zip_sha256=sha(release_zip),
    exe_sha256=sha(exe), source_zip_sha256=sha(source_zip), source_archive_files=len(source_manifest),
    source_archive_python_files=len(pyfiles), source_archive=str(source_zip), zip=str(release_zip),
    package=str(delivered), git_refs_index_unchanged=True, old_delivery_unchanged=True, real_sample='pending')
write(out/'result.json',result)
write(source_dest/'verification.json',result)
print(json.dumps(result,ensure_ascii=False))


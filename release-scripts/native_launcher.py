"""Check the launcher in an isolated EXE copy and an actual ZIP extraction."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import zipfile

out = Path(__file__).resolve().parent
repo = out.parents[1]
package = out / 'candidate-release/MultiChatArchive-Test-1.6.3-20261126'
zip_path = package.with_name(package.name + '-Win64.zip')
manifest = json.loads((out / 'frozen-build/distribution-manifest.json').read_text(encoding='utf-8'))
run = out / ('native-launcher-' + str(time.time_ns()))
run.mkdir()

def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

def verify_files(folder):
    assert all(sha(folder / name) == digest for name, digest in manifest.items())

exe_copy = run / 'exe-copy'
shutil.copytree(package, exe_copy)
with zipfile.ZipFile(zip_path) as archive:
    assert archive.testzip() is None
    assert set(archive.namelist()) == {package.name + '/' + name for name in manifest}
    archive.extractall(run / 'unzipped')
zip_copy = run / 'unzipped' / package.name
sys.path.insert(0, str(repo / 'v2'))
import vault_registry

results = {}
for name, folder in [('exe', exe_copy), ('actual_zip', zip_copy)]:
    verify_files(folder)
    fixtures = run / name
    fixtures.mkdir()
    (fixtures / 'synthetic-only.txt').write_text('T10 isolated checks', encoding='utf-8')
    tmp = fixtures / 'tmp'
    tmp.mkdir()
    config = fixtures / 'user'
    first = vault_registry.create(fixtures, 'Launcher A')
    second = vault_registry.create(fixtures, 'Launcher B')
    registry = vault_registry.Registry(config)
    try:
        registry.activate(second)
        registry.activate(first)
    finally:
        registry.close()
    env = dict(os.environ, TEMP=str(tmp), TMP=str(tmp), MCA_T10_CHECK_ROOT=str(fixtures),
               MCA_T10_CHECK_HOME=str(config), MCA_T10_PHASE='launcher')
    exe = folder / 'MultiChatArchive-Test.exe'
    with (fixtures / 'native.log').open('w', encoding='utf-8') as log:
        process = subprocess.run([str(exe), '--t10-selfcheck'], cwd=folder, env=env,
                                 stdout=log, stderr=subprocess.STDOUT, timeout=150,
                                 creationflags=subprocess.CREATE_NO_WINDOW)
    report = folder / 'T10原生自检-launcher.json'
    result = json.loads(report.read_text(encoding='utf-8')) if report.exists() else dict(ok=False, error='Missing native report')
    result.update(exit_code=process.returncode, exe_sha256=sha(exe))
    results[name] = result
    (out / 'native-launcher-result.json').write_text(
        json.dumps(dict(ok=all(row['ok'] and row['exit_code'] == 0 for row in results.values()),
                        run=str(run), zip_sha256=sha(zip_path), results=results), ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({name: result}, ensure_ascii=False), flush=True)
    if process.returncode or not result['ok']:
        raise SystemExit(1)
    assert result['active_path'] == str(second)
    verify_files(folder)

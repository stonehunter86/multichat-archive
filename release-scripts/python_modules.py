"""Full discovery with a separate process/config/temp directory per test module."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

OUT = Path(__file__).resolve().parent
REPO = OUT.parents[1]
if len(sys.argv)>1:
    name = sys.argv[1]
    run = OUT/'python-modules-r2'/name
    temporary = run/'tmp'
    temporary.mkdir(parents=True,exist_ok=True)
    tempfile.tempdir = str(temporary)
    os.environ.update(TEMP=str(temporary),TMP=str(temporary),MCA_CONFIG_HOME=str(run/'config'))
    sys.path[:0] = [str(REPO/'tests'),str(REPO/'v2'),str(REPO/'.venv/Lib/site-packages')]
    suite = unittest.defaultTestLoader.loadTestsFromName(name)
    def scope(test):
        if isinstance(test,unittest.TestSuite):
            for child in test:
                scope(child)
        elif test._testMethodName=='test_real_cross_volume_copy':
            method = getattr(test.__class__,test._testMethodName)
            setattr(test.__class__,test._testMethodName,unittest.skip('Project-only run; no second authorized volume')(method))
    scope(suite)
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
    (run/'tests.log').write_text(stream.getvalue(),encoding='utf-8')
    value = dict(ok=result.wasSuccessful(),tests=result.testsRun,failures=len(result.failures),errors=len(result.errors),
                 skipped=[dict(test=str(test),reason=reason) for test,reason in result.skipped])
    (run/'result.json').write_text(json.dumps(value,indent=2),encoding='utf-8')
    print(json.dumps(value),flush=True)
    raise SystemExit(not result.wasSuccessful())

results = {}
for path in sorted((REPO/'tests').glob('test_*.py')):
    name = path.stem
    target = OUT/'python-modules-r2'/name
    target.mkdir(parents=True,exist_ok=True)
    with (target/'run.log').open('w',encoding='utf-8') as stream:
        started = time.monotonic()
        try:
            result = subprocess.run([sys.executable,'-X','utf8','-B',__file__,name],cwd=REPO,
                stdout=stream,stderr=subprocess.STDOUT,timeout=150,creationflags=subprocess.CREATE_NO_WINDOW)
            value = json.loads((target/'result.json').read_text(encoding='utf-8'))
            value['exit_code'] = result.returncode
        except (subprocess.TimeoutExpired,FileNotFoundError) as error:
            value = dict(ok=False,error=type(error).__name__,tests=0,failures=0,errors=1,skipped=[])
    value['seconds'] = round(time.monotonic()-started,2)
    results[name] = value
    print(json.dumps({name:value}),flush=True)
    summary = dict(ok=all(row['ok'] for row in results.values()),modules=len(results),
        tests=sum(row['tests'] for row in results.values()),failures=sum(row['failures'] for row in results.values()),
        errors=sum(row['errors'] for row in results.values()),skipped=[item for row in results.values() for item in row['skipped']],results=results)
    (OUT/'python-modules-r2-result.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
raise SystemExit(not summary['ok'])

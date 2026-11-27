import json,os,subprocess,sys,time
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
OUT=Path(__file__).resolve().parent;REPO=OUT.parents[1]
runtime=Path(sys.executable).parents[1]
(OUT/'tmp-r2').mkdir(exist_ok=True)
env=os.environ.copy();env.update(PYTHONPATH=str(REPO/'.venv/Lib/site-packages'),NODE_PATH=str(runtime/'node/node_modules'),MCA_PYTHON=sys.executable,
 MCA_BROWSER_EXE='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',PYTHONDONTWRITEBYTECODE='1',
 TEMP=str(OUT/'tmp-r2'),TMP=str(OUT/'tmp-r2'),MCA_CONFIG_HOME=str(OUT/'config'))
scripts=sys.argv[1:] or ['test_import_compatibility_ui.cjs','test_settings_ui.cjs']
if scripts==['all']:scripts=[p.name for p in sorted((REPO/'tests').glob('test_*.cjs'))]
def run(script):
 target=OUT/'frontend-final-r2'/Path(script).stem;target.mkdir(parents=True,exist_ok=True)
 log=target/('run-'+str(time.time_ns())+'.log')
 with log.open('w',encoding='utf-8') as stream:
  try:
   result=subprocess.run([str(runtime/'node/bin/node.exe'),str(REPO/'tests'/script)],cwd=REPO,
    env=dict(env,MCA_TEST_OUTPUT=str(target),MCA_CONFIG_HOME=str(target/'config')),stdout=stream,stderr=subprocess.STDOUT,
    timeout=240,creationflags=subprocess.CREATE_NO_WINDOW)
   info=dict(ok=result.returncode==0,exit_code=result.returncode,log=str(log))
  except subprocess.TimeoutExpired:info=dict(ok=False,error='TIMEOUT',log=str(log))
 return script,info
results={}
with ThreadPoolExecutor(max_workers=2) as pool:
 for future in as_completed([pool.submit(run,s) for s in scripts]):
  name,info=future.result();results[name]=info;print(json.dumps({name:info}),flush=True)
  if not info['ok']:print(Path(info['log']).read_text(encoding='utf-8')[-7000:])
summary=dict(ok=all(r['ok'] for r in results.values()),suites=len(results),results=results)
path=OUT/'frontend-final-r2-result.json'
path.write_text(json.dumps(summary,indent=2),encoding='utf-8')
print(json.dumps(dict(ok=summary['ok'],suites=len(results),result=str(path))),flush=True)
raise SystemExit(0 if summary['ok'] else 1)

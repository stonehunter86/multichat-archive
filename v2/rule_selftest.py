"""Fixed, bounded subprocess selftests for signed rule data. No backup code runs."""
import copy
import json
from pathlib import Path
import sys
import tempfile
from collections import Counter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core
import import_engine as engine
import import_rules


def _check(ok):
    if not ok:
        raise ValueError('Rule selftest failed')


def _resource_limits():
    """Hard child-only limits supplement the parent's wall-clock timeout."""
    import os
    if os.name!='nt':
        import resource
        resource.setrlimit(resource.RLIMIT_AS,(256*1024*1024,256*1024*1024))
        resource.setrlimit(resource.RLIMIT_CPU,(8,8))
        return
    import ctypes
    from ctypes import wintypes
    class Basic(ctypes.Structure):
        _fields_=[('process_time',ctypes.c_longlong),('job_time',ctypes.c_longlong),
                  ('flags',wintypes.DWORD),('min_working',ctypes.c_size_t),('max_working',ctypes.c_size_t),
                  ('active_processes',wintypes.DWORD),('affinity',ctypes.c_size_t),
                  ('priority',wintypes.DWORD),('scheduling',wintypes.DWORD)]
    class IO(ctypes.Structure):
        _fields_=[(name,ctypes.c_ulonglong) for name in ('read_ops','write_ops','other_ops','read_bytes','write_bytes','other_bytes')]
    class Extended(ctypes.Structure):
        _fields_=[('basic',Basic),('io',IO),('process_memory',ctypes.c_size_t),('job_memory',ctypes.c_size_t),
                  ('peak_process',ctypes.c_size_t),('peak_job',ctypes.c_size_t)]
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.CreateJobObjectW.argtypes=[ctypes.c_void_p,wintypes.LPCWSTR];kernel.CreateJobObjectW.restype=wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes=[wintypes.HANDLE,ctypes.c_int,ctypes.c_void_p,wintypes.DWORD]
    kernel.SetInformationJobObject.restype=wintypes.BOOL
    kernel.GetCurrentProcess.restype=wintypes.HANDLE
    kernel.AssignProcessToJobObject.argtypes=[wintypes.HANDLE,wintypes.HANDLE];kernel.AssignProcessToJobObject.restype=wintypes.BOOL
    job=kernel.CreateJobObjectW(None,None);_check(bool(job))
    info=Extended();info.basic.flags=0x102;info.basic.process_time=8*10000000;info.process_memory=256*1024*1024
    _check(kernel.SetInformationJobObject(job,9,ctypes.byref(info),ctypes.sizeof(info)))
    _check(kernel.AssignProcessToJobObject(job,kernel.GetCurrentProcess()))
    # Keep the unnamed job handle alive until this isolated process exits.
    globals()['_job_handle']=job


def _run(provider, row, snapshot):
    stats = Counter(); normalized = None; accepted = True
    try:
        if row['operation'] == 'clean_message':
            normalized = engine.clean_claude(copy.deepcopy(row['input']), stats, snapshot)
        else:
            normalized = engine.normalize(provider, copy.deepcopy(row['input']), stats, snapshot=snapshot)
        if core.unknown_blocks(stats):
            accepted = False
    except (core.BackupValidationError, TypeError, KeyError, AttributeError, ValueError):
        accepted = False
    metadata = sum(v for k,v in stats.items() if k.startswith('metadata:'))
    unknown = sum(core.unknown_blocks(stats).values())
    expect = row['expect']
    _check(accepted == (expect['status'] == 'accepted') and metadata == expect['metadata'] and unknown == expect['unknown'])
    if accepted:
        _check(normalized == expect['normalized'])


def _message(text):
    return dict(sender='human', text=text)


def fixed_guards(snapshot, provider):
    """Engine-owned controls cannot be replaced by a package's own fixtures."""
    builtin = engine.builtin_snapshot()
    raw = {
        'claude':dict(uuid='engine-control',chat_messages=[_message('control')]),
        'gpt':dict(id='engine-control',current_node='r',mapping={'r':dict(message=dict(
            author={'role':'user'},content={'content_type':'text','parts':['control']}))}),
        'deepseek':dict(id='engine-control',mapping={'root':dict(message={'fragments':[{'type':'REQUEST','content':'control'}]})}),
        'grok':dict(conversation=dict(id='engine-control',create_time='2026-01-01T00:00:00Z',modify_time='2026-01-01T00:00:00Z'),
            responses=[{'response':dict(_id='r',conversation_id='engine-control',sender='human',
                message='control',create_time='2026-01-01T00:00:00Z')}]),
    }
    # All four fixed operations must preserve baseline objects and counters even
    # when the candidate updates just one platform's configuration.
    for p, value in raw.items():
        expected_stats = Counter(); actual_stats = Counter()
        expected = engine.normalize(p, copy.deepcopy(value), expected_stats, snapshot=builtin)
        actual = engine.normalize(p, copy.deepcopy(value), actual_stats, snapshot=snapshot)
        _check(expected == actual and expected_stats == actual_stats)
    # No configured rule can reinterpret body-carrying core content as metadata.
    message = dict(content=[dict(type='text',text='body'),dict(type='thinking',thinking='thought'),
                            dict(type='engine_unknown_control',text='must remain unknown')])
    stats = Counter(); cleaned = engine.clean_claude(message,stats,snapshot)
    _check([b['text'] for b in cleaned['blocks']] == ['body','thought'] and sum(core.unknown_blocks(stats).values()) == 1)
    for block in [dict(type='token_budget',remaining=True,start_timestamp=None,stop_timestamp=None,flags=None),
                  dict(type='token_budget',remaining=1,start_timestamp=None,stop_timestamp=None,flags=None,text='body')]:
        stats=Counter();engine.clean_claude(dict(content=[block]),stats,snapshot)
        _check(sum(core.unknown_blocks(stats).values())==1)
    # Match existing recognition controls. New compatible metadata/field aliases
    # cannot introduce overlaps with another platform.
    for p in ('claude','gpt','deepseek'):
        _check(engine.identify(raw[p],snapshot)==p)


def run(path):
    import rule_packages
    data=Path(path).read_bytes()
    doc=import_rules.strict_json(data,max_bytes=8*1024*1024)
    rule_packages._object(doc,'documents provider fixtures')
    _check(type(doc['documents']) is list and len(doc['documents'])==len(import_rules.PROFILES))
    base=engine.builtin_snapshot()
    snapshot=engine.Snapshot(base.engine_version,base.engine_digest,
                             tuple(import_rules.canonical(d) for d in doc['documents']))
    provider=doc['provider'];_check(provider in import_rules.PROFILES)
    rule_packages.validate_fixtures(doc['fixtures'],provider)
    fixed_guards(snapshot,provider)
    accepted=False
    for row in doc['fixtures']['cases']:
        _run(provider,row,snapshot)
        if row['operation']=='normalize_conversation' and row['expect']['status']=='accepted':
            accepted=True
            if provider!='grok':_check(engine.identify(row['input'],snapshot)==provider)
            import import_plan
            import grok_import
            with tempfile.TemporaryDirectory(dir=Path(path).parent) as temp:
                folder=Path(temp)
                if provider=='grok':
                    name=grok_import.BACKEND;value={'conversations':[row['input']]}
                else:
                    name='conversations.json';value=[row['input']]
                    # Rebuild only the declared literal envelope, never execute
                    # a user-supplied wrapper or fixture assertion expression.
                    for key in reversed(snapshot.rule(provider)['input']['unwrap_path']):
                        value={key:value}
                (folder/name).write_bytes(import_rules.canonical(value))
                before={p.name:p.read_bytes() for p in folder.iterdir()}
                preview=import_plan.inspect([folder],[],snapshot)
                _check(preview[0]['source']==provider)
                _check(before=={p.name:p.read_bytes() for p in folder.iterdir()})
    # At least one complete conversation proves the claimed profile, rather than
    # shipping a pack whose only selftest is a rejecting block.
    _check(accepted)


def main():
    try:
        _resource_limits()
        _check(len(sys.argv)==2)
        run(sys.argv[1])
        Path(sys.argv[1]).with_suffix('.result').write_bytes(b'RULE_SELFTEST_OK')
    except Exception:
        raise SystemExit(1) from None


if __name__=='__main__':
    main()

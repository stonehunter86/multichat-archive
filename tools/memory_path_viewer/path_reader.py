"""Exact local memory_files[*].path extraction; no recursion, writes or network."""
from pathlib import Path
import diagnostics as D

MAX_PATHS=2000
MAX_PATH_LENGTH=4096

class PathReadError(Exception):pass

def read_memory_paths(source):
    try:
        path=D.local_input(source)
        if not path.is_file() or path.suffix.lower()!='.json':raise PathReadError('SELECT_MEMORY_JSON')
        if path.stat().st_size>D.MAX_JSON:raise PathReadError('FILE_TOO_LARGE')
        with path.open('rb') as stream:raw=stream.read(D.MAX_JSON+1)
        if len(raw)>D.MAX_JSON:raise PathReadError('FILE_TOO_LARGE')
        obj=D.json_data(raw)
        if not isinstance(obj,dict) or not isinstance(obj.get('memory_files'),list):
            raise PathReadError('NO_MEMORY_FILE_LIST')
        rows=obj['memory_files']
        if len(rows)>MAX_PATHS:raise PathReadError('TOO_MANY_MEMORY_PATHS')
        paths=[]
        for row in rows:
            if not isinstance(row,dict) or not isinstance(row.get('path'),str):raise PathReadError('INVALID_MEMORY_PATH')
            if not row['path'] or len(row['path'])>MAX_PATH_LENGTH:raise PathReadError('INVALID_MEMORY_PATH')
            paths.append(row['path'])
        if not paths:raise PathReadError('NO_MEMORY_PATHS')
        return paths
    except PathReadError:raise
    except Exception:raise PathReadError('MEMORY_JSON_UNREADABLE') from None

def representative_paths(paths):
    chosen=[]
    for size in (1,2):
        candidate=next((p for p in paths if len([v for v in p.replace('\\','/').split('/') if v])==size),None)
        if candidate is not None and candidate not in chosen:chosen.append(candidate)
    for path in paths:
        if len(chosen)>=2:break
        if path not in chosen:chosen.append(path)
    return chosen

"""Per-installation MCP display preference. Leaves worker receipts and outputs untouched."""
import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
import threading
import time

from external_tasks import TERMINAL, task_rows

_lock=threading.Lock()


def _path(app):
    root=Path(os.environ.get('LOCALAPPDATA') or Path.home()/'AppData/Local')
    scope=hashlib.sha256(str(Path(app).resolve()).casefold().encode()).hexdigest()[:20]
    return root/'CreativeStudio'/'McpActivity'/scope/'view.json'


def _cutoff(path):
    try:
        with path.open("rb") as handle:
            data=json.loads(handle.read(1024))
        value=data.get('cleared_before',0)
        return value if type(value) in (int,float) and 0<=value<=time.time()+300 else 0
    except (OSError,ValueError,AttributeError,TypeError):
        return 0


def _finished(row):
    for value in (row.get("finished_at"),row.get("started_at")):
        if type(value) in (int,float) and 0<value<=time.time()+300:
            return value
    return 0


def rows(app):
    with _lock:
        cutoff=_cutoff(_path(app))
        return [row for row in task_rows(app,source='mcp') if
                not cutoff or row.get('status') not in TERMINAL or _finished(row)>cutoff]


def clear_finished(app):
    with _lock:
        path=_path(app)
        before=_cutoff(path)
        now=time.time()
        completed=sum(row.get('status') in TERMINAL and before<_finished(row)<=now
                      for row in task_rows(app,source='mcp'))
        path.parent.mkdir(parents=True,exist_ok=True)
        try:
            with NamedTemporaryFile(mode='w',encoding='utf8',dir=path.parent,delete=False) as temp:
                json.dump({'cleared_before':now},temp)
            try:
                os.replace(temp.name,path)
            finally:
                Path(temp.name).unlink(missing_ok=True)
        except OSError:
            raise ValueError('Could not save the MCP history view. No jobs or outputs were changed.') from None
        return completed


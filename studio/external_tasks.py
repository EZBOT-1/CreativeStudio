"""Share progress from explicitly launched local workers with the desktop."""
from collections import OrderedDict
import copy
import json
import os
import stat
import threading
import time
import uuid
from pathlib import Path

TERMINAL = {'finished', 'failed', 'canceled'}
MCP_JOB_BACKENDS={'generate':'ComfyUI (local)','generate_procedural_world':'Blender (CPU)','generate_speech':'Voice Studio (CPU)'}


def _mcp_label(value):
    if not isinstance(value,str) or any(mark in value for mark in ('/',chr(92),':')):
        return ''
    text=' '.join(value[:160].split())
    if not text or any(not (c.isalnum() or c in ' ._()+-[]') for c in text):
        return ''
    return text[:80]


def mcp_client_label(value):
    return _mcp_label(value) or 'MCP client'


def mcp_job_tool(value):
    return value if isinstance(value,str) and value in MCP_JOB_BACKENDS else ''


class ExternalTask:
    def __init__(self, app, title, *, source='external', client='', tool='', recipe=''):
        self.id = 'external:' + uuid.uuid4().hex
        self.path = Path(app) / 'logs' / 'external-tasks' / (self.id[9:] + '.json')
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.started = time.time()
        self.title = title
        self.source = source
        self.client = mcp_client_label(client) if source=='mcp' else client
        self.tool = mcp_job_tool(tool) if source=='mcp' else ''
        self.recipe = _mcp_label(recipe) if self.tool=='generate' else ''

    def update(self, status, message, percent=None, eta=None, *, stage='', output=''):
        now = time.time()
        row = dict(id=self.id, section=self.source, title=self.title, status=status,
                   client=self.client, stage=str(stage or '')[:140], output=str(output or '')[:260],
                   message=str(message or '')[:1000], percent=percent, eta=eta, started_at=self.started,
                   finished_at=now if status in TERMINAL else 0, heartbeat=now,
                   cancelable=False)
        if self.source=='mcp' and self.tool:
            row['tool']=self.tool
            row['backend']=MCP_JOB_BACKENDS[self.tool]
            if self.recipe:
                row['recipe']=self.recipe
        tmp = self.path.with_suffix('.tmp')
        tmp.write_text(json.dumps(row), encoding='utf-8')
        # Windows readers may briefly hold the old receipt without FILE_SHARE_DELETE.
        # Keep atomic replacement and retry sharing/permission errors for a bounded window.
        for attempt in range(8):
            try:
                os.replace(tmp,self.path)
                break
            except PermissionError:
                if attempt == 7:
                    raise
                time.sleep(.025*(attempt+1))


_CACHE_LOCK = threading.RLock()
_CACHE_ROOTS = OrderedDict()
_MAX_ROOTS=4
_MAX_RECEIPTS_PER_ROOT=2048

_MAX_RECEIPT_BYTES=128*1024
_REPARSE=getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',0)

def _safe_signature(info):
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink!=1
            or getattr(info,'st_file_attributes',0)&_REPARSE or info.st_size>_MAX_RECEIPT_BYTES):
        return None
    return (info.st_mtime_ns,info.st_ctime_ns,info.st_size,info.st_ino,info.st_dev)

def _parse_receipt(path, signature):
    with path.open('rb') as stream:
        if _safe_signature(os.fstat(stream.fileno()))!=signature:
            raise OSError('Receipt changed before reading.')
        data=stream.read(_MAX_RECEIPT_BYTES+1)
        if _safe_signature(os.fstat(stream.fileno()))!=signature or len(data)!=signature[2]:
            raise OSError('Receipt changed while reading.')
    return json.loads(data)



def _receipts(app):
    directory=Path(app).resolve()/'logs'/'external-tasks'
    with _CACHE_LOCK:
        previous=_CACHE_ROOTS.get(directory,{})
        current={};rows=[]
        try:
            for p in (directory.parent,directory):
                info=p.lstat()
                if not stat.S_ISDIR(info.st_mode) or getattr(info,'st_file_attributes',0)&_REPARSE:
                    raise OSError('Not an ordinary receipt directory.')
            with os.scandir(directory) as listing:
                entries=sorted((entry for entry in listing if entry.name.endswith('.json')),
                               key=lambda entry:entry.name,reverse=True)
        except OSError:
            entries=[]
        for entry in entries:
            try:
                path=Path(entry.path)
                # Windows DirEntry.stat can return zeroed inode/device/link counts.
                # Full lstat lets us compare the same fields from the opened handle.
                info=path.lstat()
                signature=_safe_signature(info)
                if signature is None:
                    continue
                item=previous.get(entry.name)
                if item and item[0]==signature:
                    row=item[1]
                else:
                    row=_parse_receipt(path,signature)
                    if not isinstance(row,dict) or not isinstance(row.get('started_at'),(float,int)):
                        continue
                    if row.get('section','external')=='external' and str(row.get('title','')).startswith('MCP - '):
                        row.update(section='mcp',title=row['title'][6:])
                rows.append(row)
                if len(current)<_MAX_RECEIPTS_PER_ROOT:
                    current[entry.name]=(signature,row)
            except (OSError,ValueError,KeyError,TypeError):
                continue
        _CACHE_ROOTS[directory]=current
        _CACHE_ROOTS.move_to_end(directory)
        while len(_CACHE_ROOTS)>_MAX_ROOTS:
            _CACHE_ROOTS.popitem(last=False)
        return rows


def task_rows_for(app, sources):
    groups={source:[] for source in sources}
    now=time.time()
    for raw in _receipts(app):
        try:
            source=raw.get('section','external')
            if source not in groups:
                continue
            row=dict(raw)
            if source=='mcp':
                row['client']=mcp_client_label(row.get('client'))
                row['tool']=mcp_job_tool(row.get('tool'))
                row['backend']=MCP_JOB_BACKENDS.get(row['tool'],'')
                row['recipe']=_mcp_label(row.get('recipe')) if row['tool']=='generate' else ''
            if row['status'] not in TERMINAL and now-row['heartbeat']>30:
                row.update(status='failed',message='The local worker stopped reporting.',
                           finished_at=row['heartbeat'])
            groups[source].append(row)
        except (KeyError,TypeError):
            continue
    for source,rows in groups.items():
        rows.sort(key=lambda row:(row['status'] not in TERMINAL,row['started_at']),reverse=True)
        groups[source]=copy.deepcopy(rows[:40 if source=='mcp' else 20])
    return groups


def task_rows(app, *, source='external'):
    return task_rows_for(app,(source,))[source]



if __name__ == '__main__':
    # Local test launcher. Forward the exit status and leave test output on the console.
    import argparse
    import subprocess
    import sys

    parser = argparse.ArgumentParser(description='Show a local model test in Creative Studio Tasks.')
    parser.add_argument('app', type=Path)
    parser.add_argument('title')
    parser.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if not args.command or not (args.app / 'assets' / 'comfy-catalog.json').is_file():
        parser.error('Specify the Creative Studio install directory and a test command.')
    task = ExternalTask(args.app, args.title)
    task.update('running', 'Starting local model test.')
    try:
        with subprocess.Popen(args.command) as child:
            while child.poll() is None:
                task.update('running', 'Local model test is running.')
                try:
                    child.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    continue
    except Exception as error:
        task.update('failed', str(error))
        raise
    task.update('finished' if child.returncode == 0 else 'failed',
                'Local model test passed.' if child.returncode == 0 else f'Test exited with code {child.returncode}.',
                percent=100 if child.returncode == 0 else None)
    sys.exit(child.returncode)


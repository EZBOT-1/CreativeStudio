"""Prompt-specific cancellation for reviewed local ComfyUI; never global interrupt."""
import hashlib,re
from pathlib import Path
import requests

# Exact server.py source inspected on the managed Windows runtime. Its
# /interrupt handler checks the supplied prompt_id against the active queue.
# An update or a remotely supplied version string does not prove that behavior.
TARGETED_SERVER_SHA='c3a9ea73c861b003ae99e1236f655382777d67a209a9ae74e3a971a8a68fbe2c'
PORTS={8188,8190,8191}

def _supports_targeted(app,metadata):
    try:
        if app is None or not isinstance(metadata,dict):return False
        core=Path(app).absolute().parent/'ComfyUI_windows_portable/ComfyUI';main=core/'main.py';server=core/'server.py'
        args=metadata.get('system',{}).get('argv')
        if not isinstance(args,list) or not args or not isinstance(args[0],str):return False
        # No version-only or relative cwd guess: the responding process must
        # identify the literal expected managed entrypoint in its argv.
        p=Path(args[0])
        if not p.is_absolute() or p.resolve(strict=True)!=main.resolve(strict=True):return False
        if core.resolve(strict=True)!=core or main.resolve(strict=True)!=main or server.resolve(strict=True)!=server:return False
        if server.stat().st_size>2*1024*1024:return False
        return hashlib.sha256(server.read_bytes()).hexdigest()==TARGETED_SERVER_SHA
    except (OSError,ValueError,TypeError,AttributeError,RuntimeError):return False

def cancel_prompt(app,port,ident,*,owned=lambda:True,session_factory=requests.Session):
    """Delete only an exact pending prompt, and interrupt only a verified active prompt.

    With an unknown backend, stop local waiting and let an active server-side
    prompt complete rather than send an unqualified interrupt.
    """
    if type(port) is not int or port not in PORTS or not isinstance(ident,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',ident):return 'invalid'
    def current():
        try:return owned() is True
        except (OSError,ValueError,RuntimeError,TypeError,AttributeError):return False
    if not current():return 'stale'
    base=f'http://127.0.0.1:{port}'
    try:
        with session_factory() as client:
            client.trust_env=False
            opts={'timeout':(.5,2),'allow_redirects':False}
            if not current():return 'stale'
            deletion=client.post(base+'/queue',json={'delete':[ident]},**opts);deletion.raise_for_status()
            queue=client.get(base+'/queue',**opts);queue.raise_for_status();value=queue.json()
            if not isinstance(value,dict):return 'pending-only'
            running=value.get('queue_running')
            if not isinstance(running,list) or not any(isinstance(row,(list,tuple)) and len(row)>1 and row[1]==ident for row in running):return 'pending-only'
            if not current():return 'stale'
            stats=client.get(base+'/system_stats',**opts);stats.raise_for_status()
            if not current():return 'stale'
            if not _supports_targeted(app,stats.json()):return 'active-unverified'
            # The server rechecks identity in its handler. Never use a global
            # interrupt even if a previous client-side snapshot matched.
            response=client.post(base+'/interrupt',json={'prompt_id':ident},**opts);response.raise_for_status()
            return 'targeted-requested'
    except (requests.RequestException,OSError,ValueError,TypeError,KeyError,AttributeError):return 'pending-only'


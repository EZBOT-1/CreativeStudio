"""Cancel only subprocesses created for this app's active job."""
import subprocess,os,threading
from contextlib import contextmanager
from pathlib import Path
from worker_environment import worker_environment

class Cancelled(RuntimeError):pass

_workers=set()
_worker_lock=threading.Lock()
_shutting_down=False

def app_is_closing():
    import sys
    event=getattr(sys.modules.get('__main__'),'shutdown_requested',None)
    return _shutting_down or bool(event and event.is_set())


def shutdown_workers():
    global _shutting_down
    with _worker_lock:
        _shutting_down=True
        workers=list(_workers)
    import sys
    cache=sys.modules.get("trellis_persistent_service")
    if cache is not None:cache.shutdown()
    for process in workers:
        stop_process(process)

def stop_process(process):
    if process.poll() is not None:return
    if os.name=='nt':
        subprocess.run([str(Path(os.environ.get('WINDIR','C:/Windows'))/'System32/taskkill.exe'),'/PID',str(process.pid),'/T','/F'],capture_output=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    else:process.terminate()

@contextmanager
def managed_process(args,event,cwd=None,env=None,stdout=None,stdin=None):
    with _worker_lock:
        if _shutting_down or event.is_set():
            raise Cancelled()
        process = subprocess.Popen([str(a) for a in args], cwd=cwd, env=worker_environment(args,env), stdin=stdin, stdout=stdout,
                                   stderr=subprocess.STDOUT,
                                   creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        _workers.add(process)
    try:
        yield process
    finally:
        try:
            if process.poll() is None:
                try:
                    stop_process(process)
                except OSError:
                    pass
            if process.poll() is None:
                # Use our original process handle if Windows blocks taskkill.
                process.kill()
            process.wait(timeout=10)
        finally:
            with _worker_lock:
                _workers.discard(process)

def run(args,event,cwd=None,timeout=3600,env=None,on_poll=None):
    import time
    if event.is_set():raise Cancelled('Cancelled')
    with _worker_lock:
        if _shutting_down:raise Cancelled('Creative Studio is closing.')
        process=subprocess.Popen([str(a) for a in args],cwd=cwd,env=worker_environment(args,env),stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8',errors='replace',creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        _workers.add(process)
    deadline=time.monotonic()+timeout
    try:
        while True:
            if event.is_set():stop_process(process);raise Cancelled('Cancelled')
            if time.monotonic()>deadline:stop_process(process);raise TimeoutError('The job exceeded its time limit')
            try:
                stdout,stderr=process.communicate(timeout=.5)
                if event.is_set():raise Cancelled('Cancelled')
                return subprocess.CompletedProcess(args,process.returncode,stdout,stderr)
            except subprocess.TimeoutExpired:
                if on_poll is not None:
                    on_poll()
    finally:
        try:
            if process.poll() is None:stop_process(process)
        finally:
            with _worker_lock:_workers.discard(process)

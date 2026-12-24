"""Windows codec-free, hash-pinned child; it receives approved read-only handles over private pipes."""
import ctypes
from ctypes import wintypes
from contextlib import contextmanager
import hashlib,json,os,queue,re,secrets,subprocess,threading,time
from pathlib import Path
from rtc_direct_contract import DirectUnavailable,FILE_LIMIT
from phone_pairings import _regular_local

TOKEN=re.compile(r'[A-Za-z0-9_-]{24}')
ARTIFACT=re.compile(r'[A-Za-z0-9_-]{27}')
# Set by verified reproducible build finalization, never a browser-provided path/hash.
from rtc_pion_pin import HELPER_SHA256

@contextmanager
def locked_helper(app):
    import msvcrt,stat
    app=Path(app).resolve(strict=True)
    target=app/'assets'/'phone-direct'/'CreativeStudioDirectTransfer.exe'
    _regular_local(target,directory=False)
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.CreateFileW.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,ctypes.c_void_p,
                                wintypes.DWORD,wintypes.DWORD,wintypes.HANDLE]
    kernel.CreateFileW.restype=wintypes.HANDLE
    kernel.GetFinalPathNameByHandleW.argtypes=[wintypes.HANDLE,wintypes.LPWSTR,wintypes.DWORD,wintypes.DWORD]
    kernel.GetFinalPathNameByHandleW.restype=wintypes.DWORD
    kernel.CloseHandle.argtypes=[wintypes.HANDLE];kernel.CloseHandle.restype=wintypes.BOOL
    # Keep the same verified image read-locked until CreateProcess has loaded it.
    # No user-supplied executable path; no file-sharing mode that allows writes/deletes.
    handle=kernel.CreateFileW(str(target),0x80000000,1,None,3,0x00200000,None)
    if not handle or handle==ctypes.c_void_p(-1).value:
        raise DirectUnavailable('The optional direct-transfer component could not be verified.')
    try:
        buffer=ctypes.create_unicode_buffer(32768)
        count=kernel.GetFinalPathNameByHandleW(handle,buffer,len(buffer),0)
        final=buffer.value
        if not 0<count<len(buffer) or not final.startswith(chr(92)*2+'?'+chr(92)) or Path(final[4:])!=target:
            raise DirectUnavailable('The optional direct-transfer component could not be verified.')
        fd=msvcrt.open_osfhandle(handle,os.O_RDONLY|os.O_BINARY)
        handle=None  # owned by fd
        with os.fdopen(fd,'rb') as image:
            info=os.fstat(image.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or not 0<info.st_size<24_000_000
                    or hashlib.file_digest(image,'sha256').hexdigest()!=HELPER_SHA256):
                raise DirectUnavailable('The optional direct-transfer component could not be verified.')
            yield target
    finally:
        if handle:kernel.CloseHandle(handle)

def approved_helper(app):
    with locked_helper(app) as target:return target

def child_handle(stream,proc):
    import msvcrt
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.GetCurrentProcess.restype=wintypes.HANDLE
    kernel.DuplicateHandle.argtypes=[wintypes.HANDLE,wintypes.HANDLE,wintypes.HANDLE,
        ctypes.POINTER(wintypes.HANDLE),wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
    kernel.DuplicateHandle.restype=wintypes.BOOL
    dup=wintypes.HANDLE()
    if not kernel.DuplicateHandle(kernel.GetCurrentProcess(),msvcrt.get_osfhandle(stream.fileno()),int(proc._handle),ctypes.byref(dup),0,False,2):
        raise DirectUnavailable('This file could not be released to the direct-transfer worker.')
    return dup.value

class PionBroker:
    file_limit=FILE_LIMIT
    def __init__(self,app):
        self.app=app;self.target=approved_helper(app)
        self.proc=None;self.session=None;self.lock=threading.RLock()
        self.closed=False;self.started=0

    def _emit(self,child,data):
        raw=json.dumps(data,separators=(',',':'),ensure_ascii=True).encode()+b'\n'
        if len(raw)>50000:raise DirectUnavailable('The direct signaling request is too large.')
        child.stdin.write(raw);child.stdin.flush()

    def _stop_child(self,child,session):
        try:
            if child.stdin and not child.stdin.closed:child.stdin.close()
        except OSError:pass
        try:child.wait(timeout=2)
        except subprocess.TimeoutExpired:
            child.kill()
            try:child.wait(timeout=2)
            except subprocess.TimeoutExpired:pass
        try:
            if child.stdout and not child.stdout.closed:child.stdout.close()
        except OSError:pass
        with self.lock:
            if self.proc is child:self.proc=None;self.session=None

    def _open(self):
        # No tokens, home config, PATH lookup, certificate overrides, extra ports, or child Profile.
        env={k:os.environ[k] for k in ('SystemRoot','WINDIR','SYSTEMDRIVE','PROCESSOR_ARCHITECTURE') if k in os.environ}
        with locked_helper(self.app) as target:
            return subprocess.Popen([str(target),'--worker'],
                cwd=target.parent,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                close_fds=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))

    def _read(self,child,sink):
        try:
            while True:
                raw=child.stdout.readline(52000)
                if not raw or len(raw)>51000 or not raw.endswith(b'\n'):break
                message=json.loads(raw)
                if not isinstance(message,dict):break
                sink.put(message,timeout=1)
        except (ValueError,OSError,queue.Full):pass
        finally:
            try:sink.put_nowait({'event':'exited'})
            except queue.Full:pass

    def _next(self,sink,until,valid):
        while time.monotonic()<until and valid():
            try:return sink.get(timeout=.15)
            except queue.Empty:pass
        raise DirectUnavailable('The direct route was interrupted or unavailable.')

    def _monitor(self,child,sink,session,valid):
        try:
            event=self._next(sink,time.monotonic()+241,valid)
            if event.get('id')!=session or event.get('event') not in {'finished','failed'}:
                raise DirectUnavailable('The transfer connection was closed.')
        except DirectUnavailable:pass
        finally:self._stop_child(child,session)

    def start(self,body,artifact,valid):
        if not isinstance(body,dict) or type(body.get('stun')) is not bool:
            raise DirectUnavailable('Choose whether to use direct address discovery first.')
        ident,sdp=body.get('artifact'),body.get('sdp')
        if not isinstance(ident,str) or not ARTIFACT.fullmatch(ident) or not isinstance(sdp,str) or not sdp.isascii() or not 0<len(sdp)<=24000:
            raise DirectUnavailable('Choose a current generated file and direct connection.')
        selected=None;child=None;session=None
        try:
            with self.lock:
                if self.closed or not valid():raise DirectUnavailable('The paired browser is no longer authorized.')
                if self.proc or time.monotonic()-self.started<3:
                    raise DirectUnavailable('Wait for the current transfer or try again.')
                selected=artifact(ident)
                if not selected:raise DirectUnavailable('This file is no longer available.')
                path,stream=selected
                session=secrets.token_urlsafe(18);proof=secrets.token_hex(24)
                sink=queue.Queue(maxsize=6)
                child=self._open()
                self.proc=child;self.session=session;self.started=time.monotonic()
                threading.Thread(target=self._read,args=(child,sink),name='Studio direct pipe',daemon=True).start()
            until=time.monotonic()+15
            if self._next(sink,min(until,time.monotonic()+4),valid)!={'event':'ready','version':1}:
                raise DirectUnavailable('The direct-transfer component could not start.')
            self._emit(child,{'op':'start','id':session,'proof':proof,'name':Path(path).name,
                              'handle':child_handle(stream,child),'sdp':sdp,'stun':body['stun']})
            stream.close();selected=None
            response=self._next(sink,until,valid)
            answer=response.get('sdp')
            if response.get('id')!=session or response.get('event')!='answer' or not isinstance(answer,str) or not 0<len(answer)<=24000:
                raise DirectUnavailable('Direct connection was unavailable. The file was not sent through the relay.')
            threading.Thread(target=self._monitor,args=(child,sink,session,valid),name='Studio direct lifecycle',daemon=True).start()
            return {'transfer':session,'proof':proof,'sdp':answer}
        except (OSError,RuntimeError,ValueError,TypeError) as err:
            if child is not None:self._stop_child(child,session)
            if isinstance(err,DirectUnavailable):raise
            raise DirectUnavailable('Direct Transfer was unavailable. No relay fallback was started.') from None
        finally:
            if selected:selected[1].close()

    def cancel(self,key):
        if not isinstance(key,str) or not TOKEN.fullmatch(key):return False
        with self.lock:
            child=self.proc
            if not child or self.closed or key!=self.session:return False
            try:self._emit(child,{'op':'cancel','id':key})
            except (OSError,ValueError,RuntimeError):pass
        return True

    def invalidate(self):
        with self.lock:
            child=self.proc;session=self.session
            if child and session and not self.closed:
                try:self._emit(child,{'op':'cancel','id':session})
                except (OSError,ValueError,RuntimeError):pass
    def close(self):
        with self.lock:
            if self.closed:return
            self.closed=True;child=self.proc;session=self.session
        if child:self._stop_child(child,session)

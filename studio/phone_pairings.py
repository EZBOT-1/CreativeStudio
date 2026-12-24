"""Current-user-protected durable pairing records, never raw phone tokens."""
from pathlib import Path
import ctypes,hashlib,hmac,json,os,re,secrets,stat,threading,time,uuid

VALIDITY=30*24*60*60
LOCK=threading.RLock()
TOKEN=re.compile(r'[A-Za-z0-9_-]{43}')

def _protect(data,decrypt=False):
    if os.name!='nt':raise OSError('Secure pairing storage is only available on Windows.')
    import ctypes.wintypes as w
    class Blob(ctypes.Structure):
        _fields_=[('size',w.DWORD),('data',ctypes.POINTER(ctypes.c_ubyte))]
    buf=ctypes.create_string_buffer(data)
    inp=Blob(len(data),ctypes.cast(buf,ctypes.POINTER(ctypes.c_ubyte)));out=Blob()
    crypt=ctypes.WinDLL('crypt32',use_last_error=True)
    # CurrentUser DPAPI; deny any key-recovery UI or fallback to machine scope.
    fn=crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    fn.argtypes=[ctypes.POINTER(Blob),ctypes.c_void_p,ctypes.POINTER(Blob),ctypes.c_void_p,
                 ctypes.c_void_p,w.DWORD,ctypes.POINTER(Blob)]
    fn.restype=w.BOOL
    if not fn(ctypes.byref(inp),None,None,None,None,1,ctypes.byref(out)):
        raise OSError('Windows could not protect the phone pairing data.')
    libc=ctypes.WinDLL('kernel32',use_last_error=True)
    libc.LocalFree.argtypes=[ctypes.c_void_p];libc.LocalFree.restype=ctypes.c_void_p
    try:return ctypes.string_at(out.data,out.size)
    finally:libc.LocalFree(out.data)

def _regular_local(path, *, directory):
    if not path.is_absolute() or str(path).startswith(('\\\\','//')) or path.resolve(strict=True)!=path:
        raise ValueError('Phone pairing storage must use a local folder.')
    for p in (path,*path.parents):
        f=p.lstat()
        if stat.S_ISLNK(f.st_mode) or getattr(f,'st_file_attributes',0)&getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',1024):
            raise ValueError('Redirected phone pairing storage is not supported.')
    if not (path.is_dir() if directory else path.is_file()):
        raise ValueError('Local phone pairing storage is unavailable.')

def _hash(value):return hashlib.sha256(value.encode('ascii')).hexdigest()

class Pairings:
    def __init__(self,path=None,create=True):
        if os.name!='nt':raise OSError('Secure pairing storage is only available on Windows.')
        base=Path(os.environ.get('LOCALAPPDATA',''))
        if path is None:
            _regular_local(base,directory=True)
            home=base/'CreativeStudio Phone Pairings'
            if create:home.mkdir(exist_ok=True)
            path=home/'paired-device.dat'
        self.path=Path(path)
        _regular_local(self.path.parent,directory=True)
        if self.path.exists():_regular_local(self.path,directory=False)
    def _read(self):
        if not self.path.exists():return {}
        _regular_local(self.path,directory=False)
        with self.path.open('rb') as handle:data=handle.read(65537)
        if not data or len(data)>65536:raise ValueError('Invalid phone pairing record.')
        result=json.loads(_protect(data,True))
        if not isinstance(result,dict) or result.get('version')!=1 or not isinstance(result.get('devices'),dict):
            raise ValueError('Invalid phone pairing record.')
        devices=result['devices']
        if len(devices)>12 or any(not isinstance(row,dict) or type(row.get('expires')) is not int or
                                 not isinstance(row.get('peer'),str) or not re.fullmatch('[a-f0-9]{64}',str(row.get('hash','')))
                                 for row in devices.values()):
            raise ValueError('Invalid phone pairing record.')
        return {key:value for key,value in devices.items() if value['expires']>int(time.time())}
    def _write(self,rows):
        _regular_local(self.path.parent,directory=True)
        if self.path.exists():_regular_local(self.path,directory=False)
        payload=_protect(json.dumps({'version':1,'devices':rows},separators=(',',':')).encode())
        temp=self.path.with_name('.new-'+uuid.uuid4().hex)
        try:
            with temp.open('xb') as handle:
                handle.write(payload);handle.flush();os.fsync(handle.fileno())
            os.replace(temp,self.path)
        finally:
            if temp.exists():temp.unlink()
    def issue(self,origin,peer):
        with LOCK:
            rows=self._read()
            if len(rows)>=12 and origin not in rows:rows.pop(min(rows,key=lambda key:rows[key]['expires']))
            raw=secrets.token_urlsafe(32)
            expires=int(time.time())+VALIDITY
            rows[origin]={'hash':_hash(raw),'expires':expires,'peer':peer}
            self._write(rows)
            return raw,expires
    def renew(self,origin,peer,raw):
        if not isinstance(raw,str) or not TOKEN.fullmatch(raw):return None
        with LOCK:
            rows=self._read()
            row=rows.get(origin)
            if not row or row['peer']!=peer or not hmac.compare_digest(row['hash'],_hash(raw)):return None
            next_token=secrets.token_urlsafe(32)
            row['hash']=_hash(next_token)
            self._write(rows)
            return next_token,row['expires']
    def expiry(self,origin=None):
        with LOCK:
            rows=self._read()
            return rows.get(origin,{}).get('expires',0) if origin else max((row['expires'] for row in rows.values()),default=0)
    def revoke(self,origin=None):
        with LOCK:
            if not self.path.exists():return
            rows=self._read()
            if origin is None or origin in rows:
                if origin is None:rows.clear()
                else:rows.pop(origin)
                self._write(rows)

def model_preference_scope(origin, *, reset=False):
    """Private opaque preference namespace, independent of auth cookies and model IDs."""
    if not isinstance(origin,str) or not 0<len(origin)<=320:
        raise ValueError('Invalid phone preference origin.')
    with LOCK:
        home=Pairings().path.parent
        target=home/'model-preference-scopes.dat'
        rows={}
        if target.exists():
            _regular_local(target,directory=False)
            with target.open('rb') as f: raw=f.read(32769)
            if not raw or len(raw)>32768:raise ValueError('Invalid phone preference scopes.')
            rows=json.loads(_protect(raw,True))
            if not isinstance(rows,dict) or len(rows)>12 or any(not TOKEN.fullmatch(str(v)) for v in rows.values()):
                raise ValueError('Invalid phone preference scopes.')
        if origin in rows and not reset:return rows[origin]
        rows.pop(origin,None)
        if len(rows)>=12:rows.pop(next(iter(rows)))
        value=rows[origin]=secrets.token_urlsafe(32)
        temp=home/('.new-model-scope-'+uuid.uuid4().hex)
        try:
            data=_protect(json.dumps(rows,separators=(',',':')).encode())
            with temp.open('xb') as f:f.write(data);f.flush();os.fsync(f.fileno())
            os.replace(temp,target)
        finally:
            if temp.exists():temp.unlink()
        return value

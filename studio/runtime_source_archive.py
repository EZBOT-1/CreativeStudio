"""Optional exact source archive resolution. No network or installed-file mutation."""
from pathlib import Path
import hashlib
PINS = {'blip-inference.zip': (321321, 'd66e368ff6aa317b13dc30f08c48ea683e7994125ae64860e589cc26f408ce9e'), 'source-ace.zip': (2170537, '1ed9dc986c5a26b17b4ebed69d8dcc3576faf696d43e46a1712d5e086f47b663'), 'source-breeze.zip': (45031, '4a01c2eacca31eabe14bb654b3f50c7922ca09d97613fd0a914516f0c80c31b4'), 'source-triposr.zip': (30109, '8380c94d343eb40bedb4e209b568bc8f54e12b9e0a8c122594278c9326b5fc8c'), 'source-unirig.zip': (199592, '0015fc1d6b47747abc6fe48853de44f9eb62e614c4c0b175beeb518ff6ddd1c5')}
def _stamp(p):
    s=p.stat();return (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)
def _safe_candidate(root,p):
    try:
        return p.is_file() and p.resolve(strict=True)==p and all(not q.is_symlink() and not (getattr(q.lstat(),'st_file_attributes',0)&0x400) for q in (p,*[q for q in p.parents if q.is_relative_to(root)]))
    except OSError:return False
def _load(app,name,check):
    if name not in PINS:raise ValueError('Unknown optional source archive')
    size,digest=PINS[name];app=Path(app).resolve();root=app.parent
    candidates=(app/'assets'/name,root/'Runtimes'/'SourceArchives'/name)
    for p in candidates:
        check()
        if not _safe_candidate(root,p):continue
        try:
            before=_stamp(p)
            if before[2]!=size:continue
            h=hashlib.sha256();data=bytearray()
            with p.open('rb') as f:
                while len(data)<size:
                    check();block=f.read(min(1024*1024,size-len(data)))
                    if not block:break
                    h.update(block);data.extend(block)
                if f.read(1):continue
            if len(data)==size and h.hexdigest()==digest and _stamp(p)==before and _safe_candidate(root,p):return p,bytes(data)
        except OSError:continue
    raise RuntimeError('Optional source archive '+name+' is missing or does not match its reviewed SHA-256. Use an existing licensed compatible installation, or place an independently obtained exact archive in Runtimes/SourceArchives beside the CreativeStudio application folder. No automatic substitution or download. See BUILD.md for source and requirements.')
def archive(app,name,check=lambda:None):return _load(app,name,check)[0]
def read_archive(app,name,check=lambda:None):return _load(app,name,check)[1]
def available(app,name):
    try:archive(app,name);return True
    except (OSError,RuntimeError,ValueError):return False

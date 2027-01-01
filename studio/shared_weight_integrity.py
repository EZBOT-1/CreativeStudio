"""Bounded local checkpoint reuse integrity helpers. No model loads or network."""
from pathlib import Path
import hashlib,os,re,shutil,stat,uuid
from job_control import Cancelled
BLOCK=8*1024**2
def _event(event):
 if event is not None and event.is_set():raise Cancelled('Canceled local model reuse')
def _safe(path,folder=False):
 p=Path(path).absolute()
 if '..' in p.parts or str(p).startswith(('\\\\','//')) or p.resolve(strict=True)!=p:
  raise ValueError('Unapproved redirected local model path')
 for part in (p,*p.parents):
  st=part.lstat()
  if part.is_symlink() or getattr(st,'st_file_attributes',0)&0x400:raise ValueError('Unapproved redirected local model path')
 st=p.stat()
 if not (stat.S_ISDIR(st.st_mode) if folder else stat.S_ISREG(st.st_mode)):raise ValueError('Incorrect local model path type')
 return p
def _stamp(st):return (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns)
def _expected(file):
 size=file.get('size');digest=file.get('sha256')
 if type(size) is not int or size<=0 or not isinstance(digest,str) or not re.fullmatch('[a-f0-9]{64}',digest):raise ValueError('Exact reviewed weight pin required')
 return size,digest
def _permission(check):
 if check is not None and not check():raise PermissionError('Connected model library is no longer approved.')
def verify_stamp(path,file,event=None,check=None):
 size,digest=_expected(file);p=_safe(path);before=_stamp(p.stat());h=hashlib.sha256()
 if before[2]!=size:return None
 _event(event);_permission(check)
 with p.open('rb') as src:
  if _stamp(os.fstat(src.fileno()))!=before:return None
  while True:
   _event(event);_permission(check);data=src.read(BLOCK)
   if not data:break
   h.update(data)
  if _stamp(os.fstat(src.fileno()))!=before:return None
 _event(event);_permission(check)
 if _stamp(_safe(p).stat())!=before or h.hexdigest()!=digest:return None
 return before
def _copy_checked(source,temp,file,event,check=None):
 size,digest=_expected(file);p=_safe(source);before=_stamp(p.stat());h=hashlib.sha256()
 if before[2]!=size:return None
 if shutil.disk_usage(temp.parent).free<size+64*1024**2:return None
 _event(event);_permission(check)
 with p.open('rb') as src,temp.open('xb') as dst:
  if _stamp(os.fstat(src.fileno()))!=before:return None
  total=0
  while True:
   _event(event);_permission(check);data=src.read(BLOCK)
   if not data:break
   total+=len(data)
   if total>size:return None
   h.update(data);dst.write(data)
  if _stamp(os.fstat(src.fileno()))!=before:return None
 _event(event);_permission(check)
 if total!=size or h.hexdigest()!=digest or _stamp(_safe(p).stat())!=before:return None
 # Verify actual staged disk bytes, not only bytes read from source.
 result=verify_stamp(temp,file,event,check)
 if result is None or _stamp(_safe(p).stat())!=before:return None
 return result
def _publish(temp,dest,expected,event=None,check=None):
 _safe(dest.parent,folder=True);_event(event);_permission(check)
 if _stamp(_safe(temp).stat())!=expected:raise ValueError('Verified staged weight changed')
 if dest.exists() or dest.is_symlink():return False
 # Non-replacing atomic publication for both Windows and POSIX.
 if os.name=='nt':temp.rename(dest)
 else:os.link(temp,dest)
 return True
def reuse_exact(source,dest,file,event,external_check=None):
 source=_safe(source);dest=Path(dest).absolute();_safe(dest.parent,folder=True)
 if dest.exists() or dest.is_symlink() or source==dest:return False
 temp=dest.with_name('.studio-share-'+uuid.uuid4().hex)
 try:
  _event(event);_permission(external_check)
  if external_check is None:
   # Create a private link first; validate the actual linked inode bytes.
   try:os.link(source,temp)
   except OSError:
    stamp=_copy_checked(source,temp,file,event)
   else:
    stamp=verify_stamp(temp,file,event)
    if stamp is not None and _stamp(_safe(source).stat())!=stamp:stamp=None
  else:
   # Independent connected libraries must never share an inode.
   stamp=_copy_checked(source,temp,file,event,external_check)
  if stamp is None:return False
  return _publish(temp,dest,stamp,event,external_check)
 finally:temp.unlink(missing_ok=True)
def publish_scanned_managed(source,dest,stamp):
 """Background no-copy scan; reuse only exactly the immutable scanned stamp."""
 source=_safe(source);dest=Path(dest).absolute();_safe(dest.parent,folder=True)
 if _stamp(source.stat())!=stamp or dest.exists() or dest.is_symlink():return False
 temp=dest.with_name('.studio-share-'+uuid.uuid4().hex)
 try:
  os.link(source,temp)
  if _stamp(_safe(source).stat())!=stamp or _stamp(_safe(temp).stat())!=stamp:return False
  return _publish(temp,dest,stamp)
 finally:temp.unlink(missing_ok=True)

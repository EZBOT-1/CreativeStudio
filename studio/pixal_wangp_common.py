"""Shared CPU-only verification for the fixed standalone WanGP Pixal3D provider."""
from pathlib import Path
import base64,hashlib,json,os,stat,struct
PIN_SHA='c2ba00910410947f99a104d50588925a3c1b793e3a8a0985f6c4f3f0a2c10716'
PROFILE={'resolution':1536,'steps':12,'seed':42,'guidance_scale':7.5,'max_faces':500000}
REVISION='f1fcb1e169d86abfcefe6aeb72cd670c25090456'
PUBLISHER_REVISION='b20f6455b3ce47d983dc5c1865b6dd0a91f2a8d5'
STAGES={'Verifying Pixal3D files','Loading WanGP provider','Loading shape model','Encoding reference','Generating geometry','Decoding mesh','Exporting geometry','Complete'}
def safe_path(path,root=None,folder=False):
 p=Path(path)
 if not p.is_absolute() or '..' in p.parts or str(p).startswith(('\\\\','//')) or p.resolve(strict=True)!=p:
  raise ValueError('Pixal3D requires an original local file or folder.')
 if root is not None and not p.is_relative_to(root):raise ValueError('Pixal3D path escaped its approved folder.')
 for x in (p,*p.parents):
  info=x.lstat()
  if x.is_symlink() or getattr(info,'st_file_attributes',0)&0x400:raise ValueError('Pixal3D cannot use redirected files or folders.')
 if not (stat.S_ISDIR(p.lstat().st_mode) if folder else stat.S_ISREG(p.lstat().st_mode)):
  raise ValueError('Pixal3D required local file or folder missing.')
 return p
def sig(s):return (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)
def digest(path,*,git=False,prefix=b'',skip=0,check=lambda:None):
 path=Path(path);before=sig(path.stat());h=hashlib.sha1() if git else hashlib.sha256()
 if git:h.update(b'blob '+str(before[2]).encode()+b'\0')
 h.update(prefix)
 with path.open('rb') as f:
  if sig(os.fstat(f.fileno()))!=before:raise ValueError('Pixal3D file changed.')
  if skip:f.seek(skip)
  for block in iter(lambda:f.read(8*1024**2),b''):check();h.update(block)
  if sig(os.fstat(f.fileno()))!=before:raise ValueError('Pixal3D file changed during verification.')
 if sig(path.stat())!=before:raise ValueError('Pixal3D file changed during verification.')
 return h.hexdigest()
def descriptor(path):
 path=safe_path(Path(path))
 if path.stat().st_size>1_000_000 or digest(path)!=PIN_SHA:raise ValueError('Reviewed Pixal3D descriptor changed.')
 p=json.loads(path.read_bytes())
 if p['source_revision']!=REVISION or p['publisher_revision']!=PUBLISHER_REVISION or p['profile']!=PROFILE:raise ValueError('Pixal3D profile descriptor mismatch.')
 return p
def header(path):
 with path.open('rb') as f:
  first=f.read(8);n=struct.unpack('<Q',first)[0]
  if not 2<=n<=2_000_000:raise ValueError('Invalid Pixal3D tensor header.')
  raw=f.read(n)
 if len(raw)!=n:raise ValueError('Incomplete tensor header.')
 return first+raw,json.loads(raw)
def validate_asset(path,row,check=lambda:None):
 p=safe_path(Path(path));size=p.stat().st_size
 if size==row['bytes']:
  digest_expected=row.get('sha256') or row.get('git_sha1')
  if digest(p,git='git_sha1' in row,check=check)!=digest_expected:raise ValueError('Pixal3D asset checksum mismatch: '+p.name)
  return 'exact'
 if row.get('compatible_header') and size==row['bytes']-32:
  official=base64.b64decode(row['compatible_header'],validate=True)
  n=struct.unpack('<Q',official[:8])[0]
  if len(official)!=8+n:raise ValueError('Bad reviewed decoder descriptor.')
  h=json.loads(official[8:]);local,l=header(p)
  if h.get('__metadata__')!={'format':'pt'} or l.get('__metadata__') is not None or {k:v for k,v in h.items() if k!='__metadata__'}!={k:v for k,v in l.items() if k!='__metadata__'}:raise ValueError('Decoder tensor schemas differ.')
  if digest(p,prefix=official,skip=len(local),check=check)!=row['sha256']:raise ValueError('Decoder payload differs from the reviewed publisher version.')
  return 'compatible-decoder-payload'
 raise ValueError('Pixal3D asset size mismatch: '+p.name)
def size_candidate(path,row):
 try:
  p=safe_path(Path(path));return p.stat().st_size==row['bytes'] or bool(row.get('compatible_header')) and p.stat().st_size==row['bytes']-32
 except (OSError,ValueError):return False

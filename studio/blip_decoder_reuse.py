"""BLIP decoder reuse from approved managed/connected roots.
Exact existing publisher pins; no redirected files, no silent replacement.
"""
import hashlib,os,shutil,uuid
from pathlib import Path
from job_control import Cancelled
from trellis_native_service import safe_path

PINS=(
 ('shape_dec_next_dc_f16c32_fp16','e3b718d3e43e4f8780e9a24ac6fff231811a67e3b058e336e10fe654c911d581','e46164e905de0e68328f5f4b1f128b8dac608d97'),
 ('tex_dec_next_dc_f16c32_fp16','97ea69addea2ecd9312910f5f548234665eef51c088386180b7cd5b258645e3c','e17107bef522e2aded7b3bc22ef421b57e16e779'),
 ('ss_dec_conv3d_16l8_fp16','1c76d4a40519aa2d711cc263a8404105231ac26db31d946bed48b84fee79009a','9f3affaf13ab29fe48105229da9fab72ea8de716'),
)
# Exact reviewed catalog sizes (also match original publisher pins).
SIZES={
 'shape_dec_next_dc_f16c32_fp16.json':678,
 'shape_dec_next_dc_f16c32_fp16.safetensors':948490494,
 'tex_dec_next_dc_f16c32_fp16.json':705,
 'tex_dec_next_dc_f16c32_fp16.safetensors':948458812,
 'ss_dec_conv3d_16l8_fp16.json':245,
 'ss_dec_conv3d_16l8_fp16.safetensors':147591972,
}
def present(root,sizes=None):
    """Cheap readiness check only; never label bytes hash-verified."""
    try:
        root=safe_path(Path(root).absolute(),folder=True)
        for name,size in (SIZES if sizes is None else sizes).items():
            p=safe_path(root/'decoders'/'ckpts'/name,root)
            if p.stat().st_size!=size:return False
        return True
    except (OSError,ValueError,RuntimeError):return False

def _event(event):
 if event.is_set():raise Cancelled('BLIP decoder verification canceled.')
def _stamp(info):return (info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns)
def _valid(path,sha,blob,event):
 _event(event)
 try:
  p=safe_path(path)
  before=_stamp(p.stat())
  if before[2]<=0:return False
  is_json=p.suffix=='.json'
  h=hashlib.sha1(b'blob '+str(before[2]).encode()+b'\0') if is_json else hashlib.sha256()
  with p.open('rb') as f:
   if _stamp(os.fstat(f.fileno()))!=before:return False
   for b in iter(lambda:f.read(4*1024**2),b''):
    _event(event);h.update(b)
   if _stamp(os.fstat(f.fileno()))!=before:return False
  return _stamp(p.stat())==before and h.hexdigest()==(blob if is_json else sha)
 except (OSError,ValueError,RuntimeError) as e:
  if isinstance(e,Cancelled):raise
  return False

def _materialize(source,out,sha,blob,event,external_check=None):
 """Managed same-volume hardlink; independent external library is always copied.
 Original sources remain unmodified. Win32 rename is non-replacing.
 """
 _event(event)
 safe_path(out.parent,folder=True)
 temp=out.with_name('.'+out.stem+'-'+uuid.uuid4().hex+out.suffix)
 def copy():
  if shutil.disk_usage(out.parent).free<source.stat().st_size+64*1024**2:
   raise OSError('Not enough storage to safely reuse the decoder.')
  with source.open('rb') as src,temp.open('xb') as dst:
   for b in iter(lambda:src.read(4*1024**2),b''):
    _event(event);dst.write(b)
 try:
  if external_check is not None:
   if not external_check():raise PermissionError('Connected decoder library is no longer approved.')
   copy()
  else:
   try:os.link(source,temp)
   except OSError:copy()
  if not _valid(temp,sha,blob,event):raise ValueError('Verified BLIP decoder changed while being reused.')
  _event(event)
  if external_check is not None and not external_check():raise PermissionError('Connected decoder library is no longer approved.')
  if out.exists() or out.is_symlink():raise FileExistsError('BLIP decoder target already exists; verify or repair explicitly.')
  if os.name=='nt':temp.rename(out)
  else:os.link(temp,out)
 finally:
  temp.unlink(missing_ok=True)

def ensure(app,root,event,fetch,report=lambda message:None,pins=PINS):
 from native_model_roots import approved_comfy_roots,REL_MODELS
 from model_storage import managed_folder,state
 from external_model_sources import is_external_file
 app=Path(app).absolute();root=Path(root).absolute()
 safe_path(root,folder=True)
 dest=root/'decoders'/'ckpts'
 for part in (root/'decoders',dest):
  _event(event)
  part.mkdir(exist_ok=True)
  safe_path(part,root,folder=True)
 roots=approved_comfy_roots(app)
 managed=set()
 try:managed.add(Path(managed_folder(app,REL_MODELS)).absolute())
 except (OSError,ValueError,RuntimeError):pass
 if not state(app).get('active'):managed.add(app.parent/'Models/ComfyUI')
 reused=[];downloaded=[];present=[]
 for name,sha,blob in pins:
  for ext in ('.json','.safetensors'):
   _event(event)
   out=dest/(name+ext)
   if out.exists() or out.is_symlink():
    if not _valid(out,sha,blob,event):raise ValueError('Incompatible installed BLIP decoder '+out.name+'. Repair the model files.')
    present.append(out.name);continue
   source=None;external_check=None
   for candidate in roots:
    _event(event)
    try:
     folder=safe_path(Path(candidate).absolute(),folder=True)
     trial=safe_path(folder/'Trellis2'/out.name,folder)
     check=None if folder in managed else lambda p=trial:is_external_file(app,p)
     if check is not None and not check():continue
     if _valid(trial,sha,blob,event):
      source=trial;external_check=check;break
    except (OSError,ValueError,RuntimeError) as e:
     if isinstance(e,Cancelled):raise
   if source is not None:
    report('Reusing verified existing decoder '+out.name)
    _materialize(source,out,sha,blob,event,external_check);reused.append(out.name)
   else:
    # Existing official download, only reached after all approved roots fail.
    model=('microsoft/TRELLIS-image-large','25e0d31ffbebe4b5a97464dd851910efc3002d96') if name.startswith('ss_') else ('microsoft/TRELLIS.2-4B','af44b45f2e35a493886929c6d786e563ec68364d')
    report('Downloading missing decoder '+out.name)
    fetch(dest.parent,*model,('ckpts',),only={'ckpts/'+out.name},report=report)
    if not _valid(out,sha,blob,event):raise ValueError('Incompatible downloaded BLIP decoder '+out.name)
    downloaded.append(out.name)
 return {'reused':reused,'downloaded':downloaded,'present':present}

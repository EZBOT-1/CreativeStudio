"""Bounded read-only inventory of explicitly connected and managed model roots.
Metadata alone is reference/candidate evidence, never inference readiness."""
import hashlib,json,os,re,threading,time,uuid
from pathlib import Path,PurePosixPath
from functools import lru_cache
from urllib.parse import quote
MAX_FILES=4000
MAX_DEPTH=5
MAX_REMOTE=12
MAX_RESPONSE=256*1024
AUTO_HASH_BUDGET=128*1024**2
MANUAL_HASH_BUDGET=12*1024**3
# A reviewed named checkpoint can exceed the normal per-scan budget.
# Only an explicit manual scan may read one such file, never above 48 GiB.
MANUAL_LARGE_FILE_LIMIT=48*1024**3
WEIGHTS={'.safetensors','.gguf','.onnx','.pt','.pth','.bin','.ckpt'}
CATEGORIES=('checkpoints','diffusion_models','unet','text_encoders','clip','clip_vision','vae','loras','controlnet','embeddings','upscale_models','model_patches','background_removal','geometry_estimation','ultratex','Trellis2','Pixal3D-GGUF','VecShape_int8','facebook','dinov3_vitl16','Ruicheng','audio_encoders','latent_upscale_models')
class StaleScan(Exception):pass

def safe(path,root):
 try:
  return path.resolve(strict=True)==path and path.is_relative_to(root) and not any(getattr(p.lstat(),'st_file_attributes',0)&0x400 or p.is_symlink() for p in (path,*path.parents) if p.is_relative_to(root))
 except (OSError,RuntimeError):return False

def name_ok(value):
 if not isinstance(value,str) or not 0<len(value)<=512 or any(ord(c)<32 for c in value):return False
 value=value.replace('\\','/')
 p=PurePosixPath(value)
 return not p.is_absolute() and '..' not in p.parts and ':' not in value and p.suffix.lower() in WEIGHTS

def signature(path):
 s=path.stat();return [s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns]

def reviewed(app):
 index={}
 for filename,key in (('comfy-catalog.json','template_files'),('pixel-models.json','files')):
  try:items=json.loads((Path(app)/'assets'/filename).read_text(encoding='utf-8-sig'))
  except (OSError,ValueError):continue
  for item in items:
   if item.get('gated') or item.get('gated_repo'):continue
   for row in item.get(key,[]):
    name=row.get('destination_name');size=row.get('size');digest=row.get('sha256')
    if not name_ok(name) or type(size) is not int or size<=0 or not re.fullmatch('[a-f0-9]{64}',str(digest)):continue
    ident=(size,Path(name.replace('\\','/')).suffix.lower())
    index.setdefault(ident,[]).append({'name':item.get('name',item.get('id','Model')),'id':item.get('id',''),'filename':name.replace('\\','/'),'directory':row.get('directory',''),'sha256':digest})
 # Standalone Pixal pins are not all in the Comfy catalog. Accept only the
 # exact reviewed descriptor, and only SHA-256-addressable weight files.
 try:
  from pixal_wangp_common import descriptor
  assets=descriptor((Path(app)/'assets/pixal-wangp-pins.json').absolute())['assets']
 except (OSError,ValueError,RuntimeError,KeyError,TypeError):assets={}
 for name,row in assets.items():
  if not name_ok(name) or not isinstance(row,dict):continue
  size=row.get('bytes');digest=row.get('sha256');name=name.replace(chr(92),'/');p=PurePosixPath(name)
  if type(size) is not int or size<=0 or not re.fullmatch('[a-f0-9]{64}',str(digest)):continue
  item={'name':'Pixal3D via WanGP (Standalone 1536 Geometry)','id':'pixal-wangp-1536','filename':name,'directory':str(p.parent) if len(p.parts)>1 else '','sha256':digest}
  bucket=index.setdefault((size,p.suffix.lower()),[])
  if item not in bucket:bucket.append(item)
 return index

@lru_cache(maxsize=16)
def _reviewed_categories(app,stamp):
 # Only reviewed manifest directory names can extend ComfyUI categories.
 # The stamp invalidates this small metadata cache when the assets change.
 categories=set(CATEGORIES)
 for group in reviewed(Path(app)).values():
  for item in group:
   parts=PurePosixPath(str(item['directory']).replace(chr(92),'/')).parts
   if parts and re.fullmatch('[A-Za-z0-9_. -]{1,80}',parts[0]) and parts[0] not in ('.','..'):categories.add(parts[0])
 return frozenset(categories)

def reviewed_categories(app):
 root=Path(app).absolute();stamp=[]
 for name in ('comfy-catalog.json','pixel-models.json','pixal-wangp-pins.json'):
  try:stamp.append(tuple(signature(root/'assets'/name)))
  except OSError:stamp.append(None)
 return _reviewed_categories(str(root),tuple(stamp))

def external_scopes(app,categories=None):
 """Shared search boundary: top-level weights and approved category trees."""
 from external_model_sources import rows
 if categories is None:categories=reviewed_categories(app)
 for row in rows(app):
  if not row['available'] or row['kind'] not in ('comfyui','forge'):continue
  root=Path(row['path'])
  if not safe(root,root):continue
  yield row,root,'@root'
  for cat in sorted(set(row['categories']) | (categories if row['kind']=='comfyui' else set())):
   loc=root/cat
   if loc.is_dir() and safe(loc,root):yield row,loc,cat

def roots(app):
 from model_storage import managed_folder
 result=[]
 categories=reviewed_categories(app)
 try:
  managed=managed_folder(app,'ComfyUI_windows_portable/ComfyUI/models').resolve(strict=True)
  if safe(managed,managed):result.append(('managed','Creative Studio ComfyUI',managed,'@root'))
  for cat in sorted(categories):
   loc=managed/cat
   if loc.is_dir() and safe(loc,managed):result.append(('managed','Creative Studio ComfyUI',loc,cat))
 except (OSError,RuntimeError):pass
 for row,loc,cat in external_scopes(app,categories):
  result.append((row['id'],row['kind'],loc,cat))
 return result

def bounded_files(root,limit,check):
 count=0
 for directory,dirs,files in os.walk(root,followlinks=False):
  check();base=Path(directory)
  if len(base.relative_to(root).parts)>=MAX_DEPTH:dirs[:]=[]
  else:dirs[:]=[x for x in dirs if not x.startswith('.') and safe(base/x,root)]
  for name in files:
   check()
   if count>=limit:return
   path=base/name
   if path.suffix.lower() not in WEIGHTS or not safe(path,root):continue
   count+=1;yield path

def top_level_weights(root,limit,check):
 # Some standalone checkpoints sit directly inside an approved model root.
 # Never recurse this pass or traverse symlinks/junctions; category scans
 # retain their existing independent depth and global file/hash budgets.
 count=0
 with os.scandir(root) as entries:
  for entry in entries:
   check()
   if count>=limit:break
   p=Path(entry.path)
   if p.suffix.lower() not in WEIGHTS or not entry.is_file(follow_symlinks=False) or not safe(p,root):continue
   count+=1;yield p

def read_cache(app):
 try:
  p=Path(app)/'connected-model-inventory-cache.json'
  if p.stat().st_size>2*1024**2:return {}
  result=json.loads(p.read_text(encoding='utf8'))
  return result if isinstance(result,dict) else {}
 except (OSError,ValueError):return {}

def write_cache(app,data):
 p=Path(app)/'connected-model-inventory-cache.json';temp=p.with_name('.connected-model-inventory-'+uuid.uuid4().hex+'.tmp')
 # App-owned state only; never write to model or connection roots.
 try:
  with temp.open('x',encoding='utf8') as f:json.dump(data,f,separators=(',',':'))
  temp.replace(p)
 finally:temp.unlink(missing_ok=True)

def hash_file(path,sig,check,progress=lambda done:None):
 h=hashlib.sha256();done=0
 check();progress(0)
 with path.open('rb') as f:
  while True:
   check();block=f.read(4*1024**2)
   if not block:break
   check();h.update(block);done+=len(block);progress(done)
 check()
 if signature(path)!=sig:return None
 return h.hexdigest()

def remote_inventory(profiles,check,client_factory=None):
 import requests
 factory=client_factory or requests.Session
 result=[]
 for row in [r for r in profiles if r.get('kind')=='comfyui'][:MAX_REMOTE]:
  check();port=row.get('port')
  if row.get('kind')!='comfyui' or row.get('mode') not in ('builtin','connect') or type(port) is not int or not 1024<=port<=65535:continue
  origin='http://127.0.0.1:'+str(port)
  entry={'connection':row.get('id'),'name':row.get('name','ComfyUI'),'endpoint':origin,'status':'unavailable','files':[]}
  try:
   with factory() as client:
    client.trust_env=False
    def get(path):
     check()
     with client.get(origin+path,stream=True,timeout=(1,2),allow_redirects=False) as r:
      if r.status_code!=200:raise ValueError('Unavailable endpoint')
      data=b''
      for chunk in r.iter_content(16384):
       check();data+=chunk
       if len(data)>MAX_RESPONSE:raise ValueError('Model inventory response too large')
      out=json.loads(data)
      if not isinstance(out,list):raise ValueError('Invalid model inventory')
      return out
    categories=[cat for cat in get('/models') if cat in CATEGORIES][:len(CATEGORIES)]
    for cat in categories:
     for name in get('/models/'+quote(cat,safe='')):
      if name_ok(name) and len(entry['files'])<MAX_FILES:entry['files'].append({'name':name,'category':cat,'status':'reference-only'})
    entry['status']='advertised'
  except (OSError,ValueError,requests.RequestException):pass
  result.append(entry)
 return result

def scan(app,profiles,manual=False,check=lambda:None,root_provider=roots,remote_provider=remote_inventory,progress=lambda value:None,cache_commit=None):
 cache=read_cache(app);next_cache={};index=reviewed(app);limit=MAX_FILES;budget=MANUAL_HASH_BUDGET if manual else AUTO_HASH_BUDGET
 large_used=False;large_deferred=0;large_unavailable=0;hash_bytes_requested=0
 records=[];totals={'installed-verified':0,'reusable-verified':0,'candidate':0,'incompatible':0,'reference-only':0}
 names={(Path(v['filename']).name.casefold(),suffix):size for (size,suffix),vs in index.items() for v in vs}
 seen=set()
 for source,label,root,category in root_provider(app):
  if limit<=0:break
  for p in (top_level_weights(root,limit,check) if category=='@root' else bounded_files(root,limit,check)):
   limit-=1
   if str(p).casefold() in seen:continue
   seen.add(str(p).casefold())
   try:sig=signature(p)
   except OSError:continue
   candidates=index.get((sig[2],p.suffix.lower()),[])
   status='reference-only';matching=[];digest=None
   if candidates:
    named_large=sig[2]>MANUAL_HASH_BUDGET and any(Path(c['filename']).name.casefold()==p.name.casefold() for c in candidates)
    eligible_large=named_large and sig[2]<=MANUAL_LARGE_FILE_LIMIT
    attempted=False
    cached=cache.get(str(p),{})
    if isinstance(cached,dict) and cached.get('signature')==sig and re.fullmatch('[a-f0-9]{64}',str(cached.get('sha256',''))):digest=cached['sha256']
    elif sig[2]<=budget or (manual and eligible_large and not large_used):
     attempted=True;hash_bytes_requested+=sig[2]
     if sig[2]<=budget:budget-=sig[2]
     else:large_used=True
     def file_progress(done):
      progress({'phase':'hashing','file':p.name,'file_bytes':sig[2],'file_bytes_checked':done})
     try:digest=hash_file(p,sig,check,file_progress)
     except OSError:digest=None
    if digest:
     next_cache[str(p)]={'signature':sig,'sha256':digest}
     matching=[c for c in candidates if digest==c['sha256']]
     status=('installed-verified' if source=='managed' else 'reusable-verified') if matching else 'incompatible'
    else:
     status='candidate'
     if named_large and not attempted:
      if eligible_large:large_deferred+=1
      else:large_unavailable+=1
   elif (p.name.casefold(),p.suffix.lower()) in names:status='incompatible'
   totals[status]+=1
   if len(records)<MAX_FILES:records.append({'source':source,'label':label,'path':str(p),'category':'root' if category=='@root' else category,'bytes':sig[2],'status':status,'catalog':matching or candidates})
 check()
 # Stale work cannot write results. Files outside current sources are dropped.
 if cache_commit is None:write_cache(app,next_cache)
 else:cache_commit(next_cache)
 progress({'phase':'connections'})
 remote=remote_provider(profiles,check)
 check()
 return {'scanning':False,'totals':totals,'files':records,'remote':remote,'limited':limit<=0,'large_deferred':large_deferred,'large_unavailable':large_unavailable,'hash_bytes_requested':hash_bytes_requested,'message':'Verified means exact reviewed file bytes, not installed model or execution readiness. Remote names are reference-only.'}

class Inventory:
 def __init__(self,app,profile_provider):
  self.app=Path(app);self.profile_provider=profile_provider;self.lock=threading.RLock();self.epoch=0;self.pending=False;self.manual=False;self.running=False
  self.result={'scanning':False,'totals':{},'files':[],'remote':[]}
 def refresh(self,manual=False):
  with self.lock:
   self.epoch+=1;self.pending=True;self.manual|=manual
   # Invalidate old results immediately, particularly on disconnect.
   self.result={'scanning':True,'totals':{},'files':[],'remote':[]}
   if not self.running:
    self.running=True
    try:threading.Thread(target=self._run,daemon=True,name='connected-model-inventory').start()
    except RuntimeError:
     self.running=False;self.pending=False;self.manual=False
     self.result={'scanning':False,'totals':{},'files':[],'remote':[],'message':'Inventory worker could not start. Refresh to retry.'}
  return self.snapshot()
 def cancel(self):
  with self.lock:
   if self.running or self.pending:
    self.epoch+=1;self.pending=False;self.manual=False
    self.result={'scanning':False,'totals':{},'files':[],'remote':[],'message':'Inventory scan canceled. Refresh to retry.'}
   return dict(self.result)
 def snapshot(self):
  with self.lock:return dict(self.result)
 def _run(self):
  while True:
   with self.lock:
    if not self.pending:self.running=False;return
    self.pending=False;epoch=self.epoch;manual=self.manual;self.manual=False
   def check():
    with self.lock:
     if self.epoch!=epoch:raise StaleScan()
   def progress(value):
    with self.lock:
     if self.epoch!=epoch:raise StaleScan()
     self.result['progress']=dict(value)
   def cache_commit(value):
    # Serialize the atomic replacement with the cancellation epoch.
    with self.lock:
     if self.epoch!=epoch:raise StaleScan()
     write_cache(self.app,value)
   try:
    result=scan(self.app,self.profile_provider(),manual,check,progress=progress,cache_commit=cache_commit)
   except StaleScan:continue
   except (OSError,ValueError,RuntimeError) as e:result={'scanning':False,'totals':{},'files':[],'remote':[],'message':'Inventory scan unavailable. Refresh to retry.'}
   with self.lock:
    if self.epoch==epoch:self.result=result




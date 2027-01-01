"""Fixed Pixal3D standalone geometry provider via explicitly branded WanGP.
No ComfyUI graph; no automatic backend substitution; no install/download or
copy of model weights. All model files are verified in their approved folders."""
import json,math,os,shutil,sys,time,uuid,threading
from pathlib import Path
from job_control import Cancelled,managed_process
from pixal_wangp_common import PIN_SHA,PROFILE,REVISION,PUBLISHER_REVISION,STAGES,safe_path,digest,descriptor,validate_asset,size_candidate
MODEL='pixal-wangp-1536'
NAME='Pixal3D via WanGP (Standalone 1536 Geometry)'
PROVIDER='WanGP by DeepBeepMeep'
WORKER_SHA='ba2cd8bde2ee151e7f0e8e24eefe8eaab15ff39a1fc801c2dd5a69c15e75595f'
COMMON_SHA='fa9ef2cefc695125e105e7be9d79b3e51780fc4d617df46d9e7b77c24a709482'
ALIASES={'dinov3_vitl16/dinov3_vitl16_lvd1689m.safetensors':('facebook/dinov3-vitl16-pretrain-lvd1689m/model.safetensors',),
 'trellis2/trellis2_shape_decoder_fp16.safetensors':('Trellis2/shape_dec_next_dc_f16c32_fp16.safetensors',),
 'trellis2/trellis2_ss_decoder_fp16.safetensors':('Trellis2/ss_dec_conv3d_16l8_fp16.safetensors',)}
FORBIDDEN=('multiview','adaptive_workflow','use_hi3d','use_ultratex','use_supratex','use_gameasset_tex','use_paint','print_mode','simplify_print_mesh','optimize_for_3d_printing','texture','generate_texture_slat')
def _event(event):
 if event.is_set():raise Cancelled('Pixal3D canceled.')
def code_dir(app):return safe_path(Path(app) if getattr(sys,'frozen',False) else Path(__file__).resolve().parent,folder=True)
def _pins(app):return descriptor(code_dir(app)/'assets/pixal-wangp-pins.json')
def _read_config(app):
 p=Path(app)/'pixal-wangp-models.json'
 try:
  if p.stat().st_size>8192:return None
  p=safe_path(p,Path(app))
  v=json.loads(p.read_bytes())
  return safe_path(Path(v['folder']),folder=True)
 except (OSError,ValueError,TypeError,KeyError):return None
def choose_folder(app,folder):
 app=safe_path(Path(app).absolute(),folder=True);folder=safe_path(Path(folder).absolute(),folder=True)
 if folder==folder.parent or app.is_relative_to(folder) or folder.is_relative_to(app):raise ValueError('Choose the dedicated Pixal3D checkpoint folder, not an entire drive or the app folder.')
 if not any((folder/name).is_file() for name in ('pixal3d_shape_int8_convrot.safetensors','moge2_vitl_normal.safetensors','supratex/naf_bf16.safetensors')):raise ValueError('Choose a folder containing the standalone Pixal3D checkpoint files.')
 p=app/'pixal-wangp-models.json';tmp=app/('.pixal-wangp-'+uuid.uuid4().hex+'.tmp')
 if p.exists():safe_path(p,app)
 try:
  with tmp.open('x',encoding='utf8') as f:json.dump({'folder':str(folder)},f)
  tmp.replace(p)
 finally:tmp.unlink(missing_ok=True)
 return str(folder)
def clear_folder(app):
 app=safe_path(Path(app).absolute(),folder=True);p=app/'pixal-wangp-models.json'
 if p.exists():safe_path(p,app).unlink()
def runtime(app,pins=None,verify=False,event=None):
 pins=pins or _pins(app)
 from supratex_windows import runtime as connected_wangp
 connection=connected_wangp(app)
 if not connection:raise ValueError('Connect the reviewed local WanGP provider first.')
 provider=safe_path(Path(connection[0]).absolute(),folder=True)
 python=safe_path(Path(connection[1]).absolute())
 if provider.name!='WanGP-'+REVISION or python.name.lower()!='python.exe':raise ValueError('Standalone Pixal3D requires the exact reviewed WanGP runtime revision.')
 if verify and digest(python,check=(lambda:_event(event)) if event is not None else (lambda:None))!=pins['runtime']['python_exe_sha256']:raise ValueError('The reviewed WanGP Python runtime changed. Use External or repair the reviewed runtime.')
 for rel in ('wgp.py','wgp_config.json','shared/api.py','models/supratex/pixal3d.py','models/supratex/supratex_main.py','LICENSE.txt'):
  p=safe_path(provider/rel,provider)
  if p.stat().st_size!=pins['source_files'][rel]['bytes']:raise ValueError('The reviewed WanGP source files changed.')
 return provider,python
def roots(app,provider):
 from model_storage import managed_folder
 from external_model_sources import rows
 configured=_read_config(app)
 paths=[configured,provider/'ckpts',managed_folder(app,'Runtimes/wangp/shared-checkpoints'),managed_folder(app,'ComfyUI_windows_portable/ComfyUI/models')]
 paths.extend(Path(r['path']) for r in rows(app) if r['available'] and r['kind'] in ('comfyui','forge'))
 valid=[]
 for p in paths:
  if p is None:continue
  try:p=safe_path(Path(p).absolute(),folder=True)
  except (OSError,ValueError):continue
  if p not in valid:valid.append(p)
 return valid
def resolve_assets(app,provider,pins,verify=False,event=None,progress=lambda value:None):
 result={};missing=[];roots_list=roots(app,provider);check=(lambda:_event(event)) if event is not None else (lambda:None)
 # Cache is only a path hint. Final verification rereads exact contents.
 from connected_model_inventory import read_cache
 cached=read_cache(app);total=len(pins['assets'])
 for index,(name,row) in enumerate(pins['assets'].items()):
  check();progress({'phase':'assets','file':name,'completed':index,'total':total});matched=None;failures=set();sizes=set()
  def candidate_match(candidate,root):
   try:
    candidate=safe_path(candidate,root)
    actual=candidate.stat().st_size
   except FileNotFoundError:return None
   except PermissionError:failures.add('unreadable');return None
   except ValueError:failures.add('redirected-or-invalid');return None
   except OSError:failures.add('unreadable');return None
   if not size_candidate(candidate,row):
    failures.add('size-mismatch');sizes.add(actual);return None
   if verify:
    try:mode=validate_asset(candidate,row,check)
    except ValueError:failures.add('checksum-or-format-mismatch');return None
    except OSError:failures.add('unreadable');return None
   else:mode='size-candidate'
   return {'path':str(candidate),'verification':mode}
  for root in roots_list:
   for rel in (name,*ALIASES.get(name,())):
    matched=candidate_match(root/rel,root)
    if matched:break
   if matched:break
  if not matched and row.get('sha256'):
   for raw,meta in cached.items():
    check()
    if not isinstance(meta,dict) or meta.get('sha256')!=row['sha256']:continue
    try:candidate=Path(raw);root=next((r for r in roots_list if candidate.is_relative_to(r)),None)
    except (TypeError,ValueError):continue
    if root is None:continue
    matched=candidate_match(candidate,root)
    if matched:break
  if matched:result[name]=matched
  else:
   priority=('checksum-or-format-mismatch','size-mismatch','unreadable','redirected-or-invalid')
   reason=next((r for r in priority if r in failures),'not-found')
   item={'name':name,'bytes':row['bytes'],'sha256':row.get('sha256'),'git_sha1':row.get('git_sha1'),'reason':reason}
   if sizes:item['observed_bytes']=sorted(sizes)[:8]
   missing.append(item)
 check();progress({'phase':'assets','file':'','completed':total,'total':total})
 return result,missing

def status(app,hardware=None):
 from native_3d_device import hardware_status
 try:
  pins=_pins(app);provider,_=runtime(app,pins);assets,missing=resolve_assets(app,provider,pins)
 except (OSError,ValueError,RuntimeError,KeyError):
  return {'ready':False,'message':'Reviewed WanGP runtime unavailable. Use the existing WanGP setup or External Pixal workflow.','missing':[],'missing_bytes':None,'provider':PROVIDER}
 gpu=hardware_status('pixal_wangp',app,hardware) if hardware is not None else None
 ready=not missing and (not gpu or gpu['compatible'])
 msg=(gpu['message'] if gpu and not gpu['compatible'] else ('Locate or verify the standalone WanGP checkpoints in Settings > Model Connections. Unmet requirements: '+str(len(missing))+' file(s).' if missing else 'WanGP standalone 1536 single-reference geometry; files are candidates until exact verification at launch. Not a proven speed advantage.'))
 return {'ready':ready,'files_ready':not missing,'hardware_ready':gpu['compatible'] if gpu else None,'message':msg,'missing':missing,'missing_bytes':sum(r['bytes'] for r in missing),'provider':PROVIDER,'folder':str(_read_config(app) or '')}
def verify_files(app,event=None,progress=lambda value:None):
 check=(lambda:_event(event)) if event is not None else (lambda:None)
 check();progress({'phase':'runtime'});pins=_pins(app);provider,_=runtime(app,pins,verify=True,event=event)
 verified,missing=resolve_assets(app,provider,pins,verify=True,event=event,progress=progress)
 check()
 return {'verified':len(verified),'missing':missing,'missing_bytes':sum(r['bytes'] for r in missing),'message':'Exact offline checkpoint verification complete; no files copied or downloaded.'}

class Verification:
 # Desktop-session worker only. Does not alter model files, configure a
 # provider, launch inference, or persist a readiness verdict.
 def __init__(self,app):
  self.app=Path(app);self.lock=threading.RLock();self.event=None
  self.state={'status':'idle','job_id':None}
 def snapshot(self):
  with self.lock:return dict(self.state)
 def busy(self):return self.state['status'] in ('running','canceling')
 def change(self,fn):
  with self.lock:
   if self.busy():raise ValueError('Wait for Pixal3D verification or cancel it first.')
   result=fn();self.state={'status':'idle','job_id':None};return result
 def start(self):
  with self.lock:
   if self.busy():return self.snapshot()
   key=uuid.uuid4().hex;event=threading.Event();self.event=event
   self.state={'status':'running','job_id':key,'progress':{'phase':'runtime'},'message':'Verifying existing files; no downloads.'}
   try:threading.Thread(target=self._run,args=(key,event),daemon=True,name='pixal-checkpoint-verification').start()
   except RuntimeError:
    self.state.update(status='failed',message='Verification worker could not start. Retry.')
   return self.snapshot()
 def cancel(self,key):
  with self.lock:
   if not key or self.state['job_id']!=key:raise ValueError('Unknown Pixal3D verification job.')
   if self.busy():
    self.event.set();self.state.update(status='canceling',message='Canceling verification.')
   return self.snapshot()
 def _run(self,key,event):
  def progress(value):
   _event(event)
   with self.lock:
    if self.state['job_id']==key and not event.is_set():self.state['progress']=dict(value)
  try:
   result=verify_files(self.app,event,progress);_event(event)
   terminal={'status':'completed','result':result,'message':result['message']}
  except Cancelled:
   terminal={'status':'canceled','message':'Verification canceled. No files copied or downloaded.'}
  except Exception as error:
   terminal={'status':'failed','message':str(error) if isinstance(error,ValueError) else 'Verification could not finish. Check the reviewed runtime and files, then retry.'}
  with self.lock:
   if self.state['job_id']==key:
    if event.is_set():terminal={'status':'canceled','message':'Verification canceled. No files copied or downloaded.'}
    self.state.update(terminal);self.state.pop('progress',None)

def require_mode(app):
 from engine_policy import active_mode
 from engine_registry import mode_for,require_route
 mode=active_mode.get() or mode_for(app)
 if mode!='native':raise ValueError('Select Native for explicit standalone Pixal3D via WanGP; Automatic and External remain unchanged.')
 return require_route(mode,'native')
def validate_options(settings,source=None,color_source=None):
 if any(settings.get(k) for k in FORBIDDEN):raise ValueError('Standalone Pixal3D via WanGP is fixed single-reference 1536 geometry only. Run texture/refinement/printing separately.')
 if settings.get('mesh_resolution') not in (None,'',1536,'1536') or settings.get('mesh_sampling_steps') not in (None,'',12,'12'):raise ValueError('Standalone Pixal3D uses the fixed 1536, 12-step profile.')
 if source is not None and color_source is not None and Path(source).resolve()!=Path(color_source).resolve():raise ValueError('Standalone Pixal3D uses one source image, not a separate color reference.')
def stage_image(source,job):
 from PIL import Image,ImageOps
 p=safe_path(Path(source).resolve(strict=True))
 if p.stat().st_size>32_000_000:raise ValueError('Use a reference image below 32 MB.')
 with Image.open(p) as image:
  if image.format not in ('PNG','JPEG','WEBP') or getattr(image,'n_frames',1)!=1 or not 32<=image.width<=4096 or not 32<=image.height<=4096:raise ValueError('Use one PNG, JPEG or WebP between 32 and 4096 pixels.')
  image=ImageOps.exif_transpose(image)
  rgba=image.convert('RGBA')
  if not rgba.getchannel('A').getbbox():raise ValueError('No visible foreground.')
  if rgba.getchannel('A').getextrema()==(255,255):image=image.convert('RGB')
  else:image=rgba
  image.save(job/'reference.png',format='PNG')
 return safe_path(job/'reference.png',job)
def stage_provider(provider,workspace,pins,event):
 clone=workspace/'WanGP';clone.mkdir()
 for rel,row in pins['source_files'].items():
  _event(event);source=safe_path(provider/rel,provider)
  if source.stat().st_size!=row['bytes'] or digest(source,check=lambda:_event(event))!=row['sha256']:raise ValueError('Reviewed WanGP file changed: '+rel)
  target=clone/rel;target.parent.mkdir(parents=True,exist_ok=True)
  shutil.copy2(source,target)
  if digest(target)!=row['sha256']:raise ValueError('WanGP source changed during staging.')
 (clone/'ckpts').mkdir(exist_ok=True)
 return clone
def _workspace(app):
 app=safe_path(Path(app).absolute(),folder=True);output=app/'generated/models';private=app/'temp/pixal-wangp'
 for folder in (output,private):
  if folder.resolve()!=folder:raise ValueError('Pixal3D output folder is redirected.')
  folder.mkdir(parents=True,exist_ok=True);safe_path(folder,app,folder=True)
 if shutil.disk_usage(private).free<2*1024**3:raise ValueError('Allow at least 2 GiB for the isolated WanGP source/cache and mesh output.')
 ident=uuid.uuid4().hex;job=private/ident;final=output/ident
 job.mkdir();final.mkdir()
 for folder in ('input','output','profile','temp','cache','hf','torch','triton'):(job/folder).mkdir()
 return job,final
def _environment(python,job,selected):
 env={k:os.environ[k] for k in ('SYSTEMROOT','WINDIR','SYSTEMDRIVE','COMSPEC','NUMBER_OF_PROCESSORS','PROCESSOR_ARCHITECTURE','PATH') if k in os.environ}
 profile=str(job/'profile')
 env.update(HOME=profile,USERPROFILE=profile,APPDATA=profile,LOCALAPPDATA=profile,TEMP=str(job/'temp'),TMP=str(job/'temp'),TMPDIR=str(job/'temp'),
 HF_HOME=str(job/'hf'),TORCH_HOME=str(job/'torch'),XDG_CACHE_HOME=str(job/'cache'),TRITON_CACHE_DIR=str(job/'triton'),CUDA_CACHE_PATH=str(job/'cache'),
 HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',GRADIO_ANALYTICS_ENABLED='False',PIP_NO_INDEX='1',CUDA_VISIBLE_DEVICES=selected,CUDA_DEVICE_ORDER='PCI_BUS_ID',PYTHONDONTWRITEBYTECODE='1')
 return env
def validate_result(job):
 from direct3d11_native import validate_proxy_glb
 from mesh_output import triangle_count,glb_document
 p=safe_path(job/'result.glb',job);report=safe_path(job/'report.json',job)
 if report.stat().st_size>32768:raise ValueError('Invalid Pixal3D report.')
 info=json.loads(report.read_bytes());validate_proxy_glb(p,max_bytes=150_000_000,max_triangles=500_000)
 count=triangle_count(p);doc=glb_document(p)
 if (info.get('profile')!=PROFILE or info.get('provider')!=PROVIDER or info.get('publisher_revision')!=PUBLISHER_REVISION or info.get('source_revision')!=REVISION
  or info.get('offline') is not True or info.get('cuda_tested') is not True or info.get('textures_requested') is not False
  or not isinstance(count,int) or not 0<count<=500000 or info.get('triangles')!=count
  or info.get('bytes')!=p.stat().st_size or info.get('sha256')!=digest(p) or any(x.get('uri') for x in doc.get('buffers',[]))):
  raise ValueError('Standalone Pixal3D profile or mesh validation failed.')
 for k in ('seconds','peak_reserved_vram_gb','peak_allocated_vram_gb'):
  if type(info.get(k)) not in (float,int) or not math.isfinite(info[k]) or info[k]<0:raise ValueError('Invalid Pixal3D metrics.')
 return p,info
def generate(app,source,settings,state,event):
 app=Path(app).absolute();require_mode(app);validate_options(settings,source);_event(event)
 from native_3d_device import live_selection
 state.update(generation_stage='Verifying Pixal3D files',message='Verifying Pixal3D assets and WanGP provider',overall_percent=None,stage_percent=None)
 pins=_pins(app);provider,python=runtime(app,pins,verify=True,event=event)
 assets,missing=resolve_assets(app,provider,pins,verify=True,event=event)
 if missing:raise ValueError('Missing or invalid Pixal3D checkpoint files: '+', '.join(row['name'] for row in missing))
 selected=live_selection('pixal_wangp',app);job,output=_workspace(app)
 clone=stage_provider(provider,job,pins,event);stage_image(source,job/'input')
 code=code_dir(app)
 # Parent stages only immutable product code and exact pins, and the worker independently rechecks them.
 for rel,pin in (('pixal_wangp_worker.py',WORKER_SHA),('pixal_wangp_common.py',COMMON_SHA),('assets/pixal-wangp-pins.json',PIN_SHA)):
  p=safe_path(code/rel,code);dst=job/Path(rel).name
  if digest(p)!=pin:raise ValueError('Reviewed Pixal3D worker changed.')
  shutil.copy2(p,dst)
  if digest(dst)!=pin:raise ValueError('Reviewed Pixal3D worker changed during staging.')
 (job/'request.json').write_text(json.dumps({'assets':assets,'gpu':selected}),encoding='utf8')
 _event(event);deadline=time.monotonic()+1800
 args=[python,'-B','-I','-u',job/'pixal_wangp_worker.py','--job',job,'--gpu',selected]
 with (job/'runtime.log').open('xb') as log,managed_process(args,event,cwd=job,env=_environment(python,job,selected),stdout=log) as proc:
  while proc.poll() is None:
   _event(event)
   if time.monotonic()>deadline:raise TimeoutError('Standalone Pixal3D exceeded 30 minutes; External remains available.')
   try:
    stage=safe_path(job/'stage.txt',job).read_text(encoding='ascii').strip()
    if stage in STAGES and stage!='Complete':state.update(generation_stage=stage,message=stage)
   except (OSError,ValueError,UnicodeError):pass
   event.wait(.5)
  _event(event)
  if proc.returncode:raise RuntimeError('Standalone Pixal3D via WanGP failed; no incomplete model published. External remains available.')
 artifact,report=validate_result(job);_event(event);final=output/'model.glb'
 if final.exists():raise ValueError('Unexpected existing result.')
 artifact.replace(final)
 from mesh_output import record
 record(final,NAME,app=app,reference=source)
 state.update(result=str(final),preview_model=str(final),original_mesh_result=str(final),kind='model',url=final.relative_to(app).as_posix(),metrics=report,generation_stage='Complete',stage_percent=100,message=NAME+' ready.')
 return final





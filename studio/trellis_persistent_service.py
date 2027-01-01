"""Opt-in persistent fixed TRELLIS geometry, no automatic route promotion."""
import atexit,contextlib,json,os,re,subprocess,threading,uuid
from pathlib import Path
from assets.trellis_persistent.protocol import Session,Cancelled as SessionCancelled
from trellis_persistence_admission import Guard,Request,PROFILE,MODEL,MANIFEST
from job_control import Cancelled,managed_process
import trellis_native_service as svc
PATHS={'runtime-marker':'PixelBackends/runtime-ready.json','torch-selection':'Runtimes/pixel-comfy/torch-selection.json','python-exe':'Runtimes/pixel-comfy/Scripts/python.exe','pyvenv':'Runtimes/pixel-comfy/pyvenv.cfg','base-python':'Runtimes/python/cpython-3.12.16-windows-x86_64-none/python.exe','base-dll':'Runtimes/python/cpython-3.12.16-windows-x86_64-none/python312.dll'}
_lock=threading.RLock();_controllers={}
def pref_path(app):return Path(app)/'engine-trellis-persistence.json'
def enabled(app):
 try:
  p=svc.safe_path(pref_path(app).absolute(),Path(app).absolute());value=svc._read_json(p,1024)
  return set(value)=={'enabled'} and value['enabled'] is True
 except (OSError,ValueError,TypeError):return False

def set_enabled(app,value):
 if type(value) is not bool:raise ValueError('Choose on or off.')
 app=svc.safe_path(Path(app).absolute(),folder=True);p=pref_path(app)
 with _lock:
  if p.exists() or p.is_symlink():svc.safe_path(p,app)
  t=app/('.engine-trellis-'+uuid.uuid4().hex+'.tmp')
  try:
   with t.open('x',encoding='utf8') as f:json.dump({'enabled':value},f)
   t.replace(p)
  finally:t.unlink(missing_ok=True)
 if not value:retire(app)
 return value

class Controller:
 def __init__(self):self.lock=threading.RLock();self.guard=Guard();self.active=False;self.owned_process=None;self.maintenance={}
 def retire(self):
  with self.lock:
   if self.active:self.guard.request_retire();return False
   return self.guard.release()
 def run(self,*args,**kwargs):
  with self.lock:
   if self.maintenance:raise RuntimeError('Model maintenance is in progress. Retry TRELLIS after it finishes.')
   if self.active:raise RuntimeError('Persistent TRELLIS requires the shared serial GPU queue.')
   if self.guard.session is None and self.owned_process is not None and self.owned_process.poll() is None:raise RuntimeError('Wait for the previous persistent TRELLIS worker to exit.')
   self.active=True
  try:return self.guard.run(*args,**kwargs)
  finally:
   with self.lock:
    self.active=False
    if self.guard.retire_pending:self.guard.release()

def controller(app):
 key=str(Path(app).absolute())
 with _lock:
  if key not in _controllers:_controllers[key]=Controller()
  return _controllers[key]
def retire(app):
 if app is None:return False
 with _lock:c=_controllers.get(str(Path(app).absolute()))
 return c.retire() if c else False

def retire_for_model_change(app):
 # Called only under the shared queue submission barrier before mutation.
 # An idle timer may already own Session.lock; wait on the original process
 # handle rather than assuming a false release return means it is gone.
 if app is None:return
 with _lock:c=_controllers.get(str(Path(app).absolute()))
 if c is None:return
 with c.lock:
  if c.active:raise RuntimeError('Wait for the persistent TRELLIS task to finish before changing model files.')
  session=c.guard.session;proc=c.owned_process or getattr(session,'proc',None)
  if proc is not None:c.owned_process=proc
  c.guard.release()
  if proc is not None and proc.poll() is None:
   try:proc.wait(timeout=12)
   except subprocess.TimeoutExpired as error:raise RuntimeError('The idle TRELLIS worker has not released its files. Retry model maintenance after it exits.') from error
   if proc.poll() is None:raise RuntimeError('Wait for the idle TRELLIS worker to exit before changing model files.')
  if c.owned_process is proc:c.owned_process=None

class Maintenance:
 """An app-scoped reservation held until all producer threads stop writing.
 Shared installers retain existing concurrency; deletion is exclusive.
 Nested synchronous exclusive removal is permitted only on the same thread.
 """
 def __init__(self,controller,token):self.controller=controller;self.token=token
 def close(self):
  with self.controller.lock:self.controller.maintenance.pop(self.token,None)
 def __enter__(self):return self
 def __exit__(self,*_):self.close()

def begin_model_change(app,exclusive=False):
 c=controller(app);owner=threading.get_ident()
 with c.lock:
  if c.active:raise RuntimeError('Wait for the persistent TRELLIS task to finish before changing model files.')
  current=list(c.maintenance.values())
  if current and (exclusive or any(x[0] for x in current)):
   if not (exclusive and all(x==(True,owner) for x in current)):raise RuntimeError('Another model maintenance operation is in progress.')
  if not current:retire_for_model_change(app)
  token=uuid.uuid4().hex;c.maintenance[token]=(bool(exclusive),owner)
  return Maintenance(c,token)

def check_model_change(app):
 c=controller(app)
 with c.lock:
  if c.maintenance:raise RuntimeError('Model maintenance is in progress. Retry TRELLIS after it finishes.')

def start_model_change_thread(app,target,*,reservation=None):
 # Caller may reserve before setting UI state. Thread-start failure cannot
 # strand the reservation; producer exceptions/cancellation release it.
 reservation=reservation or begin_model_change(app)
 def owned():
  try:target()
  finally:reservation.close()
 try:threading.Thread(target=owned,daemon=True).start()
 except BaseException:reservation.close();raise

def shutdown():
 with _lock:current=list(_controllers.values())
 for c in current:c.retire()
atexit.register(shutdown)

def before_job(app,model,resource):
 if app and (model!=MODEL or resource!='gpu' or not enabled(app)):retire(app)

def gpu_identity(app):
 token=svc.selected_cuda(app)
 raw=subprocess.run(['nvidia-smi','--query-gpu=index,uuid,driver_version,memory.free','--format=csv,noheader,nounits'],capture_output=True,text=True,timeout=5,check=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)).stdout
 rows=[tuple(v.strip() for v in line.split(',')) for line in raw.splitlines()];matches=[r for r in rows if len(r)==4 and token.casefold() in (r[0].casefold(),r[1].casefold())]
 if len(matches)!=1 or not re.fullmatch('GPU-[a-fA-F0-9-]{36}',matches[0][1]):raise ValueError('Selected physical GPU identity could not be verified.')
 _,device,driver,free=matches[0]
 from hardware import ram_usage
 ram=ram_usage();host=int((ram['total_gb']-ram['used_gb'])*2**30)
 return device,driver,int(free)*2**20,host

def pinned_sources(info):
 p=svc.local_child(info['code'],'assets/trellis_persistent',True);manifest=svc.local_child(p,'manifest.json');descriptor=svc.pinned_json(manifest,MANIFEST);sources={name:svc.local_child(p,name) for name in ('protocol.py','retention.py','runtime_identity.py','persistent_worker.py','rng_state.py')};sources.update({'trellis_fixed_worker.py':info['worker'],'core-pins.json':info['core_desc']});pins=descriptor['files']
 if set(pins)!=set(sources) or any(svc.digest(source)!=pins[name] for name,source in sources.items()) or pins['trellis_fixed_worker.py']!=svc.WORKER_SHA or pins['core-pins.json']!=svc.CORE_SHA:raise ValueError('Reviewed persistent worker assets changed.')
 return sources,manifest,pins

def run(app,source,settings,state,event,cold):
 from gpu_queue import active_gpu_job
 from engine_registry import mode_for
 from engine_policy import active_mode
 owner=active_gpu_job.get();app=Path(app).absolute()
 # Disabled, non-serial or utility callers retain the existing cold route.
 if not enabled(app) or owner is None or owner[0].app is None or Path(owner[0].app).absolute()!=app or owner[1]['state'] is not state or owner[1]['event'] is not event or owner[1]['resource']!='gpu' or owner[1]['state'].get('engine_model')!=MODEL:
  retire(app);return cold()
 # A saved backend change must prevent new persistent work, even if an earlier
 # queued capture still permits the established cold native path.
 if mode_for(app)!='native' or active_mode.get()!='native':retire(app);return cold()
 check_model_change(app);svc._event(event);state.update(generation_stage='Verifying local TRELLIS.2 files',message='Verifying persistent TRELLIS.2 local files.');info=svc.runtime_info(app,verify_runtime=True,event=event);sources,manifest,pins=pinned_sources(info);gpu,driver,free,host=gpu_identity(app)
 identity={'home':str(info['home']),'studio':str(info['code']),'models':str(info['models']),'runtime':str(info['python'].parent.parent),'profile':PROFILE.copy(),'manifest_sha256':MANIFEST,'runtime_pins':{k:svc.digest(svc.local_child(info['home'],v)) for k,v in PATHS.items()},'gpu':gpu,'driver':driver}
 req=Request(enabled(app),active_mode.get(),MODEL,PROFILE.copy(),True,identity,host,free)
 if not req.opted_in:retire(app);return cold()
 output,workspace=svc._new_job(app);prepared=svc.stage_image(source,workspace/'job');parent=workspace.parent/'persistent-sessions';parent.mkdir(exist_ok=True);svc.safe_path(parent,workspace.parent,folder=True)
 @contextlib.contextmanager
 def factory(work,first_event,request_identity):
  if not enabled(app) or mode_for(app)!='native' or request_identity!=identity:raise PermissionError('Persistent worker opt-in or identity changed before launch.')
  for name,p in sources.items():svc._copy_reviewed(p,work/name,pins[name])
  svc._copy_reviewed(manifest,work/'manifest.json',MANIFEST)
  for name in ('profile','temp','bytecode'):(work/name).mkdir()
  env=svc._environment(info,work,gpu);env.update(TRELLIS_PERSISTENT_RESEARCH='1',OMP_NUM_THREADS='2',MKL_NUM_THREADS='2')
  args=[info['python'],'-I','-B','-u','-X','pycache_prefix='+str(work/'bytecode'),work/'persistent_worker.py']
  # Keep the owned process handle until management actually reaps it, even
  # while the exact Session idle timer has already detached its pointer.
  proc=None
  try:
   with (work/'runtime.log').open('xb') as log,managed_process(args,first_event,cwd=work,env=env,stdout=log,stdin=subprocess.PIPE) as proc:
    c.owned_process=proc;yield proc
  finally:
   if proc is not None and proc.poll() is not None and c.owned_process is proc:c.owned_process=None
 c=controller(app)
 def session():return Session(parent,factory,idle_seconds=45,max_jobs=3,timeout=1800)
 def validate(job):
  artifact,report=svc._validate_output(job)
  if report.get('persistent_research') is not True or report.get('initialization_count')!=1 or not report.get('rng_transition_events') or report.get('idle_allocated_bytes',2**50)>64*2**20 or report.get('idle_reserved_bytes',2**50)>512*2**20:raise ValueError('Persistent TRELLIS worker failed its idle or RNG verification.')
  return artifact,report
 try:
  result=c.run(req,prepared,event,new_session=session,cold=lambda:None,validate=validate,poll=lambda job:svc._poll_progress(job,state))
  if result is None:return cold()
  artifact,report=result;svc._event(event)
  return svc._publish(app,source,output,artifact,report,state,event)
 except SessionCancelled as error:
  c.retire();raise Cancelled(str(error))
 except BaseException:
  c.retire();raise

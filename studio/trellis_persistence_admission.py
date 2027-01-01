"""Review candidate only; not registered in application. Pure admission policy.
Worker remains responsible for exact cryptographic source/model validation before every job.
"""
from dataclasses import dataclass
import hashlib,json,re
PROFILE={'resolution':512,'steps':12,'seed':0,'quantization':'Q6_K','texture':False}
MODEL='trellis-native-512'
MANIFEST='1e110f83c014e6fdf86576804c3aebee225c63995557a988a8c332328e6f0639'
GPU=re.compile(r'GPU-[a-fA-F0-9-]{36}\Z')
HEX=re.compile(r'[a-f0-9]{64}\Z')
MIN_HOST=16*2**30;MIN_GPU=12*2**30
PIN_KEYS={'runtime-marker','torch-selection','python-exe','pyvenv','base-python','base-dll'}
def exact_profile(p):
 return type(p) is dict and p==PROFILE and type(p.get('texture')) is bool and all(type(p.get(k)) is int for k in ('resolution','steps','seed'))
@dataclass(frozen=True)
class Request:
 opted_in:bool;mode:str;model:str;profile:dict;queue_owned:bool;identity:dict;host_available:int;gpu_available:int

def identity_key(i):
 required={'home','studio','models','runtime','profile','manifest_sha256','runtime_pins','gpu','driver'}
 if type(i)!=dict or set(i)!=required or not exact_profile(i['profile']) or i['manifest_sha256']!=MANIFEST:raise ValueError('Exact persistent profile identity invalid')
 if not isinstance(i['gpu'],str) or not GPU.fullmatch(i['gpu']) or not isinstance(i['driver'],str) or not i['driver'] or not isinstance(i['runtime_pins'],dict) or set(i['runtime_pins'])!=PIN_KEYS:raise ValueError('Exact selected device/runtime identity required')
 if not all(isinstance(k,str) and isinstance(v,str) and HEX.fullmatch(v) for k,v in i['runtime_pins'].items()):raise ValueError('Invalid executable pins')
 if not all(isinstance(i[k],str) and i[k] for k in ('home','studio','models','runtime')):raise ValueError('Missing admitted root')
 return hashlib.sha256(json.dumps(i,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def admit(request):
 if not isinstance(request,Request) or type(request.opted_in) is not bool:raise ValueError('Explicit persistent opt-in required')
 if request.mode!='native' or request.model!=MODEL or not exact_profile(request.profile) or request.queue_owned is not True:raise PermissionError('Persistent geometry requires the exact explicitly selected native job and shared GPU queue')
 if not request.opted_in:return 'cold',None
 key=identity_key(request.identity)
 if type(request.host_available) is not int or type(request.gpu_available) is not int or min(request.host_available,request.gpu_available)<0:raise ValueError('Verified memory snapshot required')
 if request.host_available<MIN_HOST or request.gpu_available<MIN_GPU:return 'cold',None
 return 'persistent',key

class Guard:
 """All calls are made under the existing serial GPU queue. No auto retry.
 The supplied session owns a process tree, exact private grants, idle timer,
 max jobs, cancellation and validated reply. Caller still validates mesh output.
 """
 def __init__(self):self.session=None;self.key=None;self.retire_pending=False
 def release(self):
  if self.session is None:return False
  released=self.session.release()
  # Timer may already have closed it. Queue ownership ensures no active run.
  self.session=None;self.key=None;self.retire_pending=False
  return released
 def request_retire(self):
  # UI setting/maintenance callback must not interrupt a running user job.
  # The shared queue invokes release before any later job or when idle.
  self.retire_pending=True
 def before_job(self,model,persistent_requested):
  if self.retire_pending or model!=MODEL or persistent_requested is not True:self.release()
 def run(self,request,reference,event,*,new_session,cold,validate,poll=lambda _job:None):
  if event.is_set():self.release();raise InterruptedError('Canceled before admission')
  try:route,key=admit(request)
  except BaseException:self.release();raise
  if self.retire_pending:self.release()
  if route=='cold':
   self.release();return cold()
  if key!=self.key:self.release()
  if self.session is None:self.session=new_session();self.key=key
  try:
   _,job,_warm=self.session.run(request.identity,reference,event,poll=poll)
   if event.is_set():raise InterruptedError('Canceled before result admission')
   result=validate(job)
   if event.is_set():raise InterruptedError('Canceled before result commit')
   return result
  except BaseException:
   # Do not silently fall back after a failed launch or inference.
   self.release();raise
  finally:
   if self.retire_pending:self.release()

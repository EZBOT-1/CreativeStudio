"""Unregistered private persistent TRELLIS.2 geometry worker.
Only exact 512/Q6_K/euler/12/seed0; trusted local files; no graph/server/install.
The original pinned worker supplies verification, reference and export rules.
"""
import gc,hashlib,io,json,math,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
import trellis_fixed_worker as original
from protocol import (SCHEMA,MAX_REQUEST,HEX64,read_json,sha,identity_sha,safe,
                      parse_request,job_for,write_new)
from retention import Retention
from rng_state import RNG
from runtime_identity import validate_identity
BASE_WORKER='a236e2468a88389cc6f0052fa13de85f52c9f488d95816a9700c8b8b0c3e83ed'
# .303 inherits this exact pinned worker from .302, not a patched production worker.
MAX_IDLE_ALLOCATED=64*1024**2
MAX_IDLE_RESERVED=512*1024**2
MIN_FREE=12*2**30
MIN_HOST=16*2**30

def stamp(path):
 s=path.stat();return (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)
def verified_identity(info):
 core,models,native,runtime,material,paths,stamps,report=info
 return (str(core),str(models),str(native),str(runtime),str(material),
         sorted((name,tuple(v)) for name,v in stamps.items()),identity_sha(report))
def runtime_members(roots):
 members={}
 for module in tuple(sys.modules.values()):
  value=getattr(module,'__file__',None)
  if not isinstance(value,str):continue
  p=Path(value)
  if not p.is_absolute() or not p.exists():continue
  p=p.resolve(strict=True)
  if not any(p.is_relative_to(r) for r in roots):raise ValueError('Unexpected executable module path in private runtime')
  if p.is_file():
   before=stamp(safe(p));digest=sha(p)
   if stamp(p)!=before:raise ValueError('Runtime changed during executable pin capture')
   members[str(p)]=(before,digest)
 return members
def check_runtime_members(old):
 for name,(signature,digest) in old.items():
  path=safe(Path(name));before=stamp(path)
  if before!=signature or sha(path)!=digest or stamp(path)!=before:
   raise ValueError('Previously loaded native runtime file changed; retire private worker')

class Geometry:
 def __init__(self,definition):
  self.d=definition;self.current=None;self.verified=None;self.identity=None;self.pipe=None
  self.retain=None;self.torch=None;self.loaded_runtime={};self.imports=0;self.jobs=0
 def canceled(self):
  return self.current is not None and (self.current/'cancel').exists()
 def check(self):
  if self.canceled():raise InterruptedError('Persistent geometry cancellation requested')
 def verify(self):
  self.check()
  i=self.d['identity']
  validate_identity(ROOT,i)
  v=original.verify(Path(i['home']),Path(i['studio']),False,lambda a,b:print('VERIFY',a,b,flush=True),models_root=Path(i['models']))
  key=verified_identity(v)
  if self.verified is not None:
   if key!=self.identity:raise ValueError('Exact model/source/runtime identity changed; retire private worker')
   check_runtime_members(self.loaded_runtime)
  return v,key
 def initialize(self,v,key,stage):
  i=self.d['identity'];core,models,native,runtime,material,paths,stamps,report=v
  if Path(sys.executable).resolve()!=(runtime/'Scripts/python.exe').resolve():raise ValueError('Reviewed Python runtime required')
  if Path(i['runtime']).resolve()!=runtime.resolve():raise ValueError('Runtime root mismatch')
  work=ROOT/'runtime-job';work.mkdir()
  original.setup_env(work,i['gpu'],core,models,native/'ComfyUI-Trellis2-GGUF')
  import comfy.options
  comfy.options.enable_args_parsing()
  import torch
  self.torch=torch
  if not torch.cuda.is_available() or torch.cuda.device_count()!=1:raise RuntimeError('Exactly one compatible selected CUDA device required')
  torch.cuda.set_device(0);self.device=torch.device('cuda:0')
  if torch.__version__.split('+')[0]!='2.8.0' or torch.version.cuda!='12.8':raise RuntimeError('Pinned local Torch/CUDA differs')
  cc=torch.cuda.get_device_capability(self.device)
  if cc!=(12,0) or float(report['runtime_cuda_selection']['compute_capability'])!=12.0:raise RuntimeError('Reviewed Blackwell GPU only')
  self.memcheck()
  def no_hub(*_,**__):raise RuntimeError('Remote model hub disabled')
  torch.hub.load=no_hub
  torch.backends.cuda.matmul.allow_tf32=True;torch.backends.cudnn.allow_tf32=True
  torch.backends.cudnn.benchmark=False;torch.set_float32_matmul_precision('high')
  import folder_paths
  if Path(folder_paths.models_dir).resolve()!=models.resolve():raise RuntimeError('Unexpected model root')
  from trellis2_gguf import models as tm
  from trellis2_gguf.pipelines import Trellis2ImageTo3DPipeline
  manager=original.load_from_path('trellis2_model_manager',native/'ComfyUI-Trellis2-GGUF/model_manager.py')
  original.local_loader(manager,paths,original.GEOMETRY_NAMES)
  original_load=torch.nn.Module.load_state_dict
  def checked_load(module,*a,**kw):
   r=original_load(module,*a,**kw)
   if type(module).__module__.startswith('trellis2_gguf.models'):
    learned=set(dict(module.named_parameters()));missing=set(r.missing_keys)&learned
    if missing:raise ValueError('Unrestored learned TRELLIS parameters: '+str(sorted(missing)[:8]))
   return r
  torch.nn.Module.load_state_dict=checked_load
  factory=tm.from_pretrained
  def checked_factory(path,*a,**kw):
   self.check()
   if Path(path).name not in original.GEOMETRY_NAMES or kw.get('isPixal3D') or kw.get('enable_sdnq'):
    raise ValueError('Unexpected learned model requested')
   if Path(path).is_dir() or Path(str(path)+'_quantization_config.json').exists():raise ValueError('Unexpected alternate cache')
   return factory(path,*a,**kw)
  tm.from_pretrained=checked_factory
  import psutil
  self.psutil=psutil
  stage('Load pinned TRELLIS.2 pipeline')
  pipe=Trellis2ImageTo3DPipeline.from_pretrained(str(models/'Trellis2'),keep_models_loaded=False,
   enable_gguf=True,gguf_quant='Q6_K',precision=None,enable_sdnq=False,
   sdnq_use_quantized_matmul=False,sdnq_torch_compile=False,isPixal3D=False)
  # Current reviewed publisher code allows a different DINO search path. Never
  # admit that fallback: only the exact DINO directory hashed by original.verify.
  if Path(pipe._pretrained_args['image_cond_model']['args']['model_name']).resolve()!=Path(models/original.DINO_DIR).resolve():
   raise ValueError('Pipeline selected an unverified DINO model directory')
  pipe.low_vram=True;pipe.to(self.device)
  self.pipe=pipe
  self.rng=RNG(torch,self.device)
  self.retain=Retention(pipe,lambda:psutil.virtual_memory().available,event=self.canceled,rng=self.rng).install()
  self.verified=v;self.identity=key;self.imports+=1
 def memcheck(self):
  import psutil
  free,total=self.torch.cuda.mem_get_info(self.device)
  if free<MIN_FREE or psutil.virtual_memory().available<MIN_HOST:
   raise MemoryError('Persistent geometry memory admission failed')
 def run_geometry(self,job,ref,stage):
  import numpy as np,trimesh
  torch=self.torch;pipe=self.pipe
  image=original.prepare_reference(ref);image.save(job/'condition.png')
  labels=['Image conditioning','Sparse shape','Structured shape','Decode']
  class Progress:
   i=0
   def update(self,n=1):
    self.i+=n;stage(labels[min(max(self.i-1,0),len(labels)-1)])
  with torch.no_grad():
   mesh=pipe.run(image=image,seed=0,pipeline_type='512',preprocess_image=False,
    sparse_structure_sampler_params={'steps':12},shape_slat_sampler_params={'steps':12},
    tex_slat_sampler_params={'steps':12},sparse_structure_resolution=32,max_num_tokens=49152,
    max_views=1,generate_texture_slat=False,use_tiled=True,pbar=Progress(),sampler='euler')[0]
   stage('Validate decoded geometry')
   v,f=original.verify_geometry(mesh.vertices.detach().cpu().numpy(),mesh.faces.detach().cpu().numpy())
   v=v[:,[0,2,1]].copy();v[:,2]*=-1
   result=trimesh.Trimesh(vertices=v,faces=f,process=False)
   stage('Export GLB')
   data=result.export(file_type='glb')
   if not isinstance(data,bytes) or data[:4]!=b'glTF' or original.has_embedded_pbr(data):raise ValueError('Unexpected geometry-only GLB')
   check=trimesh.load(io.BytesIO(data),file_type='glb',force='scene',process=False)
   geoms=list(check.geometry.values())
   if not geoms:raise ValueError('Empty mesh scene')
   total=sum(len(original.verify_geometry(g.vertices,g.faces)[1]) for g in geoms)
   if not 100<total<=5_000_000 or total!=len(f) or len(data)>150_000_000:raise ValueError('Invalid exact geometry bounds')
   return data,total
 def run(self,job,ref):
  self.current=job;start=time.monotonic();last=start;stages={}
  def stage(name):
   nonlocal last
   self.check();now=time.monotonic();stages[name]=now-last;last=now
   t=job/'stage.tmp';t.write_text(name,encoding='ascii');t.replace(job/'stage.txt')
   print('STAGE',name,flush=True)
  warm=self.pipe is not None
  stage('Prepare offline worker')
  v,key=self.verify()
  if not warm:self.initialize(v,key,stage)
  else:
   stage('Reuse verified CPU model state and runtime')
   self.memcheck()
  core,models,native,runtime,material,paths,stamps,report=v
  torch=self.torch
  # Exact pinned bytes and file identity remain verified per job.
  original.check_weights(models,stamps)
  torch.cuda.reset_peak_memory_stats(self.device)
  event_start=len(self.rng.events)
  data,faces=self.run_geometry(job,ref,stage)
  rng_events=self.rng.events[event_start:]
  original.check_weights(models,stamps)
  self.check()
  peak_reserved=torch.cuda.max_memory_reserved(self.device);peak_allocated=torch.cuda.max_memory_allocated(self.device)
  state=self.retain.idle()
  gc.collect();torch.cuda.synchronize(self.device);torch.cuda.empty_cache()
  allocated=torch.cuda.memory_allocated(self.device);reserved=torch.cuda.memory_reserved(self.device)
  if allocated>MAX_IDLE_ALLOCATED or reserved>MAX_IDLE_RESERVED:
   raise RuntimeError('Unsafe idle CUDA allocations; retire worker without admitting result')
  # Record exact loaded executable member identities; compare before next job.
  # No executable cache files are reused across process boundaries.
  roots=[ROOT,core,native,runtime,Path(sys.base_prefix).resolve(),Path(sys.prefix).resolve()]
  self.loaded_runtime=runtime_members(roots)
  self.check();stage('Complete')
  report=dict(report,gpu_tested=True,gpu=torch.cuda.get_device_name(self.device),
   resolution=512,steps=12,seed=0,result_triangles=faces,original_mesh_triangles=faces,
   output_bytes=len(data),output_sha256=hashlib.sha256(data).hexdigest(),texture_verified=False,
   output_has_pbr=False,seconds=time.monotonic()-start,stages=stages,
   peak_reserved_gib=peak_reserved/2**30,peak_allocated_gib=peak_allocated/2**30,
   persistent_research=True,warm=warm,initialization_count=self.imports,cpu_retention=state,rng_transition_events=rng_events,
   idle_allocated_bytes=allocated,idle_reserved_bytes=reserved,loaded_runtime_files=len(self.loaded_runtime))
  temp=job/'result.tmp'
  with temp.open('xb') as f:f.write(data)
  self.check();temp.replace(job/'result.glb')
  write_new(job/'report.json',report)
  self.current=None;self.jobs+=1
  return job/'result.glb'
 def close(self):
  if self.retain is not None:
   try:self.retain.close()
   except BaseException:pass
  # Parent always retires/terminates this private research process on any failure.
def main():
 if os.environ.get('TRELLIS_PERSISTENT_RESEARCH')!='1':raise PermissionError('Separate approved research launch required')
 if sha(ROOT/'trellis_fixed_worker.py')!=BASE_WORKER:raise ValueError('Original pinned worker changed')
 d=read_json(ROOT/'session.json')
 if set(d)!={'schema','session','identity','identity_sha256'} or d['schema']!=SCHEMA or not isinstance(d['session'],str) or not HEX64.fullmatch(d['session']) or identity_sha(d['identity'])!=d['identity_sha256']:
  raise ValueError('Invalid fixed session descriptor')
 i=d['identity']
 if set(i)!={'home','studio','models','runtime','gpu','driver','profile','manifest_sha256','runtime_pins'} or i['profile']!={'resolution':512,'steps':12,'seed':0,'quantization':'Q6_K','texture':False} or os.environ.get('CUDA_VISIBLE_DEVICES')!=i['gpu']:
  raise ValueError('Unexpected session profile or selected GPU')
 for k in ('home','studio','models','runtime'):safe(Path(i[k]),folder=True)
 g=Geometry(d)
 try:
  for count in range(3):
   line=sys.stdin.buffer.readline(MAX_REQUEST+1)
   if not line:return
   req=parse_request(line,d['session'],d['identity_sha256'])
   job,ref=job_for(ROOT,req)
   result=g.run(job,ref)
   write_new(job/'reply.json',{**req,'status':'ok','result_sha256':sha(result),'result_bytes':result.stat().st_size})
 finally:g.close()
if __name__=='__main__':main()


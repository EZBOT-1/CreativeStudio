"""Pinned Direct3D-V3 1.1 GPU runtime. No legacy/server-wide mutation."""
from contextlib import contextmanager
from hashlib import file_digest
from pathlib import Path
from tempfile import TemporaryDirectory
import json,os,re,shutil,socket,stat,subprocess,time,uuid
import requests
from direct3d11_native import build_graph,check_runtime,validate_proxy_glb
from job_control import Cancelled,managed_process

PROFILE='native-512-int8-refine'
ROOT='Direct3D-1.1-native'
SOURCE='81ede5430d11d1b4020e8bf0d84fbf990896696e'
REV='87eb28efa85057d6b2b4843b2641b22df8ede363'
REPO='https://huggingface.co/Comfy-Org/Direct3D-v3/resolve/'+REV+'/'
ASSET='assets/workflows/direct3d11-native-512-int8-api.json'
PORTABLE_URL='https://github.com/Comfy-Org/ComfyUI/releases/download/v0.49.0/ComfyUI_windows_portable_nvidia.7z'
PORTABLE_SHA='e9b0c0ca2cb171082f814489e106e377aaa20034aa3a9acb3ffd32667e95405d'
PORTABLE_BYTES=2061674932
WEIGHTS=(
 ('diffusion_models/direct3d_v3_1.1_512_int8_convrot.safetensors',1581910690,'97cd9133a051fe0b0d1035afac370ffaf572f5ec421a7f4a25c1c2fa2fa86f1f'),
 ('clip_vision/dino_v3_vit_h_bf16.safetensors',1681247696,'a29ef35101a16966972a0d50732a6f3a608ff7cfffb2afa9bbe9007cb842cc53'))
DINO_LICENSE='https://ai.meta.com/resources/models-and-libraries/dinov3-license/'
JSON_LIMIT=3_000_000

def digest(p):
 with p.open('rb') as f:return file_digest(f,'sha256').hexdigest()

def safe_path(p,root=None,folder=False):
 p=Path(p)
 if not p.is_absolute() or p.resolve(strict=True)!=p or '..' in p.parts or str(p).startswith(('\\\\','//')):
  raise ValueError('Model and runtime paths must be original local files or folders.')
 if root is not None and not p.is_relative_to(root):raise ValueError('The selected path leaves the approved location.')
 for piece in (p,*p.parents):
  info=piece.lstat()
  if piece.is_symlink() or getattr(info,'st_file_attributes',0)&1024:raise ValueError('Links and redirected folders are not used for refinement.')
 if not (p.is_dir() if folder else p.is_file()):raise ValueError('The required local file or folder is missing.')
 return p

def read_json(p,limit=JSON_LIMIT):
 with p.open('rb') as f:raw=f.read(limit+1)
 if len(raw)>limit:raise ValueError('Refinement metadata is too large.')
 value=json.loads(raw)
 if not isinstance(value,dict):raise ValueError('Invalid refinement metadata.')
 return value

def runtime_at(app):
 return Path(app).resolve().parent/'Runtimes'/ROOT

def runtime_info(app,verify_weights=False):
 base=safe_path(runtime_at(app),folder=True)
 marker=read_json(safe_path(base/'app/ready.json',base),65536)
 if (marker.get('schema'),marker.get('runtime'),marker.get('runtime_version'),marker.get('profile'),marker.get('source_commit'))!=(1,'direct3d11-comfy-native','0.49.0',PROFILE,SOURCE):
  raise ValueError('Direct3D 1.1 setup or repair is required.')
 if marker.get('python') not in {'python_embeded/python.exe','portable/python_embeded/python.exe'} or marker.get('model_root')!='models':
  raise ValueError('Unrecognized Direct3D runtime layout.')
 python=safe_path(base/marker['python'],base)
 source=marker.get('source')
 if source not in {'ComfyUI','portable/ComfyUI','ComfyUI-'+SOURCE}:raise ValueError('Unrecognized Direct3D source layout.')
 core=safe_path(base/source,base,folder=True);main=safe_path(core/'main.py',core)
 if '0.49.0' not in safe_path(core/'comfyui_version.py',core).read_text(encoding='utf-8')[:600]:
  raise ValueError('Direct3D 1.1 requires the verified ComfyUI 0.49 runtime.')
 overlay=None
 if source=='ComfyUI-'+SOURCE:
  if marker.get('overlay')!='overlay':raise ValueError('Unrecognized Direct3D dependency overlay.')
  overlay=safe_path(base/'overlay',base,folder=True)
 elif marker.get('portable_sha256')!=PORTABLE_SHA:raise ValueError('The portable Direct3D runtime is not the approved package.')
 model=safe_path(base/'models'/WEIGHTS[0][0],base)
 dino=base/'models'/WEIGHTS[1][0]
 encoder_location=marker.get('dino_abs_path') or marker.get('encoder_abs_path')
 if not dino.exists() and encoder_location:
  # Existing shared DINO may be reused only from documented local model directories.
  declared=Path(encoder_location);home=base.parent.parent
  roots=[home/'ComfyUI_windows_portable/ComfyUI/models/clip_vision',home/'Models',home/'PixelBackends']
  if not declared.is_absolute() or '..' in declared.parts or not any(declared.is_relative_to(where) for where in roots) or declared.name!=Path(WEIGHTS[1][0]).name:
   raise ValueError('The reviewed DINOv3 checkpoint is not at a supported local location.')
  dino=declared.resolve(strict=True)
  if not any(dino.is_relative_to(where) for where in roots) or dino.name!=declared.name:
   raise ValueError('The DINOv3 model redirect leaves the approved local model folders.')
 dino=safe_path(dino)
 for p,(_,size,pin) in zip((model,dino),WEIGHTS,strict=True):
  if p.stat().st_size!=size or verify_weights and digest(p)!=pin:raise ValueError('Direct3D model SHA-256 or file size does not match. Run Repair.')
 return {'base':base,'python':python,'core':core,'main':main,'overlay':overlay,'models':base/'models','dino':dino}

def status(app):
 try:runtime_info(app)
 except (OSError,ValueError,TypeError,RuntimeError):
  return {'ready':False,'message':'Setup needed: isolated ComfyUI 0.49, 512 INT8 weights and separately licensed DINOv3.'}
 return {'ready':True,'message':'Setup prepared: isolated Direct3D 1.1. Model hashes and live backend are checked before generation.'}

def validate_png(path):
 from PIL import Image
 safe_path(path)
 if path.stat().st_size>12_000_000:raise ValueError('Use a PNG smaller than 12 MB.')
 with Image.open(path) as im:
  if im.format!='PNG' or getattr(im,'n_frames',1)!=1 or not 32<=im.width<=2048 or not 32<=im.height<=2048:
   raise ValueError('Use a single aligned PNG between 32 and 2048 px in each dimension.')
  im.verify()


def _entry_args(info, job, port):
 if info['overlay']:
  # Fixed packaged entry; never invoke a command configured in ready.json.
  entry=Path(__file__).resolve().with_name('direct3d11_boot.py')
  args=[entry,info['core'],info['overlay']]
 else:args=[info['main']]
 return [info['python'],'-B','-I',*args,'--listen','127.0.0.1','--port',str(port),'--base-directory',job,
         '--models-directory',info['models'],'--input-directory',job/'input','--output-directory',job/'output',
         '--user-directory',job/'user','--temp-directory',job/'temp','--disable-all-custom-nodes',
         '--offline','--disable-auto-launch','--disable-metadata','--reserve-vram','1.25',
         '--extra-model-paths-config',job/'reviewed-encoder.yaml']

def _event(event):
 if event.is_set():raise Cancelled('Direct3D 1.1 canceled.')

def _request(client,base,method,path,body=None):
 response=client.request(method,base+path,json=body,timeout=(2,8),allow_redirects=False,stream=True)
 with response:
  if not response.ok or response.is_redirect:raise RuntimeError('Direct3D backend HTTP '+str(response.status_code)+'. Check its private runtime log.')
  raw=response.raw.read(JSON_LIMIT+1,decode_content=True)
 if len(raw)>JSON_LIMIT:raise RuntimeError('Direct3D backend response exceeded the limit.')
 parsed=json.loads(raw)
 if not isinstance(parsed,dict):raise RuntimeError('Invalid Direct3D backend response.')
 return parsed

def _pipeline(job,template,refname,meshname,token,port,event,state,child,client,submit=True):
 base='http://127.0.0.1:'+str(port)
 session=uuid.uuid4().hex
 if port in {8188,8190,8271,11434,11435}:raise ValueError('Refinement requires a private loopback port.')
 end=time.monotonic()+120
 while True:
  _event(event)
  if child.poll() is not None:raise RuntimeError('Direct3D backend closed before validation. Check the private runtime log.')
  try:
   stats=_request(client,base,'GET','/system_stats');break
  except requests.ConnectionError:
   if time.monotonic()>=end:raise TimeoutError('Direct3D backend did not start.')
   event.wait(.4)
 argv=stats.get('system',{}).get('argv') or []
 if str(job) not in argv or '--offline' not in argv or '--disable-all-custom-nodes' not in argv:
  raise RuntimeError('Direct3D did not connect to its owned offline backend.')
 if not any(d.get('type')=='cuda' for d in stats.get('devices',[]) if isinstance(d,dict)):
  raise RuntimeError('This Direct3D refinement profile requires a compatible NVIDIA CUDA runtime.')
 from direct3d11_native import NODES
 schema={}
 for kind in sorted(NODES):
  _event(event)
  payload=_request(client,base,'GET','/object_info/'+kind)
  if kind in payload:schema[kind]=payload[kind]
 check_runtime(stats,schema,encoder_reviewed=True)
 if not submit:return None
 graph=build_graph(template,stats,schema,proxy_name=meshname,image_name=refname,encoder_reviewed=True)
 graph['9']['inputs']['filename_prefix']='refine-'+token
 _event(event)
 state.update(message='Refining geometry on the isolated Direct3D 1.1 backend.',generation_stage='Generating geometry',overall_percent=None)
 started=_request(client,base,'POST','/prompt',{'prompt':graph,'client_id':session})
 job_id=started.get('prompt_id')
 if not isinstance(job_id,str) or not re.fullmatch('[a-f0-9-]{36}',job_id):raise RuntimeError('Direct3D rejected the fixed refinement graph.')
 end=time.monotonic()+600
 while time.monotonic()<end:
  _event(event)
  if child.poll() is not None:raise RuntimeError('The isolated Direct3D worker stopped before delivering geometry.')
  row=_request(client,base,'GET','/history/'+job_id).get(job_id)
  if row:
   if row.get('status',{}).get('status_str')!='success':raise RuntimeError('Direct3D refinement failed. Check the private runtime log.')
   paths=row.get('outputs',{}).get('9',{}).get('3d',[])
   if not isinstance(paths,list) or len(paths)!=1:raise ValueError('Expected one GLB from the native SaveGLB node.')
   output=paths[0];name=output.get('filename','')
   if output.get('subfolder')!='' or output.get('type')!='output' or not re.fullmatch('refine-'+token+r'_[0-9]+_\.glb',name):
    raise ValueError('Direct3D returned an unexpected destination.')
   return safe_path(job/'output'/name,job/'output')
  event.wait(.5)
 raise TimeoutError('Direct3D 1.1 exceeded the 10-minute job limit; its private backend stopped.')

@contextmanager
def private_worker(info,job,event):
 safe_path(job,folder=True)
 for part in ('input/3d','output','temp','user','profile'):(job/part).mkdir(parents=True,exist_ok=True)
 with socket.socket() as sock:
  sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
 if port in {8188,8190,8271,11434,11435}:raise RuntimeError('Could not reserve an isolated Direct3D port; retry.')
 (job/'reviewed-encoder.yaml').write_text('approved_dino:\n  clip_vision: '+json.dumps(info['dino'].parent.as_posix())+'\n',encoding='utf-8')
 env={k:os.environ[k] for k in ('SYSTEMROOT','WINDIR','SYSTEMDRIVE','COMSPEC','NUMBER_OF_PROCESSORS','PROCESSOR_ARCHITECTURE') if k in os.environ}
 env.update(PATH=os.pathsep.join([str(info['python'].parent),str(Path(env.get('WINDIR','C:/Windows'))/'System32')]),
            HOME=str(job/'profile'),USERPROFILE=str(job/'profile'),APPDATA=str(job/'profile'),
            LOCALAPPDATA=str(job/'profile'),TEMP=str(job/'temp'),TMP=str(job/'temp'),
            HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',PIP_NO_INDEX='1',PYTHONDONTWRITEBYTECODE='1')
 with (job/'runtime.log').open('xb') as log,managed_process(_entry_args(info,job,port),event,cwd=job,env=env,stdout=log) as proc:
  with requests.Session() as client:
   client.trust_env=False
   yield port,proc,client

FIXED_MODULES={
 'comfyui_version.py':'d7eeaa01efc0d825fc0e393e8807004ab70be606e9689b5531e1f52b660e4339',
 'comfy_extras/nodes_direct3d_v3.py':'38cd3aa1ce9d108a6b107ca7866b1adbaae3dc4628f5199e938fbec38f01eb1f',
 'comfy_extras/nodes_mesh_io.py':'ead4c7f00bd34ee110cc18e5ebca6ed8da8f52eb005edf5753c3c4fd225a8391',
 'comfy_extras/nodes_save_3d.py':'f0f51ca8e934e4babb07321ced48c9224740d48760fdb4dc2ebbf0270ed6dc11',
 'nodes.py':'03e3c5300ecb4ae80c5f18b72b825909e9a6a1cfa7e0c5eee5606e415cb1334d',
 'comfy/sd.py':'3fec57c8d8d23fbd7d86f62c2837347d26e6546f29446bcffa14b2bb61a10b2b',
 'comfy/clip_vision.py':'3ece3f1d6406a21337cc55b3a6e453e0cd4ff7d763978eaf32d8fe36f0292849'}

def refinement_route(app):
 from engine_registry import mode_for,require_route
 mode=mode_for(app)
 return require_route(mode,'native' if mode=='native' else 'external')

def fixed_runtime(info):
 # This exact portable build was tested. The overlay layout remains available through External.
 if info.get('overlay') is not None or info['core']!=info['base']/'portable/ComfyUI':
  raise ValueError('Direct3D fixed-call Native requires the reviewed portable 0.49 runtime. Choose External for other layouts.')
 for name,pin in FIXED_MODULES.items():
  if digest(safe_path(info['core']/name,info['core']))!=pin:raise ValueError('The reviewed Direct3D fixed-call runtime has changed. Choose External or repair the runtime.')
 return info

def fixed_cuda(app):
 from auto_device import local_hardware
 from gpu_distribution import primary_cuda_environment,gpu_tab
 from hardware import query_live_gpus,ram_usage
 h=local_hardware()
 if (h.get('cuda_driver_api') or {}).get('version',0)<13000:raise ValueError('Direct3D 1.1 Native requires a CUDA 13-capable NVIDIA driver.')
 token=gpu_tab.set('three')
 try:env=primary_cuda_environment(h,app=app,minimum_compute=7.5,minimum_vram=8)
 finally:gpu_tab.reset(token)
 selected=env.get('CUDA_VISIBLE_DEVICES')
 if not isinstance(selected,str) or not selected or ',' in selected:raise ValueError('Direct3D 1.1 Native requires one compatible selected NVIDIA GPU.')
 try:samples=query_live_gpus() or []
 except (OSError,ValueError,RuntimeError,subprocess.SubprocessError):samples=[]
 cards=[g for g in samples if selected.lower()==str(g.get('uuid') or '').lower() or selected==str(g.get('smi_index'))]
 if len(cards)!=1 or not isinstance(cards[0].get('free_gb'),(int,float)) or cards[0]['free_gb']<7:raise ValueError('Direct3D 1.1 Native needs at least 7 GiB free VRAM on the selected GPU.')
 ram=ram_usage()
 if ram and ram['total_gb']-ram['used_gb']<12:raise ValueError('Direct3D 1.1 Native needs at least 12 GiB available system memory.')
 return env

def fixed_refine(app,info,job,proxy,image,state,event):
 info=fixed_runtime(info);selection=fixed_cuda(app)
 for part in ('output','temp','user','profile'):(job/part).mkdir(parents=True,exist_ok=True)
 worker=safe_path(Path(__file__).resolve().with_name('direct3d11_fixed_worker.py')) if not getattr(__import__('sys'),'frozen',False) else safe_path(Path(app)/'direct3d11_fixed_worker.py',Path(app))
 env={k:os.environ[k] for k in ('SYSTEMROOT','WINDIR','SYSTEMDRIVE','COMSPEC','NUMBER_OF_PROCESSORS','PROCESSOR_ARCHITECTURE') if k in os.environ}
 env.update(PATH=os.pathsep.join([str(info['python'].parent),str(Path(env.get('WINDIR','C:/Windows'))/'System32')]),HOME=str(job/'profile'),USERPROFILE=str(job/'profile'),APPDATA=str(job/'profile'),LOCALAPPDATA=str(job/'profile'),TEMP=str(job/'temp'),TMP=str(job/'temp'),HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',PIP_NO_INDEX='1',PYTHONDONTWRITEBYTECODE='1',CUDA_CACHE_PATH=str(job/'profile/cuda'),**selection)
 args=[info['python'],'-I','-Bu',worker,info['core'],safe_path(info['models']/WEIGHTS[0][0],info['base']),info['dino'],proxy,image,job]
 labels={'Loading encoder and proxy','Conditioning geometry','Loading denoiser','Generating geometry','Decoding geometry','Exporting GLB','Complete'}
 deadline=time.monotonic()+600
 state.update(message='Starting Direct3D 1.1 fixed-call worker.',generation_stage='Loading Direct3D',overall_percent=None)
 with (job/'fixed-runtime.log').open('xb') as log,managed_process(args,event,cwd=job,env=env,stdout=log) as proc:
  while proc.poll() is None:
   _event(event)
   if time.monotonic()>deadline:raise TimeoutError('Direct3D 1.1 Native exceeded ten minutes.')
   try:label=(job/'fixed-stage.txt').read_text(encoding='ascii').strip()
   except OSError:label=''
   if label in labels:state.update(generation_stage=label,message=label)
   event.wait(.5)
  _event(event)
  if proc.returncode:raise RuntimeError('Direct3D 1.1 Native failed. Review fixed-runtime.log or choose External.')
 result=safe_path(job/'fixed-result.glb',job)
 metrics=read_json(safe_path(job/'fixed-metrics.json',job),65536)
 state['metrics']=metrics
 return result

def _new_job(app):
 app=safe_path(Path(app).resolve(),folder=True)
 out=app/'generated'/'direct3d11'
 if out.resolve()!=out:raise ValueError('The Direct3D output directory may not redirect outside Creative Studio.')
 out.mkdir(parents=True,exist_ok=True);safe_path(out,app,folder=True)
 job=out/uuid.uuid4().hex
 job.mkdir(exist_ok=False)
 return job

def refine(app,proxy,reference,state,event,*,route=None):
 app=Path(app).resolve()
 from engine_registry import mode_for,require_route
 from engine_policy import active_mode
 mode=active_mode.get() or mode_for(app)
 route=require_route(mode,('native' if mode=='native' else 'external') if route is None else route)
 if route not in ('native','external'):raise ValueError('Unknown refinement backend.')
 source=safe_path(proxy,app);image=safe_path(reference,app)
 info=runtime_info(app,verify_weights=True)
 template_path=safe_path(app/ASSET,app)
 if digest(template_path)!='db3c87ec17acf2ca1b4eec9985b709ab3e63ba24b51bfc4dfcaFC49F5D86D7F9'.lower():
  raise ValueError('The fixed Direct3D graph differs from this installer. Repair Creative Studio.')
 template=read_json(template_path)
 _event(event);job=_new_job(app)
 token=uuid.uuid4().hex
 proxy_copy=job/'input/3d'/('qa-'+token+'.glb');proxy_copy.parent.mkdir(parents=True)
 image_copy=job/'input'/('qa-'+token+'.png')
 validate_proxy_glb(source);validate_png(image)
 try:
  shutil.copyfile(source,proxy_copy);shutil.copyfile(image,image_copy)
  # Validate the exact bytes the backend reads, not just their source.
  validate_proxy_glb(safe_path(proxy_copy,job));validate_png(safe_path(image_copy,job))
  if route=='native':
   result=fixed_refine(app,info,job,proxy_copy,image_copy,state,event)
  else:
   state.update(message='Checking Direct3D 1.1 model and graph.',generation_stage='Starting isolated backend')
   with private_worker(info,job,event) as (port,proc,client):
    result=_pipeline(job,template,image_copy.name,'3d/'+proxy_copy.name,token,port,event,state,proc,client)
  _event(event)
  validate_proxy_glb(result,max_bytes=150_000_000,max_triangles=5_000_000)
  final=job/'Direct3D 1.1 Refined Geometry.glb'
  result.replace(final)
  return safe_path(final,job)
 finally:
  for path in (proxy_copy,image_copy):
   if path.is_file() and path.resolve()==path and path.stat().st_nlink==1:path.unlink()

def plan(app):
 current=status(app)
 return {**current,'runtime_url':PORTABLE_URL,'download_bytes':PORTABLE_BYTES+sum(n for _,n,_ in WEIGHTS),
         'model_license':'MIT','encoder_license_url':DINO_LICENSE,
         'setup_note':'Reuse the reviewed 0.49 runtime when available. Otherwise download official pinned CUDA runtime + 2 weights to an isolated folder. No changes to legacy Direct3D or shared ComfyUI.'}

def install(app,state,event,approved=False,encoder_approved=False):
 """Pin the manufacturer's complete portable build and model bytes, no pip/git."""
 if approved is not True or encoder_approved is not True:
  raise PermissionError('Approve required files and separately review the DINOv3 license.')
 from runtime_setup import Setup
 app=Path(app).resolve()
 try:
  runtime_info(app,verify_weights=True)
 except (OSError,ValueError,TypeError,RuntimeError):
  pass
 else:
  state['message']='The verified isolated Direct3D runtime is already prepared.'
  return
 if os.name!='nt':raise RuntimeError('The isolated Direct3D 1.1 bundle requires Windows x64 and a compatible NVIDIA CUDA driver.')
 tar=safe_path(Path(os.environ.get('SystemRoot','C:/Windows'))/'System32/tar.exe')
 from auto_device import local_hardware
 driver=local_hardware().get('cuda_driver_api') or {}
 if (driver.get('version') or 0)<13000 or not any((d.get('compute_capability') or 0)>=7.5 for d in driver.get('devices',[])):
  raise RuntimeError('Official portable Direct3D setup needs an NVIDIA driver supporting CUDA 13 and a compatible GPU.')
 setup=Setup(app,state,event,approved=True);setup.plan_steps(4)
 base=runtime_at(app);parent=base.parent
 if parent.resolve()!=parent:raise ValueError('The runtime install folder may not be a redirected path.')
 parent.mkdir(parents=True,exist_ok=True);safe_path(parent,folder=True)
 if shutil.disk_usage(parent).free<20_000_000_000:raise RuntimeError('Free at least 20 GB to prepare this separate Direct3D runtime.')
 work=parent/('Direct3D-1.1-prepare-'+uuid.uuid4().hex);work.mkdir(exist_ok=False)
 setup.step('Downloading the pinned ComfyUI 0.49 portable CUDA archive.')
 pack=setup.download(PORTABLE_URL,'direct3d11-comfy-049-nvidia.7z',PORTABLE_SHA)
 if pack.stat().st_size!=PORTABLE_BYTES:raise ValueError('Official runtime size differs from the reviewed pin.')
 # List before extraction. The pin fixes the publisher bytes; this also refuses unsafe member paths or links.
 from job_control import run as run_command
 def listing(*args):
  result=run_command([tar,*args,pack],event,timeout=120,env=setup.env)
  if result.returncode:raise RuntimeError('Could not validate the official Direct3D runtime archive.')
  return result.stdout.splitlines()
 members=listing('-tf');details=listing('-tvf')
 if not members or len(members)!=len(details) or len(members)>130_000:
  raise ValueError('Unexpected archive member listing.')
 if any(not line or line[0] not in {'d','-'} for line in details):
  raise ValueError('Archive links and nonregular members are not supported.')
 for name in members:
  parts=name.replace(chr(92),'/').rstrip('/').split('/')
  if not parts or parts[0]!='ComfyUI_windows_portable' or any(not part or part in {'.','..'} or ':' in part or any(ord(x)<32 for x in part) for part in parts):
   raise ValueError('Unsafe portable runtime path.')
 setup.command([tar,'-xf',pack,'-C',work]);setup.complete_step()
 incoming=safe_path(work/'ComfyUI_windows_portable',work,folder=True)
 py=safe_path(incoming/'python_embeded/python.exe',incoming)
 if not (incoming/'ComfyUI/main.py').is_file():raise RuntimeError('Official portable layout is incomplete.')
 for rel,size,pin in WEIGHTS:
  setup.step('Preparing '+Path(rel).name)
  cached=setup.download(REPO+rel,'direct3d11-'+Path(rel).name,pin)
  if cached.stat().st_size!=size:raise ValueError('Model metadata size differs from the pin.')
  destination=incoming/'models'/rel;destination.parent.mkdir(parents=True,exist_ok=True)
  shutil.copyfile(cached,destination);setup.complete_step()
 receipt={'schema':1,'runtime':'direct3d11-comfy-native','runtime_version':'0.49.0','profile':PROFILE,'source_commit':SOURCE,
          'python':'python_embeded/python.exe','source':'ComfyUI','model_root':'models','portable_sha256':PORTABLE_SHA}
 (incoming/'app').mkdir(exist_ok=False)
 model_info={'python':py,'core':incoming/'ComfyUI','main':incoming/'ComfyUI/main.py','overlay':None,'models':incoming/'models','dino':incoming/'models'/WEIGHTS[1][0]}
 setup.step('Checking native ComfyUI node schemas, CUDA device and exact model slots.')
 test=work/'health';test.mkdir()
 with private_worker(model_info,test,event) as (port,proc,client):
  _pipeline(test,None,'','','',port,event,state,proc,client,submit=False)
 setup.check();setup.complete_step()
 (incoming/'app/ready.json').write_text(json.dumps(receipt,indent=2),encoding='utf-8')
 old=None
 if base.exists():
  safe_path(base,parent,folder=True);old=parent/(ROOT+'-backup-'+uuid.uuid4().hex[:8]);base.rename(old)
 try:incoming.rename(base)
 except OSError:
  if old is not None and not base.exists():old.rename(base)
  raise
 runtime_info(app)
 state['message']='Direct3D 1.1 setup verified. Choose a coarse GLB and aligned PNG to refine.'

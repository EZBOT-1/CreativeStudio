"""Fixed reviewed WanGP Pixal3D standalone geometry worker. No graph or server."""
import argparse,hashlib,importlib.metadata,json,math,os,struct,sys,time
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from pixal_wangp_common import PROFILE,REVISION,PUBLISHER_REVISION,safe_path,digest,descriptor,validate_asset
PROVIDER='WanGP by DeepBeepMeep'
def inside(path,job):
 if isinstance(path,int):return True
 try:
  value=os.fsdecode(path)
  if value.casefold()==os.devnull.casefold():return True
  if value.startswith('\\\\?\\'):value=value[4:]
  if value.startswith(('\\\\','//')):return False
  return Path(value).resolve().is_relative_to(job)
 except (TypeError,ValueError,OSError,RuntimeError):return False
def audit(job,event,args):
 if event in ('socket.connect','socket.getaddrinfo','socket.gethostbyname','socket.gethostbyname_ex'):raise PermissionError('Offline standalone Pixal3D: '+event)
 if event=='open':
  path,_,flags=args
  if flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND) and not inside(path,job):raise PermissionError('Outside Pixal3D workspace write')
 elif event in ('os.mkdir','os.remove','os.rmdir','os.chmod','os.utime') and not inside(args[0],job):raise PermissionError('Outside Pixal3D workspace mutation')
 elif event in ('os.rename','os.replace') and not all(inside(x,job) for x in args[:2]):raise PermissionError('Outside Pixal3D workspace rename')
def read_request(job,pins,gpu):
 p=safe_path(job/'request.json',job)
 if p.stat().st_size>32768:raise ValueError('Invalid Pixal3D request')
 data=json.loads(p.read_bytes())
 if set(data)!= {'assets','gpu'} or data['gpu']!=gpu or set(data['assets'])!=set(pins['assets']):raise ValueError('Invalid Pixal3D request assets/profile')
 paths={}
 for name,row in pins['assets'].items():
  item=data['assets'][name];path=safe_path(Path(item['path']))
  mode=validate_asset(path,row)
  if item['verification']!=mode:raise ValueError('Pixal3D asset identity changed.')
  paths[name]=path
 return paths
def bind_locator(fl,paths):
 original=fl.locate_file
 def mapped(file_name,create_path_if_none=False,error_if_none=True,extra_paths=None):
  key=str(file_name).replace(chr(92),'/')
  if key in paths:return str(safe_path(paths[key]))
  return original(file_name,create_path_if_none=create_path_if_none,error_if_none=error_if_none,extra_paths=extra_paths)
 fl.locate_file=mapped
 return mapped
def validate_mesh(p):
 with p.open('rb') as f:
  magic,ver,total,jlen,jtype=struct.unpack('<5I',f.read(20))
  if magic!=0x46546c67 or ver!=2 or total!=p.stat().st_size or jtype!=0x4e4f534a or jlen>16*1024**2 or total>150_000_000:raise ValueError('Invalid GLB')
  doc=json.loads(f.read(jlen));n,kind=struct.unpack('<2I',f.read(8))
  if kind!=0x004e4942 or n>150_000_000:raise ValueError('Invalid GLB buffer')
  blob=f.read(n)
  if len(blob)!=n:raise ValueError('Incomplete GLB buffer')
 if any(x.get('uri') for x in doc.get('buffers',[])) or doc.get('images'):raise ValueError('Geometry-only GLB contains external or image resources')
 faces=0
 for mesh in doc['meshes']:
  for prim in mesh['primitives']:
   if prim.get('mode',4)!=4:raise ValueError('Non-triangle GLB')
   a=doc['accessors'][prim['attributes']['POSITION']];v=doc['bufferViews'][a['bufferView']]
   if a['type']!='VEC3' or a['componentType']!=5126 or not 0<a['count']<=1_500_000:raise ValueError('Invalid mesh positions')
   offset=v.get('byteOffset',0)+a.get('byteOffset',0);stride=v.get('byteStride',12)
   if not 0<=offset<=len(blob) or stride<12 or offset+(a['count']-1)*stride+12>len(blob):raise ValueError('Invalid position bounds')
   for i in range(a['count']):
    if not all(math.isfinite(x) for x in struct.unpack_from('<3f',blob,offset+i*stride)):raise ValueError('Non-finite mesh')
   if 'indices' in prim:
    idx=doc['accessors'][prim['indices']];iv=doc['bufferViews'][idx['bufferView']]
    fmt={5121:'B',5123:'H',5125:'I'}[idx['componentType']]
    offset=iv.get('byteOffset',0)+idx.get('byteOffset',0);size=struct.calcsize('<'+fmt);stride=iv.get('byteStride',size)
    if idx['type']!='SCALAR' or not 0<idx['count']<=1_500_000 or idx['count']%3 or offset<0 or stride<size or offset+(idx['count']-1)*stride+size>len(blob):raise ValueError('Invalid index bounds')
    for i in range(idx['count']):
     if struct.unpack_from('<'+fmt,blob,offset+i*stride)[0]>=a['count']:raise ValueError('Invalid mesh index')
    faces+=idx['count']//3
   else:
    if a['count']%3:raise ValueError('Invalid triangle count')
    faces+=a['count']//3
 if not 0<faces<=500000:raise ValueError('Invalid fixed Pixal3D triangle count')
 return faces
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--job',required=True);ap.add_argument('--gpu',required=True);ap.add_argument('--preflight-only',action='store_true');a=ap.parse_args()
 job=safe_path(Path(a.job).absolute(),folder=True)
 if job!=HERE or os.environ.get('CUDA_VISIBLE_DEVICES')!=a.gpu:raise ValueError('Pixal3D isolated profile mismatch')
 pins=descriptor(job/'pixal-wangp-pins.json');paths=read_request(job,pins,a.gpu);clone=safe_path(job/'WanGP',job,folder=True)
 source_files=pins['source_files']
 for rel,row in source_files.items():
  p=safe_path(clone/rel,clone)
  if p.stat().st_size!=row['bytes'] or digest(p)!=row['sha256']:raise ValueError('WanGP reviewed source changed.')
 actual={p.relative_to(clone).as_posix() for p in clone.rglob('*') if p.is_file()}
 if actual!=set(source_files):raise ValueError('Unexpected executable or source files in private WanGP clone.')
 if digest(Path(sys.executable))!=pins['runtime']['python_exe_sha256'] or '.'.join(map(str,sys.version_info[:3]))!=pins['runtime']['python']:raise ValueError('Pixal3D reviewed Python runtime differs.')
 for pkg,expected in pins['runtime']['dependencies'].items():
  if importlib.metadata.version(pkg)!=expected:raise ValueError('Pixal3D reviewed dependency differs: '+pkg)
 for name in ('HF_HUB_OFFLINE','TRANSFORMERS_OFFLINE'):
  if os.environ.get(name)!='1':raise ValueError('Offline guard missing.')
 if a.preflight_only:
  (job/'preflight.json').write_text(json.dumps({'profile':PROFILE,'source_files':len(source_files),'verified_assets':len(paths),'provider':PROVIDER,'gpu_run':False,'runtime_dependencies_verified':True}),encoding='utf8');print('CPU preflight passed; no GPU',flush=True);return
 cfgp=clone/'wgp_config.json';cfg=json.loads(cfgp.read_bytes())
 cfg['checkpoints_paths']=[str(clone/'ckpts')];cfg['compile']='off';cfg['keep_models_loaded']=False;cfg['save_path']=str(job/'output');cfg['image_save_path']=str(job/'output')
 cfgp.write_text(json.dumps(cfg,indent=2),encoding='utf8')
 ref=safe_path(job/'input/reference.png',job)
 def stage(s):
  p=job/'stage.txt';tmp=job/'stage.tmp';tmp.write_text(s,encoding='ascii');tmp.replace(p)
 sys.dont_write_bytecode=True;os.chdir(clone);sys.path.insert(0,str(clone));sys.addaudithook(lambda e,a:audit(job,e,a))
 stage('Loading WanGP provider')
 from shared.utils import files_locator as fl
 bind_locator(fl,paths)
 import torch
 if not torch.cuda.is_available() or torch.cuda.device_count()!=1 or torch.cuda.get_device_capability(0)!=(12,0) or torch.version.cuda!='13.0':raise ValueError('Standalone Pixal3D tested CUDA device/runtime required.')
 from shared.api import init
 started=time.monotonic()
 session=init(root=clone,output_dir=job/'output',cli_args=['--attention','sdpa','--profile','4'],console_output=True,console_isatty=False)
 fl.set_checkpoints_paths([str(clone/'ckpts')])
 for name,path in paths.items():
  if fl.locate_file(name)!=str(path):raise ValueError('Expected exact Pixal3D asset lookup.')
 settings=session.get_default_settings('pixal3d')
 settings.update({'model_type':'pixal3d','prompt':'Pixal3D geometry','image_mode':1,'video_prompt_type':'I','num_inference_steps':12,'guidance_scale':7.5,'batch_size':1,'seed':42,'custom_settings':{'max_faces':500000},'image_refs':[str(ref)],'remove_background_images_ref':1,'prompt_enhancer':''})
 task=session.submit_task(settings)
 stages={'loading_model':'Loading shape model','encoding_text':'Encoding reference','inference':'Generating geometry','decoding':'Decoding mesh'}
 last=None
 for event in task.events.iter(timeout=.2):
  if event.kind=='progress':
   p=event.data;s=stages.get(p.phase)
   if s and s!=last:stage(s);last=s
 result=task.result()
 if not result.success:raise RuntimeError(str(result.errors)[-1500:])
 stage('Exporting geometry')
 candidates=[p for p in (job/'output').rglob('*.glb') if p.is_file()]
 if len(candidates)!=1:raise ValueError('Expected one Pixal3D GLB.')
 p=safe_path(candidates[0],job);faces=validate_mesh(p);target=job/'result.glb'
 if target.exists():raise ValueError('Pixal3D result already exists.')
 p.replace(target)
 report={'profile':PROFILE,'provider':PROVIDER,'publisher_revision':PUBLISHER_REVISION,'source_revision':REVISION,'offline':True,'cuda_tested':True,'textures_requested':False,'triangles':faces,'bytes':target.stat().st_size,'sha256':digest(target),'seconds':time.monotonic()-started,'peak_reserved_vram_gb':torch.cuda.max_memory_reserved()/1024**3,'peak_allocated_vram_gb':torch.cuda.max_memory_allocated()/1024**3}
 (job/'report.json').write_text(json.dumps(report),encoding='utf8');stage('Complete')
if __name__=='__main__':main()


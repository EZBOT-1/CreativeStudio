"""Private production worker: fixed local Hi3D compute calls, no workflow or HTTP server.
Uses exactly the installed reviewed Hi3D community compute code / Comfy 0.47.
Native mode uses this isolated process.
"""
import hashlib,importlib.util,json,os,sys,time
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
from hi3d_native_common import digest,safe_path,WEIGHTS_PINS,CODE_PINS,CORE_PINS

def run():
 if len(sys.argv)!=4:raise ValueError('expected private job, compute core and model root')
 job,core,models=map(Path,sys.argv[1:])
 job=safe_path(job,folder=True);core=safe_path(core,folder=True);models=safe_path(models,folder=True)
 root=safe_path(job/'code',job,folder=True)
 mesh=safe_path(job/'base.glb',job);image=safe_path(job/'reference.png',job)
 settings=json.loads(safe_path(job/'settings.json',job).read_text(encoding='utf8'))
 if set(settings)!= {'resolution','steps','seed','scheduler','remove_debris'} or settings['resolution']!=512:
  raise ValueError('Hi3D Native supports 512 only.')
 if type(settings['steps'])!=int or not 1<=settings['steps']<=200 or type(settings['seed'])!=int or not 0<=settings['seed']<=2**53-1 or settings['scheduler'] not in ('heun','euler') or type(settings['remove_debris']) not in (float,int) or not 0<=settings['remove_debris']<=1:
  raise ValueError('Invalid refinement settings.')
 def safe(p,within):return safe_path(p,within)
 for name in ('model.glb','report.json'):
  if (job/name).exists():raise ValueError('QA output directory not new')
 start=time.monotonic();last=start;stages={}
 def stage(label):
  nonlocal last
  now=time.monotonic();stages[label]=now-last;last=now
  p=job/'progress.tmp';p.write_text(json.dumps({'stage':label}));p.replace(job/'progress.json')
  print(label,flush=True)
 safe(mesh,job);safe(image,job)
 for name,row in WEIGHTS_PINS.items():
  p=safe(models/name,models)
  if p.stat().st_size!=row['size'] or digest(p)!=row['sha256']:raise ValueError('Hi3D weight integrity check failed.')
 for name,pin in CODE_PINS.items():
  if digest(safe(root/name,root))!=pin:raise ValueError('Hi3D compute code changed.')
 for name,pin in CORE_PINS.items():
  if digest(safe(core/name,core))!=pin:raise ValueError('Comfy compute code changed.')
 stage('Verified input and model pins')
 os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',PIP_NO_INDEX='1',HF_HUB_DISABLE_TELEMETRY='1')
 os.chdir(job);sys.path.insert(0,str(core))
 sys.argv=[sys.argv[0],'--base-directory',str(job),'--models-directory',str(models),'--input-directory',str(job/'input'),
  '--output-directory',str(job/'output'),'--temp-directory',str(job/'temp'),'--user-directory',str(job/'user'),
  '--offline','--disable-all-custom-nodes','--disable-dynamic-vram','--disable-async-offload','--disable-fast-disk',
  '--disable-auto-launch','--disable-metadata','--reserve-vram','2']
 import comfy.options;comfy.options.enable_args_parsing()
 import torch,numpy as np
 from PIL import Image,ImageOps
 from comfy_api.latest import Types
 from comfy_extras.nodes_mesh_io import Get3DComponents
 from comfy_extras.nodes_save_3d import mesh_item_to_glb_bytes
 import comfy.clip_vision
 if not torch.cuda.is_available() or torch.cuda.device_count()!=1:raise RuntimeError('One selected compatible CUDA GPU required.')
 free,total=torch.cuda.mem_get_info(0)
 if free<10*2**30:raise RuntimeError('Insufficient VRAM for Hi3D test')
 torch.cuda.reset_peak_memory_stats(0)
 spec=importlib.util.spec_from_file_location('reviewed_hi3d',root/'__init__.py',submodule_search_locations=[str(root)])
 package=importlib.util.module_from_spec(spec);sys.modules[spec.name]=package;spec.loader.exec_module(package)
 nodes=sys.modules['reviewed_hi3d.nodes']
 stage('Loaded fixed compute API')
 with torch.inference_mode():
  with Image.open(image) as original:ar=np.asarray(ImageOps.exif_transpose(original).convert('RGBA'),dtype=np.float32)/255
  rgb=torch.from_numpy(ar[:,:,:3].copy())[None];alpha=torch.from_numpy(ar[:,:,3].copy())[None]
  geometry=Get3DComponents.execute(Types.File3D(str(mesh))).result[0]
  vertices=geometry.vertices[0];faces_in=geometry.faces[0]
  if min(len(vertices),len(faces_in))<1 or not torch.isfinite(vertices).all() or faces_in.min()<0 or faces_in.max()>=len(vertices):raise ValueError('Invalid source geometry.')
  transformer=nodes.Hi3DTransformerLoader.execute('creative-studio-hi3d/transformer_512/model.safetensors'.replace('/',os.sep),'fp8_e4m3fn').result[0]
  vae=nodes.Hi3DVAELoader.execute('creative-studio-hi3d/vae/model.safetensors'.replace('/',os.sep),'fp16').result[0]
  clip=comfy.clip_vision.load(str(models/'clip_vision/creative-studio-hi3d/clip-vit-large-patch14.safetensors'))
  dino=comfy.clip_vision.load(str(models/'clip_vision/creative-studio-hi3d/dinov2-large.safetensors'))
  stage('Loaded models')
  cond=nodes.Hi3DConditioning.execute(dino,clip,rgb,alpha).result[0]
  stage('Conditioned reference')
  refined=nodes.Hi3DRefineMesh.execute(transformer_512=transformer,vae=vae,conditioning=cond,mesh=geometry,resolution='512',
   steps=settings['steps'],seed=settings['seed'],coarse_mesh_axes=nodes.AXES_GLTF,output_frame='match input',target_faces=-1,remove_debris=settings['remove_debris'],scheduler=settings['scheduler']).result[0]
  stage('Refined geometry')
  verts=refined.vertices[0];faces=refined.faces[0]
  if min(len(verts),len(faces))<100 or len(faces)>8_000_000 or not torch.isfinite(verts).all() or faces.min()<0 or faces.max()>=len(verts):raise ValueError('Invalid refined geometry.')
  data=mesh_item_to_glb_bytes(refined,0,{})
  if not data or data[:4]!=b'glTF' or len(data)>300_000_000:raise ValueError('Invalid refined GLB.')
  tmp=job/'model.tmp';tmp.write_bytes(data);tmp.replace(job/'model.glb')
  stage('Exported GLB')
 output=job/'model.glb'
 report={'route':'local fixed Hi3D compute calls (Comfy libraries, no server or graph)','input_mesh_sha256':digest(mesh),'input_image_sha256':digest(image),
   'profile':settings,
   'triangles':int(len(faces)),'vertices':int(len(verts)),'sha256':digest(output),'bytes':output.stat().st_size,
   'elapsed':time.monotonic()-start,'stages':stages,'gpu':torch.cuda.get_device_name(0),'peak_reserved_gib':torch.cuda.max_memory_reserved(0)/2**30}
 (job/'report.json').write_text(json.dumps(report,indent=2))
 print(json.dumps(report),flush=True)

if __name__=='__main__':run()

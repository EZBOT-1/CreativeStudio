"""Fixed local VecShape INT8 inference; no workflow graph, server, or ComfyUI imports.

The installed, reviewed VecShape compute source is snapshotted by the parent.
Only pinned model data paths and a private staged RGBA image are accepted.
"""
from pathlib import Path
import importlib.util, json, os, sys, time

def _load_common():
    spec=importlib.util.spec_from_file_location('vecshape_review_pins',Path(__file__).resolve().with_name('vecshape_native_common.py'))
    common=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(common)
    return common

def _write(path,value):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(value),encoding='utf8')
    tmp.replace(path)

def _reject_comfy_modules():
    if any(k=='comfy' or k.startswith('comfy.') or k in {'folder_paths','comfy_api','execution'} or k.startswith('comfy_api.') for k in sys.modules):
        raise RuntimeError('Unexpected ComfyUI module in the native worker.')

def main():
    if len(sys.argv)!=4:raise ValueError('Invalid VecShape worker arguments.')
    common=_load_common()
    job=common.safe_path(Path(sys.argv[1]),folder=True)
    weights=common.safe_path(Path(sys.argv[2]),folder=True)
    dino=common.safe_path(Path(sys.argv[3]),folder=True)
    source=common.safe_path(job/'reference.png',job)
    code=common.safe_path(job/'code',job,folder=True)
    if any((job/p).exists() for p in ('fixed-result.glb','fixed-result.tmp','metrics.json')):
        raise ValueError('VecShape requires an unused private job.')
    os.chdir(job)
    os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',PIP_NO_INDEX='1')
    start=time.monotonic();last=start;current='Verifying local VecShape files';stages={}
    def report(next_label=None,percent=None):
        nonlocal last,current
        if next_label is not None:
            now=time.monotonic()
            stages[current]=stages.get(current,0)+now-last;last=now;current=next_label
        _write(job/'progress.json',{'stage':current,'stage_percent':percent})
    report()
    # A second source check ensures the snapshot is exact at import time.
    for rel,pin in common.CODE_PINS.items():
        if common.digest(common.safe_path(code/rel,code))!=pin:raise ValueError('Reviewed VecShape compute source changed.')
    stamps=[]
    for root,pins in ((weights,common.WEIGHTS_PINS),(dino,common.DINO_PINS)):
        for rel,(size,pin) in pins.items():
            p=common.safe_path(root/rel,root);st=p.stat()
            if st.st_size!=size or common.digest(p)!=pin:raise ValueError('VecShape or DINO weight integrity check failed.')
            stamps.append((p,st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns))
    def unchanged():
        for p,dev,ino,size,mtime in stamps:
            st=common.safe_path(p).stat()
            if (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns)!=(dev,ino,size,mtime):
                raise ValueError('VecShape model files changed after verification.')
    report('Loading runtime')
    # Import only the fixed package copied into the private job, never the
    # surrounding custom-node entrypoint, arbitrary custom_nodes or graphs.
    sys.path.insert(0,str(code))
    import numpy as np, torch, trimesh
    from PIL import Image
    from torchvision.transforms import functional as TF
    from transformers import AutoModel
    from vecshape.models import ShapeVAEDecoder,VecSetDiT
    from vecshape.models import attention as attn
    from vecshape.models.checkpoint import load_model,read_config
    from vecshape.models.quant import set_matmul_mode
    from vecshape.schedulers import sample_velocity
    from vecshape.utils.mesh import SurfaceGrid
    _reject_comfy_modules()
    if not torch.cuda.is_available() or torch.cuda.device_count()!=1:raise RuntimeError('One selected NVIDIA CUDA device is required.')
    device=torch.device('cuda:0');torch.cuda.set_device(device)
    free,_=torch.cuda.mem_get_info(device)
    if free<10*2**30:raise RuntimeError('VecShape Native needs 10 GiB free on the selected GPU.')
    torch.cuda.reset_peak_memory_stats(device)
    unchanged()
    idx=read_config(weights/'model_index.json')
    vae=read_config(weights/'vea/config.json')
    report('Loading shape models')
    dit=load_model(VecSetDiT,read_config(weights/'dit/config.json'),weights/'dit/model.safetensors')
    for module in dit.modules():
        if isinstance(module,torch.nn.Linear):module.half()
    set_matmul_mode(dit,'fp16_accum')
    decoder=load_model(ShapeVAEDecoder,vae['architecture'],weights/'vea/model.safetensors')
    unchanged()
    report('Encoding reference')
    encoder=AutoModel.from_pretrained(dino,local_files_only=True,trust_remote_code=False).eval().requires_grad_(False)
    with Image.open(source) as im:ar=np.array(im.convert('RGBA'))
    rgb=ar[:,:,:3];alpha=ar[:,:,3];rr,cc=np.nonzero(alpha)
    if rr.size<.001*alpha.size:raise ValueError('The foreground image has no visible subject.')
    rgb=rgb[rr.min():rr.max()+1,cc.min():cc.max()+1];alpha=alpha[rr.min():rr.max()+1,cc.min():cc.max()+1]
    coverage=alpha[...,None]/255.
    pic=Image.fromarray((255*(1-coverage)+rgb*coverage).astype(np.uint8))
    side=max(pic.size)
    canvas=Image.new('RGB',(side,side),'white')
    canvas.paste(pic,((side-pic.width)//2,(side-pic.height)//2));canvas=canvas.resize((1024,1024),Image.Resampling.BILINEAR)
    pixels=TF.to_tensor(canvas).unsqueeze(0).to(device)
    with torch.no_grad(),torch.autocast('cuda',torch.float16,cache_enabled=False):
        encoder.to(device)
        x=TF.normalize(TF.resize(pixels,[518,518],antialias=True),(0.485,.456,.406),(.229,.224,.225))
        cond=encoder(x).last_hidden_state.to(pixels.dtype)
        cond=torch.cat((cond,torch.zeros_like(cond)),0)
    encoder.cpu();del encoder,x;torch.cuda.empty_cache()
    profile=common.PROFILE
    report('Generating shape',0)
    lat=torch.randn((1,profile['num_latents'],dit.latent_dim),device=device,dtype=torch.float32,generator=torch.Generator(device=device).manual_seed(profile['seed']))
    dit.to(device)
    with torch.no_grad(),attn.use_backend('auto'),torch.autocast('cuda',torch.float16,cache_enabled=False):
        lat=sample_velocity(dit,lat,cond,steps=profile['steps'],guidance_scale=profile['guidance_scale'],
                            training_timesteps=idx['sampling']['training_timesteps'],callback=lambda i,n:report(percent=100*i/max(n,1)))
    if not torch.isfinite(lat).all():raise RuntimeError('VecShape produced invalid shape latents.')
    dit.cpu();del dit,cond,pixels;torch.cuda.empty_cache()
    report('Decoding geometry')
    grid=SurfaceGrid(**dict(vae['mesh'],resolution=profile['resolution'],query_budget=32768,band_width=.95))
    decoder.to(device);points=0
    def count(n):
        nonlocal points
        points+=n
    old=torch.backends.cuda.matmul.allow_fp16_accumulation
    try:
        torch.backends.cuda.matmul.allow_fp16_accumulation=True
        with torch.no_grad(),attn.use_backend('auto'),torch.autocast('cuda',torch.float16,cache_enabled=False):
            features=decoder(lat/vae['latent_scale']+vae['latent_shift'])
            volume=grid.sample(decoder.field,features,callback=count)
    finally:
        torch.backends.cuda.matmul.allow_fp16_accumulation=old
        decoder.cpu()
    del decoder,features,lat;torch.cuda.empty_cache()
    if not torch.isfinite(volume).all():raise RuntimeError('VecShape produced a non-finite volume.')
    report('Extracting mesh')
    mesh=grid.extract(volume,backend='cpu');del volume
    vertices=np.asarray(mesh.vertices);faces=np.asarray(mesh.faces)
    if (vertices.ndim!=2 or vertices.shape[1]!=3 or faces.ndim!=2 or faces.shape[1]!=3
        or not 100<len(vertices)<=5_000_000 or not 100<len(faces)<=5_000_000
        or faces.dtype.kind not in 'iu' or not np.isfinite(vertices).all() or faces.min()<0 or faces.max()>=len(vertices)
        or np.abs(vertices).max()>2 or np.ptp(vertices,axis=0).max()<=0):
        raise ValueError('VecShape returned empty or invalid geometry.')
    report('Exporting GLB')
    model=trimesh.Trimesh(vertices=vertices,faces=faces,process=False)
    data=model.export(file_type='glb')
    if not isinstance(data,bytes) or not 36<len(data)<=150_000_000 or data[:4]!=b'glTF':raise ValueError('VecShape produced an invalid GLB.')
    tmp=job/'fixed-result.tmp'
    with tmp.open('xb') as f:f.write(data)
    imported=trimesh.load(tmp,file_type='glb',force='mesh',process=False)
    if len(imported.faces)!=len(faces) or not np.isfinite(imported.vertices).all():raise ValueError('VecShape GLB reimport failed.')
    unchanged()
    _reject_comfy_modules()
    report('Complete',100)
    final=job/'fixed-result.glb';tmp.replace(final)
    _write(job/'metrics.json',{'profile':profile,'triangles':int(len(faces)),'vertices':int(len(vertices)),'bytes':final.stat().st_size,
        'sha256':common.digest(final),'seconds':time.monotonic()-start,'stages':stages,'peak_reserved_vram_gb':torch.cuda.max_memory_reserved(device)/2**30,
        'peak_allocated_vram_gb':torch.cuda.max_memory_allocated(device)/2**30,'attention':attn.stats(),'field_points':points,'offline':True,'comfy_modules':False})

if __name__=='__main__':main()

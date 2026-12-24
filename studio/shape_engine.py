"""Managed image-to-program and non-commercial BLIP inference workers."""
import ast, json, os, shutil, uuid
from pathlib import Path
from job_control import run,Cancelled
from shape_weights import CAS,BLIP,fetch
NAMES={'cas4':'Code Any Shape 4B','blip512':'BLIP-3D 512','blip1024':'BLIP-3D 1024'}
WSL=['wsl.exe','-d','Ubuntu-24.04','--exec']
def linux(path):
    p=Path(path).resolve()
    if len(p.drive)!=2:raise ValueError('Use a local drive for WSL.')
    return '/mnt/'+p.drive[0].lower()+p.as_posix()[2:]

def check(args,event,**kw):
    result=run(args,event,**kw)
    if result.returncode:
        error=(result.stderr or result.stdout).replace('\0','').strip()
        raise RuntimeError(error[-800:] or 'Worker stopped with code '+str(result.returncode))
    return result.stdout

def validate(code):
    if not code.strip() or len(code)>250000:raise ValueError('Enter up to 250,000 characters of GeoFunc source.')
    tree=ast.parse(code)
    if not any(isinstance(n,ast.FunctionDef) and n.name=='geometry' for n in tree.body):
        raise ValueError('A geometry() function is required.')
    params={}
    for n in tree.body:
        if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and isinstance(n.value,ast.Constant) and type(n.value.value) in (int,float):
            params[n.targets[0].id]=n.value.value
    return params

def folder(app,key):
    if key not in NAMES:raise ValueError('Unknown shape engine')
    from model_storage import dedicated_model_folder
    return dedicated_model_folder(app,'3D','CodeAnyShape4B' if key=='cas4' else 'BLIP3D')

def native_repo(app):
    import zipfile,hashlib
    archive=app/'assets/blip-inference.zip'
    checksum='d66e368ff6aa317b13dc30f08c48ea683e7994125ae64860e589cc26f408ce9e'
    path=app.parent/'Runtimes/BLIP3D'/('source-'+checksum[:12])
    if not (path/'READY').exists():
        if hashlib.sha256(archive.read_bytes()).hexdigest()!=checksum:raise ValueError('Repair the BLIP source archive.')
        with zipfile.ZipFile(archive) as z:z.extractall(path)
        (path/'READY').write_text(checksum)
    return path

def windows_blip(app,key,images,opt,job,event,weights,dest,seed):
    from gpu_distribution import primary_cuda_environment
    runtime=app.parent/'Runtimes/BLIP3D'
    py=runtime/'Scripts/python.exe'
    deps=app.parent/'Runtimes/pixel-comfy/Lib/site-packages'
    if not py.is_file() or not (runtime/'Lib/site-packages/triton/runtime/tcc/tcc.exe').is_file():
        raise ValueError('Open 3D engines and select Install or verify BLIP for Windows.')
    if not (deps/'o_voxel').is_dir():raise ValueError('Set up the PixelArtistry CUDA runtime first.')
    env=dict(os.environ,**primary_cuda_environment(app=app,minimum_compute=8))
    for key_to_remove in ('PYTHONHOME','PYTHONPATH','VIRTUAL_ENV'):env.pop(key_to_remove,None)
    env.update(BLIP_REPO=str(native_repo(app)),BLIP_DEPS=str(deps),TRITON_CACHE_DIR=str(runtime/'triton'),
               TRANSFORMERS_VERBOSITY='error',HF_HUB_DISABLE_PROGRESS_BARS='1',HF_HUB_OFFLINE='1',PYTHONNOUSERSITE='1')
    def poll():
        try:stage=(dest/'stage.txt').read_text().strip()
        except OSError:return
        label={'ss':'Generating structure','shape':'Generating geometry','tex':'Generating materials','shape_1024':'Refining geometry','tex_1024':'Refining materials','export':'Decoding and exporting GLB'}.get(stage)
        if label:job.update(message=label,generation_stage=label)
    cmd=[py,'-IBu',app/'blip_windows.py',weights,dest,key[4:],seed,int(bool(opt.get('shape_geometry'))),
         opt.get('shape_text',''),*images]
    result=run(cmd,event,env=env,on_poll=poll,timeout=7200,cwd=dest)
    (dest/'blip.log').write_text(result.stdout+'\n'+result.stderr,encoding='utf8')
    if result.returncode and ('1455' in result.stderr or 'paging file' in result.stderr.lower() or result.returncode in (-1073741801,3221225495)):
        raise RuntimeError('Windows ran out of virtual memory during '+str(job.get('generation_stage','BLIP'))+'. Close memory-heavy apps or enable a system-managed paging file. Your weights are still installed.')
    if result.returncode and not ('Traceback' in result.stderr or 'Error:' in result.stderr):
        raise RuntimeError('BLIP stopped during '+str(job.get('generation_stage','startup'))+' (worker exit '+str(result.returncode)+'). Check blip.log in '+str(dest))
    if result.returncode:raise RuntimeError('BLIP '+str(job.get('generation_stage','startup'))+' failed. '+(result.stderr or result.stdout)[-650:])

def install(app,key,job,event):
    root=folder(app,key)
    def report(msg):
        if event.is_set():raise Cancelled('Download paused')
        job.update(message=msg)
    if key=='cas4':
        from runtime_setup import Setup
        setup=Setup(app,job,event,True)
        py=setup.ensure_python_venv(app.parent/'Runtimes/CodeAnyShape','3.12')
        setup.pip(py,'torch==2.8.0+cu128','torchvision==0.23.0+cu128',index='https://download.pytorch.org/whl/cu128')
        setup.pip(py,'transformers==5.27.1','pillow','accelerate')
        check([py,'-I','-c','import torch,transformers,PIL,accelerate'],event)
        fetch(root,*CAS,report=report)
        report('Code Any Shape source generation installed. Blender needs the Linux sandbox.')
    else:
        from runtime_setup import Setup
        setup=Setup(app,job,event,True)
        deps=app.parent/'Runtimes/pixel-comfy/Lib/site-packages'
        if not (deps/'o_voxel').is_dir():
            from pixel_setup import PixelSetup
            PixelSetup(app,job,event,approved=True).ensure()
        py=setup.ensure_python_venv(app.parent/'Runtimes/BLIP3D','3.12')
        setup.pip(py,'--no-deps','--only-binary',':all:','triton-windows==3.4.0.post21','xformers==0.0.32.post2','orjson==3.11.7','timm==1.0.24')
        native_repo(app)
        groups=['ss_ema','shape_ema']+(['tex_ema'] if key=='blip512' else ['shape_1024_ema','tex_1024_ema'])
        fetch(root,*BLIP,groups,report)
        for repo,rev in [('camenduru/dinov3-vitl16-pretrain-lvd1689m','3c276edd87d6f6e569ff0c4400e086807d0f3881'),('Qwen/Qwen3-VL-2B-Instruct','89644892e4d85e24eaac8bacfd4f463576704203')]:
            fetch(root/'hub'/('models--'+repo.replace('/','--'))/'snapshots'/rev,repo,rev,report=report)
        decoders(root)
        report('Windows packages and weights installed. Generate a model to verify this GPU.')

def decoders(root):
    from hashlib import file_digest,sha1
    dest=root/'decoders/ckpts'
    dest.mkdir(exist_ok=True,parents=True)
    for name,sha,blob in [
        ('shape_dec_next_dc_f16c32_fp16','e3b718d3e43e4f8780e9a24ac6fff231811a67e3b058e336e10fe654c911d581','e46164e905de0e68328f5f4b1f128b8dac608d97'),
        ('tex_dec_next_dc_f16c32_fp16','97ea69addea2ecd9312910f5f548234665eef51c088386180b7cd5b258645e3c','e17107bef522e2aded7b3bc22ef421b57e16e779'),
        ('ss_dec_conv3d_16l8_fp16','1c76d4a40519aa2d711cc263a8404105231ac26db31d946bed48b84fee79009a','9f3affaf13ab29fe48105229da9fab72ea8de716')]:
        for ext in ['.json','.safetensors']:
            out=dest/(name+ext)
            src=out if out.exists() else root.parent/'ComfyUI/Trellis2'/out.name
            if not src.is_file():
                model=('microsoft/TRELLIS-image-large','25e0d31ffbebe4b5a97464dd851910efc3002d96') if name.startswith('ss_') else ('microsoft/TRELLIS.2-4B','af44b45f2e35a493886929c6d786e563ec68364d')
                fetch(dest.parent,*model,('ckpts',),only={'ckpts/'+out.name})
                src=out
            with src.open('rb') as f:
                good=file_digest(f,'sha256').hexdigest()==sha if ext!='.json' else sha1(b'blob '+str(src.stat().st_size).encode()+b'\0'+f.read()).hexdigest()==blob
            if not good:raise ValueError('Incompatible TRELLIS decoder '+src.name)
            if not out.exists():
                try:out.hardlink_to(src)
                except OSError:shutil.copy2(src,out)

def generate(app,key,images,opt,job,event,code=None):
    from mesh_output import record
    from gpu_distribution import primary_cuda_environment
    weights=folder(app,key)
    dest=app/'generated/models'/uuid.uuid4().hex
    dest.mkdir(parents=True)
    seed=int(opt.get('shape_seed') or 0)%2**32
    target=dest/'model.glb'
    if key=='cas4':
        source=dest/'model.geofunc.txt'
        if code is None:
            py=app.parent/'Runtimes/CodeAnyShape/Scripts/python.exe'
            if not py.is_file() or not (weights/'config.json').is_file():raise ValueError('Install Code Any Shape in 3D engines first.')
            job.update(message='Generating GeoFunc source from the reference')
            env=dict(os.environ,**primary_cuda_environment(app=app,minimum_compute=8,minimum_vram=11))
            env.pop('PYTHONPATH',None);env.pop('PYTHONHOME',None)
            check([py,'-Bu',app/'cas_worker.py',weights,images[0],source, max(512,min(16384,int(opt.get('shape_tokens',8192)))),seed,0],event,env=env)
            code=source.read_text(encoding='utf8')
        validate(code)
        source.write_text(code,encoding='utf8')
        job.update(message='Building geometry in sandboxed Blender')
        try:check(WSL+['python3',linux(app/'shape_linux.py'),'build',linux(source),linux(target)],event,timeout=660)
        except (RuntimeError,OSError) as e:
            if event.is_set():raise
            if 'sandbox' not in str(e).lower() and (app.parent/'Runtimes/CodeAnyShape/geofunc.ready').exists():raise
            job.update(message='GeoFunc source saved. Open 3D engines to set up sandboxed Blender and rebuild. '+str(e)[-240:]);return
    else:
        job.update(message='Starting BLIP-3D '+key[4:])
        if not (weights/'ss_ema/model.safetensors').exists():raise ValueError('Download BLIP weights in 3D engines first.')
        if (app.parent/'Runtimes/BLIP3D/Lib/site-packages/xformers').is_dir():
            windows_blip(app,key,images,opt,job,event,weights,dest,seed)
        else:
            check(WSL+['python3',linux(app/'shape_linux.py'),'blip',linux(weights),linux(dest),key[4:],seed,
                  int(bool(opt.get('shape_geometry'))),opt.get('shape_text','')]+[linux(p) for p in images],event)
    with target.open('rb') as f:
        if f.read(4)!=b'glTF' or target.stat().st_size<100:raise ValueError('Invalid GLB from '+NAMES[key])
    if images:(weights/(key+'.mesh-ok')).write_text(target.name,encoding='utf8')
    ref=images[0] if images else None
    record(target,NAMES[key],app=app,reference=ref)
    job.update(original_mesh_result=str(target))
    if ref and any(opt.get(k) for k in ('use_ultratex','use_supratex','use_hi3d')):
        from mesh_texturing import apply
        target=apply(app,target,ref,opt,job,event)
    job.update(result=str(target),preview_model=str(target),kind='model',url=Path(target).relative_to(app).as_posix(),message=NAMES[key]+' ready.')

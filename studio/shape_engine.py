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

def native_shapes(app):
    """Installed direct workers. Keep separate from approval and historical test results."""
    out=[]
    root=app.parent/'Runtimes'
    from shape_device import shape_hardware_status
    hardware=None
    for key in NAMES:
        try:
            path=folder(app,key)
            if key=='cas4':
                files=[root/'CodeAnyShape/Scripts/python.exe',app/'cas_worker.py',path/'model.safetensors',path/'config.json']
            else:
                groups=['ss','shape']+(['tex'] if key=='blip512' else ['shape_1024','tex_1024'])
                files=[path/(name+'_ema')/n for name in groups for n in ('model.safetensors','config.json')]
                from runtime_source_archive import available
                if not available(app,'blip-inference.zip'):continue
                files.extend((root/'BLIP3D/Scripts/python.exe',root/'BLIP3D/Lib/site-packages/triton/runtime/tcc/tcc.exe',app/'blip_windows.py'))
                from blip_decoder_reuse import present
                if not (root/'pixel-comfy/Lib/site-packages/o_voxel').is_dir() or not present(path):continue
            if all(f.is_file() and f.stat().st_size for f in files):
                if hardware is None:
                    from auto_device import local_hardware
                    hardware=local_hardware()
                supported,reason=shape_hardware_status(app,key,hardware)
                out.append(dict(id=key,name=NAMES[key],route='native',mesh_verified=(path/(key+'.mesh-ok')).is_file(),
                                hardware_ready=supported,hardware_message=reason,
                                noncommercial=key!='cas4',output='source' if key=='cas4' else 'glb'))
        except (OSError,ValueError):continue
    return out

def shape_status(app):
    """One model-status contract for the desktop studio and Direct3D pipeline."""
    from auto_device import local_hardware
    from shape_device import shape_hardware_status
    inventory={row['id']:row for row in native_shapes(app)}
    hardware=local_hardware()
    from runtime_source_archive import available
    source_ready=available(app,"blip-inference.zip")
    data={}
    for key,name in NAMES.items():
        p=folder(app,key)
        weights=[p/'model.safetensors'] if key=='cas4' else [p/n/'model.safetensors' for n in (['ss_ema','shape_ema','tex_ema'] if key=='blip512' else ['ss_ema','shape_ema','shape_1024_ema','tex_1024_ema'])]
        ready,reason=shape_hardware_status(app,key,hardware)
        present=all(w.is_file() and w.stat().st_size>0 for w in weights)
        sandbox=(app.parent/'Runtimes/CodeAnyShape/geofunc.ready').is_file() if key=='cas4' else True
        from blip_decoder_reuse import present as complete_decoders
        decoder_ready=key=='cas4' or complete_decoders(p)
        data[key]=dict(name=name,weights=present,size=round(sum(w.stat().st_size for w in weights if w.is_file())/1e9,2),
                       mesh_verified=bool((p/(key+'.mesh-ok')).is_file() and sandbox and decoder_ready),runtime_ready=key in inventory,
                       hardware_ready=ready,hardware_message=reason,sandbox_ready=sandbox,decoder_ready=decoder_ready,source_archive_ready=key=="cas4" or source_ready,source_archive_message="BLIP source archive is missing or invalid. Place the exact licensed blip-inference.zip in Runtimes/SourceArchives beside the app; verify again.")
    return data


def native_repo(app):
    import zipfile
    from io import BytesIO
    from runtime_source_archive import read_archive
    archive=read_archive(app,'blip-inference.zip')
    checksum='d66e368ff6aa317b13dc30f08c48ea683e7994125ae64860e589cc26f408ce9e'
    path=app.parent/'Runtimes/BLIP3D'/('source-'+checksum[:12])
    if not (path/'READY').exists():
        with zipfile.ZipFile(BytesIO(archive)) as z:
            for item in z.infolist():
                if not (path/item.filename).resolve().is_relative_to(path.resolve()):raise ValueError('Invalid BLIP source archive path')
            z.extractall(path)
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
    from shape_device import cuda_for_shape
    env=dict(os.environ,**cuda_for_shape(app,key))
    for key_to_remove in ('PYTHONHOME','PYTHONPATH','VIRTUAL_ENV'):env.pop(key_to_remove,None)
    env.update(BLIP_REPO=str(native_repo(app)),BLIP_DEPS=str(deps),TRITON_CACHE_DIR=str(runtime/'triton'),
               FLEX_GEMM_AUTOTUNE_CACHE_PATH=str(runtime/'flex-gemm-autotune.json'),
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
    metrics=dest/'blip-metrics.json'
    if metrics.is_file():
        import json
        job['metrics']=json.loads(metrics.read_text(encoding='ascii'))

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
        from runtime_source_archive import archive
        archive(app,'blip-inference.zip',lambda:report('Verifying existing BLIP source archive.'))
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
        decoders(app,root,event,report)
        report('Windows packages and weights installed. Generate a model to verify this GPU.')

def decoders(app,root,event,report=print):
    from blip_decoder_reuse import ensure
    return ensure(app,root,event,fetch,report)

def inspect_shape(target,key,opt,job):
    from mesh_output import triangle_count
    from texture_validation import inspect,TextureValidationError
    triangles=triangle_count(target)
    if not triangles:raise ValueError('The exported GLB contains no triangles.')
    geometry=key=='cas4' or opt.get('shape_geometry') is True
    report=inspect(target,geometry_only=geometry)
    report.update(engine=key,geometry_only=geometry,triangles=triangles)
    target.with_name('export-check.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    if report['errors']:raise TextureValidationError('Mesh export validation failed. '+' '.join(report['errors']))
    job.setdefault('metrics',{})['triangles']=triangles
    job['export_warnings']=report.get('warnings',[])

def source_result(source,job,event,*,warning=None):
    """Return the saved program honestly, rather than a successful empty mesh."""
    if event.is_set():raise Cancelled()
    stats_path=source.with_suffix('.json')
    stats={}
    if stats_path.is_file():
        stats=json.loads(stats_path.read_bytes())
        if 'tokens' in stats:stats['generated_tokens']=stats['tokens']
        if 'peak_vram_mib' in stats:stats['peak_reserved_vram_mib']=stats['peak_vram_mib']
    job.update(result=str(source),kind='text',preview_model=None,metrics=stats,
               message='GeoFunc source saved for review. No mesh was generated.' if warning else 'GeoFunc source saved for review. No program was executed.')
    if warning:job['export_warnings']=[warning]

def generate(app,key,images,opt,job,event,code=None):
    from mesh_output import record
    from gpu_distribution import primary_cuda_environment
    weights=folder(app,key)
    if key!='cas4':
        from blip_decoder_reuse import present
        if not present(weights):
            raise ValueError('BLIP decoder files are missing or incomplete. Open 3D engines and select Install or verify BLIP to reuse the existing verified local files or repair the model.')
    dest=app/'generated/models'/uuid.uuid4().hex
    dest.mkdir(parents=True)
    seed=int(opt.get('shape_seed') or 0)%2**32
    target=dest/'model.glb'
    if key=='cas4':
        source=dest/'model.geofunc.txt'
        rebuilding=code is not None
        if code is None:
            py=app.parent/'Runtimes/CodeAnyShape/Scripts/python.exe'
            if not py.is_file() or not (weights/'config.json').is_file():raise ValueError('Install Code Any Shape in 3D engines first.')
            job.update(message='Generating GeoFunc source from the reference')
            from shape_device import cuda_for_shape
            env=dict(os.environ,**cuda_for_shape(app,key))
            env.pop('PYTHONPATH',None);env.pop('PYTHONHOME',None)
            check([py,'-Bu',app/'cas_worker.py',weights,images[0],source, max(512,min(16384,int(opt.get('shape_tokens',8192)))),seed,0],event,env=env)
            code=source.read_text(encoding='utf8')
        validate(code)
        source.write_text(code,encoding='utf8')
        if opt.get('source_only') is True:
            source_result(source,job,event)
            return
        job.update(message='Building geometry in sandboxed Blender')
        try:check(WSL+['python3',linux(app/'shape_linux.py'),'build',linux(source),linux(target)],event,timeout=660)
        except (RuntimeError,OSError) as e:
            if event.is_set():raise Cancelled()
            reason='Sandboxed mesh generation unavailable. Open 3D engines to set up WSL 2, Ubuntu and GeoFunc/Blender, then rebuild the saved source. '+str(e)[-240:]
            if rebuilding or ('sandbox' not in str(e).lower() and (app.parent/'Runtimes/CodeAnyShape/geofunc.ready').exists()):
                raise RuntimeError(reason) from e
            source_result(source,job,event,warning=reason)
            return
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
    if event.is_set():raise Cancelled()
    job.update(generation_stage='Checking mesh and materials',message='Validating the GLB export')
    inspect_shape(target,key,opt,job)
    if event.is_set():raise Cancelled()
    if images:
        try:(weights/(key+'.mesh-ok')).write_text(target.name,encoding='utf8')
        except OSError:job['verification_warning']='Could not save a readiness marker in the model library.'
    ref=images[0] if images else None
    record(target,NAMES[key],app=app,reference=ref)
    job.update(original_mesh_result=str(target))
    if ref and any(opt.get(k) for k in ('use_ultratex','use_supratex','use_hi3d')):
        from mesh_texturing import apply
        target=apply(app,target,ref,opt,job,event)
    job.update(result=str(target),preview_model=str(target),kind='model',url=Path(target).relative_to(app).as_posix(),message=NAMES[key]+' ready.')

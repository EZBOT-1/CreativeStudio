"""Explicit TRELLIS.2 Q6 fixed 512 single-alpha geometry route.

Runs the byte-pinned, independently proven local computation worker. It never
starts ComfyUI, executes a graph, installs a dependency or downloads weights.
Automatic/External routes and the separate material pipeline remain unchanged.
"""
import hashlib, json, math, os, re, stat, subprocess, sys, time, uuid
from pathlib import Path
from job_control import Cancelled, managed_process

MODEL='trellis-native-512'
NAME='TRELLIS.2 Q6 (Native 512 Geometry)'
PROFILE={'resolution':512,'steps':12,'seed':0}
WORKER_SHA='a236e2468a88389cc6f0052fa13de85f52c9f488d95816a9700c8b8b0c3e83ed'
CORE_SHA='5339e747e77970b6b700137e830c9be1f9e2dbf56af88473acbc7daccfedb1fa'
BACKENDS_SHA='b130cef0fc8491092455e3e29d922ffcaf90c398f5b075459a58cd278f1329f1'
MODELS_SHA='407f827b06950eaa69fd177eb01752c3aa0302cae80c5b4df0418639c06953f7'
MATERIAL_SHA='711dde00077ca2ebcd3538ed3d668c4c6e4a63262d75c6334d40f09d4cdee45a'
RUNTIME_EXEC_SHA='c61db05f4bf66a8e26cdb0192e0b1e2188d2f05354632ae5de235ed0814550e0'
BASE_PINS={
    'python.exe':'79b4f7c55eb3ff8bb21279dc53406557ef9909f8cfb2618c867edc170dbc4d1d',
    'python312.dll':'45fceac3e6c4aaE209787b82c93fab968ba31962fdfdd71cf1cb6037c6017a09'.lower(),
    'python3.dll':'0a22161066634a9d758cb725a831ba1fbe28223f16b38e2ca66348d9be4934d4',
}
GEOMETRY_NAMES={'ss_dec_conv3d_16l8_fp16','ss_flow_img_dit_1_3B_64_bf16',
                'shape_dec_next_dc_f16c32_fp16','slat_flow_img2shape_dit_1_3B_512_bf16'}
DINO_DIR='facebook/dinov3-vitl16-pretrain-lvd1689m'
PLUGINS={'ComfyUI-Trellis2-GGUF','ComfyUI-GGUF'}
REL_MODELS='ComfyUI_windows_portable/ComfyUI/models'
STAGES={'Prepare offline worker','Load pinned TRELLIS.2 pipeline','Image conditioning',
        'Sparse shape','Structured shape','Decode','Validate decoded geometry','Export GLB','Complete'}
GPU_TOKEN=re.compile(r'(?:[0-9]{1,3}|GPU-[a-fA-F0-9-]{36})')

def _event(event):
    if event.is_set():raise Cancelled('TRELLIS.2 generation canceled.')

def safe_path(path,root=None,folder=False):
    """Reject symlink/junction/UNC escape at every component."""
    p=Path(path)
    if not p.is_absolute() or '..' in p.parts or str(p).startswith(('\\\\','//')) or p.resolve(strict=True)!=p:
        raise ValueError('Native TRELLIS.2 requires original local files and folders.')
    if root is not None and not p.is_relative_to(root):
        raise ValueError('Native TRELLIS.2 path is outside the required local directory.')
    for piece in (p,*p.parents):
        info=piece.lstat()
        if piece.is_symlink() or getattr(info,'st_file_attributes',0)&0x400:
            raise ValueError('Native TRELLIS.2 cannot use redirected files or folders.')
    info=p.lstat()
    if not (stat.S_ISDIR(info.st_mode) if folder else stat.S_ISREG(info.st_mode)):
        raise ValueError('Native TRELLIS.2 required local input is missing.')
    return p

def local_child(base,rel,folder=False):
    r=Path(rel)
    if r.is_absolute() or '..' in r.parts:raise ValueError('Invalid native TRELLIS.2 file pin.')
    return safe_path(base/r,base,folder)

def digest(path):
    before=path.stat()
    sig=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)
    with path.open('rb') as stream:
        if sig(before)!=sig(os.fstat(stream.fileno())):raise ValueError('TRELLIS.2 file changed during verification.')
        result=hashlib.file_digest(stream,'sha256').hexdigest()
        if sig(before)!=sig(os.fstat(stream.fileno())):raise ValueError('TRELLIS.2 file changed during verification.')
    if sig(before)!=sig(path.stat()):raise ValueError('TRELLIS.2 file changed during verification.')
    return result

def pinned_json(path,pin):
    if digest(path)!=pin:raise ValueError('The reviewed TRELLIS.2 source descriptor changed.')
    return json.loads(path.read_bytes())

def code_dir(app):
    return safe_path(Path(app) if getattr(sys,'frozen',False) else Path(__file__).resolve().parent,folder=True)

def _read_json(path,limit=65536):
    with path.open('rb') as f: data=f.read(limit+1)
    if len(data)>limit:raise ValueError('Invalid TRELLIS.2 worker metadata.')
    out=json.loads(data)
    if not isinstance(out,dict):raise ValueError('Invalid TRELLIS.2 worker metadata.')
    return out

def _required_weights(catalog):
    entries=[entry for entry in catalog if entry.get('id')=='trellis-gguf']
    if len(entries)!=1:raise ValueError('Reviewed TRELLIS.2 model registry missing.')
    wanted={('Trellis2','pipeline.json')}
    wanted|={('Trellis2',stem+suffix) for stem in GEOMETRY_NAMES for suffix in
             ('.json','_Q6_K.gguf' if stem.endswith('_bf16') else '.safetensors')}
    wanted|={(DINO_DIR,f) for f in ('config.json','model.safetensors','preprocessor_config.json')}
    result={}
    for row in entries[0]['files']:
        key=(row['directory'].replace('\\','/'),row['destination_name'])
        if key in wanted:
            if key in result or not row.get('sha256') and not row.get('git_sha1'):
                raise ValueError('Duplicate or unpinned TRELLIS.2 weight.')
            result[key]=row['size']
    if set(result)!=wanted:raise ValueError('Incomplete reviewed TRELLIS.2 model registry.')
    return result

def model_root(app,catalog,event=None):
    # Normal installer/model catalog chooses a physical managed library.
    # Legacy private profiles without a saved location used the historic Models/ComfyUI root.
    # Only explicitly linked local ComfyUI libraries may supply a complete reusable group.
    from native_model_roots import approved_comfy_roots
    required=_required_weights(catalog)
    for candidate in approved_comfy_roots(app):
        if event is not None:_event(event)
        try:
            root=safe_path(candidate,folder=True)
            for (directory,name),size in required.items():
                if event is not None:_event(event)
                file=local_child(root,directory+'/'+name)
                if file.stat().st_size!=size:raise ValueError('Reviewed TRELLIS.2 weight is incomplete.')
            # Exact bytes are checked again by the offline worker before importing compute code.
            return root
        except Cancelled:raise
        except (OSError,ValueError,RuntimeError):continue
    raise ValueError('The complete reviewed TRELLIS.2 Q6 and DINOv3 files are not in the active managed or an approved local ComfyUI library. Choose External or verify the model installation.')

def runtime_info(app,verify_runtime=False,event=None):
    app=safe_path(Path(app).absolute(),folder=True)
    home=safe_path(app.parent,folder=True)
    code=code_dir(app)
    worker=local_child(code,'trellis_fixed_worker.py')
    core_desc=local_child(code,'assets/trellis-core-pins.json')
    backend_desc=local_child(code,'assets/pixel-backends.json')
    catalog_desc=local_child(code,'assets/pixel-models.json')
    material=local_child(code,'trellis_native.py')
    if verify_runtime and (digest(worker)!=WORKER_SHA or digest(material)!=MATERIAL_SHA):
        raise ValueError('Reviewed TRELLIS.2 worker or material dependency changed.')
    catalog=pinned_json(catalog_desc,MODELS_SHA)
    # The cheap UI check only reads small descriptors and required file sizes,
    # not 569 Python files or multi-gigabyte model hashes. Worker rechecks all.
    if verify_runtime:
        backend=pinned_json(backend_desc,BACKENDS_SHA)
        helpers=pinned_json(core_desc,CORE_SHA)
    runtime=local_child(home,'Runtimes/pixel-comfy',True)
    python=local_child(runtime,'Scripts/python.exe')
    runtime_base=local_child(home,'Runtimes/python/cpython-3.12.16-windows-x86_64-none',True)
    marker_path=local_child(home,'PixelBackends/runtime-ready.json')
    marker=_read_json(marker_path)
    if marker.get('manifest_sha256')!=BACKENDS_SHA:
        raise ValueError('Reviewed PixelArtistry runtime is not verified. Use External or set up the compatible runtime.')
    selection=_read_json(local_child(runtime,'torch-selection.json'))
    if (selection.get('compatible'),selection.get('device'),selection.get('torch'),selection.get('cuda'),
        selection.get('compute_capability'))!=(True,'cuda','2.8.0','128',12.0):
        raise ValueError('This Native TRELLIS.2 profile requires the verified NVIDIA compute 12.0 CUDA 12.8 runtime.')
    if verify_runtime:
        if digest(python)!=RUNTIME_EXEC_SHA:raise ValueError('The reviewed TRELLIS.2 Python runtime changed.')
        for name,pin in BASE_PINS.items():
            if digest(local_child(runtime_base,name))!=pin:raise ValueError('Reviewed base Python runtime changed.')
        cfg=local_child(runtime,'pyvenv.cfg').read_text(encoding='utf-8')
        fields=dict(line.split(' = ',1) for line in cfg.splitlines() if ' = ' in line)
        if (fields.get('include-system-site-packages','').lower()!='false' or fields.get('version')!='3.12.16'
            or Path(fields.get('home',''))!=runtime_base or Path(fields.get('executable',''))!=runtime_base/'python.exe'):
            raise ValueError('Reviewed PixelArtistry virtual environment now points to a different interpreter.')
    core=local_child(home,'ComfyUI_windows_portable/ComfyUI',True)
    plugin_root=local_child(home,'PixelBackends/nodes',True)
    models=model_root(app,catalog,event)
    for plugin in PLUGINS:local_child(plugin_root,plugin,True)
    if verify_runtime:
        # Reject reparse paths before the worker's full hash verification.
        for plugin in backend['sources']:
            if plugin['directory'] in PLUGINS:
                parent=local_child(plugin_root,plugin['directory'],True)
                for row in plugin['files']:
                    if event is not None:_event(event)
                    local_child(parent,row['name'])
        for rel in helpers['files']:
            if event is not None:_event(event)
            local_child(core,rel)
    return {'home':home,'code':code,'worker':worker,'core_desc':core_desc,'python':python,
            'runtime_base':runtime_base,'runtime_selection':selection,'models':models}

def status(app,hardware=None):
    # Static availability does not depend on momentary memory pressure.
    from native_3d_device import hardware_status
    try:
        runtime_info(app);files=True
    except (OSError,ValueError,RuntimeError,TypeError,KeyError,AttributeError):files=False
    gpu=hardware_status('trellis',app,hardware) if hardware is not None else None
    available=files and (gpu is None or gpu['compatible'])
    message=(gpu['message'] if gpu and not gpu['compatible'] else 'Reviewed TRELLIS.2 Q6 512 geometry, DINOv3 and verified PixelArtistry CUDA runtime required. Existing External workflow is unchanged.' if not files else 'Native 512 geometry only, single foreground-alpha image, fixed 12 steps. Exact local files and free memory are checked before generation.')
    return {'ready':available,'files_ready':files,'hardware_ready':gpu['compatible'] if gpu else None,'message':message}

def selected_cuda(app):
    from native_3d_device import live_selection
    return live_selection('trellis',app)

def require_mode(app):
    from engine_policy import active_mode
    from engine_registry import mode_for,require_route
    mode=active_mode.get() or mode_for(app)
    if mode!='native':raise ValueError('Choose Native in General settings for the fixed TRELLIS.2 geometry profile. Automatic and External keep the existing TRELLIS workflows.')
    return require_route(mode,'native')

def validate_options(settings,source=None,color_source=None):
    if any(settings.get(k) for k in (
        'multiview','adaptive_workflow','use_hi3d','use_ultratex','use_supratex','use_gameasset_tex','use_paint',
        'print_mode','simplify_print_mesh','optimize_for_3d_printing','texture','generate_texture_slat')):
        raise ValueError('Native TRELLIS.2 is fixed single-reference 512 geometry only. Use External for texture, multiview, adaptive, refinement or printing options.')
    if settings.get('mesh_resolution') not in (None,'',512,'512') or settings.get('mesh_sampling_steps') not in (None,'',12,'12'):
        raise ValueError('Native TRELLIS.2 uses fixed 512 geometry and 12 steps. Choose External for custom resolution or sampling.')
    if source is not None and color_source is not None and Path(source).resolve()!=Path(color_source).resolve():
        raise ValueError('Native TRELLIS.2 accepts only a single foreground-alpha image, not a separate color reference.')

def stage_image(source,job):
    from PIL import Image,ImageOps
    source=safe_path(Path(source).absolute())
    if source.stat().st_size>32_000_000:raise ValueError('Select a reference image smaller than 32 MB.')
    with Image.open(source) as original:
        if original.format not in ('PNG','WEBP') or getattr(original,'n_frames',1)!=1 or not 32<=original.width<=4096 or not 32<=original.height<=4096:
            raise ValueError('Use a single transparent PNG or WebP between 32 and 4096 pixels, prepared with the existing background remover.')
        if original.mode not in ('RGBA','LA') and 'transparency' not in original.info:
            raise ValueError('Native TRELLIS.2 needs real foreground alpha. First use the existing background remover, or choose External.')
        image=ImageOps.exif_transpose(original).convert('RGBA')
        alpha=image.getchannel('A')
        if alpha.getextrema()[0]==255:raise ValueError('Use the existing background remover first; Native TRELLIS.2 does not accept opaque images.')
        box=alpha.point(lambda value:255 if value>204 else 0).getbbox()
        if not box or max(box[2]-box[0],box[3]-box[1])<3:
            raise ValueError('No usable opaque foreground in the alpha image.')
        out=job/'input'/'reference.png'
        if out.exists():raise ValueError('Native TRELLIS.2 requires a fresh reference destination.')
        image.save(out,format='PNG')
    return safe_path(out,job)

def _new_job(app):
    app=safe_path(Path(app).absolute(),folder=True)
    out=app/'generated'/'models'; private=app/'temp'/'trellis-native-512'
    for folder in (out,private):
        if folder.resolve()!=folder:raise ValueError('Native TRELLIS.2 output/work directories cannot be redirected.')
        folder.mkdir(parents=True,exist_ok=True)
        safe_path(folder,app,folder=True)
    token=uuid.uuid4().hex
    output=out/token; workspace=private/token
    output.mkdir(exist_ok=False); workspace.mkdir(exist_ok=False)
    for name in ('profile','temp','bytecode','job'):(workspace/name).mkdir()
    (workspace/'job'/'input').mkdir()
    return output,workspace

def _copy_reviewed(source,dest,pin):
    if digest(source)!=pin:raise ValueError('Reviewed Native TRELLIS.2 input changed.')
    raw=source.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=pin:raise ValueError('Reviewed Native TRELLIS.2 input changed during staging.')
    with dest.open('xb') as f:f.write(raw)

def _environment(info,workspace,selected):
    env={k:os.environ[k] for k in ('SYSTEMROOT','WINDIR','SYSTEMDRIVE','COMSPEC','NUMBER_OF_PROCESSORS','PROCESSOR_ARCHITECTURE') if k in os.environ}
    profile=str(workspace/'profile')
    env.update(PATH=os.pathsep.join((str(info['python'].parent),str(info['runtime_base']),str(Path(env.get('WINDIR','C:/Windows'))/'System32'))),
        HOME=profile,USERPROFILE=profile,APPDATA=profile,LOCALAPPDATA=profile,TEMP=str(workspace/'temp'),TMP=str(workspace/'temp'),
        HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',PIP_NO_INDEX='1',
        PYTHONDONTWRITEBYTECODE='1',CUDA_CACHE_PATH=str(workspace/'profile'/'cuda'),
        CUDA_VISIBLE_DEVICES=selected,CUDA_DEVICE_ORDER='PCI_BUS_ID')
    return env

def _poll_progress(work,state):
    try:
        path=safe_path(work/'stage.txt',work)
        if path.stat().st_size>1024:return
        stage=path.read_text(encoding='ascii').strip()
    except (OSError,ValueError,UnicodeError):return
    if stage in STAGES and stage!='Complete':
        state.update(generation_stage=stage,message=stage,stage_percent=None,overall_percent=None)

def _validate_output(work):
    from direct3d11_native import validate_proxy_glb
    from mesh_output import triangle_count
    artifact=safe_path(work/'result.glb',work)
    metrics=_read_json(safe_path(work/'report.json',work))
    validate_proxy_glb(artifact,max_bytes=150_000_000,max_triangles=5_000_000)
    actual=triangle_count(artifact)
    if (metrics.get('gpu_tested') is not True or metrics.get('plain_512_single_alpha') is not True
        or metrics.get('helper_count')!=569 or metrics.get('helper_revision')!='4ff9e8438fef74e5953a852e9ce22b738f0c837a'
        or metrics.get('textures_requested') is not False or metrics.get('texture_verified') is not False or metrics.get('output_has_pbr') is not False
        or any(type(metrics.get(k)) is not int or metrics[k]!=v for k,v in PROFILE.items())
        or type(metrics.get('result_triangles')) is not int or not isinstance(actual,int) or not 100<actual<=5_000_000
        or metrics['result_triangles']!=actual or metrics.get('original_mesh_triangles')!=actual
        or metrics.get('output_bytes')!=artifact.stat().st_size or metrics.get('output_sha256')!=digest(artifact)):
        raise ValueError('Native TRELLIS.2 result failed profile, geometry, or output identity verification.')
    for key in ('seconds','peak_reserved_gib','peak_allocated_gib'):
        if type(metrics.get(key)) not in (int,float) or not math.isfinite(metrics[key]) or metrics[key]<0:
            raise ValueError('Invalid Native TRELLIS.2 worker metrics.')
    return artifact, metrics

def generate(app,source,settings,state,event):
    app=Path(app).absolute();require_mode(app);validate_options(settings,source)
    from trellis_persistent_service import run,retire
    try:return run(app,source,settings,state,event,lambda:generate_cold(app,source,settings,state,event))
    except BaseException:retire(app);raise

def generate_cold(app,source,settings,state,event):
    app=Path(app).absolute();require_mode(app);validate_options(settings,source)
    _event(event)
    state.update(generation_stage='Verifying local TRELLIS.2 files',message='Verifying local TRELLIS.2 files',overall_percent=None,stage_percent=None)
    info=runtime_info(app,verify_runtime=True,event=event);selected=selected_cuda(app)
    output,workspace=_new_job(app);work=workspace/'job'
    state.update(generation_stage='Preparing foreground reference',message='Preparing foreground reference')
    stage_image(source,work)
    _copy_reviewed(info['worker'],workspace/'trellis_fixed_worker.py',WORKER_SHA)
    _copy_reviewed(info['core_desc'],workspace/'core-pins.json',CORE_SHA)
    # Reuse the byte-identical proven worker as an offline, fixed geometry job.
    # A private pycache location also avoids stale bytecode in the reviewed
    # Python helper trees. No user command, graph, extra flags or scripts.
    args=[info['python'],'-I','-B','-u','-X','pycache_prefix='+str(workspace/'bytecode'),
        workspace/'trellis_fixed_worker.py','--home',info['home'],'--studio',info['code'],
        '--models',info['models'],'--job',work,'--gpu',selected,'--steps','12','--seed','0']
    deadline=time.monotonic()+1800
    _event(event)
    state.update(generation_stage='Verifying local TRELLIS.2 files',message='Verifying reviewed model files and runtime')
    with (workspace/'runtime.log').open('xb') as log,managed_process(args,event,cwd=workspace,env=_environment(info,workspace,selected),stdout=log) as proc:
        while proc.poll() is None:
            _event(event);_poll_progress(work,state)
            if time.monotonic()>deadline:raise TimeoutError('Native TRELLIS.2 exceeded 30 minutes. Existing External workflow remains available.')
            event.wait(.5)
        _event(event)
        if proc.returncode:
            raise RuntimeError('Native TRELLIS.2 failed during '+str(state.get('generation_stage','inference'))+'. Check its private runtime log or choose External; no partial model was published.')
    state.update(generation_stage='Validating mesh',message='Validating native TRELLIS.2 geometry')
    artifact,report=_validate_output(work);_event(event)
    return _publish(app,source,output,artifact,report,state,event)

def _publish(app,source,output,artifact,report,state,event):
    _event(event)
    final=output/'model.glb'
    if final.exists():raise ValueError('Expected fresh Native TRELLIS.2 output destination.')
    artifact.replace(final)
    from mesh_output import record
    record(final,NAME,app=app,reference=source)
    metrics={'profile':PROFILE.copy(),'triangles':report['result_triangles'],'bytes':report['output_bytes'],'sha256':report['output_sha256'],
             'seconds':report['seconds'],'peak_reserved_vram_gb':report['peak_reserved_gib'],'peak_allocated_vram_gb':report['peak_allocated_gib'],
             'texture_verified':False,'output_has_pbr':False,'offline':True}
    if report.get('persistent_research') is True:
        metrics.update(cache_hit=report.get('warm') is True,execution_seconds=report['seconds'])
    state.update(result=str(final),preview_model=str(final),original_mesh_result=str(final),kind='model',url=final.relative_to(app).as_posix(),
        metrics=metrics,generation_stage='Complete',stage_percent=100,message=NAME+' ready.')
    return final


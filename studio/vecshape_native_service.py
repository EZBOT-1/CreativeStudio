"""Explicit 256-cell VecShape INT8 native image-to-mesh route.

The automatic external Direct3D/VecShape graph is not changed. No download,
model folder mutation, runtime installation or workflow execution occurs.
"""
import json, math, os, subprocess, sys, time, uuid
from pathlib import Path
from vecshape_native_common import safe_path,digest,CODE_PINS,WEIGHTS_PINS,DINO_PINS,RUNTIME_PINS,PROFILE
from job_control import Cancelled,managed_process

MODEL='vecshape-native'
NAME='VecShape INT8 (Native 256)'
REL_MODELS='ComfyUI_windows_portable/ComfyUI/models'
STAGES={'Verifying local VecShape files','Loading runtime','Loading shape models','Encoding reference','Generating shape','Decoding geometry','Extracting mesh','Exporting GLB','Complete'}

def _event(event):
    if event.is_set():raise Cancelled('VecShape canceled.')

def _folder_at(root,pins):
    root=safe_path(root,folder=True)
    for rel,(size,pin) in pins.items():
        path=safe_path(root/rel,root)
        if path.stat().st_size!=size:raise ValueError('VecShape reviewed weights do not match the required file sizes.')
    return root

def _candidate_roots(app):
    from native_model_roots import approved_comfy_roots
    return approved_comfy_roots(app)

def runtime_info(app,verify_runtime=False):
    app=Path(app).resolve()
    home=safe_path(app.parent,folder=True)
    backend=safe_path(home/'ComfyUI_windows_portable',home,folder=True)
    py_home=safe_path(backend/'python_embeded',backend,folder=True)
    for rel,pin in RUNTIME_PINS.items():
        path=safe_path(py_home/rel,py_home)
        if verify_runtime and digest(path)!=pin:raise ValueError('The reviewed VecShape Python runtime has changed. Use the External workflow or repair the compatible runtime.')
    pkg=safe_path(backend/'ComfyUI/custom_nodes/VecShape-ComfyUI-nodes',backend,folder=True)
    for rel in CODE_PINS:safe_path(pkg/rel,pkg)
    roots=_candidate_roots(app)
    def find(rel,pins):
        for root in roots:
            try:return _folder_at(root/rel,pins)
            except (OSError,ValueError):continue
        raise ValueError('The complete reviewed VecShape INT8 and local DINOv2-large model files are required.')
    return {'python':py_home/'python.exe','package':pkg,'weights':find('VecShape_int8',WEIGHTS_PINS),'dino':find('facebook/dinov2-large',DINO_PINS)}

def selected_cuda(app):
    from native_3d_device import live_selection
    return {'CUDA_VISIBLE_DEVICES':live_selection('vecshape',app)}

def status(app,hardware=None):
    # Static availability does not depend on momentary memory pressure.
    from native_3d_device import hardware_status
    try:
        runtime_info(app);files=True
    except (OSError,ValueError,RuntimeError,TypeError,KeyError,AttributeError):files=False
    gpu=hardware_status('vecshape',app,hardware) if hardware is not None else None
    available=files and (gpu is None or gpu['compatible'])
    message=(gpu['message'] if gpu and not gpu['compatible'] else 'Reviewed VecShape and DINOv2 local files or portable runtime unavailable. Existing External workflow is unchanged.' if not files else 'Installed local files detected. Native 256 single-reference geometry preview. Exact local files and free memory are checked before generation.')
    return {'ready':available,'files_ready':files,'hardware_ready':gpu['compatible'] if gpu else None,'message':message}

def require_mode(app):
    from engine_policy import active_mode
    from engine_registry import mode_for,require_route
    mode=active_mode.get() or mode_for(app)
    if mode!='native':
        raise ValueError('Choose Native in General settings for the fixed VecShape profile. Automatic and External keep the existing Direct3D V3 workflow.')
    return require_route(mode,'native')

def stage_image(source,worker):
    from PIL import Image,ImageOps
    source=safe_path(Path(source).resolve(strict=True))
    if source.stat().st_size>32_000_000:raise ValueError('Select a reference image smaller than 32 MB.')
    # User-supplied RGB uses the full frame; RGBA retains the existing
    # foreground mask. No implicit remote encoder or background-removal call.
    with Image.open(source) as original:
        if original.format not in ('PNG','JPEG','WEBP') or getattr(original,'n_frames',1)!=1 or not 32<=original.width<=4096 or not 32<=original.height<=4096:
            raise ValueError('Use a single PNG, JPEG or WebP between 32 and 4096 pixels.')
        image=ImageOps.exif_transpose(original).convert('RGBA')
        if not image.getchannel('A').getbbox():raise ValueError('The selected image has no visible foreground.')
        image.save(worker/'reference.png',format='PNG')
    return safe_path(worker/'reference.png',worker)

def _snapshot_code(pkg,worker,event):
    for rel,pin in CODE_PINS.items():
        _event(event);src=safe_path(pkg/rel,pkg);raw=src.read_bytes()
        import hashlib
        if hashlib.sha256(raw).hexdigest()!=pin:raise ValueError('Reviewed native VecShape compute source changed.')
        dest=worker/'code'/rel;dest.parent.mkdir(parents=True,exist_ok=True)
        with dest.open('xb') as f:f.write(raw)
    _event(event)

def _new_job(app):
    app=safe_path(Path(app).resolve(),folder=True)
    folder=app/'generated'/'models'
    if folder.resolve()!=folder:raise ValueError('Native VecShape outputs cannot be redirected outside Creative Studio.')
    folder.mkdir(parents=True,exist_ok=True);safe_path(folder,app,folder=True)
    token=uuid.uuid4().hex
    job=folder/token;job.mkdir(exist_ok=False)
    temp=app/'temp'/'vecshape-native'
    if temp.resolve()!=temp:raise ValueError('Native VecShape work folders cannot be redirected.')
    temp.mkdir(parents=True,exist_ok=True);safe_path(temp,app,folder=True)
    private=temp/token;private.mkdir(exist_ok=False)
    for part in ('profile','temp'):(private/part).mkdir()
    return job,private

def _worker_environment(info,private,selection):
    env={k:os.environ[k] for k in ('SYSTEMROOT','WINDIR','SYSTEMDRIVE','COMSPEC','NUMBER_OF_PROCESSORS','PROCESSOR_ARCHITECTURE') if k in os.environ}
    profile=str(private/'profile')
    env.update(PATH=os.pathsep.join((str(info['python'].parent),str(Path(env.get('WINDIR','C:/Windows'))/'System32'))),
      HOME=profile,USERPROFILE=profile,APPDATA=profile,LOCALAPPDATA=profile,TEMP=str(private/'temp'),TMP=str(private/'temp'),
      HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',PIP_NO_INDEX='1',PYTHONDONTWRITEBYTECODE='1',
      CUDA_CACHE_PATH=str(private/'profile/cuda'),**selection)
    return env

def _read_json(path,limit=65536):
    with path.open('rb') as f:raw=f.read(limit+1)
    if len(raw)>limit:raise ValueError('Invalid VecShape worker metadata.')
    data=json.loads(raw)
    if not isinstance(data,dict):raise ValueError('Invalid VecShape worker metadata.')
    return data

def _poll_progress(private,state):
    try:data=_read_json(private/'progress.json',2048)
    except (OSError,ValueError):return
    label=data.get('stage');percent=data.get('stage_percent')
    if label not in STAGES:return
    if type(percent) not in (int,float) or not math.isfinite(percent) or not 0<=percent<=100:percent=None
    state.update(generation_stage=label,message=label,stage_percent=percent,overall_percent=None)

def _validate_output(private):
    from direct3d11_native import validate_proxy_glb
    from mesh_output import triangle_count
    artifact=safe_path(private/'fixed-result.glb',private)
    metrics=_read_json(safe_path(private/'metrics.json',private))
    validate_proxy_glb(artifact,max_bytes=150_000_000,max_triangles=5_000_000)
    actual=triangle_count(artifact)
    if (metrics.get('profile')!=PROFILE or metrics.get('offline') is not True or metrics.get('comfy_modules') is not False
        or type(metrics.get('triangles')) is not int or actual!=metrics['triangles'] or not 100<actual<=5_000_000
        or metrics.get('bytes')!=artifact.stat().st_size or metrics.get('sha256')!=digest(artifact)):
        raise ValueError('Native VecShape output identity or geometry verification failed.')
    for k in ('seconds','peak_reserved_vram_gb','peak_allocated_vram_gb'):
        if type(metrics.get(k)) not in (int,float) or not math.isfinite(metrics[k]) or metrics[k]<0:
            raise ValueError('Invalid VecShape worker metrics.')
    return artifact,metrics

def generate(app,source,settings,state,event):
    app=Path(app).resolve();require_mode(app)
    if any(settings.get(k) for k in ('multiview','adaptive_workflow','use_hi3d','use_ultratex','use_supratex','use_gameasset_tex','use_paint','print_mode','simplify_print_mesh')):
        raise ValueError('Native VecShape is single-reference geometry only. Run refinement or texturing separately.')
    _event(event)
    info=runtime_info(app,verify_runtime=True);selection=selected_cuda(app)
    job,private=_new_job(app)
    state.update(generation_stage='Preparing reference',message='Preparing reference',overall_percent=None,stage_percent=None)
    stage_image(source,private)
    _snapshot_code(info['package'],private,event)
    worker=safe_path((app if getattr(sys,'frozen',False) else Path(__file__).resolve().parent)/'vecshape_native_worker.py')
    # No user-controlled script, graph, shell, or module invocation.
    args=[info['python'],'-I','-Bu',worker,private,info['weights'],info['dino']]
    deadline=time.monotonic()+1800
    with (private/'runtime.log').open('xb') as log,managed_process(args,event,cwd=private,env=_worker_environment(info,private,selection),stdout=log) as proc:
        while proc.poll() is None:
            _event(event);_poll_progress(private,state)
            if time.monotonic()>deadline:raise TimeoutError('VecShape Native did not finish within 30 minutes. Existing External workflow remains available.')
            event.wait(.5)
        _event(event)
        if proc.returncode:raise RuntimeError('VecShape Native failed during '+str(state.get('generation_stage','inference'))+'. Review its private runtime log or choose External; no partial model was published.')
    state.update(generation_stage='Validating mesh',message='Validating native VecShape GLB')
    artifact,metrics=_validate_output(private);_event(event)
    final=job/'model.glb'
    if final.exists():raise ValueError('Expected unused VecShape output destination.')
    artifact.replace(final)
    from mesh_output import record
    record(final,NAME,app=app,reference=source)
    state.update(result=str(final),preview_model=str(final),original_mesh_result=str(final),kind='model',
        url=final.relative_to(app).as_posix(),metrics=metrics,generation_stage='Complete',stage_percent=100,message=NAME+' ready.')
    return final

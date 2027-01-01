"""Fixed local 512 Hi3D geometry refinement, explicitly selected Native only."""
import json, math, os, time, sys, shutil
from pathlib import Path
from hi3d_native_common import safe_path,digest,CODE_PINS,CORE_PINS,WEIGHTS_PINS,RUNTIME_PINS
from job_control import Cancelled, managed_process

STAGES={'Verified input and model pins','Loaded fixed compute API','Loaded models','Conditioned reference','Refined geometry','Exported GLB'}

def native_mode(app):
    from engine_registry import mode_for
    from engine_policy import active_mode
    return (active_mode.get() or mode_for(app))=='native'

def require_ready(app,resolution):
    if resolution!=512:raise ValueError('Hi3D Native supports 512 only. Choose Automatic or External for 1024 or 1536.')
    from hi3d_refinement import paths
    from native_model_roots import approved_comfy_roots
    app=Path(app).absolute()
    core,python,runtime=paths(app)
    core=safe_path(core,app.parent,folder=True)
    package=safe_path(runtime/'nodes/CreativeStudio-Hi3D',app.parent,folder=True)
    if python!=app.parent/'ComfyUI_windows_portable/python_embeded/python.exe':
        raise ValueError('Hi3D Native requires the reviewed portable runtime. Choose External for another runtime.')
    python=safe_path(python,app.parent)
    models=None
    for root in approved_comfy_roots(app):
        try:
            root=safe_path(root,folder=True)
            if all(safe_path(root/rel,root).stat().st_size==row['size'] for rel,row in WEIGHTS_PINS.items()):
                models=root;break
        except (ValueError,OSError):continue
    if models is None:raise ValueError('Install the complete reviewed Hi3D 512 model first.')
    for root,pins in ((core,CORE_PINS),(package,CODE_PINS),(python.parent,RUNTIME_PINS)):
        for rel in pins:safe_path(root/rel,root)
    return {'python':python,'core':core,'package':package,'models':models}

def status(app,resolution,hardware):
    from native_3d_device import hardware_status
    try:require_ready(app,resolution);files=True
    except (OSError,ValueError,RuntimeError,TypeError,KeyError,AttributeError) as err:
        files=False;message=str(err)
    gpu=hardware_status('hi3d',app,hardware)
    ready=files and gpu['compatible']
    return {'ready':ready,'files_ready':files,'hardware_ready':gpu['compatible'],
            'message':gpu['message'] if not gpu['compatible'] else 'Native Hi3D 512 geometry refinement ready. Exact files and free memory checked before generation.' if files else message}

def _event(event):
    if event.is_set():raise Cancelled('Hi3D canceled.')

def _selected_cuda(app):
    from native_3d_device import live_selection
    return {'CUDA_VISIBLE_DEVICES':live_selection('hi3d',app)}

def _json(path,limit=65536):
    with path.open('rb') as f:raw=f.read(limit+1)
    if len(raw)>limit:raise ValueError('Invalid Hi3D worker metadata.')
    value=json.loads(raw)
    if not isinstance(value,dict):raise ValueError('Invalid Hi3D worker metadata.')
    return value

def _progress(private,state):
    try:label=_json(private/'progress.json',2048).get('stage')
    except (OSError,ValueError):return
    if label in STAGES:state.update(generation_stage=label,message='Hi3D Native: '+label,stage_percent=None,overall_percent=None)

def _validate_output(private,settings):
    from direct3d11_native import validate_proxy_glb
    from mesh_output import triangle_count
    output=safe_path(private/'model.glb',private)
    report=_json(safe_path(private/'report.json',private))
    validate_proxy_glb(output,max_bytes=300_000_000,max_triangles=8_000_000)
    actual=triangle_count(output)
    if (report.get('route')!='local fixed Hi3D compute calls (Comfy libraries, no server or graph)' or report.get('profile')!=settings
       or report.get('input_mesh_sha256')!=digest(private/'base.glb') or report.get('input_image_sha256')!=digest(private/'reference.png')
       or not isinstance(actual,int) or actual<100 or actual!=report.get('triangles') or report.get('sha256')!=digest(output)
       or report.get('bytes')!=output.stat().st_size):
        raise ValueError('Hi3D Native output identity or geometry verification failed.')
    for key in ('elapsed','peak_reserved_gib'):
        if type(report.get(key)) not in (int,float) or not math.isfinite(report[key]) or report[key]<0:raise ValueError('Invalid Hi3D worker metrics.')
    return output,report

def refine_geometry(app,mesh,image,settings,state,event,phase):
    from hi3d_refinement import validate_refinement
    from vecshape_native_service import _worker_environment
    from direct3d11_native import validate_proxy_glb
    from image_inputs import normalize
    app=Path(app).absolute()
    if not native_mode(app):raise ValueError('Select Native in General settings to use Hi3D Native.')
    settings=validate_refinement(settings)
    info=require_ready(app,settings['resolution']);_event(event)
    if not image:raise ValueError('Hi3D Native needs a GLB and its front reference image.')
    mesh=safe_path(Path(mesh).absolute());image=safe_path(Path(image).absolute())
    validate_proxy_glb(mesh,max_bytes=300_000_000,max_triangles=8_000_000)
    selection=_selected_cuda(app)
    for rel,pin in RUNTIME_PINS.items():
        _event(event)
        if digest(safe_path(info['python'].parent/rel,info['python'].parent))!=pin:raise ValueError('Reviewed Hi3D Python runtime changed; choose External.')
    # Use separate private job and generated output roots.
    import uuid
    root=app/'temp/hi3d-native';final_root=app/'generated/models'
    for folder in (root,final_root):
        if folder.resolve()!=folder:raise ValueError('Hi3D Native jobs cannot be redirected.')
        folder.mkdir(parents=True,exist_ok=True);safe_path(folder,app,folder=True)
    ident=uuid.uuid4().hex;private=root/ident;private.mkdir()
    for name in ('profile','temp','input','output','user'):(private/name).mkdir()
    state.update(generation_stage='Preparing Hi3D reference',message='Preparing Hi3D reference',stage_percent=None,overall_percent=None,current_unit=phase,prompt_id=None)
    shutil.copyfile(mesh,private/'base.glb')
    if image.stat().st_size>100_000_000:raise ValueError('Choose a reference smaller than 100 MB.')
    normalized,_=normalize(image.read_bytes(),private/'input',image.name)
    normalized.replace(private/'reference.png')
    from PIL import Image
    with Image.open(private/'reference.png') as ref:
        if not ref.getchannel('A').getbbox():raise ValueError('The reference has no visible foreground.')
    for rel,pin in CODE_PINS.items():
        _event(event);source=safe_path(info['package']/rel,info['package'])
        raw=source.read_bytes()
        import hashlib
        if hashlib.sha256(raw).hexdigest()!=pin:raise ValueError('Reviewed Hi3D compute source changed.')
        dest=private/'code'/rel;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(raw)
    (private/'settings.json').write_text(json.dumps(settings),encoding='utf8')
    worker=safe_path((app if getattr(sys,'frozen',False) else Path(__file__).resolve().parent)/'hi3d_native_worker.py')
    args=[info['python'],'-I','-Bu',worker,private,info['core'],info['models']]
    deadline=time.monotonic()+7200
    with (private/'runtime.log').open('xb') as log,managed_process(args,event,cwd=private,env=_worker_environment(info,private,selection),stdout=log) as proc:
        while proc.poll() is None:
            _event(event);_progress(private,state)
            if time.monotonic()>deadline:raise TimeoutError('Hi3D Native exceeded two hours; no partial result was published.')
            event.wait(.5)
        _event(event)
        if proc.returncode:raise RuntimeError('Hi3D Native failed. Review its private runtime log or choose External; no partial result was published.')
    state.update(generation_stage='Validating Hi3D mesh',message='Validating Hi3D Native mesh')
    output,metrics=_validate_output(private,settings);_event(event)
    target=final_root/(mesh.stem+'-hi3d-native-'+ident+'.glb')
    if target.exists():raise ValueError('Hi3D output destination already exists.')
    output.replace(target)
    state.update(generation_stage='Hi3D geometry ready',message='Hi3D Native geometry ready',stage_percent=100,metrics=metrics)
    return target

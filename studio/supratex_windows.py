"""Optional native Windows SUPRA-Tex runtime through a user-connected WanGP."""
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import threading
import uuid

from job_control import Cancelled, run
from supra_orientation import Orientation, plan as orientation_plan, transform as orient_glb
from mesh_output import glb_document, print_texture_pitch, rotate_glb_for_texture, save_matte_copy

REVISION = 'f1fcb1e169d86abfcefe6aeb72cd670c25090456'
SOURCE_SHA256 = 'fde19a95a4c757b01085716154b20886879a5de4409f7f7bf8bb7289dc01d01f'
TORCH = ('torch==2.10.0', 'torchvision==0.25.0', 'torchaudio==2.10.0')
TRITON = 'triton-windows==3.7.1.post27'


def supra_gpu(app,hardware=None,preferences=None):
    from gpu_distribution import required_geometry_cuda
    return required_geometry_cuda(app,hardware,provider='SUPRA-Tex',preferences=preferences)[2]


def setup_plan(app):
    from auto_device import local_hardware
    hardware=local_hardware()
    cuda=hardware.get('cuda_driver_api') or {}
    base = Path(app).parent / 'Runtimes' / 'wangp'
    reason = None
    try:supra_gpu(app,hardware)
    except ValueError as exc:reason=str(exc)
    if reason is None and (cuda.get('version') or 0)<13000:
        reason = 'Automatic SUPRA-Tex setup needs a CUDA 13-capable NVIDIA driver.'
    return {'engine':'wangp','destination':str(base),'block_reason':reason,'requires_code_approval':True,
            'notice':('Set up WanGP on this drive for SUPRA-Tex. Allow several GB for downloads and at least 12 GiB '
                      'of free disk space for installation. SUPRA-Tex downloads its model weights on first use. '
                      'Its material model is for non-commercial use.'),
            'sources':['Official WanGP at '+REVISION, 'PyTorch CUDA 13 wheel index', 'PyPI and official wheels in WanGP requirements'],
            'packages':['Portable Python 3.11',*TORCH,TRITON,'WanGP requirements.txt'],
            'runs':'Checks NVIDIA CUDA and the SUPRA-Tex Python imports before connecting the runtime.'}


def install(setup, worker=None):
    if runtime(setup.app):
        return
    plan = setup_plan(setup.app)
    if plan['block_reason']:
        raise RuntimeError(plan['block_reason'])
    if shutil.disk_usage(setup.root).free<12*1024**3:
        raise RuntimeError('Free at least 12 GiB on the Creative Studio drive and retry WanGP setup.')
    setup.env['CUDA_VISIBLE_DEVICES']=supra_gpu(setup.app)
    base = Path(plan['destination'])
    code = base / ('WanGP-'+REVISION)
    setup.plan_steps(5)
    setup.step('Downloading verified WanGP source…')
    if not all((code / name).is_file() for name in ('wgp.py','requirements.txt','shared/api.py')):
        archive = setup.download(
            'https://codeload.github.com/deepbeepmeep/WanGP/zip/'+REVISION,
            'WanGP-'+REVISION+'.zip', SOURCE_SHA256)
        setup.unzip(archive, base)
    setup.complete_step()
    setup.step('Preparing isolated Python 3.11 for WanGP…')
    setup.vcredist()
    python = setup.python(base / 'python')
    setup.complete_step()
    setup.env.update(UV_CONCURRENT_DOWNLOADS='1', UV_CONCURRENT_INSTALLS='1', UV_CONCURRENT_BUILDS='1', UV_HTTP_TIMEOUT='120', UV_HTTP_RETRIES='3')
    setup.step('Downloading and installing PyTorch CUDA 13…')
    setup.pip(python,*TORCH,index='https://download.pytorch.org/whl/cu130')
    constraints = python.parent.parent / 'torch-constraints.txt'
    constraints.write_text('\n'.join(package+'+cu130' for package in TORCH)+'\n',encoding='utf-8')
    setup.complete_step()
    setup.step('Installing WanGP texturing libraries…')
    setup.pip(python,'-r',str(code/'requirements.txt'),TRITON)
    setup.complete_step()
    setup.step('Checking CUDA and SUPRA-Tex imports…')
    setup.command([python,'-I',worker or setup.app/'supratex_worker.py','--check-installed',code],cwd=code)
    save_runtime(setup.app, code, python)
    setup.complete_step()


def _configured_runtime(app):
    try:
        config = json.loads((Path(app) / 'supratex-runtime.json').read_text(encoding='utf-8'))
        root, python = Path(config['root']), Path(config['python'])
        if python.name.lower() != 'python.exe' or not python.is_file():
            return None
        if not (root / 'wgp.py').is_file() or not (root / 'shared/api.py').is_file():
            return None
        return root, python
    except (OSError, ValueError, KeyError, TypeError):
        return None


def runtime(app):
    configured=_configured_runtime(app)
    if configured:return configured
    # Reconnect the exact managed distribution after a reinstall or relocation.
    # Never search arbitrary Python installations or run anything on discovery.
    base=Path(app).parent/'Runtimes'/'wangp'
    root=base/('WanGP-'+REVISION)
    python=base/'python/Scripts/python.exe'
    try:
        required=(python,base/'python/Lib/site-packages/torch/__init__.py',
                  root/'wgp.py',root/'shared/api.py',root/'models/supratex/supratex_main.py')
        if all(p.is_file() and p.stat().st_size>0 and p.resolve().is_relative_to(base.resolve()) for p in required):
            return root,python
    except OSError:
        pass
    return None


def connect(app, root, python):
    root, python = Path(root).resolve(), Path(python).resolve()
    if not (root / 'wgp.py').is_file() or not (root / 'shared/api.py').is_file():
        raise ValueError('Choose a WanGP installation with its current Python API.')
    if python.name.lower() != 'python.exe' or not python.is_file():
        raise ValueError('Choose python.exe from the environment that runs WanGP.')
    token=supra_gpu(app)
    result = run([python, '-I', Path(app) / 'supratex_worker.py', '--check', root],
                 threading.Event(), cwd=root, timeout=45,env={**os.environ,'CUDA_VISIBLE_DEVICES':token})
    if result.returncode:
        raise RuntimeError('WanGP could not start with that Python environment. ' + (result.stderr or result.stdout)[-700:])
    save_runtime(app, root, python)


def save_runtime(app, root, python):
    settings = Path(app) / 'supratex-runtime.json'
    staged = settings.with_suffix('.tmp')
    staged.write_text(json.dumps({'root': str(root), 'python': str(python)}), encoding='utf-8')
    staged.replace(settings)


def texture_options(settings):
    size = settings.get('supratex_size', 2048)
    faces = settings.get('supratex_max_faces', 250000)
    seed = settings.get('supratex_seed', 42)
    if type(size) is not int or size not in (1024, 2048, 4096):
        raise ValueError('Choose 1024, 2048, or 4096 for SUPRA-Tex resolution.')
    if type(faces) is not int or faces != 0 and not 50000 <= faces <= 4000000:
        raise ValueError('Choose 50,000 to 4,000,000 SUPRA-Tex faces, or 0 to keep all.')
    if type(seed) is not int or not 0 <= seed <= 4294967295:
        raise ValueError('Choose a SUPRA-Tex seed between 0 and 4,294,967,295.')
    if settings.get('optimize_for_3d_printing'):
        from mesh_service import print_triangle_target
        target = print_triangle_target(settings)
        faces = min(faces, target) if faces else target
    return {'texture_size': size, 'max_faces': faces, 'seed': seed}


def texture(app, mesh, image, settings, state, event):
    if event.is_set():raise Cancelled()
    options = texture_options(settings)
    orientation_mode=settings.get('supratex_orientation','auto')
    if orientation_mode not in ('auto','preserve'):
        raise ValueError('Choose automatic orientation or keep the original orientation.')
    connection = runtime(app)
    if connection is None:
        raise ValueError('Connect the Windows WanGP runtime to use SUPRA-Tex.')
    token=supra_gpu(app)
    if not image or not Path(image).is_file():
        raise ValueError('SUPRA-Tex needs a photo that matches the mesh.')
    front = settings.get('texture_front', 0)
    if front not in (0, 90, -90, 180):
        raise ValueError('Choose a valid mesh reference side.')
    root, python = connection
    pitch=settings.get('supratex_input_pitch',print_texture_pitch(mesh)) if orientation_mode=='auto' else 0
    if type(pitch) is not int or pitch not in (-90,0,90):
        raise ValueError('Choose a valid 3MF build rotation.')
    document=glb_document(mesh)
    camera_key='wangp_object_camera'
    camera_bound=bool(document and (camera_key in document.get('extras',{}) or any(camera_key in scene.get('extras',{}) for scene in document.get('scenes',[]))))
    use_photo_fit=orientation_mode=='auto' and not front
    plan=orientation_plan(mesh) if orientation_mode=='auto' and not pitch and not (camera_bound and use_photo_fit) else Orientation()
    options['lock_front']=not use_photo_fit or bool(front)
    options['auto_photo_fit']=use_photo_fit and not front
    options['ignore_saved_camera']=bool(front or pitch or plan.matrix)
    options['retry_elevation']=not pitch
    from model_storage import library_subfolder
    if root.resolve().is_relative_to((Path(app).parent/'Runtimes/wangp').resolve()):
        weights=library_subfolder(app,'Runtimes/wangp/shared-checkpoints')
        weights.mkdir(parents=True,exist_ok=True)
        options['studio_weights']=str(weights.resolve())
    cache = library_subfolder(app,'Runtimes/wangp/shared-cache')
    scratch = cache / 'temp'
    scratch.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, 'CUDA_VISIBLE_DEVICES':token, 'HF_HOME': str(cache / 'huggingface'),
           'HF_HUB_CACHE': str(cache / 'huggingface' / 'hub'),
           'HF_XET_CACHE': str(cache / 'huggingface' / 'xet'),
           'HUGGINGFACE_HUB_CACHE': str(cache / 'huggingface' / 'hub'),
           'TORCH_HOME': str(cache / 'torch'), 'XDG_CACHE_HOME': str(cache),
           'TRITON_CACHE_DIR': str(cache / 'triton'), 'TMP': str(scratch), 'TEMP': str(scratch)}
    folder = Path(app) / 'generated/models' / uuid.uuid4().hex
    folder.mkdir(parents=True)
    target = folder / 'SUPRA-Tex.glb'
    # Release idle Creative Studio Comfy models before loading the separate engine.
    import requests
    with requests.Session() as session:
        session.trust_env=False
        for port in (8188,8190):
            endpoint=f'http://127.0.0.1:{port}'
            try:
                queue=session.get(endpoint+'/queue',timeout=2).json()
                if not queue.get('queue_running') and not queue.get('queue_pending'):
                    session.post(endpoint+'/free',json={'unload_models':True,'free_memory':True},timeout=5)
            except (requests.RequestException,ValueError):
                continue
    def show_stage(detail):
        state.update(message=detail, generation_stage='SUPRA-Tex texturing',
                     generation_detail=detail, stage_percent=None, stage_eta=None, total_eta=None)

    show_stage('Preparing the mesh and reference for SUPRA-Tex')
    with TemporaryDirectory(prefix='texture-', dir=folder) as staging:
        work = Path(staging)
        source = Path(mesh).resolve()
        show_stage(plan.reason)
        if plan.matrix:
            source=orient_glb(source,work/'normalized-source.glb',plan.matrix,event)
        if event.is_set():raise Cancelled()
        if pitch:
            source=rotate_glb_for_texture(source,work/'upright-source.glb',pitch,axis='x')
        if front:
            source = rotate_glb_for_texture(source, work / 'reference-side.glb', front)
        painted = work / 'painted.glb'
        def update_worker_stage():
            try:
                lines = painted.with_name('supra-progress.txt').read_text(encoding='utf-8').splitlines()
            except (OSError, UnicodeError):
                return
            if lines and lines[-1] != state.get('generation_detail'):
                show_stage(lines[-1])

        if event.is_set():raise Cancelled()
        show_stage('Starting the WanGP texture worker')
        result = run([python, '-I', Path(app) / 'supratex_worker.py', root,
                      source, Path(image).resolve(), painted.resolve(), json.dumps(options)],
                     event, cwd=root, timeout=7200, env=env, on_poll=update_worker_stage)
        (folder / 'supra.log').write_text(f'{plan.reason}. Reference alignment: pitch {pitch}, yaw {front}\n'+result.stdout+'\n'+result.stderr, encoding='utf-8')
        if options.get('studio_weights'):
            from shared_weights import connect_background
            connect_background(app)
        if result.returncode or not painted.is_file():
            from reference_fit import worker_error
            raise RuntimeError('SUPRA-Tex did not return a textured mesh. ' + worker_error(result))
        show_stage('Validating UVs and textures in the exported GLB')
        from texture_validation import validate
        validate(painted, folder/'texture-validation.json',engine='SUPRA-Tex',stage='WanGP GLB export')
        if front:
            show_stage('Restoring the original model orientation')
            painted = rotate_glb_for_texture(painted, work / 'original-orientation.glb', -front)
        if pitch:
            painted=rotate_glb_for_texture(painted,work/'original-build-placement.glb',-pitch,axis='x')
        if plan.inverse:
            show_stage('Restoring the original model placement')
            painted=orient_glb(painted,work/'original-placement.glb',plan.inverse,event)
        if event.is_set():raise Cancelled()
        if settings.get('supratex_finish', 'pbr' if settings.get('texture_matte') is False else 'matte') != 'pbr':
            show_stage('Applying the matte finish and exporting GLB')
            save_matte_copy(painted, target)
        else:
            show_stage('Publishing the final PBR GLB')
            shutil.move(painted, target)
    return target

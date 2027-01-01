"""Optional Hi3D geometry pass backed by a separate, local ComfyUI process."""
import json
import os
from pathlib import Path
import shutil
import socket
import tempfile
import threading
import time
import uuid

import requests

from job_control import Cancelled, managed_process
from gpu_distribution import ranked_cuda_devices


PORT = 8191
REPOSITORY = 'Susanoo1337/ComfyUi-Hi3Dv1.0'
REVISION = 'dc7addcca2c15f7a792a5b4073d48176a558810d'
NODE_FOLDER = 'CreativeStudio-Hi3D'
HI3D = 'hi3d-official/Hi3Dv1.0'
TRANSFORMER = 'creative-studio-hi3d/transformer_512/model.safetensors'
HIGH_TRANSFORMER = 'creative-studio-hi3d/transformer_1024/model.safetensors'
VAE = 'creative-studio-hi3d/vae/model.safetensors'
DINO = 'creative-studio-hi3d/dinov2-large.safetensors'
CLIP = 'creative-studio-hi3d/clip-vit-large-patch14.safetensors'
RESOLUTIONS = (512, 1024, 1536)
DEFAULT_REFINEMENT = {'steps': 25, 'seed': 0, 'scheduler': 'heun', 'remove_debris': .005, 'resolution': 512}
_settings_lock = threading.Lock()
ASSETS = (
    (HI3D, '705fc0901c5d', 'transformer_512/model.safetensors', 'diffusion_models/' + TRANSFORMER),
    (HI3D, '705fc0901c5d', 'transformer_512/config.json', 'diffusion_models/creative-studio-hi3d/transformer_512/config.json'),
    (HI3D, '705fc0901c5d', 'vae/model.safetensors', 'vae/' + VAE),
    (HI3D, '705fc0901c5d', 'vae/config.json', 'vae/creative-studio-hi3d/vae/config.json'),
    ('facebook/dinov2-large', '47b73ee', 'model.safetensors', 'clip_vision/' + DINO),
    ('openai/clip-vit-large-patch14', '32bd642', 'model.safetensors', 'clip_vision/' + CLIP),
)
HIGH_ASSETS = (
    (HI3D, '705fc0901c5d', 'transformer_1024/model.safetensors', 'diffusion_models/' + HIGH_TRANSFORMER),
    (HI3D, '705fc0901c5d', 'transformer_1024/config.json', 'diffusion_models/creative-studio-hi3d/transformer_1024/config.json'),
)


def validate_refinement(values):
    if not isinstance(values, dict) or values.keys() - DEFAULT_REFINEMENT.keys():
        raise ValueError('Choose valid Hi3D settings.')
    choices = {**DEFAULT_REFINEMENT, **values}
    if type(choices['resolution']) is not int or choices['resolution'] not in RESOLUTIONS:
        raise ValueError('Choose 512, 1024, or 1536 for Hi3D refinement.')
    for key, minimum, maximum in (('steps', 1, 200), ('seed', 0, 2**53 - 1)):
        number = choices[key]
        if type(number) is not int or not minimum <= number <= maximum:
            raise ValueError(f'Hi3D {key} must be a whole number between {minimum} and {maximum}.')
    if choices['scheduler'] not in ('heun', 'euler'):
        raise ValueError('Choose Heun or Euler for the Hi3D sampler.')
    debris = choices['remove_debris']
    if type(debris) not in (int, float) or not 0 <= debris <= 1:
        raise ValueError('Small piece cleanup must be between 0% and 100%.')
    return choices


def refinement_settings(app, values=None):
    path = Path(app) / 'hi3d-settings.json'
    with _settings_lock:
        try:
            saved = validate_refinement(json.loads(path.read_text(encoding='utf-8')))
        except (OSError, ValueError):
            saved = dict(DEFAULT_REFINEMENT)
        if values is not None:
            validate_refinement(values)
            saved = validate_refinement({**saved, **values})
            staging = path.with_suffix('.tmp')
            staging.write_text(json.dumps(saved), encoding='utf-8')
            staging.replace(path)
        return saved


def paths(app):
    root = Path(app).parent
    portable = root / 'ComfyUI_windows_portable'
    python = portable / 'python_embeded/python.exe'
    if not python.is_file():
        python = root / 'Runtimes/comfy/Scripts/python.exe'
    return portable / 'ComfyUI', python, root / 'Hi3DBackend'


def model_directory(app):
    from model_storage import managed_folder
    return managed_folder(app, 'ComfyUI_windows_portable/ComfyUI/models')


def pick_device(hardware, preferences=None):
    from gpu_distribution import selected_cards
    return next(iter(selected_cards(hardware, preferences or {}, minimum_compute=8, minimum_vram=10)), None)


def _files_ready(models, marker, assets):
    try:
        sizes = json.loads(marker.read_text(encoding='utf-8'))
        return all((models / relative).stat().st_size == sizes[relative] for _, _, _, relative in assets)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def assets_installed(app):
    _, _, runtime = paths(app)
    return ((runtime / 'nodes' / NODE_FOLDER / '__init__.py').is_file()
            and _files_ready(model_directory(app), runtime / 'ready.json', ASSETS))


def _partial_download_exists(path):
    try:
        return path.with_suffix(path.suffix + '.catalog-download').is_file()
    except OSError:
        return False


def status(app, hardware):
    base, python, runtime = paths(app)
    message = ''
    try:
        import re
        version = re.search(r'__version__\s*=\s*["\'](\d+)\.(\d+)', (base / 'comfyui_version.py').read_text())
        compatible_core = version and tuple(map(int, version.groups())) >= (0, 34)
    except OSError:
        compatible_core = False
    setup_needed = False
    if hardware.get('scanning'):
        message = 'Waiting for the hardware scan.'
    elif not pick_device(hardware):
        message = 'This Hi3D profile needs an NVIDIA Ampere or newer GPU with at least 10 GB VRAM.'
    elif not compatible_core or not python.is_file() or not (base / 'comfy_extras/nodes_mesh_io.py').is_file():
        message = 'Install or update the image engine in Setup checks first.'
        setup_needed = True
    installed = assets_installed(app)
    model_dir = model_directory(app)
    high_resolution_installed = _files_ready(model_dir, runtime / 'ready-high-resolution.json', HIGH_ASSETS)
    partial = not installed and any(_partial_download_exists(model_dir / relative)
                                    for _, _, _, relative in ASSETS)
    return {'installed': installed, 'high_resolution_installed': high_resolution_installed, 'can_install': not message,
            'setup_needed': setup_needed, 'partial_download': partial,
            'message': message or ('' if installed else 'Set up Hi3D 1.0 to enable geometry refinement.')}


def library_entry(info):
    setup = info['setup']
    installing = bool(setup.get('running')) and not setup.get('high_resolution')
    # A complete approved linked library can be ready for fixed Native refinement
    # without being installed into the external managed folder.
    native_ready=info.get('native_ready') is True
    installed = info['installed'] or native_ready
    available = info['can_install'] or native_ready
    return {
        'id': 'hi3d-1.0',
        'name': 'Hi3D 1.0',
        'category': '3D',
        'tags': ['image-to-3d', 'geometry refinement', 'mesh'],
        'description': 'Adds geometry detail to a 3D model using its reference image.',
        'best_for': 'Refining a generated mesh before UltraTex adds textures.',
        'limitations': 'Requires a base mesh and a reference image. Hi3D settings offers optional 1024 and 1536 geometry refinement.',
        'compatibility': info.get('native_message','') if native_ready else info['message'] if not available else 'Uses a compatible NVIDIA GPU.',
        'backend': 'Reviewed Native 512 geometry' if native_ready else 'Local ComfyUI community port',
        'status': 'Installing' if installing else 'Installed' if installed else
                  'Resume download' if available and info['partial_download'] else
                  'Available to download' if available else 'Setup required' if info['setup_needed'] else 'Unavailable',
        'installed': installed,
        'install_enabled': available and not installed and not installing,
        'download_bytes': 6_980_000_000,
        'vram_requirement': {'gb': 10, 'label': '10 GB VRAM minimum for this profile'},
        'source_verified': True,
        'source_url': 'https://www.hi3d.ai/hi3d-1-0-open-source',
        'license': 'Hi3D Open License 1.0',
        'license_url': 'https://github.com/hi3d-official/Hi3Dv1.0/blob/v1.0/LICENSE',
        'verification_note': 'Publisher weights are verified during setup.',
        'refinement': True,
        'setup_needed': info['setup_needed'],
        'resume': info['partial_download'] and not installed,
        'installing': installing,
        'hardware_reason': info['message'] if not available else '',
    }


def require_setup(app, settings, *, resolution=None):
    if not (settings or {}).get('use_hi3d'):
        return
    from hi3d_native_service import native_mode, require_ready
    if native_mode(app):
        require_ready(app, resolution if resolution is not None else (settings.get('hi3d_settings') or {}).get('resolution',refinement_settings(app)['resolution']))
        from native_3d_device import hardware_status
        info=hardware_status('hi3d',app)
        if not info['compatible']:raise ValueError(info['message'])
        return
    from auto_device import local_hardware
    info = status(app, local_hardware())
    if not info['installed'] or not info['can_install']:
        raise ValueError(info['message'])
    if resolution is None:
        resolution = (settings.get('hi3d_settings') or {}).get('resolution',refinement_settings(app)['resolution'])
    if resolution > 512 and not info['high_resolution_installed']:
        raise ValueError('Install the optional high-resolution weights in Hi3D settings, or choose the first pass only (512).')


def install(app, state, event, *, high_resolution=False):
    from model_downloads import download
    from runtime_setup import Setup
    _, _, runtime = paths(app)
    model_dir = model_directory(app)
    files = []
    metadata = {}
    state['message'] = 'Checking Hi3D model files and available disk space…'
    assets = HIGH_ASSETS if high_resolution else ASSETS
    for repo, revision, name, relative in assets:
        if event.is_set():
            raise Cancelled()
        if repo not in metadata:
            response = requests.get(f'https://huggingface.co/api/models/{repo}/revision/{revision}',
                                    params={'blobs': 'true'}, timeout=30)
            response.raise_for_status()
            metadata[repo] = response.json()
        source = metadata[repo]
        info = next((row for row in source['siblings'] if row['rfilename'] == name), {})
        sha256 = (info.get('lfs') or {}).get('sha256')
        git_sha1 = info.get('blobId')
        if not info.get('size') or not (sha256 if name.endswith('.safetensors') else git_sha1):
            raise ValueError('Could not verify the publisher metadata for ' + name)
        files.append(dict(repo=repo, revision=source['sha'], name=name, size=info['size'],
                          sha256=sha256, git_sha1=git_sha1,
                          destination=str(model_dir / relative)))
    model_dir.mkdir(parents=True, exist_ok=True)
    remaining = sum(f['size'] for f in files
                    if not Path(f['destination']).is_file()
                    or Path(f['destination']).stat().st_size != f['size'])
    if shutil.disk_usage(model_dir).free < remaining + 1_000_000_000:
        raise ValueError('Free at least %.1f GB on the Models drive and retry setup.' % ((remaining + 1e9) / 1e9))
    download(files, state, event, workers=4, app=app)
    runtime.mkdir(parents=True, exist_ok=True)
    node_dir = runtime / 'nodes' / NODE_FOLDER
    if not high_resolution and not (node_dir / '__init__.py').is_file():
        setup = Setup(app, state, event, approved=True)
        archive = setup.download(f'https://github.com/{REPOSITORY}/archive/{REVISION}.zip',
                                 f'hi3d-nodes-{REVISION}.zip')
        with tempfile.TemporaryDirectory(dir=runtime) as staging:
            setup.unzip(archive, staging)
            source = next(Path(staging).iterdir())
            if not all((source / name).is_file() for name in ('__init__.py', 'nodes.py', 'NOTICE', 'LICENSE')):
                raise ValueError('The Hi3D node archive is incomplete.')
            node_dir.parent.mkdir(parents=True, exist_ok=True)
            source.replace(node_dir)
    marker = runtime / ('ready-high-resolution.json' if high_resolution else 'ready.json')
    pending = marker.with_suffix('.tmp')
    pending.write_text(json.dumps({asset[3]: f['size'] for asset, f in zip(assets, files)}), encoding='utf-8')
    pending.replace(marker)
    message = ('Hi3D 1024 and 1536 weights are ready. Choose your refinement passes in Hi3D settings.'
               if high_resolution else 'Hi3D 1.0 setup complete. Select Use Hi3D 1.0 before generating.')
    state.update(message=message, overall_percent=100)


def graph(mesh_file, image_file, settings=None):
    settings = validate_refinement(settings if settings is not None else {})
    resolution = settings.pop('resolution')
    def node(kind, **inputs):
        return {'class_type': kind, 'inputs': inputs}

    workflow = {
        'load_mesh': node('Load3DAdvanced', model_file=mesh_file, viewport_state={}, width=512, height=512),
        'mesh': node('Get3DComponents', model_3d=['load_mesh', 0]),
        'image': node('LoadImage', image=image_file),
        'mask': node('InvertMask', mask=['image', 1]),
        'dino': node('CLIPVisionLoader', clip_name=DINO.replace('/', os.sep)),
        'clip': node('CLIPVisionLoader', clip_name=CLIP.replace('/', os.sep)),
        'conditioning': node('Hi3DConditioning', image=['image', 0], mask=['mask', 0],
                             dino_model=['dino', 0], clip_model=['clip', 0]),
        'transformer': node('Hi3DTransformerLoader', transformer_name=TRANSFORMER.replace('/', os.sep),
                            weight_dtype='fp8_e4m3fn'),
        'vae': node('Hi3DVAELoader', vae_name=VAE.replace('/', os.sep), dtype='fp16'),
        'refine': node('Hi3DRefineMesh', mesh=['mesh', 0], conditioning=['conditioning', 0],
                       transformer_512=['transformer', 0], vae=['vae', 0], resolution=str(resolution),
                       coarse_mesh_axes='Y-up (glTF, Trellis2, Pixal3D, Load 3D)',
                       output_frame='match input', target_faces=-1, **settings),
        'save': node('SaveGLB', mesh=['refine', 0], filename_prefix='hi3d'),
    }
    if resolution > 512:
        workflow['high_transformer'] = node('Hi3DTransformerLoader',
                                            transformer_name=HIGH_TRANSFORMER.replace('/', os.sep), weight_dtype='fp8_e4m3fn')
        workflow['refine']['inputs']['transformer_1024'] = ['high_transformer', 0]
    return workflow


def refine(app, mesh, image, state, event, phase, overrides=None, *, preserve_color=True):
    from mesh_output import has_base_color, triangle_count
    from manual_rig import find_blender
    from job_control import run

    colored = preserve_color and has_base_color(mesh)
    blender = find_blender() if colored else None
    if colored and blender is None:
        raise ValueError('Install the shared Blender mesh tools to preserve the generator’s color through Hi3D.')
    refined = _refine_geometry(app, mesh, image, state, event, phase, overrides)
    if not colored:
        return refined
    state.update(generation_stage='Restoring original model colors',
                 message='Baking the selected model’s original colors onto the Hi3D geometry…',
                 stage_percent=None)
    output=refined.with_name(refined.stem+'-colored.glb')
    result=run([blender,'--background','--factory-startup','--disable-autoexec','--python-exit-code','1',
                '--python',Path(app)/'blender_rebake_color.py','--',mesh,refined,output],event,timeout=900)
    if result.returncode or not triangle_count(output) or not has_base_color(output):
        raise RuntimeError('Hi3D finished, but the original colors could not be transferred. The original colored model is preserved. '+(result.stderr or result.stdout)[-600:])
    refined.unlink(missing_ok=True)
    return output


def _refine_geometry(app, mesh, image, state, event, phase, overrides=None):
    from app_settings import load
    from auto_device import local_hardware
    from comfy_progress import Progress, comfy_failure
    from gpu_distribution import cuda_device_token
    from image_inputs import normalize
    from workspace_assets import find_model

    app = Path(app)
    mesh = Path(mesh)
    settings = validate_refinement({**refinement_settings(app),**(overrides or {})})
    resolution = settings['resolution']
    from hi3d_native_service import native_mode, refine_geometry
    if native_mode(app):
        return refine_geometry(app, mesh, image, settings, state, event, phase)
    require_setup(app, {'use_hi3d': True}, resolution=resolution)
    if mesh.suffix.lower() != '.glb' or not image or not Path(image).is_file():
        raise ValueError('Hi3D 1.0 needs a triangle mesh in GLB format and the front reference image.')
    if event.is_set():
        raise Cancelled()
    preferences = load(app)
    gpu = pick_device(local_hardware(), preferences)
    if gpu is None:
        raise RuntimeError('Hi3D needs a compatible NVIDIA GPU with at least 10 GB VRAM.')
    base, python, runtime = paths(app)
    logs = app / 'logs'
    logs.mkdir(exist_ok=True)
    state.update(message=f'Refining geometry with Hi3D {resolution} on {gpu["name"]}…',
                 stage_percent=None, stage_eta=None, total_eta=None)

    # Hi3D uses the primary card. Release idle weights before loading refinement.
    for port in (8188, 8190):
        endpoint = f'http://127.0.0.1:{port}'
        try:
            queue = requests.get(endpoint + '/queue', timeout=3).json()
            if not queue.get('queue_running') and not queue.get('queue_pending'):
                requests.post(endpoint + '/free', json={'unload_models': True, 'free_memory': True}, timeout=10)
        except requests.RequestException:
            pass
    with socket.socket() as probe:
        try:
            probe.bind(('127.0.0.1', PORT))
        except OSError as error:
            raise RuntimeError('Hi3D could not start because its local port is busy.') from error
    endpoint = f'http://127.0.0.1:{PORT}'
    with tempfile.TemporaryDirectory(dir=runtime) as directory:
        folder = Path(directory)
        inputs = folder / 'input'
        (inputs / '3d').mkdir(parents=True)
        (folder / 'user').mkdir()
        (folder / 'temp').mkdir()
        shutil.copy2(mesh, inputs / '3d/base.glb')
        reference, _ = normalize(Path(image).read_bytes(), inputs, Path(image).name)
        config = folder / 'paths.yaml'
        config.write_text('hi3d:\n  custom_nodes: ' + json.dumps(str(runtime / 'nodes')) + '\n', encoding='utf-8')
        args = [python, base / 'main.py', '--listen', '127.0.0.1', '--port', PORT,
                '--input-directory', inputs, '--output-directory', folder / 'output',
                '--user-directory', folder / 'user', '--temp-directory', folder / 'temp',
                '--extra-model-paths-config', config, '--disable-all-custom-nodes',
                '--whitelist-custom-nodes', NODE_FOLDER, '--disable-api-nodes',
                '--disable-dynamic-vram', '--disable-async-offload', '--disable-fast-disk',
                '--reserve-vram', preferences['gpu_reserve_gb']]
        selected = cuda_device_token(gpu)
        env = {**os.environ, 'CUDA_VISIBLE_DEVICES': selected, 'PYTHONIOENCODING': 'utf-8'}
        if not preferences['ram_offload']:
            args.append('--gpu-only')
        workflow = graph('3d/base.glb', reference.name, settings)
        with (logs / 'engine-8191.log').open('ab') as log, managed_process(args, event, cwd=base, env=env, stdout=log) as process:
            def check():
                if event.is_set():
                    raise Cancelled()
                if process.poll() is not None:
                    raise RuntimeError('Hi3D 1.0 stopped unexpectedly. See logs/engine-8191.log.')

            deadline = time.monotonic() + 180
            while time.monotonic() < deadline:
                check()
                try:
                    schema = requests.get(endpoint + '/object_info', timeout=3).json()
                except (requests.RequestException, ValueError):
                    event.wait(.5)
                    continue
                missing = {n['class_type'] for n in workflow.values()} - schema.keys()
                if missing:
                    raise RuntimeError('Hi3D nodes could not load. See logs/engine-8191.log. Missing: ' + ', '.join(sorted(missing)))
                break
            else:
                raise TimeoutError('The Hi3D engine did not start within three minutes.')
            progress = Progress(state, PORT)
            old_port, old_prompt = state.get('port'), state.get('prompt_id')
            try:
                progress.phase = phase - 1
                progress.set_graph(workflow)
                response = requests.post(endpoint + '/prompt', json={'prompt': workflow, 'client_id': progress.client}, timeout=30)
                if not response.ok:
                    raise RuntimeError('The Hi3D workflow was rejected. ' + response.text[:1000])
                prompt_id = response.json()['prompt_id']
                state.update(port=PORT, prompt_id=prompt_id)
                deadline = time.monotonic() + 7200
                while time.monotonic() < deadline:
                    event.wait(.7)
                    check()
                    response = requests.get(endpoint + '/history/' + prompt_id, timeout=8)
                    response.raise_for_status()
                    result = response.json().get(prompt_id)
                    if not result:
                        continue
                    if result.get('status', {}).get('status_str') == 'error':
                        raise RuntimeError('Hi3D 1.0 failed. ' + comfy_failure(result))
                    artifact = find_model(result['outputs'], folder / 'output')
                    if artifact is None or artifact.suffix.lower() != '.glb':
                        raise RuntimeError('Hi3D finished without a refined GLB.')
                    target = mesh.with_name(mesh.stem + '-hi3d-' + uuid.uuid4().hex[:6] + '.glb')
                    return Path(shutil.copy2(artifact, target))
                raise TimeoutError('Hi3D refinement exceeded two hours.')
            finally:
                progress.close()
                state.update(port=old_port or 8188, prompt_id=old_prompt)

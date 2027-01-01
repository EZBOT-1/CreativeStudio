"""Select compatible NVIDIA GPUs and assign separate stages when enabled."""
import json
import os
import subprocess
from contextvars import ContextVar
from pathlib import Path

import requests

gpu_tab = ContextVar('creative_studio_gpu_tab', default=None)
CATEGORY_TABS = {'Images':'image','3D':'three','Video':'video','TTS':'voice','Music':'music',
                 'Transcription':'post','Rigging':'rigging','LLMs':'chat'}


def queue_gpu_tab(key):
    if key.startswith('phone-workflow:'):key='phone-workflow'
    aliases = {'phone':'chat','workflow':'templates','phone-workflow':'templates','design-loop':'code',
               'media-processing':'post','mesh-tools':'post','rig':'rigging'}
    from app_settings import GPU_TABS
    return aliases.get(key,key if key in GPU_TABS else None)


def cuda_device_token(card):
    # Prefer the physical identifier. An inherited mask may contain ordinals or UUID prefixes.
    if card.get('uuid'):
        return card['uuid']
    mask = os.environ.get('CUDA_VISIBLE_DEVICES')
    return mask.split(',')[card['index']].strip() if mask else str(card['index'])


def gpu_sample(card, samples):
    if not card:
        return {}
    identifier = card.get('uuid')
    if identifier:
        return next((sample for sample in samples if (sample.get('uuid') or '').lower() == identifier.lower()), {})
    matches = [sample for sample in samples if sample.get('name') == card.get('name')]
    return matches[0] if len(matches) == 1 else {}


def ranked_cuda_devices(hardware, *, minimum_compute=0, minimum_vram=0):
    cards = (hardware.get('cuda_driver_api') or {}).get('devices', [])
    compatible = [card for card in cards if (card.get('compute_capability') or 0) >= minimum_compute
                  and (card.get('vram_gb') or 0) >= minimum_vram]
    # Leave room for the checkpoint before comparing a rough compute proxy.
    # CUDA's default order breaks ties when the driver offers identical specs.
    return sorted(compatible, key=lambda card: (
        -(card.get('vram_gb') or 0),
        -(card.get('multiprocessors',0) * card.get('clock_khz',0)),
        -(card.get('compute_capability') or 0), card['index'],
    ))


def pixel_device(hardware, app=None):
    from app_settings import load
    cards = selected_cards(hardware,load(app) if app else {},minimum_compute=8)
    return cards[0] if cards else None



def required_geometry_cuda(app, hardware=None, *, provider='Geometry', preferences=None):
    """Select one eligible physical CUDA device; never inherit an unrestricted mask."""
    import re
    from auto_device import local_hardware
    from app_settings import load
    hardware=local_hardware() if hardware is None else hardware
    cards=selected_cards(hardware,load(app) if preferences is None else preferences,minimum_compute=8,tab=gpu_tab.get() or 'three')
    if not cards or not hardware.get('cuda_driver_detected'):
        raise ValueError(provider+' requires a compatible Ampere-generation or newer NVIDIA GPU. Select a compatible GPU or use a different engine.')
    card=cards[0]
    try:token=cuda_device_token(card)
    except (IndexError,KeyError,TypeError):raise ValueError('The selected CUDA device cannot be identified safely.') from None
    if not isinstance(token,str) or not re.fullmatch(r'(?:[0-9]+|GPU-[A-Fa-f0-9-]{36})',token):
        raise ValueError('The selected CUDA device cannot be identified safely.')
    return hardware,card,token


def pixel_cuda_selection(app,hardware=None,*,preferences=None,check_runtime=True):
    from auto_device import select
    hardware,card,token=required_geometry_cuda(app,hardware,provider='PixelArtistry',preferences=preferences)
    selected={**hardware,'cuda_driver_api':{**hardware['cuda_driver_api'],'devices':[card]}}
    choice=select(selected,version='2.8.0',strict_cuda='cu128')
    if not choice['compatible']:raise ValueError(choice['reason'])
    blackwell=card['compute_capability']>=12
    if check_runtime:
        family=pixel_runtime_family(app)
        if family is not None and family!=blackwell:
            raise ValueError('PixelArtistry runtime was prepared for another GPU family. Select that GPU or review the model runtime repair.')
    return card,choice,token,blackwell


def pixel_runtime_family(app):
    root=Path(app).parent
    try:
        family=json.loads((root/'PixelBackends/runtime-ready.json').read_text(encoding='utf-8')).get('natten_blackwell')
        if type(family) is bool:return family
    except (OSError,ValueError,TypeError,AttributeError):pass
    # Earlier setup chose NATTEN from maximum compute capability, recorded by Torch.
    try:
        capability=json.loads((root/'Runtimes/pixel-comfy/torch-selection.json').read_text(encoding='utf-8')).get('compute_capability')
        if type(capability) in (float,int) and capability>=8:return capability>=12
    except (OSError,ValueError,TypeError,AttributeError):pass
    return None

def ordered_cards(hardware, preferences):
    ranked = ranked_cuda_devices(hardware)
    order = preferences.get('gpu_device_order',[])
    preferred = [card for token in order for card in ranked if cuda_device_token(card)==token]
    return preferred + [card for card in ranked if card not in preferred]


def selected_cards(hardware, preferences, *, minimum_compute=0, minimum_vram=0, exact_compute=None, supports_split=False,
                   auto_split=False, tab=None):
    cards = ordered_cards(hardware, preferences)
    if not cards:
        return []
    mode = preferences.get('gpu_tab_routes',{}).get(tab or gpu_tab.get(),'auto')
    compatible = [card for card in cards if (card.get('compute_capability') or 0)>=minimum_compute
                  and (card.get('vram_gb') or 0)>=minimum_vram
                  and (exact_compute is None or card.get('compute_capability')==exact_compute)]
    if mode in ('gpu1','gpu2'):
        slot = int(mode[-1])-1
        if len(cards)<=slot or cards[slot] not in compatible:
            raise ValueError('The selected GPU is unavailable or cannot run this model. Choose another GPU in Settings.')
        return [cards[slot]]
    split = supports_split and len(compatible)>1 and (mode=='both' or mode=='auto' and auto_split)
    return compatible[:2 if split else 1]


def primary_cuda_environment(hardware=None, *, app=None, minimum_compute=0, minimum_vram=0):
    from auto_device import local_hardware
    from app_settings import load
    cards = selected_cards(local_hardware() if hardware is None else hardware,load(app) if app else {},
                           minimum_compute=minimum_compute,minimum_vram=minimum_vram)
    return {'CUDA_VISIBLE_DEVICES': cuda_device_token(cards[0])} if cards else {}


def light_workload_gpu(hardware, samples, *, minimum_vram, reserve_gb, preferences=None):
    cards = ordered_cards(hardware, preferences or {})
    for card in cards[1:]:
        sample = gpu_sample(card, samples)
        free = sample.get('free_gb')
        utilization = sample.get('utilization')
        if ((card.get('compute_capability') or 0)>=7.5 and free is not None and free >= minimum_vram + reserve_gb
                and utilization is not None and utilization < 20):
            return card
    return None


def light_workload_environment(app, *, minimum_vram, state=None):
    from app_settings import load
    from auto_device import local_hardware
    from hardware import query_live_gpus
    hardware = local_hardware()
    preferences = load(app)
    mode=preferences.get('gpu_tab_routes',{}).get(gpu_tab.get(),'auto')
    if mode!='auto':
        return primary_cuda_environment(hardware,app=app)
    card = None
    if preferences['use_multiple_gpus'] and len(ranked_cuda_devices(hardware)) > 1:
        try:
            samples = query_live_gpus() or []
        except (OSError, subprocess.TimeoutExpired):
            samples = []
        card = light_workload_gpu(hardware, samples, minimum_vram=minimum_vram,
                                  reserve_gb=preferences['gpu_reserve_gb'],preferences=preferences)
    if card is None:
        card = next(iter(ordered_cards(hardware,preferences)), None)
    if card is None:
        return {}
    if state is not None:
        state.update(generation_detail='Using '+card['name'])
    return {'CUDA_VISIBLE_DEVICES': cuda_device_token(card)}


def comfy_environment(app):
    from app_settings import load
    from auto_device import local_hardware
    hardware = local_hardware()
    preferences = load(app)
    minimum = 7.5 if ranked_cuda_devices(hardware,minimum_compute=7.5) else 0
    cards = selected_cards(hardware,preferences,minimum_compute=minimum,supports_split=True,
                           auto_split=preferences['use_multiple_gpus'])
    return {'CUDA_VISIBLE_DEVICES': ','.join(cuda_device_token(card) for card in cards)} if cards else {}


def ollama_environment(app):
    from app_settings import load
    from auto_device import local_hardware
    preferences=load(app)
    cards=selected_cards(local_hardware(),preferences,supports_split=True,
                         auto_split=preferences['use_multiple_gpus'],tab=gpu_tab.get() or 'chat')
    if not cards:
        return {}
    return {'CUDA_VISIBLE_DEVICES':','.join(cuda_device_token(card) for card in cards),
            'OLLAMA_SCHED_SPREAD':'true' if len(cards)>1 else 'false','OLLAMA_VULKAN':'false'}

def denoiser_bytes(path):
    size = path.stat().st_size
    if path.suffix.lower() != '.safetensors':
        return size
    # A checkpoint can include VAE and text encoders. The split node clones
    # only its diffusion model. Read the header without mapping the weights.
    try:
        with path.open('rb') as stream:
            header_size = int.from_bytes(stream.read(8), 'little')
            if not 0 < header_size <= min(16 * 1024**2, size - 8):
                return size
            metadata = json.loads(stream.read(header_size))
        denoiser = sum(tensor['data_offsets'][1] - tensor['data_offsets'][0]
                       for name, tensor in metadata.items() if name.startswith('model.diffusion_model.'))
        return denoiser if 0 < denoiser <= size else size
    except (OSError, ValueError, AttributeError, KeyError, TypeError, IndexError):
        return size


def configure_sampling(app, graph, port=8188):
    from app_settings import load
    from auto_device import local_hardware
    preferences = load(app)
    if port != 8188:
        return graph
    hardware = local_hardware()
    cards = selected_cards(hardware, preferences, minimum_compute=7.5, supports_split=True,
                           auto_split=preferences['use_multiple_gpus'])
    if len(cards) < 2:
        return graph
    samplers = {'KSampler', 'KSamplerAdvanced', 'SamplerCustom', 'CFGGuider'}
    loaders = {
        'CheckpointLoaderSimple': ('checkpoints', 'ckpt_name'),
        'ImageOnlyCheckpointLoader': ('checkpoints', 'ckpt_name'),
        'UNETLoader': ('diffusion_models', 'unet_name'),
    }
    candidates = {}
    models = Path(app).parent / 'ComfyUI_windows_portable/ComfyUI/models'
    for key, node in graph.items():
        inputs = node['inputs']
        link = inputs.get('model')
        cfg = inputs.get('cfg')
        steps = inputs.get('steps')
        if isinstance(steps,int):
            start = inputs.get('start_at_step',0)
            end = inputs.get('end_at_step',steps)
            if isinstance(start,int) and isinstance(end,int) and min(steps,end)-start < 12:
                # A brief pass rarely amortizes loading a second denoiser.
                continue
        if (node['class_type'] not in samplers or not isinstance(cfg, (int, float)) or cfg <= 1
                or not isinstance(link, list) or len(link) != 2):
            continue
        source = graph.get(str(link[0]))
        seen = set()
        while source and source['class_type'] == 'ModelSamplingAuraFlow':
            parent = source['inputs'].get('model')
            if not isinstance(parent, list) or len(parent) != 2 or str(parent[0]) in seen:
                break
            seen.add(str(parent[0]))
            source = graph.get(str(parent[0]))
        if not source or source['class_type'] not in loaders:
            continue
        directory, field = loaders[source['class_type']]
        name = source['inputs'].get(field)
        if not isinstance(name, str):
            continue
        root = (models / directory).resolve()
        weights = (root / name).resolve()
        try:
            if weights.is_relative_to(root) and weights.is_file():
                candidates[key] = denoiser_bytes(weights) * 1.25
        except OSError:
            continue
    if not candidates:
        return graph
    from hardware import query_live_gpus
    try:
        live = query_live_gpus() or []
    except (OSError, subprocess.TimeoutExpired):
        live = []
    if any((gpu_sample(card,live).get('utilization') or 0) >= 25 for card in cards[:2]):
        return graph
    try:
        endpoint = f'http://127.0.0.1:{port}'
        devices = requests.get(endpoint + '/system_stats', timeout=3).json().get('devices', [])
        cards = [device for device in devices if device.get('type') == 'cuda'][:2]
        if len(cards) != 2:
            return graph
        schema = requests.get(endpoint + '/object_info/MultiGPU_WorkUnits', timeout=3).json()
    except (requests.RequestException, ValueError, AttributeError):
        return graph
    if 'MultiGPU_WorkUnits' not in schema:
        return graph
    # CFG splitting replicates the denoiser on each GPU. Require room for the
    # full checkpoint and activations on each card individually.
    free = min(card.get('vram_free', 0) or 0 for card in cards)
    reserve = (4 + preferences['gpu_reserve_gb']) * 1024**3
    result = dict(graph)
    for key, weights_bytes in candidates.items():
        if weights_bytes + reserve > free:
            continue
        node = result[key]
        split = 'studio-gpu-split-' + key
        if split in result:
            continue
        result[split] = {'class_type': 'MultiGPU_WorkUnits',
                         'inputs': {'model': node['inputs']['model'], 'max_gpus': 2}}
        result[key] = {**node, 'inputs': {**node['inputs'], 'model': [split, 0]}}
    return result

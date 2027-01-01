"""Conservative model visibility; offload candidates remain estimates, not tests."""
from gpu_distribution import CATEGORY_TABS, selected_cards
from gpu_recommendations import PROFILES, SMALL


# Evidence of an actual app execution path, not successful model validation.
# Other recipe families can retain their own offload controls without being
# declared automatically eligible by this generic catalogue classifier.
_WORKER_OFFLOAD = {
    'diffusers-reference': 'Reference pipeline: model CPU offload',
    'diffusers': 'Universal image worker: model CPU offload',
    'diffusers-audio': 'Universal audio worker: model CPU offload',
    'transformers': 'Universal text worker: automatic CUDA/CPU placement',
}
_CPU_BACKENDS = {
    'transformers', 'diffusers', 'diffusers-audio', 'qwen-tts', 'transformers-tts',
    'transformers-music', 'llamacpp', 'onnx', 'rife', 'bs-roformer', 'triposr',
    'faster-whisper', 'zonos3-ggml', 'diffusers-reference', 'piper-tts','flow-tts','xtts','voxcpm1-tts','parler', 'chatterbox', 'kokoro-tts', 'voxcpm2-tts', 'moss-onnx-tts',
}


def selected_capacity(entry, hardware, preferences):
    """Return the intended single device capacity, not a sum or live admission."""
    tab = 'templates' if entry.get('template') else CATEGORY_TABS.get(entry['category'])
    mode = preferences.get('gpu_tab_routes', {}).get(tab, 'auto')
    if not hardware.get('cuda_driver_detected'):
        return None, mode in ('gpu1', 'gpu2')
    cards = selected_cards(hardware, preferences, tab=tab) if tab else selected_cards(hardware, preferences)
    if cards:
        return cards[0], False
    if mode in ('gpu1', 'gpu2'):
        return None, True
    # Legacy inventory can lack driver-device rows. Report an automatic
    # capacity estimate only if a single NVIDIA card can be identified.
    if 'devices' not in (hardware.get('cuda_driver_api') or {}):
        candidates = [gpu for gpu in hardware.get('gpus', ())
                      if str(gpu.get('vendor', '')).lower() == 'nvidia'
                      or str(gpu.get('name', '')).lower().startswith('nvidia ')]
        if len(candidates) == 1:
            return candidates[0], False
    return None, False


def classify(entry, hardware, preferences=None):
    try:
        card, route_unavailable = selected_capacity(entry, hardware, preferences or {})
    except ValueError:
        card, route_unavailable = None, True
    capacity = (card or {}).get('vram_gb') or 0
    ram = hardware.get('ram_gb') or 0
    budget = entry.get('vram_requirement', {}).get('gb')
    adapter, legacy = entry.get('adapter'), entry.get('legacy_id')
    cpu_only=adapter in ('piper-tts','zonos3-ggml','chatterbox','moss-onnx-tts','faster-whisper')
    if cpu_only:route_unavailable=False
    profile = PROFILES.get(legacy) or SMALL.get(entry['name'])
    system = entry.get('ram_gb') or (profile[1] if profile else max(
        8, (entry.get('weight_memory_lower_bound_gb') or budget or 8) * 1.4 + 4))
    blocked = bool(entry.get('hardware_blocked') or route_unavailable)
    gpu_fit = bool(not cpu_only and not blocked and card and budget and budget <= capacity + .1 and ram >= system)
    cpu_fit = bool(ram >= system and not blocked and (cpu_only or budget == 0 or
        (adapter in _CPU_BACKENDS and not entry.get('template') and not legacy
         and not hardware.get('cuda_driver_detected'))))
    fits = gpu_fit or cpu_fit
    evidence = None if entry.get('template') or legacy else _WORKER_OFFLOAD.get(adapter)
    reserve = max(4, ram * .1)
    offload = bool(not fits and not blocked and budget is not None and evidence and
                   ram >= system + reserve and capacity >= 2 and card)
    known = bool(not hardware.get('scanning') and ram and budget is not None
                 and (card or not hardware.get('cuda_driver_detected')))
    # Unknown recipe memory handling is not a hard failure. Its own runner
    # can still expose validated options without a generic offload badge.
    if (entry.get('template') or legacy or adapter == 'pixel') and card and not fits and not blocked:
        known = False
    unavailable = bool(blocked or (known and not fits and not offload))
    if route_unavailable:
        note = 'The GPU selected for this workspace is unavailable. Choose another GPU in Settings.'
    elif offload:
        note = f'CPU offloading candidate (estimated, not tested). About {system:.1f} GB system RAM before OS reserve.'
    elif unavailable and entry.get('hardware_reason') and entry.get('hardware_blocked'):
        note = entry['hardware_reason']
    elif unavailable and ram < system:
        note = 'Exceeds estimated system RAM budget.'
    elif unavailable:
        note = 'No supported CPU offloading path for this configuration.'
    elif gpu_fit:
        note = 'Fits the estimated working memory budget on ' + str(card.get('name') or 'the selected CUDA device') + '.'
    elif cpu_fit:
        note = 'Fits the estimated system memory budget for the CPU runtime.'
    else:
        note = 'Hardware fit has not been determined.'
    return {'gpu_fit': fits, 'cpu_fit': cpu_fit, 'cpu_offload_eligible': offload,
            'offload_supported': bool(evidence), 'offload_evidence': evidence,
            'selected_gpu_name': (card or {}).get('name'),
            'fit_ram_estimate_gb': round(system, 1), 'hardware_ineligible': unavailable,
            'fit_note': note}


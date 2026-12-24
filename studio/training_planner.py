"""Explainable local-only planning for a narrowly scoped, opt-in trainer."""
from dataclasses import asdict, fields
import math

from training_diffusers_lora import (LoRASettings, _json, _ID, timing_dataset_signature, timing_host_signature)
from training_datasets import TrainingDatasets, _directory, _entry, _read
import json

TASKS = {
    'image': 'Image concept', 'character': 'Character appearance', 'style': 'Visual style',
    'object': 'Object appearance', 'video': 'Video or motion', 'voice': 'Voice or audio',
    'llm': 'Language model',
}
_SUPPORTED = {'image', 'character', 'style', 'object'}
_MODES = {'automatic', 'assisted', 'expert'}
_CAPTION_HINTS = {
    'image': 'Describe the visible subject, composition and distinctive details.',
    'character': 'Caption consistent identity plus changing clothes, poses and settings in your own words.',
    'style': 'Describe subject matter and distinguish the visual style from the content.',
    'object': 'Describe the object and visible details while noting changes in angle and lighting.',
}
_STORAGE_LIMITATION = 'Exact size from selected source files plus generated caption sidecar bytes. Runtime, training cache and checkpoint overhead are not estimated.'


def _number(value):
    return float(value) if type(value) in (int, float) and math.isfinite(value) and value > 0 else None


def _hardware(app):
    try:
        raw = json.loads(_read(app / 'hardware.json', 512 * 1024))
    except (OSError, ValueError):
        raw = {}
    if not isinstance(raw, dict):
        raw = {}
    gpus = raw.get('gpus', [])
    if not isinstance(gpus, list):
        gpus = []
    nvidia = [g for g in gpus if isinstance(g, dict) and g.get('vendor') == 'NVIDIA']
    candidate = nvidia[0] if len(nvidia) == 1 else None
    reported_vram = _number(candidate.get('vram_gb')) if candidate else None
    cuda_candidate = bool(raw.get('cuda_driver_detected') is True and reported_vram and reported_vram >= 12)
    return {'source': 'cached Creative Studio scan' if raw else 'not scanned',
            'gpu': str(candidate.get('name', 'NVIDIA GPU'))[:140] if candidate else None,
            'vram_gb': reported_vram, 'ram_gb': _number(raw.get('ram_gb')), 'cuda_candidate': cuda_candidate}


def _dataset(app, dataset_id, store=None):
    if not dataset_id:
        return {'train':0,'validation':0,'excluded':0,'missing_captions':0,'image_bytes':0,
                'included_image_bytes':0,'export_bytes':0,'train_copy_bytes':0,'ignored_or_warned':0}, None
    store = store if store is not None else TrainingDatasets(app / 'training-datasets')
    data = store.load(dataset_id)
    path = store._project_path(dataset_id) / 'images'
    train=validation=excluded=missing=all_bytes=included_bytes=export_bytes=train_copy_bytes=0
    for row in data['images']:
        name=row['id']+'.png'
        size=_entry(path/name).st_size
        all_bytes+=size
        if row['split']=='excluded':
            excluded+=1
            continue
        included_bytes+=size
        metadata=(json.dumps({'file_name':name,'text':row['caption']},ensure_ascii=False)+'\n').encode('utf-8')
        export_bytes+=size+len(metadata)
        if row['split']=='train':
            train+=1
            missing+=int(not row['caption'].strip())
            train_copy_bytes+=size+len(metadata)
        else:
            validation+=1
    return {'train':train,'validation':validation,'excluded':excluded,'missing_captions':missing,'image_bytes':all_bytes,
            'included_image_bytes':included_bytes,'export_bytes':export_bytes,'train_copy_bytes':train_copy_bytes,
            'ignored_or_warned':len(data['import_warnings'])}, timing_dataset_signature(data['images'])


def _comparable_time(home, config, settings, signature):
    if home is None or not isinstance(config,dict) or not signature:
        return None
    try:
        runs=_directory(home/'runs')
    except (OSError,ValueError):
        return None
    comparisons=[]
    host=timing_host_signature()
    for path in runs.iterdir():
        if not _ID.fullmatch(path.name):
            continue
        try:
            row=_json(_directory(path)/'run.json')
            elapsed=_number(row.get('measured_fresh_worker_seconds'))
        except (OSError,ValueError):
            continue
        if (elapsed is not None and row.get('status')=='finished' and row.get('id')==path.name
                and row.get('model')==config.get('base_model') and row.get('model_files')==config.get('model_files')
                and row.get('packages')==config.get('packages') and row.get('settings')==asdict(settings)
                and row.get('timing_dataset_signature')==signature and row.get('timing_host_signature')==host):
            comparisons.append(round(elapsed,2))
    if not comparisons:
        return None
    comparisons.sort()
    mid=len(comparisons)//2
    typical=comparisons[mid] if len(comparisons)%2 else (comparisons[mid-1]+comparisons[mid])/2
    return {'matched_runs':len(comparisons),'median_seconds':round(typical,2),
            'basis':'Fresh CPU worker runs with identical base, dataset captions/files, settings, packages and host. Prep excluded.'}


def make_plan(app, dataset_id, task, mode, assisted='balanced', expert=None, *, store=None, setup=None, timing_home=None, timing_config=None):
    if not isinstance(task, str) or task not in TASKS or not isinstance(mode, str) or mode not in _MODES:
        raise ValueError('Choose a supported task and planning mode.')
    if task not in _SUPPORTED:
        return {'available': False, 'task': TASKS[task], 'mode': mode,
                'message': 'No verified local trainer for this task. No dataset or hardware has been inspected.'}
    recorded = _hardware(app)
    dataset, timing_signature = _dataset(app, dataset_id, store)
    if assisted not in ('balanced', 'small') or (expert is not None and not isinstance(expert, dict)):
        raise ValueError('Choose the Balanced or Lower memory profile, or valid expert settings.')
    steps = max(100, min(1200, dataset['train'] * 20))
    setup_ready = bool(setup and setup.get('ready'))
    low = mode == 'assisted' and assisted == 'small'
    chosen = LoRASettings(steps=steps, resolution=256 if low else 384,
                          lora_rank=2 if low else 4, batch_size=1, accumulation_steps=4,
                          checkpoint_every=max(25, min(100, steps // 2)),
                          device='cpu', precision='no')
    if mode == 'expert' and expert:
        allowed = {f.name for f in fields(LoRASettings)}
        if any(key not in allowed for key in expert):
            raise ValueError('Experts can modify only the listed training settings.')
        chosen = LoRASettings(**{**asdict(chosen), **expert})
    if setup_ready:
        status = setup['message']
    else:
        status = 'Setup needed: an approved isolated trainer with official Diffusers 0.43.0 is not verified.'
    local_base = bool(setup_ready and timing_config and setup.get('base_model'))
    matched_time = _comparable_time(timing_home,timing_config,chosen,timing_signature) if local_base else None
    base_bytes = sum(value[0] for value in timing_config['model_files'].values()) if local_base else None
    return {'available': True, 'task': TASKS[task], 'mode': mode,
            'method': 'Diffusers SD 1.x image-caption LoRA',
            'hardware': recorded, 'dataset': dataset, 'settings': asdict(chosen), 'status': status,
            'runnable': bool(setup_ready and dataset['train'] and not dataset['missing_captions'] and chosen.device == 'cpu'
                             and chosen.precision == 'no' and chosen.resolution <= 512 and chosen.batch_size == 1), 'caption_hint': _CAPTION_HINTS[task],
            'base_model': ('Validated local SD 1.x Diffusers base: '+str(setup['base_model']).replace('\\','/').split('/')[-1]
                           if local_base else 'No compatible local base has been verified. Select a local SD 1.x Diffusers safetensors folder in Setup.'),
            'base_bytes':base_bytes,'measured_time':matched_time,
            'storage_note': _STORAGE_LIMITATION,
            'time_note': ('Measured comparable prior worker runs: '+str(matched_time['matched_runs'])+
                          '; median '+str(matched_time['median_seconds'])+' seconds. '+matched_time['basis']
                          if matched_time else 'No timing estimate: this exact local base, dataset and settings have no comparable measured run.'),
            'settings_note': 'Suggested starting values only. Device suitability and memory fit are not benchmarked.',
            'evaluation': 'Successful managed LoRAs can be registered and previewed locally. These planned settings do not establish generation quality.'}


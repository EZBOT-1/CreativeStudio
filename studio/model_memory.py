"""Display memory budgets without presenting storage as measured minimum VRAM."""
import math
from gpu_recommendations import PROFILES,SMALL

PUBLISHED={
 'TripoSR':(6,'Default single-image inference','https://github.com/VAST-AI-Research/TripoSR'),
 'Hunyuan3D 2.0':(6,'Shape generation only; publisher lists 16 GB for shape plus texture','https://github.com/Tencent-Hunyuan/Hunyuan3D-2'),
}
def requirements(entry,files=None,measurement=None):
    if entry.get('adapter') in {'faster-whisper','zonos3-ggml'}:
        return {'label':'VRAM: 0 GB (CPU)','gb':0,'kind':'CPU runtime','note':'Uses system RAM and CPU for local inference.','source':None}
    if entry.get('adapter') in {'rife','bs-roformer'}:
        budget=4 if entry['adapter']=='rife' else 6
        return {'label':f'VRAM: ~{budget} GB (or CPU)','gb':budget,'kind':'Estimated working budget','note':'CPU is supported. Input resolution or audio chunk size affects peak memory.','source':None}
    profile=PROFILES.get(entry.get('legacy_id')) or SMALL.get(entry['name']);kind='Estimated working budget';source=None
    context='Typical app defaults; resolution, batch size, precision and backend change memory use. Not a guaranteed minimum.'
    if entry.get('pixel_working_vram'):
        budget=entry['pixel_working_vram'];context='Estimated working budget for this isolated CUDA workflow with supported offloading. Resolution and mesh size change memory use. Not a measured minimum.'
    elif entry['name'] in PUBLISHED:
        budget,purpose,source=PUBLISHED[entry['name']];kind='Publisher reference';context=purpose+'. The app recipe may use a different amount.'
    elif profile:budget=profile[0]
    elif entry.get('parameters'):budget=math.ceil((entry['parameters']*2/1e9*1.3+2)*2)/2
    else:
        weights=[f for f in files or entry.get('template_files',[]) if str(f.get('name','')).endswith(('.safetensors','.bin','.pt','.pth','.ckpt','.onnx','.gguf'))]
        # Multiple checkpoint alternatives are not added together. For shards,
        # sum the shard set. Support-model/activation overhead is a heuristic.
        shards=[f for f in weights if '-of-' in f['name']]
        stored=sum(f.get('size',0) for f in shards) if shards else max((f.get('size',0) for f in weights),default=0)
        if not stored:return {'label':'VRAM: not published','gb':None,'kind':'Unknown','note':'No reliable working-memory specification or checkpoint size is available.','source':None}
        budget=math.ceil((stored/1e9*1.35+2)*2)/2
        context='Estimate from the main checkpoint storage plus runtime overhead. This is a full-GPU budget, not measured minimum VRAM; support models, resolution and offloading change it.'
    if entry.get('template'):
        kind='Estimated full-GPU budget'
        context+=(' Video resolution, frame count and CPU offloading have a large effect.' if entry['category']=='Video' else ' Image resolution, number of views and CPU offloading change this budget.')
    peak=None
    def scan(value):
        nonlocal peak
        if isinstance(value,dict):
            for k,v in value.items():
                if k in {'peak_allocated_vram_gb','peak_vram_gb'} and isinstance(v,(int,float)):peak=max(peak or 0,v)
                else:scan(v)
        elif isinstance(value,list):
            for v in value:scan(v)
    if measurement:scan(measurement)
    label='VRAM: 0 GB · CPU recipe' if budget==0 else f'VRAM: about {budget:g} GB · '+('publisher reference' if source else 'estimated')
    result={'label':label,'gb':budget,'kind':kind,'note':context,'source':source,'measured_tensor_peak_gb':peak}
    if peak is not None:result['note']+=f' Recorded tensor allocation peak: {peak:.2f} GB for its recorded configuration; excludes some driver/reserved memory.'
    return result

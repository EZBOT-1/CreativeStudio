"""Editorial estimates, separate from measured benchmarks and personal reviews."""
REFERENCE='Estimated for a Windows desktop with a 12–16 GB NVIDIA GPU and 32–64 GB RAM. Relative within each task, excluding cold loading. These stars are editorial inferences from publisher architecture/evaluations, not measured seconds or an official score. Offloading can greatly reduce speed.'
RATINGS={
 'SDXL Turbo':(5,3,'https://huggingface.co/stabilityai/sdxl-turbo','1–4-step distilled SDXL; strong preview speed with detail/prompt tradeoffs.'),
 'FLUX.1 Schnell':(4,4,'https://huggingface.co/black-forest-labs/FLUX.1-schnell','1–4 sampling steps, but 12B weights require offloading on the reference GPU.'),
 'Kokoro 82M':(5,4,'https://huggingface.co/hexgrad/Kokoro-82M','Compact 82M speech model; publisher reports comparable quality to larger models. Preset voices, not reference cloning.'),
 'TripoSR':(5,3,'https://github.com/VAST-AI-Research/TripoSR','Feed-forward reconstruction prioritizes speed. The published subsecond result uses an A100; this app uses CPU mesh extraction, so that timing does not apply.'),
 'Hunyuan3D 2.0':(3,4,'https://github.com/Tencent-Hunyuan/Hunyuan3D-2','Diffusion shape model; this adapter exports shapes without the separate texture stage.'),
 'Hunyuan3D Multi-view':(3,4,'https://github.com/Tencent-Hunyuan/Hunyuan3D-2','Diffusion shape reconstruction conditioned on up to four views.'),
 'Hunyuan3D Multi-view Turbo':(4,3,'https://github.com/Tencent-Hunyuan/Hunyuan3D-2','Step-distilled reconstruction trades some fidelity for fewer sampling steps.'),
 'ACE-Step 1.5':(5,4,'https://github.com/ace-step/ACE-Step-1.5','Publisher documents fast consumer-GPU generation and song evaluations. Published RTX 3090 timings are not RTX 3060 measurements.'),
 'MusicGen Small':(3,3,'https://huggingface.co/facebook/musicgen-small','Small autoregressive instrumental model; up to 30 seconds in this adapter.'),
 'Qwen3 0.6B':(5,2,'https://qwenlm.github.io/blog/qwen3/','Small dense model favors speed and limited-memory use over complex reasoning.'),
 'Qwen3 4B':(4,3,'https://qwenlm.github.io/blog/qwen3/','Compact general assistant. Current native adapter runs on CPU to reserve VRAM.'),
 'Qwen3 8B':(3,4,'https://qwenlm.github.io/blog/qwen3/','Larger dense model improves capability; FP16 may require offloading on a 12 GB GPU.'),
 'Qwen3 14B':(2,4,'https://qwenlm.github.io/blog/qwen3/','Larger dense model with higher memory use and consumer-GPU offload costs.'),
}
def rating(name,ident=None,app=None):
    if ident and app:
        import json
        from pathlib import Path
        try:row=json.loads((Path(app)/'assets/model-ratings.json').read_text(encoding='utf-8')).get(ident)
        except (OSError,ValueError):row=None
        if row:return {'estimated_speed':{'stars':row['speed'],'value':None,'basis':'Research estimate'},'estimated_quality':{'stars':row['quality'],'basis':'Research estimate'},'estimated_rating_notes':row['notes']+' '+row['confidence'],'rating_source':row['sources'][0] if row['sources'] else None,'rating_sources':row['sources']}
    if name not in RATINGS:return {}
    speed,quality,source,reason=RATINGS[name]
    return {'estimated_speed':{'stars':speed,'value':None,'basis':'Editorial estimate'},'estimated_quality':{'stars':quality,'basis':'Editorial estimate'},'estimated_rating_notes':REFERENCE+' '+reason,'rating_source':source}

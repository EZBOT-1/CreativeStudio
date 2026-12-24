"""Model task evidence. A metadata claim is never an executable adapter."""
from pathlib import Path

# Exact published architecture/class names. No filename substring heuristics.
DECLARATIONS={
 'qwen2forcausallm':('LLMs',('chat','coding')),
 'llamaforcausallm':('LLMs',('chat','coding')),
 'qwen2vlforconditionalgeneration':('LLMs',('vision-chat',)),
 'qwen2_5_vlforconditionalgeneration':('LLMs',('vision-chat',)),
 'qwen3vlforconditionalgeneration':('LLMs',('vision-chat',)),
 'stable-diffusion-v1':('Images',('text-to-image','image-edit')),
 'stable-diffusion-xl-v1-base':('Images',('text-to-image','image-edit')),
 'stablediffusionxlpipeline':('Images',('text-to-image',)),
 'stablediffusionxlimg2imgpipeline':('Images',('image-edit',)),
 'stablediffusioninstructpix2pixpipeline':('Images',('image-edit',)),
 'fluxkontextpipeline':('Images',('image-edit',)),
 'triposr':('3D',('image-to-3d',)),
 'hunyuan3dditflowmatchingpipeline':('3D',('image-to-3d',)),
 'stableaudiopipeline':('Music',('text-to-audio',)),
 'audioldm2pipeline':('Music',('text-to-audio',)),
 'musicgenforconditionalgeneration':('Music',('text-to-audio',)),
 'qwen3ttsforconditionalgeneration':('TTS',('text-to-speech',)),
 'whisperforconditionalgeneration':('Transcription',('audio-to-text',)),
 'wanpipeline':('Video',('text-to-video',)),
 'wanimage2videopipeline':('Video',('image-to-video',)),
 'ltximage2videopipeline':('Video',('image-to-video',)),
}
MODELS_ROOTS=('ComfyUI_windows_portable/ComfyUI/models',)
WORKFLOW_FOLDERS={'checkpoints','diffusion_models','text_encoders','clip_vision','loras','vae','controlnet','upscale_models','style_models'}
ALIASES={'clip':'text_encoders','unet':'diffusion_models'}

def declaration(architecture, *configs):
    values=[architecture]
    for c in configs:
        if not isinstance(c,dict):continue
        # Do not even suggest executing a package declaring custom remote code.
        if c.get('auto_map') or any(k in c for k in ('custom_pipeline','trust_remote_code')):return None
        values.append(c.get('_class_name'))
        a=c.get('architectures')
        if isinstance(a,list):values.extend(a[:12])
    declared={DECLARATIONS[v.strip().casefold()] for v in values if isinstance(v,str) and v.strip().casefold() in DECLARATIONS}
    return next(iter(declared)) if len(declared)==1 else None

def comfy_slot(path, engine_root):
    """Exact existing model file in a supported real shared Comfy model folder."""
    from custom_backends import safe_file
    path=Path(path);engine_root=Path(engine_root)
    if not path.is_absolute() or not engine_root.is_absolute() or ".." in path.parts:
        return None
    try:
        if path.resolve(strict=True)!=path or engine_root.resolve(strict=True)!=engine_root:return None
    except OSError:
        return None
    if not safe_file(path) or path.suffix.lower() not in {'.safetensors','.gguf'}:return None
    for r in MODELS_ROOTS:
        base=engine_root/r
        if not path.is_relative_to(base):continue
        parts=path.relative_to(base).parts
        folder=ALIASES.get(parts[0],parts[0]) if parts else ''
        if len(parts)>1 and folder in WORKFLOW_FOLDERS:
            return {'folder':folder,'name':'/'.join(parts[1:])}
    return None

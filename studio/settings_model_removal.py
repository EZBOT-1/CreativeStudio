"""Resolve installed model dependencies to specific runtime directories."""
from pathlib import Path

from adapters import runtime_python, AUDIOLDM2_RUNTIME

LOCAL_ENGINES = {
    'ACE-Step-1.5-main', 'Blender', 'breeze-tts-main', 'Hi3DBackend', 'index-tts-main',
    'Ollama', 'PixelBackends', 'Qwen3TTS', 'TripoSR-main', 'UniRig',
}


def backend_path(root, location):
    root = Path(root).resolve()
    path = Path(location)
    if not path.is_absolute() or path.absolute() != path.resolve() or not path.is_dir():
        return None
    if not path.is_relative_to(root):
        return None
    relative = path.relative_to(root)
    if len(relative.parts) == 1 and relative.name in LOCAL_ENGINES:
        return path
    if len(relative.parts) == 2:
        parent, name = relative.parts
        if parent in {'Runtimes', 'ModelBackends'} and name not in {'python', 'uv', 'git'}:
            return path
        if parent == 'ComfyUI_windows_portable' and name in {'ComfyUI', 'python_embeded'}:
            return path
        if relative.as_posix() == 'Chatterbox/runtime2':
            return path
    return None


def model_runtime_paths(root, row, voice_python):
    root = Path(root)
    if row['kind'] == 'ollama':
        return [root/'Ollama']
    adapter = row.get('adapter')
    model_id = row['id']
    legacy = row.get('legacy_id')
    base = root/'ComfyUI_windows_portable'
    comfy = base/'ComfyUI'
    comfy_python = base/'python_embeded'
    if not (comfy_python/'python.exe').is_file():
        comfy_python = root/'Runtimes/comfy'
    if model_id == 'hi3d-1.0':
        return [comfy, comfy_python, root/'Hi3DBackend']
    if model_id == 'supratex':
        return [Path(path) for path in row['runtime_paths']]
    if row.get('pixel_id'):
        return [comfy, root/'PixelBackends', root/'Runtimes/pixel-comfy']
    if row.get('template'):
        return [comfy, comfy_python]
    if legacy in {'voice_qwen','voice_breeze'}:
        voice = Path(voice_python)
        voice_env = voice.parent.parent if voice.parent.name == 'Scripts' else voice.parent
        source = 'Qwen3TTS' if legacy == 'voice_qwen' else 'breeze-tts-main'
        return [voice_env, root/source]
    if legacy in {'music','llm','rig_ai'}:
        return [root/{'music':'ACE-Step-1.5-main','llm':'Ollama','rig_ai':'UniRig'}[legacy]]
    if legacy and row.get('category') in {'Images','3D','Video'}:
        return [comfy, comfy_python]
    if row.get('backend_prepared'):
        return [root/'ModelBackends'/model_id]
    if adapter and adapter not in {'legacy','specialized','llamacpp'}:
        kind=AUDIOLDM2_RUNTIME if model_id=='audioldm-2' and adapter=='diffusers-audio' else adapter
        paths = [runtime_python(root, kind).parent.parent]
        if adapter == 'triposr':
            paths.append(root/'TripoSR-main')
        return paths
    return []


def dependent_models(location, models):
    backend = Path(location).resolve()
    return [row for row in models if any(Path(path).resolve().is_relative_to(backend)
                                         for path in row.get('runtime_paths', ()))]


def removal_signature(rows):
    return sorted((row['kind'], row['id'], tuple(sorted(tuple(key) for key in row.get('dependent_keys', ()))))
                  for row in rows)


SUPRATEX_FILES = ('completion_config.json', 'completion_partial_normalization.json',
                  'supratex_material_lora_bf16.safetensors', 'supratex_material_embeddings_bf16.safetensors',
                  'naf_bf16.safetensors', 'LICENSE_SUPRA-Tex.txt', 'LICENSE_Qwen_Research.txt', 'Notice_material.txt')


def supratex_files(root, engine):
    engine = Path(engine).resolve()
    if not engine.is_relative_to(Path(root).resolve()/'Runtimes/wangp'):
        return []
    from model_storage import library_subfolder
    folders = (library_subfolder(Path(root)/'CreativeStudio','Runtimes/wangp/shared-checkpoints')/'supratex',engine/'ckpts/supratex', engine/'supratex')
    return [file for folder in folders for name in SUPRATEX_FILES
            if (file := folder/name).resolve() == file and file.is_file()]

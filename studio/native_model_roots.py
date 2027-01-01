"""Read-only approved physical ComfyUI model roots for fixed native profiles."""
from pathlib import Path
REL_MODELS='ComfyUI_windows_portable/ComfyUI/models'

def approved_comfy_roots(app):
    from model_storage import managed_folder,state
    from external_model_sources import rows
    app=Path(app).absolute();locations=[]
    try:locations.append(managed_folder(app,REL_MODELS))
    except (OSError,ValueError,RuntimeError):pass
    # Historic installations without a configured active library used this folder.
    # Do not silently reuse retired folders after an explicit model-storage move.
    if not state(app).get('active'):locations.append(app.parent/'Models/ComfyUI')
    # Local opt-in libraries only. Remote API names never grant filesystem access.
    locations.extend(Path(r['path']) for r in rows(app) if r.get('available') is True and r.get('kind')=='comfyui')
    return tuple(dict.fromkeys(Path(p) for p in locations))

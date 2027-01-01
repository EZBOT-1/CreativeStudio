"""One admission decision per job. Fixed adapters keep their own input validation and consent."""
from contextvars import ContextVar
from pathlib import Path

from engine_registry import mode_for, require_route

active_mode=ContextVar('studio_engine_mode',default=None)
# Maintenance, deterministic conversions, installers and exports aren't model inference.
FIXED={
    'training-language':('native','Qwen LoRA'),
    'training-caption':('native','Florence-2'),
    'training-sample':('native','LoRA sample'),
    'training-lora':('native','Stable Diffusion LoRA'),
    'rigging':('native','Rigging worker'),
    'design-loop':('external','Ollama'),
    'codefix':('external','Ollama'),
    'music':('native','ACE-Step'),
    'voice':('native','Voice worker'),
    'media-processing':('native','Media worker'),
    'templates':('external','ComfyUI'),
    'pixel':('external','PixelArtistry'),
}
def declare(state,route,model,*,cache=False):
    if route not in ('native','external','mixed','utility'):
        raise ValueError('Unknown inference backend.')
    state['_next_engine']=(route,str(model),bool(cache))

def capture(key,state,app,continuation=False):
    mode=active_mode.get() or (mode_for(app) if app else 'automatic')
    plan=state.pop('_next_engine',None)
    if plan is None and key.startswith('catalog-load:'):
        plan=('native',key.split(':',1)[1],False)
    if plan is None:
        if key.startswith(('catalog:','engine-')) or key=='media-processing':
            route=state.get('engine_route')
            if route in ('native','external','verify'):
                plan=(route,state.get('engine_model'),state.get('engine_cache',False))
        if not plan and key in FIXED:
            plan=(*FIXED[key],False)
    if not plan:
        return (mode,'utility',None,False)
    route,model,cache=plan
    if continuation:
        route='external' if route=='external' else 'mixed'
        model=str(model)+' → Direct3D'
    return mode,route,model,cache

def check(mode,route):
    if route=='mixed' and mode!='automatic':
        raise ValueError('The selected stages use both native and external runtimes. Choose Automatic or run the stages separately.')
    if route in ('native','external'):require_route(mode,route)

def combine(*routes):
    return next(iter(routes)) if len(set(routes))==1 else 'mixed'

def mesh_route(base,settings,app=None):
    mode=active_mode.get() or (mode_for(app) if app is not None else None)
    stages=[base] if base else []
    for option in ('use_hi3d','use_ultratex','use_supratex','use_gameasset_tex','use_paint'):
        if (settings or {}).get(option):stages.append('native' if option=='use_paint' or option=='use_hi3d' and mode=='native' else 'external')
    return combine(*stages) if stages else 'utility'

def matte_plan(state,app):
    # Automatic retains the established graph until equivalent output is verified.
    mode=active_mode.get() or mode_for(Path(app))
    native=mode=='native'
    declare(state,'native' if native else 'external','birefnet',cache=native)
    return native

def public_route(state):
    route=state.get('engine_route')
    return route if route in ('native','external','mixed','utility','verify') else None

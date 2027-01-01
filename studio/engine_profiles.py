"""Per-operation inference budgets. Never change checkpoint, duration or precision."""
from quality_presets import LEVELS

# Only expose controls consumed by the chosen worker.
PROFILES={
 'diffusion':('steps',(8,20,30),'sampling steps'),
 'photo':('steps',(16,24,36),'sampling steps'),
 'audio':('steps',(8,20,30),'audio diffusion steps'),
 'flow':('nfe_step',(16,32,48),'speech sampling steps'),
 'vox':('inference_steps',(6,10,20),'speech sampling steps'),
 'ace':('inference_steps',(6,8,16),'music sampling steps'),
 'triposr':('resolution',(128,192,256),'mesh extraction grid'),
 'gguf':('mesh_sampling_steps',(6,16,28),'mesh sampling steps'),
 'ultra':('ultratex_steps',(16,25,35),'texture sampling steps'),
}

def profile(row,action):
    adapter=row.get('adapter')
    ident=row.get('id','')
    if action in ('prompt','edit') and adapter in ('diffusers','diffusers-reference'):
        if ident in {'flux-1-schnell','z-image-turbo','hidream-i1-fast','stable-diffusion-3-5-large-turbo'}:return
        return 'photo' if ident in {'flux-1-kontext-dev','qwen-image-edit','qwen-image','flux-1-dev'} else 'diffusion'
    if action=='prompt' and adapter=='diffusers-audio':return 'audio'
    if action=='music' and ident=='ace-step-1-5':return 'ace'
    if action=='mesh':
        if adapter=='triposr':return 'triposr'
        if ident in ('pixel-trellis-gguf','pixel-trellis-blackwell','pixel-pixal-gguf'):return 'gguf'
    if action=='texture' and ident in ('pixel-ultratex-gguf','pixel-ultratex-standard'):return 'ultra'
    if action in ('tts','clone','design'):
        if adapter=='flow-tts':return 'flow'
        if adapter in ('voxcpm2-tts','voxcpm1-tts'):return 'vox'

def config(row,action,mode):
    kind=profile(row,action)
    if kind is None or mode is None:return {}
    if mode not in LEVELS:raise ValueError('Unknown quality preset.')
    key,values,_=PROFILES[kind]
    index=LEVELS.index(mode)
    settings={key:values[index]}
    if kind=='ultra':
        settings.update(ultratex_resolution=(1024,1024,2048)[index],ultratex_views=(6,6,10)[index])
    if kind=='gguf':settings['preset']=mode
    return settings

def options(row):
    result={}
    for action in row.get('actions',{}):
        kind=profile(row,action)
        if not kind:continue
        key,values,unit=PROFILES[kind]
        choices={}
        for mode in LEVELS:
            params=config(row,action,mode)
            note=f'{params[key]} {unit}'
            if kind=='ultra':note+=f" · {params['ultratex_views']} views · {params['ultratex_resolution']} px atlas"
            choices[mode]=note
        result[action]=choices
    return result


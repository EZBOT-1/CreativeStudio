"""Task contract for existing local Diffusers text-to-audio backends."""
from secrets import randbits
import math

MODELS={
    'stable-audio-open': {'name':'Stable Audio Open','min_seconds':1,'max_seconds':20,'duration_arg':'audio_end_in_s',
       'publisher':'https://huggingface.co/stabilityai/stable-audio-open-1.0',
       'terms':'Stability AI Community terms; publisher access approval required. Read the actual usage terms.'},
    'audioldm-2': {'name':'AudioLDM 2','min_seconds':1,'max_seconds':10,'duration_arg':'audio_length_in_s',
       'publisher':'https://huggingface.co/cvssp/audioldm2',
       'terms':'CC BY-NC-SA 4.0 publisher model license; non-commercial conditions apply.'},
}


def options(catalog):
    return [{**MODELS[row['id']], 'id':row['id'],
             'installed':row['installed'],'ready':row['generate_enabled'],
             'install_enabled':row['install_enabled'],'catalog_status':row['status'],
             'hardware_note':row.get('compatibility'),'memory_label':row.get('vram_requirement',{}).get('label')}
            for row in catalog.list() if row['id'] in MODELS and row.get('adapter')=='diffusers-audio']


def validate_request(ident,prompt,data):
    if not isinstance(ident,str) or ident not in MODELS:
        raise ValueError('Choose a supported local sound-effects model.')
    if not isinstance(prompt,str) or not prompt.strip() or len(prompt)>1000:
        raise ValueError('Enter an effect description of 1 to 1,000 characters.')
    if not isinstance(data,dict) or set(data)-{'duration','steps','seed','negative_prompt'}:
        raise ValueError('Choose supported sound-effect settings.')
    family=MODELS[ident]
    duration=data.get('duration',4);steps=data.get('steps',30);seed=data.get('seed')
    negative=data.get('negative_prompt','')
    if type(duration) not in (int,float) or not math.isfinite(duration) or not family['min_seconds']<=duration<=family['max_seconds']:
        raise ValueError('Duration must be within the selected model’s Studio limit.')
    if type(steps) is not int or not 10<=steps<=100:
        raise ValueError('Choose 10 to 100 inference steps.')
    if seed is not None and (type(seed) is not int or not 0<=seed<=2**32-1):
        raise ValueError('Seed must be a whole number from 0 to 4,294,967,295, or left blank.')
    if not isinstance(negative,str) or len(negative)>500:
        raise ValueError('Keep the negative prompt under 500 characters.')
    return prompt.strip(),{'duration':float(duration),'steps':steps,
       'seed':randbits(32) if seed is None else seed,'negative_prompt':negative.strip(),'sound_fx':ident}


def launch(catalog,ident,prompt,data,approved):
    if approved is not True:
        raise PermissionError('Approve local sound-effect generation first.')
    prompt,settings=validate_request(ident,prompt,data)
    return catalog.generate(ident,prompt,'Balanced',reference=None,
        settings=settings,state_override={'purpose':'sound-effects'})


def arguments(ident,prompt,settings,torch,device):
    """Specific Diffusers keyword arguments used by the installed pipelines."""
    _,data=validate_request(ident,prompt,{key:settings[key] for key in
        ('duration','steps','seed','negative_prompt') if key in settings})
    return {'prompt':prompt,'num_inference_steps':data['steps'],
            MODELS[ident]['duration_arg']:data['duration'],
            'negative_prompt':data['negative_prompt'] or None,
            'generator':torch.Generator(device=device).manual_seed(data['seed'])}


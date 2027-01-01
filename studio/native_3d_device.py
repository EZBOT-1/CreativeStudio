"""Static, shared admission for reviewed fixed native 3D profiles.

Hardware compatibility is not a speed proof. Automatic and External route
policies stay unchanged. The selected physical GPU is rechecked before worker
launch; transient free memory does not change static installed availability.
"""
from math import isfinite
import re,subprocess

PROFILES={
    'vecshape':{'title':'VecShape Native','driver':13000,'compute':7.5,'total':12,'free':10,'exact':None},
    'trellis':{'title':'TRELLIS.2 Native','driver':12080,'compute':12.0,'total':12,'free':12,'exact':12.0},
    'hi3d':{'title':'Hi3D Native','driver':13000,'compute':8.0,'total':10,'free':10,'exact':None},
    'pixal_wangp':{'title':'Pixal3D via WanGP','driver':13000,'compute':12.0,'total':15,'free':12,'exact':12.0},
}
GPU_TOKEN=re.compile(r'(?:[0-9]{1,3}|GPU-[a-fA-F0-9]{8}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{4}-[a-fA-F0-9]{12})',re.I)
FALLBACK=' Choose Automatic or External with a workflow supported by your hardware.'

def finite(value):
    return type(value) in (int,float) and isfinite(value)

def _profile(name):
    if name not in PROFILES:raise ValueError('Unknown native 3D profile.')
    return PROFILES[name]

def _driver_text(value):
    return str(value//1000)+'.'+str((value%1000)//10)

def static_selection(name,hardware,preferences):
    """Pure device admission. No model load, network, live SMI or CUDA call."""
    from gpu_distribution import selected_cards,cuda_device_token
    p=_profile(name);title=p['title']
    if not isinstance(hardware,dict) or hardware.get('scanning'):
        raise ValueError('Waiting for the hardware scan.')
    cuda=hardware.get('cuda_driver_api') or {}
    if not isinstance(cuda,dict) or not finite(cuda.get('version')) or cuda['version']<p['driver']:
        raise ValueError(title+' requires a compatible NVIDIA driver supporting CUDA '+_driver_text(p['driver'])+' or newer.'+FALLBACK)
    cards=cuda.get('devices')
    if not isinstance(cards,list) or not cards:
        raise ValueError(title+' requires a compatible selected NVIDIA GPU.'+FALLBACK)
    tokens=[];indices=[]
    for card in cards:
        if not isinstance(card,dict) or type(card.get('index')) is not int or card['index']<0:
            raise ValueError('GPU scan incomplete. Refresh hardware before using '+title+'.')
        if not all(finite(card.get(k)) and card[k]>=0 for k in ('compute_capability','vram_gb')):
            raise ValueError('GPU scan incomplete. Refresh hardware before using '+title+'.')
        if any(not finite(card.get(k,0)) or card.get(k,0)<0 for k in ('multiprocessors','clock_khz')):
            raise ValueError('GPU scan incomplete. Refresh hardware before using '+title+'.')
        try:token=cuda_device_token(card)
        except (KeyError,IndexError,TypeError,AttributeError):raise ValueError('GPU selection could not be mapped to physical devices.')
        if not isinstance(token,str) or not GPU_TOKEN.fullmatch(token):
            raise ValueError('GPU selection could not be mapped to physical devices.')
        tokens.append(token.casefold());indices.append(card['index'])
    if len(set(tokens))!=len(tokens) or len(set(indices))!=len(indices):
        raise ValueError('GPU scan contains ambiguous physical devices. Refresh hardware before using '+title+'.')
    if not isinstance(preferences,dict):raise ValueError('GPU preferences could not be read.')
    try:
        chosen=selected_cards(hardware,preferences,minimum_compute=p['compute'],minimum_vram=p['total'],exact_compute=p['exact'],tab='three')
    except (ValueError,KeyError,TypeError,IndexError,AttributeError) as err:
        raise ValueError(title+' cannot use your selected 3D GPU. Change its assignment in Settings.'+FALLBACK) from err
    requirement=('verified compute '+format(p['exact'],'.1f') if p['exact'] is not None else 'compute '+format(p['compute'],'.1f')+' or newer')
    if len(chosen)!=1:
        raise ValueError(title+' requires a single NVIDIA GPU with '+requirement+' and at least '+str(p['total'])+' GiB total VRAM.'+FALLBACK)
    card=chosen[0]
    token=cuda_device_token(card)
    return {'token':token,'device_name':str(card.get('name') or 'Selected NVIDIA GPU'),'compute_capability':card['compute_capability'],'vram_gb':card['vram_gb']}

def hardware_status(name,app,hardware=None,preferences=None):
    from app_settings import load
    from auto_device import local_hardware
    try:
        info=local_hardware() if hardware is None else hardware
        selected=static_selection(name,info,load(app) if preferences is None else preferences)
    except (OSError,ValueError,RuntimeError,TypeError,KeyError,AttributeError,subprocess.SubprocessError) as err:
        return {'compatible':False,'message':str(err) if isinstance(err,ValueError) else 'GPU compatibility could not be verified. Refresh hardware and try again.'}
    return {'compatible':True,'message':'Compatible selected NVIDIA GPU detected. Exact local files and free memory are checked before generation.',
            **{key:value for key,value in selected.items() if key!='token'}}

def live_selection(name,app):
    """Recheck actual physical identity and finite memory before worker launch."""
    from auto_device import local_hardware
    from app_settings import load
    from hardware import query_live_gpus,ram_usage
    p=_profile(name);selection=static_selection(name,local_hardware(),load(app));token=selection['token']
    try:records=query_live_gpus() or []
    except (OSError,ValueError,RuntimeError,TypeError,subprocess.SubprocessError):records=[]
    if not isinstance(records,list):records=[]
    matches=[g for g in records if isinstance(g,dict) and (token.casefold()==str(g.get('uuid') or '').casefold() or token==str(g.get('smi_index')))]
    if len(matches)!=1 or not finite(matches[0].get('free_gb')) or matches[0]['free_gb']<p['free']:
        raise ValueError(p['title']+' needs at least '+str(p['free'])+' GiB free VRAM on the selected GPU.')
    try:ram=ram_usage()
    except (OSError,ValueError,RuntimeError,TypeError):ram=None
    if not isinstance(ram,dict) or not finite(ram.get('total_gb')) or not finite(ram.get('used_gb')) or not 0<=ram['used_gb']<=ram['total_gb'] or ram['total_gb']-ram['used_gb']<16:
        raise ValueError(p['title']+' needs at least 16 GiB available system memory.')
    return token

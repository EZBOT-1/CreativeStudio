"""Validated app preferences, independent of saved prompt drafts."""
from pathlib import Path
import json,re,threading
DEFAULTS={'gpu_fan_boost':False,'run_as_administrator':False,'ram_offload':False,'download_workers':8,'ram_percent':70,'gpu_reserve_gb':1,'cleanup_backends':True,'automatic_repairs':True}
FAN_CURVE_LIMITS={'fan_hotspot_start':(45,94),'fan_hotspot_end':(46,95),
                  'fan_base_percent':(30,100),'fan_max_percent':(30,100)}
DEFAULTS.update(fan_hotspot_start=75,fan_hotspot_end=90,fan_base_percent=60,fan_max_percent=90)
DEFAULTS['chat_memory_gb']=1.0
DEFAULTS['minimize_to_tray']=False
DEFAULTS['show_live_task_panel']=False
DEFAULTS['close_behavior']='ask'
DEFAULTS['startup_to_tray']=False
DEFAULTS['auto_start_local_phone']=False
DEFAULTS['auto_start_internet_phone']=False
DEFAULTS['use_multiple_gpus']=False
DEFAULTS['gpu_device_order']=[]
DEFAULTS['gpu_tab_routes']={}
GPU_TABS={'chat':'Chat & Phone Access','code':'Coding','image':'Image Studio','three':'3D Studio',
          'assistant':'Creative Assistant','video':'Video Studio','voice':'Voice Studio','music':'Music Studio',
          'templates':'Workflows','rigging':'Rigging','post':'Media Tools'}
DEFAULTS['searxng_server']=''
DEFAULTS['workspace_experience']='unconfigured'
_lock=threading.RLock()

def load(app):
    try:
        values=json.loads((Path(app)/'app-settings.json').read_text())
        if isinstance(values,dict) and 'run_as_administrator' not in values:
            # Earlier builds requested elevation on launch if fan boost was enabled.
            values['run_as_administrator']=values.get('gpu_fan_boost') is True
        return validate(values)
    except (OSError,ValueError,TypeError):return dict(DEFAULTS)

def validate(values):
    result=dict(DEFAULTS)
    if not isinstance(values,dict):raise ValueError('Settings must be an object.')
    for key,value in values.items():
        if key not in DEFAULTS:raise ValueError('Unknown setting: '+key)
        if key=='searxng_server':
            from online_reference import searxng_url
            value=searxng_url(value.strip()) if isinstance(value,str) and value.strip() else ''
        elif key=='workspace_experience':
            if value not in ('unconfigured','simple','advanced'):raise ValueError('Choose Simple or Advanced workspace mode.')
        elif key=='close_behavior':
            if value not in ('ask','tray','minimize','quit'):raise ValueError('Choose Ask me, Minimize to notification area, Minimize to taskbar, or Quit.')
        elif key=='gpu_device_order':
            if (not isinstance(value,list) or len(value)>2 or
                    not all(isinstance(item,str) and re.fullmatch(r'(?:GPU-[0-9a-fA-F-]{36}|[0-9]+)',item) for item in value) or len(set(value))!=len(value)):
                raise ValueError('Choose up to two different detected GPUs.')
        elif key=='gpu_tab_routes':
            if not isinstance(value,dict) or any(tab not in GPU_TABS or mode not in ('auto','gpu1','gpu2','both') for tab,mode in value.items()):
                raise ValueError('Choose Auto, GPU 1, GPU 2, or Both for a supported tab.')
        elif key in {'gpu_fan_boost','run_as_administrator','ram_offload','cleanup_backends','automatic_repairs','minimize_to_tray','startup_to_tray','auto_start_local_phone','auto_start_internet_phone','use_multiple_gpus','show_live_task_panel'}:
            if not isinstance(value,bool):raise ValueError('Choose on or off for '+key)
        else:
            if isinstance(value,bool) or not isinstance(value,(float,int)):raise ValueError('Enter a number for '+key)
            limits={'download_workers':(1,8),'ram_percent':(25,80),'gpu_reserve_gb':(.5,8),'chat_memory_gb':(0,20),**FAN_CURVE_LIMITS}
            if not limits[key][0]<=value<=limits[key][1]:raise ValueError('Value outside the safe range for '+key)
            value=float(value) if key in {'gpu_reserve_gb','chat_memory_gb'} else int(value)
        result[key]=value
    if result['fan_hotspot_start']>=result['fan_hotspot_end']:
        raise ValueError('The end temperature must be higher than the start temperature.')
    if result['fan_base_percent']>result['fan_max_percent']:
        raise ValueError('Maximum fan speed must be at least the starting fan speed.')
    return result

def save(app,values):
    with _lock:
        result=validate({**load(app),**values});path=Path(app)/'app-settings.json';temp=path.with_suffix('.tmp')
        temp.write_text(json.dumps(result,indent=2));temp.replace(path);return result


ADVANCED_APPEARANCE_KEYS = frozenset('advanced--'+key for key in (
    'background','panel','card','input','button','buttonHover','buttonText',
    'text','muted','border','divider','highlight',
))


def appearance_values(values):
    import re
    if not isinstance(values, dict):
        return {}
    choices = {
        'theme': ('dark','midnight','light','oled','custom','system','lagoon','ember'),
        'style': ('glass','solid','classic'),
        'density': ('comfortable','compact'),
        'icon_style': ('original','simple','solid'),
    }
    limits = {'uiScale': (.85,1.35), 'uiRadius': (0,24), 'opacity': (62,100)}
    colors = {'accent','icon_color', *ADVANCED_APPEARANCE_KEYS, *('custom--'+key for key in ('bg','panel','raised','text','muted','line'))}
    clean = {}
    for key,value in values.items():
        if key in choices and value in choices[key]:
            clean[key]=value
        elif key in colors and isinstance(value,str) and re.fullmatch(r'#[0-9a-fA-F]{6}',value):
            clean[key]=value
        elif key in limits and type(value) in (int,float) and limits[key][0]<=value<=limits[key][1]:
            clean[key]=value
        elif key in ('gradient','motion') and type(value) is bool:
            clean[key]=value
    return clean


def appearance_profile(value):
    if not isinstance(value, dict) or not isinstance(value.get('preferences'), dict):
        return None
    name=value.get('name')
    if not isinstance(name,str) or not 0<len(name.strip())<=60:
        return None
    return {'name':name.strip(),'preferences':appearance_values(value['preferences'])}


def appearance(app, values=None):
    import os
    profile=Path(os.environ.get('LOCALAPPDATA') or app)/'CreativeStudio'
    path=profile/'appearance.json'
    if values is None:
        try:values=json.loads(path.read_text(encoding='utf-8'))
        except (OSError,ValueError):return {}
        reading=True
    else:
        reading=False
    clean=appearance_values(values)
    if isinstance(values,dict) and isinstance(values.get('profiles'),list):
        clean['profiles']=[part for value in values['profiles'][:24] if (part:=appearance_profile(value))]
    if reading:
        return clean
    with _lock:
        profile.mkdir(parents=True,exist_ok=True)
        temp=path.with_suffix('.tmp')
        temp.write_text(json.dumps(clean),encoding='utf-8')
        temp.replace(path)
    return clean


def background(app, mode=None, source=None):
    import os
    import shutil
    import tempfile

    profile=Path(os.environ.get('LOCALAPPDATA') or app)/'CreativeStudio'
    preferences=profile/'background.json'
    media=Path(app)/'generated'/'backgrounds'
    formats={'.png':'PNG','.jpg':'JPEG','.jpeg':'JPEG','.webp':'WEBP','.mp4':'video','.webm':'video'}
    modes={'default','custom','black-hole','black-hole-closeup','snowfall','blue-current'}
    with _lock:
        try:
            saved=json.loads(preferences.read_text(encoding='utf-8'))
        except (OSError,ValueError):
            saved={}
        if not isinstance(saved,dict):
            saved={}
        ext=saved.get('extension','')
        ext=ext if isinstance(ext,str) and ext in formats else ''
        active=saved.get('mode')
        active=active if isinstance(active,str) and active in modes else 'default'
        if mode is not None:
            if mode not in modes:
                raise ValueError('Choose a background from the list.')
            active=mode
        if source is not None:
            selected=Path(source)
            new_ext=selected.suffix.lower()
            kind=formats.get(new_ext)
            if not kind:
                raise ValueError('Choose a PNG, JPEG, WebP, MP4, or WebM file.')
            limit=256 if kind=='video' else 32
            if not 0<selected.stat().st_size<=limit*1024**2:
                raise ValueError(f'Choose a file that is {limit} MB or smaller.')
            if kind=='video':
                with selected.open('rb') as stream:
                    header=stream.read(12)
                if not (header[4:8]==b'ftyp' if new_ext=='.mp4' else header[:4]==b'\x1a\x45\xdf\xa3'):
                    raise ValueError('Choose a valid MP4 or WebM video.')
            else:
                from PIL import Image
                with Image.open(selected) as picture:
                    if picture.format!=kind or picture.width*picture.height>40_000_000:
                        raise ValueError('Choose a matching image format with up to 40 megapixels.')
                    picture.verify()
            media.mkdir(parents=True,exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=media,suffix='.tmp',delete=False) as stream:
                staged=Path(stream.name)
            try:
                shutil.copyfile(selected,staged)
                staged.replace(media/f'user-background{new_ext}')
            finally:
                staged.unlink(missing_ok=True)
            ext=new_ext
            active='custom'
        asset=media/f'user-background{ext}'
        available=bool(ext and asset.is_file())
        if active=='custom' and not available:
            active='default'
        if mode is not None or source is not None:
            profile.mkdir(parents=True,exist_ok=True)
            temp=preferences.with_suffix('.tmp')
            temp.write_text(json.dumps({'mode':active,'extension':ext}),encoding='utf-8')
            temp.replace(preferences)
            if source is not None:
                for previous in formats.keys()-{ext}:
                    try:
                        (media/f'user-background{previous}').unlink(missing_ok=True)
                    except OSError:
                        pass
        return {'mode':active,'url':f'generated/backgrounds/{asset.name}?v={asset.stat().st_mtime_ns}' if available else '',
                'video':available and formats[ext]=='video'}

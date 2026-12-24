"""Explicit desktop section defaults; no factory reset, credentials, storage or cleanup."""
from copy import deepcopy
from pathlib import Path
import json,os,stat,tempfile
from app_settings import ADVANCED_APPEARANCE_KEYS

PREFERENCES={
    'general':('close_behavior','minimize_to_tray','startup_to_tray','run_as_administrator','show_live_task_panel'),
    'performance':('gpu_fan_boost','ram_offload','ram_percent','gpu_reserve_gb','fan_hotspot_start',
                   'fan_hotspot_end','fan_base_percent','fan_max_percent','use_multiple_gpus',
                   'gpu_device_order','gpu_tab_routes'),
    'models':('download_workers',),
    'chat':('chat_memory_gb',),
    'connections':('searxng_server','auto_start_local_phone','auto_start_internet_phone'),
}
SECTIONS=frozenset((*PREFERENCES,'appearance','troubleshooting'))
# Matches appearance_editor.js before any user-selected look.
LOOK={'theme':'dark','style':'glass','density':'comfortable','accent':'#9b87ff','uiScale':1,
      'uiRadius':14,'opacity':82,'gradient':True,'motion':False,
      'icon_style':'original','icon_color':'#9b87ff'}
LOOK_KEYS=frozenset((*LOOK, *ADVANCED_APPEARANCE_KEYS, *('custom--'+key for key in ('bg','panel','raised','text','muted','line'))))
CLIENT={'general':{'studioCompletionChime':False,'studioCompletionNotification':False},
        'models':{'studio-hi3d-default':False}}
NOTICE={
    'general':'Window and notification defaults only. Windows sign-in launch registration is a separate system preference. Restart Creative Studio to apply startup and permission changes.',
    'appearance':'Restores the active look and theme wallpaper. Saved looks and background files stay.',
    'performance':'Restores RAM, GPU routing and fan preferences. No engine was restarted; restart it manually if needed.',
    'models':'Restores download concurrency and the Hi3D default. Models, locations, pending downloads and maintenance approvals stay.',
    'chat':'Restores the memory budget. Conversations, projects and saved memory are not erased.',
    'connections':'Clears the default SearXNG search server and turns off phone connection auto-start. Saved credentials and any current phone connection stay.',
    'troubleshooting':'Resets only the visible troubleshooting panel. No repairs run and no logs are cleared.',
}
LIMIT=2*1024*1024

def _safe(path):
    for part in (path,*path.parents):
        try:info=part.lstat()
        except FileNotFoundError:continue
        if stat.S_ISLNK(info.st_mode) or getattr(info,'st_file_attributes',0)&getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',0):
            raise ValueError('Reset is unavailable for redirected preference storage.')

def _read(path):
    _safe(path)
    try:
        with path.open('rb') as f:raw=f.read(LIMIT+1)
    except FileNotFoundError:return None,{}
    if not 0<len(raw)<=LIMIT:raise ValueError('This preference file could not be safely read. Nothing was reset.')
    try:value=json.loads(raw.decode('utf-8-sig'))
    except (ValueError,UnicodeError):raise ValueError('This preference file could not be safely read. Nothing was reset.') from None
    if not isinstance(value,dict):raise ValueError('This preference file could not be safely read. Nothing was reset.')
    return raw,value

def _stage(path,data):
    _safe(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    _safe(path)
    with tempfile.NamedTemporaryFile(prefix='.section-settings-',suffix='.tmp',dir=path.parent,delete=False) as f:
        tmp=Path(f.name)
        try:f.write(data);f.flush();os.fsync(f.fileno())
        except BaseException:
            f.close()
            tmp.unlink(missing_ok=True)
            raise
    return tmp

def _same(current,prior):
    return current is prior if current is None or prior is None else current==prior

def _commit(plans):
    pending=[]
    completed=[]
    try:
        for path,prior,values in plans:
            data=json.dumps(values,ensure_ascii=False,indent=2).encode('utf8')+b'\n'
            temp=_stage(path,data)
            pending.append((path,prior,data,temp))
        for path,prior,data,temp in pending:
            if not _same(_read(path)[0],prior):
                raise ValueError('This section changed while you were editing it. Reload Settings and try again.')
            os.replace(temp,path)
            completed.append((path,prior,data))
    except BaseException:
        for path,prior,data in reversed(completed):
            if not _same(_read(path)[0],data):continue
            if prior is None:path.unlink()
            else:
                restored=_stage(path,prior)
                try:os.replace(restored,path)
                finally:restored.unlink(missing_ok=True)
        raise
    finally:
        for _,_,_,temp in pending:temp.unlink(missing_ok=True)

def reset_section(app,section,approved=False):
    import app_settings as prefs
    if not isinstance(section,str) or section not in SECTIONS:raise ValueError('Choose a Settings section to reset.')
    if type(approved) is not bool:raise ValueError('Confirm the reset for this Settings section.')
    keys=PREFERENCES.get(section,())
    values={key:deepcopy(prefs.DEFAULTS[key]) for key in keys}
    reply={'section':section,'scope':'view' if section=='troubleshooting' else 'preferences',
           'applied':approved,'changed':[],'values':values,'client_defaults':dict(CLIENT.get(section,{})),
           'restart_required':False,'notice':NOTICE[section]}
    if section=='appearance':
        reply['appearance']=dict(LOOK);reply['background']={'mode':'default'}
    if not approved or section=='troubleshooting':return reply
    app=Path(app).absolute()
    with prefs._lock:
        plans=[]
        if keys:
            path=app/'app-settings.json';raw,existing=_read(path)
            current=dict(existing)
            if 'run_as_administrator' not in existing and existing.get('gpu_fan_boost') is True:
                # Preserve the effective legacy admin preference when the fan toggle resets.
                current['run_as_administrator']=True
            changed=[key for key in keys if current.get(key,prefs.DEFAULTS[key])!=values[key]]
            if changed:
                current.update(values)
                plans.append((path,raw,current))
                reply['changed']=changed
                reply['restart_required']=('run_as_administrator' in changed or any(key in changed for key in
                                          ('ram_offload','ram_percent','gpu_reserve_gb','use_multiple_gpus','gpu_device_order','gpu_tab_routes')))
        elif section=='appearance':
            profile=Path(os.environ.get('LOCALAPPDATA') or app).absolute()/'CreativeStudio'
            path=profile/'appearance.json';raw,old=_read(path)
            current={key:value for key,value in old.items() if key not in LOOK_KEYS}
            active={key:value for key,value in old.items() if key in LOOK_KEYS}
            if active and (any(key not in LOOK for key in active)
                           or any(value!=LOOK[key] for key,value in active.items() if key in LOOK)):
                current.update(LOOK);plans.append((path,raw,current));reply['changed'].append('appearance')
            path=profile/'background.json';raw,old=_read(path)
            if old.get('mode','default')!='default':
                plans.append((path,raw,{**old,'mode':'default'}));reply['changed'].append('background')
        _commit(plans)
    return reply

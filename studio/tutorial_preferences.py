"""Per-Windows-user desktop tutorial decisions only; no app data or client config."""
from pathlib import Path
import json, os, stat, tempfile, threading

ROUTES=frozenset("""
home image voice music templates editor media assistant game-creation character three
model-edit rigging view printing chat code workflow-editor custom-workflows training
marketplace models repositories tasks mcp settings image-edit multiview flat-cutout layered-relief world
video-director video-timeline audio-sound-effects audio-transcription audio-restoration audio-edit workflow-templates workflow-canvas training-models training-plan training-run training-language training-media training-export
""".split())
_PROFILE_MARKERS=('appearance.json','background.json')
_LOCK=threading.RLock()
_ACTIONS=frozenset(('status','accept_home','dismiss_home','dismiss_all','complete_route','dismiss_route','reset'))
_ROUTE_ACTIONS=frozenset(('complete_route','dismiss_route'))

def _safe(path, *, folder=False):
    try: info=path.lstat()
    except FileNotFoundError:return None
    if getattr(info,'st_file_attributes',0) & getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',0x400):
        raise ValueError('Could not access local tutorial preferences safely.')
    if not (stat.S_ISDIR(info.st_mode) if folder else stat.S_ISREG(info.st_mode)):
        raise ValueError('Could not access local tutorial preferences safely.')
    return info

def _default(migration):
    return {'home':'pending' if migration=='new' else 'dismissed','disabled':migration=='existing',
            'routes':{},'migration':migration}

def _read(path):
    info=_safe(path)
    if info is None:return None
    if info.st_size>16*1024:raise ValueError('Could not read local tutorial preferences.')
    with path.open('rb') as file:raw=file.read(16*1024+1)
    if len(raw)>16*1024:raise ValueError('Could not read local tutorial preferences.')
    state=json.loads(raw)
    if not isinstance(state,dict) or type(state.get('schema')) is not int or state['schema']!=1:
        raise ValueError('Could not read local tutorial preferences.')
    home,disabled,routes,migration=(state.get(k) for k in ('home','disabled','routes','migration'))
    if (home not in ('pending','accepted','dismissed') or type(disabled) is not bool
            or migration not in ('new','existing') or not isinstance(routes,dict)
            or any(k not in ROUTES or v not in ('completed','dismissed') for k,v in routes.items())):
        raise ValueError('Could not read local tutorial preferences.')
    return {'home':home,'disabled':disabled,'routes':routes,'migration':migration}

def _save(path,state):
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(prefix='.tutorial-',suffix='.tmp',dir=path.parent,delete=False) as file:
            tmp=Path(file.name)
            file.write((json.dumps({'schema':1,**state},sort_keys=True,separators=(',',':'))+'\n').encode('utf8'))
            file.flush();os.fsync(file.fileno())
        _safe(path)
        os.replace(tmp,path)
    finally:
        if tmp is not None:tmp.unlink(missing_ok=True)

def preferences(action='status', route=None, approved=False):
    if not isinstance(action,str) or action not in _ACTIONS or type(approved) is not bool:
        raise ValueError('Unknown tutorial preference action.')
    if action in _ROUTE_ACTIONS:
        if not isinstance(route,str) or route not in ROUTES:
            raise ValueError('Unknown Creative Studio tutorial.')
    elif route is not None:
        raise ValueError('This tutorial action does not accept a route.')
    if action=='reset' and approved is not True:
        raise ValueError('Confirm resetting tutorial preferences.')
    local=Path(os.environ.get('LOCALAPPDATA') or Path.home()/'AppData'/'Local').absolute()
    profile=local/'CreativeStudio'
    path=profile/'desktop-tutorials.json'
    with _LOCK:
        _safe(local,folder=True)
        _safe(profile,folder=True)
        try:old=_read(path)
        except (ValueError,UnicodeError):
            if action!='reset':raise
            _safe(path)   # Never overwrite a symlink/reparse point.
            old=None
        if old is None:
            existing=any(_safe(profile/name) for name in _PROFILE_MARKERS)
            state=_default('existing' if existing else 'new')
        else:
            state={**old,'routes':dict(old['routes'])}
        if action=='reset':state=_default('new')
        elif action=='accept_home' and state['home']=='pending' and not state['disabled']:
            state['home']='accepted'
        elif action=='dismiss_home' and state['home']=='pending':
            state['home']='dismissed'
        elif action=='dismiss_all':
            state['disabled']=True
            if state['home']=='pending':state['home']='dismissed'
        elif action in _ROUTE_ACTIONS and not state['disabled']:
            target='completed' if action=='complete_route' else 'dismissed'
            if target=='dismissed' or route not in state['routes']:state['routes'][route]=target
        if old!=state:
            profile.mkdir(parents=True,exist_ok=True)
            _safe(profile,folder=True)
            _save(path,state)
        return state


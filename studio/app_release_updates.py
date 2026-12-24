"""Check the official public CreativeStudio release feed without installing anything."""
from configparser import ConfigParser, Error as ConfigError
from pathlib import Path
from urllib.parse import quote
import copy, json, re, threading, time, webbrowser
import requests

REPO='EZBOT-1/CreativeStudio'
API=f'https://api.github.com/repos/{REPO}/releases?per_page=30'
BASE=f'https://github.com/{REPO}/releases'
MAX_RESPONSE=2*1024*1024
VERSION=re.compile(r'v?([0-9]{1,6})\.([0-9]{1,6})\.([0-9]{1,6})(?:\.([0-9]{1,6}))?\Z',re.I)
INSTALLER=re.compile(r'Creative[ ._-]*Studio[ ._-]*Setup[ ._-]+([0-9]+(?:\.[0-9]+){2,3})\.exe\Z',re.I)
DIGEST=re.compile(r'sha256:([0-9a-f]{64})\Z',re.I)
_lock=threading.Lock()
_cache={}

def version_key(value):
    if not isinstance(value,str):return None
    m=VERSION.fullmatch(value)
    return tuple(int(x or '0') for x in m.groups()) if m else None

def installed_version(app):
    try:
        with (Path(app)/'studio-version.ini').open('rb') as f:raw=f.read(513)
        if len(raw)>512:return None
        cfg=ConfigParser(interpolation=None)
        try:cfg.read_string(raw.decode('utf-8-sig'))
        except UnicodeError:cfg.read_string(raw.decode('utf-16'))
        v=cfg.get('Creative Studio','Version',fallback='').strip()
        return v if version_key(v) and not v.lower().startswith('v') else None
    except (OSError,ValueError,ConfigError):return None

def choose_release(releases,current):
    current_key=version_key(current)
    if current_key is None or not isinstance(releases,list):raise ValueError('Invalid release metadata.')
    choices=[]
    for row in releases:
        if not isinstance(row,dict) or row.get('draft') is not False or row.get('prerelease') not in (True,False):continue
        tag=row.get('tag_name'); key=version_key(tag)
        if not key or not isinstance(row.get('assets'),list):continue
        # Pre-1.0 is the beta channel; stable installations do not opt into previews.
        if current_key[0]>=1 and row['prerelease']:continue
        page=BASE+'/tag/'+quote(tag,safe='')
        if row.get('html_url')!=page:continue
        matching=[]
        for asset in row['assets']:
            if not isinstance(asset,dict):continue
            name=asset.get('name');m=INSTALLER.fullmatch(name) if isinstance(name,str) else None
            size=asset.get('size');digest=asset.get('digest')
            if not m or version_key(m.group(1))!=key or asset.get('state')!='uploaded':continue
            if isinstance(size,bool) or not isinstance(size,int) or not 1<=size<=8*1024**3:continue
            url=BASE+'/download/'+quote(tag,safe='')+'/'+quote(name,safe='')
            if asset.get('browser_download_url')!=url:continue
            if digest is not None and (not isinstance(digest,str) or not DIGEST.fullmatch(digest)):continue
            matching.append(dict(asset_name=name,bytes=size,sha256=digest.split(':',1)[1].lower() if digest else None))
        if len(matching)!=1:continue
        version=tag.lstrip('vV')
        choices.append((key,dict(kind='app',key='CreativeStudio '+version,revision=tag,version=version,release_url=page,
                                prerelease=row['prerelease'],**matching[0])))
    if not choices:return dict(status='no_release',current=current,release=None)
    _,latest=max(choices,key=lambda item:item[0])
    return dict(status='available' if version_key(latest['version'])>current_key else 'current',current=current,
                latest=latest['version'],release=latest if version_key(latest['version'])>current_key else None)

def fetch_releases():
    with requests.get(API,headers={'Accept':'application/vnd.github+json','User-Agent':'CreativeStudio-UpdateChecker','X-GitHub-Api-Version':'2022-11-28'},timeout=(4,8),stream=True,allow_redirects=False,auth=lambda request:request) as r:
        if r.status_code!=200:raise ValueError('GitHub update feed unavailable.')
        buf=bytearray()
        for chunk in r.iter_content(65536):
            buf.extend(chunk)
            if len(buf)>MAX_RESPONSE:raise ValueError('Release feed too large.')
        return json.loads(buf)

def check(app,force=False,fetch=fetch_releases,now=time.monotonic):
    current=installed_version(app)
    if current is None:return dict(status='unknown_version',current=None,release=None)
    with _lock:
        t=now();prev=_cache.get(current)
        if prev and t-prev[0]<(60 if force is True else (4*3600 if prev[1]['status']!='offline' else 60)):
            return copy.deepcopy(prev[1])
        try:
            result=choose_release(fetch(),current)
        except (requests.RequestException,OSError,ValueError,TypeError):
            result=dict(status='offline',current=current,release=prev[1].get('release') if prev else None)
        _cache[current]=(t,result)
        return copy.deepcopy(result)

def open_release(app,tag,opener=webbrowser.open):
    # A JS request cannot open arbitrary external links or execute an installer.
    current=installed_version(app)
    with _lock:
        stored=_cache.get(current)
        release=stored[1].get('release') if stored else None
        if not release or release['revision']!=tag:raise ValueError('Check for updates again.')
        url=release['release_url']
    if not opener(url):raise RuntimeError('Could not open GitHub in the default browser.')
    return 'Opened the official release page.'

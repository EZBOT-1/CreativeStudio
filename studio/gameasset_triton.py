"""Pinned opt-in GameAsset Triton supplement. Never modifies the shared Python."""
import hashlib
import json
import os
import shutil
import stat
import subprocess
import tempfile
import zipfile
from pathlib import Path
from functools import lru_cache
import requests
from job_control import Cancelled, run

RUNTIME_ID='py31314-torch2141-triton380p29'
PY_VERSION='3.13.14'
TORCH_VERSION='2.14.1+cu130'
TRITON_VERSION='3.8.0'
WHEEL_VERSION='3.8.0.post29'
SOURCES=(
    dict(name='triton_windows-3.8.0.post29-cp313-cp313-win_amd64.whl',
         url='https://files.pythonhosted.org/packages/0d/8c/c06f27ecbd3566d3141eba6044bf29d8618e01740e49af27169dff217a0a/triton_windows-3.8.0.post29-cp313-cp313-win_amd64.whl',
         size=52810237,sha256='afb9bdbfae16fd9ac1450d2250f25c2ef0511384bf5354eb32e23e706978bf1e',license='MIT',publisher='https://pypi.org/project/triton-windows/3.8.0.post29/'),
    dict(name='python.3.13.14.nupkg',
         url='https://api.nuget.org/v3-flatcontainer/python/3.13.14/python.3.13.14.nupkg',
         size=14345376,sha256='9ac15cfa6cab1115c83d48f2af55c554efa4d1bb044bbc4ab1c9d17ad426e16c',license='PSF-2.0',publisher='https://www.nuget.org/packages/python/3.13.14'))
MAX_UNPACKED=1000*1024**2
PUBLISHER_NOTE='Pinned Triton 3.8.0.post29 wheel and official CPython 3.13.14 development files. PyPI wheel has no build attestation; its exact published SHA-256 is pinned. CPython package is repository signed. The isolated runtime reuses the existing ComfyUI packages; it never installs into shared Python or changes model files.'
def shared(app):
    return Path(app).parent/'ComfyUI_windows_portable/python_embeded'

def runtime_root(app):
    return Path(app).parent/'Runtimes/gameasset-triton'

def overlay(app):
    return runtime_root(app)/RUNTIME_ID/'python_embeded'

def cache(app):
    return runtime_root(app)/'verified-packages'

def _safe(root, rel):
    root=Path(root).absolute()
    target=root.joinpath(rel)
    if root.resolve()!=root or '..' in Path(rel).parts or target.resolve()!=target or not target.is_relative_to(root):
        raise ValueError('A GameAsset runtime path is redirected.')
    return target

def _stamp(path):
    try:
        value=path.stat()
        if not path.is_file():return None
        return [value.st_size,value.st_mtime_ns]
    except OSError:return None

def _base_stamp(base):
    metadata=base/'Lib/site-packages'/('torch-'+TORCH_VERSION+'.dist-info')/'METADATA'
    return {str(p.relative_to(base)).replace('\\','/'):_stamp(p) for p in [base/'python.exe',base/'python313.dll',base/'python313.zip',base/'python313._pth',metadata]}

@lru_cache(maxsize=8)
def _base_probe(exe, stamp):
    probe='import sys,struct,importlib.metadata,json; print(json.dumps([sys.platform,sys.version.split()[0],struct.calcsize("P")*8,importlib.metadata.version("torch")]))'
    try:
        out=subprocess.run([exe,'-I','-B','-c',probe],capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=12,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if out.returncode!=0:return None
        return json.loads(out.stdout.strip().splitlines()[-1])
    except (OSError,ValueError,IndexError,subprocess.TimeoutExpired):return None

def compatible(app):
    base=shared(app)
    stamp=_base_stamp(base)
    if not all(stamp.values()):return False
    return _base_probe(str(base/'python.exe'),json.dumps(stamp,sort_keys=True))==['win32',PY_VERSION,64,TORCH_VERSION]

def _manifest(app):
    folder=overlay(app)
    try:
        marker=json.loads((folder/'creative-studio-triton.json').read_text(encoding='utf8'))
        if marker.get('id')!=RUNTIME_ID or marker.get('base')!=_base_stamp(shared(app)) or marker.get('packages')!={i['name']:i['sha256'] for i in SOURCES}:return None
        stamps=marker['files']
        if not isinstance(stamps,dict) or not {'python.exe','python313.dll','python313._pth','include/Python.h','libs/python313.lib'}.issubset(stamps):return None
        if not any(p.startswith('Lib/site-packages/triton/') for p in stamps):return None
        # Every extracted entry and the interpreter are covered by the validated
        # install manifest. A changed or missing entry requires explicit repair.
        if any(not isinstance(s,list) or len(s)!=2 or _stamp(_safe(folder,p))!=s for p,s in stamps.items()):return None
        return marker
    except (OSError,ValueError,KeyError,TypeError):return None

def runtime_executable(app):
    return overlay(app)/'python.exe' if compatible(app) and _manifest(app) else None

def active(app):
    """Verify port 8188 belongs to the validated overlay; never restart it."""
    expected=runtime_executable(app)
    if not expected:return False
    try:
        import psutil
        for connection in psutil.net_connections(kind='tcp'):
            if connection.status!=psutil.CONN_LISTEN or connection.laddr.port!=8188 or not connection.pid:continue
            try:
                if Path(psutil.Process(connection.pid).exe()).resolve()==expected.resolve():return True
            except (psutil.Error,OSError):pass
    except Exception:pass # process ownership could not be established; fail closed
    return False

def status(app):
    supported=compatible(app);installed=bool(supported and _manifest(app))
    root=runtime_root(app)
    collision=root.exists() and root.resolve()!=root.absolute()
    existing=overlay(app).parent.exists()
    available_bytes=0
    for item in SOURCES:
        p=cache(app)/item['name']
        try:
            if p.is_file() and p.stat().st_size==item['size']:available_bytes+=item['size']
        except OSError:pass
    missing=0 if installed else sum(x['size'] for x in SOURCES)
    message=('Verified isolated Triton runtime installed; restart only an idle CreativeStudio-managed ComfyUI to activate it.' if installed else
             'Missing verified Triton runtime. Review and install the isolated dependency.' if supported else
             'Automatic Triton setup supports Windows x64 embedded Python 3.13.14 and PyTorch 2.14.1+cu130 only. No incompatible packages will be installed.')
    if collision:message='The GameAsset runtime folder is redirected. No files will be written.'
    if supported and existing and not installed:message='The managed Triton runtime needs repair. Previous managed runtime files will be preserved in a backup.'
    return dict(compatible=supported,installed=installed,requires_install=supported and not installed,approvable=supported and not collision,
                download_bytes=missing,package_bytes=sum(x['size'] for x in SOURCES),cached_bytes=available_bytes,repair=existing and not installed,
                packages=[dict(x) for x in SOURCES],notice=PUBLISHER_NOTE,message=message)

def _hash(path):
    result=hashlib.sha256()
    with path.open('rb') as source:
        for chunk in iter(lambda:source.read(1024*1024),b''):result.update(chunk)
    return result.hexdigest()

def _download(item,parent,event,state,done,total):
    destination=_safe(parent,item['name'])
    if destination.exists() and destination.is_file() and destination.stat().st_size==item['size'] and _hash(destination)==item['sha256']:
        return destination
    if destination.exists():raise ValueError('Existing dependency cache differs from its pinned checksum; it was preserved.')
    fd,tmp=tempfile.mkstemp(prefix='triton-download-',dir=parent)
    temp=Path(tmp);count=0;digest=hashlib.sha256()
    try:
        with os.fdopen(fd,'wb') as out,requests.get(item['url'],stream=True,allow_redirects=False,timeout=(15,45),headers={'Accept-Encoding':'identity'}) as response:
            if response.status_code!=200:raise ValueError('Pinned dependency download did not return HTTP 200.')
            for chunk in response.iter_content(1024*1024):
                if event.is_set():raise Cancelled()
                if not chunk:continue
                count+=len(chunk)
                if count>item['size']:raise ValueError('Pinned dependency exceeded its reviewed size.')
                digest.update(chunk);out.write(chunk)
                state.update(stage='Download Triton dependencies',message=f'GameAsset dependencies: {(done+count)/1e6:.1f} / {total/1e6:.1f} MB',
                             downloaded_bytes=done+count,total_download_bytes=total,percent=round((done+count)*100/total,1))
        if count!=item['size'] or digest.hexdigest()!=item['sha256']:raise ValueError('Pinned dependency checksum or size changed.')
        if destination.exists():raise ValueError('Dependency cache appeared during download; preserved.')
        temp.rename(destination)
        return destination
    finally:temp.unlink(missing_ok=True)

def _extract(src,dest,event,select):
    total=0;seen=set()
    with zipfile.ZipFile(src) as archive:
        for entry in archive.infolist():
            if event.is_set():raise Cancelled()
            rel=select(entry.filename)
            if rel is None or entry.is_dir():continue
            if not rel or rel.startswith(('/', '\\')) or '\\' in rel or ':' in rel or '..' in Path(rel).parts or stat.S_ISLNK(entry.external_attr>>16):
                raise ValueError('Invalid dependency archive entry.')
            key=rel.casefold()
            if key in seen:raise ValueError('Dependency archive contains a duplicate entry.')
            seen.add(key);total+=entry.file_size
            if total>MAX_UNPACKED:raise ValueError('Dependency archive exceeds extraction bound.')
            path=_safe(dest,rel);path.parent.mkdir(parents=True,exist_ok=True)
            with archive.open(entry) as source,path.open('xb') as out:
                while True:
                    if event.is_set():raise Cancelled()
                    block=source.read(1024*1024)
                    if not block:break
                    out.write(block)

def _wheel_entry(name):
    if name.startswith('triton/') or name.startswith('triton_windows-'+WHEEL_VERSION+'.dist-info/'):
        return 'Lib/site-packages/'+name
    raise ValueError('Unexpected Triton wheel entry: '+name)

def _python_entry(name):
    if name.startswith(('tools/include/','tools/libs/')):return name[len('tools/'):]
    return None

def install(app,state,event):
    info=status(app)
    if info['installed']:return
    if not info['approvable']:raise ValueError(info['message'])
    base=shared(app);root=runtime_root(app);root.mkdir(parents=True,exist_ok=True)
    if shutil.disk_usage(root).free<MAX_UNPACKED+sum(x['size'] for x in SOURCES):raise ValueError('Not enough free storage for the isolated Triton runtime (reserve 1.1 GB).')
    packages=_safe(root,'verified-packages');packages.mkdir(exist_ok=True)
    downloads=[];done=0;total=sum(x['size'] for x in SOURCES)
    for item in SOURCES:
        downloads.append(_download(item,packages,event,state,done,total));done+=item['size']
    state.update(stage='Prepare isolated runtime',message='Verifying and preparing Triton; shared Python remains unchanged.')
    with tempfile.TemporaryDirectory(prefix='build-gameasset-',dir=root) as temporary:
        container=Path(temporary)/RUNTIME_ID
        stage=container/'python_embeded';stage.mkdir(parents=True)
        for original in base.iterdir():
            if event.is_set():raise Cancelled()
            if original.is_file() and (original.suffix.lower() in {'.exe','.dll','.pyd','.zip'} or original.name in {'LICENSE.txt','python.cat'}):
                if original.resolve()!=original:raise ValueError('The shared Python executable is redirected.')
                shutil.copy2(original,stage/original.name)
        (stage/'python313._pth').write_text('\n'.join([str(base.parent/'ComfyUI'),'python313.zip','.','Lib/site-packages',str(base/'Lib/site-packages'),'import site','']),encoding='utf8')
        _extract(downloads[0],stage,event,_wheel_entry)
        _extract(downloads[1],stage,event,_python_entry)
        for needed in ('include/Python.h','libs/python313.lib'):
            if not (stage/needed).is_file():raise ValueError('Pinned CPython archive did not supply '+needed)
        # This probe intentionally does not launch GPU generation or an engine.
        probe='import sys,importlib.metadata as m,torch,triton,json; print(json.dumps([sys.version.split()[0],torch.__version__,m.version("triton-windows"),triton.__version__]))'
        env={**os.environ,'CUDA_VISIBLE_DEVICES':'','PYTHONNOUSERSITE':'1'}
        result=run([stage/'python.exe','-I','-B','-c',probe],event,timeout=120,env=env)
        try:versions=json.loads(result.stdout.strip().splitlines()[-1])
        except (ValueError,IndexError):versions=None
        if result.returncode or versions!=[PY_VERSION,TORCH_VERSION,WHEEL_VERSION,TRITON_VERSION]:
            raise RuntimeError('Isolated Triton import probe failed: '+(result.stderr or result.stdout)[-1500:])
        records={p.relative_to(stage).as_posix():_stamp(p) for p in stage.rglob('*') if p.is_file()}
        marker={'id':RUNTIME_ID,'base':_base_stamp(base),'files':records,'packages':{i['name']:i['sha256'] for i in SOURCES}}
        (stage/'creative-studio-triton.json').write_text(json.dumps(marker),encoding='utf8')
        published=_safe(root,RUNTIME_ID)
        # The old isolated runtime is kept intact, and only renamed when not
        # serving the local port (the status of an invalid runtime is not known).
        if published.exists():
            try:
                import psutil
                candidate=published/'python_embeded/python.exe'
                if any(Path(p.info['exe']).resolve()==candidate.resolve() for p in psutil.process_iter(['exe']) if p.info.get('exe')):
                    raise ValueError('Close the previous isolated runtime before repair.')
            except Exception as error:raise ValueError('Could not confirm the prior runtime is idle; it was preserved.') from error
            import uuid
            published.rename(_safe(root,RUNTIME_ID+'-previous-'+uuid.uuid4().hex[:8]))
        container.rename(published)
    if not runtime_executable(app):raise RuntimeError('Published isolated Triton runtime did not verify.')
    state.update(stage='Runtime verified',message='Triton import verified. Actual GPU texturing must be tested separately.')


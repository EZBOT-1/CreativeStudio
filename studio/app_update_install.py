"""User-initiated CreativeStudio updates: pinned public asset download and ordinary Windows installer handoff."""
from pathlib import Path
from urllib.parse import quote,urlsplit,urljoin
import base64,hashlib,os,re,shutil,stat,subprocess,sys,struct,threading,time,json,uuid
import requests
from app_release_updates import BASE,check,choose_release,fetch_releases,installed_version,version_key,INSTALLER
HOSTS={'github.com','release-assets.githubusercontent.com','objects.githubusercontent.com','github-releases.githubusercontent.com'}

def safe_file(p, directory=False):
    st=p.stat(follow_symlinks=False)
    return not p.is_symlink() and not getattr(st,'st_file_attributes',0)&getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',0x400) and (p.is_dir() if directory else p.is_file())

def exact_release(row,current):
    tag=row.get('revision');name=row.get('asset_name');digest=row.get('sha256');size=row.get('bytes');m=INSTALLER.fullmatch(name) if isinstance(name,str) else None
    if not version_key(current) or not version_key(tag) or version_key(tag)<=version_key(current) or row.get('version')!=tag.lstrip('vV') or not m or version_key(m.group(1))!=version_key(tag) or not isinstance(digest,str) or not re.fullmatch(r'[a-f0-9]{64}',digest) or type(size) is not int or not 0<size<=8*1024**3:
        raise ValueError('A newer installer with an official SHA-256 is required. Open GitHub to review the release.')
    return BASE+'/download/'+quote(tag,safe='')+'/'+quote(name,safe='')

def cache_dir(app,row):
    root=Path(app).resolve().parent;cache=root/'installer-cache';cache.mkdir(exist_ok=True)
    if not safe_file(cache,True) or cache.resolve().parent!=root:raise ValueError('The installer cache is not a safe local folder.')
    dest=cache/('app-update-'+row['version']+'-'+row['sha256'][:12]);dest.mkdir(exist_ok=True)
    if not safe_file(dest,True) or dest.resolve().parent!=cache.resolve():raise ValueError('The update cache is not a safe local folder.')
    return dest

def verify_file(path,row):
    if not safe_file(path) or path.stat().st_size!=row['bytes']:raise ValueError('Installer size does not match GitHub metadata.')
    before=_signature(path.stat(follow_symlinks=False))
    with path.open('rb') as f:
        if _signature(os.fstat(f.fileno()))!=before:raise ValueError('The cached installer changed before verification.')
        header=f.read(64)
        if len(header)!=64 or header[:2]!=b'MZ':raise ValueError('The downloaded file is not a Windows executable.')
        pe=struct.unpack_from('<I',header,60)[0]
        if not 64<=pe<=min(row['bytes']-24,16*1024*1024):raise ValueError('The downloaded Windows executable header is invalid.')
        f.seek(pe)
        if f.read(4)!=b'PE\x00\x00':raise ValueError('The downloaded file has no valid Windows PE header.')
        f.seek(0);actual=hashlib.file_digest(f,'sha256').hexdigest()
        if _signature(os.fstat(f.fileno()))!=before:raise ValueError('The cached installer changed during verification.')
    if not safe_file(path) or _signature(path.stat(follow_symlinks=False))!=before:raise ValueError('The cached installer changed during verification.')
    if actual!=row['sha256']:raise ValueError('Installer SHA-256 verification failed. No installer was launched.')

def open_asset(client,url,offset=0):
    headers={'Accept-Encoding':'identity','User-Agent':'CreativeStudio-UpdateChecker'}
    if offset:headers['Range']=f'bytes={offset}-'
    for _ in range(5):
        parsed=urlsplit(url)
        if parsed.scheme!='https' or parsed.hostname not in HOSTS or parsed.username or parsed.password or parsed.port not in (None,443) or parsed.fragment:raise ValueError('Unexpected installer download destination.')
        reply=client.get(url,stream=True,timeout=(10,30),allow_redirects=False,headers=headers,auth=lambda r:r)
        if reply.status_code in (301,302,303,307,308):
            target=reply.headers.get('Location');reply.close()
            if not target:raise ValueError('GitHub supplied an invalid download redirect.')
            url=urljoin(url,target);continue
        if reply.status_code==200 or offset and reply.status_code in (206,416):return reply
        reply.close();raise ValueError('GitHub installer download was not available.')
    raise ValueError('Too many installer download redirects.')


def _cache_stat(path,folder):
    if path.parent.resolve()!=folder.resolve() or not safe_file(path):raise ValueError('The cached update is not a safe local file.')
    s=path.stat(follow_symlinks=False)
    if s.st_nlink!=1:raise ValueError('The cached update is linked to another file. Review the installer cache.')
    return (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)


def _signature(s):return (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)


def _present(path):
    # Unlike Path.exists, lstat detects a broken symlink/reparse path.
    try:path.lstat();return True
    except FileNotFoundError:return False


def _quarantine(path,folder):
    _cache_stat(path,folder)
    target=folder/(path.name+'.invalid-'+uuid.uuid4().hex)
    if _present(target):raise ValueError('The installer quarantine destination already exists.')
    path.rename(target)


def _check_response(response,offset,total):
    # A resumed request must return exactly the remaining range of the pinned
    # public release. A server ignoring Range is safe only as a fresh full body.
    if response.status_code==206:
        content_range=response.headers.get('Content-Range','')
        if not offset or content_range!=f'bytes {offset}-{total-1}/{total}':raise ValueError('GitHub returned an invalid installer resume range. Check for updates again.')
        start=offset
    elif response.status_code==200:
        if response.headers.get('Content-Range'):raise ValueError('GitHub supplied an unexpected partial response.')
        start=0
    else:raise ValueError('GitHub installer download was not available.')
    encoding=response.headers.get('Content-Encoding','identity').strip().lower()
    if encoding not in ('','identity'):raise ValueError('Unexpected installer download content encoding.')
    length=response.headers.get('Content-Length')
    if length is not None and (not length.isdecimal() or int(length)!=total-start):raise ValueError('GitHub installer length changed; check for updates again.')
    return start


def download(app,row,current,progress,cancel,session_factory=requests.Session):
    url=exact_release(row,current);folder=cache_dir(app,row);final=folder/row['asset_name'];part=folder/'installer.part'
    if cancel.is_set():raise InterruptedError('Update download canceled.')
    # Corrupt final cache entries previously prevented every retry. Preserve
    # the invalid updater-owned file under a non-executable quarantine name.
    if _present(final):
        _cache_stat(final,folder)
        try:verify_file(final,row)
        except ValueError:_quarantine(final,folder)
        else:
            progress(row['bytes'],row['bytes']);return final
    prior=None
    if _present(part):
        prior=_cache_stat(part,folder)
        if prior[2]>row['bytes']:
            _quarantine(part,folder);prior=None
        elif prior[2]==row['bytes']:
            try:verify_file(part,row)
            except ValueError:_quarantine(part,folder);prior=None
            else:
                if cancel.is_set():raise InterruptedError('Update download canceled.')
                # A complete retained part needs no second transfer; publish below.
                progress(row['bytes'],row['bytes']);return _finish_download(part,final,folder,row)
    offset=prior[2] if prior else 0
    if shutil.disk_usage(folder).free<row['bytes']-offset+64*1024**2:raise ValueError('Not enough space to download the update.')
    if cancel.is_set():raise InterruptedError('Update download canceled.')
    with session_factory() as client:
        response=open_asset(client,url,offset)
        if response.status_code==416 and offset:
            response.close();response=open_asset(client,url,0)
        with response:
            start=_check_response(response,offset,row['bytes'])
            if start==0 and offset and shutil.disk_usage(folder).free+offset<row['bytes']+64*1024**2:raise ValueError('Not enough space to restart the update download.')
            if cancel.is_set():raise InterruptedError('Update download canceled.')
            with part.open('r+b' if prior else 'xb') as f:
                if prior and (_signature(os.fstat(f.fileno()))!=prior or _cache_stat(part,folder)!=prior):raise ValueError('The partial update changed before download. Try again.')
                if not start:f.truncate(0)
                f.seek(start);done=start;progress(done,row['bytes'])
                try:
                    for chunk in response.iter_content(1024*1024):
                        if cancel.is_set():raise InterruptedError('Update download canceled.')
                        if not chunk:continue
                        done+=len(chunk)
                        if done>row['bytes']:raise ValueError('The download exceeded its verified size.')
                        f.write(chunk);progress(done,row['bytes'])
                finally:
                    # Retain successfully written bytes for a later approved retry.
                    f.flush();os.fsync(f.fileno())
    if cancel.is_set():raise InterruptedError('Update download canceled.')
    if _cache_stat(part,folder)[2]!=row['bytes']:raise ValueError('The update download stopped before completion. Retry to resume.')
    try:verify_file(part,row)
    except ValueError:_quarantine(part,folder);raise
    return _finish_download(part,final,folder,row)


def _finish_download(part,final,folder,row):
    _cache_stat(part,folder);verify_file(part,row)
    if _present(final):
        _cache_stat(final,folder);verify_file(final,row)
        return final
    os.replace(part,final);verify_file(final,row)
    # Mark internet origin where NTFS supports the standard alternate stream; do not bypass Windows warnings.
    if os.name=='nt':
        try:
            with open(str(final)+':Zone.Identifier','w',encoding='ascii') as zone:zone.write('[ZoneTransfer]\nZoneId=3\n')
        except OSError:pass
    return final

def previous_update_failure(app):
    # On reopen, surface interrupted or canceled newer installs rather than silently resetting to idle.
    try:
        current=version_key(installed_version(app))
        root=Path(app).resolve().parent/'installer-cache'
        if current is None or not safe_file(root,True):return None
        results=[]
        for folder in root.glob('app-update-*'):
            match=re.fullmatch(r'app-update-([0-9]+(?:\.[0-9]+){2,3})-[a-f0-9]{12}',folder.name)
            if not match or not version_key(match.group(1)) or version_key(match.group(1))<=current or not safe_file(folder,True):continue
            log=folder/'update-outcome.txt'
            if not log.exists() or not safe_file(log) or log.stat().st_size>4096:continue
            text=log.read_text(encoding='utf-8-sig',errors='replace').strip()
            if text.startswith('Update canceled or failed:'):
                message='The previous Windows update did not finish: '+text.split(':',1)[1].strip()[:230]+' You can retry using the cached installer.'
            elif text.startswith(('Update finished.','Verified installer;','Update helper is waiting','Update helper started')):
                message='The previous update was not confirmed installed. Retry Install Update or run the verified installer manually.'
            else:continue
            results.append((log.stat().st_mtime,match.group(1),message))
        if results:
            _,version,message=max(results)
            return dict(status='failed',message=message,version=version)
    except (OSError,ValueError,TypeError):pass
    return None

class UpdateJob:
    def __init__(self,app,busy,launch,*,fetch=fetch_releases,downloader=download):
        self.app=Path(app).resolve();self.busy=busy;self.launch=launch;self.fetch=fetch;self.downloader=downloader;self.lock=threading.RLock();self.cancel_event=threading.Event();self.state=previous_update_failure(self.app) or {'status':'idle','message':'No app update is downloading.'};self.row=None;self.path=None
    def snapshot(self):
        with self.lock:return dict(self.state)
    def set(self,**values):
        with self.lock:self.state.update(values)
    def start(self,tag,approved):
        if approved is not True:raise PermissionError('Press Install Update to approve this download and installation.')
        with self.lock:
            if self.state['status'] in {'downloading','verifying','launching'}:return self.snapshot()
            if self.busy():raise ValueError('Finish active CreativeStudio tasks before installing an update.')
            if self.state['status']=='ready' and self.row and self.row['revision']==tag:
                threading.Thread(target=self._launch,name='app-update-install',daemon=True).start();return self.snapshot()
            report=check(self.app,force=True);current=report.get('current');row=report.get('release')
            if report['status']!='available' or not row or row['revision']!=tag:raise ValueError('Check GitHub for updates again.')
            exact_release(row,current);self.row=dict(row);self.path=None;self.cancel_event.clear();self.state={'status':'verifying','message':'Checking the official GitHub installer…','version':row['version'],'downloaded':0,'bytes':row['bytes'],'percent':0}
            threading.Thread(target=self._work,args=(current,dict(row)),daemon=True,name='app-update-download').start();return self.snapshot()
    def _work(self,current,row):
        try:
            actual=choose_release(self.fetch(),current).get('release')
            if actual!=row:raise ValueError('The GitHub release changed. Check for updates and review it again.')
            self.set(status='downloading',message='Downloading the CreativeStudio installer…')
            def progress(done,total):self.set(downloaded=done,bytes=total,percent=min(99,int(done*100/total)))
            self.path=self.downloader(self.app,row,current,progress,self.cancel_event)
            self.set(status='ready',message='Installer verified. Ready to install.',percent=100)
            if self.cancel_event.is_set():return self.set(status='canceled',message='Update canceled before installation.')
            self._launch()
        except InterruptedError:self.set(status='canceled',message='Update download canceled. Retry to resume the downloaded portion.')
        except (OSError,RuntimeError,ValueError,requests.RequestException) as error:self.set(status='failed',message=str(error)[:240] if isinstance(error,ValueError) else 'Could not download or launch the update. Retry to reuse downloaded bytes, or open GitHub.')
    def _launch(self):
        try:
            with self.lock:
                if self.state['status']!='ready':return
                if self.busy():return self.set(message='Installer verified. Finish active tasks, then press Install now.')
                if self.cancel_event.is_set():return self.set(status='canceled',message='Update canceled before installation.')
                current=version_key(installed_version(self.app))
                if current is None or current>=version_key(self.row['version']):raise ValueError('CreativeStudio is already up to date or its version cannot be read.')
                verify_file(self.path,self.row);self.set(status='launching',message='Closing CreativeStudio safely and starting Windows setup…')
            self.launch(self.path,self.row)
        except (OSError,RuntimeError,ValueError) as error:self.set(status='failed',message=str(error)[:240] if isinstance(error,ValueError) else 'Windows installer could not be started. Open the GitHub release to update manually.')
    def cancel(self):
        with self.lock:
            if self.state['status'] in {'verifying','downloading','ready'}:
                self.cancel_event.set()
                if self.state['status']=='ready':self.set(status='canceled',message='Update canceled before setup started.')
            return self.snapshot()

# A separate Windows helper must acknowledge that it is running before the UI closes.
# The helper uses normal Windows elevation for the verified installer; no publisher-warning or UAC bypass.
HELPER=r'''
$ErrorActionPreference='Stop';$app=$env:CREATIVE_UPDATE_APP;$exe=$env:CREATIVE_UPDATE_FILE;$sha=$env:CREATIVE_UPDATE_SHA;$size=[long]$env:CREATIVE_UPDATE_BYTES;$version=$env:CREATIVE_UPDATE_VERSION;$pidToWait=[int]$env:CREATIVE_UPDATE_PID
$attempt=$env:CREATIVE_UPDATE_ATTEMPT;$token=$env:CREATIVE_UPDATE_TOKEN;$ready=Join-Path $attempt 'ready.txt';$go=Join-Path $attempt 'go.txt';$cancel=Join-Path $attempt 'cancel.txt'
$log=Join-Path (Split-Path -Parent $exe) 'update-outcome.txt'
$setupLog=Join-Path $attempt 'setup.log'
$mayRestart=$false
function Status([string]$text) { $text | Set-Content -LiteralPath $log -Encoding UTF8 }
try {
 if(!(Test-Path -LiteralPath (Join-Path $app 'CreativeStudio.exe') -PathType Leaf)){throw 'CreativeStudio installation missing.'}
 if(!(Test-Path -LiteralPath $exe -PathType Leaf)){throw 'Downloaded installer missing.'}
 Status 'Update helper started; waiting for application handoff.'
 Set-Content -LiteralPath $ready -Value $token -Encoding ASCII -NoNewline
 $deadline=(Get-Date).AddSeconds(30)
 while(!(Test-Path -LiteralPath $go -PathType Leaf)){
   if(Test-Path -LiteralPath $cancel -PathType Leaf){throw 'Update handoff canceled before the app closed.'}
   if((Get-Date) -ge $deadline){throw 'CreativeStudio did not confirm the update handoff.'}
   Start-Sleep -Milliseconds 100
 }
 if((Get-Content -Raw -LiteralPath $go) -ne $token){throw 'Invalid update handoff.'}
 Status 'Update helper is waiting for CreativeStudio to close.'
 Wait-Process -Id $pidToWait -Timeout 120 -ErrorAction SilentlyContinue
 if(Get-Process -Id $pidToWait -ErrorAction SilentlyContinue){throw 'CreativeStudio did not close; finish any work and retry.'}
 $mayRestart=$true
 if(Test-Path -LiteralPath $cancel -PathType Leaf){throw 'Update handoff canceled.'}
 if((Get-Item -LiteralPath $exe).Length -ne $size -or (Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash -ne $sha){throw 'Installer verification failed.'}
 Status 'Verified installer; waiting for Windows setup approval or completion.'
 $setup=Start-Process -FilePath $exe -WorkingDirectory (Split-Path -Parent $exe) -Verb RunAs -ArgumentList @('/SILENT','/NORESTART',('/DIR="'+$app+'"'),('/LOG="'+$setupLog+'"')) -Wait -PassThru
 if($setup.ExitCode -ne 0){throw ('Windows setup exited with code '+$setup.ExitCode+'. See the setup log.')}
 $versionFile=Join-Path $app 'studio-version.ini'
 if(!(Test-Path -LiteralPath $versionFile -PathType Leaf)){throw 'Setup exited successfully but the installed version file is missing.'}
 $versionLine=Get-Content -LiteralPath $versionFile | Where-Object {$_ -match '^Version\s*='} | Select-Object -First 1
 if(!$versionLine -or ($versionLine -replace '^Version\s*=\s*','').Trim() -ne $version){throw 'Setup exited successfully but the requested CreativeStudio version was not installed.'}
 $verification=Join-Path $app 'install-verification.json'
 if(!(Test-Path -LiteralPath $verification -PathType Leaf) -or !(Get-Content -LiteralPath $verification -Raw | ConvertFrom-Json).application_ready){throw 'Setup did not verify the installed CreativeStudio application.'}
 Status 'Update finished. CreativeStudio will reopen.'
} catch { Status ('Update canceled or failed: '+$_.Exception.Message) }
if($mayRestart -and (Test-Path -LiteralPath (Join-Path $app 'CreativeStudio.exe') -PathType Leaf)){
 try{Start-Process -FilePath (Join-Path $app 'CreativeStudio.exe') -WorkingDirectory $app}catch{Status ('Update finished or failed; reopen CreativeStudio manually: '+$_.Exception.Message)}
}
'''

_helper_spawn_lock=threading.Lock()

def system_helper_env(app,base_env=None):
    # A PyInstaller process must not pass its private runtime/DLL environment to Windows PowerShell or restart.
    import ntpath
    env=dict(os.environ if base_env is None else base_env)
    for key in list(env):
        if key.upper().startswith('_PYI_') or key.upper() in {'_MEIPASS2','PYTHONHOME','PYTHONPATH'}:env.pop(key,None)
    bundle=ntpath.normcase(ntpath.normpath(str(getattr(sys,'_MEIPASS',Path(app)/'_internal'))))
    def safe_path(value):
        if not value:return False
        entry=ntpath.normcase(ntpath.normpath(value.strip('"')))
        return not (entry==bundle or entry.startswith(bundle+ntpath.sep))
    for key in list(env):
        if key.upper()=='PATH':env[key]=';'.join(x for x in env[key].split(';') if safe_path(x))
    env['PYINSTALLER_RESET_ENVIRONMENT']='1'
    return env

def spawn_system_helper(ps,command,env,diagnostics):
    # Restore the Windows standard DLL search path only for process creation.
    import ctypes
    from ctypes import wintypes
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    get=kernel.GetDllDirectoryW;get.argtypes=[wintypes.DWORD,wintypes.LPWSTR];get.restype=wintypes.DWORD
    put=kernel.SetDllDirectoryW;put.argtypes=[wintypes.LPCWSTR];put.restype=wintypes.BOOL
    flags=getattr(subprocess,'CREATE_NO_WINDOW',0)|getattr(subprocess,'CREATE_NEW_PROCESS_GROUP',0)
    args=[str(ps),'-NoProfile','-NonInteractive','-EncodedCommand',base64.b64encode(command.encode('utf-16le')).decode('ascii')]
    with _helper_spawn_lock:
        n=get(0,None);previous=ctypes.create_unicode_buffer(n+1)
        if n:get(n+1,previous)
        if not put(None):raise OSError('Could not prepare the Windows update helper environment.')
        try:
            with Path(diagnostics).open('xb') as output:
                options=dict(env=env,cwd=str(ps.parent),stdin=subprocess.DEVNULL,stdout=output,stderr=subprocess.STDOUT,close_fds=True)
                try:return subprocess.Popen(args,creationflags=flags|getattr(subprocess,'CREATE_BREAKAWAY_FROM_JOB',0x01000000),**options)
                except OSError as error:
                    if getattr(error,'winerror',None) not in (5,87):raise
                    return subprocess.Popen(args,creationflags=flags,**options)
        finally:put(previous.value or None)

def handoff_update(app,path,row,quit_app,*,spawn=spawn_system_helper,helper=None,wait_seconds=15):
    import uuid
    attempt=path.parent/('handoff-'+uuid.uuid4().hex)
    attempt.mkdir()
    if not safe_file(attempt,True) or attempt.resolve().parent!=path.parent.resolve():raise ValueError('The update handoff folder is not safe.')
    token=uuid.uuid4().hex
    ready=attempt/'ready.txt';go=attempt/'go.txt';cancel=attempt/'cancel.txt'
    ps=Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32'/'WindowsPowerShell'/'v1.0'/'powershell.exe'
    env=system_helper_env(app)
    env.update(CREATIVE_UPDATE_APP=str(app),CREATIVE_UPDATE_FILE=str(path),CREATIVE_UPDATE_SHA=row['sha256'],CREATIVE_UPDATE_BYTES=str(row['bytes']),CREATIVE_UPDATE_VERSION=row['version'],CREATIVE_UPDATE_PID=str(os.getpid()),CREATIVE_UPDATE_ATTEMPT=str(attempt),CREATIVE_UPDATE_TOKEN=token,PSModulePath=str(ps.parent/'Modules'))
    outcome=path.parent/'update-outcome.txt'
    try:
        outcome.write_text('Verified installer; preparing Windows update helper.',encoding='utf-8')
        process=spawn(ps,HELPER if helper is None else helper,env,attempt/'helper-console.log')
        deadline=time.monotonic()+wait_seconds
        while time.monotonic()<deadline:
            if process.poll() is not None:raise ValueError('Windows update helper stopped before setup could start. CreativeStudio is still open. Run the downloaded installer manually or retry.')
            try:
                if ready.exists() and safe_file(ready) and ready.stat().st_size<=64 and ready.read_text('ascii')==token:break
            except (OSError,UnicodeError):pass
            time.sleep(.1)
        else:raise ValueError('Windows update helper did not respond. CreativeStudio is still open. Run the downloaded installer manually or retry.')
        # The helper can only proceed after the user-approved handoff is confirmed.
        with go.open('x',encoding='ascii') as f:f.write(token)
        quit_app()
    except BaseException:
        try:
            with cancel.open('x',encoding='ascii') as f:f.write(token)
        except OSError:pass
        try:outcome.write_text('Update canceled or failed: '+str(sys.exc_info()[1])[:230],encoding='utf-8')
        except OSError:pass
        raise

def launch_after_exit(app,path,row,quit_app):
    app=Path(app).resolve();path=Path(path).resolve();verify_file(path,row)
    if os.name!='nt' or not getattr(sys,'frozen',False) or Path(sys.executable).resolve()!=app/'CreativeStudio.exe':raise ValueError('Run an installed Windows copy of CreativeStudio to install automatically.')
    if not callable(quit_app):raise ValueError('The desktop window is not ready for an update.')
    if not path.is_relative_to((app.parent/'installer-cache').resolve()):raise ValueError('The installer is outside the verified local cache.')
    handoff_update(app,path,row,quit_app)

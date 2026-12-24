"""User-initiated CreativeStudio updates: pinned public asset download and ordinary Windows installer handoff."""
from pathlib import Path
from urllib.parse import quote,urlsplit,urljoin
import base64,hashlib,os,re,shutil,stat,subprocess,sys,tempfile,threading,time,json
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
    with path.open('rb') as f:
        if f.read(2)!=b'MZ':raise ValueError('The downloaded file is not a Windows executable.')
        f.seek(0);actual=hashlib.file_digest(f,'sha256').hexdigest()
    if actual!=row['sha256']:raise ValueError('Installer SHA-256 verification failed. No installer was launched.')

def open_asset(client,url):
    for _ in range(5):
        parsed=urlsplit(url)
        if parsed.scheme!='https' or parsed.hostname not in HOSTS or parsed.username or parsed.password or parsed.port not in (None,443) or parsed.fragment:raise ValueError('Unexpected installer download destination.')
        reply=client.get(url,stream=True,timeout=(10,30),allow_redirects=False,headers={'Accept-Encoding':'identity','User-Agent':'CreativeStudio-UpdateChecker'},auth=lambda r:r)
        if reply.status_code in (301,302,303,307,308):
            target=reply.headers.get('Location');reply.close()
            if not target:raise ValueError('GitHub supplied an invalid download redirect.')
            url=urljoin(url,target);continue
        if reply.status_code!=200:reply.close();raise ValueError('GitHub installer download was not available.')
        return reply
    raise ValueError('Too many installer download redirects.')

def download(app,row,current,progress,cancel,session_factory=requests.Session):
    url=exact_release(row,current);folder=cache_dir(app,row);final=folder/row['asset_name']
    if final.exists():verify_file(final,row);return final
    if shutil.disk_usage(folder).free<row['bytes']+64*1024**2:raise ValueError('Not enough space to download the update.')
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(prefix='update-',suffix='.part',dir=folder,delete=False) as f:
            tmp=Path(f.name);done=0
            with session_factory() as client,open_asset(client,url) as response:
                expected=response.headers.get('Content-Length')
                if expected and (not expected.isdecimal() or int(expected)!=row['bytes']):raise ValueError('GitHub installer length changed; check for updates again.')
                for chunk in response.iter_content(1024*1024):
                    if cancel.is_set():raise InterruptedError('Update download canceled.')
                    if not chunk:continue
                    done+=len(chunk)
                    if done>row['bytes']:raise ValueError('The download exceeded its verified size.')
                    f.write(chunk);progress(done,row['bytes'])
            f.flush();os.fsync(f.fileno())
        if cancel.is_set():raise InterruptedError('Update download canceled.')
        verify_file(tmp,row)
        if final.exists():verify_file(final,row);return final
        os.replace(tmp,final);tmp=None;verify_file(final,row)
        # Mark internet origin where NTFS supports the standard alternate stream; do not bypass Windows warnings.
        if os.name=='nt':
            try:
                with open(str(final)+':Zone.Identifier','w',encoding='ascii') as zone:zone.write('[ZoneTransfer]\nZoneId=3\n')
            except OSError:pass
        return final
    finally:
        if tmp is not None and tmp.is_file() and tmp.parent.resolve()==folder.resolve():tmp.unlink()

class UpdateJob:
    def __init__(self,app,busy,launch,*,fetch=fetch_releases,downloader=download):
        self.app=Path(app).resolve();self.busy=busy;self.launch=launch;self.fetch=fetch;self.downloader=downloader;self.lock=threading.RLock();self.cancel_event=threading.Event();self.state={'status':'idle','message':'No app update is downloading.'};self.row=None;self.path=None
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
        except InterruptedError:self.set(status='canceled',message='Update download canceled.')
        except (OSError,RuntimeError,ValueError,requests.RequestException) as error:self.set(status='failed',message=str(error)[:240] if isinstance(error,ValueError) else 'Could not download or launch the update. Try again or open GitHub.')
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

# The fixed helper waits for the existing application to release its mutex and files, then uses the normal Windows elevation prompt. No UAC or publisher-warning bypass.
HELPER=r"""
$ErrorActionPreference='Stop';$app=$env:CREATIVE_UPDATE_APP;$exe=$env:CREATIVE_UPDATE_FILE;$sha=$env:CREATIVE_UPDATE_SHA;$size=[long]$env:CREATIVE_UPDATE_BYTES;$pidToWait=[int]$env:CREATIVE_UPDATE_PID
$log=Join-Path (Split-Path -Parent $exe) 'update-outcome.txt'
try {
 Wait-Process -Id $pidToWait -Timeout 120 -ErrorAction SilentlyContinue
 if(Get-Process -Id $pidToWait -ErrorAction SilentlyContinue){throw 'CreativeStudio did not close.'}
 if((Get-Item -LiteralPath $exe).Length -ne $size -or (Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash -ne $sha){throw 'Installer verification failed.'}
 if(!(Test-Path -LiteralPath (Join-Path $app 'CreativeStudio.exe') -PathType Leaf)){throw 'CreativeStudio installation missing.'}
 $setup=Start-Process -FilePath $exe -Verb RunAs -ArgumentList @('/SILENT','/NORESTART',('/DIR="'+$app+'"')) -Wait -PassThru
 if($setup.ExitCode -ne 0){throw 'The update was canceled or did not complete.'}
 'Update finished.' | Set-Content -LiteralPath $log -Encoding UTF8
} catch { 'Update canceled or failed. The current installation was not confirmed updated.' | Set-Content -LiteralPath $log -Encoding UTF8 }
if(Test-Path -LiteralPath (Join-Path $app 'CreativeStudio.exe') -PathType Leaf){Start-Process -FilePath (Join-Path $app 'CreativeStudio.exe') -WorkingDirectory $app}
"""
def launch_after_exit(app,path,row,quit_app):
    app=Path(app).resolve();path=Path(path).resolve();verify_file(path,row)
    if os.name!='nt' or not getattr(sys,'frozen',False) or Path(sys.executable).resolve()!=app/'CreativeStudio.exe':raise ValueError('Run an installed Windows copy of CreativeStudio to install automatically.')
    if not callable(quit_app):raise ValueError('The desktop window is not ready for an update.')
    if not path.is_relative_to((app.parent/'installer-cache').resolve()):raise ValueError('The installer is outside the verified local cache.')
    ps=Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32'/'WindowsPowerShell'/'v1.0'/'powershell.exe'
    env={**os.environ,'CREATIVE_UPDATE_APP':str(app),'CREATIVE_UPDATE_FILE':str(path),'CREATIVE_UPDATE_SHA':row['sha256'],'CREATIVE_UPDATE_BYTES':str(row['bytes']),'CREATIVE_UPDATE_PID':str(os.getpid()),'PSModulePath':str(ps.parent/'Modules')}
    subprocess.Popen([str(ps),'-NoProfile','-NonInteractive','-EncodedCommand',base64.b64encode(HELPER.encode('utf-16le')).decode('ascii')],env=env,creationflags=subprocess.CREATE_NO_WINDOW|subprocess.DETACHED_PROCESS,close_fds=True)
    quit_app()

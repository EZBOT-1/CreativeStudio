"""Opt-in Windows phone relay using a narrowly scoped, publisher-verified ngrok agent."""
from pathlib import Path
from urllib.parse import urljoin,urlsplit
import ctypes,hashlib,hmac,json,os,re,secrets,stat,subprocess,threading,time,zipfile
import requests
from phone_pairings import Pairings,_protect,_regular_local

AGENT_ARCHIVE='https://bin.equinox.io/a/bUMDy4i8irm/ngrok-v3-3.39.17-windows-amd64.zip'
RELEASE='3.39.17'
ARCHIVE_SHA='b0d75fede4c1fa52bfe0b258b7d86ed0a950d3579f5f4bc9d920fee7a6cb0ff7'
BINARY_SHA='4b1a4bdc018073281a6980de25fd0cd60b4fb203330ac7a5b5bb99d2310acedc'
LIMIT=48*1024*1024
HOST=re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?[.]ngrok-free[.](?:app|dev)')
EMAIL=re.compile(r'[A-Za-z0-9][A-Za-z0-9._+\-]{0,79}@[A-Za-z0-9][A-Za-z0-9.\-]{1,100}[.][A-Za-z]{2,20}')
HEADER='x-creative-studio-relay-guard'
OWNER='x-creative-studio-relay-owner'
PROBE_PATH='/.well-known/creative-studio-relay'
ENDPOINT='creative-studio-phone'
NOTICE=('ngrok routes and can read HTTPS traffic. Keep Traffic Inspector Full Capture and header/body '
        'log export off. Free plan limits include 1 GB transfer and 20,000 requests per month; a browser warning may appear.')

def validated(fields):
    if not isinstance(fields,dict):raise ValueError('Enter the assigned hostname, owner email and scoped token.')
    host=str(fields.get('hostname','')).strip().lower()
    if host.startswith('https://'):host=host[8:]
    host=host.removesuffix('/')
    email=str(fields.get('owner_email','')).strip().lower()
    token=str(fields.get('authtoken','')).strip()
    if not HOST.fullmatch(host):raise ValueError('Use only the assigned ngrok dev domain, without a path or port.')
    if not EMAIL.fullmatch(email):raise ValueError('Enter the exact Google account email allowed to sign in.')
    if not re.fullmatch(r'[A-Za-z0-9_-]{18,256}', token):raise ValueError('Enter a scoped ngrok agent authtoken.')
    return {'hostname':host,'owner_email':email,'authtoken':token}

def _digest(value):return hashlib.sha256(value.encode('utf-8')).hexdigest()
def identity(email):return 'relay-owner-'+_digest(email)

def policy(email,guard,stamp,probe):
    assert EMAIL.fullmatch(email) and re.fullmatch('[a-f0-9]{64}',guard)
    assert re.fullmatch('[a-f0-9]{64}',stamp) and re.fullmatch('[a-f0-9]{32}',probe)
    owner='actions.ngrok.oauth.identity.email == '+json.dumps(email)
    return {'on_http_request':[
        {'expressions':['req.method == "GET" && req.url.path == '+json.dumps(PROBE_PATH)],
         'actions':[{'type':'custom-response','config':{'status_code':200,'body':probe,'headers':{'content-type':'text/plain','cache-control':'no-store'}}}]},
        {'actions':[{'type':'oauth','config':{'provider':'google'}}]},
        {'expressions':['!('+owner+')'],'actions':[{'type':'deny','config':{'status_code':403}}]},
        {'expressions':[owner],'actions':[
            {'type':'remove-headers','config':{'headers':[HEADER,OWNER]}},
            {'type':'add-headers','config':{'headers':{HEADER:guard,OWNER:stamp}}}
        ]}
    ]}

def settings(host,email,port,guard,probe):
    assert HOST.fullmatch(host) and type(port) is int and 1024<port<=65535
    return {'version':'3','agent':{'web_addr':False,'inspect_db_size':-1,'remote_management':False,
            'update_check':False,'console_ui':False,'log':'none'},
            'endpoints':[{'name':ENDPOINT,'url':'https://'+host,'bindings':['public'],
                          'upstream':{'url':'http://127.0.0.1:'+str(port),'protocol':'http1'},
                          'traffic_policy':policy(email,guard,_digest(email),probe)}]}

def _ps(command,path):
    ps=Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'
    env={k:v for k,v in os.environ.items() if k!='PSModulePath'}
    env.update(CS_RELAY_LOCAL_FILE=str(path),
               PSModulePath=str(ps.parent/'Modules'))
    out=subprocess.run([str(ps),'-NoProfile','-NonInteractive','-Command',command],
                       env=env,capture_output=True,check=True,timeout=8,
                       creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    return out.stdout.decode(errors='replace').strip()

def _acl(path):
    command=("$ErrorActionPreference='Stop';$p=$env:CS_RELAY_LOCAL_FILE;"
             "$who=[Security.Principal.WindowsIdentity]::GetCurrent().User;"
             "$a=[Security.AccessControl.DirectorySecurity]::new();$a.SetOwner($who);"
             "$a.SetAccessRuleProtection($true,$false);"
             "$inherit=[Security.AccessControl.InheritanceFlags]'ContainerInherit,ObjectInherit';"
             "$a.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new($who,'FullControl',$inherit,'None','Allow'));"
             "$system=[Security.Principal.SecurityIdentifier]::new('S-1-5-18');"
             "$a.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new($system,'FullControl',$inherit,'None','Allow'));"
             "Set-Acl -LiteralPath $p -AclObject $a; 'private'")
    if _ps(command,path)!='private':raise ValueError('Could not set private Windows permissions.')

def _verify_acl(path):
    command=("$ErrorActionPreference='Stop';$p=$env:CS_RELAY_LOCAL_FILE;"
             "$type=[Security.Principal.SecurityIdentifier];"
             "$who=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value;"
             "$system='S-1-5-18';$a=Get-Acl -LiteralPath $p;"
             "if((-not $a.AreAccessRulesProtected) -or ($a.GetOwner($type).Value -ne $who)){exit 1};"
             "$rules=@($a.GetAccessRules($true,$true,$type));"
             "$expected=@($who,$system) | Select-Object -Unique;"
             "$inherit=[Security.AccessControl.InheritanceFlags]'ContainerInherit,ObjectInherit';"
             "if($rules.Count -ne $expected.Count){exit 1};"
             "foreach($sid in $expected){"
             "$matching=@($rules | Where-Object {$_.IdentityReference.Value -eq $sid -and "
             "$_.AccessControlType -eq 'Allow' -and $_.FileSystemRights -eq 'FullControl' -and "
             "$_.InheritanceFlags -eq $inherit -and $_.PropagationFlags -eq 'None' -and -not $_.IsInherited});"
             "if($matching.Count -ne 1){exit 1}}; 'private'")
    if _ps(command,path)!='private':raise ValueError('Could not verify private Windows permissions.')

def private_home(create=False):
    if os.name!='nt':raise ValueError('The managed relay is available on Windows.')
    parent=Path(os.environ.get('LOCALAPPDATA',''))
    _regular_local(parent,directory=True)
    home=parent/'CreativeStudio Phone Relay'
    if create:
        try:home.mkdir()
        except FileExistsError:created=False
        else:created=True
        _regular_local(home,directory=True)
        if created:_acl(home)
        _verify_acl(home)
    elif home.exists():_regular_local(home,directory=True)
    return home

def _atomic(destination, data):
    _regular_local(destination.parent,directory=True)
    if destination.exists():_regular_local(destination,directory=False)
    scratch=destination.with_name('.new-'+secrets.token_hex(16))
    try:
        with scratch.open('xb') as f:
            f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(scratch,destination)
    finally:
        if scratch.exists():scratch.unlink()

def credentials(home):
    path=home/'relay-account.dat'
    if not path.exists():return None
    _regular_local(path,directory=False)
    with path.open('rb') as f:data=f.read(65537)
    if not data or len(data)>65536:raise ValueError('Private relay settings are unavailable.')
    return validated(json.loads(_protect(data,True)))

def store_credentials(home,fields):
    data=validated(fields)
    _atomic(home/'relay-account.dat',_protect(json.dumps(data,separators=(',',':')).encode('utf8')))
    return data

def revoke_remembered(config):
    if not config:return
    try:Pairings(create=False).revoke('https://'+config['hostname']+'|'+identity(config['owner_email']))
    except FileNotFoundError:pass

def _publisher(path):
    _regular_local(path,directory=False)
    command=("$s=Get-AuthenticodeSignature -LiteralPath $env:CS_RELAY_LOCAL_FILE;"
             "if($s.Status -eq 'Valid' -and $s.SignerCertificate.Subject -match "
             "'(?i)(?:^|,\\s*)(?:CN|O)=(?:\"?ngrok,? Inc\\.?\"?)(?:,|$)'){ 'approved' }")
    if _ps(command,path)!='approved':
        raise ValueError('Windows did not verify the official ngrok publisher. Nothing was launched.')

def _agent_env(home,token=None):
    keys=('SystemRoot','SYSTEMDRIVE','WINDIR','PROCESSOR_ARCHITECTURE','ProgramData','ProgramFiles')
    env={key:os.environ[key] for key in keys if key in os.environ}
    env.update({'HOME':str(home),'USERPROFILE':str(home),'LOCALAPPDATA':str(home),'APPDATA':str(home),
                'TEMP':str(home),'TMP':str(home),'PATH':str(Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32')})
    if token:env['NGROK_AUTHTOKEN']=token
    return env

def _agent_version(path,home):
    _regular_local(path,directory=False)
    with path.open('rb') as f:
        if hashlib.file_digest(f,'sha256').hexdigest()!=BINARY_SHA:raise ValueError('The connector does not match the reviewed official version.')
    _publisher(path)
    response=subprocess.run([str(path),'version'],env=_agent_env(home),cwd=home,capture_output=True,check=True,timeout=7,
                            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    match=re.fullmatch(r'ngrok version (3[.]\d{1,3}[.]\d{1,3})',response.stdout.decode(errors='strict').strip())
    if not match or match[1]!=RELEASE:
        raise ValueError('The signed ngrok agent did not identify the reviewed connector version.')
    return match[1]

def verified_agent(home,event):
    if os.environ.get('PROCESSOR_ARCHITECTURE','').upper()!='AMD64':
        raise ValueError('The reviewed relay connector currently requires x64 Windows.')
    target=home/'ngrok.exe'
    if target.is_file():_agent_version(target,home);return target
    scratch=home/('.archive-'+secrets.token_hex(16)); binary=home/('.agent-'+secrets.token_hex(16)+'.exe')
    try:
        with requests.Session() as client:
            client.trust_env=False
            address=AGENT_ARCHIVE
            response=None
            for _ in range(4):
                if event.is_set():raise InterruptedError()
                response=client.get(address,stream=True,timeout=(5,8),allow_redirects=False)
                if not response.is_redirect:break
                address=urljoin(address,response.headers.get('Location',''))
                response.close()
                target_url=urlsplit(address)
                if (target_url.scheme!='https' or target_url.hostname not in
                    {'bin.equinox.io','dl.equinox.io','cdn.equinox.io','ngrok-agent.s3.amazonaws.com'}
                    or target_url.username or target_url.password or target_url.port not in (None,443)):
                    raise ValueError('An unapproved relay package redirect was blocked.')
            if response is None:raise ValueError('The official relay package was unavailable.')
            with response as reply:
                if reply.status_code!=200:raise ValueError('Could not download the official ngrok agent package.')
                total=0
                with scratch.open('xb') as f:
                    for chunk in reply.iter_content(262144):
                        if event.is_set():raise InterruptedError()
                        total+=len(chunk)
                        if total>LIMIT:raise ValueError('The ngrok agent package exceeded its size limit.')
                        f.write(chunk)
        with scratch.open('rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=ARCHIVE_SHA:raise ValueError('The official relay archive did not match its reviewed SHA-256.')
        with zipfile.ZipFile(scratch) as pack:
            infos=pack.infolist()
            if len(infos)!=1 or infos[0].filename!='ngrok.exe' or not 0<infos[0].file_size<=LIMIT*2:
                raise ValueError('Unexpected official agent archive layout.')
            with pack.open(infos[0]) as remote, binary.open('xb') as local:
                while block:=remote.read(262144):
                    if event.is_set():raise InterruptedError()
                    local.write(block)
        _agent_version(binary,home)
        os.replace(binary,target)
        return target
    finally:
        for p in (scratch,binary):
            if p.exists():p.unlink()

def edge_verified(origin,nonce):
    with requests.Session() as client:
        client.trust_env=False
        headers={'ngrok-skip-browser-warning':'true','Accept':'text/plain','Accept-Encoding':'identity'}
        with client.get(origin+PROBE_PATH,headers=headers,allow_redirects=False,stream=True,timeout=(3,5)) as marker:
            if marker.status_code!=200 or marker.raw.read(33).decode('ascii',errors='replace')!=nonce:return False
        # A real unauthenticated request must hit ngrok's OAuth challenge; the
        # probe is separate, synthetic, and cannot forward anything to the PC.
        with client.get(origin+'/api/pairing',headers=headers,allow_redirects=False,stream=True,timeout=(3,5)) as denied:
            redirect=urlsplit(denied.headers.get('Location',''))
            return (denied.status_code in {302,303,307} and redirect.scheme=='https' and
                    redirect.hostname in {'idp.ngrok.com','accounts.google.com'} and
                    not redirect.username and not redirect.password and redirect.port in (None,443))

class OwnedProcess:
    def __init__(self,command,env,home):
        import ctypes.wintypes as w
        self.kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        k=self.kernel
        class Basic(ctypes.Structure):
            _fields_=[('process',ctypes.c_int64),('job',ctypes.c_int64),('flags',w.DWORD),
                      ('minimum',ctypes.c_size_t),('maximum',ctypes.c_size_t),('count',w.DWORD),
                      ('affinity',ctypes.c_size_t),('priority',w.DWORD),('schedule',w.DWORD)]
        class Counter(ctypes.Structure):
            _fields_=[(name,ctypes.c_uint64) for name in ('read_ops','write_ops','other_ops','read','write','other')]
        class Extended(ctypes.Structure):
            _fields_=[('basic',Basic),('io',Counter),('process_mem',ctypes.c_size_t),('job_mem',ctypes.c_size_t),
                      ('peak_process',ctypes.c_size_t),('peak_job',ctypes.c_size_t)]
        k.CreateJobObjectW.argtypes=[ctypes.c_void_p,w.LPCWSTR];k.CreateJobObjectW.restype=w.HANDLE
        k.SetInformationJobObject.argtypes=[w.HANDLE,ctypes.c_int,ctypes.c_void_p,w.DWORD];k.SetInformationJobObject.restype=w.BOOL
        k.AssignProcessToJobObject.argtypes=[w.HANDLE,w.HANDLE];k.AssignProcessToJobObject.restype=w.BOOL
        k.CloseHandle.argtypes=[w.HANDLE];k.CloseHandle.restype=w.BOOL
        self.job=k.CreateJobObjectW(None,None);self.p=None
        if not self.job:raise OSError('Could not create the isolated relay job.')
        limits=Extended()
        limits.basic.flags=0x2000 # Kill owned process tree on job close, including desktop crash.
        try:
            if not k.SetInformationJobObject(self.job,9,ctypes.byref(limits),ctypes.sizeof(limits)):
                raise OSError('Could not limit the isolated relay job.')
            self.p=subprocess.Popen(command,env=env,cwd=home,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            if not k.AssignProcessToJobObject(self.job,int(self.p._handle)):
                raise OSError('Could not scope the connector process. Nothing was opened.')
        except BaseException:
            self.stop();raise
    def poll(self):return self.p.poll()
    def stop(self):
        if self.job:self.kernel.CloseHandle(self.job);self.job=None
        if self.p and self.p.poll() is None:
            self.p.terminate()
            try:self.p.wait(timeout=5)
            except subprocess.TimeoutExpired:self.p.kill();self.p.wait(timeout=5)

# Only this allowlist is permitted across the bridge. Native exceptions may
# contain paths, arguments, or user input and must never reach this UI.
PREFLIGHT = {
    'phone_session_active': 'Stop the existing Wi-Fi or private VPN phone session, then Start the internet link again.',
    'approval_required': 'Review and approve starting the private link first.',
    'relay_local_permissions': 'Creative Studio could not secure its private settings folder. No internet link was started.',
    'relay_setup_missing': 'Save the private internet-link settings on this PC before starting.',
    'relay_setup_unreadable': 'Creative Studio could not read the saved private settings under this Windows account. Re-enter and save your setup locally, then try again.',
    'relay_worker_unavailable': 'Creative Studio could not start the background verifier. Try again after restarting Creative Studio.',
    'relay_preflight_failed': 'The private link could not pass its local setup checks. No internet link was started.',
}

def preflight_result(code):
    if code not in PREFLIGHT:code='relay_preflight_failed'
    return {'error_code':code,'message':PREFLIGHT[code],'running':False,'urls':[],'code':''}

class RelayPreflight(RuntimeError):
    def __init__(self,code):
        super().__init__(code)
        self.code=code

class Relay:
    def __init__(self,api,app):
        self.api=api;self.app=Path(app);self.lock=threading.RLock()
        self.server=None;self.worker=None;self.event=threading.Event()
        self.stage='idle';self.message='Configure a private browser sign-in first.'

    def snapshot(self):
        with self.lock:
            try:data=credentials(private_home())
            except (OSError,ValueError):data=None
            s=self.server.status() if self.server and self.stage=='running' else {}
            return {'configured':data is not None,'status':self.stage,'message':self.message,
                    'hostname':data['hostname'] if data else None,'notice':NOTICE,'code':'','urls':[],
                    'running':False,'mode':'relay-https','encrypted':False,**s}

    def configure(self,fields):
        if not isinstance(fields,dict) or fields.get('approved') is not True:
            raise PermissionError('Review the private relay setup and traffic handling first.')
        with self.lock:
            if self.worker and self.worker.is_alive():raise ValueError('Stop the current relay before changing it.')
            home=private_home(True)
            previous=credentials(home)
            current=store_credentials(home,fields)
            if previous and (previous['hostname'],previous['owner_email'])!=(current['hostname'],current['owner_email']):
                revoke_remembered(previous)
            self.stage='idle';self.message='Saved the local settings. Start to verify the edge sign-in and assigned domain.'
        return self.snapshot()

    def start(self,fields):
        if not isinstance(fields,dict) or fields.get('approved') is not True:
            raise PermissionError('Approve starting the on-demand verified relay and official connector first.')
        with self.lock:
            if self.worker and self.worker.is_alive():return self.snapshot()
            try:home=private_home(True)
            except (OSError,ValueError,subprocess.SubprocessError):
                raise RelayPreflight('relay_local_permissions') from None
            try:data=credentials(home)
            except (OSError,ValueError,TypeError):
                raise RelayPreflight('relay_setup_unreadable') from None
            if not data:raise RelayPreflight('relay_setup_missing')
            self.stage='preparing';self.message='Verifying the official connector and the edge sign-in.'
            try:
                self.event=threading.Event()
                self.worker=threading.Thread(target=self.run,args=(data,home,self.event,fields.get('direct_download') is True),daemon=True)
                self.worker.start()
            except (OSError,RuntimeError):
                self.stage='idle';self.message=PREFLIGHT['relay_worker_unavailable'];self.worker=None
                raise RelayPreflight('relay_worker_unavailable') from None
        return self.snapshot()

    def run(self,data,home,event,want_direct=False):
        from studio_web import PhoneServer
        guard=secrets.token_hex(32);probe=secrets.token_hex(16)
        origin='https://'+data['hostname']; owner=identity(data['owner_email'])
        relay={'hostname':data['hostname'],'owner':owner,'stamp':_digest(data['owner_email']),'guard':guard}
        work=home/('.policy-'+secrets.token_hex(16)+'.json')
        proc=server=direct=None
        try:
            agent=verified_agent(home,event)
            if event.is_set():return
            if want_direct:
                try:
                    from rtc_pion_broker import PionBroker
                    direct=PionBroker(self.app)  # Local integrity verification only; no child launched.
                except (ImportError,OSError,RuntimeError,ValueError):
                    direct=None
            server=PhoneServer(self.api,self.app,host='127.0.0.1',port=0,relay=relay,direct_backend=direct)
            # A guard-protected loopback request verifies the exact upstream contract without logging credentials.
            with requests.Session() as client:
                client.trust_env=False
                out=client.get(f'http://127.0.0.1:{server.port}{PROBE_PATH}',
                               headers={'Host':data['hostname'],HEADER:guard,OWNER:relay['stamp']},timeout=3)
                if out.status_code!=200 or out.json().get('relay')!='pending':
                    raise ValueError('The isolated local endpoint did not verify.')
            _atomic(work,json.dumps(settings(data['hostname'],data['owner_email'],server.port,guard,probe)).encode('utf-8'))
            args=[str(agent),'start',ENDPOINT,'--config',str(work)]
            if event.is_set():return
            proc=OwnedProcess(args,_agent_env(home,data['authtoken']),home)
            deadline=time.monotonic()+35
            while time.monotonic()<deadline and not event.is_set():
                if proc.poll() is not None:raise ValueError('The official connector could not start. Check the scoped token and assigned domain.')
                try:valid=edge_verified(origin,probe)
                except (requests.RequestException,ValueError):valid=False
                if valid:break
                event.wait(0.7)
            else:
                if event.is_set():return
                raise ValueError('The expected Google sign-in challenge could not be verified. No link was enabled.')
            if event.is_set() or proc.poll() is not None:return
            with self.lock:
                if event.is_set():return
                server.relay_ready=True;self.server=server;self.stage='running'
                self.message='Private sign-in verified. Open the link using the allowed Google account, then enter this PC’s pairing code.'
                if want_direct and direct is None:self.message+=' Optional Direct Transfer is unavailable; the standard HTTPS link still works.'
            while not event.wait(0.6):
                if proc.poll() is not None:raise ValueError('The connector stopped. Start again to reverify the private link.')
        except InterruptedError:
            pass
        except ValueError as error:
            with self.lock:
                if not event.is_set():self.stage='failed';self.message=str(error)
        except (OSError,RuntimeError,requests.RequestException,subprocess.SubprocessError,zipfile.BadZipFile):
            with self.lock:
                if not event.is_set():self.stage='failed';self.message='Could not establish the verified private relay. No link was enabled.'
        finally:
            if server:server.relay_ready=False
            if proc:
                try:proc.stop()
                except (OSError,subprocess.SubprocessError):pass
            if server:server.stop()
            elif direct is not None:direct.close()
            try:
                if work.exists():work.unlink()
            except OSError:pass
            with self.lock:
                self.server=None
                if event.is_set():self.stage='idle';self.message='Private link stopped.'

    def stop(self):
        with self.lock:
            self.event.set()
            if self.server:self.server.relay_ready=False
            worker=self.worker
        if worker and worker.is_alive():worker.join(timeout=18)
        return self.snapshot()

    def forget(self):
        with self.lock:
            if self.server:self.server.forget_device()
            else:revoke_remembered(credentials(private_home()))
        return self.snapshot()

    def remove(self):
        self.stop()
        with self.lock:
            if self.worker and self.worker.is_alive():raise ValueError('Wait for the managed connector to stop first.')
            home=private_home()
            revoke_remembered(credentials(home))
            path=home/'relay-account.dat'
            if path.exists():_regular_local(path,directory=False);path.unlink()
            self.stage='idle';self.message='Removed the locally saved relay credentials.'
        return self.snapshot()

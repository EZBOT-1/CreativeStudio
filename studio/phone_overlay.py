"""Read-only detection of an existing private Tailscale interface; no provisioning."""
from ipaddress import IPv4Address,IPv4Network
from pathlib import Path
import json,os,re,socket,stat,subprocess

OVERLAY=IPv4Network('100.64.0.0/10')
RESERVED=IPv4Network('100.100.0.0/24')
GUIDE='https://tailscale.com/docs/how-to/set-up-https-certificates'
HOST_RE=re.compile(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?[.][a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?[.]ts[.]net')
def overlay_ip(value):
    try:
        ip=IPv4Address(value)
        return ip in OVERLAY and ip not in RESERVED and str(ip)!='100.100.100.100'
    except (ValueError,TypeError):return False

def _ips(row):
    value=row.get('TailscaleIPs')
    return {ip for ip in value if isinstance(ip,str) and overlay_ip(ip)} if isinstance(value,list) else set()

def parse_status(data):
    if not isinstance(data,dict) or data.get('BackendState')!='Running':
        return None
    local=data.get('Self')
    tail=data.get('CurrentTailnet')
    if not isinstance(local,dict) or not isinstance(tail,dict) or tail.get('MagicDNSEnabled') is not True:
        return None
    name=str(local.get('DNSName') or '').lower().rstrip('.')
    suffix=str(tail.get('MagicDNSSuffix') or '').lower().rstrip('.')
    if not HOST_RE.fullmatch(name) or name.split('.',1)[-1]!=suffix:
        return None
    assigned=sorted(_ips(local)&_ips(data))
    if len(assigned)!=1:return None
    peers=set()
    rows=data.get('Peer')
    if isinstance(rows,dict):
        for peer in rows.values():
            if isinstance(peer,dict):peers.update(_ips(peer))
    return {'ip':assigned[0],'hostname':name,'peers':frozenset(peers-{assigned[0]})}

def _run(path,args,env=None):
    result=subprocess.run([str(path),*args],capture_output=True,timeout=5,check=True,
                          creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),env=env)
    if len(result.stdout)>4_000_000:raise ValueError('Tailscale status exceeds the local limit.')
    return result.stdout

def detect():
    report={'available':False,'guide':GUIDE}
    if os.name!='nt':return {**report,'message':'Private VPN detection is available on Windows.'}
    path=Path(os.environ.get('ProgramFiles',r'C:\Program Files'))/'Tailscale/tailscale.exe'
    if not path.is_file():return {**report,'message':'Tailscale is not installed in its standard Windows location. Nothing was installed or enabled.'}
    try:
        if path.resolve(strict=True)!=path or any(getattr(p.lstat(),'st_file_attributes',0)&getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',1024) for p in (path,*path.parents)):
            raise ValueError('Redirected Tailscale executable.')
        ps=Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'
        env={**os.environ,'CREATIVE_STUDIO_TAILSCALE_EXE':str(path)}
        signed=_run(ps,['-NoProfile','-NonInteractive','-Command',
                    "$s=Get-AuthenticodeSignature -LiteralPath $env:CREATIVE_STUDIO_TAILSCALE_EXE; if($s.Status -eq 'Valid' -and $s.SignerCertificate.Subject -match '(?i)(?:^|,\\s*)(?:CN|O)=Tailscale(?:,?\\s+Inc\\.?)(?:,|$)'){ 'valid' }"],env)
        if signed.decode(errors='replace').strip()!='valid':
            return {**report,'message':'The installed Tailscale executable did not pass the Windows publisher check.'}
        overlay=parse_status(json.loads(_run(path,['status','--json'])))
        if overlay is None:return {**report,'message':'Sign in to Tailscale and enable MagicDNS on this private network first.'}
        # A reported IP must also belong to an assigned local interface. UDP bind
        # does not listen for or send any traffic, and immediately closes.
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as probe:probe.bind((overlay['ip'],0))
        if not overlay['peers']:
            return {**report,'message':'Add your phone to this Tailscale network, then check again.'}
        return {**report,'available':True,'hostname':overlay['hostname'],'overlay':overlay,
                'message':'Private interface verified. Choose the matching Tailscale HTTPS certificate and key to start Phone Access.'}
    except (OSError,ValueError,TypeError,subprocess.SubprocessError):
        return {**report,'message':'Tailscale could not be verified locally. No listener was opened.'}

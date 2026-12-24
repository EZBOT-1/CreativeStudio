"""Create a private LAN TLS identity without installing a root or retaining its signing key.
Only Windows built-in .NET cryptography is invoked; all data are generated locally.
"""
from pathlib import Path
import base64,hashlib,json,os,re,ssl,subprocess,uuid
from phone_pairings import _regular_local,_protect,LOCK

_GENERATE=r'''
$ErrorActionPreference='Stop'
$ip=[Net.IPAddress]::Parse($env:STUDIO_LAN_IP)
$folder=$env:STUDIO_LAN_DIR
if([IO.Directory]::Exists($folder)){throw 'Identity directory exists'}
$security=New-Object System.Security.AccessControl.DirectorySecurity
$security.SetAccessRuleProtection($true,$false)
foreach($sid in @([Security.Principal.WindowsIdentity]::GetCurrent().User,(New-Object Security.Principal.SecurityIdentifier('S-1-5-18')))){
 $rule=New-Object Security.AccessControl.FileSystemAccessRule($sid,'FullControl','ContainerInherit,ObjectInherit','None','Allow')
 $security.AddAccessRule($rule)
}
[void][IO.Directory]::CreateDirectory($folder,$security)
$rootKey=New-Object Security.Cryptography.RSACng(2048)
$leafKey=New-Object Security.Cryptography.RSACng(2048)
try {
 $sha=[Security.Cryptography.HashAlgorithmName]::SHA256
 $pad=[Security.Cryptography.RSASignaturePadding]::Pkcs1
 $rootReq=[Security.Cryptography.X509Certificates.CertificateRequest]::new('CN=Creative Studio Local Wi-Fi CA '+$env:STUDIO_LAN_ID,$rootKey,$sha,$pad)
 $rootReq.CertificateExtensions.Add([Security.Cryptography.X509Certificates.X509BasicConstraintsExtension]::new($true,$true,0,$true))
 $rootReq.CertificateExtensions.Add([Security.Cryptography.X509Certificates.X509KeyUsageExtension]::new([Security.Cryptography.X509Certificates.X509KeyUsageFlags]::KeyCertSign,$true))
 $now=[DateTimeOffset]::UtcNow.AddMinutes(-5)
 $root=$rootReq.CreateSelfSigned($now,$now.AddDays(370))
 $req=[Security.Cryptography.X509Certificates.CertificateRequest]::new('CN=Creative Studio Local Wi-Fi',$leafKey,$sha,$pad)
 $req.CertificateExtensions.Add([Security.Cryptography.X509Certificates.X509BasicConstraintsExtension]::new($false,$false,0,$true))
 $req.CertificateExtensions.Add([Security.Cryptography.X509Certificates.X509KeyUsageExtension]::new(([Security.Cryptography.X509Certificates.X509KeyUsageFlags]::DigitalSignature -bor [Security.Cryptography.X509Certificates.X509KeyUsageFlags]::KeyEncipherment),$true))
 $oids=New-Object Security.Cryptography.OidCollection;[void]$oids.Add((New-Object Security.Cryptography.Oid('1.3.6.1.5.5.7.3.1')))
 $req.CertificateExtensions.Add([Security.Cryptography.X509Certificates.X509EnhancedKeyUsageExtension]::new($oids,$false))
 $san=New-Object Security.Cryptography.X509Certificates.SubjectAlternativeNameBuilder;$san.AddIpAddress($ip);$req.CertificateExtensions.Add($san.Build())
 $serial=New-Object byte[] 16;$rng=[Security.Cryptography.RandomNumberGenerator]::Create();$rng.GetBytes($serial);$rng.Dispose()
 $leaf=$req.Create($root,$now,$now.AddDays(365),$serial)
 $p=$leafKey.ExportParameters($true)
 $params=@{};foreach($name in @('Modulus','Exponent','D','P','Q','DP','DQ','InverseQ')){$params[$name]=[Convert]::ToBase64String($p.$name)}
 $result=@{root=[Convert]::ToBase64String($root.Export([Security.Cryptography.X509Certificates.X509ContentType]::Cert));leaf=[Convert]::ToBase64String($leaf.Export([Security.Cryptography.X509Certificates.X509ContentType]::Cert));params=$params}
 ConvertTo-Json -InputObject $result -Compress -Depth 4
} finally {if($leaf){$leaf.Dispose()};if($root){$root.Dispose()};$leafKey.Dispose();$rootKey.Dispose()}
'''

def _pem(label,raw):
    encoded=base64.b64encode(raw).decode('ascii'); return ('-----BEGIN '+label+'-----\n'+'\n'.join(encoded[i:i+64] for i in range(0,len(encoded),64))+'\n-----END '+label+'-----\n').encode('ascii')
def _der(tag,body):
    count=len(body);size=bytes([count]) if count<128 else bytes([128+((count.bit_length()+7)//8)])+count.to_bytes((count.bit_length()+7)//8,'big');return bytes([tag])+size+body
def _integer(raw):
    raw=raw.lstrip(b'\0') or b'\0';return _der(2,(b'\0'+raw) if raw[0]&128 else raw)
def _leaf_key(params):
    fields=[_integer(b'\0')]+[_integer(base64.b64decode(params[k],validate=True)) for k in ('Modulus','Exponent','D','P','Q','DP','DQ','InverseQ')]
    return _pem('RSA PRIVATE KEY',_der(48,b''.join(fields)))
def _write_new(path,data):
    with path.open('xb') as f:f.write(data);f.flush();os.fsync(f.fileno())
def _validate_folder(folder,base):
    if folder.parent!=base or re.fullmatch(r'lan-identity-[a-f0-9]{32}',folder.name) is None:raise ValueError('The local identity directory is invalid.')
    _regular_local(folder,directory=True)

def generate(app,host,base):
    from studio_web import private_ip,IPv4Address
    if not private_ip(host) or IPv4Address(host).is_loopback:raise ValueError('Select a private Wi-Fi IPv4 address.')
    _regular_local(base,directory=True)
    ident=uuid.uuid4().hex;folder=base/('lan-identity-'+ident)
    env={**os.environ,'STUDIO_LAN_IP':host,'STUDIO_LAN_DIR':str(folder),'STUDIO_LAN_ID':ident[:8]}
    import ctypes
    buffer=ctypes.create_unicode_buffer(32768)
    length=ctypes.windll.kernel32.GetSystemDirectoryW(buffer,len(buffer))
    if not 0<length<len(buffer):raise ValueError('Windows system directory is unavailable.')
    system=Path(buffer.value);ps=system/'WindowsPowerShell/v1.0/powershell.exe'
    _regular_local(ps,directory=False);env['PSModulePath']=str(system/'WindowsPowerShell/v1.0/Modules')
    try:
        result=subprocess.run([str(ps),'-NoProfile','-NonInteractive','-EncodedCommand',base64.b64encode(_GENERATE.encode('utf-16le')).decode('ascii')],env=env,capture_output=True,timeout=35,creationflags=subprocess.CREATE_NO_WINDOW,check=True)
        _validate_folder(folder,base)
        data=json.loads(result.stdout);root=base64.b64decode(data['root'],validate=True);leaf=base64.b64decode(data['leaf'],validate=True)
        root_file=folder/'root.pem';cert=folder/'chain.pem';key=folder/'leaf-key.dat'
        _write_new(root_file,_pem('CERTIFICATE',root));_write_new(cert,_pem('CERTIFICATE',leaf)+_pem('CERTIFICATE',root));_write_new(key,_protect(_leaf_key(data['params'])))
        config={'version':2,'host':host,'cert':str(cert),'key':str(key),'root':str(root_file),'fingerprint':hashlib.sha256(root).hexdigest()}
        context(app,config,base)
        return config
    except (OSError,ValueError,KeyError,subprocess.SubprocessError) as error:
        # No credentials or underlying PowerShell stderr in user-facing output.
        clean_folder(folder,base)
        raise ValueError('Creative Studio could not create a protected local HTTPS identity. Nothing was started or trusted.') from None

def _paths(config,base):
    root=Path(config['root']);folder=root.parent;_validate_folder(folder,base)
    cert=Path(config['cert']);key=Path(config['key'])
    if (root,cert,key)!=(folder/'root.pem',folder/'chain.pem',folder/'leaf-key.dat'):raise ValueError('Saved secure Wi-Fi identity is invalid.')
    for path in (root,cert,key):_regular_local(path,directory=False)
    if any(p.stat().st_size>65536 for p in (root,cert,key)):raise ValueError('Saved secure Wi-Fi identity is invalid.')
    public=ssl.PEM_cert_to_DER_cert(root.read_text(encoding='ascii'))
    if hashlib.sha256(public).hexdigest()!=config['fingerprint']:raise ValueError('Saved secure Wi-Fi identity was modified.')
    return root,cert,key,public

def _clear_temporary_keys(folder,base):
    _validate_folder(folder,base)
    for path in folder.iterdir():
        if re.fullmatch(r'temporary-[a-f0-9]{32}\.key',path.name):
            _regular_local(path,directory=False);path.unlink()

def context(app,config,base):
    with LOCK:return _context(app,config,base)

def _context(app,config,base):
    from studio_web import phone_tls_context
    root,cert,key,_=_paths(config,base);_clear_temporary_keys(key.parent,base);plain=key.parent/('temporary-'+uuid.uuid4().hex+'.key')
    try:
        _write_new(plain,_protect(key.read_bytes(),True))
        tls=phone_tls_context(cert,plain,app,remember_host=config['host'],remember_ca=root)
        if not getattr(tls,'phone_remember_trusted',False):raise ValueError('Saved local HTTPS identity is invalid or expired. No unencrypted fallback was started.')
        return tls
    finally:
        if plain.exists():_regular_local(plain,directory=False);plain.unlink()

def export_root(config,base,destination):
    _,_,_,public=_paths(config,base)
    path=Path(destination)
    if path.suffix.lower()!='.cer' or not path.is_absolute() or path.exists():raise ValueError('Select a new .cer file for the public certificate.')
    _regular_local(path.parent,directory=True)
    _write_new(path,public)

def clean_folder(folder,base):
    if not folder.exists():return
    try:
        _clear_temporary_keys(folder,base)
        for name in ('root.pem','chain.pem','leaf-key.dat'):
            path=folder/name
            if path.exists():_regular_local(path,directory=False);path.unlink()
        folder.rmdir()
    except (OSError,ValueError):pass

"""Explicitly saved, trusted LAN HTTPS file references (current-user DPAPI).
No certificate/key bytes, browser tokens or pairing PINs are stored here.
"""
from pathlib import Path
import json,os,uuid
from ipaddress import IPv4Address
from phone_pairings import Pairings,_regular_local,_protect,LOCK

class LanRemember:
    def __init__(self,path=None,create=False):
        self.path=Path(path) if path else Pairings(create=create).path.with_name('lan-https-setup.dat')
    def read(self):
        with LOCK:
            if not self.path.exists():return None
            _regular_local(self.path,directory=False)
            with self.path.open('rb') as f:raw=f.read(65537)
            if not raw or len(raw)>65536:raise ValueError('Saved LAN HTTPS setup is invalid.')
            value=json.loads(_protect(raw,True))
            if not isinstance(value,dict) or not ((value.get('version')==1 and set(value)=={'version','host','cert','key'}) or (value.get('version')==2 and set(value)=={'version','host','cert','key','root','fingerprint'} and isinstance(value['root'],str) and isinstance(value['fingerprint'],str) and len(value['fingerprint'])==64)):raise ValueError('Saved LAN HTTPS setup is invalid.')
            ip=IPv4Address(value['host'])
            if not ip.is_private or ip.is_loopback or not all(isinstance(value[k],str) and 0<len(value[k])<=4096 for k in ('cert','key')):raise ValueError('Saved LAN HTTPS setup is invalid.')
            return value
    def write(self,host,cert,key):
        self.write_data({'version':1,'host':host,'cert':str(cert),'key':str(key)})
    def write_data(self,data):
        with LOCK:
            _regular_local(self.path.parent,directory=True)
            if self.path.exists():_regular_local(self.path,directory=False)
            raw=_protect(json.dumps(data,separators=(',',':')).encode())
            temporary=self.path.with_name('.lan-'+uuid.uuid4().hex)
            try:
                with temporary.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
                os.replace(temporary,self.path)
            finally:
                if temporary.exists():temporary.unlink()
    def remove(self):
        with LOCK:
            if self.path.exists():_regular_local(self.path,directory=False);self.path.unlink()

def saved_setup():
    try:return LanRemember().read()
    except FileNotFoundError:return None

def trusted_context(app,host,cert,key):
    from studio_web import phone_tls_context
    context=phone_tls_context(cert,key,app,remember_host=host)
    if not getattr(context,'phone_remember_trusted',False):raise ValueError('Remembering over Wi-Fi requires a valid certificate for this private IP issued by a CA trusted on this PC and your phone. No unencrypted fallback was started.')
    return context

def load_saved(app,interfaces):
    config=saved_setup()
    if not config:return None
    if config['host'] not in interfaces:raise ValueError('The saved secure Wi-Fi address is not available. Rejoin the original network or remove the old setup. No unencrypted fallback was started.')
    if config['version']==2:
        from lan_phone_identity import context
        return config['host'],context(app,config,LanRemember().path.parent)
    return config['host'],trusted_context(app,config['host'],config['cert'],config['key'])

def forget_saved():
    from studio_web import PORT,private_ip
    from urllib.parse import urlsplit
    try:store=LanRemember()
    except FileNotFoundError:return
    try:config=store.read()
    except (OSError,ValueError):
        # A corrupt protected config cannot be trusted for its origin or paths. Only
        # remove our exact verified local regular file; revoke local-IP remembered
        # records on this application's port without touching VPN/relay identities.
        _regular_local(store.path.parent,directory=True)
        _regular_local(store.path,directory=False)
        pairings=Pairings(create=False)
        with LOCK:
            rows=pairings._read()
            for origin in tuple(rows):
                try:
                    url=urlsplit(origin)
                    local=(url.scheme=='https' and url.port==PORT and not url.path and not url.username and not url.query and not url.fragment and private_ip(url.hostname))
                except (ValueError,TypeError):local=False
                if local:rows.pop(origin)
            pairings._write(rows)
        store.remove()
        return
    if config:
        Pairings(create=False).revoke(f"https://{config['host']}:{PORT}")
        store.remove()
        if config['version']==2:
            from lan_phone_identity import clean_folder
            clean_folder(Path(config['root']).parent,store.path.parent)

def create_local_identity(app,host):
    from lan_phone_identity import generate,clean_folder
    if saved_setup():raise ValueError('Remove the saved secure Wi-Fi setup before creating a new identity.')
    store=LanRemember(create=True);config=generate(app,host,store.path.parent)
    try:store.write_data(config)
    except (OSError,ValueError):clean_folder(Path(config['root']).parent,store.path.parent);raise
    return {'saved':True,'generated':True,'fingerprint':config['fingerprint']}

def get_local_identity_status():
    value=saved_setup()
    return {'saved':bool(value),'generated':bool(value and value['version']==2),'fingerprint':value.get('fingerprint','') if value else ''}

def export_local_certificate(destination):
    from lan_phone_identity import export_root
    value=saved_setup()
    if not value or value['version']!=2:raise ValueError('No Creative Studio local identity is saved.')
    export_root(value,LanRemember().path.parent,destination)

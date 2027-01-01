"""Private Wi-Fi companion. Only explicit phone operations cross this boundary."""
from collections import deque
from http.cookies import SimpleCookie, CookieError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address, IPv4Network
import hmac
import json
import os
import mimetypes
import os
from pathlib import Path
import stat
import re
import secrets
import uuid
import socket
import ssl
import stat
import threading
import time
from urllib.parse import parse_qs, quote, urlsplit

def phone_glb_preview_supported(stream, *, properties=False):
    """Bounded, embedded GLB 2.0 preview. Downloads are not restricted by this validator."""
    from io import BytesIO
    from struct import unpack
    from PIL import Image
    def integer(value,low,high):
        return type(value) is int and low<=value<=high
    def records(doc,key,limit):
        values=doc.get(key,[])
        if not isinstance(values,list) or len(values)>limit or any(not isinstance(v,dict) for v in values):
            raise ValueError('Unsupported preview structure')
        return values
    resource_free_extensions={
        'KHR_materials_unlit','KHR_materials_clearcoat','KHR_materials_emissive_strength',
        'KHR_materials_ior','KHR_materials_iridescence','KHR_materials_sheen','KHR_materials_specular',
        'KHR_materials_transmission','KHR_materials_volume','KHR_texture_transform','KHR_lights_punctual',
        'KHR_mesh_quantization','EXT_texture_webp',
    }
    mime_formats={'image/png':'PNG','image/jpeg':'JPEG','image/webp':'WEBP'}
    try:
        size=os.fstat(stream.fileno()).st_size
        if not 28<=size<=64*1024*1024:return False
        header=stream.read(20)
        if len(header)!=20:return False
        magic,version,advertised,json_bytes,kind=unpack('<4sIII4s',header)
        if magic!=b'glTF' or version!=2 or advertised!=size or kind!=b'JSON' or not 4<=json_bytes<=min(2*1024*1024,size-28) or json_bytes%4:
            return False
        gltf=json.loads(stream.read(json_bytes).decode('utf-8'))
        if not isinstance(gltf,dict) or not isinstance(gltf.get('asset'),dict) or gltf['asset'].get('version')!='2.0':
            return False
        bin_header=stream.read(8)
        if len(bin_header)!=8:return False
        bin_size,kind=unpack('<I4s',bin_header);bin_start=stream.tell()
        if kind!=b'BIN\x00' or bin_size%4 or bin_start+bin_size!=size:return False
        buffers=records(gltf,'buffers',1)
        if len(buffers)!=1 or not integer(buffers[0].get('byteLength'),max(1,bin_size-3),bin_size):return False
        usable=buffers[0]['byteLength']
        for name in ('extensionsUsed','extensionsRequired'):
            values=gltf.get(name,[])
            if not isinstance(values,list) or any(not isinstance(v,str) or v not in resource_free_extensions for v in values):return False
        stack=[gltf];walked=0
        while stack:
            node=stack.pop();walked+=1
            if walked>100000:return False
            if isinstance(node,dict):
                if 'uri' in node:return False
                if 'extensions' in node and (not isinstance(node['extensions'],dict) or
                    not node['extensions'].keys()<=resource_free_extensions):return False
                stack.extend(node.values())
            elif isinstance(node,list):stack.extend(node)
        views=records(gltf,'bufferViews',4096)
        for row in views:
            offset=row.get('byteOffset',0);stride=row.get('byteStride')
            if not integer(row.get('buffer'),0,0) or not integer(offset,0,usable) or not integer(row.get('byteLength'),1,usable-offset):return False
            if stride is not None and (not integer(stride,4,252) or stride%4):return False
        widths={5120:1,5121:1,5122:2,5123:2,5125:4,5126:4}
        layouts={'SCALAR':(1,1),'VEC2':(2,1),'VEC3':(3,1),'VEC4':(4,1),'MAT2':(2,2),'MAT3':(3,3),'MAT4':(4,4)}
        allocation=0
        for row in records(gltf,'accessors',4096):
            ref,count,offset=row.get('bufferView'),row.get('count'),row.get('byteOffset',0)
            if 'sparse' in row or not integer(ref,0,len(views)-1) or not integer(count,1,1500000):return False
            width=widths.get(row.get('componentType'));layout=layouts.get(row.get('type'))
            if width is None or layout is None:return False
            lengths,cols=layout;column=lengths*width
            element=column if cols==1 else ((column+3)//4)*4*cols
            view=views[ref];stride=view.get('byteStride',element);limit=view['byteLength']
            allocation+=count*element
            if allocation>64*1024*1024 or stride<element or not integer(offset,0,limit) or offset%width or (count-1)*stride+element>limit-offset:return False
        images=records(gltf,'images',32);records(gltf,'textures',48)
        pixels=texture_bytes=0
        for row in images:
            ref=row.get('bufferView');fmt=mime_formats.get(row.get('mimeType'))
            if fmt is None or not integer(ref,0,len(views)-1):return False
            view=views[ref];byte_count=view['byteLength'];texture_bytes+=byte_count
            if byte_count>12*1024*1024 or texture_bytes>24*1024*1024:return False
            stream.seek(bin_start+view.get('byteOffset',0))
            with Image.open(BytesIO(stream.read(byte_count)),formats=(fmt,)) as image:
                pixels+=image.width*image.height
                if image.format!=fmt or not integer(image.width,1,4096) or not integer(image.height,1,4096) or pixels>16000000 or getattr(image,'is_animated',False):
                    return False
        nodes=records(gltf,'nodes',4096);meshes=records(gltf,'meshes',1024)
        scenes=records(gltf,'scenes',32);records(gltf,'animations',64);skins=records(gltf,'skins',32)
        if 'scene' in gltf and not integer(gltf['scene'],0,len(scenes)-1):return False
        for scene in scenes:
            members=scene.get('nodes',[])
            if not isinstance(members,list) or len(members)>len(nodes) or any(not integer(c,0,len(nodes)-1) for c in members):return False
            if len(set(members))!=len(members):return False
        for skin in skins:
            joints=skin.get('joints')
            if not isinstance(joints,list) or not 1<=len(joints)<=1024 or any(not integer(c,0,len(nodes)-1) for c in joints):return False
        parents=set();children=[]
        for node in nodes:
            if 'mesh' in node and not integer(node['mesh'],0,len(meshes)-1):return False
            if 'skin' in node and not integer(node['skin'],0,len(skins)-1):return False
            edges=node.get('children',[])
            if not isinstance(edges,list) or len(edges)>len(nodes):return False
            for child in edges:
                if not integer(child,0,len(nodes)-1) or child in parents:return False
                parents.add(child)
            children.append(edges)
        visited=set()
        for node in (i for i in range(len(nodes)) if i not in parents):
            pending=[(node,0)]
            while pending:
                item,depth=pending.pop()
                if depth>64:return False
                visited.add(item);pending.extend((c,depth+1) for c in children[item])
        if len(visited)!=len(nodes):return False
        primitives=0
        for mesh in meshes:
            primitives+=len(records(mesh,'primitives',512))
            if primitives>1024:return False
        if properties:
            # Counts and bounds are declared GLB mesh data, not an inspection of
            # decoded positions, deduplicated vertices, or transformed scene.
            import math
            accessors=records(gltf,'accessors',4096)
            vertex_entries=triangle_count=0
            triangles_known=bounds_known=True
            lower,upper=[float('inf')]*3,[float('-inf')]*3
            def vector(value):
                return (isinstance(value,list) and len(value)==3 and all(
                    type(v) in (int,float) and -1e30<=v<=1e30 and math.isfinite(v) for v in value))
            for mesh in meshes:
                for primitive in mesh['primitives']:
                    attributes=primitive.get('attributes')
                    if not isinstance(attributes,dict):return False
                    pos=attributes.get('POSITION')
                    if not integer(pos,0,len(accessors)-1):return False
                    row=accessors[pos]
                    if row.get('type')!='VEC3':return False
                    count=row['count'];vertex_entries+=count
                    low,high=row.get('min'),row.get('max')
                    if vector(low) and vector(high) and all(a<=b for a,b in zip(low,high)):
                        lower=[min(a,b) for a,b in zip(lower,low)]
                        upper=[max(a,b) for a,b in zip(upper,high)]
                    else:bounds_known=False
                    if 'indices' in primitive:
                        ref=primitive['indices']
                        if not integer(ref,0,len(accessors)-1):return False
                        idx=accessors[ref]
                        if idx.get('type')!='SCALAR' or idx.get('componentType') not in (5121,5123,5125):return False
                        count=idx['count']
                    mode=primitive.get('mode',4)
                    if not integer(mode,0,6):return False
                    if mode==4:
                        if count%3 or count<3:return False
                        triangle_count+=count//3
                    elif mode in (5,6):
                        if count<3:return False
                        triangle_count+=count-2
                    else:triangles_known=False
            if not primitives:return False
            return {'format':'GLB 2.0','size_bytes':size,'mesh_count':len(meshes),
                    'primitive_count':primitives,'vertex_entries':vertex_entries,
                    'triangle_count':triangle_count if triangles_known else None,
                    'material_count':len(records(gltf,'materials',1024)),
                    'texture_count':len(records(gltf,'textures',48)),
                    'bounds':{'min':lower,'max':upper} if bounds_known else None}
        return True
    except (UnicodeError,ValueError,TypeError,KeyError,IndexError,OverflowError,RecursionError,OSError,Image.DecompressionBombError):
        return False
    finally:
        stream.seek(0)


PORT = 17863
COOKIE = 'studio_phone'
REMEMBER_COOKIE='__Host-studio_phone_remember'
DEVICE_REQUEST_COOKIE='__Host-studio_phone_request'
DEVICE_REQUEST_TTL=120
SESSION_SECONDS = 30 * 60
AUTH_REQUIRED = {'error':'Enter the pairing code from Creative Studio. If it expired, stop and restart Phone Access on the PC.'}
KIND = 'phone'
TASK_LIMIT=30
FILE_TICKET_LIMIT=160
TASK_GROUPS={'mcp':'MCP workflow','external':'External local job','models':'Model management',
             'downloads':'Engine or model download','templates':'Studio generation','phone-workflow':'Phone workflow','chat':'Local chat',
             'code':'Coding task','editor':'Video editor','training-lora':'Local model training',
             'media-processing':'Media processing','postprocessing':'Post-processing','pixel':'3D generation','image':'Image Studio'}
ACTIONS = {'image', 'text-to-3d', 'image-to-3d', 'music', 'voice', 'video'}
PHONE_NATIVE_IMAGE_EDIT={'image','dreamxl','dream8','sdxlturbo','sdturbo'}
PHONE_IMAGE_JSON_LIMIT=18_200_000
PHONE_IMAGE_MASK_BYTES=1_500_000
PHONE_IMAGE_MASK_PIXELS=4_194_304
PHONE_IMAGE_INPUT_BYTES=12_000_000
PHONE_IMAGE_PIXELS=16_000_000
PRIVATE = tuple(IPv4Network(block) for block in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16'))


def private_ip(address):
    try:
        ip = IPv4Address(address)
    except ValueError:
        return False
    return ip.is_loopback or any(ip in network for network in PRIVATE)


def addresses():
    try:
        found = {item[4][0] for item in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    except OSError:
        found = set()
    preferred = None
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(('192.168.0.1', 9))
            preferred = probe.getsockname()[0]
            found.add(preferred)
        except OSError:
            pass
    return sorted((ip for ip in found if private_ip(ip) and not IPv4Address(ip).is_loopback),
                  key=lambda ip: (ip != preferred, ip))


def _credential_file(value, *, suffixes, maximum, app):
    # Do not accept relative, network/device, redirected, or app-served files.
    path=Path(value)
    try:
        if not path.is_absolute() or str(path).startswith(('\\\\','//')) or path.suffix.lower() not in suffixes:
            raise ValueError
        if any(':' in part for part in path.parts[1:]):
            raise ValueError
        if os.name=='nt':
            import ctypes
            # A UNC share or a mapped remote drive is not local credential storage.
            if ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(path.anchor)) not in (2,3):
                raise ValueError
        resolved=path.resolve(strict=True)
        if resolved!=path or resolved.is_relative_to(Path(app).resolve()):
            raise ValueError
        for item in (path,*path.parents):
            meta=item.lstat()
            if stat.S_ISLNK(meta.st_mode) or getattr(meta,'st_file_attributes',0)&getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',0):
                raise ValueError
        size=path.stat().st_size
        if not path.is_file() or not 0<size<=maximum:
            raise ValueError
        return path
    except (OSError,ValueError):
        raise ValueError('Select the original local PEM files outside the Creative Studio folder. Network paths and links are unsupported.') from None


def _verify_tls_chain(context,hostname,ca_file=None):
    # Verify the complete server chain and hostname against OS trust without binding a socket.
    peer_in,peer_out,client_in,client_out=(ssl.MemoryBIO() for _ in range(4))
    server=context.wrap_bio(peer_in,peer_out,server_side=True)
    verifier=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    if ca_file:verifier.load_verify_locations(cafile=str(ca_file))
    else:verifier.load_default_certs()
    client=verifier.wrap_bio(client_in,client_out,server_hostname=hostname)
    finished=set()
    for _ in range(32):
        for side in (client,server):
            if side in finished:continue
            try:side.do_handshake()
            except (ssl.SSLWantReadError,ssl.SSLWantWriteError):continue
            finished.add(side)
        if len(finished)==2:return
        if data:=client_out.read():peer_in.write(data)
        if data:=peer_out.read():client_in.write(data)
    raise ValueError('The private HTTPS chain did not verify.')


def phone_tls_context(cert,key,app,hostname=None,remember_host=None,remember_ca=None):
    certificate=_credential_file(cert,suffixes={'.pem','.crt','.cer'},maximum=1024*1024,app=app)
    private_key=_credential_file(key,suffixes={'.pem','.key'},maximum=64*1024,app=app)
    if certificate==private_key:
        raise ValueError('Choose separate certificate-chain and private-key files.')
    context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version=ssl.TLSVersion.TLSv1_2
    context.options|=ssl.OP_NO_COMPRESSION
    context.set_alpn_protocols(['http/1.1'])
    try:
        # An empty callback suppresses OpenSSL console prompts. Encrypted keys are
        # not supported by this UI; paths, contents and passphrases are never logged.
        context.load_cert_chain(str(certificate),str(private_key),password=lambda:b'')
        if hostname:
            meta=ssl._ssl._test_decode_cert(str(certificate))
            names={name.lower() for kind,name in meta.get('subjectAltName',()) if kind=='DNS'}
            if hostname not in names or meta.get('issuer')==meta.get('subject') or ssl.cert_time_to_seconds(meta['notAfter'])<=time.time():
                raise ValueError('The certificate must be issued for this Tailscale hostname and cannot be self-signed.')
            _verify_tls_chain(context,hostname)
            context.phone_remember_trusted=True
        elif remember_host:
            try:
                meta=ssl._ssl._test_decode_cert(str(certificate))
                if meta.get('issuer')!=meta.get('subject'):
                    _verify_tls_chain(context,remember_host,remember_ca)
                    context.phone_remember_trusted=True
            except (ssl.SSLError,ValueError,OSError,KeyError,AttributeError):
                # LAN HTTPS still supports its existing short sessions with short-lived pairing;
                # a remembered device is never enabled when the certificate isn't verified.
                pass
    except (OSError,ValueError,KeyError,AttributeError):
        raise ValueError('Could not open a trusted matching PEM certificate chain and unencrypted key for this address. Nothing was started.') from None
    return context


class _TLSPhoneHTTPServer(ThreadingHTTPServer):
    def __init__(self,address,handler,context):
        self.context=context
        super().__init__(address,handler)

    def get_request(self):
        connection,addr=super().get_request()
        try:
            # The semaphore-free accept loop must not wait for a TLS handshake.
            connection.settimeout(8)
            return self.context.wrap_socket(connection,server_side=True,do_handshake_on_connect=False),addr
        except (ssl.SSLError,OSError):
            connection.close()
            raise

    def finish_request(self,request,client_address):
        try:
            request.do_handshake()
        except (ssl.SSLError,OSError):
            return
        super().finish_request(request,client_address)


class PhoneServer:
    def __init__(self, api, app, host='127.0.0.1', port=PORT, tls_context=None, overlay=None, relay=None,*,direct_backend=None):
        if direct_backend is not None and (not relay and tls_context is None):
            raise ValueError('Direct Transfer requires the authenticated HTTPS phone companion.')
        self.direct_backend=direct_backend
        self.direct_epoch=object()
        from phone_overlay import HOST_RE,overlay_ip
        self.relay=relay
        self.relay_ready=False
        if relay:
            from phone_relay import HOST
            if (host!='127.0.0.1' or overlay or tls_context is not None or not HOST.fullmatch(relay['hostname'])
                    or not re.fullmatch('[a-f0-9]{64}',relay.get('guard','')) or not re.fullmatch('[a-f0-9]{64}',relay.get('stamp',''))
                    or relay.get('owner')!='relay-owner-'+relay.get('stamp','')):
                raise ValueError('The browser relay requires its guarded local loopback interface.')
        elif overlay:
            if (tls_context is None or host!=overlay['ip'] or not overlay_ip(host) or
                    not HOST_RE.fullmatch(overlay['hostname']) or not overlay['peers'] or
                    not all(overlay_ip(peer) and peer!=host for peer in overlay['peers'])):
                raise ValueError('Private VPN requires a verified local interface and HTTPS.')
        elif not private_ip(host):
            raise ValueError('Phone Access requires a specific loopback or private IPv4 interface.')
        self.overlay=overlay
        self.mode='relay-https' if relay else 'vpn-https' if overlay else 'lan-https' if tls_context else 'lan-http'
        self.api, self.app = api, Path(app)
        self.files = {}
        self.file_ids = {}
        self.file_stamps = {}
        self.lock = threading.RLock()
        from phone_eta import EtaSamples
        self.phone_eta=EtaSamples()
        self.dictation_lock = threading.Lock()
        self.phone_audio_edit_lock=threading.Lock()
        self.phone_image_export_lock=threading.Lock()
        self.phone_mesh_properties_lock=threading.Lock()
        self.large_chat_upload_lock=threading.Lock()
        self.pin = f'{secrets.randbelow(100_000_000):08d}'
        self.session = None
        self.session_peer = None
        self.session_bound=False
        self.session_expires = 0
        self.expires = time.monotonic() + 10 * 60
        self.attempts = deque()
        self.links = [relay['hostname']] if relay else [overlay['hostname']] if overlay else [] if IPv4Address(host).is_loopback else [host]
        self.template_api = type(api)()
        from phone_image_intent import PhoneImageIntent
        self.chat_image_intent=PhoneImageIntent()
        self.workflow_key = 'phone-workflow:' + secrets.token_hex(16)
        self.scheme = 'https' if tls_context is not None or relay else 'http'
        self.server = (_TLSPhoneHTTPServer((host,port),self.handler(),tls_context)
                       if tls_context is not None else ThreadingHTTPServer((host,port),self.handler()))
        self.server.daemon_threads = True
        self.port = self.server.server_port
        network_host=relay['hostname'] if relay else overlay['hostname'] if overlay else host
        self.hosts = {(network_host,443 if relay else self.port)}
        self.origin=f'https://{network_host}|{relay["owner"]}' if relay else f'{self.scheme}://{network_host}:{self.port}'
        self.pairings=None
        if relay or tls_context is not None and getattr(tls_context,'phone_remember_trusted',False):
            try:
                from phone_pairings import Pairings
                self.pairings=Pairings()
            except (OSError,ValueError):pass
        self.resumes=deque()
        self.device_request=None
        self.device_requests=deque()
        self.phone_model_scope=None
        self.listener = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.listener.start()

    def _invalidate_direct(self):
        self.direct_epoch=object()
        if self.direct_backend is not None:self.direct_backend.invalidate()

    def _expire_session(self, now):
        if self.session is not None and now >= self.session_expires:
            self._invalidate_direct()
            self.session = None
            self.session_expires = 0
            self.files.clear()
            self.file_ids.clear()
            self.file_stamps.clear()

    def access(self, key, peer=None):
        with self.lock:
            self._expire_session(time.monotonic())
            return (self.session is not None and (not (getattr(self,'overlay',None) or getattr(self,'relay',None) or getattr(self,'session_bound',False)) or peer==self.session_peer)
                    and hmac.compare_digest(key.encode(), self.session.encode()))

    def direct_availability(self):
        # Available means the local verified helper is configured for this running
        # link; it does not imply a peer has connected or any file was transferred.
        ready = self.direct_backend is not None and (not self.relay or self.relay_ready)
        return {'direct_download':ready,
                'direct_download_max_bytes':self.direct_backend.file_limit if ready else 0}

    def status(self):
        with self.lock:
            self._expire_session(time.monotonic())
            try:until=self.pairings.expiry(self.origin) if self.pairings else 0
            except (OSError,ValueError):until=0
            return {'running': not self.relay or self.relay_ready, 'paired': self.session is not None,
                    'remember_available':self.pairings is not None,'remembered':bool(until),'remember_until':until,
                    'code':self.pin if (not self.relay or self.relay_ready) and time.monotonic()<self.expires and self.session is None else '',
                    'encrypted': self.scheme=='https','mode':self.mode,**self.direct_availability(),
                    'urls': ([f'https://{self.relay["hostname"]}/'] if self.relay_ready else []) if self.relay else
                            [f'{self.scheme}://{ip}:{self.port}/' for ip in self.links]}

    def _device_request_enabled(self):
        return self.mode=='lan-https' and self.pairings is not None and self.scheme=='https' and not self.relay and not self.overlay

    def _fresh_device_window(self,now):
        self._expire_session(now)
        if not self._device_request_enabled() or self.session is not None or now>=self.expires:
            return False
        # Do not permit this alternate enrollment to replace a remembered
        # browser. The owner can explicitly revoke it on the desktop first.
        try:return not self.pairings.expiry(self.origin)
        except (OSError,ValueError):return False

    def _pending_device(self,now):
        record=self.device_request
        if record is not None and (now>=record['expires'] or not self._fresh_device_window(now)):
            self.device_request=None
            return None
        return record

    @staticmethod
    def _device_token_matches(record,token,peer):
        import hashlib
        return (record is not None and isinstance(token,str) and len(token)<=80 and isinstance(peer,str)
                and hmac.compare_digest(peer,record['peer'])
                and hmac.compare_digest(hashlib.sha256(token.encode('utf-8')).digest(),record['digest']))

    def request_device(self,token,peer,remember):
        import hashlib
        now=time.monotonic()
        with self.lock:
            if not self._device_request_enabled() or not isinstance(peer,str) or not private_ip(peer):
                raise ValueError('PC approval is unavailable. Use the current trusted connection or ask the owner to restart Phone Access.')
            if type(remember) is not bool:raise ValueError('Choose whether to remember this phone.')
            existing=self.device_request
            if self._device_token_matches(existing,token,peer):
                existing=self._pending_device(now)
                if existing:return {'state':'pending','phrase':existing['phrase'],'expires_seconds':max(1,int(existing['expires']-now))},None
            while self.device_requests and now-self.device_requests[0]>60:self.device_requests.popleft()
            if len(self.device_requests)>=3:raise ValueError('Too many device requests. Wait one minute before trying again.')
            self.device_requests.append(now)
            if not self._fresh_device_window(now):raise ValueError('PC approval is unavailable. Ask the owner to restart or revoke the remembered phone connection.')
            if self._pending_device(now):raise ValueError('A device request is already being reviewed on the PC. Wait or use the pairing code.')
            nonce=secrets.token_urlsafe(32)
            phrase=secrets.choice(('Blue','Silver','Violet','Amber','Indigo','Cyan','Jade','Ruby'))+' '+secrets.choice(('Orbit','Comet','Star','Nova','Moon','Nebula','Horizon','Cloud'))+' '+str(100+secrets.randbelow(900))
            expiry=min(now+DEVICE_REQUEST_TTL,self.expires)
            self.device_request={'id':secrets.token_hex(16),'digest':hashlib.sha256(nonce.encode('utf-8')).digest(),'phrase':phrase,
                                 'peer':peer,'remember':remember,'expires':expiry,'status':'pending','claims':deque()}
            return {'state':'pending','phrase':phrase,'expires_seconds':max(1,int(expiry-now))},nonce

    def pending_device_requests(self):
        now=time.monotonic()
        with self.lock:
            record=self._pending_device(now)
            if record is None or record['status']!='pending':return []
            return [{'id':record['id'],'phrase':record['phrase'],'expires_seconds':max(1,int(record['expires']-now))}]

    def approve_device_request(self,ident,approve):
        # Called by the native desktop owner's explicit approval UI only.
        # HTTP has no approval endpoint, and this does not create a session.
        if not isinstance(ident,str) or not re.fullmatch('[0-9a-f]{32}',ident) or type(approve) is not bool:return False
        with self.lock:
            record=self._pending_device(time.monotonic())
            if record is None or record['status']!='pending' or not hmac.compare_digest(ident,record['id']):return False
            record['status']='approved' if approve else 'denied'
            return True

    def claim_device(self,token,peer,cancel=False):
        now=time.monotonic()
        with self.lock:
            record=self.device_request
            if not self._device_token_matches(record,token,peer) or self._pending_device(now) is None:
                return {'state':'expired'},None,None
            if cancel:
                self.device_request=None
                return {'state':'canceled'},None,None
            claims=record['claims']
            while claims and now-claims[0]>60:claims.popleft()
            if len(claims)>=40:return {'state':'wait'},None,None
            claims.append(now)
            if record['status']=='pending':return {'state':'pending','phrase':record['phrase'],'expires_seconds':max(1,int(record['expires']-now))},None,None
            if record['status']=='denied':
                self.device_request=None
                return {'state':'denied'},None,None
            if record['status']!='approved':return {'state':'expired'},None,None
            # Consume the approved capability before issuing any session.
            # All normal access/remembered/revocation checks remain in place.
            remember=record['remember']
            self.device_request=None
            long_token=self.pairings.issue(self.origin,peer) if remember else None
            self.session_peer=peer;self.session_bound=True
            self._invalidate_direct()
            self.session=secrets.token_urlsafe(32)
            self.session_expires=now+SESSION_SECONDS
            self.expires=0
            self.files.clear();self.file_ids.clear();self.file_stamps.clear()
            return {'state':'paired','paired':True,'remembered':bool(long_token)},self.session,long_token

    def stop(self):
        with self.lock:
            self.device_request=None
            self._invalidate_direct()
            self.session = None
            self.session_expires = 0
            self.expires = 0
            self.files.clear()
            self.file_ids.clear()
            self.file_stamps.clear()
        self.server.shutdown()
        self.server.server_close()
        if self.direct_backend is not None:self.direct_backend.close()

    def pair(self, pin, peer=None, remember=False):
        now = time.monotonic()
        with self.lock:
            while self.attempts and now - self.attempts[0] > 60:
                self.attempts.popleft()
            if len(self.attempts) >= 8:
                raise ValueError('Too many attempts. Wait one minute and try again.')
            self.attempts.append(now)
            self._expire_session(now)
            if self.session is not None or now >= self.expires:
                raise ValueError('Start Phone Access again on the PC to get a fresh pairing code.')
            if not isinstance(pin, str) or not re.fullmatch(r'[0-9]{8}', pin) or not hmac.compare_digest(pin, self.pin):
                raise ValueError('That pairing code did not match.')
            if self.overlay and peer not in self.overlay['peers']:raise ValueError('Unverified private network peer.')
            long_token=None
            if remember is True:
                if self.pairings is None or not isinstance(peer,str):
                    raise ValueError('Remember this device requires verified trusted HTTPS.')
                long_token=self.pairings.issue(self.origin,peer)
            elif self.pairings:self.pairings.revoke(self.origin)
            self.session_peer=peer
            self.session_bound=long_token is not None
            self._invalidate_direct()
            self.session = secrets.token_urlsafe(32)
            self.session_expires = now + SESSION_SECONDS
            self.device_request=None
            self.expires = 0  # A pairing code is single-use, even after the session expires.
            return (self.session,long_token) if remember is True else self.session

    def resume(self,key,peer):
        now=time.monotonic()
        with self.lock:
            if self.pairings is None or self.scheme!='https':return None
            while self.resumes and now-self.resumes[0]>60:self.resumes.popleft()
            if len(self.resumes)>=20:return None
            self.resumes.append(now)
            self._expire_session(now)
            if self.session is not None and peer!=self.session_peer:return None
            if self.overlay and peer not in self.overlay['peers']:return None
            remembered=self.pairings.renew(self.origin,peer,key)
            if not remembered:return None
            self.session_peer=peer
            self.session_bound=True
            self._invalidate_direct()
            self.session=secrets.token_urlsafe(32)
            self.session_expires=now+SESSION_SECONDS
            self.expires=0
            self.device_request=None
            self.files.clear();self.file_ids.clear();self.file_stamps.clear()
            return self.session,remembered

    def model_pref_scope(self, reset=False):
        from phone_pairings import model_preference_scope
        with self.lock:
            if reset or self.phone_model_scope is None:
                try:self.phone_model_scope=model_preference_scope(self.origin,reset=reset)
                except (OSError,ValueError):self.phone_model_scope=''
            return self.phone_model_scope

    def forget_device(self):
        with self.lock:
            self.device_request=None
            if self.pairings:self.pairings.revoke(self.origin)
            self.model_pref_scope(reset=True)
            self._invalidate_direct()
            self.session=None;self.session_peer=None;self.session_bound=False;self.session_expires=0
            self.pin=f'{secrets.randbelow(100_000_000):08d}'
            self.expires=time.monotonic()+600
            self.files.clear();self.file_ids.clear();self.file_stamps.clear()

    def _checked_file(self, source):
        root=self.app.resolve()/'generated'
        path=Path(source).absolute()
        if not path.is_relative_to(root) or path.resolve(strict=True)!=path or root.resolve(strict=True)!=root:
            raise ValueError('Not a generated file.')
        # Refuse both redirected folders and links that could alias private files.
        for piece in (path,*path.parents):
            if not piece.is_relative_to(root):
                break
            info=piece.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info,'st_file_attributes',0)&getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',0):
                raise ValueError('Not a regular generated file.')
        return path,self._stamp(path.stat())

    def _stamp(self,info):
        if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1:
            raise ValueError('Not an ordinary generated file.')
        return info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns

    def _forget_file(self,ident):
        old=self.files.pop(ident,None)
        self.file_stamps.pop(ident,None)
        if old is not None and self.file_ids.get(old)==ident:
            self.file_ids.pop(old,None)

    def artifact(self, source):
        from dashboard_outputs import KINDS
        try:
            path,stamp=self._checked_file(source)
        except (OSError,TypeError,ValueError):
            return None
        kind=KINDS.get(path.suffix.lower())
        if not kind:
            return None
        with self.lock:
            if self.session is None or time.monotonic()>=self.session_expires:
                return None
            ident=self.file_ids.get(path)
            if ident and self.file_stamps.get(ident)!=stamp:
                self._forget_file(ident)
                ident=None
            if not ident:
                if len(self.files)>=FILE_TICKET_LIMIT:
                    self._forget_file(next(iter(self.files)))
                ident=secrets.token_urlsafe(20)
                self.file_ids[path]=ident
                self.files[ident]=path
                self.file_stamps[ident]=stamp
        result={'kind':kind,'name':path.name,'url':'/file/'+ident,'size':stamp[2]}
        if self.direct_backend is not None:
            from rtc_direct_contract import FILE_TYPES,FILE_LIMIT
            if path.suffix.lower() in FILE_TYPES and 0<stamp[2]<=FILE_LIMIT:
                result['direct_download_size']=stamp[2]
        return result

    def open_artifact(self, ident):
        path=self.files.get(ident)
        if not path:
            return None
        try:
            path,stamp=self._checked_file(path)
            if self.file_stamps.get(ident)!=stamp:
                raise ValueError('The generated file changed.')
            stream=path.open('rb')
            try:
                if self._stamp(os.fstat(stream.fileno()))!=stamp:
                    raise ValueError('The generated file changed before opening.')
            except (OSError,ValueError):
                stream.close()
                raise
            return path,stream
        except (OSError,ValueError):
            self._forget_file(ident)
            return None

    def phone_export_visible(self, ident):
        # A previous chat's retired ticket must not grant a new format export.
        state=self.state()
        rows=[message.get('artifact') for message in state.get('messages',[])]
        rows.append(state.get('workflows',{}).get('artifact'))
        return any(isinstance(row,dict) and row.get('kind')=='Image' and row.get('url')=='/file/'+ident for row in rows)

    def phone_mesh_visible(self, ident):
        state=self.state()
        rows=[message.get('artifact') for message in state.get('messages',[])]
        rows.append(state.get('workflows',{}).get('artifact'))
        return any(isinstance(row,dict) and row.get('kind')=='3D model' and row.get('url')=='/file/'+ident for row in rows)

    def _phone_task_scope(self):
        # Dismissal is a paired view preference, not desktop administration.
        # Only known phone category records and observed owned creative jobs qualify.
        if getattr(self,'_phone_task_scope_token',None)!=self.session:
            self._phone_task_scope_token=self.session;self._phone_owned_tasks=set();self._phone_dismissed_tasks=set()
        if self.session is None:return set(),set()
        owned=self._phone_owned_tasks;dismissed=self._phone_dismissed_tasks
        try:
            record=getattr(self.api._chat(KIND),'creative_job',None)
            if isinstance(record,dict) and isinstance(record.get('id'),str) and len(owned)<2048:owned.add(record['id'])
        except (AttributeError,ValueError,RuntimeError):pass
        return owned,dismissed

    @staticmethod
    def _phone_clearable_task(row,owned):
        ident=row.get('id');section=str(row.get('section','')).split(':',1)[0]
        return isinstance(ident,str) and bool(ident) and row.get('status') in ('finished','failed','canceled') and (section in ('phone','phone-workflow') or ident in owned)

    def clear_phone_finished_tasks(self):
        owned,dismissed=self._phone_task_scope();rows=self.api.tasks();before=len(dismissed)
        for row in rows:
            if isinstance(row,dict) and self._phone_clearable_task(row,owned) and len(dismissed)<2048:dismissed.add(row['id'])
        return len(dismissed)-before

    def task_summary(self):
        from phone_eta import task_eta
        result=[]
        owned,dismissed=self._phone_task_scope()
        # Desktop hints may include private names, prompts, paths, outputs, and
        # full errors. Do not expose those to a paired phone via this view.
        for row in self.api.tasks():
            if not isinstance(row,dict):
                continue
            status=row.get('status')
            if status not in ('queued','running','finished','failed','canceled'):
                continue
            clearable=self._phone_clearable_task(row,owned)
            if clearable and row.get('id') in dismissed:continue
            section=str(row.get('section','')).split(':',1)[0]
            title=TASK_GROUPS.get(section,'Phone chat' if section=='phone' else 'Creative Studio job')
            value=row.get('percent')
            progress=round(value) if type(value) in (float,int) and 0<=value<=100 else None
            when=row.get('started_at')
            started=when if type(when) in (float,int) and 0<when<=time.time()+3600 else 0
            from engine_policy import public_route
            backend=public_route(row)
            result.append({'category':title,**({'backend':backend} if backend in ('external','native','mixed') else {}),'status':status,'percent':progress,'started_at':started,'phone_clearable':clearable,**task_eta(self.phone_eta,row,section,progress,started)})
        result.sort(key=lambda r:(r['status'] in ('running','queued'),r['started_at']),reverse=True)
        return result[:TASK_LIMIT]

    def active_task_count(self):
        # Count only task statuses from the same native inventory as desktop.
        # No names, identifiers, prompts, paths or full errors cross the bridge.
        try:
            rows=self.api.tasks()
            return sum(1 for row in rows if isinstance(row,dict) and row.get('status') in ('running','queued'))
        except Exception:return None

    @staticmethod
    def image_progress(creative, stopping=False):
        # Existing chat snapshot is scoped to the same authorized phone chat. Only
        # whitelist stages and actual measured engine stage counters, never task IDs,
        # prompts, paths, overall estimates or unrelated desktop job progress.
        if not creative.get('running') or creative.get('section') != 'image':
            return None
        raw=creative.get('generation_stage')
        stage=raw.casefold() if isinstance(raw,str) else ''
        if stopping: label='Stopping image generation'
        elif creative.get('queued'): label='Queued for the engine'
        elif creative.get('engine_waiting'): label='Waiting for the local engine'
        elif 'load' in stage: label='Loading model'
        elif any(word in stage for word in ('saving','finishing','decoding')): label='Saving image'
        elif 'generat' in stage and 'prepar' not in stage: label='Generating image'
        else: label='Preparing image'
        value=creative.get('stage_percent') if label=='Generating image' else None
        if type(value) not in (float,int) or not 0<=value<=100: value=None
        return {'stage':label,'percent':value,'stopping':bool(stopping)}

    @staticmethod
    def _phone_retry_offer(state,service,workflow_running=False):
        # The native retry implementation can reuse earlier attachment data.
        # Offer retry only for a persisted, text-only phone conversation. Never
        # regenerate a desktop-origin answer or an asset/creative/tool result.
        ident=state.get('active')
        rows=getattr(service,'messages',None) or []
        if (getattr(service,'kind',None)!='phone' or getattr(service,'project',None) or
                not isinstance(ident,str) or not re.fullmatch('[0-9a-f]{32}',ident) or
                state.get('running') or (state.get('creative') or {}).get('running') or
                getattr(service,'creative_job',None) or workflow_running or len(rows)<2):
            return None
        if any(not isinstance(row,dict) or row.get('attachment_data') or row.get('media') or row.get('attachments') for row in rows):
            return None
        user,last=rows[-2:]
        stamp=last.get('created_at')
        if (user.get('role')!='user' or not isinstance(user.get('content'),str) or not user['content'].strip() or
                last.get('role')!='assistant' or not isinstance(last.get('content'),str) or not last['content'].strip() or
                not last.get('response_model') or last.get('artifact') or last.get('creation') or
                last.get('project_proposal') or last.get('project_changes') or
                type(stamp) not in (int,float) or not 0<stamp<=253402300799):
            return None
        return {'conversation':ident,'count':len(rows),'stamp':stamp}

    def state(self):
        state = self.api.chat_status(KIND)
        from phone_chat_history import safe_phone_text
        from phone_eta import safe_token_usage
        desktop_origin=self.api._chat(KIND).kind=='chat' if hasattr(self.api._chat(KIND),'kind') else False
        messages = []
        for message in state.get('messages', []):
            row = {key: message[key] for key in ('role', 'content', 'creation') if key in message}
            if desktop_origin:
                row['content']=safe_phone_text(row.get('content'));row.pop('creation',None)
            # History.append stores the actual message creation time. Never
            # infer a timestamp from conversation updated time or message order.
            stamp=message.get('created_at')
            if type(stamp) in (int,float) and 0<stamp<=253402300799:
                row['created_at']=stamp
            work=message.get('work_seconds')
            if row.get('role')=='assistant' and type(work) in (int,float) and 0<=work<31536000:
                row['work_seconds']=work
            metrics=safe_token_usage(message.get('usage'));
            if metrics:row['usage']=metrics
            if row.get('role')=='assistant' and message.get('response_model') and isinstance(message.get('model_attribution'),str):
                row['model_attribution']=message['model_attribution'][:160]
            if row.get('creation'):
                row['creation'] = {key: row['creation'].get(key) for key in ('action','prompt')}
            # Stored phone input attachments have safe names/kinds in
            # message metadata; never send private paths or base64 source data
            # back through the state poll. Generated outputs use ticketed files.
            if not desktop_origin and row.get('role')=='user' and isinstance(message.get('media'),list):
                from phone_model_inventory import label
                media=[]
                for item in message['media'][:6]:
                    if not isinstance(item,dict) or not isinstance(item.get('name'),str):continue
                    name=item['name'].replace(chr(92),'/').rsplit('/',1)[-1]
                    kind=item.get('kind')
                    if name and kind in ('image','video','audio','document','text','archive','model','file'):
                        media.append({'name':label(name,'Attachment'),'kind':kind})
                if media:row['media']=media
            if message.get('artifact'):
                try:
                    row['artifact'] = self.artifact(self.api._generated_asset(message['artifact']['url']))
                except (ValueError, OSError):
                    pass
            messages.append(row)
        workflow = self.template_api.template_status()
        upscale=workflow.get('phone_image_upscale') is True
        if upscale and getattr(self,'phone_upscale_session',None)!=self.session:
            workflow={};upscale=False
        result = self.artifact(workflow['result']) if not workflow.get('running') and workflow.get('result') else None
        creative = state.get('creative') or {}
        from phone_eta import image_eta
        tracker=getattr(self,'chat_image_intent',None)
        note=tracker.note if tracker and tracker.session==self.session else ''
        cancel_pending=bool(tracker and tracker.session==self.session and tracker.cancel_requested and (state.get('running') or creative.get('running')))
        if tracker and not state.get('running') and not creative.get('running'):tracker.cancel_requested=False
        if cancel_pending:note='Stopping the current phone task. Waiting for the engine to acknowledge cancellation.'
        elif tracker and tracker.session==self.session and tracker.active_model and creative.get('running'):
            note='Image Studio · '+tracker.active_model+' · '+str(creative.get('message') or 'Generating image')[:160]
        # Active work time is scoped to this phone chat (never desktop tasks).
        # Queued tasks without a measured start don't invent an elapsed timer.
        working=creative if creative.get('running') else state if state.get('running') else {}
        started=working.get('started_at')
        now=time.time()
        elapsed=(max(0,now-started) if type(started) in (float,int) and 0<started<=now
                 and not working.get('queued') and not working.get('paused') else None)
        active=state.get('active')
        active=active if isinstance(active,str) and re.fullmatch('[0-9a-f]{32}',active) else None
        if active and not desktop_origin and not state.get('running') and not creative.get('running') and not workflow.get('running'):
            service=self.api._chat(KIND)
            if getattr(service,'kind',None)=='phone' and hasattr(service,'history') and not getattr(service,'creative_job',None):
                from phone_chat_history import phone_message_stamp
                expected=state.get('messages',[])
                stamp=phone_message_stamp(service.history,active,expected)
                if stamp:
                    for index,row in enumerate(messages):
                        row['management']={'conversation':active,'stamp':stamp,'index':index,'can_edit':row.get('role')=='user','following':len(messages)-index-1}
        retry_offer=self._phone_retry_offer(state,self.api._chat(KIND),bool(workflow.get('running')))
        return {'active_chat':active,'desktop_origin':desktop_origin,'retry_offer':retry_offer,'chat_model':('desktop-only' if str(state.get('chat_model','')).startswith('openai-local:') else state.get('chat_model')),'messages':messages, 'partial':('' if state.get('project') and state.get('running') and not state.get('phone_plain') else safe_phone_text(state.get('partial',''))) if desktop_origin else state.get('partial',''),
                'chat_work_elapsed_seconds':elapsed,
                'active_task_count':self.active_task_count(),
                'image_progress':image_eta(self.phone_eta,creative,self.image_progress(creative, bool(tracker and tracker.session==self.session and getattr(tracker,'cancel_requested',False)))),
                'running':bool(state.get('running') or creative.get('running')),
                'creative_running':bool(creative.get('running')), 'cancel_pending':cancel_pending,
                'usage':safe_token_usage(state.get('usage'),state.get('tokens_per_second')),'status':note or (creative.get('message') if creative.get('running') or not state.get('running') and creative else state.get('message')),
                'workflows':{'running':bool(workflow.get('running')), 'status':workflow.get('message'), 'artifact':result,'image_upscale':upscale}}

    def workflows(self):
        service = self.template_api._templates()
        base = service.root / 'ComfyUI_windows_portable/ComfyUI/models'
        return {row['id']: row for row in service.entries
                if row['source_verified'] and row['id']!='nemotron-labs-image-30b-a3b' and not row.get('pixel_runtime') and all(
                    (base / item['directory'] / item['destination_name']).is_file()
                    for item in row['template_files'])}

    def image_edit_models(self,catalog_rows=None):
        source=getattr(self.api,'chat_image_edit_models',None)
        reuse=getattr(self.api,'_installed_models',None)
        if catalog_rows is not None and callable(reuse):
            source=lambda:reuse('Images',catalog_rows=catalog_rows)
        if not callable(source):return []
        from phone_model_inventory import choice
        return [item for row in source() if isinstance(row,dict) and row.get('id') in PHONE_NATIVE_IMAGE_EDIT
                and not any(row.get(flag) for flag in ('setup_required','hardware_blocked','hardware_ineligible'))
                and (item:=choice(row))]

    def phone_hardware_summary(self):
        """Read-only paired-PC resource metrics, never raw hardware inventory."""
        import math,time,re
        now=time.monotonic()
        old=getattr(self,'_phone_resource_cache',None)
        if old and now-old[0]<3:return old[1]
        loader=getattr(self.api,'dashboard_resources',None)
        try:data=loader() if callable(loader) else {}
        except (OSError,RuntimeError,ValueError,TypeError):data={}
        if not isinstance(data,dict):data={}
        def num(value,maximum,minimum=0):
            return round(value,1) if type(value) in (int,float) and math.isfinite(value) and minimum<=value<=maximum else None
        h=data.get('hardware') or {}
        if not isinstance(h,dict):h={}
        raw=h.get('live_vram') or []
        gpus=[]
        for card in (raw[:4] if isinstance(raw,list) else []):
            if not isinstance(card,dict):continue
            name=card.get('name')
            if not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9 .()+_-]{1,80}',name):name='GPU'
            total=num(card.get('total_gb'),1024);used=num(card.get('used_gb'),1024)
            if used is not None and total is not None and used>total:used=None
            gpus.append({'name':name,'used_gib':used,'total_gib':total,
                'utilization':num(card.get('utilization'),100),'temperature_c':num(card.get('temperature_c'),150,-20)})
        ram=data.get('ram') or {};storage=data.get('storage') or {};temp=h.get('temperatures') or {}
        if not isinstance(ram,dict):ram={}
        if not isinstance(storage,dict):storage={}
        if not isinstance(temp,dict):temp={}
        rt=num(ram.get('total_gb'),100000);ru=num(ram.get('used_gb'),100000)
        if ru is not None and rt is not None and ru>rt:ru=None
        free=storage.get('free');free=num(free/1024**3,10000000) if type(free) in (int,float) else None
        result={'available':bool(data),'gpus':gpus,'cpu_percent':num(data.get('cpu_percent'),100),
                'cpu_temperature_c':num(temp.get('cpu'),150,-20),'ram_used_gib':ru,'ram_total_gib':rt,'storage_free_gib':free}
        self._phone_resource_cache=(now,result)
        return result

    def image_edit_actions(self):
        if not callable(getattr(self.api,'chat_image_action',None)):
            return []
        actions=['resize','edit','remove'] if self.image_edit_models() else ['resize']
        if callable(getattr(self.api,'phone_cpu_background_available',None)) and self.api.phone_cpu_background_available():actions.append('background-cpu')
        if callable(getattr(self.api,'_studio_background_ready',None)) and self.api._studio_background_ready():actions.append('background')
        # The phone has its own built-in template service, not the desktop's
        # editing input selection or mutable saved workflow.
        try:
            service=self.template_api._templates()
            ready=getattr(service,'phone_upscale_ready',None)
            if callable(ready) and ready():actions.append('upscale')
        except (AttributeError,ValueError,OSError,RuntimeError):pass
        return actions

    def image_edit(self,data):
        import base64
        import binascii
        import io
        from PIL import Image
        action=data.get('action')
        if action not in self.image_edit_actions():
            raise ValueError('Choose an available Image Editing action.')
        options={}
        if action=='resize':
            width,height=data.get('width'),data.get('height')
            if any(type(v) is not int or not 1<=v<=4096 for v in (width,height)) or width*height>PHONE_IMAGE_PIXELS:
                raise ValueError('Choose dimensions from 1 to 4096 pixels and up to 16 megapixels.')
            options.update(width=width,height=height)
        elif action in {'edit','remove'}:
            prompt,model=data.get('prompt',''),data.get('model',self.phone_model_preferences(data).get('image-edit',{}).get('image'))
            if not isinstance(prompt,str) or len(prompt.strip())>1800 or action=='edit' and not prompt.strip():
                raise ValueError('Describe the edit in up to 1,800 characters.')
            if set(data)-{'action','file','prompt','model','mask'}:
                raise ValueError('Choose an image, installed model and optional selection.')
            if not isinstance(model,str) or model not in {row['id'] for row in self.image_edit_models()}:
                raise ValueError('Choose a supported installed image editing model.')
            options.update(prompt=prompt.strip(),model=model)
        file=data.get('file')
        if not isinstance(file,dict) or not isinstance(file.get('name'),str) or not isinstance(file.get('data'),str):
            raise ValueError('Choose a PNG, JPEG or WebP image from your phone.')
        suffix=Path(file['name'][:512]).suffix.lower()
        accepted={'.png':('data:image/png;base64','PNG'),'.jpg':('data:image/jpeg;base64','JPEG'),
                  '.jpeg':('data:image/jpeg;base64','JPEG'),'.webp':('data:image/webp;base64','WEBP')}
        mime,separator,payload=file['data'].partition(',')
        if not separator or suffix not in accepted or mime.lower()!=accepted[suffix][0] or len(payload)>((PHONE_IMAGE_INPUT_BYTES+2)//3)*4:
            raise ValueError('Choose a supported PNG, JPEG or WebP image up to 12 MB.')
        try:
            content=base64.b64decode(payload,validate=True)
            if not content or len(content)>PHONE_IMAGE_INPUT_BYTES:raise ValueError('Size')
            with Image.open(io.BytesIO(content),formats=('PNG','JPEG','WEBP')) as picture:
                if (picture.format!=accepted[suffix][1] or picture.width*picture.height>PHONE_IMAGE_PIXELS
                        or max(picture.size)>8192 or getattr(picture,'is_animated',False)):
                    raise ValueError('Unsupported image')
                dimensions=picture.size
                picture.verify()
            # Read EXIF separately: PNG getexif may load pixels, so verify first.
            normalized_dimensions=dimensions
            if 'mask' in data or action=='remove':
                with Image.open(io.BytesIO(content),formats=('PNG','JPEG','WEBP')) as picture:
                    normalized_dimensions=dimensions[::-1] if picture.getexif().get(274,1) in {5,6,7,8} else dimensions
        except (OSError,ValueError,binascii.Error,Image.DecompressionBombError):
            raise ValueError('Choose a valid non-animated PNG, JPEG or WebP image up to 16 megapixels.') from None
        if 'mask' in data or action=='remove':
            if action not in {'edit','remove'}:
                raise ValueError('Selections are only supported for AI edit or object removal.')
            if set(file)!={'name','data'}:
                raise ValueError('Choose one image from your phone.')
            if normalized_dimensions[0]*normalized_dimensions[1]>PHONE_IMAGE_MASK_PIXELS or max(normalized_dimensions)>3072:
                raise ValueError('For selected edits choose an image up to 4 megapixels and 3072 pixels per side.')
            mask=data.get('mask')
            prefix='data:image/png;base64,'
            if not isinstance(mask,str) or not mask.startswith(prefix) or len(mask)>len(prefix)+((PHONE_IMAGE_MASK_BYTES+2)//3)*4:
                raise ValueError('Brush or select an object first; the selection must be a PNG mask under 1.5 MB.')
            try:
                raw=base64.b64decode(mask[len(prefix):],validate=True)
                if not raw or len(raw)>PHONE_IMAGE_MASK_BYTES:raise ValueError('Mask size')
                with Image.open(io.BytesIO(raw),formats=('PNG',)) as selection:
                    if (selection.size!=normalized_dimensions or selection.mode!='RGBA' or getattr(selection,'is_animated',False)
                            or selection.getexif().get(274,1)!=1):
                        raise ValueError('Mask dimensions or alpha')
                    selection.load()
                    alpha=selection.getchannel('A')
                    lo,hi=alpha.getextrema()
                    if hi==0 or lo!=0:raise ValueError('Select only the region to change.')
                    # Re-encode the verified alpha with uniform RGB; no metadata,
                    # extra frames or arbitrary mask data reaches the desktop engine.
                    canonical=Image.new('RGBA',selection.size,(255,255,255,0));canonical.putalpha(alpha)
                    output=io.BytesIO();canonical.save(output,'PNG')
                    if output.tell()>PHONE_IMAGE_MASK_BYTES:raise ValueError('Mask size')
                    options['mask']=prefix+base64.b64encode(output.getvalue()).decode('ascii')
            except (OSError,ValueError,binascii.Error,Image.DecompressionBombError):
                raise ValueError('Draw a nonempty selection inside the image. The transparent PNG mask must match the source dimensions.') from None
        if action=='upscale':
            if dimensions[0]*dimensions[1]>1_000_000 or max(dimensions)>2048:
                raise ValueError('Choose an image up to 1 megapixel and 2048 pixels per side for 4x upscaling.')
            # No arbitrary model, paths, settings, or workflow IDs can enter
            # this narrow endpoint. Reuse the exact built-in 4x recipe.
            if set(data)!={'action','file'} or set(file)!={'name','data'}:
                raise ValueError('Choose a single image for Real-ESRGAN x4.')
            service=self.api._chat(KIND)
            with service.lock:
                template=self.template_api._templates()
                if service.state.get('running') or getattr(service,'creative_job',None) or template.state.get('running'):
                    raise ValueError('Wait for the current phone task to finish.')
                self.phone_upscale_session=self.session
                return template.start('media-real-esrgan','',{'preset':'Balanced'},queue_key=self.workflow_key,builtin_only=True,phone_upscale_input=content)
        # Scope the reference to the separate phone conversation. Caller cannot
        # provide desktop paths, existing attachments, URLs or workflow IDs.
        # Only the exact bounded, re-encoded mask above may reach the edit adapter.
        service=self.api._chat(KIND)
        with service.lock:
            if service.state.get('running') or getattr(service,'creative_job',None):
                raise ValueError('Wait for the current phone task to finish.')
            ident=self.api.chat_add_attachment('Phone reference'+suffix,payload,KIND)['id']
            try:
                return self.api.chat_image_action({'attachment':ident},action,options,
                                                  kind=KIND,conversation=service.active)
            except (OSError,ValueError,RuntimeError):
                raise ValueError('Creative Studio could not start this edit. Check the Image Studio status on your PC.') from None
            finally:
                self.api.chat_remove_attachment(ident,KIND)

    def catalog_model_rows(self):
        fetch=getattr(self.api,'catalog_models',None)
        return fetch() if callable(fetch) else []

    def options(self, action, catalog_rows=None, templates=None):
        from phone_model_inventory import select_options
        if action=='voice-design':
            rows=self.options('voice',catalog_rows,templates)
            return {**rows,'media':[r for r in rows['media'] if 'design' in r.get('voice_tasks',[]) and r.get('supports_delivery') is True]}
        if action=='chat':return {'model':self.available_chat_models()}
        if action=='vision':return {'model':self.available_vision_models()}
        if action=='transcription':
            getter=getattr(self.api,'chat_generation_choices',None)
            rows=getter('transcription').get('media',[]) if callable(getter) else []
            from phone_model_inventory import choice
            return {'media':[item for row in rows if row.get('id') in {'whisper-tiny-en','faster-whisper-turbo'} and (item:=choice(row))]}
        if action == 'image-edit':
            return {'image':self.image_edit_models(catalog_rows)}
        if action == 'workflow':
            return {'media':[{key: row[key] for key in ('id','name','category')} for row in self.workflows().values()]}
        if action not in ACTIONS:
            raise ValueError('Choose a creative tool.')
        reuse=getattr(self.api,'_chat_generation_choices',None)
        choices=(reuse(action,catalog_rows) if catalog_rows is not None and callable(reuse)
                 else self.api.chat_generation_choices(action))
        templates=self.workflows() if templates is None else templates
        # Only the exact shipped FLUX.2 text-to-image GGUF recipe can use
        # the optional Pixel runtime. The native dispatch is builtin_only,
        # uses its fixed graph/port and rejects saved or uploaded graphs.
        # Never put this in the generic phone workflow runner.
        if action in {'image','text-to-3d'}:
            service=self.template_api._templates()
            ident='pixel-image-klein-gguf'
            row=next((r for r in service.entries if r.get('id')==ident and r.get('category')=='Images' and
                      r.get('template')==ident+'.json' and r.get('source_verified') is True and r.get('pixel_runtime') is True),None)
            files=row.get('template_files') if row else None
            base=service.root/'ComfyUI_windows_portable/ComfyUI/models'
            runtime=service.root/'PixelBackends/runtime-ready.json'
            py=service.root/'Runtimes/pixel-comfy/Scripts/python.exe'
            if files and runtime.is_file() and py.is_file() and all((base/f['directory']/f['destination_name']).is_file() for f in files):
                templates={**templates,ident:row}
        selected=select_options(action,choices,templates,self.catalog_model_rows() if catalog_rows is None and
                                action in {'music','image-to-3d','voice'} else catalog_rows or [])
        # Only these reviewed, native single-view pipelines consume the
        # desktop mesh preset and optional extra-texture settings. Other
        # model types retain their baked-in settings and never accept them.
        if action in {'text-to-3d','image-to-3d'}:
            native={'pixal','pixal-gguf','trellis','trellis-gguf','hy3d20','hy3d21'}
            eligible=[row for row in selected['mesh'] if row['id'] in native]
            if eligible:
                textures=[{'id':'none','name':'No extra texturing'}]
                getter=getattr(self.api,'pixel_models',None)
                try:
                    ready={row['id'] for row in getter() if isinstance(row,dict) and row.get('id') in
                           {'ultratex-gguf','ultratex-standard'} and row.get('installed') is True
                           and row.get('runtime_ready') is True} if callable(getter) else set()
                except (TypeError,ValueError,RuntimeError,OSError,KeyError):ready=set()
                for ident,name in (('ultratex-gguf','UltraTex GGUF'),('ultratex-standard','UltraTex Standard')):
                    if ident in ready:textures.append({'id':ident,'name':name})
                for row in eligible:
                    row['mesh_controls']={'presets':['Fast','Balanced','Quality'],'textures':textures}
        if action=='video' and selected['media']:
            compatible=[]
            service=self.template_api._templates()
            for item in selected['media']:
                entry=templates.get(item['id'][9:])
                if not entry:continue
                try:graph=service.graph(entry,builtin_only=True)
                except (OSError,ValueError,RuntimeError,KeyError):continue
                slots=[(ident,node['class_type']) for ident,node in graph.items()
                       if node['class_type'] in {'LoadImage','LoadVideo','LoadAudio','VHS_LoadVideo'}]
                if len(slots)>1 or any(kind!='LoadImage' for _,kind in slots):continue
                item['reference_allowed']=bool(slots)
                item['reference_required']=bool(slots and slots[0][0]!='studio-reference')
                compatible.append(item)
            selected['media']=compatible
        return selected

    def phone_chats(self):
        from phone_model_inventory import label
        service=self.api._chat(KIND)
        with service.lock:
            from phone_chat_history import rows
            protected=self._phone_protected_chat_ids(service)
            return {'active':service.active,'chats':[{'id':row['id'],'title':label(row['title'],'Saved chat'),'source':row.get('source','phone'),'pinned':row.get('pinned') is True,'deletable':row['id'] not in protected} for row in rows(service.history,include_desktop=True)][:250]}

    def _phone_chat_services(self,service):
        # Include both desktop routes, even if a different shared record is
        # currently visible. Never delete a record held in a live Chat object.
        services=[]
        for item in (service,getattr(self.api,'phone_service',None),getattr(self.api,'chat_service',None),getattr(self.api,'desktop_shared_chat',None)):
            if item is not None and all(item is not known for known in services):services.append(item)
        return services

    def _phone_protected_chat_ids(self,service):
        return {item.active for item in self._phone_chat_services(service) if getattr(item,'active',None)}

    def delete_phone_chat(self,data):
        from contextlib import ExitStack
        from phone_chat_history import _ident,rows
        if not isinstance(data,dict) or set(data)!={'id','confirmed'} or data.get('confirmed') is not True:
            raise ValueError('Confirm deletion of exactly one saved chat.')
        ident=_ident(data['id'])
        current=self.api._chat(KIND)
        guard=self.api._chat_route_guard() if hasattr(self.api,'_chat_route_guard') else current.lock
        with guard:
            current=self.api._chat(KIND)
            services=self._phone_chat_services(current)
            with ExitStack() as locks:
                for item in sorted(services,key=id):locks.enter_context(item.lock)
                if any(item.state.get('running') or getattr(item,'creative_job',None) for item in services) or self.template_api.template_status().get('running'):
                    raise ValueError('Wait for the current chat or workflow task before deleting chats.')
                if ident in self._phone_protected_chat_ids(current):
                    raise ValueError('Switch away from this chat on the phone and PC before deleting it.')
                if ident not in {row['id'] for row in rows(current.history,include_desktop=True)}:
                    raise ValueError('Choose an existing saved chat from phone history.')
                # Both devices share this one history database; delete only the
                # conversation and its dependent history, not generated files,
                # desktop project folders, or any separate continuation.
                current.history.delete(ident)
                if current.history.conversation_kind(ident) is not None:
                    raise ValueError('The chat could not be deleted. Try again.')
                return {'deleted':ident,**self.phone_chats()}


    def organize_phone_chat(self,data):
        from contextlib import ExitStack
        from phone_chat_history import _ident,rows
        if not isinstance(data,dict) or set(data) not in ({'id','title'},{'id','pinned'}):
            raise ValueError('Choose a saved chat and one change.')
        ident=_ident(data['id'])
        title=pinned=None
        if 'title' in data:
            if not isinstance(data['title'],str):raise ValueError('Enter a chat title.')
            title=' '.join(data['title'].split())
            if not 1<=len(title)<=80:raise ValueError('Enter a chat title of 1 to 80 characters.')
        else:
            pinned=data['pinned']
            if type(pinned) is not bool:raise ValueError('Choose Pin or Unpin.')
        current=self.api._chat(KIND)
        guard=self.api._chat_route_guard() if hasattr(self.api,'_chat_route_guard') else current.lock
        with guard:
            current=self.api._chat(KIND)
            services=self._phone_chat_services(current)
            with ExitStack() as locks:
                for item in sorted(services,key=id):locks.enter_context(item.lock)
                if any(item.state.get('running') or getattr(item,'creative_job',None) for item in services):
                    raise ValueError('Wait for the current chat task before changing chat history.')
                if ident not in {row['id'] for row in rows(current.history,include_desktop=True)}:
                    raise ValueError('Choose an existing saved chat from phone history.')
                current.history.organize(ident,title,pinned)
                updated=next((row for row in rows(current.history,include_desktop=True) if row['id']==ident),None)
                if not updated or title is not None and updated['title']!=title or pinned is not None and updated['pinned']!=pinned:
                    raise ValueError('The chat change was not confirmed. Try again.')
                return {'updated':ident,**self.phone_chats()}

    def change_phone_message(self,data):
        from contextlib import ExitStack
        from phone_chat_history import _ident,change_phone_message
        if not isinstance(data,dict) or data.get('confirmed') is not True or data.get('action') not in ('edit','delete'):
            raise ValueError('Confirm the exact message change.')
        keys={'conversation','index','stamp','action','confirmed'}
        if set(data)!=(keys|{'content'} if data['action']=='edit' else keys):
            raise ValueError('Confirm one message change.')
        ident=_ident(data['conversation'])
        current=self.api._chat(KIND)
        guard=self.api._chat_route_guard() if hasattr(self.api,'_chat_route_guard') else current.lock
        with guard:
            current=self.api._chat(KIND)
            services=self._phone_chat_services(current)
            with ExitStack() as locks:
                for item in sorted(services,key=id):locks.enter_context(item.lock)
                if current.active!=ident or current.kind!='phone':
                    raise ValueError('Open the original phone text conversation first.')
                if any(item.state.get('running') or getattr(item,'creative_job',None) for item in services) or self.template_api.template_status().get('running'):
                    raise ValueError('Wait for the current chat or workflow task before changing messages.')
                result=change_phone_message(current.history,ident,data['index'],data['stamp'],data['action'],data.get('content'))
                if current.select(ident)!='Ready':raise ValueError('Refresh the chat to see the change.')
                self.chat_image_intent.reset()
                return {'conversation':ident,'index':data['index'],'action':data['action'],**result,'state':self.state()}

    def available_vision_models(self):
        # Native vision capability is verified by the installed Ollama adapter.
        # Never expose a vision choice simply because a catalog entry claims it.
        from phone_model_inventory import choice
        known={r['id']:r for r in self.available_chat_models()}
        getter=getattr(self.api,'chat_generation_choices',None)
        if not callable(getter):return []
        out=[]
        for row in getter('vision').get('media',[]):
            if not isinstance(row,dict):continue
            tag=row.get('id')
            if not isinstance(tag,str):continue
            ident=tag if tag.startswith('ollama:') else 'ollama:'+tag
            if ident in known and ident not in {r['id'] for r in out}:out.append(known[ident])
        return out

    @staticmethod
    def phone_model_preferences(data):
        from phone_model_inventory import identifier
        valid={'chat':{'model'},'vision':{'model'},'image':{'image'},'image-edit':{'image'},
               'text-to-3d':{'image','mesh'},'image-to-3d':{'mesh'},'music':{'media'},'voice':{'media'},'video':{'media'},'voice-design':{'media'}}
        prefs=data.get('model_preferences',{})
        if not isinstance(prefs,dict) or set(prefs)-set(valid):raise ValueError('Choose valid phone model categories.')
        result={}
        for action,slots in prefs.items():
            if not isinstance(slots,dict) or set(slots)-valid[action]:raise ValueError('Choose a valid phone model slot.')
            result[action]={}
            for key,model in slots.items():
                if not isinstance(model,str) or (model and not identifier(model)):
                    raise ValueError('Choose a compatible installed phone model.')
                if model:result[action][key]=model
        return result

    def model_inventory(self):
        from phone_model_inventory import Ready,inventory
        rows=self.catalog_model_rows()
        # Standalone desktop refinement/texturing remains PC-only. The
        # phone offers separate model-aware extra texture choices for native 3D jobs.
        # Project read-only status from the same native desktop registries,
        # not from a mutable phone preference or a guessed model name.
        desktops=[]
        fetch=getattr(self.api,'catalog_models',None)
        if callable(fetch):
            try:
                for row in fetch(include_refiners=True):
                    if isinstance(row,dict) and row.get('id') in {'hi3d-1.0','pixelartistry-direct3d-v3'}:
                        desktops.append({**row,'reference_only':True,'source_verified':True,'install_enabled':row.get('install_enabled',True)})
            except (TypeError,ValueError,RuntimeError,OSError):pass
        pixel_models=getattr(self.api,'pixel_models',None)
        if callable(pixel_models):
            try:
                for row in pixel_models():
                    if isinstance(row,dict) and row.get('id') in {'ultratex-gguf','ultratex-standard'}:
                        desktops.append({'id':row['id'],'name':row.get('name'),'category':'Texturing','installed':row.get('installed') is True and row.get('runtime_ready') is True,
                                         'source_verified':True,'install_enabled':True,'reference_only':True})
            except (ValueError,RuntimeError,OSError):pass
        supra=getattr(self.api,'supratex_status',None)
        if callable(supra):
            try:
                status=supra(include_setup=True)
                desktops.append({'id':'supratex','name':'SupraTex','category':'Texturing','installed':status.get('connected') is True,
                                 'source_verified':True,'install_enabled':status.get('can_install') is True,'reference_only':True})
            except (TypeError,ValueError,RuntimeError,OSError):pass
        templates=self.workflows()
        actions={action:self.options(action,rows,templates) for action in sorted(ACTIONS|{'image-edit'})}
        chat=self.available_chat_models()
        ready=Ready()
        for action,options in actions.items():
            for key,items in options.items():ready.add(items,action,key)
        actions['chat']={'model':chat}
        actions['vision']={'model':self.available_vision_models()}
        ready.add(chat,'chat','model')
        ready.add(actions['vision']['model'],'vision','model')
        items,counts=inventory([*desktops,*rows],ready)
        items=[item for item in items if item['status']=='ready'];counts={key:sum(item['status']==key for item in items) for key in ('ready','desktop-only','setup-required','unavailable')};counts.update(installed=len(items),total=len(items))
        from phone_model_inventory import quantization_metadata,effort_metadata
        installed_ids={r['id'] for r in chat}
        quantizations=[]
        for row in self.api.chat_model_options():
            if not isinstance(row,dict) or not (meta:=quantization_metadata(row)):continue
            ident=row.get('id')
            if ident not in installed_ids:continue
            quantizations.append({**meta,**(effort_metadata(row) if ident in installed_ids else {}),'id':ident if ident in installed_ids else None,
                                  'installed':ident in installed_ids,'installable':False})
        return {'rows':items,'counts':counts,'actions':actions,'chat_quantizations':quantizations}

    def phone_catalog_install_available(self):
        # A paired plain-LAN HTTP browser can browse, but cannot remotely
        # approve PC software installation. Loopback is retained for local QA.
        network_host=getattr(self,'server',None)
        loopback=bool(network_host and network_host.server_address[0]=='127.0.0.1' and not getattr(self,'relay',None))
        return bool((getattr(self,'scheme','')=='https' or loopback)
                    and callable(getattr(self.api,'catalog_plan',None)) and callable(getattr(self.api,'catalog_install',None))
                    and callable(getattr(self.api,'_catalog',None)))

    def phone_manage_catalog(self):
        from phone_model_inventory import manage_catalog_rows
        fetch=getattr(self.api,'catalog_models',None)
        rows=[]
        if callable(fetch):
            try:rows=fetch(include_refiners=True)
            except TypeError:rows=fetch()
        return {'rows':manage_catalog_rows(rows,self.phone_catalog_install_available()),
                'install_enabled':self.phone_catalog_install_available()}

    def _phone_catalog_row(self,ident):
        from phone_model_inventory import phone_install_eligible
        if not self.phone_catalog_install_available():
            raise ValueError('Use a trusted HTTPS phone connection or open Manage Models on the PC.')
        matches=[r for r in self.catalog_model_rows() if isinstance(r,dict) and r.get('id')==ident]
        if len(matches)!=1 or not phone_install_eligible(matches[0]):
            raise ValueError('This model is not eligible for phone installation. Review it on the PC.')
        return matches[0]

    def _discard_phone_catalog_plan(self):
        review=getattr(self,'_phone_catalog_review',None)
        self._phone_catalog_review=None
        if review:
            # Drop only the unused desktop plan created by this phone. Never
            # touch another plan, a completed installation or a user's files.
            catalog=getattr(self.api,'_catalog',None)
            if callable(catalog):
                try:catalog().plans.pop(review['plan'],None)
                except (AttributeError,ValueError,RuntimeError,OSError):pass

    @staticmethod
    def _phone_catalog_fingerprint(plan):
        import hashlib
        description={k:v for k,v in plan.items() if k not in ('id','disk_free_bytes')}
        return hashlib.sha256(json.dumps(description,sort_keys=True,separators=(',',':')).encode('utf8')).hexdigest()

    def phone_catalog_review(self,data):
        from phone_model_inventory import phone_install_review
        if set(data)!={'id'} or not isinstance(data.get('id'),str):raise ValueError('Choose a catalog model.')
        self._discard_phone_catalog_plan()
        row=self._phone_catalog_row(data['id'])
        try:plan=self.api.catalog_plan(row['id'])
        except (ValueError,RuntimeError,OSError,PermissionError):raise ValueError('The installation plan could not be verified. Check disk space and setup in Manage Models on the PC.') from None
        # Store a phone-owned, short-lived opaque token; never accept a desktop plan id.
        if isinstance(plan,dict) and re.fullmatch(r'[a-f0-9]{32}',str(plan.get('id',''))):
            self._phone_catalog_review={'token':secrets.token_hex(16),'session':self.session,
                                         'expires':time.monotonic()+180,'model':row['id'],'plan':plan['id']}
        try:
            details=phone_install_review(row,plan)
            if self._phone_catalog_review is None:raise ValueError('The install review is unavailable.')
            self._phone_catalog_review['fingerprint']=self._phone_catalog_fingerprint(plan)
            return {**details,'ticket':self._phone_catalog_review['token']}
        except Exception:
            self._discard_phone_catalog_plan()
            raise

    def phone_catalog_start(self,data):
        if set(data)!={'ticket','approved'} or data.get('approved') is not True or not isinstance(data.get('ticket'),str):
            raise ValueError('Approve the model license and listed PC software installation explicitly.')
        review=getattr(self,'_phone_catalog_review',None)
        if (not review or review['session']!=self.session or review['expires']<time.monotonic()
                or not hmac.compare_digest(data['ticket'],review['token'])):
            raise ValueError('The install review expired. Review the model again.')
        from phone_model_inventory import phone_install_review
        self._discard_phone_catalog_plan()
        row=self._phone_catalog_row(review['model']);fresh=None
        try:
            # Rebuild the exact pinned plan to check current free space and
            # ensure no model files or runtime details changed after consent.
            fresh=self.api.catalog_plan(review['model'])
            phone_install_review(row,fresh)
            if self._phone_catalog_fingerprint(fresh)!=review['fingerprint']:
                raise ValueError('The download or setup details changed. Review the model again.')
            return self.api.catalog_install(fresh['id'],True)
        except (ValueError,RuntimeError,OSError,PermissionError):
            if isinstance(fresh,dict) and re.fullmatch(r'[a-f0-9]{32}',str(fresh.get('id',''))):
                try:self.api._catalog().plans.pop(fresh['id'],None)
                except (AttributeError,ValueError,RuntimeError,OSError):pass
            raise ValueError('The installation could not start or the review changed. Check Manage Models on the PC and review again.') from None

    def upload(self, entry, expected):
        if not isinstance(entry, dict):
            raise ValueError('Choose a file from your phone.')
        if set(entry)!={'name','data'} or not all(isinstance(entry[key],str) for key in entry):
            raise ValueError('Choose a file from your phone.')
        name=entry['name'].replace('\\','/').rsplit('/',1)[-1][:200]
        groups={'image':{'.png','.jpg','.jpeg','.webp','.gif','.bmp'},'recording':{'.wav','.mp3','.flac','.ogg','.m4a','.aac','.opus','.mp4','.mov','.m4v','.webm','.mkv'}}
        suffix=Path(name).suffix.lower()
        prefix,separator,payload=entry['data'].partition(',')
        # Some iOS Files providers return octet-stream for real media. The
        # selected suffix maps to a fixed local decoder; never accept URLs or paths.
        mime=prefix.lower()
        eligible=mime.startswith('data:image/') if expected=='image' else (mime.startswith(('data:audio/','data:video/')) or mime in {'data:application/octet-stream;base64','data:;base64'})
        if suffix not in groups.get(expected,set()) or not eligible or not separator or not mime.endswith(';base64'):
            raise ValueError('Choose a supported '+expected+' file for this phone action.')
        if not payload or len(payload)>16_000_000:raise ValueError('Choose a file under 12 MB.')
        return self.api.chat_add_attachment(name,payload,KIND)['id']

    def recording_reference(self,data,transcription=False):
        allowed={'file','model'} if transcription else {'file','authorized'}
        if set(data)!=allowed:raise ValueError('Choose a supported recording.')
        if not transcription and data.get('authorized') is not True:raise ValueError('Confirm permission to use this voice recording.')
        preferred=data.get('model') if transcription else None
        ready={row['id'] for row in self.options('transcription')['media']}
        if not ready:raise ValueError('Install a compatible transcription model on your PC first.')
        if transcription and preferred not in ready:raise ValueError('Choose an installed transcription model.')
        if not preferred:preferred='faster-whisper-turbo' if 'faster-whisper-turbo' in ready else 'whisper-tiny-en'
        ident=self.upload(data['file'],'recording')
        try:
            result=self.api.chat_use_voice_attachment(ident,KIND,preferred=preferred,local_only=True)
            self.phone_transcription_ticket=(self.session,result.get('ticket')) if transcription else None
            if not transcription:self.phone_voice_reference_ticket=(self.session,result.get('ticket'),None)
            return result
        finally:self.api.chat_remove_attachment(ident,KIND)

    def voice_profiles(self):
        """A paired owner can select active profiles; never send audio, transcript or a local path."""
        loader=getattr(self.api,'voice_audio_profiles',None)
        profiles=loader() if callable(loader) else []
        return [{'id':p['id'],'name':p['name'],'has_transcript':bool(p.get('transcript','').strip())}
                for p in profiles if p.get('authorized') is True and re.fullmatch(r'[a-f0-9]{32}',str(p.get('id','')))]

    def phone_voice_library(self):
        tool=getattr(self.api,'_voice_audio_tools',None)
        if not callable(tool):return []
        rows=tool().profile_metadata()
        return [{'id':p['id'],'name':p['name'],'has_transcript':bool(p.get('has_transcript')),'archived':bool(p.get('archived'))}
                for p in rows if re.fullmatch(r'[a-f0-9]{32}',str(p.get('id',''))) and isinstance(p.get('name'),str)]

    def edit_voice_library(self,data):
        action=data.get('action');ident=data.get('id')
        if (action not in ('rename','archive','restore') or
                set(data)!=( {'action','id','name','approved'} if action=='rename' else {'action','id','approved'}) or
                data.get('approved') is not True or not isinstance(ident,str) or not re.fullmatch(r'[a-f0-9]{32}',ident)):
            raise ValueError('Choose a voice profile and explicitly approve this change.')
        row=next((r for r in self.phone_voice_library() if r['id']==ident),None)
        if not row:raise ValueError('This voice profile is no longer available.')
        audio=self.api._voice_audio_tools()
        if action=='rename':
            audio.rename_profile(ident,data['name'])
        elif action=='archive':
            if row['archived']:raise ValueError('That voice is already archived.')
            audio.remove_profile(ident)
            # Drop only the preparation marker that belongs to this voice and
            # session. Never interrupt a queued or running synthesis.
            marker=getattr(self,'phone_voice_reference_ticket',None)
            if marker and marker[0]==self.session and marker[2]==ident:
                self.phone_voice_reference_ticket=(None,marker[1],ident)
        else:
            if not row['archived']:raise ValueError('That voice is already active.')
            audio.restore_profile(ident)
        return {'profiles':self.phone_voice_library()}

    def prepare_voice_profile(self,data):
        if set(data)!={'profile_id','authorized'} or data.get('authorized') is not True:
            raise ValueError('Confirm permission to use this saved voice.')
        ident=data['profile_id']
        profile=next((p for p in self.api.voice_audio_profiles() if p['id']==ident and p.get('authorized') is True),None)
        if not profile:raise ValueError('That saved voice is no longer available.')
        source=self.api._voice_audio_tools().resolve_reference(ident)
        transcript=profile.get('transcript','').strip()
        service=self.api._chat(KIND)
        with service.lock:
            previous=getattr(service,'voice_reference',None)
            if previous and previous['running']:raise ValueError('Wait for the current reference transcription to finish.')
            if transcript and len(transcript)<=6000:
                ticket=uuid.uuid4().hex
                service.voice_reference={'id':ticket,'running':False,'text':transcript,'reference':str(source),
                    'reference_name':profile['name'],'conversation':service.active,'message':'Saved voice ready.'}
                result=self.api.chat_voice_reference_status(ticket,KIND)
            else:
                ready={row['id'] for row in self.options('transcription')['media']}
                if not ready:raise ValueError('This saved voice needs its exact transcript. Add it in Voice Library on the PC, or install a compatible transcription model.')
                preferred='faster-whisper-turbo' if 'faster-whisper-turbo' in ready else 'whisper-tiny-en'
                result=self.api._prepare_chat_voice_reference(service,service.active,str(source),preferred,local_only=True)
            self.phone_voice_reference_ticket=(self.session,result.get('ticket'),ident)
            return result

    def save_voice_profile(self,data):
        if set(data)!={'ticket','name','authorized'} or data.get('authorized') is not True:
            raise ValueError('Name the voice and confirm permission to save and reuse it.')
        ticket=data.get('ticket')
        if not isinstance(ticket,str) or not re.fullmatch(r'[a-f0-9]{32}',ticket) or getattr(self,'phone_voice_reference_ticket',None)!=(self.session,ticket,None):
            raise ValueError('Choose and prepare a new reference recording in this phone session first.')
        service=self.api._chat(KIND)
        with service.lock:
            reference=self.api._chat_voice_reference(service,ticket)
            if reference['running'] or not reference['text'].strip():raise ValueError('Finish preparing the voice reference first.')
            audio=self.api._voice_audio_tools()
            # Only the exact prepared phone recording owned by this ticket.
            path=Path(reference['reference'])
            expected=audio.app/'generated'/'inputs'/('voice-reference-'+ticket+'.wav')
            if path!=expected:raise ValueError('Choose a new phone recording to save.')
            clip=audio._register(path)
            if len(reference['text'])>6000:raise ValueError('The reference transcript is too long. Choose a shorter recording.')
            p=audio.save_profile(clip['token'],data['name'],reference['text'],True)
            return {'id':p['id'],'name':p['name'],'has_transcript':bool(p['transcript'])}

    def recording_transcript(self,ticket):
        if not ticket or getattr(self,'phone_transcription_ticket',None)!=(self.session,ticket):
            raise ValueError('This recording does not belong to the current phone session.')
        return self.api.chat_voice_reference_status(ticket,KIND,include_text=True)

    def generate(self, data, *, preparation_only=False):
        action = data['action']
        prompt = data.get('prompt','')
        if not isinstance(prompt, str):
            raise ValueError('Enter a prompt.')
        mesh_fields={'mesh_preset','mesh_texture'}
        voice_fields={'voice_task','voice_instruction','voice_speed'}
        if voice_fields & data.keys() and action!='voice':
            raise ValueError('These voice settings are not supported for this action.')
        voice_options={}
        if 'texture_options' in data:
            raise ValueError('Choose a supported phone 3D preset and texture choice.')
        if mesh_fields & data.keys() and (action not in {'text-to-3d','image-to-3d'} or preparation_only):
            raise ValueError('These 3D settings are not supported for this action.')
        if action == 'workflow':
            ident = data['media']
            if ident not in self.workflows():
                raise ValueError('Choose an installed workflow.')
            service = self.template_api._templates()
            if service.state.get('running'):
                raise ValueError('Wait for your current workflow.')
            fields = [field for field in self.template_api.template_fields(ident,builtin_only=True) if not field['id'].startswith('_')]
            files = data.get('files',{})
            try:
                for field in fields:
                    item = files.get(field['id'])
                    if not item:
                        raise ValueError('Choose a file for ' + field['label'])
                    formats={'image':{'.png','.jpg','.jpeg','.webp','.gif'},'audio':{'.wav','.mp3','.flac'},
                             'video':{'.mp4','.webm','.mov','.avi'}}
                    if (not isinstance(item,dict) or Path(str(item.get('name',''))).suffix.lower() not in formats.get(field['kind'],set())
                            or not str(item.get('data','')).lower().startswith('data:'+field['kind']+'/')):
                        raise ValueError('Choose a supported '+field['kind']+' input.')
                    self.template_api.template_drop(ident, field['id'], item['name'], item['data'],builtin_only=True)
                return service.start(ident, prompt[:2000], {'preset':'Balanced'}, queue_key=self.workflow_key,builtin_only=True)
            finally:
                service.uploads.pop(ident, None)
        if action not in ACTIONS:
            raise ValueError('Choose a creative tool.')
        required={'image':('image',),'text-to-3d':('image','mesh'),'image-to-3d':('mesh',),
                  'music':('media',),'voice':('media',),'video':('media',)}[action]
        choices=self.options(action)
        prefs=self.phone_model_preferences(data).get(action,{})
        picked={}
        for key in required:
            ids=[row['id'] for row in choices[key]]
            model=data.get(key) if key in data else prefs.get(key,next(iter(ids),None))
            if not isinstance(model,str) or model not in ids:
                raise ValueError('Choose an installed compatible model for this phone action.')
            picked[key]=model
        mesh_options={}
        if picked.get('mesh') in ('blip512','blip1024'):
            if action!='image-to-3d' or picked['mesh']!=data.get('mesh') or preparation_only or data.get('blip_permission') is not True:
                raise ValueError('Select BLIP-3D and confirm non-commercial use for this generation.')
            mesh_options['noncommercial_confirmed']=True
            if data.get('blip_output','pbr') not in ('pbr','geometry'):raise ValueError('Unknown BLIP output.')
            mesh_options['shape_geometry']=data.get('blip_output')=='geometry'
        elif 'blip_permission' in data or 'blip_output' in data:
            raise ValueError('BLIP options require an installed BLIP model.')
        if mesh_fields & data.keys():
            # Fresh choices above are derived from actual installed models
            # and the same read-only texture status used by desktop. Do not
            # let untrusted clients send backend settings or bypass setup.
            row=next(r for r in choices['mesh'] if r['id']==picked['mesh'])
            controls=row.get('mesh_controls',{})
            preset=data.get('mesh_preset','Balanced')
            texture=data.get('mesh_texture','none')
            if not isinstance(preset,str) or preset not in controls.get('presets',[]):
                raise ValueError('Choose a supported preset for the selected installed 3D model.')
            if not isinstance(texture,str) or texture not in {r['id'] for r in controls.get('textures',[])}:
                raise ValueError('Choose an available texture option for the selected 3D model.')
            mesh_options={'preset':preset}
            if texture!='none':
                mesh_options.update(use_ultratex=True,ultratex_backend={'ultratex-gguf':'gguf','ultratex-standard':'standard'}[texture])
        if action=='voice':
            selected=next(row for row in choices['media'] if row['id']==picked['media'])
            if voice_fields & data.keys():
                if not isinstance(data.get('media'),str) or data['media']!=picked['media']:raise ValueError('Choose the exact installed voice model.')
                from voice_studio_service import validate_scoped_voice
                requested=data.get('voice_task')
                if not isinstance(requested,str):raise ValueError('Choose an explicit supported voice mode.')
                instruction=data.get('voice_instruction','')
                speed=data.get('voice_speed')
                validate_scoped_voice(selected,requested,instruction,speed,bool(data.get('voice_ticket')))
                if 'voice_speed' in data and speed is None:raise ValueError('Choose a supported speaking speed.')
                voice_options={'voice_task':requested,'voice_instruction':instruction,**({'voice_speed':speed} if speed is not None else {})}
            elif 'design' in selected.get('voice_tasks',[]) and 'tts' not in selected.get('voice_tasks',[]) and not data.get('voice_ticket'):
                raise ValueError('Open Voice Design to describe the voice first.')
            if selected.get('reference_required') and not data.get('voice_ticket'):
                raise ValueError('Choose an authorized reference recording.')
            if data.get('voice_ticket') and (data.get('voice_authorized') is not True or not (selected.get('reference_allowed') or selected.get('reference_required'))):
                raise ValueError('Choose a model that supports reference recordings and confirm permission.')
            if data.get('voice_profile'):
                if getattr(self,'phone_voice_reference_ticket',None)!=(self.session,data.get('voice_ticket'),data['voice_profile']):
                    raise ValueError('Prepare the selected saved voice in this phone session first.')
                if not any(p['id']==data['voice_profile'] for p in self.voice_profiles()):
                    raise ValueError('The saved voice is no longer available.')
            elif data.get('voice_ticket'):
                prepared=getattr(self,'phone_voice_reference_ticket',None)
                if prepared and prepared[1]==data['voice_ticket'] and (prepared[2] is not None or prepared[0]!=self.session):
                    raise ValueError('Select the saved voice that was prepared.')
        if action=='video':
            selected=next(row for row in choices['media'] if row['id']==picked['media'])
            if selected.get('reference_required') and not data.get('reference'):
                raise ValueError('Choose a reference image for this video model.')
            if selected.get('reference_allowed') is False and data.get('reference'):
                raise ValueError('This video model takes text only.')
        image_id = self.upload(data['reference'],'image') if data.get('reference') else None
        try:
            return self.api.chat_creative_start(action, prompt, image_id=image_id, kind=KIND,
                 mesh_model=picked.get('mesh'), image_model=picked.get('image'), media_model=picked.get('media'),
                 voice_reference=data.get('voice_ticket'),**voice_options,
                 **({'texture_options':mesh_options} if mesh_options else {}),
                 **({'preparation_only':True} if preparation_only else {}))
        finally:
            if image_id:
                self.api.chat_remove_attachment(image_id, KIND)

    def available_chat_models(self,model_rows=None):
        from chat_model_registry import ASSISTANT_PROFILE, ASSISTANT_TAG, ASSISTANT_NAME, ASSISTANT_DESCRIPTION, display_model
        from phone_model_inventory import choice,identifier
        installed=sorted({tag for tag in self.api.ollama_catalog_installed()
                          if isinstance(tag,str) and identifier('ollama:'+tag)},key=str.casefold)
        ids={'ollama:'+tag for tag in installed}
        if model_rows is None:model_rows=self.api.chat_model_options()
        known={item['id']:item for row in model_rows if isinstance(row,dict)
               and row.get('id') in ids and (item:=choice(row))}
        out=[known.get('ollama:'+tag) or choice({'id':'ollama:'+tag,'name':display_model(tag)}) for tag in installed]
        if ASSISTANT_TAG in installed:
            from phone_model_inventory import effort_metadata
            row=next((r for r in model_rows if isinstance(r,dict) and r.get('id')==ASSISTANT_PROFILE),{'id':ASSISTANT_PROFILE})
            out.append({'id':ASSISTANT_PROFILE,'name':ASSISTANT_NAME,'description':ASSISTANT_DESCRIPTION,**effort_metadata(row)})
        return out

    def phone_chat_picker(self):
        from phone_model_inventory import choice,identifier,label,quantization_metadata
        from chat_model_registry import ASSISTANT_PROFILE,ASSISTANT_NAME,ASSISTANT_BYTES
        rows=self.api.chat_model_options()
        installed=self.available_chat_models(rows)
        installed_ids={row['id'] for row in installed}
        choices=[];variants=[];seen=set()
        def metadata(row):
            size=row.get('bytes');size=size if type(size) is int and 0<size<10**13 else 0
            estimate=row.get('vram_estimate_bytes');estimate=estimate if type(estimate) is int and 0<estimate<10**13 else int(size*1.2+1.5*1024**3) if size else 0
            return {'bytes':size,'vram_estimate_bytes':estimate,'fit':label(row.get('fit'),'Hardware fit not measured')}
        for row in rows:
            if not isinstance(row,dict):continue
            ident=identifier(row.get('id'));key=identifier(row.get('key'));ready=ident in installed_ids
            profile=row.get('profile') is True and key==ASSISTANT_PROFILE
            if not (ready or row.get('installable') is True or profile or row.get('family')=='muse-glimmer-1.5'):continue
            if meta:=quantization_metadata(row):
                variants.append({**meta,'id':ident if ready else None,'installed':ready,'installable':row.get('installable') is True and not ready})
                continue
            if not key and not ident:continue
            uid=ident if ready else key
            if not uid or uid in seen:continue
            seen.add(uid)
            choices.append({'id':ident if ready else None,'key':key,'name':label(row.get('name')),'installed':ready,
                'installable':row.get('installable') is True and not ready,'profile':profile,'status':'Installed' if ready else label(row.get('status'),'Not installed'),**metadata(row)})
        if not any(row['profile'] for row in choices):
            choices.insert(0,{'id':ASSISTANT_PROFILE if ASSISTANT_PROFILE in installed_ids else None,'key':ASSISTANT_PROFILE,'name':ASSISTANT_NAME,'installed':ASSISTANT_PROFILE in installed_ids,'installable':False,'profile':True,'status':'Installed' if ASSISTANT_PROFILE in installed_ids else 'Set up on PC',**metadata({'bytes':ASSISTANT_BYTES})})
        for row in installed:
            if row['id'] in seen or row['id']==ASSISTANT_PROFILE or quantization_metadata(row):continue
            choices.append({'id':row['id'],'key':None,'name':row['name'],'installed':True,'installable':False,'profile':False,'status':'Installed',**metadata(row)})
        return {'installed':installed,'choices':[row for row in choices if row['installed']][:1000],'chat_quantizations':[row for row in variants if row['installed']][:40]}

    def chat_with_phone_attachments(self,data,effort):
        # Only files explicitly included in this authenticated Send request; no client
        # attachment IDs, desktop paths, remote URLs or implicit file selection.
        import base64,binascii,re
        from chat_attachments import IMAGE_TYPES,VIDEO_TYPES,TEXT_TYPES,OFFICE_TYPES,FILE_LIMIT
        from chat_model_registry import ASSISTANT_PROFILE,ASSISTANT_TAG
        files=data.get('phone_attachments')
        if not isinstance(files,list) or not 1<=len(files)<=6:raise ValueError('Choose up to six supported files.')
        if data.get('creative_action','auto')!='auto':raise ValueError('For an attached reference, use Auto Chat or the appropriate Studio reference picker.')
        text=data.get('text')
        if not isinstance(text,str) or not text.strip() or len(text)>20000:raise ValueError('Enter a message with your attachments.')
        model=data.get('model',self.phone_model_preferences(data).get('chat',{}).get('model','llm'))
        installed=self.api.ollama_catalog_installed() if model!='llm' else ()
        if model==ASSISTANT_PROFILE and ASSISTANT_TAG not in installed or model not in ('llm',ASSISTANT_PROFILE) and (not isinstance(model,str) or model not in {'ollama:'+tag for tag in installed}):raise ValueError('Choose an installed local chat model.')
        prepared=[];total=images=videos=0
        for item in files:
            if not isinstance(item,dict) or set(item)!={'name','data'} or not isinstance(item.get('name'),str) or not isinstance(item.get('data'),str):raise ValueError('Choose a file from this phone.')
            name=item['name'];suffix=Path(name).suffix.lower();prefix,sep,blob=item['data'].partition(',')
            if not 0<len(name)<=200 or '/' in name or chr(92) in name or any(ord(c)<32 for c in name) or suffix not in IMAGE_TYPES|VIDEO_TYPES|TEXT_TYPES|OFFICE_TYPES|{'.zip','.glb'} or not sep or not re.fullmatch(r'data:[a-zA-Z0-9.+/-]*;base64',prefix) or len(blob)>((FILE_LIMIT+2)//3)*4:raise ValueError('Choose a valid supported attachment under 12 MB.')
            try: size=len(base64.b64decode(blob,validate=True))
            except (ValueError,binascii.Error):raise ValueError('The selected attachment could not be decoded.') from None
            total+=size;images+=suffix in IMAGE_TYPES;videos+=suffix in VIDEO_TYPES
            if not 0<size<=FILE_LIMIT or total>24000000 or images>4 or videos>1:raise ValueError('Choose up to six files, 12 MB each, 24 MB total, at most four images and one video.')
            prepared.append((name,blob))
        prefs=self.phone_model_preferences(data)
        if images or videos:
            vision=prefs.get('vision',{}).get('model')
            if vision:
                if vision not in {r['id'] for r in self.available_vision_models()}:raise ValueError('The selected vision model is no longer available. Choose another vision model or clear its selection.')
                model=vision
        ids=[]
        try:
            for name,blob in prepared:ids.append(self.api.chat_add_attachment(name,blob,KIND)['id'])
            from chat_intent import mesh_finish_request, finish_preparation
            finish_plan=mesh_finish_request(text)
            if finish_plan:
                note,_=finish_preparation(self.api,{**finish_plan,'subject':''},self.options('text-to-3d'))
                note+=' For the attached source, use desktop Model Editing to select the coarse GLB and matching PNG; Chat cannot certify their alignment.'
                service=self.api._chat(KIND)
                with service.lock:
                    source=service.attachments.get(ids[0]) if len(ids)==1 and images==1 else None
                    return service.record_exchange(text,note,attachment=source,prepared=True)
            from chat_intent import creative_intent,normalize_tool_request
            from chat_studio_tools import parse as parse_studio,guide
            intent=creative_intent(normalize_tool_request(text),images>0)
            tool=parse_studio(text,images>0)
            if images and (intent in {'image-to-3d','text-to-3d'} or tool and tool[1]=='image-edit'):
                workspace='three' if intent in {'image-to-3d','text-to-3d'} else 'image-edit'
                note,_=guide(workspace)
                service=self.api._chat(KIND)
                with service.lock:
                    source=service.attachments.get(ids[0]) if len(ids)==1 and images==1 else None
                    return service.record_exchange(text,'You asked to use the attached reference. '+note+' Use the matching phone Studio to select the source and review the job.',attachment=source,prepared=True)
            result=self.api.chat_send(text,model,approved=True,kind=KIND,settings={'creative_mode':'chat','project_mode':'chat','reasoning_effort':effort,'media_ids':ids})
            return result
        finally:
            for ident in ids:self.api.chat_remove_attachment(ident,KIND)

    def command(self, path, data):
        if path=='/api/phone-catalog-review':return self.phone_catalog_review(data)
        if path=='/api/phone-catalog-install':return self.phone_catalog_start(data)
        if path=='/api/chat-model-preference':
            if set(data)!={'conversation','model'}:raise ValueError('Choose a model for the selected chat.')
            return self.api.chat_model_preference(data['conversation'],data['model'],KIND)
        desktop_origin=getattr(self.api._chat(KIND),'kind',None)=='chat'
        if desktop_origin and path in ('/api/generate','/api/image-edit','/api/voice-reference','/api/voice-profile','/api/voice-library','/api/transcription'):raise ValueError('This desktop conversation supports local text only on your phone. Start a phone chat for creative tools and attachments.')
        if desktop_origin and path=='/api/chat':
            if 'phone_attachments' in data or data.get('creative_action','auto')!='auto':raise ValueError('This desktop conversation supports local text only on your phone.')
            model=data.get('model','llm');text=data.get('text');effort=data.get('effort',0)
            if not isinstance(text,str) or not text.strip() or len(text)>20000 or type(effort) is not int or not 0<=effort<=5:raise ValueError('Enter a message and choose a response effort.')
            if model!='llm' and model not in {r['id'] for r in self.available_chat_models()}:raise ValueError('Choose an installed local model.')
            return self.api.chat_send(text,model,approved=True,kind=KIND,settings={'project_mode':'chat','creative_mode':'chat','reasoning_effort':effort})
        if path=='/api/phone-tasks-clear':
            if data!={}:raise ValueError('Choose Clear finished phone tasks.')
            return self.clear_phone_finished_tasks()
        if path=='/api/phone-chat-regenerate':
            if set(data)!={'conversation','count','stamp','model','effort'}:
                raise ValueError('Choose the latest phone response to regenerate.')
            from phone_chat_history import _ident
            ident=_ident(data['conversation']);model=data['model'];effort=data['effort']
            if type(data['count']) is not int or type(data['stamp']) not in (int,float) or type(effort) is not int or not 0<=effort<=5:
                raise ValueError('Choose a valid response and reasoning effort.')
            if not isinstance(model,str) or (model!='llm' and model not in {r['id'] for r in self.available_chat_models()}):
                raise ValueError('Choose an installed local model.')
            from contextlib import nullcontext
            with (self.api._chat_route_guard() if hasattr(self.api,'_chat_route_guard') else nullcontext()):
                service=self.api._chat(KIND)
                with service.lock:
                    state=self.api.chat_status(KIND)
                    expected={'conversation':ident,'count':data['count'],'stamp':data['stamp']}
                    if self._phone_retry_offer(state,service,bool(self.template_api.template_status().get('running')))!=expected:
                        raise ValueError('The phone response changed, is not text-only, or a task is running. Choose the latest eligible response.')
                    # The existing audited local Chat retry source is the server's
                    # own persisted prior user text, never user-supplied content.
                    result=self.api.chat_send('',model,approved=True,kind=KIND,settings={'project_mode':'chat','creative_mode':'chat','reasoning_effort':effort},retry=True)
                    if result=='Added to Tasks.':
                        tracker=getattr(self,'chat_image_intent',None)
                        if tracker:tracker.reset();tracker.sync(self.session)
                    return result
        if path == '/api/chat':
            effort=data.get('effort',0)
            if type(effort) is not int or not 0<=effort<=5:
                raise ValueError('Choose a valid response effort level.')
            from phone_image_intent import PhoneImageIntent, rows
            tracker=getattr(self,'chat_image_intent',None)
            if tracker is None:tracker=self.chat_image_intent=PhoneImageIntent()
            tracker.sync(self.session)
            request_text=data.get('text','')
            state=self.api.chat_status(KIND)
            if state.get('running') or (state.get('creative') or {}).get('running'):
                raise ValueError('Wait for or stop the current phone request first.')
            if 'phone_attachments' in data:
                tracker.note='';tracker.pending=None;tracker.pending_model=None;tracker.pending_background=None;tracker.pending_mesh=None;tracker.pending_media=None;tracker.pending_resize=None
                return self.chat_with_phone_attachments(data,effort)
            creative_action=data.get('creative_action','auto')
            prefs=self.phone_model_preferences(data)
            preferred=prefs.get('image',{}).get('image',data.get('image_model',''))
            if creative_action not in ('auto','image') or not isinstance(preferred,str) or len(preferred)>160:
                raise ValueError('Choose a supported phone Chat action and image model.')
            # Model-independent CPU plain-background operation. The source
            # is obtained server-side from this phone conversation only.
            from chat_studio_tools import parse as parse_studio_request
            from phone_image_intent import _YES
            pending_resize=getattr(tracker,'pending_resize',None)
            tracker.pending_resize=None
            if pending_resize and isinstance(request_text,str) and _YES.fullmatch(' '.join(request_text.split()).rstrip(' ?!.')):
                expires,stamp,reference,width,height=pending_resize
                if time.monotonic()>expires or stamp!=rows(state) or tracker._latest_image(state)!=reference:
                    tracker.note='That resize confirmation expired or the current phone chat changed. Ask again.'
                    return tracker.note
                if 'resize' not in self.image_edit_actions():
                    tracker.note='The confirmed resize tool is no longer available.'
                    return tracker.note
                service=self.api._chat(KIND)
                with service.lock:
                    fresh=self.api.chat_status(KIND)
                    if tracker._latest_image(fresh)!=reference or service.state.get('running') or getattr(service,'creative_job',None):
                        raise ValueError('The phone image changed or a task started. Choose the image again.')
                    outcome=self.api.chat_image_action({'url':reference},'resize',{'width':width,'height':height},kind=KIND,conversation=service.active)
                tracker.note='' if outcome=='Added to Tasks.' else str(outcome)[:240]
                tracker.active_model=''
                tracker.cancel_requested=False
                return outcome
            pending_edit=getattr(tracker,'pending_image_edit',None)
            tracker.pending_image_edit=None
            if pending_edit and isinstance(request_text,str) and _YES.fullmatch(' '.join(request_text.split()).rstrip(' ?!.')):
                expires,stamp,reference,config,allow_older,operation=pending_edit
                if time.monotonic()>expires or stamp!=rows(state) or tracker._latest_image(state,allow_older)!=reference:
                    tracker.note='That image edit confirmation expired or the current chat changed. Ask again.'
                    return tracker.note
                if operation not in self.image_edit_actions() or operation=='edit' and config['model'] not in {r['id'] for r in self.image_edit_models()}:
                    tracker.note='The selected image editing model is no longer available. Choose another model.'
                    return tracker.note
                service=self.api._chat(KIND)
                with service.lock:
                    fresh=self.api.chat_status(KIND)
                    if rows(fresh)!=stamp or tracker._latest_image(fresh,allow_older)!=reference or service.state.get('running') or getattr(service,'creative_job',None):
                        raise ValueError('The phone image changed or a task started. Choose the image again.')
                    outcome=self.api.chat_image_action({'url':reference},operation,config,kind=KIND,conversation=service.active)
                tracker.note='' if outcome=='Added to Tasks.' else str(outcome)[:240]
                tracker.active_model=''
                return outcome
            import re
            allow_older=bool(isinstance(request_text,str) and re.search(r'\b(?:last|latest|previous|same|generated)\b.*\b(?:image|photo|picture)\b',request_text,re.I))
            ref=tracker._latest_image(state,allow_older)
            edit_request=parse_studio_request(request_text,bool(ref))
            if edit_request and edit_request[0]=='job' and edit_request[1]=='image-edit':
                operation=edit_request[2]['operation']
                if operation=='edit':
                    from creative_model_target import requested_model,matches
                    prompt=edit_request[2]['prompt']
                    if not ref:
                        tracker.note='Generate an image in this chat, or choose a source image in phone Image Editing.'
                        return tracker.note
                    models=self.image_edit_models()
                    named,prompt=requested_model(prompt,models)
                    pref=prefs.get('image-edit',{}).get('image')
                    chosen=matches(named,models) if named else [r for r in models if r['id']==pref] if pref else models[:1]
                    if len(chosen)!=1:
                        tracker.note='Choose a compatible installed image editing model in Image Editing. No edit started.'
                        return tracker.note
                    tracker.pending=None;tracker.pending_model=None;tracker.pending_mesh=None;tracker.pending_media=None;tracker.pending_background=None;tracker.pending_resize=None
                    tracker.pending_image_edit=(time.monotonic()+120,rows(state),ref,{'prompt':prompt,'model':chosen[0]['id']},allow_older,'edit')
                    tracker.note='Edit the selected image with '+chosen[0]['name']+'? The original is preserved. Reply yes to start.'
                    return tracker.note
                if operation=='background':
                    tracker.pending=None;tracker.pending_model=None;tracker.pending_mesh=None;tracker.pending_media=None;tracker.pending_resize=None
                    if 'background' not in self.image_edit_actions():
                        tracker.note='BiRefNet needs to be installed on the PC. No AI background removal started.'
                        return tracker.note
                    if not ref:
                        tracker.note='Generate an image in this chat, or choose a source image in phone Image Editing.'
                        return tracker.note
                    tracker.pending_image_edit=(time.monotonic()+120,rows(state),ref,{},allow_older,'background')
                    tracker.note='Remove the selected image background with BiRefNet AI? The original is preserved. Reply yes to start.'
                    return tracker.note
                if operation=='background-cpu' and 'background-cpu' not in self.image_edit_actions():
                    tracker.note='CPU background removal is not available on the connected PC. Open Image Studio Background Remover and complete its setup first.'
                    return tracker.note
                if operation=='resize':
                    tracker.pending=None;tracker.pending_model=None;tracker.pending_background=None;tracker.pending_mesh=None;tracker.pending_media=None;tracker.pending_resize=None
                    width,height=edit_request[2]['width'],edit_request[2]['height']
                    if not 1<=width<=4096 or not 1<=height<=4096 or width*height>PHONE_IMAGE_PIXELS:
                        tracker.note='Choose dimensions from 1 to 4096 pixels and up to 16 megapixels.'
                        return tracker.note
                    reference=tracker._latest_image(state)
                    if 'resize' not in self.image_edit_actions() or not reference:
                        tracker.note='Choose a reference image in phone Image Editing, or generate it in this chat first.'
                        return tracker.note
                    tracker.pending_resize=(time.monotonic()+120,rows(state),reference,width,height)
                    tracker.note=f'Resize the latest image in this phone chat to {width} × {height} pixels, preserving the original? Reply yes to start.'
                    return tracker.note
            if 'background-cpu' in self.image_edit_actions():
                background=tracker.background(request_text,state)
                if not background and edit_request and edit_request[0]=='job' and edit_request[2]['operation']=='background-cpu':
                    background=tracker.background('Can you remove the background?',state)
                if background:
                    operation,reference=background
                    tracker.pending_mesh=None;tracker.pending_media=None;tracker.pending_resize=None;tracker.pending=None;tracker.pending_model=None;tracker.pending_named=False
                    if operation=='note':
                        tracker.note=reference
                        return reference
                    service=self.api._chat(KIND)
                    with service.lock:
                        fresh=self.api.chat_status(KIND)
                        if tracker._latest_image(fresh)!=reference or service.state.get('running') or getattr(service,'creative_job',None):
                            raise ValueError('The phone image changed or a task started. Choose the image again.')
                        outcome=self.api.chat_image_action({'url':reference},'background-cpu',{},kind=KIND,conversation=service.active)
                    tracker.note='' if outcome=='Added to Tasks.' else str(outcome)[:240]
                    tracker.active_model=''
                    tracker.cancel_requested=False
                    return outcome
            import re
            from chat_intent import mesh_finish_request, finish_preparation, normalize_tool_request
            finish_plan=mesh_finish_request(request_text)
            if finish_plan:
                tracker.pending=None;tracker.pending_model=None;tracker.pending_named=False
                tracker.pending_background=None;tracker.pending_media=None;tracker.pending_mesh=None
                note,prep=finish_preparation(self.api,finish_plan,self.options('text-to-3d'))
                if prep:
                    tracker.pending_mesh=(time.monotonic()+120,rows(state),prep)
                    note+=' Reply yes to start the preparation only.'
                tracker.note=note
                return note
            from creative_model_target import requested_model, matches
            normalized_request=normalize_tool_request(request_text)
            named,command=requested_model(normalized_request)
            from chat_intent import creative_intent
            initial_action=creative_intent(normalized_request, bool(tracker._latest_image(state)))
            if not named and initial_action in ACTIONS and re.search(r'\b(?:using|with|via)\b',normalized_request,re.I):
                ready=self.options(initial_action)
                named,command=requested_model(normalized_request,[r for key in ('image','mesh','media') for r in ready.get(key,[])])
            # Keep the original polite question semantics when the named
            # request is reformulated by the shared resolver.
            if named and isinstance(request_text,str):
                import re
                if re.match(r'\s*(?:can|could|would|will) you\s+',request_text,re.I) and not re.match(r'\s*(?:can|could|would|will) you\s+',command,re.I):
                    command='Can you '+command
                if request_text.rstrip().endswith('?') and not command.endswith('?'):command+='?'
            from phone_image_intent import _REQUEST,_YES,_NEGATIVE
            import re
            pending_media=getattr(tracker,'pending_media',None)
            tracker.pending_media=None
            clean=' '.join(command.split()).rstrip(' ?!.') if isinstance(command,str) else ''
            media_plan=None
            if _YES.fullmatch(clean) and pending_media:
                expires,stamp,media_plan=pending_media
                if time.monotonic()>expires or rows(state)!=stamp:
                    tracker.note='That media confirmation expired or the chat changed. Ask again.'
                    return tracker.note
                ready=self.options(media_plan['action'])['media']
                if not any(r['id']==media_plan['media'] for r in ready):
                    tracker.note='The confirmed media model is no longer available. Choose another model and ask again.'
                    return tracker.note
                outcome=self.generate(media_plan)
                tracker.note='' if outcome=='Added to Tasks.' else str(outcome)[:240]
                return outcome
            request=_REQUEST.fullmatch(clean)
            verb=bool(request and not _NEGATIVE.search(clean))
            if verb:
                match=re.fullmatch(r'(?:make|create|generate|produce|compose|render|synthesize|turn) (?:me |for me )?(?:an? |some |the )?(?P<type>music|song|instrumental|soundtrack|audio track|voice|voiceover|speech|narration|video|movie|animation)(?: (?:of|for|about|showing|from|saying) (?P<subject>.+))?',request['command'],re.I)
                if match:
                    action='music' if match['type'].casefold() in {'music','song','instrumental','soundtrack','audio track'} else 'voice' if match['type'].casefold() in {'voice','voiceover','speech','narration'} else 'video'
                    subject=match['subject']
                    if not subject or re.fullmatch(r'it|this|that|the above',subject,re.I):subject=tracker._context(state)
                    tracker.pending=None;tracker.pending_model=None;tracker.pending_mesh=None;tracker.pending_background=None
                    if not subject:
                        tracker.note='Describe what the '+action+' should contain, or use the matching Studio.'
                        return tracker.note
                    ready=self.options(action)['media']
                    pref=prefs.get(action,{}).get('media')
                    automatic=ready if action!='voice' else [r for r in ready if 'tts' in r.get('voice_tasks',[])]
                    selected=matches(named,ready) if named else ([r for r in ready if r['id']==pref] if pref else automatic[:1])
                    if len(selected)!=1:
                        tracker.note=('Choose one compatible '+action+' model: '+', '.join(r['name'] for r in selected)+'.' if selected else 'The requested '+action+' model is not installed or compatible. Choose one in Models.')
                        return tracker.note
                    chosen=selected[0]
                    if chosen.get('reference_required'):
                        tracker.note=chosen['name']+' requires a reference. Open '+('Voice' if action=='voice' else 'Video')+' Studio and choose the reference before generating.'
                        return tracker.note
                    if action=='voice' and 'tts' not in chosen.get('voice_tasks',[]):
                        tracker.note=chosen['name']+' needs Voice Design or an authorized reference in Voice Studio. No voice was substituted.'
                        return tracker.note
                    media_plan={'action':action,'prompt':subject,'media':chosen['id'],**({'voice_task':'tts'} if action=='voice' else {})}
                    tracker.pending_media=(time.monotonic()+120,rows(state),media_plan)
                    tracker.note='Use '+chosen['name']+' to create '+action+'? Reply yes to start.'
                    return tracker.note
            mesh=tracker.mesh_request(command,state)
            if mesh:
                operation,detail=mesh
                tracker.pending=None;tracker.pending_model=None;tracker.pending_named=False
                if operation=='note':tracker.note=detail;return detail
                available=self.options(detail['action'])
                candidates=available.get('mesh',[])
                if operation=='review':
                    selected=matches(named,candidates) if named else ([r for r in candidates if r['id']==prefs[detail['action']]['mesh']] if prefs.get(detail['action'],{}).get('mesh') else candidates[:1])
                    if len(selected)!=1:
                        tracker.note=('Choose one compatible 3D model: '+', '.join(r['name'] for r in selected)+'.' if selected else
                                      'That 3D model is not installed or is not compatible. Choose one in 3D Studio.')
                        return tracker.note
                    chosen=selected[0]
                    detail['mesh']=chosen['id']
                    choice_name=chosen['name']
                    if detail['action']=='text-to-3d':
                        eligible=available.get('image',[])
                        chosen_image=prefs.get('text-to-3d',{}).get('image',preferred)
                        image=next((r for r in eligible if r['id']==chosen_image),None) if chosen_image else next(iter(eligible),None)
                        if not image:
                            tracker.note='A compatible installed image model is required for this text-to-3D workflow.'
                            return tracker.note
                        detail['image']=image['id'];choice_name+=' with '+image['name']
                    tracker.pending_mesh=(time.monotonic()+120,rows(state),detail)
                    tracker.note='Use 3D Studio ('+choice_name+') to make a 3D model? Reply yes to start.'
                    return tracker.note
                if not any(r['id']==detail['mesh'] for r in candidates) or (detail.get('image') and not any(r['id']==detail['image'] for r in available.get('image',[]))):
                    tracker.note='The confirmed 3D model selection is no longer available. Ask again.'
                    return tracker.note
                if detail['action']=='image-to-3d':
                    if tracker._latest_image(state,True)!=detail['reference']:raise ValueError('The selected phone image changed.')
                    outcome=self.api.chat_creative_start('image-to-3d',detail['prompt'],kind=KIND,mesh_model=detail['mesh'],artifact_url=detail['reference'])
                else:
                    job={'action':'text-to-3d','prompt':detail['prompt'],'mesh':detail['mesh'],'image':detail['image']}
                    outcome=self.generate(job,preparation_only=True) if detail.get('preparation_only') else self.generate(job)
                tracker.note='' if outcome=='Added to Tasks.' else str(outcome)[:240]
                tracker.active_model=''
                return outcome
            plan=tracker.check(command,state,explicit_image=creative_action=='image')
            if plan:
                operation,prompt=plan
                if operation=='note' and tracker.pending is None:
                    tracker.note=prompt
                    return prompt
                ready=self.options('image').get('image',[])
                if not ready:
                    tracker.pending=None
                    tracker.note='No compatible built-in image model is installed on the PC. Open Manage Models on the PC to set one up.'
                    return tracker.note
                # Bind the exact compatible intended model to consent. Do not
                # silently substitute an unavailable or changed selection.
                named_choices=matches(named,ready) if named else []
                if named and len(named_choices)!=1:
                    tracker.pending=None
                    tracker.note=('Choose one compatible image model: '+', '.join(r['name'] for r in named_choices)+'.' if named_choices else 'The requested image model is not installed or compatible. Choose one in Creative actions.')
                    return tracker.note
                wanted=tracker.confirmed_model or (named_choices[0]['id'] if named_choices else preferred)
                chosen=next((item for item in ready if item['id']==wanted),None) if wanted else ready[0]
                if chosen is None or tracker.confirmed_model and not tracker.confirmed_named and preferred and tracker.confirmed_model!=preferred:
                    tracker.pending=None
                    tracker.note='That image model is unavailable or has changed. Choose a compatible installed image model in Creative actions, then ask again.'
                    return tracker.note
                if operation=='note' or named:
                    if operation!='note':tracker.pending=(time.monotonic()+120,prompt)
                    tracker.pending_model=chosen['id']
                    tracker.pending_named=bool(named)
                    name=' '.join(str(chosen.get('name') or chosen['id']).split())[:120]
                    tracker.note='Use Image Studio ('+name+') to make an image from that idea? Reply yes to start.'
                    return tracker.note
                outcome=self.generate({'action':'image','prompt':prompt,'image':chosen['id']})
                if outcome=='Added to Tasks.':
                    tracker.active_model=' '.join(str(chosen.get('name') or chosen['id']).split())[:120]
                elif isinstance(outcome,str):tracker.note=outcome[:240]
                return outcome
            if edit_request and edit_request[0] in ('guide','list'):
                from chat_studio_tools import guide
                note,offer=guide(edit_request[1])
                if offer:note=offer['workspace']['label']+': '+note
                tracker.note=note
                return note
            if creative_action=='auto' and not named and not initial_action and not edit_request and not mesh and not plan:
                from trained_intent import review_hint
                hint=review_hint(request_text)
                if hint:
                    tracker.note=hint[0]
                    return tracker.note
            from chat_model_registry import ASSISTANT_PROFILE, ASSISTANT_TAG
            text = data.get('text','')
            model = data.get('model',prefs.get('chat',{}).get('model','llm'))
            installed = self.api.ollama_catalog_installed() if model != 'llm' else ()
            if model==ASSISTANT_PROFILE:
                if ASSISTANT_TAG not in installed:
                    raise ValueError('Creative Studio AI requires its Qwen3 4B model on the PC.')
            elif model!='llm' and (not isinstance(model,str) or model not in {'ollama:'+tag for tag in installed}):
                raise ValueError('Choose an installed chat model.')
            baseline=rows(state)
            outcome=self.api.chat_send(text, model, approved=True, kind=KIND,
                                      settings={'creative_mode':'chat','project_mode':'chat','reasoning_effort':effort})
            if isinstance(text,str):tracker.accepted_chat(text,baseline,outcome)
            return outcome
        if path=='/api/phone-chat-delete':return self.delete_phone_chat(data)
        if path=='/api/phone-chat-organize':return self.organize_phone_chat(data)
        if path=='/api/phone-message-change':return self.change_phone_message(data)
        if path in ('/api/phone-chat-open','/api/phone-chat-new'):
            ident=data.get('id') if path=='/api/phone-chat-open' else None
            from phone_chat_history import _ident,rows as saved_phone_rows
            if path=='/api/phone-chat-open':_ident(ident)
            service=self.api._chat(KIND)
            from contextlib import nullcontext
            with (self.api._chat_route_guard() if hasattr(self.api,'_chat_route_guard') else service.lock):
                status=self.api.chat_status(KIND)
                if status.get('running') or (status.get('creative') or {}).get('running') or getattr(service,'creative_job',None) or self.template_api.template_status().get('running'):
                    raise ValueError('Wait for or stop the current phone task before switching chats.')
                if ident is not None and ident not in {row['id'] for row in saved_phone_rows(service.history,include_desktop=True)}:
                    raise ValueError('Choose an existing saved phone chat.')
                outcome=self.api.chat_select(ident,KIND) if ident is not None else self.api.chat_clear(KIND)
                if outcome!='Ready' or self.api._chat(KIND).active!=ident:
                    raise ValueError('The chat could not be selected. Try again after the current response finishes.')
                self.chat_image_intent.reset()
                # Return the actual selected history atomically under the same
                # authenticated request lock. No stale browser polling needed.
                snapshot=self.state()
                snapshot['active_chat']=ident
                return {'result':outcome,'opened':ident,'state':snapshot}
        if path=='/api/new':
            service=self.api._chat(KIND)
            if getattr(service,'creative_job',None):raise ValueError('Wait for the current generation before starting a new chat.')
            result=self.api.chat_clear(KIND)
            if getattr(self,'chat_image_intent',None):self.chat_image_intent.reset()
            return result
        if path == '/api/cancel':
            target=data.get('target','chat')
            if target == 'workflow':
                template=self.template_api._templates()
                if template.state.get('phone_image_upscale') and getattr(self,'phone_upscale_session',None)!=self.session:raise ValueError('This upscale job belongs to another phone session.')
                return template.cancel_phone_workflow(self.workflow_key)
            if target != 'chat':
                raise ValueError('Choose a current phone task.')
            state=self.api.chat_status(KIND)
            tracker=getattr(self,'chat_image_intent',None)
            if tracker:
                tracker.pending=None;tracker.pending_model=None;tracker.pending_background=None;tracker.pending_mesh=None;tracker.pending_media=None;tracker.pending_resize=None;tracker.note=''
            # The live record, not the sampled creative status, is authoritative
            # if a phone job has just started or its monitor hasn't refreshed.
            service=self.api._chat(KIND)
            if getattr(service,'creative_job',None) or (state.get('creative') or {}).get('running'):
                result=self.api.chat_creative_cancel(KIND)
            elif state.get('running'):
                result=self.api.chat_cancel(KIND)
            else:
                return 'No phone task is running.'
            if tracker and isinstance(result,str) and not result.startswith(('No ','Task is no longer')):
                tracker.cancel_requested=True
            return result
        if path in ('/api/generate','/api/image-edit'):
            outcome=self.generate(data) if path=='/api/generate' else self.image_edit(data)
            if outcome=='Added to Tasks.':
                tracker=getattr(self,'chat_image_intent',None)
                if tracker:
                    tracker.sync(self.session)
                    tracker.pending=None;tracker.pending_model=None;tracker.pending_background=None;tracker.pending_mesh=None;tracker.pending_media=None;tracker.pending_resize=None
                    tracker.active_model='';tracker.cancel_requested=False;tracker.note=''
            return outcome
        if path == '/api/voice-reference':
            return self.prepare_voice_profile(data) if 'profile_id' in data else self.recording_reference(data)
        if path == '/api/voice-profile':
            return self.save_voice_profile(data)
        if path == '/api/voice-library':
            return self.edit_voice_library(data)
        if path == '/api/transcription':
            return self.recording_reference(data,transcription=True)
        raise ValueError('Unknown phone action.')

    def handler(self):
        companion = self
        assets = {'/':'studio_web.html','/phone.js':'studio_phone.js','/phone.css':'studio_phone.css',
                  '/chat-message-queue.js':'chat_message_queue.js','/chat-message-queue.css':'chat_message_queue.css',
                  '/phone-dictation.js':'phone_dictation.js','/phone-dictation.css':'phone_dictation.css',
                  '/viewer.js':'assets/model-viewer.min.js','/icon.png':'assets/app-icon.png', '/apple-touch-icon.png':'assets/phone-apple-touch-icon.png'}

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def allowed(self):
                host = urlsplit(companion.scheme+'://' + self.headers.get('Host',''))
                fallback_port=443 if companion.scheme=='https' else 80
                peer=self.client_address[0]
                if companion.relay:
                    from phone_relay import HEADER,OWNER
                    guards=self.headers.get_all(HEADER,[])
                    owners=self.headers.get_all(OWNER,[])
                    allowed_peer=(peer=='127.0.0.1' and len(guards)==len(owners)==1 and
                                  hmac.compare_digest(guards[0].encode('utf-8'),companion.relay['guard'].encode('ascii')) and
                                  hmac.compare_digest(owners[0].encode('utf-8'),companion.relay['stamp'].encode('ascii')))
                    if len(self.headers.get_all('Host',[]))!=1:return False
                else:allowed_peer=peer in companion.overlay['peers'] if getattr(companion,'overlay',None) else private_ip(peer)
                return (allowed_peer and (host.hostname, host.port or fallback_port) in companion.hosts
                        and not host.username and not host.path and not host.query and not host.fragment)

            def session_identity(self):
                return companion.relay['owner'] if companion.relay else self.client_address[0]

            def authorized(self):
                try:
                    cookies = SimpleCookie(self.headers.get('Cookie',''))
                    key = cookies[COOKIE].value if COOKIE in cookies else ''
                except CookieError:
                    return False
                return companion.access(key,self.session_identity())

            def headers_for(self, status, content_type, size):
                self.send_response(status)
                self.send_header('Content-Type', content_type)
                self.send_header('Content-Length', str(size))
                self.send_header('Cache-Control','no-store')
                self.send_header('X-Content-Type-Options','nosniff')
                self.send_header('Referrer-Policy','no-referrer')
                self.send_header('X-Frame-Options','DENY')
                # Only the phone HTML loads the bundled local 3D viewer's WebAssembly.
                html_view=content_type.startswith('text/html') and urlsplit(self.path).path=='/'
                script="script-src 'self'"+(" 'wasm-unsafe-eval'" if html_view else "")+"; script-src-attr 'none'; "
                self.send_header('Content-Security-Policy',"default-src 'self'; "+script+"style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; worker-src 'self' blob:; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'self'")

            def json(self, status, result, cookie=None, remember=None, clear=False, device_nonce=None, clear_device=False):
                body = json.dumps(result).encode('utf-8')
                self.headers_for(status, 'application/json; charset=utf-8', len(body))
                if cookie:
                    secure='; Secure' if companion.scheme=='https' else ''
                    self.send_header('Set-Cookie', f'{COOKIE}={cookie}; Path=/; HttpOnly; SameSite=Strict; Max-Age={SESSION_SECONDS}{secure}')
                if remember is not None:
                    token,until=remember
                    age=max(0,until-int(time.time()))
                    self.send_header('Set-Cookie',f'{REMEMBER_COOKIE}={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={age}; Secure')
                if device_nonce is not None:
                    self.send_header('Set-Cookie',f'{DEVICE_REQUEST_COOKIE}={device_nonce}; Path=/; HttpOnly; SameSite=Strict; Max-Age={DEVICE_REQUEST_TTL}; Secure')
                if clear_device or (clear and companion.scheme=='https'):
                    self.send_header('Set-Cookie',f'{DEVICE_REQUEST_COOKIE}=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0; Secure')
                if clear:
                    for name in (COOKIE,REMEMBER_COOKIE):
                        self.send_header('Set-Cookie',f'{name}=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0'+('; Secure' if companion.scheme=='https' else ''))
                self.end_headers()
                self.wfile.write(body)

            def send_file(self, path, download=False, ranges=False, opened=None):
                with (opened if opened is not None else path.open('rb')) as stream:
                    size = os.fstat(stream.fileno()).st_size
                    start, end = 0, size - 1
                    request = self.headers.get('Range') if ranges else None
                    if request:
                        match = re.fullmatch(r'bytes=(\d*)-(\d*)',request)
                        if match:
                            a,b = match.groups()
                            if a:
                                start,end = int(a),min(int(b),end) if b else end
                            elif b:
                                start = max(0,size-int(b))
                        if not match or not (a or b) or not 0 <= start <= end:
                            self.headers_for(416,'application/octet-stream',0)
                            self.send_header('Content-Range', f'bytes */{size}')
                            self.end_headers()
                            return
                    media = {'.glb':'model/gltf-binary','.js':'text/javascript','.css':'text/css'}.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0]
                    self.headers_for(206 if request else 200,media or 'application/octet-stream',end-start+1)
                    if ranges:
                        self.send_header('Accept-Ranges','bytes')
                    if request:
                        self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
                    if download:
                        self.send_header('Content-Disposition',"attachment; filename*=UTF-8''" + quote(path.name, safe=''))
                    self.end_headers()
                    stream.seek(start)
                    while start <= end:
                        block = stream.read(min(256*1024,end-start+1))
                        if not block:
                            break
                        self.wfile.write(block)
                        start += len(block)

            def do_GET(self):
                try:
                    if not self.allowed():
                        return self.json(403,{'error':'Open the private address shown in Creative Studio on the PC.'})
                    url = urlsplit(self.path)
                    if companion.relay:
                        from phone_relay import PROBE_PATH
                        if url.path==PROBE_PATH:return self.json(200,{'relay':'ready' if companion.relay_ready else 'pending'})
                        if not companion.relay_ready:return self.json(503,{'error':'The PC is still verifying the private relay.'})
                    if url.path in assets:
                        return self.send_file(companion.app / assets[url.path])
                    if url.path=='/api/pairing':
                        return self.json(200,{'remember_available':companion.pairings is not None,'device_approval_available':companion._device_request_enabled()})
                    if not self.authorized():
                        return self.json(401,AUTH_REQUIRED)
                    query = parse_qs(url.query)
                    value = lambda key: query.get(key,[''])[0]
                    if url.path == '/api/state':
                        with companion.lock:
                            if not self.authorized():
                                return self.json(401,AUTH_REQUIRED)
                            return self.json(200,companion.state())
                    if url.path == '/api/hardware-summary':
                        with companion.lock:
                            if not self.authorized():
                                return self.json(401,AUTH_REQUIRED)
                            return self.json(200,companion.phone_hardware_summary())
                    if url.path == '/api/tasks':
                        with companion.lock:
                            if not self.authorized():
                                return self.json(401,AUTH_REQUIRED)
                            return self.json(200,companion.task_summary())
                    if url.path == '/api/capabilities':
                        return self.json(200,{'chat':True,'chat_effort':True,'model_inventory':True,'chat_picker':True,'conversation_models':True,'manage_catalog':True,'generation':sorted(ACTIONS),'installed_workflows':True,'file_transcription':True,'voice_library':callable(getattr(companion.api,'_voice_audio_tools',None)),'voice_design':True,
                            'job_summary':'redacted','cancel':'phone jobs only','media':'ticketed phone outputs',
                            'phone_history':'separate','administration':False,'model_pref_scope':companion.model_pref_scope(),
                            'image_edit':companion.image_edit_actions(),'image_export_formats':['png','jpg','webp'],'mesh_properties':True,**companion.direct_availability()})
                    if url.path == '/api/phone-chats':
                        with companion.lock:
                            if not self.authorized():return self.json(401,AUTH_REQUIRED)
                            return self.json(200,companion.phone_chats())
                    if url.path == '/api/chat-picker':
                        return self.json(200,companion.phone_chat_picker())
                    if url.path == '/api/models':
                        return self.json(200,companion.available_chat_models())
                    if url.path == '/api/options':
                        return self.json(200,companion.options(value('action')))
                    if url.path == '/api/phone-catalog':
                        info=companion.phone_manage_catalog()
                        with companion.lock:
                            if not self.authorized():return self.json(401,AUTH_REQUIRED)
                            return self.json(200,info)
                    if url.path == '/api/model-inventory':
                        info=companion.model_inventory()
                        with companion.lock:
                            if not self.authorized():return self.json(401,AUTH_REQUIRED)
                            return self.json(200,info)
                    if url.path == '/api/fields' and value('model') in companion.workflows():
                        return self.json(200,companion.template_api.template_fields(value('model'),builtin_only=True))
                    if url.path == '/api/voice-library':
                        with companion.lock:
                            if not self.authorized():return self.json(401,AUTH_REQUIRED)
                            return self.json(200,companion.phone_voice_library())
                    if url.path == '/api/voice-profiles':
                        with companion.lock:
                            if not self.authorized():return self.json(401,AUTH_REQUIRED)
                            return self.json(200,companion.voice_profiles())
                    if url.path == '/api/voice-reference':
                        return self.json(200,companion.api.chat_voice_reference_status(value('ticket'),KIND))
                    if url.path == '/api/transcription':
                        with companion.lock:
                            if not self.authorized():return self.json(401,AUTH_REQUIRED)
                            return self.json(200,companion.recording_transcript(value('ticket')))
                    if url.path.startswith('/file/'):
                        with companion.lock:
                            if not self.authorized():
                                return self.json(401,AUTH_REQUIRED)
                            artifact = companion.open_artifact(url.path.removeprefix('/file/'))
                        if artifact:
                            path,stream=artifact
                            if 'preview' in query and (path.suffix.lower()!='.glb' or not phone_glb_preview_supported(stream)):
                                stream.close()
                                return self.json(415,{'error':'Preview requires a self-contained GLB without external textures or decoder files. You can still download it.'})
                            return self.send_file(path,'download' in query,True,opened=stream)
                    return self.json(404,{'error':'This item is no longer available.'})
                except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):
                    pass
                except (ValueError,KeyError,TypeError,RuntimeError,OSError):
                    self.json(400,{'error':'Creative Studio could not load this item. Check its status on the PC.'})

            def do_POST(self):
                large_chat_upload=False
                try:
                    if companion.relay and not companion.relay_ready:
                        return self.json(503 if self.allowed() else 403,{'error':'The private relay is not ready.'})
                    origin = self.headers.get('Origin')
                    if not self.allowed() or origin != companion.scheme+'://' + self.headers.get('Host',''):
                        return self.json(403,{'error':'Send requests from the paired Creative Studio page.'})
                    if self.path not in {'/api/pair','/api/resume','/api/request-device','/api/claim-device'} and not self.authorized():
                        return self.json(401,AUTH_REQUIRED)
                    limits={'/api/pair':512,'/api/resume':512,'/api/request-device':128,'/api/claim-device':128,'/api/forget':512,'/api/chat':33_000_000,'/api/new':1024,'/api/phone-chat-open':1024,'/api/phone-chat-new':1024,'/api/cancel':1024,'/api/phone-tasks-clear':128,'/api/chat-model-preference':1024,
                            '/api/generate':140_000_000,'/api/voice-reference':16_100_000,'/api/voice-profile':2048,'/api/transcription':16_100_000,'/api/phone-chat-delete':512,'/api/phone-chat-organize':1024,'/api/phone-chat-regenerate':2048,'/api/phone-message-change':128_000,
                            '/api/image-edit':PHONE_IMAGE_JSON_LIMIT,'/api/phone-audio-edit':16_100_000,'/api/image-export':512,'/api/voice-library':2048,'/api/mesh-properties':512,
                            '/api/phone-catalog-review':1024,'/api/phone-catalog-install':1024,
                            '/api/dictate':3_000_000,
                            '/api/direct/start':26_000,'/api/direct/cancel':512}
                    limit=limits.get(self.path)
                    if limit is None:return self.json(400,{'error':'This operation is not available on the phone.'})
                    size = int(self.headers.get('Content-Length','0'))
                    if self.headers.get_content_type() != 'application/json' or not 0 < size <= limit:
                        raise ValueError('The request is empty or the upload is too large.')
                    if self.path=='/api/chat' and size>800_000:
                        if not companion.large_chat_upload_lock.acquire(blocking=False):
                            return self.json(409,{'error':'Wait for the previous chat attachment upload.'})
                        large_chat_upload=True
                    self.connection.settimeout(30)
                    data = json.loads(self.rfile.read(size))
                    if not isinstance(data,dict):
                        raise ValueError('Invalid request.')
                    if self.path=='/api/chat' and size>800_000 and 'phone_attachments' not in data:
                        raise ValueError('The chat request is too large.')
                    if self.path in ('/api/request-device','/api/claim-device'):
                        if len(self.headers.get_all('Host',[]))!=1 or len(self.headers.get_all('Origin',[]))!=1:return self.json(403,{'error':'Send the device request from your private Creative Studio page.'})
                        if not companion._device_request_enabled():return self.json(403,{'error':'Device approval requires a trusted private LAN HTTPS connection.'})
                        # A request may only originate from this exact page and
                        # peer, with an opaque browser-owned cookie. No URL token
                        # and no publicly callable native approval operation.
                        try:
                            cookies=SimpleCookie(self.headers.get('Cookie',''))
                            token=cookies[DEVICE_REQUEST_COOKIE].value if DEVICE_REQUEST_COOKIE in cookies else ''
                        except CookieError:return self.json(400,{'error':'Invalid device request cookie.'})
                        if self.path=='/api/request-device':
                            if set(data)!={'remember'} or type(data['remember']) is not bool:raise ValueError('Choose a valid device approval request.')
                            result,nonce=companion.request_device(token,self.session_identity(),data['remember'])
                            return self.json(200,result,device_nonce=nonce)
                        if set(data)-{'cancel'} or ('cancel' in data and type(data['cancel']) is not bool):raise ValueError('Choose a valid device request action.')
                        result,cookie,remember=companion.claim_device(token,self.session_identity(),data.get('cancel',False))
                        return self.json(200,result,cookie,remember=remember,clear_device=result['state'] not in ('pending','wait'))
                    if self.path == '/api/pair':
                        remembered=data.get('remember') is True
                        result=companion.pair(data.get('code'),self.session_identity(),remember=remembered)
                        cookie,long_token=result if remembered else (result,None)
                        return self.json(200,{'paired':True,'remembered':remembered},cookie,remember=long_token)
                    if self.path=='/api/resume':
                        try:cookies=SimpleCookie(self.headers.get('Cookie',''))
                        except CookieError:return self.json(401,AUTH_REQUIRED)
                        token=cookies[REMEMBER_COOKIE].value if REMEMBER_COOKIE in cookies else ''
                        result=companion.resume(token,self.session_identity())
                        if result is None:return self.json(401,AUTH_REQUIRED)
                        cookie,long_token=result
                        return self.json(200,{'paired':True,'remembered':True},cookie,remember=long_token)
                    if self.path=='/api/phone-audio-edit':
                        from phone_audio_edit import trim_pcm,FORMATS
                        if not companion.phone_audio_edit_lock.acquire(blocking=False):
                            return self.json(409,{'error':'An audio conversion is running. Try again shortly.'})
                        target=None;folder=None;keep=False;created=False
                        try:
                            fmt=data.get('format')
                            if not isinstance(fmt,str) or fmt not in FORMATS:raise ValueError('Choose a supported export format.')
                            with companion.lock:
                                if not self.authorized():return self.json(401,AUTH_REQUIRED)
                                epoch=companion.session
                            root=companion.app.resolve()/'generated'
                            root.mkdir(exist_ok=True)
                            if root.resolve(strict=True)!=root or getattr(root.lstat(),'st_file_attributes',0)&getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',0):
                                raise ValueError('The PC output folder is unavailable.')
                            folder=root/('phone-audio-'+uuid.uuid4().hex);folder.mkdir();created=True
                            target=folder/('trimmed.'+fmt)
                            ffmpeg=None
                            if fmt!='wav':
                                try:ffmpeg=companion.api._voice_audio_tools().ffmpeg()
                                except (AttributeError,ValueError,OSError):raise ValueError('Audio export runtime is unavailable. Choose WAV or set it up on the PC.') from None
                            info=trim_pcm(data,target,ffmpeg)
                            with companion.lock:
                                if not self.authorized() or companion.session!=epoch:return self.json(401,AUTH_REQUIRED)
                                artifact=companion.artifact(target)
                                if artifact is None:raise ValueError('The edited audio could not be opened.')
                                keep=True
                            return self.json(200,{'result':{'artifact':artifact,**info}})
                        finally:
                            try:
                                if not keep and created:
                                    if target is not None and target.is_file():target.unlink()
                                    folder.rmdir()
                            finally:companion.phone_audio_edit_lock.release()
                    if self.path=='/api/mesh-properties':
                        ident=data.get('ticket')
                        if set(data)!={'ticket'} or not isinstance(ident,str) or not re.fullmatch('[A-Za-z0-9_-]{27}',ident):
                            raise ValueError('Choose a valid GLB from this phone chat.')
                        if not companion.phone_mesh_properties_lock.acquire(blocking=False):
                            return self.json(409,{'error':'Model properties are already being read. Try again shortly.'})
                        try:
                            with companion.lock:
                                if not self.authorized():return self.json(401,AUTH_REQUIRED)
                                if not companion.phone_mesh_visible(ident):
                                    return self.json(404,{'error':'This model is no longer available in this chat.'})
                                artifact=companion.open_artifact(ident)
                                if not artifact:return self.json(404,{'error':'This model is no longer available.'})
                            path,source=artifact
                            with source:
                                properties=phone_glb_preview_supported(source,properties=True) if path.suffix.lower()=='.glb' else False
                            if not properties:
                                return self.json(415,{'error':'Properties require a supported embedded GLB under 64 MiB. Download the original or inspect it on the PC.'})
                            with companion.lock:
                                if not self.authorized():return self.json(401,AUTH_REQUIRED)
                                if not companion.phone_mesh_visible(ident):
                                    return self.json(404,{'error':'This model is no longer available in this chat.'})
                                checked=companion.open_artifact(ident)
                                if not checked:return self.json(404,{'error':'The original model changed.'})
                                checked[1].close()
                                return self.json(200,properties)
                        finally:
                            companion.phone_mesh_properties_lock.release()
                    if self.path=='/api/image-export':
                        from image_export import encode_image,FORMATS
                        import tempfile
                        ident,fmt=data.get('ticket'),data.get('format')
                        if set(data)!={'ticket','format'} or not isinstance(ident,str) or not re.fullmatch('[A-Za-z0-9_-]{27}',ident) or not isinstance(fmt,str) or fmt not in FORMATS:
                            raise ValueError('Choose a supported image and format.')
                        if not companion.phone_image_export_lock.acquire(blocking=False):
                            return self.json(409,{'error':'An image is already being converted. Try again shortly.'})
                        try:
                            with companion.lock:
                                if not self.authorized():return self.json(401,AUTH_REQUIRED)
                                if not companion.phone_export_visible(ident):
                                    return self.json(404,{'error':'This image is no longer available in this chat.'})
                                artifact=companion.open_artifact(ident)
                                if not artifact:return self.json(404,{'error':'This image is no longer available.'})
                            path,source=artifact
                            with source, tempfile.SpooledTemporaryFile(max_size=4*1024*1024,mode='w+b') as output:
                                if path.suffix.lower() not in {'.png','.jpg','.jpeg','.webp'} or os.fstat(source.fileno()).st_size>100*1024*1024:
                                    return self.json(415,{'error':'Choose an image under 100 MB in PNG, JPEG or WebP format.'})
                                try:encode_image(source,output,fmt,pixel_limit=16_777_216)
                                except Exception:
                                    return self.json(400,{'error':'Could not convert this still image. Export on the PC or download the original.'})
                                size=output.tell()
                                if not 0<size<=80*1024*1024:return self.json(413,{'error':'Converted image is too large. Download the original or export on the PC.'})
                                with companion.lock:
                                    if not self.authorized():return self.json(401,AUTH_REQUIRED)
                                    if not companion.phone_export_visible(ident):
                                        return self.json(404,{'error':'This image is no longer available in this chat.'})
                                    checked=companion.open_artifact(ident)
                                    if not checked:return self.json(404,{'error':'The original image changed.'})
                                    checked[1].close()
                                media={'png':'image/png','jpg':'image/jpeg','webp':'image/webp'}[fmt]
                                filename=path.stem+FORMATS[fmt][1]
                                self.headers_for(200,media,size)
                                self.send_header('Content-Disposition',"attachment; filename*=UTF-8''"+quote(filename,safe=''))
                                self.end_headers()
                                output.seek(0)
                                while block:=output.read(256*1024):
                                    if not self.authorized():break
                                    self.wfile.write(block)
                        finally:
                            companion.phone_image_export_lock.release()
                        return
                    if self.path=='/api/dictate':
                        # Browser microphone access requires trusted HTTPS (or loopback
                        # in local QA). Never receive voice data over an insecure LAN.
                        if companion.scheme!='https' and not (self.client_address[0]=='127.0.0.1' and urlsplit(origin).hostname=='127.0.0.1'):
                            return self.json(403,{'error':'Use a trusted HTTPS connection for microphone dictation.'})
                        with companion.lock:
                            if not self.authorized():return self.json(401,AUTH_REQUIRED)
                            if not companion.dictation_lock.acquire(blocking=False):
                                return self.json(409,{'error':'The PC is still transcribing a microphone recording. Try again shortly.'})
                        try:
                            # Transcription can take minutes; don't block Chat/tasks/pairing.
                            from phone_dictation import dictate
                            result=dictate(companion.api,data)
                            with companion.lock:
                                if not self.authorized():return self.json(401,AUTH_REQUIRED)
                                return self.json(200,{'result':result})
                        finally:
                            companion.dictation_lock.release()
                    if self.path=='/api/forget':
                        with companion.lock:
                            if not self.authorized():return self.json(401,AUTH_REQUIRED)
                            companion.forget_device()
                        return self.json(200,{'paired':False},clear=True)
                    if self.path in {'/api/direct/start','/api/direct/cancel'}:
                        if companion.direct_backend is None:
                            return self.json(404,{'error':'Direct Transfer is unavailable on this PC.'})
                        from rtc_direct_contract import DirectUnavailable
                        with companion.lock:
                            if not self.authorized():return self.json(401,AUTH_REQUIRED)
                            epoch=companion.direct_epoch
                        def valid():
                            return (companion.direct_epoch is epoch and companion.session is not None
                                    and time.monotonic()<companion.session_expires
                                    and (not companion.relay or companion.relay_ready))
                        if self.path=='/api/direct/cancel':
                            return self.json(200,{'canceled':valid() and companion.direct_backend.cancel(data.get('transfer'))})
                        try:
                            # Do not hold the session lock during network candidate gathering.
                            answer=companion.direct_backend.start(data,companion.open_artifact,valid)
                            if not valid():
                                companion.direct_backend.cancel(answer['transfer'])
                                return self.json(401,AUTH_REQUIRED)
                            return self.json(200,answer)
                        except DirectUnavailable as error:
                            return self.json(400,{'error':str(error)})
                    with companion.lock:
                        # Long uploads or queued handlers can cross the expiry boundary.
                        if not self.authorized():
                            return self.json(401,AUTH_REQUIRED)
                        outcome = companion.command(self.path,data)
                        if self.path in ('/api/chat','/api/generate','/api/image-edit'):companion._phone_task_scope()
                    if self.path in ('/api/phone-chat-open','/api/phone-chat-new','/api/phone-chat-delete','/api/phone-chat-organize','/api/phone-message-change') and isinstance(outcome,dict):return self.json(200,outcome)
                    return self.json(200,{'result':outcome})
                except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):
                    pass
                except (ValueError,KeyError,TypeError,RuntimeError,OSError) as error:
                    self.json(400,{'error':str(error) if isinstance(error,ValueError) else 'The request failed. Check Creative Studio on the PC.'})
                finally:
                    if large_chat_upload:companion.large_chat_upload_lock.release()
        return Handler


def serve(api, app, host='127.0.0.1'):
    companion = PhoneServer(api, app, host)
    print(f'Creative Studio Phone Access · {companion.pin}', flush=True)
    for address in companion.status()['urls'] or [f'http://127.0.0.1:{companion.port}/']:
        print(address,flush=True)
    try:
        companion.listener.join()
    finally:
        companion.stop()



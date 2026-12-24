"""Static-only desktop WebView server. Windows pywebview uses its native JS bridge."""
from html.parser import HTMLParser
import json
import mimetypes
import os
from pathlib import Path
import re
import stat
from socketserver import ThreadingMixIn
import threading
from urllib.parse import urlsplit
from wsgiref.simple_server import WSGIServer, WSGIRequestHandler, make_server

from webview.http import BottleServer, bottle


_SHELL = re.compile(r'interface-[a-f0-9]{12}\.html')
_ROOT_ASSET = re.compile(r'[a-z][a-z0-9_-]*\.(?:js|css)')
_EXTRA_UI = {'readable.css','splat_viewer.js','rig_motion.js'}
_APP_ASSETS = {'assets/app-icon.ico','assets/app-icon.png','assets/model-viewer.min.js'}
_VENDOR = ('assets/three/build/','assets/three/examples/jsm/','assets/spark/')
_MEDIA = {
    '.png','.jpg','.jpeg','.webp','.avif','.bmp','.gif','.tif','.tiff','.ico','.exr',
    '.wav','.mp3','.flac','.ogg','.m4a','.opus','.aac',
    '.mp4','.m4v','.mov','.webm','.mkv','.avi',
    '.glb','.gltf','.ply','.obj','.mtl','.stl','.fbx','.3mf','.splat','.ksplat','.spz',
}
_TYPES = {
    '.js':'text/javascript','.css':'text/css','.html':'text/html',
    '.glb':'model/gltf-binary','.gltf':'model/gltf+json',
    '.wasm':'application/wasm','.mp4':'video/mp4','.wav':'audio/wav',
}


class _UiResources(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths=set(_EXTRA_UI)

    def handle_starttag(self,tag,attributes):
        attr=dict(attributes)
        if tag=='script':
            value=attr.get('src')
        elif tag=='link' and attr.get('rel')=='stylesheet':
            value=attr.get('href')
        else:
            return
        if not isinstance(value,str):
            return
        path=urlsplit(value)
        if not path.scheme and not path.netloc and _ROOT_ASSET.fullmatch(path.path):
            self.paths.add(path.path)


def _stamp(info):
    if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1:
        raise FileNotFoundError('Not a regular resource.')
    return info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns


class Resources:
    def __init__(self, shell):
        raw=Path(shell)
        if not raw.is_absolute() or not _SHELL.fullmatch(raw.name):
            raise ValueError('Select the current bundled interface.')
        self.root=raw.parent.resolve(strict=True)
        self.entry=raw.name
        path,_=self._local(self.entry.split('/'))
        parser=_UiResources()
        parser.feed(path.read_text(encoding='utf8'))
        self.ui=parser.paths

    def _local(self,parts):
        path=self.root.joinpath(*parts)
        if path.resolve(strict=True)!=path:
            raise FileNotFoundError('Redirected resource.')
        node=self.root
        for part in parts:
            node=node/part
            info=node.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info,'st_file_attributes',0)&getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',0):
                raise FileNotFoundError('Redirected resource.')
        return path,_stamp(info)

    def _gltf_buffer(self, file):
        # Preserve separate glTF buffers, but never serve unrelated generated .bin files.
        import json
        # glTFExporter normally emits self-contained GLB; manual imports with external
        # buffers are accepted only when a small sibling glTF names this exact leaf.
        from itertools import islice
        for sibling in islice(file.parent.glob('*.gltf'),24):
            try:
                path,stamp=self._local(sibling.relative_to(self.root).parts)
                if stamp[2]>1024*1024:
                    continue
                with path.open('rb') as stream:
                    if _stamp(os.fstat(stream.fileno()))!=stamp:
                        continue
                    doc=json.loads(stream.read(stamp[2]+1))
                buffers=doc.get('buffers',[]) if isinstance(doc,dict) else []
                if isinstance(buffers,list) and any(isinstance(row,dict) and row.get('uri')==file.name for row in buffers[:128]):
                    return True
            except (OSError,ValueError,RecursionError):
                continue
        return False

    def _export_manifest(self, parts):
        path,stamp=self._local([*parts[:-1],'job.json'])
        if stamp[2]>128000:
            raise FileNotFoundError
        with path.open('rb') as stream:
            if _stamp(os.fstat(stream.fileno()))!=stamp:
                raise FileNotFoundError
            info=json.loads(stream.read(128001))
        if (not isinstance(info,dict) or info.get('model')!='game-export' or info.get('state')!='Complete'
                or not isinstance(info.get('outputs'),list) or parts[-1] not in info['outputs']):
            raise FileNotFoundError

    def open(self, value):
        if not value or len(value)>2000:
            raise FileNotFoundError
        parts=value.split('/')
        if any(not p or p in {'.','..'} or p.startswith('.') or p.endswith(('.', ' '))
               or any(ord(c)<32 or c in '\\:%' for c in p) for p in parts):
            raise FileNotFoundError
        extension=Path(parts[-1]).suffix.lower()
        media=parts[0]=='generated' and len(parts)>1
        vendor=(any(value.startswith(prefix) for prefix in _VENDOR) and extension in {'.js','.wasm'})
        world_job=(len(parts)==4 and parts[:2]==['generated','worlds']
                   and re.fullmatch('[a-f0-9]{32}',parts[2]))
        world_project=world_job and extension=='.blend'
        manifest=world_job and parts[-1]=='export-manifest.json'
        timeline_export=(len(parts)==4 and parts[0]=='timeline-projects' and parts[2]=='exports'
                         and re.fullmatch('[a-f0-9]{32}',parts[1])
                         and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 _-]{0,79}\.mp4',parts[-1]))
        if not (value==self.entry or value in self.ui or value in _APP_ASSETS or vendor or world_project
                or manifest or timeline_export or media and extension in (_MEDIA|{'.bin'})):
            raise FileNotFoundError
        path,stamp=self._local(parts)
        if timeline_export:
            project,identity=self._local((parts[0],parts[1],'timeline.json'))
            if identity[2]>64_000:
                raise FileNotFoundError
            with project.open('rb') as metadata:
                if _stamp(os.fstat(metadata.fileno()))!=identity:
                    raise FileNotFoundError
                saved=json.loads(metadata.read(64_001))
            if not isinstance(saved,dict) or type(saved.get('schema')) is not int or saved['schema']!=1:
                raise FileNotFoundError
        if extension=='.bin' and not self._gltf_buffer(path):
            raise FileNotFoundError
        if manifest:
            self._export_manifest(parts)
        stream=path.open('rb')
        try:
            if _stamp(os.fstat(stream.fileno()))!=stamp:
                raise FileNotFoundError
            if timeline_export:
                if stream.read(12)[4:8]!=b'ftyp':
                    raise FileNotFoundError
                stream.seek(0)
            if manifest:
                if stamp[2]>128000:
                    raise FileNotFoundError
                content=json.loads(stream.read(128001))
                if not isinstance(content,dict) or content.get('schema')!='creative-studio-static-engine-prep-v1':
                    raise FileNotFoundError
                stream.seek(0)
        except (OSError,ValueError,RecursionError):
            stream.close()
            raise
        return stream,stamp[2],_TYPES.get(extension,mimetypes.guess_type(str(path))[0] or 'application/octet-stream')


def _range(header,size):
    if not header:
        return 0,size,200
    match=re.fullmatch(r'bytes=(\d{0,19})-(\d{0,19})',header)
    if not match or not size:
        raise ValueError
    first,last=match.groups()
    if not first and not last:
        raise ValueError
    if first:
        offset=int(first)
        end=min(size-1,int(last)) if last else size-1
    else:
        offset=max(0,size-int(last))
        end=size-1
    if not 0<=offset<=end<size:
        raise ValueError
    return offset,end-offset+1,206


class _LocalServer(ThreadingMixIn,WSGIServer):
    daemon_threads=True


class _QuietHandler(WSGIRequestHandler):
    def log_request(self,*_):
        pass


class DesktopResourceServer(BottleServer):
    """Conform to the pywebview server hook without registering an HTTP JS API."""
    @classmethod
    def start_server(cls,urls,http_port,keyfile=None,certfile=None):
        roots=[url for url in urls if url is not None]
        if len(roots)!=1 or not isinstance(roots[0],str) or keyfile or certfile:
            raise ValueError('The desktop resource server requires one local bundled interface.')
        s=cls()
        resources=Resources(roots[0])
        s.root_path=str(resources.root)
        s.js_api_endpoint=None
        app=bottle.Bottle()

        @app.get('/')
        @app.get('/<name:path>')
        def asset(name=None):
            if (bottle.request.environ.get('REMOTE_ADDR')!='127.0.0.1'
                    or bottle.request.get_header('Host')!=f'127.0.0.1:{s.port}'):
                bottle.abort(403)
            # Browsers cannot use this desktop server as an embedded cross-site file host.
            origin=bottle.request.get_header('Origin')
            if (origin and origin!=s.address.rstrip('/')) or bottle.request.get_header('Sec-Fetch-Site')=='cross-site':
                bottle.abort(403)
            try:
                stream,size,content_type=resources.open(resources.entry if name is None else name)
            except (OSError,ValueError,RuntimeError,RecursionError):
                bottle.abort(404)
            headers={'Content-Type':content_type,'Cache-Control':'no-store','X-Content-Type-Options':'nosniff',
                     'Referrer-Policy':'no-referrer','X-Frame-Options':'DENY','Accept-Ranges':'bytes',
                     'Cross-Origin-Resource-Policy':'same-origin'}
            try:
                start,count,status=_range(bottle.request.get_header('Range'),size)
            except ValueError:
                stream.close()
                return bottle.HTTPResponse('',416,headers={**headers,'Content-Range':f'bytes */{size}'})
            if status==206:
                headers['Content-Range']=f'bytes {start}-{start+count-1}/{size}'
            headers['Content-Length']=str(count)
            if bottle.request.method=='HEAD':
                stream.close()
                return bottle.HTTPResponse('',status,headers=headers)

            def stream_file():
                with stream:
                    stream.seek(start)
                    left=count
                    while left:
                        data=stream.read(min(left,256*1024))
                        if not data:
                            break
                        left-=len(data)
                        yield data
            return bottle.HTTPResponse(stream_file(),status,headers=headers)

        s._server=make_server('127.0.0.1',http_port or 0,app,server_class=_LocalServer,
                              handler_class=_QuietHandler)
        s.port=s._server.server_port
        s.address=f'http://127.0.0.1:{s.port}/'
        s.running=True
        s.thread=threading.Thread(target=s._server.serve_forever,daemon=True,name='studio-static')
        s.thread.start()
        cls.common_path=s.root_path
        return s.address,s.root_path,s

    def stop(self):
        if not self.running:
            return
        self.running=False
        self._server.shutdown()
        self._server.server_close()


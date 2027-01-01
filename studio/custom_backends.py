"""User-created local backend profiles and reviewable model import support.

No command, URL, or code supplied by a model folder is ever executed.
"""
import hashlib
import json
import os
import re
import shutil
import socket
import stat
import subprocess
import threading
import time
import uuid
from pathlib import Path

import requests


MAIN = dict(id='studio-ollama', name='Creative Studio Ollama', kind='ollama', mode='builtin', port=11435)
COMFY = dict(id='studio-comfyui', name='Creative Studio ComfyUI', kind='comfyui', mode='builtin', port=8188)
PROTOCOLS = {'ollama': ('api/version', 'Ollama'), 'comfyui': ('system_stats', 'ComfyUI'),
             'openai': ('v1/models', 'OpenAI-compatible')}
RESERVED = {11434, 11435, 8188, 8190, 7864, 7865}
PARSE_LIMIT = 1024 * 1024


def safe_file(path):
    """Only regular local files, not symlinks, junctions or network shares."""
    p = Path(path)
    if str(p).startswith(('\\\\', '//')):
        return False
    try:
        flags = getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0)
        return p.is_file() and not any(q.is_symlink() or getattr(q.lstat(), 'st_file_attributes', 0) & flags
                                       for q in (p, *p.parents))
    except OSError:
        return False


def _metadata(path):
    if not safe_file(path) or path.stat().st_size > PARSE_LIMIT:
        return {}
    try:
        d = json.loads(path.read_text(encoding='utf-8-sig'))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError, UnicodeError):
        return {}


def identify(path, category):
    """Inspect bounded top-level file headers; do not load any model."""
    from local_model_metadata import gguf,safetensors,onnx
    raw=Path(path)
    if not raw.is_absolute() or str(raw).startswith(('\\\\','//')):
        raise ValueError('Choose a local model file or folder.')
    root=raw.resolve(strict=True)
    if raw.is_file() and not safe_file(raw):
        raise ValueError('Choose a regular local file instead of a link or network path.')
    if raw.is_dir() and (raw.is_symlink() or root!=raw.absolute()):
        raise ValueError('Choose the original local folder instead of a link.')
    if not root.is_file() and not root.is_dir():
        raise ValueError('Choose a local model file or folder.')
    hint={'format':'Unknown','kind':None,'ready':False,'action':None,'model_type':'',
          'candidate':None,'notes':'No supported model metadata was identified.'}
    formats={'.gguf':gguf,'.safetensors':safetensors,'.onnx':onnx}
    options=[root] if root.is_file() else []
    truncated=False
    if root.is_dir():
        for n,file in enumerate(root.iterdir()):
            if n>=256 or len(options)>=12:
                truncated=True
                break
            if file.suffix.lower() in {*formats,'.pt','.pth','.ckpt','.bin'} and safe_file(file):
                options.append(file)
    ggu=[f for f in options if f.suffix.lower()=='.gguf']
    if ggu and (len(ggu)!=1 or truncated):
        return {**hint,'format':'GGUF folder','notes':'Multiple GGUF files or an incomplete folder scan. Choose a single standalone text GGUF file.'}
    if root.is_dir() and not ggu:
        from model_capabilities import declaration
        declared=declaration('',*(_metadata(root/key) for key in ('config.json','model_index.json')))
        if declared:
            # Inspect only known package component boundaries; no recursive repo execution.
            for directory in (root,*(root/name for name in ('unet','transformer','text_encoder','model'))):
                try:
                    for n,file in enumerate(directory.iterdir()):
                        if n>=48:break
                        if file.suffix.lower()!='.safetensors' or not safe_file(file):continue
                        try:safetensors(file)
                        except (OSError,ValueError,UnicodeError,RecursionError):continue
                        kind,uses=declared
                        return {**hint,'format':'Safetensors package','model_type':kind,'category':kind,
                                'uses':list(uses),'candidate':str(root),'action':'review-reference',
                                'notes':'Recognized package configuration and a valid tensor header. Package completeness and workflow/inference support still need review.'}
                except OSError:
                    continue
    choices=ggu or [f for f in options if f.suffix.lower() in formats]
    if len(choices)>1:
        return {**hint,'format':'Multiple model files','notes':'Choose one file to inspect. No inference recipe has been registered for this folder.'}
    if not choices:
        if any(f.suffix.lower() in {'.pt','.pth','.ckpt','.bin'} for f in options):
            return {**hint,'format':'Checkpoint not inspected','notes':'Pickle-capable checkpoints are not opened or registered by this importer.'}
        return hint
    item=choices[0]
    try:
        meta=formats[item.suffix.lower()](item)
    except (OSError,ValueError,UnicodeError,RecursionError):
        return {**hint,'format':item.suffix.lower()[1:].upper(),
                'notes':'No valid header could be verified within the inspection limit. No model was registered.'}
    flavor=re.sub(r'[^a-zA-Z0-9_. /-]','',meta['architecture'])[:100]
    size=item.stat().st_size
    hint.update(format=meta['format'],model_type=flavor,bytes=size,
                header=dict(version=meta['version'],tensor_count=meta['tensors'],file_type=meta['file_type']),
                notes='Header metadata only. No compatible local inference recipe was established.')
    if item.suffix.lower()!='.gguf':
        from model_capabilities import declaration
        metadata_dir=root if root.is_dir() else None
        configs=[_metadata(metadata_dir/key) for key in ('config.json','model_index.json')] if metadata_dir else []
        declared=declaration(flavor,*configs)
        if declared and item.suffix.lower()=='.safetensors':
            kind,uses=declared
            hint.update(category=kind,uses=list(uses),candidate=str(item),action='review-reference',
                        notes='Recognized model declaration. Saved as a reference until a compatible workflow or native adapter is independently confirmed.')
        return hint
    if item.name.lower().startswith(('mmproj','projector')) or meta['sharded'] or re.search(r'-\d{5}-of-\d{5}\.gguf$',item.name,re.I):
        hint['notes']='Vision-only or split GGUF weights require a separate compatible package. Not registered.'
    elif truncated or category not in {'Auto','LLMs'} or not meta['text_candidate']:
        hint['notes']='Only the supported single-file text architecture subset is registered by this path.'
    else:
        hint.update(kind='ollama',action='register-gguf',category='LLMs',uses=['chat','coding','workflow-chat'],candidate=str(item),
                    notes='Declared text architecture and tokenizer. Ollama can attempt local registration; inference and vision compatibility are untested.')
    return hint

class Profiles:
    def __init__(self, app, stock_ollama, start_main, main_store):
        self.app = Path(app).resolve()
        self.stock_ollama = stock_ollama
        self.start_main = start_main
        self.main_store = main_store
        self.state_path = self.app/'custom-backends.json'
        self.base = self.app.parent/'ModelBackends'/'Custom'
        self.lock = threading.RLock()
        self.processes = {}
        self.jobs = {}
        self.cancels = {}
        self.checks = {}
        try:
            loaded = json.loads(self.state_path.read_text(encoding='utf-8'))
            self.data = loaded if isinstance(loaded, dict) else {}
        except (OSError, ValueError):
            self.data = {}
        self.data.setdefault('profiles', {})
        self.data.setdefault('bindings', {})

    def save(self):
        pending = self.state_path.with_suffix('.tmp')
        pending.write_text(json.dumps(self.data, indent=2), encoding='utf-8')
        pending.replace(self.state_path)

    def directory(self, row):
        assert re.fullmatch('[a-f0-9]{16}', row['id'])
        path = self.base/row['id']
        target = path.resolve()
        if target != path or self.base.resolve() != self.base or not target.is_relative_to(self.app.parent):
            raise ValueError('Backend folder may not be redirected or outside Creative Studio.')
        return path

    def rows(self):
        with self.lock:
            rows = []
            presets=[MAIN]
            if (self.app.parent/'ComfyUI_windows_portable'/'ComfyUI'/'main.py').is_file():
                presets.append(COMFY)
            for row in [*presets, *self.data['profiles'].values()]:
                p = self.processes.get(row['id'])
                bindings = [{k:val for k,val in b.items() if k!='path'} for b in self.data['bindings'].values() if b['backend']==row['id']]
                available=(row['kind']!='ollama' or row['mode']=='connect' or Path(self.stock_ollama()).is_file())
                rows.append({**row, 'url': self.url(row), 'running': bool(p and p.poll() is None),
                             'available':available,'check': self.checks.get(row['id']), 'bindings': bindings})
            return rows

    def fetch(self, ident):
        if ident == MAIN['id']:
            return dict(MAIN)
        if ident == COMFY['id'] and (self.app.parent/'ComfyUI_windows_portable'/'ComfyUI'/'main.py').is_file():
            return dict(COMFY)
        row = self.data['profiles'].get(ident)
        if row is None:
            raise ValueError('Select a saved backend.')
        return dict(row)

    @staticmethod
    def url(row):
        return 'http://127.0.0.1:'+str(int(row['port']))

    def create(self, name, kind, mode, port):
        name = str(name).strip()
        if not name or len(name) > 64 or any(ord(c)<32 for c in name):
            raise ValueError('Enter a name up to 64 characters.')
        if kind not in PROTOCOLS or mode not in {'managed','connect'} or mode=='managed' and kind!='ollama':
            raise ValueError('Choose an Ollama runtime or a supported local connection.')
        if type(port) is not int or not 1024 <= port <= 65535:
            raise ValueError('Choose a loopback port between 1024 and 65535.')
        if port == MAIN['port'] or mode == 'managed' and port in RESERVED or port == COMFY['port'] and (self.app.parent/'ComfyUI_windows_portable'/'ComfyUI'/'main.py').is_file():
            raise ValueError('That port belongs to a built-in backend. Choose a different port.')
        with self.lock:
            if any(row['port']==port for row in self.data['profiles'].values()):
                raise ValueError('A profile already exists for this port.')
            if mode=='managed':
                with socket.socket() as sock:
                    try:
                        sock.bind(('127.0.0.1',port))
                    except OSError as err:
                        raise ValueError('This port is already in use. Choose a free port.') from err
            ident=uuid.uuid4().hex[:16]
            row=dict(id=ident,name=name,kind=kind,mode=mode,port=port)
            self.data['profiles'][ident]=row
            self.save()
            return row

    def remove_connection(self, ident, approved=False):
        """Forget an external ComfyUI profile, never stop or delete the server."""
        if approved is not True:
            raise PermissionError('Confirm removing the saved ComfyUI connection.')
        if not isinstance(ident, str):
            raise ValueError('Choose a saved external ComfyUI connection.')
        with self.lock:
            row = self.data['profiles'].get(ident)
            if not row or row.get('kind') != 'comfyui' or row.get('mode') != 'connect':
                raise ValueError('Only saved external ComfyUI connections can be removed here.')
            if ident in self.processes or any(j.get('running') and j.get('backend') == ident for j in self.jobs.values()):
                raise ValueError('Wait for this backend task to finish before removing its connection.')
            previous = self.data
            profiles = {k:v for k,v in previous['profiles'].items() if k != ident}
            bindings = {k:v for k,v in previous['bindings'].items() if v.get('backend') != ident}
            self.data = {**previous, 'profiles': profiles, 'bindings': bindings}
            try:
                self.save()
            except Exception:
                self.data = previous
                raise
            self.checks.pop(ident, None)
            return {'ok': True, 'message': 'Connection removed. The server, models and files were not changed.'}

    def _session(self):
        client=requests.Session()
        client.trust_env=False
        return client

    def test(self, ident):
        with self.lock:
            row=self.fetch(ident)
        if row['kind']=='openai':
            from openai_local import list_models
            try:
                models=list_models(row['port'])
                result={'ok':True,'message':f'Local server returned {len(models)} listed model(s). Chat support is checked when you send a message.', 'models':models}
            except (requests.RequestException,ValueError) as err:
                result={'ok':False,'message':str(err).replace('\n',' ')[:220]}
            with self.lock:
                self.checks[ident]=result
            return result
        endpoint,label=PROTOCOLS[row['kind']]
        try:
            with self._session() as client, client.get(self.url(row)+'/'+endpoint, timeout=(2,4), allow_redirects=False) as response:
                if response.status_code!=200:
                    raise ValueError(f'Local endpoint returned HTTP {response.status_code}.')
                if int(response.headers.get('content-length','0'))>PARSE_LIMIT or len(response.content)>PARSE_LIMIT:
                    raise ValueError('Unexpected response size.')
                body=response.json()
                verified=(isinstance(body,dict) and
                          (row['kind']=='ollama' and bool(re.fullmatch(r'\d+\.\d+\.\d+[-+A-Za-z0-9.]*',str(body.get('version',''))))
                           or row['kind']=='comfyui' and isinstance(body.get('system'),dict) and isinstance(body.get('devices'),list)
                           or row['kind']=='openai' and isinstance(body.get('data'),list) and all(isinstance(x,dict) and isinstance(x.get('id'),str) for x in body['data'])))
                if not verified:
                    raise ValueError('The response does not match this backend type.')
                result={'ok':True,'message':label+' responded.'+(f" Version {body['version']}." if row['kind']=='ollama' else '')}
        except (requests.RequestException,ValueError,TypeError) as err:
            result={'ok':False,'message':str(err).replace('\n',' ')[:220]}
        with self.lock:
            if ident in self.data['profiles'] or ident in {MAIN['id'], COMFY['id']}:
                self.checks[ident]=result
        return result

    def local_chat_models(self):
        # Cache successful health checks; reconnect on a first access after app launch.
        with self.lock:
            rows=[dict(row) for row in self.data['profiles'].values() if row['kind']=='openai']
        out=[]
        for row in rows:
            result=self.checks.get(row['id'])
            if result is None:
                result=self.test(row['id'])
            for tag in result.get('models',[]) if result.get('ok') else ():
                out.append({'id':f"openai-local:{row['id']}:{tag}",'name':f"{tag} ({row['name']})",'native':True})
        return out

    def local_chat_target(self, key):
        _, ident, tag=str(key).split(':',2)
        row=self.fetch(ident)
        if row['kind']!='openai':
            raise ValueError('Choose a connected local OpenAI-compatible server.')
        result=self.checks.get(ident) or self.test(ident)
        if not result.get('ok') or tag not in result.get('models',[]):
            raise ValueError('The model is not listed. Test the connection in Backends & Repositories and try again.')
        return row['port'], tag

    def start(self, ident, approved=False):
        if approved is not True:
            raise PermissionError('Approve starting the local Ollama runtime.')
        row=self.fetch(ident)
        with self.lock:
            if row['mode']=='builtin':
                if row['kind']!='ollama':
                    raise ValueError('Use Setup and diagnostics to start Creative Studio ComfyUI.')
                self.start_main()
            elif row['mode']=='managed':
                p=self.processes.get(ident)
                if p is not None and p.poll() is None:
                    pass
                else:
                    with socket.socket() as sock:
                        try:
                            sock.bind(('127.0.0.1',row['port']))
                        except OSError as err:
                            raise ValueError('The port is now occupied. No process was stopped.') from err
                    path=self.directory(row)
                    models=path/'models'
                    if models.resolve()!=models:
                        raise ValueError('The model store may not be redirected.')
                    models.mkdir(parents=True,exist_ok=True)
                    exe=Path(self.stock_ollama())
                    if not exe.is_file():
                        raise ValueError('Install the Creative Studio Ollama runtime first.')
                    env={**os.environ,'OLLAMA_HOST':f"127.0.0.1:{row['port']}",'OLLAMA_MODELS':str(models),
                         'OLLAMA_NOPRUNE':'true','OLLAMA_NO_CLOUD':'1'}
                    with (path/'ollama.log').open('ab') as log:
                        p=subprocess.Popen([str(exe),'serve'],cwd=path,env=env,stdout=log,stderr=subprocess.STDOUT,
                                           creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                    self.processes[ident]=p
            else:
                raise ValueError('Start connected backends yourself, then click Test.')
        status={'ok':False,'message':'The Ollama runtime did not start.'}
        for _ in range(14):
            status=self.test(ident)
            if status['ok']:
                return status
            if row['mode']=='managed' and self.processes[ident].poll() is not None:
                break
            time.sleep(.35)
        return status

    def stop(self, ident):
        with self.lock:
            if any(job.get('backend')==ident and job.get('running') for job in self.jobs.values()):
                raise ValueError('Wait for the import, or cancel it first.')
            p=self.processes.get(ident)
            if not p or p.poll() is not None:
                return {'ok':False,'message':'This isolated server is not running.'}
            from job_control import stop_process
            stop_process(p)
            p.wait(timeout=10)
            self.processes.pop(ident,None)
            self.checks.pop(ident,None)
        return {'ok':True,'message':'The isolated Ollama server is stopped.'}

    def close(self):
        with self.lock:
            for event in self.cancels.values():
                event.set()
            from job_control import stop_process
            for p in self.processes.values():
                try:
                    stop_process(p)
                except OSError:
                    pass

    def _link(self, entry, backend, phase, tag=None):
        with self.lock:
            self.fetch(backend)  # The profile may have been removed while inspecting a model.
            record=dict(backend=backend, model=entry['name'], phase=phase, tag=tag)
            self.data['bindings'][entry['id']]=record
            self.save()
        return record

    def binding(self, entry_id):
        with self.lock:
            return self.data['bindings'].get(entry_id)

    def link_only(self, entry, ident):
        row=self.fetch(ident)
        hint=identify(entry['local_path'],entry['category'])
        if not hint['kind'] or row['kind']!=hint['kind']:
            raise ValueError('This profile does not match the suggested backend type.')
        return self._link(entry,ident,'Linked only; no model loaded.')

    def auto_plan(self, entry, hint):
        if hint.get('action')!='register-gguf':
            return None
        executable=Path(self.stock_ollama())
        return dict(
            available=executable.is_file(), kind='ollama', artifact='standalone text GGUF',
            existing_first=True, isolated_fallback=True, downloads=False,
            inference_verified=False,
            reason='' if executable.is_file() else
                'Install or repair Creative Studio Ollama in Setup and diagnostics before using Auto. No download starts here.')

    def _auto_isolated_profile(self):
        # Prefer the reusable app-created store over proliferating model copies or profiles.
        with self.lock:
            for row in self.data['profiles'].values():
                if row.get('auto_managed') is True and row.get('kind')=='ollama' and row.get('mode')=='managed':
                    process=self.processes.get(row['id'])
                    if process is not None and process.poll() is None:
                        return dict(row)
                    with socket.socket() as sock:
                        try:
                            sock.bind(('127.0.0.1',row['port']))
                        except OSError:
                            continue
                    return dict(row)
            for _ in range(12):
                with socket.socket() as sock:
                    sock.bind(('127.0.0.1',0))
                    port=sock.getsockname()[1]
                if port in RESERVED or any(r['port']==port for r in self.data['profiles'].values()):
                    continue
                try:
                    row=self.create('Automatic local Ollama', 'ollama', 'managed', port)
                except ValueError:
                    continue
                row['auto_managed']=True
                self.save()
                return dict(row)
        raise ValueError('No free loopback port was found. No other backend was stopped.')

    def _auto_destination(self, entry, job, cancelled, isolate=False):
        cancelled()
        binding=self.binding(entry['id'])
        # Never move or replace an existing binding on automatic repair.
        if binding:
            row=self.fetch(binding['backend'])
            if isolate and not row.get('auto_managed'):
                raise ValueError('This model already has a backend. Use the existing binding or manual backend selection.')
        else:
            row=self._auto_isolated_profile() if isolate else dict(MAIN)
        cancelled()
        job.update(message='Checking '+row['name']+'.',backend=row['id'])
        try:
            start=self.start(row['id'],True)
        except (ValueError,OSError):
            if binding or row['mode']!='builtin':
                raise
            start={'ok':False}
        cancelled()
        if start.get('ok'):
            return row
        if binding or row['mode']!='builtin':
            raise ValueError('The selected Ollama backend failed its startup check. Repair it and retry.')
        row=self._auto_isolated_profile()
        cancelled()
        job.update(message='Starting a separate app-owned Ollama backend.',backend=row['id'])
        if not self.start(row['id'],True).get('ok'):
            raise ValueError('The isolated Ollama backend did not start. Check Backends & Repositories.')
        cancelled()
        return row

    def register(self, entry, ident, approved=False):
        if approved is not True:
            raise PermissionError('Confirm importing the selected model into the local Ollama store.')
        automatic=ident in {'auto','auto-isolated'}
        hint=identify(entry['local_path'],entry['category'])
        row=None if automatic else self.fetch(ident)
        if hint['action']!='register-gguf' or (row and (row['kind']!='ollama' or row['mode'] not in {'managed','builtin'})):
            raise ValueError('Choose a standalone GGUF and a Creative Studio Ollama backend.')
        if automatic and not self.auto_plan(entry,hint)['available']:
            raise ValueError(self.auto_plan(entry,hint)['reason'])

        with self.lock:
            if any(job.get('running') for job in self.jobs.values()):
                raise ValueError('Wait for the current local backend import.')
            token=uuid.uuid4().hex
            event=threading.Event()
            self.cancels[token]=event
            job=dict(running=True,message='Checking the local model file.',progress=0,backend=ident)
            self.jobs[token]=job
        manual_row=row

        def worker():
            def cancelled():
                if event.is_set():
                    raise RuntimeError('Import canceled.')

            try:
                if automatic:
                    row=self._auto_destination(entry,job,cancelled,ident=='auto-isolated')
                else:
                    row=manual_row
                    if row['mode']=='managed':
                        p=self.processes.get(row['id'])
                        if p is None or p.poll() is not None:
                            raise ValueError('Start your isolated Ollama from Backends & Repositories first.')
                    else:
                        self.start_main()

                path=Path(hint['candidate'])
                stat0=path.stat()
                size=stat0.st_size
                if not safe_file(path):
                    raise ValueError('Model file is no longer a regular local file.')
                store=Path(self.main_store()) if row['mode']=='builtin' else self.directory(row)/'models'
                if not store.is_dir():
                    raise ValueError('The destination Ollama store is unavailable. The original file is kept.')
                tag='studio-import-'+entry['id'].removeprefix('local-')+':latest'
                if not re.fullmatch(r'studio-import-[a-f0-9]{16}:latest',tag):
                    raise ValueError('This is not a registered local model entry.')
                for _ in range(12):
                    cancelled()
                    if self.test(row['id'])['ok']:
                        break
                    time.sleep(.4)
                else:
                    raise ValueError('Ollama did not respond. Test this backend before importing.')
                h=hashlib.sha256()
                read=0
                with path.open('rb') as f:
                    for block in iter(lambda:f.read(1024**2),b''):
                        cancelled()
                        h.update(block)
                        read+=len(block)
                        job.update(message='Verifying local model data.',progress=int(45*read/size))
                digest='sha256:'+h.hexdigest()
                now=path.stat()
                if now.st_size!=size or now.st_mtime_ns!=stat0.st_mtime_ns:
                    raise ValueError('The source changed during verification. Choose the model again.')
                api=self.url(row)
                with self._session() as client:
                    result=client.get(api+'/api/tags',timeout=(4,10),allow_redirects=False)
                    if result.status_code!=200:
                        raise ValueError('Cannot verify the destination inventory.')
                    already=any(m.get('name')==tag for m in result.json().get('models',[]))
                    if already:
                        old=self.binding(entry['id'])
                        if not old or old.get('tag')!=tag or old.get('backend')!=row['id']:
                            raise ValueError('A model already has this name in the selected Ollama store. No model was overwritten.')
                        job.update(ok=True,message='This model is already registered.',result=old,progress=100)
                        return
                    blob=api+'/api/blobs/'+digest
                    exists=client.head(blob,timeout=(4,10),allow_redirects=False).status_code
                    if exists==404:
                        # When the digest already exists, reuse the store blob
                        # even if there is no space for a second weight copy.
                        if shutil.disk_usage(store).free < size+64*1024**2:
                            raise ValueError('The destination store needs free space for a model copy. The original file is kept.')
                        class Upload:
                            def __len__(self):
                                return size
                            def __iter__(self):
                                sent=0
                                with path.open('rb') as f:
                                    for data in iter(lambda:f.read(1024**2),b''):
                                        cancelled()
                                        sent+=len(data)
                                        job.update(message='Copying weights into local Ollama.',progress=45+int(49*sent/size))
                                        yield data
                        result=client.post(blob,data=Upload(),headers={'Content-Type':'application/octet-stream'},
                                           timeout=(5,180),allow_redirects=False)
                        if result.status_code not in {200,201}:
                            raise ValueError('Ollama rejected the model blob: '+result.text[:250])
                    elif exists!=200:
                        raise ValueError('Ollama could not check local model blobs.')
                    cancelled()
                    job.update(message='Registering the model with Ollama.',progress=95)
                    result=client.post(api+'/api/create',json={'model':tag,'files':{path.name:digest},'stream':False},
                                       timeout=(5,180),allow_redirects=False)
                    if result.status_code!=200 or result.json().get('status')!='success':
                        raise ValueError('Ollama could not register these weights: '+result.text[:350])
                record=self._link(entry,row['id'],'Registered; inference untested.',tag=tag)
                job.update(ok=True,message='Model registered; inference has not been tested.',result=record,progress=100)
            except (OSError,ValueError,RuntimeError,requests.RequestException) as error:
                job.update(ok=False,message=str(error).replace('\n',' ')[:420])
            finally:
                job['running']=False
                with self.lock:
                    self.cancels.pop(token,None)
        threading.Thread(target=worker,daemon=True,name='local-backend-import').start()
        return token

    def poll(self, token):
        with self.lock:
            row=self.jobs.get(token)
            if row is None:
                raise ValueError('Unknown import job.')
            return dict(row)

    def cancel(self, token):
        with self.lock:
            if token in self.cancels:
                self.cancels[token].set()
        return self.poll(token)


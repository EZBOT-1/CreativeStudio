"""One private llama.cpp inference process for the exact bundled assistant checkpoint.
Uses the reviewed standalone binary distributed with the managed runtime. No Ollama service.
"""
import atexit
import hashlib
import http.client
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import tempfile
import threading
import time

from job_control import Cancelled,managed_process
from model_storage import assistant_weights
from ollama_stream import ResponseSocket

MODEL='native:qwen3-4b-q4_k_m'
NAME='Qwen3 4B · Q4_K_M'
CODER='native:qwen2.5-coder-14b-q4_k_m'
CODER_HASH='ac9bc7a69dab38da1c790838955f1293420b55ab555ef6b4615efa1c1507b1ed'
CODER_SIZE=8988110784
def coder_weight(app,root):
    from model_storage import physical_model_path
    store=physical_model_path(app,Path(root)/'Ollama/models')
    manifest=store/'manifests/registry.ollama.ai/library/qwen2.5-coder/14b'
    if manifest.stat().st_size>65536:raise ValueError('Invalid manifest size.')
    parts=json.loads(manifest.read_bytes())['layers']
    if not isinstance(parts,list) or not all(isinstance(p,dict) for p in parts):raise ValueError('Invalid layers.')
    blobs=[p.get('digest') for p in parts if p.get('mediaType')=='application/vnd.ollama.image.model']
    if blobs!=['sha256:'+CODER_HASH]:raise ValueError('No reviewed Qwen2.5-Coder 14B blob.')
    return store/'blobs'/('sha256-'+CODER_HASH)

WEIGHT_HASH='7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5'
BINARY_HASH='48a6e366bf5fa2012d947ca42cf7827378032b7066b34dcbf766353315597b93'
CUDA_HASH='6ac6b5a4919f2d1ea2fa10349af9c964b1765b96cd5dad61ef76a0ef2bbda071'

def files(app,root,model=MODEL):
    return (Path(root)/'Runtimes/ollama-0.40.25/lib/ollama/llama-server.exe',
            coder_weight(app,root) if model==CODER else assistant_weights(root,app))

def available(app,root,model=MODEL):
    try:
        exe,weight=files(app,root,model)
        return exe.is_file() and weight.stat().st_size==(CODER_SIZE if model==CODER else 2497280256)
    except (OSError,ValueError,KeyError,TypeError):return False

def row(model=MODEL):
    if model==CODER:
        return dict(row(),id=CODER,name='Qwen2.5-Coder 14B · Q4_K_M',repo='library/qwen2.5-coder:14b',
                    files=[dict(name='sha256-'+CODER_HASH,sha256=CODER_HASH,size=CODER_SIZE)])
    return dict(id=MODEL,name=NAME,adapter='engine-gguf',category='LLMs',runtime='llama.cpp',task='text',
                route='native',state='installed',tested=False,can_submit=True,can_install=False,
                can_verify=False,offload=False,format='GGUF',quantization='Q4_K_M',
                repo='Qwen/Qwen3-4B-GGUF',files=[dict(name='Qwen3-4B-Q4_K_M.gguf',sha256=WEIGHT_HASH,size=2497280256)])

def fingerprint(file):
    s=file.stat()
    return str(file.resolve()),s.st_size,s.st_mtime_ns,s.st_ino

def verify(file,expected,event,progress=None):
    h=hashlib.sha256()
    size=file.stat().st_size
    last=0
    with file.open('rb') as f:
        for block in iter(lambda:f.read(4<<20),b''):
            if event.is_set():raise Cancelled()
            h.update(block)
            if progress and time.monotonic()-last>.2:
                last=time.monotonic()
                progress(f.tell(),size)
    if h.hexdigest()!=expected:
        raise ValueError('The assistant runtime or checkpoint differs from the reviewed version. Verify it or choose External.')

class Session:
    def __init__(self):
        self.lock=threading.Lock()
        self.process=self.key=self.timer=None
        self.serial=0
        self.verified={}

    def check_file(self,path,digest,event,state):
        sig=fingerprint(path)
        if self.verified.get(digest)==sig:return
        def tick(count,total):
            state.update(generation_stage='Checking local files',verified_bytes=count,
                         stage_percent=100*count/total if total else None)
        started=time.monotonic()
        try:
            verify(path,digest,event,tick)
            if sig!=fingerprint(path):raise RuntimeError('File changed during verification.')
            self.verified[digest]=sig
        finally:
            self.verify_seconds+=time.monotonic()-started
            state.update(stage_percent=None,generation_stage='Loading GGUF')

    def close(self):
        if self.timer:self.timer.cancel()
        if self.process:
            self.process=self.key=None
            self.manager.__exit__(None,None,None)

    def release(self,serial=None):
        if not self.lock.acquire(False):return False
        try:
            if serial is not None and serial!=self.serial:return False
            had=self.process is not None
            self.close()
            return had
        finally:self.lock.release()

    def start(self,app,root,event,state):
        model=state.get('engine_model',MODEL)
        if model not in (MODEL,CODER):raise ValueError('Choose a reviewed GGUF model.')
        from gpu_distribution import primary_cuda_environment
        from hardware import query_live_gpus,ram_usage
        if not available(app,root,model):raise ValueError('Check the exact GGUF and managed llama.cpp runtime in Manage Models or choose External.')
        exe,weight=files(app,root,model)
        sig=fingerprint(exe),fingerprint(weight)
        selected=primary_cuda_environment(app=app)
        key=sig,selected.get('CUDA_VISIBLE_DEVICES')
        if self.process and self.key==key and self.process.poll() is None:return True
        self.close()
        self.check_file(exe,BINARY_HASH,event,state)
        self.check_file(weight,CODER_HASH if model==CODER else WEIGHT_HASH,event,state)
        if sig!=(fingerprint(exe),fingerprint(weight)):raise RuntimeError('The selected model changed during verification.')
        ram=ram_usage()
        if ram and ram['total_gb']-ram['used_gb']<(13 if model==CODER else 6):raise RuntimeError('Insufficient free system memory for native text.')
        cards=query_live_gpus() or []
        token=key[1] or '0'
        gpu=next((g for g in cards if token in (str(g.get('smi_index')),g.get('uuid'))),None)
        cuda=exe.parent/'cuda_v13/ggml-cuda.dll'
        self.placement='GPU requested' if gpu and (gpu.get('free_gb') or 0)>(11 if model==CODER else 5) and cuda.is_file() else 'CPU'
        state['message']='Loading '+row(model)['name']+' · '+self.placement
        env={k:v for k,v in os.environ.items() if not k.upper().startswith(('LLAMA_','GGML_','HF_','OLLAMA_'))}
        env.update(selected)
        if self.placement!='CPU':
            self.check_file(cuda,CUDA_HASH,event,state)
            env['GGML_BACKEND_PATH']=str(cuda)
            env['PATH']=str(cuda.parent)+os.pathsep+env.get('PATH','')
        env['HF_HUB_OFFLINE']='1'
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0))
            self.port=sock.getsockname()[1]
        self.token=secrets.token_urlsafe(32)
        self.alias=secrets.token_hex(12)
        with tempfile.TemporaryDirectory(dir=app) as tmp:
            tokenfile=Path(tmp)/'session'
            tokenfile.write_text(self.token+'\n',encoding='ascii')
            args=[exe,'-m',weight,'--alias',self.alias,'--offline','--no-mmproj','--no-webui',
                  '--no-models-autoload','--no-ui-mcp-proxy','--parallel','1','--host','127.0.0.1',
                  '--port',self.port,'--api-key-file',tokenfile,'-c','2048' if model==CODER else '8192','-ngl','0' if self.placement=='CPU' else '99']
            self.manager=managed_process(args,event,cwd=exe.parent,env=env,stdout=subprocess.DEVNULL)
            self.process=self.manager.__enter__()
            until=time.monotonic()+210
            while not event.wait(.12):
                if self.process.poll() is not None:raise RuntimeError('The private llama.cpp worker exited during startup. Verify the runtime and available memory.')
                if time.monotonic()>until:raise TimeoutError('The private model failed to load within 210 seconds.')
                conn=http.client.HTTPConnection('127.0.0.1',self.port,timeout=.5)
                try:
                    conn.request('GET','/v1/models',headers={'Authorization':'Bearer '+self.token})
                    reply=conn.getresponse()
                    if reply.status==200 and any(x.get('id')==self.alias for x in json.loads(reply.read(128*1024))['data']):
                        self.key=key
                        return False
                except (OSError,http.client.HTTPException):pass
                finally:conn.close()
            raise Cancelled()

    def generate(self,app,root,messages,event,state,*,limit=512,seed=42,temp=.65,thinking=False,pause=None):
        with self.lock:
            self.serial+=1
            if self.timer:self.timer.cancel()
            if event.is_set():raise Cancelled()
            begin=time.monotonic()
            self.verify_seconds=0
            state.update(engine_stage='loading',generation_stage='Loading GGUF',message='Verifying the assistant model')
            try:
                hit=self.start(app,root,event,state)
                loaded=time.monotonic()
                if event.is_set():raise Cancelled()
                payload=dict(model=self.alias,stream=True,messages=messages,temperature=temp,
                             seed=seed,max_tokens=limit,stream_options={'include_usage':True},
                             chat_template_kwargs={'enable_thinking':thinking})
                class Response(http.client.HTTPResponse):
                    def __init__(self,sock,*args,**kwargs):
                        super().__init__(ResponseSocket(sock,event),*args,**kwargs)
                conn=http.client.HTTPConnection('127.0.0.1',self.port,timeout=5)
                conn.response_class=Response
                answer=''
                done=False
                metrics={'cache_hit':hit,'verification_seconds':self.verify_seconds,
                         'model_load_seconds':0 if hit else max(0,loaded-begin-self.verify_seconds),
                         'dtype':'Q4_K_M','device':self.placement}
                try:
                    if self.process.poll() is not None:raise RuntimeError('Native worker stopped before generation.')
                    conn.request('POST','/v1/chat/completions',body=json.dumps(payload).encode(),
                                 headers={'Authorization':'Bearer '+self.token,'Content-Type':'application/json','Connection':'close'})
                    with conn.getresponse() as response:
                        if response.status!=200:raise ValueError('llama.cpp returned HTTP '+str(response.status)+'. Check context size and model compatibility.')
                        for line in response:
                            if event.is_set():raise Cancelled()
                            if pause:pause()
                            if not line.startswith(b'data:'):continue
                            data=line[5:].strip()
                            if data==b'[DONE]':break
                            packet=json.loads(data)
                            if packet.get('error'):raise RuntimeError('Native text inference failed.')
                            usage=packet.get('usage') or {}
                            for k,target in (('completion_tokens','generated_tokens'),('prompt_tokens','prompt_tokens')):
                                if type(usage.get(k)) is int:metrics[target]=usage[k]
                            timing=packet.get('timings') or {}
                            if timing.get('predicted_per_second'):metrics['tokens_per_second']=timing['predicted_per_second']
                            for choice in packet.get('choices',[]):
                                done=done or choice.get('finish_reason')=='stop'
                                delta=choice.get('delta') or {}
                                if delta.get('content'):
                                    metrics.setdefault('time_to_first_token_s',time.monotonic()-begin)
                                    answer+=delta['content']
                                state.update(engine_stage='running',generation_stage='Generating' if answer else 'Thinking',
                                             partial=answer,message='llama.cpp · '+self.placement)
                finally:conn.close()
                if event.is_set():raise Cancelled()
                if not done or not answer.strip():raise RuntimeError('Incomplete native response. Increase the response budget or shorten the request.')
                metrics['generation_seconds']=time.monotonic()-loaded
                state.update(metrics=metrics,usage=metrics.copy())
                self.timer=threading.Timer(45,self.release,(self.serial,))
                self.timer.daemon=True
                self.timer.start()
                return answer
            except BaseException:
                self.close()
                raise

TEXT=Session()
atexit.register(TEXT.release)

"""Session-scoped ownership of a single reusable native subprocess."""
import atexit
import json
import os
import subprocess
import threading
import time
from pathlib import Path

from job_control import Cancelled, managed_process

class WorkerCache:
    def __init__(self,idle_seconds=45):
        self.idle_seconds=idle_seconds
        self.lock=threading.RLock()
        self.process=None
        self.key=None
        self.timer=None
        self.generation=0

    def _close(self):
        if self.timer:self.timer.cancel()
        if self.process:
            try:
                self.process.stdin.close()
                self.process.wait(timeout=2)
            except (OSError,subprocess.TimeoutExpired):
                pass
            finally:
                self.manager.__exit__(None,None,None)
                self.log.close()
                self.process=None
                self.key=None

    def release(self,token=None):
        if not self.lock.acquire(blocking=False):return False
        try:
            if token is not None and token!=self.generation:return False
            had=self.process is not None
            self._close()
            return had
        finally:self.lock.release()

    def run(self,python,app,folder,env,request,event,poll):
        with self.lock:
            self.generation+=1
            if self.timer:self.timer.cancel()
            if event.is_set():raise Cancelled()
            root=Path(request['model_path'])
            inputs=[root] if root.is_file() else sorted(root.rglob('*'))
            files=tuple((str(p.relative_to(root)),s.st_size,s.st_mtime_ns,s.st_ino)
                        for p in inputs if p.is_file() for s in [p.stat()])
            key=(str(python),request['adapter'],request['model_id'],str(root),files,
                 request['device'],env.get('CUDA_VISIBLE_DEVICES'),request['offload'])
            if self.key!=key or self.process.poll() is not None:self._close()
            if not self.process:
                import tempfile
                self.log=tempfile.TemporaryFile(mode='w+b',dir=folder)
                self.manager=managed_process([python,'-B',app/'engine_worker.py'],event,
                        env=env,stdin=subprocess.PIPE,stdout=self.log)
                try:self.process=self.manager.__enter__()
                except BaseException:
                    self.log.close()
                    raise
                self.key=key
            reply=folder/'engine-reply.json'
            if reply.exists():
                self._close()
                raise ValueError('Engine output directory must be new.')
            try:
                self.process.stdin.write((json.dumps({'folder':str(folder)})+'\n').encode())
                self.process.stdin.flush()
                quick_until=time.monotonic()+2
                deadline=time.monotonic()+3600
                while not reply.exists():
                    if event.wait(.045 if time.monotonic()<quick_until else .12):raise Cancelled()
                    if self.process.poll() is not None and not reply.exists():
                        raise RuntimeError('Native worker exited without a result. Review runtime dependencies and free memory.')
                    if time.monotonic()>deadline:raise TimeoutError('Native worker exceeded one hour.')
                    poll()
                if event.is_set():raise Cancelled()
                if not json.loads(reply.read_text(encoding='utf-8'))['ok']:
                    self.log.seek(max(0,os.fstat(self.log.fileno()).st_size-4000))
                    tail=self.log.read().decode('utf-8','replace')
                    self._close()
                    return subprocess.CompletedProcess([],1,'',tail)
                self.timer=threading.Timer(self.idle_seconds,self.release,(self.generation,))
                self.timer.daemon=True
                self.timer.start()
                return subprocess.CompletedProcess([],0,'','')
            except BaseException:
                self._close()
                raise

CACHE=WorkerCache()
SPEECH_CACHE=WorkerCache()
atexit.register(CACHE.release)
atexit.register(SPEECH_CACHE.release)

def sample_usage(record,hardware):
    # System totals include other processes. Never present them as per-model allocations.
    from hardware import ram_usage
    stop=threading.Event()
    def observe():
        peaks={}
        while not stop.is_set():
            try:
                ram=ram_usage()
                if ram:peaks['system_ram_peak_gib']=max(peaks.get('system_ram_peak_gib',0),ram['used_gb'])
                live=dict(hardware.state)
                if live.get('vram_sample_at',0)>=record['state'].get('started_at',0):
                    for gpu in live.get('live_vram') or []:
                        key='gpu_'+str(gpu['smi_index'])+'_system_peak_gib'
                        if gpu.get('used_gb') is not None:peaks[key]=max(peaks.get(key,0),gpu['used_gb'])
                record['samples']=peaks.copy()
            except (AttributeError,TypeError,KeyError,RuntimeError,OSError,ValueError):pass
            stop.wait(1)
    threading.Thread(target=observe,name='engine-usage',daemon=True).start()
    return stop

def admit(request,entry,env):
    from hardware import query_live_gpus,ram_usage
    ram=ram_usage()
    if ram and ram['total_gb']-ram['used_gb']<max(1.0,ram['total_gb']*.05):
        raise RuntimeError('Too little available system memory. Close unused programs before retrying.')
    if request['device']!='cuda':return
    try:cards=query_live_gpus() or []
    except (OSError,ValueError,subprocess.TimeoutExpired):return
    target=env.get('CUDA_VISIBLE_DEVICES','').split(',')[0]
    card=next((row for row in cards if target in (row.get('uuid'),str(row['smi_index']))),None)
    if card is None and not target and len(cards)==1:card=cards[0]
    if card is None or card.get('free_gb') is None:return
    reserve=float(request['settings'].get('gpu_reserve_gb',1))
    if card['free_gb']<=reserve:
        raise RuntimeError('Insufficient free VRAM on the selected GPU after the configured reserve. Free VRAM and retry.')
    # The manifest's parameter count is a lower bound only for non-quantized
    # dense inference. Do not apply it to a split device map or cached weights.
    params=entry.get('parameters')
    offload=entry.get('id') and request.get('adapter') in ('diffusers','diffusers-reference','diffusers-audio','transformers')
    if (isinstance(params,(float,int)) and request.get('adapter') in ('transformers','transformers-tts')
            and not (offload and request.get('offload')) and not entry.get('quantization')
            and not (CACHE.key and CACHE.key[2]==entry.get('id')) and request.get('strict_device')
            and params*2/1024**3+reserve>card['free_gb']):
        raise RuntimeError('The FP16 weight estimate exceeds available VRAM after the configured reserve. Use supported offloading or a smaller model.')
    return {'gpu':card.get('name'),'available_gib':card['free_gb'],'reserve_gib':reserve}

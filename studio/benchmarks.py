"""Measured speed is separate from quality; all runs retain their configuration."""
from pathlib import Path
import json,time,threading,uuid,subprocess,shutil,os
from adapters import runtime_python,adapter_for
from job_control import run,Cancelled

THRESHOLDS={'TTS':('real_time_factor',[.1,.25,.5,1]),'Images':('seconds_per_image',[5,15,30,60]),
 'Music':('real_time_factor',[.25,.5,1,2]),'LLMs':('tokens_per_second',[80,40,20,10]),
 '3D':('seconds_per_mesh',[15,45,120,300]),'Rigging':('rigging_seconds',[10,30,60,180])}
def speed_rating(category,metrics):
    metric,limits=THRESHOLDS.get(category,(None,[]));value=metrics.get(metric)
    if not isinstance(value,(int,float)) or value<0:return None
    stars=next((5-i for i,limit in enumerate(limits) if (value>=limit if category=='LLMs' else value<=limit)),1)
    return {'stars':stars,'metric':metric,'value':value,'basis':'Measured locally','scope':'Only comparable at the recorded preset, resolution, dtype, steps, device and fixture.'}

class Benchmarks:
    def __init__(self,app,root,queue,hardware):
        self.app=Path(app);self.root=Path(root);self.queue=queue;self.hardware=hardware;self.jobs={}
    def start(self,entry,model_path,reference=None,preset='Balanced'):
        if any(j['state']['running'] for j in self.jobs.values()):return 'A benchmark is already running or queued.'
        folder=self.app/'benchmarks'/entry['id']/uuid.uuid4().hex;folder.mkdir(parents=True)
        event=threading.Event();state={'running':True,'message':'Benchmark queued.','started_at':0,'finished_at':0}
        request={'entry':entry,'root':str(self.root),'app':str(self.app),'model_path':str(model_path),'reference':reference,'preset':preset,'folder':str(folder),'hardware':self.hardware.snapshot()}
        (folder/'request.json').write_text(json.dumps(request,indent=2),encoding='utf-8')
        def task():
            monitor_stop=threading.Event();samples=[]
            def monitor():
                from hardware import ram_usage
                smi=shutil.which('nvidia-smi')
                while not monitor_stop.is_set():
                    sample={'at':time.time(),'ram_used_gb':(ram_usage() or {}).get('used_gb'),'device_vram_gb':[]}
                    try:
                        if smi:
                            r=subprocess.run([smi,'--query-gpu=memory.used','--format=csv,noheader,nounits'],capture_output=True,text=True,timeout=3,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                            sample['device_vram_gb']=[float(x.strip())/1024 for x in r.stdout.splitlines() if x.strip()]
                    except (OSError,ValueError,subprocess.TimeoutExpired):pass
                    samples.append(sample)
                    monitor_stop.wait(.5)
            thread=threading.Thread(target=monitor,daemon=True)
            try:
                state['message']='Running standardized '+entry['category']+' benchmark locally…';thread.start()
                legacy=entry.get('legacy_id');py=self.root/'Chatterbox/runtime2/python.exe'
                if not py.is_file():py=self.root/'Runtimes/voice/Scripts/python.exe'
                if not legacy:py=runtime_python(self.root,adapter_for(entry).id)
                env={**os.environ,'HF_HUB_OFFLINE':'1','TRANSFORMERS_OFFLINE':'1'}
                result=run([py,self.app/'benchmark_worker.py',folder/'request.json'],event,timeout=3600,env=env)
                (folder/'worker.log').write_text(result.stdout+'\n'+result.stderr,encoding='utf-8')
                if result.returncode or not (folder/'metrics.json').is_file():raise RuntimeError((result.stderr+'\n'+result.stdout)[-1800:])
                metrics=json.loads((folder/'metrics.json').read_text());metrics.update(category=entry['category'],model_id=entry['id'],preset=preset,hardware=request['hardware'],measured_at=time.time(),vram_scope='Whole-device sampling; includes other applications. Not a per-process allocation measurement.')
                if samples:metrics['peak_device_vram_gb']=max((max(s['device_vram_gb'],default=0) for s in samples),default=0)
                ram_samples=[sample['ram_used_gb'] for sample in samples if sample['ram_used_gb'] is not None]
                if ram_samples:metrics['peak_system_ram_used_gb']=max(ram_samples)
                metrics['speed_rating']=None if metrics.get('cache_reused') else speed_rating(entry['category'],metrics)
                (folder/'metrics.json').write_text(json.dumps(metrics,indent=2),encoding='utf-8')
                (folder.parent/'latest.json').write_text(json.dumps(metrics,indent=2),encoding='utf-8')
                state.update(message='Benchmark passed. Real measurements saved.',metrics=metrics,result=str(folder/'metrics.json'))
            except Cancelled:state['message']='Benchmark canceled.'
            except Exception as error:state['message']='Benchmark failed: '+str(error)
            finally:
                if (folder/'active-prompt.txt').is_file():self._cancel_prompt(folder)
                monitor_stop.set();thread.join(timeout=4) if thread.ident else None
                (folder/'vram-samples.json').write_text(json.dumps(samples),encoding='utf-8');state.update(running=False,finished_at=time.time())
        taskid=self.queue.submit('benchmark:'+entry['id'],entry['name']+' benchmark',task,state,event)
        self.jobs[entry['id']]={'state':state,'event':event,'task_id':taskid}
        return 'Benchmark added to Tasks.'
    def _cancel_prompt(self,folder):
        import requests
        try:
            ident=(folder/'active-prompt.txt').read_text().strip()
            base='http://127.0.0.1:8188/'
            requests.post(base+'queue',json={'delete':[ident]},timeout=2)
            queue=requests.get(base+'queue',timeout=2).json()
            if any(len(row)>1 and row[1]==ident for row in queue.get('queue_running',[])):
                requests.post(base+'interrupt',timeout=2)
        except (OSError,ValueError,requests.RequestException):
            pass
    def cancel(self,key):
        job=self.jobs.get(key)
        if not job:return 'No matching benchmark.'
        job['event'].set();self.queue.cancel_queued('benchmark:'+key);return 'Benchmark cancel requested.'

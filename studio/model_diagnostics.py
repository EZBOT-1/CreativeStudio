"""Sequential, persistent inference checks using the installed benchmark adapters."""
import json
import os
import threading
import time
from pathlib import Path
from tempfile import NamedTemporaryFile

import requests


class ModelDiagnostics:
    def __init__(self, app, catalog, queue, hardware):
        self.app=Path(app)
        self.catalog=catalog
        self.queue=queue
        self.hardware=hardware
        self.path=self.app/'model-diagnostics.json'
        self.lock=threading.RLock()
        self.event=threading.Event()
        self.state={'running':False,'message':'Ready','current':None}
        self.child=None
        self.readiness={}
        try:
            self.readiness=json.loads(self.path.read_text(encoding='utf-8'))
            if not isinstance(self.readiness,dict):self.readiness={}
        except (OSError,ValueError):
            pass

    def backend_checks(self):
        result=[]
        with requests.Session() as session:
            session.trust_env=False
            for name,port,route,field in (
                ('Ollama',11435,'api/version','version'),
                ('ComfyUI',8188,'system_stats','system'),
                ('PixelArtistry',8190,'system_stats','system'),
            ):
                try:
                    response=session.get(f'http://127.0.0.1:{port}/{route}',timeout=(.5,1),allow_redirects=False)
                    info=response.json().get(field) if response.ok else None
                    if isinstance(info,dict):info=info.get('comfyui_version') or 'Version unreported'
                    result.append({'name':name,'status':'Connected' if info else 'Unexpected API response','version':info})
                except (requests.RequestException,ValueError,AttributeError):
                    result.append({'name':name,'status':'Offline or unavailable','version':None})
        return result

    def snapshot(self):
        with self.lock:
            return {**self.state,'results':dict(self.readiness),'hardware':self.hardware.snapshot()}

    def write(self, ident, result):
        with self.lock:
            self.readiness[ident]=result
            with NamedTemporaryFile(dir=self.app,delete=False) as stream:
                temp=Path(stream.name)
                try:
                    stream.write(json.dumps(self.readiness,indent=2,ensure_ascii=False).encode('utf-8'))
                    stream.close()
                    os.replace(temp,self.path)
                finally:
                    stream.close()
                    temp.unlink(missing_ok=True)

    def start(self, mode='all', ident='', reference=None):
        if mode not in {'all','failed','one'}:raise ValueError('Choose a model test mode.')
        rows=[row for row in self.catalog.list() if row['installed']]
        discovered=len(rows)
        with self.lock:
            if self.state['running']:return 'A model test suite is already running.'
            if mode=='one':rows=[row for row in rows if row['id']==ident]
            if mode=='failed':rows=[row for row in rows if self.readiness.get(row['id'],{}).get('status')=='Failed']
            if not rows:return 'No installed models match this test selection.'
            if any(job['state']['running'] for job in self.catalog.benchmarks.jobs.values()):
                return 'Wait for the current benchmark before starting model tests.'
            self.event.clear()
            self.state.update(total=len(rows),discovered=discovered,completed=0,current=None)
            self.queue.submit('model-diagnostics','Installed model tests',
                              lambda:self._run(rows,reference),self.state,self.event,resource='background')
        return 'Model tests added to Tasks.'

    def cancel(self):
        with self.lock:
            self.event.set()
            if self.child:self.catalog.benchmarks.cancel(self.child)
        return 'Stopping after the active test is canceled…'

    def _run(self, rows, reference):
        for index,row in enumerate(rows,1):
            if self.event.is_set():break
            ident=row['id']
            start=time.time()
            result={'id':ident,'name':row['name'],'category':row['category'],'backend':row['backend'],'tested_at':start}
            self.state.update(current=ident,message=f'{index}/{len(rows)} · {row["name"]}')
            if row.get('hardware_blocked') or not row.get('gpu_fit',True) and not row.get('cpu_offload_eligible'):
                result.update(status='Incompatible',detail=row.get('hardware_reason') or row.get('fit_note') or 'Unavailable on detected hardware.')
            elif not row.get('benchmark_enabled'):
                result.update(status='Skipped',detail='No automated inference fixture is registered for this model.')
            elif row['category']=='TTS' and not reference:
                result.update(status='Skipped',detail='Choose a reference recording in Voice Studio for this test.')
            else:
                result.update(self._infer(ident,reference))
            result['wall_seconds']=round(time.time()-start,2)
            self.write(ident,result)
            self.state.update(completed=index,overall_percent=round(index*100/len(rows)))
        self.state.update(current=None,message='Model tests canceled.' if self.event.is_set() else 'Model tests finished. Open results to inspect each status.')

    def _infer(self, ident, reference):
        benchmarks=self.catalog.benchmarks
        try:
            entry=self.catalog.get(ident)
            with self.lock:
                if self.event.is_set():return {'status':'Canceled','detail':'Canceled before inference.'}
                message=benchmarks.start(entry,self.catalog.model_path(entry),reference,'Fast')
                if message!='Benchmark added to Tasks.':return {'status':'Skipped','detail':message}
                self.child=ident
            job=benchmarks.jobs[ident]
            while job['state']['running']:
                if self.event.wait(.25):
                    benchmarks.cancel(ident)
                    time.sleep(.25)
            state=job['state']
            metrics=state.get('metrics')
            if self.event.is_set():return {'status':'Canceled','detail':'Canceled during inference.'}
            if not metrics:
                return {'status':'Failed','detail':state.get('message','No inference result.')[:2200]}
            if metrics.get('cache_reused'):
                return {'status':'Warning','detail':'A cached generation was reused. Fresh inference is unverified.','metrics':metrics}
            if not metrics.get('output_validation'):
                return {'status':'Warning','detail':'The adapter returned metrics without validated output.','metrics':metrics}
            return {'status':'Passed','detail':'Representative inference and output validation passed.','metrics':metrics}
        except (ValueError,OSError,RuntimeError) as error:
            return {'status':'Failed','detail':str(error)[:2200]}
        finally:
            with self.lock:self.child=None

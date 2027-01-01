"""Serialize app-owned generation jobs so they do not compete for VRAM."""
import threading,time,uuid,subprocess,sys
from pathlib import Path
from collections import deque

from contextvars import ContextVar
# Associate a submission with its exact originating API call, including parallel callers.
submission_ids = ContextVar('engine_submission_ids', default=None)
# Bound to the originating Engine request only, never inherited by unrelated Studio jobs.
engine_admission_guard = ContextVar('engine_admission_guard', default=None)
mesh_continuation = ContextVar("mesh_continuation", default=None)
active_gpu_job = ContextVar("trellis_active_gpu_job", default=None)


def chained_task(fn, event, state, finish):
    def run():
        state.update(result=None,preview_model=None,kind='model',url=None)
        fn()
        if event.is_set():
            return
        result = state.get('result')
        if not result or state.get('kind')=='splat' or Path(result).suffix.lower() not in {'.obj','.glb','.ply'}:
            raise RuntimeError(state.get('message','')+' Direct3D requires an exported triangle mesh.')
        if not Path(result).is_file():
            raise RuntimeError('The starting mesh was not saved.')
        state.update(running=True,finished_at=0,preview_model=result)
        finish(Path(result),event)
    return run


# An image already owns the GPU. Capture its selected mesh adapter and
# execute it under the same task after the adapter has finished setup.
_image_stage=ContextVar("image_stage",default=None)

def run_mesh_stage(state,event,dispatch):
    if event.is_set():
        from job_control import Cancelled
        raise Cancelled()
    stages=[]
    start=state.get('started_at')
    token=_image_stage.set((state,stages))
    try:
        message=dispatch()
    finally:
        _image_stage.reset(token)
    if len(stages)!=1:raise RuntimeError(message or 'No mesh worker was started.')
    state.update(running=True,queued=False,started_at=start,phase='converting',image_generation=False)
    if not event.is_set():stages[0]()
    if state.get('result'):state.update(phase='ready',choices=[])

def in_image_stage(state):
    active=_image_stage.get()
    return active is not None and active[0] is state

class GPUQueue:
    def __init__(self):
        self.hardware=None
        self.app=None
        self.pending=deque();self.records=[];self.condition=threading.Condition();self.active=None;self.on_complete=None;self.memory_manager=None
        threading.Thread(target=self._worker,daemon=True).start()
    def submit(self,key,title,fn,state,event,resource="gpu"):
        continuation=mesh_continuation.get()
        if continuation and continuation[0] is state and resource=='gpu':
            fn=chained_task(fn,event,state,continuation[1])
            title+=' → Direct3D V3'
        guard=engine_admission_guard.get()
        if guard is not None:
            original=fn
            def checked_work():
                guard()
                return original()
            fn=checked_work
        from engine_policy import capture, check
        mode,route,model,cache=capture(key,state,self.app,continuation and continuation[0] is state)
        if resource=='gpu' and in_image_stage(state):
            check(mode,route)
            state.update(engine_route=route,engine_model=model)
            _image_stage.get()[1].append(fn)
            return None
        state.update(engine_mode=mode,engine_route=route,engine_model=model,engine_cache=cache,engine_stage='queued')
        state.pop('metrics',None)
        state.pop('engine_failure',None)
        state.pop('cleanup_error',None)
        from task_timing import estimate
        state['timing_key']=state.get('profile_key') or key+':'+title
        state.update(overall_percent=0,total_eta=None,stage_eta=None,eta=None,estimated_total_s=estimate(state['timing_key']),
                     eta_updated_at=None,_transfer_sample=None,timing_paused_seconds=0,timing_pause_started=None,
                     engine_waiting=False,timing_started_at=None)
        record={'gpu_tab':state.get('gpu_tab'),'id':uuid.uuid4().hex,'key':key,'title':title,'status':'queued','state':state,'event':event,'fn':fn,'resource':resource}
        record['requires_result']=submission_ids.get() is not None
        with self.condition:
            serialized=resource in {'gpu','local-llm','isolated-gpu'}
            state.update(running=True,queued=True,started_at=0,finished_at=0,stage_percent=None,message='Queued — waiting for the GPU.' if serialized else 'Queued for background processing.')
            record['queued_at']=time.time()
            self.records.append(record)
            if serialized:self.pending.append(record);self.condition.notify()
            else:
                try:threading.Thread(target=self._run,args=(record,),daemon=True).start()
                except Exception:
                    # Failed thread creation must not leave an immortal queued
                    # record or publish an Engine job grant for a nonexistent worker.
                    event.set();self._skipped(record)
                    state.update(running=False,queued=False,engine_waiting=False,engine_stage='failed',message='Could not start the background worker.',finished_at=time.time())
                    record['state']=dict(state);record['status']='failed';record.pop('fn',None)
                    raise
        ids=submission_ids.get()
        if ids is not None:ids.append(record['id'])
        return record['id']
    def snapshot(self,*,visible_only=False):
        from task_timing import snapshot
        import math
        def token_usage(state):
            source=state.get('usage')
            if not isinstance(source,dict):source={}
            out={}
            for key in ('prompt_tokens','generated_tokens','total_tokens'):
                value=source.get(key)
                if type(value) is int and 0<=value<=2**53-1:out[key]=value
            if 'total_tokens' not in out and 'prompt_tokens' in out and 'generated_tokens' in out:
                total=out['prompt_tokens']+out['generated_tokens']
                if total<=2**53-1:out['total_tokens']=total
            rate=source.get('tokens_per_second',state.get('tokens_per_second'))
            if type(rate) in (int,float) and math.isfinite(rate) and 0<=rate<=1_000_000:out['tokens_per_second']=rate
            return out or None
        with self.condition:
            records=[record for record in self.records
                     if not visible_only or record['state'].get('task_panel_visible',True)]
            return [{'id':r['id'],'section':r['key'],'title':r['title'],'engine_model':r['state'].get('engine_model'),'engine_route':r['state'].get('engine_route'),'engine_samples':dict(r.get('samples',{})),'status':r['status'],
                     'message':r['state'].get('message',''),'percent':None if timing.get('engine_waiting') else r['state'].get('overall_percent'),
                     'stage_percent':None if timing.get('engine_waiting') else r['state'].get('stage_percent'),'stage':r['state'].get('generation_stage') or r['state'].get('stage'),
                     'model_download':r['state'].get('model_download',False),
                     **{key:r['state'].get(key) for key in ('model_load_file','model_load_bytes','model_load_total_bytes','model_load_phase')},
                     'downloaded_bytes':r['state'].get('downloaded_bytes'),'total_download_bytes':r['state'].get('total_download_bytes'),
                     'transfer_bytes_per_second':timing.get('transfer_bytes_per_second'),
                     'usage':token_usage(r['state']),
                     'files_completed':timing.get('files_completed'),'files_total':timing.get('files_total'),
                     'runtime_steps_completed':timing.get('runtime_steps_completed'),'runtime_steps_total':timing.get('runtime_steps_total'),
                     'eta':timing.get('eta') or timing.get('total_eta') or timing.get('stage_eta'),
                     'eta_scope':'file transfer' if timing.get('eta') and (timing.get('model_download') or timing.get('stage') in {'Download','Runtime download'}) else 'current stage' if timing.get('stage_eta') and not timing.get('total_eta') else None,
                     'eta_overdue':timing.get('eta_overdue',False),'paused':r['state'].get('paused',False),
                     'production':r['state'].get('production_plan'),'measurements':r['state'].get('production_measurements'),
                     'result_kind':'model' if r['state'].get('preview_model') or str(r['state'].get('result','')).lower().endswith('.glb') else None,
                     'started_at':r['state'].get('started_at',0),'finished_at':r['state'].get('finished_at',0)} for r in records[-15:] for timing in (snapshot(r['state']),)]
    @staticmethod
    def _skipped(record):
        cleanup=record.pop('skipped',None)
        if cleanup:
            try:cleanup()
            except Exception:record['state']['cleanup_error']='Task cleanup could not complete.'

    def cancel_queued(self,key,event=None):
        with self.condition:
            for record in list(self.pending):
                if record['key']==key and (event is None or record['event'] is event):
                    record['event'].set();self.pending.remove(record);self._skipped(record);record['state'].update(running=False,queued=False,engine_waiting=False,engine_stage='canceled',message='Queued task canceled.',finished_at=time.time());record['state']=dict(record['state']);record.pop('fn',None);record['status']='canceled';return True
        return False
    def clear_finished(self):
        with self.condition:
            before=len(self.records);self.records=[r for r in self.records if r['status'] in {'queued','running'}];return before-len(self.records)
    def release_idle_memory(self):
        from vram_release import ACTIVE,blocked_result
        # Hold the submission barrier: no app job can start during a manual
        # release and queued/background jobs are never displaced.
        with self.condition:
            if self.active is not None or any(r['status'] in ACTIVE for r in self.records):
                return blocked_result('A task is running or queued. Wait for it to finish before freeing VRAM.')
            from engine_runtime import CACHE
            from engine_text import TEXT
            from engine_runtime import SPEECH_CACHE
            from trellis_persistent_service import retire
            native_freed=TEXT.release() | CACHE.release() | SPEECH_CACHE.release() | retire(self.app)
            if native_freed and self.memory_manager is None:
                return {'status':'released','message':'Unloaded the idle native worker.','engines':['CreativeStudio Engine']}
            if self.memory_manager is None:
                return {'status':'unavailable','message':'Local VRAM management is not available.', 'engines':[]}
            result=self.memory_manager.release()
            if native_freed:result['message']='Unloaded the idle native worker. '+result.get('message','')
            return result

    def _release_before_job(self,record):
        from vram_release import ACTIVE,SERIALIZED,keep_for
        if self.memory_manager is None or record.get('resource') not in SERIALIZED:
            return
        with self.condition:
            # Pending serial tasks have not acquired the GPU. Background work
            # is independent and may be using it (including CPU fallbacks).
            if any(row is not record and row['status'] in ACTIVE and
                   (row.get('resource') not in SERIALIZED or row['status'] != 'queued')
                   for row in self.records):
                return
            if record['event'].is_set():
                return
            try:
                result=self.memory_manager.release(keep_for(record),canceled=record['event'])
                record['state']['idle_memory_release']=result['message']
            except Exception:
                # Releasing caches is an optimization, not a task prerequisite.
                record['state']['idle_memory_release']='Idle memory release unavailable.'

    def _worker(self):
        while True:
            with self.condition:
                while not self.pending:self.condition.wait()
                record=self.pending.popleft();self.active=record
            self._run(record)
    def _start_fan_boost(self):
        from app_settings import load
        if sys.platform!='win32' or not getattr(sys,'frozen',False):return None
        app=Path(sys.executable).resolve().parent
        if not load(app)['gpu_fan_boost']:return None
        try:
            logs=app/'logs';logs.mkdir(exist_ok=True)
            with (logs/'fan-boost.log').open('ab') as log:
                return subprocess.Popen([app/'CreativeStudio-MCP.exe','--fan-boost-worker'],
                                        stdin=subprocess.PIPE,stdout=log,stderr=log,
                                        creationflags=subprocess.CREATE_NO_WINDOW)
        except OSError:
            return None

    def _run(self,record):
        state=record['state'];event=record['event']
        if event.is_set():
            with self.condition:
                state.update(running=False,queued=False,engine_waiting=False,engine_stage='canceled',message='Queued task canceled.',finished_at=time.time());record['status']='canceled';record['state']=dict(state)
                self._skipped(record)
                record.pop('fn',None)
                if self.active is record:self.active=None
            return
        record['status']='running';state.update(queued=False,started_at=time.time(),message='Starting '+record['title'].lower()+'…')
        record_usage=None;maintenance=None
        from engine_policy import active_mode,check
        selection=active_mode.set(state['engine_mode'])
        try:
            check(state['engine_mode'],state['engine_route'])
            from trellis_persistent_service import before_job,begin_model_change
            if self.app is not None and record['resource']=='download':maintenance=begin_model_change(self.app)
            else:before_job(self.app,state.get('engine_model'),record['resource'])
            state['engine_stage']='loading'
            # Wait for external Comfy jobs rather than interfering with them.
            if record.get('resource','gpu') in {'gpu','local-llm','isolated-gpu'}:
                import requests
                from concurrent.futures import ThreadPoolExecutor
                def probe(port):
                    return requests.get(f'http://127.0.0.1:{port}/queue',timeout=(.2,2)).json()
                ports=(8188,8190)
                with ThreadPoolExecutor(max_workers=2) as pool:
                    probes={port:pool.submit(probe,port) for port in ports}
                waited=False
                for port in ports:
                    busy_since=None
                    try:
                        # Bound the loopback connection separately. Windows can take
                        # two seconds per absent server even for a warm native job.
                        queue=probe(port) if waited else probes[port].result()
                        while queue.get('queue_running') or queue.get('queue_pending'):
                            waited=True
                            if busy_since is None:busy_since=time.monotonic()
                            remaining=120-(time.monotonic()-busy_since)
                            if remaining<=0:
                                raise TimeoutError(f'The local engine on port {port} is still running another job. Retry after that job finishes.')
                            detail=f'Another job is using the local engine. Waiting for up to {max(1,int(remaining))} s.'
                            state.update(engine_waiting=True,engine_wait_detail=detail,message=detail)
                            if event.wait(1):
                                from job_control import Cancelled
                                raise Cancelled('Canceled while waiting for the local engine')
                            queue=requests.get(f'http://127.0.0.1:{port}/queue',timeout=5).json()
                    except (requests.RequestException,ValueError) as error:
                        if busy_since is not None:
                            raise RuntimeError(f'The local engine on port {port} stopped responding while busy. Retry once the other job finishes.') from error
                    finally:
                        state.pop('engine_wait_detail',None)
            if event.is_set():
                from job_control import Cancelled
                raise Cancelled('Canceled before memory preparation')
            if record['resource'] in {'gpu','local-llm','isolated-gpu'}:
                from engine_runtime import CACHE
                from engine_text import TEXT,MODEL,CODER
                if state.get('engine_model') not in (MODEL,CODER):TEXT.release()
                if not state.get('engine_cache') or not CACHE.key or CACHE.key[2]!=state.get('engine_model'):
                    CACHE.release()
            self._release_before_job(record)
            if event.is_set():
                from job_control import Cancelled
                raise Cancelled()
            state.update(engine_waiting=False,timing_started_at=time.time())
            if self.hardware:
                from engine_runtime import sample_usage
                record['sampling_stop']=sample_usage(record,self.hardware)
            if state.get('production_plan'):
                from production_workflows import track
                app=Path(sys.executable).resolve().parent if getattr(sys,'frozen',False) else Path(__file__).resolve().parent
                record_usage=track(app,state)
            fan_worker = self._start_fan_boost() if record.get('resource')=='gpu' else None
            try:
                from gpu_distribution import gpu_tab, queue_gpu_tab
                token=gpu_tab.set(record.get('gpu_tab') or queue_gpu_tab(record['key']))
                state['engine_stage']='running'
                record.pop('skipped',None)
                own=active_gpu_job.set((self,record) if record['resource']=='gpu' and self.active is record else None)
                try:record['fn']()
                finally:
                    active_gpu_job.reset(own)
                    gpu_tab.reset(token)
            finally:
                if fan_worker is not None:
                    fan_worker.stdin.close()
                    try:fan_worker.wait(timeout=5)
                    except subprocess.TimeoutExpired:pass
            missing=record.get('requires_result') and state['engine_route'] in ('native','external','mixed') and not state.get('result')
            if missing and not event.is_set() and not any(k in str(state.get('message','')).lower() for k in ('failed','could not','cannot')):
                state['message']='No completed output was returned. '+str(state.get('message',''))
            # A returned model can itself contain words like 'failed'. Only use
            # legacy message heuristics where a producer lacks an output receipt.
            failure=missing or bool(state.get('engine_failure')) or (not state.get('result') and any(x in str(state.get('message','')).lower() for x in ('failed','could not','cannot')))
            record['status']='canceled' if event.is_set() else ('failed' if failure else 'finished')
        except Exception as error:
            state['message']='Task canceled.' if event.is_set() else 'Task failed: '+str(error);record['status']='canceled' if event.is_set() else 'failed'
        finally:
            if maintenance is not None:maintenance.close()
            self._skipped(record)
            active_mode.reset(selection)
            state['engine_stage']=record['status']
            stop=record.pop('sampling_stop',None)
            if stop:stop.set()
            if record_usage:
                try:record_usage(record['status'])
                except (OSError,ValueError):pass
                except Exception as error:state['measurement_error']=str(error)
            if record['status']=='finished':
                from task_timing import record as record_duration
                state.update(overall_percent=100,total_eta=0)
                try:record_duration(state['timing_key'],max(0,time.time()-(state.get('timing_started_at') or state['started_at'])-state.get('timing_paused_seconds',0)))
                except OSError:pass
            with self.condition:
                state.update(running=False,queued=False,engine_waiting=False,finished_at=time.time())
                record['state']=dict(state)
            record.pop('fn',None)
            with self.condition:
                if self.active is record:self.active=None
            if self.on_complete:
                try:self.on_complete()
                except Exception:pass





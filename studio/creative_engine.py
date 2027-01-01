"""CreativeStudio Engine v1. Desktop bridge only. No listening socket or arbitrary routes."""
import base64
import json
import math
import threading
import time
import uuid
from pathlib import Path

from engine_profiles import options,config
from engine_registry import (MODES,Settings,inventory,mode_for,redact,require_route,
                             summarize,manifest,verify,BLOCKING_INTEGRITY)
from gpu_queue import submission_ids,engine_admission_guard
from job_control import Cancelled

_INIT=threading.Lock()
_METRICS=('peak_reserved_vram_mib','generation_seconds','model_load_seconds','generated_tokens','prompt_tokens','interpolated_frames','source_frames',
          'peak_reserved_vram_gb','preparation_seconds','export_seconds','verification_seconds',
          'tokens_per_second','time_to_first_token_s','audio_duration_s','real_time_factor',
          'peak_allocated_vram_gb','process_peak_rss_bytes','device','dtype','cache_hit')
_OPERATIONS=('trellis_persistence','shape_models','session_results','session_jobs','run_model','info','configure','models','describe','verify','validate','submit','jobs',
             'job','cancel','read','install_plan','install','repair_plan','remove_plan','remove',
             'transfer','cancel_transfer','transcribe','remove_background','image_to_shape','text_to_shape','updates','update','workflows','workflow')
def metrics(state):
    result={}
    for source in [state.get('usage'),state.get('metrics')]:
        if not isinstance(source,dict):continue
        for key in _METRICS:
            value=source.get(key)
            if type(value) in (int,float,bool) and math.isfinite(value) or key in ('device','dtype') and isinstance(value,str):
                result[key]=value
    m=state.get('metrics') or {}
    if isinstance(m,dict):
        for key in ('steps','triangles','vertices','inference_steps','resolution'):
            value=m.get(key)
            if type(value)==int and value>0:result[key]=value
            elif key=='resolution' and type(value)==list and len(value)==2 and all(type(v)==int and v>0 for v in value):result[key]=value
    # Fixed worker receipts use native GiB and full worker duration. Keep that
    # duration separate from sampling-only generation time and system-wide peaks.
    fixed=state.get('engine_model')
    if isinstance(m,dict) and state.get('engine_route')=='native':
        aliases={
            'trellis-native-512':{'worker_seconds':'seconds','peak_reserved_vram_gb':'peak_reserved_vram_gib','peak_allocated_vram_gb':'peak_allocated_vram_gib'},
            'vecshape-native':{'worker_seconds':'seconds'},
            'pixal-wangp-1536':{'worker_seconds':'seconds'},
            'studio:hi3d':{'worker_seconds':'elapsed','peak_reserved_vram_gb':'peak_reserved_gib'}
        }.get(fixed,{})
        for public,private in aliases.items():
            value=m.get(private)
            if public not in result and type(value) in (int,float) and math.isfinite(value) and value>=0:result[public]=value
    loads=m.get('tower_load_seconds') if isinstance(m,dict) else None
    if isinstance(loads,dict) and loads and all(type(v) in (int,float) and math.isfinite(v) and v>=0 for v in loads.values()):
        result['tower_load_seconds']={k:loads[k] for k in ('ss','shape','shape_1024','tex','tex_1024') if k in loads}
        result['model_load_seconds']=sum(result['tower_load_seconds'].values())
    return result

def report(record):
    s=record['state']
    status=record['status']
    if status=='finished':status='completed'
    if status=='completed' and record.get('requires_result',True) and s.get('engine_route') in {'native','external'} and not s.get('result'):
        status='failed'
    if status in ('queued','running') and record['event'].is_set():status='canceling'
    elif status=='running' and s.get('engine_stage')=='loading':status='loading'
    elapsed=round(max(0,(s.get('finished_at') or time.time())-s['started_at']),3) if s.get('started_at') else None
    progress=s.get('stage_percent')
    if type(progress) not in (int,float) or not 0<=progress<=100:progress=None
    return dict(id=record['id'],status=status,model=s.get('engine_model'),route=s.get('engine_route'),
                stage=redact(s.get('generation_stage') or s.get('stage') or ''),
                error=redact(s.get('message','')) if status=='failed' else None,
                elapsed_seconds=elapsed,metrics=metrics(s),stage_percent=progress,
                warnings=[redact(w) for w in (s.get('export_warnings') or [])[:4]],
                sampled_system_peaks=dict(record.get('samples',{})),
                integrity=s.get('integrity'),verified_bytes=s.get('verified_bytes'))

def ollama_models():
    from chat_model_registry import installed_inventory
    import requests
    try:items=installed_inventory()
    except (requests.RequestException,ValueError):return []
    result=[]
    for name,row in items.items():
        details=row.get('details') or {}
        if row.get('remote_host') or row.get('remote_model') or 'cloud' in name.lower():continue
        result.append(dict(id='ollama:'+name,name=name,category='LLMs',route='external',
            adapter='ollama',task='text',state='installed',runtime='Ollama',digest=row.get('digest'),
            format=details.get('format'),quantization=details.get('quantization_level'),
            architecture=details.get('family'),size_bytes=row.get('size'),can_submit=bool(row.get('digest'))))
    return result

def external_text(row,payload,state,event,app):
    from ollama_stream import open_chat
    from chat_workspace import OLLAMA
    if not any(r['id']==row['id'] and r['digest']==row['digest'] for r in ollama_models()):
        raise ValueError('The selected model changed. Refresh installed models.')
    state.update(engine_stage='loading',message='Loading '+row['name'])
    body={'model':row['name'],'messages':[{'role':'user','content':payload['prompt']}],'stream':True,
          'options':{'num_predict':{'Fast':64,'Balanced':256,'Quality':512}[payload['preset']]}}
    if payload.get('seed') is not None:body['options']['seed']=payload['seed']
    final=None
    # Reuse the app's local-only, socket-cancelable streaming reader. A slow
    # first token or large cold load must not be mistaken for a lost service.
    with open_chat(OLLAMA+'chat',json=body,cancel=event,connect_timeout=5) as response:
        if response.status_code!=200:raise RuntimeError(f'Local Ollama returned HTTP {response.status_code}. Check the model in Chat.')
        for line in response.iter_lines():
            if event.is_set():raise Cancelled()
            if not line.strip():continue
            chunk=json.loads(line)
            if chunk.get('error'):raise RuntimeError(redact(chunk['error']))
            if chunk.get('model') and chunk['model']!=row['name']:raise RuntimeError('The runtime returned a different model.')
            state.update(engine_stage='running',message='Generating text',
                         stream=state.get('stream','')+(chunk.get('message') or {}).get('content',''))
            if chunk.get('done'):
                final=chunk
                break
    if event.is_set():raise Cancelled()
    if not final or not state.get('stream','').strip():raise RuntimeError('The engine returned no complete response.')
    if final.get('done_reason')=='length':raise ValueError('The response hit the selected token limit. Choose a longer preset.')
    m={}
    for source,key in [('eval_count','generated_tokens'),('prompt_eval_count','prompt_tokens')]:
        if source in final:m[key]=final[source]
    if 'load_duration' in final:m['model_load_seconds']=final['load_duration']/1e9
    if final.get('eval_duration'):
        m['generation_seconds']=final['eval_duration']/1e9
        if 'eval_count' in final:m['tokens_per_second']=final['eval_count']/m['generation_seconds']
    path=app/'generated'/'engine'/uuid.uuid4().hex/'answer.txt'
    path.parent.mkdir(parents=True)
    path.write_text(state['stream'],encoding='utf-8')
    state.update(result=str(path),metrics=m,message='Text ready.')

class Engine:
    def __init__(self,catalog):
        self.catalog=catalog
        self.queue=catalog.queue
        self.queue.app=catalog.app
        self.settings=Settings(catalog.app)
        self.lock=threading.RLock()
        self.grants={}
        self.output_stamps={}
        self.plans={}
        self.integrity={}

    def _fingerprint(self,entry):
        parts=[]
        for item in manifest(self.catalog,entry):
            path=Path(item['destination'])
            try:
                info=path.stat()
                parts.append((str(path),info.st_size,info.st_mtime_ns,info.st_ino))
            except OSError:
                parts.append((str(path),None))
        return (entry.get('revision'),tuple(parts))

    def _verify(self,entry,state,event):
        stamp=self._fingerprint(entry)
        try:verify(self.catalog,entry,state,event)
        finally:
            if state.get('integrity') and not event.is_set():
                try:current=self._fingerprint(entry)
                except (OSError,ValueError,KeyError):current=None
                if stamp!=current:
                    state['integrity']='changed'
                    self.integrity[entry['id']]=(current,'changed')
                    raise ValueError('Model files changed. Verify again when installation finishes.')
                self.integrity[entry['id']]=(stamp,state['integrity'])

    def integrity_guard(self,ident):
        checked=self.integrity.get(ident)
        if not checked:return None
        stamp,verdict=checked
        if verdict in BLOCKING_INTEGRITY or verdict!='verified':
            raise ValueError('Model files need verification or repair before running.')
        def check():
            try:current=self._fingerprint(self.catalog.get(ident))
            except (OSError,ValueError,KeyError):current=None
            latest=self.integrity.get(ident)
            if current!=stamp:
                # Never overwrite a newer successful verification of new bytes;
                # the old queued approval still belongs to its original stamp.
                if not (latest and latest==(current,'verified')):self.integrity[ident]=(current,'changed')
                raise ValueError('The queued model changed since approval. Verify and submit again.')
            if latest!=(stamp,'verified'):
                raise ValueError('The queued verification is no longer current. Verify and submit again.')
        check()
        return check
    def _rows(self):
        rows=inventory(self.catalog)
        import engine_text
        for model in (engine_text.MODEL,engine_text.CODER):
            if engine_text.available(self.catalog.app,getattr(self.catalog,'root',self.catalog.app.parent),model):
                rows.append(engine_text.row(model))
        for row in rows:
            ident=row['id']
            checked=self.integrity.get(ident)
            if not checked:continue
            try:current=self._fingerprint(self.catalog.get(ident))
            except (OSError,ValueError,KeyError):current=None
            if current!=checked[0]:
                row.update(integrity='changed',can_submit=False)
                continue
            row['integrity']=checked[1]
            if checked[1] in BLOCKING_INTEGRITY:row['can_submit']=False
            if checked[1] in ('incomplete','corrupt','unreadable'):
                row.update(state=checked[1],can_submit=False)
        from engine_models import actions
        for row in rows:
            row['actions']=actions(row)
            row['presets']=options(row)
            if row['state']=='reference-only' or not row.get('route'):
                row['limitations']='Publisher reference only' if row['state']=='reference-only' else 'No reviewed inference adapter'
            elif row.get('integrity') in BLOCKING_INTEGRITY:
                row['limitations']='Model file integrity is '+row['integrity']+'. Verify again or repair the installation before running.'
            elif not row['actions']:
                row['limitations']='Requires the original studio controls'
        return rows

    def model(self,ident):
        rows=ollama_models() if ident.startswith('ollama:') else self._rows()
        row=next((r for r in rows if r['id']==ident),None)
        if not row:raise ValueError('Model not found. Refresh installed models.')
        return row

    def validate(self,p):
        if set(p)-{'id','prompt','seed','preset','offload','approved','mode','task'}:
            raise ValueError('Unexpected generation option. Use the studio for reference inputs.')
        row=self.model(p['id'])
        if row.get('integrity') in BLOCKING_INTEGRITY:raise ValueError('Model files need verification or repair before running.')
        if not row.get('can_submit'):raise ValueError('No ready prompt adapter. Check this model in its studio.')
        if p.get('task',row['task'])!=row['task']:raise ValueError('Incompatible operation.')
        mode=mode_for(self.catalog.app)
        require_route(mode,row['route'])
        require_route(p.get('mode',mode),row['route'])
        if not isinstance(p.get('prompt'),str) or not 1<=len(p['prompt'].strip())<=20000 or len(p['prompt'])>20000:
            raise ValueError('Enter 1 to 20,000 characters.')
        if p.get('preset','Balanced') not in ('Fast','Balanced','Quality'):raise ValueError('Invalid preset.')
        if 'seed' in p and (type(p['seed'])!=int or not 0<=p['seed']<2**32 or row['adapter'] not in ('transformers-tts','diffusers','ollama','engine-gguf')):
            raise ValueError('Unsupported seed.')
        if type(p.get('offload',False))!=bool or p.get('offload') and not row.get('offload'):
            raise ValueError('Offloading is unavailable for this adapter.')
        return row

    def submit(self,p,checking=False):
        ids=[]
        token=submission_ids.set(ids)
        guard_token=None
        try:
            ident=p['id']
            if checking:
                entry=self.catalog.get(ident)
                manifest(self.catalog,entry)
                if any(r['key'].startswith('engine-verify:') and r['status'] in ('queued','running') for r in self.queue.records):
                    raise ValueError('Wait for the current verification to finish.')
                state={'engine_model':ident,'engine_route':'verify','stage':'File integrity'}
                event=threading.Event()
                self.queue.submit('engine-verify:'+ident,'Verify '+entry['name'],
                    lambda:self._verify(entry,state,event),state,event,resource='cpu')
            else:
                if p.get('approved') is not True:raise PermissionError('Approve this model run.')
                row=self.validate(p)
                guard_token=engine_admission_guard.set(self.integrity_guard(ident))
                budget=config(row,'prompt',p.get('preset'))
                p=dict(p,preset=p.get('preset','Balanced'))
                if row['adapter']=='engine-gguf':
                    from engine_text import TEXT,CODER
                    state={'engine_model':ident,'engine_route':'native'}
                    event=threading.Event()
                    def write():
                        messages=[{'role':'user','content':p['prompt']}]
                        if ident==CODER:
                            messages.insert(0,{'role':'system','content':'You are Qwen, created by Alibaba Cloud. You are a helpful assistant.'})
                        answer=TEXT.generate(self.catalog.app,getattr(self.catalog,'root',self.catalog.app.parent),
                            messages,event,state,temp=.8 if ident==CODER else .65,
                            limit={'Fast':64,'Balanced':256,'Quality':512}[p['preset']],seed=p.get('seed',42))
                        if event.is_set():raise Cancelled()
                        path=self.catalog.app/'generated'/'engine'/uuid.uuid4().hex/'answer.txt'
                        path.parent.mkdir(parents=True)
                        path.write_text(answer,encoding='utf-8')
                        state.update(result=str(path),stream=answer,message='Text ready.')
                    self.queue.submit('engine-text:'+ident,'Text · '+row['name'],write,state,event,resource='local-llm')
                elif row['route']=='external':
                    state={'engine_model':ident,'engine_route':'external'}
                    event=threading.Event()
                    self.queue.submit('engine-text:'+ident,'Text · '+row['name'],
                        lambda:external_text(row,p,state,event,self.catalog.app),state,event,resource='local-llm')
                else:
                    settings={**budget,**{k:p[k] for k in ('seed',) if k in p}}
                    message=self.catalog.generate(ident,p['prompt'],p['preset'],p.get('offload',False),settings=settings)
                    if not ids:raise ValueError(message)
        finally:
            if guard_token is not None:engine_admission_guard.reset(guard_token)
            submission_ids.reset(token)
        if len(ids)!=1:raise ValueError('No single job was submitted.')
        self.grants[ids[0]]=ident
        return {'job_id':ids[0]}

    def image_stage(self,operation,p):
        from PIL import Image
        from engine_policy import declare
        matte=operation=='remove_background'
        text_mode=operation=='text_to_shape'
        ident='birefnet' if matte else p.get('model')
        source_only=ident=='cas4'
        if operation=='image_to_shape':
            from fixed_native_geometry import MODELS,submit as fixed_submit
            if ident in MODELS:return fixed_submit(self,p)
        keys={'approved','id'}
        if not matte:
            if ident not in ('blip512','blip1024','cas4'):raise ValueError('Choose an available shape engine.')
            keys.update(('model','seed'))
            if not source_only:keys.update(('noncommercial_confirmed','geometry_only','views' if not text_mode else 'prompt'))
        if set(p)-keys or p.get('approved') is not True:raise PermissionError('Approve only supported inputs for this stage.')
        if text_mode and (source_only or 'id' in p):raise ValueError('Use a BLIP model and a text description only.')
        if not (matte or source_only) and p.get('noncommercial_confirmed') is not True:
            raise PermissionError('Confirm non-commercial BLIP use first.')
        if type(p.get('seed',0)) is not int or not 0<=p.get('seed',0)<2**32:raise ValueError('Invalid seed.')
        if type(p.get('geometry_only',False)) is not bool:raise ValueError('Invalid geometry choice.')
        require_route(mode_for(self.catalog.app),'native')
        app=self.catalog.app
        opt={'shape_seed':p.get('seed',0),'shape_geometry':p.get('geometry_only',False)}
        if source_only:opt['source_only']=True
        if text_mode:
            prompt=p.get('prompt')
            if type(prompt)!=str or not prompt.strip() or len(prompt)>2000 or '\x00' in prompt:
                raise ValueError('Enter a BLIP description of up to 2,000 characters.')
            opt['shape_text']=prompt.strip()
        views=p.get('views',[])
        if type(views)!=list or len(views)>3:raise ValueError('Supply up to three additional image results.')
        ids=[] if text_mode else [p.get('id'),*views]
        if any(type(k)!=str or not k for k in ids) or len(set(ids))!=len(ids):raise ValueError('Choose different image results for each view.')
        paths=[]
        for key in ids:
            source=self.job('job',{'id':key})
            if not source.get('file','').lower().endswith(('.png','.jpg','.jpeg','.webp')):
                raise ValueError('Choose a completed image from this session.')
            path=app/'generated'/source['file']
            if path in paths:raise ValueError('Choose different images.')
            paths.append(path)
        state={}
        event=threading.Event()
        declare(state,'native',ident,cache=matte)
        def work():
            for key,path in zip(ids,paths):
                if event.is_set():raise Cancelled()
                fresh=self.job('job',{'id':key})
                if path.resolve()!=path or path!=app/'generated'/fresh['file']:
                    raise ValueError('The selected image changed after submission.')
                with Image.open(path,formats=('PNG','JPEG','WEBP')) as image:
                    if image.width*image.height>32_000_000:raise ValueError('Use an image under 32 megapixels.')
                    if matte:
                        from engine_matte import remove
                        output=remove(app,self.catalog.root,image.convert('RGBA'),state,event)
                        if event.is_set():raise Cancelled()
                        target=app/'generated'/'engine'/uuid.uuid4().hex/'foreground.png'
                        target.parent.mkdir(parents=True)
                        output.save(target)
                        state.update(result=str(target),message='Foreground saved.')
                        return
                    image.verify()
            from shape_engine import generate
            generate(app,ident,list(map(str,paths)),opt,state,event)
        key=self.queue.submit('engine-image:'+ident,ident+' · '+('GeoFunc source' if source_only else operation.replace('_',' ')),work,state,event)
        self.grants[key]=ident
        return {'job_id':key}

    def transcribe(self,p):
        """Only consume a WAV granted by this exact engine session."""
        import os
        from job_control import run
        from transcribe_worker import installed,REVISION
        if set(p)!={'id','approved'} or p.get('approved') is not True:
            raise PermissionError('Approve transcription of the selected output.')
        require_route(mode_for(self.catalog.app),'native')
        job=self.job('job',p)
        if not job.get('file','').lower().endswith('.wav'):raise ValueError('Choose a completed WAV result.')
        app=self.catalog.app
        root=self.catalog.root
        python=root/'Runtimes/voice/Scripts/python.exe'
        if not python.is_file() or not installed(root):
            raise ValueError('Set up Whisper Tiny English and the local Voice runtime in Voice Studio.')
        receipt=json.loads((root/'Transcription/whisper-tiny.en/verified.json').read_text(encoding='utf-8'))
        if receipt.get('revision')!=REVISION:raise ValueError('Repair the Whisper Tiny English checkpoint.')
        source=app/'generated'/job['file']
        state={'engine_model':'whisper-tiny-en','engine_route':'native','stage':'Transcription'}
        event=threading.Event()
        def work():
            if source.resolve()!=source or not source.is_file():raise ValueError('The audio file changed.')
            path=app/'generated'/'engine'/uuid.uuid4().hex/'transcript.txt'
            path.parent.mkdir(parents=True)
            env={**os.environ,'HF_HUB_OFFLINE':'1','TRANSFORMERS_OFFLINE':'1',
                 'HF_DATASETS_OFFLINE':'1','CUDA_VISIBLE_DEVICES':'-1'}
            state.update(message='Transcribing with Whisper Tiny English')
            result=run([python,'-B',app/'transcribe_worker.py','--local',root,source,path],event,timeout=600,env=env)
            if result.returncode or not path.is_file() or not path.stat().st_size:
                raise RuntimeError('No transcript. Check Voice Studio and the selected audio.')
            state.update(result=str(path),stream=path.read_text(encoding='utf-8'),message='Transcript ready.')
        key=self.queue.submit('engine-transcribe:'+uuid.uuid4().hex,'Whisper Tiny English',work,state,event,'cpu')
        self.grants[key]='whisper-tiny-en'
        return {'job_id':key}

    def job(self,operation,p):
        job_id=p['id']
        if job_id not in self.grants:raise ValueError('Unknown session job.')
        with self.queue.condition:
            record=next((r for r in self.queue.records if r['id']==job_id),None)
            if not record:raise ValueError('Job history was cleared.')
            if operation=='cancel' and record['status'] in ('running','queued'):
                record['event'].set()
                self.queue.cancel_queued(record['key'],record['event'])
            item=report(record)
            state=record['state']
            if 'stream' in state:item['text']=state['stream']
            elif state.get('partial'):item['text']=state['partial']
            path=state.get('result') if item['status']=='completed' else None
        if path:
            root=(self.catalog.app/'generated').resolve()
            target=Path(path).resolve(strict=True)
            if (root.parent!=self.catalog.app.resolve() or not target.is_relative_to(root) or
                    target.suffix.lower() not in ('.txt','.wav','.png','.glb','.jpg','.jpeg','.webp','.mp4','.webm','.ply') or not target.is_file()):
                raise PermissionError('Output is outside the generated file library.')
            info=target.stat()
            stamp=(str(target),info.st_ino,info.st_mtime_ns,info.st_size)
            if self.output_stamps.setdefault(job_id,stamp)!=stamp:
                raise ValueError('This session output has changed. Generate a new result before reusing it.')
            item.update(file=target.relative_to(root).as_posix(),bytes=info.st_size)
            if operation=='read':
                offset=p.get('offset',0)
                if type(offset)!=int or not 0<=offset<=item['bytes']:raise ValueError('Invalid offset.')
                with target.open('rb') as stream:
                    stream.seek(offset)
                    item['data']=base64.b64encode(stream.read(256*1024)).decode('ascii')
        elif operation=='read':raise ValueError('No completed output.')
        return item

    def call(self,op,p):
        if op not in _OPERATIONS or type(p)!=dict:raise ValueError('Unknown v1 request.')
        if op=='info':
            from trellis_persistent_service import enabled
            return dict(version=1,mode=mode_for(self.catalog.app),modes=MODES,operations=_OPERATIONS,trellis_persistence=enabled(self.catalog.app))
        if op=='configure':
            mode=self.settings.set(p.get('mode'))
            from trellis_persistent_service import retire
            if mode!='native':retire(self.catalog.app)
            return dict(mode=mode)
        if op=='trellis_persistence':
            from trellis_persistent_service import enabled,set_enabled
            if not p:return {'enabled':enabled(self.catalog.app)}
            if set(p)!={'enabled'}:raise ValueError('Choose the persistent TRELLIS preference.')
            return {'enabled':set_enabled(self.catalog.app,p['enabled'])}
        if op=='shape_models':
            if p:raise ValueError('No options expected.')
            from shape_engine import native_shapes
            from fixed_native_geometry import rows as fixed_rows
            return native_shapes(self.catalog.app)+fixed_rows(self.catalog.app)
        if op=='models':return self._rows()+ollama_models()
        if op=='session_jobs':
            if p:raise ValueError('Session jobs take no parameters.')
            # A renderer can remount without ending the desktop Engine session.
            # Never expose other studios/users' queue records or their outputs.
            with self.lock,self.queue.condition:
                owned=[r for r in self.queue.records if r['id'] in self.grants]
                active=[r for r in owned if r['status'] in ('queued','running')]
                recent=[r for r in owned if r['status'] not in ('queued','running')][-100:]
                return [{'id':r['id'],'model':self.grants[r['id']],
                         'status':report(r)['status']} for r in active+recent]
        if op=='session_results':
            if p:raise ValueError('Session results take no parameters.')
            with self.queue.condition:
                ids=[r['id'] for r in self.queue.records if r['status']=='finished' and r['id'] in self.grants][-100:]
            outputs=[]
            for key in ids:
                try:item=self.job('job',{'id':key})
                except (ValueError,OSError):continue
                if item.get('file') and item['status']=='completed':
                    outputs.append({k:item[k] for k in ('id','file','bytes')})
            return outputs
        if op=='jobs':
            with self.queue.condition:
                rows=[]
                for record in self.queue.records[-100:]:
                    item=report(record)
                    if record['id'] not in self.grants:
                        item.update(error=None,stage='')
                    rows.append(item)
                return rows
        if op=='text_to_shape':
            with self.lock:return self.image_stage(op,p)
        ident=p.get('id')
        if not isinstance(ident,str) or not ident or len(ident)>300:raise ValueError('An exact ID is required.')
        if op=='describe':
            row=self.model(ident)
            if row.get('adapter') not in ('ollama','engine-gguf'):
                entry=self.catalog.get(ident)
                try:files=manifest(self.catalog,entry)
                except (ValueError,KeyError):files=[]
                row['files']=[{k:f.get(k) for k in ('name','size','sha256','git_sha1')} for f in files]
            return row
        if op in ('remove_background','image_to_shape'):
            with self.lock:return self.image_stage(op,p)
        if op=='transcribe':
            with self.lock:
                if any(r['key'].startswith('engine-transcribe:') and r['status'] in ('queued','running') for r in self.queue.records):
                    raise ValueError('A transcription is already active.')
                return self.transcribe(p)
        if op=='validate':return self.validate(p)
        if op in ('verify','submit'):
            with self.lock:return self.submit(p,op=='verify')
        if op in ('job','read','cancel'):return self.job(op,p)
        if op in ('install_plan','repair_plan','remove_plan'):
            plan=(self.catalog.uninstall_plan if op=='remove_plan' else self.catalog.plan)(ident)
            with self.lock:self.plans[plan['id']]=('remove' if op=='remove_plan' else 'install',ident)
            return plan
        if op in ('install','remove'):
            if p.get('approved') is not True:raise PermissionError('Review and approve this exact plan first.')
            with self.lock:
                if self.plans.get(ident,(None,))[0]!=op:raise ValueError('Expired or incorrect plan.')
                _,model=self.plans.pop(ident)
                if op=='remove':
                    with self.queue.condition:
                        if any(r['status'] in ('queued','running') for r in self.queue.records):
                            raise ValueError('Wait for active jobs before removing models.')
                        from engine_runtime import CACHE
                        from engine_text import TEXT
                        TEXT.release()
                        from engine_runtime import SPEECH_CACHE
                        SPEECH_CACHE.release()
                        CACHE.release()
                        return self.catalog.uninstall(ident,True)
                return self.catalog.install(ident,True)
        state=self.catalog.job_state(ident)
        if state.get('job_type')!='install':raise ValueError('No transfer for this model.')
        if op=='cancel_transfer':return self.catalog.cancel(ident)
        info={k:state.get(k) for k in ('running','stage','downloaded_bytes','total_download_bytes','transfer_bytes_per_second')}
        if all(isinstance(info[k],int) for k in ('total_download_bytes','downloaded_bytes')):
            info['remaining_bytes']=max(0,info['total_download_bytes']-info['downloaded_bytes'])
        return info

def dispatch(api,operation,payload=None):
    try:
        with _INIT:
            if not hasattr(api,'_engine_session'):api._engine_session=Engine(api._catalog())
        engine=api._engine_session
        if operation=='run_model':
            from engine_models import run
            with engine.lock:return {'ok':True,'data':run(api,engine,payload)}
        if operation=='updates':
            return {'ok':True,'data':api.model_updates(detailed=True)}
        if operation=='update':
            if type(payload)!=dict or payload.get('approved') is not True:
                raise PermissionError('Approve the reviewed Ollama revision first.')
            return {'ok':True,'data':api.model_update_start(payload['key'],payload['revision'],True)}
        if operation=='workflows':
            templates=api._templates()
            return {'ok':True,'data':[{'id':e['id'],'name':e['name'],'category':e['category'],
                    'route':'external','port':templates.port(e)} for e in templates.entries]}
        if operation=='workflow':
            if type(payload)!=dict or set(payload)-{'approved','id','prompt','image_job'} or payload.get('approved') is not True:
                raise PermissionError('Approve a bundled prompt workflow first.')
            require_route(mode_for(engine.catalog.app),'external')
            templates=api._templates()
            ident=payload['id']
            prompt=payload['prompt']
            if not isinstance(prompt,str) or len(prompt)>20000 or (not prompt.strip() and 'image_job' not in payload):raise ValueError('Enter a prompt.')
            if not isinstance(ident,str) or not any(e['id']==ident for e in templates.entries):
                raise ValueError('Choose a bundled workflow.')
            source=None
            if 'image_job' in payload:
                prior=engine.job('job',{'id':payload['image_job']})
                if not prior.get('file','').lower().endswith(('.png','.jpg','.jpeg','.webp')):
                    raise ValueError('Choose a completed image from this session.')
                source=engine.catalog.app/'generated'/prior['file']
            with engine.lock:
                ids=[]
                guard=engine.integrity_guard(ident)
                token=submission_ids.set(ids)
                guard_token=engine_admission_guard.set(guard)
                try:message=templates.start(ident,prompt,{},event_override=threading.Event(),builtin_only=True,
                    reference_path=source,queue_key='engine-workflow:'+uuid.uuid4().hex)
                finally:
                    engine_admission_guard.reset(guard_token)
                    submission_ids.reset(token)
                if len(ids)!=1:raise ValueError(message)
                engine.grants[ids[0]]=ident
                return {'ok':True,'data':{'job_id':ids[0]}}
        return {'ok':True,'data':engine.call(operation,{} if payload is None else payload)}
    except Exception as error:
        return {'ok':False,'error':redact(error) or 'The engine request failed.'}



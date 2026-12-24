"""Bounded, offline native Qwen2.5 PEFT training setup and managed CPU jobs."""
from dataclasses import asdict,dataclass
from hashlib import sha1,sha256
from pathlib import Path
import hmac
import json
import math
import os
import re
import threading
import time
import uuid

from job_control import Cancelled,managed_process
from training_datasets import _directory,_entry,_json_write,_read
from training_diffusers_lora import _hash_file,_json,_run_env,_valid_safetensors
from language_training_datasets import LanguageDatasets

REPO='Qwen/Qwen2.5-0.5B-Instruct'
PIN='7ae557604adf67be50417f59c2c2f167def9a775'
SOURCE='https://huggingface.co/'+REPO+'/tree/'+PIN
WEIGHTS='fdf756fa7fcbe7404d5c60e26bff1a0c8b8aa1f72ced49e7dd0210fe288fb7fe'
MODEL_BYTES=988097824
FILES={
 'config.json':(659,'0dbb161213629a23f0fc00ef286e6b1e366d180f'),
 'generation_config.json':(242,'dfc11073787daf1b0f9c0f1499487ab5f4c93738'),
 'merges.txt':(1671839,'20024bfe7c83998e9aeaf98a0cd6a2ce6306c2f0'),
 'tokenizer.json':(7031645,'443909a61d429dff23010e5bddd28ff530edda00'),
 'tokenizer_config.json':(7305,'07bfe0640cb5a0037f9322287fbfc682806cf672'),
 'vocab.json':(2776833,'4783fe10ac3adce15ac8f358ef5462739852c569'),
}
_ID=re.compile(r'[0-9a-f]{32}\Z')
_CHECKPOINT=re.compile(r'checkpoint-[1-9][0-9]{0,4}\Z')
_LOCK=threading.Lock()
_ALLOWED={'adapter_model.safetensors','adapter_config.json','README.md'}
_OPTIMIZER={'optimizer.safetensors','optimizer.json'}


@dataclass(frozen=True)
class LanguageSettings:
    steps:int=20
    checkpoint_every:int=10
    rank:int=4
    context_tokens:int=256
    learning_rate:float=.0002
    seed:int=42

    def __post_init__(self):
        for key,lo,hi in (('steps',1,300),('checkpoint_every',1,300),('rank',2,16),('context_tokens',64,1024),('seed',0,2**31-1)):
            value=getattr(self,key)
            if type(value) is not int or not lo<=value<=hi:
                raise ValueError(f'{key} must be an integer from {lo} to {hi}.')
        if self.checkpoint_every>self.steps or self.context_tokens%64:
            raise ValueError('Checkpoint interval must be within the run; context tokens must be a multiple of 64.')
        if type(self.learning_rate) not in (float,int) or not math.isfinite(self.learning_rate) or not 1e-7<=self.learning_rate<=.005:
            raise ValueError('Choose a learning rate between 0.0000001 and 0.005.')


def checked_qwen(folder,verify_hash=False):
    root=_directory(folder)
    state={}
    for file,(size,expected) in FILES.items():
        data=_read(root/file,size)
        found=sha1(f'blob {size}\0'.encode()+data,usedforsecurity=False).hexdigest()
        if len(data)!=size or found!=expected:
            raise ValueError('Tokenizer/config files do not match the approved Qwen revision.')
    config=_json(root/'config.json')
    if config.get('model_type')!='qwen2' or config.get('architectures')!=['Qwen2ForCausalLM']:
        raise ValueError('Only native Qwen2 causal language modeling is supported here.')
    weights=root/'model.safetensors'
    m=_entry(weights)
    if m.st_size!=MODEL_BYTES or m.st_nlink!=1:
        raise ValueError('Select the exact publisher-provided Qwen safetensors.')
    if verify_hash and not hmac.compare_digest(_hash_file(weights,MODEL_BYTES),WEIGHTS):
        raise ValueError('Qwen base weights do not match the official SHA-256.')
    for child in root.iterdir():
        if child.name not in {*FILES,'model.safetensors','README.md','LICENSE','LICENSE.txt','.gitattributes'}:
            raise ValueError('Use a clean data-only Qwen folder, without Python or pickle weights.')
        entry=_entry(child)
        state[child.name]=[entry.st_size,entry.st_mtime_ns]
    return root,state


def _safe_language_adapter(directory,checkpoint=False):
    path=_directory(directory)
    expected=(_ALLOWED|_OPTIMIZER) if checkpoint else _ALLOWED
    names={child.name for child in path.iterdir()}
    if names!=expected:
        raise ValueError('Incomplete or unexpected language adapter files.')
    metadata=_json(path/'adapter_config.json')
    if metadata.get('peft_type')!='LORA' or metadata.get('task_type')!='CAUSAL_LM' or metadata.get('base_model_name_or_path')!=REPO:
        raise ValueError('The artifact is not this registered native CausalLM LoRA format.')
    _valid_safetensors(path/'adapter_model.safetensors')
    if checkpoint:
        _valid_safetensors(path/'optimizer.safetensors')
        _json(path/'optimizer.json')
    return {filename:_hash_file(path/filename,512*1024**2) for filename in sorted(expected)}


def _form_runtime(config):
    packages=config.get('packages',{})
    limits={'transformers':(4,55),'peft':(0,17),'torch':(2,6)}
    for key,floor in limits.items():
        version=packages.get(key,[])
        m=re.match(r'^([0-9]+)[.]([0-9]+)',version[0]) if isinstance(version,list) and len(version)==1 else None
        if not m or tuple(map(int,m.groups()))<floor:
            raise ValueError('A trusted modern native Torch/Transformers/PEFT runtime must be verified in Setup.')


class LanguageTrainingApi:
    """Native file pickers and the existing Creative Studio Tasks CPU lane."""

    def _language_home(self):
        parent=_directory(self._training_run_home())
        path=parent/'Language'
        path.mkdir(exist_ok=True)
        return _directory(path)

    def _language_datasets(self):
        return LanguageDatasets(self._language_home()/'datasets')

    def _language_active(self):
        q=self._training_task_queue
        with q.condition:
            return next((r for r in q.records if r['key']=='training-language'
                         and r['status'] in ('running','queued')),None)

    def _language_base(self):
        home=self._language_home()
        record=_json(home/'base.json')
        path,state=checked_qwen(record['path'])
        if state!=record['files'] or record.get('revision')!=PIN:
            raise ValueError('The local Qwen files changed. Verify the model again.')
        return path

    def training_language_status(self):
        status={'ready':False,'busy':bool(self._language_active()),'source':SOURCE,'model':REPO,
                'format':'PEFT CausalLM LoRA (not image LoRA or GGUF)','setup':'Verify an isolated local runtime and the pinned Qwen2.5-0.5B-Instruct model folder.',
                'cuda_enabled':False,'qlora_enabled':False,'unsloth_enabled':False}
        _,config=self._training_config()
        try:
            self._training_runner(self._training_run_home(),config)._runtime()
            _form_runtime(config)
            path=self._language_base()
            status.update(ready=True,selected_base=str(path),setup='Pinned Qwen base verified; CPU route available with explicit approval, not yet acceptance-tested.')
        except (OSError,ValueError,TypeError,KeyError):
            pass
        return status

    def training_language_choose_base(self,license_reviewed=False):
        if license_reviewed is not True:
            raise PermissionError('Review the Qwen base’s Apache-2.0 license before selecting the folder.')
        with _LOCK:
            if self._language_active():
                raise ValueError('Wait for the current language training job.')
            from training_studio_api import _choose_folder
            selected=_choose_folder()
            if selected is None:
                return None
            path,files=checked_qwen(selected,verify_hash=True)
            _json_write(self._language_home()/'base.json',{'path':str(path),'files':files,'revision':PIN})
        return self.training_language_status()

    def training_language_list(self):
        return self._language_datasets().list()

    def training_language_import(self,name,validation_percent=20,seed=42,approved=False):
        if approved is not True:
            raise PermissionError('Approve importing your local JSONL into private Training Studio storage.')
        import webview
        if not webview.windows:
            raise ValueError('Use Creative Studio desktop to choose a file.')
        paths=webview.windows[0].create_file_dialog(webview.FileDialog.OPEN,allow_multiple=False,
            file_types=('Language training JSONL (*.jsonl)',))
        return self._language_datasets().create(name,Path(paths[0]),validation_percent,seed) if paths else None

    def training_language_export(self,ident):
        from training_studio_api import _choose_folder
        folder=_choose_folder()
        return self._language_datasets().export(ident,folder) if folder is not None else None

    def training_language_plan(self,ident,mode='automatic',values=None):
        if not isinstance(mode,str) or mode not in ('automatic','assisted','expert') or (values is not None and not isinstance(values,dict)):
            raise ValueError('Choose Automatic, Assisted or Expert settings.')
        source=self._language_datasets().get(ident)
        setup=self.training_language_status()
        ram=None
        try:
            report=_json(Path(self._training_app_directory)/'hardware.json')
            size=report.get('ram_gb')
            if type(size) in (float,int) and math.isfinite(size) and size>0:
                ram=round(size,1)
        except (OSError,ValueError):
            pass
        steps=max(6,min(100,source['training_rows']*2))
        settings=LanguageSettings(steps=steps,checkpoint_every=max(1,min(20,steps//2)),
                                 context_tokens=128 if ram is not None and ram<16 else 256)
        if mode!='automatic' and values:
            if mode=='assisted' and set(values)-{'steps','context_tokens','checkpoint_every'}:
                raise ValueError('Assisted mode adjusts steps, context and checkpoint interval only.')
            settings=LanguageSettings(**{**asdict(settings),**values})
        return {'mode':mode,'dataset':source,'settings':asdict(settings),'hardware_ram_gb':ram,
                'base_data_bytes':MODEL_BYTES+sum(size for size,_ in FILES.values()) if setup['ready'] else None,
                'runnable':bool(setup['ready'] and (ram is None or ram>=8)),
                'setup':setup,'device':'CPU FP32 (two threads; CUDA, QLoRA and Unsloth unverified and disabled)',
                'estimate':'No comparable real model runs have been measured. This does not estimate time, quality or memory fit.'}

    def _language_runs(self):
        path=self._language_home()/'runs'
        path.mkdir(exist_ok=True)
        return _directory(path)

    def training_language_runs(self):
        rows=[]
        for path in self._language_runs().iterdir():
            if not _ID.fullmatch(path.name):
                continue
            try:
                row=_json(_directory(path)/'status.json')
                if row.get('id')!=path.name:
                    continue
                artifact=None
                if row['status']=='finished':
                    candidate=_directory(path/'output'/'adapter')/'adapter_model.safetensors'
                    _valid_safetensors(candidate)
                    artifact=str(candidate)
                rows.append((path.stat().st_mtime,{'id':path.name,'status':row['status'],'step':row['step'],
                    'steps':row['steps'],'checkpoints':sorted(row.get('checkpoints',{}),key=lambda s:int(s.split('-')[1]),reverse=True),
                    'artifact':artifact,'format':'PEFT CausalLM LoRA (safetensors)','loss':row.get('loss'),
                    'used_rows':row.get('used_rows'),'skipped_over_context':row.get('skipped_over_context')}))
            except (OSError,ValueError,KeyError,TypeError):
                continue
        return [row for _,row in sorted(rows,key=lambda x:x[0],reverse=True)[:50]]


    def _language_queue(self,dataset_id,settings,approved,license_reviewed,run_id=None,checkpoint=None):
        if approved is not True or license_reviewed is not True:
            raise PermissionError('Approve this local CPU run and confirm rights to use the dataset and base.')
        with _LOCK:
            if self._language_active():
                raise ValueError('A language training job is already active.')
            if not self.training_language_status()['ready']:
                raise ValueError('Verify the isolated runtime and pinned Qwen base first.')
            if run_id:
                if not isinstance(run_id,str) or not _ID.fullmatch(run_id) or not isinstance(checkpoint,str) or not _CHECKPOINT.fullmatch(checkpoint):
                    raise ValueError('Choose a managed run and checkpoint.')
            else:
                self._language_datasets().get(dataset_id)
            home,config=self._training_config()
            runner=self._training_runner(home,config)
            python,_=runner._runtime()
            local_base=self._language_base()
            event=threading.Event()
            task={'generation_stage':'Offline CPU CausalLM LoRA'}
            def work():
                if event.is_set():
                    raise Cancelled('Canceled before language training.')
                base, fingerprints=checked_qwen(local_base,verify_hash=True)
                runs=self._language_runs()
                if run_id:
                    run=_directory(runs/run_id)
                    status_path=run/'status.json'
                    state=_json(status_path)
                    job=_json(run/'input.json')
                    options=LanguageSettings(**job['settings'])
                    if state['status']=='finished' or checkpoint not in state['checkpoints']:
                        raise ValueError('Only a verified unfinished run can be resumed.')
                    step=int(checkpoint.split('-')[1])
                    if step>=options.steps:
                        raise ValueError('This checkpoint has already reached the requested last step.')
                    output=_directory(run/'output')
                    if _safe_language_adapter(output/checkpoint,checkpoint=True)!=state['checkpoints'][checkpoint]:
                        raise ValueError('Managed checkpoint changed after verification.')
                    for candidate in output.iterdir():
                        if _CHECKPOINT.fullmatch(candidate.name) and int(candidate.name.split('-')[1])>step:
                            raise ValueError('Resume from the newest stable managed checkpoint.')
                    for file,digest in job['data_hashes'].items():
                        if file not in ('train.jsonl','validation.jsonl') or _hash_file(run/file,24*1024**2)!=digest:
                            raise ValueError('Managed training JSONL snapshot changed.')
                    if job['model_files']!=fingerprints or runner._probe(python,run)!=job['packages']:
                        raise ValueError('Base model or native runtime changed since this run started.')
                else:
                    options=settings
                    run=runs/uuid.uuid4().hex
                    run.mkdir()
                    data_hashes=self._language_datasets().snapshot(dataset_id,run)
                    output=run/'output';output.mkdir()
                    status_path=run/'status.json'
                    state={'id':run.name,'status':'prepared','step':0,'steps':options.steps,'checkpoints':{}}
                    packages=runner._probe(python,run)
                    _form_runtime({'packages':packages})
                    if packages!=config['packages']:
                        raise ValueError('Verify changed runtime packages in Setup again.')
                    job={'settings':asdict(options),'base':str(base),'model_revision':PIN,
                         'model_files':fingerprints,'data_hashes':data_hashes,'packages':packages}
                    _json_write(run/'input.json',job)
                step=int(checkpoint.split('-')[1]) if checkpoint else 0
                state.update(status='running',step=step)
                _json_write(status_path,state)
                env=_run_env(run)
                env['CUDA_VISIBLE_DEVICES']=''
                worker=_directory(self._training_app_directory)/'language_training_worker.py'
                _entry(worker)
                argv=[python,'-I','-B','-u','-X','utf8',worker,run/'input.json']
                if checkpoint:
                    argv.extend(['--resume',checkpoint])
                logfile=run/('worker-'+uuid.uuid4().hex[:10]+'.log')
                pending=b''
                try:
                    with logfile.open('xb') as log,logfile.open('rb') as reader:
                        with managed_process(argv,event,cwd=run,stdout=log,env=env) as proc:
                            while True:
                                code=proc.poll()
                                data=pending+reader.read(64*1024)
                                lines=data.split(b'\n')
                                pending=lines.pop()
                                if len(pending)>8192:
                                    pending=b''
                                update=False
                                for raw in lines:
                                    line=raw.decode('utf-8','replace').strip()
                                    if line.startswith('LLM_META '):
                                        obj=json.loads(line[9:])
                                        for key in ('used_rows','skipped_over_context'):
                                            if type(obj.get(key)) is int and 0<=obj[key]<=5000:
                                                state[key]=obj[key]
                                        update=True
                                    if line.startswith('LLM_CHECKPOINT '):
                                        name=line[15:]
                                        if _CHECKPOINT.fullmatch(name):
                                            state['checkpoints'][name]=_safe_language_adapter(output/name,checkpoint=True)
                                            update=True
                                    match=re.fullmatch(r'LLM_STEP ([0-9]+)/([0-9]+) ([0-9.]+)',line)
                                    if match and int(match[2])==options.steps and state['step']<=int(match[1])<=options.steps:
                                        state['step']=int(match[1]);state['loss']=float(match[3]);update=True
                                        task.update(overall_percent=round(100*state['step']/options.steps),
                                                    message=f'Language LoRA step {state["step"]}/{options.steps}')
                                if update:
                                    _json_write(status_path,state)
                                if event.is_set():
                                    raise Cancelled('Language training canceled.')
                                if code is not None and len(data)<64*1024:
                                    if code:
                                        raise RuntimeError('Local language trainer exited early. See its private worker log.')
                                    break
                                time.sleep(.1)
                    artifact=_directory(output/'adapter')
                    state.update(status='finished',artifact=_safe_language_adapter(artifact),step=options.steps)
                    task.update(result=str(artifact/'adapter_model.safetensors'),message='Local PEFT CausalLM LoRA saved and validated; inference unverified.')
                except (OSError,ValueError,RuntimeError,Cancelled):
                    state['status']='canceled' if event.is_set() else 'failed'
                    raise
                finally:
                    _json_write(status_path,state)
            key=self._training_task_queue.submit('training-language','Local Qwen CausalLM LoRA',work,task,event,resource='cpu')
            return {'task_id':key}

    def training_language_start(self,dataset_id,values,approved=False,license_reviewed=False):
        if not isinstance(values,dict):
            raise ValueError('Provide validated language training settings.')
        return self._language_queue(dataset_id,LanguageSettings(**values),approved,license_reviewed)

    def training_language_resume(self,run_id,checkpoint,approved=False,license_reviewed=False):
        return self._language_queue(None,None,approved,license_reviewed,run_id,checkpoint)

    def training_language_cancel(self):
        active=self._language_active()
        if not active:
            return 'No local language training job is active.'
        active['event'].set()
        return 'Cancellation requested.'


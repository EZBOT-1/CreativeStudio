"""Managed offline evaluation samples for registered SD1.x LoRA artifacts."""
import base64
import hashlib
import hmac
import json
from io import BytesIO
import math
from pathlib import Path
import re
import threading
import time
import uuid
from dataclasses import dataclass

from job_control import Cancelled, managed_process
from training_datasets import _directory,_entry,_json_write,_read
from training_diffusers_lora import _CHECKPOINT,_ID,_OUTPUT,_hash_file,_json,_model_root,_run_env,_valid_safetensors
from training_model_registry import TrainingRegistry

_LOCK=threading.Lock()
_LIMIT=512*1024**2

@dataclass(frozen=True)
class SampleSettings:
    prompt:str
    seed:int=42
    steps:int=6
    resolution:int=256

    def __post_init__(self):
        if not isinstance(self.prompt,str) or not self.prompt.strip() or len(self.prompt.strip())>300:
            raise ValueError('Enter a sample prompt between 1 and 300 characters.')
        if any(ord(c)<32 or 0xD800<=ord(c)<=0xDFFF for c in self.prompt):
            raise ValueError('The prompt must fit on one plain text line.')
        for key,lo,hi in (('seed',0,2**31-1),('steps',1,25),('resolution',128,512)):
            value=getattr(self,key)
            if type(value) is not int or not lo<=value<=hi:
                raise ValueError(f'{key} must be an integer from {lo} through {hi}.')
        if self.resolution%64:
            raise ValueError('Resolution must be a multiple of 64.')


def _sample_png(path,expected):
    from PIL import Image
    data=_read(path,2*1024**2)
    with Image.open(BytesIO(data),formats=['PNG']) as img:
        if img.size!=(expected,expected) or getattr(img,'n_frames',1)!=1:
            raise ValueError('Sample dimensions or image type did not match the requested preview.')
        img.load()
    return data


class TrainingSampleApi:
    """Desktop-only APIs used by the Training Models catalog."""

    def _training_sample_paths(self,home,registered_id,sample_id=None,create=False):
        if not isinstance(registered_id,str) or not _ID.fullmatch(registered_id):
            raise ValueError('Choose a registered Training Model.')
        location=_directory(home)
        for name in ('samples',registered_id):
            child=location/name
            if create:
                child.mkdir(exist_ok=True)
            location=_directory(child)
        if sample_id is None:
            return location
        if not isinstance(sample_id,str) or not _ID.fullmatch(sample_id):
            raise ValueError('Invalid sample ID.')
        return _directory(location/sample_id)

    def _active_sample(self):
        queue=self._training_task_queue
        with queue.condition:
            return next((row for row in queue.records if row['key']=='training-sample'
                         and row['status'] in ('running','queued')),None)

    @staticmethod
    def _training_run(home,ident):
        if not isinstance(ident,str) or not _ID.fullmatch(ident):
            raise ValueError('Invalid training run ID.')
        run=_directory(home/'runs'/ident)
        state=_json(run/'run.json')
        if state.get('status')!='finished' or state.get('id')!=ident:
            raise ValueError('Preview requires a finished registered LoRA run.')
        return run,state

    @staticmethod
    def _preview_checkpoints(run,state):
        values=[]
        checkpoints=state.get('checkpoints',{})
        if not isinstance(checkpoints,dict):
            return values
        for key,item in checkpoints.items():
            if not isinstance(key,str) or not _CHECKPOINT.fullmatch(key) or not isinstance(item,dict):
                continue
            checksum=item.get(_OUTPUT)
            if not isinstance(checksum,str) or not re.fullmatch('[0-9a-f]{64}',checksum):
                continue
            try:
                _entry(_directory(run/'output'/key)/_OUTPUT)
            except (ValueError,OSError):
                continue
            values.append(key)
        return sorted(values,key=lambda key:int(key.split('-')[1]),reverse=True)

    def training_sample_options(self,registered_id):
        home,config=self._training_config()
        registry=TrainingRegistry(home)
        row=registry.get(registered_id)
        run,state=self._training_run(home,registered_id)
        active=self._active_sample()
        result={'ready':False,'busy':bool(active),'active_here':bool(active and active['state'].get('model_id')==registered_id),
                'checkpoint_choices':self._preview_checkpoints(run,state),'samples':[],
                'status':'Select the original matching base and verify the isolated runtime in Training Studio Setup.'}
        if self.training_setup_status()['ready']:
            try:
                if row['base_sha256']==state['base_sha256'] and config.get('base_model')==state['model']:
                    result.update(ready=True,status='Local CPU preview is available for this managed adapter. Full-size models may be slow.')
                else:
                    result['status']='Select the exact base model originally used for this adapter; the checksum is rechecked before generating.'
            except KeyError:
                pass
        try:
            folder=self._training_sample_paths(home,registered_id)
            for item in sorted(folder.iterdir(),key=lambda p:p.stat().st_mtime,reverse=True):
                if not _ID.fullmatch(item.name):
                    continue
                try:
                    data=_json(_directory(item)/'summary.json')
                    if data.get('status')=='finished' and data.get('id')==item.name and data.get('model_id')==registered_id:
                        result['samples'].append({key:data[key] for key in ('id','settings','samples','total_seconds')})
                except (OSError,ValueError,KeyError):
                    continue
                if len(result['samples'])>=12:
                    break
        except FileNotFoundError:
            pass
        return result

    def training_sample_image(self,registered_id,sample_id,number):
        if type(number) is not int or number not in (1,2):
            raise ValueError('Choose one of the saved images.')
        home,_=self._training_config()
        TrainingRegistry(home).get(registered_id)
        location=self._training_sample_paths(home,registered_id,sample_id)
        state=_json(location/'summary.json')
        if state.get('id')!=sample_id or state.get('model_id')!=registered_id or state.get('status')!='finished':
            raise ValueError('This sample has not passed output validation.')
        file=f'image-{number}.png'
        row=next((x for x in state['samples'] if x.get('file')==file),None)
        if not row:
            raise ValueError('No verified output for that preview.')
        data=_sample_png(location/file,state['settings']['resolution'])
        if not hmac.compare_digest(hashlib.sha256(data).hexdigest(),row['sha256']):
            raise ValueError('The preview image changed after output validation.')
        return 'data:image/png;base64,'+base64.b64encode(data).decode('ascii')

    def training_sample_start(self,registered_id,values,checkpoint='',approved=False):
        if approved is not True:
            raise PermissionError('Approve this local CPU preview first. Nothing is uploaded or downloaded.')
        if not isinstance(values,dict):
            raise ValueError('Provide sample settings.')
        settings=SampleSettings(**values)
        if not isinstance(checkpoint,str) or (checkpoint and not _CHECKPOINT.fullmatch(checkpoint)):
            raise ValueError('Choose a completed checkpoint or a final-only preview.')
        with _LOCK:
            if self._active_sample():
                raise ValueError('Another local training preview is already active.')
            options=self.training_sample_options(registered_id)
            if not options['ready'] or checkpoint and checkpoint not in options['checkpoint_choices']:
                raise ValueError('Match the original local base/runtime and select a verified checkpoint.')
            home,config=self._training_config()
            registry=TrainingRegistry(home)
            run,state=self._training_run(home,registered_id)
            runner=self._training_runner(home,config)
            python,_=runner._runtime()
            event=threading.Event()
            status={'generation_stage':'Offline sample preview','model_id':registered_id}
            def work():
                sample_dir=self._training_sample_paths(home,registered_id,create=True)/uuid.uuid4().hex
                sample_dir.mkdir()
                elapsed_start=time.monotonic()
                final=registry.get(registered_id,recheck_hash=True)
                base,files=_model_root(config['base_model'])
                if not hmac.compare_digest(runner._base_digest(base,files,event),final['base_sha256']):
                    raise ValueError('The selected local base files do not match this trained artifact.')
                if runner._probe(python,sample_dir)!=state['packages']:
                    raise ValueError('The runtime package versions differ from the original training run.')
                choices=[{'id':'final','weights':final['path']}]
                if checkpoint:
                    path=_directory(run/'output'/checkpoint)/_OUTPUT
                    _valid_safetensors(path)
                    expected=state['checkpoints'][checkpoint][_OUTPUT]
                    if not hmac.compare_digest(_hash_file(path,_LIMIT),expected):
                        raise ValueError('The managed checkpoint’s LoRA weights changed.')
                    choices.append({'id':checkpoint,'weights':str(path)})
                job=sample_dir/'input.json'
                summary=sample_dir/'summary.json'
                _json_write(job,{'base':str(base),'prompt':settings.prompt,'seed':settings.seed,
                                 'resolution':settings.resolution,'steps':settings.steps,'choices':choices})
                _json_write(summary,{'id':sample_dir.name,'model_id':registered_id,'status':'running'})
                env=_run_env(sample_dir)
                env['CUDA_VISIBLE_DEVICES']=''
                worker=_directory(self._training_app_directory)/'training_sample_worker.py'
                _entry(worker)
                log_path=sample_dir/'worker.log'
                try:
                    with log_path.open('xb') as log,log_path.open('rb') as reader:
                        with managed_process([python,'-I','-B','-u',worker,job],event,
                                             cwd=sample_dir,stdout=log,env=env) as proc:
                            while proc.poll() is None:
                                if event.wait(.12):
                                    raise Cancelled('Sample canceled.')
                                for match in re.finditer(rb'SAMPLE_PROGRESS ([12])/([12])',reader.read(64*1024)):
                                    status.update(overall_percent=round(100*int(match[1])/int(match[2])),
                                                  message='Validated worker progress: '+match[1].decode()+'/'+match[2].decode())
                            if event.is_set():
                                raise Cancelled('Sample canceled.')
                            if proc.returncode:
                                raise RuntimeError('Local sample process failed. See its private worker log.')
                    reported=_json(sample_dir/'worker-results.json')['samples']
                    if len(reported)!=len(choices):
                        raise ValueError('Incomplete sample generation.')
                    results=[]
                    for i,(wanted,actual) in enumerate(zip(choices,reported),1):
                        file=f'image-{i}.png'
                        seconds=actual.get('seconds')
                        if (actual.get('id')!=wanted['id'] or actual.get('file')!=file or
                                type(seconds) not in (float,int) or not math.isfinite(seconds) or seconds<0):
                            raise ValueError('Invalid measure or sample output file.')
                        data=_sample_png(sample_dir/file,settings.resolution)
                        results.append({'source':wanted['id'],'file':file,'seconds':seconds,
                                        'bytes':len(data),'width':settings.resolution,'height':settings.resolution,
                                        'sha256':hashlib.sha256(data).hexdigest(),'path':str(sample_dir/file)})
                    if event.is_set():
                        raise Cancelled('Sample canceled.')
                    _json_write(summary,{'id':sample_dir.name,'model_id':registered_id,'status':'finished',
                                'settings':{k:getattr(settings,k) for k in ('seed','steps','resolution')},
                                'total_seconds':round(time.monotonic()-elapsed_start,3),'samples':results})
                    status.update(message='Verified local CPU sample'+(' comparison' if checkpoint else '')+' saved.',
                                  result=results[0]['path'])
                except (OSError,ValueError,RuntimeError,Cancelled):
                    if summary.exists():
                        _json_write(summary,{'id':sample_dir.name,'model_id':registered_id,
                                             'status':'canceled' if event.is_set() else 'failed'})
                    raise
            ref=self._training_task_queue.submit('training-sample','Local LoRA sample',work,status,event,resource='cpu')
            return {'task_id':ref}

    def training_sample_cancel(self,registered_id):
        active=self._active_sample()
        if not active or active['state'].get('model_id')!=registered_id:
            return 'There is no active preview for this Training Model.'
        active['event'].set()
        return 'Cancellation requested.'


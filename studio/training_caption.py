"""Private pinned Florence-2 setup and resumable drafts; no downloads or cloud endpoint."""
from hashlib import sha1, sha256
import json
import os
from pathlib import Path
import re
import threading
import time
import uuid

from job_control import Cancelled, managed_process
from training_datasets import _directory, _entry, _json_write, _read
from training_diffusers_lora import _json, _run_env

MODEL='florence-community/Florence-2-base-ft'
REVISION='0b03b6f15a4a211370fb204aee4e7dd48887ea37'
SOURCE='https://huggingface.co/'+MODEL+'/tree/'+REVISION
WEIGHT='ab06dea66b16d5e54513256d64854be2194443452fd0d84353b40a278bf87d42'
FILES={
    'added_tokens.json': (22430,'45a441f0d1c61f68475ae6cb6aec35cd7d679671'),
    'config.json': (2387,'9d69359cb5bad2c0ca0346413bbe9dafd5521e8f'),
    'generation_config.json': (292,'bd4a1d37522d13285c2f753d75af4c07ca463167'),
    'merges.txt': (456318,'226b0752cac7789c48f0cb3ec53eda48b7be36cc'),
    'preprocessor_config.json': (603,'e7e0dbc98f7a0985ea42428925d863c19ce1b222'),
    'processor_config.json': (2264,'2dace493360deb05053d62f362df1db802d03aa9'),
    'special_tokens_map.json': (146627,'d748fe272a81974cb735e2d1d6821bb294566849'),
    'tokenizer.json': (3748144,'d03cc512bed8bc7e6012be4d5b20edb6a2d8ee3e'),
    'tokenizer_config.json': (197922,'7aec00347e73f5f33f60a05aa382b4defc3931d6'),
    'vocab.json': (798293,'4ebe4bb3f3114daf2e4cc349f24873a1175a35d7'),
}
_CAPTION_LIMIT=25
_LOCK=threading.Lock()


def _native_runtime_version(config):
    versions = config.get('packages', {}).get('transformers', [])
    match = re.match(r'^([0-9]+)[.]([0-9]+)', versions[0]) if isinstance(versions,list) and len(versions)==1 else None
    if not match or tuple(map(int,match.groups())) < (4,57):
        raise ValueError('A trusted training runtime with native Transformers Florence-2 (4.57 or later) is required.')


def checked_model(folder, verify_hash=False):
    base=_directory(folder)
    weights=base/'model.safetensors'
    aligned={}
    for name in FILES:
        size,oid=FILES[name]
        data=_read(base/name,size)
        if len(data)!=size or sha1(('blob '+str(size)+'\0').encode()+data,usedforsecurity=False).hexdigest()!=oid:
            raise ValueError('Florence processor/config files must match the approved pinned revision.')
    ws=_entry(weights)
    if ws.st_size!=463178864 or ws.st_nlink!=1:
        raise ValueError('Choose the official Florence revision’s single safetensors file.')
    if verify_hash:
        digest=sha256()
        with weights.open('rb') as stream:
            if not os.path.samestat(ws,os.fstat(stream.fileno())):
                raise ValueError('Caption model changed while checking it.')
            for chunk in iter(lambda:stream.read(1024*1024),b''):
                digest.update(chunk)
        if digest.hexdigest()!=WEIGHT or _entry(weights).st_mtime_ns!=ws.st_mtime_ns:
            raise ValueError('Caption weights do not match the pinned published SHA-256.')
    for path in base.iterdir():
        if path.name not in {*FILES,'model.safetensors','.gitattributes','README.md','LICENSE','LICENSE.txt'}:
            raise ValueError('Select a clean data-only Florence folder; executable scripts and extra files are not accepted.')
        s=_entry(path)
        aligned[path.name]=[s.st_size,s.st_mtime_ns]
    return base,aligned


class TrainingCaptionApi:
    """Uses native picker, same isolated runtime, CPU queue, locked dataset writes."""

    def _caption_active(self):
        queue=self._training_task_queue
        with queue.condition:
            return next((r for r in queue.records if r['key']=='training-caption'
                         and r['status'] in ('running','queued')),None)

    def training_caption_status(self):
        home, config=self._training_config()
        response={'ready':False,'busy':False,'source':SOURCE,'model':MODEL,'batch_limit':_CAPTION_LIMIT,
                  'message':'Validate an existing training runtime and select the pinned local Florence model data. No download is started.'}
        response['busy']=bool(self._caption_active())
        if config.get('runtime') and (home/'caption-model.json').is_file():
            try:
                self._training_runner(home,config)._runtime()
                _native_runtime_version(config)
                pin=_json(home/'caption-model.json')
                path, current=checked_model(pin['folder'])
                if current==pin['files']:
                    response.update(ready=True,folder=str(path),message='Ready to draft captions on CPU. Captions require your review.')
                else:
                    response['message']='Caption model files changed. Revalidate in Setup.'
            except (OSError,ValueError,KeyError):
                response['message']='Caption model or isolated runtime is no longer valid.'
        return response

    def training_caption_choose(self, license_reviewed=False):
        if license_reviewed is not True:
            raise PermissionError('Review the pinned Florence model MIT license before selecting its folder.')
        with _LOCK:
            if self._caption_active():
                raise ValueError('Wait for the active caption task before changing its model.')
            from training_studio_api import _choose_folder
            chosen=_choose_folder()
            if chosen is None:
                return None
            home, config=self._training_config()
            if not config.get('runtime'):
                raise ValueError('Verify the isolated runtime in Training Studio Setup first.')
            self._training_runner(home,config)._runtime()
            _native_runtime_version(config)
            folder, files=checked_model(chosen,verify_hash=True)
            _json_write(home/'caption-model.json',{'folder':str(folder),'files':files,'revision':REVISION})
        return self.training_caption_status()

    def training_caption_queue(self,dataset_id,approved=False,include_existing=False):
        if approved is not True:
            raise PermissionError('Approve local caption drafting on this dataset first.')
        if type(include_existing) is not bool:
            raise ValueError('Choose whether to include images with existing captions.')
        with _LOCK:
            if self._caption_active():
                raise ValueError('A caption task is already running.')
            if not self.training_caption_status()['ready']:
                raise ValueError('Verify the local pinned caption model in Setup first.')
            home, config=self._training_config()
            pin=_json(home/'caption-model.json')
            runner=self._training_runner(home,config)
            python,_=runner._runtime()
            store=self._training_store()
            project=store.load(dataset_id)
            tasks=[row for row in project['images']
                   if not row.get('excluded',False) and not row.get('caption_draft') and (include_existing or not row['caption'].strip())]
            if not tasks:
                raise ValueError('There are no uncaptained images or unreviewed work to draft.')
            directory=store._project_path(dataset_id)/'images'
            batch=[{'id':row['id'],'sha256':row['asset_sha256'],'path':str(directory/(row['id']+'.png'))}
                   for row in tasks[:_CAPTION_LIMIT]]
            event=threading.Event()
            status={'generation_stage':'Offline caption drafts'}

            def run():
                from training_studio_api import _SESSION_LOCK
                selected, fingerprints=checked_model(pin['folder'],verify_hash=True)
                if fingerprints!=pin['files']:
                    raise ValueError('Caption model changed after setup.')
                job=home/('caption-'+uuid.uuid4().hex)
                job.mkdir()
                inputs=job/'batch.json'
                log_path=job/'worker.log'
                _json_write(inputs,batch)
                allowed={row['id'] for row in batch}
                processed=set()
                drafted=0
                failures=0
                worker=Path(self._training_app_directory)/'training_caption_worker.py'
                _entry(worker)
                env=_run_env(job)
                env.update(CUDA_VISIBLE_DEVICES='',HF_HUB_OFFLINE='1')
                cursor=b''
                with log_path.open('xb') as log, log_path.open('rb') as reader:
                    with managed_process([python,'-I','-B','-u',worker,selected,inputs],event,
                                         cwd=job, env=env,stdout=log) as process:
                        while True:
                            if event.is_set():
                                raise Cancelled()
                            code=process.poll()
                            raw=cursor+reader.read(64*1024)
                            rows=raw.split(b'\n')
                            cursor=rows.pop()
                            if len(cursor)>16384:
                                cursor=b''
                            for line in rows:
                                if not line.startswith(b'CAPTION_RESULT:'):
                                    continue
                                result=json.loads(line[len(b'CAPTION_RESULT:'):])
                                ident=result.get('id')
                                if ident not in allowed or ident in processed:
                                    continue
                                processed.add(ident)
                                if result.get('caption'):
                                    with _SESSION_LOCK:
                                        drafted+=int(store.write_caption_draft(dataset_id,ident,result['caption'],
                                                     model=MODEL,revision=REVISION,allow_existing=include_existing))
                                else:
                                    failures+=1
                                status.update(overall_percent=round(100*len(processed)/len(batch)),
                                              message=f'Review drafts: {drafted}; checked {len(processed)}/{len(batch)}')
                            if code is not None and len(raw)<64*1024:
                                if code!=0:
                                    raise RuntimeError('Local caption worker failed. Review its local job log and runtime.')
                                break
                            time.sleep(.1)
                if len(processed)!=len(batch) or not drafted:
                    raise RuntimeError(f'The local worker did not complete the caption batch ({failures} could not be captioned).')
                status['message']=f'{drafted} draft captions saved for review. {failures} images skipped.'
            key=self._training_task_queue.submit('training-caption','Florence-2 caption drafts',run,status,event,resource='cpu')
            return {'task_id':key,'queued_images':len(batch),'left_for_later':max(0,len(tasks)-len(batch))}

    def training_caption_cancel(self):
        active=self._caption_active()
        if not active:
            return 'No caption task is active.'
        active['event'].set()
        return 'Cancel requested. Saved drafts will be kept.'





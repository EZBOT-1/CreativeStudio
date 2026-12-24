"""Desktop-only consent, native folder selection, managed run history, and Tasks integration."""
import threading
import time
from pathlib import Path

from training_datasets import _directory, _json_write, _read
from training_diffusers_lora import (LoRASettings, LoRATrainer, SCRIPT_URL, _ID, _json, _model_root,
                                     _CHECKPOINT, _OUTPUT, _valid_safetensors)

_QUEUE_LOCK = threading.Lock()


class TrainingLaunchApi:
    """Call from the native WebView only. Never include in a remote allowlist."""

    def _training_run_home(self):
        ds_root = self._training_store().root
        root = _directory(ds_root.parent.parent)
        for name in ('TrainingRuns', ds_root.name):
            chosen = root / name
            chosen.mkdir(exist_ok=True)
            root = _directory(chosen)
        return root

    def _training_config(self):
        home = self._training_run_home()
        config = home / 'trainer.json'
        if not config.exists():
            return home, {}
        try:
            data = _json(config)
        except (ValueError, OSError):
            return home, {}
        return home, data if data.get('schema') == 1 else {}

    def _training_runner(self, home, config):
        return LoRATrainer(self._training_app_directory, datasets=self._training_store(), run_store=home/'runs',
                           runtime_directory=config.get('runtime'), expected_packages=config.get('packages'))

    def _training_active_queue_record(self):
        queue = self._training_task_queue
        with queue.condition:
            return next((row for row in queue.records if row['key'] == 'training-lora'
                         and row['status'] in ('queued', 'running')),None)

    def training_setup_status(self):
        home, config = self._training_config()
        result = {'ready': False, 'cpu_only': True, 'runtime': None, 'base_model': None, 'busy': False,
                  'script_url': SCRIPT_URL, 'message': 'Choose an already installed isolated Diffusers v0.43.0 runtime and a local SD1.x base.'}
        try:
            result['busy'] = self._training_active_queue_record() is not None
        except AttributeError:
            pass
        if config.get('runtime') and isinstance(config.get('packages'), dict):
            try:
                self._training_runner(home, config)._runtime()
                result['runtime'] = config['runtime']
            except (OSError, ValueError):
                result['message'] = 'The verified runtime has moved or is no longer valid. Recheck Setup.'
        if config.get('base_model'):
            try:
                _, files = _model_root(config['base_model'])
                if files == config.get('model_files'):
                    result['base_model'] = config['base_model']
                else:
                    result['message'] = 'The base model changed. Select and review it again.'
            except (OSError, ValueError):
                result['message'] = 'The base model is missing or no longer valid.'
        if result['runtime'] and result['base_model']:
            result.update(ready=True, message='Ready for an explicitly approved local CPU job. GPU and full-model quality are not verified.')
        return result

    def training_setup_choose_runtime(self, approved=False):
        if approved is not True:
            raise PermissionError('Approve checking the trusted local runtime first. Nothing will be downloaded.')
        with _QUEUE_LOCK:
            if self._training_active_queue_record():
                raise ValueError('Wait for the current training job before changing setup.')
            from training_studio_api import _choose_folder
            chosen = _choose_folder()
            if chosen is None:
                return None
            home, config = self._training_config()
            candidate = {**config, 'schema': 1, 'runtime': str(_directory(chosen))}
            trainer = self._training_runner(home, candidate)
            python, _ = trainer._runtime()
            check = home/'setup-validation'
            check.mkdir(exist_ok=True)
            candidate['packages'] = trainer._probe(python, _directory(check))
            _json_write(home/'trainer.json',candidate)
        return self.training_setup_status()

    def training_setup_choose_base(self, license_reviewed=False):
        if license_reviewed is not True:
            raise PermissionError('Review the local model’s license and confirm it allows your planned training.')
        with _QUEUE_LOCK:
            if self._training_active_queue_record():
                raise ValueError('Wait for the current training job before changing setup.')
            from training_studio_api import _choose_folder
            chosen = _choose_folder()
            if chosen is None:
                return None
            home, config = self._training_config()
            path, model_files = _model_root(chosen)
            config.update(schema=1, base_model=str(path), model_files=model_files)
            _json_write(home/'trainer.json',config)
        return self.training_setup_status()

    def training_run_list(self):
        home, _ = self._training_config()
        run_path = home/'runs'
        if not run_path.exists():
            return []
        rows = []
        for path in _directory(run_path).iterdir():
            if not _ID.fullmatch(path.name):
                continue
            try:
                state = _json(_directory(path)/'run.json')
                if state['id'] != path.name:
                    continue
                row = {key: state.get(key) for key in ('id','dataset_id','status','step','error')}
                row['steps'] = state['settings']['steps']
                checkpoints = state.get('checkpoints', {})
                row['checkpoints'] = sorted((k for k in checkpoints if _CHECKPOINT.fullmatch(k)),
                                            key=lambda x:int(x.split('-')[1]), reverse=True)
                row['artifact'] = None
                if state['status'] == 'finished':
                    artifact = _directory(path/'output')/_OUTPUT
                    _valid_safetensors(artifact)
                    row['artifact'] = str(artifact)
                rows.append((path.stat().st_mtime, row))
            except (OSError, ValueError, TypeError, KeyError):
                continue
        return [row for _,row in sorted(rows,key=lambda x:x[0],reverse=True)[:50]]

    def _queue_training(self, dataset_id, settings, *, approved, license_reviewed, job_id=None, checkpoint=None):
        trainer_ok = LoRATrainer._consent
        trainer_ok(approved, license_reviewed)
        with _QUEUE_LOCK:
            if self._training_active_queue_record():
                raise ValueError('A training job is already in Tasks.')
            if not self.training_setup_status()['ready']:
                raise ValueError('Verify the local runtime and base model in Setup first.')
            home, config = self._training_config()
            runner = self._training_runner(home, config)
            if job_id:
                if not _ID.fullmatch(job_id) or not _CHECKPOINT.fullmatch(checkpoint):
                    raise ValueError('Choose a managed job and checkpoint.')
                details = _json(_directory(_directory(home/'runs')/job_id)/'run.json')
                settings = LoRASettings(**details['settings'])
                if config['base_model'] != details['model']:
                    raise ValueError('Select the original base model of this run before resuming.')
            else:
                project = self._training_store().load(dataset_id)
                if any(not row['caption'].strip() for row in project['images'] if row['split']=='train'):
                    raise ValueError('Each training image needs a nonempty caption before Run.')
            if settings.device != 'cpu' or settings.precision != 'no':
                raise ValueError('Only verified CPU/full-precision execution is enabled in Training Studio.')
            if settings.resolution > 512 or settings.batch_size > 1:
                raise ValueError('For this CPU runner, choose a resolution at most 512 px and a batch size of 1.')
            cancel = threading.Event()
            status = {'generation_stage': 'Offline CPU training'}
            def progress(update):
                status.update(overall_percent=round(100*update['step']/max(1,update['steps'])),
                              run_id=update['id'],message=f"Step {update['step']} of {update['steps']}")
            def run():
                if not job_id:
                    result = runner.start(dataset_id,config['base_model'],settings,approved=approved,
                                          license_reviewed=license_reviewed,event=cancel,progress=progress)
                else:
                    result = runner.resume(job_id,checkpoint,approved=approved,license_reviewed=license_reviewed,
                                           event=cancel,progress=progress)
                if result['status']=='failed':
                    raise RuntimeError(result.get('error') or 'Local trainer failed.')
                if result['status']=='finished' and not cancel.is_set():
                    from training_model_registry import TrainingRegistry
                    try:
                        TrainingRegistry(home).register(result)
                        message='LoRA saved, validated and listed under Training Models.'
                    except (OSError,ValueError,KeyError) as error:
                        message='LoRA saved and validated. Registration needs attention: '+str(error)
                else:
                    message='Training canceled.'
                status.update(result=result.get('result'),run_id=result['id'],message=message)
            task = self._training_task_queue.submit('training-lora','Stable Diffusion LoRA',run,status,cancel,resource='cpu')
            return {'task_id': task}

    def training_run_start(self, dataset_id, values, approved=False, license_reviewed=False):
        if not isinstance(values,dict):
            raise ValueError('Choose validated planning settings first.')
        return self._queue_training(dataset_id,LoRASettings(**values),approved=approved,license_reviewed=license_reviewed)

    def training_run_resume(self, job_id, checkpoint, approved=False, license_reviewed=False):
        if not isinstance(job_id,str) or not isinstance(checkpoint,str):
            raise ValueError('Choose a managed job and checkpoint.')
        return self._queue_training(None,None,approved=approved,license_reviewed=license_reviewed,
                                    job_id=job_id,checkpoint=checkpoint)

    def training_run_cancel(self):
        active = self._training_active_queue_record()
        if not active:
            return 'No training job is active.'
        active['event'].set()
        return 'Cancellation requested.'


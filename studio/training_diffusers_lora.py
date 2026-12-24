"""Opt-in Windows Diffusers SD 1.x LoRA runner; does not install or download."""
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
import json
import math
import os
import re
import subprocess
import threading
import time
import uuid
import platform

from job_control import Cancelled, managed_process
from training_datasets import TrainingDatasets, _directory, _entry, _json_write, _read

SCRIPT_URL = ("https://raw.githubusercontent.com/huggingface/diffusers/v0.43.0/"
              "examples/text_to_image/train_text_to_image_lora.py")
_SCRIPT_HASH = "f032041fca8b1640084999dcc69cdedfd7559460848977bc3db6c733799f779b"
_REQUIRED = ('diffusers', 'torch', 'torchvision', 'accelerate', 'datasets', 'transformers',
             'peft', 'numpy', 'ftfy', 'jinja2', 'safetensors', 'tensorboard')
_ID = re.compile(r'[0-9a-f]{32}\Z')
_CHECKPOINT = re.compile(r'checkpoint-([1-9][0-9]{0,5})\Z')
_STEPS = re.compile(r'\bSteps:\s*[0-9]+%[^\r\n]*?\|\s*([0-9]+)\s*/\s*([0-9]+)')
_SAVED = re.compile(r'\bSaved state to .*?[\\/]checkpoint-([1-9][0-9]{0,5})\s*$')
_OUTPUT = 'pytorch_lora_weights.safetensors'
_MODEL_LAYOUT = {
    'scheduler': ('scheduler_config.json',),
    'tokenizer': ('vocab.json', 'merges.txt', 'tokenizer_config.json'),
    'text_encoder': ('config.json', 'model.safetensors'),
    'vae': ('config.json', 'diffusion_pytorch_model.safetensors'),
    'unet': ('config.json', 'diffusion_pytorch_model.safetensors'),
}
_LOCK = threading.Lock()


@dataclass(frozen=True)
class LoRASettings:
    steps: int = 300
    resolution: int = 512
    lora_rank: int = 8
    batch_size: int = 1
    accumulation_steps: int = 4
    learning_rate: float = 0.0001
    checkpoint_every: int = 100
    seed: int = 42
    device: str = 'cpu'
    precision: str = 'no'

    def __post_init__(self):
        for key, low, high in (('steps', 1, 20_000), ('resolution', 64, 768), ('lora_rank', 2, 64),
                               ('batch_size', 1, 4), ('accumulation_steps', 1, 32), ('seed', 0, 2**31 - 1),
                               ('checkpoint_every', 1, 20_000)):
            value = getattr(self, key)
            if type(value) is not int or not low <= value <= high:
                raise ValueError(f'{key} must be an integer from {low} to {high}.')
        if self.resolution % 64 or self.checkpoint_every > self.steps:
            raise ValueError('Use a multiple of 64 for resolution and a checkpoint interval at most the step count.')
        if (type(self.learning_rate) not in (int, float) or not math.isfinite(self.learning_rate)
                or not 1e-7 <= self.learning_rate <= 0.01):
            raise ValueError('Learning rate must be between 0.0000001 and 0.01.')
        if not isinstance(self.device, str) or not re.fullmatch(r'(?:cpu|cuda:[0-7])', self.device):
            raise ValueError('Select CPU or a single CUDA device (0–7).')
        if self.precision not in ('no', 'fp16', 'bf16') or self.device == 'cpu' and self.precision != 'no':
            raise ValueError('CPU requires full precision; CUDA supports full, fp16, or bf16.')


def _json(path):
    data = json.loads(_read(path, 4 * 1024 * 1024))
    if not isinstance(data, dict):
        raise ValueError('Expected a JSON object in ' + path.name + '.')
    return data


def _model_root(path):
    base = _directory(path)
    model_index = _json(base / 'model_index.json')
    if model_index.get('_class_name') != 'StableDiffusionPipeline':
        raise ValueError('Choose an SD 1.x StableDiffusionPipeline folder (not SDXL, FLUX, GGUF or a single checkpoint).')
    files = [base / 'model_index.json']
    for subdir, required in _MODEL_LAYOUT.items():
        folder = _directory(base / subdir)
        contents = list(folder.iterdir())
        if len(contents) > 64:
            raise ValueError('Unexpected files in base component ' + subdir + '.')
        for path in contents:
            _entry(path)
            # The upstream script falls back to pickle weights if safetensors
            # loading fails; rule those files out within the component folders.
            if path.suffix.lower() not in ('.json', '.txt', '.safetensors', '.md'):
                raise ValueError('Base model components must contain safe weights and ordinary text/JSON only.')
        for name in required:
            path = folder / name
            if _entry(path).st_size < 2:
                raise ValueError('An expected base model component is empty.')
            if path.suffix == '.safetensors':
                _valid_safetensors(path)
            files.append(path)
    if _json(base / 'unet' / 'config.json').get('cross_attention_dim') != 768:
        raise ValueError('The narrow adapter only accepts an SD 1.x 768-wide CLIP UNet.')
    identity = {str(path.relative_to(base)): [_entry(path).st_size, _entry(path).st_mtime_ns] for path in files}
    return base, identity


def _hash_file(path, maximum):
    entry = _entry(path)
    if entry.st_size > maximum or entry.st_nlink > 1:
        raise ValueError('Unexpected checkpoint file size or a linked file.')
    digest = sha256()
    with path.open('rb') as stream:
        if not os.path.samestat(entry, os.fstat(stream.fileno())):
            raise ValueError('File changed while opening.')
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _valid_safetensors(path):
    """Check a nonempty safetensors header without loading weights."""
    entry = _entry(path)
    if entry.st_size < 24 or entry.st_nlink > 1:
        raise ValueError('No valid LoRA weights were written.')
    with path.open('rb') as stream:
        size = int.from_bytes(stream.read(8), 'little')
        if not 2 <= size <= min(entry.st_size - 9, 8 * 1024 * 1024):
            raise ValueError('Invalid LoRA safetensors header size.')
        header = json.loads(stream.read(size))
    if not isinstance(header, dict):
        raise ValueError('Invalid LoRA safetensors header.')
    tensors = [value for key, value in header.items() if key != '__metadata__']
    if not tensors or any(not isinstance(t, dict) or not isinstance(t.get('data_offsets'), list)
                          or len(t['data_offsets']) != 2
                          or any(type(n) is not int for n in t['data_offsets'])
                          or not 0 <= t['data_offsets'][0] < t['data_offsets'][1] <= entry.st_size - size - 8
                          for t in tensors):
        raise ValueError('Invalid or empty LoRA safetensors payload.')


def _checkpoint_files(output, name):
    if not isinstance(name, str) or not _CHECKPOINT.fullmatch(name):
        raise ValueError('Invalid managed checkpoint ID.')
    base = _directory(output / name)
    paths = list(base.iterdir())
    names = {p.name for p in paths}
    if len(names) > 24 or not {'optimizer.bin', 'scheduler.bin', _OUTPUT}.issubset(names):
        raise ValueError('Checkpoint is incomplete and cannot be resumed.')
    if not any(re.fullmatch(r'random_states_[0-9]+\.pkl', s) for s in names):
        raise ValueError('Checkpoint is missing its random state.')
    _valid_safetensors(base / _OUTPUT)
    return {p.name: _hash_file(p, 512 * 1024**2) for p in sorted(paths)}


def timing_dataset_signature(rows):
    identity = sorted((row['id'],row['asset_sha256'],row['caption']) for row in rows if row['split']=='train')
    return sha256(json.dumps(identity,ensure_ascii=True,separators=(',',':')).encode('ascii')).hexdigest()


def timing_host_signature():
    return sha256(json.dumps([platform.system(),platform.machine(),platform.processor(),os.cpu_count(),2],
                             ensure_ascii=True).encode('ascii')).hexdigest()


def _run_env(run_folder):
    # Child curation avoids reusing any active Studio backend defaults, hub
    # tokens, proxy setup, reporting endpoints or user's global Accelerate config.
    keys = {'systemroot', 'windir', 'comspec', 'path', 'pathext', 'temp', 'tmp',
            'systemdrive', 'number_of_processors', 'programfiles', 'processor_architecture',
            'ld_library_path', 'lang', 'lc_all'}
    env = {k: v for k, v in os.environ.items() if k.lower() in keys}
    env.update(HOME=str(run_folder), USERPROFILE=str(run_folder),
               APPDATA=str(run_folder / 'appdata'), LOCALAPPDATA=str(run_folder / 'local-appdata'),
               HF_HOME=str(run_folder / 'hf-cache'), HF_HUB_OFFLINE='1', HF_DATASETS_OFFLINE='1',
               TRANSFORMERS_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1', WANDB_MODE='disabled',
               HF_HUB_DISABLE_IMPLICIT_TOKEN='1', TOKENIZERS_PARALLELISM='false',
               PYTHONUTF8='1', PYTHONIOENCODING='utf-8')
    return env


class LoRATrainer:
    """App-owned paths only; validate on start/resume, no remote API integration."""
    def __init__(self, app_directory, *, datasets=None, run_store=None, runtime_directory=None, expected_packages=None):
        self.app = _directory(app_directory)
        self.datasets = datasets if datasets is not None else TrainingDatasets(self.app / 'training-datasets')
        self.run_store = Path(run_store) if run_store is not None else self.app / 'training-runs'
        self.runtime_directory = Path(runtime_directory) if runtime_directory is not None else self.app / 'training-runtime'
        self.expected_packages = expected_packages

    def _runtime(self):
        home = _directory(self.runtime_directory)
        venv = _directory(home / 'venv')
        cfg = _read(venv / 'pyvenv.cfg', 32 * 1024).decode('utf-8-sig')
        if not re.search(r'(?mi)^include-system-site-packages\s*=\s*false\s*$', cfg):
            raise ValueError('Use a dedicated venv without system site-packages.')
        py = _directory(venv / ('Scripts' if os.name == 'nt' else 'bin')) / ('python.exe' if os.name == 'nt' else 'python')
        _entry(py)
        script = home / 'train_text_to_image_lora.py'
        raw = _read(script, 256 * 1024).replace(b'\r\n', b'\n')
        if sha256(raw).hexdigest() != _SCRIPT_HASH:
            raise ValueError('Trainer source does not match the official Diffusers v0.43.0 version.')
        return py, script

    def _probe(self, py, run_dir):
        probe = ('import importlib.metadata as m, json, sys; '
                 'print(json.dumps({x:[d.version for d in m.distributions(name=x)] for x in sys.argv[1:]}))')
        result = subprocess.run([str(py), '-I', '-B', '-c', probe, *_REQUIRED], capture_output=True,
                                text=True, encoding='utf-8', timeout=20, cwd=run_dir, env=_run_env(run_dir),
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if result.returncode != 0:
            raise ValueError('Training Python environment could not be inspected.')
        metadata = json.loads(result.stdout)
        missing = [x for x in _REQUIRED if len(metadata.get(x, ())) != 1]
        if missing or metadata.get('diffusers') != ['0.43.0']:
            raise ValueError('Use Diffusers 0.43.0 in the isolated trainer. Missing/duplicate: ' + (', '.join(missing) or 'none'))
        return metadata

    def _command(self, py, script, base, data, output, settings, checkpoint=None):
        args = [str(py), '-I', '-B', '-u', '-X', 'utf8', '-m', 'accelerate.commands.launch',
                '--num_machines', '1', '--num_processes', '1', '--num_cpu_threads_per_process', '2']
        args += ['--cpu'] if settings.device == 'cpu' else ['--gpu_ids', settings.device.split(':')[1]]
        args += ['--mixed_precision', settings.precision, str(script),
                 '--pretrained_model_name_or_path', str(base), '--train_data_dir', str(data),
                 '--image_column', 'image', '--caption_column', 'text', '--output_dir', str(output),
                 '--resolution', str(settings.resolution), '--train_batch_size', str(settings.batch_size),
                 '--gradient_accumulation_steps', str(settings.accumulation_steps), '--rank', str(settings.lora_rank),
                 '--learning_rate', str(settings.learning_rate), '--max_train_steps', str(settings.steps),
                 '--checkpointing_steps', str(settings.checkpoint_every), '--checkpoints_total_limit', '3',
                 '--seed', str(settings.seed), '--dataloader_num_workers', '0', '--gradient_checkpointing',
                 '--lr_scheduler', 'constant', '--lr_warmup_steps', '0', '--mixed_precision', settings.precision,
                 '--report_to', 'tensorboard']
        if checkpoint:
            args += ['--resume_from_checkpoint', checkpoint]
        return args

    def _runs(self, create=False):
        folder = self.run_store
        if create:
            folder.mkdir(exist_ok=True)
        return _directory(folder)

    @staticmethod
    def _consent(approved, license_reviewed):
        if approved is not True or license_reviewed is not True:
            raise PermissionError('Review runtime requirements and the base model license, then explicitly approve this run.')

    @staticmethod
    def _event(event):
        if event is not None and event.is_set():
            raise Cancelled('Training canceled.')

    def _base_digest(self, base, model_files, event=None):
        """Aggregate hash of approved base components; never store source paths in catalog metadata."""
        digest = sha256()
        for relative in sorted(model_files):
            self._event(event)
            path = base / relative
            entry = _entry(path)
            digest.update(relative.encode('utf-8') + b'\0' + str(entry.st_size).encode() + b'\0')
            with path.open('rb') as stream:
                if not os.path.samestat(entry, os.fstat(stream.fileno())):
                    raise ValueError('Base component changed while checking it.')
                for block in iter(lambda: stream.read(4 * 1024 * 1024), b''):
                    self._event(event)
                    digest.update(block)
            if _entry(path).st_mtime_ns != entry.st_mtime_ns:
                raise ValueError('Base component changed while checking it.')
        return digest.hexdigest()

    def _dataset_identity(self, train):
        files = sorted(train.iterdir())
        if not files or len(files) > 2049:
            raise ValueError('Invalid staged training directory.')
        return {p.name: _hash_file(p, 3 * 25_000_000 + 1_000_000) for p in files}

    def start(self, dataset_id, model_folder, settings, *, approved=False, license_reviewed=False,
              event=None, progress=None):
        self._consent(approved, license_reviewed)
        if not isinstance(settings, LoRASettings):
            raise ValueError('Provide typed LoRA settings.')
        if not _LOCK.acquire(blocking=False):
            raise ValueError('Another Training Studio job is already running.')
        try:
            self._event(event)
            py, script = self._runtime()
            base, model_files = _model_root(model_folder)
            store = self.datasets
            project = store.load(dataset_id)
            if any(not row['caption'].strip() for row in project['images'] if row['split'] == 'train'):
                raise ValueError('Add nonempty captions to each training image before starting a LoRA run.')
            directory = self._runs(create=True) / uuid.uuid4().hex
            directory.mkdir()
            packages = self._probe(py, directory)
            if self.expected_packages is not None and packages != self.expected_packages:
                raise ValueError('The selected runtime packages changed; validate the runtime again in Setup.')
            output = directory / 'output'
            output.mkdir()
            base_sha256 = self._base_digest(base, model_files, event)
            exported = Path(store.export(dataset_id, directory)['path']).rename(directory / 'dataset')
            train = exported / 'train'
            details = {'schema': 1, 'id': directory.name, 'dataset_id': dataset_id,
                       'model': str(base), 'model_files': model_files, 'base_sha256': base_sha256, 'trained_files': self._dataset_identity(train),
                       'packages': packages, 'settings': asdict(settings), 'checkpoints': {},
                       'timing_dataset_signature': timing_dataset_signature(project['images']),
                       'timing_host_signature': timing_host_signature(),
                       'status': 'prepared', 'step': 0}
            _json_write(directory / 'run.json', details)
            return self._execute(directory, details, py, script, settings, None, event, progress)
        finally:
            _LOCK.release()

    def resume(self, job_id, checkpoint, *, approved=False, license_reviewed=False, event=None, progress=None):
        self._consent(approved, license_reviewed)
        if not isinstance(job_id, str) or not _ID.fullmatch(job_id):
            raise ValueError('Invalid managed training job ID.')
        if not _LOCK.acquire(blocking=False):
            raise ValueError('Another Training Studio job is already running.')
        try:
            self._event(event)
            directory = _directory(self._runs() / job_id)
            details = _json(directory / 'run.json')
            if details.get('schema') != 1 or details.get('id') != job_id or details.get('status') == 'finished':
                raise ValueError('Choose a paused, canceled, failed or interrupted managed run.')
            if not isinstance(checkpoint, str) or not _CHECKPOINT.fullmatch(checkpoint):
                raise ValueError('Choose a completed managed checkpoint.')
            checks = details.get('checkpoints', {})
            if not isinstance(checks, dict) or checkpoint not in checks:
                raise ValueError('This checkpoint was not verified by Creative Studio.')
            output = _directory(directory / 'output')
            if _checkpoint_files(output, checkpoint) != checks[checkpoint]:
                raise ValueError('The checkpoint files changed. Do not resume from modified state.')
            base, model_files = _model_root(details['model'])
            if model_files != details['model_files']:
                raise ValueError('The base model changed since this run started.')
            base_sha256 = self._base_digest(base, model_files, event)
            if details.get('base_sha256') not in (None,base_sha256):
                raise ValueError('The base model contents changed since this run started.')
            details['base_sha256'] = base_sha256
            if self._dataset_identity(_directory(directory / 'dataset' / 'train')) != details['trained_files']:
                raise ValueError('The training data changed since this run started.')
            py, script = self._runtime()
            if self._probe(py, directory) != details['packages']:
                raise ValueError('The isolated training packages changed since this run started.')
            settings = LoRASettings(**details['settings'])
            step = int(checkpoint.split('-')[1])
            if step >= settings.steps:
                raise ValueError('This checkpoint is already at the target step count.')
            # The upstream script owns its checkpoint retention. Preserve
            # verified checkpoints but refuse directory/link/name surprises.
            self._check_output(output)
            checkpoint_names = [path.name for path in output.iterdir() if _CHECKPOINT.fullmatch(path.name)]
            if any(name not in checks or int(name.split('-')[1]) > step for name in checkpoint_names):
                raise ValueError('Resume from the newest verified checkpoint; unverified/newer directories must be reviewed separately.')
            details['step'] = step
            return self._execute(directory, details, py, script, settings, checkpoint, event, progress)
        finally:
            _LOCK.release()

    def _check_output(self, output):
        for path in output.iterdir():
            if _CHECKPOINT.fullmatch(path.name):
                _directory(path)
                for child in path.iterdir():
                    _entry(child)
            elif path.name == 'logs':
                pending = [_directory(path)]
                examined = 0
                while pending:
                    for child in pending.pop().iterdir():
                        examined += 1
                        if examined > 256:
                            raise ValueError('Training logs contain too many entries.')
                        if child.is_dir():
                            pending.append(_directory(child))
                        else:
                            _entry(child)
            else:
                _entry(path)

    def _execute(self, directory, state, py, script, settings, checkpoint, event, progress):
        output = _directory(directory / 'output')
        argv = self._command(py, script, Path(state['model']), directory / 'dataset' / 'train',
                             output, settings, checkpoint)
        cancel = event if event is not None else threading.Event()
        started = time.monotonic()
        state.update(status='running', error=None)
        manifest = directory / 'run.json'
        _json_write(manifest, state)
        log_path = directory / ('worker-' + uuid.uuid4().hex[:12] + '.log')
        def report():
            if progress is not None:
                progress({'id': state['id'], 'status': state['status'], 'step': state['step'],
                          'steps': settings.steps, 'checkpoints': sorted(state['checkpoints'])})
        try:
            seen = b''
            env = _run_env(directory)
            if settings.device == 'cpu':
                env['CUDA_VISIBLE_DEVICES'] = ''
            with log_path.open('xb') as log, log_path.open('rb') as reader:
                with managed_process(argv, cancel, cwd=directory, env=env, stdout=log) as proc:
                    while True:
                        self._event(cancel)
                        code = proc.poll()
                        pending = seen + reader.read(256 * 1024)
                        parts = re.split(rb'[\r\n]', pending)
                        seen = b'' if code is not None else parts.pop()
                        changed = False
                        for raw in parts:
                            line = raw.decode('utf-8', 'replace')
                            match = _STEPS.search(line)
                            if match and int(match[2]) == settings.steps:
                                step = int(match[1])
                                if state['step'] < step <= settings.steps:
                                    state['step'] = step
                                    changed = True
                            saved = _SAVED.search(line)
                            if saved:
                                name = 'checkpoint-' + saved[1]
                                try:
                                    state['checkpoints'][name] = _checkpoint_files(output, name)
                                except (OSError, ValueError):
                                    continue
                                state['checkpoints'] = {key: item for key, item in state['checkpoints'].items()
                                                        if (output / key).exists()}
                                changed = True
                        if len(seen) > 65536:
                            seen = seen[-65536:]
                        if changed:
                            _json_write(manifest, state)
                            report()
                        if code is not None:
                            # Continue draining any buffered process output.
                            if len(pending) >= 256 * 1024:
                                continue
                            if code != 0:
                                raise RuntimeError(f'Trainer exited with code {code}. See {log_path.name}.')
                            break
                        time.sleep(.1)
            _valid_safetensors(output / _OUTPUT)
            state.update(status='finished', step=settings.steps, result=str(output / _OUTPUT))
            if checkpoint is None:
                state['measured_fresh_worker_seconds'] = round(time.monotonic()-started,3)
        except Cancelled:
            state['status'] = 'canceled'
        except (OSError, RuntimeError, ValueError) as exc:
            state.update(status='failed', error=str(exc))
        _json_write(manifest, state)
        report()
        return {**state, 'log': str(log_path)}


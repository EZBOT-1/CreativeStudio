"""Local v1 registry. Resolve through the existing storage map, never copy a model."""
import hashlib
import json
import re
import threading
from pathlib import Path

from adapters import adapter_for
from job_control import Cancelled

MODES = ('automatic', 'native', 'external')
BLOCKING_INTEGRITY = frozenset(('changed','unverified','corrupt','incomplete','unreadable'))
TASKS = {
    'transformers':'text', 'diffusers':'image', 'diffusers-reference':'edit', 'transformers-tts':'speech',
    'piper-tts':'speech','flow-tts':'speech','xtts':'speech','voxcpm1-tts':'speech',
    'chatterbox':'speech','parler':'speech','kokoro-tts':'speech', 'moss-onnx-tts':'speech', 'qwen-tts':'speech',
    'voxcpm2-tts':'speech','zonos3-ggml':'speech','transformers-music':'music',
    'diffusers-audio':'audio','triposr':'image-to-3d', 'faster-whisper':'transcribe',
    'rife':'interpolate','bs-roformer':'dereverb'
}
# v1 accepts prompt-only requests. Reference and consent must use their studio.
PROMPT_ONLY = {'transformers','diffusers','transformers-tts','transformers-music','diffusers-audio'}
SECRET = re.compile(r'(?i)\b(?:hf_[\w-]+|sk-[\w-]{8,}|bearer\s+\S+|(?:token|api[_-]?key|password)\s*[:=]\s*\S+)')

def redact(value):
    text = SECRET.sub('[private]',str(value))
    return re.sub(r'(?i)(?:[A-Z]:[\\/]|/home/|/Users/)[^\r\n"<>]*','[local path]',text)[:600]

def mode_for(app):
    try:
        mode=json.loads((Path(app)/'engine-settings.json').read_text(encoding='utf-8'))['mode']
    except FileNotFoundError:
        return 'automatic'
    except (ValueError,KeyError,TypeError,OSError):
        return 'invalid'
    return mode if mode in MODES else 'invalid'

def require_route(mode,route):
    if mode not in MODES:
        raise ValueError('Choose a backend in General settings.')
    if mode!='automatic' and mode!=route:
        raise ValueError('This model requires the '+route+' backend. Change the backend or choose a compatible model.')
    return route

def summarize(row):
    adapter = adapter_for(row)
    external = adapter.id in {'legacy','pixel','llamacpp'} or bool(row.get('template'))
    route = 'external' if external else 'native' if adapter.id in TASKS else None
    direct={'unirig':'rigging','voice_breeze':'speech','qwen3-tts-1-7b':'speech','ace-step-1-5':'music','hunyuan3d-paint-2-1':'texturing','trellis':'image-to-3d'}
    if row['id'] in direct:route='native'
    status = ('reference-only' if row.get('reference_only') else 'installed' if row.get('installed')
              else 'available' if row.get('install_enabled') else 'unsupported')
    return {
        'id':row['id'],'name':row['name'],'category':row['category'],
        'bundled_workflow':bool(row.get('template')),'hardware_blocked':bool(row.get('hardware_ineligible') or row.get('hardware_blocked')),'adapter':adapter.id,'runtime':row.get('backend',adapter.backend),
        'route':None if row.get('reference_only') else route,'state':status,
        'task':direct.get(row['id'],TASKS.get(adapter.id,row.get('category'))),
        'can_submit':bool(not row.get('hardware_ineligible') and not row.get('hardware_blocked') and row.get('generate_enabled') and adapter.id in PROMPT_ONLY and
                          row.get('source_verified') and not row.get('local_path') and status=='installed'),
        'can_install':bool(row.get('install_enabled') and not row.get('reference_only')),
        'tested':bool(row.get('prior_validation')),
        'can_verify':bool(not row.get('local_path') and not row.get('reference_only') and
                          (row.get('files') or row.get('template_files') or row.get('pixel_id')) and not row.get('legacy_id')),
        'offload':adapter.id in {'transformers','diffusers','diffusers-reference','diffusers-audio'},
        **{k:row.get(k) for k in ('repo','revision','license','commercial','download_bytes',
            'ram_gb','vram_gb','architecture','precision','quantization','format')}
    }

def inventory(catalog):
    return [summarize(row) for row in catalog.list()]

def manifest(catalog, entry):
    if entry.get('local_path') or entry.get('reference_only'):
        raise ValueError('No trusted file manifest for this model.')
    files=catalog._model_download_files(entry,verify_legacy=False)
    if not files:raise ValueError('No file manifest. Check the model in its own runtime.')
    return files

def verify(catalog,entry,state,event):
    files=manifest(catalog,entry)
    total=sum(int(f.get('size') or 0) for f in files)
    checked=0
    issues=[]
    for index,f in enumerate(files):
        if event.is_set():raise Cancelled()
        path=Path(f['destination'])
        try:
            before=path.stat()
            if f.get('size') and before.st_size!=f['size']:
                issues.append('incomplete' if before.st_size<f['size'] else 'corrupt')
                continue
            if f.get('sha256'):
                digest=hashlib.sha256()
                expected=f['sha256']
            elif f.get('git_sha1'):
                digest=hashlib.sha1(b'blob '+str(before.st_size).encode()+b'\x00')
                expected=f['git_sha1']
            else:
                issues.append('unverified')
                continue
            with path.open('rb') as stream:
                while True:
                    if event.is_set():raise Cancelled()
                    block=stream.read(4*1024*1024)
                    if not block:break
                    digest.update(block)
                    checked+=len(block)
                    state.update(verified_bytes=checked,stage_percent=min(100,100*checked/total) if total else None,
                                 message=f'Checking file {index+1} of {len(files)}')
            after=path.stat()
            if (before.st_size,before.st_mtime_ns,before.st_ino)!=(after.st_size,after.st_mtime_ns,after.st_ino):
                issues.append('changed')
            elif digest.hexdigest().lower()!=expected.lower():
                issues.append('corrupt')
        except FileNotFoundError:
            issues.append('incomplete')
        except OSError:
            issues.append('unreadable')
    result=next((s for s in ('corrupt','incomplete','changed','unreadable','unverified') if s in issues),'verified')
    state.update(integrity=result,verified_bytes=checked,files_checked=len(files))
    if result!='verified':
        raise ValueError(f'Model files are {result}. Review the installation in Manage Models.')
    state.update(message='Model files match the published manifest.')
    return result

class Settings:
    def __init__(self,app):
        self.app=Path(app)
        self.lock=threading.RLock()
    def set(self,mode):
        if mode not in MODES:raise ValueError('Invalid backend mode.')
        with self.lock:
            dest=self.app/'engine-settings.json'
            temp=dest.with_suffix('.tmp')
            temp.write_text(json.dumps({'mode':mode}),encoding='utf-8')
            temp.replace(dest)
        return mode


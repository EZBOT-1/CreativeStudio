"""Extensible local execution contracts. Unknown families never inherit support."""
from dataclasses import dataclass
from pathlib import Path

@dataclass(frozen=True)
class Adapter:
    id:str
    backend:str
    categories:tuple
    cpu:bool
    cuda:bool
    implemented:bool=True
    description:str=''

REGISTRY={a.id:a for a in [
 Adapter('pixel','PixelArtistry / isolated ComfyUI',('3D',),False,True),
 Adapter('qwen-tts','Native PyTorch',('TTS',),True,True),
 Adapter('chatterbox','Chatterbox 0.1.7 · isolated CPU',('TTS',),True,False),
 Adapter('piper-tts','Piper · ONNX CPU',('TTS',),True,False),
 Adapter('flow-tts','F5 / E2 · PyTorch + Vocos',('TTS',),True,True),
 Adapter('xtts','Coqui XTTS v2 · PyTorch',('TTS',),True,True),
 Adapter('voxcpm1-tts','VoxCPM 0.5B · PyTorch',('TTS',),True,True),
 Adapter('parler','Parler-TTS · isolated PyTorch',('TTS',),True,True),
 Adapter('kokoro-tts','Kokoro isolated PyTorch',('TTS',),True,True),
 Adapter('moss-onnx-tts','MOSS-TTS Nano isolated CPU ONNX',('TTS',),True,False),
 Adapter('voxcpm2-tts','VoxCPM2 isolated PyTorch',('TTS',),True,True),
 Adapter('zonos3-ggml','ZONOS3 GGUF native CPU',('TTS',),True,False),
 Adapter('legacy','Existing tested local engine',('TTS','Images','Music','LLMs','3D','Rigging'),True,True),
 Adapter('transformers','Transformers',('LLMs',),True,True),
 Adapter('diffusers-reference','Diffusers reference pipeline',('Images',),True,True),
 Adapter('diffusers','Diffusers',('Images',),True,True),
 Adapter('transformers-tts','Transformers speech',('TTS',),True,True),
 Adapter('transformers-music','Transformers MusicGen',('Music',),True,True),
 Adapter('diffusers-audio','Diffusers audio',('Music',),True,True),
 Adapter('triposr','TripoSR / PyTorch',('3D',),True,True),
 Adapter('llamacpp','llama.cpp',('LLMs',),True,True),
 Adapter('onnx','ONNX Runtime',('Tensor inference',),True,True,description='Session validation/tensor inference. A task-specific pre/postprocessor is required for generation.'),
 Adapter('faster-whisper','Faster-Whisper / CTranslate2 (CPU)',('Transcription',),True,False),
 Adapter('rife','Practical-RIFE / PyTorch',('Video',),True,True),
 Adapter('bs-roformer','Audio Separator / PyTorch',('Music',),True,True),
 Adapter('specialized','Model-specific Python',(),False,False,False,description='Dedicated inference adapter not yet implemented.'),
]}

def adapter_for(entry):
    if entry['id']=='faster-whisper-turbo':return REGISTRY['faster-whisper']
    if entry['id']=='rife-422':return REGISTRY['rife']
    if entry['id']=='bs-roformer-dereverb':return REGISTRY['bs-roformer']
    if entry.get('pixel_id'):return REGISTRY['pixel']
    if entry.get('legacy_id'):return REGISTRY['legacy']
    if entry['id'] in {'qwen3-tts-0-6b','qwen3-tts-voice-design'}:return REGISTRY['qwen-tts']
    if entry.get('source_verified') and not entry.get('reference_only') and not entry.get('local_path'):
        if entry['id'] in {'chatterbox-original','chatterbox-multilingual','chatterbox-turbo'}:return REGISTRY['chatterbox']
        reviewed={'piper-tts':('piper-tts','rhasspy/piper-voices'),'xtts-v2':('xtts','coqui/XTTS-v2'),
                  'voxcpm':('voxcpm1-tts','openbmb/VoxCPM-0.5B'),'f5-tts':('flow-tts','SWivid/F5-TTS'),'e2-tts':('flow-tts','SWivid/E2-TTS')}
        family,repo=reviewed.get(entry['id'],(None,None))
        if family and entry.get('repo')==repo and entry.get('revision'):return REGISTRY[family]
        if entry['id']=='parler-tts':return REGISTRY['parler']
    if entry['id']=='kokoro-82m':return REGISTRY['kokoro-tts']
    if entry['id']=='moss-tts-nano':return REGISTRY['moss-onnx-tts']
    if entry['id']=='voxcpm2':return REGISTRY['voxcpm2-tts']
    if entry['id']=='zonos3-mini' and not entry.get('reference_only'):return REGISTRY['zonos3-ggml']
    if (entry['id'] in {'qwen-image-edit','flux-1-kontext-dev','controlnet-sd15-canny','controlnet-sd15-depth'}
            and entry.get('source_verified') and not entry.get('local_path') and not entry.get('reference_only')
            and any(f['name'].endswith('.safetensors') for f in entry.get('files',[]))):
        return REGISTRY['diffusers-reference']
    if entry.get('local_format')=='gguf':return REGISTRY['llamacpp']
    if entry['name']=='TripoSR':return REGISTRY['triposr']
    if entry['name'] in {'VITS','MMS-TTS','Bark'}:return REGISTRY['transformers-tts']
    if entry['name'] in {'MusicGen Small','MusicGen Medium','MusicGen Large'}:return REGISTRY['transformers-music']
    if entry['name'] in {'Stable Audio Open','AudioLDM 2'}:return REGISTRY['diffusers-audio']
    if entry['category']=='LLMs' and entry.get('source_verified'):return REGISTRY['transformers']
    if entry['category']=='Images' and not {'controlnet','image-editing'}.intersection(entry.get('tags',[])) and any(f['name']=='model_index.json' for f in entry.get('files',[])):return REGISTRY['diffusers']
    return REGISTRY['specialized']

# AudioLDM2's GPT2Model cache helper is retained in Transformers 4.49.0.
# Verified on the real published safetensors with Diffusers 0.37.1 and RTX 5060 Ti.
AUDIOLDM2_RUNTIME='diffusers-audioldm2'
AUDIOLDM2_PINS={'transformers':'4.49.0','tokenizers':'0.21.4','diffusers':'0.37.1',
                'huggingface_hub':'0.36.2'}

def runtime_kind(entry):
    adapter=adapter_for(entry)
    if adapter.id=='diffusers-reference':return 'diffusers'
    return AUDIOLDM2_RUNTIME if adapter.id=='diffusers-audio' and entry['id']=='audioldm-2' else adapter.id

def audioldm2_environment_error(root):
    py=runtime_python(root,AUDIOLDM2_RUNTIME)
    if not py.is_file():
        return 'Set up the dedicated AudioLDM 2 runtime. Existing verified weights can be reused.'
    site=py.parent.parent/'Lib/site-packages'
    for package,wanted in AUDIOLDM2_PINS.items():
        expected=package+'-'+wanted+'.dist-info'
        # Static readiness check only. The worker separately checks its actual imports.
        found=sorted(file.name for file in site.glob(f'{package}-*.dist-info') if file.is_dir())
        if found!=[expected]:
            return 'Repair AudioLDM 2 setup: the dedicated runtime needs '+package.replace('_',' ')+' '+wanted+'. Other audio runtimes will not change.'
        metadata=site/expected/'METADATA'
        try:
            with metadata.open('rb') as f: header=f.read(16*1024).decode('utf-8',errors='replace')
        except OSError:
            return 'Repair AudioLDM 2 setup: the dedicated dependency metadata is missing.'
        fields=header.splitlines()
        if ('Name: '+package).replace('_','-').lower() not in [v.replace('_','-').lower() for v in fields] or 'Version: '+wanted not in fields:
            return 'Repair AudioLDM 2 setup: the dedicated dependency metadata does not match its version.'
    return None

def runtime_python(root,kind):
    root=Path(root)
    if kind=='legacy':
        old=root/'Chatterbox/runtime2/python.exe'
        return old if old.is_file() else root/'Runtimes/voice/Scripts/python.exe'
    family='audio' if kind in {'transformers-tts','transformers-music','diffusers-audio'} else kind
    return root/'Runtimes'/('universal-'+family)/'Scripts/python.exe'

def runtime_plan(root,kind,device):
    root=Path(root);py=runtime_python(root,kind)
    packages={'piper-tts':['piper-tts==1.4.2','onnxruntime==1.22.1','numpy==2.2.6'],
      'flow-tts':['f5-tts==1.1.22','vocos==0.1.0','soundfile==0.13.1','transformers==4.57.6'],
      'xtts':['coqui-tts==0.28.0','transformers==4.57.6','soundfile==0.13.1'],
      'voxcpm1-tts':['voxcpm==2.0.3','transformers==4.57.6','soundfile==0.13.1'],
      'chatterbox':['chatterbox-tts==0.1.7','soundfile==0.13.1'],
      'parler':['parler-tts==0.2.3','soundfile==0.13.1','sentencepiece==0.2.0'],
      'transformers':['transformers==4.57.6','accelerate','safetensors','sentencepiece'],
      'diffusers':['diffusers==0.37.1','transformers==4.57.6','accelerate','safetensors','sentencepiece','pillow'],
      'onnx':['onnxruntime-gpu' if device=='cuda' else 'onnxruntime','numpy'],
      'qwen-tts':['qwen-tts==0.1.1','transformers==4.57.3','soundfile'],
      'kokoro-tts':['kokoro==0.9.4','misaki[en]>=0.9.4','spacy>=3.8,<3.9','https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl','espeakng-loader','transformers==4.57.6','soundfile'],
      'moss-onnx-tts':['https://github.com/OpenMOSS/MOSS-TTS-Nano/archive/dc75ef90620157bc73cd2950614c79b4eba3ee01.zip','onnxruntime==1.32.0','numpy<2.5','soundfile'],
      'voxcpm2-tts':['voxcpm==2.0.3','transformers==4.57.6','soundfile'],
      'faster-whisper':['faster-whisper==1.2.1'],
      'rife':['imageio-ffmpeg==0.6.0','numpy'],
      'bs-roformer':['audio-separator==0.48.0','imageio-ffmpeg==0.6.0','onnxruntime']} .get(kind,[])
    if kind in {'transformers-tts','transformers-music','diffusers-audio'}:packages=['transformers==4.57.6','diffusers==0.37.1','accelerate','safetensors','sentencepiece','soundfile','scipy','librosa','uroman']
    if kind==AUDIOLDM2_RUNTIME:
        packages=[*(name.replace('_','-')+'=='+version for name,version in AUDIOLDM2_PINS.items()),
                  'accelerate','safetensors','sentencepiece','soundfile','scipy','librosa','uroman']
    if kind=='triposr':packages=['transformers==4.35.0','huggingface-hub<1','omegaconf==2.3.0','einops==0.7.0','trimesh','PyMCubes','pillow','imageio','rembg','onnxruntime']
    if kind=='transformers':packages.append('psutil')
    from auto_device import select
    choice=select(device='cpu' if kind in {'piper-tts','faster-whisper','moss-onnx-tts'} else device)
    if kind=='chatterbox':
        choice=select(version='2.6.0',device='cpu')
        choice={**choice,'torch':'2.6.0','device':'cpu','index':'https://download.pytorch.org/whl/cpu',
                'packages':['torch==2.6.0','torchaudio==2.6.0'],'reason':'Isolated CPU build for the upstream PyTorch pin.'}
    if kind=='moss-onnx-tts':choice={**choice,'torch':'2.7.0','packages':['torch==2.7.0','torchaudio==2.7.0'],'reason':'Publisher-pinned CPU PyTorch is used only for ONNX audio preprocessing.'}
    return {'adapter':kind,'python':str(py),'isolated_environment':str(py.parent.parent),'packages':packages,'torch_packages':choice['packages'] if kind in {'flow-tts','xtts','voxcpm1-tts','chatterbox','parler','qwen-tts','kokoro-tts','voxcpm2-tts','moss-onnx-tts','transformers','diffusers','transformers-tts','transformers-music','diffusers-audio',AUDIOLDM2_RUNTIME,'triposr','rife','bs-roformer'} else [],
      'device':choice['device'],'torch_index':choice['index'],'device_selection':choice,'repository_code':kind=='moss-onnx-tts','trust_remote_code':False,
      'approval_note':'Dependency installation executes third-party package code. Explicit approval is required.'}

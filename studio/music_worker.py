import sys,json
from pathlib import Path
root,description,duration,lyrics,output,reference,strength,*extra=sys.argv[1:]
settings=json.loads(extra[0]) if extra else {}
import os
from model_storage import managed_folder
app=Path(root)/'CreativeStudio'
os.environ['ACESTEP_CHECKPOINTS_DIR']=str(managed_folder(app,'ACE-Step-1.5-main/checkpoints'))
os.environ['HF_HOME']=str(managed_folder(app,'ACE-Step-1.5-main/models-cache'))
sys.path.insert(0,str(Path(root)/'ACE-Step-1.5-main'))
from acestep.handler import AceStepHandler
from acestep.llm_inference import LLMHandler
from acestep.inference import GenerationParams, GenerationConfig, generate_music
handler=AceStepHandler()
import torch
handler.initialize_service(project_root=str(Path(root)/'ACE-Step-1.5-main'),config_path='acestep-v15-turbo',device='cuda' if torch.cuda.is_available() else 'cpu')
params=GenerationParams(caption=description,lyrics=lyrics or '[Instrumental]',instrumental=not bool(lyrics.strip()),duration=float(duration),thinking=False,inference_steps=8)
seed=settings.get('seed')
if seed is not None:params.seed=int(seed)
if settings.get('bpm'):params.bpm=max(30,min(300,int(settings['bpm'])))
for key in ('keyscale','timesignature','vocal_language'):
    if settings.get(key):setattr(params,key,str(settings[key])[:80])
if settings.get('inference_steps'):params.inference_steps=max(1,min(50,int(settings['inference_steps'])))
if reference:
    params.reference_audio=reference
    params.audio_cover_strength=float(strength)
result=generate_music(handler,LLMHandler(),params,GenerationConfig(batch_size=1,audio_format='wav',use_random_seed=seed is None),save_dir=output)
if not result.success: raise RuntimeError(result.error)

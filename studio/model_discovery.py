"""Browse public downloadable model metadata without installing anything."""
from pathlib import PurePosixPath
import re
import requests

TASKS = {'Images':'text-to-image','3D models':'image-to-3d','Voice':'text-to-speech',
         'Music':'text-to-audio','LLMs':'text-generation'}
SUGGESTIONS = {
 'Images':['Qwen-Image','Z-Image','FLUX','SDXL','Stable Diffusion','PixArt','Lumina'],
 '3D models':['TRELLIS','Pixal3D','Hunyuan3D','TripoSG','TripoSR','stable-fast-3d','SPAR3D','UniRig'],
 'Voice':['Qwen3-TTS','Breeze','Chatterbox','F5-TTS','CosyVoice','IndexTTS','Kokoro','Orpheus'],
 'Music':['ACE-Step','musicgen','SongGeneration','stable-audio','YuE','HeartMuLa','DiffRhythm','SongBloom','InspireMusic','NotaGen'],
 'LLMs':['Qwen','Llama','Gemma','DeepSeek','Mistral','Phi','SmolLM','OLMo','GLM','gpt-oss'],
}

def valid_repo(repo):
    if not isinstance(repo,str) or not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',repo) or '..' in repo:
        raise ValueError('Invalid model repository')
    return repo

def search(category, query='', page=0, sort='downloads'):
    if category not in TASKS: raise ValueError('Choose a model category')
    page=max(0,min(20,int(page)))
    params={'sort':'lastModified' if sort=='newest' else 'downloads','direction':-1,'limit':min(500,(page+1)*24),'full':'true','gated':'false'}
    # Some 3D and music repositories are not task-tagged; search them by name.
    if category not in {'3D models','Music'} or not query.strip(): params['pipeline_tag']=TASKS[category]
    if query.strip(): params['search']=query.strip()[:120]
    response=requests.get('https://huggingface.co/api/models',params=params,timeout=30)
    response.raise_for_status()
    rows=[]
    for item in response.json():
        if item.get('private') or item.get('gated'): continue
        license_name=next((x.split(':',1)[1] for x in item.get('tags',[]) if x.startswith('license:')),'Review model license')
        rows.append({'repo':item['id'],'downloads':item.get('downloads',0),'license':license_name,
                     'task':item.get('pipeline_tag') or category,'likes':item.get('likes'),'created_at':item.get('createdAt'),'updated_at':item.get('lastModified')})
    return {'models':rows[page*24:(page+1)*24], 'more':len(rows)>(page+1)*24-1,
            'suggestions':SUGGESTIONS[category]}

def files(repo):
    repo=valid_repo(repo)
    r=requests.get('https://huggingface.co/api/models/'+repo,params={'blobs':'true'},timeout=45)
    r.raise_for_status();data=r.json()
    if data.get('private') or data.get('gated'): raise ValueError('This model requires access approval; choose a public ungated model.')
    result=[]
    for item in data.get('siblings',[]):
        name=item['rfilename']; path=PurePosixPath(name)
        if path.is_absolute() or '..' in path.parts or '\\' in name or ':' in name: continue
        if path.suffix.lower() not in {'.safetensors','.gguf','.bin','.pt','.pth','.ckpt','.onnx','.npz','.msgpack','.tflite','.json','.txt','.model','.tiktoken','.yaml','.yml'}: continue
        size=item.get('size') or item.get('lfs',{}).get('size',0)
        if size: result.append({'name':name,'size':size,'sha256':item.get('lfs',{}).get('sha256')})
    return sorted(result,key=lambda x:(x['size']<1_000_000,x['name']))

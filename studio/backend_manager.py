"""Compact backend inventory: exact registered dependencies, no inference claims."""
from pathlib import Path
import os, stat
from runtime_setup import COMPONENTS, PACK_ENGINES
from adapters import REGISTRY, runtime_kind, runtime_python, runtime_plan, adapter_for
from backend_setup import recipe, plan as upstream_plan

LABELS=dict(COMPONENTS)
LABELS.update({'llm':'Ollama','comfy':'ComfyUI','pixel':'PixelArtistry','manual':'Blender','music':'ACE-Step','breeze':'Qwen / Breeze legacy voice','editor':'FFmpeg / video tools','wangp':'WanGP / SUPRA-Tex','voice':'Legacy voice','trellis-v1':'TRELLIS v1','transcription':'Offline transcription'})
def descriptor(app, row):
    key=row.get('id',''); legacy=row.get('legacy_id')
    if row.get('pixel_id') or row.get('pixel_runtime'): return 'engine:pixel',LABELS['pixel']
    if key=='nemotron-labs-image-30b-a3b' or row.get('template') and legacy: return 'engine:comfy',LABELS['comfy']
    if legacy in PACK_ENGINES:
        kind=PACK_ENGINES[legacy]
        if kind=='voice':kind='breeze'
        return 'engine:'+kind,LABELS.get(kind,kind)
    if key=='direct3d-v3-1-1-native-512-int8-refine':return 'special:direct3d11','Direct3D-V3 1.1'
    if key=='hunyuan3d-paint-2-1':return 'special:paint','Hunyuan3D Paint 2.1'
    if key=='blender-rigify':return 'engine:manual','Blender'
    if row.get('refinement'): return 'engine:hi3d',LABELS['hi3d']
    if row.get('workflow_pack') or row.get('comfy_workflow_pack'): return 'engine:comfy',LABELS['comfy']
    adapter=row.get('adapter')
    if adapter and adapter not in ('specialized','legacy','pixel') and adapter in REGISTRY:
        if adapter=='zonos3-ggml':return 'native:zonos3-ggml',REGISTRY[adapter].backend
        kind=runtime_kind(row)
        if kind in {'transformers-tts','transformers-music','diffusers-audio'}:return 'native:transformers-tts','Shared audio / PyTorch'
        return 'native:'+kind,REGISTRY[adapter].backend if kind==adapter else 'AudioLDM 2 isolated PyTorch'
    r=recipe(app,row)
    if r:return 'upstream:'+key,row['name']+' native backend'
    return None

def inventory(app, root, models, components, detected=(), ollama=(), installed_tags=()):
    rows={}
    def add(key,name,**info):
        return rows.setdefault(key,dict(id=key,name=name,models=[],**info))
    for c in components:
        add('engine:'+c['kind'],LABELS.get(c['kind'],c['name']),installed=bool(c['installed']),action='engine',detail=c.get('contents',''),block=c.get('skip_reason'))
    for model in models:
        d=descriptor(app,model)
        if not d:continue
        key,name=d
        if key.startswith('native:'):
            kind=key.split(':',1)[1]; path=runtime_python(root,kind)
            if kind=='zonos3-ggml':
                from zonos_native import runtime
                try: path=runtime(app); ready=True
                except (OSError,ValueError,RuntimeError):ready=False
            else:ready=path.is_file()
            row=add(key,name,installed=ready,action='native',path=str(path),detail='Isolated runtime. Model weights are managed separately.')
        elif key.startswith('special:'):
            kind=key.split(':',1)[1]
            if kind=='direct3d11':
                from direct3d11_service import status
                ready=status(app)['ready']
            else:
                from paint_windows import status
                flags=status(app);ready=flags['connected'] and flags['ready']
            row=add(key,name,installed=ready,action=kind,detail='Requires the dedicated reviewed setup and compatible model files.')
        elif key.startswith('upstream:'):
            path=Path(root)/'ModelBackends'/model['id']; r=recipe(app,model)
            row=add(key,name,installed=(path/'backend-ready.json').is_file(),action='upstream',path=str(path),block=('Reference only; no automatic installer.' if model.get('reference_only') else r.get('compatibility_error')),detail='Pinned upstream backend; in-app inference may require a separate adapter.')
        else:row=add(key,name,installed=False,action='engine',detail='Shared runtime')
        row['models'].append(dict(id=model['id'],name=model['name'],installed=bool(model.get('installed')),status=model.get('status','')))
    llm=rows.get('engine:llm')
    if llm:
        known={m['name'].casefold() for m in llm['models']}
        tags={str(t).casefold() for t in installed_tags}
        for m in ollama:
            tag=m.get('tag','')
            if tag and tag.casefold() not in known:
                llm['models'].append(dict(id='ollama:'+tag,name=tag,installed=tag.casefold() in tags,status=m.get('state','Catalog')))
                known.add(tag.casefold())
        for tag in installed_tags:
            if tag.casefold() not in known:llm['models'].append(dict(id='ollama:'+tag,name=tag,installed=True,status='Installed'))
    # List other discovered backends without inventing ownership or dependencies.
    aliases={'ComfyUI':'comfy','ComfyUI Python':'comfy','Ollama':'llm','Blender':'manual','UniRig':'rigging','PixelBackends':'pixel','pixel-comfy':'pixel','ACE-Step-1.5-main':'music','breeze-tts-main':'breeze','video-editor':'editor','wangp':'wangp','postprocessing':'postprocessing','Hi3DBackend':'hi3d'}
    for item in detected:
        if item['kind']=='App adapter':continue
        name=item['name'];path=item['path']
        key='special:direct3d11' if name=='Direct3D-1.1-native' else 'native:transformers-tts' if name=='universal-audio' else 'engine:'+aliases[name] if name in aliases else 'native:'+name.removeprefix('universal-') if name.startswith('universal-') else None
        if key in rows:
            rows[key].setdefault('locations',[])
            if path not in rows[key]['locations']:rows[key]['locations'].append(path)
        else:
            add('detected:'+path,name,installed=True,action='detected',path=path,detail='Detected folder; no verified automated repair recipe.')
    for row in rows.values():
        row['models'].sort(key=lambda m:(not m['installed'],m['name'].casefold()))
    return sorted(rows.values(),key=lambda r:(not r['installed'],r['name'].casefold(),r['id']))

def inspect_folder(value):
    from custom_backends import safe_file
    raw=Path(value)
    if not raw.is_absolute() or str(raw).startswith(('\\\\','//')):raise ValueError('Choose a local backend folder.')
    base=raw.resolve(strict=True)
    flags=getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',0)
    if not base.is_dir() or raw!=base or any(p.is_symlink() or getattr(p.lstat(),'st_file_attributes',0)&flags for p in (base,*base.parents)):
        raise ValueError('Choose the original local folder, not a link.')
    signatures=[
        ('ollama','Ollama',11434,('ollama.exe','ollama')),
        ('comfyui','ComfyUI',8188,('main.py','ComfyUI/main.py')),
        ('openai','LM Studio',1234,('LM Studio.exe','lmstudio.exe')),
        ('openai','llama.cpp',8080,('llama-server.exe','llama-server','bin/llama-server.exe','build/bin/Release/llama-server.exe'))]
    found=[]
    for kind,name,port,files in signatures:
        if kind=='comfyui':
            hit=any(safe_file(base/f) and safe_file((base/f).parent/'comfy/model_management.py') for f in files)
        else:hit=any(safe_file(base/f) for f in files)
        if hit:found.append(dict(kind=kind,name=name,port=port,path=str(base)))
    if len(found)!=1:raise ValueError('Folder is unknown or contains multiple engines. Select the specific Ollama, ComfyUI, LM Studio, or llama.cpp folder.')
    return found[0]

def native_plan(app,root, catalog, key, hardware):
    group,ident=key.split(':',1)
    if group=='native':
        if ident=='zonos3-ggml':
            from zonos_native import plan
            return plan(app)
        valid={runtime_kind(row) for row in catalog.entries if descriptor(app,{**row,'adapter':adapter_for(row).id}) and descriptor(app,{**row,'adapter':adapter_for(row).id})[0]==key}
        if ident not in valid:raise ValueError('Unknown runtime.')
        p=runtime_plan(root,ident,hardware.get('default_device','cpu'))
        if not p['packages']:raise ValueError('No pinned dependency installer for this backend.')
        if not p['device_selection']['compatible']:raise ValueError(p['device_selection']['reason'])
        return p
    if group=='upstream':
        row=catalog.get(ident)
        if row.get('reference_only') or not row.get('source_verified'):raise ValueError('No supported installer for this reference.')
        return upstream_plan(app,root,row,hardware.get('default_device','cpu'))
    raise ValueError('Unknown backend.')


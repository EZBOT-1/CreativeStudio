"""Open CreativeStudio graph templates in the real local ComfyUI frontend."""
import json
from hashlib import sha256
from tempfile import NamedTemporaryFile
from pathlib import Path
from urllib.parse import quote

import requests


CHECKPOINTS={
    'sdxl':('Stable Diffusion XL','sdxl-base.safetensors',1024,20,6,'euler','normal'),
    'dream8':('DreamShaper 8 LCM','DreamShaper8_LCM.safetensors',512,6,1.5,'lcm','sgm_uniform'),
    'dreamxl':('DreamShaper XL Turbo','DreamShaperXL_Turbo_SFWdpmppSde_half_pruned.safetensors',1024,6,2,'dpmpp_sde','karras'),
    'sdxlturbo':('SDXL Turbo','sd_xl_turbo_1.0_fp16.safetensors',512,4,1,'euler_ancestral','normal'),
    'sdturbo':('SD Turbo','sd_turbo.safetensors',512,4,1,'euler_ancestral','normal'),
}


def choices(app, entries):
    assets=Path(app)/'assets'
    rows=[dict(id=row['id'],name=row['name'],category=row['category'],
               port=8190 if row.get('pixel_runtime') else 8188,file=assets/'workflows'/row['template'])
          for row in entries if row.get('template')]
    rows.extend(dict(id='pixel-graph:'+file.stem,name=file.stem,category='PixelArtistry',port=8190,file=file)
                for file in sorted((assets/'pixel-workflows').glob('*.json')))
    rows.extend(dict(id='direct3d:'+file.stem,name=file.stem.replace('PixelArtistry_Direct3D_', 'Direct3D V3 · ').replace('_',' '),
                     category='Direct3D V3',port=8188,file=file)
                for file in sorted((assets/'direct3d').glob('PixelArtistry*.json')))
    local=Path(app).parent/'ComfyUI_windows_portable/ComfyUI/user/default/workflows/Pixal3D-TRELLIS2.json'
    if local.is_file():
        rows.append(dict(id='native-3d',name='Pixal3D / TRELLIS.2',category='3D',port=8188,file=local))
    rows.extend(dict(id=ident,name=name,category='3D',port=8188,file=None)
                for ident,name in [('pixal','Pixal3D'),('trellis','TRELLIS.2')])
    rows.extend(dict(id=ident,name=spec[0],category='Images',port=8188,file=None)
                for ident,spec in CHECKPOINTS.items())
    rows.extend(dict(id=ident,name=name,category=category,port=port,file=None) for ident,name,category,port in [
        ('hy3d20','Hunyuan3D 2.0','3D',8188),
        ('hy3d21','Hunyuan3D 2.1','3D',8188),
        ('hy3dmv','Hunyuan3D Multiview','3D',8188),
        ('hy3dmvturbo','Hunyuan3D Multiview Turbo','3D',8188),
        ('pixal-gguf','Pixal3D GGUF','3D',8190),
        ('trellis-gguf','TRELLIS.2 GGUF','3D',8190),
        ('watertight','Watertight mesh repair','3D',8190),
    ])
    return [row for row in rows if row['file'] is None or row['file'].is_file()]


def graph_for(app, row, origin):
    if row['id'].startswith('direct3d:'):
        from direct3d_workflow import visual_graph
        return visual_graph(row['file'],app)
    if row['file'] is not None:
        return json.loads(row['file'].read_text(encoding='utf-8-sig'))
    if row['id'] in CHECKPOINTS:
        _,checkpoint,size,steps,cfg,sampler,scheduler=CHECKPOINTS[row['id']]
        return {
            '1':{'class_type':'CheckpointLoaderSimple','inputs':{'ckpt_name':checkpoint}},
            '2':{'class_type':'CLIPTextEncode','inputs':{'text':'','clip':['1',1]}},
            '3':{'class_type':'CLIPTextEncode','inputs':{'text':'','clip':['1',1]}},
            '4':{'class_type':'EmptyLatentImage','inputs':{'width':size,'height':size,'batch_size':1}},
            '5':{'class_type':'KSampler','inputs':{'seed':42,'steps':steps,'cfg':cfg,'sampler_name':sampler,'scheduler':scheduler,'denoise':1,'model':['1',0],'positive':['2',0],'negative':['3',0],'latent_image':['4',0]}},
            '6':{'class_type':'VAEDecode','inputs':{'samples':['5',0],'vae':['1',2]}},
            '7':{'class_type':'SaveImage','inputs':{'filename_prefix':'CreativeStudio','images':['6',0]}},
        }
    if row['id'] in {'pixal','trellis'}:
        from three_graph import build
        return build('reference.png',model=row['id'])
    if row['id'].startswith('hy3d'):
        from three_graph import build_hunyuan
        return build_hunyuan({'front':'reference.png'},row['id'])
    response=requests.get(origin+'/object_info',timeout=30)
    response.raise_for_status()
    from pixel_service import gguf_graph,print_graph
    return print_graph(response.json(),'reference.glb') if row['id']=='watertight' else gguf_graph(response.json(),{'front':'reference.png'},row['id'])


def workflow_path(app, ident):
    key=sha256(ident.encode('utf-8')).hexdigest()
    return Path(app)/'workflow-overrides'/(key+'.json')


def saved_workflow(app, ident):
    path=workflow_path(app,ident)
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding='utf-8'))


def save_workflow(app, entries, ident, visual, prompt):
    if ident not in {row['id'] for row in choices(app,entries)}:
        raise ValueError('Choose a Creative Studio workflow.')
    if not isinstance(visual,dict) or not isinstance(visual.get('nodes'),list) or not visual['nodes']:
        raise ValueError('The saved workflow needs ComfyUI nodes.')
    if not isinstance(prompt,dict) or not prompt or not all(
            isinstance(node,dict) and isinstance(node.get('class_type'),str)
            and isinstance(node.get('inputs'),dict) for node in prompt.values()):
        raise ValueError('ComfyUI did not produce a runnable workflow.')
    payload=json.dumps({'visual':visual,'prompt':prompt},allow_nan=False)
    if len(payload.encode('utf-8'))>5_000_000:
        raise ValueError('This workflow exceeds 5 MB.')
    path=workflow_path(app,ident)
    path.parent.mkdir(parents=True,exist_ok=True)
    with NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,delete=False) as file:
        file.write(payload)
    Path(file.name).replace(path)
    return 'Workflow saved for Creative Studio.'


def updated_graph(app, ident, default, prompt_nodes=(), *, builtin_only=False):
    # Named built-in Engine grants must use the reviewed graph. The existing
    # saved workflow remains intact and usable in its ordinary Studio route.
    if builtin_only is True:return default
    saved=saved_workflow(app,ident)
    if not saved:
        return default
    graph=saved['prompt']
    for key,node in default.items():
        input_key={'LoadImage':'image','LoadVideo':'video','LoadAudio':'audio',
                   'VHS_LoadVideo':'video','Load3D':'model_file'}.get(node['class_type'])
        field=input_key if input_key in node['inputs'] else 'text' if key in prompt_nodes else None
        if field:
            if key not in graph or graph[key]['class_type']!=node['class_type']:
                raise ValueError('The saved workflow must keep its Creative Studio input nodes.')
            graph[key]['inputs'][field]=node['inputs'][field]
    origin='http://127.0.0.1:'+('8190' if ident in {'pixal-gguf','trellis-gguf','watertight'} else '8188')
    response=requests.get(origin+'/object_info',timeout=20)
    response.raise_for_status()
    from template_graph import compile_workflow
    return compile_workflow(graph,response.json())


def open_workflow(app, entries, ident, ready_main, ready_pixel):
    workspace_ports={'workspace-comfy':8188,'workspace-pixel':8190}
    workspace_port=workspace_ports.get(ident)
    if workspace_port is not None:
        (ready_pixel if workspace_port==8190 else ready_main)()
        return {'origin':f'http://127.0.0.1:{workspace_port}'}
    row=next((row for row in choices(app,entries) if row['id']==ident),None) if ident else None
    if ident and row is None:raise ValueError('Choose a workflow from the list.')
    port=row['port'] if row else 8188
    (ready_pixel if port==8190 else ready_main)()
    origin=f'http://127.0.0.1:{port}'
    if row is None:return {'origin':origin}
    label=''.join(c if c.isalnum() or c in ' -_.' else '-' for c in row['name'])[:95]
    key='workflows/CreativeStudio/'+label+'.json'
    url=origin+'/api/userdata/'+quote(key,safe='')
    current=saved_workflow(app,ident)
    if current:
        return {'origin':origin,'graph':current['visual'],'filename':label+'.json',
                'path':'CreativeStudio/'+label+'.json','editable':True}
    response=requests.get(url,timeout=15)
    if response.status_code==404:
        graph=graph_for(app,row,origin)
        if isinstance(graph.get('nodes'),list):
            response=requests.post(url,params={'overwrite':'false'},json=graph,timeout=20)
            if response.status_code==409:
                response=requests.get(url,timeout=15)
                response.raise_for_status();graph=response.json()
            else:response.raise_for_status()
    else:
        response.raise_for_status();graph=response.json()
    if not isinstance(graph,dict):raise ValueError('The saved workflow is not a JSON graph.')
    if ident.startswith('direct3d:'):
        from direct3d_workflow import configure_visual_defaults
        configure_visual_defaults(app,row['file'].stem,graph)
    return {'origin':origin,'graph':graph,'filename':label+'.json','path':'CreativeStudio/'+label+'.json','editable':True}

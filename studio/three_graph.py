"""Convert the installed official ComfyUI workflow to an API graph."""
import json, os, secrets, requests
from pathlib import Path
from quality_presets import pick, scale_sampler

def build(image_name, print_mode=False, model='pixal',settings=None):
    root = Path(os.environ.get('CREATIVE_STUDIO_HOME', Path(__file__).resolve().parent.parent))
    base = root / 'ComfyUI_windows_portable' / 'ComfyUI'
    workflow = json.loads((base / 'user/default/workflows/Pixal3D-TRELLIS2.json').read_text(encoding='utf-8'))
    info = requests.get('http://127.0.0.1:8188/object_info', timeout=30).json()
    nodes = {n['id']: n for n in workflow['nodes']}
    links = {x[0]: x for x in workflow['links']}
    graph = {}
    def visit(node_id):
        key = str(node_id)
        if key in graph:
            return
        n = nodes[node_id]
        kind = n['type']
        if kind not in info:
            raise RuntimeError(f'Missing node: {kind}')
        spec = info[kind]['input']
        allowed = set(spec.get('required', {})) | set(spec.get('optional', {}))
        inputs = {k:v for k,v in n.get('widgets_values_named', {}).items() if k in allowed or ('.' in k and k.split('.',1)[0] in allowed)}
        if node_id == 316 and kind == 'PrimitiveBoolean':
            inputs['value'] = model == 'trellis'
        if kind == 'LoadImage':
            inputs['image'] = image_name
        if kind == 'Trellis2UpsampleStage':
            inputs['target_resolution'] = 1024
        if kind == 'RemeshMesh':
            inputs['resolution'] = 384
            if print_mode:
                inputs.update({'sign_mode':'solid','sign_mode.fill':20,'sign_mode.qef':False})
        preset=(settings or {}).get('_preset','Balanced')
        # The native material sampler was getting the geometry speed multiplier.
        if not (model=='trellis' and kind=='KSampler' and node_id==12):
            scale_sampler(kind,inputs,info,preset)
        if kind=='RemeshMesh':
            inputs['resolution']=pick(preset,256,384,512)
        for name in list(inputs):
            override=(settings or {}).get(str(node_id)+'.'+name)
            if override is None:continue
            if kind not in {'KSampler','Trellis2SparseStructureStage','Trellis2ShapeStage','Trellis2TextureStage','Trellis2UpsampleStage','RemeshMesh'}:continue
            default=inputs[name]
            if isinstance(default,bool) and isinstance(override,bool):inputs[name]=override
            elif isinstance(default,(int,float)) and isinstance(override,(int,float)) and not isinstance(override,bool):
                metadata=(spec.get('required',{}).get(name) or spec.get('optional',{}).get(name) or [None,{}])
                constraints=metadata[1] if len(metadata)>1 and isinstance(metadata[1],dict) else {}
                value=int(override) if isinstance(default,int) else float(override)
                if value<constraints.get('min',float('-inf')) or value>constraints.get('max',float('inf')):raise ValueError('3D setting outside allowed range: '+name)
                inputs[name]=value
        for item in n.get('inputs', []):
            if item.get('link') is not None and item['name'] in allowed:
                edge = links[item['link']]
                inputs[item['name']] = [str(edge[1]), edge[2]]
                visit(edge[1])
        graph[key] = {'class_type':kind, 'inputs':inputs}
    for node in nodes.values():
        if node['type'] == 'Save3DAdvanced':
            visit(node['id'])
    if model in {'trellis','pixal'} and '316' in graph:
        from direct3d_workflow import resolve_static_switches, select_outputs
        outputs=[k for k,n in graph.items() if n['class_type']=='Save3DAdvanced']
        graph=select_outputs(resolve_static_switches(graph),outputs)
    return graph

def build_hunyuan(images,model='hy3d20',settings=None):
    settings=settings or {};multi=model in {'hy3dmv','hy3dmvturbo'}
    checkpoint={'hy3d20':'hunyuan3d-dit-v2_fp16.safetensors','hy3d21':'hunyuan_3d_v2.1.safetensors','hy3dmv':'hunyuan3d-dit-v2-mv_fp16.safetensors','hy3dmvturbo':'hunyuan3d-dit-v2-mv-turbo_fp16.safetensors'}[model]
    graph={'1':{'class_type':'ImageOnlyCheckpointLoader','inputs':{'ckpt_name':checkpoint}},'10':{'class_type':'EmptyLatentHunyuan3Dv2','inputs':{'resolution':4096 if model=='hy3d21' else 3072,'batch_size':1}},'11':{'class_type':'ModelSamplingAuraFlow','inputs':{'model':['1',0],'shift':1}},'12':{'class_type':'KSampler','inputs':{'model':['11',0],'positive':['9',0],'negative':['9',1],'latent_image':['10',0],'seed':42,'steps':int(settings.get('steps',5 if model=='hy3dmvturbo' else 20)),'cfg':4 if model=='hy3dmvturbo' else 7.5,'sampler_name':'euler','scheduler':'normal','denoise':1}},'13':{'class_type':'VAEDecodeHunyuan3D','inputs':{'samples':['12',0],'vae':['1',2],'num_chunks':8000,'octree_resolution':int(settings.get('octree_resolution',256))}},'14':{'class_type':'VoxelToMesh','inputs':{'voxel':['13',0],'algorithm':'surface net','threshold':.6}},'15':{'class_type':'SaveGLB','inputs':{'mesh':['14',0],'filename_prefix':'creative-studio/shape'}}}
    conditioning={};counter=2
    for view,image in images.items():
        if view not in {'front','back','left','right'}:raise ValueError('Unknown image view')
        if not multi and view!='front':continue
        load=str(counter);encode=str(counter+1);counter+=2
        graph[load]={'class_type':'LoadImage','inputs':{'image':image}};graph[encode]={'class_type':'CLIPVisionEncode','inputs':{'clip_vision':['1',1],'image':[load,0],'crop':'none'}};conditioning[view]=[encode,0]
    if 'front' not in conditioning:raise ValueError('Add a front image first')
    # IDs 2..9 would overlap the conditioning node with four views; reserve it.
    graph['30']={'class_type':'Hunyuan3Dv2ConditioningMultiView' if multi else 'Hunyuan3Dv2Conditioning','inputs':conditioning if multi else {'clip_vision_output':conditioning['front']}}
    graph['12']['inputs'].update(positive=['30',0],negative=['30',1])
    if model=='hy3d21':
        # Follow ComfyUI's Hunyuan3D 2.1 reference workflow.
        graph['11']['inputs']['sampling']='flow'
        seed=settings.get('seed')
        graph['12']['inputs'].update(steps=int(settings.get('steps') or 30),cfg=5,
                                     seed=secrets.randbits(32) if seed in (None,'') else int(seed))
        graph['3']['inputs']['crop']='center'
    if model=='hy3dmvturbo':
        graph['31']={'class_type':'FluxGuidance','inputs':{'conditioning':['30',0],'guidance':3.5}}
        graph['12']['inputs']['positive']=['31',0]
    preset=settings.get('preset')
    if not settings.get('steps'):
        default_steps=graph['12']['inputs']['steps']
        graph['12']['inputs']['steps']=pick(preset, max(4,round(default_steps*.65)),default_steps,
                                          default_steps if model=='hy3dmvturbo' else min(50,round(default_steps*1.5)))
    if not settings.get('octree_resolution'):
        graph['13']['inputs']['octree_resolution']=pick(preset,192,256,384)
    if settings.get('mesh_sampling_steps'):
        graph['12']['inputs']['steps']=max(1,min(50,int(settings['mesh_sampling_steps'])))
    return graph

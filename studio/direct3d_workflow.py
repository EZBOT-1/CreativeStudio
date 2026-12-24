"""Run the bundled Direct3D V3 clay, mesh refinement, and texturing workflows."""
import json
from contextlib import suppress
from pathlib import Path
import shutil
import uuid

import requests
import direct3d_runtime as runtime

from comfy_progress import Progress, comfy_failure, prompt_history
from generation_records import link_mesh_variant
from job_control import run
from mesh_output import record
from template_graph import Compiler, compile_workflow
from workflow_editor import saved_workflow


MODEL = 'direct3d-v3'
PACK = 'pixelartistry-direct3d-v3'
ORIGIN = 'http://127.0.0.1:8188'
CLAY = 'PixelArtistry_Direct3D_07_Clay_Image'
STANDARD = 'PixelArtistry_Direct3D_01_Default'
EXISTING = 'PixelArtistry_Direct3D_06_Your_Mesh'
DINO = 'https://huggingface.co/facebook/dinov3-vith16plus-pretrain-lvd1689m'
INSTALLER = 'https://raw.githubusercontent.com/pixelartistry/PixelArtistry-Direct3D-V3/9cae18010b6b93785871575ea63e526d9921c384/Install-Direct3D-V3-UltraTex.bat'
INSTALLER_SHA = '0c7f18d14bb50b8a2b11d4bbb091c606f910ab53726772b5f915fbda10e09eb2'
PIXEL_BASES = {'trellis-gguf', 'pixal-gguf'}
BASES = {'vecshape', 'trellis', 'pixal'} | PIXEL_BASES
FINISHES = {'ultratex', 'supratex', 'none'}


def _nodes(app):
    return Path(app).parent/'ComfyUI_windows_portable/ComfyUI/custom_nodes'


def _checkpoints(app):
    return _nodes(app)/'ComfyUI-Direct3D-V3/models/Direct3D-V3'


def runtime_ready(app):
    runtime=_nodes(app)/'ComfyUI-Direct3D-V3'
    models=_checkpoints(app)
    return all(path.is_file() for path in (runtime/'.runtime/Scripts/python.exe',models/'model_index.json',
               models/'image_encoder/model.safetensors',models/'shape_transformers_1536/model.safetensors'))


def installed_options(app):
    from model_storage import managed_folder

    relative='ComfyUI_windows_portable/ComfyUI/models'
    portable=Path(app).parent/relative
    roots={portable,managed_folder(Path(app),relative)}
    def has(file):
        for root in roots:
            with suppress(OSError):
                if (root/file).is_file():
                    return True
        return False

    vecshape=has('VecShape_int8/dit/model.safetensors')
    trellis=has('diffusion_models/trellis_2_int8_convrot.safetensors')
    pixal=has('diffusion_models/pixal3d_int8_convrot.safetensors')
    clay=all(has(file) for file in ('diffusion_models/qwen_image_2.1_int8_convrot.safetensors',
          'text_encoders/qwen3vl_8b_int8_convrot.safetensors','vae/qwen_image_2.1_vae_bf16.safetensors'))
    choices=[name for name,ready in (('trellis',trellis),('pixal',pixal)) if ready]
    if (Path(app)/'assets/pixel-models.json').is_file() and (Path(app).parent/'PixelBackends/runtime-ready.json').is_file():
        from pixel_service import Pixel
        choices.extend(row['id'] for row in Pixel(app,None,None,None,None).models()
                       if row['id'] in PIXEL_BASES and row['installed'] and row['runtime_ready'])
    if vecshape:choices.append('vecshape')
    return {'coarse':choices,
            'clay':clay}


def connected_coarse(choices, requested=None):
    if requested in choices:return requested
    if requested in {'trellis','trellis-gguf','pixal','pixal-gguf'}:
        family=requested.split('-')[0]
        return next((key for key in choices if key.split('-')[0]==family),requested)
    return requested or next(iter(choices),'vecshape')


def _apply_local_stage_default(app,api):
    models=_checkpoints(app)
    if not (models/'shape_transformers_1536/model.safetensors').is_file():
        return
    if all((models/f'shape_transformers_{size}/model.safetensors').is_file() for size in (512,1024)):
        return
    for node in api.values():
        if node['class_type'].startswith('Direct3DRefine') and node['inputs'].get('resolution')==1536:
            node['inputs']['stage_mode']='single_stage'


def installation_plan(app):
    from accounts import headers

    auth=headers(app)
    if not auth:
        return {'access_required':True,'needs_token':True,'model_name':'Direct3D V3','model_url':DINO}
    response=requests.get(DINO.replace('huggingface.co/','huggingface.co/api/models/')+'/auth-check',
                          headers=auth,allow_redirects=False,timeout=15)
    if response.status_code in (401,403):
        from accounts import access_denied
        return access_denied(auth,DINO,'Direct3D V3')
    response.raise_for_status()
    return {'access_required':False}


def install(app,state,event,stop_idle,include_clay=False):
    from accounts import token
    from runtime_setup import Setup
    from workflow_packs import import_workflows
    import os

    app=Path(app)
    engine=app.parent/'ComfyUI_windows_portable'
    setup=Setup(app,state,event,approved=True)
    if not (engine/'ComfyUI/main.py').is_file() or not (engine/'python_embeded/python.exe').is_file():
        state['message']='Setting up the shared ComfyUI engine'
        setup.comfy()
        if not (engine/'python_embeded/python.exe').is_file():
            raise ValueError('The publisher’s Windows installer requires ComfyUI NVIDIA Portable. This computer’s shared setup selected a different runtime.')
    try:
        reply=requests.get(ORIGIN+'/system_stats',timeout=2)
    except requests.RequestException:
        reply=None
    if reply is not None and reply.ok:
        stop_idle()
    clay_pending=include_clay and not installed_options(app)['clay']
    required=(0 if runtime_ready(app) and 'vecshape' in installed_options(app)['coarse'] else 51)+(18 if clay_pending else 0)
    if shutil.disk_usage(engine).free<required*1_000_000_000:
        raise ValueError(f'Free at least {required} GB to complete this Direct3D setup.')
    if installation_plan(app)['access_required']:
        raise ValueError('Request access to DINOv3 with your saved Hugging Face account, then retry.')
    state['message']='Preparing Python 3.12 for the Direct3D worker'
    py=setup.ensure_python_venv(app.parent/'Runtimes/direct3d-bootstrap','3.12')
    installer=Path(setup.download(INSTALLER,'Install-Direct3D-V3-UltraTex.bat',INSTALLER_SHA))
    # The published installer locates ComfyUI relative to its own file.
    launch=engine/'Add-Ons/CreativeStudio-Direct3D'
    launch.mkdir(parents=True,exist_ok=True)
    staged=launch/'Install-Direct3D-V3-UltraTex.bat'
    shutil.copy2(installer,staged)
    bundled=launch/'workflows'
    bundled.mkdir(exist_ok=True)
    for source in (app/'assets/direct3d').glob('PixelArtistry*.json'):
        shutil.copy2(source,bundled/source.name)
    credential=token(app)
    env={**os.environ,'PATH':str(Path(py).parent)+os.pathsep+os.environ.get('PATH',''),'HF_TOKEN':credential}
    state['message']='Installing the publisher’s Direct3D, VecShape and UltraTex nodes and weights'
    result=run([staged,'NoPause'],event,cwd=engine,timeout=14400,env=env)
    log=(result.stdout+'\n'+result.stderr).replace(credential,'[redacted]')
    (launch/'installation.log').write_text(log,encoding='utf-8')
    if result.returncode or not runtime_ready(app):
        raise RuntimeError('Direct3D setup did not finish. '+log[-1200:])
    import_workflows(app,PACK)
    if clay_pending:
        install_clay(app,state,event)
    from shared_weights import connect_background
    connect_background(app)
    state['message']='Direct3D setup finished. Choose Direct3D V3 in 3D Studio.'


def install_clay(app,state,event):
    from accounts import headers
    from app_settings import load
    from model_downloads import download
    from model_storage import managed_folder

    entry=next(row for row in json.loads((app/'assets/comfy-catalog.json').read_text(encoding='utf-8-sig'))
               if row['id']=='pixel-image-qwen21')
    models=managed_folder(app,'ComfyUI_windows_portable/ComfyUI/models')
    files=[{**file,'destination':str(models/file['directory']/file['destination_name'])}
           for file in entry['template_files']]
    state.update(message='Downloading Qwen-Image 2.1 for clay references',percent=None)
    download(files,state,event,headers(app),workers=load(app)['download_workers'],app=app)


def visual_graph(source,app=None):
    graph=json.loads(Path(source).read_text(encoding='utf-8-sig'))
    for node in graph.get('nodes',[]):
        if node['type']=='VRAM_Debug' and node.get('inputs',[{}])[0].get('type')=='*':
            node['type']='CreativeStudioReleaseMeshMemory'
            node['inputs']= [port for port in node['inputs'] if port['name'] not in {'image_pass','model_pass'}]
            node['inputs'][0]['type']='MESH'
            node['outputs']=node['outputs'][:1]
            node['outputs'][0]['type']='MESH'
    if app is not None:
        configure_visual_defaults(app,Path(source).stem,graph)
    return graph


def configure_visual_defaults(app,name,graph):
    if name not in (STANDARD,EXISTING):
        return
    nodes={node['id']:node for node in graph.get('nodes',[])}
    if name==STANDARD:
        coarse=next(iter(installed_options(app)['coarse']),None)
        if coarse:
            for ident,value in ((434,coarse=='vecshape'),(316,coarse=='trellis')):
                node=nodes.get(ident,{})
                if node.get('type')=='PrimitiveBoolean' and node.get('widgets_values'):
                    node['widgets_values'][0]=value
    for node in nodes.values():
        widgets=node.get('widgets_values')
        if node['type']=='Direct3DRefineConnectedClean' and isinstance(widgets,list) and len(widgets)>13:
            if widgets[0]==1536 and widgets[13]=='cascade':
                params={'resolution':1536,'stage_mode':'cascade'}
                _apply_local_stage_default(app,{'1':{'class_type':node['type'],'inputs':params}})
                widgets[13]=params['stage_mode']


def graph(app,name,schema):
    saved=saved_workflow(app,'direct3d:'+name)
    visual=Path(app)/'assets/direct3d'/(name+'.json')
    source=saved['prompt'] if saved else visual_graph(visual)
    return compile_workflow(source,schema)


def bind(graph,key,kind,**inputs):
    item=graph.get(str(key))
    if not item or item['class_type']!=kind:
        raise ValueError('The saved Direct3D workflow is missing a required '+kind+' node.')
    item['inputs'].update(inputs)


def select_outputs(graph,output_nodes):
    remaining=list(output_nodes)
    keep=set(remaining)
    while remaining:
        for value in graph[remaining.pop()]['inputs'].values():
            if (isinstance(value,list) and len(value)==2 and isinstance(value[0],str)
                    and value[0] in graph and value[0] not in keep):
                keep.add(value[0])
                remaining.append(value[0])
    return {key:value for key,value in graph.items() if key in keep}


def resolve_static_switches(graph):
    # ComfyUI validates both lazy switch inputs before execution. Prune the
    # unused input when the branch is already known from the app settings.
    choices={}
    for key,node in graph.items():
        if node['class_type']!='ComfySwitchNode':
            continue
        inputs=node['inputs']
        value=inputs.get('switch')
        if isinstance(value,list) and len(value)==2 and isinstance(value[0],str) and value[1]==0:
            selector=graph.get(value[0],{})
            if selector.get('class_type')=='PrimitiveBoolean':
                value=selector['inputs'].get('value')
        if type(value) is bool:
            selected=inputs.get('on_true' if value else 'on_false')
            if isinstance(selected,list) and len(selected)==2 and isinstance(selected[0],str) and selected[0] in graph:
                choices[key]=selected

    def resolve(value):
        seen=set()
        while isinstance(value,list) and len(value)==2 and isinstance(value[0],str) and value[1]==0 and value[0] in choices:
            if value[0] in seen:
                raise ValueError('The workflow contains a loop between model switches.')
            seen.add(value[0])
            value=choices[value[0]]
        return value

    return {key:{**node,'inputs':{name:resolve(value) for name,value in node['inputs'].items()}}
            for key,node in graph.items()}


def coarse_and_refine(app,schema,photo,clay,coarse,finish,settings=None,color_photo=None,coarse_file=None):
    saved=saved_workflow(app,'direct3d:'+STANDARD)
    if saved:
        api=saved['prompt']
    else:
        visual=visual_graph(Path(app)/'assets/direct3d'/(STANDARD+'.json'))
        compiler=Compiler(visual,schema)
        context=compiler.context(visual)
        outputs=['442']
        if coarse_file:
            # Cut the native branch before walking the visual graph, so a GGUF
            # install doesn't have to provide the unused native loader nodes.
            mesh_input=next(p for p in context['nodes']['407']['inputs'] if p['name']=='coarse_mesh')
            edge=mesh_input['link']
            context['nodes']['900001']={'id':900001,'type':'Direct3DMeshPathClean',
                'widgets_values_named':{'absolute_or_input_relative_path':coarse_file}}
            context['links'][edge]=('900001',0,'407',0)
        else:outputs.append('402')
        if finish=='ultratex':outputs.append('454')
        for key in outputs:
            compiler.node(context,context['nodes'][key])
        api=compiler.graph
        _apply_local_stage_default(app,api)
        refinement=api['407']['inputs']
        for option,field,minimum,maximum in [('direct3d_refine_steps','steps',8,32),('direct3d_max_tokens','max_tokens',75000,150000)]:
            value=(settings or {}).get(option)
            if type(value) is int and minimum<=value<=maximum:
                refinement[field]=value
    if not coarse_file or '122' in api:
        bind(api,122,'LoadImage',image=photo)
    bind(api,439,'LoadImage',image=clay)
    if finish=='ultratex':
        # Isolate the paint branch even if a saved graph fed its clay image to UltraTex.
        paint_nodes=[node for node in api.values() if node['class_type'].startswith('UTXPrepareTexture')]
        if paint_nodes:
            key=str(max(int(i) for i in api if i.isdecimal())+1)
            api[key]={'class_type':'LoadImage','inputs':{'image':color_photo or photo}}
            for node in paint_nodes:
                node['inputs']['reference']=[key,0]
                mask=node['inputs'].get('mask')
                if mask in (['439',1],['122',1]):
                    node['inputs']['mask']=[key,1]
                elif mask==['248',0] and api.get('248',{}).get('class_type')=='ComfySwitchNode':
                    # Mirror both mask sources against the same photo. Leave the
                    # geometry branch and the user's saved document untouched.
                    from copy import deepcopy
                    remap={'122':key,'192':str(int(key)+1),'248':str(int(key)+2)}
                    for old in ('192','248'):
                        clone=deepcopy(api[old])
                        for edge in clone['inputs'].values():
                            if isinstance(edge,list) and len(edge)==2 and isinstance(edge[0],str):
                                edge[0]=remap.get(edge[0],edge[0])
                        api[remap[old]]=clone
                    node['inputs']['mask']=[remap['248'],0]
    if not coarse_file:
        bind(api,434,'PrimitiveBoolean',value=coarse=='vecshape')
        bind(api,316,'PrimitiveBoolean',value=coarse=='trellis')
    if not api.get('442') or 'SaveGLB' not in schema:
        raise ValueError('The refined-mesh loader or SaveGLB node is missing.')
    key=str(max(int(key) for key in api if key.isdecimal())+1000)
    api[key]={'class_type':'SaveGLB','inputs':{'mesh':['442',0],'filename_prefix':'creative-studio/direct3d-refined'}}
    outputs=['402',key]
    if coarse_file:
        if api.get('407',{}).get('class_type')!='Direct3DRefineConnectedClean':
            raise ValueError('The saved Direct3D workflow needs its original connected refinement node to load an external mesh.')
        # The native INT8 node cannot read GGUF. Use its own backend to make a
        # GLB and feed the publisher's file-based equivalent of the refine node.
        path_key=str(int(key)+1)
        api[path_key]={'class_type':'Direct3DMeshPathClean','inputs':{'absolute_or_input_relative_path':coarse_file}}
        refinement=api['407']
        refinement['class_type']='Direct3DRefineFileClean'
        refinement['inputs'].pop('coarse_mesh',None)
        refinement['inputs']['coarse_mesh_path']=[path_key,0]
        outputs=[key]
    if finish=='ultratex':
        outputs.append('454')
    return compile_workflow(select_outputs(resolve_static_switches(api),outputs),schema),key


def _run_stage(app,api,state,event,title,index):
    state.update(generation_stage=title,message=title,stage_percent=None,current_unit=index)
    progress=Progress(state,port=int(ORIGIN.rsplit(":",1)[1]))
    try:
        progress.set_graph(api)
        response=requests.post(ORIGIN+'/prompt',json={'prompt':api,'client_id':progress.client},timeout=60)
        if not response.ok:
            raise RuntimeError('ComfyUI rejected '+title+': '+response.text[:900])
        job=response.json()['prompt_id']
        state['prompt_id']=job
        try:
            history=prompt_history(ORIGIN,job,state,event,timeout=7200)
        except RuntimeError as error:
            if 'local engine stopped responding' not in str(error).lower():
                raise
            raise RuntimeError(f'Direct3D V3 stopped during {title}. Restart the ComfyUI engine and retry. '
                               'See logs/engine-8188.log for the last operation.') from error
        if history.get('status',{}).get('status_str')=='error':
            raise RuntimeError(comfy_failure(history))
        return history['outputs']
    finally:
        progress.close()


def _refine_stage(app,api,state,event,title,index):
    # Only retry the file-based stage, and only on a Windows torch startup error.
    for attempt in range(2):
        runtime.release(ORIGIN,state,event,worker=True)
        try:
            return _run_stage(app,api,state,event,title,index)
        except RuntimeError as error:
            if attempt or not str(error).startswith('Direct3D worker could not load PyTorch'):
                raise
            title='Retrying Direct3D from the saved mesh'


def pixel_coarse(app,photo,coarse,settings,state,event):
    from pixel_service import Pixel,gguf_graph
    from quality_presets import pick
    from job_control import stop_process
    from workflow_editor import updated_graph
    service=Pixel(app,None,None,None,None)
    service.state,service.event=state,event
    state.update(generation_stage='Creating the coarse mesh',message='Using installed '+coarse,port=8190)
    try:
        service.ready()
        schema=requests.get('http://127.0.0.1:8190/object_info',timeout=30)
        schema.raise_for_status()
        mode=settings.get('preset','Balanced')
        graph=gguf_graph(schema.json(),{'front':photo},coarse,steps=pick(mode,6,16,28),
                         resolution='512',generate_texture=False,preset=mode)
        return service.execute(updated_graph(app,coarse,graph),8190,0)
    finally:
        if service.process:
            stop_process(service.process)
        state.update(port=8188,prompt_id=None)


def fallback_ultratex_options(app,settings):
    from mesh_texturing import require_setup, saved_model_settings

    bases=(app.parent/'ComfyUI_windows_portable/python_embeded',app.parent/'Runtimes/comfy')
    active=next((base for base in bases if (base/'python.exe').is_file() or (base/'Scripts/python.exe').is_file()),None)
    if active is None or (active/'Lib/site-packages/triton/__init__.py').is_file():
        return None
    options={**saved_model_settings(app,True),**settings,'use_hi3d':False,'use_ultratex':True,'use_supratex':False}
    try:
        require_setup(app,options)
    except ValueError as error:
        raise ValueError('The shared ComfyUI has no Triton for UltraTex. Install UltraTex from Manage Models to use its separate runtime, or choose SUPRA-Tex or Geometry only.') from error
    return options


def generate(app,source,title,settings,state,event,namer,ready,*,color_source=None,starting_mesh=None):
    app,source=Path(app),Path(source)
    color_source=Path(color_source or source)
    available=installed_options(app)
    coarse=connected_coarse(available['coarse'],settings.get('direct3d_coarse'))
    finish=settings.get('direct3d_texture','ultratex')
    use_clay=settings.get('direct3d_clay',available['clay']) is True
    if (starting_mesh is None and coarse not in BASES) or finish not in FINISHES:
        raise ValueError('Choose a supported coarse mesh model and texture engine.')
    if not runtime_ready(app):
        raise ValueError('Install Direct3D V3 in Manage Models before generating.')
    fallback=fallback_ultratex_options(app,settings) if finish=='ultratex' else None
    if fallback is not None:
        state['pipeline_units']=3 if use_clay else 2
    base=app.parent/'ComfyUI_windows_portable/ComfyUI'
    input_dir=base/'input'
    input_dir.mkdir(parents=True,exist_ok=True)
    photo='studio-direct3d-'+uuid.uuid4().hex+source.suffix
    shutil.copy2(source,input_dir/photo)
    color_photo=photo
    if finish=='ultratex' and fallback is None and color_source!=source:
        color_photo='studio-color-'+uuid.uuid4().hex+color_source.suffix
        shutil.copy2(color_source,input_dir/color_photo)
    clay=photo
    index=0
    coarse_file=None
    if starting_mesh is not None:
        original=Path(starting_mesh).resolve(strict=True)
        coarse_file=str(original)
    elif coarse not in available['coarse']:
        raise ValueError('Choose an installed coarse mesh model in Direct3D settings.')
    if not coarse_file and coarse in PIXEL_BASES:
        state['pipeline_units']=state.get('pipeline_units',1)+1
        output=pixel_coarse(app,photo,coarse,settings,state,event)
        original=record(namer(output,title+' coarse','models'),'Direct3D V3',app=app,reference=color_source)
        state.update(result=str(original),preview_model=str(original))
        coarse_file='studio-pixel-coarse-'+uuid.uuid4().hex+'.glb'
        shutil.copy2(original,input_dir/coarse_file)
        index+=1
    ready()
    response=requests.get(ORIGIN+'/object_info',timeout=20)
    response.raise_for_status()
    schema=response.json()
    if use_clay:
        if not available['clay'] and not saved_workflow(app,'direct3d:'+CLAY):
            raise ValueError('Install the Qwen-Image 2.1 clay model or turn off Make a gray clay reference.')
        api=graph(app,CLAY,schema)
        bind(api,10,'LoadImage',image=photo)
        try:
            output=_run_stage(app,api,state,event,'Preparing the gray clay reference',index)
        except RuntimeError as error:
            if event.is_set() or 'Direct3D V3 stopped during' not in str(error):raise
            state.update(message='Restarting the clay engine once. Your image is saved.',prompt_id=None)
            ready()
            output=_run_stage(app,api,state,event,'Retrying the gray clay reference',index)
        row=next((item for node in output.values() for item in node.get('images',[]) if item.get('type')=='output'),None)
        if not row:
            raise RuntimeError('The clay workflow returned no image.')
        root=(base/'output').resolve()
        path=(root/row.get('subfolder','')/row['filename']).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise RuntimeError('The clay workflow did not save a valid image.')
        namer(path,title+' clay reference','images')
        clay='studio-clay-'+uuid.uuid4().hex+path.suffix
        shutil.copy2(path,input_dir/clay)
        runtime.release(ORIGIN,state,event)
        index+=1
    graph_finish='none' if fallback is not None else finish
    api,refined_key=coarse_and_refine(app,schema,photo,clay,coarse,graph_finish,settings,color_photo,coarse_file)
    from workspace_assets import find_model
    def mesh(key,label):
        output=find_model(outputs.get(key,{}),base/'output')
        if not output:
            raise RuntimeError('Direct3D did not save the '+label+' mesh.')
        return record(namer(output,title+' '+label,'models'),'Direct3D V3',app=app,reference=color_source)
    if not coarse_file and runtime.can_split(api,schema):
        state['pipeline_units']=state.get('pipeline_units',1)+1
        outputs=runtime.run_coarse(app,ORIGIN,schema,select_outputs(api,['402']),state,event,
                                   lambda graph,label:_run_stage(app,graph,state,event,label,index))
        original=mesh('402','coarse')
        state.update(result=str(original),preview_model=str(original))
        coarse_file=str(original)
        index+=1
        targets=[refined_key]+(['454'] if graph_finish=='ultratex' else [])
        api=runtime.from_checkpoint(api,original,targets)
    title_stage='Refining the saved mesh' if coarse_file else 'Building and refining the mesh'
    if graph_finish=='ultratex':
        title_stage+=' with UltraTex'
    runner=_refine_stage if coarse_file else _run_stage
    outputs=runner(app,api,state,event,title_stage,index)
    if not coarse_file:original=mesh('402','coarse')
    refined=link_mesh_variant(app,mesh(refined_key,'refined'),original)
    state.update(result=str(refined),preview_model=str(refined))
    if fallback is not None:
        from mesh_texturing import apply
        state['current_unit']=index+1
        result=apply(app,refined,color_source,fallback,state,event)
        return record(result,'Direct3D V3',app=app,reference=color_source)
    if finish=='ultratex':
        from texture_validation import validate
        painted=mesh('454','UltraTex')
        logs=app/'logs/texture-diagnostics'
        logs.mkdir(parents=True,exist_ok=True)
        validate(painted,logs/('direct3d-'+uuid.uuid4().hex+'.json'),engine='UltraTex',stage='Direct3D GLB export')
        return link_mesh_variant(app,painted,refined)
    if finish=='supratex':
        from supratex_windows import texture
        state['current_unit']=index+1
        result=texture(app,refined,color_source,settings,state,event)
        record(result,'Direct3D V3',app=app,reference=color_source)
        return link_mesh_variant(app,result,refined)
    return refined


def refine_existing(app,mesh,image,settings,state,event,namer,ready):
    app,mesh,image=Path(app),Path(mesh),Path(image)
    if not runtime_ready(app):
        raise ValueError('Install Direct3D V3 in Manage Models before refining.')
    ready()
    response=requests.get(ORIGIN+'/object_info',timeout=20)
    response.raise_for_status()
    schema=response.json()
    base=app.parent/'ComfyUI_windows_portable/ComfyUI'
    inputs=base/'input'
    inputs.mkdir(exist_ok=True)
    photo='studio-direct3d-'+uuid.uuid4().hex+image.suffix
    coarse='studio-direct3d-'+uuid.uuid4().hex+mesh.suffix
    shutil.copy2(mesh,inputs/coarse)
    shutil.copy2(image,inputs/photo)
    api=graph(app,EXISTING,schema)
    if not saved_workflow(app,'direct3d:'+EXISTING):
        _apply_local_stage_default(app,api)
    bind(api,1,'LoadImage',image=photo)
    bind(api,4,'Direct3DMeshPathClean',absolute_or_input_relative_path=coarse)
    outputs=_refine_stage(app,api,state,event,'Refining the loaded model with Direct3D V3',0)
    from workspace_assets import find_model
    output=find_model(outputs,base/'output')
    if not output:
        raise RuntimeError('The Direct3D refine workflow returned no saved mesh.')
    result=record(namer(output,mesh.stem+' Direct3D','models'),'Direct3D V3',app=app,reference=image)
    link_mesh_variant(app,result,mesh)
    state.update(result=str(result),preview_model=str(result))
    from mesh_texturing import apply
    refined=apply(app,result,image,settings,state,event)
    record(refined,'Direct3D V3',app=app,reference=image)
    return refined

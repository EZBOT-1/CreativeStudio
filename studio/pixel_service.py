"""Real local PixelArtistry pipelines, kept separate from the existing engine."""
from pathlib import Path
import json,threading,time,uuid,shutil,subprocess,os,requests
from template_graph import Compiler
from comfy_progress import Progress, comfy_failure
from job_control import Cancelled

def defaults(schema,kind,**overrides):
    if kind not in schema:raise RuntimeError('Missing installed node: '+kind)
    inputs={}
    for key,spec in schema[kind]['input'].get('required',{}).items():
        options=spec[1] if len(spec)>1 else {}
        if 'default' in options:inputs[key]=options['default']
        elif isinstance(spec[0],list) and spec[0]:inputs[key]=spec[0][0]
    return {'class_type':kind,'inputs':{**inputs,**overrides}}

TEXTURE_RESOLUTIONS={256,512,768,1024,1536,2048}


class TextureOutOfMemory(RuntimeError):
    pass

class TextureNativeCrash(RuntimeError):
    pass

def ultra_graph(assets,schema,mesh,image,views=6,resolution=1024,steps=25,seed=42,backend='gguf',sampling_resolution=None,reference_alpha=False,diagnostic_prefix=None):
    if views not in {6,10,12}:raise ValueError('Installed UltraTex supports calibrated 6, 10 or 12 texture views.')
    if resolution not in TEXTURE_RESOLUTIONS:raise ValueError('Choose a supported texture view resolution.')
    filename='UltraTex - 3 Low VRAM GGUF.json' if backend=='gguf' else 'UltraTex - '+('1 Standard 6 views PBR.json' if views==6 else '2 Advanced 10 views PBR.json')
    if backend!='gguf' and views not in {6,10}:raise ValueError('Standard workflows support 6 or 10 views.')
    graph=Compiler(json.loads((Path(assets)/'pixel-workflows'/filename).read_text(encoding='utf-8')),schema).compile()
    # Keep the 2K UV bake while sampling at a resolution that fits 16 GB GPUs.
    view_resolution=sampling_resolution or (1024 if resolution==2048 else resolution)
    image_id=next((key for key,node in graph.items() if node['class_type']=='LoadImage'),None)
    prep_id=next((key for key,node in graph.items() if node['class_type'] in {'UltraTexPrep','UTXPrepareTextureV25'}),None)
    if reference_alpha and image_id and prep_id and 'InvertMask' in schema:
        # LoadImage exposes inverse alpha. Both workflows expect a foreground mask.
        graph['studio_reference_alpha']={'class_type':'InvertMask','inputs':{'mask':[image_id,1]}}
        prep=graph[prep_id]
        mask_key='reference_mask' if prep['class_type']=='UltraTexPrep' else 'mask'
        polarity_key='mask_meaning' if prep['class_type']=='UltraTexPrep' else 'mask_polarity'
        image_key='reference_image' if prep['class_type']=='UltraTexPrep' else 'reference'
        prep['inputs'].update({image_key:[image_id,0],mask_key:['studio_reference_alpha',0],polarity_key:'foreground'})
        required=set()
        def visit(key):
            if key in required:return
            required.add(key)
            for value in graph[key]['inputs'].values():
                if isinstance(value,list) and len(value)==2 and isinstance(value[0],str) and value[0] in graph:
                    visit(value[0])
        # Keep only ancestors of actual texture exports. Unconnected background
        # preview nodes can otherwise still run BiRefNet and overwrite the crop.
        exports=[key for key,node in graph.items() if 'Bake' in node['class_type']
                 or node['class_type'].startswith(('Save','Export'))
                 or diagnostic_prefix and node['class_type']=='UTXSaveViews']
        for key in exports:visit(key)
        if exports:graph={key:value for key,value in graph.items() if key in required}
    atlas_size=1024 if resolution<=1024 else 2048 if resolution<=2048 else 4096
    for n in graph.values():
        k=n['class_type'];i=n['inputs']
        if k=='Load3DAdvanced':i.update(model_file=mesh)
        elif k=='LoadImage':i['image']=image
        elif k=='CLIPLoaderGGUF':i['clip_name']='Qwen3-8B-Q4_K_M.gguf'
        elif k=='UTXGenerateTextureViewsV23':
            # The additional angles target albedo. Keep the publisher's calibrated MR pass.
            count=i.get('view_count',6) if i.get('task')=='mr' else views
            i.update(view_count=count,view_resolution=view_resolution,steps=steps,extra_steps=steps,seed=seed)
        elif k=='UTXPrepareTextureV25':
            # Preserve the bundled workflow's camera fit, frame margin and reference alignment.
            i['normal_view_resolution']=2048 if resolution>1024 else 1024
        elif k=='UTXUnwrapMeshUVV25':i.update(atlas_size=atlas_size)
        elif k=='UTXFastSurfaceTextureBaker':i.update(texture_size=atlas_size,completion='surface_fill')
        elif k=='UltraTexLoadMesh':i['glb_path']=str(mesh)
        elif k=='UltraTexPrep':i.update(reference_alignment='fit_front_silhouette',atlas_size=atlas_size)
        elif k=='UltraTexBake':
            i['texture_size']=atlas_size
            options=schema[k]['input']
            if 'hole_fill' in options.get('optional',{}) or 'hole_fill' in options.get('required',{}):i['hole_fill']='mesh'
        elif k in {'UltraTexSampler','UltraTexRenderViews'}:i['resolution']=view_resolution
        if k=='UltraTexSampler':i.update(steps=steps,seed=seed)
        if 'filename_prefix' in i and (k.startswith('Save') or k=='UltraTexBake'):
            i['filename_prefix']=(diagnostic_prefix+'/'+i['filename_prefix'].rsplit('/',1)[-1]
                                  if diagnostic_prefix else 'creative-studio/ultratex/'+uuid.uuid4().hex)
        if k=='UTXSaveViews' and diagnostic_prefix:i['prefix']=diagnostic_prefix+'/views'
    if backend=='gguf' and 'CreativeStudioUltraTexGeometryInput' in schema:
        unwrap=next((node for node in graph.values() if node['class_type']=='UTXUnwrapMeshUVV25'),None)
        if unwrap is not None:
            geometry='studio_texture_geometry'
            graph[geometry]={'class_type':'CreativeStudioUltraTexGeometryInput','inputs':{'mesh':unwrap['inputs']['mesh']}}
            unwrap['inputs']['mesh']=[geometry,0]
    if diagnostic_prefix and {'SaveImage','MaskToImage'}<=schema.keys():
        bake=next((key for key,node in graph.items() if node['class_type']=='UTXFastSurfaceTextureBaker'),None)
        if bake:
            graph['studio_coverage_rgb']={'class_type':'MaskToImage','inputs':{'mask':[bake,5]}}
            graph['studio_coverage_png']={'class_type':'SaveImage','inputs':{
                'images':['studio_coverage_rgb',0],'filename_prefix':diagnostic_prefix+'/coverage'}}
    return graph

def gguf_graph(schema,images,model='pixal-gguf',steps=12,resolution='512',generate_texture=True,preset='Balanced',color_image=None):
    if len(images)>1 and model!='trellis-gguf':
        raise ValueError('Choose TRELLIS.2 GGUF for two or more supplied views, or Pixal3D Multi Views for a four-view sheet.')
    graph={'model':defaults(schema,'Trellis2LoadModel_GGUF',modelname='Pixal3D-GGUF' if model=='pixal-gguf' else 'TRELLIS.2-4B',model_format='GGUF Q6_K',backend='sdpa',device='cuda',low_vram=True,keep_models_loaded=False)}
    from quality_presets import pick
    inputs={'pipeline':['model',0],'pipeline_type':resolution,'max_num_tokens':pick(preset,32768,49152,65536),'generate_texture_slat':generate_texture}
    multiview=len(images)>1
    background='LoadBackgroundRemovalModel'
    background_spec=schema.get(background,{}).get('input',{}).get('required',{}).get('bg_removal_name',[[]])
    background_choices=background_spec[0] if isinstance(background_spec[0],list) else (
        background_spec[1].get('options',[]) if len(background_spec)>1 else [])
    prepare='Trellis2PreProcessImage_GGUF'
    single_alpha=(not multiview and {prepare,'CreativeStudioTrellisReferenceAlpha'}<=schema.keys()
                  and 'birefnet.safetensors' in background_choices)
    if single_alpha:
        graph['foreground']=defaults(schema,background,bg_removal_name='birefnet.safetensors')
    if multiview:
        if 'CreativeStudioPrepareTrellisView' not in schema:
            raise RuntimeError('Restart Creative Studio and its PixelArtistry engine to load the updated TRELLIS.2 multiview nodes.')
        graph['foreground']=defaults(schema,'LoadBackgroundRemovalModel',bg_removal_name='birefnet.safetensors')
    for stage in ['sparse_structure','shape','texture']:inputs[stage+'_steps']=steps
    # Keep the native material sampling budget independent of speed geometry.
    if model=='trellis-gguf':
        # Direct 1024 uses a 64-cell structure. Cascades first condition at 512.
        inputs['sparse_structure_resolution']=64 if resolution=='1024' else 32
        if generate_texture:
            inputs['texture_steps']=max(steps,12)
    for view,name in images.items():
        if view not in {'front','back','left','right'}:raise ValueError('Unknown camera view')
        graph[view]={'class_type':'LoadImage','inputs':{'image':name}}
        if multiview:
            prepared=view+'_prepared'
            graph[prepared]=defaults(schema,'CreativeStudioPrepareTrellisView',image=[view,0],
                                     transparency=[view,1],background_model=['foreground',0],view=view)
            inputs[view+'_image']=[prepared,0]
        elif single_alpha:
            graph['reference_alpha']=defaults(schema,'CreativeStudioTrellisReferenceAlpha',image=[view,0],
                                              transparency=[view,1],background_model=['foreground',0],view=view)
            graph['reference_crop']=defaults(schema,prepare,image=['reference_alpha',0],padding=12,remove_background=False)
            inputs[view+'_image']=['reference_crop',0]
        else:
            inputs[view+'_image']=[view,0]
    if 'front' not in images:raise ValueError('Add a front image.')
    if len(images)==1:
        inputs['image']=inputs.pop('front_image')
        if model=='trellis-gguf' and generate_texture and color_image and color_image!=images['front']:
            if not single_alpha or 'studio_color_image' not in schema['Trellis2MeshWithVoxelGenerator_GGUF']['input'].get('optional',{}):
                raise ValueError('Restart the Pixel engine to enable separate TRELLIS.2 color references.')
            graph['color']={'class_type':'LoadImage','inputs':{'image':color_image}}
            graph['color_alpha']=defaults(schema,'CreativeStudioTrellisReferenceAlpha',image=['color',0],
                                          transparency=['color',1],background_model=['foreground',0],view='color')
            graph['color_crop']=defaults(schema,prepare,image=['color_alpha',0],padding=12,remove_background=False)
            inputs['studio_color_image']=['color_crop',0]
        graph['generate']=defaults(schema,'Trellis2MeshWithVoxelGenerator_GGUF',**inputs)
    else:
        graph['generate']=defaults(schema,'Trellis2MeshWithVoxelMultiViewGenerator_GGUF',**inputs)
    graph['mesh']=defaults(schema,'Trellis2OvoxelExportToGLB_GGUF',mesh=['generate',0],resolution=resolution if resolution in {'512','1024'} else '1024',texture_size=pick(preset,'1024','1024','2048'),target_face_num=2000000) if generate_texture else defaults(schema,'Trellis2MeshWithVoxelToTrimesh_GGUF',mesh=['generate',0],reorient_vertices='90 degrees')
    graph['save']=defaults(schema,'Trellis2ExportMesh_GGUF',trimesh=['mesh',0],filename_prefix='creative-studio/gguf/'+uuid.uuid4().hex,file_format='glb')
    return graph

def print_graph(schema,mesh,resolution=512):
    return {'load':defaults(schema,'Load3DAdvanced',model_file=mesh,viewport_state='',width=512,height=512),
      'mesh':{'class_type':'UTXFileToMesh','inputs':{'file':['load',0]}},
      'repair':defaults(schema,'WTiVoNativeMeshToMesh',mesh=['mesh',0],input_res=resolution,final_res=resolution,proxy_points=1000000,threads=min(8,os.cpu_count() or 4)),
      'save':defaults(schema,'SaveGLB',mesh=['repair',0],filename_prefix='creative-studio/watertight/'+uuid.uuid4().hex)}

class Pixel:
    def __init__(self,app,queue,ready_native,namer,hardware):
        self.app=Path(app);self.root=self.app.parent;self.queue=queue;self.native=ready_native;self.namer=namer;self.hardware=hardware;self.base=self.root/'ComfyUI_windows_portable/ComfyUI';self.assets=self.app/'assets'
        self.entries=json.loads((self.assets/'pixel-models.json').read_text(encoding='utf-8'));self.inputs={};self.input_names={};self.mesh=None;self.event=threading.Event();self.state={'running':False,'message':'Ready','result':None};self.install_state={'running':False};self.process=None
        self.entries.append({'id':'watertight','name':'PixelArtistry · Watertight tools','purpose':'Repair an existing mesh with WTiVo; no AI checkpoint download.','license':'GPL-3.0 and dependency licenses','source':'https://github.com/pixelartistry/PixelArtistry-Image-to-3D-Print','vram_gb':8,'files':[]})
    def files(self,ident):
        e=next(e for e in self.entries if e['id']==ident)
        from model_storage import managed_folder
        root=managed_folder(self.app,'ComfyUI_windows_portable/ComfyUI/models')
        return [{**f,'destination':str(root/f['directory']/f['destination_name'])} for f in e['files']]
    def models(self):
        rows=[]
        for e in self.entries:
            files=self.files(e['id']);installed=all(Path(f['destination']).is_file() and Path(f['destination']).stat().st_size==f['size'] for f in files)
            rows.append({**{k:v for k,v in e.items() if k!='files'},'installed':installed,'bytes':sum(f['size'] for f in files),'runtime_ready':(self.root/'PixelBackends/runtime-ready.json').is_file()})
        return rows
    def install(self,ident,approved):
        if not approved:raise PermissionError('Review and approve the PixelArtistry installation plan first.')
        if self.install_state.get('running'):return 'A PixelArtistry installation is already running.'
        if any(t['status'] in {'running','queued'} for t in self.queue.snapshot()):raise ValueError('Wait for generation tasks before changing runtime dependencies.')
        entry=next(e for e in self.entries if e['id']==ident)
        if entry.get('gated_repo'):
            from accounts import headers
            response=requests.get('https://huggingface.co/api/models/'+entry['gated_repo']+'/auth-check',headers=headers(self.app),timeout=30)
            if not response.ok:raise ValueError('Free publisher access is required for Standard/Advanced FP8. Accept the model terms at https://huggingface.co/'+entry['gated_repo']+' and sign in under Settings. UltraTex GGUF is available without this gate.')
        files=self.files(ident);self.install_event=threading.Event();state=self.install_state={'running':True,'message':'Preparing installation…','started_at':time.time()}
        from model_storage import managed_folder
        owned=managed_folder(self.app,'ComfyUI_windows_portable/ComfyUI/models')/('Pixal3D-GGUF' if ident=='pixal-gguf' else 'Trellis2');fresh=[owned.resolve()] if ident in {'pixal-gguf','trellis-gguf'} and not owned.exists() else []
        def task():
            try:
                from pixel_setup import PixelSetup
                from model_downloads import download
                from accounts import headers
                PixelSetup(self.app,state,self.install_event,approved=True).ensure()
                download(files,state,self.install_event,headers(self.app),app=self.app)
                if self.install_event.is_set():raise Cancelled()
                state.update(message='Installed. Workflow inference validation is separate.',percent=100)
            except Cancelled:
                from model_downloads import cleanup_folders
                cleanup_folders(fresh,self.root);state['message']='Installation canceled. New model folders and incomplete files removed; existing shared data kept.'
            except Exception as e:state['message']='Installation failed: '+str(e)
            finally:state.update(running=False,finished_at=time.time())
        from trellis_persistent_service import start_model_change_thread
        try:start_model_change_thread(self.app,task)
        except BaseException:state.update(running=False,finished_at=time.time());raise
        return 'Installation started.'
    def cancel_install(self):
        if self.install_state.get('running'):self.install_event.set();return 'Canceling installation and cleaning new files…'
        return 'No PixelArtistry installation is running.'
    def upload(self,view,path):
        if view not in {'front','back','left','right'}:raise ValueError('Unknown view')
        source=Path(path);name='pixel-'+uuid.uuid4().hex+'.png';target=self.base/'input'/name;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,target);self.inputs[view]=name;self.input_names[view]=source.stem
        return {'name':source.name,'url':'http://127.0.0.1:17862/'+source.relative_to(self.app).as_posix()}
    def clear_input(self,view):
        self.inputs.pop(view,None);self.input_names.pop(view,None)
        return 'Image removed.'
    def prepare_mesh(self,path):
        from mesh_output import read_generator
        source=Path(path)
        original_name=source.name
        generator=read_generator(source)
        suffix=source.suffix.lower()
        if suffix not in {'.glb','.gltf','.obj','.stl','.ply','.fbx','.blend','.3mf'}:
            raise ValueError('Choose a polygon mesh in GLB, glTF, OBJ, STL, PLY, FBX, 3MF, or Blender format.')
        if suffix=='.3mf':
            from mesh_service import convert_3mf
            folder=self.app/'generated/inputs'
            folder.mkdir(parents=True,exist_ok=True)
            converted=folder/(uuid.uuid4().hex+'.glb')
            convert_3mf(self.root,source,converted)
            source=converted
        elif suffix!='.glb':
            from manual_rig import find_blender
            if not find_blender():
                if suffix not in {'.obj','.ply'}:
                    raise ValueError('Install mesh format support below to open this file.')
            else:
                from mesh_service import process
                source=Path(process(self.app,source,'export','glb')['path'])
        target=self.base/'input/3d'/('pixel-'+uuid.uuid4().hex+source.suffix.lower())
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(source,target)
        self.mesh=target.relative_to(self.base/'input').as_posix()
        self.mesh_generator=generator
        return original_name
    def ready(self, conservative=False):
        from gpu_distribution import pixel_cuda_selection
        _,_,desired,_=pixel_cuda_selection(self.app)
        if self.process is not None and self.process.poll() is None and getattr(self,'cuda_mask',None)!=desired:
            queue=requests.get('http://127.0.0.1:8190/queue',timeout=4).json()
            if queue.get('queue_running') or queue.get('queue_pending'):
                raise RuntimeError('Wait for PixelArtistry to finish before switching its GPU.')
            from job_control import stop_process
            stop_process(self.process)
            self.process.wait(timeout=15)
            self.process=None
        if not (self.root/'PixelBackends/runtime-ready.json').is_file():raise RuntimeError('Install a PixelArtistry model and its runtime first.')
        try:
            response=requests.get('http://127.0.0.1:8190/system_stats',timeout=2,allow_redirects=False)
        except requests.ConnectionError:
            self.launch(conservative)
            return
        except requests.Timeout as error:
            raise RuntimeError('Port 8190 is already in use and the PixelArtistry API did not respond.') from error
        try:
            if response.ok and 'system' in response.json():return
        except (ValueError,TypeError):
            pass
        raise RuntimeError('Port 8190 is occupied by a service that does not provide the PixelArtistry API.')
    def launch(self, conservative=False):
        from gpu_distribution import pixel_cuda_selection
        _,_,device_token,_=pixel_cuda_selection(self.app)
        py=self.root/'Runtimes/pixel-comfy/Scripts/python.exe'
        if not py.is_file():raise RuntimeError('Install or repair the PixelArtistry Python runtime first.')
        if os.name=='nt':
            runtime=py.parent.parent
            config=(runtime/'pyvenv.cfg').read_text(encoding='utf-8')
            home=next((Path(line.split('=',1)[1].strip()) for line in config.splitlines()
                       if line.split('=',1)[0].strip()=='home' and '=' in line),None)
            managed=(self.root/'Runtimes/python').resolve()
            if home is not None and home.name=='cpython-3.12-windows-x86_64-none' and home.parent.resolve()==managed:
                candidates=[]
                for candidate in managed.glob('cpython-3.12.*-windows-x86_64-none'):
                    patch=candidate.name.split('-')[1].rsplit('.',1)[-1]
                    if patch.isdecimal() and not candidate.is_symlink() and (candidate/'python.exe').is_file():
                        candidates.append((int(patch),candidate))
                if not candidates:
                    raise RuntimeError('Repair a PixelArtistry model in Manage Models to restore its Python 3.12 runtime.')
                home=max(candidates)[1]
                updates={'home':str(home),'executable':str(home/'python.exe')}
                lines=[]
                for line in config.splitlines():
                    key=line.partition('=')[0].strip()
                    lines.append(f'{key} = {updates[key]}' if key in updates else line)
                temporary=runtime/('pyvenv-'+uuid.uuid4().hex+'.tmp')
                temporary.write_text('\n'.join(lines)+'\n',encoding='utf-8')
                temporary.replace(runtime/'pyvenv.cfg')
            if home is not None and home.resolve().is_relative_to(managed):
                original=home/'Lib/venv/scripts/nt/python.exe'
                if original.is_file():
                    launcher=runtime/'StudioLauncher/python.exe'
                    launcher.parent.mkdir(exist_ok=True)
                    if not launcher.is_file() or launcher.stat().st_size!=original.stat().st_size:
                        temporary=launcher.with_name(uuid.uuid4().hex+'.tmp')
                        shutil.copy2(original,temporary)
                        temporary.replace(launcher)
                    py=launcher
        from worker_environment import isolated_python_environment
        env=isolated_python_environment()
        env.update(CREATIVE_STUDIO_HOME=str(self.root),STUDIO_APP_DIR=str(self.app),PYTHONIOENCODING='utf-8')
        env['CUDA_VISIBLE_DEVICES']=device_token
        self.cuda_mask=env.get('CUDA_VISIBLE_DEVICES')
        if conservative:
            env.update(STUDIO_PIXEL_CONSERVATIVE='1',UTX_TILED_LORA='0',UTX_QK_REUSE='0',
                       PYTORCH_CUDA_ALLOC_CONF='backend:native',PYTORCH_ALLOC_CONF='backend:native')
        logs=self.app/'logs';logs.mkdir(exist_ok=True)
        log=logs/'engine-8190.log'
        for attempt in range(2):
            with log.open('ab') as out:
                offset=out.tell()
                self.process=subprocess.Popen([str(py),str(self.app/'pixel_launch.py')],cwd=self.app,env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),stdout=out,stderr=subprocess.STDOUT)
            deadline=time.monotonic()+240
            while time.monotonic()<deadline:
                if self.event.wait(1):
                    from job_control import stop_process
                    stop_process(self.process)
                    raise Cancelled()
                if self.process.poll() is not None:break
                try:
                    requests.get('http://127.0.0.1:8190/system_stats',timeout=2).raise_for_status()
                    return
                except requests.RequestException:pass
            else:
                from job_control import stop_process
                stop_process(self.process)
                raise TimeoutError('PixelArtistry engine startup exceeded four minutes.')
            with log.open('rb') as diagnostic:
                diagnostic.seek(offset)
                recent=diagnostic.read(8192).decode('utf-8',errors='replace')
            if attempt==0 and 'uv trampoline failed to spawn Python child process' in recent:
                if self.event.wait(2):raise Cancelled()
                continue
            message=next((line.strip() for line in reversed(recent.splitlines()) if line.strip()),'No diagnostic was recorded.')
            raise RuntimeError(f'PixelArtistry startup exited with code {self.process.returncode}. {message[:240]} See logs/engine-8190.log.')
    def execute(self,graph,port,phase=0):
        from gpu_distribution import configure_sampling
        graph = configure_sampling(self.app, graph, port)
        engine_log=self.app/'logs/engine-8190.log'
        try:log_offset=engine_log.stat().st_size
        except OSError:log_offset=0
        texture_job=any(node['class_type'] in {'UltraTexSampler','UTXGenerateTextureViewsV23'} for node in graph.values())
        limit_hours=6 if texture_job else 2
        response_limit=480 if texture_job else 180
        progress=Progress(self.state,port);progress.phase=phase-1;progress.set_graph(graph)
        try:
            r=requests.post(f'http://127.0.0.1:{port}/prompt',json={'prompt':graph,'client_id':progress.client},timeout=60)
            if not r.ok:raise RuntimeError(str(r.json())[:1800])
            ident=r.json()['prompt_id'];self.state.update(prompt_id=ident,port=port)
            deadline=time.monotonic()+limit_hours*3600
            last_response=time.monotonic()
            while time.monotonic()<deadline:
                if self.event.wait(.5):raise Cancelled()
                try:
                    response=requests.get(f'http://127.0.0.1:{port}/history/{ident}',timeout=(2,5))
                    response.raise_for_status()
                    history=response.json()
                    if not isinstance(history,dict):raise ValueError('Invalid local engine response')
                    data=history.get(ident)
                    last_response=time.monotonic()
                    if self.state.pop('engine_waiting',False):
                        self.state['message']='Local engine reconnected. Generation is continuing.'
                    self.state.pop('engine_wait_detail',None)
                except (requests.RequestException,ValueError) as error:
                    if self.event.is_set():raise Cancelled() from error
                    elapsed=time.monotonic()-last_response
                    stopped=port==8190 and self.process is not None and self.process.poll() is not None
                    if not stopped and elapsed<response_limit:
                        detail=f'No response for {int(elapsed)} s. Still checking for up to {max(1,int(response_limit-elapsed))} s.'
                        self.state.update(engine_waiting=True,engine_wait_detail=detail,
                                          message='Reconnecting to the local engine. '+detail)
                        continue
                    if port!=8190:
                        raise RuntimeError(f'Local ComfyUI did not respond. See logs/engine-{port}.log.') from error
                    try:
                        with engine_log.open('rb') as log:
                            size=engine_log.stat().st_size
                            log.seek(max(log_offset if log_offset<=size else 0,size-256*1024))
                            recent=log.read().lower()
                    except OSError:recent=b''
                    if b'outofmemoryerror' in recent or b'got an oom' in recent:
                        error_type=TextureOutOfMemory if texture_job else RuntimeError
                        raise error_type('PixelArtistry ran out of GPU memory. See logs/engine-8190.log.') from error
                    if b'access violation' in recent or b'0xc0000005' in recent:
                        error_type=TextureNativeCrash if texture_job else RuntimeError
                        raise error_type('The PixelArtistry engine crashed in native code. See logs/engine-8190.log.') from error
                    if stopped:
                        raise RuntimeError('The PixelArtistry engine stopped during generation. See logs/engine-8190.log for the cause.') from error
                    raise RuntimeError(f'PixelArtistry did not respond for {response_limit//60} minutes. Retry the job or check logs/engine-8190.log.') from error
                if not data:continue
                if data.get('status',{}).get('status_str')=='error':
                    message=comfy_failure(data)
                    errors=data['status'].get('messages',[])
                    oom=any(isinstance(item,(tuple,list)) and len(item)==2 and item[0]=='execution_error'
                            and isinstance(item[1],dict) and 'outofmemory' in str(item[1].get('exception_type','')).lower()
                            for item in errors)
                    if texture_job and (oom or 'allocation on device' in message.lower() or 'out of memory' in message.lower()):
                        raise TextureOutOfMemory('UltraTex ran out of GPU memory.')
                    raise RuntimeError(message)
                candidates=[]
                def walk(v):
                    if isinstance(v,dict):
                        if isinstance(v.get('filename'),str):candidates.append(self.base/'output'/v.get('subfolder','')/v['filename'])
                        for value in v.values():walk(value)
                    elif isinstance(v,list):
                        for value in v:walk(value)
                    elif isinstance(v,str) and v.lower().endswith('.glb'):candidates.append(Path(v) if Path(v).is_absolute() else self.base/'output'/v)
                walk(data.get('outputs',{}))
                candidate_models=[p for p in candidates if p.suffix.lower()=='.glb' and p.is_file() and p.resolve().is_relative_to((self.base/'output').resolve())]
                if texture_job:
                    from mesh_output import glb_document
                    # A preview mesh can show up before the baked GLB in history.
                    result=next((p for p in candidate_models if any(
                        'baseColorTexture' in material.get('pbrMetallicRoughness',{})
                        for material in glb_document(p).get('materials',[]))),None)
                    if result is None and candidate_models:
                        raise RuntimeError('UltraTex returned a mesh without a baked color texture. The previous model is available.')
                else:
                    result=next(iter(candidate_models),None)
                if not result:
                    # The community exporter returns a STRING but no UI data,
                    # so Comfy history omits its path. Resolve only this run's
                    # unique, controlled export prefix within the output root.
                    for node in graph.values():
                        prefix=node['inputs'].get('filename_prefix')
                        if node['class_type']!='Trellis2ExportMesh_GGUF' or not isinstance(prefix,str):continue
                        stem=(self.base/'output'/prefix).resolve()
                        if stem.is_relative_to((self.base/'output').resolve()):
                            found=sorted(stem.parent.glob(stem.name+'_*.glb'),key=lambda p:p.stat().st_mtime,reverse=True)
                            if found:result=found[0];break
                if not result:raise RuntimeError('Workflow finished without a saved GLB.')
                return result
            raise TimeoutError(f'Workflow exceeded its {limit_hours}-hour limit.')
        finally:
            self.state.pop('engine_waiting',None)
            self.state.pop('engine_wait_detail',None)
            progress.close()

    def _preflight_texture_uv(self, graph, schema, diagnostic, prefix, phase):
        from texture_validation import inspect, TextureValidationError
        if not isinstance(schema,dict) or 'SaveGLB' not in schema:
            return
        unwrap=next((key for key,node in graph.items() if node['class_type']=='UTXUnwrapMeshUVV25'),None)
        standard=unwrap is None
        if standard:
            unwrap=next((key for key,node in graph.items() if node['class_type']=='UltraTexPrep'),None)
            if unwrap is None or 'CreativeStudioUltraTexPreviewUV' not in schema:
                return
        subgraph={}
        def include(key):
            if key in subgraph:
                return
            subgraph[key]=graph[key]
            for value in graph[key]['inputs'].values():
                if isinstance(value,list) and len(value)==2 and isinstance(value[0],str) and value[0] in graph:
                    include(value[0])
        include(unwrap)
        config=graph[unwrap]['inputs']
        if config.get('uv_mode')=='keep_existing':
            modes=('keep_existing','xatlas')
        else:
            modes=('comfy_gpu','xatlas')
        for mode in modes:
            config['uv_mode']=mode
            if standard:
                subgraph['studio_uv_mesh']={'class_type':'CreativeStudioUltraTexPreviewUV','inputs':{'prep':[unwrap,0]}}
            subgraph['studio_uv_export']={'class_type':'SaveGLB','inputs':{
                'mesh':['studio_uv_mesh' if standard else unwrap,0],'filename_prefix':prefix+'/uv-'+mode}}
            self.state['message']='Checking the texture UV layout with '+mode+'…'
            try:
                result=self.execute(subgraph,8190,phase)
                report=inspect(result,geometry_only=True)
            except (TextureOutOfMemory,TextureNativeCrash):
                raise
            except RuntimeError as error:
                if isinstance(error,Cancelled):
                    raise
                report={'errors':[str(error)]}
            (diagnostic/f'uv-{mode}.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
            if not report['errors']:
                return
        raise TextureValidationError('Neither GPU unwrap nor xatlas produced usable UVs: '+' '.join(report['errors']))

    def texture_mesh(self,mesh,image,views,resolution,steps,backend,phase,*,front=0,matte=False,view_resolution=None,strict_profile=False):
        if front not in (0,90,-90,180):raise ValueError('Choose a valid mesh reference side.')
        from mesh_output import rotate_glb_for_texture,save_matte_copy
        rotated=None
        try:
            if front:
                input_root=self.base/'input'
                staging='3d/align-'+uuid.uuid4().hex+'.glb'
                rotated=rotate_glb_for_texture(input_root/mesh,input_root/staging,front)
                mesh=staging
            result=self._texture_mesh(mesh,image,views,resolution,steps,backend,phase,view_resolution,strict_profile=True) if strict_profile else self._texture_mesh(mesh,image,views,resolution,steps,backend,phase,view_resolution)
            if front or matte:
                target=Path(result).with_name('color-'+uuid.uuid4().hex+'.glb')
                if front and matte:
                    aligned=target.with_suffix('.aligned.glb')
                    try:save_matte_copy(rotate_glb_for_texture(result,aligned,-front),target)
                    finally:aligned.unlink(missing_ok=True)
                elif front:rotate_glb_for_texture(result,target,-front)
                else:save_matte_copy(result,target)
                return target
            return result
        finally:
            if rotated:rotated.unlink(missing_ok=True)

    def _texture_backend(self,requested,gpu,*,strict_profile=False):
        if requested!='standard' or not gpu or not gpu.get('vram_gb'):
            return requested
        from app_settings import load
        settings=load(self.app)
        if settings['ram_offload']:
            return requested
        total=gpu['vram_gb']
        reserve=max(settings['gpu_reserve_gb'],2 if total<=16 else 1)
        budget=total-reserve
        standard=next(model for model in self.entries if model['id']=='ultratex-standard')
        if budget>=standard['vram_gb']:
            return requested
        gguf=next((model for model in self.models() if model['id']=='ultratex-gguf'
                   and model['installed'] and model['runtime_ready']),None)
        if gguf and budget>=gguf['vram_gb']:
            if strict_profile:raise RuntimeError('The selected UltraTex Standard profile exceeds the configured GPU memory budget. Choose UltraTex GGUF explicitly or enable compatible RAM offload.')
            reason='Using UltraTex GGUF to stay within the graphics memory budget.'
            self.state.update(message=reason,texture_backend_note=reason)
            return 'gguf'
        return requested

    def _texture_mesh(self,mesh,image,views,resolution,steps,backend,phase,view_resolution=None,*,strict_profile=False):
        from auto_device import local_hardware, select
        from gpu_distribution import pixel_device
        from PIL import Image
        reference_alpha=False
        try:
            with Image.open(self.base/'input'/image) as reference:
                if 'A' in reference.getbands() or 'transparency' in reference.info:
                    alpha=reference.convert('RGBA').getchannel('A')
                    lo,hi=alpha.getextrema()
                    reference_alpha=lo<128<=hi
        except OSError:
            pass
        hardware=self.hardware.snapshot() if self.hardware is not None else None
        if not hardware or hardware.get('scanning'):
            hardware = local_hardware()
        device=select(hardware=hardware,strict_cuda='cu128')
        if not device['compatible']:raise RuntimeError(device['reason'])
        preferred = pixel_device(hardware,self.app)
        self.state.pop('texture_backend_note',None)
        self.state.pop('texture_quality_note',None)
        requested=backend
        backend=self._texture_backend(requested,preferred,strict_profile=True) if strict_profile else self._texture_backend(requested,preferred)
        self.state['texture_backend']=backend
        from gpu_distribution import gpu_sample
        free = gpu_sample(preferred, hardware.get('live_vram',[])).get('free_gb')
        if view_resolution is not None and (type(view_resolution) is not int or view_resolution not in {384,512,768,1024}):
            raise ValueError('Choose Auto, 384, 512, 768 or 1024 for UltraTex view resolution.')
        sampling=view_resolution or min(resolution,1024)
        if not strict_profile and free is not None and free<8:sampling=min(sampling,512)
        from texture_validation import validate, TextureValidationError
        diagnostic=self.app/'logs'/'texture-diagnostics'/uuid.uuid4().hex
        diagnostic.mkdir(parents=True,exist_ok=True)
        (diagnostic/'backend.json').write_text(json.dumps({
            'requested':requested,'chosen':backend,'gpu':preferred,
            'decision':self.state.get('texture_backend_note'),'strict_profile':bool(strict_profile),
            'requested_views':views,'requested_atlas':resolution,'requested_steps':steps,'selected_sampling_resolution':sampling,
        },indent=2),encoding='utf-8')
        for retry in (False,True):
            if self.event.is_set():raise Cancelled()
            self.ready(conservative=retry or (backend=='gguf' and sampling<=512))
            schema=requests.get('http://127.0.0.1:8190/object_info',timeout=30).json()
            view_size = min(sampling, 384 if backend == 'gguf' else 512) if retry else sampling
            graph=ultra_graph(self.assets,schema,mesh,image,6 if retry else views,resolution,steps,
                              backend=backend,sampling_resolution=view_size,reference_alpha=reference_alpha,
                              diagnostic_prefix=f'creative-studio/texture-diagnostics/{diagnostic.name}/{int(retry)}')
            attempt=diagnostic/str(int(retry))
            attempt.mkdir(exist_ok=True)
            (attempt/'graph.json').write_text(json.dumps(graph,indent=2),encoding='utf-8')
            (attempt/'profile.json').write_text(json.dumps({'backend':backend,'strict_profile':bool(strict_profile),'views':6 if retry else views,'atlas':resolution,'steps':steps,'sampling_resolution':view_size},indent=2),encoding='utf-8')
            # Smaller MLP batches preserve the sampled result and reduce peak VRAM.
            if (preferred or {}).get('vram_gb',0)<=16:
                for node in graph.values():
                    if node['class_type']=='UltraTexSampler':node['inputs']['token_chunk']=8192 if not retry and free is not None and free>=10 else 4096
            try:
                self._preflight_texture_uv(graph,schema,attempt,
                    f'creative-studio/texture-diagnostics/{diagnostic.name}/{int(retry)}',phase)
                (attempt/'graph.json').write_text(json.dumps(graph,indent=2),encoding='utf-8')
                result=self.execute(graph,8190,phase)
                validate(result,attempt/'validation.json',engine='UltraTex '+backend,stage='GLB export')
                coverage=self.base/'output'/'creative-studio'/'texture-diagnostics'/diagnostic.name/str(int(retry))
                masks=list(coverage.glob('coverage_*.png'))
                for path in masks:
                    with Image.open(path) as mask:
                        histogram=mask.convert('L').histogram()
                    ratio=1-histogram[0]/sum(histogram)
                    report={
                        'mask':str(path.relative_to(self.base/'output')),
                        'fraction_of_atlas_with_observation':ratio,
                        'surface_observation_status':'Unavailable: ambiguous mask set' if len(masks)!=1 else 'Not measured',
                    }
                    if len(masks)==1 and ratio>0:
                        try:
                            from ultratex_surface_coverage import diagnose
                            measurement=diagnose(result,path)
                            report.update(surface_observation_status='Sampled',surface_observation=measurement)
                            note=measurement.get('warning')
                            if note:
                                self.state['texture_quality_note']=note
                                # Warning only: low observation is not the same as failed texture export.
                                validation=json.loads((attempt/'validation.json').read_text(encoding='utf-8'))
                                validation.setdefault('warnings',[]).append(note)
                                (attempt/'validation.json').write_text(json.dumps(validation,indent=2),encoding='utf-8')
                        except (ImportError,OSError,ValueError,TypeError,KeyError,IndexError,OverflowError,RuntimeError) as error:
                            report['surface_observation_status']='Unavailable for this mesh/mask: '+type(error).__name__
                    (attempt/'coverage.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
                    if ratio==0:
                        raise TextureValidationError('None of the calibrated views painted the mesh.')
                return result
            except (TextureOutOfMemory,TextureNativeCrash,TextureValidationError) as error:
                (attempt/'failure.txt').write_text(str(error),encoding='utf-8')
                if strict_profile:
                    raise RuntimeError(str(error)+' The selected UltraTex model and preset were preserved; no lower-quality retry or model substitution was performed. Choose another model or a lower preset explicitly. See logs/texture-diagnostics.') from error
                if retry:
                    raise RuntimeError(str(error)+' The texture retry also failed. See logs/texture-diagnostics for details.') from error
                fallback = backend=='standard' and any(
                    row['id']=='ultratex-gguf' and row['installed'] and row['runtime_ready'] for row in self.models())
                if fallback:
                    backend='gguf'
                    self.state['texture_backend']=backend
                if fallback:
                    reason='UltraTex FP8 ran out of GPU memory.' if isinstance(error,TextureOutOfMemory) else 'The FP8 texture pass failed.'
                    message=reason+' Retrying with UltraTex GGUF…'
                else:
                    message='Retrying the texture pass with six views and lower memory use…'
                self.state.update(message=message,
                                  generation_detail='Restarting texture engine',total_eta=None,estimated_total_s=None,
                                  stage_eta=None,eta_updated_at=None)
                if self.process is not None:
                    from job_control import stop_process
                    stop_process(self.process)
                    self.process=None
                else:
                    try:
                        requests.post('http://127.0.0.1:8190/free',json={'unload_models':True,'free_memory':True},timeout=10)
                    except requests.RequestException:
                        pass

    def start(self,options,*,source_paths=None,job_state=None,cancel_event=None,queue_key='pixel',color_source=None):
        if self.state.get('running'):return 'A PixelArtistry task is already running or queued.'
        if self.install_state.get('running'):raise ValueError('Wait for model installation to finish.')
        from mesh_output import generator_label, record, subject_name
        mode=options.get('mode','generate');model=options.get('model','pixal');texture=bool(options.get('texture',True));repair=bool(options.get('watertight',False));views=int(options.get('views',6));resolution=int(options.get('resolution',512));steps=int(options.get('steps',8))
        use_hi3d = mode in {'generate','texture'} and options.get('use_hi3d') is True
        use_supra = mode in {'generate','texture'} and options.get('use_supratex') is True
        use_paint = mode in {'generate','texture'} and options.get('use_paint') is True
        use_gameasset=mode in {'generate','texture'} and options.get('use_gameasset_tex') is True
        if use_supra or use_paint or use_gameasset:
            from mesh_texturing import require_setup
            require_setup(self.app,{**options,'use_supratex':use_supra,'use_paint':use_paint,'use_ultratex':texture,'use_gameasset_tex':use_gameasset})
        optimize = mode=='generate' and options.get('optimize_for_3d_printing') is True
        if optimize:
            from mesh_service import finish_mesh, print_triangle_target
            print_target=print_triangle_target(options)
        if model not in {'pixal','trellis','pixal-gguf','trellis-gguf'} or mode not in {'generate','texture','repair'}:raise ValueError('Unknown workflow choice')
        if views not in {6,10,12} or resolution not in TEXTURE_RESOLUTIONS or not 1<=steps<=50:raise ValueError('Invalid texture settings')
        backend=options.get('texture_backend','gguf')
        if backend not in {'gguf','standard'}:raise ValueError('Unknown UltraTex backend')
        needed=(['ultratex-'+backend] if texture and mode!='repair' else [])+([model] if mode=='generate' and model.endswith('-gguf') else [])
        status={e['id']:e for e in self.models()}
        if repair or mode=='repair':needed.append('watertight')
        if any(not status[n]['installed'] or not status[n]['runtime_ready'] for n in needed):
            raise ValueError('Install the selected 3D or texture model from Manage models first.')
        inputs=self.inputs if source_paths is None else source_paths
        if mode!='repair' and 'front' not in inputs:raise ValueError('Choose a reference image first.')
        if mode!='generate' and not self.mesh:raise ValueError('Open a mesh first.')
        if mode=='texture' and not (texture or use_hi3d or use_supra or use_paint or use_gameasset):raise ValueError('Choose Hi3D, UltraTex, or SUPRA-Tex.')
        if mode=='texture' and (use_hi3d or use_supra or use_paint or use_gameasset) and Path(self.mesh).suffix.lower()!='.glb':
            raise ValueError('Choose a GLB mesh or install mesh format support to convert your mesh for Hi3D.')
        images=dict(inputs) if options.get('input_mode')=='multi' else {k:v for k,v in inputs.items() if k=='front'}
        if mode=='generate' and len(images)>1 and model=='trellis':raise ValueError('Choose TRELLIS GGUF for supplied multiview inputs.')
        if mode=='generate' and len(images)>1 and model=='pixal-gguf':raise ValueError('Choose native Pixal3D for multiview, or TRELLIS GGUF.')
        if mode=='generate' and len(images)>1 and model=='pixal' and len(images)!=4:raise ValueError('Native Pixal multiview needs all four views.')
        if source_paths is not None:
            prepared={}
            input_folder=self.base/'input';input_folder.mkdir(parents=True,exist_ok=True)
            for angle,path in images.items():
                name='studio-view-'+uuid.uuid4().hex+'.png'
                shutil.copy2(path,input_folder/name);prepared[angle]=name
            images=prepared
        paint_name=images.get('front')
        if source_paths is not None and color_source and Path(color_source)!=Path(source_paths['front']):
            paint_name='studio-color-'+uuid.uuid4().hex+Path(color_source).suffix
            shutil.copy2(color_source,self.base/'input'/paint_name)
        selected_mesh=self.mesh
        front_name=self.input_names.get('front') if source_paths is None else None
        self.event=cancel_event if cancel_event is not None else threading.Event()
        self.event.clear()
        if use_hi3d:
            from hi3d_refinement import require_setup
            require_setup(self.app, {'use_hi3d': True})
        units=(1 if mode=='generate' else 0)+int(use_hi3d)+int(optimize)+int((texture or use_supra or use_paint or use_gameasset) and mode!='repair')+(1 if repair or mode=='repair' else 0)
        self.state=job_state if job_state is not None else {}
        if job_state is not None:self.state.clear()
        if texture and mode!='repair':self.state['profile_key']=f'pixel:{mode}:{backend}:{views}:{resolution}:{steps}'
        self.state.update(running=True,message='Queued',pipeline_units=units,result=None,preview_model=None,
                          production_plan=options.get('production_plan'),production_measurements=None,
                          started_at=0,finished_at=0,tool_mode=mode,printing=bool(options.get('printing')))
        if source_paths is not None:
            self.state.update(retry_image=source_paths.get('front'),retry_color=color_source,retry_views=dict(source_paths),retry_model=model,
                              retry_settings=options.get('retry_settings',{}),retry_description=options.get('name') or '3D model')
        def task():
            phase=0
            mesh=selected_mesh
            from generation_records import link_mesh_variant
            related=None
            reference=self.base/'input'/paint_name if paint_name else None
            generator=getattr(self,'mesh_generator',None)
            try:
                result=None
                if mode=='generate':
                    if model.endswith('-gguf'):
                        mesh_steps=max(4,min(50,int(options.get('mesh_steps',steps))))
                        self.ready();schema=requests.get('http://127.0.0.1:8190/object_info',timeout=30).json()
                        graph=gguf_graph(schema,images,model,steps=mesh_steps,generate_texture=not (texture or use_supra or use_paint or use_gameasset),
                                         resolution=options.get('mesh_resolution','512'),preset=options.get('mesh_preset','Balanced'),color_image=paint_name);port=8190
                    else:
                        self.native();port=8188
                        if len(images)>1:
                            if model!='pixal':raise ValueError('Use TRELLIS GGUF for supplied multiview conditioning. Native TRELLIS supports a single image in this app.')
                            if len(images)!=4:raise ValueError('Native Pixal multiview requires all four views.')
                            from template_service import Templates
                            from multiview_inputs import compose,ORDER
                            t=Templates(self.app,self.queue,self.native,self.namer);entry=next(e for e in t.entries if 'pixal3d_multi_views' in e.get('template',''));sheet=compose([self.base/'input'/images[v] for v in ORDER],self.app/'generated/inputs');fields=t.fields(entry['id']);t.upload(entry['id'],next(f['id'] for f in fields if not f.get('view')),sheet);graph=t.graph(entry)
                        else:
                            from three_graph import build
                            graph=build(images['front'],model=model)
                    if model.endswith('-gguf') or len(images)==1:
                        from workflow_editor import updated_graph
                        graph=updated_graph(self.app,model,graph,builtin_only=options.get('builtin_only') is True)
                    self.state['message']='Generating the 3D mesh…';result=self.execute(graph,port,phase);phase+=1
                    if model=='trellis-gguf' and len(images)>1:
                        from workspace_assets import is_box_mesh
                        if is_box_mesh(result):
                            raise RuntimeError('TRELLIS.2 exported a bounding box instead of the subject. Try centered photos of the same object with consistent scale and clearly visible silhouettes.')
                    mesh='3d/pixel-generated-'+uuid.uuid4().hex+'.glb';target=self.base/'input'/mesh;target.parent.mkdir(exist_ok=True);shutil.copy2(result,target)
                    title=options.get('name') or front_name or '3D model'
                    if options.get('auto_name') or not options.get('name'):
                        title=subject_name(self.base/'input'/images['front'],title)
                    generator=generator_label(model,len(images)>1)
                    original=record(self.namer(result,title,'models'),generator,app=self.app,reference=reference)
                    related=original
                    self.state.update(original_mesh_result=str(original),generator_model=generator)
                    requests.post(f'http://127.0.0.1:{port}/free',json={'unload_models':True,'free_memory':True},timeout=30)
                if optimize:
                    result=finish_mesh(self.app,result,{'simplify_print_mesh':True,'print_target_triangles':print_target},self.event,self.state)
                    if related:
                        related=record(link_mesh_variant(self.app,result,related),generator,app=self.app,reference=reference)
                    phase+=1
                    if texture or repair:
                        shutil.copy2(result,self.base/'input'/mesh)
                if use_hi3d:
                    from hi3d_refinement import refine
                    base_mesh=(result if optimize else original) if mode=='generate' else self.base/'input'/mesh
                    color={'preserve_color':False} if texture or use_supra or use_paint or use_gameasset else {}
                    result=refine(self.app,base_mesh,reference,self.state,self.event,phase,**color)
                    if mode=='texture':
                        saved_refinement=self.namer(result,options.get('name') or 'Hi3D refined mesh','models')
                        if result!=saved_refinement:result.unlink(missing_ok=True)
                        result=saved_refinement
                    if related:link_mesh_variant(self.app,result,related)
                    related=record(result,generator,app=self.app,reference=reference)
                    if optimize:
                        from mesh_output import triangle_count
                        if (triangle_count(result) or 0)>print_target:
                            result=finish_mesh(self.app,result,{'simplify_print_mesh':True,'print_target_triangles':print_target},self.event,self.state)
                            related=record(link_mesh_variant(self.app,result,related),generator,app=self.app,reference=reference)
                    phase += 1
                    self.state['refined_mesh_result'] = str(result)
                    if texture or repair:
                        mesh = '3d/pixel-hi3d-' + uuid.uuid4().hex + '.glb'
                        shutil.copy2(result, self.base/'input'/mesh)
                if texture and mode!='repair':
                    self.state['message'] = 'Applying UltraTex to the Hi3D-refined mesh…' if use_hi3d else 'UltraTex is painting the calibrated texture views…'
                    appearance={key:options[field] for key,field in [('front','texture_front'),('matte','texture_matte'),('view_resolution','ultratex_view_resolution')] if field in options}
                    result=self.texture_mesh(mesh,paint_name,views,resolution,steps,backend,phase,**appearance);phase+=1
                    mesh='3d/pixel-textured-'+uuid.uuid4().hex+'.glb';shutil.copy2(result,self.base/'input'/mesh)
                if use_supra:
                    from supratex_windows import texture as paint_supra
                    result=paint_supra(self.app,result or self.base/'input'/mesh,reference,options,self.state,self.event)
                    phase+=1
                    if repair:
                        mesh='3d/pixel-supra-'+uuid.uuid4().hex+'.glb';shutil.copy2(result,self.base/'input'/mesh)
                if use_gameasset:
                    from gameasset_tex import texture as paint_gameasset
                    result=paint_gameasset(self.app,result or self.base/'input'/mesh,reference,options,self.state,self.event)
                    phase+=1
                    if repair:
                        mesh='3d/pixel-gameasset-'+uuid.uuid4().hex+'.glb';shutil.copy2(result,self.base/'input'/mesh)
                if use_paint:
                    from paint_windows import texture as paint_mesh
                    result=paint_mesh(self.app,result or self.base/'input'/mesh,reference,options,self.state,self.event)
                    phase+=1
                    if repair:
                        mesh='3d/pixel-painted-'+uuid.uuid4().hex+'.glb';shutil.copy2(result,self.base/'input'/mesh)
                if repair or mode=='repair':
                    self.ready();schema=requests.get('http://127.0.0.1:8190/object_info',timeout=30).json();self.state['message']='Running PixelArtistry watertight voxel repair. Texture changes are possible.';result=self.execute(print_graph(schema,mesh),8190,phase)
                if result is None:raise ValueError('Choose at least one operation.')
                if mode=='generate':
                    saved=record(self.namer(result,title,'models'),generator,app=self.app,reference=reference) if texture or use_supra or use_paint or use_gameasset or repair or use_hi3d or optimize else original
                elif mode=='texture' and use_hi3d and not (texture or use_supra or use_paint or use_gameasset or repair):
                    saved=result
                else:
                    saved=self.namer(result,options.get('name') or 'PixelArtistry result','models')
                    if mode=='texture':record(saved,generator,app=self.app,reference=reference)
                if related:link_mesh_variant(self.app,saved,related)
                self.state.update(result=str(saved),url=saved.relative_to(self.app).as_posix(),message='Model ready. Review it and choose Save.')
            except Cancelled:self.state['message']='PixelArtistry task canceled.'
            except Exception as e:
                refined = self.state.get('refined_mesh_result')
                fallback = refined or self.state.get('original_mesh_result')
                self.state['message'] = 'PixelArtistry failed: ' + str(e)
                if fallback and Path(fallback).is_file():
                    self.state.update(result=fallback, preview_model=fallback, url=Path(fallback).relative_to(self.app).as_posix())
                    self.state['message'] += ' The Hi3D-refined mesh is available in the preview.' if refined else ' The original mesh is available in the preview.'
            finally:
                self.state.pop('engine_waiting',None)
                if self.process is not None:
                    from job_control import stop_process
                    stop_process(self.process)
                    self.process=None
                elif (mode!='texture' or texture or repair) and not self.event.is_set():
                    try:requests.post('http://127.0.0.1:8190/free',json={'unload_models':True,'free_memory':True},timeout=10)
                    except requests.RequestException:pass
        title={'generate':'Image to 3D','texture':'Texture existing model','repair':'Repair existing model'}[mode]
        from engine_policy import declare
        declare(self.state,'external',model)
        self.queue.submit(queue_key,title,task,self.state,self.event);return 'Added to Tasks.'
    def cancel(self):
        self.event.set()
        if self.queue.cancel_queued('pixel',self.event):return 'Queued task removed.'
        port=self.state.get('port');ident=self.state.get('prompt_id')
        event=self.event
        if port and ident and self.process is None:
            def interrupt():
                from comfy_cancel import cancel_prompt
                owned=lambda:self.event is event and event.is_set() and self.state.get('prompt_id')==ident
                outcome=cancel_prompt(self.app,port,ident,owned=owned)
                if outcome=='active-unverified' and owned():self.state['message']='Stopped waiting for this task. The unverified backend prompt may finish.'
            threading.Thread(target=interrupt,daemon=True).start()
        return 'Cancel requested.'



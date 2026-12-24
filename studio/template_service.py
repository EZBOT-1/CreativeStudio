"""Queued local ComfyUI templates, with per-workflow uploads and previews."""
from pathlib import Path
import json,time,threading,shutil,uuid,requests
from template_graph import compile_workflow, SPLAT_WORKFLOWS
from comfy_progress import Progress, comfy_failure, prompt_history
from job_control import Cancelled
class Templates:
    def __init__(self,app,queue,ready,namer=None):
        self.app=Path(app);self.root=self.app.parent;self.queue=queue;self.ready=ready;self.entries=json.loads((self.app/'assets/comfy-catalog.json').read_text(encoding='utf-8'));self.uploads={};self.state={'running':False,'message':'Ready','started_at':0,'finished_at':0};self.event=threading.Event()
        from free_models import eligible
        self.entries=[e for e in self.entries if eligible(e)]
        self.namer=namer
    def port(self,entry):return 8190 if entry.get('pixel_runtime') else 8188
    def ready_entry(self,entry,event=None):
        if entry.get('pixel_runtime'):
            from pixel_service import Pixel
            if not hasattr(self,'pixel_engine'):self.pixel_engine=Pixel(self.app,self.queue,self.ready,self.namer,None)
            self.pixel_engine.event=event if event is not None else self.event;self.pixel_engine.ready()
        else:self.ready()
    def get(self,ident):return next(e for e in self.entries if e['id']==ident)
    def graph(self,entry,prompt=None,settings=None,uploaded=None,*,builtin_only=False):
        uploaded=self.uploads.get(entry['id'],{}) if uploaded is None else uploaded
        workflow=json.loads((self.app/'assets/workflows'/entry['template']).read_text(encoding='utf-8'));schema=requests.get(f'http://127.0.0.1:{self.port(entry)}/object_info',timeout=30).json()
        if prompt is not None and (settings or {}).get('print_mode'):prompt+=' Solid printable design, thick connected parts, stable base, no tiny or floating pieces, minimal overhangs.'
        from workflow_editor import saved_workflow
        saved=None if builtin_only else saved_workflow(self.app,entry['id'])
        if saved:
            workflow=saved['prompt']
            if entry['id'] in SPLAT_WORKFLOWS and not (settings or {}).get('triposplat',{}).get('extract_mesh',True):
                workflow.pop('67',None)
        elif entry['id'] in SPLAT_WORKFLOWS:
            from template_graph import configure_triposplat
            configure_triposplat(workflow,settings or {},entry['id'])
        graph=compile_workflow(workflow,schema,prompt,uploaded,settings)
        if entry['id']=='nemotron-labs-image-30b-a3b':
            from nemotron_image_setup import configure_gpu_split, select_weights
            select_weights(graph,schema,entry['template_files'])
            if prompt is not None:
                configure_gpu_split(self.app, graph, schema)
        if (settings or {}).get('reference_input'):
            if entry['id'] not in {'pixel-image-klein-fp8','pixel-image-klein-gguf'}:raise ValueError('This workflow does not accept a reference image.')
            from image_edit import flux_reference
            flux_reference(graph,settings['reference_input'],settings['width'],preserve=settings.get('reference_preserve_structure') is True,schema=schema)
        if 'pixal3d_multi_views' in entry['template'] and uploaded:
            from PIL import Image
            name=next(iter(uploaded.values()));path=self.root/'ComfyUI_windows_portable/ComfyUI/input'/name
            with Image.open(path) as image:width,height=image.size
            crops=sorted([n for n in graph.values() if n['class_type']=='ImageCropV2'],key=lambda n:n['inputs'].get('crop_region',{}).get('x',0))
            for index,node in enumerate(crops):node['inputs']['crop_region']={'x':round(index*width/4),'y':0,'width':round(width/4),'height':height}
        return graph
    def fields(self,ident,*,builtin_only=False):
        entry=self.get(ident);self.ready_entry(entry);graph=self.graph(entry,builtin_only=builtin_only);rows=[]
        for key,node in graph.items():
            kind=node['class_type']
            if kind in {'LoadImage','LoadVideo','LoadAudio','VHS_LoadVideo'}:
                rows.append({'id':key,'kind':'image' if kind=='LoadImage' else 'audio' if kind=='LoadAudio' else 'video','label':node.get('_meta',{}).get('title',kind),'required':key!='studio-reference','has_upload':not builtin_only and key in self.uploads.get(ident,{})})
        if 'pixal3d_multi_views' in entry['template']:
            for row in list(rows):
                if row['kind']=='image':
                    row['label']='Four-view sheet (columns, rows, or 2×2)'
                    rows.extend({'id':row['id']+'|'+view,'kind':'image','label':view.title()+' view','view':view} for view in ('front','back','left','right'))
        if entry['category']=='3D' and not any(r['kind']=='image' for r in rows):rows.append({'id':'_ultratex_reference','kind':'image','label':'UltraTex reference image (optional)'})
        return rows
    def upload(self,ident,key,path):
        entry=self.get(ident);source=Path(path);base=self.root/'ComfyUI_windows_portable/ComfyUI/input';base.mkdir(parents=True,exist_ok=True)
        if 'pixal3d_multi_views' in entry['template']:
            from multiview_inputs import compose,from_sheet,ORDER
            views=getattr(self,'view_uploads',{});self.view_uploads=views;group=views.setdefault(ident,{})
            if '|' in key:
                root,view=key.split('|',1)
                if view not in ORDER:raise ValueError('Unknown multiview input')
                self.uploads.setdefault(ident,{}).pop(root,None)
                cached=self.app/'generated/inputs'/(uuid.uuid4().hex+'.png');cached.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,cached);group[view]=str(cached)
                if all(v in group for v in ORDER):
                    sheet=compose([group[v] for v in ORDER],self.app/'generated/inputs');self._store_upload(ident,root,sheet,base)
                preview=self._store_upload(ident,key,source,base,register=False);preview['message']=str(len(group))+'/4 views prepared. Column order: front, left, back, right.';return preview
            group.clear();source=from_sheet(source,self.app/'generated/inputs')
        return self._store_upload(ident,key,source,base)
    def _store_upload(self,ident,key,source,base,register=True):
        name='studio-input-'+uuid.uuid4().hex+source.suffix;shutil.copy2(source,base/name)
        if register:self.uploads.setdefault(ident,{})[key]=name
        return {'name':source.name,'input_name':name,'url':'http://127.0.0.1:8188/view?type=input&filename='+name}
    def start(self,ident,prompt,settings=None,state_override=None,event_override=None,queue_key='templates',keep_inputs=False,reference_path=None,color_source=None,*,builtin_only=False):
        if self.state['running']:return 'A template job is already running or queued.'
        entry=self.get(ident);base=self.root/'ComfyUI_windows_portable/ComfyUI'
        from mesh_texturing import extra_stages, require_setup
        finish_stages = extra_stages(settings) if entry['category']=='3D' else 0
        if finish_stages:
            require_setup(self.app,settings)
        extract_mesh=(settings or {}).get('triposplat',{}).get('extract_mesh',True)
        if (settings or {}).get('use_hi3d') and entry['id'] in SPLAT_WORKFLOWS and not extract_mesh:
            raise ValueError('Choose a mesh workflow to use Hi3D 1.0. Gaussian splats have no triangle mesh to refine.')
        from model_storage import managed_folder
        models=managed_folder(self.app,'ComfyUI_windows_portable/ComfyUI/models')
        if ident=='nemotron-labs-image-30b-a3b':
            from nemotron_image_setup import nodes_ready, require_memory
            if not nodes_ready(self.root):
                raise ValueError('Install Nemotron in Manage Models before generating.')
            require_memory(self.app)
        missing=[f['destination_name'] for f in entry['template_files'] if not (models/f['directory']/f['destination_name']).is_file()]
        if missing:raise ValueError('Install this workflow in the model library first. Missing: '+', '.join(missing[:5]))
        if 'pixal3d_multi_views' in entry['template'] and not self.uploads.get(ident):raise ValueError('Add a four-view sheet or all four separate views first.')
        if event_override is not None:self.event=event_override
        uploaded={} if builtin_only else dict(self.uploads.get(ident,{}) if keep_inputs else self.uploads.pop(ident,{}))
        if not keep_inputs and not builtin_only:getattr(self,'view_uploads',{}).pop(ident,None)
        run_event=self.event
        run_event.clear();state=state_override if state_override is not None else {};state.update(running=True,message='Queued',started_at=0,finished_at=0,pipeline_units=1+finish_stages,result=None,url=None,preview_model=None,reference_url=None,splat_url=None,triangles=None,model_id=ident,port=self.port(entry),image_generation=entry['category']=='Images');self.state=state
        def task():
            progress=None
            try:
                state.update(generation_stage='Starting local engine', generation_detail='Checking the workflow and installed model files')
                if builtin_only:self.ready_entry(entry,run_event)
                else:self.ready_entry(entry)
                if ident=='nemotron-labs-image-30b-a3b':
                    response=requests.get('http://127.0.0.1:8188/object_info/NemotronImageGenerate',timeout=10)
                    if not response.ok or 'NemotronImageGenerate' not in response.json():
                        raise RuntimeError('Restart the image engine in Settings to load the installed Nemotron nodes.')
                if builtin_only:graph=self.graph(entry,prompt,settings,uploaded,builtin_only=True)
                else:graph=self.graph(entry,prompt,settings,uploaded)
                if reference_path is not None:
                    slots=[key for key,node in graph.items() if node['class_type']=='LoadImage']
                    if len(slots)>1 or 'pixal3d_multi_views' in entry['template'] or not slots and entry['category']=='3D':
                        raise ValueError('Open this model’s Studio workflow to fill its required inputs.')
                    if slots:
                        folder=base/'input';folder.mkdir(parents=True,exist_ok=True)
                        uploaded[slots[0]]=self._store_upload(ident,slots[0],Path(reference_path),folder,register=False)['input_name']
                        graph[slots[0]]['inputs']['image']=uploaded[slots[0]]
                for key,node in graph.items():
                    if node['class_type'] in {'LoadImage','LoadVideo','LoadAudio','VHS_LoadVideo'} and key not in uploaded and key!='studio-reference':raise ValueError('Add the required '+node.get('_meta',{}).get('title',node['class_type'])+' input first.')
                state['mesh_generation_preview']=entry['category']=='3D' and any(n['class_type']=='TripoSplatSamplingPreview' for n in graph.values());
                from gpu_distribution import configure_sampling
                graph = configure_sampling(self.app, graph, self.port(entry))
                progress=Progress(state,self.port(entry));progress.set_graph(graph);r=requests.post(f'http://127.0.0.1:{self.port(entry)}/prompt',json={'prompt':graph,'client_id':progress.client},timeout=60)
                if not r.ok:raise RuntimeError(str(r.json())[:1800])
                prompt_id=r.json()['prompt_id'];state.update(prompt_id=prompt_id,message='Generating '+entry['name']+'…')
                endpoint=f'http://127.0.0.1:{self.port(entry)}'
                data=prompt_history(endpoint,prompt_id,state,run_event,timeout=7200)
                if data.get('status',{}).get('status_str')=='error':
                    # ComfyUI can save the original splat before the mesh branch fails.
                    if entry['id']!=SPLAT_WORKFLOWS[0] or '51' not in data.get('outputs',{}):
                        raise RuntimeError(comfy_failure(data))
                state.update(generation_stage='Finishing',generation_detail='Saving result in Creative Studio')
                if state['image_generation']:
                    state.update(overall_percent=None,stage_percent=None)
                candidates=[]
                def walk(value):
                    if isinstance(value,dict):
                        if isinstance(value.get('filename'),str):candidates.append(base/'output'/value.get('subfolder','')/value['filename'])
                        for v in value.values():walk(v)
                    elif isinstance(value,list):
                        for v in value:walk(v)
                    elif isinstance(value,str) and Path(value).suffix.lower() in {'.mp4','.webm','.mov','.glb','.spz','.ply','.splat'}:candidates.append(Path(value) if Path(value).is_absolute() else base/'output'/value)
                walk(data.get('outputs',{}));sources=[p.resolve() for p in candidates if p.resolve().is_relative_to((base/'output').resolve()) and p.is_file()]
                if not sources:raise RuntimeError('The workflow did not return a saved result.')
                source=next((p for p in sources if p.suffix.lower() in {'.mp4','.webm','.mov','.glb','.spz','.splat'}),sources[0])
                splat_workflow=entry['id'] in SPLAT_WORKFLOWS
                splat_result=None
                mesh_result=False
                if splat_workflow:
                    outputs=data.get('outputs',{})
                    def branch_source(output_id, extensions):
                        candidates.clear()
                        walk(outputs.get(output_id, {}))
                        return next((p.resolve() for p in candidates if p.suffix.lower() in extensions
                                     and p.resolve().is_relative_to((base/'output').resolve()) and p.is_file()),None)
                    splat_source=branch_source('51',{'.spz','.splat','.ksplat','.ply'})
                    mesh_source=branch_source('67',{'.glb'}) if extract_mesh else None
                    mesh_failed=extract_mesh and not mesh_source
                    source=mesh_source or splat_source
                    mesh_result=bool(mesh_source)
                    if source is None:
                        raise RuntimeError('The splat workflow did not return a saved SPZ or GLB file.')
                if self.namer is None:raise RuntimeError('The app asset-saving service is unavailable.')
                title=prompt or entry['name']
                if entry['category']=='3D':
                    from mesh_output import record, subject_name, presentation
                    reference=next((base/'input'/v for v in uploaded.values() if Path(v).suffix.lower() in {'.png','.jpg','.jpeg','.webp'}),None)
                    if color_source is not None:reference=Path(color_source)
                    title=subject_name(reference,title)
                if entry['category']=='Images' and (settings or {}).get('reference_preserve_structure') is True:
                    from image_edit import check_preserved_edit
                    from PIL import Image
                    reference_file=Path(settings.get('reference_input',''))
                    if reference_file.name!=str(reference_file) or not reference_file.name.startswith('studio-edit-'):
                        raise ValueError('Missing validated edit reference.')
                    with Image.open(base/'input'/reference_file.name) as original,Image.open(source) as edited:
                        check_preserved_edit(original,edited)
                result=self.namer(source,title,'videos' if entry['category']=='Video' else 'images' if entry['category']=='Images' else 'models')
                if splat_workflow and splat_source:
                    splat_result=self.namer(splat_source,title,'models') if mesh_result else result
                    record(splat_result,entry['name'],app=self.app,reference=reference)
                if entry['category']=='3D' and (settings or {}).get('use_hi3d') and (result.suffix.lower()!='.glb' or splat_workflow and not mesh_result):
                    raise ValueError('Hi3D 1.0 needs a triangle mesh in GLB format.')
                if entry['category']=='3D' and result.suffix.lower()=='.glb' and (not splat_workflow or mesh_result):
                    from mesh_texturing import apply as texture_mesh
                    record(result,entry['name'],app=self.app,reference=reference)
                    progress.close()
                    progress=None
                    result=texture_mesh(self.app,result,reference,settings,state,run_event)
                if entry['category']=='3D':
                    record(result,entry['name'],app=self.app,reference=reference)
                    state.update(presentation(self.app,result),generator_model=entry['name'])
                    state['preview_model']=str(result) if result.suffix.lower()=='.glb' else None
                if splat_result and splat_result!=result:
                    from generation_records import link_mesh_variant
                    link_mesh_variant(self.app,splat_result,result)
                    state['splat_url']=splat_result.relative_to(self.app).as_posix()
                message='Ready. GLB mesh and Gaussian splat saved.' if splat_result and mesh_result else 'Ready. Review the result and choose Save.'
                if splat_workflow and mesh_failed:
                    message='Gaussian splat saved. No GLB mesh was produced.'
                state.update(result=str(result),url=result.relative_to(self.app).as_posix(),message=message,kind='image' if entry['category']=='Images' else 'video' if result.suffix.lower() in {'.mp4','.webm','.mov'} else 'splat' if splat_workflow and not mesh_result else 'model');return
            except Cancelled:state['message']='Generation canceled.'
            except Exception as error:state['message']='Generation failed: '+str(error)
            finally:
                if progress:progress.close()
        state['owner_queue_key']=queue_key
        self.queue.submit(queue_key,entry['name'],task,state,run_event);return 'Added to Tasks.'
    def cancel_phone_workflow(self,key):
        # An independent phone API instance shares the desktop queue. Match both
        # its own state and its unique key; never cancel a generic desktop slot.
        if (not isinstance(key,str) or not key.startswith('phone-workflow:')
                or self.state.get('owner_queue_key')!=key or not self.state.get('running')):
            return 'No phone workflow is running.'
        self.event.set()
        if self.queue.cancel_queued(key):
            return 'Queued phone workflow canceled.'
        # Do not send a global Comfy interrupt: a different prompt can become
        # active while this request is being handled.
        return 'Stopped waiting for this phone workflow. An active engine prompt may finish.'
    def cancel(self):
        if str(self.state.get('owner_queue_key','')).startswith('director:'):
            return 'Cancel this reviewed shot from Director Studio or its own task.'
        self.event.set()
        if self.queue.cancel_queued('templates'):return 'Queued task canceled.'
        ident=self.state.get('prompt_id')
        if ident:
            q=requests.get(f"http://127.0.0.1:{self.state.get('port',8188)}/queue",timeout=5).json()
            if any(row[1]==ident for row in q.get('queue_running',[])):requests.post(f"http://127.0.0.1:{self.state.get('port',8188)}/interrupt",json={},timeout=5)
        return 'Cancel requested.'

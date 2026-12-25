from pathlib import Path



import os, sys, threading, requests, webview, shutil, time, uuid, subprocess, socket, hashlib



from save_locations import downloads



APP_DIR=Path(sys.executable).resolve().parent if getattr(sys,'frozen',False) else Path(__file__).resolve().parent



sys.path.insert(0,str(APP_DIR))



from three_graph import build as build_3d,build_hunyuan



from job_control import Cancelled, run as run_job



from gpu_queue import GPUQueue



from comfy_progress import Progress, comfy_failure



from hardware import HardwareMonitor



gpu_tasks=GPUQueue()



hardware=HardwareMonitor(APP_DIR)







from model_storage import managed_folder



root = APP_DIR.parent



os.environ['CREATIVE_STUDIO_HOME']=str(root)



comfy = root / 'ComfyUI_windows_portable' / 'ComfyUI' / 'models'



from backend_status import BackendStatus



_live_backend_status=BackendStatus()



service_processes = {}


from vram_release import VramManager
gpu_tasks.memory_manager=VramManager(APP_DIR,lambda port:service_processes.get(port),
    extra_busy=lambda:bool(globals().get('state',{}).get('running')))



service_gpu_environment = {}



service_start_lock = threading.Lock()



shutdown_requested=threading.Event()



def start_service(port, args, cwd, extra_env=None):



    try:



        with socket.create_connection(('127.0.0.1',port),timeout=1):



            return



    except OSError:



        pass



    env=os.environ.copy()



    if extra_env:



        env.update(extra_env)



    logs=APP_DIR/'logs';logs.mkdir(parents=True,exist_ok=True)



    from worker_environment import isolated_python_environment
    env=isolated_python_environment(env)

    with (logs/f'engine-{port}.log').open('a',encoding='utf-8') as output:



        return subprocess.Popen([str(x) for x in args],cwd=str(cwd),env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),stdout=output,stderr=subprocess.STDOUT)







def ollama_store():



    from model_storage import managed_folder



    return managed_folder(APP_DIR, 'Ollama/models')











def ollama_executable():



    from ollama_upgrade import executable



    return executable(root)











def start_services(only=None):



    ollama = ollama_executable()



    py=root/'Chatterbox/runtime2/python.exe'



    music_runtime=root/'ACE-Step-1.5-main/.venv/Scripts'



    music_exe=music_runtime/'acestep.exe'



    music_launcher=[music_exe] if music_exe.is_file() else [



        music_runtime/'python.exe','-E','-s','-X','utf8','-m','acestep.acestep_v15_pipeline']



    candidates=[



      (7864,[py,root/'Qwen3TTS/qwen_gui.py'],root/'Qwen3TTS',{'GRADIO_SERVER_PORT':'7864','GRADIO_ANALYTICS_ENABLED':'False'}),



      (7865,[*music_launcher,'--port','7865','--server-name','127.0.0.1','--language','en'],root/'ACE-Step-1.5-main',{'HF_HOME':str(managed_folder(APP_DIR,'ACE-Step-1.5-main/models-cache')),'ACESTEP_CHECKPOINTS_DIR':str(managed_folder(APP_DIR,'ACE-Step-1.5-main/checkpoints'))}),



      (8188,[root/'ComfyUI_windows_portable/python_embeded/python.exe' if (root/'ComfyUI_windows_portable/python_embeded/python.exe').is_file() else root/'Runtimes/comfy/Scripts/python.exe',APP_DIR/'comfy_launch.py'],root/'ComfyUI_windows_portable/ComfyUI',{}),



      (11435,[ollama,'serve'],ollama.parent,{'OLLAMA_HOST':'127.0.0.1:11435','OLLAMA_MODELS':str(ollama_store())})]



    for port,args,cwd,env in candidates:



        if only is not None and port != only: continue



        with service_start_lock:



            if shutdown_requested.is_set():return



            from gpu_distribution import comfy_environment, gpu_tab, ollama_environment, primary_cuda_environment



            if port==8188:



                placement=comfy_environment(APP_DIR)
                # Only a pinned, validated isolated supplement replaces the
                # interpreter for newly launched, app-owned ComfyUI processes.
                from gameasset_triton import runtime_executable
                triton_python=runtime_executable(APP_DIR)
                if triton_python:
                    args=[triton_python,*args[1:]]
                    env={**env,'TRITON_CACHE_DIR':str(triton_python.parent.parent/'triton-cache'),
                         'TORCHINDUCTOR_CACHE_DIR':str(triton_python.parent.parent/'torchinductor-cache')}



            elif port==11435:



                placement=ollama_environment(APP_DIR)



            else:



                placement=primary_cuda_environment(app=APP_DIR)



            process=service_processes.get(port)



            if (gpu_tab.get() and process is not None and process.poll() is None



                    and service_gpu_environment.get(port)!=placement):



                if port==8188:



                    queued=requests.get('http://127.0.0.1:8188/queue',timeout=4).json()



                    if queued.get('queue_running') or queued.get('queue_pending'):



                        raise RuntimeError('Wait for ComfyUI to finish before switching its GPU.')



                from job_control import stop_process



                stop_process(process)



                process.wait(timeout=15)



            if process is not None and process.poll() is None:



                if only is not None:return process



                continue



            if not args[0].is_file() or not cwd.is_dir() or (port==8188 and not (cwd/'main.py').is_file()):



                continue



            try:



                env.update(placement)



                process=start_service(port,args,cwd,env)



            except OSError as error:



                if only is not None:



                    raise RuntimeError(f'Windows could not launch the local engine on port {port}: {error}') from error



                continue



            if process is not None:



                service_processes[port]=process



                service_gpu_environment[port]=placement



            elif gpu_tab.get() and placement:



                from app_settings import load



                if load(APP_DIR)['gpu_tab_routes'].get(gpu_tab.get(),'auto')!='auto':



                    try:



                        with socket.create_connection(('127.0.0.1',port),timeout=1):pass



                    except OSError:pass



                    else:raise RuntimeError('This engine was started outside Creative Studio. Start it from Creative Studio to apply your GPU choice.')



            if only is not None:return process



def hf(repo, path):



    return f'https://huggingface.co/{repo}/resolve/main/{path}?download=true'



shared = [



 ('Comfy-Org/TRELLIS.2', 'vae/trellis_2_shape_vae_bf16.safetensors', 1095844024),



 ('Comfy-Org/TRELLIS.2', 'vae/trellis_2_texture_vae_bf16.safetensors', 948461364),



 ('Comfy-Org/Pixal3D', 'clip_vision/dino_v3_L_naf_fp32.safetensors', 1215214176),



 ('Comfy-Org/BiRefNet', 'background_removal/birefnet.safetensors', 444473596),



 ('Comfy-Org/MoGe', 'geometry_estimation/moge_2_vitl_normal_fp16.safetensors', 661859924),



]



groups = {



 'image': ('SDXL image model', [('stabilityai/stable-diffusion-xl-base-1.0', 'sd_xl_base_1.0.safetensors', 6938078334, comfy / 'checkpoints' / 'sdxl-base.safetensors')]),



 'pixal': ('Pixal3D image to 3D', [(repo, path, size, comfy / path) for repo,path,size in shared + [('Comfy-Org/Pixal3D','diffusion_models/pixal3d_int8_convrot.safetensors',5584555824)]]),



 'trellis': ('TRELLIS.2 image to 3D', [(repo, path, size, comfy / path) for repo,path,size in shared + [('Comfy-Org/TRELLIS.2','diffusion_models/trellis_2_int8_convrot.safetensors',5253048192)]]),



 'llm': ('Qwen3 4B assistant', [('Qwen/Qwen3-4B-GGUF','Qwen3-4B-Q4_K_M.gguf',2497280256,root / 'Qwen3-4B-Q4_K_M.gguf')]),



}



def model_group(repo, destination, entries):



    return [(repo, path, size, root / destination / path) for path, size in entries]



groups['voice_qwen'] = ('Qwen3 voice cloning', model_group('Qwen/Qwen3-TTS-12Hz-1.7B-Base','Qwen3TTS/model',[



 ('config.json',4494),('generation_config.json',245),('merges.txt',1671839),('model.safetensors',3857413744),('preprocessor_config.json',127),('speech_tokenizer/config.json',2336),('speech_tokenizer/configuration.json',76),('speech_tokenizer/model.safetensors',682293092),('speech_tokenizer/preprocessor_config.json',234),('tokenizer_config.json',7344),('vocab.json',2776833)]))



groups['voice_breeze'] = ('Breeze TTS 2 (non-commercial license)', model_group('BreezeBlue/Breeze-TTS-2','BreezeTTS2/model',[



 ('audio_tokenizer/config.json',2336),('audio_tokenizer/configuration.json',76),('audio_tokenizer/model.safetensors',682293092),('audio_tokenizer/preprocessor_config.json',234),('config.json',10161),('generation_config.json',251),('model-00001-of-00002.safetensors',4961989890),('model-00002-of-00002.safetensors',2004567152),('model.safetensors.index.json',109004),('special_tokens_map.json',886),('tokenizer.json',33386945),('tokenizer_config.json',1157960)]))



groups['music'] = ('ACE-Step music generation', model_group('ACE-Step/Ace-Step1.5','ACE-Step-1.5-main/checkpoints',[



 ('Qwen3-Embedding-0.6B/added_tokens.json',707),('Qwen3-Embedding-0.6B/chat_template.jinja',4116),('Qwen3-Embedding-0.6B/config.json',1359),('Qwen3-Embedding-0.6B/merges.txt',1671853),('Qwen3-Embedding-0.6B/model.safetensors',1191586416),('Qwen3-Embedding-0.6B/special_tokens_map.json',613),('Qwen3-Embedding-0.6B/tokenizer.json',11423705),('Qwen3-Embedding-0.6B/tokenizer_config.json',5404),('Qwen3-Embedding-0.6B/vocab.json',2776833),('acestep-5Hz-lm-1.7B/added_tokens.json',2217787),('acestep-5Hz-lm-1.7B/chat_template.jinja',4168),('acestep-5Hz-lm-1.7B/config.json',1385),('acestep-5Hz-lm-1.7B/merges.txt',1671853),('acestep-5Hz-lm-1.7B/model.safetensors',3708521528),('acestep-5Hz-lm-1.7B/special_tokens_map.json',1824199),('acestep-5Hz-lm-1.7B/tokenizer.json',24321939),('acestep-5Hz-lm-1.7B/tokenizer_config.json',14072925),('acestep-5Hz-lm-1.7B/vocab.json',2776833),('acestep-v15-turbo/config.json',1968),('acestep-v15-turbo/configuration_acestep_v15.py',13130),('acestep-v15-turbo/model.safetensors',4787825604),('acestep-v15-turbo/modeling_acestep_v15_turbo.py',96036),('acestep-v15-turbo/silence_latent.pt',3841215),('config.json',1968),('vae/config.json',425),('vae/diffusion_pytorch_model.safetensors',337431388)]))



for key,label,repo,path,size in [



 ('dream8','DreamShaper 8 LCM — fast illustration','Lykon/DreamShaper','DreamShaper8_LCM.safetensors',2133804992),



 ('dreamxl','DreamShaper XL Turbo — artistic','Lykon/DreamShaper','DreamShaperXL_Turbo_SFWdpmppSde_half_pruned.safetensors',6939220250),



 ('sdxlturbo','SDXL Turbo — fast images (non-commercial)','stabilityai/sdxl-turbo','sd_xl_turbo_1.0_fp16.safetensors',6938081905),



 ('sdturbo','SD Turbo — fast images (non-commercial)','stabilityai/sd-turbo','sd_turbo.safetensors',5214561328),



 ('refiner','SDXL Refiner — detail enhancement','stabilityai/stable-diffusion-xl-refiner-1.0','sd_xl_refiner_1.0.safetensors',6075981930)]:



    groups[key]=(label,[(repo,path,size,comfy/'checkpoints'/path)])



groups['rig_ai']=('UniRig automatic skeleton and skin weights',model_group('VAST-AI/UniRig','UniRig/checkpoints',[



 ('skeleton/articulation-xl_quantization_256/model.ckpt',1439617174),('skin/articulation-xl/model.ckpt',4375464854)]))



import json



for entry in json.loads((APP_DIR/'assets/catalog.json').read_text(encoding='utf-8')):



    if str(entry.get('legacy_id','')).startswith('hy3d'):



        groups[entry['legacy_id']]=(entry['name'],[(entry['repo'],f['name'],f['size'],comfy/'checkpoints'/Path(f['name']).name) for f in entry['files']])



state = {'message': 'Ready', 'running': False}



assistant_state = {'message': 'Ready', 'running': False, 'image': None, 'result': None, 'preview_model': None}



section_states = {k:dict(assistant_state,started_at=0,finished_at=0) for k in ('voice','music','image','three','assistant')}



section_save_lock=threading.Lock()



def save_sections():



    import json



    with section_save_lock:



        image=section_states['image']



        if not image.get('running') and image.get('result') and image.get('generation_meta'):



            from generation_records import save



            output=Path(image['result'])



            if output.is_file() and output.resolve().is_relative_to((APP_DIR/'generated').resolve()):



                save(output,image['generation_meta'])



        path=APP_DIR/'workspace-state.json';temporary=path.with_suffix('.tmp')



        temporary.write_text(json.dumps({k:{key:value for key,value in v.items() if key not in ('live_preview','live_preview_version')} for k,v in section_states.items()}),encoding='utf-8');temporary.replace(path)







def restore_sections():



    import json



    try:



        data=json.loads((APP_DIR/'workspace-state.json').read_text(encoding='utf-8'))



        for key,state_data in data.items():



            if key in section_states and isinstance(state_data,dict):



                # Creation drafts and previews are session-only. Files stay on disk.



                if state_data.get('running'):section_states[key].update(running=False,queued=False,message='This task was interrupted when the app closed.',finished_at=time.time())



    except (OSError,ValueError):pass







restore_sections();gpu_tasks.on_complete=save_sections



for entry in json.loads((APP_DIR/'assets/comfy-catalog.json').read_text(encoding='utf-8')) if (APP_DIR/'assets/comfy-catalog.json').is_file() else []:



    groups[entry['legacy_id']]=(entry['name'],[(f['repo'],f['name'],f['size'],comfy/f['directory']/f['destination_name']) for f in entry['template_files']])



cancel_events={k:threading.Event() for k in section_states}



download_cancel=threading.Event()







def check_cancel(section):



    if cancel_events[section].is_set():raise Cancelled('Cancelled')







def ready_engine(port,section,*,event=None):



    endpoint, expected = {



        8188: ('/system_stats', 'system'),



        11435: ('/api/version', 'version'),



    }[port]



    url=f'http://127.0.0.1:{port}{endpoint}'



    def check():



        if event is None:



            check_cancel(section)



        elif event.is_set() or shutdown_requested.is_set():



            raise Cancelled()



    check()



    from gpu_distribution import gpu_tab



    process=start_services(port) if gpu_tab.get() else None



    deadline=time.monotonic()+(300 if port==8188 else 180)



    restarted=False



    while time.monotonic()<deadline:



        check()



        try:



            response=requests.get(url,timeout=2,allow_redirects=False)



        except requests.RequestException:



            response=None



        if response is not None:



            try:



                valid=response.ok and expected in response.json()



            except (ValueError,TypeError):



                valid=False



            if valid:return



        if process is None:



            process=start_services(port)



        if process is not None and process.poll() is not None:



            code=process.returncode & 0xffffffff



            if port==8188 and not restarted and not shutdown_requested.is_set():



                restarted=True



                deadline=time.monotonic()+180



                time.sleep(1)



                check()



                process=start_services(port)



                continue



            cause={0xc0000005:'Windows memory access violation',0xc000012d:'Windows virtual memory exhausted'}.get(code,'Engine stopped')



            raise RuntimeError(f'{cause} during startup (0x{code:08X}). See logs/engine-{port}.log in the app folder.')



        if process is None:



            try:



                with socket.create_connection(('127.0.0.1',port),timeout=1):pass



            except OSError:



                if port==8188:



                    raise RuntimeError('ComfyUI is missing or incomplete. Select Install / repair ComfyUI in Tasks, then try Image to 3D again.')



                raise RuntimeError(f'The local engine on port {port} is unavailable. Install or repair it from Setup checks.')



            if response is not None:



                raise RuntimeError(f'Port {port} is occupied by a service that does not provide the expected engine API. Close that service before retrying.')



        time.sleep(1)



    raise RuntimeError(f'The local engine on port {port} did not answer its API. Open Setup checks for details.')







def voice_python():



    modern=root/'Runtimes/voice/Scripts/python.exe'



    if modern.is_file():return modern



    legacy=root/'Chatterbox/runtime2/python.exe'



    return legacy if legacy.is_file() else root/'Runtimes/voice/Scripts/python.exe'



MULTIVIEW_MINIMUM = {'pixal': 4, 'trellis-gguf': 2, 'trellis-v1': 2, 'hy3dmv': 2, 'hy3dmvturbo': 2}



PIXAL_MULTIVIEW_TEMPLATE = 'template-3d-pixal3d-multi-views'







PURPOSES = {'image':'Image generation','pixal':'Image → 3D','trellis':'Image → 3D',



 'llm':'Creative assistant','voice_qwen':'Speech / voice cloning','voice_breeze':'Expressive speech / voice cloning',



 'music':'Music / songs','dream8':'Image generation','dreamxl':'Image generation',



 'sdxlturbo':'Image generation','sdturbo':'Image generation','refiner':'Image refinement'}



PURPOSES['rig_ai']='Automatic 3D rigging'



CATALOG = {



 'rig_ai':('Rigging','Quality-focused',2,'Predict a skeleton and bind skin weights to a 3D mesh.','CUDA pipeline tested: 45-joint rig exported'),



 'sdturbo':('Images','Fast',0,'Quick previews. Use the SD Turbo workflow in advanced controls.','Not generation-tested'),



 'sdxlturbo':('Images','Fast',0,'Quick SDXL previews. Requires Turbo sampling settings.','Not generation-tested'),



 'dream8':('Images','Fast',0,'Illustration and concepts. Requires LCM sampling settings.','Not generation-tested'),



 'dreamxl':('Images','Balanced',1,'Artistic SDXL images with Turbo sampling.','Not generation-tested'),



 'image':('Images','Quality-focused',2,'General images; used by the simple creation workspace.','Image generation tested'),



 'refiner':('Images','Quality-focused',2,'Second-pass detail refinement; needs an SDXL base image workflow.','Not generation-tested'),



 'trellis':('3D models','Quality-focused',2,'Image to textured mesh. Uses the built-in ComfyUI workflow. Shares support files with Pixal3D.','CUDA image-to-3D pipeline tested'),



 'pixal':('3D models','Quality-focused',2,'Image to textured mesh. Default built-in 3D workflow. Shares support files with TRELLIS.2.','CUDA image-to-3D pipeline tested'),



 'voice_qwen':('Voice','Balanced',1,'Reference-voice speech; used by the simple voice workspace.','Voice engine tested'),



 'voice_breeze':('Voice','Quality-focused',2,'Expressive speech and reference-voice cloning. Choose it from the Voice Studio model picker.','Voice design and CUDA cloning tested'),



 'music':('Music','Fast',0,'Generate instrumental music and songs from a description.','10-second instrumental tested'),



 'llm':('Assistant','Balanced',1,'Turns a description into image and 3D prompts. Runs on CPU to leave GPU memory free.','Prompt generation tested'),



}



for key,(label,files) in groups.items():



    if key.startswith('hy3d'):



        PURPOSES[key]='Multi-view image to 3D' if 'mv' in key else 'Image to 3D'



        CATALOG[key]=('3D models','Unranked',3,'Local native ComfyUI shape reconstruction; untextured mesh output.','Checkpoint generation requires validation on this computer.')







def file_ready(path, size):



    from model_storage import physical_model_path



    path = physical_model_path(APP_DIR, path)



    try:



        return path.is_file() and (size < 1_000_000 or path.stat().st_size == size)



    except OSError as error:



        if getattr(error, 'winerror', None) == 448:



            return False



        raise







def export_name(source):



    from output_names import suggested_export



    return suggested_export(source)







def name_asset(source, description,kind='models'):



    from output_names import filename



    if kind=='images' and 'clay reference' not in str(description).lower():



        from mesh_output import subject_name



        description=subject_name(source,description)



    convert=kind=='images' and Path(source).suffix.lower() in {'.jpg','.jpeg','.webp'}
    destination=APP_DIR/'generated'/kind/uuid.uuid4().hex/filename(description,'.png' if convert else Path(source).suffix)
    if convert:
        from image_export import export_image
        export_image(source,'png',destination.parent,destination.name,lambda *_:str(destination))
        return destination



    destination.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,destination)



    return destination







design_service_lock=threading.Lock()



recommendation_lock=threading.Lock()











_character_selection_lock = threading.RLock()



_character_selections = {}











from training_studio_api import TrainingStudioApi











_game_selection_lock = threading.RLock()



_game_selections = {}











_dub_asset_lock=threading.RLock()



_director_shot_init_lock=threading.RLock()



_dub_assets={}











class Api(TrainingStudioApi):



    _training_app_directory = APP_DIR



    _training_task_queue = gpu_tasks



    def _model_owner(self,section):



        if section=='model-edit':return self._model_edit().state



        if section=='pixel':return self._pixel().state



        if section=='printing':



            pixel=self._pixel()



            if pixel.state.get('printing') and (pixel.state.get('running') or pixel.state.get('result')):



                return pixel.state



            return getattr(self,'print_input',{})



        if section in {'view','rigging'}:return self._rig().state



        if section=='templates':return self._templates().state



        if section=='post':return self._post().state



        return section_states.get(section,{})



    def _model_edit(self):



        if not hasattr(self,'model_edit_service'):



            from model_edit import ModelEdit



            self.model_edit_service=ModelEdit(APP_DIR,gpu_tasks)



        return self.model_edit_service



    def model_edit_splat(self,resolution=256,address=None):



        if self.model_edit_status().get('running'):



            raise ValueError('Wait for the current 3D operation or cancel it.')



        if address:



            source=self._generated_asset(address)



        else:



            paths=webview.windows[0].create_file_dialog(webview.FileDialog.OPEN,allow_multiple=False,



                       file_types=('Gaussian splat (*.spz;*.splat;*.ksplat;*.ply)',))



            if not paths:return 'No splat selected.'



            source=Path(paths[0])



        self.model_edit_refining={}



        return self._model_edit().convert_splat(source,resolution)







    def model_edit_open(self,section=None,address=None,choose=False):



        if getattr(self,'model_edit_refining',{}).get('running'):raise ValueError('Finish or cancel refinement before opening another model.')



        if choose is True:



            selected=webview.windows[0].create_file_dialog(webview.FileDialog.OPEN,allow_multiple=False,file_types=('3D model (*.glb;*.gltf;*.obj;*.stl;*.ply;*.fbx;*.blend;*.3mf)',))



            if not selected:return None



            source=Path(selected[0])



        elif address:



            from urllib.parse import urlsplit



            parsed=urlsplit(address)



            if parsed.scheme:



                if parsed.hostname not in {'127.0.0.1','localhost'}:raise ValueError('Choose a local generated model.')



                address=parsed.path.lstrip('/')



            source=self._generated_asset(address)



        else:



            owner=self._model_owner(section or 'three')



            source=owner.get('preview_model') or owner.get('result')



            if section=='latest':



                from dashboard_outputs import recent,asset_path



                row=next((row for row in recent(APP_DIR,section_states,'3D model',limit=None)



                          if row['kind']=='3D model' and Path(row['url']).suffix.lower() in {'.glb','.gltf','.ply','.stl','.obj','.fbx'}),None)



                source=asset_path(APP_DIR,row['url']) if row else None



            if not source:raise ValueError('Open a model or generate one first.')



        return self._open_editor_model(source)







    def _open_editor_model(self,source):



        if self.model_edit_status()['running']:



            raise ValueError('Finish or cancel the current operation first.')



        if Path(source).suffix.lower()=='.3mf':



            from mesh_service import convert_3mf



            converted=APP_DIR/'generated/inputs'/('edit-'+uuid.uuid4().hex+'.glb')



            convert_3mf(root,source,converted,for_model_edit=True)



            source=converted



        from dashboard_outputs import output_kind



        if output_kind(source)=='Gaussian splat':



            return self._model_edit().convert_splat(source,256)



        self.model_edit_refining={}



        return self._model_edit().open(source)



    def model_edit_clear(self):



        if self.model_edit_status()['running']:



            raise ValueError('Finish or cancel the current operation first.')



        self._model_edit().clear()



        self.model_edit_refining={}







    def model_edit_drop(self,name,data):



        if self.model_edit_status()['running']:



            raise ValueError('Finish or cancel the current operation first.')



        from base64 import b64decode



        suffix=Path(name).suffix.lower()



        if suffix not in {'.glb','.obj','.stl','.ply','.fbx','.3mf'}:



            raise ValueError('Drop a self-contained GLB, OBJ, STL, PLY, FBX or 3MF.')



        if not isinstance(data,str) or not data.startswith('data:') or ',' not in data or len(data)>134_000_000:



            raise ValueError('Drop a model smaller than 100 MB or use Browse model.')



        content=b64decode(data.split(',',1)[1],validate=True)



        if not content or len(content)>100_000_000:



            raise ValueError('Drop a model smaller than 100 MB or use Browse model.')



        folder=APP_DIR/'generated/inputs'/uuid.uuid4().hex



        folder.mkdir(parents=True)



        source=folder/('Model'+suffix)



        source.write_bytes(content)



        return self._open_editor_model(source)







    def model_edit_reference(self,action,address=None,data=None):



        if self.model_edit_status()['running']:



            raise ValueError('Finish or cancel the current operation first.')



        from image_inputs import image_filter,normalize



        from urllib.parse import quote



        if action=='clear':



            self.model_edit_reference_image=None



            return None



        if action=='recent':



            from dashboard_outputs import output_kind



            path=self._generated_asset(address)



            if output_kind(path)!='Image':



                raise ValueError('Choose a reference image from Recent outputs.')



            name=path.name



        elif action in ('choose','drop'):



            if action=='choose':



                chosen=webview.windows[0].create_file_dialog(webview.FileDialog.OPEN,allow_multiple=False,



                                                              file_types=(image_filter(),))



                if not chosen:return self.model_edit_status().get('reference')



                source=Path(chosen[0])



                if source.stat().st_size>100_000_000:



                    raise ValueError('Choose a reference image smaller than 100 MB.')



                name,content=source.name,source.read_bytes()



            else:



                from base64 import b64decode



                if not isinstance(data,str) or len(data)>140_000_000 or not data.startswith('data:') or ',' not in data:



                    raise ValueError('Choose a reference image smaller than 100 MB.')



                content=b64decode(data.split(',',1)[1],validate=True)



                name=Path(address or 'Reference').name



            path,_=normalize(content,APP_DIR/'generated/inputs',name)



        else:



            raise ValueError('Choose how to load the reference image.')



        self.model_edit_reference_image={'name':name,'url':quote(path.relative_to(APP_DIR.resolve()).as_posix())}



        return self.model_edit_reference_image







    def model_edit_status(self):



        result=self._model_edit().snapshot();refine=getattr(self,'model_edit_refining',{})



        if refine.get('running') or refine.get('finished_at'):



            from task_timing import snapshot



            result={**result,**{key:value for key,value in snapshot(refine).items()



                     if key not in {'result','preview_model','url'}},'url':result.get('url')}



        post=getattr(self,'post_service',None)



        if post and post.owner is self._model_edit().state and post.state.get('running'):



            result['running']=True



            result['message']=post.state['message']



        result['reference']=getattr(self,'model_edit_reference_image',None)



        return result



    def model_matte_copy(self,address):



        from mesh_output import save_matte_copy,record,read_generator,saved_reference



        from dashboard_outputs import invalidate



        source=self._generated_asset(address)



        target=source.with_name(source.stem+'-matte-'+uuid.uuid4().hex[:6]+'.glb')



        save_matte_copy(source,target)



        record(target,read_generator(source),app=APP_DIR,reference=saved_reference(APP_DIR,source))



        invalidate(APP_DIR)



        return target.name



    def model_texture_inspect(self,address,unlit=False):



        from dashboard_outputs import asset_path



        from mesh_output import unlit_texture_preview



        from texture_validation import inspect



        source=asset_path(APP_DIR,address)



        if source.suffix.lower()!='.glb':



            raise ValueError('Choose a GLB model for texture inspection.')



        if unlit is not True:



            return inspect(source)



        folder=APP_DIR/'generated/cache/texture-inspection'



        folder.mkdir(parents=True,exist_ok=True)



        target=folder/('albedo-'+uuid.uuid4().hex+'.glb')



        unlit_texture_preview(source,target)



        return {'url':target.relative_to(APP_DIR).as_posix()}







    def release_texture_preview(self,address):



        folder=(APP_DIR/'generated/cache/texture-inspection').resolve()



        source=(APP_DIR/address).resolve()



        if source.parent!=folder or not source.name.startswith('albedo-') or source.suffix!='.glb':



            raise ValueError('Choose a temporary base-color preview.')



        source.unlink(missing_ok=True)







    def repair_model_textures(self,address,engine,options=None):



        if engine not in ('ultratex','supratex'):



            raise ValueError('Choose UltraTex or SUPRA-Tex.')



        settings={**(options or {}),'use_supratex':engine=='supratex','reuse_completed':False}



        return self.dashboard_refine_model(address,engine=='ultratex',False,settings)







    def paint_status(self):
        from paint_windows import status
        return status(APP_DIR)

    def paint_connect(self):
        from paint_windows import connect
        selected=webview.windows[0].create_file_dialog(webview.FileDialog.FOLDER)
        if selected:
            connect(APP_DIR,selected[0] if isinstance(selected,(tuple,list)) else selected)
        return self.paint_status()

    def supratex_status(self, include_setup=False):



        from supratex_windows import runtime, setup_plan



        connected=runtime(APP_DIR) is not None



        return {'connected':connected,'can_install':include_setup and (connected or not setup_plan(APP_DIR)['block_reason'])}



    def supratex_connect(self):



        from supratex_windows import connect



        folder=webview.windows[0].create_file_dialog(webview.FileDialog.FOLDER)



        if not folder:return self.supratex_status()



        root=folder[0] if isinstance(folder,(tuple,list)) else folder



        selected=webview.windows[0].create_file_dialog(webview.FileDialog.OPEN,allow_multiple=False,



            file_types=('WanGP Python (python.exe)',))



        if not selected:return self.supratex_status()



        python=selected[0] if isinstance(selected,(tuple,list)) else selected



        connect(APP_DIR,root,python)



        return self.supratex_status()



    def model_edit_apply(self,operation,settings=None):



        if getattr(self,'model_edit_refining',{}).get('running'):raise ValueError('Finish or cancel refinement first.')



        self.model_edit_refining={}



        return self._model_edit().start(operation,settings or {})



    def model_edit_undo(self,redo=False):



        if getattr(self,'model_edit_refining',{}).get('running'):raise ValueError('Finish or cancel refinement first.')



        self.model_edit_refining={}



        return self._model_edit().undo(redo)



    def model_edit_cancel(self):



        post=getattr(self,'post_service',None)



        if post and post.owner is self._model_edit().state and post.state.get('running'):



            return post.cancel()



        if getattr(self,'model_edit_refining',{}).get('running'):



            self.model_edit_refine_event.set();gpu_tasks.cancel_queued(self.model_edit_refine_key)



        return self._model_edit().cancel()



    def direct3d11_setup_plan(self):

        from direct3d11_service import plan

        return plan(APP_DIR)



    def direct3d11_setup_status(self):

        from direct3d11_service import status

        return {**status(APP_DIR),'setup':dict(getattr(self,'direct3d11_setup_state',{}))}



    def direct3d11_setup(self,approved=False,encoder_approved=False):

        if approved is not True or encoder_approved is not True:

            raise PermissionError('Review installation and the separate DINOv3 license first.')

        if getattr(self,'direct3d11_setup_state',{}).get('running') or getattr(self,'model_edit_refining',{}).get('running'):

            raise ValueError('Wait for the current setup or refinement.')

        from direct3d11_service import install

        state={};event=threading.Event()

        self.direct3d11_setup_state=state;self.direct3d11_setup_event=event

        gpu_tasks.submit('direct3d11-setup','Direct3D 1.1 setup',lambda:install(APP_DIR,state,event,True,True),state,event,resource='isolated-gpu')

        return 'Added to Tasks.'



    def direct3d11_setup_cancel(self):

        if getattr(self,'direct3d11_setup_state',{}).get('running'):

            self.direct3d11_setup_event.set();gpu_tasks.cancel_queued('direct3d11-setup')

        return 'Direct3D 1.1 setup cancel requested.'



    def model_edit_direct3d11(self,approved=False,aligned=False):

        if approved is not True or aligned is not True:

            raise PermissionError('Confirm the coarse GLB and matching front PNG before refining.')

        if getattr(self,'direct3d11_setup_state',{}).get('running') or getattr(self,'model_edit_refining',{}).get('running'):

            raise ValueError('Wait for the current setup or refinement.')

        from direct3d11_service import status,refine

        if not status(APP_DIR)['ready']:

            raise ValueError('Set up Direct3D 1.1 before running refinement.')

        editor=self._model_edit()

        selected=getattr(self,'model_edit_reference_image',None)

        proxy=editor.state.get('result')

        if not proxy or not selected or editor.state.get('running'):

            raise ValueError('Choose a coarse GLB and aligned front-view PNG first.')

        reference=self._generated_asset(selected['url'])

        state={};event=threading.Event();key='model-edit-direct3d11'

        def task():

            from mesh_output import record

            from dashboard_outputs import invalidate

            result=refine(APP_DIR,Path(proxy),reference,state,event)

            if event.is_set():raise Cancelled()

            record(result,'Direct3D-V3 1.1 native 512 INT8',app=APP_DIR,reference=reference)

            from direct3d11_native import validate_proxy_glb

            geometry=validate_proxy_glb(result,max_bytes=150_000_000,max_triangles=5_000_000)

            invalidate(APP_DIR);editor.adopt(result)

            with editor.lock:

                editor.state.pop('dimensions_mm',None)

                editor.state['triangles']=geometry['triangles']

            state.update(message='Direct3D 1.1 refined geometry loaded. Save GLB or Undo.',generation_stage='Complete')

        self.model_edit_refining=state;self.model_edit_refine_event=event;self.model_edit_refine_key=key

        gpu_tasks.submit(key,'Direct3D 1.1 geometry refinement',task,state,event,resource='isolated-gpu')

        return 'Added to Tasks.'



    def model_edit_refine(self,texture=False,hi3d=True,options=None):



        from urllib.parse import quote



        if getattr(self,'model_edit_refining',{}).get('running'):raise ValueError('Refinement is already running.')



        selected=getattr(self,'model_edit_reference_image',None)



        if not selected:



            raise ValueError('Choose a reference image for this workflow.')



        source=self._model_edit().state.get('result')



        if not source or self._model_edit().state.get('running'):raise ValueError('Finish the current edit first.')



        path=Path(source).resolve()



        if not path.is_relative_to(APP_DIR.resolve()):raise ValueError('Prepare the model first.')



        settings={**(options or {}),'_editor':True,'_reference':selected['url']}



        input_pitch=self._model_edit().state.get('supratex_input_pitch')



        if input_pitch:



            settings['supratex_input_pitch']=input_pitch



        if settings.get('use_direct3d'):



            from direct3d_workflow import refine_existing, runtime_ready



            from mesh_texturing import extra_stages,require_setup,saved_model_settings



            if not runtime_ready(APP_DIR):



                raise ValueError('Install Direct3D V3 in Manage Models before refining.')



            reference=self._generated_asset(selected['url'])



            settings={**saved_model_settings(APP_DIR,texture),**settings,'use_hi3d':False}



            require_setup(APP_DIR,settings)



            event=threading.Event()



            state={'pipeline_units':1+extra_stages(settings)}



            key='model-edit-direct3d'



            def task():



                from direct3d_runtime import release_pixel



                release_pixel(getattr(self,'pixel_service',None),state)



                result=refine_existing(APP_DIR,path,reference,settings,state,event,name_asset,



                                       lambda:ready_engine(8188,key,event=event))



                self._model_edit().adopt(result)



                state['message']='Direct3D refinement finished.'



            self.model_edit_refining=state



            self.model_edit_refine_event=event



            self.model_edit_refine_key=key



            gpu_tasks.submit(key,'Direct3D V3 refinement',task,state,event)



            return 'Added to Tasks.'



        return self.dashboard_refine_model(quote(path.relative_to(APP_DIR.resolve()).as_posix()),texture,hi3d,settings)



    def _editor(self):



        if not hasattr(self,'video_editor'):



            from video_editor import Editor



            self.video_editor=Editor(APP_DIR,gpu_tasks,start_services,self._catalog())



        return self.video_editor



    def _timeline(self):



        if not hasattr(self, '_timeline_service'):



            from timeline_bridge import TimelineBridge



            from video_editor import Editor



            self._timeline_service = TimelineBridge(APP_DIR, gpu_tasks, lambda: Editor(APP_DIR,None,None).ffmpeg())



        return self._timeline_service



    def _director(self):



        if not hasattr(self, '_director_service'):



            from director_bridge import DirectorBridge



            self._director_service=DirectorBridge(APP_DIR,self._timeline())



        return self._director_service



    def director_projects(self): return self._director().projects()



    def director_create(self): return self._director().create()



    def director_open(self, ident): return self._director().open(ident)



    def director_save(self, ident, document): return self._director().save(ident,document)



    def director_pick_media(self, ident):



        self._director()._project(ident)



        selected=webview.windows[0].create_file_dialog(webview.FileDialog.OPEN,allow_multiple=True,



            file_types=('Shot media (*.mp4;*.mov;*.webm;*.mkv;*.png;*.jpg;*.jpeg;*.wav;*.mp3;*.flac;*.m4a)',))



        if not selected:return None



        return self._director().import_files(ident,[selected] if isinstance(selected,str) else selected)



    def director_assemble(self, ident, allow_gaps=False): return self._director().assemble(ident,allow_gaps)



    def _director_shots(self):



        if not hasattr(self,'_director_shot_service'):



            with _director_shot_init_lock:



                if not hasattr(self,'_director_shot_service'):



                    from director_shot_generation import ShotGeneration



                    self._director_shot_service=ShotGeneration(self._director(),gpu_tasks,self._templates,



                                                                self.installed_models,self._timeline().ffmpeg)



        return self._director_shot_service







    def director_shot_models(self): return self._director_shots().choices()



    def director_shot_review(self,ident,shot,model,seed): return self._director_shots().review(ident,shot,model,seed)



    def director_shot_start(self,ident,shot,model,seed,review,approved=False):



        return self._director_shots().start(ident,shot,model,seed,review,approved)



    def director_shot_status(self,ident,shot): return self._director_shots().status(ident,shot)



    def director_shot_cancel(self,ident,shot,task): return self._director_shots().cancel(ident,shot,task)



    def director_shot_attach(self,ident,shot,task,approved=False):



        return self._director_shots().attach(ident,shot,task,approved)







    def timeline_projects(self): return self._timeline().projects()



    def timeline_create(self): return self._timeline().create()



    def timeline_open(self, ident): return self._timeline().open(ident)



    def timeline_save(self, ident, document): return self._timeline().save(ident,document)



    def timeline_pick_media(self, ident):



        self._timeline()._project(ident)



        selected=webview.windows[0].create_file_dialog(webview.FileDialog.OPEN,allow_multiple=True,



            file_types=('Timeline media (*.mp4;*.mov;*.webm;*.mkv;*.png;*.jpg;*.jpeg;*.wav;*.mp3;*.flac;*.m4a)',))



        if not selected:return None



        return self._timeline().import_files(ident,[selected] if isinstance(selected,str) else selected)



    def timeline_export(self, ident, output, options=None): return self._timeline().start(ident,output,options)



    def timeline_status(self, ident): return self._timeline().status(ident)



    def timeline_open_exports(self, ident):



        from timeline_project import _plain



        folder=self._timeline()._project(ident).root/'exports'



        _plain(folder,True)



        os.startfile(folder)



        return True



    def timeline_cancel(self, ident): return self._timeline().cancel(ident)



    def editor_choose(self):



        selected=webview.windows[0].create_file_dialog(webview.FileDialog.OPEN,allow_multiple=False,file_types=('Video files (*.mp4;*.mov;*.webm;*.mkv;*.avi;*.m4v)',))



        return self._editor().choose(selected[0]) if selected else None



    def editor_plan(self,text,model='llm',approved=False):return self._editor().propose(text,model,approved)



    def editor_apply(self):return self._editor().apply()



    def editor_status(self):



        from task_timing import snapshot



        return snapshot(self._editor().state)



    def editor_cancel(self):return self._editor().cancel()



    def editor_save(self):



        source=self._editor().state.get('result')



        if not source:return 'Apply the edits first.'



        destination=webview.windows[0].create_file_dialog(webview.FileDialog.SAVE,directory=str(downloads()),save_filename=Path(source).name,file_types=('MP4 video (*.mp4)',))



        if not destination:return 'Save canceled.'



        if isinstance(destination,(tuple,list)):destination=destination[0]



        if Path(source).resolve()!=Path(destination).resolve():shutil.copy2(source,destination)



        return 'Saved to '+str(destination)



    def app_settings(self):



        from app_settings import load,DEFAULTS



        from windows_integration import is_administrator



        log=APP_DIR/'logs/fan-boost.log'



        fan_status=''



        try:



            with log.open('rb') as stream:



                stream.seek(max(0,log.stat().st_size-4096))



                for line in stream.read().decode('utf-8',errors='replace').splitlines():



                    if line.startswith('Fan boost sensor:'):fan_status=''



                    elif line.startswith('GPU fan boost unavailable:'):fan_status=line



        except OSError:pass



        return {'values':load(APP_DIR),'defaults':DEFAULTS,'fan_status':fan_status,



                'administrator':is_administrator(),'phone_startup_status':getattr(self,'_phone_startup_report','')}



    def toggle_fullscreen(self):



        window = next(iter(webview.windows), None)



        if window is not None:



            window.toggle_fullscreen()







    def gpu_settings_options(self):



        from app_settings import GPU_TABS,load



        from auto_device import local_hardware



        from gpu_distribution import cuda_device_token,ordered_cards



        cards=ordered_cards(local_hardware(),load(APP_DIR))



        return {'tabs':GPU_TABS,'cards':[{'id':cuda_device_token(card),'name':card['name'],



                                        'vram':card.get('vram_gb')} for card in cards]}







    def _custom_backends(self):



        if not hasattr(self,'local_backend_profiles'):



            with service_start_lock:



                if not hasattr(self,'local_backend_profiles'):



                    from custom_backends import Profiles



                    self.local_backend_profiles=Profiles(APP_DIR,ollama_executable,lambda:start_services(11435),ollama_store)



        return self.local_backend_profiles



    def swarmui_probe(self,port=7801):



        from swarmui_local import inspect



        return inspect(port)







    def custom_backend_options(self):return self._custom_backends().rows()



    def custom_backend_create(self,name,kind,mode,port):return self._custom_backends().create(name,kind,mode,port)



    def custom_backend_test(self,ident):return self._custom_backends().test(ident)



    def custom_backend_discover_openai(self):



        from openai_local import discover



        return discover()



    def chat_connected_models(self):



        return self._custom_backends().local_chat_models()



    def custom_backend_start(self,ident,approved=False):return self._custom_backends().start(ident,approved)



    def custom_backend_stop(self,ident):return self._custom_backends().stop(ident)



    def custom_backend_import_options(self,ident):



        entry=self._catalog().get(ident)



        if not entry.get('local_path'):raise ValueError('Choose an imported local model.')



        from custom_backends import identify



        profiles=self._custom_backends()



        hint=identify(entry['local_path'],entry['category'])



        from model_capabilities import comfy_slot



        # Keep old registered models intact; understand the current verified file location.



        hint['uses']=hint.get('uses') or entry.get('artifact_uses',[])



        hint['workflow_slot']=comfy_slot(entry['local_path'],root)



        return {'suggestion':hint,'entry':{'id':ident,'name':entry['name']},



                'binding':profiles.binding(ident),'backends':profiles.rows(), 'auto_backend':profiles.auto_plan(entry,hint)}



    def custom_backend_import_link(self,ident,backend,approved=False):



        if approved is not True:raise PermissionError('Approve linking this model to the local backend.')



        return self._custom_backends().link_only(self._catalog().get(ident),backend)



    def custom_backend_import_register(self,ident,backend,approved=False):



        return self._custom_backends().register(self._catalog().get(ident),backend,approved)



    def custom_backend_import_poll(self,token):return self._custom_backends().poll(token)



    def custom_backend_import_cancel(self,token):return self._custom_backends().cancel(token)







    def backend_inventory(self,refresh=False):



        if not hasattr(self,'backend_inventory_service'):



            from backend_registry import Inventory



            self.backend_inventory_service=Inventory(APP_DIR)



        return self.backend_inventory_service.snapshot(refresh)



    def models_backend_rows(self, refresh=False):
        from backend_manager import inventory
        from runtime_setup import COMPONENTS, COMPONENT_CONTENTS, installed_components
        from ollama_library import catalog_snapshot
        flags=installed_components(root, APP_DIR)
        components=[dict(kind=kind,name=name,installed=flags.get(kind,False),contents=COMPONENT_CONTENTS[kind]) for kind,name in COMPONENTS]
        detected=self.backend_inventory(refresh)
        rows=inventory(APP_DIR,root,self.catalog_models(True),components,detected['rows'],catalog_snapshot(APP_DIR,hardware.snapshot()),self.ollama_catalog_installed())
        profiles=self.custom_backend_options()
        for profile in profiles:
            if profile.get('mode')=='builtin':continue
            rows.append(dict(id='custom:'+profile['id'],name=profile['name'],installed=bool(profile.get('check',{}).get('ok')) if profile.get('check') else False,action='custom',path=profile.get('folder',profile['url']),detail=profile['url'],models=[dict(name=m,installed=True,status='Server listed') for m in (profile.get('check') or {}).get('models',[])]+[dict(name=m['model'],installed=m.get('phase')=='ready',status=m.get('phase','')) for m in profile.get('bindings',[])]))
        return {'rows':rows,'scanning':detected['scanning']}

    def models_backend_health(self,ident):
        from backend_diagnostics import describe, available_logs
        if not isinstance(ident,str) or len(ident)>1500:
            raise ValueError('Choose a listed backend.')
        row=next((row for row in self.models_backend_rows()['rows'] if row['id']==ident),None)
        if row is None:raise ValueError('Refresh your backend list and choose a listed backend.')
        return {**describe(row,_live_backend_status.snapshot()),'logs':available_logs(APP_DIR)}

    def backend_diagnostic_sources(self):
        from backend_diagnostics import available_logs
        return available_logs(APP_DIR)

    def backend_diagnostic_log(self,source):
        from backend_diagnostics import read_log
        return read_log(APP_DIR,source)

    def models_backend_folder(self):
        from backend_manager import inspect_folder
        value=self.chat_pick_project_folder()
        return inspect_folder(value) if value else None

    def models_backend_connect(self,path,port,approved=False):
        from backend_manager import inspect_folder
        if approved is not True:raise PermissionError('Review the local folder and server port first.')
        info=inspect_folder(path)
        service=self._custom_backends()
        with service.lock:
            existing=next((row for row in service.rows() if row.get('folder')==info['path'] and row['port']==port),None)
            builtin=next((row for row in service.rows() if row.get('mode')=='builtin' and row['kind']==info['kind'] and row['port']==port),None)
            if builtin:return {**service.test(builtin['id']),'message':'This port belongs to the built-in backend; use a separate port to connect a custom folder.'}
            if existing:return service.test(existing['id'])
            row=service.create(info['name'],info['kind'],'connect',port)
            service.data['profiles'][row['id']]['folder']=info['path']
            service.save()
        result=service.test(row['id'])
        return {**result,'message':('Folder saved. '+result['message'])}

    def models_backend_verify(self,ident):
        from backend_manager import native_plan
        from runtime_setup import installed_components
        group,key=ident.split(':',1)
        if group=='custom':return self.custom_backend_test(key)
        if group=='special':
            if key=='direct3d11':
                from direct3d11_service import status
                info=status(APP_DIR);return {'ok':info['ready'],'message':info['message']}
            if key=='paint':
                info=self.paint_status();ready=info['connected'] and info['ready']
                return {'ok':ready,'message':'Runtime and model files detected; generation not tested.' if ready else 'Connect WanGP and the complete Paint 2.1 model folder.'}
            raise ValueError('Unknown backend.')
        if group=='engine':
            flags=installed_components(root,APP_DIR)
            if key not in flags:raise ValueError('No independent verification recipe; use the 3D setup tools.')
            present=flags[key]
            if key in ('llm','comfy') and present:
                try:
                    result=self.custom_backend_test('studio-ollama' if key=='llm' else 'studio-comfyui')
                    if result.get('ok'):return result
                except Exception:pass
            return {'ok':present,'message':'Required files detected; generation is not tested.' if present else 'Required files missing or incomplete.'}
        if group=='detected':
            rows=self.backend_inventory()['rows']
            found=any(row['path']==key for row in rows) and Path(key).is_dir()
            return {'ok':found,'message':'Folder exists; runtime compatibility and inference are not verified.' if found else 'Folder is missing.'}
        if group=='native' and key=='zonos3-ggml':
            from zonos_native import runtime
            runtime(APP_DIR,full=True)
            return {'ok':True,'message':'Bundled runtime integrity verified; generation not run.'}
        plan=native_plan(APP_DIR,root,self._catalog(),ident,hardware.snapshot())
        py=Path(plan['python']);present=py.is_file()
        if group=='upstream':present=present and (py.parent.parent.parent/'backend-ready.json').is_file()
        if not present:return {'ok':False,'message':'Runtime setup missing or incomplete.'}
        # The pinned uv tool inspects dependency metadata, without importing or executing model code.
        uv=root/'Runtimes/uv/uv.exe'
        if not uv.is_file():return {'ok':True,'message':'Runtime files detected; dependency checker is not installed.'}
        if state['running'] or getattr(self,'component_setup',{}).get('status')=='running':
            return {'ok':False,'message':'Wait for the current backend setup before verifying packages.'}
        from job_control import run
        env={**os.environ,'UV_OFFLINE':'1','PYTHONNOUSERSITE':'1'}
        for var in ('PYTHONPATH','PYTHONHOME','VIRTUAL_ENV','HF_TOKEN','HUGGING_FACE_HUB_TOKEN'):env.pop(var,None)
        result=run([uv,'pip','check','--python',py],threading.Event(),timeout=60,env=env)
        return {'ok':result.returncode==0,'message':'Dependency metadata check passed; model inference not tested.' if result.returncode==0 else 'Dependency check failed. Review repair setup. '+(result.stderr or result.stdout)[-400:]}

    def models_backend_plan(self,ident):
        from backend_manager import native_plan
        return native_plan(APP_DIR,root,self._catalog(),ident,hardware.snapshot())

    def models_backend_install(self,ident,approved=False):
        if approved is not True:raise PermissionError('Review and approve the backend setup first.')
        from backend_manager import native_plan
        from runtime_setup import Setup
        from backend_setup import install as install_upstream
        group,key=ident.split(':',1)
        if group=='native' and key=='zonos3-ggml':
            return self.models_backend_verify(ident)['message']
        catalog=self._catalog()
        plan=native_plan(APP_DIR,root,catalog,ident,hardware.snapshot())
        if state['running'] or getattr(self,'component_setup',{}).get('status')=='running' or any(r['status'] in {'running','queued'} for r in gpu_tasks.snapshot()):
            return 'A download or creative task is active. Try again once it finishes.'
        if not catalog.runtime_lock.acquire(blocking=False):return 'Another runtime setup is active.'
        state.update(running=True,started_at=time.time(),finished_at=0,percent=None,eta=None,engine_setup=ident,message='Preparing backend setup.')
        download_cancel.clear()
        def task():
            try:
                setup=Setup(APP_DIR,state,download_cancel,approved=True)
                if group=='upstream':install_upstream(setup,catalog.get(key),plan)
                else:
                    py=setup.python(Path(plan['isolated_environment']))
                    if plan['torch_packages']:setup.torch(py,selection=plan['device_selection'])
                    setup.pip(py,*plan['packages'])
                    if key=='triposr' and not (root/'TripoSR-main/tsr/system.py').is_file():setup.source('triposr',root/'TripoSR-main')
                    setup.command([setup.uv(),'pip','check','--python',py])
                state['message']='Backend setup finished. Model inference not tested.'
            except Cancelled:state['message']='Backend setup canceled.'
            except Exception as exc:state['message']='Backend setup failed: '+str(exc)
            finally:
                state.update(running=False,finished_at=time.time())
                catalog.runtime_lock.release()
        threading.Thread(target=task,daemon=True).start()
        return 'Backend setup started. Progress appears in the model library.'

    def backend_details(self,name,path):



        rows=self.backend_inventory()['rows']



        item=next((row for row in rows if row['name']==name and row['path']==path),None)



        if item is None:raise ValueError('Refresh the backend inventory and try again.')



        from adapters import REGISTRY,runtime_python



        location=Path(path).resolve()



        adapters=[a for a in REGISTRY.values() if a.backend==name] if item['kind']=='App adapter' else []



        models=[]



        for row in self._catalog().list():



            if not row.get('installed'):continue



            adapter=row.get('adapter')



            legacy=row.get('legacy_id','') or ''



            runtime=runtime_python(root,adapter).parent.parent.resolve() if adapter else None



            compatible=(any(a.id==adapter for a in adapters) if adapters else



                location==runtime or location==(root/'ModelBackends'/row['id']).resolve() or



                name in {'ComfyUI','ComfyUI Python'} and (row['category'] in {'Images','3D','Video'} and bool(legacy) and not row.get('pixel_runtime')) or



                name in {'PixelBackends','pixel-comfy'} and bool(row.get('pixel_id') or row.get('pixel_runtime')) or



                name=='Ollama' and legacy=='llm' or name=='UniRig' and legacy=='rig_ai' or



                name=='ACE-Step-1.5-main' and legacy=='music' or



                name=='Legacy voice runtime' and legacy.startswith('voice_'))



            if compatible:models.append(row['name'])



        purpose={'ComfyUI':'Runs local image, video, and 3D workflows.','ComfyUI Python':'Python runtime used by the ComfyUI engine.',



                 'Ollama':'Runs local chat and coding models.','UniRig':'Generates skeletons and skin weights.',



                 'Blender':'Converts, repairs, rigs, and exports 3D files.',



                 'PixelBackends':'Runs the isolated PixelArtistry workflows.',



                 'pixel-comfy':'Python runtime for the isolated PixelArtistry image, 3D, and texturing workflows.',



                 'postprocessing':'Repairs and exports meshes for the 3D Viewer and printing tools.',



                 'python':'Shared Python installation used to provision local model runtimes.'}.get(name)



        if adapters:purpose=adapters[0].description or 'Connects supported '+', '.join(adapters[0].categories)+' models to the app.'



        return {**item,'purpose':purpose or 'Local runtime used by compatible model workflows.',



                'models':sorted(set(models))}



    def health_check(self):



        if not hasattr(self,'health_service'):



            from auto_diagnostics import Diagnostics



            self.health_service=Diagnostics(APP_DIR,self._catalog)



        return self.health_service.check()



    def health_status(self):



        if not hasattr(self,'health_service'):return self.health_check()



        return dict(self.health_service.state)



    def appearance_preferences(self,values=None):



        from app_settings import appearance



        result=appearance(APP_DIR,values)

        from windows_integration import native_window_material,native_window_brand

        from brand_icons import icon_source

        form=getattr(self,'_appearance_form',None)

        from app_settings import background
        return {**result,'native_glass':native_window_material(form,result,background(APP_DIR)['mode']),'icon_src':icon_source(result),**native_window_brand(form,APP_DIR,result)}

    def appearance_icon_preview(self,style,color):

        from brand_icons import preview

        return preview(style,color)



    def export_appearance_look(self,values):



        import json



        from app_settings import appearance_profile



        profile=appearance_profile(values)



        if not profile:



            raise ValueError('Choose a valid appearance preset.')



        selected=webview.windows[0].create_file_dialog(



            webview.FileDialog.SAVE,directory=str(downloads()),



            save_filename='Creative Studio Look.json',file_types=('Creative Studio look (*.json)',))



        if not selected:



            return 'Export canceled.'



        target=Path(selected[0] if isinstance(selected,(tuple,list)) else selected).with_suffix('.json')



        target.write_text(json.dumps({'format':'creative-studio-look','version':1,**profile},indent=2),encoding='utf-8')



        return 'Look exported to '+target.name



    def appearance_background(self,mode=None):



        from app_settings import background



        return self._apply_background_material(background(APP_DIR,mode))



    def _apply_background_material(self,result):
        from app_settings import appearance
        from windows_integration import native_window_material
        form=getattr(self,'_appearance_form',None)
        return {**result,'native_glass':native_window_material(form,appearance(APP_DIR),result['mode'])}

    def choose_appearance_background(self):



        from app_settings import background



        selected=webview.windows[0].create_file_dialog(



            webview.FileDialog.OPEN,allow_multiple=False,



            file_types=('Background media (*.png;*.jpg;*.jpeg;*.webp;*.mp4;*.webm)',))



        return self._apply_background_material(background(APP_DIR,source=selected[0])) if selected else None



    def save_app_settings(self,values):



        from app_settings import save
        if isinstance(values,dict) and values.get('auto_start_internet_phone') is True:
            with self.phone_access_lock:
                if not self.phone_relay('status').get('configured'):
                    raise ValueError('Set up the private internet link first, then enable automatic start.')
                return save(APP_DIR,values)
        return save(APP_DIR,values)

    def login_startup(self,action='status',enabled=None):
        from startup_preferences import login_startup
        return login_startup(action,enabled)



    def tutorial_preferences(self,action="status",route=None,approved=False):

        from tutorial_preferences import preferences

        return preferences(action,route,approved)



    def reset_settings_section(self,section,approved=False):

        from settings_sections import reset_section

        result=reset_section(APP_DIR,section,approved)
        if section=='appearance' and result.get('applied'):
            from app_settings import background
            result['background']=self._apply_background_material(background(APP_DIR))
        return result



    def apply_memory_settings(self):



        import psutil



        with gpu_tasks.condition:



            if any(r['status'] in {'queued','running'} for r in gpu_tasks.records):return 'Finish or cancel active tasks before restarting the image engine.'



            try:



                queued=requests.get('http://127.0.0.1:8188/queue',timeout=3).json()



                if queued.get('queue_running') or queued.get('queue_pending'):return 'The image engine has active tasks. Try again after they finish.'



            except requests.RequestException:queued=None



            launcher=str((APP_DIR/'comfy_launch.py').resolve()).lower();owned=[]



            for process in psutil.process_iter(['cmdline']):



                try:



                    if any(str(arg).replace('\\','/').lower()==launcher.replace('\\','/') for arg in process.info.get('cmdline') or []):owned.append(process)



                except (psutil.AccessDenied,psutil.NoSuchProcess):pass



            if queued is not None and not owned:return 'This image engine was started outside the app. Close it manually, then use this button to start it with the saved settings.'



            for process in owned:



                process.terminate()



                try:process.wait(timeout=8)



                except psutil.TimeoutExpired:return 'The engine did not stop. Close it manually and retry.'



            start_services(8188)



        return 'Image engine restarting with saved memory settings. Its first request may take a moment.'



    def account_status(self):



        from accounts import token, serper_key



        return {'huggingface':bool(token(APP_DIR)), 'serper':bool(serper_key(APP_DIR))}



    def account_login(self,token):



        from accounts import sign_in



        return sign_in(APP_DIR,token)



    def account_logout(self):



        from accounts import sign_out



        return sign_out(APP_DIR)



    def serper_save(self,value):



        from accounts import save_serper



        save_serper(APP_DIR,value)



        return 'Google Search verified. Your Serper key was saved.'



    def serper_remove(self):



        from accounts import clear_serper



        clear_serper(APP_DIR)



        return 'Serper key removed.'



    def _templates(self):



        if not hasattr(self,'template_service'):



            from template_service import Templates



            self.template_service=Templates(APP_DIR,gpu_tasks,lambda:ready_engine(8188,'three'),name_asset)



        return self.template_service



    def _pixel(self):



        if not hasattr(self,'pixel_service'):



            from pixel_service import Pixel



            self.pixel_service=Pixel(APP_DIR,gpu_tasks,lambda:ready_engine(8188,'three'),name_asset,hardware)
            gpu_tasks.memory_manager.pixel_process=lambda:self.pixel_service.process



        return self.pixel_service



    def pixel_models(self):return self._pixel().models()



    def hi3d_status(self):



        from hi3d_refinement import status



        result = status(APP_DIR, hardware.snapshot())



        return {**result, 'setup': dict(getattr(self, 'hi3d_setup_state', {}))}







    def hi3d_settings(self, values=None):



        from hi3d_refinement import DEFAULT_REFINEMENT, refinement_settings, validate_refinement



        if values is not None and validate_refinement(values)['resolution'] > 512:



            if not self.hi3d_status()['high_resolution_installed']:



                raise ValueError('Install the optional high-resolution Hi3D weights before saving this pass.')



        return {'values': refinement_settings(APP_DIR, values), 'defaults': DEFAULT_REFINEMENT}







    def hi3d_install(self, approved=False, high_resolution=False):



        from hi3d_refinement import install, status



        if approved is not True:



            raise PermissionError('Review and approve the Hi3D download first.')



        if type(high_resolution) is not bool:



            raise ValueError('Choose either the base setup or the optional high-resolution weights.')



        check = status(APP_DIR, hardware.snapshot())



        if not check['can_install']:



            raise ValueError(check['message'])



        if high_resolution and not check['installed']:



            raise ValueError('Set up the base Hi3D 1.0 model first.')



        if high_resolution and check['high_resolution_installed']:



            return 'Hi3D high-resolution weights are already installed.'



        if not high_resolution and check['installed']:



            return 'Hi3D 1.0 is already installed.'



        with gpu_tasks.condition:



            if getattr(self,'component_setup',{}).get('status')=='running':



                return 'Required components are already being installed. Check Tasks.'



            if getattr(self, 'hi3d_setup_state', {}).get('running'):



                return 'Hi3D 1.0 setup is already running.'



            job = self.hi3d_setup_state = {'model_download': True, 'high_resolution': high_resolution}



            event = threading.Event()



            title = 'Hi3D high-resolution weights' if high_resolution else 'Hi3D 1.0 setup'



            gpu_tasks.submit('hi3d-install', title, lambda: install(APP_DIR, job, event, high_resolution=high_resolution),



                             job, event, resource='download')



        return title + ' started.'



    def gameasset_tex_status(self):
        from gameasset_tex import status
        return {**status(APP_DIR),'setup':getattr(self,'gameasset_setup_state',{})}

    def gameasset_tex_plan(self):
        from gameasset_tex import plan
        return plan(APP_DIR)

    def gameasset_tex_install(self,approved=False,approve_runtime=False):
        from gameasset_tex import install
        if approved is not True:raise PermissionError('Approve the exact GameAsset-Tex publisher files and code first.')
        from gameasset_triton import status as runtime_status
        dependency=runtime_status(APP_DIR)
        if dependency['requires_install'] and approve_runtime is not True:raise PermissionError('Approve the exact GameAsset Triton runtime packages first.')
        with gpu_tasks.condition:
            if getattr(self,'gameasset_setup_state',{}).get('running'):return 'GameAsset setup is already running.'
            job=self.gameasset_setup_state={'model_download':True,'message':'Queued GameAsset-Tex setup'}
            event=threading.Event()
            gpu_tasks.submit('gameasset-tex-install','GameAsset-Tex 4B setup',lambda:install(APP_DIR,job,event,approve_runtime=approve_runtime),job,event,resource='download')
        return 'GameAsset-Tex setup added to Tasks.'

    def pixel_plan(self,ident):



        service=self._pixel();entry=next(e for e in service.entries if e['id']==ident)



        return {'model':entry['name'],'license':entry['license'],'files':service.files(ident),'sources':json.loads((APP_DIR/'assets/pixel-backends.json').read_text(encoding='utf-8')),'notice':'Uses a separate Python 3.12 / PyTorch 2.8 CUDA 12.8 runtime on the same drive. Downloads verified weights and pinned node source, installs package dependencies and matching geometry wheels, then tests CUDA imports. Model inference is validated separately. Existing ComfyUI is reused. This compiled backend requires a supported NVIDIA GPU.'}



    def pixel_install(self,ident,approved=False):return self._pixel().install(ident,approved is True)



    def pixel_upload(self,view,layout='auto'):



        from image_inputs import image_filter,normalize



        selected=webview.windows[0].create_file_dialog(webview.FileDialog.OPEN,allow_multiple=False,file_types=(image_filter(),))



        if not selected:return None



        source=Path(selected[0])
        if source.stat().st_size>100_000_000:raise ValueError('Choose an image smaller than 100 MB.')
        path,_=normalize(source.read_bytes(),APP_DIR/'generated/inputs',source.name,preview_max=256)



        return self._pixel_accept(view,path,Path(selected[0]).name,layout)



    def _pixel_accept(self,view,path,name,layout='auto'):



        from multiview_inputs import split_views



        parts=split_views(path,APP_DIR/'generated/inputs',layout) if view=='front' else None



        if parts:



            service=self._pixel();service.inputs={};results={v:service.upload(v,p) for v,p in parts.items()}



            return {'views':results,'message':'Four views prepared. Check front, left, back, right; replace any incorrect angle before generating.'}



        result=self._pixel().upload(view,path);result['name']=name;return result



    def pixel_drop(self,view,name,data,layout='auto'):



        import base64



        from image_inputs import normalize



        if not isinstance(data,str) or len(data)>140_000_000:raise ValueError('Choose an image under 100 MB.')



        path,_=normalize(base64.b64decode(data.split(',',1)[1],validate=True),APP_DIR/'generated/inputs',name)



        return self._pixel_accept(view,path,Path(name).name,layout)



    def pixel_mesh(self,latest=False,printing=False):



        if latest:



            from dashboard_outputs import recent



            candidates=[row for row in recent(APP_DIR,section_states,kind='3D model') if row['url'].lower().endswith('.glb')]



            if not candidates:raise ValueError('Generate or open a GLB first.')



            source=APP_DIR/candidates[0]['url']



        else:



            selected=webview.windows[0].create_file_dialog(webview.FileDialog.OPEN,allow_multiple=False,file_types=('3D mesh (*.glb;*.gltf;*.obj;*.stl;*.ply;*.fbx;*.blend;*.3mf)',))



            if not selected:return None



            source=selected[0]



        pixel=self._pixel()



        if pixel.state.get('running'):raise ValueError('Wait for the current texturing job to finish.')



        name=pixel.prepare_mesh(source)



        if printing:



            pixel.state.pop('printing',None)



            self.print_input={'result':str(pixel.base/'input'/pixel.mesh)}



        return name



    def pixel_clear_reference(self):return self._pixel().clear_input('front')



    def pixel_start(self,options):return self._pixel().start(options)



    def pixel_status(self):



        from task_timing import snapshot



        return {'task':self._model_task_snapshot(snapshot(self._pixel().state)),'install':self._pixel().install_state}



    def pixel_cancel(self):return self._pixel().cancel()



    def pixel_open_rig(self):



        source=self._pixel().state.get('result')



        if not source:raise ValueError('Generate a PixelArtistry model first.')



        return self._rig().prepare(source)



    def template_models(self):return [e for e in self._catalog().list() if e.get('template')]



    def media_choose_recording(self, ident='faster-whisper-turbo'):



        if ident not in {'faster-whisper-turbo', 'rife-422', 'bs-roformer-dereverb'}:



            raise ValueError('Unknown media tool.')



        extensions = {



            'faster-whisper-turbo':'*.wav;*.mp3;*.flac;*.ogg;*.m4a;*.aac;*.opus;*.mp4;*.mov;*.webm;*.mkv',



            'rife-422':'*.mp4;*.mov;*.webm;*.mkv;*.avi',



            'bs-roformer-dereverb':'*.wav;*.mp3;*.flac;*.ogg;*.m4a;*.aac',



        }



        selected = webview.windows[0].create_file_dialog(



            webview.FileDialog.OPEN, allow_multiple=False,



            file_types=(f'Media ({extensions[ident]})',))



        if not selected:



            return None



        if not hasattr(self, 'media_recordings'):



            self.media_recordings = {}



        self.media_recordings[ident] = Path(selected[0])



        return self.media_recordings[ident].name







    def media_transcribe(self, ident='faster-whisper-turbo'):



        from adapters import adapter_for, runtime_python



        if ident not in {'faster-whisper-turbo', 'rife-422', 'bs-roformer-dereverb'}:



            raise ValueError('Unknown media tool.')



        entry = self._catalog().get(ident)



        if not self._catalog().installed(entry):



            raise ValueError('Install '+entry['name']+' first.')



        source = getattr(self, 'media_recordings', {}).get(ident)



        if not source or not source.is_file():



            raise ValueError('Choose an audio or video file first.')



        if getattr(self, 'media_state', {}).get('running'):



            raise ValueError('A Media Tools job is already running.')



        state, event = {'model_id':ident}, threading.Event()



        self.media_state, self.media_event = state, event



        def task():



            from output_names import filename



            folder = APP_DIR/'generated'/('transcripts' if ident=='faster-whisper-turbo' else 'videos' if ident=='rife-422' else 'music')/uuid.uuid4().hex



            folder.mkdir(parents=True)



            model_path = self._catalog().model_path(entry)



            if ident=='rife-422':



                worker, weights, output = 'rife422_worker.py', APP_DIR/'assets/rife422.pth', folder/filename(source.stem, '.mp4')



            elif ident=='bs-roformer-dereverb':



                worker, weights, output = 'roformer_worker.py', model_path, folder



            else:



                worker, weights, output = 'media_worker.py', model_path, folder/filename(source.stem, '.txt')



            state.update(message='Processing with '+entry['name']+'…', generation_stage='Generating')



            from gpu_distribution import primary_cuda_environment



            placement=primary_cuda_environment(app=APP_DIR) if ident!='faster-whisper-turbo' else {}



            result = run_job([runtime_python(root, adapter_for(entry).id), APP_DIR/worker,



                              weights, source, output], event,env={**os.environ,**placement})



            if result.returncode:



                raise RuntimeError(result.stderr.strip().splitlines()[-1] if result.stderr.strip() else 'The media worker exited unexpectedly.')



            if ident=='faster-whisper-turbo':



                state.update(message='Transcript ready.', result=str(output), text=output.read_text(encoding='utf-8'))



            elif ident=='bs-roformer-dereverb':



                stems = [folder/name for name in json.loads((folder/'stems.json').read_text(encoding='utf-8'))]



                state.update(message='Audio stems ready.', result=str(stems[0]),



                             outputs=[{'name':stem.name,'url':stem.relative_to(APP_DIR).as_posix()} for stem in stems])



            else:



                if not output.is_file() or output.stat().st_size < 512:



                    raise RuntimeError('The video encoder returned no playable result.')



                state.update(message='Interpolated video ready.', result=str(output),



                             outputs=[{'name':output.name,'url':output.relative_to(APP_DIR).as_posix()}])



        gpu_tasks.submit('media-processing', entry['name'], task, state, event, resource='cpu' if ident=='faster-whisper-turbo' else 'gpu')



        return 'Added to Tasks.'







    def dub_load_subtitles(self, latest=False):



        from dubbing import read_subtitles



        if latest is True:



            state=getattr(self,'media_state',{})



            result=state.get('result')



            if state.get('model_id')!='faster-whisper-turbo' or state.get('running') or not result:



                raise ValueError('Finish a timed Faster-Whisper transcription first.')



            path=Path(result).with_suffix('.srt')



            if not path.is_file():



                raise ValueError('No timed SRT was saved for this transcription.')



        else:



            choice=webview.windows[0].create_file_dialog(webview.FileDialog.OPEN,allow_multiple=False,



                file_types=('Subtitle files (*.srt;*.vtt)',))



            if not choice:return None



            path=Path(choice[0] if isinstance(choice,(list,tuple)) else choice)



        return {'name':path.name,'cues':read_subtitles(path)}







    def dub_pick_wav(self):



        from dubbing import local_file



        choice=webview.windows[0].create_file_dialog(webview.FileDialog.OPEN,allow_multiple=False,file_types=('Audio WAV (*.wav)',))



        if not choice:return None



        path=local_file(choice[0] if isinstance(choice,(list,tuple)) else choice,{'.wav'},512*1024**2)



        token=uuid.uuid4().hex



        with _dub_asset_lock:



            while len(_dub_assets)>=400:_dub_assets.pop(next(iter(_dub_assets)))



            stamp=path.stat()



            _dub_assets[token]=(path,stamp.st_size,stamp.st_mtime_ns)



        return {'name':path.name,'token':token}







    def _dub_save_path(self, extension):



        choice=webview.windows[0].create_file_dialog(webview.FileDialog.SAVE,directory=str(downloads()),



            save_filename='dubbing'+extension,file_types=(f'{extension[1:].upper()} (*{extension})',))



        if not choice:return None



        path=Path(choice[0] if isinstance(choice,(list,tuple)) else choice)



        if not path.is_absolute() or str(path).startswith((chr(92)*2,'//')) or path.suffix.lower()!=extension:



            raise ValueError('Choose a local '+extension+' filename.')



        return path







    def dub_export_subtitles(self,cues,fmt):



        from dubbing import render



        text=render(cues,fmt)



        path=self._dub_save_path(fmt)



        if path is None:return False



        try:



            with path.open('x',encoding='utf-8',newline='\n') as file:file.write(text)



        except FileExistsError as error:



            raise ValueError('Choose a new filename. Existing subtitles are not changed.') from error



        return True







    def dub_export_audio(self,cues,tokens):



        from dubbing import assemble,cues as validate_cues,local_file



        cues=validate_cues(cues)



        if not isinstance(tokens,list) or len(tokens)!=len(cues) or any(t is not None and not isinstance(t,str) for t in tokens):



            raise ValueError('Choose the audio files again.')



        paths=[]



        with _dub_asset_lock:



            for token in tokens:



                if token is None:paths.append(None);continue



                value=_dub_assets.get(token)



                if not value:raise ValueError('Choose the audio file again.')



                path,size,modified=value



                props=local_file(path,{'.wav'},512*1024**2).stat()



                if (size,modified)!=(props.st_size,props.st_mtime_ns):



                    raise ValueError('A selected recording changed. Choose it again.')



                paths.append(path)



        if not any(paths):raise ValueError('Attach at least one local WAV clip.')



        ffmpeg=self._editor().ffmpeg()



        if not ffmpeg:raise ValueError('Install the existing local FFmpeg runtime from Video Editor to export WAV.')



        path=self._dub_save_path('.wav')



        if path is None:return None



        return assemble(ffmpeg,cues,paths,path,threading.Event())















    def media_transcription_status(self):



        from task_timing import snapshot



        return snapshot(getattr(self, 'media_state', {}))







    def media_cancel(self):



        if getattr(self, 'media_state', {}).get('running'):



            self.media_event.set()



        return 'Cancel requested.'







    def media_save_transcript(self):



        source = getattr(self, 'media_state', {}).get('result')



        if not source:



            return 'Transcribe a recording first.'



        destination = webview.windows[0].create_file_dialog(



            webview.FileDialog.SAVE, directory=str(downloads()), save_filename=Path(source).name,



            file_types=('Text (*.txt)',))



        if not destination:



            return 'Save canceled.'



        target = Path(destination[0] if isinstance(destination, (tuple,list)) else destination)



        if target.resolve() != Path(source).resolve():



            shutil.copy2(source, target)



        return 'Saved to '+str(target)



    def triposplat_settings(self, workflow_id=None):



        from template_graph import splat_fields



        return splat_fields(workflow_id)



    def template_model_settings(self, ident):



        service=self._templates()



        entry=service.get(ident)



        service.ready_entry(entry)



        from template_graph import model_settings



        return model_settings(service.graph(entry), entry['category'])







    def template_fields(self,ident,builtin_only=False):return self._templates().fields(ident,builtin_only=builtin_only is True)



    def template_upload(self,ident,key):



        from image_inputs import image_filter,normalize



        field=next(f for f in self._templates().fields(ident) if f['id']==key)



        filters=(image_filter(),) if field['kind']=='image' else ('Audio (*.wav;*.mp3;*.flac;*.ogg)',) if field['kind']=='audio' else ('Video (*.mp4;*.webm;*.mov;*.avi;*.mkv)',)



        selected=webview.windows[0].create_file_dialog(webview.FileDialog.OPEN,allow_multiple=False,file_types=filters)



        if not selected:return None



        path=Path(selected[0])



        if field['kind']=='image':
            if path.stat().st_size>100_000_000:raise ValueError('Choose an image smaller than 100 MB.')
            path,_=normalize(path.read_bytes(),APP_DIR/'generated/inputs',path.name,preview_max=256)



        result=self._templates().upload(ident,key,path);result['name']=Path(selected[0]).name;return result



    def template_drop(self,ident,key,name,data,builtin_only=False):



        import base64



        if not isinstance(data,str) or ',' not in data or len(data)>140_000_000:raise ValueError('Choose a file smaller than 100 MB.')



        field=next(f for f in self._templates().fields(ident,builtin_only=builtin_only is True) if f['id']==key)



        if field['kind']=='image':



            from image_inputs import normalize



            path,_=normalize(base64.b64decode(data.split(',',1)[1],validate=True),APP_DIR/'generated/inputs',name)



            result=self._templates().upload(ident,key,path);result['name']=Path(name).name;return result



        extension=Path(name).suffix.lower()



        if extension not in {'.png','.jpg','.jpeg','.webp','.gif','.mp4','.webm','.mov','.avi','.mp3','.wav','.flac'}:raise ValueError('Choose an image, audio, or video file.')



        if not isinstance(data,str) or len(data)>140_000_000:raise ValueError('Choose a file smaller than 100 MB.')



        content=base64.b64decode(data.split(',',1)[1],validate=True);folder=APP_DIR/'generated/inputs';folder.mkdir(parents=True,exist_ok=True);path=folder/(uuid.uuid4().hex+extension);path.write_bytes(content)



        try:return self._templates().upload(ident,key,path)



        finally:path.unlink()



    def template_clear_reference(self,ident,key):



        service=self._templates()



        service.uploads.get(ident,{}).pop(key,None)



        views=getattr(service,'view_uploads',{}).get(ident,{})



        root, separator, angle=key.partition('|')



        if separator:



            views.pop(angle,None)



            service.uploads.get(ident,{}).pop(root,None)



        else:



            views.clear()



    def template_start(self,ident,prompt='',settings=None):return self._templates().start(ident,prompt,settings,keep_inputs=True)

    def image_upscale_start(self):
        with gpu_tasks.condition:
            before={row['id'] for row in gpu_tasks.records}
            message=self.template_start('media-real-esrgan','',{})
            record=next((row for row in reversed(gpu_tasks.records) if row['id'] not in before and row['key']=='templates'),None)
            if record is None:return message
            record['studio_image_operation']=True
            record['studio_image_ready']=True
            return {'job_id':record['id']}

    def background_removal_job(self,job_id):
        from dashboard_outputs import output_kind
        with gpu_tasks.condition:
            record=next((row for row in gpu_tasks.records if row['id']==job_id and row.get('studio_image_operation')),None)
            if record is None:return {'status':'failed','message':'This image task is no longer available. Check Tasks or Recent outputs.'}
            state=record['state'];status=record['status'];message=state.get('message','')
            if status=='finished' and not record.get('studio_image_ready'):
                return {'status':'running','message':'Finishing image...'}
            if record.get('studio_image_error'):
                return {'status':'failed','message':record['studio_image_error']}
            response={'status':status,'message':message,'percent':state.get('overall_percent')}
            if status=='finished' and state.get('result'):
                path=Path(state['result']).resolve()
                if path.is_relative_to(APP_DIR.resolve()/'generated') and path.is_file() and output_kind(path)=='Image':
                    response['result']={'name':path.name,'url':path.relative_to(APP_DIR.resolve()).as_posix()}
            return response




    def image_edit_reference(self,name=None,data=None):



        from image_inputs import image_filter,normalize



        import base64



        if data is None:



            selected=webview.windows[0].create_file_dialog(webview.FileDialog.OPEN,allow_multiple=False,file_types=(image_filter(),))



            if not selected:return None



            path=Path(selected[0])



            if path.stat().st_size>100_000_000:raise ValueError('Choose an image smaller than 100 MB.')



            content=path.read_bytes();name=path.name



        else:



            if not isinstance(data,str) or len(data)>140_000_000:raise ValueError('Choose an image smaller than 100 MB.')



            content=base64.b64decode(data.split(',',1)[1],validate=True)



        path,info=normalize(content,APP_DIR/'generated/inputs',name or 'reference')



        self.image_edit_source=path



        return info







    def image_edit(self,model,prompt,settings=None):



        reference=getattr(self,'image_edit_source',None)



        if reference is None or not reference.is_file():return 'Choose a reference image first.'



        return self._image_edit(model,prompt,reference,settings)







    def _image_edit(self,model,prompt,reference,settings=None):



        options=dict(settings or {})



        folder=root/'ComfyUI_windows_portable/ComfyUI/input';folder.mkdir(parents=True,exist_ok=True)



        target='studio-edit-'+uuid.uuid4().hex+'.png';shutil.copy2(reference,folder/target)



        options['reference_input']=target



        if model in {'template-pixel-image-klein-fp8','template-pixel-image-klein-gguf'}:



            return self.template_image(model[9:],prompt,options)



        if model not in {'image','dreamxl','dream8','sdxlturbo','sdturbo'}:return 'Choose FLUX.2 Klein or a Stable Diffusion model for editing.'



        return self.create_3d(prompt,False,True,model,'pixal','image',options)







    def reconstruction_image_models(self):



        """List runnable reference editors and their downloadable counterparts."""



        supported={'image','dreamxl','dream8','sdxlturbo','sdturbo',



                   'template-pixel-image-klein-fp8','template-pixel-image-klein-gguf'}



        catalog=self._catalog()



        models=root/'ComfyUI_windows_portable/ComfyUI/models'



        rows={}



        for entry in catalog.list():



            ident=entry.get('legacy_id')



            if entry['category']!='Images' or ident not in supported:



                continue



            if entry.get('hardware_blocked') or entry.get('hardware_ineligible'):



                continue



            installed=entry['installed']



            if entry.get('template'):



                files=entry['template_files']



                installed=bool(files) and all(file_ready(



                    models/item['directory']/item['destination_name'],item['size']



                ) for item in files)



            if installed or entry['install_enabled']:



                rows[ident]={'id':ident,'name':entry['name'],'installed':installed,'catalog_id':entry['id']}



        for ident in ('dream8','dreamxl','sdturbo'):



            name,files=groups[ident]



            if (ident not in rows or not rows[ident]['installed']) and files and all(



                    file_ready(path,size) for _,_,size,path in files):



                rows[ident]={'id':ident,'name':name,'installed':True}



        return sorted(rows.values(),key=lambda row:(not row['installed'],'klein' not in row['id'],row['name']))







    def phone_cpu_background_available(self):

        from flat_cutout import remove_plain_background

        return callable(remove_plain_background)



    def chat_image_edit_models(self):



        supported={'image','dreamxl','dream8','sdxlturbo','sdturbo',



                   'template-pixel-image-klein-fp8','template-pixel-image-klein-gguf'}



        return [row for row in self.installed_models('Images') if row['id'] in supported]







    def chat_image_action(self,source,action,options=None,kind='chat',conversation=None):



        from base64 import b64decode



        from tempfile import TemporaryDirectory



        from urllib.parse import quote



        from PIL import Image



        from image_edit import composite_selected,edit_png,open_edit_image,square_edit_input,reference_edit_instruction



        from contextlib import nullcontext



        standalone=kind=='image-studio'



        service=None if standalone else self._chat(kind)



        options=options if isinstance(options,dict) else {}



        if action not in {'edit','remove','background','background-cpu','resize','markup'} or not isinstance(source,dict):



            raise ValueError('Choose an image and an editing action.')



        with service.lock if service else nullcontext():



            if service and service.active!=conversation:raise ValueError('Return to the chat that owns this image first.')



            if service and (service.state['running'] or getattr(service,'creative_job',None)):



                return 'Wait for this chat task to finish.'



            if standalone:



                data=source.get('data')



                if not isinstance(data,str) or not data.startswith('data:image/png;base64,') or len(data)>140_000_000:



                    raise ValueError('Choose a PNG image smaller than 100 MB.')



                original=open_edit_image(b64decode(data.split(',',1)[1],validate=True))



            elif 'attachment' in source:



                ident=source['attachment']



                if not isinstance(ident,str):raise ValueError('Choose an image attached to this chat.')



                attachment=service.attachments.get(ident) or next(



                    (item for message in service.messages for item in message.get('attachment_data',[]) if item['id']==ident),None)



                if not attachment or attachment['kind']!='image':raise ValueError('Choose an image attached to this chat.')



                original=open_edit_image(b64decode(attachment['content'],validate=True))



            else:



                address=source.get('url')



                if not isinstance(address,str):raise ValueError('Choose an image generated in this chat.')



                if not any((message.get('artifact') or {}).get('url')==address and message['artifact'].get('kind')=='Image'



                           for message in service.messages):



                    raise ValueError('Choose an image generated in this chat.')



                path=self._generated_asset(address)



                if path.stat().st_size>35_000_000:raise ValueError('Choose an image smaller than 35 MB.')



                original=open_edit_image(path.read_bytes())



            description={'edit':'Edit image','remove':'Remove selected object','background':'Remove background (BiRefNet)','background-cpu':'Remove background (CPU)',



                         'resize':'Resize image','markup':'Save markup'}[action]



            work=TemporaryDirectory(prefix='studio-chat-image-')



            folder=Path(work.name)



            finish=None



            label=description



            try:



                if action in {'edit','remove'}:



                    prompt=options.get('prompt','')



                    if not isinstance(prompt,str) or len(prompt)>1800 or action=='edit' and not prompt.strip():



                        raise ValueError('Describe the edit in up to 1,800 characters.')



                    mask=edit_png(options['mask']).getchannel('A') if options.get('mask') else None



                    if action=='remove' and (mask is None or not mask.getbbox()):



                        raise ValueError('Brush over the object or select an area first.')



                    if mask is not None and not mask.getbbox():mask=None



                    models={row['id']:row['name'] for row in self.chat_image_edit_models()}



                    choice=options.get('model') or next((item for item in (



                        'template-pixel-image-klein-fp8','template-pixel-image-klein-gguf','image') if item in models),next(iter(models),None))



                    if choice not in models:raise ValueError('Install FLUX.2 Klein or a supported Stable Diffusion model in Manage Models.')



                    label=models[choice]



                    size=1024 if max(original.size)>768 else 768 if max(original.size)>512 else 512



                    selection=mask if mask is not None else Image.new('L',original.size,255)



                    target=folder/'reference.png'



                    native=not choice.startswith('template-')



                    box=square_edit_input(original,selection if mask is not None else Image.new('L',original.size),



                                          size,folder,target.name,mark=not native and mask is not None)



                    request,preserve=reference_edit_instruction(prompt,action=action,selected=mask is not None)



                    if action=='remove':request='Remove the selected object and fill the area naturally with the surrounding background. '+request



                    if mask is not None and not native:request+=' Apply the edit to the marked region and remove the colored marking.'



                    def finish(path):



                        with Image.open(path) as result:



                            output=composite_selected(original,result.convert('RGBA'),selection,box,size,preserve=preserve)



                        result_path=folder/'edited.png'



                        output.save(result_path)



                        return name_asset(result_path,description,'images')



                    start=lambda:self._image_edit(choice,request,target,{'resolution':size,'reference_mask':native and mask is not None,'reference_preserve_structure':preserve})



                else:



                    job={'running':True}



                    event=threading.Event()



                    if action=='resize':



                        width,height=options.get('width'),options.get('height')



                        if any(type(value) is not int or not 1<=value<=8192 for value in (width,height)) or width*height>30_000_000:



                            raise ValueError('Choose dimensions up to 8,192 pixels and 30 megapixels.')



                    overlay=edit_png(options.get('overlay')) if action=='markup' else None



                    def run():



                        if event.is_set():raise Cancelled()



                        if action=='background':



                            from image_edit import remove_background



                            base=root/'ComfyUI_windows_portable/ComfyUI'



                            if not (base/'models/background_removal/birefnet.safetensors').is_file():



                                raise ValueError('Install the Pixal3D background removal dependency in Manage Models.')



                            ready_engine(8188,'three',event=event)



                            output=remove_background(base,original,job,event)



                        elif action=='background-cpu':

                            # Existing plain-background cutout algorithm, with no local model or engine startup.

                            from flat_cutout import remove_plain_background

                            source_copy=folder/'checked-source.png'

                            original.save(source_copy)

                            output=remove_plain_background(source_copy,{},event)

                            if output.getchannel('A').getextrema()==(255,255):

                                raise ValueError('CPU removal found no clear background. Try a plain background or use the BiRefNet option in Image Editing.')

                        elif action=='resize':



                            output=original.resize((width,height),Image.Resampling.LANCZOS)



                        else:



                            output=Image.alpha_composite(original,overlay.resize(original.size,Image.Resampling.BILINEAR))



                        if event.is_set():raise Cancelled()



                        target=folder/'edited.png'



                        output.save(target)



                        job.update(result=str(name_asset(target,description,'images')),message=description+' finished.')



                    def start():



                        gpu_tasks.submit('image',description,run,job,event,resource='gpu' if action=='background' else 'cpu')



                        return 'Added to Tasks.'



                with gpu_tasks.condition:



                    before={row['id'] for row in gpu_tasks.records}



                    message=start()



                    record=next((row for row in reversed(gpu_tasks.records) if row['id'] not in before and row['key']=='image'),None)



                if record is None:



                    work.cleanup()



                    return message



            except Exception:



                work.cleanup()



                raise



            if standalone:



                track=bool(options.get('return_background_job'))
                if track:record['studio_image_operation']=True
                def complete_image_edit():



                    try:



                        while record['status'] in {'queued','running'} or record['state'].get('running'):



                            time.sleep(.25)



                        result=record['state'].get('result')



                        if result and finish and record['status']=='finished':



                            record['state']['result']=str(finish(Path(result)))



                    except (OSError,ValueError) as error:



                        record['state']['message']='Image post-processing failed: '+str(error)
                        record['studio_image_error']=record['state']['message']
                        record['state']['result']=None;record['state']['url']=None;record['status']='failed'



                    finally:



                        work.cleanup()



                def tracked_complete():
                    try:complete_image_edit()
                    finally:record['studio_image_ready']=True
                threading.Thread(target=tracked_complete,daemon=True).start()
                if track:return {'job_id':record['id']}



                return 'Added to Tasks.'



            text=description+(': '+options['prompt'].strip() if action in {'edit','remove'} and options.get('prompt') else '')



            chat_id=service.active or service.new_conversation()



            request={'role':'user','content':text}



            service.history.append(chat_id,request,description if not service.messages else None)



            service.active=chat_id



            service.messages.append(request)



            service.state.update(messages=list(service.messages),creative={'running':True,'message':message,'section':'image'})



            service.creative_job=record







        def save_image(path):



            result=finish(path) if finish else path



            return {'name':result.name,'kind':'Image','model':label,



                    'url':quote(result.relative_to(APP_DIR.resolve()).as_posix())}







        self._watch_chat_creative(service,chat_id,record,'image',save_image,work.cleanup)



        return 'Added to Tasks.'







    def _prepare_image_template(self, ident, tab='image'):



        if ident != 'nemotron-labs-image-30b-a3b':



            return



        from nemotron_image_setup import require_memory



        require_memory(APP_DIR, tab)



        try:



            nodes=requests.get('http://127.0.0.1:8188/object_info/NemotronImageGenerate',timeout=3)



        except requests.RequestException:



            return



        if nodes.ok and not nodes.json():



            message=self.apply_memory_settings()



            if not message.startswith('Image engine restarting'):



                raise RuntimeError(message)







    def template_image(self,ident,prompt,settings=None,builtin_only=False):



        if not str(prompt).strip():return 'Describe your image first.'



        if section_states['image']['running']:return 'An image task is already running.'



        entry=self._templates().get(ident)



        if entry['category']!='Images':raise ValueError('Choose an image workflow.')



        self._prepare_image_template(ident)



        import secrets



        settings=dict(settings or {})



        resolution=int(settings.get('resolution',512))



        if resolution not in (512,768,1024):raise ValueError('Choose a supported image size.')



        settings['width']=settings['height']=resolution



        settings['seed']=int(settings['seed']) if settings.get('seed') not in ('',None) else secrets.randbits(53)



        from quality_presets import image_preset_steps



        preset, steps = image_preset_steps(ident, settings.get('preset'), settings.get('steps'))



        settings['preset'] = preset



        if steps is not None:



            settings['steps'] = steps



        section_states['image'].update(request=prompt,preview_model=None,image=None,image_generation=True,



            generation_stage='Loading model',generation_detail='',generation_meta={'prompt':prompt,'model':'template-'+ident,'settings':settings.copy()})



        return self._templates().start(ident,prompt,settings,section_states['image'],cancel_events['image'],'image',builtin_only=builtin_only is True)



    def template_status(self):



        from task_timing import snapshot



        return self._model_task_snapshot(snapshot(self._templates().state))



    def _model_task_snapshot(self, state):



        from mesh_output import triangle_count



        result=state.get('result')



        if result and not state.get('running'):



            count=triangle_count(result)



            if count is not None:state['triangles']=count



        return state



    def template_cancel(self):return self._templates().cancel()



    def template_save(self):



        source=self._templates().state.get('result')



        if not source:return 'Generate a result first.'



        destination=webview.windows[0].create_file_dialog(webview.FileDialog.SAVE,directory=str(downloads()),save_filename=export_name(source))



        if not destination:return 'Save canceled.'



        if isinstance(destination,(tuple,list)):destination=destination[0]



        if Path(source).resolve()!=Path(destination).resolve():shutil.copy2(source,destination)



        return 'Saved to '+str(destination)



    phone_access_lock=threading.RLock()







    def _chat_route_guard(self):
        # One process-wide initialization lock avoids two Chat instances for one record.
        return self.__dict__.setdefault('_shared_chat_lock',threading.RLock())

    def _new_chat_service(self,kind,restore=True):
        from chat_service import Chat
        return Chat(APP_DIR,gpu_tasks,self._catalog(),start_services,kind,lambda key:self._custom_backends().local_chat_target(key),restore=restore,restore_phone=False,remember_phone=kind=='phone')

    def _base_chat(self,kind):
        if kind not in ('chat','code','workflow','phone'):raise ValueError('Choose a known chat workspace.')
        name=kind+'_service'
        with self._chat_route_guard():
            if not hasattr(self,name):
                service=self._new_chat_service(kind,restore=kind!='phone');setattr(self,name,service)
                if kind=='phone':
                    from phone_chat_history import saved_selection,rows
                    known,ident=saved_selection(service.history)
                    if not known:
                        saved=rows(service.history);ident=saved[0]['id'] if saved else None
                    if ident:self.phone_service=self._shared_record(ident,phone=True)
            return getattr(self,name)

    def _chat(self,kind='chat'):
        if kind=='chat':
            shared=getattr(self,'desktop_shared_chat',None)
            if shared is not None:return shared
        return self._base_chat(kind)

    def _shared_record(self,ident,phone=False):
        from phone_chat_history import _ident,rows
        history=self._base_chat('chat').history
        if ident is None:return self._new_chat_service('phone' if phone else 'chat',restore=False)
        _ident(ident);record_kind=history.conversation_kind(ident)
        if record_kind not in ('chat','phone'):raise ValueError('Choose an existing saved Chat conversation.')
        for existing in (getattr(self,'phone_service',None),getattr(self,'desktop_shared_chat',None),getattr(self,'chat_service',None)):
            if existing is not None and existing.active==ident:
                if not phone and existing.phone_project_unloaded:
                    if existing.select(ident)!='Ready':raise ValueError('Wait for the current phone response before opening desktop project tools.')
                return existing
        service=self._new_chat_service(record_kind,restore=False);service.remember_phone=False
        if service.select(ident,load_project=not phone)!='Ready':raise ValueError('Could not open the saved conversation.')
        return service

    def _select_chat_record(self,ident,kind):
        with self._chat_route_guard():
            current=self._chat(kind)
            if current.state['running'] or getattr(current,'creative_job',None):return 'Stop the current response before switching chats.'
            if kind=='phone':
                from phone_chat_history import remember_selection
                target=self._shared_record(ident,phone=True)
                current.remember_phone=False;target.remember_phone=True
                self.phone_service=target;remember_selection(target.history,ident)
                return 'Ready'
            if kind=='chat':
                ordinary=self._base_chat('chat')
                if ident is not None:
                    target=self._shared_record(ident)
                    if target.kind=='phone':self.desktop_shared_chat=target
                    else:self.chat_service=target;self.desktop_shared_chat=None
                    return 'Ready'
                if ordinary is getattr(self,'phone_service',None):self.chat_service=self._new_chat_service('chat',restore=False)
                else:
                    result=ordinary.select(None)
                    if result!='Ready':return result
                    ordinary.unsaved_model=None
                self.desktop_shared_chat=None;return 'Ready'
            return current.select(ident)

    def chat_model_preference(self,conversation,model,kind='chat'):
        import re
        from phone_model_inventory import identifier
        if kind not in ('chat','phone') or not isinstance(model,str) or not (model in ('llm','studio:assistant') or identifier(model) and (model.startswith('ollama:') or kind=='chat' and model.startswith('openai-local:'))):raise ValueError('Choose a supported model.')
        service=self._chat(kind)
        with service.lock:
            if conversation!=service.active:raise ValueError('Chat changed before model selection. Choose the model again.')
            if kind=='phone' and model!='llm':
                from chat_model_registry import ASSISTANT_TAG
                installed=self.ollama_catalog_installed()
                if model=='studio:assistant' and ASSISTANT_TAG not in installed or model!='studio:assistant' and model not in {'ollama:'+tag for tag in installed}:raise ValueError('Choose an installed local model.')
            if service.active:service.history.set_conversation_model(service.active,model)
            else:service.unsaved_model=model
            return {'conversation':conversation,'model':model}

    def _design(self):



        with design_service_lock:



            if not hasattr(self,'design_service'):



                from design_loop import DesignLoop



                self.design_service=DesignLoop(APP_DIR,start_services,queue=gpu_tasks)



            return self.design_service



    def design_loop_start(self,prompt,config,approved=False,kind='chat'):



        from chat_workspace import Project



        service=self._chat(kind)



        with service.lock:



            if not service.project:



                raise ValueError('Choose the project folder from the Chat + menu first.')



            if service.state['running'] or getattr(service,'creative_job',None):



                raise ValueError('Wait for the current Chat task before starting the design loop.')



            if not isinstance(config,dict):raise ValueError('Provide design loop settings.')



            ids=config.get('attachments',[])



            if not isinstance(ids,list) or len(ids)>6 or any(not isinstance(ident,str) or ident not in service.attachments for ident in ids):



                raise ValueError('Choose up to six current Chat attachments.')



            references=[service.attachments[ident] for ident in dict.fromkeys(ids)]



            if sum(row['size'] for row in references)>28_000_000:



                raise ValueError('Use design references totaling at most 28 MB.')



            if config.get('model')=='auto':



                from chat_model_registry import auto_coding_tag, installed_tags



                from ollama_library import backend_stamp



                try: inventory=installed_tags()



                except (requests.RequestException,ValueError):inventory={}



                selected=auto_coding_tag(APP_DIR,hardware.snapshot(),inventory,self._model_diagnostics().snapshot()['results'],



                                         backend_stamp(root/'Ollama'/'ollama.exe'))



                config={**config,'model':selected}



            return self._design().start(Project(service.project.root),prompt,config,approved,references)



    def design_loop_status(self,kind='chat'):



        project=self._chat(kind).project



        state=self._design().snapshot() if project else None



        return state if state and Path(state['project'])==project.root else None



    def design_loop_control(self,action,kind='chat'):



        if self.design_loop_status(kind) is None:



            raise ValueError('Choose the original project folder to control this task.')



        return self._design().control(action)



    def _studio_background_ready(self):



        return (root/'ComfyUI_windows_portable/ComfyUI/models/background_removal/birefnet.safetensors').is_file()



    def chat_studio_confirm(self,ticket,conversation,approved=False):



        if approved is not True:



            raise PermissionError('Approve this reviewed Studio action explicitly.')



        service=self._chat()



        from chat_studio_tools import nav



        with service.lock:



            last=service.messages[-1] if service.messages else {}



            offer=last.get('creation') or {}



            if (not isinstance(conversation,str) or conversation!=service.active or not isinstance(ticket,str)



                    or last.get('role')!='assistant' or offer.get('action')!='studio-job' or ticket!=offer.get('ticket')):



                raise ValueError('Review a current Studio action in this chat first.')



            if service.state['running'] or getattr(service,'creative_job',None):



                return 'Wait for this chat task to finish.'



            plan=offer['plan']



            action=plan.get('operation')



            if action=='world':



                if not self.world_procedural_capabilities().get('available'):



                    raise ValueError('Install Blender before starting a procedural world.')



                receipt=self.world_procedural_start(plan['theme'],plan['size'],plan['seed'],'balanced')



                job=Path(receipt['folder']).name



                return service.record_exchange('Build the reviewed procedural world.',



                    f"World Studio started building the scene. Job {job[:8]}. Open World Studio to follow it.",



                    {'action':'studio-guide','workspace':nav('world')})



            if action=='background' and not self._studio_background_ready():



                raise ValueError('Install the local BiRefNet model first.')



            if action not in {'resize','background','background-cpu'}:



                raise ValueError('Unsupported Studio action.')



            settings={key:plan[key] for key in ('width','height') if key in plan}



            return self.chat_image_action(plan['source'],action,settings,'chat',conversation)







    def chat_send(self,text,model='llm',approved=False,online=False,kind='chat',attachments=None,settings=None,retry=False):



        service=self._chat(kind)



        options=dict(settings or {})
        if kind in ('chat','phone') and service.active is None and isinstance(model,str) and (model in ('llm','studio:assistant') or model.startswith('ollama:') or kind=='chat' and model.startswith('openai-local:')):service.unsaved_model=model
        if kind=='phone' and service.kind=='chat':
            # Remote continuation of an existing desktop record is local text only.
            from chat_model_registry import ASSISTANT_PROFILE,ASSISTANT_TAG
            installed=self.ollama_catalog_installed() if model not in ('llm','auto',None,'') else ()
            if model==ASSISTANT_PROFILE and ASSISTANT_TAG not in installed or model not in ('llm','auto',None,'',ASSISTANT_PROFILE) and model not in {'ollama:'+tag for tag in installed}:raise ValueError('Choose an installed local model.')
            if attachments or options.get('media_ids') or retry or online not in (None,False,'off'):raise ValueError('This desktop chat supports local text only on your phone.')
            return service.send(text,'llm' if model in ('auto',None,'') else model,approved,False,settings=options,phone_plain=True)
        if kind=='chat' and service.kind=='phone':
            # Shared phone chats use the local-only phone engine and cannot open desktop-only files or projects.
            if attachments or options.get('media_ids') or online not in (None,False,'off'):
                raise ValueError('Shared phone chat supports local text. Use a desktop-only chat for desktop attachments or online tools.')
            from chat_model_registry import ASSISTANT_PROFILE,ASSISTANT_TAG
            installed=self.ollama_catalog_installed() if model not in ('llm','auto',None,'') else ()
            if model==ASSISTANT_PROFILE and ASSISTANT_TAG not in installed or model not in ('llm','auto',None,'',ASSISTANT_PROFILE) and model not in {'ollama:'+tag for tag in installed}:
                raise ValueError('Choose an installed local model for this shared conversation.')
            model='llm' if model in ('auto',None,'') else model
            return service.send(text,model,approved,False,settings={'project_mode':'chat','creative_mode':'chat','reasoning_effort':options.get('reasoning_effort',0)},retry=retry)
        from chat_auto_router import project_turn_mode
        effective_project_text=text if retry is not True else next((m.get('content','') for m in reversed(service.messages) if m.get('role')=='user'),text)
        options['project_mode']=project_turn_mode(effective_project_text,options.get('project_mode','chat'),bool(service.project))
        settings=options



        import re



        from chat_service import CHAT_MESSAGE_LIMIT, asks_model_identity



        if retry is not True and isinstance(text, str) and len(text)>CHAT_MESSAGE_LIMIT:



            return 'Chat supports up to 200,000 characters per message. Split the text into separate messages.'



        if isinstance(text,str) and retry is not True and not attachments and not options.get('media_ids') and asks_model_identity(text):



            if model in (None,'','llm','auto'):

                if any(item.get('role')=='assistant' and item.get('response_model') for item in service.messages):

                    tag='llm'

                else:

                    tag,error,_=self._chat_reply_model(model,{**options,'project_mode':'chat'},service,text,False)

                    if not tag:return service.record_exchange(text,error or 'No local model is ready. No model ran for this identity check.')

                return service.send(text,tag,True,False,settings=settings,route={'conversation':service.active,'identity_auto':True})

            return service.send(text,model,approved,False,settings=settings)



        if (kind=='chat' and isinstance(text,str) and retry is not True and not attachments



                and not options.get('media_ids') and options.get('project_mode','chat')=='chat'



                and options.get('creative_mode','auto') in ('auto','chat','text')):



            from chat_model_import import request as model_import_request, model_link



            # This classifier uses only local catalog metadata. It never installs, visits a URL or runs code.



            if len(text)<=1200 and ('https://' in text or re.match(r'^\s*(?:(?:can|could|would) you\s+)?(?:please\s+)?(?:add|install|import|find)\b',text,re.I)):



                catalog=self._catalog()



                offer=model_import_request(text,catalog.entries)



                if offer:



                    if offer['kind']=='matches':



                        ids={row['id'] for row in offer['rows']}



                        current={row['id']:row for row in catalog.list() if row['id'] in ids}



                        matches=[]



                        for row in offer['rows']:



                            state=current.get(row['id'],{})



                            bundle={key:row.get(key) for key in ('id','name','license','reference_only')}



                            bundle.update(source=model_link(row)['url'],install=bool(state.get('install_enabled') and not state.get('hardware_blocked') and not row.get('reference_only')),



                                          status='Reference only; no in-app runner' if row.get('reference_only') else state.get('status','Setup not verified'))



                            from chat_model_import import public_source



                            workflow=public_source(row.get('workflow_url') or row.get('workflow_repository'))



                            if workflow and workflow['kind']=='workflow':bundle['workflow']=workflow['url']



                            matches.append(bundle)



                        offer['rows']=matches



                        reply="I found these verified catalog entries. Review their sources and licenses below. Saving a reference does not download or install anything."



                        if offer['missing']:reply+=" No exact verified match for: "+', '.join(offer['missing'])+"."



                    elif offer['kind']=='workflow':



                        reply="I can open this public link in Custom Workflows. You still pick or confirm the JSON, and review any missing files separately."



                    else:



                        reply="I don't have an exact verified catalog match. Open Marketplace to check the public publisher metadata. No files have been downloaded."



                    return service.record_exchange(text,reply,{'action':'model-import','offer':offer})



        if kind=='chat' and isinstance(text,str) and retry is not True and online in (None,False,'off') and not options.get('media_ids'):



            import re



            from app_settings import load



            from chat_history import LAST_PROJECT



            if LAST_PROJECT.search(text) and re.match(r'^\s*(what|which|do you remember|tell me|remind me)\b',text,re.I):



                limit=int(load(service.app)['chat_memory_gb']*1_000_000_000)



                project=service.history.last_project() if limit else None



                if project:



                    title,request=project



                    reply=f'Your most recent saved project was **{title}**.'



                    if request and len((title+request).encode('utf-8'))<=limit:



                        quote=' '.join(request.split())



                        reply+=f'\n\nYour original request was: “{quote}”'



                    return service.record_exchange(text,reply)



        if hasattr(self,'design_service') and self.design_service.active_for(service.project) and options.get('project_mode','chat')!='chat':



            raise ValueError('Wait for the design loop before editing this project in Chat.')



        if kind in ('chat','phone') and isinstance(text,str) and retry is not True and options.get('creative_mode')=='auto' and options.get('project_mode','chat')=='chat':



            import re



            from chat_intent import (accepts_creation, creative_description_followup, creative_idea_groups,



                                     creative_intent, missing_creative_subject, named_creative_request, flat_cutout_request,



                                     image_capability_question, image_offer_followup, select_chat_image)



            media_ids=options.get('media_ids',[])



            if not isinstance(media_ids,list) or len(media_ids)>6 or any(not isinstance(ident,str) for ident in media_ids):



                raise ValueError('Choose up to six current attachments.')



            with service.lock:



                last=service.messages[-1] if service.messages else {}



                prior=last.get('creation')



                offer_reply=None



                if kind=='chat' and online in (None,False,'off'):



                    from chat_studio_tools import guide, parse, review



                    if prior and prior.get('action') in {'studio-guide','studio-job'} and not media_ids and accepts_creation(text):



                        if prior['action']=='studio-job':



                            return self.chat_studio_confirm(prior['ticket'],service.active,approved=True)



                        return service.record_exchange(text,'Use the workspace button to continue.',prior)



                    request=parse(text)



                    if request:



                        mode,workspace,config=request



                        if mode=='job':



                            try:answer,offer,selection=review(self,service,workspace,config,media_ids)



                            except ValueError as error:return service.record_exchange(text,str(error))



                            return service.record_exchange(text,answer,offer,selection)



                        answer,offer=guide(workspace)



                        return service.record_exchange(text,answer,offer)



                from chat_intent import mesh_finish_request, finish_preparation, normalize_tool_request
                finish_plan=mesh_finish_request(text)
                if finish_plan:
                    note,preparation=finish_preparation(self,finish_plan,self.chat_generation_choices('text-to-3d'))
                    if preparation and not media_ids:
                        creation={'action':'text-to-3d','prompt':preparation['prompt'],
                                  'model':preparation['mesh'],'requested_model':preparation['mesh_name'],
                                  'url':None,'run_automatically':False,'preparation_only':True}
                        return service.record_exchange(text,note,creation,prepared=True)
                    if media_ids and preparation:
                        note=note.split('Preparation only:',1)[0]+'Use the attached reference in 3D Studio to create the coarse mesh.'
                    return service.record_exchange(text,note,prepared=True)

                if image_capability_question(text):



                    selected_name='Meta Glimmer' if 'glimmer' in str(model).casefold() else 'The selected chat model'



                    return service.record_exchange(text,



                        f"No. {selected_name} can't generate images. I can use a separate image-generation model. Want me to use one?",



                        {'action':'await-description','target':'image','image_offer':'await-approval'})



                had_image_offer=bool(prior and prior.get('image_offer'))



                if had_image_offer:



                    phase=prior['image_offer']



                    decision,subject=image_offer_followup(text,creative_idea_groups(service.messages))



                    if decision=='model-question':



                        return service.record_exchange(text,



                            "A chat model like Glimmer doesn't generate pictures. Its vision component lets it understand pictures. Say yes if you'd like me to use a separate image-generation model.",



                            {**prior,'image_offer':'await-approval'})



                    if decision=='decline':



                        return service.record_exchange(text,"Okay, I won't generate an image.")



                    if decision=='describe' and phase=='await-approval':



                        if len(subject)>2000:return 'Enter a creative request under 2,000 characters.'



                        return service.record_exchange(text,



                            "I have the description. Say yes if you'd like me to use an image-generation model.",



                            {**prior,'offer_subject':subject})



                    if decision=='approve' or decision=='describe' and phase=='approved':



                        offer_reply=subject or prior.get('offer_subject')



                        if not offer_reply:



                            return service.record_exchange(text,"What would you like the image to show?",



                                {'action':'await-description','target':'image','image_offer':'approved'})



                    else:



                        prior=None



                if not offer_reply and accepts_creation(text):



                    if prior:



                        if prior.get('action')=='await-description':



                            subject='image' if prior.get('target')=='image' else '3D model'



                            return service.record_exchange(text,f'What would you like me to make {"an" if subject=="image" else "a"} {subject} of?',prior)



                        if prior.get('action') in {'image','text-to-3d','image-to-3d','video','music','voice'}:return 'Choose generation models.'



                        if kind=='chat':return self.chat_confirm_creation(text)



                image=next((service.attachments[ident] for ident in media_ids if service.attachments.get(ident,{}).get('kind')=='image'),None)



                previous_image,image_ambiguous=select_chat_image(service.messages,text)



                normalized_request=normalize_tool_request(text)
                requested_model,prompt=named_creative_request(normalized_request)
                initial_action=creative_intent(normalized_request,bool(image))
                if not requested_model and initial_action and re.search(r'\b(?:using|with|via)\b',normalized_request,re.I):
                    ready=self.chat_generation_choices(initial_action)
                    requested_model,prompt=named_creative_request(normalized_request,[r for key in ('image','mesh','media') for r in ready.get(key,[])])



                follow_up=bool(re.search(r'\b(?:(?:this|that|previous|last|latest)\s+|the\s+(?:generated|most recent)\s+)(?:image|picture|photo)\b',prompt,re.I)



                               or re.search(r'\b(?:make|turn|convert|transform)\s+(?:it|this|that)\s+(?:into\s+)?(?:an?\s+)?3[ -]?d\b',prompt,re.I))



                if previous_image and flat_cutout_request(prompt):follow_up=True



                action=creative_intent(prompt,bool(image or previous_image and follow_up))



                if action in {'text-to-3d','image-to-3d'} and not image and image_ambiguous and follow_up:



                    return service.record_exchange(text,'Which generated image should I turn into a 3D model? Say “use the latest image” or attach the one you want.')



                if (action=='image-to-3d' or action=='text-to-3d' and follow_up) and not (image or previous_image and follow_up):



                    return service.record_exchange(text,'Attach the image you want to turn into a 3D model, or create one in this chat first.')



                direct_action=bool(action) and not prompt.strip().endswith('?')



                target=missing_creative_subject(prompt)



                if target and action!='image-to-3d' and not offer_reply:



                    subject='an image' if target=='image' else 'a 3D model'



                    return service.record_exchange(text,f'Yes. What would you like me to make {subject} of?',



                                                   {'action':'await-description','target':target,'requested_model':requested_model})



                description_followup=bool(offer_reply)



                if offer_reply:



                    if len(offer_reply)>2000:return 'Enter a creative request under 2,000 characters.'



                    action,prompt,requested_model,follow_up='image',offer_reply,None,False



                awaiting_subject=bool(prior and prior.get('action')=='await-description')



                if not action and awaiting_subject:



                    description=creative_description_followup(text,creative_idea_groups(service.messages))



                    if description:



                        target=prior.get('target','text-to-3d')



                        action='image-to-3d' if target=='text-to-3d' and image else target



                        prompt=description



                        requested_model=requested_model or prior.get('requested_model')

                        description_followup=True



                mesh_model=None



                choose_for_last_image=bool(previous_image and not action and not awaiting_subject and not had_image_offer and re.match(r'^\s*(?:please\s+)?use\s+',text,re.I))



                if choose_for_last_image or action in {'text-to-3d','image-to-3d'}:



                    names=[row for row in self.chat_mesh_choices() if re.search(r'(?<!\w)'+re.escape(row['name'])+r'(?!\w)',text,re.I)]



                    mesh_model=max(names,key=lambda row:len(row['name']))['id'] if names else None



                    if action=='image-to-3d' and flat_cutout_request(prompt):mesh_model='flat-cutout'



                if choose_for_last_image and mesh_model:



                    action='image-to-3d'



                    follow_up=True



                if action:



                    if len(text)>2000:return 'Enter a creative request under 2,000 characters.'



                    preview={'image':'an image','text-to-3d':'a 3D model','image-to-3d':'a 3D model from the image',



                             'music':'a music clip','voice':'a voice recording','video':'a video'}[action]



                    if mesh_model=='flat-cutout':requested_model='Flat 3D Cutout'



                    creation={'action':action,'prompt':prompt,'model':mesh_model,'requested_model':requested_model,



                              'url':previous_image if follow_up and not image else None,



                              'run_automatically':bool(offer_reply or direct_action and not description_followup)}



                    if description_followup:creation['description_followup']=True



                    creation['run_automatically']=False

                    if action in {'image','text-to-3d','image-to-3d'}:

                        review,creation=service.prepare_creation(text,'',creation)

                        if creation:

                            review='Generate with Creative Studio? '+review

                        return service.record_exchange(text,review,creation,

                            image if action=='image-to-3d' else None,prepared=True)

                    return service.record_exchange(text,f'Generate with Creative Studio? Review this request for {preview}: {prompt[:380]}',

                                                   creation,image if action=='video' else None)

                if re.search(r'\b(?:what|which|recommend|best|fastest|show|list)\b.{0,100}\bmodels?\b|\bmodels?\b.{0,60}\b(?:recommend|should i use)\b',text,re.I):



                    explicit_mesh=bool(re.search(r'\b(?:3[ -]?d|mesh)\b',text,re.I))



                    if re.search(r'\b(?:image|picture|photo)(?:[ -]+generation)?[ -]+models?\b|\bmodels?\b.{0,50}\b(?:images|pictures|photos)\b',text,re.I) and not explicit_mesh:



                        tiers={'sdturbo':'Fastest','sdxlturbo':'Fastest','image':'Balanced','dream8':'Balanced'}



                        choices=[{**row,'group':tiers.get(row['id'],'High quality')} for row in self.chat_generation_choices('image')['image']]



                        return service.record_model_advice(text,choices,'image generation')



                    if explicit_mesh or previous_image and re.search(r'\b(?:turn|convert|mesh|sculpt)\b',text,re.I):



                        return service.record_model_advice(text,self.chat_mesh_choices())



        route=None



        active=service.active



        effective=text if retry is not True else next((m.get('content','') for m in reversed(service.messages)



                                                       if m.get('role')=='user'),text)



        model,selection_error,route=self._chat_reply_model(model,options,service,effective,retry is True)



        if selection_error:



            return selection_error



        if not model:



            return 'Install a local language model to start chatting.'



        if route:



            return service.send(text,model,approved,online,attachments,settings,retry is True,route={**route,'conversation':active})



        return service.send(text,model,approved,online,attachments,settings,retry is True)







    def _chat_runtime_capabilities(self,tag,revision=None,backend=None):



        from chat_workspace import OLLAMA



        cache=getattr(self,'_auto_chat_probe_cache',{})



        self._auto_chat_probe_cache=cache



        key=(tag,revision,backend)



        row=cache.get(key) if revision else None



        if row and time.monotonic()-row[0]<25:



            return row[1]



        try:



            with requests.Session() as session:



                session.trust_env=False



                reply=session.post(OLLAMA+'show',json={'model':tag},timeout=(1,2),allow_redirects=False)



                if not reply.ok:return None



                values=reply.json().get('capabilities',[])



                if not isinstance(values,list):return None



                result=tuple(v for v in values if isinstance(v,str))



        except (requests.RequestException,ValueError,AttributeError):



            return None



        if revision and result:



            if len(cache)>64:cache.clear()



            cache[key]=(time.monotonic(),result)



        return result







    def _chat_reply_model(self,model,options,service,text,retry):



        from chat_auto_router import choose,intent,media



        visual=media(service,options,retry)
        if model=='studio:assistant':
            from chat_model_registry import ASSISTANT_TAG,assistant_present
            if visual:return None,'Creative Studio AI uses a text model. Choose a local vision model or Auto to analyze an image or video.',None
            if not assistant_present(APP_DIR) and ASSISTANT_TAG not in self.ollama_catalog_installed():
                return None,'Creative Studio AI requires the built-in Qwen3 4B model in Manage Models.',None
            return model,None,None



        if model and model.startswith(('catalog:','openai-local:')):



            if visual:return None,'This selected model is not approved for image/video analysis. Choose a local vision model or switch to Auto for this request.',None



            return model,None,None



        if model and model.startswith('ollama:'):



            if model[7:] not in self.ollama_catalog_installed():



                return None,'The selected chat model is unavailable. Choose an installed model or switch to Auto.',None



            if not visual:return model,None,None



            caps=self._chat_runtime_capabilities(model[7:])



            if not caps or 'vision' not in caps:



                return None,'The selected model cannot be verified for image/video analysis. Choose a local vision model or switch to Auto for this request.',None



            return model,None,{'vision_tag':model[7:]}



        if model not in (None,'','llm','auto'):



            return None,'Choose an installed chat model or Auto.',None



        from model_storage import assistant_weights



        from ollama_library import backend_stamp,catalog_snapshot,runtime_version



        from chat_workspace import OLLAMA



        from chat_model_registry import installed_inventory



        from app_settings import load



        builtin=assistant_weights(root,APP_DIR)



        try:builtin_ready=file_ready(builtin,groups['llm'][1][0][2])



        except OSError:builtin_ready=False



        role=intent(text if isinstance(text,str) else '',options.get('project_mode','chat'),



                    visual,options.get('reasoning_effort'))



        try:inventory=installed_inventory()



        except (requests.RequestException,ValueError):inventory={}



        chosen=None



        if inventory:



            state=hardware.snapshot()



            backend=backend_stamp(ollama_executable())



            catalog=catalog_snapshot(APP_DIR,state)



            version=runtime_version(OLLAMA) if any(row.get('requires') and row['tag'] in inventory for row in catalog) else None



            try:



                diagnostics=Path(APP_DIR)/'model-diagnostics.json'



                tested=json.loads(diagnostics.read_text(encoding='utf-8')) if diagnostics.stat().st_size<1_000_000 else {}



                if not isinstance(tested,dict):tested={}



            except (OSError,ValueError):tested={}



            chosen,_caps=choose(inventory,catalog,tested,state,backend,role,load(APP_DIR)['ram_offload'],



                lambda tag:self._chat_runtime_capabilities(tag,inventory[tag].get('digest'),backend),



                builtin_ready=builtin_ready,runtime=version)



        elif builtin_ready and not visual:



            chosen='llm'



        if visual and not chosen:



            return None,'Auto could not verify an installed vision model that fits the hardware. Choose a local vision model, or install one from Manage Models.',None



        if not chosen and not inventory and options.get('project_mode','chat')=='chat':



            rows=self.installed_models('LLMs')



            chosen=next((row['id'] for row in rows if not row.get('native') and row['id'].startswith('catalog:')



                        and (row.get('entry') or {}).get('source_verified') is True



                        and not row.get('setup_required')),None)



        if not chosen and inventory:



            return None,'Auto could not verify a suitable installed model for this request. Select a local model manually or review setup in Manage Models.',None



        if not chosen:return None,None,None



        route={'auto':role}



        if visual and chosen.startswith('ollama:'):route['vision_tag']=chosen[7:]



        return chosen,None,route



    def chat_confirm_creation(self,response='Yes, continue.',mesh_model=None,image_model=None,media_model=None,



                              voice_text=None,voice_reference=None,voice_instruction='',texture_options=None):



        service=self._chat()



        with service.lock:



            if len(service.messages)<2:return 'Ask Chat what to create first.'



            request,reply=service.messages[-2:]



            creation=reply.get('creation')



            if not creation or creation.get('action') in {'studio-guide','studio-job'}:



                return 'Ask Chat what to create first, or use the reviewed Studio action button.'



            if creation['action']=='describe':



                return service.record_exchange(response,'What would you like me to make a 3D model of?',{'action':'await-description','target':'text-to-3d'})



            image=next((row for row in request.get('attachment_data',[]) if row['kind']=='image'),None)



            if creation['action']=='await-description':return 'Tell me what the model should look like.'



            requested=creation.get('requested_model')

            if requested:

                named=self.chat_generation_choices(creation['action'],requested).get('requested_matches') or {}

                if not named:

                    return 'That named model is not installed or compatible with this action. Choose an installed variant by name.'

                selected={'mesh':mesh_model or creation.get('model'),'image':image_model,'media':media_model}

                if not any(selected.get(key) in ids for key,ids in named.items()):

                    return 'Choose the requested installed model or one of its matching variants before generating.'

            kwargs={'mesh_model':mesh_model or creation['model'],'artifact_url':creation['url'],'confirmed_image':image,'response':response,'texture_options':texture_options}
            if creation.get('preparation_only') is True:
                # Do not inherit hidden finishing options from a previous job.
                kwargs.update(preparation_only=True,texture_options=None)



            if image_model is not None:kwargs['image_model']=image_model



            if media_model is not None:kwargs['media_model']=media_model



            if creation['action']=='voice' and voice_text is not None:



                return self._chat_start_generation('voice',voice_text,media_model=media_model,



                                                   voice_reference=voice_reference,voice_instruction=voice_instruction,



                                                   texture_options=texture_options)



            return self._chat_start_generation(creation['action'],creation['prompt'],**kwargs)



    def chat_status(self,kind='chat'):
        service=self._chat(kind);return {**service.snapshot(),'shared_phone':kind=='chat' and service.kind=='phone'}



    def phone_relay(self, action='status', fields=None):

        from phone_relay import Relay, RelayPreflight, preflight_result

        with self.phone_access_lock:

            relay=getattr(self,'phone_relay_service',None)

            if relay is None:

                self.phone_relay_service=relay=Relay(self,APP_DIR)

            if action=='status':return relay.snapshot()

            if action=='configure':
                if not isinstance(fields,dict) or fields.get('approved') is not True:
                    return relay.configure(fields)
                # Changing the account or credentials requires new auto-start consent.
                from app_settings import load,save
                if load(APP_DIR)['auto_start_internet_phone']:
                    save(APP_DIR,{'auto_start_internet_phone':False})
                return relay.configure(fields)

            if action=='start':

                if getattr(self,'phone_server',None):

                    return preflight_result('phone_session_active')

                try:return relay.start(fields)

                except RelayPreflight as error:return preflight_result(error.code)

                except PermissionError:return preflight_result('approval_required')

                except Exception:return preflight_result('relay_preflight_failed')

            if action=='stop':return relay.stop()

            if action=='forget-device':return relay.forget()

            if action=='remove-config':
                from app_settings import load,save
                if load(APP_DIR)['auto_start_internet_phone']:
                    save(APP_DIR,{'auto_start_internet_phone':False})
                return relay.remove()

            raise ValueError('Choose a known phone relay action.')



    def phone_access(self, action='status', request_id=None):



        with self.phone_access_lock:



            server=getattr(self,'phone_server',None)



            relay=getattr(self,'phone_relay_service',None)

            if action in ('device-requests','approve-device','deny-device'):
                from re import fullmatch
                ready=(server is not None and getattr(server,'scheme',None)=='https'
                       and getattr(server,'mode',None)=='lan-https'
                       and getattr(server,'pairings',None) is not None
                       and not getattr(server,'relay',None) and not getattr(server,'overlay',None)
                       and not (relay and relay.worker and relay.worker.is_alive()))
                if not ready:
                    if action=='device-requests':return {'requests':[]}
                    raise ValueError('Start trusted local Wi-Fi before approving your phone.')
                if action=='device-requests':
                    visible=[]
                    for row in server.pending_device_requests()[:1]:
                        ident=row.get('id');phrase=row.get('phrase');seconds=row.get('expires_seconds')
                        if (isinstance(ident,str) and fullmatch(r'[A-Za-z0-9_-]{10,80}',ident)
                                and isinstance(phrase,str) and fullmatch(r'[A-Za-z0-9 -]{3,52}',phrase)
                                and type(seconds) is int and 0<seconds<=180):
                            visible.append({'id':ident,'phrase':phrase,'expires_seconds':seconds})
                    return {'requests':visible,'paired':server.status().get('paired') is True}
                if not isinstance(request_id,str) or not fullmatch(r'[A-Za-z0-9_-]{10,80}',request_id):
                    raise ValueError('Select the matching current phone request.')
                if not server.approve_device_request(request_id,action=='approve-device'):
                    raise ValueError('That request expired or was already handled.')
                return {'approved':action=='approve-device'}




            if relay and relay.worker and relay.worker.is_alive():



                if action=='stop':return relay.stop()



                if action=='status':return relay.snapshot()



                if action=='forget-device':return relay.forget()



                if action in {'start','start-https','start-vpn-https','start-https-remember'}:



                    raise ValueError('Stop the browser relay before starting a separate phone session.')



            if action=='forget-device':

                if server:

                    server.forget_device()

                    return server.status()

                from phone_pairings import Pairings

                try:Pairings(create=False).revoke()

                except FileNotFoundError:pass

                return {'running':False,'paired':False,'code':'','urls':[],'remembered':False,'remember_until':0}

            if action=='lan-remember-status':
                from lan_phone_config import get_local_identity_status
                try:return {**get_local_identity_status(),'message':''}
                except (ValueError,OSError):return {'saved':True,'message':'Saved secure Wi-Fi setup cannot be read. Stop the local link and remove/reconfigure it.'}
            if action=='create-lan-identity':
                if server or relay and relay.worker and relay.worker.is_alive():raise ValueError('Stop the current phone connection before creating a local HTTPS identity.')
                from studio_web import addresses
                from lan_phone_config import create_local_identity
                interfaces=addresses()
                if not interfaces:raise ValueError('Connect this PC to the private Wi-Fi first.')
                return create_local_identity(APP_DIR,interfaces[0])
            if action=='export-lan-certificate':
                from lan_phone_config import export_local_certificate
                destination=webview.windows[0].create_file_dialog(webview.FileDialog.SAVE,save_filename='Creative Studio Local Wi-Fi CA.cer',file_types=('Public certificate (*.cer)',))
                if not destination:return {'exported':False}
                export_local_certificate(destination[0] if isinstance(destination,(list,tuple)) else destination)
                return {'exported':True}
            if action=='forget-lan-https':
                if server:raise ValueError('Stop the local phone connection before removing secure Wi-Fi setup.')
                from lan_phone_config import forget_saved
                forget_saved()
                return {'saved':False,'message':'Saved secure Wi-Fi setup removed.'}
            if action=='vpn-status':

                from phone_overlay import detect

                return {key:value for key,value in detect().items() if key!='overlay'}

            if action in {'start','start-https','start-vpn-https','start-https-remember'} and not server:



                from studio_web import PhoneServer, addresses, phone_tls_context



                overlay=None

                if action=='start-vpn-https':

                    from phone_overlay import detect

                    verified=detect()

                    if not verified.get('available'):raise ValueError(verified['message'])

                    overlay=verified['overlay']

                interfaces=[overlay['ip']] if overlay else addresses()



                if not interfaces:



                    raise ValueError('Connect this PC to a private Wi-Fi or wired home network first.')



                tls=None
                saved=None
                if action=='start':
                    from lan_phone_config import load_saved
                    saved=load_saved(APP_DIR,interfaces)
                    if saved:
                        host,tls=saved
                        interfaces=[host]
                if action=='start-https-remember':
                    from lan_phone_config import saved_setup
                    if saved_setup():raise ValueError('Remove the saved secure Wi-Fi setup before replacing it.')



                if action in {'start-https','start-vpn-https','start-https-remember'}:



                    certificate=webview.windows[0].create_file_dialog(



                        webview.FileDialog.OPEN,allow_multiple=False,file_types=('PEM certificate chain (*.pem;*.crt;*.cer)',))



                    if not certificate:return {'running':False,'paired':False,'code':'','urls':[]}



                    key=webview.windows[0].create_file_dialog(



                        webview.FileDialog.OPEN,allow_multiple=False,file_types=('PEM private key (*.pem;*.key)',))



                    if not key:return {'running':False,'paired':False,'code':'','urls':[]}



                    first=lambda selection:selection[0] if isinstance(selection,(list,tuple)) else selection



                    if action=='start-https-remember':
                        from lan_phone_config import trusted_context
                        tls=trusted_context(APP_DIR,interfaces[0],first(certificate),first(key))
                    else:
                        tls=phone_tls_context(first(certificate),first(key),APP_DIR,hostname=overlay['hostname']) if overlay else phone_tls_context(first(certificate),first(key),APP_DIR,remember_host=interfaces[0])



                try:



                    args={'overlay':overlay} if overlay else {}

                    self.phone_server=server=PhoneServer(self,APP_DIR,host=interfaces[0],tls_context=tls,**args)
                    if action=='start-https-remember':
                        try:
                            if server.pairings is None:raise ValueError('Secure current-user pairing storage is unavailable.')
                            from lan_phone_config import LanRemember
                            LanRemember(create=True).write(interfaces[0],Path(first(certificate)).resolve(),Path(first(key)).resolve())
                        except (OSError,ValueError):
                            server.stop();self.phone_server=None
                            raise ValueError('Secure Wi-Fi setup could not be saved. No connection was left running.') from None



                except OSError as error:



                    raise ValueError('Phone Access could not start on port 17863. Check whether it is already in use.') from error



            elif action=='stop' and server:



                server.stop()



                self.phone_server=server=None



            elif action not in {'start','start-https','start-vpn-https','start-https-remember','stop','status'}:



                raise ValueError('Choose Start or Stop Phone Access.')



            if server:return server.status()

            try:

                from phone_pairings import Pairings

                until=Pairings(create=False).expiry()

            except (OSError,ValueError):until=0

            return {'running':False,'paired':False,'code':'','urls':[],'remembered':bool(until),'remember_until':until}



    def custom_workflow_steps(self):



        from custom_workflows import MODEL_FIELDS,STEPS



        return [{'kind':kind,'label':label,'input':input_type,'output':output_type,'models':MODEL_FIELDS.get(kind,{})}



                for kind,(label,input_type,output_type) in STEPS.items()]



    def custom_workflow_model_choices(self,kind):



        from custom_workflows import MODEL_FIELDS



        if not isinstance(kind,str) or kind not in MODEL_FIELDS:



            return {}



        if kind=='chat':



            entries=self.installed_models('LLMs')



            options={row['id']:row for row in entries if row['id']!='llm'}



            for row in self.chat_model_options():



                if row.get('id') and row['id']!='llm':options[row['id']]=row



            return {'chat':list(options.values())}



        return self.chat_generation_choices(kind)



    def _custom_workflows(self):



        if not hasattr(self,'workflow_runner'):



            from custom_workflows import WorkflowRun



            self.workflow_runner=WorkflowRun(self._custom_workflow_step,self._cancel_custom_step)



        return self.workflow_runner



    def _workflow_templates(self):



        if not hasattr(self,'_workflow_template_service'):



            from workflow_templates import Templates



            from hashlib import sha256



            scope=sha256(str(APP_DIR.resolve()).casefold().encode('utf-8')).hexdigest()[:20]



            private=Path(os.environ.get('LOCALAPPDATA') or Path.home()/'AppData/Local')/'CreativeStudio'/'WorkflowTemplates'



            private.mkdir(parents=True,exist_ok=True)



            self._workflow_template_service=Templates(APP_DIR,self._custom_workflows(),self.custom_workflow_model_choices,storage=private/scope)



        return self._workflow_template_service



    def workflow_template_save(self,name,nodes,edges,variables):return self._workflow_templates().save(name,nodes,edges,variables)



    def workflow_template_list(self):return self._workflow_templates().list()



    def workflow_template_view(self,ident):return self._workflow_templates().view(ident)



    def workflow_template_rename(self,ident,name):return self._workflow_templates().rename(ident,name)



    def workflow_template_validate(self,ident,values):return self._workflow_templates().validate(ident,values)



    def workflow_template_start(self,ident,values,approved=False,review=None):



        if approved is not True:



            raise PermissionError("Review and run the local template explicitly.")



        if not isinstance(review,str) or len(review)!=64:



            raise ValueError("Review the exact workflow plan before running.")



        return self._workflow_templates().start(ident,values,approved,review)



    def workflow_template_resume(self,ident,attempt,approved=False):



        return self._workflow_templates().resume(ident,approved,attempt)



    def workflow_template_runs(self):return self._workflow_templates().runs()



    def workflow_template_cancel(self,ident):return self._workflow_templates().cancel(ident)



    def custom_workflow_start(self,ident,nodes,edges):return self._custom_workflows().start(ident,nodes,edges)



    def custom_workflow_status(self):



        workflow=self._custom_workflows().snapshot()



        if workflow['status']=='Running':



            status=self._chat('workflow').snapshot()



            active=status if status['running'] else status.get('creative',{})



            if active.get('running'):



                workflow['timing']={**{key:active.get(key) for key in (



                    'started_at','queued','paused','eta_overdue','overall_percent','stage_percent')},'running':True,



                    'stage_eta':active.get('total_eta') or active.get('stage_eta'),



                    'eta_scope':'current workflow step'}



        return workflow



    def custom_workflow_cancel(self):self._custom_workflows().cancel()



    def _cancel_custom_step(self):



        self._chat('workflow').cancel()



        self.chat_creative_cancel('workflow')



    def _custom_workflow_step(self,kind,source,event,models):



        service=self._chat('workflow')



        before=len(service.snapshot()['messages'])



        if event.is_set():raise Cancelled('Workflow canceled.')



        finishing={'use_hi3d':models.get('use_hi3d') is True}



        if models.get('use_ultratex') is True:



            from mesh_texturing import saved_model_settings



            finishing={**saved_model_settings(APP_DIR,True),**finishing,'texture_matte':True}



        if models.get('use_supratex') is True:



            finishing.update({key:models[key] for key in ('use_supratex','supratex_size','supratex_max_faces','supratex_seed','supratex_finish','supratex_orientation') if key in models})



        if kind=='chat':



            model=models.get('chat','llm')



            if model.startswith('catalog:') and not any(row['id']==model for row in self.installed_models('LLMs')):



                raise ValueError('Choose an installed language model on the Chat step.')



            message=service.send(source,model=model,approved=True)



        elif kind=='image-to-3d':



            message=self._chat_start_generation(kind,'',kind='workflow',artifact_url=source['url'],mesh_model=models.get('mesh'),



                                                texture_options=finishing)



        else:



            if len(source)>2000:raise ValueError('The preceding step returned more than 2,000 characters. Ask Chat to produce a shorter prompt.')



            message=self._chat_start_generation(kind,source,kind='workflow',image_model=models.get('image'),



                                                mesh_model=models.get('mesh'),media_model=models.get('media'),



                                                texture_options=finishing if kind=='text-to-3d' else None)



        if message!='Added to Tasks.':raise RuntimeError(message or 'The engine did not start.')



        if event.is_set():self._cancel_custom_step()



        while True:



            with service.lock:



                snapshot=service.snapshot()



                busy=snapshot['running'] or bool(getattr(service,'creative_job',None))



            if not busy:break



            time.sleep(.20)



        if event.is_set():raise Cancelled('Workflow canceled.')



        for reply in reversed(snapshot['messages'][before:]):



            if reply.get('role')!='assistant':continue



            if kind=='chat' and reply.get('content'):return reply['content']



            if reply.get('artifact'):return reply['artifact']



        raise RuntimeError((snapshot.get('creative',{}).get('message') if kind!='chat' else snapshot.get('message')) or 'The step finished without an output.')



    def chat_web_providers(self):



        from accounts import serper_key



        from app_settings import load



        return {'google':bool(serper_key(APP_DIR)),'searxng':bool(load(APP_DIR)['searxng_server'])}



    def searxng_connect(self,address):



        from app_settings import save



        from online_reference import LOCAL_SEARXNG, search_searxng, searxng_url



        if not isinstance(address,str):raise ValueError('Enter a SearXNG server address.')



        server=searxng_url(address.strip() or LOCAL_SEARXNG)



        search_searxng('SearXNG',server)



        save(APP_DIR,{'searxng_server':server})



        return 'SearXNG verified and set as the default search provider.'



    def chat_web_search(self,query,provider='wikipedia'):



        from accounts import serper_key



        from online_reference import search_google, search_searxng, search_wikipedia



        if not isinstance(query,str) or not query.strip() or len(query)>500:



            raise ValueError('Enter a search between 1 and 500 characters.')



        try:



            if provider=='wikipedia':return search_wikipedia(query)



            if provider=='searxng':



                from app_settings import load



                return search_searxng(query,load(APP_DIR)['searxng_server'])



            if provider=='google':



                key=serper_key(APP_DIR)



                if not key:raise ValueError('Add a Serper API key in Settings to use in-app Google Search.')



                return search_google(query,key)



            raise ValueError('Choose SearXNG, Wikipedia, or Google Search.')



        except requests.RequestException:



            raise RuntimeError('The search provider could not be reached. Try again later.') from None



    def invokeai_probe(self,port=9090):



        from invokeai_local import inspect



        return inspect(port)







    def chat_open_web_url(self,address):



        from urllib.parse import urlsplit



        import webbrowser



        if not isinstance(address,str) or len(address)>4096 or any(ord(char)<32 for char in address):



            raise ValueError('Enter a valid HTTP or HTTPS address.')



        url=urlsplit(address)



        if url.scheme not in {'http','https'} or not url.hostname or url.username is not None or url.password is not None:



            raise ValueError('Enter a valid HTTP or HTTPS address.')



        if not webbrowser.open(address):raise RuntimeError('Windows could not open the default browser.')



        return True



    def _generated_asset(self,address):



        from dashboard_outputs import asset_path



        from urllib.parse import unquote



        if not isinstance(address,str) or not address.startswith('generated/') or len(address)>4096:



            raise ValueError('Choose a generated file from Creative Studio.')



        return asset_path(APP_DIR,unquote(address),None)



    def chat_open_generated(self,address):



        path=self._generated_asset(address)



        try:os.startfile(path)



        except OSError as error:raise RuntimeError('Windows could not open this file. Check its default app.') from error



        return True



    def save_generated_asset(self,address):



        source=self._generated_asset(address)



        folder=downloads()



        folder.mkdir(parents=True,exist_ok=True)



        destination=webview.windows[0].create_file_dialog(



            webview.FileDialog.SAVE,directory=str(folder),save_filename=export_name(source))



        if not destination:return None



        target=Path(destination[0] if isinstance(destination,(tuple,list)) else destination)



        if target.resolve()!=source.resolve():shutil.copy2(source,target)



        return str(target)



    def _save_image_as(self,source,fmt):
        from image_export import export_image
        return export_image(source,fmt,downloads(),export_name(source),lambda folder,name,types:
            webview.windows[0].create_file_dialog(webview.FileDialog.SAVE,directory=folder,save_filename=name,file_types=types))

    def save_generated_image(self,address,fmt='png'):
        return self._save_image_as(self._generated_asset(address),fmt)

    def save_result_image(self,section='image',fmt='png'):
        source=section_states.get(section,section_states['assistant']).get('result')
        if not source:return None
        return self._save_image_as(source,fmt)

    def save_generated_model(self,address,fmt='glb'):



        from dashboard_outputs import output_kind



        from mesh_service import FORMATS,convert_3mf,process



        from tempfile import TemporaryDirectory







        source=self._generated_asset(address)



        if output_kind(source)!='3D model' or fmt not in FORMATS:



            raise ValueError('Choose a generated 3D model and a supported export format.')



        extension='glb' if fmt=='glb_static' else fmt



        label='GLB without rig' if fmt=='glb_static' else fmt.upper()



        stem=Path(export_name(source)).stem+(' - no rig' if fmt=='glb_static' else '')



        folder=downloads()



        folder.mkdir(parents=True,exist_ok=True)



        destination=webview.windows[0].create_file_dialog(



            webview.FileDialog.SAVE,directory=str(folder),save_filename=f'{stem}.{extension}',



            file_types=(f'{label} (*.{extension})',))



        if not destination:return None



        target=Path(destination[0] if isinstance(destination,(tuple,list)) else destination).with_suffix('.'+extension)



        if source.resolve()==target.resolve():



            if fmt!=source.suffix.lower().lstrip('.'):



                raise ValueError('Choose a different name to preserve your original model.')



            return str(target)



        if fmt==source.suffix.lower().lstrip('.'):



            shutil.copy2(source,target)



        elif fmt=='3mf' and (source.parent/'layered-print.3mf').is_file():



            shutil.copy2(source.parent/'layered-print.3mf',target)



        elif fmt=='3mf' and (source.parent/'cutout.json').is_file():



            from flat_print import export



            result=export(APP_DIR,source,{},threading.Event())



            shutil.copy2(result['path'],target)



        else:



            cache=APP_DIR/'generated/cache'



            cache.mkdir(parents=True,exist_ok=True)



            with TemporaryDirectory(prefix='recent-export-',dir=cache) as work:



                if source.suffix.lower()=='.3mf':



                    mesh=Path(work)/'imported.glb'



                    convert_3mf(root,source,mesh)



                    source=mesh



                result=process(APP_DIR,source,'export',fmt,output_folder=Path(work)/'export')



                shutil.copy2(result['path'],target)



        program=source.with_suffix('.geofunc.txt')



        if program.is_file():



            sidecar=Path(target).with_suffix('.geofunc.txt')



            if sidecar.exists():sidecar=sidecar.with_name(sidecar.stem+'-'+uuid.uuid4().hex[:8]+'.txt')



            shutil.copy2(program,sidecar)



        return str(target)



    def chat_cancel(self,kind='chat'):return self._chat(kind).cancel()



    def chat_toggle_pause(self,kind='chat'):return self._chat(kind).toggle_pause()



    def chat_clear(self,kind='chat'):return self._select_chat_record(None,kind)



    def chat_list(self,kind='chat'):

        service=self._chat(kind)

        ordinary=self._base_chat('chat').list() if kind=='chat' else service.list()
        if kind!='chat':return ordinary

        from phone_chat_history import rows

        merged={row['id']:row for row in ordinary+rows(service.history)}
        with service.history.connection() as db:
            order=db.execute("SELECT id FROM conversations WHERE kind IN ('chat','phone') ORDER BY pinned DESC,updated DESC,rowid DESC").fetchall()
        return [merged[ident] for ident, in order if ident in merged]



    def chat_phone_history(self,ident,before=None):

        from phone_chat_history import transcript

        return transcript(self._chat('chat').history,ident,before,self._generated_asset)



    def chat_phone_continue(self,ident):
        # Backward-compatible entry point now selects the original record.
        return self.chat_select(ident,'chat')

    def game_starter_detect(self):



        from game_creation import candidates



        candidate=next(iter(candidates(downloads())),None)



        return self._game_starter_register('godot',candidate) if candidate else None







    def game_starter_pick(self, kind):



        from game_creation import inspect_glb



        if not isinstance(kind,str) or kind not in ('folder','godot','glb'):



            raise ValueError('Choose a valid starter input.')



        if kind=='folder':



            picked=webview.windows[0].create_file_dialog(webview.FileDialog.FOLDER)



        else:



            picked=webview.windows[0].create_file_dialog(webview.FileDialog.OPEN, file_types=(



                ('Godot executable (*.exe)' if kind=='godot' else 'Self-contained GLB (*.glb)'),))



        if not picked:



            return None



        path=Path(picked[0] if isinstance(picked,(list,tuple)) else picked)



        if kind=='glb':



            inspect_glb(path)



        return self._game_starter_register(kind,path)







    def _game_starter_register(self, kind, path):



        token=uuid.uuid4().hex



        with _game_selection_lock:



            while len(_game_selections)>=64:



                _game_selections.pop(next(iter(_game_selections)))



            _game_selections[token]=(kind,path)



        return {'token':token,'label':path.name or str(path)}







    def _game_starter_resolve(self,kind,token):



        with _game_selection_lock:



            row=_game_selections.get(token) if isinstance(token,str) else None



        if row is None or row[0]!=kind:



            raise ValueError('Choose the '+kind+' again.')



        return row[1]







    def game_starter_build(self,name,folder,godot=None,glb=None):



        from game_creation import create,verify



        destination=self._game_starter_resolve('folder',folder)



        binary=self._game_starter_resolve('godot',godot) if godot else None



        asset=self._game_starter_resolve('glb',glb) if glb else None



        path=create(destination,name,APP_DIR/'assets/game-starter',asset)



        result=None



        if binary is not None:



            try:



                result=verify(binary,path)



            except ValueError as error:



                result={'verified':False,'detail':str(error)}



        return {'project':self._game_starter_register('project',path),'verification':result}







    def game_starter_open_folder(self,token):



        directory=self._game_starter_resolve('project',token)



        if not (directory/'project.godot').is_file():



            raise ValueError('Project folder is not available.')



        os.startfile(directory)



        return True















    def chat_projects(self,kind='chat'):return self._chat(kind).history.projects()



    def chat_named_project(self,action,ident=None,name=None,folder=None,kind='chat'):



        if kind=='chat' and self._chat(kind) is getattr(self,'phone_service',None) and self._chat(kind).kind=='chat' and action=='open':
            if self.chat_clear(kind)!='Ready':raise ValueError('Stop the current response before switching chats.')
        if kind=='chat' and self._chat(kind).kind=='phone':
            if action!='open':raise ValueError('Start a desktop-only chat to manage projects.')
            if self.chat_clear(kind)!='Ready':raise ValueError('Stop the current response before switching chats.')
        return self._chat(kind).named_project(action,ident,name,folder)



    def chat_pick_project_folder(self):



        selected=webview.windows[0].create_file_dialog(webview.FileDialog.FOLDER)



        return (selected[0] if isinstance(selected,(list,tuple)) else selected) if selected else None



    def chat_choose_project(self, kind='chat', clear=False):



        service=self._chat(kind)



        if clear is True:return service.choose_project(None)



        folder=self.chat_pick_project_folder()



        return service.choose_project(folder) if folder else None



    def chat_create_game_project(self,kind='chat'):



        return self._chat(kind).create_chat_project()



    def chat_move_game_project(self,kind='chat'):



        service=self._chat(kind)



        if hasattr(self,'design_service') and self.design_service.active_for(service.project):



            raise ValueError('Wait for the design loop to finish moving or editing project files.')



        chosen=self.chat_pick_project_folder()



        return service.move_chat_project(chosen) if chosen else None



    def chat_export_project_artifact(self, request, action='save', kind='chat'):

        import re

        from zipfile import ZIP_DEFLATED,ZipFile

        if action not in {'save','zip','folder','preview','reveal','open'} or not isinstance(request,dict):

            raise ValueError('Choose a verified local export action.')

        service=self._chat(kind)

        root,files=service.project_artifacts(request)

        if action in {'preview','reveal','open'}:

            if not request.get('path') or len(files)!=1:

                raise ValueError('Choose a single approved file first.')

            relative,data=files[0]

            target=root/relative

            suffix=target.suffix.lower()

            try:decoded=None if 0 in data else data.decode('utf-8-sig')

            except UnicodeError:decoded=None

            view='reveal'

            if decoded is not None and suffix in {'.htm','.html'} and re.search(r'<!doctype\s+html|<html\b|<body\b|<script\b',decoded,re.I):

                view='browser'

            elif decoded is not None and suffix in {'.txt','.md','.json','.csv','.ini','.yaml','.yml','.toml','.xml','.log'}:

                view='text'

            if action in {'reveal','open'}:

                if action=='open' and view=='browser':

                    if request.get('open_local_html') is not True:

                        raise PermissionError('Confirm that you want to run this local page in your browser.')

                    os.startfile(target)

                    return 'Opened the reviewed local HTML in your browser.'

                windir=Path(os.environ.get('WINDIR','C:/Windows'))

                if action=='open' and view=='text':

                    subprocess.Popen([str(windir/'System32/notepad.exe'),str(target)])

                    return 'Opened the reviewed file in Notepad.'

                subprocess.Popen([str(windir/'explorer.exe'),'/select,',str(target)])

                return 'Opened the file location.'

            allowed={'.txt','.md','.html','.htm','.css','.js','.mjs','.json','.py','.lua','.gd','.ts','.tsx','.jsx','.xml','.yaml','.yml','.ini','.toml','.csv','.svg','.rs','.cpp','.h','.java','.cs','.sql','.sh','.ps1','.bat','.cmd'}

            result={'path':relative,'bytes':len(data),'kind':'binary','text':'','truncated':False,'open_mode':view}

            if suffix not in allowed or 0 in data:return result

            try:text=data.decode('utf-8-sig')

            except UnicodeError:return result

            # HTML, XML, JavaScript and scripts are always sent as inert text.

            return {**result,'kind':'text','text':text[:131072],'truncated':len(text)>131072}

        if action=='folder':

            os.startfile(root)

            return 'Opened the project folder.'

        if action=='save' and (len(files)!=1 or not request.get('path')):

            raise ValueError('Choose one approved file to save.')

        name='Creative Studio Project Files.zip' if action=='zip' else Path(files[0][0]).name

        target=webview.windows[0].create_file_dialog(webview.FileDialog.SAVE,directory=str(downloads()),save_filename=name)

        if not target:return ''

        destination=Path(target if isinstance(target,str) else target[0])

        if action=='zip' and destination.suffix.lower()!='.zip':

            raise ValueError('Choose a ZIP filename.')

        if action=='save' and destination.suffix.lower()!=Path(name).suffix.lower():

            raise ValueError('Keep the original filename extension.')

        from project_fix import is_link

        if (not destination.is_absolute() or str(destination).startswith((chr(92)*2,'//'))

                or destination.parent.resolve(strict=True)!=destination.parent or destination.resolve().is_relative_to(root)

                or any(is_link(folder) for folder in (destination.parent,*destination.parent.parents))):

            raise ValueError('Save a separate copy outside the project in a regular local folder.')

        # Never overwrite a file, including originals inside the active project.

        with destination.open('xb') as handle:

            try:

                if action=='zip':

                    with ZipFile(handle,'w',ZIP_DEFLATED) as archive:

                        for relative,data in files:archive.writestr(relative,data)

                else:handle.write(files[0][1])

            except (OSError,ValueError):

                handle.close()

                destination.unlink()

                raise

        return 'Saved '+destination.name



    def chat_project_view(self, action, argument='', kind='chat'):



        service=self._chat(kind)



        if action in {'open_game','open_folder','open_file'}:



            with service.lock:



                if not service.project:



                    raise ValueError('Choose a project folder first.')



                path=service.project.path(argument)



                if not path.is_file():



                    raise ValueError('That file is no longer in the selected project.')



            if action=='open_game' and path.suffix.lower() not in {'.html','.htm'}:



                raise ValueError('Choose an HTML game to open in your browser.')



            try:



                if action=='open_file':



                    editor=Path(os.environ.get('WINDIR','C:/Windows'))/'System32/notepad.exe'



                    subprocess.Popen([str(editor),str(path)])



                else:os.startfile(path if action=='open_game' else path.parent)



            except OSError as error:raise RuntimeError('Windows could not open the project file.') from error



            return 'Opened.'



        if action in {'apply','undo'} and hasattr(self,'design_service') and self.design_service.active_for(service.project):



            raise ValueError('Wait for the design loop before changing project files.')



        return service.project_view(action,argument)



    def chat_pick_attachments(self,kind='chat'):



        selected=webview.windows[0].create_file_dialog(webview.FileDialog.OPEN,allow_multiple=True)



        return self._chat_files(kind,selected or ())



    def _chat_files(self,kind,paths):



        service=self._chat(kind)



        if kind=='chat' and service.kind=='phone':return {'files':[],'errors':['Use a desktop-only chat to attach desktop files and folders.']}
        results={'files':[],'errors':[]}



        for path in paths[:6]:



            try:



                candidate=Path(path)



                if candidate.is_dir():



                    if hasattr(self,'design_service') and self.design_service.active_for(service.project):



                        raise ValueError('Finish the design loop before switching project folders.')



                    service.choose_project(candidate)



                    results['project']=str(candidate)



                else:results['files'].append(service.add_file(candidate))



            except Exception as error:



                results['errors'].append(Path(path).name+': '+str(error))



        if len(paths)>6:results['errors'].append('Only the first six items were added.')



        return results



    def chat_add_attachment(self,name,data,kind='chat'):



        import base64



        from chat_attachments import FILE_LIMIT



        if not isinstance(data,str) or len(data)>FILE_LIMIT*4//3+8:raise ValueError('Choose an attachment under 12 MB.')



        if kind=='chat' and self._chat(kind).kind=='phone':raise ValueError('Use a desktop-only chat to attach desktop files.')
        return self._chat(kind).add_attachment(name,base64.b64decode(data,validate=True))



    def chat_remove_attachment(self,ident,kind='chat'):self._chat(kind).discard_attachment(ident)



    def chat_attachment_preview(self,ident,kind='chat'):return self._chat(kind).media_preview(ident)



    def chat_drop_updates(self,kind='chat'):



        service=self._chat(kind)



        with service.lock:



            updates=service.drop_updates[:]



            service.drop_updates.clear()



            return updates



    def chat_mesh_choices(self):

        return self._chat_mesh_choices()



    def _chat_mesh_choices(self,catalog_rows=None):



        groups={



            'Fastest':{'catalog:triposr','hy3d20'},



            'Balanced':{'pixal-gguf','trellis-gguf','pixal'},



        }



        rows=[{'id':'flat-cutout','name':'Flat 3D Cutout','group':'Fastest'}]



        for model in self._installed_models('3D',single_view=True,catalog_rows=catalog_rows):



            ident=model['id']



            if model.get('setup_required') or ident in {'trellis-v1','hy3dmv','hy3dmvturbo'}:continue



            if not model.get('native') and not ident.startswith('catalog:'):continue



            group=next((tier for tier,ids in groups.items() if ident in ids),'High quality')



            rows.append({'id':ident,'name':model['name'],'group':group})



        return rows



    def chat_convert_image(self, artifact_url, model):



        return self.chat_creative_start('image-to-3d','',mesh_model=model,artifact_url=artifact_url)



    def chat_generation_choices(self,action,requested=None):

        choices=self._chat_generation_choices(action)

        if requested:

            from creative_model_target import matches

            choices={**choices,'requested_matches':{key:[row['id'] for row in result]

                     for key,rows in choices.items() if key in {'image','mesh','media'}

                     and isinstance(rows,list) and (result:=matches(requested,rows))}}

        return choices



    def _chat_generation_choices(self,action,catalog_rows=None):

        installed=lambda category:self._installed_models(category,catalog_rows=catalog_rows)



        if action=='transcription':



            from transcribe_worker import installed as whisper_installed

            rows=list(installed('Transcription'))
            if whisper_installed(root) and not any(row['id'].removeprefix('catalog:')=='whisper-tiny-en' for row in rows):
                rows.insert(0,{'id':'whisper-tiny-en','name':'Whisper Tiny English'})



            return {'media':[{**row,'id':row['id'].removeprefix('catalog:')} for row in rows]}



        if action=='vision':



            from chat_workspace import OLLAMA



            from ollama_library import candidates



            names=self.ollama_catalog_installed()



            known={row['tag'] for row in candidates() if 'vision' in row['features']}



            media=[]



            for name in names:



                if name in known:



                    media.append({'id':name,'name':name})



                    continue



                try:



                    reply=requests.post(OLLAMA+'show',json={'model':name},timeout=2)



                    if reply.ok and 'vision' in reply.json().get('capabilities',[]):



                        media.append({'id':name,'name':name})



                except requests.RequestException:



                    continue



            return {'media':media}



        supported={'image','dreamxl','dream8','sdxlturbo','sdturbo'}



        images=[row for row in installed('Images') if row['id'] in supported or



                row['id'].startswith(('template-','catalog:'))] if action in {'image','text-to-3d'} else []



        if action=='image-to-3d':meshes=self._chat_mesh_choices(catalog_rows)



        elif action=='text-to-3d':meshes=[row for row in self._chat_mesh_choices(catalog_rows) if row['id']!='flat-cutout']



        else:meshes=[]



        category={'video':'Video','music':'Music','voice':'TTS'}.get(action)



        native={'video':set(),'music':{'music'},'voice':{'voice_qwen','voice_breeze'}}.get(action,set())



        media=[row for row in installed(category) if row['id'] in native or



               row['id'].startswith(('template-','catalog:'))] if category else []



        if action=='voice':



            from voice_adapters import capabilities
            from voice_studio_service import LEGACY, ADAPTER_DEFAULTS
            decorated=[]
            for row in media:
                ident=row['id'];caps=LEGACY.get(ident,{})
                if ident.startswith('catalog:'):
                    from adapters import adapter_for
                    entry=row.get('entry') or self._catalog().get(ident[8:])
                    caps=capabilities(entry) or ADAPTER_DEFAULTS.get(adapter_for(entry).id,{})
                tasks=caps.get('tasks',[])
                if not any(t in tasks for t in ('tts','clone','design')):continue
                controls=caps.get('controls',{})
                decorated.append({**row,'voice_tasks':tasks,'supports_delivery':any(k in controls for k in ('direction','instruction','style')),
                    'reference_required':'clone' in tasks and 'tts' not in tasks and 'design' not in tasks})
            media=decorated



        return {'image':images,'mesh':meshes,'media':media}



    def chat_creative_start(self, action, prompt, image_id=None, kind='chat', mesh_model=None, artifact_url=None,image_model=None,media_model=None,voice_reference=None,voice_instruction='',texture_options=None,preparation_only=False):



        if kind=='chat' and self._chat(kind).kind=='phone':raise ValueError('Use the paired phone or a desktop-only chat for this creative action.')
        return self._chat_start_generation(action,prompt,image_id,kind,mesh_model,artifact_url,image_model=image_model,



                                           media_model=media_model,voice_reference=voice_reference,voice_instruction=voice_instruction,texture_options=texture_options,**({'preparation_only':True} if preparation_only is True else {}))







    def _chat_start_generation(self, action, prompt, image_id=None, kind='chat', mesh_model=None, artifact_url=None, response=None, confirmed_image=None,image_model=None,media_model=None,voice_reference=None,voice_instruction='',texture_options=None,preparation_only=False):
        if kind=='chat' and self._chat(kind).kind=='phone':raise ValueError('Use the paired phone or a desktop-only chat for this creative action.')



        from base64 import b64decode



        from urllib.parse import quote



        from dashboard_outputs import KINDS



        if action not in {'image','text-to-3d','image-to-3d','music','voice','video'}:



            raise ValueError('Choose an available creative action.')



        if not isinstance(prompt,str) or len(prompt)>2000 or not prompt.strip() and action!='image-to-3d':



            raise ValueError('Enter a creative request under 2,000 characters.')



        config=texture_options if isinstance(texture_options,dict) and preparation_only is not True else {}



        preset=config.get('preset','Balanced')



        if preset not in ('Fast','Balanced','Quality'):preset='Balanced'



        mesh_settings={'preset':preset,'use_hi3d':config.get('use_hi3d') is True}



        if config.get('use_ultratex') is True:



            mesh_settings.update(use_ultratex=True,ultratex_backend=config.get('ultratex_backend','gguf'),



                                 texture_front=config.get('texture_front',0),texture_matte=config.get('texture_matte',True) is True)



        if config.get('use_supratex') is True:



            mesh_settings.update({key:config[key] for key in ('use_supratex','supratex_size','supratex_max_faces','supratex_seed','supratex_finish','supratex_orientation') if key in config})



        service=self._chat(kind)



        source_attachment=None



        section='three' if action in {'text-to-3d','image-to-3d'} else action



        queue_key=section



        with service.lock:



            if service.state['running'] or getattr(service,'creative_job',None):



                return 'Wait for this chat task to finish.'



            installed=lambda category:self.installed_models(category)



            if action in {'image','text-to-3d'}:



                choices=self.chat_generation_choices(action)



                available_images=[row['id'] for row in choices['image']]



                if image_model and image_model not in available_images:return 'Choose an installed image model.'



                image_model=image_model or next(iter(available_images),None)



                if not image_model:return 'Install an Image Studio model in Manage Models first.'



                if action=='text-to-3d':



                    supported=[row['id'] for row in choices['mesh']]



                    if mesh_model and mesh_model not in supported:



                        return 'This model takes a reference image. Ask Chat to generate an image first, then choose the model.'



                    mesh_model=mesh_model or next(iter(supported),None)



                if action=='text-to-3d' and not mesh_model:return 'Install Pixal3D, TRELLIS.2 or a compatible Hunyuan3D model in Manage Models for text-to-3D.'



                model=mesh_model or image_model



                if action=='image' and image_model.startswith('template-'):



                    start=lambda:self.template_image(image_model.removeprefix('template-'),prompt,{'preset':preset},builtin_only=kind=='phone')



                elif action=='image' and image_model.startswith('catalog:'):



                    queue_key=image_model



                    start=lambda:self.generate_section_model(image_model[8:],prompt,'image',{'preset':preset},approved=True)



                else:



                    start=lambda:self.create_3d(prompt,image_only=action=='image',model_id=image_model,



                                                mesh_model=mesh_model or 'pixal',approved_image_adapter=image_model.startswith('catalog:'),settings=mesh_settings if action=='text-to-3d' else {'preset':preset},builtin_only=kind=='phone')



            elif action=='image-to-3d':



                item=confirmed_image or service.attachments.get(image_id)



                available={row['id']:row for row in self.chat_mesh_choices()}



                if mesh_model and mesh_model not in available:return 'Choose an installed image-to-3D model.'



                model=mesh_model or next((key for key in ('pixal','trellis','pixal-gguf','trellis-gguf','hy3d21','hy3d20') if key in available),next(iter(available),None))



                if not model:return 'Install a single-view Image to 3D model in Manage Models first.'



                if model!='flat-cutout' and any(mesh_settings.get(key) for key in ('use_hi3d','use_ultratex','use_supratex')):



                    from mesh_texturing import require_setup



                    require_setup(APP_DIR,mesh_settings)



                if artifact_url is not None:



                    from urllib.parse import unquote



                    from dashboard_outputs import asset_path



                    if not any((m.get('artifact') or {}).get('url')==artifact_url and m['artifact'].get('kind')=='Image' for m in service.messages):



                        raise ValueError('Choose an image generated in this conversation.')



                    from asset_handoff import _owned_file



                    local_image=_owned_file(APP_DIR.resolve(),unquote(artifact_url))



                    if local_image.stat().st_nlink!=1:



                        raise ValueError('Choose a regular generated image from this chat.')



                    source=asset_path(APP_DIR,local_image.relative_to(APP_DIR.resolve()).as_posix(),'Image')



                    name=source.stem



                else:



                    if not item or item['kind']!='image':return 'Attach a reference image first.'



                    if confirmed_image is None:source_attachment=item



                    source=APP_DIR/'generated/inputs'/('chat-'+uuid.uuid4().hex+'.jpg')



                    source.parent.mkdir(parents=True,exist_ok=True)



                    source.write_bytes(b64decode(item['content']))



                    name=Path(item['name']).stem



                if model.startswith('template-'):



                    start=lambda:self._templates().start(model[9:],prompt,mesh_settings,None,None,'three',reference_path=source,builtin_only=kind=='phone')



                else:

                    if model.startswith('catalog:'):queue_key=model

                    start=lambda:self._image_to_3d(model,settings=mesh_settings,source_override=(source,prompt or name))



            else:



                available={row['id']:row for row in self.chat_generation_choices(action)['media']}



                model=media_model or (next((ident for ident,row in available.items() if action=='voice' and 'tts' in row.get('voice_tasks',[])),None) if not voice_reference else None) or next(iter(available),None)



                if model not in available:return f'Choose or install a compatible {action} model in Manage Models.'



                if not isinstance(voice_instruction,str) or len(voice_instruction)>1000:



                    raise ValueError('Keep delivery notes under 1,000 characters.')



                if voice_instruction.strip() and not available[model].get('supports_delivery'):



                    return 'Choose an installed voice model that supports delivery notes.'



                voice_clip=None



                transcript=getattr(self,'transcription_state',{}).get('text','')



                if action=='voice' and voice_reference is not None:



                    reference=self._chat_voice_reference(service,voice_reference)



                    if reference['running'] or not reference['text']:



                        return 'Finish transcribing a reference voice first.'



                    voice_clip=reference['reference']



                    transcript=reference['text']



                if model.startswith('catalog:'):



                    queue_key=model



                    if action=='voice':
                        tasks=available[model].get('voice_tasks',[])
                        task='clone' if voice_clip and 'clone' in tasks else 'design' if voice_instruction.strip() and 'design' in tasks else 'tts' if 'tts' in tasks else 'clone' if 'clone' in tasks else 'design'
                        if task=='clone' and not voice_clip:return 'Choose an authorized reference recording first.'
                        if task=='design' and not voice_instruction.strip():return 'Describe the voice you want to design.'
                        voice_settings={'task':task}
                        if voice_instruction.strip():voice_settings['direction']=voice_instruction.strip()
                        if task=='clone' and transcript:voice_settings['reference_transcript']=transcript
                        start=lambda:self._catalog().generate(model[8:],prompt,preset,reference=voice_clip if task=='clone' else None,settings=voice_settings)
                    else:
                        start=(lambda:self._catalog().generate(model[8:],prompt,preset,reference=voice_clip)) if voice_clip else (
                            lambda:self.catalog_generate(model[8:],prompt,preset,approved=True))



                elif model.startswith('template-'):



                    reference_path=None



                    if action=='video':



                        item=confirmed_image or service.attachments.get(image_id)



                        if item and item.get('kind')=='image':



                            reference_path=APP_DIR/'generated/inputs'/('chat-video-'+uuid.uuid4().hex+'.jpg')



                            reference_path.parent.mkdir(parents=True,exist_ok=True)



                            reference_path.write_bytes(b64decode(item['content']))



                            if confirmed_image is None:source_attachment=item



                    start=lambda:self._templates().start(model[9:],prompt,{'preset':preset},None,None,section,reference_path=reference_path,builtin_only=kind=='phone')



                elif action=='music':



                    from quality_presets import pick



                    duration=config.get('music_duration',10)



                    if not isinstance(duration,(int,float)) or not 10<=duration<=180:duration=10



                    start=lambda:self.create_music(prompt,duration=duration,settings={'inference_steps':pick(preset,6,8,16)})



                else:



                    voice_options={}



                    cfg=config.get('breeze_cfg')



                    if model=='voice_breeze' and isinstance(cfg,(int,float)) and .1<=cfg<=10:



                        voice_options['settings']={'breeze_cfg':cfg}



                    if voice_clip:voice_options['reference']=voice_clip



                    if voice_instruction.strip():voice_options['instruction']=voice_instruction.strip()



                    start=lambda:self.create_voice(prompt,model,transcript,**voice_options)



            with gpu_tasks.condition:



                prior={row['id'] for row in gpu_tasks.records}



                message=start()



                record=next((row for row in reversed(gpu_tasks.records)



                             if row['id'] not in prior and row['key']==queue_key),None)



            if not record:return message



            ident=service.active or service.new_conversation()



            title=' '.join(prompt.split())[:64] or 'Image to 3D'



            request={'role':'user','content':response or prompt or 'Turn this image into a 3D model.'}



            if source_attachment:



                from chat_attachments import metadata



                request.update(attachment_data=[source_attachment],media=[metadata(source_attachment)])



            service.history.append(ident,request,title if not service.messages else None)



            if source_attachment:service.attachments.pop(image_id,None)



            service.active=ident



            service.messages.append(request)



            service.state['messages']=list(service.messages)



            service.creative_job=record



            service.state['creative']={'running':True,'message':message,'section':section}







        def artifact(path):



            media_kind=KINDS.get(path.suffix.lower())



            if not media_kind:raise ValueError('The engine returned a file without a chat preview format.')



            display_name=available[model]['name'] if action=='image-to-3d' else model



            return {'name':path.name,'kind':media_kind,'model':display_name,



                    'url':quote(path.relative_to(APP_DIR.resolve()).as_posix())}







        if preparation_only is True:
            self._watch_chat_creative(service,ident,record,section,artifact,completion_note=
                'Coarse mesh ready. The requested refinement and texturing have not run. In desktop Model Editing, choose this GLB and its matching generated front PNG; verify alignment before Direct3D refinement and review the Paint terms before texturing, as requested.')
        else:
            self._watch_chat_creative(service,ident,record,section,artifact)



        return 'Added to Tasks.'







    def _watch_chat_creative(self,service,ident,record,section,artifact,cleanup=None,completion_note=None):



        def observe():



            from task_timing import snapshot



            try:



                while record['status'] in {'queued','running'} or record['state'].get('running'):



                    state=snapshot(record['state'])



                    service.state['creative']={key:state.get(key) for key in (



                        'message','overall_percent','stage_percent','queued','started_at','generation_stage','generation_detail','engine_waiting',



                        'total_eta','stage_eta','eta_overdue','live_preview','progress_connection')}



                    service.state['creative'].update(running=True,section=section)



                    time.sleep(.4)



                state=record['state']



                path=Path(state['result']).resolve() if state.get('result') else None



                bucket=(APP_DIR/'generated').resolve()



                if record['status']=='finished' and path and path.is_file() and path.is_relative_to(bucket):



                    if completion_note:
                        service.record_artifact(ident,artifact(path),content=completion_note)
                    else:service.record_artifact(ident,artifact(path))



                service.state['creative']={'running':False,'message':state.get('message','Finished')}



            except (OSError,ValueError) as error:



                service.state['creative']={'running':False,'message':str(error)}



            finally:



                with service.lock:service.creative_job=None



                if cleanup:cleanup()



        threading.Thread(target=observe,daemon=True).start()



    def chat_creative_cancel(self,kind='chat'):



        service=self._chat(kind)
        if kind=='phone':
            from phone_image_intent import cancel_owned_phone_record
            with service.lock:
                return cancel_owned_phone_record(gpu_tasks,getattr(service,'creative_job',None))
        record=getattr(service,'creative_job',None)
        return self.cancel_task(record['id']) if record else 'No creative task is running.'



    def chat_speak_reply(self,text):



        from chat_voice_audio import reply_audio



        return reply_audio(text)



    def chat_dictate(self, data, conversational=False):



        import base64



        import tempfile



        from adapters import runtime_python



        if not isinstance(data,str) or len(data)>8_000_000:



            raise ValueError('Record a shorter message.')



        catalog=self._catalog()



        entry=catalog.get('faster-whisper-turbo')



        fast_python=runtime_python(root,'faster-whisper')



        have_turbo=fast_python.is_file() and catalog.installed(entry)



        marker=root/'Transcription/whisper-tiny.en/verified.json'



        python=voice_python()



        have_tiny=marker.is_file() and (marker.parent/'model.safetensors').is_file() and Path(python).is_file()



        ffmpeg=self._editor().ffmpeg() if have_tiny and (conversational is True or not have_turbo) else None



        use_turbo=have_turbo and not (conversational is True and ffmpeg)



        if not use_turbo:



            if not have_tiny:



                raise ValueError('Install Faster-Whisper in Manage Models or set up Whisper Tiny English in Voice Studio.')



            if not ffmpeg:raise ValueError('Install the Video Editor tools in Setup for Whisper Tiny microphone input.')



        event=threading.Event()



        with tempfile.TemporaryDirectory(prefix='studio-dictation-') as folder:



            source=Path(folder)/'recording.webm'



            audio=Path(folder)/'speech.wav'



            output=Path(folder)/'transcript.txt'



            payload=base64.b64decode(data,validate=True)



            if payload[:4]!=b'\x1a\x45\xdf\xa3':raise ValueError('The microphone recording is not valid WebM audio.')



            source.write_bytes(payload)



            if use_turbo:



                command=[fast_python,APP_DIR/'media_worker.py',catalog.model_path(entry),source,output]



                if conversational is True:command.append('conversation')



            else:



                converted=run_job([ffmpeg,'-nostdin','-loglevel','error','-protocol_whitelist','file','-f','matroska',



                                   '-i',source,'-map','0:a:0','-t','60','-ac','1','-ar','16000',audio],event,timeout=35)



                if converted.returncode:raise ValueError('The microphone recording could not be decoded.')



                command=[python,APP_DIR/'transcribe_worker.py',root,audio,output]



            env={**os.environ,'HF_HUB_OFFLINE':'1','TRANSFORMERS_OFFLINE':'1','OMP_NUM_THREADS':'2','MKL_NUM_THREADS':'2'}



            try:



                result=run_job(command,event,timeout=180,env=env)



            except TimeoutError as error:



                raise ValueError('Local dictation timed out. Try a short recording or set up Faster-Whisper in Manage Models.') from error



            if result.returncode or not output.is_file():



                raise ValueError('Local transcription failed. Check the microphone and Whisper setup.')



            return output.read_text(encoding='utf-8').strip()



    def _handle_chat_drop(self,window,event):



        kind=window.evaluate_js("document.querySelector('#page')?.dataset.kind")



        if kind not in {'chat','code'}:return



        files=(event.get('dataTransfer') or {}).get('files',[])



        paths=[row['pywebviewFullPath'] for row in files if row.get('pywebviewFullPath')]



        if not paths:return



        results=self._chat_files(kind,paths)



        service=self._chat(kind)



        with service.lock:service.drop_updates.append(results)



    def chat_select(self,ident,kind='chat'):return self._select_chat_record(ident,kind)



    def chat_delete(self,ident,kind='chat'):
        if kind=='chat' and getattr(getattr(self,'phone_service',None),'active',None)==ident:raise ValueError('Switch to a different chat on the phone before deleting this shared conversation.')
        return self._base_chat(kind).delete(ident) if kind=='chat' else self._chat(kind).delete(ident)



    def chat_organize(self,ident,title=None,pinned=None,kind='chat'):return self._base_chat(kind).organize(ident,title,pinned) if kind=='chat' else self._chat(kind).organize(ident,title,pinned)



    def chat_change_message(self,ident,index,content=None,kind='chat'):return self._chat(kind).change_message(ident,index,content)



    def chat_saved_memories(self):return self._chat().history.saved_memories()



    def chat_forget(self,ident):return self._chat().forget(ident)



    def chat_memory(self):return self._chat().history.memory()



    def chat_save_memory(self,value):



        self._chat().history.save_memory(value)



        return 'Chat memory saved.'



    def code_attach(self):



        from coding_files import SOURCE_TYPES



        extensions=';'.join('*'+ext for ext in sorted(SOURCE_TYPES))



        selected=webview.windows[0].create_file_dialog(



            webview.FileDialog.OPEN,allow_multiple=False,file_types=('Source files ('+extensions+')',))



        if not selected:return None



        return self._chat('code').files.attach(selected[0])



    def code_review(self,ident,replacement):return self._chat('code').files.review(ident,replacement)



    def code_apply(self,ticket):return self._chat('code').files.apply(ticket)



    def _project_fix(self):



        if not hasattr(self,'project_fix'):



            from project_fix import ProjectFix



            self.project_fix=ProjectFix(gpu_tasks,start_services)



        return self.project_fix



    def project_fix_choose(self):



        selected=webview.windows[0].create_file_dialog(webview.FileDialog.FOLDER)



        if not selected:return None



        return self._project_fix().choose(selected[0] if isinstance(selected,(tuple,list)) else selected)



    def project_fix_choose_studio(self):



        candidates=[APP_DIR, *Path.home().joinpath('Documents','Codex').glob('*/dow/work/studio')]



        sources=[path for path in candidates if (path/'studio.py').is_file() and (path/'studio_shell.js').is_file()



                 and (path.parent/'CreativeStudio.iss').is_file()]



        if len(sources)==1:return self._project_fix().choose(sources[0])



        return self.project_fix_choose()



    def project_fix_git(self, mode):



        from chat_workspace import Project



        current=self._project_fix()



        with current.lock:



            if not current.root:



                raise ValueError('Choose the local repository root before reviewing.')



            root=current.root



        return Project(root).git(mode)



    def project_fix_status(self):return self._project_fix().snapshot()



    def project_fix_apply(self, ticket, approved=False):



        return self._project_fix().apply_review(ticket,approved)



    def project_fix_discard(self, ticket):



        return self._project_fix().discard_review(ticket)



    def project_fix_start(self,prompt):return self._project_fix().start(prompt)



    def project_fix_cancel(self):return self._project_fix().cancel()



    def project_fix_undo(self, ticket=None, approved=False):return self._project_fix().undo(ticket,approved)



    def _post(self):



        if not hasattr(self,'post_service'):



            from postprocess_service import PostProcessing



            self.post_service=PostProcessing(APP_DIR,gpu_tasks)



        return self.post_service



    def post_schema(self):return self._post().configuration()



    def post_status(self):



        from task_timing import snapshot



        return snapshot(self._post().state)



    def post_settings(self,settings):return self._post().save_settings(settings)



    def post_choose_model(self):



        selected=webview.windows[0].create_file_dialog(webview.FileDialog.OPEN,allow_multiple=False,



            file_types=('3D meshes (*.glb;*.gltf;*.obj;*.stl;*.ply;*.fbx;*.3mf)',))



        if not selected:return None



        path=Path(selected[0])



        if not path.is_file():raise ValueError('Choose an existing model.')



        self.post_input={'result':str(path)}



        return path.name



    def post_start(self,section,settings,approved=False,use_selected=False):



        owner=getattr(self,'post_input',{}) if use_selected else self._model_owner(section)



        if owner is None:raise ValueError('Choose a 3D workspace')



        return self._post().start(owner,settings,approved)



    def post_cancel(self):return self._post().cancel()



    def post_apply(self):



        service=self._post();message=service.apply()



        if hasattr(self,'model_edit_service') and service.owner is self.model_edit_service.state:



            self.model_edit_service.adopt(service.state['result'],(service.state.get('report') or {}).get('dimensions_mm'))



        if hasattr(self,'rig_service') and service.owner is self._rig().state:self._rig().source=Path(service.state['result'])



        save_sections();return message



    def printer_save(self,profile):return self._post().printers.put(profile)



    def printer_import(self):



        selected=webview.windows[0].create_file_dialog(webview.FileDialog.OPEN,allow_multiple=False,file_types=('Printer JSON (*.json)',))



        return self._post().printers.import_file(selected[0]) if selected else []



    def printer_export(self,ident):



        import json



        profile=self._post().printers.get(ident)



        if profile is None:return 'Choose a printer profile to export.'



        destination=webview.windows[0].create_file_dialog(webview.FileDialog.SAVE,directory=str(downloads()),save_filename=profile['model']+'.json')



        if not destination:return 'Export canceled.'



        if isinstance(destination,(tuple,list)):destination=destination[0]



        Path(destination).write_text(json.dumps(profile,indent=2),encoding='utf-8');return 'Printer profile exported.'



    def post_save(self,report=False):



        import zipfile



        state=self._post().state



        if state.get('running') or not state.get('result'):return 'Finish processing first.'



        files=[Path(state['folder'])/'printability-report.txt'] if report else [Path(p) for p in state.get('exports') or [state['result']]]



        if any(not p.is_file() for p in files):return 'The requested export was not generated. Enable it and process again.'



        if len(files)>1:



            source=Path(state['folder'])/'print-parts.zip'



            with zipfile.ZipFile(source,'w',zipfile.ZIP_DEFLATED) as archive:



                for p in files:archive.write(p,p.name)



        else:source=files[0]



        destination=webview.windows[0].create_file_dialog(webview.FileDialog.SAVE,directory=str(downloads()),save_filename=source.name)



        if not destination:return 'Save canceled.'



        if isinstance(destination,(tuple,list)):destination=destination[0]



        if Path(destination).resolve()!=source.resolve():shutil.copy2(source,destination)



        return 'Saved to '+str(destination)



    def ui_error(self,message):



        folder=APP_DIR/'logs';folder.mkdir(exist_ok=True)



        with (folder/'interface-errors.log').open('a',encoding='utf-8') as log:log.write(time.strftime('%Y-%m-%d %H:%M:%S')+' '+str(message)[:5000]+'\n')



    def hardware_state(self):return hardware.snapshot()


    def free_vram(self):
        from vram_release import ACTIVE,blocked_result
        if any(row.get('status') in ACTIVE for row in self.tasks()):
            return blocked_result('A task is running or queued. Wait for it to finish before freeing VRAM.')
        return gpu_tasks.release_idle_memory()



    def model_storage_location(self):



        from model_storage import state as storage_state



        return {'default':str(root/'Models'),**storage_state(APP_DIR)}



    def choose_model_storage(self,use_default=False):



        from model_storage import choose



        if use_default:



            folder=root/'Models'



            folder.mkdir(exist_ok=True)



        else:



            selected=webview.windows[0].create_file_dialog(webview.FileDialog.FOLDER)



            if not selected:return ''



            folder=Path(selected[0] if isinstance(selected,(list,tuple)) else selected)



        return choose(APP_DIR,folder)



    def external_model_sources(self):
        from external_model_sources import rows
        return rows(APP_DIR)

    def external_model_source_add(self,kind):
        from external_model_sources import add
        selected=webview.windows[0].create_file_dialog(webview.FileDialog.FOLDER)
        if not selected:return None
        return add(APP_DIR,selected[0] if isinstance(selected,(list,tuple)) else selected,kind)

    def external_model_source_remove(self,ident,approved=False):
        if approved is not True:raise PermissionError('Confirm disconnecting the source. Existing files are kept.')
        from external_model_sources import remove
        remove(APP_DIR,ident)
        return self.external_model_sources()

    def external_model_source_scan(self):
        from external_model_sources import scan_catalog
        return scan_catalog(APP_DIR)

    def dashboard_resources(self):



        from hardware import ram_usage



        drive=shutil.disk_usage(APP_DIR)



        readings=hardware.snapshot()



        from app_settings import load



        from gpu_distribution import ordered_cards



        cards=ordered_cards(readings,load(APP_DIR))



        order=[row['uuid'] for row in cards if row.get('uuid')]



        readings['gpus']=sorted(readings.get('gpus',[]),key=lambda row:order.index(row['uuid']) if row.get('uuid') in order else len(order))



        import shared_weights



        return {'model_link_revision':shared_weights.revision,'hardware':readings,'ram':ram_usage(),'cpu_percent':hardware.cpu_load.sample(),



                'storage':{'free':drive.free,'total':drive.total}}



    def dashboard_outputs(self,kind=None):



        from dashboard_outputs import recent



        if kind not in (None,'Image','Audio','Video','3D model','Gaussian splat'):raise ValueError('Unknown output type.')



        return recent(APP_DIR,section_states,kind,limit=None)



    def workflow_choices(self):



        from workflow_editor import choices



        return [{key:value for key,value in row.items() if key!='file'} for row in choices(APP_DIR,self._templates().entries)]



    def workflow_open(self,ident=None):



        from workflow_editor import open_workflow



        return open_workflow(APP_DIR,self._templates().entries,ident,lambda:ready_engine(8188,'three'),self._pixel().ready)



    def image_output_recipe(self,asset):



        from dashboard_outputs import asset_path



        from generation_records import read



        return read(asset_path(APP_DIR,asset,'Image'))



    def workflow_save(self,ident,visual,prompt):



        from workflow_editor import save_workflow



        return save_workflow(APP_DIR,self._templates().entries,ident,visual,prompt)







    def open_generated_models_folder(self):



        folder = APP_DIR / 'generated'



        folder.mkdir(exist_ok=True)



        os.startfile(folder)



        return 'Opened the generated outputs folder.'



    def image_open_folder(self,asset):



        from dashboard_outputs import asset_path



        target=asset_path(APP_DIR,asset,'Image')



        os.startfile(target.parent)



        return 'Opened the output folder.'



    def image_generation_log(self):



        image=section_states['image']



        return '\n'.join(str(value) for value in (image.get('message'),image.get('generation_detail')) if value)



    def _character_library(self):



        from character_library import Characters



        from hashlib import sha256



        # Keep private data outside the desktop webview's app/static root.



        scope = sha256(str(APP_DIR.resolve()).casefold().encode('utf-8')).hexdigest()[:20]



        private = Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local')



        private = private / 'CreativeStudio' / 'CharacterLibrary' / scope



        private.mkdir(parents=True, exist_ok=True)



        return Characters(private)







    def character_projects(self):



        from chat_history import ChatHistory



        return [{key: row[key] for key in ('id','name')} for row in ChatHistory(APP_DIR).projects()]







    def character_list(self):



        return self._character_library().list()







    def character_open(self, ident):



        return self._character_library().get(ident)







    def character_reference_image(self, ident, version, asset_id, preview=True):



        return self._character_library().reference_image(ident,version,asset_id,preview is True)







    def character_reference_to_mesh(self, ident, version, asset_id, view):



        from base64 import b64decode



        if view not in ('front','left','back','right'):



            raise ValueError('Choose an explicit front, left, back, or right view.')



        image=self._character_library().reference_image(ident,version,asset_id,False)



        return self._accept_mesh_image(b64decode(image['url'].split(',',1)[1],validate=True),image['name'],view,'single')







    def character_pick(self, role):



        from character_library import FORMATS, picked, public_asset



        if not isinstance(role,str) or role not in FORMATS:



            raise ValueError('Unknown character asset role.')



        patterns = ';'.join('*'+ext for ext in sorted(FORMATS[role]))



        selected = webview.windows[0].create_file_dialog(



            webview.FileDialog.OPEN, file_types=(f'Character {role} ({patterns})',))



        if not selected:



            return None



        asset = picked(selected[0] if isinstance(selected,(list,tuple)) else selected, role)



        with _character_selection_lock:



            while len(_character_selections) >= 128:



                _character_selections.pop(next(iter(_character_selections)))



            _character_selections[asset['id']] = asset



        return public_asset(asset)







    def character_save(self, data):



        with _character_selection_lock:



            pending = dict(_character_selections)



        result = self._character_library().save(data, pending, {row['id'] for row in self.character_projects()})



        with _character_selection_lock:



            for asset in result['assets']:



                _character_selections.pop(asset['id'], None)



        return result















    def _project_assets(self):



        from project_assets import ProjectAssets



        from hashlib import sha256



        scope=sha256(str(APP_DIR.resolve()).casefold().encode('utf-8')).hexdigest()[:20]



        private=Path(os.environ.get('LOCALAPPDATA') or Path.home()/'AppData/Local')/'CreativeStudio'/'ProjectAssets'/scope



        private.mkdir(parents=True,exist_ok=True)



        return ProjectAssets(APP_DIR,private)







    def project_asset_projects(self):



        return self.character_projects()







    def project_assets_read(self,project,revision=None):



        return self._project_assets().read(project,{p['id'] for p in self.project_asset_projects()},revision)







    def project_assets_change(self,project,revision,action,asset):



        return self._project_assets().change(project,{p['id'] for p in self.project_asset_projects()},revision,action,asset)







    def export_direct3d11_workflow(self):



        """Save only the reviewed shipped native Comfy API graph, never run it."""



        from pathlib import Path



        from hashlib import sha256 as digest



        data=(APP_DIR/"assets/workflows/direct3d11-native-512-int8-api.json").read_bytes()



        if digest(data.replace(bytes((13,10)),bytes((10,)))).hexdigest() != "db3c87ec17acf2ca1b4eec9985b709ab3e63ba24b51bfc4dfcafc49f5d86d7f9":



            raise ValueError("Direct3D 1.1 workflow integrity check failed.")



        choice=webview.windows[0].create_file_dialog(webview.FileDialog.SAVE,directory=str(downloads()),



            save_filename="direct3d11-native-512-int8-api.json",file_types=("ComfyUI API workflow (*.json)",))



        if not choice:return False



        path=Path(choice[0] if isinstance(choice,(list,tuple)) else choice)



        if path.suffix.lower()!=".json":raise ValueError("Choose a .json filename.")



        try:



            with path.open("xb") as stream:stream.write(data)



        except FileExistsError as error:



            raise ValueError("Choose a new filename. Existing files are not replaced.") from error



        return True







    def project_assets_export(self,project,revision=None):



        data=self._project_assets().metadata(project,{p['id'] for p in self.project_asset_projects()},revision)



        choice=webview.windows[0].create_file_dialog(webview.FileDialog.SAVE,save_filename='project-asset-metadata.json',



            file_types=('JSON metadata (*.json)',))



        if not choice:return False



        path=Path(choice[0] if isinstance(choice,(list,tuple)) else choice)



        if path.suffix.lower()!='.json':raise ValueError('Choose a .json filename.')



        # Deliberately never replace an existing project or metadata file.



        try:



            with path.open('x',encoding='utf-8') as stream:



                json.dump(data,stream,ensure_ascii=False,indent=2)



        except FileExistsError as error:



            raise ValueError('Choose a new filename. Existing files are not replaced.') from error



        return True















    def asset_handoff_describe(self, asset):



        from asset_handoff import describe



        return describe(APP_DIR, asset).record()







    def asset_handoff_send(self, reference, workspace, action):



        from asset_handoff import describe, resolve_for_target



        if not isinstance(reference, dict) or reference.get('schema') != 1:



            raise ValueError('Choose the asset again from Recent outputs.')



        current = describe(APP_DIR, reference.get('asset'))



        if reference.get('modified_ns') != str(current.modified_ns) or reference.get('size_bytes') != current.size_bytes:



            raise ValueError('This asset changed. Choose its current version first.')



        path = resolve_for_target(APP_DIR, current, workspace, action)



        relative = current.asset



        if (workspace, action) == ('three', 'use-front-reference'):



            state = self.dashboard_send_image(relative)



        elif (workspace, action) == ('model-edit', 'open-editable-model'):



            state = self.model_edit_open(None, relative, False)



        elif (workspace, action) in (('rigging', 'prepare-geometry'), ('view', 'prepare-viewer')):



            state = self.dashboard_open_rig(relative)



        elif (workspace, action) == ('editor', 'open-single-clip'):



            state = self._editor().choose(path)



        else:



            raise ValueError('This asset is not compatible with the requested workspace action.')



        return {'workspace': workspace, 'state': state}







    def dashboard_open_rig(self,asset):



        from dashboard_outputs import asset_path



        return self._rig().prepare(asset_path(APP_DIR,asset))



    def _pick_mesh_reference(self, mesh):



        from mesh_output import saved_reference



        from image_inputs import image_filter, normalize



        reference = saved_reference(APP_DIR, mesh)



        if reference is not None:



            return reference



        selected = webview.windows[0].create_file_dialog(webview.FileDialog.OPEN,



                                                        allow_multiple=False, file_types=(image_filter(),))



        if not selected:



            return None



        source = Path(selected[0] if isinstance(selected, (tuple, list)) else selected)



        if source.stat().st_size > 100_000_000:



            raise ValueError('Choose a reference image smaller than 100 MB.')



        reference, _ = normalize(source.read_bytes(), APP_DIR/'generated/inputs', source.name)



        return reference



    def dashboard_refine_model(self, asset, texture=True, hi3d=True,options=None):



        from dashboard_outputs import asset_path, invalidate



        from mesh_output import read_generator, record



        from mesh_texturing import apply, require_setup, saved_model_settings, extra_stages



        mesh = asset_path(APP_DIR, asset)



        if mesh.suffix.lower() != '.glb':



            raise ValueError('Choose a triangle mesh in GLB format.')



        texture = texture is True



        settings = saved_model_settings(APP_DIR, texture)



        options=options or {}



        profiles={



            'detail':{'hi3d_settings':{'resolution':512,'steps':30,'remove_debris':0},'ultratex_views':6,'ultratex_resolution':2048,'ultratex_steps':25},



            'maximum':{'hi3d_settings':{'resolution':1024,'steps':40,'remove_debris':0},'ultratex_views':10,'ultratex_resolution':2048,'ultratex_steps':35},



        }



        if options.get('profile') in profiles:settings.update(profiles[options['profile']])



        elif options.get('profile','saved')!='saved':raise ValueError('Choose a supported refinement profile.')



        settings['reuse_completed']=options.get('reuse_completed',True) is True



        settings['use_hi3d'] = hi3d is True



        settings['use_supratex']=options.get('use_supratex') is True
        settings['use_paint']=options.get('use_paint') is True
        settings['paint_terms']=options.get('paint_terms') is True



        if texture or settings['use_supratex'] or settings['use_paint']:



            for key in ('texture_front','texture_matte','ultratex_view_resolution','supratex_size','supratex_max_faces','supratex_seed','supratex_finish','supratex_orientation','supratex_input_pitch'):



                if key in options:settings[key]=options[key]



        if not extra_stages(settings):



            raise ValueError('Choose Hi3D, UltraTex, SUPRA-Tex, or Paint 2.1.')



        require_setup(APP_DIR, settings)



        reference = (self._generated_asset(options['_reference'])



                     if options.get('_reference') else self._pick_mesh_reference(mesh))



        if reference is not None and options.get('_reference'):



            from dashboard_outputs import output_kind



            if output_kind(reference)!='Image':



                raise ValueError('Choose a reference image.')



        if reference is None:



            return 'Canceled.'



        event = threading.Event()



        key = 'refine-output:' + hashlib.sha256(os.path.normcase(str(mesh)).encode()).hexdigest()[:16]



        label = ('Hi3D then ' if hi3d else '')+'SUPRA-Tex' if settings['use_supratex'] else 'UltraTex only' if not settings['use_hi3d'] else 'Hi3D then UltraTex' if texture else 'Hi3D refinement'



        if settings['use_paint']:label='Hunyuan3D Paint 2.1'
        state = {'pipeline_units': extra_stages(settings),



                 'profile_key': 'refine-output:'+settings.get('ultratex_backend','hi3d-only')}







        def task():



            try:



                result = apply(APP_DIR, mesh, reference, settings, state, event)



                record(result, read_generator(mesh), app=APP_DIR, reference=reference)



                state.update(result=str(result), preview_model=str(result),



                             message=label+' finished. The new model is in Recent outputs.')



                if options.get('_editor') and self._model_edit().state.get('result')==str(mesh):self._model_edit().adopt(result)



            finally:



                invalidate(APP_DIR)







        with gpu_tasks.condition:



            if any(row['key'] == key and row['status'] in {'queued','running'} for row in gpu_tasks.records):



                return 'This model is already in Tasks.'



            gpu_tasks.submit(key, label+' · '+mesh.stem, task, state, event)



            if options.get('_editor'):



                self.model_edit_refining=state;self.model_edit_refine_event=event;self.model_edit_refine_key=key



        return 'Added to Tasks.'



    def direct3d_install_plan(self):



        from direct3d_workflow import installation_plan



        return installation_plan(APP_DIR)







    def direct3d_install(self,approved=False,include_clay=False):



        if approved is not True:



            raise PermissionError('Approve the Direct3D installer and its model downloads first.')



        from direct3d_workflow import install



        if any(row['section']=='direct3d-install' and row['status'] in {'queued','running'} for row in gpu_tasks.snapshot()):



            return 'Direct3D setup is already in Tasks.'







        def stop_idle():



            from job_control import stop_process



            with service_start_lock:



                process=service_processes.get(8188)



                if process is None or process.poll() is not None:



                    raise ValueError('Close the separately launched ComfyUI before installing Direct3D V3.')



                response=requests.get('http://127.0.0.1:8188/queue',timeout=3)



                response.raise_for_status()



                jobs=response.json()



                if jobs.get('queue_running') or jobs.get('queue_pending'):



                    raise ValueError('Wait for the active ComfyUI jobs before installing Direct3D V3.')



                stop_process(process)



                process.wait(timeout=15)







        job={'message':'Queued Direct3D setup'}



        event=threading.Event()



        gpu_tasks.submit('direct3d-install','Install Direct3D V3',lambda:install(APP_DIR,job,event,stop_idle,include_clay is True),job,event)



        return 'Added to Tasks.'







    def template_generated_image(self,ident,key,asset):
        from dashboard_outputs import generated_image_source
        from image_inputs import normalize
        field=next((f for f in self._templates().fields(ident) if f['id']==key),None)
        if not field or field['kind']!='image':raise ValueError('Choose an image input.')
        source=generated_image_source(APP_DIR,asset)
        path,_=normalize(source.read_bytes(),APP_DIR/'generated/inputs',source.name,preview_max=256)
        result=self._templates().upload(ident,key,path);result['name']=source.name;return result

    def pixel_generated_image(self,view,asset,layout='auto'):
        from dashboard_outputs import generated_image_source
        from image_inputs import normalize
        source=generated_image_source(APP_DIR,asset)
        path,_=normalize(source.read_bytes(),APP_DIR/'generated/inputs',source.name,preview_max=256)
        return self._pixel_accept(view,path,source.name,layout)

    def generated_image_thumbnail(self,asset):
        from dashboard_outputs import generated_image_source
        from multiview_inputs import preview
        source=generated_image_source(APP_DIR,asset)
        from PIL import Image
        with Image.open(source) as image:
            if image.width*image.height>64_000_000 or max(image.size)>16384:raise ValueError('This image exceeds the preview dimensions.')
        return preview(source,256)['url']

    def generated_image_file(self,asset):



        from dashboard_outputs import asset_path



        import base64



        from dashboard_outputs import generated_image_source
        p=generated_image_source(APP_DIR,asset)



        if p.stat().st_size>100_000_000:raise ValueError('Choose an image smaller than 100 MB.')



        return dict(name=p.name,bytes=base64.b64encode(p.read_bytes()).decode('ascii'))







    def dust_mesh_preview_review(self, program, approximate=False):



        from dust_mesh_preview import review



        return review(self, program, approximate)







    def dust_mesh_preview_save(self, token, approved=False, approve_omissions=False):



        from dust_mesh_preview import save



        return save(self, APP_DIR, token, approved, approve_omissions)







    def dashboard_send_image(self,asset):



        from dashboard_outputs import asset_path



        path=asset_path(APP_DIR,asset,'Image')



        if path.stat().st_size>100_000_000:raise ValueError('Choose an image smaller than 100 MB.')



        result=self._accept_mesh_image(path.read_bytes(),path.name,'front','single',preview_max=512)



        self.mesh_views={'front':self.mesh_image}



        return result



    def live_backends(self):



        return _live_backend_status.snapshot()



    def rescan_hardware(self):hardware.start();return 'Scanning hardware…'



    def _catalog(self):



        if not hasattr(self,'catalog'):



            from catalog_service import Catalog



            self.catalog=Catalog(APP_DIR,root,groups,gpu_tasks,hardware)



        return self.catalog



    def catalog_models(self, include_refiners=False):



        rows = self._catalog().list()



        if include_refiners is True:



            from hi3d_refinement import library_entry



            from workflow_packs import library_rows



            rows = [library_entry(self.hi3d_status()), *library_rows(APP_DIR), *rows]



        return rows



    def open_comfy_workflow_pack(self, ident):



        from workflow_packs import import_workflows



        import_workflows(APP_DIR, ident)



        start_services(8188)



        import webbrowser



        webbrowser.open('http://127.0.0.1:8188/')



        return 'Workflows added to your existing ComfyUI. Open them from the Workflows sidebar.'







    def catalog_open_location(self, ident, ollama=False):



        if ident == 'hi3d-1.0' and not ollama:



            from hi3d_refinement import TRANSFORMER, paths



            base, _, _ = paths(APP_DIR)



            file = base / 'models/diffusion_models' / TRANSFORMER



            if not file.is_file():



                raise ValueError('Install Hi3D 1.0 before opening its location.')



        elif ollama:



            base=ollama_store()



            for file in (base/'manifests').glob('*/*/*/*'):



                registry,namespace,name,tag=file.relative_to(base/'manifests').parts



                prefix='' if registry=='registry.ollama.ai' else registry+'/'



                if namespace!='library' or prefix:prefix+=namespace+'/'



                if prefix+name+':'+tag==ident and file.is_file() and not file.is_symlink():



                    import json,re



                    layers=json.loads(file.read_text(encoding='utf-8')).get('layers',[])



                    for layer in layers:



                        digest=layer.get('digest','')



                        if layer.get('mediaType')=='application/vnd.ollama.image.model' and re.fullmatch(r'sha256:[a-f0-9]{64}',digest):



                            blob=base/'blobs'/digest.replace(':','-')



                            if blob.is_file():file=blob



                            break



                    break



            else:raise ValueError('This model is not in Creative Studio’s local Ollama store.')



        else:



            catalog=self._catalog()



            entry=next((row for row in catalog.entries if row['id']==ident),None)



            if entry is None or not catalog.installed(entry):



                raise ValueError('Install the model before opening its location.')



            if entry.get('pixel_id'):



                from pixel_catalog import files



                candidates=[Path(item['destination']) for item in files(entry,root)]



                file=next((path for path in candidates if path.is_file()),None)



            elif entry.get('template'):



                base=root/'ComfyUI_windows_portable/ComfyUI/models'



                file=next((path for item in entry['template_files']



                           if (path:=base/item['directory']/item['destination_name']).is_file()),None)



            else:file=catalog.model_path(entry)



            if file is None or not file.exists():raise ValueError('The model location could not be found.')



        if file.is_dir():os.startfile(file)



        else:subprocess.Popen(['explorer.exe','/select,',str(file)])



        return 'Opened model location.'



    def _recommended(self):



        from recommended_models import Recommendations



        with recommendation_lock:



            if not hasattr(self,'recommendation_service'):



                self.recommendation_service=Recommendations(self._catalog(),gpu_tasks,self)



            return self.recommendation_service







    def _recommended_ollama_choices(self):



        from chat_workspace import OLLAMA



        from ollama_library import catalog_snapshot, runtime_requirement, runtime_version







        available=ollama_executable().is_file()



        installed=set(self.ollama_catalog_installed()) if available else set()



        version=runtime_version(OLLAMA) if available else None



        seen=set()



        choices=[]
        from chat_model_registry import ASSISTANT_TAG,ASSISTANT_NAME,ASSISTANT_BYTES
        if ASSISTANT_TAG in installed:
            choices.append({'id':'qwen3-4b','name':ASSISTANT_NAME+' (Qwen3 4B)','installed':True,
                            'bytes':ASSISTANT_BYTES,'installable':False,'fit':'Available on the local Ollama backend'})



        for row in catalog_snapshot(APP_DIR,hardware.snapshot()):



            tag=row['tag']



            if tag in seen:



                continue



            seen.add(tag)



            verified=row.get('state')=='Verified'



            compatible=verified and row.get('compatible',False)



            reason=runtime_requirement(row,version) if tag not in installed else ''



            fit=reason or (row.get('fit') if compatible or verified else row['state'])



            compatible=compatible and not reason



            if compatible and not available:



                fit='Set up Ollama first'



            choices.append({'id':'ollama:'+row['key'],'name':tag+' (Ollama)','installed':tag in installed,



                            'bytes':row.get('bytes') or 0,'fit':fit,'installable':compatible and available})



        for tag in sorted(installed-seen):



            choices.append({'id':'ollama:'+tag,'name':tag+' (Ollama)','installed':True,



                            'bytes':0,'fit':'Installed','installable':False})



        return choices







    def _recommended_ollama_plan(self,key):



        row=self.chat_model_install_plan(key)



        storage=ollama_store()



        return {'id':'ollama:'+uuid.uuid4().hex,'model_id':'ollama:'+key,'model_name':row['tag']+' (Ollama)',



                'license':row.get('license') or 'Publisher license applies','files':[],



                'download_bytes':0 if row.get('already_downloaded') else row['bytes'],



                'disk_free_bytes':shutil.disk_usage(storage if storage.is_dir() else storage.parent).free,



                'runtime':{'engine':'Ollama','tag':row['tag']},



                'notice':'Downloads the reviewed model into the existing Ollama model store.',



                'ollama':row}







    def _install_recommended_ollama(self,row,on_progress,event):



        if row.get('already_downloaded'):



            return



        result=self._ollama_catalog_queue([row],'install',task_panel_visible=False)



        if result!='Added to Tasks.':



            raise RuntimeError(result)



        job=self.ollama_catalog_job



        canceled=False



        while job.get('running'):



            on_progress(job)



            if canceled:



                time.sleep(.35)



            elif event.wait(.35):



                canceled=True



                self.ollama_catalog_cancel()



        if canceled:



            raise Cancelled()



        if not job.get('result'):



            raise RuntimeError(job['message'])



    def recommended_models(self):return list(self._recommended().choices())



    def recommended_plan(self,selection):return self._recommended().plan(selection)



    def mesh_install_plan(self, models, addons):



        from runtime_setup import component_plan, select_components







        if not isinstance(models,list) or len(models)>2 or any(not isinstance(ident,str) for ident in models):



            raise ValueError('Choose a 3D model and a texture model.')



        if not isinstance(addons,list) or any(kind not in ('hi3d','wangp') for kind in addons):



            raise ValueError('Choose valid 3D setup options.')



        catalog=self._catalog()



        for ident in models:



            if catalog.get(ident)['category']!='3D':



                raise ValueError('Choose a model from the 3D catalog.')



        components=[]



        if addons:



            components=select_components(component_plan(root,APP_DIR)['components'],addons)



            for part in components:



                if part['skip_reason']:



                    raise ValueError(part['skip_reason'])



            components=[part for part in components if not part['installed']]



        if not models and not components:



            raise ValueError('The selected models and add-ons are already installed.')



        return self._recommended().plan_items(models,components)







    def recommended_start(self,token,approved=False):return self._recommended().start(token,approved)



    def _model_diagnostics(self):



        if not hasattr(self,'model_diagnostics_service'):



            from model_diagnostics import ModelDiagnostics



            self.model_diagnostics_service=ModelDiagnostics(APP_DIR,self._catalog(),gpu_tasks,hardware)



        return self.model_diagnostics_service



    def model_diagnostics_status(self):return self._model_diagnostics().snapshot()



    def model_diagnostics_backends(self):return self._model_diagnostics().backend_checks()



    def model_diagnostics_start(self,mode='all',ident='',approved=False):



        if approved is not True:raise PermissionError('Approve local inference tests before starting.')



        return self._model_diagnostics().start(mode,ident,getattr(self,'reference',None))



    def model_diagnostics_cancel(self):return self._model_diagnostics().cancel()



    def ollama_catalog_verify(self,refresh=True):



        from ollama_library import catalog_snapshot, discover, estimate_fit



        device=hardware.snapshot()



        existing=getattr(self,'ollama_catalog_rows',{})



        cached=[estimate_fit(row,device) if row.get('state')=='Verified' else row for row in existing.values()]



        rows=discover(device) if refresh else cached or catalog_snapshot(APP_DIR,device)



        self.ollama_catalog_rows={row['key']:row for row in rows}



        return list(self.ollama_catalog_rows.values())



    def app_release_update(self,force=False):
        from app_release_updates import check
        return check(APP_DIR,force is True)

    def app_release_open(self,tag):
        from app_release_updates import open_release
        return open_release(APP_DIR,tag)

    def _app_update_job(self):
        if not hasattr(self,'_app_update_service'):
            from app_update_install import UpdateJob,launch_after_exit
            def busy():return any(row.get('status') in ('running','queued','paused') for row in gpu_tasks.snapshot()) or bool(state.get('running')) or getattr(self,'component_setup',{}).get('status')=='running'
            self._app_update_service=UpdateJob(APP_DIR,busy,lambda path,row:launch_after_exit(APP_DIR,path,row,getattr(self,'_app_update_quit',None)))
        return self._app_update_service

    def app_release_install(self,tag,approved=False):
        return self._app_update_job().start(tag,approved)

    def app_release_install_status(self):
        return self._app_update_job().snapshot()

    def app_release_install_cancel(self):
        return self._app_update_job().cancel()


    def model_updates(self,detailed=False):

        from ollama_library import candidates,verify,MUSE_REPO

        import re,json

        store=ollama_store()/'manifests'

        device=hardware.snapshot()

        result=[]

        local=[]

        unknown=[]

        seen=set()

        def record(key,tag,revision=None,installed=True):

            return dict(key=key,tag=tag,revision=revision,installed=installed)

        for row in candidates():

            tag=row['tag']

            if tag in seen:continue

            seen.add(tag)

            key=row['key']

            family,variant=tag.split(':',1)

            if family=='hf.co/'+MUSE_REPO:

                path=store/'hf.co'/MUSE_REPO/variant

            else:

                path=store/'registry.ollama.ai'/(family if '/' in family else 'library/'+family)/variant

            try:

                info=path.stat()

                if not path.is_file() or info.st_size>1024**2:

                    unknown.append(record(key,tag))

                    continue

                current='sha256:'+hashlib.sha256(path.read_bytes()).hexdigest()

            except FileNotFoundError:

                local.append(record(key,tag,installed=False))

                continue

            except OSError:

                unknown.append(record(key,tag))

                continue

            local.append(record(key,tag,current))

            try:

                latest=verify(row,device)

                revision=latest.get('revision','')

                if latest.get('state')!='Verified' or not isinstance(revision,str) or not re.fullmatch('sha256:[0-9a-f]{64}',revision):

                    unknown.append(record(key,tag))

                    continue

                if latest.get('compatible') and current!=revision:

                    result.append(dict(key=key,tag=tag,bytes=latest['bytes'],revision=revision))

            except (OSError,ValueError,TypeError,KeyError,requests.RequestException):

                unknown.append(record(key,tag))



        # Review exact pinned publisher revisions. A missing publisher response

        # must not be mistaken for an installed, up-to-date revision.

        from concurrent.futures import ThreadPoolExecutor

        catalog=self._catalog()

        entries=[e for e in catalog.entries if e.get('repo')]

        def check(entry):

            key,tag=entry['name'],entry['repo']

            evidence=record(key,tag)

            try:

                if not catalog.installed(entry):

                    return record(key,tag,installed=False),None,None

                metadata=catalog.model_path(entry)/'installation.json'

                if not metadata.is_file():return evidence,evidence,None

                plan=json.loads(metadata.read_text(encoding='utf8'))

                files=plan.get('files',[])

                pinned={f.get('revision') for f in files if f.get('repo')==tag and f.get('revision')}

                if len(pinned)!=1:return evidence,evidence,None

                pin=next(iter(pinned))

                if not isinstance(pin,str) or not re.fullmatch(r'[0-9a-f]{40}',pin):return evidence,evidence,None

                evidence=record(key,tag,pin)

                response=requests.get('https://huggingface.co/api/models/'+tag,timeout=(4,8))

                response.raise_for_status()

                latest=response.json().get('sha','')

                if not isinstance(latest,str) or not re.fullmatch(r'[0-9a-f]{40}',latest):return evidence,evidence,None

                if latest==pin:return evidence,None,None

                return evidence,None,dict(key=key,tag=tag,revision=latest,bytes=None,review_only=True)

            except (OSError,ValueError,TypeError,KeyError,AttributeError,requests.RequestException):

                return evidence,evidence,None

        with ThreadPoolExecutor(max_workers=6) as pool:

            for evidence,unresolved,update in pool.map(check,entries):

                local.append(evidence)

                if unresolved:unknown.append(unresolved)

                if update:result.append(update)

        if detailed is True:return dict(updates=result,local=local,unknown=unknown)

        return result





    def model_update_start(self,key,revision,approved=False):



        from ollama_library import candidates



        if approved is not True:raise PermissionError('Approve this model update first.')



        chosen=next((r for r in candidates() if r['key']==key),None)



        if chosen is None:raise ValueError('Unknown model.')



        if not hasattr(self,'ollama_catalog_rows'):self.ollama_catalog_rows={}



        self.ollama_catalog_rows[key]=chosen



        plan=self.ollama_catalog_plan(key)



        if plan['revision']!=revision:raise ValueError('The release changed. Check for updates again.')



        if getattr(self,'ollama_catalog_job',{}).get('running'):



            raise ValueError('Wait for the current model download before updating another model.')



        return self._ollama_catalog_queue([plan],'install')







    def ollama_catalog_plan(self,key):



        from chat_workspace import OLLAMA



        from ollama_library import QWEN4_TAG, runtime_requirement, runtime_version, verify



        row=getattr(self,'ollama_catalog_rows',{}).get(key)



        if not row:raise ValueError('Verify the model catalog first.')



        refreshed=verify(row,hardware.snapshot())



        if refreshed.get('state')!='Verified' or not refreshed.get('compatible'):



            raise ValueError('This model does not have a verified downloadable tag that fits the current hardware estimate.')



        reason=runtime_requirement(refreshed,runtime_version(OLLAMA)) if refreshed.get('requires') else ''



        if reason:



            if key!=QWEN4_TAG:



                raise ValueError(reason)



            from ollama_upgrade import VERSION, ARCHIVE_BYTES



            refreshed={**refreshed,'runtime_update':{'version':VERSION,'bytes':ARCHIVE_BYTES}}



        self.ollama_catalog_rows[key]=refreshed



        return refreshed



    def ollama_catalog_start(self,key,action,approved=False):



        if approved is not True or action not in {'install','test'}:raise PermissionError('Approve this specific model download first.')



        row=getattr(self,'ollama_catalog_rows',{}).get(key)



        if not row or row.get('state')!='Verified' or not row.get('compatible'):raise ValueError('Verify this model and its hardware estimate first.')



        return self._ollama_catalog_queue([row],action)



    def chat_model_options(self):



        from chat_model_registry import installed_inventory, selector_rows



        from chat_workspace import OLLAMA



        from ollama_library import backend_stamp, runtime_version



        try:



            inventory=installed_inventory()



            reachable=True



        except (requests.RequestException,ValueError):



            inventory={}



            reachable=False



            if ollama_executable().is_file():start_services(11435)



        installed={name:row.get('digest') for name,row in inventory.items()}



        tested=self._model_diagnostics().snapshot()['results'] if installed else {}



        from chat_effort import verified_controls
        version=runtime_version(OLLAMA) if reachable else None
        controls=verified_controls(installed,version) if reachable and installed else {}
        return selector_rows(APP_DIR,hardware.snapshot(),installed,reachable,tested,



                             {name:row.get('size') for name,row in inventory.items()},backend_stamp(ollama_executable()),



                             version,controls)



    def chat_model_install_plan(self,key):
        from ollama_library import catalog_snapshot, verify, runtime_requirement, QWEN4_TAG
        rows={row['key']:row for row in catalog_snapshot(APP_DIR,hardware.snapshot())}
        if key not in rows:raise ValueError('Choose a model from the verified Chat catalog.')
        if not hasattr(self,'ollama_catalog_rows'):self.ollama_catalog_rows={}
        self.ollama_catalog_rows[key]=rows[key]
        if not hasattr(self,'chat_backend_setup_plans'):self.chat_backend_setup_plans={}
        self.chat_backend_setup_plans.pop(key,None)
        if not ollama_executable().is_file():
            from runtime_setup import ollama_chat_setup_plan
            backend=ollama_chat_setup_plan();plan=verify(rows[key],hardware.snapshot())
            if plan.get('state')!='Verified' or not plan.get('compatible'):raise ValueError('The selected model does not have a verified compatible download.')
            if runtime_requirement(plan,backend['version']):raise ValueError('The current verified Ollama runtime does not support that model yet.')
            store=ollama_store();parent=store
            while not parent.exists() and parent.parent!=parent:parent=parent.parent
            if shutil.disk_usage(parent).free<plan['bytes']+2*backend['bytes']+1_000_000_000:raise ValueError('More free disk space is required for this model and its runtime.')
            self.ollama_catalog_rows[key]=plan;self.chat_backend_setup_plans[key]=(plan['revision'],backend)
            return dict(plan,backend_setup={'version':backend['version'],'bytes':backend['bytes']},already_downloaded=False)
        from chat_model_registry import installed_tags
        try:tags=installed_tags()
        except (requests.RequestException,ValueError,OSError):
            start_services(11435)
            tags=None
            for _ in range(20):
                try:tags=installed_tags();break
                except (requests.RequestException,ValueError,OSError):time.sleep(.5)
            if tags is None:raise ValueError('Ollama is still starting. Try Install again shortly.')
        plan=self.ollama_catalog_plan(key)
        if plan['tag'] in tags:return dict(plan,already_downloaded=True)
        storage=ollama_store();parent=storage
        while not parent.exists() and parent.parent!=parent:parent=parent.parent
        if shutil.disk_usage(parent).free<plan['bytes']+1_000_000_000:raise ValueError('This model needs more free disk space on the Ollama drive.')
        return plan



    def chat_model_install(self,key,revision,approved=False,setup_approved=False):
        if approved is not True:raise PermissionError('Approve the specific model download first.')
        row=getattr(self,'ollama_catalog_rows',{}).get(key)
        if not row or row.get('revision')!=revision or row.get('state')!='Verified' or not row.get('compatible'):raise ValueError('Verify the model and review its download size first.')
        backend=None
        if not ollama_executable().is_file():
            reviewed=getattr(self,'chat_backend_setup_plans',{}).get(key)
            if setup_approved is not True or not reviewed or reviewed[0]!=revision:raise PermissionError('Review and approve the Ollama runtime setup first.')
            backend=reviewed[1]
        return self._ollama_catalog_queue([row],'chat-install',backend_setup=backend)



    def ollama_catalog_batch_plan(self):



        from ollama_library import backend_stamp, hardware_key



        current=hardware_key(hardware.snapshot())



        backend=backend_stamp(ollama_executable())



        outcomes=self._model_diagnostics().snapshot()['results']



        rows=[]



        digests=set()



        for row in getattr(self,'ollama_catalog_rows',{}).values():



            if row.get('state')!='Verified' or not row.get('compatible'):continue



            if row['revision'] in digests:continue



            previous=outcomes.get('ollama:'+row['tag'],{})



            if previous.get('revision')==row['revision'] and previous.get('backend_stamp')==backend and hardware_key(previous.get('hardware',{}))==current and previous.get('status')=='Passed':



                continue



            digests.add(row['revision'])



            rows.append(row)



        token=uuid.uuid4().hex



        self.ollama_catalog_batch=(token,rows)



        return {'token':token,'count':len(rows),'bytes':sum(row['bytes'] for row in rows),



                'largest':max((row['bytes'] for row in rows),default=0)}



    def ollama_catalog_batch_start(self,token,approved=False):



        plan=getattr(self,'ollama_catalog_batch',None)



        if approved is not True or not plan or token!=plan[0]:raise PermissionError('Review and approve the temporary test range.')



        if not plan[1]:return 'No new compatible Ollama tags need temporary testing.'



        self.ollama_catalog_batch=None



        return self._ollama_catalog_queue(plan[1],'test')



    def _upgrade_ollama_for_qwen4(self,state,event):



        from chat_workspace import OLLAMA



        from ollama_library import runtime_version



        from ollama_upgrade import VERSION, install



        from job_control import stop_process



        from runtime_setup import Setup







        state.update(message='Preparing the Ollama update for Qwen4…',stage='Runtime setup')



        install(Setup(APP_DIR,state,event,approved=True))



        state.update(message='Switching to Ollama '+VERSION+'…',runtime_download_name=None)



        with gpu_tasks.condition:



            if any(row['status'] in {'queued','running'} and row['resource'] in {'gpu','local-llm'}



                   for row in gpu_tasks.records):



                raise RuntimeError('Finish active generation, then retry Qwen4 installation.')



            with service_start_lock:



                process=service_processes.get(11435)



                if process is not None and process.poll() is None:



                    stop_process(process)



                    process.wait(timeout=15)



                elif runtime_version(OLLAMA):



                    raise RuntimeError('Another Ollama process is using Creative Studio’s port. Close it and retry.')







    def _ollama_catalog_queue(self,rows,action,*,task_panel_visible=True,backend_setup=None):



        from ollama_library import backend_stamp, pull_with_resume_repair, test_temporary, verify



        if getattr(self,'ollama_catalog_job',{}).get('running'):return 'An Ollama catalog task is already running.'



        self.ollama_catalog_event=event=threading.Event()



        is_download=action in {'install','chat-install'}



        self.ollama_catalog_job=state={'running':True,'message':'Queued','tag':rows[0]['tag'],'completed':0,'total':len(rows),'recovered_bytes':0,'model_download':is_download,'task_panel_visible':task_panel_visible}



        diagnostics=self._model_diagnostics() if action=='test' else None



        def progress(update):



            from task_timing import update_transfer



            total,done=update.get('total',0),update.get('completed',0)



            if is_download:

                if update.get('repaired_digests'):
                    for digest in update['repaired_digests']:layers.pop(digest,None)
                    state.update(message=update['status'],eta=None,transfer_bytes_per_second=None)
                    return

                if total and update.get('digest'):



                    layers[update['digest']]=done



                    downloaded=sum(layers.values())



                    expected=rows[0]['bytes']



                    update_transfer(state,downloaded,expected)



                    state.update(message='Downloading model…',overall_percent=min(99,int(downloaded*100/expected)))



                elif str(update['status']).startswith(('verifying','writing','success','removing')):



                    state.update(message='Finishing download…',eta=None)



                return



            state['message']=state['tag']+' · '+str(update['status'])+(f' · {done/1e9:.2f}/{total/1e9:.2f} GB for this file' if total and done else '')



        layers={}



        def task():



            from chat_workspace import OLLAMA



            for checked,row in enumerate(rows,1):



                if event.is_set():raise Cancelled()



                state.update(tag=row['tag'],message='Preparing download…' if is_download else f'{checked}/{len(rows)} · Verifying {row["tag"]}…')



                current=verify(row,hardware.snapshot())



                available=current.get('revision')==row.get('revision') and current.get('compatible')



                if action=='test':



                    label='ollama:'+row['tag']



                    try:



                        result=test_temporary(ollama_executable(),row,event,progress) if available else {



                            'status':'Skipped','detail':'Registry metadata or hardware changed after review.'}



                    except Cancelled:raise



                    except Exception as error:



                        result={'status':'Failed','detail':str(error)[:1200]}



                    diagnostics.write(label,{**result,'id':label,'name':row['tag'],'category':'LLMs','backend':'Ollama',



                                             'tested_at':time.time(),'revision':row['revision'],'hardware':hardware.snapshot(),



                                             'backend_stamp':backend_stamp(ollama_executable())})



                    state.update(result=result,message='Temporary test '+result['status'].lower()+'.',



                                 recovered_bytes=state['recovered_bytes']+result.get('temporary_bytes',0))



                else:



                    if not available:raise ValueError('Registry metadata or hardware changed. Review the download again.')



                    if not ollama_executable().is_file():
                        if action!='chat-install' or not backend_setup:raise ValueError('Install the Ollama backend first.')
                        from runtime_setup import Setup
                        state.update(message='Installing the reviewed Ollama runtime…',overall_percent=None)
                        Setup(APP_DIR,state,event,approved=True).llm(backend_setup)
                        if not ollama_executable().is_file():raise RuntimeError('Ollama setup did not produce a usable executable.')



                    from ollama_library import QWEN4_TAG, runtime_requirement, runtime_version



                    if row['tag']==QWEN4_TAG and runtime_requirement(current,runtime_version(OLLAMA)):



                        self._upgrade_ollama_for_qwen4(state,event)



                    start_services(11435)



                    for _ in range(90):



                        if event.wait(.5):raise Cancelled()



                        try:



                            if requests.get(OLLAMA+'version',timeout=1).ok:break



                        except requests.RequestException:pass



                    else:raise RuntimeError('The Ollama backend did not start.')



                    reason=runtime_requirement(current,runtime_version(OLLAMA)) if current.get('requires') else ''



                    if reason:raise RuntimeError(reason)



                    downloaded=False



                    if action=='chat-install':



                        from chat_model_registry import installed_tags



                        downloaded=row['tag'] in installed_tags()



                    if not downloaded:



                        store=ollama_store()



                        if shutil.disk_usage(store if store.is_dir() else store.parent).free<row['bytes']+1_000_000_000:



                            raise ValueError('Insufficient disk space for the selected model.')



                        from external_model_sources import seed_ollama
                        seed_ollama(APP_DIR,store,row['tag'],event,progress,limit=row['bytes'],verified_layers=current.get('verified_layers'))
                        pull_with_resume_repair(OLLAMA,row['tag'],event,progress,store)



                    if action=='chat-install':



                        state['selected_tag']=row['tag']



                    state.update(message='Download complete. The model is ready to select in Chat.',result=True)



                state.update(completed=checked,overall_percent=round(checked*100/len(rows)))



            if len(rows)>1:state['message']='Temporary suite finished. Open diagnostics to review outcomes.'



        title=rows[0]['tag'] if is_download else rows[0]['tag']+' · '+action if len(rows)==1 else 'Temporary Ollama catalog tests'



        gpu_tasks.submit('ollama-catalog',title,task,state,event,resource='download' if is_download else 'gpu')



        return 'Added to Tasks.'



    def ollama_catalog_status(self):



        from task_timing import snapshot



        return snapshot(getattr(self,'ollama_catalog_job',{'running':False,'message':'Ready'}))



    def ollama_catalog_installed(self):



        return sorted(self.chat_ollama_models(), key=str.casefold)







    def chat_ollama_models(self):



        from chat_model_registry import installed_inventory



        try:



            return list(installed_inventory())



        except (requests.RequestException, ValueError):



            return []



    def ollama_catalog_cancel(self):



        if getattr(self,'ollama_catalog_job',{}).get('running'):



            self.ollama_catalog_event.set();gpu_tasks.cancel_queued('ollama-catalog')



        return 'Cancel requested.'



    def chat_model_reference_save(self,ident,approved=False):



        return self._catalog().save_reference(ident,approved)







    def chat_model_references(self):



        return self._catalog().model_references()







    def catalog_plan(self,ident):return self._catalog().plan(ident)



    def catalog_install(self,plan_id,approved=False):return self._catalog().install(plan_id,approved is True)



    def settings_model_inventory(self, start_ollama=True):



        from chat_model_registry import installed_inventory



        from settings_model_removal import backend_path, dependent_models, model_runtime_paths, supratex_files



        models=[]



        for model in self.catalog_models(True):



            if not model['installed']:



                continue



            row={'id':model['id'],'name':model['name'],'kind':'model','detail':model['backend'],



                 'repair':model.get('install_enabled',False),'removable':True}



            row['runtime_paths']=[str(path) for path in model_runtime_paths(root,{**model,**row},voice_python())]



            models.append(row)



        from supratex_windows import runtime as supra_runtime



        supra=supra_runtime(APP_DIR)



        if supra and any(file.suffix=='.safetensors' for file in supratex_files(root,supra[0])):



            models.append({'id':'supratex','name':'SUPRA-Tex','kind':'model','detail':'WanGP',



                           'runtime_paths':[str(path) for path in supra],'repair':False,'removable':True})



        chat_ready=True



        try:



            chat=installed_inventory()



        except (requests.RequestException,ValueError):



            chat_ready=False



            chat={}



            if start_ollama:



                start_services(11435)



        models.extend({'id':tag,'name':tag,'kind':'ollama','detail':'Ollama',



                       'runtime_paths':[str(root/'Ollama')],'repair':True,'removable':True} for tag in chat)



        backend_repairs={'Ollama':'llm','ComfyUI':'comfy','ComfyUI Python':'comfy','comfy':'comfy',



                         'pixel-comfy':'pixel','PixelBackends':'pixel','voice':'breeze',



                         'Legacy voice runtime':'voice','ACE-Step-1.5-main':'music','UniRig':'rigging',



                         'Blender':'manual','breeze-tts-main':'breeze','postprocessing':'postprocessing',



                         'video-editor':'editor','wangp':'wangp','trellis-v1':'trellis-v1'}



        inventory=self.backend_inventory()



        result=list(models)



        for current in inventory['rows']:



            if current['kind']=='App adapter':



                continue



            location=current['path']



            dependent=dependent_models(location,models)



            can_remove=backend_path(root,location) is not None



            reason=''



            if not can_remove:



                reason='Outside Creative Studio’s removable backend folders or a shared base tool.'



            elif Path(location)==root/'Ollama' and not chat_ready:



                reason='Waiting for Creative Studio’s Ollama model inventory.'



            result.append({'id':location,'name':current['name'],'kind':'backend','detail':current['ownership'],



                           'repair':backend_repairs.get(current['name']),'removable':not reason,'block_reason':reason,



                           'dependent_keys':[[row['kind'],row['id']] for row in dependent],



                           'dependencies':[row['name'] for row in dependent],



                           'needs_warning':current['ownership']!='Managed by Creative Studio' or bool(dependent)})



        return {'rows':result,'scanning':inventory['scanning']}







    def _settings_removal_selection(self, selection, *, start_ollama):



        if not isinstance(selection,list) or len(selection)>1000:



            raise ValueError('Select models or backends from the installed list.')



        available={(row['kind'],row['id']):row for row in self.settings_model_inventory(start_ollama)['rows']}



        selected=dict.fromkeys((row['kind'],row['id']) for row in selection



                               if isinstance(row,dict) and isinstance(row.get('kind'),str) and isinstance(row.get('id'),str))



        entries={}



        warnings=[]



        kept=[]



        for key in selected:



            row=available.get(key)



            if not row or not row['removable']:



                kept.append(row['name'] if row else key[1])



                continue



            entries[key]=row



            if row['kind']=='backend':



                dependencies=[available[tuple(dep)] for dep in row['dependent_keys']]



                entries.update({(dep['kind'],dep['id']):dep for dep in dependencies})



                warnings.append({'name':row['name'],'path':row['id'],'models':row['dependencies'],



                                 'shared':row['needs_warning'] and row['detail']!='Managed by Creative Studio'})



        backends=[row for row in entries.values() if row['kind']=='backend']



        return list(entries.values()), warnings, kept, bool(available) and all(key in selected for key in available), backends







    def settings_uninstall_plan(self, selection):



        from settings_model_removal import removal_signature



        entries,warnings,kept,everything,_=self._settings_removal_selection(selection,start_ollama=True)



        token=uuid.uuid4().hex



        self.settings_pending_uninstall=(token,selection,removal_signature(entries),time.monotonic())



        return {'token':token,'names':[row['name'] for row in entries],



                'all':everything,'kept':kept,'backends':warnings}







    def _settings_runtime_processes(self, backends):



        paths={Path(row['id']) for row in backends}



        pixel=getattr(self,'pixel_service',None)



        ready=[]



        code=root/'ComfyUI_windows_portable/ComfyUI'



        embedded=root/'ComfyUI_windows_portable/python_embeded'



        comfy_python=embedded if (embedded/'python.exe').is_file() else root/'Runtimes/comfy'



        voice=voice_python()



        voice_env=voice.parent.parent if voice.parent.name=='Scripts' else voice.parent



        for port, used in ((11435,{root/'Ollama'}),(8188,{code,comfy_python}),



                           (7864,{root/'Qwen3TTS',voice_env,root/'Chatterbox/runtime2'}),



                           (7865,{root/'ACE-Step-1.5-main'})):



            process=service_processes.get(port)



            if process is not None and process.poll() is None and used & paths:



                ready.append((port,process))



        if pixel is not None and pixel.process is not None and pixel.process.poll() is None:



            if paths & {code,root/'PixelBackends',root/'Runtimes/pixel-comfy'}:



                ready.append((8190,pixel.process))



        return ready







    def _settings_remove_hi3d_weights(self):



        from hi3d_refinement import ASSETS, HIGH_ASSETS, paths



        from model_storage import managed_roots



        base,_,runtime=paths(APP_DIR)



        for _,_,_,relative in (*ASSETS,*HIGH_ASSETS):



            file=(base/'models'/relative).resolve()



            if not any(file.is_relative_to(location) for location in managed_roots(APP_DIR)):



                raise ValueError('Hi3D weights are outside the managed model folders.')



            file.unlink(missing_ok=True)



        for marker in ('ready.json','ready-high-resolution.json'):



            (runtime/marker).unlink(missing_ok=True)







    def settings_uninstall(self, token, approved=False):



        from backend_registry import _in_use, uninstall_selected_runtime



        from chat_workspace import OLLAMA



        from job_control import stop_process



        from settings_model_removal import removal_signature



        plan=getattr(self,'settings_pending_uninstall',None)



        if approved is not True or not plan or plan[0]!=token or time.monotonic()-plan[3]>300:



            raise ValueError('Review and confirm the current selection.')



        catalog=self._catalog()



        if (any(row['status'] in {'running','queued'} for row in gpu_tasks.snapshot()) or state.get('running')



                or catalog.runtime_lock.locked() or getattr(self,'component_setup',{}).get('status')=='running'):



            raise ValueError('Wait for active tasks to finish before uninstalling.')



        entries,_,_,_,backends=self._settings_removal_selection(plan[1],start_ollama=False)



        if removal_signature(entries)!=plan[2]:



            raise ValueError('The installed items changed. Review a fresh uninstall list.')



        self.settings_pending_uninstall=None



        removed,errors=[],[]



        with service_start_lock:



            active=self._settings_runtime_processes(backends)



            import psutil



            owned_pids={process.pid for _,process in active}



            for _,process in active:



                try:



                    owned_pids.update(child.pid for child in psutil.Process(process.pid).children(recursive=True))



                except (psutil.NoSuchProcess,psutil.AccessDenied):



                    continue



            for row in backends:



                if _in_use(Path(row['id']),ignored_pids=owned_pids):



                    raise ValueError(row['name']+' is open outside this app. Close that process before uninstalling.')



            for port,process in active:



                if port!=11435:



                    stop_process(process)



                    process.wait(timeout=15)



            catalog_ids={row['id'] for row in entries if row['kind']=='model'}



            failed=set()



            for row in entries:



                ident=row['id']



                try:



                    if row['kind']=='model':



                        if ident=='hi3d-1.0':



                            self._settings_remove_hi3d_weights()



                        elif ident=='supratex':



                            from settings_model_removal import supratex_files



                            from supratex_windows import runtime as supra_runtime



                            connection=supra_runtime(APP_DIR)



                            if connection:



                                for file in supratex_files(root,connection[0]):



                                    file.unlink(missing_ok=True)



                        else:



                            fresh=catalog.uninstall_plan(ident,removing=catalog_ids)



                            catalog.uninstall(fresh['id'],True)



                    elif row['kind']=='ollama':



                        with requests.Session() as client:



                            client.trust_env=False



                            reply=client.delete(OLLAMA+'delete',json={'model':ident},timeout=20)



                            reply.raise_for_status()



                    else:



                        continue



                    removed.append(row['name'])



                except (ValueError,OSError,RuntimeError,requests.RequestException) as error:



                    failed.add((row['kind'],ident))



                    errors.append(row['name']+' — '+str(error))



            for row in backends:



                try:



                    if failed.intersection(tuple(dep) for dep in row['dependent_keys']):



                        raise ValueError('A dependent model could not be uninstalled.')



                    for port,process in active:



                        if port==11435 and Path(row['id'])==root/'Ollama':



                            stop_process(process)



                            process.wait(timeout=15)



                    uninstall_selected_runtime(APP_DIR,row['id'])



                    removed.append(row['name'])



                except (ValueError,OSError,RuntimeError,subprocess.TimeoutExpired) as error:



                    errors.append(row['name']+' — '+str(error))



        if backends:



            self.backend_inventory(True)



        return {'removed':removed,'errors':errors}







    def settings_repair_ollama(self, tag, approved=False):



        from chat_model_registry import installed_inventory



        from chat_workspace import OLLAMA



        if approved is not True or tag not in installed_inventory():



            raise PermissionError('Confirm repair of a model installed in Creative Studio’s Ollama library.')



        def repair():



            try:



                from ollama_library import pull



                pull(OLLAMA,tag,event,lambda update:job.update(message=update['status']))



                job.update(message='Model files checked and repaired.')



            finally:



                job.update(running=False,finished_at=time.time())



        event=threading.Event()



        job={'running':True,'message':'Checking model files…','started_at':time.time()}



        gpu_tasks.submit('ollama-repair-'+tag,'Repair '+tag,repair,job,event,resource='download')



        return 'Repair added to Tasks.'







    def catalog_uninstall_plan(self,ident):return self._catalog().uninstall_plan(ident)



    def catalog_uninstall(self,plan_id,approved=False):return self._catalog().uninstall(plan_id,approved)



    def catalog_review(self,ident,stars,notes=''):return self._catalog().review(ident,stars,notes)



    def catalog_benchmark(self,ident,preset='Balanced',approved=False):



        if approved is not True:raise PermissionError('Approve running the listed local model code before benchmarking.')



        catalog=self._catalog();entry=catalog.get(ident)



        row=next(e for e in catalog.list() if e['id']==ident)



        if not row['benchmark_enabled']:raise ValueError('This model needs an implemented benchmark adapter and installed files.')



        if preset not in {'Fast','Balanced','Quality'}:raise ValueError('Invalid preset')



        return catalog.benchmarks.start(entry,catalog.model_path(entry),getattr(self,'reference',None),preset)



    def catalog_import(self,category='Auto',select_file=False,approved=False):



        if approved is not True:raise PermissionError('Approve adding the selected local file as a catalog record.')



        options={'allow_multiple':False,'file_types':('Model files (*.gguf;*.safetensors;*.onnx;*.pt;*.pth;*.ckpt;*.bin)',)} if select_file is True else {}



        selected=webview.windows[0].create_file_dialog(webview.FileDialog.OPEN if select_file is True else webview.FileDialog.FOLDER,**options)



        return self._catalog().import_folder(selected[0],category) if selected else {'message':'No files selected.'}



    def catalog_generate(self,ident,prompt,preset='Balanced',approved=False,offload=False):



        if approved is not True:raise PermissionError('Approve running local model code before generation.')



        return self._catalog().generate(ident,prompt,preset,offload,getattr(self,'reference',None))



    def shape_wsl_setup(self):



        import ctypes



        result=ctypes.windll.shell32.ShellExecuteW(None,'runas','wsl.exe','--install -d Ubuntu-24.04',None,1)



        if result<=32:return 'WSL setup was canceled or could not start.'



        return 'Complete Ubuntu account setup, restart if requested, then return to 3D engines.'







    def shape_info(self):



        from shape_engine import NAMES,folder



        data={}



        for key,name in NAMES.items():



            p=folder(APP_DIR,key)



            weights=[p/'model.safetensors'] if key=='cas4' else [p/n/'model.safetensors' for n in (['ss_ema','shape_ema','tex_ema'] if key=='blip512' else ['ss_ema','shape_ema','shape_1024_ema','tex_1024_ema'])]



            data[key]=dict(name=name,mesh_verified=(p/(key+'.mesh-ok')).is_file(),weights=all(w.is_file() for w in weights),size=round(sum(w.stat().st_size for w in weights if w.is_file())/1e9,2))



        return data







    def shape_code(self,code=None):



        from shape_engine import validate



        if code is None:



            path=max((APP_DIR/'generated/models').glob('*/model.geofunc.txt'),key=lambda p:p.stat().st_mtime,default=None)



            code=path.read_text(encoding='utf8') if path else ''



        return dict(code=code,params=validate(code) if code else {})







    def _prepare_heavy_mesh(self,job,event):



        from direct3d_runtime import idle,release_pixel,commit_free



        from job_control import stop_process



        if event.is_set():raise Cancelled()



        release_pixel(getattr(self,'pixel_service',None),job)



        if commit_free()<38:



            with service_start_lock:



                proc=service_processes.get(8188)



                if proc is not None and proc.poll() is None and idle('http://127.0.0.1:8188'):



                    job.update(message='Releasing idle ComfyUI memory')



                    stop_process(proc)



                    proc.wait(timeout=15)



        if event.is_set():raise Cancelled()







    def shape_action(self,key,action,options=None,code=None):



        from shape_engine import NAMES,generate,install,linux,check,WSL,validate



        if key not in NAMES:raise ValueError('Unknown model')



        job,event=section_states['three'],cancel_events['three']



        if job.get('running'):return 'Wait for the current 3D task to finish.'



        opt=dict(options or {})



        images=[getattr(self,'mesh_image',None)]



        if action=='install':



            def task():install(APP_DIR,key,job,event)



        elif action=='sandbox':



            def task():



                job.update(message='Setting up Blender 5.0.1 and GeoFunc in Ubuntu')



                check(WSL+['python3',linux(APP_DIR/'shape_linux.py'),'setup'],event)



                flag=root/'Runtimes/CodeAnyShape/geofunc.ready'



                flag.parent.mkdir(parents=True,exist_ok=True)



                flag.touch()



                job.update(message='Blender setup complete. Use Rebuild to test the sandbox.')



        elif action in ('generate','rebuild'):



            if action=='rebuild':



                if key!='cas4' or not code:raise ValueError('Enter GeoFunc source first.')



                validate(code)



                images=[]



            else:



                code=None



                if key!='cas4' and opt.get('shape_text'):images=[]



                elif not images[0]:return 'Choose a reference image first.'



                elif opt.get('multiview') and key!='cas4':



                    views=getattr(self,'mesh_views',{})



                    images=[views[v] for v in ('front','left','back','right') if views.get(v)]



                    if len(images)<2:return 'Add another angle first.'



            def task():



                if key.startswith('blip'):self._prepare_heavy_mesh(job,event)



                generate(APP_DIR,key,images,opt,job,event,code)



        else:raise ValueError('Unknown action')



        event.clear()



        job.update(result=None,preview_model=None,url=None,kind='model',production_plan=None,retry_image=None,original_mesh_result=None,phase='converting')



        gpu_tasks.submit('three',NAMES[key]+' · '+action,task,job,event)



        return 'Added to Tasks.'







    def direct_sources(self):



        from direct_sources import choices



        deadline=time.monotonic()+8



        while hardware.state.get('scanning') and time.monotonic()<deadline:



            time.sleep(.1)



        from direct3d_workflow import installed_options



        return choices(installed_options(APP_DIR)['coarse'],self.installed_models('3D',single_view=True),



                       self._catalog().list(),self._native_mesh_runtime,self.shape_info())







    def direct_mesh_sources(self):



        return [dict(id=row['key'][7:],name=row['name']) for row in self.direct_sources()



                if row['key'].startswith('studio/') and not row['action']]







    def creative_languages(self):



        rows=self.installed_models('LLMs')



        if not any(row['id']=='llm' for row in rows) and all(file_ready(p,s) for _,_,s,p in groups['llm'][1]):



            rows.insert(0,dict(id='llm',name=groups['llm'][0],native=True))



        try:



            from chat_model_registry import installed_inventory



            tags=installed_inventory()



        except (requests.RequestException,ValueError):



            if ollama_executable().is_file():



                start_services(11435)



                for _ in range(12):



                    time.sleep(.25)



                    try:



                        tags=installed_inventory()



                        break



                    except (requests.RequestException,ValueError):pass



                else:tags={}



            else:tags={}



        for tag,row in tags.items():



            if tag.split(':')[0]=='creative-prompt' and any(m['id']=='llm' for m in rows):continue



            if 'embed' in row.get('details',{}).get('family','').lower():continue



            rows.append(dict(id='ollama:'+tag,name=tag,native=True))



        return rows







    def installed_models(self,category,multiview=False,single_view=False):

        return self._installed_models(category,multiview=multiview,single_view=single_view)



    def _installed_models(self,category,multiview=False,single_view=False,catalog_rows=None):



        rows=[]



        pixal_template=None



        for entry in (self._catalog().list() if catalog_rows is None else catalog_rows):



            if entry.get('blackwell_only'):continue



            if entry['category']!=category or not entry['installed'] or entry.get('hardware_blocked') or entry.get('hardware_ineligible'):continue



            if entry['id']==PIXAL_MULTIVIEW_TEMPLATE:



                pixal_template=entry



            legacy=entry.get('legacy_id')



            if single_view and (entry['id']==PIXAL_MULTIVIEW_TEMPLATE or legacy in {'hy3dmv','hy3dmvturbo'}):continue



            if entry.get('pixel_id') in {'pixal-gguf','trellis-gguf'}:



                rows.append({'id':entry['pixel_id'],'name':entry['name'],'native':True,'image_to_3d_only':True})



            elif legacy:rows.append({'id':legacy,'name':entry['name'],'native':True})



            elif entry['generate_enabled']:rows.append({'id':'catalog:'+entry['id'],'name':entry['name'],'native':False,'entry':entry})



        known={e['id'] for e in rows}



        if multiview:



            if category!='3D':return []



            rows=[row for row in rows if row['id'] in MULTIVIEW_MINIMUM and row['id']!='pixal']



            if pixal_template:



                rows.insert(0,{'id':'pixal','name':pixal_template['name'],'native':True})



            rows.append({'id':'trellis-v1','name':'TRELLIS v1 Multiview','native':True,



                         'setup_required':self._native_mesh_runtime('trellis-v1') is None})



            return rows



        if category=='3D' and single_view:



            from direct3d_workflow import MODEL, installed_options, runtime_ready



            rows.append({'id':MODEL,'name':'Direct3D V3','native':True,'setup_required':not runtime_ready(APP_DIR),



                         'direct3d_options':installed_options(APP_DIR)})



            rows.append({'id':'step1x-3d','name':'Step1X-3D','native':True,



                         'setup_required':self._native_mesh_runtime('step1x-3d') is None})



        if category=='Images':



            for key in ('dream8','dreamxl','sdturbo'):



                name,files=groups[key]



                if key not in known and all(file_ready(path,size) for _,_,size,path in files):rows.append({'id':key,'name':name,'native':True})



        return rows



    def generate_section_model(self,ident,prompt,section,settings=None,approved=False):



        if approved is not True:raise PermissionError('Approve this installed model-code run first.')



        if section not in {'voice','image','music'}:raise ValueError('This model does not have an adapter for this section.')



        if section_states[section]['running']:return 'This section already has a running or queued task.'



        settings=settings or {}



        reference=getattr(self,'music_reference',None) if section=='music' else getattr(self,'reference',None)
        # The selected adapter determines whether a previously chosen reference is valid.
        # Leave the stored selection intact so it can be reused when switching back.
        from adapters import adapter_for
        adapter=adapter_for(self._catalog().get(ident)).id
        if (section=='music' and adapter in {'transformers-music','diffusers-audio'}) or (section=='voice' and adapter=='transformers-tts'):
            reference=None



        return self._catalog().generate(ident,prompt,settings.get('preset','Balanced'),settings.get('offload',False),reference,section_states[section],settings=settings)



    def sound_fx_models(self):



        from sound_fx import options



        return options(self._catalog())







    def sound_fx_start(self,ident,prompt,settings,approved=False):



        from sound_fx import launch



        return launch(self._catalog(),ident,prompt,settings,approved)







    def sound_fx_status(self,ident):



        from sound_fx import MODELS



        if not isinstance(ident,str) or ident not in MODELS:raise ValueError('Choose a supported sound-effect model.')



        state=self._catalog().job_state(ident)



        if state.get('purpose')!='sound-effects':



            return {'running':False,'message':'Ready.'}



        return {key:state[key] for key in ('running','queued','message','url','metrics') if key in state}







    def sound_fx_cancel(self,ident):



        if not self.sound_fx_status(ident)['running']:



            return 'No sound-effect job is running.'



        return self._catalog().cancel(ident)



    def catalog_job(self,ident):return self._catalog().job_state(ident)



    def engine_plan(self,kind):



        from runtime_setup import PACK_ENGINES,component_plan,setup_plan



        if kind=='all':return component_plan(root,APP_DIR)



        allowed=set(PACK_ENGINES.values())|{'manual','postprocessing','editor','trellis-v1','wangp','pixel'}



        if kind not in allowed:raise ValueError('Unknown engine')



        return setup_plan(kind,root,APP_DIR)



    def mesh_formats(self):



        from mesh_service import FORMATS



        return FORMATS



    def mesh_status(self):return getattr(self,'mesh_job',{'running':False,'message':'Ready'})



    def mesh_summary(self,section):



        import struct,json



        owner=self._model_owner(section)



        source=owner.get('original_mesh_result') or owner.get('preview_model') or owner.get('result')



        if not source or Path(source).suffix.lower()!='.glb':return None



        with Path(source).open('rb') as f:



            if f.read(4)!=b'glTF':return None



            f.seek(12);length,kind=struct.unpack('<II',f.read(8));doc=json.loads(f.read(length))



        count=0



        for mesh in doc.get('meshes',[]):



            for p in mesh.get('primitives',[]):



                if p.get('mode',4)!=4:continue



                accessor=doc['accessors'][p['indices'] if 'indices' in p else p['attributes']['POSITION']];count+=accessor['count']//3



        return {'triangles':count,'name':Path(source).name}



    def mesh_operation(self,section,operation,fmt='glb',target_triangles=10000,export_options=None):



        if operation not in {'inspect','repair','export','simplify'}:raise ValueError('Unknown mesh operation')



        if operation=='repair':fmt='glb'



        if operation=='simplify':



            if not isinstance(target_triangles,(int,float)) or not 4<=target_triangles<=100_000_000:raise ValueError('Choose a triangle target of at least 4.')



            fmt='glb'



        if getattr(self,'mesh_job',{}).get('running'):return 'A mesh tool is already running or queued.'



        owner=self._model_owner(section)



        if section in {'view','rigging'} and owner.get('viewer_kind') in {'points','splat'}:



            raise ValueError('Mesh operations require a polygon mesh, not a point cloud or splat.')



        if owner.get('running'):return 'Wait for this model to finish first.'



        current=owner.get('print_source') or owner.get('preview_model') or owner.get('result')



        if not owner.get('original_mesh_result'):owner['original_mesh_result']=current



        source=owner.get('original_mesh_result') if operation=='simplify' else current



        if not source or Path(source).suffix.lower() not in {'.glb','.gltf','.obj','.stl','.fbx','.ply'}:return 'Open or create a 3D model first.'



        from mesh_service import FORMATS,process



        if fmt not in FORMATS:raise ValueError('Choose a supported format')



        destination=None



        if operation=='export':



            extension='glb' if fmt=='glb_static' else fmt



            label='GLB without rig' if fmt=='glb_static' else fmt.upper()



            destination=webview.windows[0].create_file_dialog(webview.FileDialog.SAVE,directory=str(downloads()),save_filename=(Path(export_name(owner.get('original_mesh_result') or source)).stem if extension=='glb' else Path(source).stem)+(' - no rig' if fmt=='glb_static' else '')+'.'+extension,file_types=(label+' (*.'+extension+')',))



            if not destination:return 'Export canceled.'



            if isinstance(destination,(tuple,list)):destination=destination[0]



            destination=str(Path(destination).with_suffix('.'+('glb' if fmt=='glb_static' else fmt)))



            if Path(destination).resolve()==Path(source).resolve():return 'Choose a different name to preserve your original model.'



        self.mesh_event=threading.Event();job=self.mesh_job={'section':section,'running':True,'message':'Mesh tool queued.','report':None,'started_at':0,'finished_at':0}



        def task():



            if operation=='export' and fmt=='3mf' and (Path(source).parent/'layered-print.3mf').is_file():



                result={'path':str(Path(source).parent/'layered-print.3mf'),'report':None,'format_note':'Solid color layers in millimeters. Match filament colors and review the included change-height plan.'}



            elif operation=='export' and fmt=='3mf' and (Path(source).parent/'cutout.json').is_file():



                from flat_print import export



                result=export(APP_DIR,source,export_options or {},self.mesh_event)



            elif section=='model-edit':



                result=process(APP_DIR,source,operation,fmt,self.mesh_event,target_triangles,preserve_size=True)



            else:



                result=process(APP_DIR,source,operation,fmt,self.mesh_event,target_triangles)



            if operation in {'repair','simplify'}:



                owner.update(result=result['path'],preview_model=result['path'],message=('Simplified' if operation=='simplify' else 'Repaired')+' copy ready. Original preserved.')



                if section=='model-edit':self._model_edit().adopt(result['path'])



                if section in {'view','rigging'}:



                    owner.update(url=Path(result['path']).relative_to(APP_DIR).as_posix(),name=Path(result['path']).name)



                    self._rig().source=Path(result['path'])



                save_sections()



            if destination:shutil.copy2(result['path'],destination)



            message=('Exported to '+destination+'. '+result['format_note']) if destination else 'Inspection complete.' if operation=='inspect' else ('Simplified copy ready: '+str(result['report']['after']['triangles'])+' triangles (target '+str(int(target_triangles))+'). Original preserved.') if operation=='simplify' else 'Repaired copy ready. Original preserved. Large holes may need manual modeling.'



            job.update(report=result['report'],result=destination or result['path'],message=message)



        gpu_tasks.submit('meshtools',operation.title()+' 3D mesh',task,job,self.mesh_event,resource='cpu' if operation in {'export','inspect'} else 'gpu')



        return 'Added to Tasks.'



    def retry_3d(self,section='three'):



        if section not in {'three','assistant'}:



            section=max(('three','assistant'),key=lambda key:section_states[key].get('finished_at',0))



        return self.image_to_3d(section_states[section].get('retry_model','pixal'),False,section,retry=True)



    def selected_references(self):



        return {key:Path(value).name if value else '' for key,value in [('voice',getattr(self,'reference',None)),('music',getattr(self,'music_reference',None))]}



    def install_runtime(self,kind,approved=False,components=None):



        if kind=='all':return self.install_required_components(approved,components)



        if kind=='wangp':return self.install_required_components(approved,['wangp'])



        from runtime_setup import Setup



        if approved is not True:raise PermissionError('Review and approve the engine setup plan first.')



        if kind not in {'voice','breeze','music','comfy','llm','manual','rigging','postprocessing','editor','trellis-v1','pixel'}:return 'Unknown engine.'



        if state['running'] or getattr(self,'component_setup',{}).get('status')=='running':



            return 'A download or runtime setup is already running.'



        state.update(running=True,started_at=time.time(),finished_at=0,percent=None,eta=None,engine_setup=kind,message='Preparing engine setup…');download_cancel.clear()



        def task():



            try:



                if kind=='pixel':



                    from pixel_setup import PixelSetup



                    PixelSetup(APP_DIR,state,download_cancel,approved=True).ensure()



                else:



                    Setup(APP_DIR,state,download_cancel,approved=True).ensure(kind)



                state['message']='Engine setup finished.'



                if hasattr(self,'rig_service'):self.rig_service.state['ai_ready']=(root/'UniRig/installation.json').is_file()



            except Cancelled:state['message']='Engine setup canceled.'



            except Exception as error:state['message']='Engine setup failed: '+str(error)



            finally:state.update(running=False,finished_at=time.time())



        threading.Thread(target=task,daemon=True).start();return 'Engine setup started. Progress appears in the model library.'



    def install_required_components(self,approved=False,selected=None):



        from runtime_setup import component_plan,install_components,select_components



        if approved is not True:raise PermissionError('Review and approve the required components first.')



        if selected is not None:



            from runtime_setup import COMPONENTS



            select_components([{'kind':kind} for kind,_ in COMPONENTS],selected)



        catalog=self._catalog()



        job=getattr(self,'component_setup',{})



        if job.get('status')=='running' or state['running']:



            return 'A download or runtime setup is already running.'



        job={'id':'required-components','section':'downloads','title':'Install required components',



             'status':'running','message':'Checking this computer…','started_at':time.time(),'finished_at':0}



        if not hasattr(self,'component_setup_log_lock'):



            self.component_setup_log_lock=threading.Lock()



        self.component_setup=job



        event=threading.Event()



        self.component_setup_cancel=event







        def task():



            acquired=False



            try:



                while not catalog.runtime_lock.acquire(timeout=.3):



                    job['message']='Waiting for the current runtime setup to finish…'



                    if event.is_set():raise Cancelled()



                acquired=True



                while any(r['status'] in {'running','queued'} for r in gpu_tasks.snapshot()):



                    job['message']='Waiting for active generation tasks to finish…'



                    if event.wait(.5):raise Cancelled()



                components=select_components(component_plan(root,APP_DIR)['components'],selected)



                failures,skipped=install_components(APP_DIR,job,event,components)



                if hasattr(self,'rig_service'):



                    self.rig_service.state['ai_ready']=(root/'UniRig/installation.json').is_file()



                message=('Some components need attention. Use Retry setup to try again.' if failures



                         else 'Setup finished. Choose your models in Manage Models.')



                if skipped:message+=' Some components were unavailable. See setup details.'



                details=[name+' — '+error for name,error in failures]+skipped



                job.update(status='failed' if failures else 'finished',message=message,



                           error_details='\n\n'.join(details),finished_at=time.time())



            except Cancelled:



                job.update(status='canceled',message='Setup stopped. Retry setup to continue.',finished_at=time.time())



            except Exception as error:



                job.update(status='failed',message='Setup failed. Use Retry setup to try again.',



                           error_details=str(error),finished_at=time.time())



            finally:



                if acquired:catalog.runtime_lock.release()



                import json



                log = APP_DIR/'logs'/'component-setup.json'



                try:



                    with self.component_setup_log_lock:



                        log.parent.mkdir(exist_ok=True)



                        temporary = log.with_suffix('.tmp')



                        temporary.write_text(json.dumps(job, indent=2, ensure_ascii=False), encoding='utf-8')



                        temporary.replace(log)



                except OSError:



                    pass



        threading.Thread(target=task,daemon=True).start()



        return 'Setup started. Follow its progress in Tasks.'



    def mesh_settings(self):



        import json



        workflow=json.loads((root/'ComfyUI_windows_portable/ComfyUI/user/default/workflows/Pixal3D-TRELLIS2.json').read_text(encoding='utf-8'))



        rows=[]



        for node in workflow['nodes']:



            if node['type'] not in {'KSampler','Trellis2SparseStructureStage','Trellis2ShapeStage','Trellis2TextureStage','Trellis2UpsampleStage','RemeshMesh'}:continue



            for key,value in node.get('widgets_values_named',{}).items():



                if isinstance(value,(int,float,bool)) and not key.startswith('sign_mode.'):



                    label={'KSampler':'3D sampling pass '+str(node['id']),'Trellis2SparseStructureStage':'Base shape','Trellis2ShapeStage':'3D shape','Trellis2TextureStage':'Texture','Trellis2UpsampleStage':'Fine detail','RemeshMesh':'Mesh cleanup'}[node['type']]



                    if node['type']=='Trellis2UpsampleStage' and key=='target_resolution':value=1024



                    if node['type']=='RemeshMesh' and key=='resolution':value=384



                    limits={'steps':(1,80),'cfg':(0,30),'denoise':(0,1),'seed':(0,2**64-1),'target_resolution':(1024,2048),'resolution':(32,2048),'smooth_iters':(0,20)}



                    field={'key':str(node['id'])+'.'+key,'label':label+' / '+key.replace('_',' '),'value':value}



                    if key in limits:field.update(min=limits[key][0],max=limits[key][1])



                    rows.append(field)



        return rows



    def tasks(self):



        from task_timing import snapshot,countdown



        rows=[r for r in gpu_tasks.snapshot(visible_only=True) if not r['section'].startswith('catalog-load:')]



        if hasattr(self,'component_setup'):



            job=snapshot(self.component_setup)



            job.update(stage_percent=job.get('percent'),percent=None)



            if job['status']=='running' and job.get('component'):



                job['message']=job['component']+' · '+job['message']



            rows.insert(0,job)



        if hasattr(self,'pixel_service') and self.pixel_service.install_state.get('started_at'):



            p=snapshot(self.pixel_service.install_state);rows.append({'id':'pixel-install','section':'models','title':'PixelArtistry model installation','status':'running' if p['running'] else 'canceled' if 'canceled' in p['message'].lower() else 'failed' if 'failed' in p['message'].lower() else 'finished','message':p['message'],'percent':p.get('percent'),'downloaded_bytes':p.get('downloaded_bytes'),'total_download_bytes':p.get('total_download_bytes'),'started_at':p['started_at'],'finished_at':p.get('finished_at',0),'eta':p.get('eta'),'eta_scope':'file transfer','eta_overdue':p.get('eta_overdue',False)})



        if hasattr(self,'catalog'):



            for ident,job in self.catalog.jobs.items():



                s=snapshot(job['state'])



                if s.get('job_type')=='install' and s.get('task_panel_visible',True):rows.append({'id':'catalog:'+ident,'section':'models','title':self.catalog.get(ident)['name']+' installation','status':'running' if s['running'] else 'canceled' if 'canceled' in s['message'].lower() else 'failed' if 'failed' in s['message'].lower() else 'finished','message':s['message'],'percent':s.get('overall_percent'),'stage_percent':s.get('percent'),'stage':s.get('stage','Download → dependencies → validation'),'downloaded_bytes':s.get('downloaded_bytes'),'transfer_bytes_per_second':s.get('transfer_bytes_per_second'),'total_download_bytes':s.get('total_download_bytes'),'files_completed':s.get('files_completed'),'files_total':s.get('files_total'),'eta':s.get('eta'),'eta_scope':'file transfer' if s.get('stage') in {'Download','Runtime download'} else 'current stage','runtime_steps_completed':s.get('runtime_steps_completed'),'runtime_steps_total':s.get('runtime_steps_total'),'setup_active':s.get('setup_active'),'runtime_message':s.get('runtime_message'),'error_details':s.get('error_details'),'started_at':s.get('started_at',0),'finished_at':s.get('finished_at',0)})



        if state['running'] or state.get('engine_setup')=='trellis-v1':



            rows.append({'id':'download','section':'downloads','title':'TRELLIS v1 setup' if state.get('engine_setup')=='trellis-v1' else 'Models and engine setup',



                         'status':'running' if state['running'] else 'failed' if 'failed' in state['message'].lower() else 'canceled' if 'canceled' in state['message'].lower() else 'finished',



                         'message':state['message'],'percent':state.get('percent'),'eta':snapshot(state).get('eta'),'eta_scope':'file transfer',



                         'started_at':state.get('started_at',0),'finished_at':state.get('finished_at',0)})



        from external_tasks import task_rows_for



        receipts=task_rows_for(APP_DIR,('external','mcp'))



        external=receipts['external']+receipts['mcp']



        for row in external:



            row['eta']=countdown(row.get('eta'),row.get('heartbeat'),time.time()) if row['status']=='running' else None



        rows=external+rows



        hidden=getattr(self,'hidden_task_rows',set())



        return [r for r in rows if (r['id'],r.get('finished_at',0)) not in hidden]



    def world_studio_output_url(self, ident, file):



        from world_studio import output_url



        return output_url(APP_DIR, ident, file)



    def mcp_local_inspect(self, port):



        from mcp_local_client import inspect_local



        return inspect_local(port, advertise_calls=True)



    def mcp_local_call(self, port, name, proof, arguments, approved, call_id):



        from mcp_local_client import call_local



        return call_local(port,name,proof,arguments,approved,call_id)



    def mcp_local_cancel(self, call_id):



        from mcp_local_client import cancel_local



        return cancel_local(call_id)



    def _world_setup(self):



        if not hasattr(self,'_world_setup_service'):



            from world_setup import VggtSetup



            self._world_setup_service=VggtSetup(APP_DIR,gpu_tasks)



        return self._world_setup_service



    def world_vggt_pick_setup(self):



        picked=webview.windows[0].create_file_dialog(webview.FileDialog.FOLDER)



        if not picked:return None



        return self._world_setup().inspect(picked[0] if isinstance(picked,(tuple,list)) else picked)



    def world_vggt_setup_files(self): return self._world_setup().inspect()



    def world_vggt_verify_setup(self, approved=False, noncommercial=False):



        return self._world_setup().start_verify(approved,noncommercial)



    def world_vggt_setup_cancel(self): return self._world_setup().cancel()



    def world_vggt_setup_status(self): return self._world_setup().status()



    def world_wsl_host(self):



        from world_setup import wsl_host



        return wsl_host()



    def world_wsl_plan(self, model):



        from world_setup import model_plan



        return model_plan(model)




    def world_wsl_readiness(self, model):
        from world_setup import model_readiness
        return model_readiness(model,hardware.snapshot())

    def world_wsl_discover(self, model, approved=False):
        from world_setup import discover_wsl
        from world_studio import _read
        return discover_wsl(model,hardware.snapshot(),_read(APP_DIR),approved)

    def world_wsl_paths(self, model, distro, repo, python, approved=False):



        from world_setup import check_wsl_paths



        return check_wsl_paths(model,distro,repo,python,approved)



    def world_vggt_preflight(self):



        from vggt_local import installation



        return installation(APP_DIR)



    def world_studio_models(self):



        from world_studio import models



        return models(APP_DIR)



    def world_procedural_capabilities(self):



        from world_bridge import procedural_capabilities



        return procedural_capabilities(APP_DIR)



    def world_procedural_start(self, theme, size, seed, quality):



        from world_bridge import start_procedural



        return start_procedural(APP_DIR, theme, size, seed, quality)



    def world_expand_landscape(self, ident, direction):



        from world_bridge import start_landscape_expansion



        return start_landscape_expansion(APP_DIR,ident,direction)



    def world_mesh_process(self, ident, file, cleanup, decimate_ratio):



        from world_bridge import start_mesh_processing



        return start_mesh_processing(APP_DIR, ident, file, cleanup, decimate_ratio)



    def world_game_prep(self, ident, file, lod_ratio=.45):



        from world_bridge import start_game_prep



        return start_game_prep(APP_DIR, ident, file, lod_ratio)



    def world_auto_route(self, input_type, output_type, quality):



        from world_bridge import choose_route



        return choose_route(APP_DIR, input_type, output_type, quality, hardware.snapshot())



    def world_studio_status(self):



        from world_studio import status



        return status(APP_DIR)



    def world_studio_check(self, distro, repo, python, model="hunyuan", approved=False):



        if approved is not True:



            raise PermissionError('Approve the selected local Python/runtime check first.')



        verified=self.world_wsl_paths(model,distro,repo,python,True)



        if not verified['ready']:



            raise ValueError('The WSL setup file check did not pass; no model code was executed.')



        from world_studio import check



        return check(APP_DIR,distro,repo,python,model)



    def world_studio_start(self, prompt, approved=False, model="hunyuan"):



        from world_studio import start



        return start(APP_DIR, prompt, approved, model)



    def mcp_connect_info(self):

        import stat

        try:

            app=APP_DIR.resolve(strict=True)

            server=app/'CreativeStudio-MCP.exe'

            st=server.lstat()

            if (not stat.S_ISREG(st.st_mode) or server.is_symlink()

                    or getattr(st,'st_file_attributes',0) & getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',0x400)

                    or server.resolve(strict=True).parent!=app):

                return {'available':False}

            path=str(server)

            if any(ord(ch)<32 or ord(ch)==127 for ch in path):

                return {'available':False}

            return {'available':True,'executable':path}

        except (OSError,RuntimeError,ValueError):

            return {'available':False}



    def mcp_tasks(self):



        from mcp_history import rows as visible_mcp_rows



        rows=visible_mcp_rows(APP_DIR)



        for row in rows:



            row['eta']=countdown(row.get('eta'),row.get('heartbeat'),time.time()) if row['status']=='running' else None



        return rows



    def mcp_clear_finished(self):



        from mcp_history import clear_finished



        return clear_finished(APP_DIR)



    def export_diagnostics(self, recent_failures=None):



        from support_report import build_report



        destination=webview.windows[0].create_file_dialog(



            webview.FileDialog.SAVE,directory=str(downloads()),



            save_filename='Creative-Studio-Diagnostics.txt',file_types=('Text report (*.txt)',))



        if not destination:return ''



        path=Path(destination[0] if isinstance(destination,(list,tuple)) else destination)



        if path.suffix.lower()!='.txt':path=path.with_name(path.name+'.txt')



        failures=recent_failures if isinstance(recent_failures,list) else []



        report=build_report(APP_DIR,hardware.snapshot(),failures[:40]+self.tasks())



        path.write_text(report,encoding='utf-8')



        return 'Saved '+path.name+'. Review the report before sharing it.'



    def clear_tasks(self, failed_only=False):



        terminal=[r for r in self.tasks() if r['status']=='failed' or (not failed_only and r['status'] not in {'running','queued'})]



        self.hidden_task_rows=getattr(self,'hidden_task_rows',set())|{(r['id'],r.get('finished_at',0)) for r in terminal}



        if not failed_only:gpu_tasks.clear_finished()



        return 'Cleared '+str(len(terminal))+' finished task(s). Running and queued tasks were kept.'



    def cancel_task(self,task_id):



        if task_id=='required-components':



            if getattr(self,'component_setup',{}).get('status')!='running':return 'Setup is no longer running.'



            self.component_setup_cancel.set()



            return 'Stopping component setup…'



        if task_id=='pixel-install':return self._pixel().cancel_install()



        if task_id=='download':return self.cancel_download()



        if task_id.startswith('catalog:'):return self._catalog().cancel(task_id[8:])



        row=next((r for r in gpu_tasks.records if r['id']==task_id),None)



        if not row or row['status'] not in ('queued','running'):return 'Task is no longer active.'



        if row['key'] in {'training-lora','training-caption','training-sample','training-quality','training-language'}:



            row['event'].set()



            return 'Cancellation requested.'



        if row['key']=='postprocessing':return self.post_cancel()



        if row['key'] in {'chat','code'}:return self._base_chat(row['key']).cancel()
        if row['key']=='phone':
            for service in (self._base_chat('phone'),getattr(self,'desktop_shared_chat',None)):
                if service is not None and service.event is row['event']:return service.cancel()
            row['event'].set();gpu_tasks.cancel_queued(row['key'],row['event'])
            return 'Stopping the response.'



        if row['key']=='design-loop':



            return self._design().control('stop')['message']



        if row['key']=='codefix':return self.project_fix_cancel()



        if row['key']=='model-diagnostics':return self.model_diagnostics_cancel()



        if row['key']=='recommended-models':return self._recommended().cancel()



        if row['key']=='ollama-catalog':return self.ollama_catalog_cancel()



        if row['key']=='editor':return self.editor_cancel()



        if row['key'].startswith('timeline:'):



            self._timeline().cancel(row['key'].split(':',1)[1])



            return 'Cancel requested.'



        if row['key']=='world-setup:vggt':



            self._world_setup().cancel()



            return 'Cancel requested.'



        if row['key'].startswith('director:'):



            row['event'].set()



            if gpu_tasks.cancel_queued(row['key']):return 'Queued Director shot canceled.'



            return 'Stopped waiting for this Director shot. An active engine prompt may finish.'



        if row['key'].startswith('phone-workflow:'):



            row['event'].set()



            if gpu_tasks.cancel_queued(row['key']):return 'Queued phone workflow canceled.'



            return 'Stopped waiting for this phone workflow. An active engine prompt may finish.'



        if row['key']=='templates':return self.template_cancel()



        if row['key']=='media-processing':return self.media_cancel()



        if row['key']=='pixel':return self.pixel_cancel()



        if row['key']=='hi3d-install':



            row['event'].set()



            return 'Stopping Hi3D setup…'



        if row['key'].startswith('refine-output:'):



            row['event'].set()



            gpu_tasks.cancel_queued(row['key'])



            return 'Cancel requested.'



        if row['key']=='meshtools':



            self.mesh_event.set();gpu_tasks.cancel_queued('meshtools');return 'Cancel requested.'



        if row['key'].startswith('benchmark:'):return self._catalog().benchmarks.cancel(row['key'][10:])



        if row['key'].startswith('catalog:'):return self._catalog().cancel(row['key'][8:])



        if row['key'].startswith('catalog-load:'):return self._catalog().cancel(row['key'][13:])



        return self.cancel_rig() if row['key']=='rigging' else self.cancel_generation(row['key'])



    def cancel_generation(self,section):



        if section not in section_states:return 'Unknown section.'



        job=section_states[section]



        if hasattr(self,'catalog'):



            for ident,row in self.catalog.jobs.items():



                if row['state'] is job and job['running']:return self.catalog.cancel(ident)



        if not job['running']:return 'No generation is running in this section.'



        cancel_events[section].set();job['message']='Canceling…'



        if section=='three' and job.get('preparing_reference'):



            record=getattr(self,'reference_edit_record',None)



            if record and record['status'] in {'queued','running'}:



                self.cancel_generation('image')



            return 'Cancel requested.'



        if gpu_tasks.cancel_queued(section):return 'Queued task removed.'



        prompt_id=job.get('prompt_id')



        if prompt_id:



            try:



                port=job.get('port',8188);requests.post(f'http://127.0.0.1:{port}/queue',json={'delete':[prompt_id]},timeout=5)



                q=requests.get(f'http://127.0.0.1:{port}/queue',timeout=5).json()



                if any(row[1]==prompt_id for row in q.get('queue_running',[])):requests.post(f'http://127.0.0.1:{port}/interrupt',json={},timeout=5)



            except requests.RequestException:pass



        return 'Cancel requested.'



    def cancel_download(self):



        download_cancel.set();return 'Stopping download; partial files will be kept for resume.'



    def cancel_rig(self):return self._rig().cancel()



    def _rig(self):



        if not hasattr(self,'rig_service'):



            from rigging_service import RiggingService



            self.rig_service=RiggingService(APP_DIR,gpu_tasks)



        return self.rig_service



    def rig_status(self):



        from manual_rig import find_blender



        rig=self._rig()



        return {**rig.state,'ai_ready':rig.ai_ready(),'blender_ready':find_blender() is not None}



    def rig_save_scene(self,data):



        import base64,struct,json



        if self._rig().state.get('running'):raise ValueError('Wait for rigging to finish before applying edits.')



        if not isinstance(data,str) or not data.startswith('data:') or len(data)>360_000_000:raise ValueError('Choose a GLB scene under 250 MB.')



        content=base64.b64decode(data.split(',',1)[1],validate=True)



        if len(content)<20 or content[:4]!=b'glTF' or struct.unpack_from('<I',content,8)[0]!=len(content):raise ValueError('The editor did not return a valid GLB.')



        length,kind=struct.unpack_from('<II',content,12)



        if kind!=0x4E4F534A or 20+length>len(content):raise ValueError('Invalid GLB scene metadata.')



        doc=json.loads(content[20:20+length])



        if not doc.get('meshes'):raise ValueError('The edited scene has no mesh.')



        folder=APP_DIR/'generated/rigging'/uuid.uuid4().hex;folder.mkdir(parents=True)



        source=self._rig().source;target=folder/((source.stem if source else 'character')+'-edited.glb');target.write_bytes(content)



        self._rig().source=target;self._rig().state.update(result=str(target),url=target.relative_to(APP_DIR).as_posix(),name=target.name,message='Rig and animation edits applied. Choose Save model to export. The original is preserved.')



        return self._rig().state['message']



    def choose_rig_model(self, latest=False):



        if latest:



            candidates=[Path(s['result']) for s in section_states.values() if s.get('result') and Path(s['result']).suffix.lower() in {'.glb','.fbx','.obj','.stl'} and Path(s['result']).is_file()]



            if not candidates:



                candidates=list((root/'ComfyUI_windows_portable/ComfyUI/output').rglob('*.glb'))



            if not candidates:raise RuntimeError('There is no generated model yet. Choose Open 3D model.')



            source=max(candidates,key=lambda p:p.stat().st_mtime)



        else:



            selected=webview.windows[0].create_file_dialog(webview.FileDialog.OPEN,allow_multiple=False,file_types=('3D models (*.glb;*.gltf;*.obj;*.stl;*.fbx;*.ply;*.blend;*.usd;*.usda;*.usdc;*.usdz;*.abc;*.3mf)',))



            if not selected:return None



            source=selected[0]



        return self._rig().prepare(source)



    def drop_rig_glb(self,name,data):return self._rig().prepare_drop(name,data)



    def drop_viewer_model(self,name,data):return self._rig().prepare_viewer_drop(name,data)



    def bind_landmarks(self, points):return self._rig().bind(points)



    def save_rig(self):



        result=self._rig().state.get('result')



        if not result:return 'Choose or rig a model first.'



        destination=webview.windows[0].create_file_dialog(webview.FileDialog.SAVE,directory=str(downloads()),save_filename=export_name(result))



        if not destination:return 'Save cancelled.'



        if isinstance(destination,(tuple,list)):destination=destination[0]



        if Path(destination).resolve()!=Path(result).resolve():shutil.copy2(result,destination)



        return 'Saved to '+str(destination)



    def discover_models(self, category, query='', page=0, sort='downloads'):



        from model_discovery import search



        data=search(category,query,page,sort);known={e.get('repo'):e for e in self._catalog().list() if e.get('repo')}



        for row in data['models']:



            entry=known.get(row['repo'],{});row['installed']=bool(entry.get('installed'));row['user_review']=entry.get('user_review')



        return data



    def marketplace_workflow_discover(self, repo):
        from marketplace_workflows import discover
        return discover(repo)

    def remote_files(self, repo):



        from model_discovery import files



        return files(repo)



    def download_remote(self, repo, filenames, category, approved=False, expected_sizes=None):
        from model_discovery import files, valid_repo, TASKS
        from pathlib import PurePosixPath
        import shutil

        valid_repo(repo)
        if approved is not True: raise ValueError('Review the publisher license and approve the selected download first.')
        if category not in TASKS: raise ValueError('Invalid category')
        if state.get('running'): return 'A model download is already running.'
        weights={'.safetensors','.gguf','.onnx','.npz','.tflite'}
        configs={'.json','.txt','.model','.tiktoken','.yaml','.yml'}
        if not isinstance(filenames,list) or not filenames or any(not isinstance(f,str) for f in filenames) or len(set(filenames))!=len(filenames):
            raise ValueError('Choose unique files from the model manifest')
        if not any(PurePosixPath(f).suffix.lower() in weights for f in filenames) or any(PurePosixPath(f).suffix.lower() not in weights|configs for f in filenames):
            raise ValueError('Choose supported model weights and optional configurations; repository scripts and unsafe binary formats are not installed.')
        available={f['name']:f for f in files(repo)}
        if any(f not in available for f in filenames): raise ValueError('Choose files from the model manifest')
        sizes={f:available[f]['size'] for f in filenames}
        if not isinstance(expected_sizes,dict) or any(type(v) is not int or v<=0 for v in expected_sizes.values()) or expected_sizes!=sizes:
            raise ValueError('The publisher manifest changed. Review the updated files and sizes before installing.')
        from model_storage import discovery_model_folder
        destination=discovery_model_folder(APP_DIR,category)/Path(repo)
        remaining=sum(size for f,size in sizes.items() if not file_ready(destination/f,size))
        if remaining>shutil.disk_usage(managed_folder(APP_DIR,'ModelLibrary')).free:
            raise ValueError('Not enough disk space for the selected model files.')
        # Do not modify a queued/running group while its transfer thread is reading it.
        if state.get('running'): return 'A model download is already running.'
        key='remote:'+repo
        groups[key]=(repo,[(repo,f,sizes[f],destination/f) for f in filenames])
        PURPOSES[key]=category+' - files only'
        CATALOG[key]=(category if category!='LLMs' else 'Assistant','Unranked',3,'Downloaded files need a compatible runtime and app adapter.','Not generation-tested')
        return self.download([key])


    def open_full_settings(self, kind, theme='dark'):



        endpoints={'voice':7864,'music':7865,'image':8188,'three':8188,'assistant':8188}



        if kind not in endpoints: return 'Unknown settings section.'



        port=endpoints[kind];start_services(port)



        light=theme=='light';bg='#eef0f6' if light else '#151622';fg='#22243a' if light else '#f5f5fc'



        url=f'http://127.0.0.1:{port}'



        html=f'''<html><body style="background:{bg};color:{fg};font:18px Segoe UI;padding:48px"><h1>Opening full settings</h1><p id="message">Starting the local engine. This can take a minute.</p><p>Advanced engine pages use their own theme.</p><script>let tries=0;const timer=setInterval(async()=>{{try{{await fetch('{url}',{{mode:'no-cors'}});clearInterval(timer);location.replace('{url}')}}catch(e){{if(++tries>120){{clearInterval(timer);document.getElementById('message').textContent='The engine did not start. Close this window and use Check setup for details.'}}}}}},1000)</script></body></html>'''



        webview.create_window(kind.title()+' — full settings',html=html,width=1100,height=800)



        return 'Full settings opened in a separate window.'



    def models(self):



        return [{'id':k, 'name':name, 'purpose':PURPOSES[k],



                 **dict(zip(('category','tier','tier_order','description','verification'),CATALOG[k])),



                 'total_bytes':sum(s for _,_,s,p in files), 'bytes':sum(s for _,_,s,p in files if not file_ready(p,s)), 'installed':all(file_ready(p,s) for _,_,s,p in files)} for k,(name,files) in groups.items() if k in PURPOSES and k in CATALOG]



    def download(self, selected,approved=False):



        if any(not key.startswith('remote:') for key in selected):



            return 'Open the model library and review the verified installation plan before downloading model packs.'



        if state['running']:



            return 'A model download is already running.'



        ids = [x for x in selected if x in groups]



        if not ids:



            return 'Select at least one model.'



        download_cancel.clear();state.update(running=True,started_at=time.time(),finished_at=0,percent=None,eta=None,engine_setup=None,message='Preparing downloads...')



        def task():



            try:



                seen=set()



                for key in ids:



                    for repo,path,size,dest in groups[key][1]:



                        if download_cancel.is_set():raise Cancelled()



                        if str(dest) in seen or file_ready(dest,size):



                            continue



                        seen.add(str(dest)); dest.parent.mkdir(parents=True, exist_ok=True)



                        partial=Path(str(dest)+'.download')



                        offset=partial.stat().st_size if partial.exists() else 0



                        transfer_started=time.monotonic();initial_offset=offset



                        if offset>size:



                            with partial.open('wb'):pass



                            offset=0



                        if offset<size:



                            headers={'Range':f'bytes={offset}-'} if offset else {}



                            with requests.get(hf(repo,path), headers=headers, stream=True, timeout=(30,120)) as response:



                                response.raise_for_status()



                                if offset and response.status_code != 206:offset=0;initial_offset=0;transfer_started=time.monotonic()



                                with partial.open('ab' if offset else 'wb') as output:



                                    for chunk in response.iter_content(1024*1024):



                                        if download_cancel.is_set():raise Cancelled()



                                        if chunk:



                                            output.write(chunk);offset+=len(chunk)



                                            state['message']=f'{dest.name}: {offset / size * 100:.1f}%'



                                            elapsed=time.monotonic()-transfer_started;rate=(offset-initial_offset)/max(elapsed,.01)



                                            state.update(percent=round(offset/size*100,1),eta=(size-offset)/rate if rate>0 else None,eta_updated_at=time.time())



                        if partial.stat().st_size != size:



                            raise RuntimeError(f'Incomplete download: {dest.name}')



                        if size > 100_000_000:



                            state.update(message=f'Verifying {dest.name}...',eta=None)



                            metadata=requests.get(f'https://huggingface.co/api/models/{repo}/tree/main', params={'recursive':'true','expand':'false'},timeout=60)



                            metadata.raise_for_status()



                            entry=next((x for x in metadata.json() if x.get('path') == path),None)



                            expected=(entry or {}).get('lfs',{}).get('oid')



                            if not expected:



                                raise RuntimeError(f'Could not verify {dest.name} against the model manifest')



                            digest=hashlib.sha256()



                            with partial.open('rb') as source:



                                for block in iter(lambda:source.read(4*1024*1024),b''):



                                    digest.update(block)



                            if digest.hexdigest() != expected:



                                raise RuntimeError(f'Checksum mismatch: {dest.name}')



                        if download_cancel.is_set():raise Cancelled()



                        os.replace(partial, dest)



                    if not key.startswith('remote:'):



                        from runtime_setup import Setup,PACK_ENGINES



                        Setup(APP_DIR,state,download_cancel,approved=approved).ensure(PACK_ENGINES[key])



                state['message']='Selected model files downloaded.'



                from shared_weights import connect_background



                connect_background(APP_DIR)



            except Cancelled:



                state['message']='Download canceled. Select the same model to resume.'



            except Exception as e:



                state['message']=f'Download stopped: {e}. Retry to resume.'



            finally:



                state.update(running=False,finished_at=time.time())



        threading.Thread(target=task, daemon=True).start()



        return 'Download started.'



    def status(self):



        return state



    def assistant_status(self, section='assistant', known_preview=None):



        from task_timing import snapshot



        state = snapshot(section_states.get(section,section_states['assistant']))



        if state.get('preparing_reference'):



            image=snapshot(section_states['image'])



            state.update(generation_detail=image.get('generation_detail') or image.get('message',''),



                         stage_percent=image.get('stage_percent'),overall_percent=image.get('overall_percent'),



                         stage_eta=image.get('stage_eta'),total_eta=None)



        if known_preview is not None and known_preview == state.get('live_preview_version'):



            state.pop('live_preview', None)



        return state



    def create_3d(self, request, print_mode=False, image_only=False, model_id='image', mesh_model='pixal', section='three', settings=None, variants=1, choose_first=False, approved_image_adapter=False,builtin_only=False):



        job_key='assistant' if section=='assistant' else ('image' if image_only else 'three')



        assistant_state=section_states[job_key]



        if assistant_state['running']:



            return 'This section already has a running or queued request.'



        if not request.strip():



            return 'Describe what you want to make.'



        template=adapter=None



        native={'image','dream8','dreamxl','sdxlturbo','sdturbo'}



        if model_id in native:



            if not all(file_ready(p,s) for _,_,s,p in groups[model_id][1]):return 'Download the selected image model first.'



        elif job_key in ('assistant','three'):



            selected=next((row for row in self.installed_models('Images') if row['id']==model_id),None)



            if not selected:return 'Choose an installed, compatible image model.'



            if model_id.startswith('template-'):



                template=self._templates().get(model_id[9:])



                self._prepare_image_template(template['id'], 'assistant')



            elif model_id.startswith('catalog:'):



                if approved_image_adapter is not True:return 'Approve the image model to continue.'



                catalog=self._catalog()



                adapter=next((row for row in catalog.list() if row['id']==model_id[8:] and row['generate_enabled']),None)



                if adapter is None:return 'The selected image model needs a working generation adapter.'



            else:return 'Choose a supported image model.'



        else:return 'Choose a supported image model.'



        writer=(settings or {}).get('assistant_model','llm')



        if job_key=='assistant':



            if not isinstance(writer,str):return 'Choose an assistant model first.'



            if writer=='llm':



                if not all(file_ready(p,s) for _,_,s,p in groups['llm'][1]):return 'Choose an installed assistant model first.'



            elif writer.startswith('ollama:'):



                if writer[7:] not in self.chat_ollama_models():return 'Refresh the assistant model list and choose an installed Ollama model.'



            elif not (writer.startswith('catalog:') and (settings or {}).get('approve_writer') is True and



                      any(row['id']==writer for row in self.installed_models('LLMs'))):



                return 'Choose and approve an installed language model.'



        from mesh_texturing import extra_stages, require_setup



        if not image_only and extra_stages(settings):



            require_setup(APP_DIR,settings)



        cancel_events[job_key].clear();assistant_state.update(running=True,prompt_id=None,choices=[],chosen_index=None,phase='generating',started_at=time.time(),finished_at=0,request=request, message='Writing image prompt...', image=None, result=None, preview_model=None,original_mesh_result=None)



        assistant_state.update(image_generation=True, generation_stage='Preparing image',



                               generation_detail=assistant_state['message'],generation_meta=None)



        def task():



            progress=None



            try:



                options=settings if isinstance(settings,dict) else {}



                if job_key=='assistant' and not writer.startswith('catalog:'):ready_engine(11435,job_key)



                engine_port=self._templates().port(template) if template else 8188



                assistant_state['port']=engine_port



                if template:self._templates().ready_entry(template,event=cancel_events[job_key])



                elif adapter is None:ready_engine(engine_port,job_key)



                if adapter is None:progress=Progress(assistant_state,engine_port)



                assistant_state['pipeline_units']=(max(1,min(8,int(variants))) if choose_first else 1 if image_only else 2+extra_stages(options))



                direction = 'Create a concise image prompt that follows the user description. Do not impose an object-only composition, neutral background, or print style unless the user requests it. '



                if print_mode:



                    direction += 'Design a solid printable figurine with thick connected parts, a stable base, no floating pieces, and minimal thin overhangs. '



                if job_key=='assistant':



                    if writer.startswith('catalog:'):



                        import tempfile



                        catalog=self._catalog()



                        with tempfile.TemporaryDirectory(dir=APP_DIR,prefix='.creative-') as tmp:



                            reply=catalog._execute(catalog.get(writer[8:]),direction+request,cancel_events[job_key],preset='Quality',mode='chat',work_dir=Path(tmp))



                            prompt=Path(reply['result']).read_text(encoding='utf8').strip()



                    else:



                        tag='creative-prompt' if writer=='llm' else writer[7:]



                        response=requests.post('http://127.0.0.1:11435/api/generate',json={'model':tag,'prompt':direction+request,'stream':False,'keep_alive':0,'options':{'num_predict':512}},timeout=300)



                        response.raise_for_status();prompt=response.json()['response'].strip()



                    if not prompt:raise RuntimeError('The selected assistant returned an empty image prompt.')



                else:prompt=request+(' Solid printable design, thick connected parts, stable base, no tiny details, no floating pieces, minimal overhangs.' if print_mode else '')



                check_cancel(job_key)



                assistant_state['message']='Generating image: '+prompt



                resolution=int(options.get('resolution',512))



                if resolution not in (512,768,1024):resolution=512



                assistant_state['settings']=options



                if template or adapter:



                    generation_settings={**options,'width':resolution,'height':resolution,'resolution':resolution}



                    generation_settings.pop('sampler',None)



                    generation_settings.pop('scheduler',None)



                    if generation_settings.get('steps') in ('',None):generation_settings.pop('steps',None)



                else:



                    graph={



                     '1':{'class_type':'CheckpointLoaderSimple','inputs':{'ckpt_name':'sdxl-base.safetensors'}},



                     '2':{'class_type':'CLIPTextEncode','inputs':{'text':prompt+', single centered object, plain background','clip':['1',1]}},



                     '3':{'class_type':'CLIPTextEncode','inputs':{'text':'blurry, cropped, multiple views, multiple objects, text, watermark, transparent material, heavy shadows, obscured parts','clip':['1',1]}},



                     '4':{'class_type':'EmptyLatentImage','inputs':{'width':512,'height':512,'batch_size':1}},



                     '5':{'class_type':'KSampler','inputs':{'seed':int.from_bytes(os.urandom(4),'little'),'steps':20,'cfg':6,'sampler_name':'euler','scheduler':'normal','denoise':1,'model':['1',0],'positive':['2',0],'negative':['3',0],'latent_image':['4',0]}},



                     '6':{'class_type':'VAEDecode','inputs':{'samples':['5',0],'vae':['1',2]}},



                     '7':{'class_type':'SaveImage','inputs':{'filename_prefix':'creative-assistant','images':['6',0]}}}



                    if not print_mode:



                        graph['2']['inputs']['text']=prompt



                        graph['3']['inputs']['text']='blurry, low quality, watermark'



                    graph['1']['inputs']['ckpt_name']=groups[model_id][1][0][3].name



                    sampling={'image':(20,6,'euler','normal'),'dream8':(6,1.5,'lcm','sgm_uniform'),'dreamxl':(6,2,'dpmpp_sde','karras'),'sdxlturbo':(4,1,'euler_ancestral','normal'),'sdturbo':(4,1,'euler_ancestral','normal')}[model_id]



                    graph['5']['inputs'].update(dict(zip(('steps','cfg','sampler_name','scheduler'),sampling)))



                    if options.get('preset') in {'Fast','Quality'}:graph['5']['inputs']['steps']=max(1,round(sampling[0]*(.5 if options['preset']=='Fast' else 1.5)))



                    if options.get('steps') not in (None,''):graph['5']['inputs']['steps']=max(1,min(80,int(options['steps'])))



                    if options.get('cfg') not in (None,''):graph['5']['inputs']['cfg']=max(0,min(20,float(options['cfg'])))



                    if options.get('sampler') in {'euler','euler_ancestral','dpmpp_2m','dpmpp_sde','lcm'}:graph['5']['inputs']['sampler_name']=options['sampler']



                    if options.get('scheduler') in {'normal','karras','sgm_uniform','simple'}:graph['5']['inputs']['scheduler']=options['scheduler']



                    if options.get('negative'):graph['3']['inputs']['text']+=', '+str(options['negative'])[:2000]



                    assistant_state['settings']=options



                    resolution=int(options.get('resolution',512))



                    if resolution not in (512,768,1024): resolution=512



                    graph['4']['inputs'].update(width=resolution,height=resolution)



                    from workflow_editor import updated_graph



                    workflow_id='sdxl' if model_id=='image' else model_id



                    graph=updated_graph(APP_DIR,workflow_id,graph,prompt_nodes=('2',))



                    if image_only and options.get('reference_input'):



                        from image_edit import sd_reference



                        sd_reference(graph,options['reference_input'],resolution,masked=options.get('reference_mask') is True)



                    if str(options.get('seed','')).isdigit() and graph.get('5',{}).get('class_type')=='KSampler': graph['5']['inputs']['seed']=int(options['seed'])%(2**32)



                    if image_only:



                        assistant_state['generation_meta']={'prompt':request,'model':model_id,'settings':{



                            **options,'seed':graph.get('5',{}).get('inputs',{}).get('seed'),'resolution':resolution}}



                def submit(g):



                    check_cancel(job_key)



                    from gpu_distribution import configure_sampling



                    g = configure_sampling(APP_DIR,g,engine_port)



                    progress.set_graph(g)



                    r=requests.post(f'http://127.0.0.1:{engine_port}/prompt',json={'prompt':g,'client_id':progress.client},timeout=60)



                    if not r.ok:



                        raise RuntimeError(r.text[:1500])



                    payload=r.json()



                    if payload.get('node_errors'):



                        raise RuntimeError('The built-in ComfyUI workflow needs attention: '+str(payload['node_errors'])[:1000])



                    assistant_state['prompt_id']=payload['prompt_id']



                    return payload['prompt_id']



                def wait(prompt_id, label):



                    from comfy_progress import prompt_history



                    assistant_state['message']=label



                    history=prompt_history(f'http://127.0.0.1:{engine_port}',prompt_id,assistant_state,



                                           cancel_events[job_key],timeout=1800)



                    if history.get('status',{}).get('status_str') == 'error':



                        raise RuntimeError(comfy_failure(history))



                    return history



                base=root/'ComfyUI_windows_portable'/'ComfyUI'



                count=max(1,min(8,int(variants))) if choose_first else 1



                choices=[]



                from urllib.parse import urlencode



                for index in range(count):



                    check_cancel(job_key)



                    label=f'Generating image {index+1} of {count}…'



                    if template or adapter:



                        seed=str(options.get('seed',''))



                        generation_settings['seed']=int(seed)%(2**32) if index==0 and seed.isdigit() else int.from_bytes(os.urandom(4),'little')



                    if adapter:



                        assistant_state['message']=label



                        result=self._catalog()._execute(self._catalog().get(adapter['id']),prompt,cancel_events[job_key],



                            options.get('preset','Balanced'),bool(adapter.get('needs_offload')),None,



                            settings=generation_settings,job_state=assistant_state)



                        if not result.get('result') or not result.get('url'):raise RuntimeError('The selected image model returned no image.')



                        choices.append({'path':result['result'],'url':result['url']})



                        continue



                    if template:



                        graph=self._templates().graph(template,prompt,{**generation_settings,'print_mode':print_mode},{},builtin_only=builtin_only is True)



                        if any(node['class_type']=='LoadImage' for node in graph.values()):



                            raise ValueError('This image workflow requires a source image. Open it in Image Studio.')



                    elif index:graph['5']['inputs']['seed']=int.from_bytes(os.urandom(4),'little')



                    image_result=wait(submit(graph),label)



                    item=next((image for key,node in graph.items() if node['class_type']=='SaveImage'



                               for image in image_result.get('outputs',{}).get(key,{}).get('images',[])



                               if image.get('type','output')=='output'),None)



                    if not item:raise RuntimeError('The selected image workflow returned no saved image.')



                    path=(base/'output'/item.get('subfolder','')/item['filename']).resolve()



                    if not path.is_relative_to((base/'output').resolve()) or not path.is_file():



                        raise RuntimeError('The image workflow returned an invalid output path.')



                    choices.append({'path':str(path),'url':f'http://127.0.0.1:{engine_port}/view?'+urlencode({



                        'filename':item['filename'],'subfolder':item.get('subfolder',''),'type':'output'})})



                if choose_first:



                    assistant_state.update(choices=choices,phase='choosing',message='Choose an image to start 3D, or describe changes and generate new options.')



                    return



                source=Path(choices[0]['path'])



                if not image_only and mesh_model not in {'pixal','trellis','hy3d20','hy3d21'}:



                    from gpu_queue import run_mesh_stage



                    if progress:progress.close();progress=None



                    cached=APP_DIR/'generated/inputs'/(uuid.uuid4().hex+source.suffix)



                    cached.parent.mkdir(parents=True,exist_ok=True)



                    shutil.copy2(source,cached)



                    assistant_state.update(image_generation=False,phase='converting',prompt_id=None,generation_stage='Generating 3D model',image=str(cached))



                    run_mesh_stage(assistant_state,cancel_events[job_key],lambda:self._image_to_3d(



                        mesh_model,False,job_key,settings=options,source_override=(str(cached),request)))



                    return



                if not image_only and (template or adapter):



                    if progress:progress.close()



                    engine_port=8188



                    assistant_state.update(port=engine_port,prompt_id=None)



                    ready_engine(engine_port,job_key)



                    progress=Progress(assistant_state,engine_port)



                target='creative-'+uuid.uuid4().hex+'.png'



                shutil.copyfile(source,base/'input'/target)



                assistant_state['image']=str(source)



                if image_only:



                    assistant_state['result']=str(name_asset(source,request,'images'))



                    assistant_state['message']='Image ready. Review it, then choose Save.'



                    return



                assistant_state.pop('live_preview', None)



                assistant_state.update(image_generation=False, overall_percent=None, stage_percent=None,



                                       generation_stage='Preparing 3D model',generation_detail='',



                                       message='Generating the 3D model on your GPU...')



                cached=APP_DIR/'generated/inputs'/('retry-'+uuid.uuid4().hex+source.suffix);cached.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,cached)



                assistant_state.update(retry_image=str(cached),retry_model=mesh_model,retry_settings=options,retry_description=request)



                graph_3d=build_hunyuan({'front':target},mesh_model,options) if mesh_model.startswith('hy3d') else build_3d(target,model=mesh_model,settings={'_preset':options.get('preset','Balanced'),**options.get('mesh',{})})



                result=wait(submit(graph_3d),'Generating the 3D model on your GPU...')



                from workspace_assets import find_model



                artifact=find_model(result.get('outputs',{}),base/'output')



                if artifact is None:



                    raise RuntimeError('The 3D workflow finished without an exported model.')



                from mesh_output import generator_label, record, subject_name



                generator=generator_label(mesh_model)



                artifact=record(name_asset(artifact,subject_name(source,request)),generator,app=APP_DIR,reference=cached)



                from mesh_service import finish_mesh



                assistant_state['original_mesh_result']=str(artifact)



                from mesh_texturing import apply as texture_mesh



                if extra_stages(options):



                    progress.close()



                    progress=None



                artifact=texture_mesh(APP_DIR,artifact,source,options,assistant_state,cancel_events[job_key])



                artifact=finish_mesh(APP_DIR,artifact,options,cancel_events[job_key],assistant_state)



                record(artifact,generator,app=APP_DIR,reference=cached)



                note=''



                assistant_state['result']=str(artifact)



                assistant_state['preview_model']=str(artifact)



                assistant_state.update(image=None,choices=[],phase='ready')



                if print_mode:



                    note='Print-friendly image prompting was used. Review the mesh in your slicer before printing.'



                assistant_state['result']=str(artifact)



                assistant_state['message']='Model ready. Review it, then choose Save. '+note



            except Cancelled:



                assistant_state['message']='Generation canceled.'



            except Exception as e:



                assistant_state['message']='Could not complete the request: '+str(e)



            finally:



                if progress:progress.close()



                assistant_state['running']=False



                assistant_state['finished_at']=time.time()



        gpu_tasks.submit(job_key,'Image options' if choose_first else ('Image generation' if image_only else 'Image and 3D generation'),task,assistant_state,cancel_events[job_key])



        return 'Added to Tasks.'



    def mesh_model_schema(self,model='pixal',single_view=False):



        minimum=1 if single_view else 2 if model in ('blip512','blip1024') else MULTIVIEW_MINIMUM.get(model,1)



        return {'multiview':minimum>1,'minimum_views':minimum,



                'views':[{'id':view,'label':view.title(),'required':view=='front' or minimum==4}



                         for view in (('front','left','back','right') if minimum>1 else ('front',))]}



    def clear_mesh_view(self,view):



        if view not in {'front','back','left','right'}:raise ValueError('Unknown view')



        if hasattr(self,'mesh_views'):self.mesh_views.pop(view,None)



        if view=='front':self.mesh_image=None



        return 'Image removed.'



    def choose_mesh_image(self,view='front',layout='auto'):



        from image_inputs import image_filter



        selected=webview.windows[0].create_file_dialog(webview.FileDialog.OPEN,allow_multiple=False,file_types=(image_filter(),))



        if not selected:return None



        source=Path(selected[0])
        if source.stat().st_size>100_000_000:raise ValueError('Choose an image smaller than 100 MB.')
        return self._accept_mesh_image(source.read_bytes(),source.name,view,layout,preview_max=512)



    def prepare_generated_mesh_image(self,asset,view='front',layout='auto'):
        # Prepare and validate without replacing the current reference. The UI
        # commits only if its image picker is still open after preparation.
        from dashboard_outputs import generated_image_source
        from image_inputs import normalize
        from multiview_inputs import split_views,preview
        import time
        if view not in {'front','back','left','right'}:raise ValueError('Unknown view')
        source=generated_image_source(APP_DIR,asset)
        path,result=normalize(source.read_bytes(),APP_DIR/'generated/inputs',source.name,preview_max=512)
        parts=split_views(path,APP_DIR/'generated/inputs',layout) if view=='front' else None
        if parts:
            result={'views':{v:preview(p,512) for v,p in parts.items()},'message':'Four views prepared. Check the angle labels before generating. Sheet order: front, left, back, right.'}
        token=uuid.uuid4().hex
        pending=getattr(self,'_prepared_mesh_images',{});self._prepared_mesh_images=pending
        now=time.monotonic()
        for old,record in list(pending.items()):
            if now-record[0]>60:pending.pop(old,None)
        while len(pending)>=8:pending.pop(next(iter(pending)),None)
        pending[token]=(now,view,source.name,path,parts,result)
        return {'token':token}

    def commit_generated_mesh_image(self,token):
        import time
        record=getattr(self,'_prepared_mesh_images',{}).pop(token,None)
        if not record or time.monotonic()-record[0]>60:raise ValueError('Choose the generated image again.')
        _,view,name,path,parts,result=record
        if view=='front':self.mesh_description=Path(name).stem
        if not hasattr(self,'mesh_views'):self.mesh_views={}
        if parts:self.mesh_views={v:str(p) for v,p in parts.items()}
        else:self.mesh_views[view]=str(path)
        self.mesh_image=self.mesh_views.get('front')
        return result

    def choose_generated_mesh_image(self,asset,view='front',layout='auto'):
        return self.commit_generated_mesh_image(self.prepare_generated_mesh_image(asset,view,layout)['token'])

    def _accept_mesh_image(self,content,name,view,layout='auto',preview_max=None):



        from image_inputs import normalize



        if view not in {'front','back','left','right'}:raise ValueError('Unknown view')



        if view=='front' and not preview_max:self.mesh_description=Path(name).stem



        path,result=normalize(content,APP_DIR/'generated/inputs',name,preview_max=preview_max)
        if view=='front' and preview_max:self.mesh_description=Path(name).stem



        if not hasattr(self,'mesh_views'):self.mesh_views={}



        from multiview_inputs import split_views,preview



        parts=split_views(path,APP_DIR/'generated/inputs',layout) if view=='front' else None



        if parts:



            self.mesh_views={v:str(p) for v,p in parts.items()};self.mesh_image=self.mesh_views['front']



            return {'views':{v:preview(p,preview_max) for v,p in parts.items()},'message':'Four views prepared. Check the angle labels before generating. Sheet order: front, left, back, right.'}



        self.mesh_views[view]=str(path);self.mesh_image=self.mesh_views.get('front');return result



    def drop_mesh_image(self,name,data_url,view='front',layout='auto'):



        import base64



        if not isinstance(data_url,str) or len(data_url)>140_000_000 or ',' not in data_url:raise ValueError('Choose an image smaller than 100 MB.')



        return self._accept_mesh_image(base64.b64decode(data_url.split(',',1)[1],validate=True),name,view,layout,preview_max=512)



    def assistant_images(self,request,count=3,print_mode=False,model_id='image',settings=None,mesh_model='pixal',approved_image_adapter=False):



        count=max(1,min(8,int(count)))



        return self.create_3d(request,print_mode,count!=1,model_id,mesh_model,'assistant',settings,count,count!=1,approved_image_adapter)



    def select_assistant_image(self,index,model='pixal',settings=None):



        return self.image_to_3d(model,False,'assistant',index,settings if settings is not None else section_states['assistant'].get('settings',{}))



    def _native_mesh_runtime(self,model):



        from native_mesh_worker import MODELS,runtime



        if model not in MODELS:raise ValueError('Unknown native 3D model.')



        try:



            folder=Path((APP_DIR/(model+'-runtime.txt')).read_text(encoding='utf-8').strip())



            return folder,runtime(folder,model)



        except (OSError,ValueError):return None



    def configure_native_mesh(self,model):



        from native_mesh_worker import MODELS,runtime



        if model not in MODELS:raise ValueError('Unknown native 3D model.')



        label,_=MODELS[model]



        selected=webview.windows[0].create_file_dialog(webview.FileDialog.FOLDER)



        if not selected:return ''



        folder=Path(selected[0] if isinstance(selected,(list,tuple)) else selected)



        python=runtime(folder,model)



        from gpu_distribution import primary_cuda_environment



        gpu_env=primary_cuda_environment(app=APP_DIR,minimum_compute=7.5,minimum_vram=11.5) if model=='trellis-v1' else primary_cuda_environment(app=APP_DIR)



        probe=run_job([python,APP_DIR/'native_mesh_worker.py',model,'--check'],threading.Event(),cwd=folder,timeout=90,env={**os.environ,**gpu_env})



        if probe.returncode:



            raise RuntimeError(f'{label} runtime check failed. '+(probe.stderr or probe.stdout)[-1800:])



        (APP_DIR/(model+'-runtime.txt')).write_text(str(folder),encoding='utf-8')



        return f'{label} runtime connected.'



    def _run_native_mesh(self,model,payload,job,event):



        from native_mesh_worker import MODELS



        label,_=MODELS[model]



        configured=self._native_mesh_runtime(model)



        if configured is None:raise RuntimeError(f'Connect a compatible local {label} runtime first.')



        folder,python=configured



        folder_out=APP_DIR/'generated/models'/uuid.uuid4().hex



        folder_out.mkdir(parents=True)



        output=folder_out/(model+'.glb')



        payload={**payload,'output':str(output)}



        config=folder_out/'job.json'



        config.write_text(json.dumps(payload),encoding='utf-8')



        job.update(message=f'Running {label}…',generation_stage='Generating')



        try:



            env={**os.environ,'HF_HUB_CACHE':str(managed_folder(APP_DIR,'ModelCache')/'huggingface'),'TORCH_HOME':str(managed_folder(APP_DIR,'ModelCache')/'torch'),



                 'U2NET_HOME':str(managed_folder(APP_DIR,'ModelCache')/'u2net')}



            from gpu_distribution import primary_cuda_environment



            env.update(primary_cuda_environment(app=APP_DIR,minimum_compute=7.5,minimum_vram=11.5) if model=='trellis-v1' else primary_cuda_environment(app=APP_DIR))



            result=run_job([python,APP_DIR/'native_mesh_worker.py',model,config],event,cwd=folder,timeout=3600,env=env)



            if result.returncode or not output.is_file():



                raise RuntimeError((result.stderr or result.stdout)[-2200:] or f'{label} did not export a mesh.')



            return output



        finally:config.unlink(missing_ok=True)



    def run_triposf(self, use_hi3d=False):



        job=section_states['three'];event=cancel_events['three']



        if job['running']:return 'Image to 3D already has a running or queued task.'



        if self._native_mesh_runtime('triposf') is None:return 'Connect the local TripoSF runtime first.'



        selected=webview.windows[0].create_file_dialog(webview.FileDialog.OPEN,allow_multiple=False,



                                                        file_types=('3D mesh (*.obj;*.glb;*.stl;*.ply)',))



        if not selected:return ''



        source=Path(selected[0] if isinstance(selected,(list,tuple)) else selected)



        if source.suffix.lower() not in {'.obj','.glb','.stl','.ply'} or not source.is_file():



            return 'Choose a valid OBJ, GLB, STL, or PLY mesh.'



        from mesh_texturing import apply, require_setup



        settings={'use_hi3d':use_hi3d is True}



        require_setup(APP_DIR,settings)



        reference=self._pick_mesh_reference(source) if settings['use_hi3d'] else None



        if settings['use_hi3d'] and reference is None:return 'Canceled.'



        event.clear()



        job.update(result=None,preview_model=None,original_mesh_result=None,retry_image=None,phase='converting',



                   pipeline_units=2 if settings['use_hi3d'] else 1)



        def task():



            try:



                from mesh_output import record



                output=record(self._run_native_mesh('triposf',{'mesh':str(source)},job,event),'TripoSF',app=APP_DIR,reference=reference)



                refined=apply(APP_DIR,output,reference,settings,job,event)



                job.update(result=str(refined),preview_model=str(refined),original_mesh_result=str(output),



                           phase='ready',message='TripoSF reconstruction ready. Review it and choose Save.')



            except Cancelled:job['message']='TripoSF canceled.'



            except Exception as error:job['message']='TripoSF failed: '+str(error)



        gpu_tasks.submit('three','TripoSF mesh reconstruction',task,job,event)



        return 'Added to Tasks.'



    def prepare_image_to_3d(self,model,editor,settings=None):



        from PIL import Image,ImageOps



        from tempfile import TemporaryDirectory



        from reconstruction_reference import PROMPT



        from template_graph import SPLAT_WORKFLOWS



        source=getattr(self,'mesh_image',None)



        if not source or not Path(source).is_file():



            raise ValueError('Choose a reference image first.')



        from mesh_output import _reference_path



        original_color=_reference_path(APP_DIR,source) or Path(source)



        options=dict(settings or {})



        if options.get('multiview'):



            raise ValueError('Use this tool with a single source image.')



        if not any(row['id']==editor and row['installed'] for row in self.reconstruction_image_models()):



            raise ValueError('Choose an installed image editing model.')



        three=section_states['three'];image=section_states['image'];event=cancel_events['three']



        label=getattr(self,'mesh_description',None) or Path(source).stem



        with gpu_tasks.condition:



            if three['running'] or image['running']:



                raise ValueError('Wait for the current image or 3D task to finish.')



            with TemporaryDirectory(prefix='studio-reference-') as directory:



                prepared=Path(directory)/'reference.png'



                size=1024 if editor.startswith('template-pixel-image-klein') else 768



                with Image.open(source) as original:



                    subject=ImageOps.contain(ImageOps.exif_transpose(original).convert('RGBA'),



                                             (int(size*.88),int(size*.88)),Image.Resampling.LANCZOS)



                canvas=Image.new('RGB',(size,size),'#e6e6e6')



                canvas.paste(subject,((size-subject.width)//2,(size-subject.height)//2),subject.getchannel('A'))



                canvas.save(prepared)



                message=self._image_edit(editor,PROMPT,prepared,{'resolution':size,'preset':'Quality'})



            if message!='Added to Tasks.':



                raise ValueError(message)



            record=next(row for row in reversed(gpu_tasks.records) if row['state'] is image)



            event.clear()



            three.update(running=True,queued=False,started_at=time.time(),finished_at=0,



                         preparing_reference=True,overall_percent=None,stage_percent=None,result=None,preview_model=None,



                         generation_stage='Editing reference image',message='Editing the source image before 3D generation…',



                         prompt_id=None,generation_detail='')



        def continue_generation():



            try:



                while record['status'] in {'queued','running'} or image.get('running') and record['state'] is image:



                    if event.wait(.25):raise Cancelled()



                if event.is_set():raise Cancelled()



                edited=record['state'].get('result')



                if record['status']!='finished' or not edited or not Path(edited).is_file():



                    raise RuntimeError(record['state'].get('message') or 'Image editing returned no result.')



                with gpu_tasks.condition:



                    if event.is_set():raise Cancelled()



                    three.update(running=False,preparing_reference=False)



                    if str(model).startswith('template-') and model not in SPLAT_WORKFLOWS:



                        entry=self._templates().get(model)



                        if entry['category']!='3D':raise ValueError('Choose an image-to-3D workflow.')



                        response=self._templates().start(model,label,options,three,event,'three',reference_path=edited,color_source=original_color)



                    else:



                        response=self._image_to_3d(model,True,'image',None,options,source_override=(str(edited),label),color_source=original_color)



                    if not three['running']:raise RuntimeError(response)



            except Exception as error:



                three.update(running=False,preparing_reference=False,finished_at=time.time(),



                             message='3D generation canceled.' if event.is_set() else 'Reference preparation failed: '+str(error))



        self.reference_edit_record=record



        threading.Thread(target=continue_generation,daemon=True).start()



        return 'Editing the reference, then generating the selected 3D model.'







    def _production_recipe(self,model,source,settings):



        from production_workflows import plan_3d



        from direct3d_workflow import installed_options



        from mesh_texturing import require_setup, saved_model_settings



        from app_settings import load



        ultra=False



        try:



            candidate=saved_model_settings(APP_DIR,True)



            require_setup(APP_DIR,{**candidate,'use_hi3d':False})



            ultra=candidate['ultratex_backend']



        except (ValueError,OSError):



            pass



        direct=installed_options(APP_DIR)



        if str(settings.get('direct3d_coarse','')).startswith('studio/'):



            direct['coarse'].extend('studio/'+item['id'] for item in self.direct_mesh_sources())



        return plan_3d(self.installed_models('3D',single_view=True),hardware.snapshot(),load(APP_DIR),source,



                       settings,model=model,direct=direct,supra=self.supratex_status()['connected'],ultra=ultra)







    def export_production_recipe(self,recipe):



        if not isinstance(recipe,dict) or recipe.get('version')!=1 or recipe.get('studio')!='3D':



            raise ValueError('Preview a 3D workflow first.')



        destination=webview.windows[0].create_file_dialog(webview.FileDialog.SAVE,save_filename='CreativeStudio-3D.json',file_types=('Workflow recipe (*.json)',))



        if not destination:return False



        path=Path(destination if isinstance(destination,str) else destination[0])



        if path.suffix.lower()!='.json':raise ValueError('Save the recipe as a JSON file.')



        path.write_text(json.dumps(recipe,indent=2),encoding='utf-8')



        return True







    def production_recipe(self,model='auto',settings=None):



        from production_workflows import recent_estimate



        plan,_=self._production_recipe(model,getattr(self,'mesh_image',None),settings or {})



        return {**plan,'estimate':recent_estimate(APP_DIR,plan)}







    def image_to_3d(self, model='pixal', use_uploaded=False, source_section='image', choice_index=None, settings=None,retry=False):



        return self._image_to_3d(model,use_uploaded,source_section,choice_index,settings,retry)



    def _image_to_3d(self, model='pixal', use_uploaded=False, source_section='image', choice_index=None, settings=None,retry=False,source_override=None,color_source=None):



        if settings is None and not use_uploaded:settings=section_states.get(source_section,{}).get('settings',{})



        job_key='assistant' if source_section=='assistant' else 'three'



        from gpu_queue import in_image_stage



        if section_states[job_key]['running'] and not in_image_stage(section_states[job_key]):return 'This section already has a running or queued request.'



        if (settings or {}).get('use_paint'):
            from paint_windows import MESH_MODELS
            if model not in MESH_MODELS or (settings or {}).get('adaptive_workflow'):
                raise ValueError('Select a compatible mesh model explicitly and turn off adaptive workflow for Paint 2.1.')
            from mesh_texturing import require_setup as check_texture
            check_texture(APP_DIR,settings)
        if (settings or {}).get('use_gameasset_tex'):
            from gameasset_tex import MESH_MODELS
            if model not in MESH_MODELS or (settings or {}).get('adaptive_workflow'):
                raise ValueError('Choose a compatible explicit mesh model and turn off adaptive workflow for GameAsset-Tex.')
        if model=='flat-cutout':



            if source_override is None:raise ValueError('Attach an image for the flat cutout.')



            from flat_cutout import prompt_options



            return self._flat_cutout_queue(source_override[0],{**(settings or {}),**prompt_options(source_override[1])})



        from template_graph import SPLAT_WORKFLOWS



        if model not in (*SPLAT_WORKFLOWS,'cas4','blip512','blip1024','auto','pixal','trellis','pixal-gguf','trellis-gguf','trellis-v1','step1x-3d','hy3d20','hy3d21','hy3dmv','hy3dmvturbo','direct3d-v3') and not str(model).startswith('catalog:'):



            return 'Choose an installed 3D model.'



        job_key='assistant' if source_section=='assistant' else 'three'



        if source_override is not None:



            source, description=source_override



        elif retry:



            previous=section_states[job_key];source=previous.get('retry_image');settings=previous.get('retry_settings',{});description=previous.get('retry_description','3d-model')



        elif source_section=='assistant':



            choices=section_states['assistant'].get('choices',[])



            if not isinstance(choice_index,int) or not 0<=choice_index<len(choices):return 'Choose one of the generated images.'



            source=choices[choice_index]['path']



        else:source=getattr(self,'mesh_image',None) if use_uploaded else section_states['image'].get('result')



        if not source or not Path(source).is_file():return 'Generate or choose an image first.'



        if retry and source_override is None:



            color_source=previous.get('retry_color')



        color_source=str(color_source or source)



        if not Path(color_source).is_file():



            raise ValueError('Restore the original color image before retrying this model.')



        plan=None



        settings=dict(settings or {})



        if model in ('cas4','blip512','blip1024'):



            from shape_engine import NAMES,generate



            if model.startswith('blip') and settings.get('noncommercial_confirmed') is not True:



                raise ValueError('Confirm non-commercial BLIP use before generation.')



            job,event=section_states[job_key],cancel_events[job_key]



            if not in_image_stage(job):event.clear()



            job.update(result=None,preview_model=None,phase='converting',kind='model')



            def build_shape():



                self._prepare_heavy_mesh(job,event)



                generate(APP_DIR,model,[source],settings,job,event)



            gpu_tasks.submit(job_key,NAMES[model],build_shape,job,event)



            return 'Added to Tasks.'



        if model=='auto' or settings.get('adaptive_workflow') is True:



            if settings.get('multiview'):



                raise ValueError('Choose a dedicated multiview workflow for several references.')



            plan,settings=self._production_recipe(model,source,settings)



            if Path(color_source)!=Path(source):



                plan['notes'].append('The edited image guides geometry. Texturing uses the original color image.')



            model=plan['model']



            settings['adaptive_workflow']=True



        if model=='direct3d-v3':



            from direct3d_workflow import generate, installed_options, runtime_ready



            settings=dict(settings or {})



            if settings.get('use_paint'):
                settings['direct3d_texture']='none'
            if 'direct3d_clay' not in settings:



                settings['direct3d_clay']=installed_options(APP_DIR)['clay']



            if not runtime_ready(APP_DIR):return 'Install Direct3D V3 before generating.'



            if settings.get('direct3d_texture')=='supratex' and not self.supratex_status()['connected']:



                return 'Install or connect SUPRA-Tex before choosing that texture engine.'



            from mesh_output import subject_name as direct_subject



            title=description if source_override is not None or retry else getattr(self,'mesh_description',None) or Path(source).stem



            job,event=section_states[job_key],cancel_events[job_key]



            event.clear()



            def start_direct():



                job.update(running=True,result=None,preview_model=None,retry_image=source,retry_model=model,



                       retry_description=title,retry_color=color_source,retry_settings=settings,production_plan=plan,production_measurements=None,



                       pipeline_units=1+int(settings.get('direct3d_clay',True) is True)+int(settings.get('direct3d_texture')=='supratex')+int(settings.get('use_paint') is True))



            def task(starting_mesh=None,event=event):



                nonlocal title



                from direct3d_runtime import release_pixel



                if not retry:



                    job.update(message='Naming the reference')



                    title=direct_subject(color_source or source,title)



                    job.update(retry_description=title)



                self._prepare_heavy_mesh(job,event)



                def prepare_engine():



                    # Avoid reusing the previous image editor's quantized GPU allocations for Qwen clay.



                    if settings.get('direct3d_clay'):



                        from direct3d_runtime import idle



                        from job_control import stop_process



                        with service_start_lock:



                            proc=service_processes.get(8188)



                            if proc is not None and proc.poll() is None and idle('http://127.0.0.1:8188'):



                                job.update(message='Starting a fresh clay engine after image editing')



                                stop_process(proc)



                                proc.wait(timeout=15)



                    if settings.get('direct3d_clay'):



                        from direct3d_runtime import commit_free



                        free=commit_free()



                        if free<30:



                            raise RuntimeError(f'Only {free:.1f} GiB of Windows virtual memory available. Close heavy apps or uncheck the gray clay step before retrying. The reference is saved.')



                    ready_engine(8188,job_key,event=event)



                output=generate(APP_DIR,source,title,settings,job,event,name_asset,prepare_engine,color_source=color_source,starting_mesh=starting_mesh)



                if settings.get('use_paint'):
                    from mesh_texturing import apply
                    from mesh_output import record
                    output=record(apply(APP_DIR,output,color_source,settings,job,event),'Direct3D V3',app=APP_DIR,reference=color_source)
                if plan and plan['output_profile']=='printing':



                    from generation_records import link_mesh_variant



                    from mesh_service import finish_mesh



                    from mesh_output import record



                    variant=finish_mesh(APP_DIR,output,{**settings,'simplify_print_mesh':True},event,job)



                    output=record(link_mesh_variant(APP_DIR,variant,output),'Direct3D V3',app=APP_DIR,reference=color_source)



                job.update(result=str(output),preview_model=str(output),kind='model',url=Path(output).relative_to(APP_DIR).as_posix(),message='Direct3D model ready.')



            chosen=settings.get('direct3d_coarse','')



            if chosen.startswith('studio/'):



                from gpu_queue import mesh_continuation



                key=chosen[7:]



                if key not in {r['id'] for r in self.direct_mesh_sources()}:



                    raise ValueError('Install a compatible image-to-mesh model first.')



                def finish(mesh,active_event):



                    start_direct()



                    job.update(result=str(mesh),preview_model=str(mesh),phase='converting')



                    task(mesh,active_event)



                token=mesh_continuation.set((job,finish))



                try:



                    base_options={'single_view':True,'preset':settings.get('preset','Balanced'),



                                  'triposplat':{'extract_mesh':True}}



                    from shape_engine import NAMES,generate as shape_generate



                    if key in NAMES:



                        if key.startswith('blip') and settings.get('noncommercial_confirmed') is not True:



                            raise ValueError('Confirm non-commercial BLIP use before continuing.')



                        base_options['shape_geometry']=key=='blip1024'



                        job.update(kind='model',production_plan=None,retry_image=None,phase='converting')



                        gpu_tasks.submit(job_key,NAMES[key],lambda:shape_generate(APP_DIR,key,[source],base_options,job,event),job,event)



                        return 'Added to Tasks.'



                    return self._image_to_3d(key,False,source_section,choice_index,base_options,



                                             source_override=(source,title),color_source=color_source)



                finally:



                    mesh_continuation.reset(token)



            start_direct()



            gpu_tasks.submit(job_key,'Direct3D V3',task,job,event)



            return 'Added to Tasks.'



        from mesh_texturing import extra_stages, require_setup



        if extra_stages(settings):



            require_setup(APP_DIR,settings)



        if not retry and source_override is None:description=(getattr(self,'mesh_description',None) or Path(source).stem) if use_uploaded else section_states[source_section].get('request',Path(source).stem)



        views=dict(section_states[job_key].get('retry_views',{})) if retry else dict(getattr(self,'mesh_views',{})) if use_uploaded and model in MULTIVIEW_MINIMUM and not (settings or {}).get('single_view') else {'front':source}



        views['front']=source



        if (use_uploaded or retry) and (settings or {}).get('multiview'):



            minimum=MULTIVIEW_MINIMUM.get(model)



            if minimum is None:return 'Choose a model that supports multiview.'



            if len(views)<minimum:



                return 'Add front, left, back, and right images for Pixal3D.' if minimum==4 else 'Add a front image and at least one other angle.'



        if model=='pixal' and len(views)>1 and len(views)!=4:return 'Pixal multiview needs front, left, back and right. Add the missing angles or remove the extra views to use one image.'



        if model in SPLAT_WORKFLOWS:



            job=section_states[job_key]



            if job.get('running') and not in_image_stage(job):



                return 'A 3D task is already running.'



            job.update(image=source,preview_model=None,retry_image=source,retry_color=color_source,retry_model=model,production_plan=None,production_measurements=None,



                       retry_views=views,retry_description=description,retry_settings=settings or {})



            return self._templates().start(model,description,settings,job,cancel_events[job_key],



                                           job_key,keep_inputs=True,reference_path=source,color_source=color_source)



        if model in {'trellis-v1','step1x-3d'} and self._native_mesh_runtime(model) is None:



            return 'Connect the local model runtime before generating.'



        if model in {'pixal-gguf','trellis-gguf'}:



            settings=settings or {}



            from quality_presets import pick



            options={'model':model,'name':description,'auto_name':True,'input_mode':'multi' if len(views)>1 else 'single',



                     'texture':bool(settings.get('use_ultratex')),'use_hi3d':bool(settings.get('use_hi3d')),



                     'use_gameasset_tex':settings.get('use_gameasset_tex') is True,'use_supratex':settings.get('use_supratex') is True,'use_paint':settings.get('use_paint') is True,'paint_terms':settings.get('paint_terms') is True,



                     'texture_front':settings.get('texture_front',0),'texture_matte':settings.get('texture_matte',False) is True,



                     'ultratex_view_resolution':settings.get('ultratex_view_resolution'),



                     'texture_backend':settings.get('ultratex_backend','gguf'),



                     'views':settings.get('ultratex_views',6),'resolution':settings.get('ultratex_resolution',1024),



                     'steps':settings.get('ultratex_steps',25),



                     'mesh_steps':settings.get('mesh_sampling_steps') or pick(settings.get('preset'),6,16,28),



                      'mesh_preset':settings.get('preset','Balanced'),



                     'mesh_resolution':settings.get('mesh_resolution','512'),'production_plan':plan,



                     'retry_settings':settings,



                     **{key:settings[key] for key in ('optimize_for_3d_printing','print_target_triangles','supratex_size','supratex_max_faces','supratex_seed','supratex_finish','supratex_orientation') if key in settings}}



            response=self._pixel().start(options,source_paths=views,color_source=color_source,job_state=section_states[job_key],



                                         cancel_event=cancel_events[job_key],queue_key=job_key)



            return response



        if str(model).startswith('catalog:'):



            return self._catalog().generate(model[8:],description,(settings or {}).get('preset','Balanced'),False,None,section_states[job_key],settings={**(settings or {}),'views':views,'image':source},event_override=cancel_events[job_key] if in_image_stage(section_states[job_key]) else None)



        cached=APP_DIR/'generated/inputs'/('retry-'+uuid.uuid4().hex+Path(source).suffix);cached.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,cached);source=str(cached)



        cancel_events[job_key].clear();job=section_states[job_key];job.update(running=True,chosen_index=choice_index,phase='converting',prompt_id=None,port=8188,message='Generating 3D from your image…',image=source,result=None,preview_model=None,started_at=time.time(),finished_at=0,retry_image=source,retry_views=views,retry_model=model,retry_settings=settings or {},retry_description=description,original_mesh_result=None,pipeline_units=1+extra_stages(settings))



        job.update(production_plan=plan,production_measurements=None,retry_color=color_source)



        def task():



            from mesh_output import generator_label, record, subject_name



            generator=generator_label(model,len(views)>1)



            progress=None



            try:



                if model in {'trellis-v1','step1x-3d'}:



                    from multiview_inputs import ORDER



                    from quality_presets import pick



                    options=settings or {}



                    preset=options.get('preset','Balanced')



                    default_steps=pick(preset,8,16,28) if model=='trellis-v1' else pick(preset,20,35,50)



                    payload={'images':[str(Path(views[view]).resolve()) for view in ORDER if view in views] if model=='trellis-v1' else [source],



                             'steps':max(len(views),min(50,int(options.get('mesh_sampling_steps') or default_steps))),



                             'preset':preset,



                             'seed':int(options.get('seed') or 42),'model':'microsoft/TRELLIS-image-large'}



                    artifact=self._run_native_mesh(model,payload,job,cancel_events[job_key])



                    from output_names import filename



                    named=artifact.with_name(filename(subject_name(source,description),artifact.suffix))



                    artifact=record(artifact.rename(named),generator,app=APP_DIR,reference=color_source)



                    from mesh_texturing import apply as texture_mesh



                    from mesh_service import finish_mesh



                    job['original_mesh_result']=str(artifact)



                    artifact=texture_mesh(APP_DIR,artifact,color_source,settings,job,cancel_events[job_key])



                    artifact=finish_mesh(APP_DIR,artifact,settings,cancel_events[job_key],job)



                    record(artifact,generator,app=APP_DIR,reference=color_source)



                    job.update(result=str(artifact),preview_model=str(artifact),phase='ready',message='3D model ready. Review it and choose Save.')



                    return



                ready_engine(8188,job_key)



                progress=Progress(job)



                job['message']='Generating the 3D model on your GPU...'



                base=root/'ComfyUI_windows_portable/ComfyUI';target='rig-input-'+uuid.uuid4().hex+Path(source).suffix



                (base/'input').mkdir(parents=True,exist_ok=True)



                shutil.copy2(source,base/'input'/target)



                if model.startswith('hy3d'):



                    copied={}



                    for view,path in views.items():



                        filename='view-'+uuid.uuid4().hex+Path(path).suffix;shutil.copy2(path,base/'input'/filename);copied[view]=filename



                    graph=build_hunyuan(copied,model,settings or {})



                elif model=='pixal' and len(views)==4:



                    from multiview_inputs import compose,ORDER



                    sheet=compose([views[v] for v in ORDER],base/'input')



                    templates=self._templates()



                    entry=templates.get(PIXAL_MULTIVIEW_TEMPLATE)



                    field=next(f for f in templates.fields(entry['id']) if f['kind']=='image' and not f.get('view'))



                    graph=templates.graph(entry,settings=settings,uploaded={field['id']:sheet.name})



                else:graph=build_3d(target,model=model,settings={'_preset':(settings or {}).get('preset','Balanced'),**(settings or {}).get('mesh',{})})



                from workflow_editor import updated_graph



                graph=updated_graph(APP_DIR,model,graph)



                from gpu_distribution import configure_sampling



                graph = configure_sampling(APP_DIR, graph)



                progress.set_graph(graph)



                r=requests.post('http://127.0.0.1:8188/prompt',json={'prompt':graph,'client_id':progress.client},timeout=60)



                if not r.ok:



                    raise RuntimeError('ComfyUI rejected the 3D workflow. '+r.text[:1800])



                payload=r.json()



                if payload.get('node_errors'):raise RuntimeError(str(payload['node_errors'])[:1000])



                prompt_id=payload['prompt_id'];job['prompt_id']=prompt_id;deadline=time.monotonic()+1800



                while time.monotonic()<deadline:



                    check_cancel(job_key)



                    time.sleep(2);r=requests.get('http://127.0.0.1:8188/history/'+prompt_id,timeout=20);r.raise_for_status();history=r.json().get(prompt_id)



                    if not history:continue



                    if history.get('status',{}).get('status_str')=='error':raise RuntimeError(comfy_failure(history))



                    from workspace_assets import find_model



                    artifact=find_model(history.get('outputs',{}),base/'output')



                    if not artifact:raise RuntimeError('The workflow did not export a 3D model')



                    artifact=record(name_asset(artifact,subject_name(source,description)),generator,app=APP_DIR,reference=color_source)



                    if extra_stages(settings):



                        progress.close()



                        progress=None



                    from mesh_service import finish_mesh



                    job['original_mesh_result']=str(artifact)



                    from mesh_texturing import apply as texture_mesh



                    artifact=texture_mesh(APP_DIR,artifact,color_source,settings,job,cancel_events[job_key])



                    artifact=finish_mesh(APP_DIR,artifact,settings,cancel_events[job_key],job)



                    record(artifact,generator,app=APP_DIR,reference=color_source)



                    job.update(result=str(artifact),preview_model=str(artifact),image=None,choices=[],phase='ready',message='3D model ready. Review it and choose Save.')



                    break



                else:raise TimeoutError('3D generation exceeded 30 minutes')



            except Cancelled:job['message']='3D generation canceled.'



            except Exception as error:job['message']='3D generation failed: '+str(error)



            finally:



                if progress:progress.close()



                job.update(running=False,finished_at=time.time())



        gpu_tasks.submit(job_key,'Image to 3D',task,job,cancel_events[job_key])



        return 'Generating 3D from your image…'



    def flat_cutout_upload(self,name,data_url):



        from base64 import b64decode



        from image_inputs import normalize



        if section_states['three'].get('running'):raise ValueError('Finish or cancel the current 3D task before changing its source.')



        if not isinstance(data_url,str) or len(data_url)>140_000_000 or ',' not in data_url:



            raise ValueError('Choose an image smaller than 100 MB.')



        source,info=normalize(b64decode(data_url.split(',',1)[1],validate=True),APP_DIR/'generated/inputs',name)



        self.flat_source=source



        self.flat_original_source=source



        return info







    def flat_cutout_remove_background(self,method='plain',settings=None):



        from flat_cutout import options, remove_plain_background



        if method not in {'plain','ai'}:raise ValueError('Choose a background removal method.')



        source=getattr(self,'flat_original_source',None) or getattr(self,'flat_source',None)



        if source is None:raise ValueError('Choose an image first.')



        source=Path(source).resolve()



        if not source.is_file() or not source.is_relative_to((APP_DIR/'generated').resolve()):raise ValueError('Choose an image first.')



        values=options(settings)



        base=root/'ComfyUI_windows_portable/ComfyUI'



        if method=='ai' and not (base/'models/background_removal/birefnet.safetensors').is_file():



            raise ValueError('AI subject removal needs BiRefNet. Install the shared image/3D components in Manage Models.')



        state=section_states['three'];event=cancel_events['three']



        with gpu_tasks.condition:



            if state.get('running'):return 'Wait for the current 3D task to finish.'



            event.clear();state.clear()



            state.update(running=True,tool='flat-background',result=None,preview_model=None,started_at=0,finished_at=0,



                         flat_source=str(source),flat_original_source=str(source),message='Removing the background...',generation_stage='Removing background')



            def task():



                if method=='ai':



                    from image_edit import remove_background, open_edit_image



                    ready_engine(8188,'three')



                    output=remove_background(base,open_edit_image(source.read_bytes()),state,event)



                else:output=remove_plain_background(source,values,event)



                if event.is_set():raise Cancelled()



                target=APP_DIR/'generated/inputs'/('cutout-transparent-'+uuid.uuid4().hex+'.png')



                output.save(target)



                self.flat_source=target



                state.update(result=str(target),flat_source=str(target),message='Background removed. The transparent image is ready for the cutout.')



            gpu_tasks.submit('three','Remove cutout background',task,state,event,resource='gpu' if method=='ai' else 'cpu')



        return 'Added to Tasks.'







    def flat_cutout_restore_image(self):



        if section_states['three'].get('running'):raise ValueError('Wait for the current task to finish.')



        source=getattr(self,'flat_original_source',None) or section_states['three'].get('flat_original_source')



        if not source or not Path(source).is_file():raise ValueError('The original image is unavailable. Choose the image again.')



        self.flat_source=Path(source)



        section_states['three']['flat_source']=str(source)



        if section_states['three'].get('tool')=='flat-background':section_states['three']['result']=None



        return self.flat_cutout_info()







    def _flat_cutout_queue(self,source,settings):



        from flat_cutout import build, options



        from manual_rig import find_blender



        if find_blender() is None:raise ValueError('Install the Blender mesh runtime from Install / Repair first.')



        values=options(settings)



        source=Path(source).resolve()



        if not source.is_file() or not source.is_relative_to((APP_DIR/'generated').resolve()):



            raise ValueError('Choose an image for the flat cutout first.')



        state=section_states['three'];event=cancel_events['three']



        with gpu_tasks.condition:



            if state.get('running') or any(r['key']=='three' and r['status'] in {'queued','running'} for r in gpu_tasks.records):



                return 'Wait for the current 3D task to finish.'



            event.clear()



            state.clear();state.update(running=True,tool='flat-cutout',result=None,preview_model=None,flat_source=str(source),flat_original_source=str(getattr(self,'flat_original_source',source)),



                                      message='Preparing colored flat cutout...',started_at=0,finished_at=0)



            def task():build(APP_DIR,source,values,event,state)



            gpu_tasks.submit('three','Colored flat 3D cutout',task,state,event,resource='cpu')



        return 'Added to Tasks.'







    def flat_cutout_start(self,settings=None):



        if not getattr(self,'flat_source',None):raise ValueError('Choose an image first.')



        return self._flat_cutout_queue(self.flat_source,settings or {})







    def layered_relief_start(self,settings=None):



        from layered_relief import build



        source=getattr(self,'flat_source',None)



        if source is None:raise ValueError('Choose an image first.')



        state=section_states['three'];event=cancel_events['three']



        with gpu_tasks.condition:



            if state.get('running'):return 'Wait for the current 3D task to finish.'



            event.clear();state.clear()



            state.update(running=True,tool='layered-relief',result=None,preview_model=None,started_at=0,finished_at=0,



                         flat_source=str(source),flat_original_source=str(getattr(self,'flat_original_source',source)),



                         message='Planning the layered color print...')



            def task():build(APP_DIR,source,settings or {},event,state)



            gpu_tasks.submit('three','Automatic layered color print',task,state,event,resource='cpu')



        return 'Added to Tasks.'







    def flat_cutout_info(self):



        from manual_rig import find_blender



        from urllib.parse import quote



        saved=section_states['three']



        source=getattr(self,'flat_source',None) or saved.get('flat_source')



        original=getattr(self,'flat_original_source',None) or saved.get('flat_original_source')



        if original and Path(original).is_file():self.flat_original_source=Path(original)



        info={'runtime_ready':find_blender() is not None,'image':None,'has_original':bool(original)}



        if source and Path(source).is_file() and Path(source).resolve().is_relative_to((APP_DIR/'generated').resolve()):



            self.flat_source=Path(source)



            info['image']={'url':quote(Path(source).resolve().relative_to(APP_DIR.resolve()).as_posix())}



            info['source_id']=Path(source).name



            from PIL import Image



            with Image.open(source) as image:



                bounds=image.convert('RGBA').getchannel('A').getbbox() or (0,0,*image.size)



                info['aspect_ratio']=(bounds[2]-bounds[0])/max(1,bounds[3]-bounds[1])



                info['transparent']=image.convert('RGBA').getchannel('A').getextrema()[0]<255



        result=saved.get('print_source') or saved.get('result')



        if result and Path(result).is_file() and Path(result).resolve().is_relative_to(APP_DIR.resolve()):



            result=Path(result).resolve()



            info['artwork_model_url']=quote(result.relative_to(APP_DIR.resolve()).as_posix())



            printable=result.parent/'print-export/Print-preview.glb'



            if printable.is_file():info['print_preview_url']=quote(printable.relative_to(APP_DIR.resolve()).as_posix())



            if saved.pop('print_restore_settings',False):



                for config_name in ('cutout.json','layered-print.json'):



                    config_path=result.parent/config_name



                    if config_path.is_file():



                        config=json.loads(config_path.read_text(encoding='utf-8'));info['restore_settings']=config.get('settings',{})



                        break



        return info







    def flat_cutout_status(self):



        from task_timing import snapshot



        state=section_states['three']



        return {**snapshot(state),'source_id':Path(state['flat_source']).name if state.get('flat_source') else ''} if state.get('tool') in {'flat-cutout','flat-background','layered-relief'} else {'running':False,'message':'Choose an image to begin.'}







    def print_export_start(self,selected):



        from print_export import CHOICES,save



        owner=section_states['three'];source=owner.get('print_source') or owner.get('result')



        if owner.get('running') or not source:raise ValueError('Finish creating the print first.')



        if not isinstance(selected,list) or not selected or len(selected)>len(CHOICES) or any(key not in CHOICES for key in selected):raise ValueError('Choose at least one export item.')



        if getattr(self,'print_export_job',{}).get('running'):return 'An export is already in progress.'



        source=Path(source).resolve()



        if not source.is_relative_to((APP_DIR/'generated').resolve()) or not source.is_file():raise ValueError('Choose a generated print.')



        extensions={'3mf':'.3mf','stl':'.stl','glb':'.glb','artwork':'.png','palette':'.png','settings':'.json','plan':'.txt','parts':'.zip'}



        extension=extensions[selected[0]] if len(selected)==1 else '.zip'



        if selected==['artwork']:



            config=source.parent/'cutout.json'



            if config.is_file():extension=Path(json.loads(config.read_text(encoding='utf-8'))['image']).suffix



        selected_path=webview.windows[0].create_file_dialog(webview.FileDialog.SAVE,directory=str(downloads()),save_filename='Creative-Studio-Print'+extension,file_types=('Export (*'+extension+')',))



        if not selected_path:return 'Export canceled.'



        target=Path(selected_path[0] if isinstance(selected_path,(list,tuple)) else selected_path).with_suffix(extension)



        if target.resolve().is_relative_to(source.parent):raise ValueError('Save outside the generated source folder to preserve your originals.')



        self.print_export_event=threading.Event();job=self.print_export_job={'running':True,'message':'Preparing selected print files...','started_at':0,'finished_at':0}



        def task():



            path=save(APP_DIR,source,selected,target,self.print_export_event)



            job.update(result=path,message='Exported to '+path)



        gpu_tasks.submit('print-export','Export print files',task,job,self.print_export_event,resource='cpu')



        return 'Preparing export...'



    def print_select_output(self,address):



        if section_states['three'].get('running'):raise ValueError('Finish the current 3D task first.')



        source=self._generated_asset(address);folder=source.parent



        if folder.name=='print-export':folder=folder.parent;source=folder/'flat-cutout.glb'



        flat=folder/'cutout.json';layered=folder/'layered-print.json'



        if flat.is_file():



            config=json.loads(flat.read_text(encoding='utf-8'));image=config['image'];kind='flat-cutout'



        elif layered.is_file():



            config=json.loads(layered.read_text(encoding='utf-8'));kind='layered-relief'



            from mesh_output import saved_reference



            image=config.get('source_image') or saved_reference(APP_DIR,source)



        else:raise ValueError('This is not a flat cutout or layered print output.')



        if not image or not Path(image).is_file():raise ValueError('The source artwork is unavailable. Choose it again in 3D Studio.')



        self.flat_source=self.flat_original_source=Path(image)



        section_states['three'].clear();section_states['three'].update(running=False,tool=kind,result=str(source),preview_model=str(source),print_source=str(source),flat_source=str(image),flat_original_source=str(image),print_restore_settings=True,message='Saved print loaded. Export to keep its solid color parts.')



        plan=folder/'Color-change-plan.txt'



        if plan.is_file():section_states['three']['filament_plan']=plan.read_text(encoding='utf-8')



        return kind



    def print_export_status(self):



        from task_timing import snapshot



        return snapshot(getattr(self,'print_export_job',{'running':False,'message':''}))



    def print_export_cancel(self):



        if hasattr(self,'print_export_event'):self.print_export_event.set();gpu_tasks.cancel_queued('print-export')



        return 'Export cancellation requested.'







    def flat_cutout_cancel(self):



        if section_states['three'].get('tool') not in {'flat-cutout','flat-background','layered-relief'}:return 'No active flat cutout.'



        cancel_events['three'].set();gpu_tasks.cancel_queued('three')



        return 'Cancel requested.'







    def save_result(self, section='assistant'):



        assistant_state=section_states.get(section,section_states['assistant'])



        source=assistant_state.get('result')



        if not source or not Path(source).is_file():



            return 'There is no completed result to save yet.'



        destination=webview.windows[0].create_file_dialog(webview.FileDialog.SAVE,directory=str(downloads()),save_filename=export_name(source))



        if not destination:



            return 'Save cancelled.'



        if isinstance(destination,(tuple,list)):



            destination=destination[0]



        if Path(destination).resolve()!=Path(source).resolve():



            shutil.copy2(source,destination)



        return 'Saved to '+str(destination)



    def rig_result(self):



        return self._rig().auto()



    def manual_rig(self):



        return 'Use the Rigging section to mark joints and bind without opening Blender.'



    def check_sections(self):



        from manual_rig import find_blender



        checks=[]



        checks.append({'section':'Voice','engine':'voice','message':'Voice runtime available.' if voice_python().is_file() else 'Install the voice runtime and choose a voice model.'})



        from runtime_setup import music_runtime_ready



        checks.append({'section':'Music','engine':'music','message':'Music runtime available.' if music_runtime_ready(root/'ACE-Step-1.5-main') else 'Install or repair the music runtime, then choose a model.'})



        for name,port,engine in [('Images and 3D',8188,'comfy'),('Creative assistant',11435,'llm')]:



            try:



                with socket.create_connection(('127.0.0.1',port),timeout=1): pass



                message='Local engine is running.'



            except OSError:message='Engine starts when needed. Install its runtime if this is a new PC.'



            checks.append({'section':name,'engine':engine,'message':message})



        checks.append({'section':'Manual rigging','engine':'manual','message':'Background binding runtime found.' if find_blender() else 'Install the background binding runtime.'})



        checks.append({'section':'AI rigging','engine':'rigging','message':'UniRig installed and CUDA pipeline tested.' if self._rig().state['ai_ready'] else 'Choose UniRig in the model library to download its weights and runtime.'})



        checks.append({'section':'3D preview','message':'Renderer installed.' if (APP_DIR/'assets/model-viewer.min.js').is_file() else 'Renderer is not installed.'})



        return checks



    def choose_music_reference(self):



        selected=webview.windows[0].create_file_dialog(webview.FileDialog.OPEN,allow_multiple=False,file_types=('Audio (*.wav;*.mp3;*.flac;*.ogg)',))



        self.music_reference=selected[0] if selected else None



        return Path(self.music_reference).name if self.music_reference else 'No reference song selected'



    def clear_music_reference(self):



        self.music_reference=None;return 'No reference song selected'



    def create_music(self, description, duration=30, lyrics='', reference_strength=.2, settings=None):



        assistant_state=section_states['music']



        if assistant_state['running']:



            return 'This section already has a running or queued request.'



        if not description.strip(): return 'Describe the music you want.'



        duration=max(10,min(180,float(duration)))



        cancel_events['music'].clear();assistant_state.update(running=True,started_at=time.time(),finished_at=0,message='Loading the music model...',image=None,result=None,preview_model=None)



        reference=getattr(self,'music_reference',None)



        def task():



            try:



                output=APP_DIR/'generated'/uuid.uuid4().hex



                output.mkdir(parents=True,exist_ok=True)



                import json



                args=[str(root/'ACE-Step-1.5-main/.venv/Scripts/python.exe'),str(APP_DIR/'music_worker.py'),str(root),description,str(duration),lyrics,str(output),reference or '',str(max(0,min(1,float(reference_strength)))),json.dumps(settings or {})]



                from gpu_distribution import primary_cuda_environment



                result=run_job(args,cancel_events['music'],cwd=root/'ACE-Step-1.5-main',env={**os.environ,**primary_cuda_environment(app=APP_DIR)})



                if result.returncode:



                    raise RuntimeError(result.stderr[-1500:])



                files=list(output.rglob('*.wav'))



                if not files: raise RuntimeError('The music generator produced no audio. Open advanced settings to check the model.')



                assistant_state.update(result=str(name_asset(files[0],description,'audio')),message='Music ready. Listen in your audio player or choose Save.')



            except Cancelled:assistant_state['message']='Music generation canceled.'



            except Exception as e:



                assistant_state['message']='Music generation failed: '+str(e)



            finally:



                assistant_state['running']=False



                assistant_state['finished_at']=time.time()



        gpu_tasks.submit('music','Music generation',task,assistant_state,cancel_events['music'])



        return 'Added to Tasks.'



    def preview_info(self, section='assistant'):



        assistant_state=section_states.get(section,section_states['assistant'])



        from urllib.parse import urlencode



        source=assistant_state.get('preview_model') or assistant_state.get('result')



        if not source: return None



        path=Path(source).resolve()



        if path.suffix.lower() in {'.wav','.mp3','.flac'} and path.is_file() and path.stat().st_size<=100_000_000:



            import base64,mimetypes



            mime=mimetypes.guess_type(path.name)[0] or 'audio/wav'



            return {'name':path.name,'kind':'audio','url':'data:'+mime+';base64,'+base64.b64encode(path.read_bytes()).decode('ascii')}



        from mesh_output import presentation



        app=APP_DIR.resolve()



        if path.is_relative_to(app) and path.is_file():



            from urllib.parse import quote



            from dashboard_outputs import output_kind



            kind={'Gaussian splat':'splat','Image':'image'}.get(output_kind(path),'model')



            return {'name':path.name,**presentation(app,path),'kind':kind,'url':quote(path.relative_to(app).as_posix()),



                    'viewer_installed':(app/'assets/model-viewer.min.js').is_file()}



        base=(root/'ComfyUI_windows_portable/ComfyUI/output').resolve()



        if not path.is_relative_to(base): return {'name':path.name,'kind':'file','url':None}



        relative=path.relative_to(base)



        url='http://127.0.0.1:8188/view?'+urlencode({'filename':path.name,'subfolder':str(relative.parent).replace('\\','/'),'type':'output'})



        return {'name':path.name,'kind':'image' if path.suffix.lower() in {'.png','.jpg','.webp'} else 'model','url':url,



                'viewer_installed':(APP_DIR/'assets/model-viewer.min.js').is_file()}



    def choose_reference(self, transcription_model='whisper-tiny-en'):



        selected=webview.windows[0].create_file_dialog(webview.FileDialog.OPEN,allow_multiple=False,file_types=('Audio (*.wav;*.mp3;*.flac)',))



        if selected:



            self.reference=selected[0]



            self.transcribe_reference(transcription_model)



        reference=getattr(self,'reference',None)



        return Path(reference).name if reference else 'No reference selected'



    def chat_pick_voice_reference(self,kind='chat',preferred=None):



        service=self._chat(kind)



        conversation=service.active



        selected=webview.windows[0].create_file_dialog(webview.FileDialog.OPEN,allow_multiple=False,



                                                       file_types=('Audio (*.wav;*.mp3;*.flac)',))



        if not selected:return None



        clip=Path(selected[0])



        if not clip.is_file() or clip.suffix.lower() not in {'.wav','.mp3','.flac'}:



            raise ValueError('Choose a WAV, MP3, or FLAC reference recording.')



        return self._prepare_chat_voice_reference(service,conversation,str(clip),preferred)







    def chat_use_voice_attachment(self, ident, kind='chat', preferred=None, conversation=None, local_only=False):



        service=self._chat(kind)



        with service.lock:



            if conversation is not None and conversation!=service.active:



                raise ValueError('Open the chat that owns the reference attachment.')



            last=next((message for message in reversed(service.messages) if message['role']=='user'),{})



            row=next((item for item in last.get('attachment_data',[]) if item['id']==ident),None)



            row=service.attachments.get(ident) or row



            if not row or row['kind'] not in {'audio','video'}:



                raise ValueError('Attach an audio or video recording in this chat first.')



            return self._prepare_chat_voice_reference(service,service.active,row,preferred,local_only=local_only)







    def _prepare_chat_voice_reference(self,service,conversation,clip,preferred,local_only=False):



        with service.lock:



            if conversation!=service.active:raise ValueError('Open the original chat to choose its reference voice.')



            previous=getattr(service,'voice_reference',None)



            if previous and previous['running']:raise ValueError('Wait for the current reference transcription to finish.')



            model='faster-whisper-turbo'



            from adapters import runtime_python



            catalog=self._catalog()



            if preferred=='whisper-tiny-en' or not runtime_python(root,'faster-whisper').is_file() or not catalog.installed(catalog.get(model)):



                model='whisper-tiny-en'



            if local_only and model!=preferred:raise ValueError('The selected local transcription model is not ready.')
            if local_only and model=='whisper-tiny-en':
                from transcribe_worker import installed
                if not installed(root) or not voice_python().is_file():raise ValueError('Install Whisper Tiny English and its runtime on your PC first.')
            ticket=uuid.uuid4().hex



            reference=service.voice_reference=self._start_reference_transcription((ticket,clip,model),chat=True,local_only=local_only)



            reference['conversation']=conversation



            return self.chat_voice_reference_status(ticket,service.kind)



    def _chat_voice_reference(self,service,ticket):



        reference=getattr(service,'voice_reference',None)



        if not reference or reference['id']!=ticket or reference['conversation']!=service.active:



            raise ValueError('Choose a reference recording in this chat first.')



        return reference



    def chat_voice_reference_status(self,ticket,kind='chat',include_text=False):



        service=self._chat(kind)



        with service.lock:



            reference=self._chat_voice_reference(service,ticket)



            return {'ticket':ticket,'name':reference.get('reference_name') or Path(reference['reference']).name,'running':reference['running'],



                    'ready':not reference['running'] and bool(reference['text']),'message':reference['message'],
                    **({'text':reference['text'][:20000]} if include_text is True and not reference['running'] else {})}



    def reference_transcription_status(self):



        state=getattr(self,'transcription_state',{})



        pending=getattr(self,'pending_transcription',None)



        if pending and state.get('id')!=pending[0]:



            if state.get('running'):



                return {'running':True,'text':'','message':'Waiting for the previous transcription to finish…'}



            state=self._start_reference_transcription(pending)



        return dict(state)



    def transcribe_reference(self, model='whisper-tiny-en'):



        if model not in {'whisper-tiny-en','faster-whisper-turbo'}:



            raise ValueError('Unknown transcription model.')



        reference=getattr(self,'reference',None)



        if not reference:return 'Choose a reference recording first.'



        self.pending_transcription=(uuid.uuid4().hex,reference,model)



        return self.reference_transcription_status()['message']







    def _start_reference_transcription(self, request, *, chat=False, local_only=False):



        ident,reference,model=request



        media=reference if isinstance(reference,dict) else None



        if media is not None:



            reference=str(APP_DIR/'generated/inputs'/('voice-reference-'+ident+'.wav'))



        state={'id':ident,'running':True,'text':'','reference':reference,'model':model,



               'reference_name':media['name'] if media else Path(reference).name}



        if not chat:self.transcription_state=state



        if model=='faster-whisper-turbo':



            from adapters import runtime_python



            catalog=self._catalog()



            entry=catalog.get(model)



            if not catalog.installed(entry):



                state.update(running=False,message='Install Faster-Whisper Large-v3 Turbo to transcribe this reference.')



                return state



            command=[runtime_python(root,'faster-whisper'),APP_DIR/'media_worker.py',catalog.model_path(entry)]



            state['message']='Transcribing locally with Faster-Whisper Large-v3 Turbo…'



        else:



            command=[voice_python(),APP_DIR/'transcribe_worker.py',*(['--local'] if local_only else []),root]



            state['message']='Transcribing locally with Whisper Tiny English.' if local_only else 'Transcribing locally with Whisper Tiny English. First use downloads the model.'



        def task():



            output=APP_DIR/'generated'/('transcript-'+ident+'.txt')



            try:



                output.parent.mkdir(parents=True,exist_ok=True)



                if media is not None:



                    from chat_video import extract_reference_audio



                    state['message']='Extracting and transcribing reference audio…'



                    extract_reference_audio(APP_DIR,media,Path(reference),threading.Event())



                result=run_job([*command,reference,output],threading.Event(),timeout=600)



                if result.returncode:raise RuntimeError(result.stderr[-1200:])



                state.update(text=output.read_text(encoding='utf-8').strip(),message='Reference transcribed. Review the words before generating.')



            except Exception as error:state['message']='Transcription failed: '+str(error)



            finally:



                try:output.unlink(missing_ok=True)



                finally:state['running']=False



        threading.Thread(target=task,daemon=True).start()



        return state



    # Voice Studio's dedicated local interfaces share the existing queue and
    # model manager. Profile and audio access use opaque app-owned tokens.
    def _voice_audio_tools(self):
        from voice_audio_tools import VoiceAudioTools
        if not hasattr(self,'_voice_audio_instance'):self._voice_audio_instance=VoiceAudioTools(APP_DIR)
        return self._voice_audio_instance

    def _voice_studio(self):
        from voice_studio_service import VoiceStudio
        if not hasattr(self,'_voice_studio_instance'):
            self._voice_studio_instance=VoiceStudio(self,APP_DIR,gpu_tasks,section_states,cancel_events,self._voice_audio_tools())
        return self._voice_studio_instance

    def voice_studio_models(self):return self._voice_studio().rows()
    def voice_studio_start(self,request):return self._voice_studio().start(request)
    def voice_studio_status(self):return self._voice_studio().status()
    def voice_studio_cancel(self):return self._voice_studio().cancel()

    def voice_audio_pick(self):
        selected=webview.windows[0].create_file_dialog(webview.FileDialog.OPEN,allow_multiple=False,
            file_types=('Audio (*.wav;*.mp3;*.flac;*.m4a;*.ogg)',))
        return self._voice_audio_tools().import_audio(selected[0]) if selected else None

    def voice_audio_transcribe(self,token):
        """Transcribe only selected, app-owned local audio. No model downloads."""
        from transcribe_worker import installed
        import tempfile
        source=self._voice_audio_tools().resolve_reference(token)
        python=voice_python()
        if not python.is_file() or not installed(root):
            raise RuntimeError('Set up the local Whisper Tiny English transcription model in Voice Studio before using this fallback.')
        area=APP_DIR/'generated';area.mkdir(parents=True,exist_ok=True)
        env={**os.environ,'HF_HUB_OFFLINE':'1','TRANSFORMERS_OFFLINE':'1','HF_DATASETS_OFFLINE':'1','CUDA_VISIBLE_DEVICES':'-1'}
        with tempfile.TemporaryDirectory(prefix='voice-transcript-',dir=area) as folder:
            output=Path(folder)/'transcript.txt'
            result=run_job([python,APP_DIR/'transcribe_worker.py','--local',root,source,output],threading.Event(),timeout=600,env=env)
            if result.returncode or not output.is_file():
                raise RuntimeError('Local transcription failed. Check the Whisper Tiny English setup or type the transcript manually.')
            text=output.read_text(encoding='utf-8').strip()
            if not text:raise ValueError('No speech was recognized. Enter the transcript manually.')
            return {'text':text}

    def voice_audio_profiles(self):return self._voice_audio_tools().profiles()
    def voice_audio_save_profile(self,token,name,transcript='',authorized=False):return self._voice_audio_tools().save_profile(token,name,transcript,authorized)
    def voice_audio_archived_profiles(self):return self._voice_audio_tools().archived_profiles()
    def voice_audio_restore_profile(self,ident):return self._voice_audio_tools().restore_profile(ident)
    def voice_audio_remove_profile(self,ident,approved=False):
        if approved is not True:raise PermissionError('Approve archiving this voice profile first.')
        return self._voice_audio_tools().remove_profile(ident)
    def voice_audio_edit(self,token,settings=None):return self._voice_audio_tools().edit(token,settings)
    def voice_audio_stitch(self,lines,fmt='wav',sample_rate='auto'):return self._voice_audio_tools().stitch(lines,fmt,sample_rate)
    def voice_audio_cancel(self):return self._voice_audio_tools().cancel()
    def voice_audio_register_result(self):
        state=section_states['voice']
        if state.get('running') or not state.get('result'):raise ValueError('No completed voice result is available.')
        return self._voice_audio_tools().register_generated(Path(state['result']))
    def voice_audio_dub_bind(self,token):
        from dubbing import local_file
        source=local_file(self._voice_audio_tools().resolve_reference(token),{'.wav'},512*1024**2)
        key=uuid.uuid4().hex
        with _dub_asset_lock:
            while len(_dub_assets)>=400:_dub_assets.pop(next(iter(_dub_assets)))
            stamp=source.stat();_dub_assets[key]=(source,stamp.st_size,stamp.st_mtime_ns)
        return {'name':source.name,'token':key}

    def voice_audio_timeline_import(self,token,ident,approved=False):
        if approved is not True:raise PermissionError('Approve copying this audio into the selected timeline project.')
        path=self._voice_audio_tools().resolve_reference(token)
        return self._timeline().import_files(ident,[str(path)])

    def voice_audio_export(self,token,fmt='wav'):
        if fmt not in {'wav','mp3','flac','ogg'}:raise ValueError('Choose WAV, MP3, FLAC or OGG.')
        destination=webview.windows[0].create_file_dialog(webview.FileDialog.SAVE,directory=str(downloads()),save_filename='CreativeStudio voice.'+fmt)
        if not destination:return None
        path=Path(destination[0] if isinstance(destination,(tuple,list)) else destination)
        return self._voice_audio_tools().export(token,path,fmt)

    def create_voice(self,text, model_id='voice_qwen', transcript='', instruction='',settings=None,*,reference=None):



        assistant_state=section_states['voice']



        if assistant_state['running']: return 'This section already has a running or queued request.'



        if model_id not in {'voice_qwen','voice_breeze'}: return 'Choose Qwen or Breeze.'



        if model_id=='voice_breeze' and not transcript.strip(): return 'Breeze needs the transcript of your reference recording in settings.'



        if not text.strip(): return 'Enter the words you want spoken.'



        reference=reference or getattr(self,'reference',None)



        if not reference: return 'Choose a reference voice recording first.'



        cancel_events['voice'].clear();assistant_state.update(running=True,started_at=time.time(),finished_at=0,message='Loading voice model...',image=None,result=None,preview_model=None)



        def task():



            try:



                output=APP_DIR/'generated'/('voice-'+uuid.uuid4().hex+'.wav')



                output.parent.mkdir(parents=True,exist_ok=True)



                import json



                from gpu_distribution import light_workload_environment, primary_cuda_environment



                voice_settings=settings or {}



                if voice_settings.get('device')=='cpu':



                    placement={}



                elif model_id=='voice_qwen':



                    placement=light_workload_environment(APP_DIR,minimum_vram=7,state=assistant_state)



                else:



                    placement=primary_cuda_environment(app=APP_DIR)



                metrics_path=output.with_suffix('.metrics.json')
                result=run_job([str(voice_python()),str(APP_DIR/'voice_worker.py'),str(root),text,reference,str(output),model_id,transcript,instruction,json.dumps(voice_settings)],cancel_events['voice'],env={**os.environ,**placement,'STUDIO_METRICS':str(metrics_path)})



                if result.returncode: raise RuntimeError(result.stderr[-1500:])



                if not output.is_file(): raise RuntimeError('No audio was produced.')



                metrics={}
                if metrics_path.is_file():
                    try:metrics=json.loads(metrics_path.read_text(encoding='utf8'))
                    except (OSError,ValueError):pass
                assistant_state.update(result=str(name_asset(output,text,'audio')),message='Speech ready. Choose Save to keep it.',metrics=metrics)



            except Cancelled:assistant_state['message']='Speech generation canceled.'



            except Exception as e: assistant_state['message']='Speech generation failed: '+str(e)



            finally: assistant_state.update(running=False,finished_at=time.time())



        gpu_tasks.submit('voice','Voice generation',task,assistant_state,cancel_events['voice'],resource='cpu' if model_id=='voice_qwen' and (settings or {}).get('device')=='cpu' else 'gpu')



        return 'Added to Tasks.'







def verify_installation():



    from html.parser import HTMLParser







    class ShellAssets(HTMLParser):



        def __init__(self):



            super().__init__()



            self.files = []







        def handle_starttag(self, tag, attributes):



            values = dict(attributes)



            asset = values.get('src') if tag == 'script' else (



                values.get('href') if tag == 'link' and values.get('rel') == 'stylesheet' else None)



            if asset and not asset.startswith(('http:', 'https:', '//')):



                self.files.append(asset.split('?', 1)[0])







    shell = ShellAssets()



    shell.feed((APP_DIR/'index.html').read_text(encoding='utf-8'))



    files = [*shell.files, 'readable.css', 'assets/app-icon.ico', 'assets/runtime-packages.json',



             'splat_viewer.js', 'splat_to_mesh_worker.py', 'reconstruction_reference.py', 'direct3d_workflow.py', 'direct3d_runtime.py', 'production_workflows.py', 'shared_weights.py', 'trellis_native.py', 'comfy_weight_loading.py', 'navigation.js', 'tasks.js', 'workflow_editor.js', 'assets/spark/spark.module.min.js',



             'blender_viewer_drop.py', 'assets/three/examples/jsm/postprocessing/Pass.js',



             'assets/workflows/3d_triposplat_image_to_gaussian_splat.json']



    missing = [name for name in files if not (APP_DIR/name).is_file() or not (APP_DIR/name).stat().st_size]



    if missing:



        raise RuntimeError('Missing application files: '+', '.join(missing))



    from PIL import Image



    with Image.open(APP_DIR/'assets/app-icon.ico') as icon:



        icon.load()



    from runtime_setup import installed_components



    return installed_components(root, APP_DIR)











if __name__ == '__main__':



    if '--verify-installation' in sys.argv:



        import json



        import traceback



        log = APP_DIR/'install-verification.json'



        try:



            components = verify_installation()



            report = {'application_ready': True, 'optional_backends_detected': components}



        except Exception:



            report = {'application_ready': False, 'error': traceback.format_exc()}



        log.write_text(json.dumps(report, indent=2), encoding='utf-8')



        sys.exit(0 if report['application_ready'] else 1)



    if '--fan-boost-worker' in sys.argv:



        from fan_boost import main



        main()



        sys.exit(0)



    if Path(sys.executable).stem.casefold() == 'creativestudio-mcp' or '--mcp' in sys.argv:



        from studio_mcp import serve



        mcp_api=Api();serve(mcp_api._templates(),mcp_api)



        sys.exit(0)



    if Path(sys.executable).stem.casefold() == 'creativestudio-web' or '--web' in sys.argv:



        from studio_web import addresses, serve



        host = '127.0.0.1'



        if '--lan' in sys.argv:



            host = next(iter(addresses()), None)



            if host is None:



                sys.exit('Phone Access requires a connected private IPv4 home interface.')



        hardware.start()



        serve(Api(), APP_DIR, host)



        sys.exit(0)



    from backend_registry import cleanup,register_app



    if getattr(sys, 'frozen', False) and '--cleanup-backends' not in sys.argv:



        import faulthandler



        try:



            (APP_DIR/'logs').mkdir(exist_ok=True)



            crash_log = (APP_DIR/'logs/desktop-crash.log').open('ab')



            faulthandler.enable(crash_log)



        except OSError:



            pass



    if '--cleanup-backends' in sys.argv:



        from app_settings import load



        if load(APP_DIR)['cleanup_backends']:cleanup(APP_DIR)



        sys.exit(0)



    if os.name=='nt' and getattr(sys,'frozen',False):



        from app_settings import load



        if load(APP_DIR)['run_as_administrator'] and '--windows-startup' not in sys.argv:



            import ctypes



            from ctypes import wintypes



            shell=ctypes.WinDLL('shell32',use_last_error=True)



            if not shell.IsUserAnAdmin():



                launch=shell.ShellExecuteW



                launch.argtypes=[wintypes.HWND,wintypes.LPCWSTR,wintypes.LPCWSTR,



                                 wintypes.LPCWSTR,wintypes.LPCWSTR,ctypes.c_int]



                launch.restype=ctypes.c_void_p



                result=launch(None,'runas',sys.executable,subprocess.list2cmdline(sys.argv[1:]),str(APP_DIR),1)



                if result and result>32:



                    sys.exit(0)



    if os.name == 'nt':
        from windows_integration import set_process_identity,ensure_single_instance
        if not ensure_single_instance(activate='--windows-startup' not in sys.argv):sys.exit(0)
        set_process_identity()
    register_app(APP_DIR)
    hardware.start()
    if os.name == 'nt':



        from model_storage import apply_pending,assistant_weights



        apply_pending(APP_DIR)



        # Resolve each group once, after storage initialization. The settings



        # file may have just been restored during an upgrade.



        from model_storage import FOLDERS



        roots={root/relative:managed_folder(APP_DIR,relative) for relative in FOLDERS}



        def resolve_weight(path):



            return next((physical/path.relative_to(legacy) for legacy,physical in roots.items()



                         if path.is_relative_to(legacy)),path)



        for key,(title,items) in list(groups.items()):



            groups[key]=(title,[(repo,name,size,resolve_weight(path)) for repo,name,size,path in items])



        from shared_weights import connect_background



        connect_background(APP_DIR)



        name,files=groups['llm']



        repo,filename,size,_=files[0]



        groups['llm']=(name,[(repo,filename,size,assistant_weights(root,APP_DIR))])



    # Content-addressed assets refresh each upgrade while retaining preferences



    # under the same localhost origin. WebView can otherwise cache old scripts.



    import re



    html=(APP_DIR/'index.html').read_text(encoding='utf-8');digest=hashlib.sha256(html.encode())



    for asset in sorted([*APP_DIR.glob('*.js'),APP_DIR/'readable.css',APP_DIR/'training_studio.css']):digest.update(asset.read_bytes())



    version=digest.hexdigest()[:12];shell=APP_DIR/('interface-'+version+'.html')



    if '--setup-required-components' in sys.argv:



        html=html.replace('<script>', '<script>window.studioSetupOnStartup=true;', 1)



    html=html.replace('<script>',"<script>window.STUDIO_ASSET_VERSION='"+version+"';",1)



    html=re.sub(r'src="([a-z_]+\.js)(?:\?v=[^\"]+)?"',lambda m:'src="'+m[1]+'?v='+version+'"',html)



    shell.write_text(html,encoding='utf-8')



    api=Api()



    from app_settings import load
    from startup_preferences import should_start_hidden,auto_start_connections
    start_hidden=should_start_hidden(load(APP_DIR),sys.argv,os.name)
    window=webview.create_window('Creative Studio',str(shell),js_api=api,width=1350,height=850,min_size=(900,600),hidden=start_hidden)
    def quit_for_app_update():
        from windows_integration import request_update_quit
        request_update_quit(window.native)
    api._app_update_quit=quit_for_app_update

    connection_start_once=threading.Event()
    def start_saved_connections(*args):
        if connection_start_once.is_set() or shutdown_requested.is_set():return
        connection_start_once.set()
        def launch():
            api._phone_startup_report=auto_start_connections(api,APP_DIR,shutdown_requested)
        threading.Thread(target=launch,daemon=True,name='phone-autostart').start()
    window.events.loaded+=start_saved_connections



    window.events.loaded+=lambda *args:api.health_check()



    if '--setup-required-components' in sys.argv:



        def launch_setup(*args):



            if getattr(api,'_startup_setup_requested',False):



                return



            api._startup_setup_requested=True



            api.install_required_components(True)



        window.events.loaded+=launch_setup



    tray_ready=threading.Event()



    def enable_tray(*args):



        if os.name!='nt' or tray_ready.is_set():return



        tray_ready.set()



        try:



            from System import Action



            from app_settings import load



            from windows_integration import install_tray



            form=window.native



            def setup_window():

                api._appearance_form=form

                from app_settings import appearance

                from windows_integration import apply_window_material,apply_window_brand

                values=appearance(APP_DIR)

                from app_settings import background
                apply_window_material(form,values,background(APP_DIR)['mode'])

                api._tray_icon=install_tray(form,lambda:load(APP_DIR)['minimize_to_tray'],start_hidden=start_hidden)

                apply_window_brand(form,APP_DIR,values)

            form.Invoke(Action(setup_window))



        except Exception as error:



            (APP_DIR/'tray-integration.log').write_text(str(error),encoding='utf-8')
            if start_hidden:
                # A startup fault must not leave Creative Studio unreachable.
                try:window.show()
                except Exception:pass



    window.events.loaded+=enable_tray



    def enable_edit_menus(*args):



        if os.name!='nt':return



        try:



            from System import Action



            from windows_integration import enable_edit_menu



            view=window.native.webview



            window.native.Invoke(Action(lambda:enable_edit_menu(getattr(view,'CoreWebView2',None))))



        except Exception as error:



            (APP_DIR/'context-menu.log').write_text(str(error),encoding='utf-8')



    window.events.loaded+=enable_edit_menus



    def enable_chat_drop(*args):



        from webview.dom import DOMEventHandler



        page=window.dom.get_element('#page')



        if page:



            page.on('drop',DOMEventHandler(lambda event:api._handle_chat_drop(window,event)))



            window.evaluate_js('window.studioNativeChatDrop=true')



    window.events.loaded+=enable_chat_drop



    from desktop_resources import DesktopResourceServer



    try:



        webview.start(http_server=True,http_port=17862,server=DesktopResourceServer,private_mode=False,



                      storage_path=str(APP_DIR/'browser-data'),icon=str(APP_DIR/'assets/app-icon.ico'))



    finally:



        from webview.http import global_server



        if isinstance(global_server,DesktopResourceServer):



            global_server.stop()



        from job_control import shutdown_workers, stop_process



        shutdown_requested.set()



        api.phone_access('stop')



        for event in cancel_events.values():event.set()



        with gpu_tasks.condition:



            for record in gpu_tasks.records:



                if record['status'] in ('queued','running'):record['event'].set()



        design=getattr(api,'design_service',None)



        if design:



            design.cancel.set();design.paused.clear()



        backends=getattr(api,'local_backend_profiles',None)



        if backends:



            backends.close()



        shutdown_workers()



        with service_start_lock:



            processes=list(service_processes.values())



        pixel=getattr(api,'pixel_service',None)



        if pixel and pixel.process:processes.append(pixel.process)



        for process in processes:stop_process(process)




import sys,json,time,os,subprocess,hashlib,struct,wave,socket,threading,uuid
from pathlib import Path

TEXT='A local creative studio makes it easier to explore ideas. This standardized speech test uses the same words for every voice model. Clear timing helps compare performance while listening separately helps judge the voice.'
def command(args,cwd=None,env=None):
    r=subprocess.run([str(a) for a in args],cwd=cwd,env=env,capture_output=True,text=True,encoding='utf-8',errors='replace')
    if r.returncode:raise RuntimeError((r.stderr+'\n'+r.stdout)[-1600:])
    return r
def duration(path):
    with wave.open(str(path)) as f:
        frames=f.getnframes()
        if not frames or not f.readframes(1):raise ValueError('The generated WAV contains no audio frames.')
        return frames/f.getframerate()


def image_validation(path):
    from PIL import Image
    with Image.open(path) as image:image.verify()
    with Image.open(path) as image:
        image.load()
        return {'format':image.format,'width':image.width,'height':image.height}


def glb_validation(path):
    with Path(path).open('rb') as stream:
        magic,version,length,size,kind=struct.unpack('<4sIIII',stream.read(20))
        if magic!=b'glTF' or version!=2 or length!=Path(path).stat().st_size or kind!=0x4e4f534a or not 0<size<16_000_000:
            raise ValueError('Invalid GLB geometry header.')
        header=json.loads(stream.read(size))
    parts=[part for mesh in header.get('meshes',[]) for part in mesh['primitives'] if part.get('mode',4)==4]
    counts=header.get('accessors',[])
    vertices=sum(counts[p['attributes']['POSITION']]['count'] for p in parts)
    faces=sum(counts[p['indices'] if 'indices' in p else p['attributes']['POSITION']]['count']//3 for p in parts)
    if not vertices or not faces:raise ValueError('The GLB contains no triangle mesh.')
    return {'vertices':vertices,'triangles':faces}
def run(request):
    import requests
    folder=Path(request['folder']);root=Path(request['root']);app=Path(request['app']);entry=request['entry'];category=entry['category'];legacy=entry.get('legacy_id');py=root/'Chatterbox/runtime2/python.exe';started=time.perf_counter();metrics={'configuration':{'preset':request['preset'],'seed':42},'cache_scope':'Fresh isolated worker; shared server caches may be warm and are recorded when detectable.'}
    if not py.is_file():py=root/'Runtimes/voice/Scripts/python.exe'
    def ready(port):
        try:
            with socket.create_connection(('127.0.0.1',port),timeout=1):return
        except OSError:pass
        args=[root/'ComfyUI_windows_portable/python_embeded/python.exe',app/'comfy_launch.py'] if port==8188 else [root/'Ollama/ollama.exe','serve']
        env=os.environ.copy();env.update(CREATIVE_STUDIO_HOME=str(root),OLLAMA_HOST='127.0.0.1:11435',OLLAMA_MODELS=str(root/'Ollama/models'))
        with (folder/'engine.log').open('a',encoding='utf-8') as log:subprocess.Popen([str(a) for a in args],env=env,stdout=log,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        for _ in range(180):
            try:r=requests.get(f'http://127.0.0.1:{port}/'+('system_stats' if port==8188 else 'api/tags'),timeout=2);r.raise_for_status();return
            except requests.RequestException:time.sleep(1)
        raise RuntimeError('Local engine did not start')
    if not legacy:
        from adapters import adapter_for,runtime_python
        adapter=adapter_for(entry);output=folder/('image.png' if category=='Images' else 'speech.wav' if category=='TTS' else 'answer.txt')
        worker_request={'adapter':adapter.id,'model_path':request['model_path'],'output':str(output),'metrics':str(folder/'generic-metrics.json'),'device':request['hardware'].get('default_device','cpu'),'prompt':TEXT if category=='TTS' else 'A green toy robot standing upright on a plain white background, evenly lit, full body.' if category=='Images' else 'Explain why a queue prevents two GPU models from exhausting video memory.','reference':request.get('reference'),'settings':{'width':512,'height':512,'steps':{'Fast':8,'Balanced':20,'Quality':30}[request['preset']]},'max_tokens':64}
        if category=='TTS':
            from voice_adapters import capabilities
            voice=capabilities(entry)
            if voice:
                task='tts' if 'tts' in voice['tasks'] else 'design' if 'design' in voice['tasks'] else 'clone'
                worker_request.update(model_id=entry['id'],reference=request.get('reference') if task=='clone' else None)
                if not voice.get('cuda',True):worker_request['device']='cpu'
                worker_request['settings'].update(task=task)
                if task=='design':worker_request['settings']['direction']='A calm, clear adult narrator with neutral pacing.'
                if task=='clone' and not worker_request['reference']:raise ValueError('Choose an authorized fixed reference recording before benchmarking cloning.')
            elif not worker_request['reference']:raise ValueError('Choose a fixed reference voice first.')
        path=folder/'generic-request.json';path.write_text(json.dumps(worker_request),encoding='utf-8');command([runtime_python(root,adapter.id),app/'universal_worker.py',path]);metrics.update(json.loads((folder/'generic-metrics.json').read_text()))
        if category=='Images':metrics['output_validation']=image_validation(output)
        elif category=='TTS':metrics['output_validation']={'audio_duration_s':duration(output)}
        elif len(output.read_text(encoding='utf-8').strip())>=10:metrics['output_validation']={'nonempty_answer':True}
        else:raise ValueError('The model did not return a meaningful text response.')
    elif category=='TTS':
        reference=request.get('reference')
        if not reference or not Path(reference).is_file():raise ValueError('Select a fixed reference recording before benchmarking voice cloning.')
        output=folder/'speech.wav';env=os.environ.copy();env['STUDIO_METRICS']=str(folder/'worker-metrics.json')
        model='voice_breeze' if legacy=='voice_breeze' else 'voice_qwen';settings={'model_path':request['model_path']}
        command([py,app/'voice_worker.py',root,TEXT,reference,output,model,'This is a local benchmark reference recording.','Calm and clear',json.dumps(settings)],env=env)
        measured=json.loads((folder/'worker-metrics.json').read_text());audio_duration=duration(output)
        metrics.update(measured,audio_duration_s=audio_duration,total_generation_s=time.perf_counter()-started,real_time_factor=measured['generation_seconds']/audio_duration,reference_sha256=hashlib.sha256(Path(reference).read_bytes()).hexdigest())
        metrics['output_validation']={'audio_duration_s':audio_duration}
    elif category=='Music':
        output=folder/'music';output.mkdir();tick=time.perf_counter()
        command([root/'ACE-Step-1.5-main/.venv/Scripts/python.exe',app/'music_worker.py',root,'Calm instrumental acoustic guitar and soft piano.',10,'',output,'','.2'])
        path=next(output.rglob('*.wav'));seconds=time.perf_counter()-tick;audio_duration=duration(path)
        metrics.update(generation_seconds=seconds,audio_duration_s=audio_duration,real_time_factor=seconds/audio_duration,configuration={'duration_s':10,'steps':8,'preset':'ACE turbo','includes_model_loading':True})
        metrics['output_validation']={'audio_duration_s':audio_duration}
    elif category=='LLMs':
        ready(11435);first=None;final={};text='';tick=time.perf_counter()
        with requests.post('http://127.0.0.1:11435/api/chat',json={'model':'creative-prompt','messages':[{'role':'system','content':'Follow the userâ€™s instructions exactly.'},{'role':'user','content':'What is two plus two? Reply with just the number.'}],'stream':True,'think':False,'keep_alive':0,'options':{'num_gpu':0,'temperature':0,'num_predict':64,'seed':42}},stream=True,timeout=300) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if not line:continue
                data=json.loads(line)
                if data.get('error'):raise RuntimeError(data['error'])
                content=data.get('message',{}).get('content','')
                if content and first is None:first=time.perf_counter()
                text+=content
                if data.get('done'):final=data
        (folder/'answer.txt').write_text(text,encoding='utf-8')
        if not final or text.strip().rstrip('.').casefold() not in {'4','four'}:
            raise ValueError('The model did not answer the instruction-following check correctly.')
        metrics['output_validation']={'stream_completed':True,'answer':text.strip()}
        count=final.get('eval_count',0);elapsed=final.get('eval_duration',0)/1e9;prefill=final.get('prompt_eval_duration',0)/1e9
        metrics.update(tokens_per_second=count/elapsed if elapsed else None,time_to_first_token_s=first-tick if first else None,prompt_tokens_per_second=final.get('prompt_eval_count',0)/prefill if prefill else None,generated_tokens=count,generation_seconds=time.perf_counter()-tick,configuration={'backend':'Existing Ollama adapter','device':'cpu','quantization':'Q4_K_M','max_tokens':64})
    elif category in ('Images','3D'):
        ready(8188)
        if category=='Images':
            steps={'Fast':8,'Balanced':20,'Quality':30}[request['preset']]
            graph={'1':{'class_type':'CheckpointLoaderSimple','inputs':{'ckpt_name':'sdxl-base.safetensors'}},'2':{'class_type':'CLIPTextEncode','inputs':{'text':'A green toy robot standing upright on a plain white background, evenly lit, full body.','clip':['1',1]}},'3':{'class_type':'CLIPTextEncode','inputs':{'text':'text, watermark, blurry','clip':['1',1]}},'4':{'class_type':'EmptyLatentImage','inputs':{'width':512,'height':512,'batch_size':1}},'5':{'class_type':'KSampler','inputs':{'seed':42,'steps':steps,'cfg':6,'sampler_name':'euler','scheduler':'normal','denoise':1,'model':['1',0],'positive':['2',0],'negative':['3',0],'latent_image':['4',0]}},'6':{'class_type':'VAEDecode','inputs':{'samples':['5',0],'vae':['1',2]}},'7':{'class_type':'SaveImage','inputs':{'filename_prefix':'benchmark/standard','images':['6',0]}}}
        else:
            fixture=app/'assets/benchmark-object.png'
            if not fixture.is_file():raise ValueError('The standardized 3D reference image is missing')
            import shutil
            name='benchmark-standard.png';shutil.copy2(fixture,root/'ComfyUI_windows_portable/ComfyUI/input'/name)
            from three_graph import build
            graph=build(name,model='trellis' if legacy=='trellis' else 'pixal')
        client=uuid.uuid4().hex;events=[];stop=threading.Event();connected=threading.Event()
        def watch():
            ws=None
            try:
                import websocket
                ws=websocket.create_connection('ws://127.0.0.1:8188/ws?clientId='+client,timeout=2);connected.set()
                while not stop.is_set():
                    try:message=ws.recv()
                    except websocket.WebSocketTimeoutException:continue
                    if isinstance(message,str):events.append((time.perf_counter(),json.loads(message)))
            except Exception:pass
            finally:
                if ws:ws.close()
        listener=threading.Thread(target=watch,daemon=True);listener.start();connected.wait(3)
        r=requests.post('http://127.0.0.1:8188/prompt',json={'prompt':graph,'client_id':client},timeout=60);r.raise_for_status();data=r.json()
        if data.get('node_errors'):raise RuntimeError(str(data['node_errors']))
        ident=data['prompt_id'];tick=time.perf_counter()
        pending=folder/'active-prompt.txt'
        pending.write_text(ident,encoding='ascii')
        while time.perf_counter()-tick<1800:
            time.sleep(.5);history=requests.get('http://127.0.0.1:8188/history/'+ident,timeout=15).json().get(ident)
            if history:
                if history.get('status',{}).get('status_str')=='error':raise RuntimeError(str(history['status'].get('messages'))[-1500:])
                break
        else:raise TimeoutError('ComfyUI benchmark timed out')
        pending.unlink(missing_ok=True)
        elapsed=time.perf_counter()-tick
        stop.set();listener.join(timeout=3)
        cached=[]
        for at,message in events:
            if message.get('type')=='execution_cached':cached.extend(message.get('data',{}).get('nodes',[]))
        expensive={str(k) for k,v in graph.items() if v['class_type'] in {'KSampler','Trellis2ShapeStage','Trellis2TextureStage','Trellis2SparseStructureStage'}}
        metrics.update(cache_reused=bool(expensive.intersection(str(x) for x in cached)),cached_nodes=cached)
        if category=='Images':
            output_dir=(root/'ComfyUI_windows_portable/ComfyUI/output').resolve()
            saved=history.get('outputs',{}).get('7',{}).get('images',[])
            if not saved:raise ValueError('ComfyUI did not return a generated image.')
            path=(output_dir/saved[0].get('subfolder','')/saved[0]['filename']).resolve()
            if not path.is_relative_to(output_dir):raise ValueError('Image output is outside ComfyUIâ€™s output directory.')
            metrics.update(seconds_per_image=elapsed,resolution=[512,512],steps=steps,output_validation=image_validation(path),configuration={'seed':42,'sampler':'euler','scheduler':'normal','steps':steps,'resolution':[512,512],'preset':request['preset']})
        else:
            from workspace_assets import find_model
            path=find_model(history.get('outputs',{}),root/'ComfyUI_windows_portable/ComfyUI/output')
            if path is None:raise RuntimeError('No mesh was exported')
            metrics['output_validation']=glb_validation(path)
            times=[];texture_nodes={str(k) for k,v in graph.items() if v['class_type']=='Trellis2TextureStage'};active=None;begin=None
            for at,message in events:
                if message.get('type')!='executing':continue
                if active in texture_nodes and begin is not None:times.append(at-begin)
                active=str(message.get('data',{}).get('node'));begin=at
            metrics.update(seconds_per_mesh=elapsed,texture_generation_seconds=sum(times) if times else None,texture_timing_note='Actual texture-node execution intervals from ComfyUI WebSocket events; null if cached or unavailable.',fixture_sha256=hashlib.sha256(fixture.read_bytes()).hexdigest(),configuration={'workflow':'Pixal3D-TRELLIS2','resolution':1024,'preset':'existing built-in workflow'},workflow_graph=graph)
        (folder/'comfy-history.json').write_text(json.dumps(history),encoding='utf-8')
    elif category=='Rigging':
        fixture=root/'UniRig/test-input/giraffe.glb'
        if not fixture.is_file():raise ValueError('Official UniRig example fixture is missing; no substitute is silently used')
        output=folder/'rigged.glb';tick=time.perf_counter();command([root/'UniRig/.venv/Scripts/python.exe',app/'rig_worker.py',root/'UniRig',fixture,output]);elapsed=time.perf_counter()-tick
        from rig_worker import inspect_glb
        validation=inspect_glb(output)
        metrics['output_validation']=glb_validation(output)
        metrics.update(rigging_seconds=elapsed,skeleton_validation={'passed':True,'joints':validation['joints'],'check':validation['skeleton_validation']},skin_weight_validation={'passed':True,'weighted_vertices':validation['weighted_vertices'],'check':validation['skin_weight_validation']},fixture_sha256=hashlib.sha256(fixture.read_bytes()).hexdigest())
    else:raise ValueError('No benchmark protocol implemented for this category')
    metrics['total_wall_seconds']=time.perf_counter()-started
    (folder/'metrics.json').write_text(json.dumps(metrics,indent=2),encoding='utf-8')
if __name__=='__main__':run(json.loads(Path(sys.argv[1]).read_text(encoding='utf-8')))

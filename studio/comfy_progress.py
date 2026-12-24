import base64,struct,threading,uuid,json,time,sys
from pathlib import Path
from statistics import median

def decode_preview(message):
    if not 8 < len(message) <= 2_000_000:
        return None
    event, value = struct.unpack_from('>II', message)
    if event == 1:
        mime = {1:'image/jpeg', 2:'image/png'}.get(value)
        offset = 8
    elif event == 4 and 0 < value <= 4096 and 8 + value < len(message):
        offset = 8 + value
        try:
            mime = json.loads(message[8:offset]).get('image_type')
        except (ValueError, AttributeError):
            return None
    else:
        return None
    if mime in ('image/jpeg', 'image/png'):
        return 'data:' + mime + ';base64,' + base64.b64encode(message[offset:]).decode()
    return None


LOAD_FIELDS=('model_load_file','model_load_bytes','model_load_total_bytes','model_load_phase')

def clear_model_load(state):
    for key in LOAD_FIELDS:state.pop(key,None)

def accept_load_event(state,body,current,display=None):
    if str(body.get('node')) not in {current,display} or current is None:return False
    n,total=body.get('loaded'),body.get('total')
    phase=body.get('phase')
    if type(total) is not int or total<=0 or phase not in {'loading','opening','mapping','reading','read','opened','placing'}:return False
    if n is not None and (type(n) is not int or not 0<=n<=total):return False
    path=str(body.get('file') or '').replace(chr(92),'/').rsplit('/',1)[-1][:120]
    state.update(generation_stage='Loading model',model_load_file=path,model_load_bytes=n,
                 model_load_total_bytes=total,model_load_phase=phase,stage_percent=None)
    return True


class Progress:
    def __init__(self,state,port=8188):
        self.port=port
        self.last_progress=None;self.step_rates=[];self.preview_sequence=0
        self.state=state;self.client=uuid.uuid4().hex;self.stop=threading.Event();self.ready=threading.Event();self.socket=None
        self.graph={};self.done=set();self.current=None;self.current_display=None;self.fraction=0;self.phase=-1;self.node_started=time.monotonic();self.history_path=(Path(sys.executable).resolve().parent if getattr(sys,'frozen',False) else Path(__file__).resolve().parent)/'workflow-timings.json'
        try:self.history=json.loads(self.history_path.read_text())
        except (OSError,ValueError):self.history={}
        threading.Thread(target=self._listen,daemon=True).start()
    def set_graph(self,graph):
        self.ready.wait(2)
        clear_model_load(self.state)
        self.graph=graph;self.done=set();self.current=None;self.current_display=None;self.fraction=0;self.phase+=1;self.phase_started=time.monotonic();self.update()
    def key(self,node):
        item=self.graph.get(str(node),{});inputs=item.get('inputs',{});fields=['ckpt_name','unet_name','clip_name','vae_name','model_name','task','view_count','view_resolution','texture_size','resolution','steps','width','height']
        return item.get('class_type','unknown')+':'+json.dumps({k:inputs[k] for k in fields if k in inputs and isinstance(inputs[k],(int,float,str,bool))},sort_keys=True)
    def weight(self,node):
        past=self.history.get(self.key(node),[])
        if past:return max(.1,sum(past[-5:])/len(past[-5:]))
        item=self.graph.get(str(node),{});return max(1,float(item.get('inputs',{}).get('steps',1)))
    def update(self):
        total=sum(self.weight(n) for n in self.graph) or 1;done=sum(self.weight(n) for n in self.done if n in self.graph)
        fraction=min(1,(done+(self.weight(self.current)*self.fraction if self.current else 0))/total)
        phases=max(1,int(self.state.get('pipeline_units',1)));overall=min(99.5,100*(max(0,self.phase)+fraction)/phases)
        if self.state.get('image_generation'):
            # Node counters measure sampling, while load, decode and disk writes have no shared denominator.
            self.state['overall_percent'] = self.state.get('stage_percent')
        else:
            self.state['overall_percent']=round(max(self.state.get('overall_percent',0) or 0,overall),1)
    def _listen(self):
        try:
            import websocket
            self.socket=websocket.create_connection('ws://127.0.0.1:'+str(self.port)+'/ws?clientId='+self.client,timeout=2)
            self.ready.set()
            while not self.stop.is_set():
                try:message=self.socket.recv()
                except websocket.WebSocketTimeoutException:continue
                if not message:
                    break
                if not isinstance(message,str):
                    if self.state.get('image_generation') or self.state.get('mesh_generation_preview'):
                        preview = decode_preview(message)
                        if preview:
                            self.preview_sequence += 1
                            self.state.update(live_preview=preview, live_preview_version=f'{self.client}:{self.preview_sequence}')
                    continue
                data=json.loads(message);event=data.get('type');body=data.get('data',{})
                if event=='creative_studio_model_load':
                    accept_load_event(self.state,body,self.current,self.current_display)
                    continue
                if event=='executing':
                    clear_model_load(self.state)
                    self.current_display=str(body.get('display_node')) if body.get('display_node') is not None else None
                    if self.current:
                        elapsed=time.monotonic()-self.node_started;key=self.key(self.current);self.history.setdefault(key,[]).append(round(elapsed,3));self.history[key]=self.history[key][-8:];self.done.add(self.current)
                    self.current=str(body['node']) if body.get('node') is not None else None;self.fraction=0;self.node_started=time.monotonic()
                    kind=self.graph.get(self.current,{}).get('class_type','')
                    if 'Loader' in kind:
                        label = {'NemotronImageLoader':'Loading Nemotron model files',
                                 'NemotronImageDecoderLoader':'Loading the image decoder'}.get(kind,kind)
                        self.state.update(generation_stage='Loading model',generation_detail=label)
                    elif not self.current or 'Decode' in kind or kind.startswith('Save'):
                        self.state.update(generation_stage='Finishing',generation_detail='Decoding image' if 'Decode' in kind else 'Saving output')
                    elif kind in {'NemotronImageGenerate','NemotronImageGenerateSharded'}:
                        self.state.update(generation_stage='Preparing image generation',
                                          generation_detail='Distributing Nemotron weights across two GPUs' if kind.endswith('Sharded') else 'Loading Nemotron weights and preparing image tokens')
                    elif 'Sampler' in kind:
                        self.state.update(generation_stage='Generating',generation_detail='Preparing sampler')
                    elif self.current:
                        labels={'UTXPrepareTextureV25':'Preparing texture views','UTXUnwrapMeshUVV25':'Unwrapping mesh','UTXGenerateTextureViewsV23':'Preparing texture sampling','UTXFastSurfaceTextureBaker':'Baking textures'}
                        self.state.update(generation_stage='Generating',generation_detail=labels.get(kind,kind))
                    self.last_progress=None;self.step_rates=[]
                    prior=self.history.get(self.key(self.current),[]) if self.current else []
                    self.state.update(stage_percent=None,stage_eta=median(prior[-5:]) if prior else None,
                                      total_eta=None,eta_updated_at=time.time())
                    self.update()
                elif event=='execution_cached':
                    self.done.update(str(n) for n in body.get('nodes',[]));self.update()
                elif event=='progress' and body.get('max'):
                    kind=self.graph.get(str(body.get('node') or self.current),{}).get('class_type','')
                    if body.get('node') is not None and str(body['node']) != self.current:
                        continue
                    value,total=body['value'],body['max']
                    if not 0 <= value <= total:
                        continue
                    sampling='Sampler' in kind or (kind=='UTXGenerateTextureViewsV23' and total<1000)
                    image_tokens = kind in {'NemotronImageGenerate','NemotronImageGenerateSharded'}
                    generation_stage = 'Generating'
                    if image_tokens:
                        width = self.graph[self.current]['inputs']['width'] // 16
                        detail = f'Image token row {value} of {total} · {value * width:,} of {total * width:,} tokens'
                        if kind.endswith('Sharded'):
                            detail += ' · Two GPUs'
                    elif sampling:
                        detail = f'Sampling step {value} of {total}'
                    elif self.state.get('image_generation'):
                        # A loader or decoder may report an internal counter unrelated to sampling.
                        continue
                    else:
                        detail = 'Processing ' + kind
                    stage_percent = round(100 * value / total)
                    if self.state.get('image_generation') and value == total:
                        generation_stage = 'Finishing'
                        detail = 'All image token rows generated' if image_tokens else 'Sampling complete'
                        stage_percent = None
                    nodes = self.graph
                    source = nodes.get(str(body.get('node') or self.current),{}).get('inputs',{}).get('model')
                    if isinstance(source,list) and source and str(source[0]).startswith('studio-gpu-split-'):
                        detail += ' · Two GPUs'
                    self.state.update(generation_stage=generation_stage,generation_detail=detail,
                                      stage_percent=stage_percent)
                    fraction=body['value']/body['max']
                    self.fraction=fraction;self.update()
                    if not self.current or (body.get('node') is not None and str(body['node'])!=self.current):continue
                    now=time.monotonic()
                    previous=self.last_progress
                    if previous and previous[1]==total and value==previous[0]:continue
                    if previous and previous[1]==total and value>previous[0] and previous[0]>0:
                        self.step_rates.append((now-previous[2])/(value-previous[0]))
                        self.step_rates=self.step_rates[-7:]
                    else:self.step_rates=[]
                    self.last_progress=(value,total,now)
                    eta=round(median(self.step_rates)*(total-value)) if len(self.step_rates)>=2 and value<total else None
                    if eta is not None or value>=total:
                        self.state.update(stage_eta=eta,eta_updated_at=time.time())
        except Exception:pass
        finally:
            self.ready.set()
            if self.socket:self.socket.close()
    def close(self):
        self.stop.set()
        clear_model_load(self.state)
        self.state.pop('live_preview_version',None)
        self.state.pop('live_preview',None)
        try:self.history_path.write_text(json.dumps(self.history),encoding='utf-8')
        except OSError:pass


def prompt_history(endpoint, prompt_id, state, cancel, *, timeout):
    # Detect prompts dropped by a restarted engine.
    import requests
    from job_control import Cancelled

    deadline = time.monotonic() + timeout
    next_queue_check = time.monotonic() + 15
    missing_checks = 0
    unreachable_since = None
    while time.monotonic() < deadline:
        if cancel.is_set():
            raise Cancelled()
        try:
            response = requests.get(f'{endpoint}/history/{prompt_id}', timeout=(2, 5))
            response.raise_for_status()
            result = response.json().get(prompt_id)
            if cancel.is_set():
                raise Cancelled()
            if result:
                state.pop('progress_connection', None)
                return result
            now = time.monotonic()
            if now >= next_queue_check:
                queue = requests.get(endpoint + '/queue', timeout=(2, 5))
                queue.raise_for_status()
                queue = queue.json()
                active = queue.get('queue_running', []) + queue.get('queue_pending', [])
                missing_checks = 0 if any(row[1] == prompt_id for row in active) else missing_checks + 1
                if missing_checks >= 2:
                    raise RuntimeError('The local engine lost this generation. Check the engine log and retry.')
                next_queue_check = now + 15
            unreachable_since = None
            state.pop('progress_connection', None)
        except (requests.RequestException, ValueError) as error:
            now = time.monotonic()
            if unreachable_since is None:
                unreachable_since = now
            state['progress_connection'] = 'Reconnecting to the local engine'
            if now - unreachable_since >= 25:
                raise RuntimeError('The local engine stopped responding. Check the engine log and retry.') from error
        if cancel.wait(1):
            raise Cancelled()
    raise TimeoutError('The local engine did not finish within the generation time limit.')


def comfy_failure(history):
    for event in reversed(history.get('status',{}).get('messages',[])):
        if len(event)!=2 or event[0]!='execution_error' or not isinstance(event[1],dict):
            continue
        error=event[1]
        message=str(error.get('exception_message') or error.get('exception_type') or 'The node failed.')
        if 'direct3d' in str(error.get('node_type','')).lower() and (
                'winerror 1455' in message.lower() or 'paging file is too small' in message.lower()
                or ('winerror 1114' in message.lower() and 'shm.dll' in message.lower())):
            return ('Direct3D worker could not load PyTorch on Windows. Check available virtual memory and close '
                    'memory-heavy apps. If memory is available, repair the Direct3D runtime. '
                    'You can retry from the saved mesh in 3D Editing.')
        if 'paging file is too small' in message.lower():
            return 'Windows ran out of virtual memory while loading model files. Close memory-heavy apps or choose a smaller model, then retry.'
        return f"{error.get('node_type') or 'Workflow node'}: {message[:500]}"
    return 'The local workflow failed. Check the engine log for details.'

"""Local, bounded video edits. Language models propose data, never commands."""
from pathlib import Path
import json,math,shutil,threading,time,re,socket
import requests
from job_control import run,Cancelled
DEFAULT={'start':0,'end':None,'speed':1,'width':None,'height':None,'mute':False,'volume':1,'rotate':0,'fade_in':0,'fade_out':0,'notes':''}

def validate(plan):
    if not isinstance(plan,dict) or set(plan)-set(DEFAULT):raise ValueError('The editor returned an unsupported operation. Try a simpler request.')
    result={**DEFAULT,**plan}
    for key,(low,high) in {'start':(0,86400),'end':(0,86400),'speed':(.25,4),'width':(64,3840),'height':(64,2160),'volume':(0,4),'fade_in':(0,30),'fade_out':(0,30)}.items():
        value=result[key]
        if value is None and key in {'end','width','height'}:continue
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not low<=value<=high:raise ValueError('Check the '+key+' value in the edit plan.')
    if not isinstance(result['mute'],bool) or result['rotate'] not in {0,90,180,270}:raise ValueError('Invalid mute or rotation setting.')
    if result['end'] is not None and result['end']<=result['start']:raise ValueError('The end time must be after the start.')
    if bool(result['width'])!=bool(result['height']):raise ValueError('Set both output width and height.')
    if result['width']:
        result['width']=int(result['width'])//2*2;result['height']=int(result['height'])//2*2
    result['notes']=str(result['notes'])[:1200];return result

def arguments(plan,source,target,duration,progress):
    plan=validate(plan);end=min(plan['end'] or duration,duration)
    if plan['start']>=end:raise ValueError('The selected trim is outside the video.')
    length=(end-plan['start'])/plan['speed'];filters=['setpts=PTS/'+str(plan['speed'])]
    if plan['rotate']==90:filters.append('transpose=1')
    elif plan['rotate']==270:filters.append('transpose=2')
    elif plan['rotate']==180:filters.extend(['hflip','vflip'])
    if plan['width']:filters.extend([f"scale={plan['width']}:{plan['height']}:force_original_aspect_ratio=decrease",f"pad={plan['width']}:{plan['height']}:(ow-iw)/2:(oh-ih)/2"])
    filters.append('scale=trunc(iw/2)*2:trunc(ih/2)*2')
    if plan['fade_in']:filters.append(f"fade=t=in:st=0:d={min(length,plan['fade_in'])}")
    if plan['fade_out']:filters.append(f"fade=t=out:st={max(0,length-plan['fade_out'])}:d={min(length,plan['fade_out'])}")
    args=['-hide_banner','-nostdin','-y','-ss',str(plan['start']),'-protocol_whitelist','file,pipe,crypto,data','-i',str(source),'-t',str(end-plan['start']),'-map','0:v:0','-vf',','.join(filters),'-c:v','libx264','-preset','veryfast','-crf','20','-threads','2','-pix_fmt','yuv420p']
    if plan['mute']:args+=['-an']
    else:
        speed=plan['speed'];audio=[]
        while speed>2:audio.append('atempo=2');speed/=2
        while speed<.5:audio.append('atempo=0.5');speed/=.5
        audio.extend(['atempo='+str(speed),'volume='+str(plan['volume'])]);args+=['-map','0:a?','-af',','.join(audio),'-c:a','aac','-b:a','192k']
    # -t after input limits output time; account for speed so trim boundaries stay correct.
    args[args.index('-t')+1]=str(length)
    return args+['-movflags','+faststart','-progress',str(progress),str(target)],length

class Editor:
    def __init__(self,app,queue,ready,catalog=None):
        self.app=Path(app);self.root=self.app.parent;self.queue=queue;self.ready=ready;self.catalog=catalog;self.source=None;self.plan=None;self.event=threading.Event();self.state={'running':False,'message':'Choose a video to begin.','started_at':0,'finished_at':0,'result':None}
    def ffmpeg(self):
        candidates=[Path(shutil.which('ffmpeg') or '/missing'),*self.root.glob('Runtimes/video-editor/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg*.exe')]
        return next((p for p in candidates if p.is_file()),None)
    def choose(self,path):
        if self.state['running']:raise ValueError('Finish or cancel the edit first.')
        path=Path(path)
        if not path.is_file() or path.stat().st_size>500_000_000:raise ValueError('Choose a video smaller than 500 MB.')
        folder=self.app/'generated/editor'/__import__('uuid').uuid4().hex;folder.mkdir(parents=True);self.source=folder/('source'+path.suffix.lower());shutil.copy2(path,self.source);self.plan=None
        self.state.update(message='Describe your edit, then review the plan.',result=None,url=self.source.relative_to(self.app).as_posix(),source_name=path.name,plan=None);return dict(self.state)
    def propose(self,text,model='llm',approved=False):
        if self.state['running']:return 'An editor task is already running.'
        if not self.source:raise ValueError('Choose a reference video first.')
        if not str(text).strip() or len(text)>12000:raise ValueError('Describe the edit in fewer than 12,000 characters.')
        if model.startswith('ollama:'):
            from chat_model_registry import installed_inventory
            if model[7:] not in installed_inventory():raise ValueError('Choose an installed Ollama model.')
        elif model!='llm':
            if not str(model).startswith('catalog:') or not approved:raise ValueError('Choose and approve a supported installed language model.')
            entry=next((e for e in self.catalog.list() if e['id']==model[8:] and e['category']=='LLMs' and e['generate_enabled']),None)
            if entry is None:raise ValueError('Install a compatible language model first.')
        self.event.clear();self.plan=None;self.state.update(message='Planning edits locally…',plan=None,result=None)
        def task():
            system='Return only a JSON edit plan with these defaults: '+json.dumps(DEFAULT)+'. Supported edits: trim start/end in seconds, speed, resize/pad, mute, volume, rotation and fades. Use notes to explain unsupported requests; never invent object removal, generative effects or scene replacement. Do not include shell commands or extra keys.'
            if model=='llm' or model.startswith('ollama:'):
                self.ready(11435)
                for _ in range(120):
                    if self.event.is_set():raise Cancelled()
                    try:
                        with socket.create_connection(('127.0.0.1',11435),timeout=1):break
                    except OSError:time.sleep(1)
                response=requests.post('http://127.0.0.1:11435/api/chat',json={'model':'creative-prompt' if model=='llm' else model[7:],'messages':[{'role':'system','content':system},{'role':'user','content':text}],'format':'json','stream':False,'think':False,'keep_alive':0,'options':{'num_predict':512,'temperature':0}},timeout=(15,240));response.raise_for_status();content=response.json()['message']['content']
            else:
                result=self.catalog._execute(entry,system+'\nUser request: '+text,self.event,preset='Quality',offload=True);content=Path(result['result']).read_text(encoding='utf-8')
            if self.event.is_set():raise Cancelled()
            self.plan=validate(json.loads(content[content.find('{'):content.rfind('}')+1]));self.state.update(plan=self.plan,message='Review the planned changes, then press Apply edits.')
        from engine_policy import declare
        native=model.startswith('catalog:')
        declare(self.state,'native' if native else 'external',model)
        self.queue.submit('editor','Plan video edits',task,self.state,self.event,resource='gpu' if native else 'local-llm');return 'Added to Tasks.'
    def apply(self):
        if self.state['running']:return 'An editor task is already running.'
        executable=self.ffmpeg()
        if not executable:raise ValueError('Install the video editing tools first.')
        if self.plan is None or not self.source:raise ValueError('Review an edit plan first.')
        self.event.clear();source=self.source;plan=dict(self.plan);state=self.state
        def task():
            metadata=run([executable,'-hide_banner','-protocol_whitelist','file,pipe,crypto,data','-i',source],self.event,timeout=30);match=re.search(r'Duration: (\d+):(\d+):([\d.]+)',metadata.stderr)
            if not match:raise ValueError('Could not read this video. Try a valid MP4 or WebM file.')
            duration=int(match[1])*3600+int(match[2])*60+float(match[3]);target=source.parent/('edited-'+__import__('uuid').uuid4().hex[:6]+'.mp4');progress=target.with_suffix('.progress')
            args,length=arguments(plan,source,target,duration,progress);done=threading.Event();started=time.monotonic()
            def observe():
                previous=0
                while not done.wait(.4):
                    try:
                        values=re.findall(r'out_time_us=(\d+)',progress.read_text())
                        processed=int(values[-1])/1e6 if values else 0
                        if processed<=previous:continue
                        previous=processed
                        percent=min(99,100*processed/max(.01,length))
                        state.update(message='Applying local video edits…',overall_percent=percent,
                                     total_eta=(time.monotonic()-started)*(length-processed)/processed if processed<length else None,
                                     eta_updated_at=time.time())
                    except OSError:pass
            threading.Thread(target=observe,daemon=True).start()
            try:
                result=run([executable,*args],self.event,timeout=7200)
                if result.returncode or not target.is_file():raise RuntimeError('Video editing failed: '+result.stderr[-1200:])
                state.update(result=str(target),url=target.relative_to(self.app).as_posix(),message='Edited video ready. Preview it and choose Save.')
            finally:done.set()
        self.queue.submit('editor','Apply video edits',task,state,self.event,resource='cpu');return 'Added to Tasks.'
    def cancel(self):self.event.set();self.queue.cancel_queued('editor');return 'Stopping editor task…'

"""Explicit local voice routing. Capability metadata is an adapter contract, not a model-name guess."""
from pathlib import Path
import math

LEGACY={
 'voice_qwen':{'tasks':['clone'],'controls':{
   'temperature':{'type':'number','min':.1,'max':2,'step':.05,'default':.7},
   'top_p':{'type':'number','min':.1,'max':1,'step':.05,'default':.9},
   'max_new_tokens':{'type':'number','min':128,'max':4096,'step':128,'default':2048}},
   'languages':['English'],'cpu':True,'cuda':True,'requires_reference':True,'native_rate':24000},
 'voice_breeze':{'tasks':['clone'],'controls':{
   'breeze_cfg':{'type':'number','min':.1,'max':10,'step':.1,'default':1},
   'reference_transcript':{'type':'text','max_length':6000},
   'direction':{'type':'text','max_length':1000}},
   'languages':['English'],'cpu':False,'cuda':True,'requires_reference':True,'requires_transcript':True},
}
# These existing Transformers adapters have functional worker code; their
# model cards do not always identify a language or sample rate accurately.
ADAPTER_DEFAULTS={
 'qwen-tts':{'tasks':['clone'],'controls':{},'languages':['English'],'cpu':True,'cuda':True,'requires_reference':True},
 'transformers-tts':{'tasks':['tts'],'controls':{},'languages':[],'cpu':True,'cuda':True},
}
MODES={'tts','clone','design','changer','dialogue'}
SAFE_CONTROL={'speaker','voice','speed','pitch','temperature','top_p','top_k','max_new_tokens','seed','stability','expressiveness','similarity','emotion','direction','instruction','reference_transcript','pause','guidance','breeze_cfg','cfg','pronunciation_dictionary','breathing','whisper','laugh','cry','shout','excitement','fear','sadness','anger','language','noise_scale','length_scale','duration','style','infer_timesteps','inference_steps','cfg_value','denoise','normalize','streaming','repetition_penalty'}
PRESETS={'speed':'Fast','fast':'Fast','balanced':'Balanced','quality':'Quality'}
PERMISSIVE={'apache-2.0','apache 2.0','apache license 2.0','mit','mit license','bsd-2-clause','bsd-3-clause','cc0-1.0','cc0','isc'}


def _caps(entry):
    legacy=entry.get('legacy_id');raw=entry.get('voice_capabilities')
    if not isinstance(raw,dict):raw=LEGACY.get(legacy) or ADAPTER_DEFAULTS.get(entry.get('adapter')) or {}
    tasks=raw.get('tasks',raw.get('modes',[]));tasks=[x for x in tasks if x in MODES] if isinstance(tasks,list) else []
    controls=raw.get('controls',{});controls={k:v for k,v in controls.items() if k in SAFE_CONTROL and isinstance(v,dict) and v.get('type') in {'number','select','text','boolean'}} if isinstance(controls,dict) else {}
    result={**raw,'tasks':tasks,'controls':controls,'languages':[x for x in raw.get('languages',[]) if isinstance(x,str) and len(x)<60] if isinstance(raw.get('languages',[]),list) else []}
    return result


def voice_rows(catalog,hardware=None):
    rows=[];seen=set()
    for entry in catalog:
        if entry.get('category')!='TTS' or not isinstance(entry.get('id'),str):continue
        ident=entry.get('legacy_id') or 'catalog:'+entry['id']
        if ident in seen:continue
        seen.add(ident)
        caps=_caps(entry)
        implemented=bool(caps['tasks'] and (ident in LEGACY or entry.get('in_app_adapter') is True))
        ready=bool(implemented and entry.get('installed') and (ident in LEGACY or entry.get('generate_enabled')) and not any(entry.get(k) for k in ('hardware_blocked','hardware_ineligible','reference_only','setup_required')))
        license_name=str(entry.get('license') or 'Review publisher terms')
        commercial=(caps.get('commercial_allowed') is True or (caps.get('commercial_allowed') is not False and license_name.casefold() in PERMISSIVE and entry.get('source_verified') is True))
        benchmark=entry.get('benchmark') or {};rtf=benchmark.get('real_time_factor')
        measured=bool(entry.get('recommended') and isinstance(rtf,(int,float)) and rtf>=0 and math.isfinite(rtf))
        prior_test=bool(entry.get('prior_validation') or measured)
        rows.append({'id':ident,'catalog_id':entry['id'],'name':str(entry.get('name') or ident),'installed':ready,
          'files_installed':bool(entry.get('installed')),'install_enabled':bool(implemented and entry.get('install_enabled') and not any(entry.get(k) for k in ('hardware_blocked','hardware_ineligible','reference_only'))),
          'capabilities':caps['tasks'] if implemented else [],'controls':caps['controls'] if implemented else {},'languages':caps['languages'],
          'cpu':caps.get('cpu') is True,'cuda':caps.get('cuda') is True and (hardware is None or hardware.get('cuda_driver_detected') is True),'native_rate':caps.get('native_rate'),
          'requires_reference':caps.get('requires_reference') is True,'requires_transcript':caps.get('requires_transcript') is True,
          'commercial_allowed':commercial,'license':license_name,'repo':entry.get('repo'),'download_bytes':entry.get('download_bytes'),
          'status':entry.get('status','Not measured'),'reason':entry.get('hardware_reason') or entry.get('compatibility'),'verified_adapter':implemented,
          'benchmark_rtf':rtf if measured else None,'benchmark_preset':benchmark.get('preset') if measured else None,'tested':prior_test,
          'weight_memory_lower_bound_gb':entry.get('weight_memory_lower_bound_gb'),'vram_requirement':entry.get('vram_requirement'),
          'ram_requirement':entry.get('ram_requirement'),'streaming_supported':caps.get('streaming') is True,
          'offload_supported':caps.get('offload') is True,'max_text':caps.get('max_text',4000),'benchmark':benchmark if measured else None})
    return sorted(rows,key=lambda r:(not r['installed'],not r['install_enabled'],r['name'].casefold()))


def choose_model(rows,mode,model='auto',settings=None,style='',reference_transcript_available=True):
    settings=settings or {};preset=PRESETS.get(str(settings.get('preset','balanced')).casefold())
    if preset is None:raise ValueError('Choose Speed, Balanced or Quality.')
    language=settings.get('language','auto')
    if not isinstance(language,str) or len(language)>60:raise ValueError('Choose a supported language.')
    device=settings.get('device','auto')
    if device not in {'auto','cpu','cuda'}:raise ValueError('Choose Auto, CPU or GPU.')
    if mode not in MODES:raise ValueError('Choose an implemented voice task.')
    def eligible(row):
        if not row['installed'] or mode not in row['capabilities']:return False
        if settings.get('commercial_only') is True and not row['commercial_allowed']:return False
        if device!='auto' and not row.get(device):return False
        if language.casefold() not in ('auto','') and language.casefold() not in {x.casefold() for x in row['languages']}:return False
        if style.strip() and not set(row['controls'])&{'direction','instruction','style'}:return False
        if mode=='clone' and model in ('auto','',None) and row.get('requires_transcript') and not reference_transcript_available:return False
        return True
    available=[row for row in rows if eligible(row)]
    if model not in ('auto','',None):
        chosen=next((row for row in rows if row['id']==model),None)
        if chosen is None or chosen not in available:raise ValueError('The selected model is not installed or does not support this task, language, device, delivery direction, or license filter. No model was substituted.')
        return chosen,preset,'Your explicitly selected compatible model.'
    if not available:raise ValueError('No installed model supports this voice task, language, device or license filter. Choose an available model to install.')
    # Compare real measured speed only at the selected preset. Otherwise favor
    # a prior-tested adapter, not a fabricated quality or latency ranking.
    matched=[row for row in available if row['benchmark_rtf'] is not None and row['benchmark_preset']==preset]
    if preset=='Fast' and matched:
        chosen=min(matched,key=lambda row:row['benchmark_rtf']);reason='Fastest measured compatible model at the selected preset on matching hardware.'
    elif any(row['tested'] for row in available):
        chosen=next(row for row in available if row['tested']);reason='Compatible model with prior local validation. No comparable quality score is available.'
    else:
        chosen=available[0];reason='Compatible installed adapter selected; no comparable benchmark or quality score yet.'
    return chosen,preset,reason


def validate_scoped_voice(row,task,instruction='',speed=None,has_reference=False):
    """Bounded, explicit voice mode used by the paired phone and native queue.
    No implicit model/mode switching, raw backend settings or unsupported controls.
    """
    if task not in ('tts','clone','design') or task not in row.get('voice_tasks',[]):
        raise ValueError('The selected installed model does not support this voice mode. No model was substituted.')
    if task=='clone' and not has_reference:
        raise ValueError('Choose an authorized reference recording or saved voice.')
    if task!='clone' and has_reference:
        raise ValueError('Reference audio is only supported for voice cloning, not this voice mode.')
    if not isinstance(instruction,str) or len(instruction)>1000:
        raise ValueError('Keep voice direction under 1,000 characters.')
    instruction=instruction.strip()
    if task=='design' and not instruction:
        raise ValueError('Describe the voice you want to design.')
    if instruction and row.get('supports_delivery') is not True:
        raise ValueError('The selected model does not support delivery direction.')
    result={'task':task}
    if speed is not None:
        spec=row.get('voice_speed')
        if (task!='tts' or row.get('id')!='catalog:kokoro-82m' or
                not isinstance(spec,dict) or spec.get('min')!=0.5 or spec.get('max')!=2 or
                type(speed) not in (int,float) or not math.isfinite(speed) or not .5<=speed<=2):
            raise ValueError('The selected voice model does not support this speaking speed.')
        result['speed']=float(speed)
    return result


def ident_supports_transcript(ident):return ident in {'voice_qwen','voice_breeze','catalog:qwen3-tts-0-6b','catalog:voxcpm2','catalog:voxcpm','catalog:f5-tts','catalog:e2-tts'}


def validate_settings(row,settings,style,preset,mode):
    if not isinstance(settings,dict) or len(settings)>40:raise ValueError('Invalid voice settings.')
    shared={'preset','language','commercial_only','device','offload','storytelling'}
    for key in ('commercial_only','offload','storytelling'):
        if key in settings and type(settings[key]) is not bool:raise ValueError('Invalid '+key+' setting.')
    if set(settings)-shared-set(row['controls']):raise ValueError('The selected voice model does not support one or more supplied controls.')
    result={'preset':preset,'task':mode,'device':settings.get('device','auto')}
    language=settings.get('language','auto')
    if language.casefold() not in ('auto',''):result['language']=next(x for x in row['languages'] if x.casefold()==language.casefold())
    if settings.get('offload') is True:
        if not row['offload_supported']:raise ValueError('This model does not expose verified CPU offloading.')
        result['offload']=True
    if style:
        key=next((k for k in ('direction','instruction','style') if k in row['controls']),None)
        if not key:raise ValueError('This model does not support delivery directions.')
        result[key]=style
    for key,value in settings.items():
        if key not in row['controls']:continue
        control=row['controls'][key];kind=control.get('type')
        if kind=='number':
            if type(value) not in (int,float) or not math.isfinite(value) or value<control.get('min',-1e9) or value>control.get('max',1e9):raise ValueError('Invalid '+key+' value.')
        elif kind=='boolean' and type(value) is not bool:raise ValueError('Invalid '+key+' setting.')
        elif kind=='text' and (not isinstance(value,str) or len(value)>control.get('max_length',5000)):raise ValueError('Invalid '+key+' text.')
        elif kind=='select':
            options=[item.get('id') if isinstance(item,dict) else item for item in control.get('choices',[])]
            if value not in options:raise ValueError('Choose a supported '+key+'.')
        result[key]=value
    return result


class VoiceStudio:
    def __init__(self,api,app,queue,states,events,audio):
        self.api=api;self.app=Path(app);self.queue=queue;self.states=states;self.events=events;self.audio=audio;self.active=None;self.output=None
    def rows(self):
        catalog=self.api._catalog();monitor=getattr(catalog,'hardware',None)
        return voice_rows(catalog.list(),monitor.snapshot() if monitor else None)
    def start(self,request):
        if not isinstance(request,dict) or request.get('approved') is not True:raise PermissionError('Approve the selected local voice model run first.')
        if self.states['voice'].get('running'):raise RuntimeError('A voice job is already running or queued.')
        mode=request.get('mode');model=request.get('model','auto');settings=request.get('settings') or {};text=request.get('text','');style=request.get('style','')
        if not isinstance(settings,dict) or not isinstance(text,str) or not isinstance(style,str) or len(style)>1000:raise ValueError('Enter valid voice text and delivery directions.')
        if mode!='changer' and not text.strip():raise ValueError('Enter the words to speak.')
        reference=None;transcript=settings.get('reference_transcript','')
        if not isinstance(transcript,str) or len(transcript)>6000:raise ValueError('Reference transcript is too long.')
        if mode in {'clone','changer'}:
            if request.get('authorized') is not True:raise PermissionError('Confirm that you have permission to use this reference voice.')
            token=request.get('profile_id') or request.get('reference_id')
            if not token:raise ValueError('Choose a reference voice or authorized profile first.')
            reference=str(self.audio.resolve_reference(token));profiles=self.audio.profiles()
            profile=next((p for p in profiles if p['id']==token),None)
            if profile and not transcript:transcript=profile.get('transcript','')
        row,preset,reason=choose_model(self.rows(),mode,model,settings,style,bool(transcript.strip()))
        if len(text)>(row['max_text'] if isinstance(row['max_text'],int) else 4000):raise ValueError('Split long narration into smaller passages (Audiobook/Dialogue).')
        # Reference transcription is app metadata, not a hidden model parameter.
        # Only forward it to the declared compatible model worker.
        clean=dict(settings)
        if 'reference_transcript' not in row['controls']:clean.pop('reference_transcript',None)
        values=validate_settings(row,clean,style,preset,mode)
        from engine_profiles import config
        ident=row.get('catalog_id')
        family={'voxcpm':'voxcpm1-tts','voxcpm2':'voxcpm2-tts','f5-tts':'flow-tts','e2-tts':'flow-tts'}.get(ident)
        if family:
            for k,v in config({'id':ident,'adapter':family},mode,preset).items():values.setdefault(k,v)
        if mode=='clone' and row['requires_transcript'] and not transcript.strip():raise ValueError('This voice model needs the actual reference transcript.')
        if mode=='changer':
            source=request.get('source_id')
            if not source:raise ValueError('Choose the source speech to convert.')
            values['source_audio']=str(self.audio.resolve_reference(source))
        if transcript and ('reference_transcript' in row['controls'] or mode=='clone' and ident_supports_transcript(row['id'])):values['reference_transcript']=transcript
        ident=row['id'];event=self.events['voice'];event.clear()
        with self.queue.condition:
            if self.states['voice'].get('running'):raise RuntimeError('A voice job is already running or queued.')
            old={r['id'] for r in self.queue.records}
            if ident in LEGACY:
                direction=values.get('direction') or values.get('instruction') or ''
                message=self.api.create_voice(text,ident,transcript,direction,values,reference=reference)
            else:
                message=self.api._catalog().generate(row['catalog_id'],text,preset,values.get('offload',False),reference,self.states['voice'],settings=values,event_override=event)
            record=next((r for r in reversed(self.queue.records) if r['id'] not in old and r['key'] in {'voice',ident}),None)
        if not record:raise RuntimeError(message or 'The selected local worker did not queue a voice job.')
        if record:
            self.active={'record':record,'model':ident,'model_name':row['name'],'reason':reason,'mode':mode};self.output=None
        return message
    def status(self):
        if not self.active:return {'running':False,'message':'Ready','progress':None,'result':None}
        record=self.active['record'];state=record['state'];status=record['status'];running=status in {'queued','running'}
        if not running and state.get('result') and self.output is None and status=='finished':
            self.output=self.audio.register_generated(Path(state['result']));self.output={**self.output,'id':self.output.get('token')}
        return {'running':running,'progress':state.get('overall_percent'),'message':state.get('message','Ready'),
                'result':self.output,'model':self.active['model'],'model_name':self.active['model_name'],'reason':self.active['reason'],
                'metrics':state.get('metrics'),'eta':state.get('total_eta'),'task_id':record['id']}
    def cancel(self):
        if not self.active:return 'No active voice task.'
        return self.api.cancel_task(self.active['record']['id'])
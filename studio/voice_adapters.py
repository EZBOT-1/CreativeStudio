"""Explicit voice adapter contracts; no capabilities inferred from repo names."""
from pathlib import Path
import math,time
QWEN_LANG=['Auto','Chinese','English','Japanese','Korean','German','French','Russian','Portuguese','Spanish','Italian']
VOX_LANG=['Arabic','Burmese','Chinese','Danish','Dutch','English','Finnish','French','German','Greek','Hebrew','Hindi','Indonesian','Italian','Japanese','Khmer','Korean','Lao','Malay','Norwegian','Polish','Portuguese','Russian','Spanish','Swahili','Swedish','Tagalog','Thai','Turkish','Vietnamese']
KOKORO_VOICES=['af_heart','af_bella','af_sarah','af_nicole','af_nova','am_adam','am_echo','am_michael','am_onyx','bf_alice','bf_emma','bm_george','bm_lewis']
def select(choices,default):return {'type':'select','choices':choices,'default':default}
def number(low,high,step,default):return {'type':'number','min':low,'max':high,'step':step,'default':default}
def cap(tasks,controls,languages,native_rate,ref=False,transcript=False,**extra):
    return {'tasks':tasks,'controls':controls,'languages':languages,'native_rate':native_rate,'requires_reference':ref,'requires_transcript':transcript,**extra}
QWEN_SETTINGS={'language':select(QWEN_LANG,'Auto'),'temperature':number(.1,2,.05,.7),'top_p':number(.1,1,.05,.8),'max_new_tokens':number(128,4096,128,2048)}
MOSS_VOICES=['Junhao','Zhiming','Weiguo','Xiaoyu','Yuewen','Lingyu','Ava','Bella','Adam','Nathan','Soyo','Saki','Mortis','Umiri','Mei','Anon','Arisa']
CHATTER_LANG=['en','ar','da','de','el','es','fi','fr','he','hi','it','ja','ko','ms','nl','no','pl','pt','ru','sv','sw','tr','zh']
CAPABILITIES={
 'piper-tts':cap(['tts'],{},['English'],22050,cpu=True,cuda=False),
 'f5-tts':cap(['clone'],{'speed':number(.5,1.5,.05,1),'nfe_step':number(16,48,1,32)},['English','Chinese'],24000,True,True,cpu=True,cuda=True),
 'e2-tts':cap(['clone'],{'speed':number(.5,1.5,.05,1),'nfe_step':number(16,48,1,32)},['English','Chinese'],24000,True,True,cpu=True,cuda=True),
 'xtts-v2':cap(['clone'],{'language':select(['en','es','fr','de','it','pt','pl','tr','ru','nl','cs','ar','zh-cn','hu','ko','ja','hi'],'en')},['en','es','fr','de','it','pt','pl','tr','ru','nl','cs','ar','zh-cn','hu','ko','ja','hi'],24000,True,cpu=True,cuda=True),
 'voxcpm':cap(['tts','clone'],{'guidance':number(1,4,.1,2),'inference_steps':number(4,30,1,10)},['English','Chinese'],16000,False,True,cpu=True,cuda=True),
 'chatterbox-original':cap(['tts','clone'],{},['English'],24000,cpu=True,cuda=False),
 'chatterbox-turbo':cap(['tts','clone'],{},['English'],24000,cpu=True,cuda=False),
 'chatterbox-multilingual':cap(['tts','clone'],{'language':select(CHATTER_LANG,'en')},CHATTER_LANG,24000,cpu=True,cuda=False),
 'parler-tts':cap(['design'],{'direction':{'type':'text','default':''}},['English'],44100,cpu=True,cuda=True),
 'moss-tts-nano':cap(['tts','clone'],{'speaker':select(MOSS_VOICES,'Ava'),'seed':number(0,2147483647,1,42)},['Auto'],48000,cpu=True,cuda=False,channels=2,voice_presets=MOSS_VOICES),
 'qwen3-tts-0-6b':cap(['clone'],QWEN_SETTINGS,QWEN_LANG,24000,True,False,cpu=True,cuda=True),
 'qwen3-tts-1-7b':cap(['clone'],QWEN_SETTINGS,QWEN_LANG,24000,True,False,cpu=True,cuda=True),
 'qwen3-tts-voice-design':cap(['design'],{**QWEN_SETTINGS,'direction':{'type':'text','default':''}},QWEN_LANG,24000,cpu=True,cuda=True),
 'kokoro-82m':cap(['tts'],{'speaker':select(KOKORO_VOICES,'af_heart'),'speed':number(.5,2,.05,1)},['English'],24000,cpu=True,cuda=True,voice_presets=KOKORO_VOICES),
 'zonos3-mini':cap(['tts','clone'],{'seed':number(0,2147483647,1,42)},['English'],44100,cpu=True,cuda=False,max_text=500),
 'voxcpm2':cap(['tts','clone','design'],{'direction':{'type':'text','default':''},'guidance':number(1,4,.1,2),'inference_steps':number(4,30,1,10),'seed':number(0,2147483647,1,42)},VOX_LANG,48000,cpu=True,cuda=True),
}
def capabilities(entry):
    """Only dispatch-backed task contracts; known references are not controls."""
    value=CAPABILITIES.get(entry.get('id'))
    if not value:return None
    return {**value,'restricted':False,'terms':entry.get('license'),'verification':'Native adapter; generation is not benchmarked until tested locally.'}
def validate(entry,settings,reference):
    info=capabilities(entry)
    if not info:return
    if settings.get('device')=='cuda' and not info.get('cuda'):raise ValueError('Selected voice model supports CPU inference only.')
    task=settings.get('task') or info['tasks'][0]
    if task not in info['tasks']:raise ValueError('Selected voice model does not support '+str(task)+'.')
    if task=='clone' and not reference:raise ValueError('Choose an authorized reference voice first.')
    if task=='clone' and info.get('requires_transcript') and not str(settings.get('reference_transcript') or '').strip():raise ValueError('Enter the words spoken in the reference recording.')
    if task=='design' and not str(settings.get('direction','')).strip():raise ValueError('Describe the voice you want to design.')
    if task!='clone' and reference:raise ValueError('Reference audio is not used for this selected task.')
    for key,desc in info['controls'].items():
        if key not in settings or settings[key] in ('',None):continue
        value=settings[key]
        if desc['type']=='number':
            if isinstance(value,bool) or not math.isfinite(float(value)) or not desc['min']<=float(value)<=desc['max']:raise ValueError(key+' is outside the supported range.')
        elif desc['type']=='select' and value not in desc['choices']:raise ValueError('Unsupported '+key+'.')
        elif desc['type']=='text' and len(str(value))>1000:raise ValueError('Voice direction is too long.')
def run(request,device,dtype,metrics):
    import numpy as np
    import soundfile as sf
    import torch
    path=Path(request['model_path']);out=Path(request['output']);settings=request.get('settings',{});kind=request['adapter'];ident=request.get('model_id');prompt=str(request['prompt']);load=request.get('mode')=='load'
    if not ident and kind=='qwen-tts':ident='qwen3-tts-0-6b' # backward-compatible request fixture
    capinfo=CAPABILITIES[ident];task=settings.get('task') or capinfo['tasks'][0];ref=request.get('reference');load_start=time.perf_counter()
    if not load:validate({'id':ident},settings,ref)
    if kind in ('xtts','flow-tts'):
        if kind=='xtts':
            from TTS.tts.configs.xtts_config import XttsConfig
            from TTS.tts.models.xtts import Xtts
            config=XttsConfig()
            config.load_json(str(path/'config.json'))
            model=Xtts.init_from_config(config)
            model.load_checkpoint(config,checkpoint_dir=str(path),eval=True)
            model.to(device)
        else:
            from f5_tts.api import F5TTS
            f5=ident=='f5-tts'
            preset='F5TTS_v1_Base' if f5 else 'E2TTS_Base'
            checkpoint=path/preset/('model_1250000.safetensors' if f5 else 'model_1200000.safetensors')
            model=F5TTS(model=preset,ckpt_file=str(checkpoint),vocab_file=str(path/preset/'vocab.txt') if f5 else '',
                        vocoder_local_path=str(path/'vocos'),device=device)
        metrics['load_seconds']=time.perf_counter()-load_start
        if load:metrics['validation']='speech weights loaded';return
        if request.get('engine_status'):Path(request['engine_status']).write_text('running',encoding='ascii')
        started=time.perf_counter()
        with torch.inference_mode():
            if kind=='xtts':
                result=model.synthesize(prompt,config,speaker_wav=str(ref),language=settings.get('language') or 'en')
                wave,rate=result['wav'],int(config.audio.output_sample_rate)
            else:
                wave,rate,_=model.infer(ref_file=str(ref),ref_text=settings['reference_transcript'],gen_text=prompt,
                                        speed=float(settings.get('speed',1.0)),nfe_step=int(settings.get('nfe_step',32)),progress=None)
    elif kind=='chatterbox':
        if device!='cpu':raise ValueError('Chatterbox 0.1.7 requires the isolated CPU profile.')
        if ident=='chatterbox-original':
            from chatterbox.tts import ChatterboxTTS as Model
        elif ident=='chatterbox-multilingual':
            from chatterbox.mtl_tts import ChatterboxMultilingualTTS as Model
        elif ident=='chatterbox-turbo':
            from chatterbox.tts_turbo import ChatterboxTurboTTS as Model
        else:raise ValueError('Unknown Chatterbox variant.')
        model=Model.from_local(path,device='cpu')
        metrics['model_load_seconds']=time.perf_counter()-load_start
        if load:metrics['validation']='local speech model loaded';return
        args={'audio_prompt_path':str(ref)} if task=='clone' else {}
        if ident=='chatterbox-multilingual':args['language_id']=settings.get('language') or 'en'
        started=time.perf_counter()
        with torch.inference_mode():wave=model.generate(prompt,**args)
        rate=model.sr
    elif kind=='parler':
        from parler_tts import ParlerTTSForConditionalGeneration
        from transformers import AutoTokenizer
        tok=AutoTokenizer.from_pretrained(path,local_files_only=True,trust_remote_code=False)
        model=ParlerTTSForConditionalGeneration.from_pretrained(path,local_files_only=True,use_safetensors=True).eval().to(device)
        metrics['model_load_seconds']=time.perf_counter()-load_start
        if load:metrics['validation']='Parler model and tokenizer loaded';return
        direction=tok(settings['direction'],return_tensors='pt').input_ids.to(device)
        script=tok(prompt,return_tensors='pt').input_ids.to(device)
        started=time.perf_counter()
        with torch.inference_mode():wave=model.generate(input_ids=direction,prompt_input_ids=script)
        rate=model.config.sampling_rate
    elif kind=='qwen-tts':
        from qwen_tts import Qwen3TTSModel
        model=Qwen3TTSModel.from_pretrained(str(path),device_map=device,dtype=dtype,attn_implementation='sdpa',local_files_only=True)
        metrics['load_seconds']=time.perf_counter()-load_start
        if load:metrics['validation']='speech weights loaded';return
        options={k:(int(settings[k]) if k=='max_new_tokens' else float(settings[k])) for k in ('temperature','top_p','max_new_tokens') if settings.get(k) not in (None,'')};language=settings.get('language') or 'Auto'
        started=time.perf_counter()
        if task=='design':audio,rate=model.generate_voice_design(text=prompt,language=language,instruct=settings['direction'],**options)
        else:
            transcript=str(settings.get('reference_transcript') or '').strip();audio,rate=model.generate_voice_clone(text=prompt,language=language,ref_audio=ref,ref_text=transcript or None,x_vector_only_mode=not bool(transcript),**options)
        wave=audio[0]
    elif kind=='kokoro-tts':
        from kokoro import KModel,KPipeline
        model=KModel(repo_id='hexgrad/Kokoro-82M',config=str(path/'config.json'),model=str(path/'kokoro-v1_0.pth')).to(device).eval()
        metrics['load_seconds']=time.perf_counter()-load_start
        # Verify the complete local phonemizer and weights path; no model fetch.
        import spacy
        if not spacy.util.is_package('en_core_web_sm'):raise RuntimeError('Repair Kokoro dependencies: offline English phonemizer is missing.')
        speaker=settings.get('speaker') or 'af_heart';voice=path/'voices'/(speaker+'.pt')
        pipeline=KPipeline(lang_code=speaker[0],model=model,repo_id='hexgrad/Kokoro-82M',device=device)
        if load:
            if not voice.is_file():raise RuntimeError('Repair Kokoro: missing preset voice.')
            metrics['validation']='speech weights and offline phonemizer loaded';return
        started=time.perf_counter();chunks=[]
        for _,_,chunk in pipeline(prompt,voice=str(voice),speed=float(settings.get('speed',1))):
            if chunk is not None:chunks.append(chunk.detach().float().cpu().numpy() if hasattr(chunk,'detach') else np.asarray(chunk,dtype=np.float32))
        if not chunks:raise ValueError('Voice model produced no audio.')
        wave=np.concatenate(chunks);rate=24000
    elif kind in ('voxcpm2-tts','voxcpm1-tts'):
        from voxcpm import VoxCPM
        model=VoxCPM.from_pretrained(str(path),local_files_only=True,load_denoiser=False,optimize=False,device=device)
        metrics['dtype']=str(model.tts_model.config.dtype)
        metrics['load_seconds']=time.perf_counter()-load_start
        if load:metrics['validation']='speech weights loaded';return
        direction=str(settings.get('direction') or '').strip()
        opts={'text':('('+direction.replace('(','').replace(')','')+')' if direction else '')+prompt,'cfg_value':float(settings.get('guidance',2.0)),'inference_timesteps':int(settings.get('inference_steps',10)),'normalize':False,'denoise':False}
        if settings.get('seed') not in ('',None):
            # VoxCPM 2.0.3 does not accept seed in generate(); seed its actual PyTorch RNG.
            torch.random.default_generator.manual_seed(int(settings['seed']))
            if device=='cuda':torch.cuda.manual_seed_all(int(settings['seed']))
        if task=='clone':
            if kind=='voxcpm2-tts':opts['reference_wav_path']=ref
            if str(settings.get('reference_transcript') or '').strip():opts.update(prompt_wav_path=ref,prompt_text=settings['reference_transcript'])
        started=time.perf_counter();wave=model.generate(**opts);rate=model.tts_model.sample_rate
    elif kind=='moss-onnx-tts':
        from onnx_tts_runtime import OnnxTtsRuntime
        runtime=OnnxTtsRuntime(model_dir=path/'MOSS-TTS-Nano-100M-ONNX',thread_count=4,max_new_frames=375,sample_mode='fixed',execution_provider='cpu',output_dir=out.parent)
        metrics['load_seconds']=time.perf_counter()-load_start
        if load:metrics['validation']='local ONNX speech and tokenizer sessions loaded';return
        started=time.perf_counter()
        runtime.synthesize(text=prompt,voice=settings.get('speaker') or 'Ava',prompt_audio_path=ref if task=='clone' else None,output_audio_path=str(out),sample_mode='fixed',do_sample=True,streaming=False,max_new_frames=375,voice_clone_max_text_tokens=75,enable_wetext=False,enable_normalize_tts_text=True,seed=int(settings.get('seed',42)))
        wave,rate=sf.read(out,dtype='float32',always_2d=True)
        if rate!=48000 or wave.shape[1]!=2 or not len(wave) or not np.isfinite(wave).all():raise ValueError('Invalid native MOSS stereo audio.')
        elapsed=time.perf_counter()-started;seconds=len(wave)/rate
        metrics.update(generation_seconds=elapsed,first_audio_seconds=elapsed,audio_duration_s=seconds,real_time_factor=elapsed/seconds,streaming=False,first_audio_note='Complete local waveform, excluding model loading.',sample_rate=rate,channels=2,device='cpu')
        return
    else:raise ValueError('Unknown TTS adapter.')
    if kind=='flow-tts':metrics['inference_steps']=int(settings.get('nfe_step',32))
    if kind in ('voxcpm1-tts','voxcpm2-tts'):metrics['inference_steps']=int(settings.get('inference_steps',10))
    if hasattr(wave,'detach'):wave=wave.detach().float().cpu().numpy()
    wave=np.asarray(wave,dtype=np.float32).squeeze()
    if wave.ndim!=1 or len(wave)==0 or not np.isfinite(wave).all():raise ValueError('Voice model returned invalid mono PCM.')
    if int(rate)!=capinfo['native_rate']:raise ValueError('Unexpected native sample rate from the selected voice model.')
    elapsed=time.perf_counter()-started;sf.write(out,wave,int(rate));seconds=len(wave)/rate
    metrics.update(generation_seconds=elapsed,first_audio_seconds=elapsed,audio_duration_s=seconds,real_time_factor=elapsed/seconds,streaming=False,first_audio_note='Complete local waveform, excluding model loading.',sample_rate=rate,channels=1)
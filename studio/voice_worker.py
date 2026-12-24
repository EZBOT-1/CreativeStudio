import sys,json,time,os,importlib.util
from pathlib import Path
from model_storage import managed_folder
root,text,reference,output,model_id,transcript,instruction,*extra=sys.argv[1:]
settings=json.loads(extra[0]) if extra else {}
started=time.perf_counter();measurements={}
if importlib.util.find_spec('qwen_tts') is None:sys.path.insert(0,str(Path(root)/'Qwen3TTS/packages'))
if model_id=='voice_breeze':
    sys.path.insert(0,str(Path(root)/'breeze-tts-main'))
    sys.argv=['infer.py',str(managed_folder(Path(root)/'CreativeStudio','BreezeTTS2/model')),'--no-fast-all','--text',text,'--ref-audio',reference,'--ref-text',transcript,'--output',output]
    if instruction.strip():sys.argv+=['--instruction',instruction]
    sys.argv+=['--cfg-scale',str(max(.1,min(10,float(settings.get('breeze_cfg',1)))))]
    import infer
    original=infer.FastBreezeStreamingRuntime.iter_audio_chunks
    def measured(self,*args,**kwargs):
        tick=time.perf_counter()
        for chunk in original(self,*args,**kwargs):
            if 'first_audio_seconds' not in measurements:measurements['first_audio_seconds']=time.perf_counter()-started
            yield chunk
        measurements['generation_seconds']=time.perf_counter()-tick
    infer.FastBreezeStreamingRuntime.iter_audio_chunks=measured
    infer.main()
    if os.environ.get('STUDIO_METRICS'):Path(os.environ['STUDIO_METRICS']).write_text(json.dumps(measurements))
    raise SystemExit(0)
import torch, soundfile as sf
torch.set_num_threads(min(8,os.cpu_count() or 4))
from qwen_tts import Qwen3TTSModel
device='cuda:0' if torch.cuda.is_available() and settings.get('device','auto')!='cpu' else 'cpu'
dtype=torch.float32 if device=='cpu' else torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
model=Qwen3TTSModel.from_pretrained(str(settings.get('model_path') or managed_folder(Path(root)/'CreativeStudio','Qwen3TTS/model')),device_map=device,dtype=dtype,attn_implementation='sdpa')
options={}
if settings.get('temperature'):options['temperature']=max(.1,min(2,float(settings['temperature'])))
if settings.get('top_p'):options['top_p']=max(.1,min(1,float(settings['top_p'])))
if settings.get('max_new_tokens'):options['max_new_tokens']=max(128,min(4096,int(settings['max_new_tokens'])))
language=settings.get('language') or 'English'
if language not in {'Auto','Chinese','English','Japanese','Korean','German','French','Russian','Portuguese','Spanish','Italian'}:raise ValueError('Unsupported Qwen language.')
ref_text=str(settings.get('reference_transcript') or transcript or '').strip()
tick=time.perf_counter();audio,rate=model.generate_voice_clone(text=text,language=language,ref_audio=reference,ref_text=ref_text or None,x_vector_only_mode=not bool(ref_text),**options)
measurements.update(generation_seconds=time.perf_counter()-tick,first_audio_seconds=time.perf_counter()-started,streaming=False,first_audio_note='Non-streaming adapter: first audio is the completed waveform.',device=device)
sf.write(output,audio[0],rate)
if os.environ.get('STUDIO_METRICS'):Path(os.environ['STUDIO_METRICS']).write_text(json.dumps(measurements))

"""Isolated local-only Transformers, Diffusers, llama.cpp, and ONNX execution."""
import json,sys,time,threading
from pathlib import Path

_warm={}

def run(request,cache=False):
    def stage(value):
        if request.get('engine_status'):
            Path(request['engine_status']).write_text(value,encoding='ascii')
    stage('loading')
    def load(factory):
        started=time.perf_counter()
        key=(kind,str(path),device,str(dtype),bool(request.get('offload')))
        hit=cache and key in _warm
        if not hit:
            _warm.clear()
            obj=factory()
            if cache:_warm[key]=obj
        else:obj=_warm[key]
        if device=='cuda':torch.cuda.synchronize()
        metrics.update(cache_hit=hit,model_load_seconds=0 if hit else time.perf_counter()-started)
        stage('running')
        return obj
    settings=request.get('settings',{})
    kind=request['adapter'];path=Path(request['model_path']).resolve();out=Path(request['output']);out.parent.mkdir(parents=True,exist_ok=True)
    metrics={'configuration':request.get('settings',{}),'model_path':str(path),'adapter':kind}
    if kind=='piper-tts':
        import wave,array
        from piper import PiperVoice
        checkpoint=path/'en/en_US/lessac/medium/en_US-lessac-medium.onnx'
        device,dtype='cpu','ONNX'
        voice=load(lambda:PiperVoice.load(str(checkpoint),use_cuda=False))
        metrics.update(device=device,dtype=dtype)
        if request.get('mode')=='load':metrics['validation']='Piper voice loaded'
        else:
            stage('running')
            started=time.perf_counter()
            with wave.open(str(out),'wb') as wav:voice.synthesize_wav(request['prompt'],wav)
            with wave.open(str(out),'rb') as wav:
                rate=wav.getframerate()
                if rate!=22050 or wav.getnchannels()!=1 or wav.getsampwidth()!=2 or wav.getnframes()<1:raise ValueError('Invalid Piper waveform.')
                seconds=wav.getnframes()/rate
                if not any(array.array('h',wav.readframes(wav.getnframes()))):raise ValueError('The Piper waveform was silent.')
            elapsed=time.perf_counter()-started
            metrics.update(generation_seconds=elapsed,audio_duration_s=seconds,real_time_factor=elapsed/seconds,sample_rate=rate,channels=1)
    elif kind=='llamacpp':
        import requests
        base=request.get('server','http://127.0.0.1:11436')
        from urllib.parse import urlparse
        if urlparse(base).hostname not in {'127.0.0.1','localhost','::1'}:raise ValueError('Only a local llama.cpp server is allowed')
        start=time.perf_counter();first=None;text='';count=0;final={}
        with requests.post(base+'/completion',json={'prompt':request['prompt'],'n_predict':request.get('max_tokens',64),'stream':True,'temperature':0},stream=True,timeout=600) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if not line.startswith(b'data: '):continue
                data=json.loads(line[6:]);content=data.get('content','')
                if content and first is None:first=time.perf_counter()
                text+=content;count+=int(bool(content));final=data if data.get('stop') else final
        elapsed=time.perf_counter()-start;timings=final.get('timings',{})
        metrics.update(time_to_first_token_s=first-start if first else None,tokens_per_second=timings.get('predicted_per_second'),prompt_tokens_per_second=timings.get('prompt_per_second'),generation_seconds=elapsed)
        out.write_text(text,encoding='utf-8')
    elif kind=='onnx':
        import onnxruntime as ort,numpy as np
        provider='CUDAExecutionProvider' if request.get('device')=='cuda' and 'CUDAExecutionProvider' in ort.get_available_providers() else 'CPUExecutionProvider'
        session=ort.InferenceSession(str(path),providers=[provider,'CPUExecutionProvider'] if provider!='CPUExecutionProvider' else [provider])
        schema=[{'name':x.name,'shape':x.shape,'type':x.type} for x in session.get_inputs()]
        if request.get('inputs') is None:metrics.update(validation='session loaded',inputs=schema,providers=session.get_providers())
        else:
            tensors={name:np.asarray(value['data'],dtype=value['dtype']) for name,value in request['inputs'].items()}
            started=time.perf_counter();values=session.run(None,tensors);metrics.update(generation_seconds=time.perf_counter()-started,providers=session.get_providers());np.savez(out,*values)
    else:
        import torch
        if kind in {'flow-tts','xtts','voxcpm1-tts','chatterbox','parler','qwen-tts','kokoro-tts','voxcpm2-tts'} and settings.get('device')=='cuda' and not torch.cuda.is_available():raise RuntimeError('CUDA was explicitly selected, but the isolated voice runtime cannot access CUDA. Repair its GPU dependencies or select CPU.')
        device='cuda' if request.get('device','auto')!='cpu' and torch.cuda.is_available() else 'cpu'
        dtype=torch.bfloat16 if device=='cuda' and torch.cuda.is_bf16_supported() else torch.float16 if device=='cuda' else torch.float32
        metrics.update(device=device,dtype=str(dtype))
        if device=='cuda':torch.cuda.reset_peak_memory_stats()
        if request.get('device')=='cuda' and request.get('strict_device') and device!='cuda':
            raise RuntimeError('The selected CUDA runtime is unavailable. Choose CPU explicitly or repair the runtime.')
        if settings.get('seed') is not None and kind=='transformers-tts':
            import random,numpy as np
            seed=int(settings['seed'])%2**32
            random.seed(seed);np.random.seed(seed);torch.manual_seed(seed)
        if kind in {'transformers-tts','transformers-music','diffusers-audio'}:
            import soundfile as sf
            options={'local_files_only':True,'torch_dtype':dtype};load_only=request.get('mode')=='load'
            if kind=='transformers-tts':
                from transformers import AutoConfig,AutoTokenizer,AutoProcessor,AutoModelForTextToWaveform
                config=AutoConfig.from_pretrained(path,local_files_only=True,trust_remote_code=False)
                if config.model_type=='bark':
                    from transformers import BarkModel
                    model,processor=load(lambda:(BarkModel.from_pretrained(path,**options).to(device),AutoProcessor.from_pretrained(path,local_files_only=True,trust_remote_code=False)))
                    if not load_only:
                        tick=time.perf_counter();audio=model.generate(**processor(request['prompt'],return_tensors='pt').to(device));rate=model.generation_config.sample_rate
                else:
                    model,tokenizer=load(lambda:(AutoModelForTextToWaveform.from_pretrained(path,local_files_only=True,trust_remote_code=False).to(device),AutoTokenizer.from_pretrained(path,local_files_only=True,trust_remote_code=False)))
                    metrics['dtype']=str(next(model.parameters()).dtype)
                    if not load_only:
                        tick=time.perf_counter()
                        with torch.inference_mode():audio=model(**tokenizer(request['prompt'],return_tensors='pt').to(device)).waveform
                        rate=model.config.sampling_rate
            elif kind=='transformers-music':
                from transformers import AutoProcessor,MusicgenForConditionalGeneration
                processor,model=load(lambda:(AutoProcessor.from_pretrained(path,local_files_only=True,trust_remote_code=False),MusicgenForConditionalGeneration.from_pretrained(path,**options).to(device)))
                if not load_only:
                    if request.get('reference'):raise ValueError('This MusicGen adapter supports text-to-music. Remove the reference song, or select ACE-Step for reference audio.')
                    duration=float(request.get('settings',{}).get('duration',10))
                    if not 1<=duration<=30:raise ValueError('MusicGen supports up to 30 seconds, including any audio reference context.')
                    if request.get('settings',{}).get('lyrics'):raise ValueError('This MusicGen adapter generates instrumental music; lyrics are not supported.')
                    inputs=processor(text=[request['prompt']],padding=True,return_tensors='pt').to(device);tick=time.perf_counter()
                    with torch.inference_mode():audio=model.generate(**inputs,max_new_tokens=int(duration*50),do_sample=True)
                    rate=model.config.audio_encoder.sampling_rate
            else:
                model_name=request.get('model_name')
                stable=model_name=='Stable Audio Open'
                if stable:
                    from diffusers import StableAudioPipeline as pipeline_class
                elif model_name=='AudioLDM 2':
                    from importlib.metadata import version
                    from adapters import AUDIOLDM2_PINS
                    if any(version(name)!=expected for name,expected in AUDIOLDM2_PINS.items()):
                        raise RuntimeError('Repair the dedicated AudioLDM 2 runtime in Manage Models. The GPT-2 audio pipeline needs its tested dependency versions.')
                    from transformers import GPT2Model
                    if not callable(getattr(GPT2Model,'_update_model_kwargs_for_generation',None)):
                        raise RuntimeError('AudioLDM 2 dependency lacks GPT-2 generation support. Repair its dedicated runtime; existing audio and voice models will stay unchanged.')
                    from diffusers import AudioLDM2Pipeline as pipeline_class
                    options=dict(options,use_safetensors=True,trust_remote_code=False)
                else:
                    raise ValueError('Unknown local Diffusers sound model.')
                def audio_pipeline():
                    pipeline=pipeline_class.from_pretrained(path,**options)
                    if request.get('offload') and device=='cuda':pipeline.enable_model_cpu_offload()
                    else:pipeline.to(device)
                    return pipeline
                pipeline=load(audio_pipeline)
                if not load_only:
                    if request.get('reference'):raise ValueError('This audio adapter supports text-to-audio. Select ACE-Step to use a reference song.')
                    settings=request.get('settings',{});duration=float(settings.get('duration',10));tick=time.perf_counter();args={'prompt':request['prompt'],'num_inference_steps':int(settings.get('steps',30))}
                    if settings.get('sound_fx'):
                        from sound_fx import MODELS,arguments
                        family=settings['sound_fx']
                        if family not in MODELS or MODELS[family]['name']!=request.get('model_name'):
                            raise ValueError('The selected sound-effect settings do not match this local pipeline.')
                        args=arguments(family,request['prompt'],settings,torch,device)
                    else:
                        args.update({'audio_end_in_s':duration} if stable else {'audio_length_in_s':duration})
                    audio=pipeline(**args).audios[0]
                    rate=pipeline.vae.sampling_rate if stable else pipeline.vocoder.config.sampling_rate
            if load_only:metrics['validation']='Audio model weights loaded'
            else:
                elapsed=time.perf_counter()-tick
                if isinstance(audio,torch.Tensor):audio=audio.detach().float().cpu().numpy()
                import numpy as np
                audio=np.asarray(audio).squeeze()
                if audio.ndim==2 and audio.shape[0]<=2:audio=audio.T
                if not audio.size or not np.isfinite(audio).all():raise ValueError('Invalid waveform. No audio was exported.')
                sf.write(out,audio,rate);seconds=len(audio)/rate;metrics.update(generation_seconds=elapsed,audio_duration_s=seconds,real_time_factor=elapsed/seconds,first_audio_seconds=elapsed,first_audio_note='Non-streaming waveform completion, excluding model loading.')
        elif kind in {'flow-tts','xtts','voxcpm1-tts','chatterbox','parler','qwen-tts','kokoro-tts','voxcpm2-tts','moss-onnx-tts'}:
            from voice_adapters import run as run_voice
            run_voice(request,device,dtype,metrics)
            if 'load_seconds' in metrics:metrics['model_load_seconds']=metrics['load_seconds']
        elif kind=='transformers':
            from transformers import AutoTokenizer,AutoModelForCausalLM,AutoConfig,AutoModelForImageTextToText
            options={'torch_dtype':dtype,'local_files_only':True,'trust_remote_code':False}
            if request.get('offload') and device=='cuda':
                available=torch.cuda.mem_get_info()[0];reserve=float(settings.get('gpu_reserve_gb',1))*1024**3
                import psutil
                ram_budget=min(psutil.virtual_memory().available*.85,psutil.virtual_memory().total*float(settings.get('ram_percent',70))/100)
                options.update(device_map='auto',max_memory={0:max(256*1024**2,int(available-reserve)),'cpu':max(256*1024**2,int(ram_budget))},offload_folder=str(out.parent/'offload'))
            config=AutoConfig.from_pretrained(path,local_files_only=True,trust_remote_code=False)
            model_class=AutoModelForImageTextToText if config.model_type=='gemma3' else AutoModelForCausalLM
            def text_pipeline():
                tokenizer=AutoTokenizer.from_pretrained(path,local_files_only=True,trust_remote_code=False)
                model=model_class.from_pretrained(path,**options)
                if 'device_map' not in options:model.to(device)
                return model,tokenizer
            model,tokenizer=load(text_pipeline)
            if request.get('mode')=='load':metrics['validation']='model weights loaded'
            else:
                inputs=tokenizer(request['prompt'],return_tensors='pt')
                prompt_count=inputs.input_ids.shape[1]
                context=getattr(getattr(config,'text_config',config),'max_position_embeddings',None)
                if request.get('mode')=='chat' and context and prompt_count+request.get('max_tokens',64)>context:
                    raise ValueError('The model context is too small for this message. Choose a larger-context model or split the text.')
                inputs=inputs.to(next(model.parameters()).device)
                def sync():
                    if device=='cuda':torch.cuda.synchronize()
                # The streamer already measures first token latency. Avoid a second
                # prompt evaluation and the full uncached vocabulary tensor.
                class Stream:
                    def __init__(self):self.prompt=True;self.first=None
                    def put(self,tokens):
                        if self.prompt:self.prompt=False
                        elif self.first is None:self.first=time.perf_counter()
                    def end(self):pass
                stream=Stream();sync();started=time.perf_counter()
                with torch.inference_mode():result=model.generate(**inputs,max_new_tokens=request.get('max_tokens',64),do_sample=False,streamer=stream)
                sync();elapsed=time.perf_counter()-started;count=result.shape[1]-prompt_count
                out.write_text(tokenizer.decode(result[0,prompt_count:],skip_special_tokens=True),encoding='utf-8')
                metrics.update(generation_seconds=elapsed,generated_tokens=count,tokens_per_second=count/elapsed,time_to_first_token_s=stream.first-started if stream.first else None,prompt_tokens=prompt_count)
        elif kind=='diffusers':
            from diffusers import AutoPipelineForText2Image
            model=request.get('model_id')
            control=model in {'controlnet-sd15-canny','controlnet-sd15-depth'}
            direct=model in {'flux-1-kontext-dev','qwen-image-edit'}
            edit=control or direct or settings.get('engine_edit') is True
            load_only=request.get('mode')=='load'
            if edit and not load_only and not request.get('reference'):
                raise ValueError('Choose a source image for the selected editor.')
            if edit and cache:raise ValueError('Reference jobs require an isolated inference process.')
            def image_pipeline():
                cls=AutoPipelineForText2Image
                opts=dict(torch_dtype=dtype,local_files_only=True,use_safetensors=True)
                folder=path
                if control:
                    from diffusers import ControlNetModel,StableDiffusionControlNetPipeline
                    net=ControlNetModel.from_pretrained(path,**opts)
                    if load_only:return net
                    folder=Path(request['control_base'])
                    cls=StableDiffusionControlNetPipeline
                    opts.update(controlnet=net)
                elif model=='flux-1-kontext-dev':
                    from diffusers import FluxKontextPipeline as cls
                elif model=='qwen-image-edit':
                    from diffusers import QwenImageEditPipeline as cls
                elif edit:
                    from diffusers import AutoPipelineForImage2Image as cls
                if not edit:opts.pop('use_safetensors',None)
                pipeline=cls.from_pretrained(folder,trust_remote_code=False,**opts)
                if request.get('offload') and device=='cuda':pipeline.enable_model_cpu_offload()
                else:pipeline.to(device)
                return pipeline
            pipeline=load(image_pipeline)
            if load_only:metrics['validation']='control weights loaded' if control else 'pipeline weights loaded'
            else:
                width=int(settings.get('width',512));height=int(settings.get('height',512))
                name=str(request.get('model_name','')).lower()
                fast='turbo' in name or 'schnell' in name
                steps=int(settings.get('steps',4 if fast else 20))
                args={'prompt':request['prompt'],'num_inference_steps':steps,'generator':torch.Generator(device).manual_seed(int(settings.get('seed',42)))}
                if fast:args['guidance_scale']=0
                if edit:
                    from PIL import Image,ImageOps
                    with Image.open(request['reference'],formats=('PNG','JPEG','WEBP')) as source:
                        if source.width*source.height>32_000_000:raise ValueError('Image exceeds the pixel limit.')
                        rgba=ImageOps.exif_transpose(source).convert('RGBA')
                    # Fit to multiples of 16 without cropping, stretching or turning alpha black.
                    limit=512 if control else 1024
                    scale=min(limit/max(rgba.size),max(1,256/max(rgba.size)))
                    size=tuple(max(1,round(x*scale)) for x in rgba.size)
                    width,height=[max(64,(x+15)//16*16) for x in size]
                    photo=Image.new('RGB',(width,height),'black' if control else '#e6e6e6')
                    rgba=rgba.resize(size,Image.Resampling.LANCZOS)
                    photo.paste(rgba,((width-size[0])//2,(height-size[1])//2),rgba)
                    if control:
                        # Already prepared edge or depth map, never infer depth by grayscaling a photograph.
                        channels=photo.split()
                        if any(ch.tobytes()!=channels[0].tobytes() for ch in channels[1:]):
                            raise ValueError('Supply a grayscale control map for this model.')
                    args['image']=photo
                    if model=='qwen-image-edit':args.update(negative_prompt=' ',true_cfg_scale=4.0)
                    elif not control and not direct:args['strength']=0.65
                    metrics['conditioning']='control map' if control else 'reference image'
                args.update(width=width,height=height)
                started=time.perf_counter()
                with torch.inference_mode():image=pipeline(**args).images[0]
                if device=='cuda':torch.cuda.synchronize()
                elapsed=time.perf_counter()-started
                if not image or not image.width or not image.height:raise ValueError('The image pipeline returned no result.')
                image.save(out)
                metrics.update(seconds_per_image=elapsed,generation_seconds=elapsed,resolution=list(image.size),steps=steps)
        else:raise ValueError('No task-specific adapter is registered for '+kind)
        if device=='cuda':metrics['peak_allocated_vram_gb']=torch.cuda.max_memory_allocated()/1024**3
    try:
        import psutil
        peak=getattr(psutil.Process().memory_info(),'peak_wset',None)
        if peak:metrics['process_peak_rss_bytes']=peak
    except (ImportError,OSError):pass
    Path(request['metrics']).write_text(json.dumps(metrics,indent=2),encoding='utf-8')

if __name__=='__main__':run(json.loads(Path(sys.argv[1]).read_text(encoding='utf-8')))

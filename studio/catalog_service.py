"""Persistent metadata, truthful compatibility, reviewable installation plans."""

from pathlib import Path,PurePosixPath

import json,time,uuid,hashlib,shutil,threading,requests,os

from adapters import (adapter_for,runtime_python,runtime_plan,runtime_kind,

                      AUDIOLDM2_RUNTIME,audioldm2_environment_error)

from benchmarks import Benchmarks

from job_control import run,Cancelled

from backend_setup import recipe as backend_recipe,plan as backend_plan,install as install_backend

from free_models import eligible as free_eligible

from model_storage import physical_model_path, catalog_model_root, state as model_storage_state



# These routes actually run a managed load probe after dependencies/downloads.

_MANAGED_LOAD_ADAPTERS=frozenset(('piper-tts','flow-tts','xtts','voxcpm1-tts','chatterbox','parler','transformers','diffusers','diffusers-reference','qwen-tts','kokoro-tts','voxcpm2-tts','moss-onnx-tts','zonos3-ggml','transformers-tts',

                                 'transformers-music','diffusers-audio','triposr'))



def _payload_ready(path):

    return path.is_file() and path.stat().st_size>0





class Catalog:

    def __init__(self,app,root,groups,queue,hardware):

        self.app=Path(app);self.root=Path(root);self.groups=groups;self.queue=queue;self.hardware=hardware;self.plans={};self.jobs={}

        self.runtime_lock=threading.Lock();self.save_lock=threading.RLock()

        self.entries=json.loads((self.app/'assets/catalog.json').read_text(encoding='utf-8'))

        extra=self.app/'assets/comfy-catalog.json'

        if extra.is_file():self.entries+=json.loads(extra.read_text(encoding='utf-8'))

        from pixel_catalog import entries as pixel_entries

        self.entries+=pixel_entries(self.app)

        self.state_path=self.app/'catalog-state.json'

        try:self.state=json.loads(self.state_path.read_text(encoding='utf-8'))

        except (OSError,ValueError):self.state={'reviews':{},'local_entries':[]}

        self.entries+=self.state.get('local_entries',[]);self.benchmarks=Benchmarks(app,root,queue,hardware)

        self.entries=[e for e in self.entries if free_eligible(e) or e.get('local_path') or (e.get('voice_reference_only') and e.get('reference_only') and e.get('source_verified'))]

    def save(self):

        with self.save_lock:

            temporary=self.state_path.with_suffix('.tmp');temporary.write_text(json.dumps(self.state,indent=2),encoding='utf-8');temporary.replace(self.state_path)

    def get(self,ident):

        entry=next((e for e in self.entries if e['id']==ident),None)

        if not entry:raise ValueError('Unknown catalog entry')

        return entry

    def save_reference(self,ident,approved=False):

        if approved is not True:raise PermissionError('Approve saving the verified reference first.')

        from chat_model_import import model_link

        keys=ident if isinstance(ident,list) else [ident]

        if not 1<=len(keys)<=12 or any(not isinstance(key,str) for key in keys):

            raise ValueError('Choose up to 12 valid verified catalog entries.')

        records={}

        for key in keys:

            row=self.get(key);link=model_link(row)

            if row.get('source_verified') is not True or not link:raise ValueError('This entry has no verified source.')

            records[key]={'id':key,'name':row['name'],'category':row.get('category'),'repo':row.get('repo'),

                          'revision':row.get('revision'),'license':row.get('license'),'url':link['url'],'installed':False}

        with self.save_lock:

            refs=self.state.setdefault('saved_model_references',{})

            if any(refs.get(key)!=record for key,record in records.items()):

                refs.update(records);self.save()

        return f'{len(records)} model reference(s) saved to Models. Nothing was downloaded.'



    def model_references(self):

        from chat_model_import import model_link

        ids=set(self.state.get('saved_model_references',[]))

        return [{'id':row['id'],'name':row['name'],'category':row.get('category'),'license':row.get('license'),'url':link['url']}

                for row in self.entries if row['id'] in ids and row.get('source_verified') is True and (link:=model_link(row))]



    def selected_files(self,entry):

        import fnmatch

        if entry['id'] in {'piper-tts','f5-tts','e2-tts','xtts-v2'} and adapter_for(entry).implemented:
            base='en/en_US/lessac/medium/en_US-lessac-medium.onnx'
            keep={'piper-tts':{base,base+'.json'},'xtts-v2':{'config.json','model.pth','vocab.json','LICENSE.txt'},
                  'f5-tts':{'F5TTS_v1_Base/model_1250000.safetensors','F5TTS_v1_Base/vocab.txt'},
                  'e2-tts':{'E2TTS_Base/model_1200000.safetensors'}}[entry['id']]
            files=[f for f in entry['files'] if f['name'] in keep]
            if {f['name'] for f in files}!=keep:raise ValueError('The reviewed speech manifest is incomplete.')
            return files
        if entry.get('id','').startswith('chatterbox-') and adapter_for(entry).id=='chatterbox':
            # Pinned local loaders read different vocoder files. Never download a second codec as a fallback.
            keep={'conds.pt','ve.safetensors','s3gen.safetensors','t3_cfg.safetensors','tokenizer.json'}
            if entry['id']=='chatterbox-multilingual':
                keep={'conds.pt','ve.pt','s3gen.pt','t3_mtl23ls_v2.safetensors','grapheme_mtl_merged_expanded_v1.json'}
            elif entry['id']=='chatterbox-turbo':
                keep={'conds.pt','ve.safetensors','s3gen_meanflow.safetensors','t3_turbo_v1.safetensors','tokenizer_config.json','special_tokens_map.json','added_tokens.json','vocab.json','merges.txt','t3_turbo_v1.yaml'}
            files=[f for f in entry['files'] if f['name'] in keep]
            if {f['name'] for f in files}!=keep:raise ValueError('The approved voice checkpoint list is incomplete.')
            return files
        if entry.get('voice_file_manifest'):return list(entry.get('files',[]))
        allfiles=entry.get('files',[]);has_safe=any(f['name'].endswith('.safetensors') for f in allfiles);pipeline=any(f['name']=='model_index.json' for f in allfiles)

        native=backend_recipe(self.app,entry);patterns=(native or {}).get('file_patterns')

        if patterns:return [f for f in allfiles if any(fnmatch.fnmatchcase(f['name'],pattern) for pattern in patterns)]

        files=[]

        for f in allfiles:

            name=f['name']

            if not native and has_safe and name.endswith(('.bin','.pt','.pth','.ckpt')):continue

            if '.fp16.' in name or '.bf16.' in name or name.endswith(('.py','.ipynb','.sh','.bat','.exe','.gguf','.onnx','.msgpack','.h5')):continue

            if pipeline and '/' not in name and name!='model_index.json':continue

            if not name.endswith(('.json','.txt','.model','.safetensors','.bin','.pt','.pth','.yaml','.yml','.ckpt','.tiktoken','.jinja')):continue

            files.append(f)

        return files

    def model_path(self,entry):

        path=self._backend_model_path(entry)

        return path if entry.get('local_path') else physical_model_path(self.app,path,category=entry.get('category'))

    def _backend_model_path(self,entry):

        if entry.get('local_path'):return Path(entry['local_path'])

        if entry['id']=='triposr':return self.root/'TripoSR-model'

        legacy=entry.get('legacy_id')

        if legacy in self.groups:

            file=self.groups[legacy][1][0][3]

            if legacy=='voice_qwen':return self.root/'Qwen3TTS/model'

            if legacy=='voice_breeze':return self.root/'BreezeTTS2/model'

            return file

        return self.root/'CatalogModels'/entry['id']/str(entry.get('revision','unverified'))

    def installed(self,e):

        try:

            return self._installed(e)

        except OSError as error:

            if not isinstance(error,(FileNotFoundError,PermissionError)) and getattr(error,'winerror',None) not in {21,448}:

                raise

            # A missing, offline or blocked model path should not empty every picker.

            return False



    def _installed(self,e):

        if e.get('reference_only'):return False

        def model_file(path, size=None):

            path = physical_model_path(self.app, path)

            return path.is_file() and (size is None or path.stat().st_size == size)

        if e.get('pixel_id'):

            from pixel_catalog import files

            return (self.root/'PixelBackends/runtime-ready.json').is_file() and all(model_file(f['destination'], f['size']) for f in files(e,self.root))

        if e['id']=='triposr':

            if self.state.get('installations',{}).get(e['id'],{}).get('load_test') in {'pending','failed'}:

                return False

            path=self.model_path(e)

            return (runtime_python(self.root,'triposr').is_file() and

                    (self.root/'TripoSR-main/tsr/system.py').is_file() and

                    model_file(path/'dino-config.json',454) and

                    all(model_file(path/name, size) for name,size in (

                        ('model.ckpt',1677246742),('config.yaml',987))))

        if e.get('id')=='nemotron-labs-image-30b-a3b':

            from nemotron_image_setup import nodes_ready

            if not nodes_ready(self.root):

                return False

        if e.get('template'):
            # Workflow checkpoints are shared with ComfyUI, not stored in a separate
            # generic catalog installation directory. Verify their exact recorded sizes
            # and the corresponding runtime; graph/inference validation is still separate.
            records=e.get('template_files')
            if not isinstance(records,list) or not records or not all(isinstance(record,dict) for record in records):return False
            if e.get('source_verified') is not True or not free_eligible(e):return False
            portable=self.root/'ComfyUI_windows_portable'
            if e.get('pixel_runtime'):
                runtime_ok=(portable/'ComfyUI/main.py').is_file() and (self.root/'Runtimes/pixel-comfy/Scripts/python.exe').is_file() and (self.root/'PixelBackends/runtime-ready.json').is_file()
            else:
                from runtime_setup import portable_comfy_ready
                managed=self.root/'Runtimes/comfy'
                runtime_ok=portable_comfy_ready(portable) or ((portable/'ComfyUI/main.py').is_file() and (managed/'Scripts/python.exe').is_file() and (managed/'device-selection.json').is_file())
            if not runtime_ok:return False
            for record in records:
                if not isinstance(record,dict) or type(record.get('size')) is not int or record['size']<=0:return False
                directory,name=record.get('directory'),record.get('destination_name')
                if not all(isinstance(v,str) and v and '\\' not in v and ':' not in v and not PurePosixPath(v).is_absolute() and all(part not in ('.','..','') for part in v.split('/')) for v in (directory,name)):return False
                if not model_file(portable/'ComfyUI/models'/directory/name,record['size']):return False
            return True

        if e.get('legacy_id') in self.groups:

            if e['legacy_id']=='rig_ai' and not all((self.root/'UniRig'/path).is_file() for path in (

                    'installation.json','.venv/Scripts/python.exe','src/model/michelangelo/models/tsal/sal_perceiver.py')):

                return False

            return all(model_file(p, size if size>=1_000_000 else None) for _,_,size,p in self.groups[e['legacy_id']][1])

        path=physical_model_path(self.app, self.model_path(e))

        if e['id'] in {'faster-whisper-turbo','rife-422','bs-roformer-dereverb'}:

            return runtime_python(self.root,adapter_for(e).id).is_file() and (path/'installation.json').is_file() and all(

                (path/f['name']).is_file() and (path/f['name']).stat().st_size==f['size'] for f in e['files'])

        if e.get('local_path'):

            return path.exists()

        if adapter_for(e).id=='zonos3-ggml':
            from zonos_native import ready,model_ready
            probe=self.state.get('installations',{}).get(e['id'],{}).get('load_test')
            return probe not in {'pending','failed'} and ready(self.app) and model_ready(path) and (path/'installation.json').is_file()

        if adapter_for(e).id in _MANAGED_LOAD_ADAPTERS:

            probe=self.state.get('installations',{}).get(e['id'],{}).get('load_test')

            if probe in {'pending','failed'}:return False

            kind=runtime_kind(e)

            if kind==AUDIOLDM2_RUNTIME and audioldm2_environment_error(self.root):return False

            files=self.selected_files(e)
            if kind=='flow-tts':
                extras=json.loads((self.app/'assets/model-extras.json').read_text(encoding='utf8')).get(e['id'],[])
                if len(extras)!=2 or not all(model_file(path/f['destination_name'],f['size']) for f in extras):return False

            return (bool(files) and runtime_python(self.root,kind).is_file() and

                    (path/'installation.json').is_file() and

                    all(model_file(path/f['name'], f['size']) for f in files))

        return (path/'installation.json').is_file()

    def list(self):

        hardware=self.hardware.snapshot();rows=[]

        from app_settings import load

        preferences=load(self.app)

        fingerprint={'cpu':hardware.get('cpu'),'gpu_names':[g['name'] for g in hardware.get('gpus',[])]}

        for entry in self.entries:

            e=dict(entry)
            # Live voice requires an independently reviewed duplex audio runtime.
            # Catalog visibility alone never enables download, inference or benchmark.
            if e.get('live_voice_reference') and e.get('reference_only'):
                e.update(status='External setup required', installed=False, install_enabled=False,
                         generate_enabled=False, benchmark_enabled=False, can_run_in_app=False,
                         recommended=False, in_app_adapter=False, backend_install_available=False,
                         backend_prepared=False, hardware_blocked=False, hardware_ineligible=False,
                         hardware_warning=False, cpu_offload_eligible=False, needs_offload=False,
                         gpu_fit=False, cpu_fit=False, speed=None, quality=None,
                         adapter='reference', compatibility=e['limitations'],
                         vram_requirement={'gb': e.get('vram_gb'), 'label':e['publisher_vram'],
                                           'kind':'External runtime reference', 'source':e['vram_source'],
                                           'note':'Not a CreativeStudio measurement or guaranteed minimum.'})
                rows.append(e)
                continue
            adapter=adapter_for(e);installed=self.installed(e);e['adapter']=adapter.id;e['backend']=adapter.backend

            upstream=backend_recipe(self.app,e);e['backend_install_available']=bool(upstream);e['in_app_adapter']=adapter.implemented

            ready=self.root/'ModelBackends'/e['id']/'backend-ready.json'

            if e['id']=='nemotron-labs-image-30b-a3b':

                e['backend']='Shared ComfyUI · Nemotron Image'

            e['backend_prepared']=ready.is_file();e['free_use']='Free local use; license conditions apply'

            latest=self.app/'benchmarks'/e['id']/'latest.json'

            try:measurement=json.loads(latest.read_text())

            except (OSError,ValueError):measurement=None

            prior=self.state.get('validations',{}).get(e['id'])

            validated=bool(prior and prior.get('hardware')==fingerprint and prior.get('evidence') and all(physical_model_path(self.app,p).is_file() for p in prior['evidence']))

            parameters=e.get('parameters');lower=round(parameters*2/1e9,2) if parameters else None

            e['weight_memory_lower_bound_gb']=lower

            e['memory_note']='FP16 parameter storage lower bound only; excludes activations, caches and support models. Not measured VRAM.'

            status='Installed and tested' if installed and (measurement or validated) else 'Installed but untested' if installed else 'Unverified' if not e.get('source_verified') else 'Requires additional backend' if not adapter.implemented else 'Available to download'

            compatibility='Pending validation on detected hardware'

            if not hardware.get('cuda_driver_detected') and e['category'] in ('3D','Rigging') and e.get('legacy_id'):

                compatibility='CUDA required for this inference adapter';status='Unsupported' if not installed else 'Installed but untested'

            elif lower and hardware.get('gpus') and lower>max((g.get('vram_gb') or 0 for g in hardware['gpus']),default=0) and not installed:compatibility='Requires quantization or CPU offloading';status='Requires quantization or offloading' if e.get('source_verified') else status

            elif adapter.cpu and not hardware.get('cuda_driver_detected'):compatibility='CPU backend possible; performance untested'

            if lower and hardware.get('ram_gb') and lower>hardware['ram_gb']:compatibility='Full precision weights exceed system RAM; use a verified quantization';status='Too large for practical use'

            if installed and validated:compatibility='Inference tested on this hardware; standardized benchmark not run' if not measurement else 'Inference and benchmark tested on this hardware'

            e.update(status=status,installed=installed,compatibility=compatibility,benchmark=measurement,prior_validation=prior if validated else None,

              speed=measurement.get('speed_rating') if measurement else None,quality=None,user_review=self.state.get('reviews',{}).get(e['id']),

              install_enabled=bool(e.get('source_verified') and (adapter.implemented or upstream)),

              benchmark_enabled=bool(installed and (e.get('legacy_id') in {'voice_qwen','voice_breeze','image','music','llm','pixal','trellis','rig_ai'} or adapter.id in {'transformers','diffusers','qwen-tts','kokoro-tts','voxcpm2-tts','moss-onnx-tts'})),

              generate_enabled=installed and adapter.implemented and adapter.id in ('piper-tts','flow-tts','xtts','voxcpm1-tts','chatterbox','parler','transformers','diffusers','qwen-tts','kokoro-tts','voxcpm2-tts','moss-onnx-tts','zonos3-ggml','transformers-tts','transformers-music','diffusers-audio','triposr'),

              recommended=bool(installed and measurement and measurement.get('hardware',{}).get('cpu')==hardware.get('cpu') and measurement.get('hardware',{}).get('gpus')==hardware.get('gpus')))

            if e.get('category')=='TTS':
                from voice_adapters import capabilities
                voice=capabilities(e)
                if voice:e['voice_capabilities']=voice
            if e.get('legacy_id') in self.groups:e['download_bytes']=sum(f[2] for f in self.groups[e['legacy_id']][1])

            elif e.get('files'):e['download_bytes']=sum(f['size'] for f in self.selected_files(e))

            if e['id']=='rife-422':

                bundled=self.app/'assets/rife422.pth'

                e['download_bytes']=bundled.stat().st_size if bundled.is_file() else 0

            e['ram_requirement']='Not measured' if not e.get('ram_gb') else str(e['ram_gb'])+' GB'

            gpu=max((g.get('vram_gb') or 0 for g in hardware.get('gpus',[])),default=0);ram=hardware.get('ram_gb') or 0

            cuda_only=e.get('legacy_id') in {'pixal','trellis','rig_ai','voice_breeze'} or str(e.get('legacy_id','')).startswith('hy3d') or e.get('template') and e['category']=='3D'

            if e['id']=='nemotron-labs-image-30b-a3b':

                cuda_only=True

            memory_warning=bool(lower and not validated and lower>gpu and hardware.get('cuda_driver_detected'))

            if e.get('template'):

                largest=max((f['size']/1e9 for f in e['template_files'] if f['directory'] in {'diffusion_models','checkpoints'}),default=0)

                if largest>gpu and hardware.get('cuda_driver_detected'):memory_warning=True

            memory_block=bool(lower and ram and lower>ram+gpu)

            e.update(hardware_warning=memory_warning,hardware_blocked=bool(memory_block or cuda_only and not hardware.get('cuda_driver_detected')),needs_offload=memory_warning,

                hardware_reason='Requires a CUDA-capable NVIDIA GPU' if cuda_only and not hardware.get('cuda_driver_detected') else 'FP16 weights exceed combined RAM and VRAM; a smaller verified quantization is required' if memory_block else 'FP16 weights exceed VRAM; CPU offloading or quantization is needed' if memory_warning else '')

            if e['hardware_blocked']:e.update(generate_enabled=False,status='Unsupported on detected hardware')

            if not adapter.implemented and upstream:

                e['status']='Native backend ready · app integration pending' if e['backend_prepared'] else 'Backend installs with model'

                e['backend']='Native backend · '+(upstream.get('repository') or ', '.join(upstream.get('packages',[])))

            if e.get('template') and memory_warning:e['hardware_reason']='The main checkpoint exceeds VRAM in its stored format; CPU offloading or quantization may be needed.'

            if e.get('gated') and not installed:e['status']='Free · publisher access required'

            if upstream and upstream.get('compatibility_error'):

                e.update(install_enabled=False,status='Backend compatibility update required',hardware_reason=upstream['compatibility_error'])

            if e.get('pixel_id'):

                e.update(download_bytes=sum(f['size'] for f in e['pixel_files']),hardware_blocked=not hardware.get('cuda_driver_detected'),generate_enabled=False)

            if e.get('pixel_id') or e.get('pixel_runtime'):

                from auto_device import select

                check=select(hardware=hardware,strict_cuda='cu128')

                if not check['compatible']:e.update(hardware_blocked=True,hardware_reason=check['reason'],install_enabled=False)

            if e.get('blackwell_only'):

                from auto_device import trellis_blackwell_error

                reason=trellis_blackwell_error(hardware)

                if reason:e.update(hardware_blocked=True,hardware_reason=reason,install_enabled=False,status='Unavailable on this GPU')

            from gpu_recommendations import recommend

            e['recommended'],e['recommendation_reason']=recommend(e,hardware,validated)

            from model_ratings import rating

            estimates=rating(e['name'],e['id'],self.app);e.update(estimates)

            if not e['speed']:e['speed']=estimates.get('estimated_speed')

            e['quality']=estimates.get('estimated_quality')

            if e.get('pixel_rating'):

                speed,quality=e['pixel_rating'];e.update(speed={'stars':speed,'value':None,'basis':'Research estimate'},quality={'stars':quality,'basis':'Research estimate'},rating_source=e['source_url'],estimated_rating_notes='Relative estimates for a 12â€“16 GB NVIDIA desktop. UltraTex uses two diffusion passes; 25 steps favors quality. GGUF reduces storage and VRAM but may reduce speed. Mesh and printer validation remain necessary.')

            from model_memory import requirements

            memory_files=self.selected_files(e) if not e.get('template') else e['template_files']

            if not memory_files and e.get('legacy_id') in self.groups:memory_files=[{'name':f[1],'size':f[2]} for f in self.groups[e['legacy_id']][1]]

            e['vram_requirement']=requirements(e,memory_files,measurement)

            from model_compatibility import classify

            e.update(classify(e,hardware,preferences))

            if e['id']=='nemotron-labs-image-30b-a3b':

                from app_settings import load

                from nemotron_image_setup import split_cards

                try:

                    two_gpu = split_cards(hardware, load(self.app), 'image')

                except ValueError:

                    two_gpu = []

                if two_gpu:

                    e.update(gpu_fit=True,cpu_offload_eligible=False,hardware_ineligible=False,

                             fit_note='Two-GPU VRAM split · free memory checked at generation',

                             compatibility='Two-GPU VRAM split available')

            e['needs_offload']=e['cpu_offload_eligible']

            if e['hardware_ineligible']:

                e.update(generate_enabled=False,recommended=False,compatibility=e['fit_note'])

            elif e['cpu_offload_eligible']:

                e['compatibility']=e['fit_note']

            e['last_updated']=e.get('last_modified') or e.get('lastModified') or e.get('updated_at')

            e['can_run_in_app']=not e['hardware_ineligible'] and bool(adapter.implemented or e.get('template'))

            if e['id']=='audioldm-2' and not installed and (self.model_path(e)/'installation.json').is_file():

                reason=audioldm2_environment_error(self.root)

                if reason:

                    e.update(status='Repair AudioLDM 2 runtime',compatibility=reason,

                             generate_enabled=False,can_run_in_app=False)

            if e.get('reference_only') and e.get('local_path'):

                e.update(status='Local reference only',compatibility='Declared metadata; no native inference adapter verified',

                         backend='Workflow review only',in_app_adapter=False,backend_install_available=False,

                         install_enabled=False,generate_enabled=False,benchmark_enabled=False,can_run_in_app=False,

                         installed=False,download_bytes=0,recommended=False,speed=None,quality=None)

            elif e.get('reference_only'):

                e.update(status='Reference only · no in-app executor',compatibility='Publisher estimates only; not tested on this PC',

                         backend='External ComfyUI · workflow review only',in_app_adapter=False,backend_install_available=False,

                         install_enabled=False,generate_enabled=False,benchmark_enabled=False,can_run_in_app=False,

                         installed=False,download_bytes=0,recommended=False,speed=None,quality=None)

            if e.get('krea_reference_only'):
                e.update(status='External setup required - review Krea license',backend='External ComfyUI - reference only',compatibility='Publisher files verified; no tested Krea-specific content filters or inference',publisher_download_bytes=e.get('publisher_download_bytes'),vram_requirement={'gb':None,'label':'Unmeasured VRAM','kind':'Unknown','note':'Model bundle storage does not predict runtime VRAM.'},hardware_ineligible=False,hardware_blocked=False,hardware_warning=False,hardware_reason='',cpu_offload_eligible=False,needs_offload=False,gpu_fit=False,fit_note='Inference and VRAM are not verified',recommendation_reason=None,estimated_speed=None,estimated_quality=None)

            if e.get('voice_reference_only'):
                e.update(backend='Publisher runtime reference only',status='Reference only - no verified local runtime',compatibility=e.get('limitations','Local compatibility remains unverified.'),publisher_download_bytes=e.get('publisher_download_bytes'))

            if e.get("id") == "direct3d-v3-1-1-native-512-int8-refine" and e.get("reference_only"):

                e.update(status="Setup required - verified workflow export only",

                         compatibility="Requires external ComfyUI 0.49.0 or newer",

                         backend="External ComfyUI - native workflow export")

            if e.get('id')=='hunyuan3d-paint-2-1' and e.get('reference_only'):

                has_headroom=gpu>=21 and hardware.get('cuda_driver_detected')

                e.update(status='External setup required â€” no in-app Paint runtime',

                         backend='Tencent Hunyuan3D-Paint â€” standalone mesh texturing',

                         compatibility=('Publisher 21 GB VRAM threshold met on paper; native dependencies and runtime are still unverified.'

                                        if has_headroom else 'Tencent recommends 21 GB VRAM at 6 views / 512; no verified lower-memory route.'))

            if adapter.id=='zonos3-ggml':
                from zonos_native import ready,hardware_supported
                e.update(speed=None,quality=None,estimated_speed=None,estimated_quality=None,
                         estimated_rating_notes='Verified native CPU recipe. No comparable quality or per-PC benchmark ratings.')
                if not hardware_supported():
                    e.update(status='AVX2/BMI2 CPU required',compatibility='The bundled native runtime requires Windows x64 AVX2/BMI2.',
                             install_enabled=False,generate_enabled=False,can_run_in_app=False,in_app_adapter=False,installed=False,recommended=False)
                elif not ready(self.app):
                    e.update(status='Repair bundled native ZONOS3 runtime',compatibility='The reviewed native CPU executable is missing or changed.',
                             install_enabled=False,generate_enabled=False,can_run_in_app=False,in_app_adapter=False,installed=False,recommended=False)
            rows.append(e)

        return rows

    def _model_download_files(self,entry, *, verify_legacy=True):
        ident=entry['id'];adapter=adapter_for(entry)
        files=[];legacy=entry.get('legacy_id');source_info={}

        if entry.get('pixel_id'):

            from pixel_catalog import files as pixel_files

            files=pixel_files(entry,self.root)

        elif entry.get('template'):

            for f in entry['template_files']:

                dest=self.root/'ComfyUI_windows_portable/ComfyUI/models'/f['directory']/f['destination_name']

                files.append({**f,'destination':str(dest)})

        elif legacy in self.groups:

            for repo,name,size,dest in self.groups[legacy][1]:

                if not verify_legacy:
                    files.append({'repo':repo,'name':name,'size':size,'destination':str(dest)})
                    continue
                if repo not in source_info:

                    r=requests.get('https://huggingface.co/api/models/'+repo,params={'blobs':'true'},timeout=40);r.raise_for_status();source_info[repo]=r.json()

                meta=source_info[repo];info=next((f for f in meta['siblings'] if f['rfilename']==name),None)

                if not info:raise ValueError('Manifest no longer contains '+name)

                files.append({'repo':repo,'revision':meta['sha'],'name':name,'size':info.get('size',size),'sha256':(info.get('lfs') or {}).get('sha256'),'git_sha1':info.get('blobId'),'destination':str(dest)})

        else:

            allfiles=self.selected_files(entry);has_safe=False

            for file in allfiles:

                name=file['name']

                if has_safe and name.endswith(('.bin','.pt','.pth','.ckpt')):continue

                if name.endswith('.gguf') and adapter.id!='zonos3-ggml':continue

                if '.fp16.' in name or '.bf16.' in name or name.endswith(('.py','.ipynb','.sh','.bat','.exe')):continue

                files.append(dict(file,repo=file.get('repo',entry['repo']) if entry.get('voice_file_manifest') else entry['repo'],revision=file.get('revision',entry['revision']) if entry.get('voice_file_manifest') else entry['revision'],name=file.get('source_name',name) if entry.get('voice_file_manifest') else name,destination=str(self.model_path(entry)/name)))

        extras_path=self.app/'assets/model-extras.json'

        if extras_path.is_file():

            for extra in json.loads(extras_path.read_text()).get(ident,[]):files.append({**extra,'destination':str(self.model_path(entry)/extra['destination_name'])})

        for file in files:

            file['destination']=str(physical_model_path(self.app,file['destination']))

        return files

    def recommendation_download(self,ident):
        # Local catalog metadata only: no network, no plan token, no installation.
        import hashlib, os
        entry=self.get(ident)
        files=self._model_download_files(entry,verify_legacy=False)
        missing=[];unknown=not files
        for f in files:
            size=f.get('size')
            if not isinstance(size,int) or isinstance(size,bool) or size<=0:
                unknown=True;continue
            path=Path(f['destination'])
            try:
                if path.is_file() and path.stat().st_size==size:continue
            except OSError:pass
            # Dedupe only when destination and verified content identity match.
            identity=f.get('sha256') or f.get('git_sha1')
            if not identity and f.get('revision'):
                identity=(f.get('repo'),f['revision'],f['name'])
            if not identity:identity=(ident,f.get('repo'),f['name'])
            key=hashlib.sha256(repr((os.path.normcase(str(path.resolve())),identity,size)).encode()).hexdigest()
            missing.append({'key':key,'bytes':size})
        return {'files':missing,'unknown':unknown,'estimated':entry.get('legacy_id') in self.groups}

    def plan(self,ident):

        if self.hardware.snapshot().get('scanning'):raise ValueError('Hardware detection is still running. Try Install again in a moment.')

        entry=self.get(ident);adapter=adapter_for(entry)

        if entry.get('reference_only'):raise ValueError('Reference only. Review the publisher workflow; no in-app installer is enabled.')

        if entry.get('blackwell_only'):

            from auto_device import trellis_blackwell_error

            reason=trellis_blackwell_error(self.hardware.snapshot())

            if reason:raise ValueError(reason)

        if entry.get('pixel_id') or entry.get('pixel_runtime'):

            from auto_device import select

            check=select(hardware=self.hardware.snapshot(),strict_cuda='cu128')

            if not check['compatible']:

                raise ValueError(check['reason'])

        if not entry.get('source_verified') or not entry.get('license'):raise ValueError('A checkpoint and license must be verified before installation is enabled.')

        if not adapter.implemented and not backend_recipe(self.app,entry):raise ValueError('No verified native-backend recipe is available.')

        if ident=='nemotron-labs-image-30b-a3b':

            from nemotron_image_setup import hardware_error

            reason=hardware_error(self.hardware.snapshot())

            if reason:

                raise ValueError(reason)

        legacy=entry.get('legacy_id')
        files=self._model_download_files(entry)

        if entry.get('gated'):

            from urllib.parse import quote

            repo=entry.get('gated_repo') or entry['repo']

            auth=self.download_headers()

            needed=[f for f in files if f['repo']==repo and

                    (not Path(f['destination']).is_file() or Path(f['destination']).stat().st_size!=f['size'])]

            if needed or not entry.get('pixel_id'):

                url='https://huggingface.co/'+repo

                if not auth:

                    return {'access_required':True,'model_url':url,'model_name':entry['name'],'needs_token':True}

                if needed:

                    f=needed[0]

                    probe=requests.head(url+'/resolve/'+quote(f['revision'],safe='')+'/'+quote(f['name']),

                                        headers=auth,timeout=30,allow_redirects=False)

                else:

                    probe=requests.get('https://huggingface.co/api/models/'+repo+'/auth-check',

                                       headers=auth,timeout=30,allow_redirects=False)

                if probe.status_code in (401,403):

                    from accounts import access_denied

                    return access_denied(auth,url,entry['name'])

                if probe.status_code not in ((200,301,302,303,307,308) if needed else (200,)):

                    raise ValueError(f'Hugging Face could not verify {repo} (HTTP {probe.status_code}).')

        remaining=sum(f['size'] for f in files if not Path(f['destination']).is_file() or Path(f['destination']).stat().st_size!=f['size'])

        free=shutil.disk_usage(self.root).free

        if remaining*1.1+2_000_000_000>free:raise ValueError('Not enough disk space for selected files plus temporary working space.')

        if adapter.id=='zonos3-ggml':
            from zonos_native import plan as native_plan
            selected_runtime=native_plan(self.app)
        else:selected_runtime=runtime_plan(self.root,runtime_kind(entry),self.hardware.snapshot().get('default_device','cpu'))
        plan={'id':uuid.uuid4().hex,'model_id':ident,'model_name':entry['name'],'license':entry['license'],'license_url':entry.get('license_url'),'files':files,

          'download_bytes':remaining,'disk_free_bytes':free,'runtime':selected_runtime,

          'requires_code_approval':True,'notice':'Approval covers listed package installation and local model loading code. No repository Python files are downloaded from model repositories. Unknown custom code is not trusted.'}

        if legacy in self.groups:

            from runtime_setup import PACK_ENGINES,setup_plan

            plan['runtime']=setup_plan('comfy' if entry.get('template') else PACK_ENGINES[legacy],self.root,self.app)

        elif not adapter.implemented:

            plan['runtime']=backend_plan(self.app,self.root,entry,self.hardware.snapshot().get('default_device','cpu'))

            plan['notice']='Installs the listed model weights and its pinned upstream backend/dependencies. This entry does not yet have an in-app generation adapter. Review native-backend platform requirements; failed dependency setup is reported.'

        if entry.get('pixel_id'):

            plan['runtime']={'engine':'pixel','python':'3.12','torch':'2.8.0+cu128','compiled_backend':'Windows NVIDIA CUDA 12.8','sources':json.loads((self.app/'assets/pixel-backends.json').read_text(encoding='utf-8')),'destination':str(self.root/'Runtimes/pixel-comfy')}

            plan['notice']='Installs the selected PixelArtistry workflow weights and its pinned local node dependencies in a separate runtime. Existing ComfyUI and shared weights are reused. '+entry['pixel_license_note']

        elif entry.get('pixel_runtime'):

            plan['runtime']={'engine':'pixel','python':'3.12','torch':'2.8.0+cu128','sources':json.loads((self.app/'assets/pixel-backends.json').read_text(encoding='utf-8')),'destination':str(self.root/'Runtimes/pixel-comfy')}

            plan['notice']='Installs the reviewed PixelArtistry image workflow and its isolated CUDA/GGUF runtime. Shared Klein, text encoder and VAE weights are reused. Free local non-commercial use under the model terms.'

        if ident=='nemotron-labs-image-30b-a3b':

            from nemotron_image_setup import NODE_REVISION

            plan['runtime']['nemotron_nodes']='Pinned Nemotron Image ComfyUI nodes: '+NODE_REVISION

            plan['notice']='Installs the Nemotron extension and both verified weight files for the shared image engine. The NVIDIA research and evaluation license applies.'

        self.plans[plan['id']]=plan;return plan

    def download_headers(self):

        from accounts import headers

        return headers(self.app)

    def install(self,plan_id,approved,*,task_panel_visible=True):

        if not approved:raise PermissionError('Approve the concrete runtime/model-code plan before installation.')
        from trellis_persistent_service import begin_model_change
        with self.queue.condition:
            reservation=begin_model_change(self.app)
            try:
                result=self._install_locked(plan_id,approved,task_panel_visible=task_panel_visible,reservation=reservation)
            except BaseException:reservation.close();raise
            if result!='Verified installation started.':reservation.close()
            return result

    def _install_locked(self,plan_id,approved,*,task_panel_visible,reservation):

        if not approved:raise PermissionError('Approve the concrete runtime/model-code plan before installation.')

        plan=self.plans.pop(plan_id,None)

        if not plan:raise ValueError('Create a fresh installation plan first')

        if self.jobs.get(plan['model_id'],{}).get('state',{}).get('running'):return 'This model already has an active installation or generation.'

        entry=self.get(plan['model_id'])

        if entry.get('pixel_id') and any(job['state']['running'] and self.get(ident).get('pixel_id')==entry['pixel_id']

                                         for ident,job in self.jobs.items()):

            return 'This workflow already has an active installation or generation.'

        if entry.get('blackwell_only'):

            from auto_device import trellis_blackwell_error

            reason=trellis_blackwell_error(self.hardware.snapshot())

            if reason:raise ValueError(reason)

        event=threading.Event();state={'job_type':'install','task_panel_visible':task_panel_visible,'running':True,'message':'Preparing verified filesâ€¦','started_at':time.time(),'finished_at':0,'percent':None}

        from auto_diagnostics import remember,forget,record_failure,finish_download

        remember(self.app,entry,plan)

        owned=[]

        if not entry.get('legacy_id') and not entry.get('pixel_id') and not entry.get('template'):

            target=physical_model_path(self.app,self.model_path(entry)).resolve()

            if target.is_relative_to(catalog_model_root(self.app,entry['id'],entry.get('category')).resolve()):owned.extend([target,target.parent])

            elif entry['id']=='triposr':owned.append(target)

        if entry.get('pixel_id') in {'pixal-gguf','trellis-gguf'}:

            owned.append(self.root/'ComfyUI_windows_portable/ComfyUI/models'/('Pixal3D-GGUF' if entry['pixel_id']=='pixal-gguf' else 'Trellis2'))

        if not adapter_for(entry).implemented:owned.append(self.root/'ModelBackends'/entry['id'])

        owned=[physical_model_path(self.app,p) for p in owned]

        fresh_owned=[p.resolve() for p in owned if not p.exists()]

        fresh_files=[Path(f['destination']).resolve() for f in plan['files'] if not Path(f['destination']).exists()]

        def task():

            previous_probe=None

            probe_started=False

            try:

                from concurrent.futures import ThreadPoolExecutor

                from model_downloads import download

                runtime_state={};download_state={}

                with ThreadPoolExecutor(max_workers=2) as pool:

                    from app_settings import load

                    transfer=pool.submit(download,plan['files'],download_state,event,self.download_headers(),workers=load(self.app)['download_workers'],app=self.app,resumable=True)

                    def prepare():

                        if entry.get('legacy_id') in {'rig_ai','llm'}:

                            # Both registration and validation need the verified model files.

                            runtime_state['message']='Waiting for verified UniRig checkpointsâ€¦'

                            transfer.result()

                        return self.prepare_runtime(entry,plan,runtime_state,event)

                    future=pool.submit(prepare)

                    try:

                        while True:

                            if future.done():adapter=future.result()

                            if transfer.done():transfer.result()

                            downloaded=100 if transfer.done() else download_state.get('percent',0)

                            runtime=100 if future.done() else runtime_state.get('runtime_percent',0)

                            for key in ('downloaded_bytes','total_download_bytes','files_completed','files_total','transfer_bytes_per_second'):

                                if key in download_state:state[key]=download_state[key]

                            for key in ('runtime_steps_total','runtime_steps_completed','setup_active'):

                                if key in runtime_state:state[key]=runtime_state[key]

                            state.update(overall_percent=(downloaded+runtime)/3,runtime_message=runtime_state.get('message','Preparing runtimeâ€¦'))

                            if transfer.done() and runtime_state.get('runtime_download_name'):

                                state.update(stage='Runtime download',message=runtime_state['message'],

                                             percent=runtime_state.get('percent'),eta=runtime_state.get('eta'),

                                             eta_updated_at=runtime_state.get('eta_updated_at'))

                                for key in ('downloaded_bytes','total_download_bytes','transfer_bytes_per_second'):

                                    state[key]=runtime_state.get(key)

                                state.update(files_completed=None,files_total=None)

                            elif transfer.done():

                                state.update(stage='Dependencies',message=runtime_state.get('message','Preparing runtimeâ€¦'),percent=runtime_state.get('runtime_percent'),eta=None)

                            else:

                                state.update(stage='Download',message=download_state.get('message','Preparing model downloadsâ€¦'),percent=downloaded,eta=download_state.get('eta'),eta_updated_at=download_state.get('eta_updated_at'))

                            if future.done() and transfer.done():break

                            if event.wait(.3):raise Cancelled()

                    except Exception:

                        event.set();raise

                if event.is_set():raise Cancelled()

                state.update(stage='Validation',overall_percent=200/3,message='Validating installationâ€¦',percent=None,eta=None)

                if adapter.id in _MANAGED_LOAD_ADAPTERS:

                    with self.save_lock:

                        records=self.state.setdefault('installations',{})

                        previous_probe=records.get(entry['id'])

                        probe_started=True

                        records[entry['id']]={'at':time.time(),'hashes_verified':True,'load_test':'pending'}

                        self.save()

                    state['message']='Validating local model loadingâ€¦';state['overall_percent']=200/3

                    complete=threading.Event();errors=[]

                    def validate():

                        try:self._execute(entry,'',event,mode='load',offload=True);state['message']='Local loading test passed.'

                        except Exception as error:errors.append(error);state['message']='Loading test failed: '+str(error)

                        finally:complete.set()

                    validation_state={};self.queue.submit('catalog-load:'+entry['id'],entry['name']+' loading test',validate,validation_state,event,resource='cpu' if adapter.id in ('zonos3-ggml','chatterbox') else 'gpu')

                    while not complete.wait(.5):

                        if event.is_set():raise Cancelled()

                    if event.is_set():raise Cancelled()

                    if errors:raise errors[0]

                    path=self.model_path(entry)

                    path.mkdir(parents=True,exist_ok=True)

                    pending_marker=path/(f'.installation-{plan_id}.tmp')

                    with pending_marker.open('x',encoding='utf-8') as file:

                        json.dump(plan,file,indent=2)

                    pending_marker.replace(path/'installation.json')

                    with self.save_lock:

                        self.state['installations'][entry['id']]['load_test']='passed'

                        self.state.get('disconnected',{}).pop(entry['id'],None)

                        self.save()

                    state['message']='Weights loaded successfully. Run Benchmark to measure generation speed.'

                else:

                    with self.save_lock:

                        self.state.get('disconnected',{}).pop(entry['id'],None)

                        self.state.setdefault('installations',{})[entry['id']]={'at':time.time(),'hashes_verified':True,'load_test':'not-applicable'}

                        self.save()

                if adapter.id in _MANAGED_LOAD_ADAPTERS:

                    pass

                elif entry['id']=='nemotron-labs-image-30b-a3b':

                    if not self.installed(entry):raise RuntimeError('Nemotron files or node installation failed verification.')

                    state['message']='Nemotron is ready to select in Image Studio or Chat.'

                else:state['message']='Workflow installed. Choose Open workflow to generate.' if entry.get('pixel_id') else 'Native backend and dependencies installed. In-app generation integration is pending.' if not adapter.implemented else 'Files and runtime prepared. Generation has not been validated.'

                state.update(overall_percent=100,percent=100,eta=0)

                finish_download(self.app,entry['id'],plan['id'])

                record_failure(self.app,entry['id'])

            except Cancelled:

                if probe_started:

                    with self.save_lock:

                        # Do not discard last-known-good evidence just because a

                        # repair was cancelled. New interrupted probes stay unavailable.

                        records=self.state['installations']

                        if previous_probe and previous_probe.get('load_test')=='passed':

                            records[entry['id']]=previous_probe

                        else:

                            records[entry['id']]['load_test']='pending'

                        self.save()

                if not state.get('cancel_requested'):

                    state['message']='Installation interrupted. Saved download can resume when Creative Studio reopens.'

                    return

                forget(self.app,entry['id'])

                from model_downloads import cleanup_install

                protected=set()

                for other in self.entries:

                    if other['id']==entry['id'] or not self.installed(other):continue

                    if other.get('pixel_id'):

                        from pixel_catalog import files as pixel_files

                        protected.update(f['destination'] for f in pixel_files(other,self.root))

                    elif other.get('legacy_id') in self.groups:protected.update(str(p) for _,_,_,p in self.groups[other['legacy_id']][1])

                for key,job in list(self.jobs.items()):

                    if key!=entry['id'] and job['state'].get('running'):protected.update(f['destination'] for f in job.get('files',[]))

                from model_storage import managed_roots

                for location in managed_roots(self.app):

                    cleanup_install(location,[p for p in fresh_files if p.is_relative_to(location)],

                                    [p for p in fresh_owned if p.is_relative_to(location)],protected)

                state['message']='Installation canceled. Newly created model folders and incomplete files were removed. Existing shared dependencies were preserved.'

            except Exception as error:

                if probe_started:

                    with self.save_lock:

                        record=self.state['installations'][entry['id']]

                        record['load_test']='failed'

                        if previous_probe:

                            last_verified=(previous_probe.get('at') if previous_probe.get('load_test')=='passed'

                                           else previous_probe.get('last_verified_at'))

                            if last_verified:record['last_verified_at']=last_verified

                        self.save()

                state.update(message='Installation failed: '+str(error),error_details=str(error))

                record_failure(self.app,entry['id'],str(error))

            finally:state.update(running=False,finished_at=time.time());state.pop('eta',None)

        from trellis_persistent_service import start_model_change_thread
        self.jobs[entry['id']]={'state':state,'event':event,'files':plan['files']}
        try:start_model_change_thread(self.app,task,reservation=reservation)
        except BaseException:state.update(running=False,finished_at=time.time());raise
        return 'Verified installation started.'

    def prepare_runtime(self,entry,plan,state,event):

        while not self.runtime_lock.acquire(timeout=.3):

            state['message']='Waiting for another runtime setup; model downloads continueâ€¦'

            if event.is_set():raise Cancelled()

        try:return self._prepare_runtime(entry,plan,state,event)

        finally:self.runtime_lock.release()

    def _prepare_runtime(self,entry,plan,state,event):
        if adapter_for(entry).id=='zonos3-ggml':
            from zonos_native import runtime
            if event.is_set():raise Cancelled()
            runtime(self.app,full=True)
            state.update(message='Verified bundled native ZONOS3 CPU runtime.',runtime_percent=100)
            return adapter_for(entry)

        while any(r['status'] in {'running','queued'} and r['section']!='recommended-models'

                  for r in self.queue.snapshot()):

            state['message']='Waiting for active tasks before modifying runtime dependenciesâ€¦'

            if event.wait(.5):raise Cancelled()

        adapter=adapter_for(entry)

        if entry.get('pixel_id') or entry.get('pixel_runtime'):

            from pixel_setup import PixelSetup

            PixelSetup(self.app,state,event,approved=True).ensure()

        elif entry['id']=='nemotron-labs-image-30b-a3b':

            from runtime_setup import Setup

            from nemotron_image_setup import install_nodes

            setup=Setup(self.app,state,event,approved=True)

            setup.ensure('comfy')

            install_nodes(setup)

        elif entry.get('legacy_id'):

            from runtime_setup import Setup,PACK_ENGINES

            Setup(self.app,state,event,approved=True).ensure('comfy' if entry.get('template') else PACK_ENGINES[entry['legacy_id']])

        else:

            from runtime_setup import Setup

            setup=Setup(self.app,state,event,approved=True)

            if not adapter.implemented:

                install_backend(setup,entry,plan['runtime'])

            else:

                needs_torch=adapter.id in {'flow-tts','xtts','voxcpm1-tts','chatterbox','parler','transformers','diffusers','diffusers-reference','qwen-tts','kokoro-tts','voxcpm2-tts','moss-onnx-tts','transformers-tts','transformers-music','diffusers-audio','triposr','rife','bs-roformer'}

                needs_source=adapter.id=='triposr' and not (self.root/'TripoSR-main/tsr/system.py').exists()

                if needs_source:

                    from runtime_source_archive import archive
                    archive(self.app,'source-triposr.zip',setup.check)

                setup.plan_steps(2+2*needs_torch+needs_source)

                setup.step('Preparing isolated Pythonâ€¦')

                py=setup.python(runtime_python(self.root,runtime_kind(entry)).parent.parent);setup.complete_step()

                if needs_torch:setup.torch(py,selection=plan['runtime']['device_selection'])

                setup.step('Installing adapter dependenciesâ€¦');setup.pip(py,*plan['runtime']['packages']);setup.complete_step()

                if needs_source:

                    setup.step('Preparing verified TripoSR sourceâ€¦');setup.source('triposr',self.root/'TripoSR-main');setup.complete_step()

            if adapter.id not in _MANAGED_LOAD_ADAPTERS:

                path=self.model_path(entry)

                path.mkdir(parents=True,exist_ok=True)

                (path/'installation.json').write_text(json.dumps(plan,indent=2))

        return adapter

    def _execute(self,entry,prompt,event,preset='Balanced',offload=False,reference=None,mode='generate',settings=None,job_state=None,work_dir=None):

        if entry.get('reference_only'):raise ValueError('Reference only. Creative Studio does not execute its generated program.')

        from app_settings import load

        preferences=load(self.app)

        offload=offload or preferences['ram_offload']

        settings={**(settings or {}),'ram_percent':preferences['ram_percent'],'gpu_reserve_gb':preferences['gpu_reserve_gb']}

        adapter=adapter_for(entry)
        if adapter.id=='zonos3-ggml':
            from zonos_native import execute
            folder=work_dir or self.app/'generated/catalog'/uuid.uuid4().hex
            return execute(self.app,self.model_path(entry),folder,prompt,settings,reference,event,mode=mode,job_state=job_state)
        kind=runtime_kind(entry);py=runtime_python(self.root,kind)
        if kind in ('piper-tts','flow-tts','xtts','voxcpm1-tts','chatterbox','parler') and not entry.get('source_verified'):raise ValueError('Use the reviewed voice source.')

        if kind==AUDIOLDM2_RUNTIME:

            reason=audioldm2_environment_error(self.root)

            if reason:raise RuntimeError(reason)

        if not py.is_file():raise RuntimeError('Install the isolated '+adapter.backend+' runtime first.')

        folder=work_dir or self.app/'generated/catalog'/uuid.uuid4().hex

        folder.mkdir(parents=True,exist_ok=work_dir is not None)

        output=folder/('image.png' if entry['category']=='Images' else 'speech.wav' if entry['category']=='TTS' else 'music.wav' if entry['category']=='Music' else 'model.glb' if entry['category']=='3D' else 'answer.txt')

        request={'adapter':adapter.id,'model_path':str(self.model_path(entry)),'output':str(output),'metrics':str(folder/'metrics.json'),'mode':mode,

            'prompt':str(prompt) if mode=='chat' else str(prompt)[:20000],'reference':reference,'device':('cpu' if adapter.id in ('chatterbox','piper-tts','moss-onnx-tts') or (settings or {}).get('device')=='cpu' else 'cuda' if (settings or {}).get('device')=='cuda' and adapter.id in {'qwen-tts','kokoro-tts','voxcpm2-tts'} else self.hardware.snapshot().get('default_device','cpu')),'offload':bool(offload),'model_id':entry['id'],

            'settings':{'width':512,'height':512,'steps':{'flux-1-schnell':4,'z-image-turbo':9}.get(entry['id'],{'Fast':8,'Balanced':20,'Quality':30}.get(preset,20)),**(settings or {})},'model_name':entry['name'],'max_tokens':{'Fast':64,'Balanced':256,'Quality':512}.get(preset,256)}

        from engine_runtime import CACHE,admit
        from engine_registry import redact
        persistent=bool(job_state and job_state.get('engine_cache') and mode=='generate'
                        and request['device']=='cuda' and adapter.id in {'diffusers','transformers-tts','transformers-music','diffusers-audio','transformers'} and not reference and not settings.get('engine_edit'))
        if adapter.id=='piper-tts' and job_state and mode=='generate':
            persistent=True
        if adapter.id=='diffusers-reference':
            request['adapter']='diffusers'
            if entry['id'].startswith('controlnet-sd15-') and mode!='load':
                base=self.get('stable-diffusion-1-5')
                if not self.installed(base) or base.get('local_path') or not base.get('source_verified'):
                    raise ValueError('Install and verify Stable Diffusion 1.5 first. ControlNet needs its base model.')
                request['control_base']=str(self.model_path(base))
        if adapter.id in {'piper-tts','flow-tts','xtts','voxcpm1-tts','diffusers','diffusers-reference','transformers-tts','transformers-music','diffusers-audio','transformers'}:
            request['engine_status']=str(folder/'engine-stage')
        if job_state and job_state.get('engine_strict'):request['strict_device']=True
        request_path=folder/'request.json'

        retry_offload=request['device']=='cuda' and offload and adapter.id in {'diffusers','diffusers-reference','diffusers-audio'}

        if retry_offload:request['offload']=False

        request_path.write_text(json.dumps(request),encoding='utf-8')

        worker='universal_worker.py'

        if adapter.id=='triposr':

            worker='triposr_worker.py';request.update(root=str(self.root),image=(settings or {}).get('image'),resolution={'Fast':128,'Balanced':192,'Quality':256}.get(preset,192));(folder/'request.json').write_text(json.dumps(request),encoding='utf-8')

        env=os.environ.copy();env.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_DATASETS_OFFLINE='1')

        if request['device']=='cuda':

            from gpu_distribution import light_workload_environment, primary_cuda_environment

            light_vram=7 if adapter.id=='triposr' and preset in {'Fast','Balanced'} else 6 if adapter.id=='qwen-tts' else None

            placement=light_workload_environment(self.app,minimum_vram=light_vram,state=job_state) if light_vram else primary_cuda_environment(app=self.app)

            env.update(placement)

        if kind in ('piper-tts','flow-tts','xtts','voxcpm1-tts','chatterbox','parler'):
            env.update(TORCH_FORCE_WEIGHTS_ONLY_LOAD='1',HF_HUB_DISABLE_TELEMETRY='1',PYTHONNOUSERSITE='1')
            if kind in ('chatterbox','piper-tts'):env['CUDA_VISIBLE_DEVICES']='-1'
            for var in ('PYTHONPATH','PYTHONHOME','HF_TOKEN','HUGGING_FACE_HUB_TOKEN'):env.pop(var,None)
        command=[py,self.app/worker,request_path]
        def poll():
            if job_state is None or not request.get('engine_status'):return
            try:stage=(folder/'engine-stage').read_text(encoding='ascii')
            except OSError:return
            if stage in ('loading','running'):
                label='Loading model' if stage=='loading' else 'Generating'
                job_state.update(engine_stage=stage,generation_stage=label,message=label+' · '+entry['name'])
        def execute_worker():
            if job_state is not None:
                job_state.update(message='Starting '+entry['name'],engine_stage='loading' if request.get('engine_status') else 'running')
                job_state['admission']=admit(request,entry,env)
            if persistent and not request['offload']:
                from engine_runtime import SPEECH_CACHE
                worker_cache=SPEECH_CACHE if adapter.id=='piper-tts' else CACHE
                return worker_cache.run(py,self.app,folder,env,request,event,poll)
            return run(command,event,timeout=3600,env=env,on_poll=poll)

        result=execute_worker()

        log=result.stdout+'\n'+result.stderr

        if retry_offload and result.returncode and ('cuda out of memory' in log.lower() or 'cuda error: out of memory' in log.lower()):

            if job_state is not None:

                job_state.update(message='GPU memory is full. Retrying with CPU offloadingâ€¦',

                                 generation_detail='Retrying with CPU offloading',total_eta=None,

                                 stage_eta=None,estimated_total_s=None)

            request['offload']=True

            request_path.write_text(json.dumps(request),encoding='utf-8')

            result=execute_worker()

            log+='\n--- CPU offload retry ---\n'+result.stdout+'\n'+result.stderr

        (folder/'worker.log').write_text('\n'.join(redact(line) for line in log.splitlines()[-100:]),encoding='utf-8')

        if result.returncode:

            detail=(result.stderr+'\n'+result.stdout)[-1800:]

            if 'out of memory' in detail.lower():raise RuntimeError('GPU memory was exhausted. The worker exited to release its weights. Retry with CPU offloading or a smaller model. '+detail)

            raise RuntimeError(redact(detail))

        metrics=json.loads((folder/'metrics.json').read_text())

        if entry['category']=='3D' and output.is_file():

            if mode!='load':

                from mesh_texturing import apply as texture_mesh, extra_stages

                stage_state = job_state if job_state is not None else {}

                stage_state['pipeline_units'] = 1 + extra_stages(settings)

                output=texture_mesh(self.app,output,settings.get('image') or reference,settings,stage_state,event)

            from mesh_service import finish_mesh

            output=finish_mesh(self.app,output,settings,event)

        if mode!='load' and not _payload_ready(output):

            raise RuntimeError('The local worker finished without producing its expected output. See Tasks for the worker log.')

        return {'result':str(output) if output.is_file() else None,'metrics':metrics,'url':output.relative_to(self.app).as_posix() if output.is_file() else None}

    def generate(self,ident,prompt,preset='Balanced',offload=False,reference=None,state_override=None,settings=None,event_override=None):

        entry=self.get(ident);row=next(e for e in self.list() if e['id']==ident)

        from engine_registry import mode_for,require_route
        mode=mode_for(self.app)
        require_route(mode,'native')
        edit=(settings or {}).get('engine_edit') is True
        if adapter_for(entry).id=='diffusers-reference':
            if row.get('hardware_ineligible') or row.get('hardware_blocked'):raise ValueError('This editor exceeds the current hardware limits.')
            if not row['installed'] or not edit or not reference:
                raise ValueError('Choose an installed image editor and a reference first.')
        elif not row['generate_enabled']:raise ValueError('This model needs an installed, implemented generation adapter.')
        if edit:
            if not reference or adapter_for(entry).id not in ('diffusers','diffusers-reference'):
                raise ValueError('This editor needs a local reference.')
            if not entry.get('source_verified') or entry.get('local_path'):
                raise ValueError('Use an approved image pipeline.')

        if not str(prompt).strip():raise ValueError('Enter a prompt first.')

        if adapter_for(entry).id in {'piper-tts','flow-tts','xtts','voxcpm1-tts','chatterbox','parler','qwen-tts','kokoro-tts','voxcpm2-tts','moss-onnx-tts','zonos3-ggml'}:
            from voice_adapters import validate
            validate(entry,settings or {},reference)

        if any(j['state']['running'] for j in self.jobs.values()):return 'A catalog job is already running or queued.'

        if edit:
            # The chat and reconstruction dialogs may destroy their temporary input before this task starts.
            from PIL import Image,ImageOps
            with Image.open(reference,formats=('PNG','JPEG','WEBP')) as im:
                if im.width*im.height>32_000_000:raise ValueError('Choose an image under 32 megapixels.')
                edit_image=ImageOps.exif_transpose(im).convert('RGBA')
        state=state_override if state_override is not None else {};state.update(running=True,message='Generation queued.',result=None,preview_model=None,image=None,started_at=0,finished_at=0)

        state.update(engine_model=ident,engine_route='native',engine_strict=mode=='native',metrics=None,engine_stage='queued',
                     engine_cache=mode=='native' and not reference and not edit and adapter_for(entry).id in {'transformers-tts','transformers-music','diffusers-audio','transformers','diffusers'}
                     and entry.get('source_verified') and not entry.get('local_path'))
        if entry['category']=='Images':

            import secrets

            settings=dict(settings or {})

            settings['seed']=int(settings['seed']) if str(settings.get('seed','')).isdigit() else secrets.randbits(32)

            if settings.get('resolution'):settings['width']=settings['height']=int(settings['resolution'])

            state.update(generation_stage='Loading model',generation_detail='',generation_meta={

                'prompt':prompt,'model':'catalog:'+ident,'settings':settings.copy()})

        event=event_override or threading.Event()

        def task():

            if edit:
                import tempfile
                with tempfile.TemporaryDirectory(dir=self.app) as tmp:
                    local=Path(tmp)/'reference.png'
                    edit_image.save(local)
                    result=self._execute(entry,prompt,event,preset,offload or row['needs_offload'],str(local),settings=settings,job_state=state)
            else:
                result=self._execute(entry,prompt,event,preset,offload or row['needs_offload'],reference,settings=settings,job_state=state)

            if result['result'] and entry['category'] in {'Images','Music','TTS','3D','Video'}:

                from output_names import filename

                path=Path(result['result']);title=prompt

                if entry['category']=='3D':

                    from mesh_output import record, subject_name

                    title=subject_name((settings or {}).get('image') or reference,prompt)

                target=path.with_name(filename(title,path.suffix))

                path.replace(target)

                if entry['category']=='3D':record(target,entry['name'],app=self.app,reference=(settings or {}).get('image') or reference)

                result.update(result=str(target),url=target.relative_to(self.app).as_posix())

            state.update(**result,message='Generation ready.',engine_stage='completed')

        from gpu_distribution import CATEGORY_TABS

        state['gpu_tab']=CATEGORY_TABS.get(entry['category'])

        from voice_adapters import capabilities
        voice=capabilities(entry)
        cpu_voice=bool(voice and voice.get('cpu') and ((settings or {}).get('device')=='cpu' or not voice.get('cuda',True)))
        self.queue.submit('catalog:'+ident,entry['name']+' generation',task,state,event,resource='cpu' if cpu_voice else 'gpu');self.jobs[ident]={'state':state,'event':event}

        return 'Added to Tasks.'

    def job_state(self,ident):return self.jobs.get(ident,{}).get('state',{'running':False,'message':'Ready'})

    def cancel(self,ident):

        job=self.jobs.get(ident)

        if not job:return 'No active catalog job.'

        from job_control import app_is_closing

        if job['state'].get('running') and job['state'].get('job_type')=='install' and not app_is_closing():

            job['state']['cancel_requested']=True

            from auto_diagnostics import forget

            forget(self.app,ident)

        job['event'].set();self.queue.cancel_queued('catalog:'+ident);self.queue.cancel_queued('catalog-load:'+ident);return 'Cancel requested.'

    def review(self,ident,stars,notes):

        self.get(ident)

        if not isinstance(stars,int) or not 1<=stars<=5:raise ValueError('Choose 1â€“5 stars')

        self.state.setdefault('reviews',{})[ident]={'stars':stars,'notes':str(notes)[:2000],'at':time.time(),'basis':'Your subjective quality review; not a benchmark'};self.save();return 'Your review was saved separately from benchmark speed.'

    def uninstall_plan(self,ident,removing=()):

        entry=self.get(ident)

        if any(r['status'] in {'running','queued'} for r in self.queue.snapshot()) or any(j['state']['running'] for j in self.jobs.values()):raise ValueError('Finish or cancel active model tasks before uninstalling.')

        files=[];kept=[];legacy=entry.get('legacy_id')
        organized=model_storage_state(self.app).get('layout_version')==2
        def physical(path):
            return physical_model_path(self.app,path).resolve() if organized else Path(path).resolve()

        if entry.get('local_path'):

            plan={'id':uuid.uuid4().hex,'model_id':ident,'files':[],'kept':[entry['local_path']],'notice':'This is a user-owned local folder. Only its library entry will be removed; the original files stay in place.','bytes':0}

        else:

            if entry.get('pixel_id'):

                from pixel_catalog import files as pixel_files

                shared=set()

                for other in self.entries:

                    if other.get('pixel_id')==entry['pixel_id'] or other['id'] in removing or not self.installed(other):continue

                    if other.get('pixel_id'):shared.update(str(physical(f['destination'])) for f in pixel_files(other,self.root))

                    elif other.get('legacy_id') in self.groups:shared.update(str(physical(p)) for _,_,_,p in self.groups[other['legacy_id']][1])

                    elif other.get('template'):shared.update(str(physical(self.root/'ComfyUI_windows_portable/ComfyUI/models'/f['directory']/f['destination_name'])) for f in other['template_files'])

                for f in pixel_files(entry,self.root):

                    path=physical(f['destination'])

                    if str(path) in shared:kept.append(str(path))

                    elif path.is_file():files.append(str(path))

            elif legacy in self.groups:

                shared=set()

                for other in self.entries:

                    if other['id']==ident or other['id'] in removing or not self.installed(other):

                        continue

                    if other.get('legacy_id') in self.groups:

                        shared.update(str(physical(p)) for _,_,_,p in self.groups[other['legacy_id']][1])

                    elif other.get('pixel_id'):

                        from pixel_catalog import files as pixel_files

                        shared.update(str(physical(file['destination'])) for file in pixel_files(other,self.root))

                for _,_,_,path in self.groups[legacy][1]:

                    if str(physical(path)) in shared:kept.append(str(physical(path)))

                    elif physical(path).is_file():files.append(str(physical(path)))

            else:

                directory=self.model_path(entry).resolve();manifest=directory/'installation.json'

                if entry['id']=='triposr':

                    files.extend(str((directory/file['name']).resolve()) for file in entry.get('files',[])

                                 if file['name'] in {'model.ckpt','config.yaml'} and (directory/file['name']).is_file())

                if manifest.is_file():

                    data=json.loads(manifest.read_text(encoding='utf-8'))

                    for item in data.get('files',[]):

                        path=Path(item['destination']).resolve()
                        if model_storage_state(self.app).get('layout_version')==2:
                            path=physical_model_path(self.app,path).resolve()

                        if not path.is_relative_to(directory):raise ValueError('Invalid installed file ownership metadata')

                        if path.is_file():files.append(str(path))

                    files.append(str(manifest))

            for path in files:

                if not Path(path).resolve().is_relative_to(self.root.resolve()):
                    from model_storage import managed_roots
                    if model_storage_state(self.app).get('layout_version')!=2 or not any(Path(path).resolve().is_relative_to(location.resolve()) for location in managed_roots(self.app)):
                        raise ValueError('The file is outside the managed model directory')

            plan={'id':uuid.uuid4().hex,'model_id':ident,'files':list(dict.fromkeys(files)),'kept':kept,'notice':'Deletes only the listed model files. Shared weights, runtime software, saved outputs and reference recordings are preserved.','bytes':sum(Path(p).stat().st_size for p in files)}

        self.plans[plan['id']]=plan;return plan

    def uninstall(self,plan_id,approved=False):

        if approved is not True:raise PermissionError('Confirm the exact model file deletion plan first.')

        # Hold the real submission barrier throughout this approved mutation.
        with self.queue.condition:return self._uninstall_locked(plan_id)

    def _uninstall_locked(self,plan_id):

        plan=self.plans.pop(plan_id,None)

        if not plan or 'kept' not in plan:raise ValueError('Review a fresh uninstall plan first')

        if self.queue.active is not None or any(r['status'] in {'running','queued'} for r in self.queue.records) or any(j['state'].get('running') for j in self.jobs.values()):raise ValueError('A model task started; stop it before uninstalling.')

        from trellis_persistent_service import begin_model_change
        with begin_model_change(self.app,exclusive=True):

            from model_storage import managed_roots

            allowed_roots=managed_roots(self.app)

            for file in plan['files']:

                path=Path(file).resolve()

                if not any(path.is_relative_to(location) for location in allowed_roots):raise ValueError('Invalid file ownership')

                if path.is_file():path.unlink()

            # Only remove empty directories inside this model's owned catalog tree.

            # rmdir never deletes shared weights, sidecars, or user-created files.

            catalog_root=catalog_model_root(self.app,plan['model_id'],self.get(plan['model_id']).get('category')).resolve()

            for file in plan['files']:

                parent=Path(file).resolve().parent

                while parent.is_relative_to(catalog_root):

                    try:parent.rmdir()

                    except OSError:break

                    if parent==catalog_root:break

                    parent=parent.parent

            ident=plan['model_id'];entry=self.get(ident)

            self.state.setdefault('disconnected',{})[ident]=True

            from auto_diagnostics import forget,record_failure

            forget(self.app,ident);record_failure(self.app,ident)

            if entry.get('local_path'):

                self.state['local_entries']=[e for e in self.state.get('local_entries',[]) if e['id']!=ident];self.entries=[e for e in self.entries if e['id']!=ident]

            self.state.get('validations',{}).pop(ident,None);self.state.get('installations',{}).pop(ident,None);self.save();return 'Selected model uninstalled. Shared files and saved outputs were preserved.'

    def import_folder(self,path,category):

        if category not in {'Auto','TTS','Images','Music','LLMs','3D','Rigging','Video','Transcription'}:

            raise ValueError('Choose a model category.')

        from custom_backends import identify

        source=Path(path)

        hint=identify(source,category)

        chosen=source.resolve(strict=True)

        if hint['action'] not in {'register-gguf','review-reference'}:

            return {'suggestion':{k:v for k,v in hint.items() if k!='candidate'},'message':hint['notes']}

        source=Path(hint['candidate']).resolve(strict=True)

        ident='local-'+hashlib.sha256(str(source).casefold().encode()).hexdigest()[:16]

        with self.save_lock:

            alias={str(source).casefold(),str(chosen).casefold()}

            entry=next((e for e in self.entries if e['id']==ident or e.get('local_path','').casefold() in alias),None)

            if entry is None:

                # Reuse an earlier folder registration of this same standalone

                # file, avoiding a second alias and preserving its existing tag.

                for prior in self.entries:

                    local=prior.get('local_path')

                    if local and Path(local)==source.parent:

                        old=identify(local,prior['category'])

                        if old.get('candidate')==str(source):

                            entry=prior

                            break

            if entry is not None:

                return {'entry':dict(entry),'suggestion':identify(entry['local_path'],entry['category']),

                        'message':'This local source is already in the library.'}

            entry={'id':ident,'name':source.stem if source.is_file() else source.name,'artifact_uses':hint.get('uses',[]),'reference_only':hint['action']=='review-reference',

                   'category':hint.get('category',category),'local_path':str(source),

                   'description':'User-selected local model'+(': '+hint['model_type'] if hint['model_type'] else '.'),

                   'best_for':'Not classified yet','advantages':'Existing local files are preserved.',

                   'limitations':hint['notes'],'source_verified':False,'commercial':'unknown',

                   'license':'Unknown','tags':[],'local_format':hint['format']}

            self.state.setdefault('local_entries',[]).append(entry)

            self.entries.append(entry)

            self.save()

        return {'entry':dict(entry),'suggestion':hint,'message':'Local source registered. No files were moved or executed.'}


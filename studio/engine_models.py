"""Desktop engine bindings. Only reviewed model contracts consume granted local results."""
from pathlib import Path
from threading import Event
import uuid
from engine_registry import require_route, mode_for, BLOCKING_INTEGRITY
from engine_policy import declare
from engine_profiles import profile,config
from gpu_queue import submission_ids,engine_admission_guard
from job_control import Cancelled

IMAGES={'.png','.jpg','.jpeg','.webp'}
TYPES={'image':IMAGES,'audio':{'.wav'},'recording':{'.wav','.mp4','.webm'},
       'video':{'.mp4','.webm'},'model':{'.glb'}}
MESHES={'trellis-2':'trellis','pixal':'pixal','hunyuan3d-2-0':'hy3d20',
        'hunyuan3d-2-1':'hy3d21','pixel-trellis-gguf':'trellis-gguf','pixel-trellis-blackwell':'trellis-gguf','pixel-pixal-gguf':'pixal-gguf'}
TEXTURES={'pixel-ultratex-gguf':{'use_ultratex':True,'ultratex_backend':'gguf'},
          'pixel-ultratex-standard':{'use_ultratex':True,'ultratex_backend':'standard'},
          'studio:supratex':{'use_supratex':True},'studio:hi3d':{'use_hi3d':True},
          'studio:gameasset-tex':{'use_gameasset_tex':True},'studio:paint':{'use_paint':True}}
MEDIA={'faster-whisper-turbo':'recording','rife-422':'video','bs-roformer-dereverb':'audio'}

def editors(rows):
    for entry in rows:
        if entry.get('category')!='Images' or not entry.get('source_verified') or entry.get('local_path') or entry.get('reference_only'):continue
        if entry.get('hardware_blocked') or entry.get('hardware_ineligible'):continue
        if entry['id'] not in {'qwen-image-edit','flux-1-kontext-dev','stable-diffusion-1-5','flux-1-dev','flux-1-schnell',
                                'stable-diffusion-3-5-medium','stable-diffusion-3-5-large'}:continue
        if entry.get('installed') or entry.get('install_enabled'):
            yield dict(id='engine-edit:'+entry['id'],name=entry['name']+' · Native',installed=bool(entry.get('installed')),catalog_id=entry['id'])

def actions(row):
    """Input types are job grants, never filenames. Studio-only actions keep their own consent screens."""
    ident=row['id']
    if row.get('hardware_blocked') or row.get('integrity') in BLOCKING_INTEGRITY or row['state'] in ('corrupt','incomplete','unreadable','unsupported','reference-only') or not row.get('route'):return {}
    result={}
    if row.get('can_submit'):result['prompt']=[]
    if row.get('bundled_workflow'):
        result['workflow']=[]  # optional single image, checked against the exact graph
    elif ident in ('voice_breeze','qwen3-tts-1-7b'):result['clone']=['audio']
    elif ident=='ace-step-1-5':result['music']=[]
    elif ident in MEDIA:result['media']=[MEDIA[ident]]
    elif ident=='studio:direct3d11':result['refine']=['model','image']
    elif ident in TEXTURES:result['texture']=['model','image']
    elif ident in MESHES or row['adapter']=='triposr':result['mesh']=['image']
    elif ident=='unirig':result['rig']=['model']
    elif ident in ('stable-diffusion-xl','sdxl-turbo'):result['image']=[]
    elif row['adapter']=='diffusers-reference':result['edit']=['image']
    elif row['adapter']=='diffusers' and ident in ('stable-diffusion-1-5','stable-diffusion-3-5-medium','stable-diffusion-3-5-large','flux-1-dev','flux-1-schnell'):
        result['edit']=['image']
    elif row['adapter'] in {'piper-tts','flow-tts','xtts','voxcpm1-tts','chatterbox','parler','kokoro-tts','qwen-tts','moss-onnx-tts','voxcpm2-tts','zonos3-ggml'}:
        from voice_adapters import capabilities
        voice=capabilities(row)
        if voice:
            for task in voice['tasks']:result[task]=['audio'] if task=='clone' else []
    return result

def _grant(engine,ident,kind):
    if not isinstance(ident,str) or not ident:raise ValueError('Choose a completed '+kind+' result.')
    previous=engine.job('job',{'id':ident})
    rel=previous.get('file')
    if not rel or Path(rel).suffix.lower() not in TYPES[kind]:
        raise ValueError('This operation needs a completed '+kind+' from the same session.')
    path=engine.catalog.app/'generated'/rel
    if path.resolve()!=path:raise PermissionError('Select an unlinked local output.')
    if kind=='image':
        from PIL import Image
        with Image.open(path,formats=('PNG','JPEG','WEBP')) as image:
            if image.width*image.height>32_000_000 or getattr(image,'n_frames',1)!=1:
                raise ValueError('Use a single image under 32 megapixels.')
            image.verify()
    return path

def _text(p,key,limit,required=False):
    value=p.get(key,'')
    if type(value)!=str or len(value)>limit or (required and not value.strip()):
        raise ValueError('Enter a valid '+key+' up to '+str(limit)+' characters.')
    return value.strip()

def bind(queue,engine,ident,invoke):
    if queue is not engine.queue:raise RuntimeError('This operation requires the shared engine queue.')
    ids=[]
    # Actual Engine provides the verified-file guard; simple service hosts
    # without a session verification record keep their existing adapter rules.
    guard=getattr(engine,'integrity_guard',lambda selected:None)(ident)
    token=submission_ids.set(ids)
    guard_token=engine_admission_guard.set(guard)
    try:msg=invoke()
    finally:
        engine_admission_guard.reset(guard_token)
        submission_ids.reset(token)
    if len(ids)!=1:raise ValueError(str(msg or 'The studio did not queue this model.'))
    engine.grants[ids[0]]=ident
    return {'job_id':ids[0]}

def texture_route(app,ident,settings=None):
    # Match the same explicit Hi3D route used by mesh_texturing/hi3d_refinement.
    # Automatic and External retain the reviewed existing workflow.
    from engine_policy import mesh_route
    return mesh_route(None,settings if settings is not None else TEXTURES[ident],app)


def texture(engine,ident,mesh,image,budget=None):
    from mesh_texturing import apply,require_setup
    from engine_policy import active_mode,check
    app=engine.catalog.app
    settings={**TEXTURES[ident],**(budget or {})}
    # A named Engine model grant and advertised preset are exact, unlike the
    # legacy Studio's adaptive recovery path. Never mislabel GGUF as Standard
    # or silently downgrade the explicitly chosen texture profile.
    if ident in ('pixel-ultratex-gguf','pixel-ultratex-standard'):settings['strict_ultratex_profile']=True
    # Explicit Native Hi3D is the reviewed 512 geometry profile. Snapshot the
    # existing sampler controls without writing Studio settings. A saved 1024 /
    # 1536 External selection must not poison this explicitly labeled job.
    if ident=='studio:hi3d' and (active_mode.get() or mode_for(app))=='native':
        from hi3d_refinement import refinement_settings
        settings['hi3d_settings']={**refinement_settings(app),'resolution':512}
    route=texture_route(app,ident,settings)
    check(active_mode.get() or mode_for(app),route)
    require_setup(app,settings)
    state={}
    event=Event()
    declare(state,route,ident)
    def work():
        if event.is_set():raise Cancelled()
        result=Path(apply(app,mesh,image,settings,state,event))
        if event.is_set():raise Cancelled()
        if result.resolve()==mesh.resolve() or not result.is_file() or result.suffix.lower()!='.glb':
            raise RuntimeError('The texture stage did not return a new GLB.')
        with result.open('rb') as f:
            if f.read(4)!=b'glTF':raise RuntimeError('Invalid texture stage output.')
        state.update(result=str(result),message='Mesh ready.',preview_model=str(result))
    return engine.queue.submit('engine-texture:'+uuid.uuid4().hex,'Mesh · '+ident,work,state,event)

def direct3d_refine(engine,mesh,image,route):
    from direct3d11_service import runtime_info,fixed_runtime,validate_png,refine
    from direct3d11_native import validate_proxy_glb
    from engine_policy import active_mode,check
    from dashboard_outputs import invalidate
    from mesh_output import record
    app=engine.catalog.app
    check(active_mode.get() or mode_for(app),route)
    # Static pin/layout validation only here. The existing worker verifies full
    # model hashes and device capacity again at execution. No runtime download.
    info=runtime_info(app,verify_weights=False)
    if route=='native':fixed_runtime(info)
    validate_proxy_glb(mesh);validate_png(image)
    state={};event=Event();ident='studio:direct3d11';declare(state,route,ident)
    def work():
        if event.is_set():raise Cancelled()
        result=Path(refine(app,mesh,image,state,event,route=route))
        if event.is_set():raise Cancelled()
        root=(app/'generated').resolve()
        if result.resolve()!=result or not result.is_relative_to(root) or result==mesh or result.suffix.lower()!='.glb':
            raise RuntimeError('Direct3D refinement did not return a new local GLB.')
        validate_proxy_glb(result,max_bytes=150_000_000,max_triangles=5_000_000)
        record(result,'Direct3D-V3 1.1 512 INT8 ('+route+')',app=app,reference=image)
        invalidate(app);state.update(result=str(result),preview_model=str(result),message='Direct3D 1.1 refined geometry ready.')
    return engine.queue.submit('engine-refine:'+uuid.uuid4().hex,'Direct3D 1.1 geometry refinement',work,state,event,resource='isolated-gpu')

def require_blackwell_alias(catalog):
    # This is a labeled hardware-restricted alias, not a distinct checkpoint,
    # standalone Linux runtime, or native provider. Refuse if catalog entries
    # ever diverge instead of silently using the standard GGUF workflow.
    alias=catalog.get('pixel-trellis-blackwell');base=catalog.get('pixel-trellis-gguf')
    if (alias.get('blackwell_only') is not True or base.get('blackwell_only') or
        alias.get('pixel_id')!='trellis-gguf' or base.get('pixel_id')!='trellis-gguf' or
        not alias.get('pixel_files') or alias['pixel_files']!=base.get('pixel_files')):
        raise ValueError('The Blackwell alias no longer matches the reviewed TRELLIS GGUF checkpoint. Refresh or repair the catalog.')
    from auto_device import trellis_blackwell_error
    error=trellis_blackwell_error(catalog.hardware.snapshot())
    if error:raise ValueError(error)

def run(api,engine,p):
    if type(p)!=dict or p.get('approved') is not True:raise PermissionError('Approve the exact model and inputs.')
    ident=p.get('id')
    action=p.get('action')
    if type(ident)!=str or type(action)!=str:raise ValueError('Choose an exact model and task.')
    if ident=='studio:direct3d11':
        from direct3d11_service import refinement_route
        row={'id':ident,'state':'check on use','adapter':'mesh','route':refinement_route(engine.catalog.app)}
    elif ident in TEXTURES and ident.startswith('studio:'):
        row={'id':ident,'state':'check on use','adapter':'mesh',
             'route':texture_route(engine.catalog.app,ident)}
    else:
        row=engine.model(ident)
        if row['state']!='installed' or row.get('integrity') in BLOCKING_INTEGRITY:
            raise ValueError('Install or verify the selected model before using it.')
    required=actions(row).get(action)
    if required is None:raise ValueError('Use this model in its own studio or choose another operation.')
    require_route(mode_for(engine.catalog.app),row['route'])
    allowed={'id','action','approved'}|{key+'_job' for key in required}
    if action in ('image','music','tts','clone','design','edit','workflow','prompt'):allowed.add('prompt')
    if action in ('edit','prompt'):allowed.update(['seed','offload','preset'])
    if action=='mesh' and row['adapter']=='triposr':allowed.add('preset')
    if profile(row,action):allowed.add('preset')
    if action=='workflow':allowed.add('image_job')
    if action=='clone':
        allowed.add('authorized')
        if ident in {'voice_breeze','qwen3-tts-1-7b','qwen3-tts-0-6b','voxcpm2','f5-tts','e2-tts','voxcpm'}:allowed.add('transcript')
    if action=='design':allowed.add('direction')
    if action=='tts':allowed.add('speaker')
    if action=='texture' and ident=='studio:paint':allowed.add('paint_terms')
    if action=='refine' and ident=='studio:direct3d11':allowed.add('aligned')
    if set(p)-allowed:raise ValueError('Unexpected option for this operation.')
    if action=='clone' and p.get('authorized') is not True:raise PermissionError('Confirm permission to use this voice.')
    if action=='texture' and ident=='studio:paint' and p.get('paint_terms') is not True:raise PermissionError('Read and explicitly accept the Hunyuan3D 2.1 terms for this texture job.')
    if action=='refine' and ident=='studio:direct3d11' and p.get('aligned') is not True:raise PermissionError('Confirm a coarse GLB and matching aligned front-view PNG for this Direct3D job.')
    if 'seed' in p and (type(p['seed'])!=int or not 0<=p['seed']<2**32):raise ValueError('Invalid seed.')
    preset=p.get('preset','Balanced')
    if preset not in ('Fast','Balanced','Quality') or type(p.get('offload',False))!=bool:raise ValueError('Invalid preset or offload choice.')
    prompt=_text(p,'prompt',20000,'prompt' in allowed and action!='workflow')
    if action=='prompt':return engine.call('submit',{k:v for k,v in p.items() if k!='action'})
    if action=='workflow':
        from creative_engine import dispatch
        payload={k:v for k,v in p.items() if k!='action'}
        payload['prompt']=prompt
        response=dispatch(api,'workflow',payload)
        if not response['ok']:raise ValueError(response['error'])
        return response['data']
    assets={key:_grant(engine,p.get(key+'_job'),key) for key in required}
    catalog=engine.catalog
    if ident=='pixel-trellis-blackwell' and action=='mesh':require_blackwell_alias(catalog)
    budget=config(row,action,p.get('preset'))
    if action=='texture' and ident=='studio:paint':budget={**budget,'paint_terms':p['paint_terms']}
    def start():
        if action=='music':return api._engine_music(prompt,settings=budget) if budget else api._engine_music(prompt)
        if action=='clone' and ident in ('voice_breeze','qwen3-tts-1-7b'):
            transcript=_text(p,'transcript',4000,ident=='voice_breeze')
            if len(prompt)>4000:raise ValueError('Split the script into shorter passages in Voice Studio.')
            return api.create_voice(prompt,'voice_breeze' if ident=='voice_breeze' else 'voice_qwen',
                transcript,reference=str(assets['audio']))
        if action=='media':return api._media_from_result(ident,assets[required[0]])
        if action=='texture':return texture(engine,ident,assets['model'],assets['image'],budget) if budget else texture(engine,ident,assets['model'],assets['image'])
        if action=='refine':return direct3d_refine(engine,assets['model'],assets['image'],row['route'])
        if action=='image':
            return api.create_3d(prompt,image_only=True,model_id={'sdxl-turbo':'sdxlturbo','stable-diffusion-xl':'image'}[ident],section='image',builtin_only=True)
        if action=='mesh' and ident in MESHES:
            return api._image_to_3d(model=MESHES[ident],source_override=(str(assets['image']),ident),settings={**budget,'_engine_builtin_profile':True})
        if action=='rig':
            from rigging_service import RiggingService
            rig=RiggingService(catalog.app,engine.queue)
            rig.prepare(assets['model'])
            rig.state['result']=None
            return rig.auto()
        entry=catalog.get(ident)
        if not entry.get('source_verified') or entry.get('local_path') or entry.get('reference_only'):
            raise PermissionError('Choose a reviewed catalog checkpoint.')
        settings=dict(budget)
        ref=None
        if action=='mesh':
            settings['image']=str(assets['image'])
            return catalog.generate(ident,'3D reconstruction',preset,settings=settings)
        if action=='edit':
            settings.update(engine_edit=True)
            if 'seed' in p:settings['seed']=p['seed']
            ref=str(assets['image'])
        else:
            from voice_adapters import capabilities,validate
            info=capabilities(entry)
            if not info or action not in info['tasks']:raise ValueError('Unsupported voice task.')
            if len(prompt)>info.get('max_text',20000):raise ValueError('Shorten the script for this model.')
            settings['task']=action
            if action=='design':settings['direction']=_text(p,'direction',1000,True)
            if action=='clone':
                ref=str(assets['audio'])
                settings['reference_transcript']=_text(p,'transcript',4000)
            if 'speaker' in p:
                if 'speaker' not in info['controls']:raise ValueError('Choose a model with voice presets.')
                settings['speaker']=_text(p,'speaker',90,True)
            validate(entry,settings,ref)
        return catalog.generate(ident,prompt,preset,p.get('offload',False),reference=ref,settings=settings)
    return bind(catalog.queue,engine,ident,start)






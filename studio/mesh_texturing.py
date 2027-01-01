"""Optional Hi3D refinement followed by UltraTex texturing."""
from pathlib import Path
import requests,uuid,shutil
from job_control import Cancelled
from generation_records import link_mesh_variant
from mesh_output import read_generator, record

def saved_model_settings(app, texture):
    settings = {'use_hi3d': True, 'use_ultratex': texture}
    if not texture:
        return settings
    from pixel_service import Pixel
    ready = {row['id'] for row in Pixel(app,None,None,None,None).models()
             if row['installed'] and row['runtime_ready']}
    backend = 'standard' if 'ultratex-gguf' not in ready and 'ultratex-standard' in ready else 'gguf'
    return {**settings, 'ultratex_backend': backend}

def require_setup(app,settings):
    settings = settings or {}
    from hi3d_refinement import require_setup as require_hi3d
    require_hi3d(app,settings)
    if settings.get('use_gameasset_tex'):
        if any(settings.get(key) for key in ('use_ultratex','use_supratex','use_paint')):raise ValueError('Choose one texturing engine.')
        from gameasset_tex import require_setup as require_gameasset
        require_gameasset(app)
    if settings.get('use_paint'):
        from paint_windows import require_setup
        if settings.get('use_ultratex') or settings.get('use_supratex'):
            raise ValueError('Choose one texturing engine.')
        require_setup(app,settings)
    if settings.get('use_supratex'):
        from supratex_windows import runtime, texture_options,supra_gpu
        texture_options(settings)
        if settings.get('use_ultratex'):raise ValueError('Choose one texturing engine.')
        if runtime(app) is None:raise ValueError('Connect a Windows WanGP installation to use SUPRA-Tex.')
        supra_gpu(app)
    if not (settings or {}).get('use_ultratex'):return
    from pixel_service import Pixel
    backend=settings.get('ultratex_backend','gguf')
    if backend not in {'gguf','standard'}:raise ValueError('Choose an UltraTex texture model in Settings.')
    service=Pixel(app,None,None,None,None)
    if not any(row['id']=='ultratex-'+backend and row['installed'] and row['runtime_ready'] for row in service.models()):
        raise ValueError('Install the selected UltraTex model in Manage Models before texturing.')
    return service

def extra_stages(settings):
    settings = settings or {}
    return int(bool(settings.get('use_hi3d'))) + int(bool(settings.get('use_ultratex') or settings.get('use_supratex') or settings.get('use_paint') or settings.get('use_gameasset_tex'))) + int(bool(settings.get('optimize_for_3d_printing')))

def apply(app,mesh,image,settings,state,event):
    """Reuse exact completed fixed-seed pipelines; retain originals and quality."""
    from engine_policy import active_mode,check,mesh_route
    from engine_registry import mode_for
    mode=active_mode.get() or mode_for(app)
    check(mode,mesh_route(None,settings,app))
    import hashlib,json
    settings=dict(settings or {});app=Path(app)
    if not extra_stages(settings):return Path(mesh)
    if (mode=='native' and settings.get('use_hi3d')) or settings.get('use_supratex') or settings.get('use_paint') or settings.get('use_gameasset_tex'):
        # WanGP owns its model versions and may refresh them between runs.
        return _apply(app,mesh,image,settings,state,event)
    if event.is_set():raise Cancelled()
    fingerprint={**settings,'source_generator':read_generator(mesh)}
    if settings.get('use_hi3d'):
        from hi3d_refinement import refinement_settings,validate_refinement
        fingerprint['hi3d_settings']=validate_refinement({**refinement_settings(app),**settings.get('hi3d_settings',{})})
    digest=hashlib.sha256(json.dumps(fingerprint,sort_keys=True).encode())
    for source in [Path(mesh),Path(image)] if image else [Path(mesh)]:
        with source.open('rb') as stream:
            while chunk:=stream.read(1024*1024):
                if event.is_set():raise Cancelled()
                digest.update(chunk)
    for relative in ('mesh_texturing.py','hi3d_refinement.py','pixel_service.py','blender_rebake_color.py','assets/pixel-workflows/UltraTex - 1 Standard 6 views PBR.json'):
        path=app/relative
        if path.is_file():digest.update(path.read_bytes())
    for name in ('Hi3DBackend/ready.json','Hi3DBackend/ready-high-resolution.json','PixelArtistryBackend/ready.json'):
        path=app.parent/name
        if path.is_file():digest.update(path.read_bytes())
    key=digest.hexdigest();index_path=app/'generated/refinement-cache.json'
    try:index=json.loads(index_path.read_text(encoding='utf-8'))
    except (OSError,ValueError):index={}
    if not isinstance(index,dict):index={}
    entry=index.get(key);cached=app/entry if isinstance(entry,str) else None
    if settings.get('reuse_completed',True) and cached and cached.resolve().is_relative_to((app/'generated').resolve()) and cached.is_file():
        state.update(result=str(cached),preview_model=str(cached),overall_percent=100,
                     message='Reusing the completed result for the same mesh, reference image and refinement settings.')
        return cached
    result=Path(_apply(app,mesh,image,settings,state,event))
    if result.resolve().is_relative_to((app/'generated').resolve()) and result.is_file():
        with _cache_lock:
            try:index=json.loads(index_path.read_text(encoding='utf-8'))
            except (OSError,ValueError):index={}
            if not isinstance(index,dict):index={}
            index[key]=result.resolve().relative_to(app.resolve()).as_posix();index=dict(list(index.items())[-64:])
            temporary=index_path.with_suffix('.tmp');temporary.write_text(json.dumps(index),encoding='utf-8');temporary.replace(index_path)
    return result


import threading
_cache_lock=threading.Lock()


def _apply(app,mesh,image,settings,state,event):
    settings = settings or {}
    stages = extra_stages(settings)
    if not stages:return Path(mesh)
    units = int(state.setdefault('pipeline_units', stages))
    state.update(original_mesh_result=str(mesh),result=str(mesh),preview_model=str(mesh))
    generator = read_generator(mesh)
    service=require_setup(app,settings)
    if settings.get('optimize_for_3d_printing'):
        from mesh_service import finish_mesh
        state.update(generation_stage='Optimizing for 3-D printing',stage_percent=None)
        mesh=finish_mesh(app,mesh,{'simplify_print_mesh':True,**{key:settings[key] for key in ('print_target_triangles',) if key in settings}},event,state)
        record(mesh,generator,app=app,reference=image)
        state.update(result=str(mesh),preview_model=str(mesh))
        stages-=1
    if settings.get('use_hi3d'):
        from hi3d_refinement import refine
        phase = max(0, units - stages)
        values=(settings['hi3d_settings'],) if settings.get('hi3d_settings') else ()
        color={'preserve_color':False} if service is not None or settings.get('use_supratex') or settings.get('use_paint') or settings.get('use_gameasset_tex') else {}
        mesh=link_mesh_variant(app,refine(app,mesh,image,state,event,phase,*values,**color),mesh)
        if settings.get('optimize_for_3d_printing') and 'print_target_triangles' in settings:
            from mesh_output import triangle_count
            if (triangle_count(mesh) or 0)>settings['print_target_triangles']:
                mesh=finish_mesh(app,mesh,{'simplify_print_mesh':True,'print_target_triangles':settings['print_target_triangles']},event,state)
        record(mesh, generator, app=app, reference=image)
        state.update(result=str(mesh),preview_model=str(mesh))
    if settings.get('use_gameasset_tex'):
        from gameasset_tex import texture
        return link_mesh_variant(app,texture(app,mesh,image,{**settings,'_gameasset_phase':max(0,units-1)},state,event),mesh)
    if settings.get('use_paint'):
        from paint_windows import texture
        return link_mesh_variant(app,texture(app,mesh,image,settings,state,event),mesh)
    if settings.get('use_supratex'):
        from supratex_windows import texture
        return link_mesh_variant(app,texture(app,mesh,image,settings,state,event),mesh)
    if service is None:return Path(mesh)
    service.event=event;service.state=state
    backend=settings.get('ultratex_backend','gguf')
    if not image or not Path(image).is_file():raise RuntimeError('UltraTex needs a reference image. The original mesh is preserved.')
    try:
        q=requests.get('http://127.0.0.1:8188/queue',timeout=10).json()
        if not q.get('queue_running') and not q.get('queue_pending'):requests.post('http://127.0.0.1:8188/free',json={'unload_models':True,'free_memory':True},timeout=30)
    except requests.RequestException:
        pass
    name='3d/ultratex-'+uuid.uuid4().hex+'.glb';dest=service.base/'input'/name;dest.parent.mkdir(exist_ok=True);shutil.copy2(mesh,dest)
    reference='ultratex-'+uuid.uuid4().hex+'.png'
    from image_inputs import normalize
    normalized,_=normalize(Path(image).read_bytes(),Path(app)/'generated/inputs',Path(image).name);shutil.copy2(normalized,service.base/'input'/reference)
    state['message']='Applying UltraTex to the Hi3D-refined mesh…' if settings.get('use_hi3d') else 'Applying UltraTex to the generated mesh…'
    try:
        appearance={key:settings[field] for key,field in [('front','texture_front'),('matte','texture_matte'),('view_resolution','ultratex_view_resolution'),('strict_profile','strict_ultratex_profile')] if field in settings}
        result=service.texture_mesh(name,reference,int(settings.get('ultratex_views',6)),int(settings.get('ultratex_resolution',1024)),int(settings.get('ultratex_steps',25)),backend,units-1,**appearance)
        target=Path(app)/'generated/models'/(Path(mesh).stem+'-textured-'+uuid.uuid4().hex[:6]+'.glb');target.parent.mkdir(exist_ok=True);shutil.copy2(result,target);return link_mesh_variant(app,target,mesh)
    except Cancelled:
        raise
    except RuntimeError as error:
        if settings.get('use_hi3d') and not event.is_set():
            raise RuntimeError(f'{error} The Hi3D-refined mesh was saved in Recent outputs.') from error
        raise
    finally:
        try:requests.post('http://127.0.0.1:8190/free',json={'unload_models':True,'free_memory':True},timeout=10)
        except requests.RequestException:pass
        if service.process:
            from job_control import stop_process
            stop_process(service.process)

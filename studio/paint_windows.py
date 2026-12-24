"""Hunyuan3D Paint 2.1 via an existing WanGP runtime and user-authorized checkpoints."""
import json, os, shutil, uuid, hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from job_control import Cancelled, run
from supratex_windows import runtime
from mesh_output import glb_document

LICENSE='https://huggingface.co/tencent/Hunyuan3D-2.1/blob/0b94677654c57bb9a6b6845cd7b704ccf551d327/LICENSE'
WEIGHTS='https://huggingface.co/DeepBeepMeep/3D/tree/a5bb484b6ea432cdc30d1e0f74d9a2b4c4548ac9'
FILES={
 'hunyuan3d_21_paint_int8_convrot.safetensors':(3095494699,'aac3c788a74e77ded4d1e5e5015ad4baf4b2f25edeba0e21080324cb00a480a4'),
 'hunyuan3d/dinov2_giant_fp16.safetensors':(2273040536,'c53a37dca59b2eb1afa7d495b1a47da70c3c4ac7dfa9b112131df7222ae748ed'),
 'hunyuan3d/hunyuan3d_21_paint_vae_fp16.safetensors':(167335590,'06ec9b17ce2c4e863e1dc97e975e36d30c26f3815bf662bb50a07cd460316555'),
 'hunyuan3d/realesrgan_x4plus_fp16.safetensors':(33461878,'e7bd885765b71d500e1b54f8da49f77670292f9619cd7242fa7967f72d0e6d44'),
}
MESH_MODELS={'pixal','pixal-gguf','trellis','trellis-gguf','trellis-v1','step1x-3d','hy3d20','hy3d21','hy3dmv','hy3dmvturbo','direct3d-v3'}

def has_weights(folder):
    try:return all((folder/name).is_file() and (folder/name).stat().st_size==size for name,(size,_) in FILES.items())
    except OSError:return False

def locate(app):
    app=Path(app)
    connection=runtime(app)
    if not connection:return None,None
    root,_=connection
    if not (root/'postprocessing/hunyuan3d_paint/texturer.py').is_file():return connection,None
    from model_storage import library_subfolder
    folders=[library_subfolder(app,'Runtimes/wangp/shared-checkpoints'),root/'ckpts',root]
    try:folders.insert(0,Path(json.loads((app/'paint-runtime.json').read_text(encoding='utf8'))['weights']))
    except (OSError,ValueError,KeyError,TypeError):pass
    return connection,next((p for p in folders if has_weights(p)),None)

def connect(app,folder):
    folder=Path(folder).resolve()
    if not has_weights(folder):raise ValueError('Choose the folder containing the four complete Paint 2.1 INT8 checkpoints (including hunyuan3d subfolder).')
    target=Path(app)/'paint-runtime.json'
    temp=target.with_suffix('.tmp')
    temp.write_text(json.dumps({'weights':str(folder)}),encoding='utf8')
    temp.replace(target)

def status(app):
    connection,weights=locate(app)
    return {'connected':bool(connection and (connection[0]/'postprocessing/hunyuan3d_paint/texturer.py').is_file()),
            'ready':bool(weights),'license':LICENSE,'weights_url':WEIGHTS}

def require_setup(app,settings):
    if settings.get('paint_terms') is not True:
        raise ValueError('Read and explicitly accept the Hunyuan3D 2.1 terms before running Paint.')
    connection,weights=locate(app)
    if not connection or not (connection[0]/'postprocessing/hunyuan3d_paint/texturer.py').is_file():
        raise ValueError('Connect a compatible WanGP runtime through SUPRA-Tex setup first.')
    if not weights:raise ValueError('Connect the complete Paint 2.1 checkpoint folder first. No weights are bundled.')
    return connection,weights

def texture(app,mesh,image,settings,state,event):
    if event.is_set():raise Cancelled()
    (root,python),weights=require_setup(app,settings)
    app,mesh=Path(app),Path(mesh)
    if mesh.suffix.lower()!='.glb' or not glb_document(mesh):
        raise ValueError('Paint 2.1 needs a static GLB mesh, not a splat.')
    doc=glb_document(mesh)
    if doc.get('skins') or doc.get('animations') or not doc.get('meshes') or any(p.get('mode',4)!=4 for m in doc['meshes'] for p in m.get('primitives',[])):
        raise ValueError('Paint 2.1 requires a static triangle mesh. The source is preserved.')
    if not image or not Path(image).is_file():raise ValueError('Paint 2.1 needs a matching reference image.')
    def show(stage):
        state.update(message=stage,generation_stage='Hunyuan3D Paint 2.1',generation_detail=stage,stage_percent=None,stage_eta=None,total_eta=None)
    show('Verifying Paint 2.1 checkpoints')
    for name,(size,digest) in FILES.items():
        sha=hashlib.sha256()
        with (weights/name).open('rb') as stream:
            while chunk:=stream.read(4*1024*1024):
                if event.is_set():raise Cancelled()
                sha.update(chunk)
        if sha.hexdigest()!=digest:raise ValueError('Paint 2.1 checkpoint failed integrity verification: '+name)
    import requests
    with requests.Session() as session:
        session.trust_env=False
        for port in (8188,8190):
            endpoint=f'http://127.0.0.1:{port}'
            try:
                queue=session.get(endpoint+'/queue',timeout=2).json()
                if not queue.get('queue_running') and not queue.get('queue_pending'):
                    session.post(endpoint+'/free',json={'unload_models':True,'free_memory':True},timeout=5)
            except (requests.RequestException,ValueError):pass
    from gpu_distribution import primary_cuda_environment
    from model_storage import library_subfolder
    cache=library_subfolder(app,'Runtimes/wangp/shared-cache')
    cache.mkdir(parents=True,exist_ok=True)
    env={**os.environ,**primary_cuda_environment(app=app,minimum_compute=8),
         'HF_HUB_OFFLINE':'1','TRANSFORMERS_OFFLINE':'1','HF_HOME':str(cache/'huggingface'),
         'TORCH_HOME':str(cache/'torch'),'TRITON_CACHE_DIR':str(cache/'triton')}
    folder=app/'generated/models'/uuid.uuid4().hex
    folder.mkdir(parents=True)
    target=folder/'Hunyuan3D Paint 2.1.glb'
    with TemporaryDirectory(prefix='paint-',dir=folder) as scratch:
        work=Path(scratch)
        from supra_orientation import plan,transform
        from mesh_output import rotate_glb_for_texture,print_texture_pitch
        orientation=plan(mesh)
        source=mesh.resolve()
        if orientation.matrix:
            source=transform(source,work/'aligned.glb',orientation.matrix,event)
        front=settings.get('texture_front',0)
        pitch=settings.get('supratex_input_pitch',print_texture_pitch(mesh))
        if front not in (0,90,-90,180) or pitch not in (0,90,-90):raise ValueError('Invalid reference orientation.')
        if pitch:source=rotate_glb_for_texture(source,work/'upright.glb',pitch,axis='x')
        if front:source=rotate_glb_for_texture(source,work/'front.glb',front)
        painted=work/'painted.glb'
        progress=work/'paint-progress.txt'
        def poll():
            try:detail=progress.read_text(encoding='utf8').strip()
            except OSError:return
            if detail:show(detail)
        show('Starting local Paint 2.1 engine')
        results=run([python,'-I',app/'paint_worker.py',root,weights,source.resolve(),Path(image).resolve(),painted.resolve()],event,cwd=root,env=env,timeout=7200,on_poll=poll)
        (folder/'paint.log').write_text(results.stdout+'\n'+results.stderr,encoding='utf8')
        if results.returncode or not painted.is_file():
            from reference_fit import worker_error
            raise RuntimeError('Paint 2.1 did not return a textured mesh. '+worker_error(results))
        show('Validating generated PBR material and texture')
        from texture_validation import validate
        details=validate(painted,folder/'texture-validation.json',engine='Hunyuan3D Paint 2.1',stage='WanGP GLB export')
        if front:painted=rotate_glb_for_texture(painted,work/'restore-front.glb',-front)
        if pitch:painted=rotate_glb_for_texture(painted,work/'restore-pitch.glb',-pitch,axis='x')
        if orientation.inverse:painted=transform(painted,work/'restore.glb',orientation.inverse,event)
        if event.is_set():raise Cancelled()
        shutil.move(painted,target)
    return target

"""Pinned, opt-in GameAsset-Tex-4B setup and fixed local mesh texture contract."""
from pathlib import Path
import hashlib, json, os, shutil, tempfile, uuid, requests
from job_control import Cancelled
from model_downloads import download, verified
import gameasset_triton

NODE_REPO='studie-tech/GameAsset-Tex-4B'
NODE_REVISION='ef766e81298774e88704bd7ca6ca88f0637b0339'
WEIGHT_REPO='GameAsset-dev/GameAsset-Tex-4B'
WEIGHT_REVISION='9aee3611cb70d55a79745618b7d938d7bd2a9a87'
BASE_REPO='Comfy-Org/flux2-klein-4B'
BASE_REVISION='5b3abca5c0dc1ecd4eaf3340868d09063fc1c965'
NODE_FILES={
 '__init__.py':'371046d7e23b19054290cdb99790f8dd1c0324e426fb3daf7582ffcb83d95490',
 'comfyui/__init__.py':'8e5d11640955e709917f34d1b3e8bcaa9b7b71973a2756c1780199d6cd1a5a88',
 'comfyui/nodes.py':'cb3fda1ae358efe91d74b9aec091d0a4558af81f0f15f740d2fa3202a33bb3ac',
 'comfyui/ultratex_4b_compat.py':'304a6bbb5596916eb483c1a718b86ee15abf741727e79c0061d28063fc34e1ac',
 'LICENSE':'d60d5b03f605c4b7d27ddfaa8db28ff6ca974a327b5989bbe222a946859b4650',
 'NOTICE':'3f7906eb3f300946ef56a78c3a21afccfcb2f649acf167a88fda20c41d711f15'}
GRAPH_SHA='f1f34893e3069373679a9a8c54185d62543b42600e9491bc0cb592b5e638f2de'
WEIGHTS=(
 (BASE_REPO,BASE_REVISION,'split_files/diffusion_models/flux-2-klein-base-4b.safetensors','diffusion_models','flux-2-klein-base-4b.safetensors',7751105712,'9c5fed22b76baea749d88fc2abe3ad53245e7b21a0d353a762665eea00043b92'),
 (BASE_REPO,BASE_REVISION,'split_files/vae/flux2-vae.safetensors','vae','flux2-vae.safetensors',336211292,'868fe7b343cc8f3a19dbcfcafbc3d5f888802be3f89bd81b65b3621a066ce8f3'),
 (WEIGHT_REPO,WEIGHT_REVISION,'comfyui/gameasset_tex_4b_lora_comfy.safetensors','loras','gameasset_tex_4b_lora_comfy.safetensors',1478523024,'8c1f6c7017d176176474f680b180451754117dcbaea8964bc1516441357c8772'),
 (WEIGHT_REPO,WEIGHT_REVISION,'vae/gameasset_tex_4b_decoder.pt','ultratex','gameasset_tex_4b_decoder.pt',99284635,'b9a6e420cad87411d87920d4c6dca223f0ede854124f4d48aabfd0acdf7c43ec'),
 (WEIGHT_REPO,WEIGHT_REVISION,'comfyui/empty_pos_4b.pt','ultratex','empty_pos_4b.pt',15747214,'f3e8d48bd6c6c79b742a5a97c5736f0b6e20ab782d200de7f73cfcef59d40f36'))
NODE_TYPES={'UTXLoadMeshV2','UTXUnwrapMeshUVV25','LoadImage','UNETLoader','VAELoader','GameAssetTex4BEmptyConditioning','UTXPrepareTextureV25','UTXGenerateTextureViewsV23','UTXFastSurfaceTextureBaker','SaveGLB','PreviewImage'}
ENDPOINT='http://127.0.0.1:8188'
MESH_MODELS={'pixal','trellis','pixal-gguf','trellis-gguf','trellis-v1','step1x-3d','hy3d20','hy3d21','hy3dmv','hy3dmvturbo'}

def paths(app):
    from model_storage import managed_folder
    app=Path(app)
    base=app.parent/'ComfyUI_windows_portable/ComfyUI'
    models=managed_folder(app,'ComfyUI_windows_portable/ComfyUI/models').resolve()
    pack=base/'custom_nodes/GameAsset-Tex-4B'
    return base,models,pack

def safe_under(root,rel):
    root=Path(root).resolve();p=root/rel
    if not p.is_relative_to(root) or p.resolve()!=p:raise ValueError('A GameAsset path is redirected outside its approved location.')
    return p

def alternate_slot(row):
    if row['folder']=='ultratex':
        # Publisher conditioning enumerates top-level .pt files only.
        return 'CreativeStudio-GameAsset4B-'+row['sha256'][:8]+'-'+row['filename']
    return 'CreativeStudio/GameAsset-Tex-4B/'+row['filename']

def choose_destination(root,row,force_namespace=False):
    normal=safe_under(root,row['folder']+'/'+row['filename'])
    alt=alternate_slot(row)
    namespaced=safe_under(root,row['folder']+'/'+alt)
    if force_namespace or namespaced.exists() or normal.exists() and (not normal.is_file() or normal.stat().st_size!=row['size']):
        return {**row,'slot':alt,'destination':str(namespaced),'original_destination':str(normal),'original_conflict':normal.exists()}
    return {**row,'slot':row['filename'],'destination':str(normal),'original_destination':str(normal),'original_conflict':False}

def files(app):
    _,root,_=paths(app)
    return [choose_destination(root,dict(repo=repo,revision=rev,name=source,folder=folder,filename=name,size=size,sha256=sha,license='apache-2.0'))
            for repo,rev,source,folder,name,size,sha in WEIGHTS]

def pack_verified(pack):
    try:return pack.is_dir() and pack.resolve()==pack.absolute() and all(safe_under(pack,name).is_file() and hashlib.sha256(safe_under(pack,name).read_bytes()).hexdigest()==digest for name,digest in NODE_FILES.items())
    except (OSError,ValueError):return False

def state_file(app):return Path(app)/'gameasset-tex-ready.json'

def stat_stamp(row):
    p=Path(row['destination'])
    try:s=p.stat();return [s.st_size,s.st_mtime_ns,row['sha256']] if p.is_file() else None
    except OSError:return None

def schema():
    r=requests.get(ENDPOINT+'/object_info',timeout=5);r.raise_for_status();value=r.json()
    if not isinstance(value,dict):raise ValueError('Invalid ComfyUI node inventory.')
    return value

def status(app, *, check_runtime=True):
    base,_,pack=paths(app);rows=files(app);stamps={r['filename']:stat_stamp(r) for r in rows}
    present=all(stamps[r['filename']] and stamps[r['filename']][0]==r['size'] for r in rows)
    try:known=json.loads(state_file(app).read_text(encoding='utf8'))
    except (OSError,ValueError):known={}
    weights=present and known.get('files')==stamps and known.get('slots')=={row['filename']:row['slot'] for row in rows}
    code=pack_verified(pack)
    runtime=gameasset_triton.status(app)
    runtime_active=bool(check_runtime and code and weights and runtime['installed'] and gameasset_triton.active(app))
    missing_nodes=None;contract_error=None
    if runtime_active:
        try:
            available=schema();missing_nodes=sorted(NODE_TYPES-set(available))
            if not missing_nodes:
                graph(app,available,'fixture.glb','fixture.png','fixture-check')
                for kind,key,index in [('UNETLoader','unet_name',0),('VAELoader','vae_name',1),('UTXGenerateTextureViewsV23','lora_name',2),('UTXGenerateTextureViewsV23','decoder_name',3),('GameAssetTex4BEmptyConditioning','empty_pos_file',4)]:
                    selected_slot(available,kind,key,rows[index]['slot'],strict=True)
        except (requests.RequestException,ValueError,KeyError,TypeError) as error:contract_error=str(error)
    ready=bool(weights and code and runtime_active and missing_nodes==[] and contract_error is None)
    tested=bool(ready and texture_tested(app,stamps,runtime))
    if ready:message=('GameAsset-Tex has generated a verified textured GLB. Use a transparent PNG.' if tested else 'Pinned weights, isolated Triton runtime and required nodes detected. Actual texture generation has not yet been verified.')
    elif code and weights and not runtime['installed']:message='GameAsset model files verified. '+runtime['message']
    elif code and weights:message='Files and isolated Triton verified. Start or restart idle CreativeStudio ComfyUI; required UltraTex node contract must pass.'+(' '+contract_error if contract_error else '')
    elif pack.exists() and not code:message='An existing node pack differs from the pinned publisher files. It will not be overwritten.'
    else:message='Review and install the exact GameAsset-Tex model and node pack.'
    return dict(ready=ready,installed=bool(weights and code),weights_present=present,weights_verified=weights,node_pack_verified=code,
                backend_present=(base/'main.py').is_file(),missing_nodes=missing_nodes,message=message,runtime=runtime,runtime_active=runtime_active,generation_tested=tested,
                files=[{**r,'present':bool(stamps[r['filename']] and stamps[r['filename']][0]==r['size']),'verified':bool(weights)} for r in rows])

def static_code_review(name,payload,expected):
    # Source bytes must exactly match the publisher revision reviewed during
    # integration. The AST check is a supplementary safeguard, not a sandbox.
    if hashlib.sha256(payload).hexdigest()!=expected:raise ValueError('Pinned source checksum changed: '+name)
    if not name.endswith('.py'):return
    import ast
    tree=ast.parse(payload.decode('utf8'))
    for node in ast.walk(tree):
        if isinstance(node,(ast.Import,ast.ImportFrom)):
            modules=[a.name for a in node.names] if isinstance(node,ast.Import) else [node.module or '']
            if any(m.split('.')[0] in {'requests','urllib','socket','subprocess','pickle','dill','marshal','ctypes'} for m in modules):
                raise ValueError('Unexpected network/process/deserialization import: '+name)
        if isinstance(node,ast.Call):
            call=ast.unparse(node.func)
            if call in {'eval','exec','compile','os.system','subprocess.run','subprocess.Popen','pickle.load','pickle.loads'}:
                raise ValueError('Unexpected execution or deserialization call: '+name)
            safe_key='weights_only' if call=='torch.load' else 'safe_load' if call.endswith('.load_torch_file') else None
            if safe_key and not any(kw.arg==safe_key and isinstance(kw.value,ast.Constant) and kw.value.value is True for kw in node.keywords):
                raise ValueError('Unsafe tensor deserialization call: '+name)

def plan(app):
    info=status(app,check_runtime=False);_,models,pack=paths(app)
    weights_missing=sum(r['size'] for r in info['files'] if not r['present'])
    missing=weights_missing+info['runtime']['download_bytes']
    anchor=next((p for p in (models,*models.parents) if p.is_dir()),None)
    free=shutil.disk_usage(anchor).free if anchor else 0
    approvable=info['backend_present'] and (not pack.exists() or info['node_pack_verified']) and info['runtime']['approvable'] and free>=missing+256*1024**2+(gameasset_triton.MAX_UNPACKED if info['runtime']['requires_install'] else 0)
    return {**info,'approvable':approvable,'storage_free_bytes':free,'safety':['Exact publisher revisions and SHA-256 verified against official public metadata. All files rechecked before publication.','Static source review: no network or shell/process calls, eval/exec or unguarded tensor load in the pinned extensible node pack.','The compatibility pack intentionally patches loaded UltraTex validation/LoRA functions. Runtime code is not a sandbox; review the MIT source before approval.','The two publisher .pt files are restricted to this known contract; the conditioning loader uses weights_only=True and the checked UltraTex decoder source uses safe_load=True. Arbitrary .pt files and unknown node code are not installed.','No existing files are replaced. A same-name conflicting file is preserved; the reviewed exact artifact is assigned a separate deterministic GameAsset slot. Storage is checked again before download.'], 'node_repo':'https://github.com/'+NODE_REPO,'node_revision':NODE_REVISION,'node_license':'MIT',
            'node_files':[{'name':name,'sha256':digest} for name,digest in NODE_FILES.items()],
            'download_bytes':missing,'weight_download_bytes':weights_missing,
            'publisher':'https://huggingface.co/'+WEIGHT_REPO,
            'notice':'Publisher reports 12+ GB NVIDIA VRAM. Installs only the pinned node pack and exact five model files, including two publisher .pt weights used by verified safe-load code; no arbitrary node code is installed. Existing files are never replaced. The shared ComfyUI UltraTex nodes and compatible isolated Triton runtime are required. Dependency download is listed separately below. Restart an idle CreativeStudio-managed backend afterward; input requires a mesh and transparent reference PNG.'}

def install(app,state,event,*,approve_runtime=False):
    app=Path(app);base,models,pack=paths(app)
    if not (base/'main.py').is_file():raise ValueError('Install the shared ComfyUI backend first.')
    if pack.exists() and not pack_verified(pack):raise ValueError('An existing GameAsset node pack differs; no files were replaced.')
    dependency=gameasset_triton.status(app)
    if not dependency['approvable']:raise ValueError(dependency['message'])
    if dependency['requires_install'] and approve_runtime is not True:raise PermissionError('Review and approve the pinned Triton and CPython runtime dependency first.')
    if dependency['requires_install']:gameasset_triton.install(app,state,event)
    rows=files(app);staging=models/'.creative-studio-gameasset-staging';pending=[];resolved=[]
    for initial in rows:
        if event.is_set():raise Cancelled()
        row=initial
        target=Path(row['destination'])
        if target.exists():
            state['message']='Checking existing '+row['filename']
            if not verified(target,row):
                original=Path(row['original_destination'])
                if target!=original:raise ValueError('The exact GameAsset slot is occupied by a different file; both preserved: '+row['slot'])
                row=choose_destination(models,row,force_namespace=True);target=Path(row['destination'])
                state['message']='Preserving conflicting existing '+row['filename']+'; using '+row['slot']
                if target.exists() and not verified(target,row):raise ValueError('The exact GameAsset slot is occupied by a different file; both preserved: '+row['slot'])
        if not target.exists():
            temp=safe_under(models,'.creative-studio-gameasset-staging/'+row['folder']+'/'+row['filename'])
            pending.append({**row,'destination':str(temp),'target':str(target)})
        resolved.append(row)
    rows=resolved
    models.mkdir(parents=True,exist_ok=True)
    if shutil.disk_usage(models).free<sum(row['size'] for row in pending)+256*1024**2:raise ValueError('Not enough disk space for all missing GameAsset files.')
    if pending:download(pending,state,event,workers=3,app=app,resumable=True)
    for row in pending:
        if event.is_set():raise Cancelled()
        temp=Path(row['destination']);target=Path(row['target'])
        if not verified(temp,row):raise RuntimeError('Staged file was not verified.')
        target.parent.mkdir(parents=True,exist_ok=True)
        # The same-volume hard link publishes atomically and refuses overwrite.
        if target.exists():
            if not verified(target,row):raise ValueError('Destination changed; file preserved.')
        else:os.link(temp,target)
        temp.unlink()
    if not pack.exists():
        parent=base/'custom_nodes';parent.mkdir(exist_ok=True)
        if parent.resolve()!=parent.absolute():raise ValueError('Custom node folder is redirected.')
        with tempfile.TemporaryDirectory(prefix='.creative-gameasset-',dir=parent) as directory:
            stage=Path(directory)
            for name,expected in NODE_FILES.items():
                if event.is_set():raise Cancelled()
                url=f'https://raw.githubusercontent.com/{NODE_REPO}/{NODE_REVISION}/{name}'
                r=requests.get(url,timeout=25,allow_redirects=False);r.raise_for_status()
                if len(r.content)>200000:raise ValueError('Pinned node source is unexpectedly large: '+name)
                static_code_review(name,r.content,expected)
                target=safe_under(stage,name);target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(r.content)
            if pack.exists():raise ValueError('Node pack appeared during setup; no existing code was overwritten.')
            # Windows rename does not replace an existing destination.
            stage.rename(pack)
    if not pack_verified(pack):raise RuntimeError('The pinned GameAsset node pack did not verify.')
    stamps={row['filename']:stat_stamp(row) for row in rows}
    marker=state_file(app);tmp=marker.with_suffix('.tmp')
    tmp.write_text(json.dumps({'files':stamps,'slots':{row['filename']:row['slot'] for row in rows},'version':NODE_REVISION}),encoding='utf8');tmp.replace(marker)
    state.update(message='GameAsset files, node source and isolated Triton imports verified. Start or restart idle CreativeStudio ComfyUI; generation remains untested.',overall_percent=100,percent=100)

def require_setup(app):
    info=status(app)
    if not info['ready']:raise ValueError(info['message'])
    return info

def selected_slot(node_schema,kind,key,slot,strict=False):
    field=node_schema[kind]['input']['required'][key][0]
    if isinstance(field,list):
        matched=[value for value in field if isinstance(value,str) and value.replace('\\','/').casefold()==slot.replace('\\','/').casefold()]
        if len(matched)==1:return matched[0]
        if strict:raise ValueError('Runtime has not detected the exact GameAsset file: '+slot)
    return slot

def graph(app,node_schema,mesh,image,prefix,settings=None):
    from template_graph import Compiler
    source=Path(app)/'assets/workflows/gameasset-tex-4b.json'
    payload=source.read_bytes()
    if hashlib.sha256(payload).hexdigest()!=GRAPH_SHA:raise ValueError('Pinned GameAsset workflow failed verification.')
    workflow=json.loads(payload)
    result=Compiler(workflow,node_schema).compile();rows=files(app)
    if set(n['class_type'] for n in result.values())-NODE_TYPES:raise ValueError('Unexpected node in the fixed GameAsset workflow.')
    for node in result.values():
        kind=node['class_type'];values=node['inputs']
        if kind=='UTXLoadMeshV2':values.update(mesh_file='(enter a custom path)',file_path=mesh,copy_uvs=False,blender_path='')
        elif kind=='LoadImage':values['image']=image
        elif kind=='UNETLoader':values.update(unet_name=selected_slot(node_schema,kind,'unet_name',rows[0]['slot']),weight_dtype='fp8_e4m3fn')
        elif kind=='VAELoader':values['vae_name']=selected_slot(node_schema,kind,'vae_name',rows[1]['slot'])
        elif kind=='GameAssetTex4BEmptyConditioning':values['empty_pos_file']=selected_slot(node_schema,kind,'empty_pos_file',rows[4]['slot'])
        elif kind=='UTXGenerateTextureViewsV23':values.update(lora_name=selected_slot(node_schema,kind,'lora_name',rows[2]['slot']),decoder_name=selected_slot(node_schema,kind,'decoder_name',rows[3]['slot']))
        elif kind=='SaveGLB':values['filename_prefix']=prefix
    return result

def texture(app,mesh,image,settings,job,event):
    from PIL import Image
    from image_inputs import normalize
    from comfy_progress import Progress,comfy_failure,prompt_history
    from workspace_assets import find_model
    app=Path(app);mesh=Path(mesh)
    if not image or not Path(image).is_file() or mesh.suffix.lower()!='.glb':raise ValueError('GameAsset-Tex needs a GLB mesh and a transparent reference PNG.')
    if event.is_set():raise Cancelled()
    require_setup(app)
    node_schema=schema();base,_,_=paths(app)
    with Image.open(image) as original:
        if original.format!='PNG':raise ValueError('GameAsset-Tex needs a transparent reference PNG.')
        alpha=original.convert('RGBA').getchannel('A')
        if alpha.getextrema()[0]==255 or not alpha.getbbox():raise ValueError('GameAsset-Tex needs a visible subject and a transparent background. Remove the background before generating.')
    reference,_=normalize(Path(image).read_bytes(),app/'generated/inputs',Path(image).name)
    unique='gameasset-'+uuid.uuid4().hex
    inputs=base/'input';inputs.mkdir(exist_ok=True)
    mesh_name=unique+'.glb';image_name=unique+'.png'
    old_port,old_prompt=job.get('port'),job.get('prompt_id')
    progress=None
    try:
        if event.is_set():raise Cancelled()
        shutil.copy2(mesh,inputs/mesh_name);shutil.copy2(reference,inputs/image_name)
        workflow=graph(app,node_schema,mesh_name,image_name,'creative-studio/'+unique,settings)
        progress=Progress(job,8188)
        progress.phase=max(0,int((settings or {}).get('_gameasset_phase',0)))-1
        progress.set_graph(workflow)
        job.update(generation_stage='Texturing with GameAsset-Tex 4B',generation_detail='Generating albedo views and a 2K UV texture',port=8188)
        r=requests.post(ENDPOINT+'/prompt',json={'prompt':workflow,'client_id':progress.client},timeout=60)
        if not r.ok:raise RuntimeError('GameAsset workflow rejected: '+r.text[:1200])
        prompt_id=r.json()['prompt_id'];job['prompt_id']=prompt_id
        history=prompt_history(ENDPOINT,prompt_id,job,event,timeout=7200)
        if history.get('status',{}).get('status_str')=='error':raise RuntimeError(comfy_failure(history))
        artifact=find_model(history.get('outputs',{}),base/'output')
        if not artifact or artifact.suffix.lower()!='.glb' or not artifact.resolve().is_relative_to((base/'output').resolve()):raise RuntimeError('GameAsset did not return a valid saved GLB.')
        destination=app/'generated/models'/(mesh.stem+'-gameasset-'+uuid.uuid4().hex[:8]+'.glb')
        if not textured_glb(artifact):raise RuntimeError('GameAsset returned a GLB without a verified base-color texture.')
        destination.parent.mkdir(parents=True,exist_ok=True)
        staging=destination.with_suffix('.partial')
        try:
            if event.is_set():raise Cancelled()
            shutil.copy2(artifact,staging)
            if event.is_set():raise Cancelled()
            if destination.exists():raise ValueError('GameAsset output destination exists; original preserved.')
            staging.rename(destination)
        finally:staging.unlink(missing_ok=True)
        stamp_texture_test(app,destination)
        return destination
    finally:
        if progress:progress.close()
        job.update(port=old_port or 8188,prompt_id=old_prompt)
        for name in (mesh_name,image_name):
            (inputs/name).unlink(missing_ok=True)


def textured_glb(path):
    # Verify the embedded image bytes, bounds, mesh UV assignments and material
    # references with the same validator as the existing texture engines.
    try:
        from texture_validation import validate,TextureValidationError
        return bool(validate(path,engine='GameAsset-Tex 4B',stage='export')['base_color_images'])
    except (OSError,ValueError,TextureValidationError):return False

def texture_tested(app,stamps,runtime):
    try:
        marker=json.loads((Path(app)/'gameasset-texture-tested.json').read_text(encoding='utf8'))
        artifact=Path(app)/marker['artifact']
        return (marker['files']==stamps and marker['runtime']==gameasset_triton.RUNTIME_ID and
                artifact.resolve().is_relative_to((Path(app)/'generated/models').resolve()) and artifact.is_file() and marker.get('artifact_stamp') is not None and gameasset_triton._stamp(artifact)==marker['artifact_stamp'])
    except (OSError,ValueError,KeyError,TypeError):return False

def stamp_texture_test(app,destination):
    try:
        marker=Path(app)/'gameasset-texture-tested.json';temporary=marker.with_suffix('.tmp')
        temporary.write_text(json.dumps({'files':{r['filename']:stat_stamp(r) for r in files(app)},'runtime':gameasset_triton.RUNTIME_ID,
            'artifact':str(destination.relative_to(app)),'artifact_stamp':gameasset_triton._stamp(destination)}),encoding='utf8');temporary.replace(marker)
    except (OSError,ValueError):pass

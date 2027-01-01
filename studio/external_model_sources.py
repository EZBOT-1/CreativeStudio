"""Opt-in, read-only search roots for existing local model libraries.

Never expose unverified external weights to a running engine. Reviewed
catalog transfers may copy a digest-matching file into app-owned storage;
Ollama pulls may seed digest-matching blobs but still verify the remote tag.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import threading
import uuid

_LOCK = threading.RLock()
KINDS = {'comfyui': ('checkpoints','diffusion_models','unet','text_encoders','clip','clip_vision','vae','loras','controlnet','embeddings','upscale_models','model_patches','background_removal','geometry_estimation','ultratex','Trellis2','Pixal3D-GGUF','VecShape_int8','facebook','dinov3_vitl16','Ruicheng','audio_encoders','latent_upscale_models'),
         'forge': ('Stable-diffusion','Lora','LyCORIS','VAE','ControlNet','ESRGAN','RealESRGAN','SwinIR','embeddings','text_encoder','diffusion_models'),
         'ollama': ('blobs','manifests')}


def _safe(path):
    from model_storage import is_link
    try:
        return path.resolve(strict=True) == path and not is_link(path)
    except (OSError,RuntimeError):
        return False


def _nonmanaged(app, folder):
    from model_storage import FOLDERS, managed_folder, state
    app=Path(app).resolve()
    if folder==folder.parent or folder==app.parent or app.is_relative_to(folder) or folder.is_relative_to(app):
        raise ValueError('Choose an existing model folder outside Creative Studio itself.')
    protected=[*(app.parent/key for key in FOLDERS),*(managed_folder(app,key) for key in FOLDERS)]
    active=state(app).get('active')
    if active:protected.append(Path(active))
    for p in protected:
        dest=Path(p).resolve()
        if folder.is_relative_to(dest) or dest.is_relative_to(folder):
            raise ValueError('This is already Creative Studio model storage. Choose a separate existing library.')


def _categories(folder, kind):
    return [name for name in KINDS[kind] if (folder/name).is_dir() and _safe(folder/name)]


def validate(app, path, kind):
    if kind not in KINDS:raise ValueError('Choose ComfyUI, Forge or Ollama.')
    folder=Path(path).resolve(strict=True)
    if not folder.is_dir() or folder==folder.parent or str(folder).startswith(chr(92)*2) or not _safe(folder):
        raise ValueError('Choose an existing local model folder.')
    categories=_categories(folder,kind)
    ready=(len(categories)==2 if kind=='ollama' else bool(categories))
    if not ready:
        child=folder/'models'
        if child.is_dir() and _safe(child):
            folder=child;categories=_categories(folder,kind)
            ready=(len(categories)==2 if kind=='ollama' else bool(categories))
    if not ready:
        raise ValueError('No recognized model subfolders were found. Choose the existing models folder or its app folder.')
    _nonmanaged(app,folder)
    return folder,categories


def _load(app):
    try:
        rows=json.loads((Path(app)/'external-model-sources.json').read_text(encoding='utf8'))
        return [r for r in rows if isinstance(r,dict) and re.fullmatch('[a-f0-9]{16}',str(r.get('id',''))) and r.get('kind') in KINDS and isinstance(r.get('path'),str)] if isinstance(rows,list) else []
    except (OSError,ValueError):return []


def _save(app,rows):
    path=Path(app)/'external-model-sources.json'
    tmp=path.with_name('.external-model-sources-'+uuid.uuid4().hex+'.tmp')
    try:
        with tmp.open('x',encoding='utf8') as f:json.dump(rows,f,indent=2)
        tmp.replace(path)
    finally:tmp.unlink(missing_ok=True)


def add(app, path, kind):
    path,categories=validate(app,path,kind)
    with _LOCK:
        rows=_load(app)
        for r in rows:
            if Path(r['path'])==path:
                if r['kind']!=kind:raise ValueError('This folder is already linked as a different type.')
                return r
        row={'id':uuid.uuid4().hex[:16],'kind':kind,'path':str(path)}
        rows.append(row);_save(app,rows)
    return row


def remove(app, ident):
    with _LOCK:
        rows=_load(app)
        result=[r for r in rows if r['id']!=ident]
        if len(result)!=len(rows):_save(app,result)


def rows(app):
    result=[]
    with _LOCK:records=_load(app)
    for row in records:
        try:
            folder,categories=validate(app,row['path'],row['kind'])
            # Never follow a folder that was redirected after opt-in.
            if folder!=Path(row['path']):raise ValueError('The source folder is redirected.')
            result.append({**row,'available':True,'categories':categories})
        except (ValueError,OSError,RuntimeError):
            result.append({**row,'available':False,'categories':[]})
    return result


def weight_scopes(app):
    from connected_model_inventory import external_scopes
    return external_scopes(app)


def weight_roots(app):
    # Retain the recursive category-only API; callers needing top-level
    # checkpoint files must use weight_scopes, where traversal is explicit.
    return [folder for row,folder,category in weight_scopes(app) if category!='@root']


def is_external_file(app,path):
    from connected_model_inventory import safe,MAX_DEPTH,WEIGHTS
    path=Path(path)
    try:
        if not path.is_file():return False
        for row,folder,category in weight_scopes(app):
            root=Path(row['path'])
            if category=='@root':
                # Do not turn approval of the model root into a recursive
                # search of arbitrary subdirectories or metadata files.
                if path.parent==folder and path.suffix.lower() in WEIGHTS and safe(path,root):return True
                continue
            if not path.is_relative_to(folder):continue
            parts=path.relative_to(folder).parts
            if not parts or len(parts)-1>MAX_DEPTH or any(p.startswith('.') for p in parts[:-1]):continue
            # Preserve existing exact BLIP decoder metadata beneath a known
            # category, but newly reviewed extra categories admit weights only.
            if path.suffix.lower() not in WEIGHTS and category not in row['categories']:continue
            if safe(path,root):return True
    except (OSError,RuntimeError,ValueError):return False
    return False


def scan_catalog(app):
    """Only report reviewed, hash-matching bundled weights; not inference readiness."""
    from shared_weights import candidates, WEIGHTS
    from model_downloads import verified
    files=[];groups=[]
    for filename,field in [('comfy-catalog.json','template_files'),('pixel-models.json','files')]:
        try:entries=json.loads((Path(app)/'assets'/filename).read_text(encoding='utf-8-sig'))
        except (OSError,ValueError):continue
        for entry in entries:
            if entry.get('gated') or entry.get('gated_repo'):continue
            group=[]
            for f in entry.get(field,[]):
                name=f.get('destination_name','');size=f.get('size')
                if not isinstance(size,int) or size<=0 or not re.fullmatch('[0-9a-f]{64}',str(f.get('sha256',''))) or Path(name).suffix.lower() not in WEIGHTS:continue
                group.append({**f,'destination':name})
            if group:groups.append((entry.get('name',entry.get('id','Model')),group));files.extend(group)
    index=candidates(app,files,external_only=True)
    found={}
    for f in files:
        key=f['sha256'],Path(f['destination']).suffix.lower()
        if key in found:continue
        found[key]=False
        for candidate in index.get(f['size'],[]):
            try:
                if candidate.suffix.lower()==key[1] and is_external_file(app,candidate) and verified(candidate,f):
                    found[key]=True;break
            except OSError:continue
    matched=[]
    for name,group in groups:
        count=sum(found[(f['sha256'],Path(f['destination']).suffix.lower())] for f in group)
        if count:
            matched.append({'name':name,'matching':count,'reviewed':len(group),'bytes':sum(f['size'] for f in group if found[(f['sha256'],Path(f['destination']).suffix.lower())])})
    return {'matches':matched,'exact_files':sum(found.values())}


def _manifest_parts(tag):
    # Match Ollama's ordinary registry/library names and HF host/repo names.
    # This only discovers candidates; the server still checks its own manifest.
    if not isinstance(tag,str) or len(tag)>300:return None
    name, sep, variant=tag.rpartition(':')
    if not sep:name,variant=tag,'latest'
    segments=name.split('/')
    if len(segments)==1:segments=['registry.ollama.ai','library',*segments]
    elif len(segments)==2:segments=['registry.ollama.ai',*segments]
    elif len(segments)!=3 or segments[0] not in {'registry.ollama.ai','hf.co'}:return None
    parts=[*segments,variant]
    if any(not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}',p) or p.endswith('.') for p in parts):return None
    return parts


def seed_ollama(app,store,tag,event,report,*,limit,verified_layers):
    """Stage verified blobs only, never copy a manifest or import an unknown tag.

    Copies rather than hardlinks protect the external files from runtime writes.
    A verified blob can safely remain after cancellation; no partial is kept.
    """
    from job_control import Cancelled
    import shutil
    parts=_manifest_parts(tag)
    if not parts or not isinstance(limit,int) or limit<=0:return 0
    # These digests come from the already-required official registry check,
    # not from untrusted manifests found on disk.
    if not isinstance(verified_layers,list) or not 1<=len(verified_layers)<=128:return 0
    digests={}
    for f in verified_layers:
        if not isinstance(f,dict):return 0
        digest=f.get('digest');size=f.get('size')
        if not isinstance(size,int) or isinstance(size,bool) or size<=0 or not re.fullmatch(r'sha256:[0-9a-f]{64}',str(digest)):return 0
        if digest in digests and digests[digest]!=size:return 0
        digests[digest]=size
    if sum(digests.values())>limit+256*1024**2:return 0
    sources=[row for row in rows(app) if row['kind']=='ollama' and row['available']]
    if not sources:return 0
    store=Path(store).absolute()
    if not store.is_dir() or not _safe(store):return 0
    blobs=store/'blobs'
    if blobs.exists() and not _safe(blobs):return 0
    blobs.mkdir(exist_ok=True)
    if not _safe(blobs):return 0
    seeded=0
    for row in sources:
        source=Path(row['path'])
        for digest,size in digests.items():
            if event.is_set():raise Cancelled()
            name=digest.replace(':','-');target=blobs/name;src=source/'blobs'/name
            temporary=blobs/('.studio-source-'+uuid.uuid4().hex+'.tmp')
            try:
                if not _safe(src) or src.stat().st_size!=size or os.path.lexists(target) or os.path.lexists(blobs/(name+'-partial')):continue
                if shutil.disk_usage(blobs).free<size+64*1024**2:continue
                report({'status':'Verifying and copying matching local Ollama weights (no download)'})
                h=hashlib.sha256();count=0
                with src.open('rb') as inp, temporary.open('xb') as out:
                    for block in iter(lambda:inp.read(8*1024**2),b''):
                        if event.is_set():raise Cancelled()
                        count+=len(block)
                        if count>size:break
                        h.update(block);out.write(block)
                if count!=size or h.hexdigest()!=digest[7:] or not _safe(src) or not _safe(blobs) or not any(r['id']==row['id'] and r['available'] for r in rows(app)):continue
                if event.is_set():raise Cancelled()
                # Publishing the temporary *app-owned copy* is atomic/no-clobber.
                os.link(temporary,target)
                seeded+=size
            except OSError:continue
            finally:temporary.unlink(missing_ok=True)
    if seeded:report({'status':f'Reused {seeded/1e9:.2f} GB from local Ollama weights; checking the official tag and remaining layers.'})
    return seeded

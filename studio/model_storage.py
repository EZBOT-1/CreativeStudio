"""Keep the app's managed weights together without changing backend paths."""
import json
import os
from pathlib import Path
import shutil
import socket
import stat
import uuid
from functools import lru_cache

FOLDERS={
    'CatalogModels':'Catalog',
    'Runtimes/direct3d/shared-checkpoints':'Direct3D-V3',
    'Runtimes/wangp/shared-checkpoints':'WanGP',
    'Runtimes/wangp/shared-cache':'WanGP cache',
    'ModelLibrary':'Open Models',
    'ComfyUI_windows_portable/ComfyUI/models':'ComfyUI',
    'Ollama/models':'Ollama',
    'Qwen3TTS/model':'Qwen3 TTS',
    'BreezeTTS2/model':'Breeze TTS',
    'ACE-Step-1.5-main/checkpoints':'ACE-Step',
    'UniRig/checkpoints':'UniRig',
    'TripoSR-model':'TripoSR',
    'AssistantModel':'Assistant',
    'ModelCache':'Model cache',
    'ACE-Step-1.5-main/models-cache':'ACE-Step cache',
    'PixelBackends/torch':'PixelArtistry cache',
}


# Managed runtimes take physical paths. Leave independently populated
# legacy trees in place until the user explicitly moves them.
DIRECT_FOLDERS=tuple(FOLDERS)

# Existing installations retain these exact original FOLDERS. Fresh libraries
# persist the layout version before downloading so later upgrades never relocate
# existing files implicitly. ComfyUI and shared caches span multiple categories.
CATEGORY_FOLDERS=('3D AI','Image AI','Video AI','Voice AI','Music AI','Chat AI',
                  'Rigging AI','World AI','Training AI','Shared AI')
V2_FOLDERS={
    'CatalogModels':'Shared AI/Catalog',
    'Runtimes/direct3d/shared-checkpoints':'3D AI/Direct3D-V3',
    'Runtimes/wangp/shared-checkpoints':'3D AI/WanGP',
    'Runtimes/wangp/shared-cache':'Shared AI/WanGP cache',
    'ModelLibrary':'Shared AI/Open Models',
    'ComfyUI_windows_portable/ComfyUI/models':'Shared AI/ComfyUI',
    'Ollama/models':'Chat AI/Ollama',
    'Qwen3TTS/model':'Voice AI/Qwen3 TTS',
    'BreezeTTS2/model':'Voice AI/Breeze TTS',
    'ACE-Step-1.5-main/checkpoints':'Music AI/ACE-Step',
    'UniRig/checkpoints':'Rigging AI/UniRig',
    'TripoSR-model':'3D AI/TripoSR',
    'AssistantModel':'Chat AI/Assistant',
    'ModelCache':'Shared AI/Model cache',
    'ACE-Step-1.5-main/models-cache':'Shared AI/ACE-Step cache',
    'PixelBackends/torch':'Shared AI/PixelArtistry cache',
}
CATEGORY_ALIASES={
    '3d':'3D AI','3d models':'3D AI','3d ai':'3D AI','images':'Image AI','image':'Image AI','image ai':'Image AI',
    'video':'Video AI','video ai':'Video AI','tts':'Voice AI','voice':'Voice AI','voice ai':'Voice AI',
    'transcription':'Voice AI','music':'Music AI','music ai':'Music AI','llms':'Chat AI','llm':'Chat AI',
    'chat':'Chat AI','chat ai':'Chat AI','rigging':'Rigging AI','rigging ai':'Rigging AI',
    'world':'World AI','worlds':'World AI','world models':'World AI','world ai':'World AI','training':'Training AI','training models':'Training AI','training ai':'Training AI',
}


def folder_mapping(values):
    return V2_FOLDERS if values.get('layout_version')==2 else FOLDERS


def category_folder(category):
    return CATEGORY_ALIASES.get(str(category or '').strip().casefold(),'Shared AI')


def _fresh_layout(root, folder, values, app):
    # A previous state, even one without an active folder, is an existing
    # installation. File evidence also protects old libraries with lost state.
    if values or (app/'model-storage.json').exists():return False
    if folder.exists() and (not folder.is_dir() or any(p.name not in CATEGORY_FOLDERS or not p.is_dir() or is_link(p) for p in folder.iterdir())):return False
    for relative in FOLDERS:
        legacy=root/relative
        if is_link(legacy) or legacy.exists() and (not legacy.is_dir() or any(legacy.iterdir())):
            return False
    return True


def _safe_destination(folder,target):
    if target.resolve()!=target.absolute() or not target.resolve().is_relative_to(folder.resolve()):
        return False
    return not any(is_link(p) for p in (target,*target.parents) if p.is_relative_to(folder))


def library_subfolder(app,relative):
    # For integrations that intentionally expose weights in the user's library
    # even when an independently populated legacy backend is also present.
    app=Path(app);values=state(app)
    folder=Path(values.get('active') or app.parent/'Models')
    target=folder/folder_mapping(values)[relative]
    if values.get('layout_version')==2 and not _safe_destination(folder,target):raise ValueError('Unsafe redirected model path.')
    return target


@lru_cache(maxsize=16)
def _catalog_categories(manifests):
    result={}
    for filename,_ in manifests:
        try:
            for row in json.loads(Path(filename).read_text(encoding='utf-8-sig')):
                if isinstance(row,dict) and isinstance(row.get('id'),str):
                    result[row['id']]=row.get('category')
        except (OSError,ValueError,TypeError):continue
    return result




def dedicated_model_folder(app,category,name):
    app=Path(app);saved=state(app)
    if name not in {'CodeAnyShape4B','BLIP3D'}:
        raise ValueError('Unsupported dedicated model folder.')
    if saved.get('layout_version')==2 and saved.get('active'):
        folder=Path(saved['active']);target=folder/category_folder(category)/name
        if not _safe_destination(folder,target):raise ValueError('Unsafe redirected model path.')
        return target
    return app.parent/'Models'/name


def discovery_model_folder(app,category):
    app=Path(app);saved=state(app)
    base=managed_folder(app,'ModelLibrary')
    if saved.get('layout_version')==2 and 'ModelLibrary' in saved.get('direct_folders',FOLDERS):
        folder=Path(saved['active']);target=folder/category_folder(category)/'Open Models'
        if not _safe_destination(folder,target):raise ValueError('Unsafe redirected model path.')
        return target
    return base/category


def _catalog_category(app, ident):
    manifests=[]
    for name in ('catalog.json','comfy-catalog.json'):
        path=app/'assets'/name
        try:manifests.append((str(path),path.stat().st_mtime_ns))
        except OSError:continue
    return _catalog_categories(tuple(manifests)).get(ident)


def catalog_model_root(app,ident,category=None):
    app=Path(app)
    # Identifiers are path components, not user-supplied filesystem paths.
    if not isinstance(ident,str) or not ident or Path(ident).name!=ident or ident in {'.','..'} or any(c in ident for c in ('/',chr(92),':')):
        raise ValueError('Invalid model identifier.')
    return physical_model_path(app,app.parent/'CatalogModels'/ident,category=category)


def initialize_library(app, values):
    root=app.parent.resolve()
    folder=Path(values.get('active') or root/'Models')
    if not folder.is_absolute() or folder.parent==folder or is_link(folder):
        raise ValueError('Choose a dedicated, accessible Models folder.')
    if root.is_relative_to(folder.resolve()):
        raise ValueError('Models cannot contain the installation folder.')
    if _fresh_layout(root,folder,values,app):values={**values,'layout_version':2}
    folder.mkdir(exist_ok=True)
    if values.get('layout_version')==2:
        for category in CATEGORY_FOLDERS:
            target=folder/category
            if not _safe_destination(folder,target):raise ValueError('A model category folder has an unsafe redirected path.')
            target.mkdir(exist_ok=True)
    selected=set(values.get('direct_folders',DIRECT_FOLDERS) if values.get('active') else ())
    for relative,name in folder_mapping(values).items():
        legacy=root/relative
        target=folder/name
        try:
            if values.get('layout_version')==2:
                if not _safe_destination(folder,target):raise ValueError('An organized model folder has an unsafe redirected path.')
            elif is_link(target) or not target.resolve().is_relative_to(folder.resolve()):
                selected.discard(relative)
                continue
            if relative not in selected:
                if is_link(legacy):
                    if not target.is_dir() or not legacy.samefile(target):continue
                elif legacy.exists() and (not legacy.is_dir() or any(legacy.iterdir())):
                    continue
            target.mkdir(parents=True,exist_ok=True)
            selected.add(relative)
        except OSError:
            # A blocked legacy junction must not disable other studios.
            continue
    result={**values,'active':str(folder),'direct_folders':sorted(selected),'error':''}
    if values!=result:save(app,result)


def state(app):
    try:
        saved = json.loads((app/'model-storage.json').read_text(encoding='utf-8'))
        return saved if isinstance(saved, dict) else {}
    except (OSError,ValueError):
        return {}


def save(app,values):
    temporary=app/'model-storage.tmp'
    temporary.write_text(json.dumps(values,indent=2),encoding='utf-8')
    temporary.replace(app/'model-storage.json')


def choose(app,folder):
    root=app.parent.resolve()
    folder=Path(folder).resolve()
    if not folder.is_dir() or root==folder or root.is_relative_to(folder):
        raise ValueError('Choose a dedicated folder for models.')
    for path in FOLDERS:
        source=(root/path).resolve()
        if folder.is_relative_to(source) or source.is_relative_to(folder):
            raise ValueError('Choose a folder outside existing model folders.')
    values=state(app)
    if folder==Path(values.get('active','')):return 'This Models folder is already in use.'
    if values.get('active') and (folder.is_relative_to(Path(values['active']).resolve()) or Path(values['active']).resolve().is_relative_to(folder)):
        raise ValueError('Choose a folder outside existing model storage.')
    if any(folder.iterdir()):raise ValueError('Choose an empty folder so existing data cannot be overwritten.')
    save(app,{**values,'pending':str(folder),'error':''})
    return 'Models folder selected. Close Creative Studio and its local engines, then reopen it to move model storage.'

def is_link(path):
    try:return path.is_symlink() or bool(getattr(path.lstat(),'st_file_attributes',0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    except FileNotFoundError:return False

def managed_folder(app, relative):
    """Return the physical path for a model folder managed by Creative Studio."""
    app = Path(app)
    saved = state(app)
    active = saved.get('active')
    if isinstance(active, str) and Path(active).is_absolute() and relative in saved.get('direct_folders', FOLDERS):
        return library_subfolder(app,relative)
    return app.parent / relative


def physical_model_path(app, path, *, category=None):
    """Map a managed backend compatibility path without opening the link."""
    app, path = Path(app), Path(path)
    saved = state(app)
    active = saved.get('active')
    if isinstance(active, str) and Path(active).is_absolute():
        if saved.get('layout_version')==2:
            # Explicit library relocation copies, rather than deleting, prior
            # files. Manifests stored with their old absolute library path can
            # be resolved to the new active library without deleting originals.
            folder=Path(active)
            if path.is_relative_to(folder) and not _safe_destination(folder,path):raise ValueError('Unsafe redirected model path.')
            for old in saved.get('previous_active',[]):
                if isinstance(old,str) and Path(old).is_absolute() and path.is_relative_to(Path(old)):
                    tail=path.relative_to(Path(old))
                    if tail.parts and tail.parts[0] in CATEGORY_FOLDERS:
                        target=folder/tail
                        if not _safe_destination(folder,target):raise ValueError('Unsafe redirected model path.')
                        return target
        for relative in saved.get('direct_folders', FOLDERS):
            if relative not in FOLDERS:
                continue
            name = folder_mapping(saved)[relative]
            link = app.parent / relative
            if path.is_relative_to(link):
                tail=path.relative_to(link)
                if saved.get('layout_version')==2 and relative=='CatalogModels' and tail.parts:
                    wanted=category_folder(category or _catalog_category(app,tail.parts[0]))
                    # Keep a previously installed model at its existing location
                    # even if a future catalog release changes its category.
                    folder=Path(active);identifier=tail.parts[0]
                    for candidate in (wanted,*(c for c in CATEGORY_FOLDERS if c!=wanted)):
                        installed=folder/candidate/'Catalog'/identifier
                        if installed.is_dir() and _safe_destination(folder,installed):
                            wanted=candidate;break
                    name=wanted+'/Catalog'
                result=Path(active)/name/tail
                if saved.get('layout_version')==2 and not _safe_destination(Path(active),result):
                    raise ValueError('Unsafe redirected model path.')
                return result
    return path


def assistant_weights(root, app=None):
    root = Path(root)
    saved = state(Path(app) if app else Path(__file__).parent)
    active = saved.get('active') if 'AssistantModel' in saved.get('direct_folders',FOLDERS) else None
    name = 'Qwen3-4B-Q4_K_M.gguf'
    # Use the actual model directory. Windows can deny traversal of the
    # compatibility junction even when the destination itself is readable.
    path = (Path(active)/folder_mapping(saved)['AssistantModel'] if isinstance(active,str) and Path(active).is_absolute()
            else root/'AssistantModel')/name
    legacy = root/name
    try:
        if path.is_file():
            return path
    except OSError:
        pass
    try:
        if legacy.is_file():
            return legacy
    except OSError:
        pass
    return path

def managed_roots(app):
    saved=state(app);folder=saved.get('active')
    roots=[app.parent.resolve()]
    if folder:
        roots.extend(Path(folder).resolve()/name for name in folder_mapping(saved).values())
        if saved.get('layout_version')==2:
            roots.extend(Path(folder).resolve()/category/name for category in CATEGORY_FOLDERS for name in ('Catalog','Open Models'))
    return roots


def apply_pending(app):
    values=state(app)
    root=app.parent.resolve()
    if not values.get('pending'):
        try:
            initialize_library(app,values)
        except (OSError,ValueError) as error:
            save(app,{**values,'error':str(error)})
        return
    import _winapi

    changes=[]
    try:
        folder=Path(values['pending']).resolve()
        if not folder.is_dir():raise ValueError('The selected Models folder is unavailable.')
        for port in (7864,7865,8188,8190,11435):
            try:connection=socket.create_connection(('127.0.0.1',port),timeout=.2)
            except OSError:continue
            connection.close()
            raise ValueError('A local engine is still running. Close it before restarting Creative Studio.')
        if values.get('layout_version')==2:
            source=Path(values['active']).resolve()
            if folder.is_relative_to(source) or source.is_relative_to(folder) or any(folder.iterdir()):
                raise ValueError('Choose an empty folder outside existing model storage.')
            for category in CATEGORY_FOLDERS:
                origin=source/category
                destination=folder/category
                if not _safe_destination(source,origin) or not _safe_destination(folder,destination):
                    raise ValueError('A model category folder has an unsafe redirected path.')
                if origin.is_dir():
                    # Do not follow any nested reparse point into another volume.
                    for current,dirs,files in os.walk(origin,followlinks=False):
                        if any(is_link(Path(current)/name) for name in (*dirs,*files)):
                            raise ValueError('A model category contains redirected data; its original location was preserved.')
            for category in CATEGORY_FOLDERS:
                origin=source/category;destination=folder/category
                if origin.is_dir():shutil.copytree(origin,destination)
                else:destination.mkdir()
            save(app,{**values,'active':str(folder),'pending':None,'error':'','previous_active':list(dict.fromkeys([*values.get('previous_active',[]),str(source)]))})
            return
        direct = tuple(values.get('direct_folders', ()))
        for relative,name in FOLDERS.items():
            if relative in direct:
                source=managed_folder(app,relative)
                destination=folder/name
                if destination.exists():
                    raise ValueError(f'The selected folder already contains {name}. Choose an empty folder.')
                if source.is_dir():
                    shutil.copytree(source,destination)
                else:
                    destination.mkdir()
                continue
            source=root/relative
            destination=folder/name
            if not source.parent.resolve().is_relative_to(root) or not destination.resolve().is_relative_to(folder):
                raise ValueError(f'Unsafe storage path for {name}.')
            if source.is_dir() and source.resolve()==destination.resolve():continue
            if destination.exists():
                raise ValueError(f'The selected folder already contains {name}. Choose an empty folder.')
            source.parent.mkdir(parents=True,exist_ok=True)
            backup=source.with_name(source.name+'.studio-backup-'+uuid.uuid4().hex[:8])
            if source.exists():
                if not source.is_dir():raise ValueError(f'{relative} is not a model folder.')
                if not is_link(source) and source.resolve().drive==destination.drive:
                    source.rename(destination)
                    changes.append((source,destination,None))
                else:
                    shutil.copytree(source,destination,symlinks=True)
                    source.rename(backup)
                    changes.append((source,destination,backup))
            else:
                destination.mkdir()
                changes.append((source,None,None))
            _winapi.CreateJunction(str(destination),str(source))
            if source.resolve()!=destination.resolve():raise RuntimeError('Could not verify the model folder link.')
        old_assistant=root/'Qwen3-4B-Q4_K_M.gguf'
        new_assistant=folder/'Assistant'/old_assistant.name
        if old_assistant.is_file() and not new_assistant.exists():shutil.copy2(old_assistant,new_assistant)
        save(app,{'active':str(folder),'error':''})
    except (OSError,ValueError,RuntimeError) as error:
        for source,destination,backup in reversed(changes):
            try:
                if is_link(source):source.rmdir()
                if backup:backup.rename(source)
                elif destination:destination.rename(source)
            except OSError:pass
        save(app,{**values,'pending':None,'error':str(error)})


def comfy_model_paths(app, base, *, pixel=False):
    """Give both engines the same physical models root, including custom nodes."""
    app=Path(app)
    # A portable launcher may keep UI assets outside its runtime. Resolve
    # storage against the runtime, never an unrelated source checkout.
    runtime=Path(base).parent.parent
    if app.parent!=runtime and not state(app).get('active'):
        app=runtime/'CreativeStudio'
    models=managed_folder(app,'ComfyUI_windows_portable/ComfyUI/models')
    legacy=Path(base)/'models'
    if models==legacy:return [],''
    models.mkdir(parents=True,exist_ok=True)
    args=[]
    cli=Path(base)/'comfy/cli_args.py'
    if cli.is_file() and '--models-directory' in cli.read_text(encoding='utf-8',errors='ignore'):
        args=['--models-directory',str(models)]
    # VecShape on the main server reads models_dir directly. The publisher
    # installs this tree under the portable root, even on managed storage.
    if args and not pixel:
        try:
            if (legacy/'VecShape_int8/dit/model.safetensors').is_file() and not legacy.samefile(models):
                args=[]
        except OSError:
            pass
    extra=legacy if args else models
    if args:
        try:
            if not legacy.is_dir() or legacy.samefile(models):return args,''
        except OSError:
            return args,''
    paths='creative_studio_models:\n  base_path: '+json.dumps(str(extra))+'\n'
    for category in ('checkpoints','diffusion_models','vae','clip','clip_vision','text_encoders',
                     'loras','embeddings','controlnet','upscale_models','background_removal',
                     'geometry_estimation','ultratex','Trellis2','unet','model_patches'):
        paths+=f'  {category}: {category}\n'
    return args,paths

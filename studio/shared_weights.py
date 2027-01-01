"""Resolve exact local copies of checkpoint files for reviewed installations."""
from pathlib import Path
import os
import json
import threading
import shutil
import uuid
from collections import defaultdict
from model_storage import managed_folder, state, is_link, library_subfolder
from job_control import Cancelled

WEIGHTS={'.safetensors','.gguf','.onnx','.pth','.ckpt','.bin','.pt'}
ROOTS=('ComfyUI_windows_portable/ComfyUI/models','CatalogModels','ModelLibrary',
       'ModelCache','PixelBackends/torch','AssistantModel','Qwen3TTS/model',
       'BreezeTTS2/model','UniRig/checkpoints','ACE-Step-1.5-main/checkpoints')


def candidates(app,files,*,external_only=False):
    """Filter once by byte count. Only SHA-256 can authorize reuse."""
    app=Path(app)
    sizes={f['size'] for f in files if f.get('sha256') and Path(f['destination']).suffix.lower() in WEIGHTS
           and (external_only or not Path(f['destination']).is_file())}
    if not sizes:return {}
    matches=defaultdict(list)
    visited=set()
    if external_only:
        # The same scopes/depth/file budget as automatic inventory. The root
        # pass is non-recursive; unknown subdirectories are not granted reuse.
        from connected_model_inventory import top_level_weights,bounded_files,MAX_FILES
        from external_model_sources import weight_scopes
        budget=MAX_FILES
        for row,root,category in weight_scopes(app):
            if budget<=0:break
            try:
                files=top_level_weights(root,budget,lambda:None) if category=='@root' else bounded_files(root,budget,lambda:None)
                for path in files:
                    budget-=1
                    key=str(path).casefold()
                    if key in visited:continue
                    visited.add(key)
                    try:
                        size=path.stat().st_size
                        if size in sizes:matches[size].append(path)
                    except OSError:continue
            except OSError:continue
        return matches
    roots=[managed_folder(app,name) for name in ROOTS]
    active=state(app).get('active')
    if active and Path(active).is_absolute():
        # Include user-organized subfolders of the selected library as well.
        roots.insert(0,Path(active))
    roots.extend([app.parent/name for name in ROOTS])
    roots.extend([app.parent/'ComfyUI_windows_portable/ComfyUI/custom_nodes/ComfyUI-Direct3D-V3/models',
                  app.parent/'Hi3DBackend/models'])
    for root in roots:
        try:
            root=root.resolve(strict=True)
        except (OSError,RuntimeError):
            continue
        if root in visited or root.parent==root:continue
        visited.add(root)
        for directory,dirs,entries in os.walk(root,followlinks=False):
            base=Path(directory)
            visited.add(base)
            dirs[:]=[d for d in dirs if d not in {'.git','.cache','temp'} and not (base/d).is_symlink()
                     and not is_link(base/d)]
            for name in entries:
                path=base/name
                if path.suffix.lower() not in WEIGHTS:continue
                try:
                    size=path.stat().st_size
                    if size in sizes and not path.is_symlink() and not is_link(path) and path.resolve().is_relative_to(root):
                        matches[size].append(path)
                except OSError:
                    continue
    return matches


def reuse(path,file,index,event,*,app=None,external=()):
    if path.exists() or path.is_symlink() or not file.get('sha256') or path.suffix.lower() not in WEIGHTS:return False
    from shared_weight_integrity import reuse_exact
    for candidate in index.get(file['size'],()):
        if event.is_set():raise Cancelled()
        if candidate==path or candidate.suffix.lower()!=path.suffix.lower():continue
        source_is_external=candidate in external
        check=None
        if source_is_external:
            from external_model_sources import is_external_file
            if not app or not is_external_file(app,candidate):
                raise PermissionError('Connected model library is no longer approved.')
            check=lambda p=candidate:is_external_file(app,p)
        try:
            if reuse_exact(candidate,path,file,event,check):return True
        except PermissionError:
            # A disconnected library during transfer is not permission to download.
            if source_is_external:raise
        except (OSError,ValueError):
            continue
    return False


_scan_lock=threading.Lock()
_pending=set()
_running=False
revision=0


def link_wangp_library(app):
    """Expose the pinned managed runtime's existing weights in the library.
    No external installations, configuration files or existing destinations.
    """
    from supratex_windows import REVISION
    active=state(app).get('active')
    if not active or not Path(active).is_absolute():return 0
    origin=app.parent/'Runtimes/wangp'/('WanGP-'+REVISION)/'ckpts'
    return _expose_weights(origin,library_subfolder(app,'Runtimes/wangp/shared-checkpoints'))


def _expose_weights(origin,target):
    if not origin.is_dir() or origin.resolve()!=origin or target.resolve()!=target or origin.drive.lower()!=target.drive.lower():
        return 0
    count=0
    for directory,dirs,files in os.walk(origin,followlinks=False):
        base=Path(directory)
        dirs[:]=[d for d in dirs if not d.startswith('.') and not is_link(base/d)]
        for name in files:
            source=base/name
            if source.suffix.lower()!='.safetensors' or is_link(source):continue
            dest=target/source.relative_to(origin)
            try:
                if dest.exists() or dest.resolve()!=dest or source.stat().st_size<9:continue
                dest.parent.mkdir(parents=True,exist_ok=True)
                if dest.parent.resolve()==dest.parent:
                    dest.hardlink_to(source)
                    count+=1
            except OSError:continue
    return count


def connect_local(app):
    """Connect locally complete workflow bundles. Never fetch, copy, or overwrite."""
    app=Path(app)
    links=link_wangp_library(app)
    active=state(app).get('active')
    if active and Path(active).is_absolute():
        portable=app.parent/'ComfyUI_windows_portable/ComfyUI'
        # Publisher-managed nodes open these exact locations. Surface their
        # weights in the shared library without rewriting third-party code.
        links+=_expose_weights(portable/'custom_nodes/ComfyUI-Direct3D-V3/models/Direct3D-V3',
                               library_subfolder(app,'Runtimes/direct3d/shared-checkpoints'))
        links+=_expose_weights(portable/'models/VecShape_int8',library_subfolder(app,'ComfyUI_windows_portable/ComfyUI/models')/'VecShape_int8')
    root=managed_folder(app,'ComfyUI_windows_portable/ComfyUI/models')
    if not root.is_dir():return links
    root=root.resolve(strict=True)
    if root==root.parent:return 0
    ignored=set()
    catalog=app/'catalog-state.json'
    if catalog.exists():
        ignored=set(json.loads(catalog.read_text(encoding='utf8')).get('disconnected',{}))
    bundles=[]
    for filename,field in [('pixel-models.json','files'),('comfy-catalog.json','template_files')]:
        path=app/'assets'/filename
        if not path.is_file():continue
        for entry in json.loads(path.read_text(encoding='utf-8-sig')):
            identifier=('pixel-' if field=='files' else '')+entry.get('id','')
            if identifier in ignored or entry.get('gated') or entry.get('gated_repo'):continue
            missing=[]
            for item in entry.get(field,[]):
                destination=root/item['directory']/item['destination_name']
                if not destination.resolve().is_relative_to(root):break
                if destination.is_file():
                    if destination.stat().st_size!=item['size']:break
                    continue
                if not item.get('sha256') or destination.suffix.lower() not in WEIGHTS:break
                if destination.with_suffix(destination.suffix+'.catalog-download').exists():break
                missing.append(dict(item,destination=str(destination)))
            else:
                if missing:bundles.append(missing)
    if not bundles:return links
    index=candidates(app,[f for group in bundles for f in group])
    from shared_weight_integrity import verify_stamp,publish_scanned_managed
    verified_sources={}
    for bundle in bundles:
        if any(item['size'] not in index for item in bundle):continue
        planned=[]
        for item in bundle:
            dest=Path(item['destination'])
            if dest.exists():continue
            key=(item['sha256'],dest.suffix.lower())
            if key not in verified_sources:
                verified_sources[key]=None
                for source in index[item['size']]:
                    try:
                        if source.suffix.lower()==key[1] and source.drive.lower()==dest.drive.lower():
                            stamp=verify_stamp(source,item)
                            if stamp is not None:
                                verified_sources[key]=(source,stamp)
                                break
                    except (OSError,ValueError):continue
            matched=verified_sources[key]
            if matched is None:break
            planned.append((item,dest,*matched))
        else:
            for item,dest,source,stamp in planned:
                try:
                    dest.parent.mkdir(parents=True,exist_ok=True)
                    if not dest.resolve().is_relative_to(root):continue
                    # Current source and staged inode must match the scanned exact identity.
                    if publish_scanned_managed(source,dest,stamp):links+=1
                except (OSError,ValueError):continue
    return links


def connect_background(app):
    """Coalesce simultaneous installs. A final pass sees files added during a scan."""
    global _running
    def scan():
        global _running, revision
        while True:
            with _scan_lock:
                if not _pending:
                    _running=False
                    return
                current=_pending.pop()
            try:
                linked=connect_local(current)
                if linked:
                    revision+=1
                    (current/'model-links.json').write_text(json.dumps({'connected':linked}),encoding='utf8')
            except (OSError,ValueError,KeyError,TypeError,RuntimeError) as error:
                try:(current/'model-links.json').write_text(json.dumps({'error':str(error)}),encoding='utf8')
                except OSError:pass
    with _scan_lock:
        _pending.add(Path(app))
        if _running:return
        _running=True
    threading.Thread(target=scan,name='Connect shared checkpoints',daemon=True).start()

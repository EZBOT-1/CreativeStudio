"""Bounded application bridge for procedural world jobs and validated mesh preparation."""
import json
import re
import threading
import shutil
import time
from pathlib import Path
from uuid import uuid4

import world_studio
import world_pipeline
import world_procedural


def _folder(app, job_id):
    if not re.fullmatch(r'[a-f0-9]{32}',str(job_id)):
        raise ValueError('Choose a saved world job.')
    base=(Path(app)/'generated'/'worlds').resolve()
    target=(base/job_id).resolve()
    if target.parent!=base or not target.is_dir():
        raise ValueError('World job was not found.')
    return target


def _blender():
    from manual_rig import find_blender
    exe=find_blender()
    if not exe:
        raise ValueError('Install the Blender mesh runtime in Install / Repair.')
    return exe


def _queue(app,label,fn,description):
    base=(Path(app)/'generated'/'worlds').resolve()
    with world_studio._lock:
        if world_studio._active:
            raise ValueError('A World Studio job is already running.')
        out=base/uuid4().hex
        out.mkdir(parents=True)
        path=out/'job.json'
        row={'folder':str(out),'state':'Building scene','model':label,'description':description,
             'log':str(out/'generation.log'),'started_at':time.time()}
        world_studio._write(path,row)
        world_studio._active.add(str(out))
    def work():
        try:
            metadata=fn(out)
            outputs=[p.name for p in out.iterdir() if p.is_file() and p.suffix.lower() in {'.glb','.blend','.ply','.obj'}]
            if not outputs:raise RuntimeError('No world geometry was produced.')
            if label=='game-export' and (out/'export-manifest.json').is_file():
                outputs.append('export-manifest.json')
            with world_studio._lock:
                row.update(state='Complete',outputs=sorted(outputs),metadata=metadata,finished_at=time.time())
                world_studio._write(path,row)
        except Exception as error:
            with world_studio._lock:
                row.update(state='Failed; see generation.log',error=str(error)[:1000],finished_at=time.time())
                if not (out/'generation.log').exists():
                    (out/'generation.log').write_text(str(error),encoding='utf8')
                world_studio._write(path,row)
        finally:
            with world_studio._lock:
                world_studio._active.discard(str(out))
    threading.Thread(target=work,name='world-processing',daemon=True).start()
    return row.copy()


def procedural_capabilities(app):
    from manual_rig import find_blender
    return {'available':find_blender() is not None,'themes':list(world_procedural.THEMES),
            'qualities':list(world_procedural.QUALITY),'size_range':[16,160],
            'kind':'Procedural editable mesh workflow, not AI inference.'}


def start_procedural(app, theme='city', size=64, seed=42, quality='balanced'):
    blender=_blender()
    cfg=world_procedural.settings(theme,size,seed,quality)
    return _queue(app,'procedural',lambda out:world_procedural.generate(blender,out,**cfg),
                  f"{theme} / {size} m / seed {seed}")


def start_landscape_expansion(app,job_id,direction):
    from world_regions import _plain, _target, configuration, extend
    root=(Path(app).resolve()/'generated'/'worlds')
    if not re.fullmatch(r'[a-f0-9]{32}',str(job_id)):
        raise ValueError('Choose a saved landscape job.')
    if not root.resolve().is_relative_to(Path(app).resolve()):
        raise ValueError('Choose a landscape inside this CreativeStudio installation.')
    folder=root/job_id
    _plain(root,True)
    _plain(folder,True)
    record=folder/'job.json'
    if _plain(record).st_size>128_000:
        raise ValueError('Invalid landscape job metadata.')
    job=json.loads(record.read_text(encoding='utf8'))
    if (job.get('state')!='Complete' or job.get('model') not in {'procedural','landscape-expansion'}):
        raise ValueError('Choose a completed procedural Landscape job.')
    cfg=configuration(folder)
    region=_target(cfg['regions'],direction)
    blender=_blender()
    return _queue(app,'landscape-expansion',lambda out:extend(blender,folder,out,direction),
                  f"Landscape expansion {direction}: region {region[0]}, {region[1]}")


def start_mesh_processing(app, job_id, file, cleanup=False, decimate_ratio=1.0):
    blender=_blender();folder=_folder(app,job_id)
    if not isinstance(file,str) or not file or Path(file).is_absolute():
        raise ValueError('Select a local generated mesh.')
    source=(folder/file).resolve()
    if not source.is_relative_to(folder) or not source.is_file() or source.suffix.lower() not in world_pipeline.INPUT_FORMATS:
        raise ValueError('Select an editable mesh inside the saved world job.')
    ratio=float(decimate_ratio)
    if not .05<=ratio<=1:
        raise ValueError('Choose a mesh ratio from 0.05 to 1.')
    def work(out):
        return world_pipeline.process_mesh(blender,source,out/'optimized.glb',cleanup=cleanup is True,decimate_ratio=ratio)
    return _queue(app,'mesh-processing',work,source.name)


def start_game_prep(app, job_id, file, lod_ratio=.45):
    from world_game_prep import prepare, validate_static_glb
    import math
    from world_regions import _plain
    if not isinstance(job_id,str) or not re.fullmatch(r'[a-f0-9]{32}',job_id):
        raise ValueError('Choose a saved World Studio job.')
    if not isinstance(file,str) or not re.fullmatch(r'[^/\\:]{1,160}\.glb',file,re.IGNORECASE):
        raise ValueError('Choose a self-contained GLB listed on a completed world job.')
    if isinstance(lod_ratio,bool) or not isinstance(lod_ratio,(int,float)) or not math.isfinite(lod_ratio) or not .1<=lod_ratio<=.85:
        raise ValueError('Choose a LOD triangle fraction from 0.10 to 0.85.')
    root=Path(app).resolve()/'generated'/'worlds'
    if root.resolve()!=root:
        raise ValueError('Choose an original local World Studio output folder.')
    folder=root/job_id
    _plain(root,True);_plain(folder,True)
    record=folder/'job.json'
    if _plain(record).st_size>128_000:
        raise ValueError('Invalid World Studio metadata.')
    row=json.loads(record.read_text(encoding='utf8'))
    if row.get('state')!='Complete' or file not in row.get('outputs',[]):
        raise ValueError('Select a listed GLB from a completed World Studio job.')
    source=folder/file;_plain(source)
    validate_static_glb(source)
    blender=_blender()
    return _queue(app,'game-export',lambda out:prepare(blender,source,out,lod_ratio),source.name)


def choose_route(app, input_type, output_type, quality='balanced', hardware=None):
    from manual_rig import find_blender
    hardware=hardware or {}
    vram=max((float(g.get('vram_gb') or 0) for g in hardware.get('gpus',[])),default=0)
    disk=shutil.disk_usage(Path(app)).free/1024**3
    # Only the deterministic Blender workflow passed real local mesh export.
    # WSL connectors have contracts tested, not verified installed-model inference.
    models=[{'id':'procedural','installed':bool(find_blender()),'local':True,'verified':True,
             'inputs':['procedural'],'outputs':['editable-mesh'],
             'profiles':[{'quality':name,'vram_gib':0,'ram_gib':2,'disk_gib':1,'notes':'Conservative Blender host guard, not measured peak benchmark'}
                         for name in world_pipeline.QUALITY]},
            {'id':'worldgen','installed':False,'local':True,'verified':False,'inputs':['text'],'outputs':['editable-mesh'],'profiles':[]},
            {'id':'hunyuan','installed':False,'local':True,'verified':False,'inputs':['text'],'outputs':['editable-mesh'],'profiles':[]}]
    return world_pipeline.route(models,input_type=input_type,output_type=output_type,
                                vram_gib=vram,ram_gib=hardware.get('ram_gb'),disk_gib=disk,quality=quality)


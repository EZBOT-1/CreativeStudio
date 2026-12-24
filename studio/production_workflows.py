"""Compile inspectable recipes for installed, supported 3D backends."""
from contextlib import suppress, contextmanager, closing
from pathlib import Path
from statistics import median
from threading import Event, Thread
import hashlib
import json
import sqlite3
import time


MODE_NAMES = {'Fast': 'Speed', 'Balanced': 'Balanced', 'Quality': 'Quality'}
MODE_ORDER = {
    'Fast': ('trellis-gguf', 'pixal-gguf', 'hy3d20', 'trellis', 'pixal', 'hy3d21', 'direct3d-v3'),
    'Balanced': ('trellis-gguf', 'pixal-gguf', 'trellis', 'pixal', 'hy3d21', 'hy3d20', 'direct3d-v3'),
    'Quality': ('direct3d-v3', 'pixal-gguf', 'trellis-gguf', 'pixal', 'trellis', 'hy3d21', 'hy3d20'),
}
PROFILES = {'general', 'detail', 'printing'}
GGUF = {'trellis-gguf', 'pixal-gguf'}


def reference_info(path):
    if not path:
        return {}
    from PIL import Image

    with Image.open(path) as source:
        width,height=source.size
        alpha='A' in source.getbands() or 'transparency' in source.info
        source.thumbnail((256,256))
        coverage=None
        if alpha:
            mask=source.convert('RGBA').getchannel('A')
            histogram=mask.histogram()
            if histogram[255]!=sum(histogram):
                coverage=round(sum(histogram[128:])/sum(histogram),3)
    return {'width':width,'height':height,'foreground_fraction':coverage}


def plan_3d(models, hardware, preferences, source, settings, *, model='auto', direct=None, supra=False, ultra=False):
    mode={'Speed':'Fast'}.get(settings.get('preset'),settings.get('preset','Balanced'))
    profile=settings.get('production_profile','general')
    if mode not in MODE_NAMES or profile not in PROFILES:
        raise ValueError('Choose a valid production mode and output profile.')
    if hardware.get('scanning'):
        raise ValueError('Hardware detection is still running. Try again in a moment.')
    available={row['id']:row for row in models if not row.get('setup_required')}
    from gpu_distribution import selected_cards

    cards=selected_cards(hardware,preferences,minimum_compute=8,supports_split=False,tab='three')
    if not cards:
        raise ValueError('Auto 3D requires a compatible CUDA GPU. Select a native workflow manually.')
    card=next(iter(cards),{})
    vram=card.get('vram_gb') or 0
    ram=hardware.get('ram_gb') or 0
    offload=bool(preferences.get('ram_offload'))
    direct=direct or {}
    candidates=list(MODE_ORDER[mode])
    if profile=='detail' and mode!='Fast':
        candidates=['direct3d-v3',*(name for name in candidates if name!='direct3d-v3')]
    if model=='auto':
        if not ultra and not supra and not settings.get('use_ultratex') and not settings.get('use_supratex') and len(available)>1:
            candidates=[name for name in candidates if name!='direct3d-v3']+['direct3d-v3']
        if settings.get('use_hi3d'):
            candidates=[name for name in candidates if name!='direct3d-v3']
        model=next((name for name in candidates if name in available and (
             name!='direct3d-v3' or direct.get('coarse') and (vram>=15 or (vram>=11 and ram>=40 and offload))) and (
             name not in GGUF or vram>=8)),None)
    if model not in available or model not in MODE_ORDER[mode]:
        raise ValueError('Install a compatible single-image 3D model before using the adaptive workflow.')
    options=dict(settings)
    options.update(preset=mode,production_profile=profile)
    image=reference_info(source)
    notes=[]
    stages=['Read the reference']
    geometry=None
    if model in GGUF:
        large_reference=min(image.get('height',512),image.get('width',512))>=700
        if vram>=20 or (vram>=14 and offload and ram>=40):
            geometry='1024_cascade' if mode=='Quality' else '1024' if mode=='Balanced' and large_reference else '512'
        elif vram>=12 and mode!='Fast' and large_reference:
            geometry='1024'
        else:
            geometry='512'
        options['mesh_resolution']=geometry
        external=options.get('use_ultratex') or options.get('use_supratex')
        stages.append('Generate geometry' if external else 'Generate geometry and native materials')
        if model=='trellis-gguf' and not external:
            notes.append('Use native TRELLIS.2 materials from the color reference.')
        if external:
            notes.append('Skip the native material pass. Keep the mesh for separate texture revisions.')
        options['mesh_sampling_steps']=max(4,min(50,int(settings.get('mesh_sampling_steps') or {'Fast':6,'Balanced':16,'Quality':28}[mode])))
        if not external:
            steps=options['mesh_sampling_steps']
            options['native_texture_steps']=max(12,steps) if model=='trellis-gguf' else steps
        notes.append('Geometry resolution is independent of texture resolution and triangle count.')
    elif model=='direct3d-v3':
        if not direct.get('coarse'):
            raise ValueError('Install a Direct3D coarse mesh model to continue.')
        from direct3d_workflow import connected_coarse
        options['direct3d_coarse']=connected_coarse(direct['coarse'],options.get('direct3d_coarse'))
        options.setdefault('direct3d_clay',bool(direct.get('clay') and mode!='Fast'))
        if settings.get('use_supratex'):finish='supratex'
        elif settings.get('use_ultratex'):finish='ultratex'
        elif ultra and mode!='Fast':finish='ultratex'
        elif supra and mode!='Fast':finish='supratex'
        else:finish='none'
        options.setdefault('direct3d_texture',finish)
        options['direct3d_refine_steps']={'Fast':8,'Balanced':12,'Quality':16}[mode]
        options['direct3d_max_tokens']=150000 if vram>=20 else 100000 if vram>=14 else 75000
        if options['direct3d_coarse'] not in direct['coarse'] or options['direct3d_texture'] not in {'ultratex','supratex','none'}:
            raise ValueError('Choose an installed coarse model and supported texture engine.')
        base='Generate the coarse mesh with '+options['direct3d_coarse']
        early=options['direct3d_coarse'] in GGUF or options['direct3d_coarse'].startswith('studio/')
        if early:stages.append(base)
        if options['direct3d_clay']:stages.append('Generate the clay reference')
        if not early:stages.append(base)
        stages.append('Refine the master mesh')
        if options['direct3d_texture']!='none':
            stages.append('Apply '+{'ultratex':'UltraTex','supratex':'SUPRA-Tex'}[options['direct3d_texture']])
        else:
            notes.append('This recipe exports geometry. Choose a compatible texture engine for color.')
    else:
        stages.append('Generate the model with its native workflow')
    if model!='direct3d-v3':
        if options.get('use_hi3d'):stages.append('Refine with Hi3D')
        if options.get('use_ultratex'):stages.append('Apply UltraTex from original color')
        if options.get('use_supratex'):stages.append('Apply SUPRA-Tex from original color')
    if profile=='printing' or options.get('optimize_for_3d_printing'):
        profile='printing'
        options.update(optimize_for_3d_printing=True,print_target_triangles=options.get('print_target_triangles',200000))
        slot=next((i for i,label in enumerate(stages) if model!='direct3d-v3' and label.startswith(('Apply ','Refine with'))),len(stages))
        stages.insert(slot,'Prepare a separate print-oriented mesh')
        notes.append('Validate the result in a slicer before printing.')
    stages.append('Export the result')
    if vram:
        notes.append(f'Sized for one {vram:g} GB GPU. Each card has its own memory limit.')
    if image.get('foreground_fraction') is not None and image['foreground_fraction']<.15:
        notes.append('The subject fills less than 15% of the reference. Check the crop before generation.')
    public={'version':1,'studio':'3D','model':model,'mode':MODE_NAMES[mode],'output_profile':profile,
            'geometry_resolution':geometry,'reference':image,'stages':stages,'notes':notes,
            'hardware':{'gpu':card.get('name'),'dedicated_vram_gb':vram or None,'ram_gb':ram or None,
                        'driver':next((g.get('driver') for g in hardware.get('gpus',[]) if g.get('uuid')==card.get('uuid')),None),
                        'compute':card.get('compute_capability'),'cpu_offload_allowed':offload}}
    public['parameters']={key:value for key,value in options.items() if key in {
        'preset','mesh_resolution','mesh_sampling_steps','native_texture_steps','direct3d_coarse','direct3d_texture','direct3d_clay',
        'direct3d_refine_steps','direct3d_max_tokens','print_target_triangles','optimize_for_3d_printing',
        'use_supratex','use_hi3d','use_ultratex','ultratex_resolution','ultratex_backend','ultratex_views','ultratex_steps','ultratex_view_resolution'}}
    return public,options


def recipe_key(plan):
    return hashlib.sha256(json.dumps(plan,sort_keys=True).encode()).hexdigest()


@contextmanager
def _history(app):
    with closing(sqlite3.connect(Path(app)/'production-runs.sqlite3',timeout=3)) as connection, connection:
        connection.execute('CREATE TABLE IF NOT EXISTS runs (recipe TEXT, finished REAL, seconds REAL, details TEXT)')
        yield connection


def recent_estimate(app,plan):
    if not (Path(app)/'production-runs.sqlite3').is_file():
        return None
    with _history(app) as connection:
        values=connection.execute('SELECT seconds FROM runs WHERE recipe=? ORDER BY finished DESC LIMIT 9',
                                  (recipe_key(plan),)).fetchall()
    if len(values)>=3:
        return {'seconds':round(median(row[0] for row in values),1),'samples':len(values),'source':'median of completed runs'}
    return None


def track(app,state):
    """Sample device-wide use during a real job. Omit readings the driver cannot report."""
    from hardware import query_live_gpus, ram_usage

    done=Event()
    readings={}
    def sample():
        while not done.is_set():
            ram=ram_usage()
            if ram:
                readings['system_ram_used_gb']=max(readings.get('system_ram_used_gb',0),ram['used_gb'])
            with suppress(OSError,ValueError,TimeoutError,TimeoutExpired):
                cards=query_live_gpus()
                if cards:
                    peaks=readings.setdefault('devices',{})
                    for card in cards:
                        if card['used_gb'] is not None:
                            key=str(card['smi_index'])
                            peak=peaks.setdefault(key,{'name':card['name'],'vram_used_gb':0})
                            peak['vram_used_gb']=max(peak['vram_used_gb'],card['used_gb'])
            done.wait(3)

    from subprocess import TimeoutExpired
    thread=Thread(target=sample,daemon=True)
    start=time.monotonic()
    thread.start()
    def finish(status):
        seconds=round(time.monotonic()-start,2)
        done.set()
        thread.join(timeout=4)
        measurements={'seconds':seconds,'sampled_system_usage':readings}
        state['production_measurements']=measurements
        if status!='finished' or not state.get('result'):
            return
        plan=state['production_plan']
        with _history(app) as connection:
            connection.execute('INSERT INTO runs VALUES (?,?,?,?)',
                               (recipe_key(plan),time.time(),measurements['seconds'],json.dumps({'recipe':plan,**measurements})))
            connection.execute('DELETE FROM runs WHERE rowid NOT IN (SELECT rowid FROM runs ORDER BY finished DESC LIMIT 500)')
    return finish

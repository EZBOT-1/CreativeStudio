from pathlib import Path
import uuid,json,subprocess,threading
from manual_rig import find_blender
from job_control import run

def print_triangle_target(options):
    target=options.get('print_target_triangles',200000)
    if type(target) is not int or not 10000<=target<=2000000:
        raise ValueError('Choose a print target of 10,000 to 2,000,000 triangles.')
    return target

def finish_mesh(app,source,options,event,state=None):
    if not (options or {}).get('simplify_print_mesh'):return Path(source)
    target=print_triangle_target(options)
    if state is not None:
        state.update(message=f'Simplifying a print copy toward {target:,} triangles…',
                     generation_stage='Optimizing for 3-D printing',generation_detail='',overall_percent=None,stage_percent=None)
    return Path(process(app,source,'simplify','glb',event,target)['path'])

FORMATS={'glb':'Preserves materials and skinning','glb_static':'GLB without rig, skin weights or animations; preserves visible materials','fbx':'Rig and material interchange','obj':'Geometry only; no rig or texture files','stl':'Triangulated millimeter geometry only; oversized print exports uniformly shrink to a maximum 200 mm dimension','3mf':'Millimeter geometry with a reduced palette of face colors sampled from supported base colors, vertex colors and image textures. No PBR texture images or rig. Slicer color/material assignment varies. Oversized geometry uniformly shrinks to a maximum 200 mm dimension.','ply':'Polygon geometry','blend':'Blender scene with rig and materials'}
def process(app,source,operation,fmt='glb',event=None,target_triangles=10000,*,output_folder=None,preserve_size=False):
    import threading
    app=Path(app);source=Path(source)
    if not source.is_file():raise ValueError('Choose a completed 3D model first')
    if fmt not in FORMATS:raise ValueError('Unsupported format')
    exe=find_blender()
    if not exe:raise RuntimeError('The background Blender runtime is required for mesh tools')
    folder=Path(output_folder) if output_folder is not None else app/'generated/mesh-tools'/uuid.uuid4().hex
    folder.mkdir(parents=True,exist_ok=output_folder is not None)
    target=folder/(source.stem+('-repaired' if operation=='repair' else '-simplified' if operation=='simplify' else '-no rig' if fmt=='glb_static' else '')+('.json' if operation=='inspect' else '.glb' if fmt=='glb_static' else '.'+fmt))
    result=run([exe,'--background','--factory-startup','--disable-autoexec','--python',app/'blender_mesh_tools.py','--','export_static' if fmt=='glb_static' else operation,source,target,str(int(target_triangles)) if operation=='simplify' else 'full-size' if preserve_size and operation=='export' else '128'],event or threading.Event(),timeout=900)
    (folder/'operation.log').write_text(result.stdout+'\n'+result.stderr,encoding='utf-8')
    if result.returncode or not target.is_file():raise RuntimeError((result.stderr+'\n'+result.stdout)[-1600:])
    if operation!='inspect':
        from mesh_output import read_generator, record, saved_reference
        from generation_records import link_mesh_variant
        record(target,read_generator(source),app=app,reference=saved_reference(app,source))
        link_mesh_variant(app,target,source)
    return {'path':str(target),'report':json.loads(target.read_text()) if operation=='inspect' else json.loads(Path(str(target)+'.inspection.json').read_text()) if operation in {'repair','simplify'} else None,'format_note':'Millimeter geometry at your specified size. Check printer bed fit.' if preserve_size and fmt in {'stl','3mf'} else FORMATS[fmt]}


def convert_3mf(root, source, converted, *, for_model_edit=False):
    import zipfile
    from xml.etree.ElementTree import ParseError
    from print_parts import read_3mf_parts,write_glb
    try:
        parts=read_3mf_parts(source,studio_only=True)
    except (zipfile.BadZipFile,KeyError,IndexError,ParseError,TypeError,ValueError):
        parts=None
    if parts:
        solids,_=parts
        Path(converted).parent.mkdir(parents=True,exist_ok=True)
        write_glb(converted,solids)
        return
    py=root/'Runtimes/postprocessing/Scripts/python.exe'
    if not py.is_file():
        raise ValueError('Install 3MF import support, then open the file again.')
    script=("import sys,lxml.etree,networkx,trimesh; "
            "scene=trimesh.load_scene(sys.argv[1],file_type='3mf',allow_remote=False); "
            "assert any(isinstance(m,trimesh.Trimesh) and len(m.faces) for m in scene.geometry.values()), 'No mesh found'; "
            "scene.export(sys.argv[2],file_type='glb')")
    if for_model_edit:
        # Trimesh preserves third-party 3MF build transforms in 3MF Z-up
        # coordinates; glTF expects Y-up. Apply one scene-level frame change
        # without discarding the orientation chosen in the slicer.
        script=script.replace("scene.export(", "factor=trimesh.units.unit_conversion(scene.units or 'millimeters','meters'); scene.apply_transform([[factor,0,0,0],[0,0,factor,0],[0,-factor,0,0],[0,0,0,1]]); "
                             "scene.metadata['creative_studio_frame']='3mf-z-up-to-gltf-y-up'; scene.export(")
    result=run([py,'-I','-c',script,source,converted],threading.Event(),timeout=180)
    if result.returncode and any(
        f"No module named '{name}'" in result.stderr for name in ('lxml','networkx','trimesh')
    ):
        raise ValueError('Install 3MF import support, then open the file again.')
    if result.returncode or not converted.is_file():
        raise ValueError('Could not open this 3MF as a mesh. '+result.stderr[-600:])

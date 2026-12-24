"""Trusted Blender worker for separate visual and collision copies."""
import json
import math
from pathlib import Path
import sys
import bmesh
import bpy
from mathutils import Vector

request=json.loads(Path(sys.argv[sys.argv.index('--')+1]).read_text(encoding='utf8'))
out=Path(request['out'])
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete(use_global=False)
bpy.ops.import_scene.gltf(filepath=request['source'])
scene=bpy.context.scene
visual=[o for o in scene.objects if o.type=='MESH' and o.data.polygons]
if not visual:
    raise ValueError('No triangle mesh objects were imported.')
if len(visual)>600:
    raise ValueError('This operation supports up to 600 static mesh objects.')

def collection(name):
    c=bpy.data.collections.new(name)
    scene.collection.children.link(c)
    return c

lods=collection('Visual LOD copies')
collision=collection('Engine import: collision proxy geometry')
deps=bpy.context.evaluated_depsgraph_get()
original_triangles=0
collision_objects=[]
lod_objects=[]
fallback=0
def stats(obj):
    m=obj.data;m.calc_loop_triangles()
    return {'triangles':len(m.loop_triangles),'materials':len(m.materials)}

def bounds(points):
    return [[min(p[j] for p in points) for j in range(3)],[max(p[j] for p in points) for j in range(3)]]

def make_proxy(name,points,box):
    verts=faces=None
    if len(points)<=15000:
        bm=bmesh.new()
        try:
            for p in points:bm.verts.new(p)
            if len(bm.verts)>=4:
                bmesh.ops.convex_hull(bm,input=list(bm.verts),use_existing_faces=False)
            if 4<=len(bm.faces)<=192 and all(e.is_manifold for e in bm.edges if e.link_faces) and abs(bm.calc_volume(signed=True))>1e-10:
                use=list({v for f in bm.faces for v in f.verts});index={v:i for i,v in enumerate(use)}
                verts=[tuple(v.co) for v in use];faces=[[index[v] for v in f.verts] for f in bm.faces]
        except (RuntimeError,ValueError):
            verts=faces=None
        finally:bm.free()
    is_box=verts is None
    if is_box:
        low,high=box
        ranges=[(a-.005,b+.005) if b-a<.001 else (a,b) for a,b in zip(low,high)]
        verts=[(x,y,z) for x in ranges[0] for y in ranges[1] for z in ranges[2]]
        faces=[(0,4,6,2),(1,3,7,5),(0,1,5,4),(2,6,7,3),(0,2,3,1),(4,5,7,6)]
    data=bpy.data.meshes.new(name+'_proxy');data.from_pydata(verts,[],faces);data.update()
    obj=bpy.data.objects.new('Collision proxy - '+name,data);collision.objects.link(obj)
    obj['creative_studio_role']='collision-proxy'
    obj['proxy_kind']='world-aabb' if is_box else 'convex-hull'
    obj.display_type='WIRE'
    return obj,is_box

source_bounds=[]
for original in visual:
    source=original.data;source.calc_loop_triangles()
    original_triangles+=len(source.loop_triangles)
    points=[original.matrix_world@v.co for v in source.vertices]
    if not points or any(not math.isfinite(c) for point in points for c in point):
        raise ValueError('Unsupported non-finite mesh coordinates.')
    box=bounds(points);source_bounds.extend(box)
    proxy,is_box=make_proxy(original.name,points,box)
    fallback+=int(is_box);collision_objects.append(proxy)
    copy=original.copy();copy.data=source.copy()
    copy.name='Visual LOD - '+original.name;copy.parent=None;copy.matrix_world=original.matrix_world.copy()
    copy['creative_studio_role']='visual-lod'
    lods.objects.link(copy)
    if len(source.loop_triangles)>12:
        modifier=copy.modifiers.new('Creative Studio visual LOD','DECIMATE')
        modifier.ratio=request['ratio']
        with bpy.context.temp_override(object=copy,active_object=copy):
            bpy.ops.object.modifier_apply(modifier=modifier.name)
    if not copy.data.polygons:
        raise ValueError('The requested LOD removed an entire mesh. Choose a higher ratio.')
    lod_objects.append(copy)

def export(items, name):
    bpy.ops.object.select_all(action='DESELECT')
    for o in items:o.select_set(True)
    bpy.ops.export_scene.gltf(filepath=str(out/name),export_format='GLB',use_selection=True,export_apply=True,export_animations=False)

export(lod_objects,'visual-lod.glb')
export(collision_objects,'collision-proxies.glb')
for c in (lods,collision):
    c.hide_viewport=True;c.hide_render=True
bpy.ops.object.select_all(action='DESELECT')
bpy.ops.wm.save_as_mainfile(filepath=str(out/'engine-prep.blend'),compress=True)
report={
    'schema':'creative-studio-static-engine-prep-v1','source':request['name'],'requested_lod_fraction':request['ratio'],
    'visual_original':{'file':'visual-original.glb','objects':len(visual),'triangles':original_triangles,'bounds_blender_xyz':bounds(source_bounds)},
    'visual_lod':{'file':'visual-lod.glb','objects':len(lod_objects),'triangles':sum(stats(o)['triangles'] for o in lod_objects),
                  'material_slots':sum(stats(o)['materials'] for o in lod_objects)},
    'collision':{'file':'collision-proxies.glb','objects':len(collision_objects),'triangles':sum(stats(o)['triangles'] for o in collision_objects),
                 'convex_hulls':len(collision_objects)-fallback,'axis_aligned_boxes':fallback},
    'edition':'engine-prep.blend',
    'note':'Collision geometry is an approximation, not physics-ready. Convex hulls and bounds can fill doorways, holes, and interiors; validate or replace them in your engine. Assign collision and LOD roles after import. Small visual meshes may be left intact. Blender bounds use Z-up; GLBs use standard glTF Y-up.'
}
(out/'export-manifest.json').write_text(json.dumps(report,indent=2),encoding='utf8')

"""Local geometry inspection, bounded hole repair, and real format export."""
import bpy,bmesh,sys,json,zipfile,xml.etree.ElementTree as ET
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from blender_landmark_rig import load

def welded(obj):
    bm=bmesh.new();bm.from_mesh(obj.data)
    # glTF splits vertices at UV/normal seams. Weld coincident positions in the
    # analysis copy so a closed textured mesh is not reported as full of holes.
    bmesh.ops.remove_doubles(bm,verts=list(bm.verts),dist=max(max(obj.dimensions)*1e-7,1e-9))
    return bm

def inspect(meshes):
    result={'meshes':len(meshes),'vertices':0,'faces':0,'triangles':0,'boundary_edges':0,'nonmanifold_edges':0,'degenerate_faces':0,'loose_vertices':0}
    for obj in meshes:
        bm=welded(obj)
        result['vertices']+=len(bm.verts);result['faces']+=len(bm.faces)
        result['triangles']+=sum(max(0,len(face.verts)-2) for face in bm.faces)
        result['boundary_edges']+=sum(e.is_boundary for e in bm.edges)
        result['nonmanifold_edges']+=sum(not e.is_manifold and not e.is_boundary for e in bm.edges)
        result['degenerate_faces']+=sum(f.calc_area()<1e-12 for f in bm.faces)
        result['loose_vertices']+=sum(not v.link_edges for v in bm.verts);bm.free()
    result['watertight_topology']=result['boundary_edges']==0 and result['nonmanifold_edges']==0
    result['note']='Topology is checked after welding coincident seam vertices. Checks cannot identify all self-intersections, missing semantic parts, or printability issues.'
    return result

def print_scale(meshes,limit_mm=200):
    from mathutils import Vector
    bpy.context.view_layer.update();graph=bpy.context.evaluated_depsgraph_get();points=[]
    for obj in meshes:
        evaluated=obj.evaluated_get(graph);points.extend(evaluated.matrix_world@Vector(corner) for corner in evaluated.bound_box)
    extent=max((max(p[c] for p in points)-min(p[c] for p in points))*1000 for c in range(3)) if points else 0
    return min(1,limit_mm/max(extent,1e-9))

def export_3mf(meshes,destination,preserve_size=False):
    from print_colors import triangle_color
    bpy.context.view_layer.update()
    ns='http://schemas.microsoft.com/3dmanufacturing/core/2015/02';ET.register_namespace('',ns)
    model=ET.Element('{'+ns+'}model',unit='millimeter');resources=ET.SubElement(model,'{'+ns+'}resources');build=ET.SubElement(model,'{'+ns+'}build')
    materials=ET.SubElement(resources,'{'+ns+'}basematerials',id='1');palette={};cache={}
    scale=1 if preserve_size else print_scale(meshes)
    for index,obj in enumerate(meshes,2):
        evaluated=obj.evaluated_get(bpy.context.evaluated_depsgraph_get());mesh=evaluated.to_mesh();mesh.calc_loop_triangles()
        item=ET.SubElement(resources,'{'+ns+'}object',id=str(index),type='model');geometry=ET.SubElement(item,'{'+ns+'}mesh');vertices=ET.SubElement(geometry,'{'+ns+'}vertices');triangles=ET.SubElement(geometry,'{'+ns+'}triangles')
        for vertex in mesh.vertices:
            p=evaluated.matrix_world@vertex.co
            ET.SubElement(vertices,'{'+ns+'}vertex',x=str(p.x*1000*scale),y=str(p.y*1000*scale),z=str(p.z*1000*scale))
        for triangle in mesh.loop_triangles:
            color=triangle_color(mesh,triangle,cache)
            if color not in palette:
                palette[color]=len(palette);ET.SubElement(materials,'{'+ns+'}base',name='Color '+color,displaycolor=color)
            ET.SubElement(triangles,'{'+ns+'}triangle',v1=str(triangle.vertices[0]),v2=str(triangle.vertices[1]),v3=str(triangle.vertices[2]),pid='1',p1=str(palette[color]))
        ET.SubElement(build,'{'+ns+'}item',objectid=str(index));evaluated.to_mesh_clear()
    with zipfile.ZipFile(destination,'w',zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('3D/3dmodel.model',ET.tostring(model,encoding='utf-8',xml_declaration=True))
        archive.writestr('[Content_Types].xml','<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
        archive.writestr('_rels/.rels','<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
    return {'max_dimension_mm':200,'scale_applied':scale,'colors':len(palette),'note':'Reduced face-color palette; no PBR textures or filament assignments. Geometry is uniformly reduced when needed to fit a 200 mm cube. Original preserved.'}

def strip_rig(meshes):
    graph=bpy.context.evaluated_depsgraph_get()
    for obj in meshes:
        transform=obj.matrix_world.copy();evaluated=obj.evaluated_get(graph);data=bpy.data.meshes.new_from_object(evaluated,preserve_all_data_layers=True,depsgraph=graph)
        obj.data=data;obj.parent=None;obj.matrix_world=transform;obj.modifiers.clear();obj.vertex_groups.clear();obj.animation_data_clear()
        if obj.data.shape_keys:obj.shape_key_clear()
    for obj in list(bpy.context.scene.objects):
        if obj.type=='ARMATURE':bpy.data.objects.remove(obj,do_unlink=True)

def run(operation,source,destination,option='128'):
    meshes=load(source);before=inspect(meshes);report={'before':before}
    if operation=='export_static':strip_rig(meshes);bpy.ops.export_scene.gltf(filepath=destination,export_format='GLB',export_skins=False,export_animations=False);return
    if operation=='inspect':Path(destination).write_text(json.dumps(before,indent=2));return
    if operation=='simplify':
        budget=max(4,int(option));original=before['triangles']
        if budget>=original:
            report.update(target_triangles=budget,after=before,note='Restored a copy of the full original model.')
            bpy.ops.export_scene.gltf(filepath=destination,export_format='GLB',export_skins=True)
            Path(destination+'.inspection.json').write_text(json.dumps(report,indent=2));return
        remaining=budget
        for index,obj in enumerate(meshes):
            bpy.context.view_layer.objects.active=obj
            obj.select_set(True)
            bm=welded(obj);bm.to_mesh(obj.data);bm.free()
            tri=obj.modifiers.new('Triangulate for simplification','TRIANGULATE');bpy.ops.object.modifier_apply(modifier=tri.name)
            count=len(obj.data.polygons)
            target=max(4,round(budget*count/max(original,1))) if index<len(meshes)-1 else max(4,remaining)
            remaining-=target
            decimate=obj.modifiers.new('Creative Studio triangle reduction','DECIMATE');decimate.decimate_type='COLLAPSE';decimate.ratio=min(1,target/max(count,1));decimate.use_collapse_triangulate=True
            bpy.ops.object.modifier_apply(modifier=decimate.name)
            bm=bmesh.new();bm.from_mesh(obj.data);loose=[v for v in bm.verts if not v.link_faces]
            if loose:bmesh.ops.delete(bm,geom=loose,context='VERTS')
            bm.to_mesh(obj.data);bm.free()
        report.update(target_triangles=budget,after=inspect(meshes),note='Decimation approaches the target; topology and separate mesh parts can limit the exact final count. Original preserved.')
        bpy.ops.export_scene.gltf(filepath=destination,export_format='GLB',export_skins=True)
        Path(destination+'.inspection.json').write_text(json.dumps(report,indent=2));return
    if operation=='repair':
        for obj in meshes:
            bm=welded(obj)
            boundary=[e for e in bm.edges if e.is_boundary]
            if boundary:bmesh.ops.holes_fill(bm,edges=boundary,sides=max(3,min(10000,int(option))))
            bmesh.ops.dissolve_degenerate(bm,dist=1e-8,edges=list(bm.edges));bmesh.ops.recalc_face_normals(bm,faces=list(bm.faces));bm.to_mesh(obj.data);bm.free()
        report['after']=inspect(meshes);bpy.ops.export_scene.gltf(filepath=destination,export_format='GLB')
        Path(destination+'.inspection.json').write_text(json.dumps(report,indent=2));return
    suffix=Path(destination).suffix.lower()
    if suffix=='.glb':bpy.ops.export_scene.gltf(filepath=destination,export_format='GLB',export_skins=True)
    elif suffix=='.obj':bpy.ops.wm.obj_export(filepath=destination,export_materials=False)
    elif suffix=='.stl':bpy.ops.wm.stl_export(filepath=destination,global_scale=1000*(1 if option=='full-size' else print_scale(meshes)))
    elif suffix=='.ply':bpy.ops.wm.ply_export(filepath=destination)
    elif suffix=='.fbx':bpy.ops.export_scene.fbx(filepath=destination,add_leaf_bones=False,path_mode='COPY',embed_textures=True)
    elif suffix=='.3mf':
        report['print_export']=export_3mf(meshes,destination,preserve_size=option=='full-size');Path(destination+'.inspection.json').write_text(json.dumps(report,indent=2))
    elif suffix=='.blend':bpy.ops.wm.save_as_mainfile(filepath=destination)
    else:raise ValueError('Unsupported export format')

if __name__=='__main__':run(*sys.argv[sys.argv.index('--')+1:])

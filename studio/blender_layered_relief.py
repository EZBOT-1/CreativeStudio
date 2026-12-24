"""Export solid non-overlapping color layers in print orientation and a GLB preview."""
import bpy,bmesh,json,sys,math,zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))

data=json.loads(Path(sys.argv[sys.argv.index('--')+1]).read_text(encoding='utf-8'))
bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
width,height=data['image_size'];margin=data.get('border_mm',1)
scale=(data['width_mm']-2*margin)/width
height_mm=data.get('height_mm') or height*scale+2*margin
scale_y=(height_mm-2*margin)/height

def material(color):
    value=bpy.data.materials.new(color);value.use_nodes=True
    rgb=[int(color[i:i+2],16)/255 for i in (1,3,5)]
    linear=[c/12.92 if c<=.04045 else ((c+.055)/1.055)**2.4 for c in rgb]
    value.diffuse_color=(*linear,1);value.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value=(*linear,1)
    return value

if data.get('base_contours'):
    curve=bpy.data.curves.new('Image outline base','CURVE');curve.dimensions='2D';curve.fill_mode='BOTH';curve.extrude=data['base_mm']/2000
    for contour in data['base_contours']:
        spline=curve.splines.new('POLY');spline.points.add(len(contour)-1)
        for point,(x,y) in zip(spline.points,contour):point.co=((x-width/2)*scale/1000,(height/2-y)*scale_y/1000,0,1)
        spline.use_cyclic_u=True
    base=bpy.data.objects.new('Image outline base',curve);bpy.context.collection.objects.link(base);base.location.z=data['base_mm']/2000
    bpy.context.view_layer.objects.active=base;base.select_set(True);bpy.ops.object.convert(target='MESH');base=bpy.context.object
else:
    bpy.ops.mesh.primitive_cube_add(size=1,location=(0,0,data['base_mm']/2000))
    base=bpy.context.object;base.dimensions=(data['width_mm']/1000,height_mm/1000,data['base_mm']/1000)
    bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
base.name='Base '+data['base_color']
base.data.materials.append(material(data['base_color']));objects=[base]
if not data.get('base_contours') and data.get('corner_style') in {'round','chamfer'} and data.get('corner_mm',0):
    # Only vertical base edges change: the first layer remains flat on the bed.
    bevel=base.modifiers.new('Plate corners','BEVEL');bevel.width=min(data['corner_mm'],data['width_mm']/2,height_mm/2)/1000
    bevel.segments=8 if data['corner_style']=='round' else 1;bevel.limit_method='WEIGHT'
    attribute=base.data.attributes.new('bevel_weight_edge','FLOAT','EDGE')
    for edge in base.data.edges:
        a,b=[base.data.vertices[i].co for i in edge.vertices]
        attribute.data[edge.index].value=1 if abs(a.x-b.x)<1e-8 and abs(a.y-b.y)<1e-8 else 0
    bpy.context.view_layer.objects.active=base;bpy.ops.object.modifier_apply(modifier=bevel.name)
for index,layer in enumerate(data['layers'],1):
    curve=bpy.data.curves.new('Color layer '+str(index),'CURVE');curve.dimensions='2D';curve.fill_mode='BOTH';curve.extrude=layer['height_mm']/2000
    for contour in layer['contours']:
        spline=curve.splines.new('POLY');spline.points.add(len(contour)-1)
        for point,(x,y) in zip(spline.points,contour):point.co=((x-width/2)*scale/1000,(height/2-y)*scale_y/1000,0,1)
        spline.use_cyclic_u=True
    obj=bpy.data.objects.new('Layer '+str(index)+' '+layer['color'],curve);bpy.context.collection.objects.link(obj)
    obj.location.z=(layer['z_mm']+layer['height_mm']/2)/1000
    bpy.ops.object.select_all(action='DESELECT');obj.select_set(True);bpy.context.view_layer.objects.active=obj
    bpy.ops.object.convert(target='MESH');obj=bpy.context.object
    clean=bmesh.new();clean.from_mesh(obj.data);bmesh.ops.remove_doubles(clean,verts=list(clean.verts),dist=1e-8);clean.to_mesh(obj.data);clean.free()
    obj.data.materials.append(material(layer['color']));objects.append(obj)
# Preserve the exact planned palette and millimeter dimensions.
ns='http://schemas.microsoft.com/3dmanufacturing/core/2015/02';ET.register_namespace('',ns)
root=ET.Element('{'+ns+'}model',unit='millimeter')
resources=ET.SubElement(root,'{'+ns+'}resources');build=ET.SubElement(root,'{'+ns+'}build')
materials=ET.SubElement(resources,'{'+ns+'}basematerials',id='1')
colors=[data['base_color']]+[layer['color'] for layer in data['layers']]
bpy.context.view_layer.update()
for index,(obj,color) in enumerate(zip(objects,colors)):
    ET.SubElement(materials,'{'+ns+'}base',name='Filament '+color,displaycolor=color+'FF')
    item=ET.SubElement(resources,'{'+ns+'}object',id=str(index+2),type='model',name=obj.name,pid='1',pindex=str(index))
    geometry=ET.SubElement(item,'{'+ns+'}mesh');vertices=ET.SubElement(geometry,'{'+ns+'}vertices');triangles=ET.SubElement(geometry,'{'+ns+'}triangles')
    obj.data.calc_loop_triangles()
    for vertex in obj.data.vertices:
        p=obj.matrix_world@vertex.co
        ET.SubElement(vertices,'{'+ns+'}vertex',x=str(p.x*1000),y=str(p.y*1000),z=str(p.z*1000))
    for triangle in obj.data.loop_triangles:
        ET.SubElement(triangles,'{'+ns+'}triangle',v1=str(triangle.vertices[0]),v2=str(triangle.vertices[1]),v3=str(triangle.vertices[2]),pid='1',p1=str(index),p2=str(index),p3=str(index))
# A single component assembly preserves every layer's position in the slicer.
ident=str(len(objects)+2)
assembly=ET.SubElement(resources,'{'+ns+'}object',id=ident,type='model',name='Layered color print')
components=ET.SubElement(assembly,'{'+ns+'}components')
for index in range(len(objects)):ET.SubElement(components,'{'+ns+'}component',objectid=str(index+2))
ET.SubElement(build,'{'+ns+'}item',objectid=ident)
parts={'3D/3dmodel.model':ET.tostring(root,encoding='utf-8',xml_declaration=True),
       '[Content_Types].xml':'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>',
       '_rels/.rels':'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>'}
with zipfile.ZipFile(data['print_output'],'w',zipfile.ZIP_DEFLATED) as archive:
    for name,content in parts.items():archive.writestr(name,content)
from print_parts import add_slicer_mapping
add_slicer_mapping(data['print_output'])
for obj in objects:
    obj.rotation_euler.x=math.pi/2
    y=obj.location.y;z=obj.location.z;obj.location.y=-z;obj.location.z=y
bpy.ops.object.select_all(action='SELECT')
bpy.ops.export_scene.gltf(filepath=data['output'],export_format='GLB',use_selection=True)
print('Layered GLB and printable 3MF saved.')

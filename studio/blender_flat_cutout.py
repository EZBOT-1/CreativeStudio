"""Build a filled beveled curve and project the original artwork onto its mesh."""
import bpy,bmesh,json,sys,math
from pathlib import Path

data=json.loads(Path(sys.argv[sys.argv.index('--')+1]).read_text(encoding='utf-8'))
settings=data['settings'];left,top,right,bottom=data['bounds']
width,height=data['image_size']
radius=min(settings['rounding_mm']/1000,settings['width_mm']/4000)
scale=settings['width_mm']/1000/(right-left)
scale_y=(settings.get('height_mm') or (bottom-top)*scale*1000)/1000/(bottom-top)
center_x=(left+right)/2;center_y=(top+bottom)/2
bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
curve=bpy.data.curves.new('Original image outline','CURVE');curve.dimensions='2D';curve.fill_mode='BOTH'
curve.extrude=settings['thickness_mm']/2000
curve.bevel_depth=0;curve.resolution_u=12
for contour in data['contours']:
    spline=curve.splines.new('POLY');spline.points.add(len(contour)-1)
    for point,(x,y) in zip(spline.points,contour):point.co=((x-center_x)*scale,(center_y-y)*scale_y,0,1)
    spline.use_cyclic_u=True
obj=bpy.data.objects.new('Colored flat cutout',curve);bpy.context.collection.objects.link(obj)
bpy.context.view_layer.objects.active=obj;obj.select_set(True);bpy.ops.object.convert(target='MESH')
obj=bpy.context.object
clean=bmesh.new();clean.from_mesh(obj.data)
bmesh.ops.remove_doubles(clean,verts=list(clean.verts),dist=0.00000001)
clean.to_mesh(obj.data);clean.free()
if radius and settings.get('edge_style','round')!='square':
    bevel=obj.modifiers.new('Rounded front and back edges','BEVEL')
    bevel.width=radius;bevel.segments=1 if settings.get('edge_style')=='chamfer' else 5;bevel.limit_method='ANGLE';bevel.angle_limit=math.radians(30)
    bevel.use_clamp_overlap=True
    bpy.ops.object.modifier_apply(modifier=bevel.name)
    clean=bmesh.new();clean.from_mesh(obj.data)
    bmesh.ops.remove_doubles(clean,verts=list(clean.verts),dist=0.000001)
    bmesh.ops.triangulate(clean,faces=list(clean.faces))
    bmesh.ops.dissolve_degenerate(clean,dist=0.00001,edges=list(clean.edges))
    clean.to_mesh(obj.data);clean.free()
while obj.data.uv_layers:obj.data.uv_layers.remove(obj.data.uv_layers[0])
uv=obj.data.uv_layers.new(name='Original artwork')
uv.active_render=True
for loop in obj.data.loops:
    point=obj.data.vertices[loop.vertex_index].co
    uv.data[loop.index].uv=((point.x/scale+center_x)/width,1-(center_y-point.y/scale_y)/height)
material=bpy.data.materials.new('Original image colors');material.use_nodes=True
nodes=material.node_tree.nodes;shader=nodes.get('Principled BSDF')
texture=nodes.new('ShaderNodeTexImage');texture.image=bpy.data.images.load(data['image']);texture.image.pack();texture.extension='EXTEND'
coordinates=nodes.new('ShaderNodeUVMap');coordinates.uv_map=uv.name
material.node_tree.links.new(coordinates.outputs['UV'],texture.inputs['Vector'])
material.node_tree.links.new(texture.outputs['Color'],shader.inputs['Base Color'])
shader.inputs['Roughness'].default_value=.42
obj.data.materials.append(material)
edge=bpy.data.materials.new('Solid edge color');edge.use_nodes=True
hex_color=settings.get('edge_color','#000000').lstrip('#')
rgb=[int(hex_color[i:i+2],16)/255 for i in (0,2,4)]
linear=[value/12.92 if value<=.04045 else ((value+.055)/1.055)**2.4 for value in rgb]
edge.diffuse_color=(*linear,1)
edge.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value=(*linear,1)
obj.data.materials.append(edge)
obj.data.update()
for face in obj.data.polygons:face.material_index=0 if abs(face.normal.z)>.999 else 1
obj.rotation_euler.x=math.pi/2
bpy.context.scene.unit_settings.system='METRIC';bpy.context.scene.unit_settings.length_unit='MILLIMETERS'
bpy.ops.export_scene.gltf(filepath=data['output'],export_format='GLB',use_selection=True,export_texcoords=True,export_normals=True)
print(json.dumps({'vertices':len(obj.data.vertices),'faces':len(obj.data.polygons),'dimensions_mm':[round(v*1000,3) for v in obj.dimensions]}))

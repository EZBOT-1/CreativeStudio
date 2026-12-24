"""Static copy editing. Measurements are millimeters in Blender X/Y/Z axes."""
import bpy,json,sys,math
from pathlib import Path
from mathutils import Vector
sys.path.insert(0,str(Path(__file__).resolve().parent))
from blender_landmark_rig import load

data=json.loads(Path(sys.argv[sys.argv.index('--')+1]).read_text(encoding='utf-8'));s=data['settings'];op=data['operation']
meshes=load(data['source'])
# Evaluate imported objects into static copies, preserving their world transforms.
graph=bpy.context.evaluated_depsgraph_get()
for obj in meshes:
    matrix=obj.matrix_world.copy();evaluated=obj.evaluated_get(graph)
    obj.data=bpy.data.meshes.new_from_object(evaluated,preserve_all_data_layers=True,depsgraph=graph)
    obj.modifiers.clear();obj.parent=None;obj.matrix_world=matrix;obj.animation_data_clear()
bpy.ops.object.select_all(action='DESELECT')
for obj in meshes:obj.select_set(True)
bpy.context.view_layer.objects.active=meshes[0];bpy.ops.object.join();obj=bpy.context.object
if Path(data['source']).suffix.lower()=='.stl':obj.scale*=.001
bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)

def bounds():
    bpy.context.view_layer.update();points=[obj.matrix_world@Vector(p) for p in obj.bound_box]
    return Vector([min(p[i] for p in points) for i in range(3)]),Vector([max(p[i] for p in points) for i in range(3)])

low,high=bounds();extent=high-low;center=(high+low)/2
if op=='resize':
    desired=[float(s.get(k,extent[i]*1000)) for i,k in enumerate(('size_x','size_y','size_z'))]
    if any(not .1<=v<=10000 for v in desired):raise ValueError('Each size must be between 0.1 and 10,000 mm.')
    obj.scale=Vector([desired[i]/max(extent[i]*1000,1e-9) for i in range(3)])
    bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
elif op=='bevel':
    amount=float(s.get('amount',.5))
    if not 0<amount<=100:raise ValueError('Choose an edge amount from 0 to 100 mm.')
    bevel=obj.modifiers.new('Edge treatment','BEVEL');bevel.width=amount/1000;bevel.segments=1 if s.get('style')=='chamfer' else 6
    bevel.limit_method='ANGLE';bevel.angle_limit=math.radians(30);bevel.use_clamp_overlap=True
    bpy.ops.object.modifier_apply(modifier=bevel.name)
elif op in {'boolean','text'}:
    action=s.get('action','DIFFERENCE')
    if action not in {'DIFFERENCE','UNION','INTERSECT'}:raise ValueError('Choose Cut, Combine or Intersect.')
    offset=Vector([float(s.get(k,0))/1000 for k in ('x','y','z')]);shape=s.get('shape','cylinder')
    if op=='text':
        text=str(s.get('text','')).strip();size=float(s.get('font_mm',8));depth=float(s.get('depth_mm',.6))
        if not text or not 1<=size<=500 or not .1<=depth<=100:raise ValueError('Enter text, a size from 1–500 mm and a depth from 0.1–100 mm.')
        curve=bpy.data.curves.new('Lettering','FONT');curve.body=text;curve.size=size/1000;curve.align_x='CENTER';curve.align_y='CENTER';curve.extrude=depth/2000
        cutter=bpy.data.objects.new('Lettering',curve);bpy.context.collection.objects.link(cutter)
        cutter.location=(center.x+offset.x,center.y+offset.y,high.z+(depth/2000-.00005 if action=='UNION' else -depth/2000+.00005)+offset.z)
        bpy.ops.object.select_all(action='DESELECT');cutter.select_set(True);bpy.context.view_layer.objects.active=cutter;bpy.ops.object.convert(target='MESH');cutter=bpy.context.object
    else:
        size=float(s.get('size_mm',5));depth=float(s.get('depth_mm',10))
        if not .1<=size<=1000 or not .1<=depth<=10000:raise ValueError('Choose a valid tool size and depth.')
        if s.get('through') is True and action=='DIFFERENCE':depth=max(extent)*1000+size*2
        position=center+offset
        if shape=='cylinder':bpy.ops.mesh.primitive_cylinder_add(vertices=64,radius=size/2000,depth=depth/1000,location=position)
        elif shape=='sphere':bpy.ops.mesh.primitive_uv_sphere_add(segments=48,ring_count=24,radius=size/2000,location=position)
        elif shape=='box':bpy.ops.mesh.primitive_cube_add(size=1,location=position);bpy.context.object.dimensions=(size/1000,size/1000,depth/1000)
        else:raise ValueError('Choose Cylinder, Box or Sphere.')
        cutter=bpy.context.object;axis=s.get('axis','Z')
        if axis=='X':cutter.rotation_euler.y=math.pi/2
        elif axis=='Y':cutter.rotation_euler.x=math.pi/2
        elif axis!='Z':raise ValueError('Choose a valid axis.')
    bpy.ops.object.select_all(action='DESELECT');obj.select_set(True);bpy.context.view_layer.objects.active=obj
    modifier=obj.modifiers.new('Boolean '+action,'BOOLEAN');modifier.operation=action;modifier.solver='EXACT';modifier.object=cutter
    bpy.ops.object.modifier_apply(modifier=modifier.name);bpy.data.objects.remove(cutter,do_unlink=True)
    if not obj.data.polygons:raise ValueError('This edit removes the whole model. Move or resize the tool.')
elif op=='rotate':
    for i,k in enumerate(('rx','ry','rz')):obj.rotation_euler[i]+=math.radians(float(s.get(k,0)))
    bpy.ops.object.transform_apply(location=False,rotation=True,scale=False)
if op in {'prepare','place','resize','rotate'}:
    low,high=bounds();obj.location-=Vector(((low.x+high.x)/2,(low.y+high.y)/2,low.z))
low,high=bounds();obj.name='Edited model';bpy.ops.object.select_all(action='DESELECT');obj.select_set(True);bpy.context.view_layer.objects.active=obj
bpy.ops.export_scene.gltf(filepath=data['output'],export_format='GLB',use_selection=True)
Path(data['output']).with_name('dimensions.json').write_text(json.dumps({'dimensions_mm':[round(v*1000,3) for v in high-low]}),encoding='utf-8')
print('Saved static edited copy.')

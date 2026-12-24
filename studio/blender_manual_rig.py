"""Run inside Blender. Import an asset and provide a real editable armature."""
import bpy, sys
from pathlib import Path
from mathutils import Vector

def setup(source=None):
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete(use_global=False)
    if source:
        path=Path(source)
        if path.suffix.lower() in {'.glb','.gltf'}: bpy.ops.import_scene.gltf(filepath=str(path))
        elif path.suffix.lower()=='.fbx': bpy.ops.import_scene.fbx(filepath=str(path))
        elif path.suffix.lower()=='.obj': bpy.ops.wm.obj_import(filepath=str(path))
        elif path.suffix.lower()=='.stl': bpy.ops.wm.stl_import(filepath=str(path))
    else:
        bpy.ops.mesh.primitive_cube_add()
    meshes=[o for o in bpy.context.scene.objects if o.type=='MESH']
    if not meshes: raise RuntimeError('This file contains no mesh to rig.')
    corners=[o.matrix_world@Vector(c) for o in meshes for c in o.bound_box]
    low=Vector(tuple(min(p[i] for p in corners) for i in range(3)))
    high=Vector(tuple(max(p[i] for p in corners) for i in range(3)))
    center=(low+high)*0.5
    height=max(high.z-low.z,0.1)
    bpy.ops.object.select_all(action='DESELECT')
    bpy.ops.object.armature_add(location=(center.x,center.y,low.z))
    rig=bpy.context.object
    rig.name='Manual rig'
    rig.show_in_front=True
    bpy.ops.object.mode_set(mode='EDIT')
    bone=rig.data.edit_bones[0]
    bone.name='root'
    bone.head=(0,0,height*0.05)
    bone.tail=(0,0,height*0.3)
    bpy.ops.object.mode_set(mode='OBJECT')
    instructions=bpy.data.texts.new('START HERE - Manual Rigging')
    instructions.write('MANUAL RIGGING\n1. Select Manual rig and press Tab for Edit Mode.\n2. Move the root bone, then extrude bones with E to fit the model.\n3. Return to Object Mode. Select the meshes, then the rig last.\n4. Press Ctrl+P and choose Armature Deform > With Automatic Weights.\n5. Test movement in Pose Mode and adjust weights as needed.\n6. Export a new GLB/FBX using File > Export. Keep the original file.\n\nThis creates an editable starter armature, not an AI-generated rig.\n')
    for area in bpy.context.screen.areas if bpy.context.screen else []:
        if area.type=='VIEW_3D':
            area.spaces.active.region_3d.view_location=center
            area.spaces.active.region_3d.view_distance=max(high-low)*2.5
    return rig

if __name__=='__main__':
    args=sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
    setup(args[0] if args else None)

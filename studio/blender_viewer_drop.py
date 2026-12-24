"""Import one sanitized standalone Viewer file in an isolated Blender process."""
from pathlib import Path
import sys
from array import array
import json
import math
import struct
import bpy


def write_points(target,objects):
    data=array('f')
    lower=[float('inf')]*3
    upper=[float('-inf')]*3
    for obj in objects:
        for vertex in obj.data.vertices:
            position=obj.matrix_world@vertex.co
            point=(position.x,position.z,-position.y)
            if not all(math.isfinite(f) for f in point):
                raise ValueError('The point cloud contains nonfinite coordinates')
            for i,value in enumerate(point):
                lower[i]=min(value,lower[i]);upper[i]=max(value,upper[i])
            data.extend(point)
    length=len(data)
    view={"asset":{"version":"2.0"},"scenes":[{"nodes":[0]}],"scene":0,
          "nodes":[{"mesh":0}],
          "meshes":[{"primitives":[{"attributes":{"POSITION":0},"mode":0}]}],
          "accessors":[{"bufferView":0,"componentType":5126,"count":length//3,"type":"VEC3","min":lower,"max":upper}],
          "bufferViews":[{"buffer":0,"byteLength":length*4,"target":34962}],
          "buffers":[{"byteLength":length*4}]}
    encoded=json.dumps(view,separators=(',',':')).encode('utf-8')
    encoded+=b' '*((-len(encoded))%4)
    with Path(target).open('wb') as output:
        output.write(struct.pack('<4sIII4s',b'glTF',2,28+len(encoded)+length*4,len(encoded),b'JSON'))
        output.write(encoded)
        output.write(struct.pack('<I4s',length*4,b'BIN\0'))
        if sys.byteorder!='little':
            data.byteswap()
        data.tofile(output)


def run(source,target):
    ext=Path(source).suffix.lower()
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete(use_global=False)
    if ext=='.gltf':
        bpy.ops.import_scene.gltf(filepath=source)
    elif ext=='.fbx':
        from bpy_extras import image_utils
        from io_scene_fbx import import_fbx
        # Do not follow a path or look up any external texture from a dropped FBX.
        # Blender may still pack a texture provided in the FBX binary itself.
        previous=image_utils.load_image
        original_light=import_fbx.blen_read_light
        def placeholder(*args,**kwargs):
            image=bpy.data.images.new('Unlinked FBX texture',width=1,height=1)
            image.generated_color=(.8,.8,.8,1)
            return image
        image_utils.load_image=placeholder
        # Import model geometry and rig, not FBX lighting; Blender 5.2 light import can error.
        import_fbx.blen_read_light=lambda *_:bpy.data.lights.new('Ignored FBX light',type='POINT')
        try:
            bpy.ops.import_scene.fbx(filepath=source,use_image_search=False,use_custom_props=False)
        finally:
            image_utils.load_image=previous
            import_fbx.blen_read_light=original_light
    elif ext=='.obj':
        bpy.ops.wm.obj_import(filepath=source)
    elif ext=='.stl':
        bpy.ops.wm.stl_import(filepath=source)
    elif ext=='.ply':
        bpy.ops.wm.ply_import(filepath=source)
    else:
        raise ValueError('Unsupported mesh')
    objects=[obj for obj in bpy.context.scene.objects if obj.type=='MESH' and len(obj.data.vertices)]
    if not objects:
        raise ValueError('No visible geometry in this model')
    if not any(len(obj.data.polygons) for obj in objects):
        if ext!='.ply':
            raise ValueError('This file has no mesh surface')
        write_points(target,objects)
        return
    bpy.ops.export_scene.gltf(filepath=target,export_format='GLB',export_animations=True,export_skins=True)


if __name__=='__main__':
    run(*sys.argv[sys.argv.index('--')+1:])

"""Headless import, landmark skeleton construction, binding, and GLB export."""
import sys,json,bpy
from pathlib import Path
from mathutils import Vector

def distance_bind(mesh,rig):
    """Normalized four-bone proximity weights; works on disconnected meshes."""
    import numpy as np
    deform=[bone for bone in rig.data.bones if bone.use_deform and bone.name!='root']
    if not deform:raise RuntimeError('No deform bones were created')
    mesh.vertex_groups.clear()
    groups=[mesh.vertex_groups.new(name=bone.name) for bone in deform]
    start=np.array([rig.matrix_world@b.head_local for b in deform],dtype=np.float64)
    end=np.array([rig.matrix_world@b.tail_local for b in deform],dtype=np.float64)
    delta=end-start;length=np.maximum((delta*delta).sum(axis=1),1e-12)
    for offset in range(0,len(mesh.data.vertices),4096):
        vertices=list(mesh.data.vertices[offset:offset+4096])
        positions=np.array([mesh.matrix_world@v.co for v in vertices],dtype=np.float64)
        relative=positions[:,None,:]-start[None,:,:]
        projection=np.clip((relative*delta).sum(axis=2)/length,0,1)
        distance=((relative-projection[:,:,None]*delta)**2).sum(axis=2)
        count=min(4,len(deform));nearest=np.argsort(distance,axis=1)[:,:count]
        selected=np.take_along_axis(distance,nearest,axis=1)
        weights=1/np.maximum(selected,1e-10);weights/=weights.sum(axis=1,keepdims=True)
        for row,vertex in enumerate(vertices):
            for index,weight in zip(nearest[row],weights[row]):groups[int(index)].add([vertex.index],float(weight),'REPLACE')
    modifier=next((m for m in mesh.modifiers if m.type=='ARMATURE'),None) or mesh.modifiers.new('Creative Studio skin','ARMATURE')
    modifier.object=rig

def validate_weights(mesh,rig):
    deform={g.index for g in mesh.vertex_groups if g.name in rig.data.bones}
    return bool(mesh.data.vertices) and all(abs(sum(g.weight for g in v.groups if g.group in deform)-1)<.02 for v in mesh.data.vertices)

def load(source):
    bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
    ext=Path(source).suffix.lower()
    if ext in ('.glb','.gltf'):bpy.ops.import_scene.gltf(filepath=source)
    elif ext=='.fbx':bpy.ops.import_scene.fbx(filepath=source)
    elif ext=='.obj':bpy.ops.wm.obj_import(filepath=source)
    elif ext=='.stl':bpy.ops.wm.stl_import(filepath=source)
    elif ext=='.ply':bpy.ops.wm.ply_import(filepath=source)
    elif ext=='.blend':bpy.ops.wm.open_mainfile(filepath=source,load_ui=False,use_scripts=False)
    elif ext in ('.usd','.usda','.usdc','.usdz'):bpy.ops.wm.usd_import(filepath=source)
    elif ext=='.abc':bpy.ops.wm.alembic_import(filepath=source)
    else:raise ValueError('Unsupported model format')
    meshes=[o for o in bpy.context.scene.objects if o.type=='MESH']
    if not meshes:raise ValueError('No mesh found in this model')
    return meshes

def run(source,output,landmarks=None):
    meshes=load(source)
    if landmarks is not None:
        # model-viewer uses glTF Y-up; Blender imports glTF into Z-up coordinates.
        points={k:Vector((v[0],-v[2],v[1])) for k,v in landmarks.items()}
        pelvis=points['pelvis'];height=max(max(o.dimensions) for o in meshes)
        bpy.ops.object.select_all(action='DESELECT')
        arm=bpy.data.armatures.new('Landmark skeleton');rig=bpy.data.objects.new('Creative Studio rig',arm);bpy.context.collection.objects.link(rig);bpy.context.view_layer.objects.active=rig;rig.select_set(True)
        bpy.ops.object.mode_set(mode='EDIT');bones={}
        def bone(name,a,b,parent=None):
            item=arm.edit_bones.new(name);item.head=a;item.tail=b
            if (item.tail-item.head).length<height*0.001:raise ValueError('Joint points overlap: '+name)
            if parent:item.parent=bones[parent]
            bones[name]=item
        bone('root',pelvis,pelvis+Vector((0,0,max(height*.04,.001))))
        if 'chest' in points:
            bone('spine',pelvis,points['chest'],'root');bone('neck',points['chest'],points['neck'],'spine');bone('head',points['neck'],points['head'],'neck')
        for side in ('left','right'):
            p=side+'_'
            if p+'shoulder' in points:
                bone(p+'clavicle',points.get('chest',pelvis),points[p+'shoulder'],'spine' if 'spine' in bones else 'root')
                bone(p+'upper_arm',points[p+'shoulder'],points[p+'elbow'],p+'clavicle')
                bone(p+'forearm',points[p+'elbow'],points[p+'wrist'],p+'upper_arm')
                if p+'hand' in points:bone(p+'hand',points[p+'wrist'],points[p+'hand'],p+'forearm')
            if p+'hip' in points:
                bone(p+'hip',pelvis,points[p+'hip'],'root');bone(p+'thigh',points[p+'hip'],points[p+'knee'],p+'hip');bone(p+'shin',points[p+'knee'],points[p+'ankle'],p+'thigh')
                if p+'toe' in points:bone(p+'foot',points[p+'ankle'],points[p+'toe'],p+'shin')
        bpy.ops.object.mode_set(mode='OBJECT')
        # Preserve mesh appearance while replacing any old deform rig.
        for mesh in meshes:
            transform=mesh.matrix_world.copy();mesh.parent=None;mesh.matrix_world=transform
            for modifier in list(mesh.modifiers):
                if modifier.type=='ARMATURE':mesh.modifiers.remove(modifier)
            mesh.vertex_groups.clear()
        bpy.ops.object.select_all(action='DESELECT')
        for mesh in meshes:mesh.select_set(True)
        rig.select_set(True);bpy.context.view_layer.objects.active=rig
        try:bpy.ops.object.parent_set(type='ARMATURE_AUTO')
        except RuntimeError:pass
        fallback=[]
        for mesh in meshes:
            if not validate_weights(mesh,rig):distance_bind(mesh,rig);fallback.append(mesh.name)
        if not all(validate_weights(mesh,rig) for mesh in meshes):raise RuntimeError('Skin weights failed normalization validation')
        if fallback:print('BINDING_METHOD=distance fallback; review deformation in your animation editor')
        else:print('BINDING_METHOD=automatic heat weights')
        for obj in list(bpy.context.scene.objects):
            if obj.type=='ARMATURE' and obj!=rig:bpy.data.objects.remove(obj,do_unlink=True)
        print('RIG_BONES='+str(len(arm.bones)))
    bpy.ops.export_scene.gltf(filepath=output,export_format='GLB',export_animations=True,export_skins=True)
    if not Path(output).is_file():raise RuntimeError('Export failed')

if __name__=='__main__':
    args=sys.argv[sys.argv.index('--')+1:];run(args[0],args[1],json.loads(Path(args[2]).read_text()) if len(args)>2 else None)

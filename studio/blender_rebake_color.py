"""Bake the generator's base color onto a Hi3D mesh in the same coordinate frame."""
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_landmark_rig import load


def bake(source, refined, output):
    donors = load(source)
    existing = set(bpy.context.scene.objects)
    bpy.ops.import_scene.gltf(filepath=refined)
    targets = [obj for obj in bpy.context.scene.objects if obj not in existing and obj.type == 'MESH']
    if not targets:
        raise ValueError('Hi3D output contains no mesh.')

    bpy.ops.object.select_all(action='DESELECT')
    for obj in targets:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = targets[0]
    if len(targets) > 1:
        bpy.ops.object.join()
    target = bpy.context.object
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)

    # Emission baking captures albedo without introducing lighting or gloss.
    for material in {m for obj in donors for m in obj.data.materials if m}:
        material.use_nodes = True
        tree = material.node_tree
        shader = next((n for n in tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
        output_node = next((n for n in tree.nodes if n.type == 'OUTPUT_MATERIAL' and n.is_active_output), None)
        if shader is None or output_node is None:
            continue
        color = shader.inputs['Base Color']
        emission = tree.nodes.new('ShaderNodeEmission')
        emission.inputs['Color'].default_value = color.default_value
        if color.is_linked:
            tree.links.new(color.links[0].from_socket, emission.inputs['Color'])
        tree.links.new(emission.outputs[0], output_node.inputs['Surface'])

    target.data.materials.clear()
    material = bpy.data.materials.new('Original generator baked color')
    material.use_nodes = True
    target.data.materials.append(material)
    for face in target.data.polygons:
        face.material_index = 0
    image = bpy.data.images.new('Original generator color', width=2048, height=2048, alpha=False)
    texture = material.node_tree.nodes.new('ShaderNodeTexImage')
    texture.image = image
    material.node_tree.nodes.active = texture
    while target.data.uv_layers:
        target.data.uv_layers.remove(target.data.uv_layers[0])
    target.data.uv_layers.new(name='Rebaked color UV')
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(island_margin=.003)
    bpy.ops.object.mode_set(mode='OBJECT')
    for obj in donors:
        obj.select_set(True)
    target.select_set(True)
    bpy.context.view_layer.objects.active = target
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 1
    extent = max(target.dimensions)
    if not math.isfinite(extent) or extent <= 0:
        raise ValueError('The refined mesh has invalid dimensions.')
    bpy.ops.object.bake(type='EMIT', use_selected_to_active=True, margin=12,
                        cage_extrusion=extent*.045, max_ray_distance=extent*.095)
    # An empty bake is meaningless even if Blender returned a success code.
    from array import array
    pixels = array('f', [0]) * len(image.pixels)
    image.pixels.foreach_get(pixels)
    if max(pixels[::4]) + max(pixels[1::4]) + max(pixels[2::4]) < .001:
        raise ValueError('The refined mesh could not be matched to a visible source texture.')
    image.pack()
    shader = next(n for n in material.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    material.node_tree.links.new(texture.outputs['Color'], shader.inputs['Base Color'])
    shader.inputs['Metallic'].default_value = 0
    shader.inputs['Roughness'].default_value = .75
    bpy.ops.object.select_all(action='DESELECT')
    target.select_set(True)
    bpy.ops.export_scene.gltf(filepath=output, export_format='GLB', use_selection=True)


if __name__ == '__main__':
    bake(*sys.argv[sys.argv.index('--')+1:])

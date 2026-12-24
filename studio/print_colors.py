"""Bake supported Blender base/vertex/texture colors to a bounded 3MF palette.

Core base materials are face colors, not PBR textures or slicer filament assignments.
GLB remains the format for preserving the original texture images exactly.
"""
from array import array

def srgb(value):
    value=max(0,min(1,float(value)))
    return 12.92*value if value<=.0031308 else 1.055*value**(1/2.4)-.055

def triangle_color(mesh,triangle,cache):
    material=mesh.materials[triangle.material_index] if triangle.material_index<len(mesh.materials) else None
    color=list(material.diffuse_color[:3]) if material else [.8,.8,.8]
    image=None
    if material and material.use_nodes:
        shader=next((n for n in material.node_tree.nodes if n.type=='BSDF_PRINCIPLED'),None)
        if shader:
            socket=shader.inputs.get('Base Color');color=list(socket.default_value[:3])
            if socket.is_linked:
                linked=socket.links[0].from_node
                if linked.type=='TEX_IMAGE':image=linked.image
    attribute=mesh.color_attributes.active_color
    if attribute:
        samples=[attribute.data[loop if attribute.domain=='CORNER' else mesh.loops[loop].vertex_index].color[:3] for loop in triangle.loops]
        color=[color[c]*sum(sample[c] for sample in samples)/3 for c in range(3)]
    if image and mesh.uv_layers.active and image.size[0] and image.size[1]:
        if image.name not in cache:
            pixels=array('f',[0])*len(image.pixels);image.pixels.foreach_get(pixels);cache[image.name]=(pixels,int(image.size[0]),int(image.size[1]),image.channels)
        pixels,width,height,channels=cache[image.name];samples=[]
        for loop in triangle.loops:
            uv=mesh.uv_layers.active.data[loop].uv;x=int((uv.x%1)*width)%width;y=int((uv.y%1)*height)%height;offset=(y*width+x)*channels
            samples.append(pixels[offset:offset+3])
        color=[color[c]*sum(sample[c] for sample in samples)/3 for c in range(3)]
    # A 12-bit palette bounds memory/file size even for noisy AI textures.
    rgb=[round(srgb(c)*15)*17 for c in color]
    return '#'+''.join(f'{channel:02X}' for channel in rgb)+'FF'

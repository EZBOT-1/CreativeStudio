"""Resolve built-in ComfyUI outputs and prepare a separate print export."""
from pathlib import Path

def find_model(outputs, output_root):
    root=Path(output_root).resolve()
    def walk(value):
        if isinstance(value,dict):
            if isinstance(value.get('filename'),str):
                yield root / value.get('subfolder','') / value['filename']
            for item in value.values(): yield from walk(item)
        elif isinstance(value,list):
            for item in value: yield from walk(item)
        elif isinstance(value,str) and value.lower().endswith(('.glb','.gltf','.obj','.stl','.ply')):
            candidate=Path(value)
            yield candidate if candidate.is_absolute() else root/candidate
    for candidate in walk(outputs):
        path=candidate.resolve()
        if path.is_relative_to(root) and path.is_file() and path.suffix.lower() in {'.glb','.gltf','.obj','.stl','.ply'}:
            return path
    return None

def prepare_print(source):
    import trimesh
    asset=trimesh.load(str(source),force='scene')
    mesh=asset.to_mesh() if isinstance(asset,trimesh.Scene) else asset
    mesh.process(validate=True)
    trimesh.repair.fix_normals(mesh)
    trimesh.repair.fill_holes(mesh)
    if not mesh.is_watertight:
        raise RuntimeError('The mesh is not watertight after basic repair. It needs inspection before printing; the original model is preserved.')
    extent=float(max(mesh.extents))
    if extent<=0: raise RuntimeError('The model has no usable dimensions.')
    mesh.apply_scale(100.0/extent)
    target=Path(source).with_name(Path(source).stem+'-print-100mm.stl')
    mesh.export(str(target))
    return target,'STL prepared at 100 mm maximum dimension. Inspect wall thickness and supports in your slicer.'

def is_box_mesh(source):
    """Recognize a GLB containing only the eight corners of a bounding box."""
    import json, math, struct

    with Path(source).open('rb') as stream:
        header=stream.read(20)
        if len(header)!=20:return False
        magic,version,_,size,kind=struct.unpack('<4sIIII',header)
        if (magic,version,kind)!=(b'glTF',2,0x4E4F534A) or size>4_000_000:return False
        document=json.loads(stream.read(size))
        binary_header=stream.read(8)
        if len(binary_header)!=8:return False
        binary_size,binary_kind=struct.unpack('<II',binary_header)
        if binary_kind!=0x004E4942:return False
        binary_start=stream.tell()
        primitives=[part for mesh in document['meshes'] for part in mesh['primitives']]
        if len(primitives)!=1:return False
        part=primitives[0]
        if part.get('mode',4)!=4:return False
        accessors=document['accessors']
        points=accessors[part['attributes']['POSITION']]
        count=points['count']
        indices=accessors[part['indices']]['count'] if 'indices' in part else count
        if not 8<=count<=36 or indices!=36 or points['componentType']!=5126 or points['type']!='VEC3' or points.get('sparse'):
            return False
        view=document['bufferViews'][points['bufferView']]
        start=view.get('byteOffset',0)+points.get('byteOffset',0)
        stride=view.get('byteStride',12)
        if view.get('buffer',0)!=0 or stride<12 or start<0 or start+stride*(count-1)+12>binary_size:return False
        vertices=[]
        for index in range(count):
            stream.seek(binary_start+start+index*stride)
            point=stream.read(12)
            if len(point)!=12:return False
            vertices.append(struct.unpack('<3f',point))
    if not all(math.isfinite(value) for point in vertices for value in point):return False
    axes=[(min(axis),max(axis)) for axis in zip(*vertices)]
    if any(low==high for low,high in axes):return False
    corners=set()
    for point in vertices:
        if any(value not in axis for value,axis in zip(point,axes)):return False
        corners.add(tuple(value==axis[1] for value,axis in zip(point,axes)))
    return len(corners)==8

if __name__ == '__main__':
    import sys,json
    output,note=prepare_print(sys.argv[1])
    print(json.dumps({'path':str(output),'note':note}))

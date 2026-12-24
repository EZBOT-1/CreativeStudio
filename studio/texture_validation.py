"""Validate the texture actually referenced by a GLB without treating dark RGB as a hole."""
import io
import json
import math
import struct
from pathlib import Path

from PIL import Image, ImageChops

from mesh_output import glb_document


class TextureValidationError(RuntimeError):
    pass


def inspect(path, *, geometry_only=False):
    path = Path(path)
    result = {'file': path.name, 'errors': [], 'warnings': [], 'base_color_images': []}
    errors, warnings = result['errors'], result['warnings']
    try:
        document = glb_document(path)
        if not document:
            raise ValueError('Invalid GLB header or JSON.')
        with path.open('rb') as stream:
            stream.seek(8)
            total, json_size = struct.unpack('<II',stream.read(8))
            if total != path.stat().st_size:
                raise ValueError('Truncated GLB.')
            stream.seek(20 + json_size)
            bin_length, bin_kind = struct.unpack('<II',stream.read(8))
            binary = stream.tell()
            if bin_kind != 0x004E4942 or binary + bin_length > total:
                raise ValueError('Missing or truncated GLB binary buffer.')

            def item(collection, index):
                items = document.get(collection, [])
                if type(index) is not int or not 0 <= index < len(items):
                    raise ValueError(f'Invalid {collection} assignment.')
                return items[index]

            def bounds(view_index):
                view = item('bufferViews', view_index)
                offset, length = view.get('byteOffset',0), view['byteLength']
                if view.get('buffer',0) != 0 or offset < 0 or length < 1 or offset+length > bin_length:
                    raise ValueError('A GLB buffer view points outside the embedded buffer.')
                return view, offset, length

            images = {}
            base_colors = set()

            def image_info(index, base_color):
                if index not in images:
                    descriptor = item('images', index)
                    _, offset, length = bounds(descriptor.get('bufferView'))
                    if length > 128*1024*1024:
                        raise ValueError('An embedded texture exceeds the inspection limit.')
                    stream.seek(binary+offset)
                    data = stream.read(length)
                    with Image.open(io.BytesIO(data)) as image:
                        image.verify()
                    with Image.open(io.BytesIO(data)) as image:
                        rgba = image.convert('RGBA')
                        rgb = ImageChops.lighter(ImageChops.lighter(*rgba.split()[:2]),rgba.getchannel('B'))
                        images[index] = {'image': index, 'width': rgba.width, 'height': rgba.height,
                                         'near_black_fraction': round(sum(rgb.histogram()[:8])/(rgba.width*rgba.height),6),
                                         'alpha_range': rgba.getchannel('A').getextrema()}
                if base_color and index not in base_colors:
                    base_colors.add(index)
                    result['base_color_images'].append(images[index])
                return images[index]

            scanned = set()
            def coordinates(index, expected):
                if index in scanned:
                    return
                accessor = item('accessors', index)
                if accessor.get('type') != expected or accessor['count'] < 1:
                    raise ValueError(f'Missing or invalid {expected} mesh coordinates.')
                if accessor.get('componentType') != 5126:
                    warnings.append(f'{expected} coordinates use quantization; floating-point inspection skipped.')
                    return
                view, offset, length = bounds(accessor.get('bufferView'))
                components = 2 if expected == 'VEC2' else 3
                size = components * 4
                stride = view.get('byteStride', size)
                start = accessor.get('byteOffset',0)
                count = accessor['count']
                if stride < size or start < 0 or start+(count-1)*stride+size > length:
                    raise ValueError(f'{expected} mesh coordinates extend beyond their buffer.')
                unpack = struct.Struct('<'+'f'*components)
                span = max(1, 1024*1024 // stride)
                low, high = math.inf, -math.inf
                first_uv = None
                different_u = different_v = False
                for first in range(0,count,span):
                    batch = min(span,count-first)
                    stream.seek(binary+offset+start+first*stride)
                    block = stream.read((batch-1)*stride+size)
                    values = unpack.iter_unpack(block) if stride==size else (
                        unpack.unpack_from(block,i*stride) for i in range(batch))
                    for value in values:
                        if expected=='VEC2':
                            low, high = min(*value,low),max(*value,high)
                            if first_uv is None:
                                first_uv = value
                            different_u |= value[0] != first_uv[0]
                            different_v |= value[1] != first_uv[1]
                        if not all(map(math.isfinite,value)):
                            raise ValueError(f'{expected} mesh coordinates contain NaN or infinity.')
                scanned.add(index)
                if expected=='VEC2':
                    if not different_u or not different_v:
                        raise ValueError('The UV coordinates collapse along one or both atlas axes.')
                    if low < -.001 or high > 1.001:
                        warnings.append('UV coordinates extend outside the atlas; check intentional UV wrapping.')

            for mesh in document.get('meshes',[]):
                for primitive in mesh.get('primitives',[]):
                    material = item('materials', primitive.get('material')) if 'material' in primitive else {}
                    pbr = material.get('pbrMetallicRoughness', {})
                    attributes = primitive.get('attributes', {})
                    coordinates(attributes.get('POSITION'), 'VEC3')
                    if geometry_only:
                        coordinates(attributes.get('TEXCOORD_0'), 'VEC2')
                        continue
                    if 'NORMAL' in attributes:
                        coordinates(attributes['NORMAL'], 'VEC3')
                    if 'COLOR_0' in attributes and 'baseColorTexture' in pbr:
                        warnings.append('Vertex colors multiply the embedded base color in glTF.')
                    for texture in ('baseColorTexture','metallicRoughnessTexture','normalTexture','occlusionTexture','emissiveTexture'):
                        entry = pbr.get(texture) if texture in ('baseColorTexture','metallicRoughnessTexture') else material.get(texture)
                        if entry is None:
                            continue
                        uv_set = entry.get('extensions',{}).get('KHR_texture_transform',{}).get('texCoord',entry.get('texCoord',0))
                        coordinates(attributes.get('TEXCOORD_'+str(uv_set)), 'VEC2')
                        binding = item('textures', entry.get('index'))
                        source = binding.get('extensions',{}).get('EXT_texture_webp',{}).get('source',binding.get('source'))
                        info = image_info(source,texture=='baseColorTexture')
                        if texture=='baseColorTexture' and material.get('alphaMode','OPAQUE')!='OPAQUE' and info['alpha_range'][1]==0:
                            raise ValueError('The base-color map is completely transparent.')
                    factor = pbr.get('baseColorFactor',[1,1,1,1])
                    if 'baseColorTexture' in pbr and factor[:3]!=[1,1,1]:
                        warnings.append('A base-color multiplier changes the appearance of the baked map.')
            if not geometry_only and not base_colors:
                errors.append('No embedded base-color image is bound to a mesh surface.')
            elif any(i['near_black_fraction']>=.95 for i in result['base_color_images']):
                warnings.append('Most atlas pixels are dark. Inspect the unlit model; this statistic includes unused UV space.')
    except (OSError, ValueError, TypeError, KeyError, IndexError, OverflowError, struct.error, Image.DecompressionBombError) as error:
        errors.append(str(error))
    result['warnings'] = list(dict.fromkeys(warnings))
    return result


def validate(path, diagnostic_path=None, *, engine=None, stage=None):
    report = inspect(path)
    report.update(engine=engine, stage=stage)
    if diagnostic_path:
        destination = Path(diagnostic_path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(report,indent=2),encoding='utf-8')
    if report['errors']:
        raise TextureValidationError('Texture export validation failed: ' + ' '.join(report['errors']))
    return report

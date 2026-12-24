"""Non-destructive, conservative SUPRA-Tex staging in glTF's +Y-up/+Z-front frame."""
from dataclasses import dataclass
import math
from pathlib import Path

from job_control import Cancelled
from mesh_output import glb_document, write_glb_document


@dataclass(frozen=True)
class Orientation:
    matrix: tuple | None = None
    inverse: tuple | None = None
    reason: str = 'Existing orientation retained'


def _dot(a, b):
    return sum(x*y for x,y in zip(a,b))


def _numbers(v, size):
    if not isinstance(v,list) or len(v)!=size or any(type(x) not in (float,int) or not math.isfinite(x) or abs(x)>1e9 for x in v):
        raise ValueError('Invalid GLB orientation data')
    return v


def plan(path):
    """Only normalize static, single-root meshes with unambiguous authored axes."""
    doc=glb_document(path)
    try:
        if doc.get('animations') or doc.get('skins') or len(doc['scenes'])!=1:
            return Orientation(reason='Existing orientation retained (complex scene)')
        scene=doc['scenes'][0]
        if scene.get('extras',{}).get('creative_studio_frame')=='3mf-z-up-to-gltf-y-up':
            return Orientation(reason='Slicer placement preserved after 3MF to GLB conversion')
        if len(scene['nodes'])!=1:
            return Orientation(reason='Existing orientation retained (multiple scene roots)')
        node=doc['nodes'][scene['nodes'][0]]
        if node.get('children') or node.get('extensions'):
            return Orientation(reason='Existing orientation retained (nested or extended scene)')
        if 'matrix' in node:
            m=_numbers(node['matrix'],16)
            if any(abs(m[k])>1e-7 for k in (3,7,11)) or abs(m[15]-1)>1e-7:
                return Orientation(reason='Existing orientation retained (non-affine root)')
            cols=[m[k:k+3] for k in (0,4,8)]; t=m[12:15]
        else:
            t=_numbers(node.get('translation',[0,0,0]),3)
            x,y,z,w=_numbers(node.get('rotation',[0,0,0,1]),4)
            norm=math.sqrt(x*x+y*y+z*z+w*w)
            if abs(norm-1)>1e-4: return Orientation(reason='Existing orientation retained (invalid rotation)')
            x,y,z,w=(q/norm for q in (x,y,z,w))
            cols=[[1-2*(y*y+z*z),2*(x*y+w*z),2*(x*z-w*y)],
                  [2*(x*y-w*z),1-2*(x*x+z*z),2*(y*z+w*x)],
                  [2*(x*z+w*y),2*(y*z-w*x),1-2*(x*x+y*y)]]
            scale=_numbers(node.get('scale',[1,1,1]),3)
            if any(s<=0 for s in scale):return Orientation(reason='Existing orientation retained (mirrored or degenerate root)')
            cols=[[v*s for v in col] for col,s in zip(cols,scale)]
        lengths=[math.sqrt(_dot(c,c)) for c in cols]
        if min(lengths)<1e-7:return Orientation(reason='Existing orientation retained (degenerate root)')
        axes=[[x/length for x in col] for col,length in zip(cols,lengths)]
        a,b,c=axes
        determinant=_dot(a,(b[1]*c[2]-b[2]*c[1],b[2]*c[0]-b[0]*c[2],b[0]*c[1]-b[1]*c[0]))
        if abs(determinant-1)>1e-6 or any(abs(_dot(a,b))>1e-6 for a,b in ((a,b),(b,c),(c,a))):
            return Orientation(reason='Existing orientation retained (mirrored or sheared root)')
        mins=[]
        for p in doc['meshes'][node['mesh']]['primitives']:
            if p.get('targets') or p.get('mode',4)!=4: return Orientation(reason='Existing orientation retained (non-static triangles)')
            accessor=doc['accessors'][p['attributes']['POSITION']]
            if accessor.get('type')!='VEC3': return Orientation(reason='Existing orientation retained (invalid bounds)')
            mins.append(_numbers(accessor['min'],3)[1])
        bottom=min(mins)*lengths[1]
        if not math.isfinite(bottom) or abs(bottom)>1e12: return Orientation(reason='Existing orientation retained (invalid bounds)')
        # Suppress tiny numerical noise, but retain authored scale. Rotation is
        # the transpose of the authored orientation, not a mesh-shape guess.
        r=[list(col) for col in zip(*axes)]
        vertical=[0,-bottom,0]
        shift=tuple(v-_dot(row,t) for v,row in zip(vertical,axes))
        restore=tuple(t[i]-_dot(r[i],vertical) for i in range(3))
        if all(abs(x-y)<1e-8 for x,y in zip(sum(r,[])+list(shift),[1,0,0,0,1,0,0,0,1,0,0,0])):
            return Orientation(reason='Already upright and grounded; authored front retained')
        flatten=lambda cols,shift:tuple(x for col in cols+[list(shift)] for x in col+[0])[:-1]+(1,)
        return Orientation(flatten(r,shift),flatten(axes,restore),'Temporary copy normalized: +Y up, grounded, authored +Z front')
    except (AttributeError,IndexError,KeyError,TypeError,ValueError,OverflowError):
        return Orientation(reason='Existing orientation retained (no reliable authored axes)')


def transform(source, dest, matrix, event):
    if event.is_set():raise Cancelled()
    doc=glb_document(source)
    if not doc or not doc.get('scenes') or Path(source).resolve()==Path(dest).resolve():
        raise ValueError('Choose a GLB with a scene and a separate texture staging path.')
    nodes=doc['nodes']
    for scene in doc['scenes']:
        children=scene.get('nodes')
        if children:
            scene['nodes']=[len(nodes)]
            nodes.append({'name':'Creative Studio texture orientation','children':children,'matrix':list(matrix)})
    return write_glb_document(source,dest,doc,cancel=event)


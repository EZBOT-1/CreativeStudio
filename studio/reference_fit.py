"""Conservative quarter-turn alignment for untransformed TripoSplat meshes."""
from pathlib import Path
import struct

def best_side(mesh,photo):
    from PIL import Image,ImageChops,ImageFilter
    from mesh_output import glb_document
    data=glb_document(mesh)
    nodes=data.get('nodes',[])
    if len(nodes)!=1 or any(k in nodes[0] for k in ('rotation','matrix','scale')):return 0,{}
    primitive=data['meshes'][0]['primitives'][0]
    pos=data['accessors'][primitive['attributes']['POSITION']]
    view=data['bufferViews'][pos['bufferView']]
    if pos.get('componentType')!=5126 or pos['type']!='VEC3' or view.get('byteStride',12)!=12 or view.get('buffer',0)!=0:return 0,{}
    with Image.open(photo) as im:
        if 'A' not in im.getbands():return 0,{}
        alpha=im.getchannel('A').point(lambda p:255 if p>128 else 0)
        if alpha.getextrema()!=(0,255):return 0,{}
    def frame(im):
        im=im.crop(im.getbbox())
        im.thumbnail((150,150))
        target=Image.new('L',(160,160))
        target.paste(im,((160-im.width)//2,(160-im.height)//2))
        return target.point(lambda p:255 if p>100 else 0)
    with Path(mesh).open('rb') as f:
        f.seek(12)
        n=struct.unpack('<I',f.read(4))[0]
        f.seek(28+n+view.get('byteOffset',0)+pos.get('byteOffset',0))
        count=pos['count']
        if not 1000<=count<=16000000:return 0,{}
        step=max(1,count//160000)
        points=[]
        while count:
            size=min(count,65536)
            points.extend(list(struct.iter_unpack('<fff',f.read(size*12)))[::step])
            count-=size
    xs,ys,zs=zip(*points)
    center=[(min(a)+max(a))/2 for a in (xs,ys,zs)]
    scale=480/max(max(a)-min(a) for a in (xs,ys,zs))
    ref=frame(alpha)
    scores={}
    for yaw,index,sign in [(0,0,1),(90,2,1),(-90,2,-1),(180,0,-1)]:
        im=Image.new('L',(500,500))
        pixels=im.load()
        for point in points:
            pixels[int(250+sign*(point[index]-center[index])*scale),int(250-(point[1]-center[1])*scale)]=255
        mask=frame(im.filter(ImageFilter.MaxFilter(5)))
        scores[yaw]=ImageChops.darker(mask,ref).histogram()[255]/max(1,ImageChops.lighter(mask,ref).histogram()[255])
    a,b=sorted(scores,key=scores.get,reverse=True)[:2]
    confident=scores[a]>=.72 and scores[a]-scores[b]>.08 and scores[a]-scores[0]>.15
    return a if confident else 0,scores

def worker_error(result):
    lines=[s.strip() for s in (result.stderr+'\n'+result.stdout).splitlines() if s.strip() and 'registered RAM' not in s and 'Memory retained for safety' not in s]
    for line in reversed(lines):
        if 'GenerationError(message=' in line:
            return line.split('GenerationError(message=',1)[1].split(', task_index=',1)[0].strip("'\"")[:1000]
    return next((line for line in reversed(lines) if 'Error:' in line),('\n'.join(lines)[-800:] or 'Worker exited with code '+str(result.returncode)))

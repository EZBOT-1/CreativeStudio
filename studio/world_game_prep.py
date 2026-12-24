"""Conservative static GLB game asset preparation; no render or source mutation."""
import json
import math
import os
from pathlib import Path
import shutil
import stat
import struct
import subprocess
import sys
import tempfile

OUTPUTS=('visual-original.glb','visual-lod.glb','collision-proxies.glb','engine-prep.blend','export-manifest.json')


def validate_static_glb(path):
    path=Path(path)
    info=path.lstat()
    if not stat.S_ISREG(info.st_mode) or getattr(info,'st_file_attributes',0)&0x400 or path.resolve()!=path:
        raise ValueError('Choose a regular self-contained GLB file, not a link.')
    if path.suffix.lower()!='.glb' or info.st_size>160*1024**2:
        raise ValueError('Static engine prep accepts a self-contained GLB up to 160 MB.')
    with path.open('rb') as f:
        header=f.read(20)
        if len(header)<20:
            raise ValueError('Invalid GLB header.')
        magic,version,size,n,kind=struct.unpack('<4sIIII',header)
        if (magic,version,kind)!=(b'glTF',2,0x4e4f534a) or size!=info.st_size or not 2<=n<=min(8*1024**2,size-20):
            raise ValueError('Invalid or oversize GLB metadata.')
        gltf=json.loads(f.read(n))
    if not isinstance(gltf,dict) or gltf.get('skins') or gltf.get('animations'):
        raise ValueError('Use a static, non-skinned scene.')
    pending=[gltf]
    while pending:
        a=pending.pop()
        if isinstance(a,dict):
            if 'uri' in a:
                raise ValueError('Use a self-contained GLB without URI references.')
            pending.extend(a.values())
        elif isinstance(a,list):
            pending.extend(a)
    meshes=gltf.get('meshes',[]);nodes=gltf.get('nodes',[]);accessors=gltf.get('accessors',[])
    if not isinstance(meshes,list) or not meshes or not isinstance(nodes,list) or not isinstance(accessors,list) or len(nodes)>1500:
        raise ValueError('Choose a mesh scene with at most 1500 nodes.')
    totals=[]
    def count(index):
        if type(index) is not int or not 0<=index<len(accessors) or not isinstance(accessors[index],dict):
            raise ValueError('Invalid GLB accessor.')
        n=accessors[index].get('count')
        if type(n) is not int or n<1 or n>6_000_000:
            raise ValueError('Invalid GLB geometry count.')
        return n
    for mesh in meshes:
        if not isinstance(mesh,dict) or not isinstance(mesh.get('primitives'),list) or mesh.get('weights'):
            raise ValueError('Static mesh geometry is required.')
        vertices=triangles=0
        for p in mesh['primitives']:
            if not isinstance(p,dict) or p.get('mode',4)!=4 or p.get('targets'):
                raise ValueError('Choose triangle meshes without morph targets.')
            attrib=p.get('attributes')
            if not isinstance(attrib,dict):
                raise ValueError('Invalid GLB attributes.')
            v=count(attrib.get('POSITION'))
            indices=count(p['indices']) if 'indices' in p else v
            if indices%3:
                raise ValueError('Invalid triangle list.')
            vertices+=v;triangles+=indices//3
        totals.append((vertices,triangles))
    v=t=0
    for node in nodes:
        if not isinstance(node,dict):
            raise ValueError('Invalid GLB node.')
        if 'mesh' not in node:continue
        i=node['mesh']
        if type(i) is not int or not 0<=i<len(totals):
            raise ValueError('Invalid GLB mesh index.')
        a,b=totals[i];v+=a;t+=b
    if v>3_000_000 or t>2_000_000 or not t:
        raise ValueError('Choose a static world under 3M vertices and 2M triangles.')
    return {'vertices_upper':v,'triangles_upper':t}


def prepare(blender, source, output, lod_ratio=.45):
    source=Path(source).absolute();output=Path(output).resolve()
    if not output.is_dir() or any((output/p).exists() for p in OUTPUTS):
        raise ValueError('Choose a new engine prep output folder.')
    if isinstance(lod_ratio,bool) or not isinstance(lod_ratio,(int,float)) or not math.isfinite(lod_ratio) or not .1<=lod_ratio<=.85:
        raise ValueError('Choose a LOD triangle fraction from 0.10 to 0.85.')
    validate_static_glb(source)
    with tempfile.TemporaryDirectory(prefix='.engine-prepare-',dir=output) as d:
        temp=Path(d)
        original=temp/OUTPUTS[0]
        src_info=source.stat()
        identity=lambda info:(info.st_dev,info.st_ino,info.st_size,info.st_mtime_ns)
        with source.open('rb') as reader,original.open('xb') as writer:
            opened=os.fstat(reader.fileno())
            if identity(opened)!=identity(src_info):
                raise ValueError('The input GLB changed before preparation.')
            shutil.copyfileobj(reader,writer)
            if identity(os.fstat(reader.fileno()))!=identity(opened):
                raise ValueError('The input GLB changed during preparation.')
        after=source.stat()
        if identity(after)!=identity(src_info):
            raise ValueError('The input GLB changed during preparation.')
        validate_static_glb(original)
        req=temp/'request.json'
        req.write_text(json.dumps({'source':str(original),'out':str(temp),'name':source.name,'ratio':lod_ratio}),encoding='utf8')
        worker=(Path(sys.executable) if getattr(sys,'frozen',False) else Path(__file__)).with_name('world_game_worker.py')
        with (output/'generation.log').open('w',encoding='utf8') as log:
            result=subprocess.run([str(blender),'-b','--factory-startup','-t','2','--disable-autoexec',
                   '--python-exit-code','13','--python',str(worker),'--',str(req)],stdout=log,stderr=subprocess.STDOUT,
                   timeout=600,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if result.returncode or any(not (temp/f).is_file() for f in OUTPUTS):
            raise ValueError('Blender could not prepare this scene. See generation.log.')
        for f in OUTPUTS[1:3]:
            validate_static_glb(temp/f)
        report=json.loads((temp/OUTPUTS[-1]).read_text(encoding='utf8'))
        for filename in OUTPUTS:
            with (temp/filename).open('rb') as src,(output/filename).open('xb') as dest:shutil.copyfileobj(src,dest)
        return report

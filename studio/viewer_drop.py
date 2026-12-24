"""Strict single-file desktop Viewer import; the separate native Browse is unchanged."""
import base64
import binascii
import gzip
import io
import json
import math
from pathlib import Path, PurePosixPath
import re
import struct
import zipfile
from xml.etree import ElementTree

LIMIT=100_000_000
MODEL={'.glb','.gltf','.obj','.stl','.ply','.fbx','.3mf','.splat','.spz'}
HELP="Drop one GLB, embedded glTF, OBJ, STL, PLY, binary FBX, 3MF, SPLAT or SPZ under 100 MB."
CONVERT={'.gltf','.obj','.stl','.ply','.fbx','.3mf'}
_DATA=re.compile(r'data:(?:application/(?:octet-stream|gltf-buffer)|image/(?:png|jpeg|webp));base64,[A-Za-z0-9+/]+={0,2}',re.ASCII)
_EXTERNAL_DECODERS={'KHR_draco_mesh_compression','EXT_meshopt_compression','KHR_texture_basisu'}


def decode(name,payload):
    ext=Path(name).suffix.lower() if isinstance(name,str) and len(name)<=260 else ''
    if ext not in MODEL or not isinstance(payload,str) or len(payload)>134_000_000:
        raise ValueError(HELP)
    header,comma,content=payload.partition(',')
    if not comma or not re.fullmatch(r'data:[a-zA-Z0-9.+/-]*;base64',header):
        raise ValueError("Could not read this file. "+HELP)
    try:
        data=base64.b64decode(content,validate=True)
    except (binascii.Error,ValueError):
        raise ValueError("Could not read the dropped file.") from None
    if not 0<len(data)<=LIMIT:
        raise ValueError(HELP)
    label=Path(name.replace('\\','/')).name
    return ext,data,label


def gltf_scene(data,binary=False,check_remote_decoders=True):
    try:
        if binary:
            if len(data)<20:
                raise ValueError
            magic,version,size,length,kind=struct.unpack_from('<4sIIII',data)
            if (magic,version,size,kind)!=(b'glTF',2,len(data),0x4E4F534A) or length%4 or length>size-20:
                raise ValueError
            doc=json.loads(data[20:20+length].decode('utf-8'))
            offset=20+length
            while offset<size:
                if size-offset<8:
                    raise ValueError
                length,_=struct.unpack_from('<II',data,offset)
                offset+=8+length
                if length%4 or offset>size:
                    raise ValueError
        else:
            doc=json.loads(data.decode('utf-8-sig'))
        if not isinstance(doc,dict) or doc.get('asset',{}).get('version')!='2.0' or not isinstance(doc.get('meshes'),list) or not doc['meshes']:
            raise ValueError
    except (UnicodeError,ValueError,TypeError,AttributeError,RecursionError,struct.error):
        raise ValueError("This is not a valid glTF 2.0 mesh file.") from None
    pending=[doc]
    while pending:
        node=pending.pop()
        if isinstance(node,dict):
            for key,value in node.items():
                if key.casefold() in ("uri","url"):
                    if not isinstance(value,str) or not _DATA.fullmatch(value):
                        raise ValueError("The model links external assets. Export it as a self-contained GLB or use Browse for local sidecars.")
                elif isinstance(value,(dict,list)):
                    pending.append(value)
        elif isinstance(node,list):
            pending.extend(row for row in node if isinstance(row,(dict,list)))
    used=doc.get('extensionsUsed',[])
    if check_remote_decoders and isinstance(used,list) and any(isinstance(ext,str) and ext in _EXTERNAL_DECODERS for ext in used):
        raise ValueError("Use a GLB without Draco, Meshopt or Basis/KTX2 compression for this local drop route.")
    return doc


def _obj(data):
    try:
        lines=data.decode('utf-8-sig').splitlines()
    except UnicodeError:
        raise ValueError("Export the OBJ as standard UTF-8 geometry.") from None
    # Deliberately do not dereference .mtl or any other path via OBJ.
    allowed={'v','vn','vt','f','p','l','vp','o','g','s','usemtl'}
    out=[]
    for line in lines:
        line=line.split('#',1)[0].strip()
        if not line:
            continue
        if '\\' in line or '\0' in line:
            raise ValueError("This OBJ contains unsupported line continuations.")
        opcode=line.split(None,1)[0].lower()
        if opcode=='mtllib':
            continue
        if opcode not in allowed:
            raise ValueError("This OBJ contains unsupported external or free-form commands.")
        out.append(line)
    if not any(line.startswith(('f ','f\t')) for line in out):
        raise ValueError("The OBJ must contain polygon geometry.")
    return ('\n'.join(out)+'\n').encode('utf-8')


def _ply(data):
    prefix=data[:65536]
    split=re.search(br'(?m)^end_header\r?\n',prefix)
    if not split or not re.match(br'^ply\r?\nformat (ascii|binary_little_endian|binary_big_endian) 1\.0\r?\n',prefix):
        raise ValueError("Choose a valid PLY model.")
    header=prefix[:split.start()]
    vertices=re.search(br'(?m)^element vertex ([0-9]{1,8})\r?$',header)
    if not vertices or not 0<int(vertices[1])<=5_000_000:
        raise ValueError("The PLY has no vertices or exceeds the Viewer limit.")
    if all(field in header for field in (b'f_dc_0',b'scale_0',b'rot_0',b'opacity')) or (
            all(field in header for field in (b'packed_position',b'packed_rotation',b'packed_scale'))):
        if b'format binary_little_endian' not in header or int(vertices[1])>2_000_000 or len(data)<=split.end():
            raise ValueError("Use binary little-endian Gaussian PLY with at most two million points.")
        return 'splat'
    faces=re.search(br'(?m)^element face ([0-9]{1,8})\r?$',header)
    return 'mesh' if faces and int(faces[1]) else 'points'


def _spz(data):
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
            magic,version,count=struct.unpack('<4sII',stream.read(12))
            if magic!=b'NGSP' or version not in {1,2,3} or not 0<count<=2_000_000:
                raise ValueError
            remains=80_000_000
            while chunk:=stream.read(1048576):
                remains-=len(chunk)
                if remains<0:
                    raise ValueError
            if remains==80_000_000:
                raise ValueError
    except (EOFError,OSError,ValueError,struct.error):
        raise ValueError("Choose a supported gzip SPZ Gaussian splat (version 1–3, at most two million points).") from None


def _package(data):
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            items=archive.infolist()
            if not 1<=len(items)<=200 or sum(item.file_size for item in items)>64_000_000:
                raise ValueError
            names=set()
            for item in items:
                name=item.filename
                if not name or name.startswith('/') or name in names or any(part in {'.','..'} for part in PurePosixPath(name).parts) or re.search(r'[:\\%\x00-\x1f]',name):
                    raise ValueError
                names.add(name)
                if PurePosixPath(name).suffix.lower() not in {'.rels','.model','.xml'}:
                    continue
                xml=archive.read(item)
                # Require UTF-8 XML with no DTD/ENTITY expansion.
                text=xml.decode('utf-8-sig')
                if '<!DOCTYPE' in text.upper() or '<!ENTITY' in text.upper() or '\0' in text:
                    raise ValueError
                for element in ElementTree.fromstring(text).iter():
                    for key,val in element.attrib.items():
                        leaf=key.rsplit('}',1)[-1].lower()
                        if leaf=='targetmode' and val.casefold()=='external':
                            raise ValueError
                        if leaf in {'target','path','source'} and (
                                re.search(r'[:\\%\x00-\x1f]',val) or val.startswith('//') or
                                '..' in PurePosixPath(val).parts):
                            raise ValueError
            if not any(name.lower().endswith('.model') for name in names):
                raise ValueError
    except (UnicodeError,zipfile.BadZipFile,ValueError,ElementTree.ParseError,RuntimeError,OSError):
        raise ValueError("Choose a valid 3MF under the expansion limit with no external references.") from None


def validate_file(ext,data):
    if ext in {'.glb','.gltf'}:
        gltf_scene(data,ext=='.glb')
    elif ext=='.obj':
        data=_obj(data)
    elif ext=='.fbx':
        if not data.startswith(b'Kaydara FBX Binary  \x00\x1a\x00') or len(data)<50:
            raise ValueError("Export this FBX as binary, not text.")
    elif ext=='.stl':
        binary=len(data)>=134 and 84+50*struct.unpack_from('<I',data,80)[0]==len(data)
        if not binary and not (data.lstrip().startswith(b'solid') and re.search(br'\bfacet +normal\b',data[:65536])):
            raise ValueError("Choose a valid binary or ASCII STL mesh.")
    elif ext=='.ply':
        return _ply(data),data
    elif ext=='.splat':
        if len(data)%32 or not 2<=len(data)//32<=2_000_000 or not all(math.isfinite(x) for x in struct.unpack_from('<6f',data)):
            raise ValueError("Choose a valid raw SPLAT with 2–2,000,000 points.")
        return 'splat',data
    elif ext=='.spz':
        _spz(data)
        return 'splat',data
    elif ext=='.3mf':
        _package(data)
    else:
        raise ValueError(HELP)
    return 'mesh',data

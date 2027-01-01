"""Bounded parsers for explicitly attached local files."""
import base64
import codecs
import io
import json
import struct
import zipfile
from pathlib import Path
from uuid import uuid4
from xml.etree import ElementTree

from PIL import Image, ImageOps

from coding_files import SOURCE_TYPES

IMAGE_TYPES = {'.png','.jpg','.jpeg','.webp','.gif','.bmp','.tif','.tiff'}
AUDIO_TYPES = {'.wav','.mp3','.flac','.ogg','.m4a','.aac','.opus'}
VIDEO_TYPES = {'.mp4','.mov','.m4v','.webm','.mkv'}
TEXT_TYPES = SOURCE_TYPES | {'.csv','.tsv','.xml','.log','.godot','.gdshader','.ini','.gltf','.obj'}
OFFICE_TYPES = {'.docx','.xlsx','.pptx'}
FILE_LIMIT = 12_000_000
LOCAL_FILE_LIMIT = 8 * 1024**3


def attachment(name, data):
    name = Path(str(name)).name[:200]
    if not name or not 0 < len(data) <= FILE_LIMIT:
        raise ValueError('Choose an attachment under 12 MB.')
    return read_attachment(name,io.BytesIO(data),len(data))


def local_attachment(path):
    path=Path(path).resolve(strict=True)
    size=path.stat().st_size
    if not path.is_file() or not 0<size<=LOCAL_FILE_LIMIT:
        raise ValueError('Choose a nonempty local file up to 8 GB.')
    with path.open('rb') as stream:
        return read_attachment(path.name[:200],stream,size,path)


def read_attachment(name,stream,size,path=None):
    suffix=path.suffix.lower() if path else Path(name).suffix.lower()
    row={'id':uuid4().hex,'name':name,'size':size,'kind':'text'}
    if suffix in IMAGE_TYPES:
        with Image.open(stream) as source:
            if source.width * source.height > 80_000_000:
                raise ValueError('Choose an image up to 80 megapixels.')
            source.draft('RGB',(768,768))
            oriented=ImageOps.exif_transpose(source)
            # Preserve real transparency for downstream local image editing and fixed native 3D routes.
            # Same bounded preview dimensions; opaque images keep the existing compact JPEG.
            rgba=oriented.convert('RGBA') if 'A' in oriented.getbands() or 'transparency' in oriented.info else None
            transparent=rgba is not None and rgba.getchannel('A').getextrema()[0]<255
            picture=rgba if transparent else oriented.convert('RGB')
            picture.thumbnail((768,768))
            preview=io.BytesIO()
            if transparent:
                picture.save(preview,format='PNG')
                minimum,maximum=picture.getchannel('A').getextrema()
                row.update(image_mime='image/png',foreground_alpha=minimum<255 and maximum>204)
            else:picture.save(preview,format='JPEG',quality=83)
        row.update(kind='image',content=base64.b64encode(preview.getvalue()).decode('ascii'))
    elif suffix in VIDEO_TYPES or suffix in AUDIO_TYPES:
        row['kind']='video' if suffix in VIDEO_TYPES else 'audio'
        if path:row['source_path']=str(path)
        else:row['content']=base64.b64encode(stream.read()).decode('ascii')
    elif suffix in TEXT_TYPES:
        excerpt=stream.read(16000)
        if b'\0' in excerpt:raise ValueError('Choose a UTF-8 text file.')
        text=codecs.getincrementaldecoder('utf-8-sig')().decode(excerpt,final=len(excerpt)==size)
        row.update(content=text[:12000],truncated=len(excerpt)<size or len(text)>12000)
    elif (suffix in OFFICE_TYPES or suffix=='.zip') and size<=128*1024**2:
        row['content']=office_excerpt(stream,suffix)
        row['truncated']=True
    elif suffix=='.glb':
        prefix=stream.read(20)
        if len(prefix)<20:raise ValueError('This GLB header is incomplete.')
        magic,version,declared,count,kind=struct.unpack('<4sIIII',prefix)
        if magic!=b'glTF' or version!=2 or declared!=size or count>2_000_000 or count>size-20 or kind!=0x4e4f534a:
            raise ValueError('This file is not a supported glTF 2.0 binary.')
        header=json.loads(stream.read(count))
        row['content']=json.dumps({key:header.get(key) for key in ('asset','meshes','animations','skins','accessors')},
                                  ensure_ascii=False)[:12000]
        row.update(kind='mesh',truncated=True)
    else:
        row.update(kind='file',content='File attached. This format has no content preview in Chat.',truncated=True)
    return row


def office_excerpt(stream,suffix):
    with zipfile.ZipFile(stream) as archive:
        names=archive.namelist()
        if suffix=='.zip':
            return '\n'.join(names[:150])[:12000]
        if suffix=='.docx':
            candidates=['word/document.xml']
        elif suffix=='.pptx':
            candidates=[name for name in names if name.startswith('ppt/slides/slide') and name.endswith('.xml')]
        else:
            candidates=['xl/sharedStrings.xml']+[name for name in names if name.startswith('xl/worksheets/sheet') and name.endswith('.xml')]
        parts=[]
        for member in candidates[:12]:
            if member not in names or archive.getinfo(member).file_size>2_000_000:
                continue
            root=ElementTree.fromstring(archive.read(member))
            if suffix=='.xlsx':
                shared=parts[0].split('\n')[1:] if parts and parts[0].startswith('xl/sharedStrings.xml\n') else []
                if member=='xl/sharedStrings.xml':
                    lines=[''.join(n.text or '' for n in item.iter() if n.tag.endswith('}t')) for item in root]
                else:
                    lines=[]
                    for row in root.iterfind('.//{*}row'):
                        cells=[]
                        for cell in row:
                            value=cell.findtext('{*}v') or ''.join(n.text or '' for n in cell.iterfind('.//{*}t'))
                            if cell.get('t')=='s' and value.isdigit() and int(value)<len(shared):value=shared[int(value)]
                            cells.append(cell.get('r','')+'='+value)
                        lines.append('  '.join(cells))
            else:
                lines=[''.join(node.text or '' for node in paragraph.iterfind('.//{*}t'))
                       for paragraph in root.iterfind('.//{*}p')]
            parts.append(member+'\n'+'\n'.join(lines)[:12000])
        if not parts:raise ValueError('No supported document text was found.')
        return '\n\n'.join(parts)[:12000]


def image_mime(row):
    # Older persisted attachments did not record a MIME field; they are JPEG.
    return 'image/png' if row.get('image_mime')=='image/png' else 'image/jpeg'

def image_suffix(row):
    return '.png' if image_mime(row)=='image/png' else '.jpg'

def metadata(row, preview=False):
    summary={key:value for key,value in row.items() if key not in {'content','source_path'}}
    if preview and row['kind']=='image':summary['preview']='data:'+image_mime(row)+';base64,'+row['content']
    return summary

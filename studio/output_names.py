"""Consistent filenames for newly generated files."""
from datetime import datetime
from pathlib import Path
import re
import unicodedata


def filename(prompt, suffix):
    text=unicodedata.normalize('NFKC',str(prompt or '')).casefold()
    text=re.sub(r'^\s*(?:please\s+)?(?:make|create|generate|draw|design)\s+(?:me\s+)?(?:(?:a|an|the)\s+)?','',text)
    slug=re.sub(r'[^\w]+','-',text,flags=re.UNICODE).strip('-_')[:72].rstrip('-_') or 'output'
    return slug+'-'+datetime.now().strftime('%y%m%d-%H%M%S')+Path('file'+suffix).suffix.lower()


def suggested_export(source):
    path=Path(source)
    if path.suffix.lower()!='.glb':return path.name
    import json,struct
    generic=re.compile(r'^(?:[a-f0-9]{20,}|mesh|model|scene|object|geometry|output|character|node|cube|root|world)(?:[-_. ]*[0-9]+)*$',re.I)
    stem=re.sub(r'-[0-9]{6}-[0-9]{6}$','',path.stem)
    if not generic.fullmatch(stem):return path.name
    try:
        with path.open('rb') as model:
            magic,version,_,length,kind=struct.unpack('<4sIIII',model.read(20))
            if magic!=b'glTF' or version!=2 or kind!=0x4E4F534A or length>16_000_000:raise ValueError()
            data=json.loads(model.read(length))
        for item in [*data.get('meshes',[]),*data.get('nodes',[])]:
            label=item.get('name','').strip()
            if label and not generic.fullmatch(label) and len(label)<=100:return filename(label,'.glb')
    except (OSError,ValueError,TypeError,AttributeError,struct.error):
        pass
    return filename('3D model','.glb')

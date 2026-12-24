"""Local Godot 4 exploration starter with optional validated decorative GLB."""
from pathlib import Path
import json
import os
import re
import shutil
import stat
import struct
import subprocess
import uuid

GODOT_NAME = re.compile(r'godot.*\.exe$', re.I)
MAX_GLB = 64 * 1024 ** 2
MAX_JSON = 4 * 1024 ** 2


def _run(binary, args, timeout):
    return subprocess.run([str(binary), *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, encoding='utf-8', errors='replace', check=False,
                          timeout=timeout, creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))


def version(binary):
    binary = Path(binary)
    if binary.name.lower() not in {'godot', 'godot4'} and not GODOT_NAME.fullmatch(binary.name):
        raise ValueError('Choose an official Godot 4 executable.')
    try:
        result = _run(binary, ['--version'], 10)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError('Could not launch the selected Godot executable.') from exc
    match = re.search(r'^4\.[0-9]+(?:\.[0-9]+)?[^\r\n]{0,90}$', result.stdout, re.M)
    if result.returncode or not match:
        raise ValueError('This starter requires a working Godot 4 executable.')
    return match[0]


def candidates(downloads=None):
    candidates = []
    for name in ('godot4', 'godot', 'Godot_v4'):
        if found := shutil.which(name):
            candidates.append(Path(found))
    for base in (downloads, Path(os.environ.get('ProgramFiles', 'C:/Program Files')) / 'Godot'):
        if base is None:
            continue
        try:
            for item in sorted(Path(base).glob('Godot*'), reverse=True)[:12]:
                if item.is_file():
                    candidates.append(item)
                elif item.is_dir():
                    candidates.extend(sorted(item.glob('Godot*.exe'), key=lambda value: ('_console' not in value.stem,value.name))[:3])
        except OSError:
            continue
    return [item for item in dict.fromkeys(candidates)
            if GODOT_NAME.fullmatch(item.name) or item.name.lower() in {'godot','godot4'}]


def detect(downloads=None):
    for item in candidates(downloads):
        try:
            return item, version(item)
        except ValueError:
            continue
    return None,None


def inspect_glb(path):
    path = Path(path)
    if not path.is_absolute() or path.suffix.lower() != '.glb':
        raise ValueError('Choose a local self-contained GLB.')
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or getattr(info,'st_file_attributes',0) & 0x400 or path.resolve(strict=True) != path:
            raise ValueError('Choose the original GLB, not a filesystem link.')
        if not 32 <= info.st_size <= MAX_GLB:
            raise ValueError('Choose a GLB no larger than 64 MiB.')
        with path.open('rb') as stream:
            magic, fmt, total, meta_size, chunk = struct.unpack('<4sIIII',stream.read(20))
            if (magic,fmt,total,chunk)!=(b'glTF',2,info.st_size,0x4e4f534a) or not 0 < meta_size <= min(MAX_JSON,total-28) or meta_size % 4:
                raise ValueError('Invalid GLB 2 header.')
            metadata = json.loads(stream.read(meta_size))
            data_size, data_chunk = struct.unpack('<II', stream.read(8))
            if data_chunk!=0x004e4942 or 28+meta_size+data_size!=total or data_size % 4:
                raise ValueError('Expected a single embedded GLB binary chunk.')
        if not isinstance(metadata,dict) or not isinstance(metadata.get('meshes'),list) or not metadata['meshes']:
            raise ValueError('GLB must declare at least one mesh.')
        pending=[metadata]; count=0
        while pending:
            item=pending.pop()
            count+=1
            if count>250000:
                raise ValueError('GLB metadata is too complex for this starter.')
            if isinstance(item,dict):
                if 'uri' in item or 'extensionsRequired' in item:
                    raise ValueError('GLB must contain no external or URI references, or required extensions.')
                pending.extend(item.values())
            elif isinstance(item,list):
                pending.extend(item)
        buffers=metadata.get('buffers')
        if not isinstance(buffers,list) or len(buffers)!=1 or not isinstance(buffers[0],dict):
            raise ValueError('Expected one embedded GLB buffer.')
        length=buffers[0].get('byteLength')
        if type(length) is not int or length<1 or not length<=data_size<=length+3:
            raise ValueError('Invalid embedded GLB buffer length.')
        return path
    except (OSError,struct.error,UnicodeError,RecursionError) as exc:
        raise ValueError('Cannot read a valid self-contained GLB.') from exc


def create(directory, name, template, glb=None):
    if not isinstance(name,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,63}",name.strip()):
        raise ValueError('Enter a project name with letters, numbers, spaces, underscores or hyphens.')
    name=name.strip()
    directory=Path(directory).resolve(strict=True)
    if not directory.is_dir():
        raise ValueError('Choose an existing parent folder.')
    project=directory/(name.replace(' ','-')+'-'+uuid.uuid4().hex[:8])
    template=Path(template)
    source=inspect_glb(glb) if glb is not None else None
    project.mkdir()
    for file in ('project.godot','main.tscn','main.gd','starter_smoke.gd','README.txt'):
        text=(template/file).read_text(encoding='utf-8')
        if file=='project.godot':
            text=text.replace('@TITLE@',name)
        (project/file).write_text(text,encoding='utf-8',newline='\n')
    if source is not None:
        target=project/'decorative.glb'
        with source.open('rb') as inp,target.open('xb') as out:
            remaining=MAX_GLB+1
            while remaining:
                block=inp.read(min(1024**2,remaining))
                if not block:
                    break
                out.write(block)
                remaining-=len(block)
        inspect_glb(target)
    return project


def verify(binary, project):
    detected=version(binary)
    project=Path(project)
    try:
        imported=_run(binary,['--headless','--path',str(project),'--editor','--import'],90)
        if imported.returncode:
            return {'verified':False,'version':detected,'detail':imported.stdout[-2600:]}
        tested=_run(binary,['--headless','--path',str(project),'--script','res://starter_smoke.gd','--quit-after','1200'],55)
        verified=tested.returncode==0 and 'STARTER_SMOKE_OK' in tested.stdout
        return {'verified':verified,'version':detected,'detail':tested.stdout[-2600:]}
    except (OSError,subprocess.TimeoutExpired) as exc:
        return {'verified':False,'version':detected,'detail':str(exc)}


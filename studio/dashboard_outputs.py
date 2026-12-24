"""Recent completed outputs and app-owned asset paths for the dashboard."""
import hashlib
from collections import Counter, defaultdict
import json
import re
import os
import time
from pathlib import Path


KINDS={
    '.png':'Image','.jpg':'Image','.jpeg':'Image','.webp':'Image',
    '.glb':'3D model','.fbx':'3D model','.stl':'3D model','.obj':'3D model','.3mf':'3D model',
    '.spz':'Gaussian splat','.splat':'Gaussian splat','.ksplat':'Gaussian splat','.ply':'3D model',
    '.wav':'Audio','.mp3':'Audio','.flac':'Audio',
    '.mp4':'Video','.webm':'Video',
}
_cache={}
_digests={}


def invalidate(app):
    root = Path(app).resolve()
    for key in tuple(_cache):
        if key[0] == root:
            _cache.pop(key, None)


def output_kind(path):
    path = Path(path)
    kind = KINDS.get(path.suffix.lower())
    if path.suffix.lower() == '.ply':
        with path.open('rb') as stream:
            header = stream.read(16384).split(b'end_header',1)[0]
        if (all(field in header for field in (b'f_dc_0',b'scale_0',b'rot_0',b'opacity'))
                or all(field in header for field in (b'packed_position',b'packed_rotation',b'packed_scale'))):
            return 'Gaussian splat'
    return kind


def asset_path(app, asset, kind='3D model'):
    root=Path(app).resolve()
    path=(root/asset).resolve()
    if not path.is_relative_to(root/'generated') or not path.is_file():
        raise ValueError('Choose a generated file from the app.')
    media_kind = output_kind(path)
    if not media_kind or kind is not None and media_kind!=kind:
        raise ValueError('Choose a supported generated '+(kind or 'file').lower()+' from the app.')
    return path


def generated_image_source(app, asset):
    """Accept only visible output images, not cached inputs or arbitrary paths."""
    root=Path(app).resolve()
    if not isinstance(asset,str) or not asset.startswith('generated/') or '\\' in asset:
        raise ValueError('Choose a generated image from Creative Studio.')
    parts=asset.split('/')
    if any(part in {'','.','..'} for part in parts):
        raise ValueError('Choose a generated image from Creative Studio.')
    path=asset_path(root,asset,'Image')
    if path.relative_to(root).as_posix()!=asset or any(p.casefold() in {'inputs','temp','references','cache','backgrounds'} for p in parts[1:-1]) or path.name.casefold() in {'source.png','input.png','mask.png'}:
        raise ValueError('Choose a generated output image, not an input file.')
    if not path.stat().st_size or path.stat().st_size>100_000_000:
        raise ValueError('Choose an image smaller than 100 MB.')
    return path


def group_mesh_variants(root, rows):
    meshes = {row['url']: row for row in rows if row['kind'] in ('3D model','Gaussian splat')}
    by_stem = defaultdict(list)
    for url, row in meshes.items():
        by_stem[Path(row['name']).stem.casefold()].append(url)
    parents = {}
    for url, row in meshes.items():
        file = root/url
        try:
            metadata = json.loads(file.with_suffix(file.suffix+'.variant.json').read_text(encoding='utf-8'))
            source = metadata.get('source') if isinstance(metadata,dict) else None
        except (OSError, ValueError):
            source = None
        if not isinstance(source,str) or source not in meshes:
            stem = file.stem
            if file.parent.parent == root/'generated/mesh-tools':
                stem = re.sub(r'-(?:simplified|repaired)$', '', stem)
            elif file.name=='SUPRA-Tex.glb':
                try:
                    with file.with_name('supra.log').open('rb') as log:
                        log.seek(max(0,log.seek(0,2)-65536))
                        match = re.search(rb'3D asset saved to Path: [^\r\n]*[\\\\/]([^\\\\/\r\n]+)_post\.glb', log.read())
                    stem = match[1].decode('utf-8') if match else ''
                except (OSError, UnicodeError):
                    stem = ''
            else:
                stem = re.sub(r'-(?:textured|hi3d)-[a-f0-9]{6,32}$','',stem)
            if stem and stem != file.stem:
                candidates = [candidate for candidate in by_stem[stem.casefold()]
                              if candidate != url and meshes[candidate]['updated'] <= row['updated']]
                if len(candidates)==1:
                    source = candidates[0]
        if isinstance(source,str) and source in meshes and source!=url:
            parents[url] = source
    groups = {}
    for row in rows:
        url = row['url']
        ancestor = url
        visited = set()
        while ancestor in parents and ancestor not in visited:
            visited.add(ancestor)
            ancestor = parents[ancestor]
        group = groups.setdefault(ancestor, [])
        group.append(row)
    result = []
    for group in groups.values():
        final, *variants = group  # Rows arrive newest first.
        if final['kind']=='Gaussian splat':
            final=next((row for row in group if row['kind']=='3D model'),final)
            variants=[row for row in group if row is not final]
        if variants:
            final = {**final, 'mesh_variants': variants}
        result.append(final)
    return result


def recent(app, states, kind=None, limit=15):
    root=Path(app).resolve()
    cache_key=(root,kind)
    timestamp, cached=_cache.get(cache_key,(0,[]))
    if time.monotonic()-timestamp<12:return cached[:limit]
    found={}

    def add(path):
        try:
            path=Path(path)
            path=path.resolve()
            if not path.is_relative_to(root/'generated') or path.suffix.lower() not in KINDS:return
            media_kind=output_kind(path)
            if kind and media_kind!=kind and (kind,media_kind)!=('3D model','Gaussian splat'):return
            relative=path.relative_to(root/'generated')
            if len(relative.parts)==3 and relative.parts[0]=='layered-prints':
                if path.name=='layered-print.3mf':
                    preview=path.with_name('layered-color-print.glb')
                    if preview.is_file() and preview.stat().st_size:return
                elif path.name!='layered-color-print.glb':return
            stat=path.stat()
            if not stat.st_size:return
            url=path.relative_to(root).as_posix()
            found[url]={'url':url,'name':path.name,'kind':media_kind,'size':stat.st_size,'updated':stat.st_mtime}
        except (OSError,ValueError):
            pass

    for state in states.values():
        if state.get('result') and not state.get('running'):add(state['result'])
    for folder, subfolders, names in os.walk(root/'generated'):
        subfolders[:]=[name for name in subfolders if name not in {'inputs','temp','references','cache','backgrounds'}]
        for name in names:
            if name.casefold() not in {'source.mp4','source.png','input.png','mask.png'}:add(Path(folder)/name)
    counts=Counter(row['size'] for row in found.values())
    rows=[];seen=set()
    for row in sorted(found.values(),key=lambda item:(item['updated'],item['url']),reverse=True):
        if counts[row['size']]>1:
            file=root/row['url'];key=(file,row['size'],row['updated'])
            try:
                digest=_digests.get(key)
                if digest is None:
                    with file.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
                    if len(_digests)>=8192:_digests.clear()
                    _digests[key]=digest
            except OSError:continue
            if digest in seen:continue
            seen.add(digest)
        rows.append(row)
    from output_names import suggested_export
    from mesh_output import presentation
    for row in rows:
        if row['kind'] in ('3D model','Gaussian splat'):row.update(presentation(root,root/row['url']))
        if row['url'].lower().endswith('.glb'):
            row['download_name']=suggested_export(root/row['url'])
    rows=group_mesh_variants(root,rows)
    _cache[cache_key]=time.monotonic(),rows
    return rows[:limit]

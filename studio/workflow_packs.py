"""Import reviewed workflow files into the main ComfyUI instance."""
from hashlib import sha256
import json
from pathlib import Path


PACKS = {
    'pixelartistry-direct3d-v3': {
        'asset': 'direct3d', 'folder': 'PixelArtistry/Direct3D-V3',
        'name': 'PixelArtistry · Direct3D V3', 'category': '3D',
        'description': 'Seven publisher workflows for mesh refinement, multiview, low VRAM, and UltraTex.',
        'best_for': 'Refining an image-based or existing mesh and optionally painting it with UltraTex.',
        'limitations': 'Install the publisher’s custom nodes and weights in the main ComfyUI. DINOv3 requires publisher access.',
        'source_url': 'https://github.com/pixelartistry/PixelArtistry-Direct3D-V3',
        'license': 'MIT workflow pack; individual models have separate terms.',
    },
}


def workflow_base(app):
    return app.parent / 'ComfyUI_windows_portable/ComfyUI'


def library_rows(app):
    rows = []
    for ident, pack in PACKS.items():
        manifest = read_manifest(app, pack)
        folder = workflow_base(app) / 'user/default/workflows' / pack['folder']
        imported = all((folder / name).is_file() for name in manifest['files'])
        from direct3d_workflow import runtime_ready
        ready=runtime_ready(app)
        rows.append({**pack, 'id': ident, 'comfy_workflow_pack': True, 'installed': ready,
                     'status':'Runtime installed' if ready else 'Workflow imported · runtime required' if imported else 'Ready to install',
                     'backend':'Main ComfyUI', 'revision':manifest['revision'],
                     'verification_note':'Publisher workflow checksums verified. Local inference depends on its nodes and weights.'})
    return rows


def read_manifest(app, pack):
    return json.loads((app / 'assets' / pack['asset'] / 'manifest.json').read_text(encoding='utf-8'))


def import_workflows(app, ident):
    pack = PACKS.get(ident)
    if pack is None:
        raise ValueError('Unknown ComfyUI workflow pack.')
    base = workflow_base(app)
    if not (base / 'main.py').is_file():
        raise ValueError('Install the shared ComfyUI engine in Setup checks first.')
    manifest = read_manifest(app, pack)
    source = app / 'assets' / pack['asset']
    destination = base / 'user/default/workflows' / pack['folder']
    destination.mkdir(parents=True, exist_ok=True)
    for name, expected in manifest['files'].items():
        if Path(name).name != name or not name.endswith('.json'):
            raise ValueError('Invalid workflow filename.')
        payload = (source / name).read_bytes()
        if sha256(payload).hexdigest() != expected:
            raise ValueError('A bundled workflow failed verification. Repair the app installation.')
        try:
            with (destination / name).open('xb') as output:
                output.write(payload)
        except FileExistsError:
            continue
    return destination

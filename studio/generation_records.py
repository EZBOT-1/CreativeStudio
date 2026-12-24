"""Image output recipes stored alongside app-generated files."""
import json
import tempfile
from pathlib import Path


def link_mesh_variant(app, path, source):
    """Store the parent of an app-generated mesh without changing its recipe."""
    try:
        root = Path(app).resolve()
        parent, output = Path(source).resolve(), Path(path).resolve()
        if output == parent or not all(item.is_relative_to(root/'generated') for item in (output,parent)):
            return path
        sidecar = output.with_suffix(output.suffix+'.variant.json')
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=sidecar.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump({'source':parent.relative_to(root).as_posix()}, stream)
        try:
            temporary.replace(sidecar)
            from dashboard_outputs import invalidate
            invalidate(root)
        finally:
            temporary.unlink(missing_ok=True)
    except (OSError, ValueError):
        pass
    return path


def read(path):
    try:return json.loads(Path(path).with_suffix('.generation.json').read_text(encoding='utf-8'))
    except (OSError,ValueError):return None


def save(path, recipe):
    path=Path(path).with_suffix('.generation.json')
    if path.exists():return
    temporary=path.with_suffix('.tmp')
    temporary.write_text(json.dumps(recipe,ensure_ascii=False),encoding='utf-8')
    temporary.replace(path)

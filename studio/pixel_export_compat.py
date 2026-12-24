"""Keep UltraTex GLB exports valid when UV seam splitting leaves stale tangents."""
from functools import wraps
from importlib.machinery import PathFinder
import sys

MODULE = 'comfy_extras.nodes_save_3d'


def repair_export(export):
    @wraps(export)
    def save(vertices, *args, **kwargs):
        tangents = kwargs.get('tangents')
        if tangents is not None and tuple(tangents.shape) != (len(vertices), 4):
            # glTF renderers can derive tangents from the exported normals and UVs.
            kwargs['tangents'] = None
        return export(vertices, *args, **kwargs)
    return save


class ExportFinder:
    def find_spec(self, fullname, path=None, target=None):
        if fullname != MODULE:
            return None
        spec = PathFinder.find_spec(fullname, path, target)
        if spec is None or spec.loader is None:
            return spec
        original = spec.loader.exec_module
        def load(module):
            original(module)
            module.save_glb = repair_export(module.save_glb)
        spec.loader.exec_module = load
        return spec


def install():
    if MODULE in sys.modules:
        module = sys.modules[MODULE]
        module.save_glb = repair_export(module.save_glb)
    else:
        sys.meta_path.insert(0, ExportFinder())

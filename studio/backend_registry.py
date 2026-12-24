"""Inventory and ownership of local engines shared by managed app installs."""
from contextlib import contextmanager
from pathlib import Path
import json
import os
import stat
import threading


MANAGED_ROOTS = {
    'Runtimes', 'ModelBackends', 'PixelBackends', 'ComfyUI_windows_portable',
    'Ollama', 'Blender', 'UniRig', 'ACE-Step-1.5-main', 'breeze-tts-main', 'TripoSR-main',
}
PRESERVE = {'models', 'models-cache', 'checkpoints', 'weights', 'ckpts', 'pretrained', 'input', 'output', 'outputs', 'generated', 'user', 'custom_nodes', 'workflows', 'projects', 'recordings', 'references'}
_lock = threading.RLock()


@contextmanager
def _registry(app):
    root = Path(app).resolve().parent
    root.mkdir(parents=True, exist_ok=True)
    with _lock, (root / 'backend-ownership.lock').open('a+b') as guard:
        if os.name == 'nt':
            import msvcrt
            guard.seek(0)
            if not guard.read(1):
                guard.write(b'0');guard.flush()
            guard.seek(0);msvcrt.locking(guard.fileno(), msvcrt.LK_LOCK, 1)
        try:
            path = root / 'backend-ownership.json'
            try:data = json.loads(path.read_text(encoding='utf-8'))
            except (OSError, ValueError):data = {'apps': {}, 'resources': {}}
            yield data
            temporary = path.with_suffix('.tmp')
            temporary.write_text(json.dumps(data, indent=2), encoding='utf-8')
            temporary.replace(path)
        finally:
            if os.name == 'nt':
                guard.seek(0);msvcrt.locking(guard.fileno(), msvcrt.LK_UNLCK, 1)


def _target(app, path):
    root = Path(app).resolve().parent
    path = Path(path).absolute()
    resolved = path.resolve()
    if path != resolved or not resolved.is_relative_to(root):
        raise ValueError('Backend path must stay inside its managed installation root.')
    relative = resolved.relative_to(root)
    if not relative.parts or relative.parts[0] not in MANAGED_ROOTS:
        raise ValueError('This path is outside the managed backend directories.')
    return resolved


def register_app(app):
    app = Path(app).resolve()
    with _registry(app) as data:
        key = str(app).casefold()
        data['apps'][key] = str(app)
        for location, resource in data['resources'].items():
            if Path(location).exists() and key not in resource['apps']:resource['apps'].append(key)


def connect(app, path, created=False):
    app = Path(app).resolve()
    path = _target(app, path)
    key = str(app).casefold()
    with _registry(app) as data:
        data['apps'][key] = str(app)
        resource = data['resources'].setdefault(str(path), {'managed': False, 'apps': []})
        resource['managed'] = bool(resource['managed'] or created)
        resource.pop('removed_in_settings',None)
        if key not in resource['apps']:resource['apps'].append(key)


def _reparse(path):
    info = path.lstat()
    return path.is_symlink() or bool(getattr(info, 'st_file_attributes', 0) & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0))


def _remove_owned(path, protected):
    """Preserve model data and links even inside an app-created engine folder."""
    if path in protected or _reparse(path):return False
    if path.is_file():path.unlink();return True
    for child in path.iterdir():
        if child.name.casefold() in PRESERVE:continue
        _remove_owned(child, protected)
    if not any(path.iterdir()):path.rmdir();return True
    return False


def _in_use(path, ignored_pids=()):
    try:
        import psutil
        for process in psutil.process_iter(['exe', 'cmdline']):
            if process.pid in ignored_pids:
                continue
            try:
                for value in [process.info.get('exe'), *(process.info.get('cmdline') or [])]:
                    if value and Path(value).is_absolute() and Path(value).resolve().is_relative_to(path):return True
            except (OSError, ValueError, psutil.AccessDenied, psutil.NoSuchProcess):continue
    except ImportError:
        # Without a process check, keep the resource for a later cleanup.
        return True
    return False


def cleanup(app):
    app = Path(app).resolve();key = str(app).casefold()
    result = {'removed': [], 'kept': [], 'errors': []}
    with _registry(app) as data:
        data['apps'].pop(key, None)
        active = {ident for ident, location in data['apps'].items()
                  if (Path(location) / 'CreativeStudio.exe').is_file() or (Path(location) / 'studio.py').is_file()}
        protected = set()
        for location, resource in data['resources'].items():
            resource['apps'] = [ident for ident in resource['apps'] if ident != key and ident in active]
            if not resource['managed'] or resource['apps']:protected.add(Path(location))
        for location, resource in sorted(list(data['resources'].items()), key=lambda item: len(Path(item[0]).parts), reverse=True):
            if any(Path(location).is_relative_to(parent) for parent in protected):
                result['kept'].append(location);continue
            try:
                path = _target(app, location)
                if path.exists() and _in_use(path):
                    protected.add(path);result['kept'].append(location);continue
                if path.exists():_remove_owned(path,protected)
                if path.exists():result['kept'].append(location)
                else:
                    result['removed'].append(location);data['resources'].pop(location)
            except (OSError, ValueError) as error:result['errors'].append(str(error))
    return result


def removable_runtime(app, location):
    """Only detach a dedicated runtime created by this installation."""
    app=Path(app).resolve()
    path=_target(app,location)
    if path.parent not in {app.parent/'Runtimes', app.parent/'ModelBackends'} or path.name in {'python','uv'}:
        return False
    with _registry(app) as data:
        record=data['resources'].get(str(path),{})
        return bool(record.get('managed') and
                    not (set(record.get('apps',[]))-{str(app).casefold()}) and
                    not any(other != str(path) and Path(other).is_relative_to(path)
                            for other in data['resources']) and path.is_dir())


def uninstall_runtime(app, location):
    app=Path(app).resolve()
    path=_target(app,location)
    if not removable_runtime(app,path) or _in_use(path):
        raise ValueError('This backend is shared, external, or currently in use.')
    with _registry(app) as data:
        record=data['resources'].get(str(path),{})
        if not record.get('managed') or set(record.get('apps',[]))-{str(app).casefold()}:
            raise ValueError('This backend is now shared. Review the current list.')
        _remove_owned(path,set())
        if not path.exists():
            data['resources'].pop(str(path),None)
    return 'Runtime removed. Preserved model data stays on disk.'


def uninstall_selected_runtime(app, location):
    """Remove explicitly reviewed code within this installation's backend roots."""
    from settings_model_removal import backend_path
    app = Path(app).resolve()
    path = backend_path(app.parent, location)
    if path is None or _in_use(path):
        raise ValueError('This backend is outside the app’s install location or is still running.')
    with _registry(app) as data:
        _remove_owned(path, set())
        if path.exists():
            data['resources'].setdefault(str(path), {'managed':False,'apps':[]})['removed_in_settings']=True
        for item in list(data['resources']):
            if Path(item).is_relative_to(path) and not Path(item).exists():
                data['resources'].pop(item)
    return 'Backend code removed. Preserved user data stays on disk.'


def _size(path):
    if _reparse(path):return 0
    if path.is_file():return path.stat().st_size
    total = 0
    for child in path.iterdir():
        if child.name.casefold() in PRESERVE:continue
        try:total += _size(child)
        except OSError:continue
    return total


class Inventory:
    def __init__(self, app):
        self.app = Path(app).resolve()
        self.state = {'scanning': False, 'scanned': False, 'rows': []}
        self.lock = threading.Lock()

    def snapshot(self, refresh=False):
        with self.lock:
            if (refresh or not self.state['scanned']) and not self.state['scanning']:
                self.state['scanning'] = True
                threading.Thread(target=self._scan, daemon=True).start()
            return {'scanning': self.state['scanning'], 'rows': list(self.state['rows']), 'error': self.state.get('error')}

    def _scan(self):
        root = self.app.parent;rows = []
        try:
            with _registry(self.app) as data:
                ownership = dict(data['resources'])
                apps = dict(data['apps'])
            candidates = []
            roots = {root, *(Path(app).parent for app in apps.values())}
            if os.name == 'nt':
                import ctypes
                drives = ctypes.windll.kernel32.GetLogicalDrives()
                for index in range(26):
                    if drives & (1 << index):
                        drive = Path(f'{chr(65+index)}:/')
                        if ctypes.windll.kernel32.GetDriveTypeW(str(drive)) == 3:
                            roots.update({drive/'LocalAI',drive/'Creative Studio'})
                if os.environ.get('LOCALAPPDATA'):
                    roots.update({Path(os.environ['LOCALAPPDATA'])/name for name in ('LocalAI','CreativeStudioData','Creative Studio')})
            for base in sorted(roots, key=lambda path: (path != root, str(path).casefold())):
                for parent, kind in [('Runtimes', 'Runtime'), ('ModelBackends', 'Model backend')]:
                    directory = base / parent
                    try:
                        candidates.extend((child.name, kind, child) for child in directory.iterdir() if child.is_dir())
                    except OSError:
                        continue
                locations = {
                    'ComfyUI': 'ComfyUI_windows_portable/ComfyUI',
                    'ComfyUI Python': 'ComfyUI_windows_portable/python_embeded',
                    'Legacy voice runtime': 'Chatterbox/runtime2',
                }
                locations.update({name:name for name in ('PixelBackends', 'Ollama', 'Blender', 'UniRig',
                    'ACE-Step-1.5-main', 'breeze-tts-main', 'TripoSR-main', 'Qwen3TTS', 'Chatterbox', 'index-tts-main', 'Hi3DBackend')})
                candidates.extend((name, 'Backend', base/path) for name,path in locations.items() if (base/path).is_dir())
            from manual_rig import find_blender
            blender=find_blender()
            if blender and not blender.resolve().is_relative_to((root/'Blender').resolve()):
                candidates.append(('Blender','Backend',blender.parent))
            sizes = []
            seen = set()
            for name, kind, path in candidates:
                location = path.resolve()
                if location in seen:
                    continue
                seen.add(location)
                record = ownership.get(str(location), {})
                if record.get('removed_in_settings'):
                    continue
                if kind=='Model backend' and not (path/'backend-ready.json').is_file():kind='Model backend · setup incomplete'
                sizes.append((len(rows),path))
                rows.append({'name': name, 'kind': kind, 'path': str(path), 'bytes': None,
                             'ownership': 'Managed by Creative Studio' if record.get('managed') else
                                          'Existing / shared installation' if location.is_relative_to(root) else 'Detected in another installation',
                             'connected_apps': [apps.get(ident, ident) for ident in record.get('apps', [])]})
            from adapters import REGISTRY
            adapter_path = self.app / 'adapters.py'
            for adapter in REGISTRY.values():
                if adapter.implemented:
                    rows.append({'name': adapter.backend, 'kind': 'App adapter', 'path': str(adapter_path),
                                 'bytes': adapter_path.stat().st_size if adapter_path.is_file() else 0,
                                 'ownership': 'Shared app code', 'connected_apps': [str(self.app)],
                                 'tasks': ', '.join(adapter.categories)})
            with self.lock:self.state.update(rows=list(rows),error=None)
            for index,path in sizes:
                try:size=_size(path)
                except OSError:continue
                rows[index]={**rows[index],'bytes':size}
                with self.lock:self.state['rows']=list(rows)
        except Exception as error:
            with self.lock:self.state['error'] = str(error)
        finally:
            with self.lock:self.state.update(scanning=False,scanned=True)

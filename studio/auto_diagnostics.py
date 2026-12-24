"""Recover previously approved, unchanged installs without executing new recipes."""
from pathlib import Path
import hashlib
import json
import threading
import time
import uuid
from backend_setup import recipe

_approval_lock = threading.RLock()


def recipe_signature(app, entry):
    data = {'revision': entry.get('revision'), 'recipe': recipe(app, entry),
            'template_files': entry.get('template_files'), 'pixel_files': entry.get('pixel_files')}
    data['setup_code'] = {}
    for name in ('runtime_setup.py','backend_setup.py','adapters.py','pixel_setup.py','assets/pixel-backends.json','assets/runtime-packages.json'):
        path = Path(app)/name
        if path.is_file():data['setup_code'][name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def remember(app, entry, plan):
    folder = Path(app) / 'approved-installs';folder.mkdir(exist_ok=True)
    path = folder / (entry['id'] + '.json')
    with _approval_lock:
        _write_approval(path, {'signature': recipe_signature(app, entry), 'plan': plan, 'pending_download': True})


def _write_approval(path, record):
    temp = path.with_suffix('.tmp')
    with temp.open('w', encoding='utf-8') as stream:
        json.dump(record, stream, indent=2)
        stream.flush()
    temp.replace(path)


def finish_download(app, ident, plan_id):
    path = Path(app) / 'approved-installs' / (ident + '.json')
    with _approval_lock:
        try:
            record = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return
        if record.get('plan', {}).get('id') == plan_id:
            record['pending_download'] = False
            _write_approval(path, record)


def forget(app, ident):
    with _approval_lock:
        (Path(app) / 'approved-installs' / (ident + '.json')).unlink(missing_ok=True)


class Diagnostics:
    def __init__(self, app, catalog):
        self.app = Path(app);self.catalog = catalog
        self.state = {'running': False, 'message': 'Ready', 'issues': [], 'repairs': []}
        self.lock = threading.Lock();self.attempted = set()

    def check(self):
        with self.lock:
            if self.state['running']:return dict(self.state)
            self.state.update(running=True, message='Checking installed models and runtimes…')
            threading.Thread(target=self._check, daemon=True).start()
            return dict(self.state)

    def _check(self):
        issues = [];repairs = []
        try:
            from app_settings import load
            try:
                from file_organizer import organize
                organize(self.app)
            except Exception:
                # File Explorer shortcuts are optional and never block diagnostics.
                pass
            catalog = self.catalog()
            for _ in range(60):
                if not catalog.hardware.snapshot().get('scanning'):break
                self.state['message'] = 'Waiting for hardware detection…';time.sleep(.5)
            if catalog.hardware.snapshot().get('scanning'):return
            entries = {entry['id']: entry for entry in catalog.entries}
            active = {ident for ident, job in catalog.jobs.items() if job['state'].get('running')}
            folder = self.app / 'approved-installs'
            from model_storage import managed_roots, physical_model_path
            roots = [path.resolve() for path in managed_roots(self.app)]
            for path in folder.glob('*.json'):
                ident = path.stem
                if ident in active:continue
                entry = entries.get(ident)
                if not entry:continue
                try:
                    record = json.loads(path.read_text(encoding='utf-8'));plan = record['plan']
                    if plan.get('model_id') != ident or not isinstance(plan.get('files'), list):continue
                except (OSError, ValueError, TypeError, KeyError, AttributeError):
                    continue
                pending = record.get('pending_download') is True
                partial = False
                missing = []
                for item in plan['files']:
                    planned = Path(item['destination'])
                    file = planned.resolve()
                    latest = physical_model_path(self.app, planned).resolve()
                    if latest!=file or not any(file.is_relative_to(root) and file != root for root in roots):
                        missing.append('Model location has changed')
                        break
                    if not file.is_file() or file.stat().st_size != item['size']:
                        missing.append(file.name)
                        fragment = file.with_suffix(file.suffix + '.catalog-download')
                        partial = partial or (fragment.is_file() and 0 < fragment.stat().st_size <= item['size'])
                python = plan.get('runtime', {}).get('python')
                if python and (str(python).endswith('python.exe') and not Path(python).is_file()):missing.append('Python runtime')
                if recipe(self.app,entry) and not (self.app.parent/'ModelBackends'/ident/'backend-ready.json').is_file():missing.append('Backend validation')
                if (entry.get('pixel_id') or entry.get('pixel_runtime')) and not (self.app.parent/'PixelBackends/runtime-ready.json').is_file():missing.append('PixelArtistry runtime')
                resume = pending or ('pending_download' not in record and partial)
                if not missing and not resume:continue
                conflict = (recipe(self.app, entry) or {}).get('compatibility_error')
                issue = {'model_id': ident, 'name': entry['name'], 'message': conflict or ('Missing or incomplete files: '+', '.join(missing[:5]) if missing else 'Installation was interrupted before validation.')}
                same = record.get('signature') == recipe_signature(self.app, entry)
                if not same and resume:issue['message']='The installation recipe changed. Review it before resuming.'
                if 'Model location has changed' not in missing and not conflict and same and (resume or load(self.app)['automatic_repairs']) and ident not in self.attempted:
                    self.attempted.add(ident)
                    plan = dict(plan);plan['id'] = uuid.uuid4().hex
                    catalog.plans[plan['id']] = plan
                    try:
                        result = catalog.install(plan['id'], True)
                        if result != 'Verified installation started.':raise RuntimeError(result)
                    except (OSError, ValueError, RuntimeError) as error:
                        issues.append({**issue,'message':str(error)})
                        continue
                    repairs.append(entry['name']+(' - resuming download' if resume else ' - repair queued'))
                else:issues.append(issue)
            for ident, entry in entries.items():
                conflict = (recipe(self.app,entry) or {}).get('compatibility_error')
                directory = self.app.parent/'ModelBackends'/ident
                if conflict and directory.exists() and not (directory/'backend-ready.json').is_file() and not any(issue['model_id']==ident for issue in issues):
                    issues.append({'model_id':ident,'name':entry['name'],'message':conflict})
            failure_path = self.app / 'setup-failures.json'
            try:failures = json.loads(failure_path.read_text(encoding='utf-8'))
            except (OSError, ValueError):failures = {}
            for ident, detail in failures.items():
                if ident in active:continue
                entry = entries.get(ident)
                if entry and not any(issue['model_id'] == ident for issue in issues):
                    message = (recipe(self.app, entry) or {}).get('compatibility_error') or detail
                    issues.append({'model_id': ident, 'name': entry['name'], 'message': message})
            with self.lock:
                self.state.update(issues=issues, repairs=repairs,
                                  message='Repairs queued. See Tasks.' if repairs else 'Some installations need attention.' if issues else 'Checked installed files and runtime paths.')
        except Exception as error:
            self.state['message'] = 'Health check could not finish. '+str(error)
        finally:self.state['running'] = False


def record_failure(app, ident, message=None):
    path = Path(app) / 'setup-failures.json'
    with _failure_lock:
        try:data = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):data = {}
        if message:data[ident] = str(message)[-2000:]
        else:data.pop(ident, None)
        temporary = path.with_suffix('.tmp')
        temporary.write_text(json.dumps(data, indent=2), encoding='utf-8');temporary.replace(path)


_failure_lock = threading.Lock()

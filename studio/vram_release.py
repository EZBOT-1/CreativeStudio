"""Cooperative release of idle models on Creative Studio-owned local engines.

A successful ComfyUI /free request is an acknowledgement, not a measured
memory delta. Never stop processes, clear queues, or touch shared endpoints.
"""
from pathlib import Path
import requests

ENGINES = {8188: 'ComfyUI', 8190: 'PixelArtistry', 11435: 'Ollama'}
SERIALIZED = frozenset(('gpu', 'local-llm', 'isolated-gpu'))
ACTIVE = frozenset(('queued', 'running', 'paused'))


def owned_listener(process, port):
    """Fail closed unless the child AND its loopback listener are ours."""
    if process is None or process.poll() is not None:
        return False
    try:
        import psutil
        owner = psutil.Process(process.pid)
        for connection in owner.net_connections(kind='tcp'):
            if (connection.status == psutil.CONN_LISTEN and
                connection.laddr and connection.laddr.ip == '127.0.0.1' and
                connection.laddr.port == port):
                return process.poll() is None
    except (ImportError, OSError, ValueError, AttributeError):
        return False
    except Exception:
        # psutil.AccessDenied/NoSuchProcess: ownership could not be proved.
        return False
    return False


def keep_for(record):
    """Keep the incoming job's likely engine warm; free other idle engines."""
    resource = record.get('resource', 'gpu')
    key = record['key']
    tab = record.get('gpu_tab') or record['state'].get('gpu_tab')
    if resource == 'local-llm' or key in {'chat', 'phone', 'code', 'codefix', 'design-loop', 'ollama-catalog'}:
        return {11435}
    if resource == 'isolated-gpu':
        return set()
    if key == 'pixel' or key.startswith('pixel:'):
        return {8188, 8190}
    if key in {'image', 'three', 'assistant', 'templates', 'workflow', 'workflow-editor'} or tab in {'image','three','assistant','video','templates'} or key.startswith(('catalog:', 'phone-workflow:', 'director:')):
        return {8188}
    return set()


def blocked_result(reason):
    return {'status': 'busy', 'message': reason, 'engines': []}


class VramManager:
    def __init__(self, app, process_for, *, owns=owned_listener, session=requests.Session, extra_busy=None):
        self.app = Path(app)
        self.process_for = process_for
        self.pixel_process = lambda: None
        self.owns = owns
        self.session = session
        self.extra_busy = extra_busy or (lambda: False)

    def owned(self, port):
        process = self.pixel_process() if port == 8190 else self.process_for(port)
        return self.owns(process, port)

    def busy(self):
        from external_tasks import task_rows_for
        receipts = task_rows_for(self.app, ('external', 'mcp'))
        return self.extra_busy() or any(row.get('status') in ACTIVE for rows in receipts.values() for row in rows)

    @staticmethod
    def json_response(response):
        if not 200 <= response.status_code < 300:
            raise ValueError('Backend did not accept the request.')
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError('Unexpected backend response.')
        return data

    def _idle_comfy(self, session, port):
        response = session.get(f'http://127.0.0.1:{port}/queue', timeout=2, allow_redirects=False)
        queue = self.json_response(response)
        running, pending = queue.get('queue_running'), queue.get('queue_pending')
        if not isinstance(running, list) or not isinstance(pending, list):
            raise ValueError('Queue could not be verified.')
        return not running and not pending

    def _ollama_models(self, session):
        data = self.json_response(session.get('http://127.0.0.1:11435/api/ps', timeout=2, allow_redirects=False))
        entries = data.get('models')
        if not isinstance(entries, list):
            raise ValueError('Loaded model list could not be verified.')
        names = []
        for row in entries:
            name = row.get('model') or row.get('name') if isinstance(row, dict) else None
            if not isinstance(name, str) or not name or len(name) > 256:
                raise ValueError('Loaded model name could not be verified.')
            if name not in names:
                names.append(name)
        return names

    def release(self, keep=(), *, canceled=None):
        """Called only through the GPU queue barrier. External workers can
        continue independently; recheck receipts and server queue before
        every cooperative request.
        """
        if self.busy():
            return blocked_result('A local background or MCP task is active. VRAM was left unchanged.')
        results = []
        with self.session() as session:
            session.trust_env = False
            for port, name in ENGINES.items():
                if port in keep or (canceled and canceled.is_set()):
                    continue
                if not self.owned(port):
                    continue
                try:
                    if self.busy():
                        results.append({'engine': name, 'status': 'busy'})
                        continue
                    if port == 11435:
                        models = self._ollama_models(session)
                        if not models:
                            results.append({'engine': name, 'status': 'idle'})
                            continue
                        requested = []
                        for model in models[:8]:
                            if (canceled and canceled.is_set()) or self.busy() or not self.owned(port):
                                break
                            # Ollama's cooperative unload (no prompt). It is
                            # scheduled by the model runner, not a process kill.
                            response = session.post('http://127.0.0.1:11435/api/generate',
                                json={'model': model, 'keep_alive': 0, 'stream': False},
                                timeout=3, allow_redirects=False)
                            self.json_response(response)
                            requested.append(model)
                        remaining = self._ollama_models(session) if self.owned(port) else models
                        released = sum(model not in remaining for model in requested)
                        status = 'unloaded' if released and not remaining else 'requested' if requested else 'busy'
                        if len(models) > 8 or (requested and remaining):
                            status = 'partial'
                        results.append({'engine':name,'status':status, 'models_unloaded': released})
                    else:
                        if not self._idle_comfy(session, port):
                            results.append({'engine':name,'status':'busy'})
                            continue
                        if (canceled and canceled.is_set()) or self.busy() or not self.owned(port):
                            results.append({'engine':name,'status':'busy'})
                            continue
                        response = session.post(f'http://127.0.0.1:{port}/free',
                            json={'unload_models': True, 'free_memory': True}, timeout=3, allow_redirects=False)
                        if not 200 <= response.status_code < 300:
                            raise ValueError('Release request not accepted.')
                        results.append({'engine':name,'status':'requested'})
                except (requests.RequestException, ValueError, TypeError, KeyError):
                    results.append({'engine':name,'status':'unavailable'})
        if not results:
            message = 'No idle Creative Studio-owned engines to release. External engines were left alone.'
        else:
            wording = {
                'unloaded': 'model unload confirmed', 'requested': 'release requested',
                'partial': 'partial release; some models remain loaded', 'idle': 'already idle',
                'busy': 'busy, skipped', 'unavailable': 'could not verify release',
            }
            message = '; '.join(row['engine'] + ': ' + wording[row['status']] for row in results) + '.'
            message += ' Check the live VRAM reading for actual memory usage. External engines were left alone.'
        return {'status':'done', 'message':message, 'engines':results}

"""Validate and run user-authored graphs through Creative Studio's existing engines."""
from threading import Event, Lock, Thread


STEPS = {
    'prompt': ('Prompt', None, 'text'),
    'chat': ('Chat', 'text', 'text'),
    'image': ('Generate image', 'text', 'Image'),
    'image-to-3d': ('Image to 3D', 'Image', '3D'),
    'text-to-3d': ('Text to 3D', 'text', '3D'),
    'music': ('Generate music', 'text', 'Audio'),
    'voice': ('Generate voice', 'text', 'Audio'),
}

MODEL_FIELDS = {
    'chat': {'chat': 'Chat model'},
    'image': {'image': 'Image model'},
    'image-to-3d': {'mesh': '3D model'},
    'text-to-3d': {'image': 'Image model', 'mesh': '3D model'},
    'music': {'media': 'Music model'},
    'voice': {'media': 'Voice model'},
}


def plan(nodes, edges):
    if not isinstance(nodes, list) or not isinstance(edges, list) or not 1 <= len(nodes) <= 20 or len(edges) > 20:
        raise ValueError('Use between 1 and 20 steps.')
    indexed = {}
    parents = {}
    for node in nodes:
        if not isinstance(node, dict):
            raise ValueError('Invalid workflow step.')
        ident, kind, text = node.get('id'), node.get('kind'), node.get('text', '')
        if not isinstance(ident, str) or not 1 <= len(ident) <= 64 or ident in indexed or not isinstance(kind,str) or kind not in STEPS:
            raise ValueError('Invalid or duplicate workflow step.')
        if not isinstance(text, str) or len(text) > 2000:
            raise ValueError('Keep prompts under 2,000 characters.')
        if kind == 'prompt' and not text.strip():
            raise ValueError('Enter text in each Prompt step.')
        models=node.get('models',{})
        if not isinstance(models,dict) or any(
            key not in MODEL_FIELDS.get(kind,{}) or not isinstance(value,str) or not 0<len(value)<=160
            for key,value in models.items()
        ):
            raise ValueError('Choose valid models for the workflow step.')
        models=dict(models)
        if 'engine_preset' in node:
            if kind not in ('image','image-to-3d','text-to-3d') or node['engine_preset'] not in ('Fast','Balanced','Quality'):
                raise ValueError('Choose a supported generation preset.')
            models={**models,'engine_preset':node['engine_preset']}
        if 'use_hi3d' in node:
            if STEPS[kind][2]!='3D' or not isinstance(node['use_hi3d'],bool):
                raise ValueError('Choose a valid Hi3D setting for the 3D step.')
            models={**models,'use_hi3d':node['use_hi3d']}
        if 'use_ultratex' in node:
            if STEPS[kind][2]!='3D' or not isinstance(node['use_ultratex'],bool):
                raise ValueError('Choose a valid UltraTex setting for the 3D step.')
            models={**models,'use_ultratex':node['use_ultratex']}
        if 'use_supratex' in node:
            if STEPS[kind][2]!='3D' or not isinstance(node['use_supratex'],bool):
                raise ValueError('Choose a valid SUPRA-Tex setting for the 3D step.')
            if node['use_supratex'] and models.get('use_ultratex'):
                raise ValueError('Choose one texture engine for the 3D step.')
            models={**models,'use_supratex':node['use_supratex']}
            if node['use_supratex']:
                from supratex_windows import texture_options
                settings={key:node[key] for key in ('supratex_size','supratex_max_faces','supratex_seed','supratex_finish','supratex_orientation') if key in node}
                texture_options(settings)
                models.update(settings)
        indexed[ident] = (kind, text, dict(models))
    for edge in edges:
        if not isinstance(edge, list) or len(edge) != 2 or any(not isinstance(end, str) for end in edge):
            raise ValueError('Invalid connection.')
        source, target = edge
        if source not in indexed or target not in indexed or target in parents:
            raise ValueError('Every input can have one connection.')
        if STEPS[indexed[source][0]][2] != STEPS[indexed[target][0]][1]:
            raise ValueError('Connect steps with matching input and output types.')
        parents[target] = source
    order = []
    visited = set()
    for ident, (kind, _, _) in indexed.items():
        if STEPS[kind][1] and ident not in parents:
            raise ValueError(f'Connect the input on {STEPS[kind][0]}.')
    while len(order) < len(indexed):
        ready = [ident for ident in indexed if ident not in visited and
                 (ident not in parents or parents[ident] in visited)]
        if not ready:
            raise ValueError('Remove the circular connection.')
        for ident in ready:
            kind, text, models = indexed[ident]
            order.append((ident, kind, text, parents.get(ident), models))
        visited.update(ready)
    if all(kind == 'prompt' for _, kind, _, _, _ in order):
        raise ValueError('Add an AI step to run this workflow.')
    return order


class WorkflowRun:
    def __init__(self, run_step, stop_step):
        self.run_step, self.stop_step = run_step, stop_step
        self.lock, self.stop = Lock(), Event()
        self.state = {'status': 'Idle', 'steps': {}}

    def snapshot(self):
        with self.lock:
            return {**self.state, 'steps': dict(self.state['steps'])}

    def start(self, run_id, nodes, edges, *, on_finish=None, checkpoint=None, completed=None, blip_permission=False):
        if not isinstance(run_id, str) or not 1 <= len(run_id) <= 64:
            raise ValueError('Invalid workflow ID.')
        order = plan(nodes, edges)
        # A saved or imported node cannot carry consent into a later run.
        for _,kind,_,_,models in order:
            if models.get('mesh') in ('blip512','blip1024'):
                if kind!='image-to-3d' or blip_permission is not True:
                    raise ValueError('Confirm non-commercial BLIP use for this run from the workflow canvas.')
                models['_approved_blip_run']=True
        completed = dict(completed or {})
        if set(completed) != {row[0] for row in order[:len(completed)]}:
            raise ValueError('Completed steps must be a prefix of the reviewed plan.')
        with self.lock:
            if self.state['status'] == 'Running':
                raise ValueError('Wait for the current workflow to finish.')
            self.stop.clear()
            self.state = {'id': run_id, 'status': 'Running', 'message': '', 'steps': {
                ident: {'status': 'Done', 'result': value} for ident, value in completed.items()
            }}
        Thread(target=self._execute, args=(order,on_finish,checkpoint,completed), daemon=True).start()
        return self.snapshot()

    def _execute(self, order, on_finish, checkpoint, results):
        ident=None
        try:
            for step in order:
                if self.stop.is_set():
                    break
                ident, kind, text, source, models = step
                if ident in results:
                    continue
                with self.lock:
                    self.state['steps'][ident] = {'status': 'Running'}
                result = text if kind == 'prompt' else self.run_step(kind, results[source], self.stop, models)
                if self.stop.is_set():
                    break
                if checkpoint:
                    checkpoint(step, result)
                results[ident] = result
                with self.lock:
                    self.state['steps'][ident] = {'status': 'Done', 'result': result}
        except Exception as error:
            with self.lock:
                self.state.update(status='Canceled' if self.stop.is_set() else 'Failed', message=str(error))
                self.state['steps'][ident] = {'status': self.state['status']}
                snapshot={**self.state,'steps':dict(self.state['steps'])}
        else:
            with self.lock:
                self.state['status'] = 'Canceled' if self.stop.is_set() else 'Done'
                if self.stop.is_set() and ident is not None and ident not in results:
                    self.state['steps'][ident] = {'status': 'Canceled'}
                snapshot={**self.state,'steps':dict(self.state['steps'])}
        if on_finish:
            on_finish(snapshot)

    def cancel(self, expected_id=None):
        with self.lock:
            if self.state['status'] != 'Running' or (expected_id is not None and self.state.get('id') != expected_id):
                return
            self.stop.set()
            self.stop_step()

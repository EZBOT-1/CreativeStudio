"""Direct3D stage boundaries, memory checks and optional second-card dispatch."""
import ctypes
import sys
from copy import deepcopy
from pathlib import Path

import requests

from job_control import Cancelled

GIB = 1 << 30
VEC_NODES = ('VecShapeSampler', 'VecShapeDecode')


def commit_free():
    """Windows process commit headroom, including available pagefile backing."""
    if sys.platform == 'win32':
        status = (ctypes.c_ulonglong * 8)()
        status[0] = ctypes.sizeof(status)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return status[4] / GIB
    return float('inf')


def idle(origin):
    try:
        queue = requests.get(origin + '/queue', timeout=3).json()
        return isinstance(queue, dict) and queue.get('queue_running') == [] and queue.get('queue_pending') == []
    except (ValueError, requests.RequestException):
        return False


def release_pixel(service, state):
    # Only a Studio-owned process can be retired. Never kill a listener by port.
    process = getattr(service, 'process', None)
    if process is None or process.poll() is not None or commit_free() >= 38:
        return
    if service.state.get('running') or service.install_state.get('running') or not idle('http://127.0.0.1:8190'):
        return
    from job_control import stop_process
    state['message'] = 'Releasing idle PixelArtistry memory for Direct3D'
    stop_process(process)
    process.wait(timeout=15)
    if service.process is process:
        service.process = None


def release(origin, state, event, *, worker=False):
    # The child imports a separate copy of torch. Evict CPU graph objects too.
    if event.is_set():
        raise Cancelled()
    state.update(prompt_id=None, stage_percent=None, message='Releasing previous stage memory')
    if idle(origin):
        response = requests.post(origin + '/free', json={'unload_models': True, 'free_memory': True}, timeout=10)
        response.raise_for_status()
        # ComfyUI consumes the flags asynchronously on its execution thread.
        if event.wait(1):
            raise Cancelled()
    if worker:
        # The 1536 worker used up to 15.3 GiB of additional commit in local tests.
        for _ in range(12):
            if commit_free() >= 17:
                return
            if event.wait(.5):
                raise Cancelled()
        remaining = commit_free()
        if remaining < 17:
            raise RuntimeError(f'Direct3D needs more Windows virtual memory to start safely ({remaining:.1f} GiB available). '
                               'Close memory-heavy apps, then refine the saved starting mesh in 3D Editing.')


def can_split(api, schema):
    save = api.get('402', {})
    refine = api.get('407', {})
    mesh = save.get('inputs', {}).get('mesh')
    return (save.get('class_type') == 'SaveGLB' and isinstance(mesh, list)
            and refine.get('class_type') == 'Direct3DRefineConnectedClean'
            and mesh == refine['inputs'].get('coarse_mesh')
            and 'Direct3DRefineFileClean' in schema and 'Direct3DMeshPathClean' in schema)


def from_checkpoint(api, path, outputs):
    from direct3d_workflow import select_outputs
    graph = deepcopy(api)
    key = str(max(int(k) for k in graph if k.isdecimal()) + 1)
    graph[key] = {'class_type': 'Direct3DMeshPathClean',
                  'inputs': {'absolute_or_input_relative_path': str(Path(path).resolve(strict=True))}}
    refine = graph['407']
    refine['class_type'] = 'Direct3DRefineFileClean'
    del refine['inputs']['coarse_mesh']
    refine['inputs']['coarse_mesh_path'] = [key, 0]
    return select_outputs(graph, outputs)


def route_vecshape(graph, schema, devices, preferences):
    mode = preferences.get('gpu_tab_routes', {}).get('three', 'auto')
    if mode != 'both' and not (mode == 'auto' and preferences.get('use_multiple_gpus')):
        return graph
    if len(devices) < 2 or any(d.get('type') != 'cuda' for d in devices[:2]):
        return graph
    # These are local CUDA ordinals in the engine's visibility mask, not nvidia-smi indices.
    main, helper = devices[:2]
    if main.get('index') != 0 or helper.get('index') != 1 or helper.get('vram_free', 0) < 7 * GIB:
        return graph
    if not all('CreativeStudioSecond' + kind in schema for kind in VEC_NODES):
        return graph
    if not set(VEC_NODES).issubset(node['class_type'] for node in graph.values()):
        return graph
    routed = deepcopy(graph)
    for node in routed.values():
        if node['class_type'] in VEC_NODES:
            node['class_type'] = 'CreativeStudioSecond' + node['class_type']
    return routed


def run_coarse(app, origin, schema, graph, state, event, run):
    from app_settings import load
    if not any(n['class_type'] == 'VecShapeSampler' for n in graph.values()):
        return run(graph, 'Building the starting mesh')
    try:
        devices = requests.get(origin + '/system_stats', timeout=5).json()['devices']
    except (requests.RequestException, KeyError, ValueError, TypeError):
        devices = []
    routed = route_vecshape(graph, schema, devices, load(app))
    if routed is graph:
        return run(graph, 'Building the VecShape mesh')
    route = f"VecShape on {devices[1]['name']} · Direct3D on {devices[0]['name']}"
    state['direct3d_route'] = route
    try:
        return run(routed, route)
    except RuntimeError as error:
        if isinstance(error, Cancelled) or not any(t in str(error).lower() for t in
                ('out of memory', 'no kernel image', 'invalid device ordinal', 'secondary gpu unavailable')):
            raise
        release(origin, state, event)
        state['direct3d_route'] = 'Secondary GPU unavailable · using the primary GPU'
        return run(graph, 'Retrying VecShape on the primary GPU')

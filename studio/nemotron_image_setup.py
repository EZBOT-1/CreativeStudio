"""Set up Nemotron Image in the shared ComfyUI runtime."""
from pathlib import Path
import re
from tempfile import TemporaryDirectory

NODE_REVISION = '8f0d8e2d26814d815adbc1d93a3935e5faf417c7'
NODE_SHA256 = '76a48aaf48b77833c7186c1a99cf43820bbe6d40e885e1c95f0ee026eb9e0c5b'


def nodes_path(root):
    return Path(root)/'ComfyUI_windows_portable/ComfyUI/custom_nodes'/('CreativeStudio-Nemotron-'+NODE_REVISION[:8])


def nodes_ready(root):
    folder=nodes_path(root)
    return all((folder/name).is_file() for name in ('__init__.py','nodes.py','nemotron_image/loader.py'))


def hardware_error(hardware):
    if not hardware.get('cuda_driver_detected'):
        return 'Nemotron requires an NVIDIA CUDA GPU.'
    cards=hardware.get('gpus', [])
    if not any((card.get('vram_gb') or 0)>=8 for card in cards):
        return 'Nemotron requires at least 8 GB of NVIDIA VRAM and enough system RAM to offload.'
    return ''


def split_cards(hardware, preferences, tab=None):
    from gpu_distribution import selected_cards
    cards = selected_cards(hardware, preferences, minimum_compute=8, minimum_vram=8,
                           supports_split=True, auto_split=preferences['use_multiple_gpus'], tab=tab)
    if len(cards) == 2 and sum(card['vram_gb'] - preferences['gpu_reserve_gb'] for card in cards) >= 21:
        return cards
    return []


def configure_gpu_split(app, graph, schema):
    from app_settings import load
    from auto_device import local_hardware
    from gpu_distribution import gpu_tab
    preferences = load(app)
    tab = gpu_tab.get() or 'image'
    hardware = local_hardware()
    if not split_cards(hardware, preferences, tab):
        if preferences['gpu_tab_routes'].get(tab) == 'both':
            raise ValueError('Nemotron needs two compatible NVIDIA GPUs with enough combined VRAM. Select Auto or one GPU for the configured fallback.')
        return
    if 'NemotronImageGenerateSharded' not in schema:
        raise RuntimeError('Restart the Creative Studio image engine to load the dual-GPU Nemotron node.')
    for node in list(graph.values()):
        if node['class_type'] != 'NemotronImageGenerate':
            continue
        inputs = node['inputs']
        source = inputs.pop('model')[0]
        inputs.update(model_name=graph[source]['inputs']['model_name'], reserve_gb=preferences['gpu_reserve_gb'])
        node['class_type'] = 'NemotronImageGenerateSharded'
        del graph[source]


def require_memory(app, tab=None):
    from auto_device import local_hardware
    from app_settings import load
    hardware=local_hardware()
    reason=hardware_error(hardware)
    if reason:
        raise ValueError(reason)
    from gpu_distribution import gpu_tab, selected_cards
    preferences = load(app)
    tab = tab or gpu_tab.get() or 'image'
    from nemotron_vram import check_windows_commit
    if split_cards(hardware, preferences, tab):
        check_windows_commit(28)
        return
    check_windows_commit(16)
    cards = selected_cards(hardware, preferences, minimum_compute=8, minimum_vram=8, tab=tab)
    if not preferences['ram_offload'] and not any(card['vram_gb'] >= 28 for card in cards):
        raise ValueError('Choose Both GPUs in Settings if they have enough VRAM for Nemotron, or enable RAM offloading.')


def install_nodes(setup):
    if nodes_ready(setup.root):
        return
    destination=nodes_path(setup.root)
    version_file=destination.parent.parent / 'comfyui_version.py'
    version=re.search(r"(\d+)\.(\d+)\.\d+",version_file.read_text(encoding='utf-8'))
    if not version or tuple(map(int,version.groups()))<(0,44):
        raise ValueError('Nemotron requires shared ComfyUI 0.44 or later.')
    name='ComfyUI-Nemotron-Image-'+NODE_REVISION
    archive=setup.download('https://codeload.github.com/PedroMarinhoDev/ComfyUI-Nemotron-Image/zip/'+NODE_REVISION,
                           name+'.zip',NODE_SHA256)
    destination.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(prefix='nemotron-',dir=destination.parent.parent) as temporary:
        setup.unzip(archive,temporary)
        source=Path(temporary)/name
        if not (source/'nemotron_image/loader.py').is_file():
            raise RuntimeError('The verified Nemotron node archive is incomplete.')
        source.rename(destination)

def select_weights(graph, schema, files):
    """Use the exact catalog weights and the engine’s native path spelling."""
    choices={file['directory']:file['destination_name'] for file in files}
    for node in graph.values():
        kind=node['class_type']
        if kind=='NemotronImageLoader':
            field,directory='model_name','diffusion_models'
        elif kind=='NemotronImageDecoderLoader':
            field,directory='vae_name','vae'
        else:
            continue
        spec=schema[kind]['input']['required'][field]
        names=spec[0] if isinstance(spec[0],list) else spec[1]['options']
        expected=Path(choices[directory]).as_posix().casefold()
        actual=next((name for name in names if Path(name).as_posix().casefold()==expected),None)
        if actual is None:
            raise ValueError('ComfyUI could not find '+choices[directory]+'. Review or repair Nemotron in Manage Models.')
        node['inputs'][field]=actual

    if 'vae' in schema.get('NemotronImageGenerate', {}).get('input', {}).get('optional', {}):
        for node in graph.values():
            if node['class_type'] == 'VAEDecode':
                samples = node['inputs'].get('samples')
                if isinstance(samples, list) and graph[samples[0]]['class_type'] == 'NemotronImageGenerate':
                    graph[samples[0]]['inputs']['vae'] = node['inputs']['vae']

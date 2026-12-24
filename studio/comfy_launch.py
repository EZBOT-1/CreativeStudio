"""Launch ComfyUI with a Windows checkpoint-loading workaround for 3D models."""
import os, sys, runpy, json
from pathlib import Path
app_dir=Path(__file__).resolve().parent
root=app_dir.parent
comfy_dir=root/'ComfyUI_windows_portable'/'ComfyUI'
os.chdir(comfy_dir)
sys.path.insert(0,str(app_dir))
sys.path.insert(0,str(comfy_dir))
sys.argv=[str(comfy_dir/'main.py'),'--listen','127.0.0.1','--port','8188','--disable-fast-disk','--disable-async-offload','--disable-dynamic-vram','--preview-method','auto']
editor_paths=app_dir/'workflow-editor-paths.yaml'
from model_storage import comfy_model_paths
args,extra_models=comfy_model_paths(app_dir,comfy_dir)
sys.argv+=args
paths='creative_studio:\n  custom_nodes: '+json.dumps(str(app_dir/'assets/comfy-extensions'))+'\n'+extra_models
editor_paths.write_text(paths,encoding='utf-8')
sys.argv+=['--extra-model-paths-config',str(editor_paths)]
from auto_device import select
from app_settings import load
preferences=load(app_dir)
if select()['device']=='cpu':
    sys.argv+=['--cpu']
else:
    sys.argv+=['--reserve-vram',str(preferences['gpu_reserve_gb'])]
    if ',' in os.environ.get('CUDA_VISIBLE_DEVICES','') or ('CUDA_VISIBLE_DEVICES' not in os.environ and preferences['use_multiple_gpus']):
        sys.argv+=['--cuda-device','all']
    # A single routed device also runs quantized Qwen clay encoders on Windows.
    if sys.platform=='win32':
        sys.argv+=['--disable-cuda-malloc','--disable-pinned-memory']
    if not preferences['ram_offload']:
        sys.argv+=['--gpu-only']
import comfy_weight_loading
runpy.run_path(str(comfy_dir/'main.py'),run_name='__main__')

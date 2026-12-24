"""Dedicated port and node search path; existing ComfyUI remains untouched."""
from pathlib import Path
import sys,os,runpy,json
os.environ['PYTHONIOENCODING']='utf-8'
for stream in (sys.stdout,sys.stderr):
    if hasattr(stream,'reconfigure'):stream.reconfigure(encoding='utf-8',errors='replace')
app=Path(os.environ.get('STUDIO_APP_DIR',Path(__file__).resolve().parent));root=Path(os.environ.get('CREATIVE_STUDIO_HOME',app.parent))
base=root/'ComfyUI_windows_portable/ComfyUI';nodes=root/'PixelBackends/nodes'
config=root/'PixelBackends/node-paths.yaml'
from model_storage import comfy_model_paths,managed_folder
model_args,extra_models=comfy_model_paths(app,base,pixel=True)
config.write_text('pixel_studio:\n  custom_nodes: '+json.dumps(str(nodes))+'\ncreative_studio:\n  custom_nodes: '+json.dumps(str(app/'assets/comfy-extensions'))+'\n'+extra_models,encoding='utf-8')
os.chdir(base);sys.path.insert(0,str(base))
os.environ.setdefault('ATTN_BACKEND','sdpa');os.environ.setdefault('SPARSE_ATTN_BACKEND','sdpa')
os.environ['TORCH_HOME']=str(managed_folder(root/'CreativeStudio','PixelBackends/torch'))
os.environ.setdefault('PYTORCH_CUDA_ALLOC_CONF','backend:cudaMallocAsync')
# The upstream feature extractor requests GitHub HEAD through torch.hub.
# Resolve it to the pinned, preinstalled local source so inference stays local.
import torch
original_hub_load=torch.hub.load
def local_hub(repo,*args,**kwargs):
    if str(repo).split(':')[0]=='valeoai/NAF':
        candidates=list((root/'PixelBackends/source').glob('NAF-*'))
        if len(candidates)!=1:raise RuntimeError('Install the pinned NAF helper from the model library first.')
        kwargs['source']='local';repo=str(candidates[0])
    return original_hub_load(repo,*args,**kwargs)
torch.hub.load=local_hub
# UltraTex's Klein weights can fault when ComfyUI moves a tensor backed by
# the read-only GGUF mapping. Use writable CPU storage for this checkpoint.
if os.name=='nt':
    import gguf
    class StudioGGUFReader(gguf.GGUFReader):
        def __init__(self,path,*args,**kwargs):
            super().__init__(path,*args,**kwargs)
            if Path(path).name.lower()=='flux-2-klein-base-9b-q4_0.gguf':
                self.tensors=[tensor._replace(data=tensor.data.copy()) for tensor in self.tensors]
    gguf.GGUFReader=StudioGGUFReader
sys.argv=[str(base/'main.py'),'--listen','127.0.0.1','--port','8190','--extra-model-paths-config',str(config),'--disable-dynamic-vram','--disable-async-offload','--disable-fast-disk']
sys.argv+=model_args
conservative = os.environ.get('STUDIO_PIXEL_CONSERVATIVE') == '1'
if conservative:
    # PyTorch is already imported. Keep ComfyUI from switching the allocator at startup.
    sys.argv.append('--disable-cuda-malloc')
from auto_device import local_hardware
from app_settings import load
preferences=load(app)
vram=max((g.get('vram_gb') or 0 for g in local_hardware().get('gpus',[])),default=0)
reserve=max(preferences['gpu_reserve_gb'],2 if 0<vram<=16 else 1)
sys.argv+=['--reserve-vram',str(reserve)]
if not preferences['ram_offload']:
    sys.argv+=['--gpu-only']
elif conservative:
    sys.argv+=['--lowvram']
import trellis_native
trellis_native.install()
from pixel_export_compat import install
install()
runpy.run_path(str(base/'main.py'),run_name='__main__')

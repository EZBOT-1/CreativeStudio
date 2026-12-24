"""Choose a supported PyTorch wheel family before downloading any GPU libraries."""
from functools import lru_cache
import time
PAIRS={'2.6.0':'0.21.0','2.7.1':'0.22.1','2.8.0':'0.23.0','2.11.0':'0.26.0','2.14.1':'0.29.1'}

@lru_cache(maxsize=1)
def local_hardware():
    from hardware import scan
    return scan()

def trellis_blackwell_error(hardware):
    if hardware.get('scanning'):
        return 'Wait for the GPU scan to finish.'
    cuda=hardware.get('cuda_driver_api') or {}
    if (cuda.get('version') or 0)<12080:
        return 'Requires an NVIDIA driver that supports CUDA 12.8 or newer.'
    primary=next((d for d in cuda.get('devices',[]) if d.get('index')==0),{})
    if primary.get('compute_capability')!=12.0 or (primary.get('vram_gb') or 0)<15.5:
        return 'The default CUDA device must be a Blackwell sm_120 GPU with at least 16 GB of VRAM.'
    return None

def select(hardware=None,version='2.11.0',device=None,strict_cuda=None):
    hardware=hardware or local_hardware();cuda=hardware.get('cuda_driver_api') or {};devices=cuda.get('devices',[])
    if version not in PAIRS:raise ValueError('No verified Torch/torchvision package pair for '+version)
    capability=max((d.get('compute_capability',0) for d in devices),default=0);driver=cuda.get('version',0)
    available=bool(hardware.get('cuda_driver_detected')) and device!='cpu'
    if strict_cuda:
        if not available or driver<12080 or capability<8:
            reason = ('This PixelArtistry runtime requires an Ampere-generation NVIDIA GPU or newer for its compiled kernels.'
                      if capability and capability<8 else
                      'This PixelArtistry runtime requires an NVIDIA GPU with a CUDA 12.8-capable driver.')
            return {'compatible':False,'reason':reason,'device':'cpu','index':None,'packages':[]}
        family='cu128';version='2.8.0';reason='Pinned CUDA geometry wheels match this GPU/runtime.'
    elif not available:
        family='cpu';reason='CPU backend selected; no compatible CUDA driver was detected.'
    elif capability and capability<5:
        family='cpu';reason='This older GPU is outside the supported current PyTorch architecture set; CPU backend selected.'
    elif capability and capability<7.5 or driver and driver<12060:
        if driver and driver<11080:family='cpu';reason='Driver is too old for the available CUDA builds; CPU backend selected.'
        else:family='cu118';version=version if version in {'2.6.0','2.7.1'} else '2.7.1';reason='CUDA 11.8 selected for the older GPU or driver.'
    elif capability>=12:
        if driver and driver<12080:return {'compatible':False,'device':'cuda','packages':[],'reason':'RTX 50-series generation needs a newer NVIDIA driver before this CUDA backend can be validated.','index':None}
        if version=='2.6.0':return {'compatible':False,'device':'cuda','packages':[],'reason':'This backend pins PyTorch 2.6, which does not support RTX 50-series CUDA kernels. Its native backend needs a compatible version update.','index':None}
        family='cu128';reason='CUDA 12.8 supports this RTX 50-series GPU.'
    elif driver and driver<12080:
        family='cu126';reason='CUDA 12.6 selected for the detected driver.'
    else:family='cu128';reason='CUDA 12.8 selected for the supported GPU and driver.'
    # Geometry backends keep their exact pinned torch family; general engines
    # may use the older supported family for pre-Turing hardware.
    if version=='2.6.0' and family=='cu128':family='cu126';reason='This backend pins PyTorch 2.6; its supported CUDA 12.6 wheel is selected.'
    packages=['torch=='+version,'torchvision=='+PAIRS[version]]
    if version!='2.14.1':packages.append('torchaudio=='+version)
    return {'compatible':True,'device':'cpu' if family=='cpu' else 'cuda','torch':version,'cuda':None if family=='cpu' else family[2:],
            'index':'https://download.pytorch.org/whl/'+family,'packages':packages,'reason':reason,'compute_capability':capability or None,'driver_cuda_api':driver or None}

"""BiRefNet native tensor adapter. Only the app-managed, reviewed architecture and weights."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time

ARCH = '7c5f81dab9a8362592057407a634281a6ab02df76455f089edd3792a2bd439e3'
WEIGHTS = '9ab37426bf4de0567af6b5d21b16151357149139362e6e8992021b8ce356a154'
MODEL = 'birefnet'
_net = None

def files(root):
    base=Path(root)/'ComfyUI_windows_portable/ComfyUI'
    return (Path(root)/'Runtimes/pixel-comfy/Scripts/python.exe',base,
            base/'comfy/background_removal/birefnet.py',
            base/'models/background_removal/birefnet.safetensors')

def ready(root):
    py,base,arch,weights=files(root)
    try:
        return py.is_file() and weights.stat().st_size==444473596 and hashlib.sha256(arch.read_bytes()).hexdigest()==ARCH
    except OSError:return False

def infer(folder,request):
    global _net
    import sys
    begin=time.monotonic()
    hit=_net is not None
    device=request['device']
    if not hit:
        _,base,arch,weights=files(request['root'])
        for file,expected in ((arch,ARCH),(weights,WEIGHTS)):
            with file.open('rb') as stream:
                if hashlib.file_digest(stream,'sha256').hexdigest()!=expected:
                    raise ValueError('BiRefNet dependency does not match the reviewed version. Verify shared model files.')
        sys.path.insert(0,str(base))
        from comfy.cli_args import args
        args.cpu=device=='cpu'
        import comfy.ops
        from comfy.background_removal.birefnet import BiRefNet
        from safetensors.torch import load_file
        import torch
        dtype=torch.float16 if device=='cuda' else torch.float32
        model=BiRefNet({},dtype,torch.device('cpu'),comfy.ops.manual_cast)
        model.load_state_dict(load_file(str(weights)),strict=True)
        _net=model.eval().to(device)
    import torch
    import numpy as np
    from PIL import Image, ImageChops
    if device=='cuda':
        torch.cuda.synchronize()
        torch.cuda.reset_peak_memory_stats()
    started=time.monotonic()
    (folder/'loaded').touch()
    with Image.open(folder/'input.png') as original,torch.inference_mode():
        rgba=original.convert('RGBA')
        rgb=np.asarray(rgba.convert('RGB'),dtype=np.float32)
        x=torch.from_numpy(rgb).permute(2,0,1).unsqueeze(0).to(device).div_(255.)
        resize=torch.nn.functional.interpolate
        pixels=resize(x,(1024,1024),mode='bicubic',align_corners=False,antialias=True)
        pixels=pixels.mul(255).clamp_(0,255).round_().div_(255)
        logits=_net(pixel_values=pixels)
        if not torch.isfinite(logits).all():raise ValueError('Nonfinite mask')
        alpha=resize(logits,rgba.size[::-1],mode='bicubic',align_corners=False).sigmoid()
        mask=Image.fromarray((1-(1-alpha[0,0])).mul(255).clamp_(0,255).byte().cpu().numpy())
        rgba.putalpha(ImageChops.darker(mask,rgba.getchannel('A')))
        if not rgba.getchannel('A').getbbox():raise ValueError('BiRefNet returned an empty subject.')
        rgba.save(folder/'result.png')
    metrics=dict(device=device,dtype='float16' if device=='cuda' else 'float32',model_load_seconds=started-begin,cache_hit=hit,
                 generation_seconds=time.monotonic()-started)
    if device=='cuda':metrics.update(peak_allocated_vram_gb=torch.cuda.max_memory_allocated()/2**30)
    (folder/'metrics.json').write_text(json.dumps(metrics))

def choose_device(app,requested=None):
    """Use only a compatible, selected CUDA card with verified headroom.

    Automatic may use CPU, but an explicit CUDA/device assignment never silently
    runs on another GPU or CPU. CPU remains full precision.
    """
    from app_settings import load
    from gpu_distribution import primary_cuda_environment,gpu_tab
    from hardware import query_live_gpus
    from subprocess import SubprocessError
    if requested not in (None,'cuda','cpu'):raise ValueError('Unsupported BiRefNet device.')
    if requested=='cpu':return 'cpu',{'CUDA_VISIBLE_DEVICES':''}
    prefs=load(app)
    explicit=prefs.get('gpu_tab_routes',{}).get(gpu_tab.get(),'auto') in ('gpu1','gpu2','both')
    env=primary_cuda_environment(app=app,minimum_compute=8,minimum_vram=5)
    token=env.get('CUDA_VISIBLE_DEVICES')
    match=None
    if isinstance(token,str) and token and ',' not in token:
        try:samples=query_live_gpus() or []
        except (OSError,ValueError,RuntimeError,SubprocessError):samples=[]
        matches=[g for g in samples if token.lower()==str(g.get('uuid') or '').lower() or token==str(g.get('smi_index'))]
        if len(matches)==1:match=matches[0]
    if match and isinstance(match.get('free_gb'),(int,float)) and match['free_gb']>=max(5,3.2+float(prefs.get('gpu_reserve_gb',1))):
        return 'cuda',env
    if requested=='cuda' or explicit:raise ValueError('Selected BiRefNet CUDA GPU is unavailable or has insufficient free VRAM. Free VRAM or choose a supported device.')
    return 'cpu',{'CUDA_VISIBLE_DEVICES':''}


def remove(app,root,image,state,event,device=None):
    from engine_runtime import CACHE
    from hardware import ram_usage
    from PIL import Image
    from job_control import Cancelled
    if not ready(root):
        raise ValueError('Native BiRefNet needs the matching shared checkpoint and PixelArtistry runtime. Verify them or select External.')
    py,base,arch,weights=files(root)
    device,selected=choose_device(app,device)
    env=dict(os.environ,HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',**selected)
    ram=ram_usage()
    if ram and ram['total_gb']-ram['used_gb']<4+image.width*image.height*36/2**30:
        raise ValueError('Insufficient free system memory for the foreground mask. Close unused applications and retry.')
    if event.is_set():raise Cancelled()
    with tempfile.TemporaryDirectory(dir=app) as tmp:
        folder=Path(tmp)
        image.save(folder/'input.png')
        request=dict(adapter='birefnet',model_id=MODEL,model_path=str(weights),root=str(root),device=device,offload=False)
        (folder/'request.json').write_text(json.dumps(request),encoding='utf-8')
        state.update(engine_stage='loading',generation_stage='Loading BiRefNet',message='Loading BiRefNet on '+device.upper())
        def poll():
            if (folder/'loaded').exists():
                state.update(engine_stage='running',generation_stage='Separating foreground',message='Separating foreground on '+device.upper())
        result=CACHE.run(py,app,folder,env,request,event,poll)
        if result.returncode:
            from engine_registry import redact
            raise RuntimeError('Native BiRefNet failed. '+redact(result.stderr.strip().splitlines()[-1] if result.stderr.strip() else 'Check runtime dependencies.'))
        with Image.open(folder/'result.png') as im:
            if im.mode!='RGBA' or im.size!=image.size:raise ValueError('Unexpected foreground mask dimensions.')
            output=im.copy()
        state.update(metrics=json.loads((folder/'metrics.json').read_text()),engine_stage='running')
        return output

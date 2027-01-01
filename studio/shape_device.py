"""Hardware admission for the currently CUDA-only local shape workers.

Do not silently start on a different GPU or pretend that a Windows CUDA
worker can run on AMD/Intel/CPU. These are conservative measured headroom
requirements; unsupported devices can still run compatible external workflows.
"""
from subprocess import SubprocessError
from gpu_distribution import primary_cuda_environment
from hardware import query_live_gpus

# CAS weights and existing worker require 11 GiB; BLIP 1024 measured ~7.9 GiB
# reserved on the reviewed Windows Blackwell path. Leave a VRAM safety margin.
BUDGETS={'cas4':(11,11),'blip512':(10,9),'blip1024':(10,9)}

def cuda_for_shape(app,key,*,check_headroom=True,hardware=None):
    if key not in BUDGETS:raise ValueError('Unknown shape engine.')
    total,free=BUDGETS[key]
    opts=dict(app=app,minimum_compute=8,minimum_vram=total)
    if hardware is not None:opts["hardware"]=hardware
    env=primary_cuda_environment(**opts)
    token=env.get('CUDA_VISIBLE_DEVICES')
    if not isinstance(token,str) or not token or ',' in token:
        raise ValueError(f'This native shape worker requires a selected compatible NVIDIA CUDA GPU with at least {total} GiB VRAM. Use a compatible external workflow on other GPUs.')
    if check_headroom:
        try:samples=query_live_gpus() or []
        except (OSError,ValueError,RuntimeError,SubprocessError):samples=[]
        # UUID is preferred; an ordinal can safely match the physical SMI index
        # only if that is exactly the token produced by the selected card.
        matches=[s for s in samples if token.lower()==str(s.get('uuid') or '').lower() or token==str(s.get('smi_index'))]
        if len(matches)!=1 or not isinstance(matches[0].get('free_gb'),(int,float)) or matches[0]['free_gb']<free:
            raise ValueError(f'This native shape worker needs at least {free} GiB free VRAM on the selected CUDA device. Finish other GPU jobs or choose a compatible workflow.')
    return env

def shape_hardware_status(app,key,hardware=None):
    try:
        cuda_for_shape(app,key,check_headroom=False,hardware=hardware)
    except (ValueError,OSError,RuntimeError,SubprocessError) as exc:
        return False,str(exc)
    return True,''

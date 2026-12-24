"""Windows DLL setup and local checkpoint mapping for the isolated UniRig runtime."""
import os,sys,runpy
from pathlib import Path
base=Path(sys.argv[1]).resolve();operation=sys.argv[2];args=sys.argv[3:]
os.chdir(base);sys.path.insert(0,str(base))
os.environ['HF_HOME']=str(base/'cache');os.environ['ATTN_IMPLEMENTATION']='eager';os.environ['WANDB_MODE']='disabled'
handles=[os.add_dll_directory(str(p)) for p in (Path(sys.prefix)/'Lib/site-packages/nvidia').glob('*/bin')]
torch_lib=Path(sys.prefix)/'Lib/site-packages/torch/lib'
if torch_lib.is_dir():handles.append(os.add_dll_directory(str(torch_lib)))
if operation=='infer':
    from model_storage import managed_folder
    checkpoints=managed_folder(base.parent/'CreativeStudio','UniRig/checkpoints').resolve()
    import torch
    import lightning.fabric.plugins.io.torch_io as checkpoint_io
    def trusted_checkpoint(self,path,map_location=None,weights_only=None):
        resolved=Path(path).resolve()
        allowed={checkpoints/'skeleton/articulation-xl_quantization_256/model.ckpt',checkpoints/'skin/articulation-xl/model.ckpt'}
        if resolved not in allowed:raise ValueError('Only the verified official UniRig checkpoints may be loaded')
        return torch.load(str(resolved),map_location=map_location or 'cpu',weights_only=False)
    checkpoint_io.TorchCheckpointIO.load_checkpoint=trusted_checkpoint
    from transformers import AutoConfig
    original_config=AutoConfig.from_pretrained
    def local_config(*args,**kwargs):
        if kwargs.get('pretrained_model_name_or_path')=='facebook/opt-350m':kwargs['pretrained_model_name_or_path']=str(base/'opt-config')
        elif args and args[0]=='facebook/opt-350m':args=(str(base/'opt-config'),)+args[1:]
        return original_config(*args,**kwargs)
    AutoConfig.from_pretrained=local_config
    from src.inference import download
    def local_checkpoint(name):
        relative=name.removeprefix('experiments/')
        local=checkpoints/relative
        if not local.is_file():raise FileNotFoundError('Install the official UniRig checkpoint: '+str(local))
        return str(local)
    download.download=local_checkpoint
    sys.argv=['run.py']+args;runpy.run_path(str(base/'run.py'),run_name='__main__')
elif operation=='extract':
    sys.argv=['extract']+args;runpy.run_module('src.data.extract',run_name='__main__')
elif operation=='merge':
    sys.argv=['merge']+args;runpy.run_module('src.inference.merge',run_name='__main__')
else:raise ValueError('Unknown rigging operation')

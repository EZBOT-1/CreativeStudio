"""Native TRELLIS.2 material loader for the pinned Pixel engine. No downloads."""
from functools import wraps
from importlib.machinery import PathFinder
import json
import logging
from pathlib import Path
import sys

FLOWS = {f'slat_flow_imgshape2tex_dit_1_3B_{size}_bf16' for size in (512,1024)}


def flow_key(key):
    head,sep,rest=key.partition('.')
    return {'time_in':'t_embedder','guidance_in':'adaLN_modulation.1',
            'img_in':'input_layer','final_layer':'out_layer','blk':'blocks'}.get(head,head)+sep+rest


def read_native(cls, config_file, model_file):
    """Restore original modules before sampling. Never initialize missing weights at random."""
    import torch
    import gguf
    from gguf.quants import dequantize
    import numpy as np
    config=json.loads(Path(config_file).read_text(encoding='utf-8'))
    args=config['args']
    if config['name']!='SLatFlowModel' or (args['in_channels'],args['out_channels'])!=(64,32):
        raise ValueError('Incorrect TRELLIS.2 material configuration. Repair the native texture model.')
    with torch.device('meta'):
        model=cls(**args)
    # Rotary frequencies are plain tensors, not part of the state dictionary.
    for layer in model.modules():
        if getattr(getattr(layer,'freqs',None),'is_meta',False):
            freq=torch.arange(layer.freq_dim,dtype=torch.float32,device='cpu')/layer.freq_dim
            layer.freqs=layer.rope_freq[0]/(layer.rope_freq[1]**freq)
    expected=model.state_dict()
    reader=gguf.GGUFReader(str(model_file))
    state={}
    for tensor in reader.tensors:
        name=flow_key(tensor.name)
        if name not in expected or name in state:
            raise ValueError(f'Unexpected or duplicate TRELLIS.2 texture tensor {name}')
        target=expected[name]
        shape=tuple(map(int,reversed(tensor.shape)))
        if int(np.prod(shape))!=target.numel() or (shape!=tuple(target.shape) and shape!=(target.numel(),)):
            raise ValueError(f'Invalid TRELLIS.2 texture shape for {name}: {shape}')
        values=dequantize(tensor.data,tensor.tensor_type)
        if not np.isfinite(values).all():
            raise ValueError(f'Non-finite TRELLIS.2 texture weights at {name}. Repair the model.')
        # Never let a mapping or GGMLTensor subclass propagate into sparse operators.
        if not values.flags.writeable or np.shares_memory(values,tensor.data):
            values=values.copy()
        state[name]=torch.from_numpy(values).reshape(target.shape).to(dtype=target.dtype)
        del values
    model.load_state_dict(state,strict=True,assign=True)
    for layer in model.modules():
        if any(isinstance(x,torch.Tensor) and x.is_meta for x in vars(layer).values()):
            raise RuntimeError('Incomplete native TRELLIS.2 texture initialization.')
    logging.info('TRELLIS.2 native material pass: validated %d tensors from %s',len(state),Path(model_file).name)
    model._studio_native=True
    return model.eval().requires_grad_(False)


def wrap_loader(module):
    original=module.from_pretrained
    @wraps(original)
    def load(path,*args,**kwargs):
        name=Path(path).name
        if (name not in FLOWS or args or not kwargs.get('enable_gguf') or kwargs.get('isPixal3D')
                or kwargs.get('enable_sdnq') or kwargs.get('gguf_quant','').removeprefix('GGUF_')!='Q6_K'):
            return original(path,*args,**kwargs)
        # The structure stage has already registered the pinned local resolver.
        manager=sys.modules.get('trellis2_model_manager')
        if manager is None:
            raise RuntimeError('TRELLIS.2 model resolver missing. Restart the Pixel engine.')
        manager.CURRENT_MODELNAME='Trellis2'
        config,weights,_=manager.resolve_local_path(name,enable_gguf=True,gguf_quant='Q6_K')
        return read_native(module.SLatFlowModel,config,weights)
    module.from_pretrained=load


def wrap_conditioning(module):
    """Carry a second RGB reference only within the current job and material pass."""
    from contextvars import ContextVar
    cls=module.NODE_CLASS_MAPPINGS.get('Trellis2MeshWithVoxelGenerator_GGUF')
    if not cls:return
    pipe=module.Trellis2ImageTo3DPipeline
    if getattr(pipe,'_studio_color',False):return
    color=ContextVar('studio_color',default=None)
    schema=cls.INPUT_TYPES
    process=cls.process
    extract=pipe.get_cond
    texture=pipe.sample_tex_slat

    @classmethod
    def types(cls):
        spec=schema()
        spec.setdefault('optional',{})['studio_color_image']=('IMAGE',)
        return spec

    def run(self,*args,studio_color_image=None,**kwargs):
        value=None
        if studio_color_image is not None:
            value={'images':module.ImageUtils.tensor_batch_to_pil_list(studio_color_image,max_views=1)}
        token=color.set(value)
        try:
            return process(self,*args,**kwargs)
        finally:
            color.reset(token)

    @wraps(extract)
    def condition(self,image,resolution,*args,**kwargs):
        shape=extract(self,image,resolution,*args,**kwargs)
        extra=color.get()
        if extra is not None:
            # Encode both references while DINO is resident, before geometry loads.
            extra[id(shape)]=extract(self,extra['images'],resolution,*args,**kwargs)
        return shape

    @wraps(texture)
    def material(self,cond,flow_model,shape_slat,*args,**kwargs):
        extra=color.get()
        if extra is not None:
            if id(cond) not in extra:
                raise ValueError('Missing TRELLIS.2 color reference for the selected resolution.')
            cond=extra[id(cond)]
        if getattr(flow_model,'_studio_native',False):
            # The shape pass can leave packed tensor subclasses and cached RoPE phases.
            # Use a fresh sparse tensor with the same voxel order in the native flow.
            import torch
            feats=shape_slat.feats.as_subclass(torch.Tensor)
            coords=shape_slat.coords.as_subclass(torch.Tensor)
            shape_slat=type(shape_slat)(feats=feats,coords=coords)
        return texture(self,cond,flow_model,shape_slat,*args,**kwargs)

    cls.INPUT_TYPES=types
    cls.process=run
    pipe.get_cond=condition
    pipe.sample_tex_slat=material
    pipe._studio_color=True


def wrap_export(module):
    wrap_conditioning(module)
    cls=module.NODE_CLASS_MAPPINGS.get('Trellis2OvoxelExportToGLB_GGUF')
    if not cls:return
    original=cls.process
    @wraps(original)
    def export(self,mesh,resolution,texture_size,target_face_num):
        import torch
        attrs=mesh.attrs
        if attrs is None or len(attrs)==0 or len(attrs)!=len(mesh.coords) or attrs.shape[-1]<6:
            raise ValueError('Missing native material channels or mismatched voxel coordinates.')
        grid=round(1/float(mesh.voxel_size))
        if grid<=0 or not torch.isfinite(attrs).all().item():
            raise ValueError('Invalid native texture grid or non-finite material values before UV baking.')
        # Cascade sampling can return a different grid from the menu resolution.
        return original(self,mesh,str(grid),texture_size,target_face_num)
    cls.process=export


class NativeFinder:
    def find_spec(self,fullname,path=None,target=None):
        if fullname=='trellis2_gguf.models' or fullname.endswith('.trellis2_gguf.models'):
            patch=wrap_loader
        elif fullname.endswith('.nodes') and path and any(Path(x).name.lower()=='comfyui-trellis2-gguf' for x in path):
            patch=wrap_export
        else:
            return None
        spec=PathFinder.find_spec(fullname,path)
        if spec and spec.loader:
            execute=spec.loader.exec_module
            def load(module):
                execute(module)
                patch(module)
            spec.loader.exec_module=load
        return spec


def install():
    sys.meta_path.insert(0,NativeFinder())

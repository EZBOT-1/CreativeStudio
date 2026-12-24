"""Run native 3D pipelines in a separately configured CUDA environment."""
import json
import os
from pathlib import Path
import sys


MODELS={
    'trellis-v1': ('TRELLIS v1', 'trellis/pipelines/trellis_image_to_3d.py'),
    'step1x-3d': ('Step1X-3D', 'step1x3d_geometry/models/pipelines/pipeline.py'),
    'triposf': ('TripoSF', 'inference.py'),
}

def trellis_v1_requirements(hardware):
    cuda=hardware.get('cuda_driver_api') or {}
    from gpu_distribution import ranked_cuda_devices
    compatible=ranked_cuda_devices(hardware,minimum_compute=7.5)
    if (cuda.get('version') or 0)<12080 or not compatible:
        return 'TRELLIS v1 setup requires a Turing or newer NVIDIA GPU and a CUDA 12.8-capable driver.'
    if (compatible[0].get('vram_gb') or 0)<11.5:
        return 'This TRELLIS v1 geometry workflow requires a 12 GB or larger GPU.'
    return None

def runtime(folder,model):
    folder=Path(folder)
    label,source=MODELS[model]
    if not (folder/source).is_file():
        raise ValueError(f'Choose the {label} source folder.')
    python=next((path for path in (
        folder/'.venv/Scripts/python.exe',folder/'venv/Scripts/python.exe',folder/'system/python/python.exe',
    ) if path.is_file()),None)
    if python is None:
        raise ValueError(f'The {label} folder needs a configured Windows Python environment in .venv, venv, or system/python.')
    return python


def trellis_sparse_convolution(layer, sample):
    """Run TRELLIS submanifold convolution with PyTorch CUDA kernels."""
    from itertools import product
    import torch

    conv = layer.conv
    if not conv.subm:
        raise RuntimeError('The TRELLIS CUDA fallback supports submanifold convolution only.')
    coords = sample.coords.to(torch.int64)
    features = sample.feats
    kernel = conv.kernel_size
    weights = conv.weight.permute(1, 2, 3, 0, 4).reshape(-1, conv.out_channels, conv.in_channels)
    if tuple(kernel) == (1, 1, 1):
        return sample.replace(torch.nn.functional.linear(features, weights[0], conv.bias))

    radius = [k // 2 * d for k, d in zip(kernel, conv.dilation)]
    spans = (coords[:, 1:].amax(dim=0).tolist() if len(coords) else [0, 0, 0])
    depth, height, width = [n + 2 * r + 1 for n, r in zip(spans, radius)]
    strides = (height * width, width, 1)
    z, y, x = (coords[:, axis] + r for axis, r in enumerate(radius, 1))
    keys = ((coords[:, 0] * depth + z) * height + y) * width + x
    sorted_keys, order = keys.sort()
    result = features.new_zeros((len(coords), conv.out_channels))
    if len(coords):
        offsets = [range(-r, r + 1, d) for r, d in zip(radius, conv.dilation)]
        for weight, offset in zip(weights, product(*offsets)):
            neighbors = keys + sum(step * stride for step, stride in zip(offset, strides))
            positions = torch.searchsorted(sorted_keys, neighbors).clamp_max(len(coords) - 1)
            output_ids = (sorted_keys[positions] == neighbors).nonzero().flatten()
            values = torch.nn.functional.linear(features[order[positions[output_ids]]], weight)
            result[output_ids] += values
    if conv.bias is not None:
        result += conv.bias
    return sample.replace(result)


def trellis_sparse_downsample(layer, sample):
    """Pool sparse features without the half-precision scatter-reduce kernel."""
    import torch
    from trellis.modules.sparse import SparseTensor

    dims = sample.coords.shape[-1] - 1
    factor = layer.factor if isinstance(layer.factor, tuple) else (layer.factor,) * dims
    divisors = sample.coords.new_tensor((1, *factor))
    pooled_coords = sample.coords // divisors
    coords, inverse = pooled_coords.unique(dim=0, sorted=True, return_inverse=True)
    features = sample.feats.float()
    summed = features.new_zeros((len(coords), features.shape[1])).index_add_(0, inverse, features)
    # TRELLIS initializes the scatter target to zero and includes it in the mean.
    counts = features.new_ones(len(coords)).index_add_(0, inverse, features.new_ones(len(inverse)))
    output = SparseTensor((summed / counts[:, None]).to(sample.feats.dtype), coords, sample.shape)
    output._scale = tuple(s // f for s, f in zip(sample._scale, factor))
    output._spatial_cache = sample._spatial_cache
    output.register_spatial_cache(f'upsample_{factor}_coords', sample.coords)
    output.register_spatial_cache(f'upsample_{factor}_layout', sample.layout)
    output.register_spatial_cache(f'upsample_{factor}_idx', inverse)
    return output


def configure_trellis_cuda():
    import torch
    from trellis.modules import sparse

    if not torch.cuda.is_available() or sparse.BACKEND != 'spconv':
        return
    from spconv.cppconstants import COMPILED_CUDA_ARCHS
    capability = torch.cuda.get_device_capability()
    if capability < (12, 0):
        return
    sparse.SparseDownsample.forward = trellis_sparse_downsample
    if capability not in COMPILED_CUDA_ARCHS:
        sparse.SparseConv3d.forward = trellis_sparse_convolution
        print(f'TRELLIS v1 using PyTorch sparse convolution for CUDA compute {capability[0]}.{capability[1]}.', flush=True)


def check_trellis_cuda():
    import torch
    from trellis.modules import sparse

    coords = torch.tensor(
        [[0, 0, 0, 0], [0, 0, 0, 1], [0, 0, 1, 0], [0, 1, 0, 0]],
        device='cuda', dtype=torch.int32,
    )
    features = torch.ones((4, 64), device='cuda', dtype=torch.float16)
    sample = sparse.SparseTensor(features, coords)
    try:
        with torch.inference_mode():
            sparse.SparseDownsample(2)(sample)
            torch.cuda.synchronize()
            sparse.SparseConv3d(64, 64, 3).cuda().half()(sample)
            torch.cuda.synchronize()
    except RuntimeError as error:
        name = torch.cuda.get_device_name()
        major, minor = torch.cuda.get_device_capability()
        raise RuntimeError(
            f'TRELLIS v1 sparse CUDA validation failed on {name} (compute {major}.{minor}, '
            f'PyTorch {torch.__version__}). {error}'
        ) from error

def reconstruct_triposf(job):
    import runpy
    import trimesh

    output=Path(job['output'])
    source=Path(job['mesh'])
    config=Path('configs/TripoSFVAE_1024.yaml')
    if not config.is_file():raise RuntimeError('The TripoSF reconstruction configuration is missing.')
    sys.argv=['inference.py','--mesh-path',str(source),'--output-dir',str(output.parent),'--config',str(config)]
    runpy.run_path('inference.py',run_name='__main__')
    reconstructed=output.parent/(source.name.split('.')[0]+'_reconstruction.obj')
    mesh=trimesh.load(reconstructed,force='mesh')
    if mesh.is_empty:raise RuntimeError('TripoSF produced an empty mesh.')
    mesh.export(output)


def generate(job):
    import torch
    import trimesh
    from PIL import Image
    from trellis.pipelines import TrellisImageTo3DPipeline

    images=[]
    for path in job['images']:
        with Image.open(path) as image:
            images.append(image.convert('RGBA'))
    if not 2<=len(images)<=4:
        raise ValueError('TRELLIS v1 needs two to four views.')
    if not torch.cuda.is_available():
        raise RuntimeError('The TRELLIS v1 environment cannot access a compatible CUDA GPU.')
    configure_trellis_cuda()
    pipeline=TrellisImageTo3DPipeline.from_pretrained(job['model'])
    pipeline.cuda()
    params={'steps':job['steps']}
    mode='multidiffusion' if job.get('preset')=='Quality' else 'stochastic'
    result=pipeline.run_multi_image(images,seed=job['seed'],formats=['mesh'],mode=mode,
                                    sparse_structure_sampler_params=params,slat_sampler_params=params)
    mesh=result['mesh'][0]
    vertices=mesh.vertices.detach().float().cpu().numpy()
    faces=mesh.faces.detach().cpu().numpy()
    asset=trellis_export_mesh(vertices,faces)
    if asset.is_empty:
        raise RuntimeError('TRELLIS v1 produced an empty mesh.')
    asset.export(job['output'])


def trellis_export_mesh(vertices, faces):
    import numpy as np
    import trimesh

    # Match TRELLIS's GLB exporter. glTF uses Y as the up axis.
    oriented=vertices[:, [0, 2, 1]].copy()
    oriented[:, 2]*=-1
    mesh=trimesh.Trimesh(vertices=oriented,faces=faces,process=False)
    if mesh.is_empty:
        return mesh
    groups=trimesh.graph.connected_component_labels(mesh.face_adjacency,node_count=len(mesh.faces))
    areas=np.bincount(groups,weights=mesh.area_faces)
    counts=np.bincount(groups)
    keep=(areas>=areas.max()*.0004)|(counts>128)
    mesh.update_faces(keep[groups])
    mesh.remove_unreferenced_vertices()
    return mesh

def generate_step1x(job):
    import torch
    from step1x3d_geometry.models.pipelines.pipeline import Step1X3DGeometryPipeline

    pipeline=Step1X3DGeometryPipeline.from_pretrained('stepfun-ai/Step1X-3D',
                                                     subfolder='Step1X-3D-Geometry-1300m').to('cuda')
    generator=torch.Generator(device=pipeline.device).manual_seed(job['seed'])
    result=pipeline(job['images'][0],guidance_scale=7.5,num_inference_steps=job['steps'],generator=generator)
    mesh=result.mesh[0]
    if mesh.is_empty:
        raise RuntimeError('Step1X-3D produced an empty mesh.')
    mesh.export(job['output'])

if __name__=='__main__':
    sys.path.insert(0,str(Path.cwd()))
    model=sys.argv[1]
    if model=='trellis-v1':
        os.environ.setdefault('ATTN_BACKEND','xformers')
        os.environ.setdefault('SPARSE_ATTN_BACKEND','xformers')
        os.environ.setdefault('SPCONV_ALGO','native')
    label,_=MODELS[model]
    if sys.argv[2]=='--check':
        import torch
        import trimesh
        if model=='trellis-v1':
            from trellis.pipelines import TrellisImageTo3DPipeline
            if not callable(getattr(TrellisImageTo3DPipeline,'run_multi_image',None)):
                raise RuntimeError('This TRELLIS v1 runtime lacks the multi-image pipeline.')
        elif model=='step1x-3d':
            from step1x3d_geometry.models.pipelines.pipeline import Step1X3DGeometryPipeline
        else:
            from inference import TripoSFVAEInference
            if not Path('configs/TripoSFVAE_1024.yaml').is_file():
                raise RuntimeError('The TripoSF reconstruction configuration is missing.')
        if not torch.cuda.is_available():raise RuntimeError(f'{label} requires a compatible CUDA GPU.')
        if model=='trellis-v1':
            configure_trellis_cuda()
            check_trellis_cuda()
        else:
            torch.ones(1,device='cuda').cpu()
    else:
        job=json.loads(Path(sys.argv[2]).read_text(encoding='utf-8'))
        {'trellis-v1':generate,'step1x-3d':generate_step1x,'triposf':reconstruct_triposf}[model](job)

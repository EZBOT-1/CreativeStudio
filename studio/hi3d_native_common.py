"""Exact installed Hi3D compute and model pins from offline CUDA proof."""
from pathlib import Path
import hashlib,stat,os

def safe_path(path,root=None,folder=False):
    p=Path(path)
    if not p.is_absolute() or '..' in p.parts or str(p).startswith(('\\\\','//')) or p.resolve(strict=True)!=p:
        raise ValueError('Hi3D requires an original local file or folder.')
    if root is not None and not p.is_relative_to(root):
        raise ValueError('Hi3D path is outside the approved location.')
    for piece in (p,*p.parents):
        info=piece.lstat()
        if piece.is_symlink() or getattr(info,'st_file_attributes',0)&0x400:
            raise ValueError('Hi3D does not open redirected files or folders.')
    info=p.lstat()
    if not (stat.S_ISDIR(info.st_mode) if folder else stat.S_ISREG(info.st_mode)):
        raise ValueError('Hi3D required file or folder is missing.')
    return p

def digest(path):
    path=Path(path)
    before=path.stat()
    with path.open('rb') as stream:
        opened=os.fstat(stream.fileno())
        if (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)!=(opened.st_dev,opened.st_ino,opened.st_size,opened.st_mtime_ns):
            raise ValueError('Hi3D required file changed.')
        h=hashlib.file_digest(stream,'sha256').hexdigest()
        after=os.fstat(stream.fileno())
    current=path.stat()
    if any((s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)!=(before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns) for s in (after,current)):
        raise ValueError('Hi3D required file changed during verification.')
    return h


WEIGHTS_PINS={'diffusion_models/creative-studio-hi3d/transformer_512/model.safetensors': {'size': 3675679280, 'sha256': '8ba88311dccf23463c6e10dd0d3bd5e0c5c35d1608c6f466413b6428b5ad8e56'}, 'diffusion_models/creative-studio-hi3d/transformer_512/config.json': {'size': 1336, 'sha256': '809189b8183c3f44118751322f2cb6fe6fa4ca1922ea16c88cd032970d4bc937'}, 'vae/creative-studio-hi3d/vae/model.safetensors': {'size': 376629712, 'sha256': '605d207c77f8db0b33c567a5861252f0090cf3c3604dfda1cfee09e8f0b53f3e'}, 'vae/creative-studio-hi3d/vae/config.json': {'size': 131, 'sha256': '71c629eb188485786227277c7bb5b0fa0a1bfcf07a3d21316174da6b4d04f92f'}, 'clip_vision/creative-studio-hi3d/dinov2-large.safetensors': {'size': 1217522888, 'sha256': '399fba97a95f22c36834418bc69373364a99af3a1153da1c0fb31db567c92e23'}, 'clip_vision/creative-studio-hi3d/clip-vit-large-patch14.safetensors': {'size': 1710540580, 'sha256': 'a2bf730a0c7debf160f7a6b50b3aaf3703e7e88ac73de7a314903141db026dcb'}}
CODE_PINS={'__init__.py': '0bd2e7e0cf17e6109216caaaddc8c0950e1f65d14c1ceed9987c0f8d8b8ddbaa', 'nodes.py': '453507c14c8b118e4d9569fddc4b6b6821aa5295361608137e05b8d5d0510b93', 'hi3d/__init__.py': '8fb1e059f60e425c2729f52ec9a67b0f029a55a8ec89ef79a674800d2b2c5aaf', 'hi3d/conditioning.py': '620c6cca005132020db64c33a4547caa876e2b72ce7fb081eae96cde5d0679a6', 'hi3d/extract.py': '214f296ee5bb3f9063c33fc0b2a7609cd3367bbbddc4e79f4d124f7869d6f247', 'hi3d/fill_hole.py': '1c800bdf1d82e5bd11ec3a9cc0606aa7c358072cbdda966ac6bd49fa93fe0cd9', 'hi3d/flexicubes/__init__.py': '54850c045b997e5359e9e7aa725c93d44c609e74e3cbcd5b603df77df00e58d8', 'hi3d/flexicubes/flexicubes.py': 'dd73a26f6fc75c272d7d1bd054be88a29d90cf818e2fbc6e9887f8670149a8c2', 'hi3d/flexicubes/tables.py': '01e0f28d56977501a2ba22ec8d197e3c90445009ae56a4aa9f49b0a5ce6272fe', 'hi3d/image.py': 'b6932187871f4f6a0dd11615e790d80dc78c87d64a6723c2212ef19f4c097cd5', 'hi3d/loader.py': '6bb4bfb18abe7653306c5fec725e4e0cedbe3a5d9e5ac2dc40f6d8ef9f318a84', 'hi3d/ops.py': 'd4d7c8f2541a07d3385f4d00726ef4a2bf44c3b9db36247bb3a7f07dc088ab70', 'hi3d/pipeline.py': 'e40cbee52fb037150a4d237e2faff29cc2e4f8e41483c42939095d06f1047259', 'hi3d/postprocess.py': 'fcf94dc6de2eae24da9fca3ad4e47763ac5dbdb4ae614f9f97765636555a250c', 'hi3d/scheduler.py': 'efdf0018b53e099a59e1cb5a9d34f7daa03ef349422ed508ebcc80a5813c2f39', 'hi3d/serialization.py': 'b32bd4f8925400a6bfff0e6a2c06c66686ceb87cabd535c361455b4f95f96190', 'hi3d/sparse.py': '30e3ed0e3ea319151404cd285b857d57e490ccf471ce2545bbfb0a2258837106', 'hi3d/sparse_cube.py': '92e4b12576bd642a6bb3e9237fd0cfa2dbdc5ed1455f27a49a56c08b3546d70e', 'hi3d/transformer.py': '6c3a2579308cbd26dfef6c66112f9a074744ff8ee29cd86d121257d4afecade9', 'hi3d/vae.py': '879310cea674e76a029f44ca6734db5ed1baf1e6ece72fc4ccb27d5e51e0431d', 'hi3d/voxelize.py': '60ef19d47b1e8ef265aa94ed38d1da1f2b83f65bf52f73f64bed657df57be781'}
CORE_PINS={'comfyui_version.py': '357969929495536857e0093bc8d9364710fe187d615227a61c6ab2803ea0f426', 'comfy/options.py': 'aabe096061929158c3472c4c7ddccc96dfc443b035aa2b80cdba7b6e1624d2de', 'comfy/model_management.py': 'd94fe621f54c53828f2382a8903b68296c3ced2de971e6f4bae5a23ba8a23b2c', 'comfy/model_patcher.py': '0fcd2bea91a43d9236bb26b54093cc5a9a7df774831efd1ead4ba169aae355b0', 'comfy/ops.py': '88a815fbacb03adff5cafeeb8b6c92d68a81b1b281e0c7dd1764d9b0751be3a2', 'comfy/utils.py': '9a37b484d66f03a2f33e7c4bf1d6a38d6944a77cf09b6b8b149a26c179d69abd', 'comfy/clip_vision.py': '3ece3f1d6406a21337cc55b3a6e453e0cd4ff7d763978eaf32d8fe36f0292849', 'folder_paths.py': '045a2ea987c0c7bcb0e47cbc46826ee34e82179562c85123f35ea3ff1c3e7ac4', 'comfy_extras/nodes_mesh_io.py': 'ead4c7f00bd34ee110cc18e5ebca6ed8da8f52eb005edf5753c3c4fd225a8391', 'comfy_extras/nodes_save_3d.py': 'f0f51ca8e934e4babb07321ced48c9224740d48760fdb4dc2ebbf0270ed6dc11'}

RUNTIME_PINS={'python.exe': 'ef8f51028ac5329641985112f8efb1c2d4c47c86b8011ddf7e6fae21e2b4e5a1', 'python3.dll': '16f109e8411bc08341497c87704b7cf0d22a2678f1e3a7dca416ea7bff995469', 'python313.dll': '3a7a6170ea840bf2a2a76d05b687b946fcdc8d0cfedfe159012b38f1e8959a7c', 'python313._pth': '5caee11a202b73328941593a3bea1a0540ddafc15a2fafc939be4520dd96e381'}

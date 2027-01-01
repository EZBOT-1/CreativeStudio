"""Exact installed VecShape INT8 compute and model pins from offline CUDA proof."""
from pathlib import Path
import hashlib,stat,os

def safe_path(path,root=None,folder=False):
    p=Path(path)
    if not p.is_absolute() or '..' in p.parts or str(p).startswith(('\\\\','//')) or p.resolve(strict=True)!=p:
        raise ValueError('VecShape requires an original local file or folder.')
    if root is not None and not p.is_relative_to(root):
        raise ValueError('VecShape path is outside the approved location.')
    for piece in (p,*p.parents):
        info=piece.lstat()
        if piece.is_symlink() or getattr(info,'st_file_attributes',0)&0x400:
            raise ValueError('VecShape does not open redirected files or folders.')
    info=p.lstat()
    if not (stat.S_ISDIR(info.st_mode) if folder else stat.S_ISREG(info.st_mode)):
        raise ValueError('VecShape required file or folder is missing.')
    return p

def digest(path):
    path=Path(path)
    before=path.stat()
    with path.open('rb') as stream:
        opened=os.fstat(stream.fileno())
        if (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)!=(opened.st_dev,opened.st_ino,opened.st_size,opened.st_mtime_ns):
            raise ValueError('VecShape required file changed.')
        h=hashlib.file_digest(stream,'sha256').hexdigest()
        after=os.fstat(stream.fileno())
    current=path.stat()
    if any((s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)!=(before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns) for s in (after,current)):
        raise ValueError('VecShape required file changed during verification.')
    return h

# The exact CPython portable runtime observed for this proof. A different
# runtime remains available through the unchanged external Direct3D workflow.
RUNTIME_PINS={
 'python.exe':'ef8f51028ac5329641985112f8efb1c2d4c47c86b8011ddf7e6fae21e2b4e5a1',
 'python3.dll':'16f109e8411bc08341497c87704b7cf0d22a2678f1e3a7dca416ea7bff995469',
 'python313.dll':'3a7a6170ea840bf2a2a76d05b687b946fcdc8d0cfedfe159012b38f1e8959a7c',
 'python313._pth':'5caee11a202b73328941593a3bea1a0540ddaFc15a2faFc939be4520dd96e381'.lower(),
}
PROFILE={'resolution':256,'steps':20,'num_latents':4096,'guidance_scale':5.0,'seed':0}

CODE_PINS={'vecshape/__init__.py': 'ca6f5fd6cf9cf56679a4f516bb6f2c3aff4d4c42c749c0f5235a257ee9a765f7',
 'vecshape/models/__init__.py': 'a4339d47365c8fe6024700ec76d2b2058328eb9fd818c291aff0d560eaf323ca',
 'vecshape/models/attention.py': '9d9f79150474021f5d61e3ced5f3d95063d9f81b2989ef015da687a89e501f85',
 'vecshape/models/checkpoint.py': '86e73ff0514162123e69b6d2c04abf2f6cd98223f1605b0d97117de9a570cb1f',
 'vecshape/models/decoder.py': '4d22ce2365e9960451fa6f32e6fa376badf1f1f4263b95eec57e5081db6dbf29',
 'vecshape/models/image_encoder.py': '674c12fdc015ce8f9a0da5581e2e269369970640142112b4a128f2e4943919ae',
 'vecshape/models/quant.py': 'ccdc5983084f04e682e5d42572cb496eb4b1ba32db06f03530ac35d131bcb301',
 'vecshape/models/vecset_dit.py': 'ae5c90f1ee9c0beccd0e2d7c5ff1eeea67d9ec4b795145d479bafe4cb3dcc9a9',
 'vecshape/pipeline.py': '2e3e24877f8d759bd7e259d661ea56f3caca8c50a7186bebd9bab685b99189a0',
 'vecshape/schedulers/__init__.py': '64a4dab0a8dbea1c59022c6b7c54568a75cdbd7990e37440ed1e52e8c181dc9a',
 'vecshape/schedulers/velocity_prediction_sampler.py': '29092bcccaedda4c607ecc86b454c15d6cc6332f6bb5e4b7d9a1865740db9f5b',
 'vecshape/utils/__init__.py': '88e6f1480f7611dea226ab651dee7581b037b3e14fd68e38882f88a04772c44e',
 'vecshape/utils/image.py': '934d56887150352f3c7071712122b9aa33ef5d2ebc5eb4de34027d47775f233a',
 'vecshape/utils/mesh.py': '2e8731a36c8643d6209c2b4f870747ddf4f00d708cde10575563758d838606f7'}
WEIGHTS_PINS={'config.json': (40,
                 'b1a5b5d1e10a321c414ce6fc080323e65f4b5cb57e8856cf7cd1c930f6e16809'),
 'dit/config.json': (113,
                     '8438768b6fb2989292e73d51f147c9f896e890541a0b50d823839d47f51405f8'),
 'dit/model.safetensors': (3772747600,
                           '85b998bafffb728308ab6fc5a2e9ed7126356f893366844eea97b9df1540dcda'),
 'model_index.json': (294,
                      'a3d71341282319ac7159f1a17f9d9c26938ddf24747ca2c0135cc9182f74eae8'),
 'quantization.json': (177,
                       'b3a7795ad9b94a7f6eff4b6a208b3928f5363d0635ae7527560e9e513b61e3aa'),
 'vea/config.json': (498,
                     '34f6d1da1ae072371d4240d2b4af54cdba4b196adeb55ccd19e57c19cf8a1fd2'),
 'vea/model.safetensors': (1191178916,
                           'dc47f1fef2af60aa058cdddca4273f63b73132af0c88a81b5ec722c47196bfd0')}
DINO_PINS={'config.json': (549,
                 '12df51c069a2dc1305e34ba71ef58bc2407ea553b75f4722a1715c1bce3bbed0'),
 'model.safetensors': (1217522888,
                       '399fba97a95f22c36834418bc69373364a99af3a1153da1c0fb31db567c92e23'),
 'preprocessor_config.json': (436,
                              '14e780d86fa1861f8751f868d7f45425b5feb55c38ca26f152ca5097ab30f828')}

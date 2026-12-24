"""Local TripoSR adapter with CPU marching cubes for Windows portability."""
import sys,json,types,time,os,hashlib
from pathlib import Path
def verify_inputs(path):
    # Model and YAML from stabilityai/TripoSR @ 5b521936b01fbe1890f6f9baed0254ab6351c04a (MIT).
    # DINO architecture JSON only: facebook/dino-vitb16 @ f205d5d8e640a89a2b8ef0369670dfc37cc07fc2 (Apache-2.0).
    pins=(
        ('config.yaml',987,'sha1','fa3e59a701f02679bd1dca02fbaf97306174d291'),
        ('dino-config.json',454,'sha1','77374d76174bf4b940cc485b61568ff27fcbbc0d'),
        ('model.ckpt',1677246742,'sha256','429e2c6b22a0923967459de24d67f05962b235f79cde6b032aa7ed2ffcd970ee'),
    )
    for name,size,algorithm,expected in pins:
        file=path/name
        if not file.is_file() or file.stat().st_size!=size:
            raise ValueError(f'TripoSR file missing or incomplete: {name}. Repair this model installation.')
        with file.open('rb') as stream:
            digest=hashlib.new(algorithm)
            if algorithm=='sha1':
                digest.update(f'blob {size}\0'.encode('ascii'))
            for chunk in iter(lambda:stream.read(1024*1024),b''):
                digest.update(chunk)
        if digest.hexdigest()!=expected:
            raise ValueError(f'TripoSR file checksum mismatch: {name}. Repair this model installation.')

def run(r):
    verify_inputs(Path(r['model_path']))
    import torch,numpy as np
    # The reviewed source calls torch.load without an explicit weights_only argument.
    # Force the restricted deserializer; do not downgrade if the official file fails.
    from re import match
    version=match(r'(\d+)\.(\d+)',torch.__version__)
    if not version or tuple(map(int,version.groups()))<(2,6):
        raise RuntimeError('TripoSR requires PyTorch 2.6 or later for restricted checkpoint loading. Repair the runtime.')
    os.environ.pop('TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD',None)
    os.environ['TORCH_FORCE_WEIGHTS_ONLY_LOAD']='1'

    root=Path(r['root']);sys.path.insert(0,str(root/'TripoSR-main'))
    import mcubes
    shim=types.ModuleType('torchmcubes')
    def marching_cubes(field,threshold):
        vertices,faces=mcubes.marching_cubes(field.detach().float().cpu().numpy(),threshold)
        return torch.from_numpy(vertices[:,[2,1,0]].copy()).float(),torch.from_numpy(faces.astype(np.int64))
    shim.marching_cubes=marching_cubes;sys.modules['torchmcubes']=shim
    import tsr.models.tokenizers.image as tokenizer
    def local_config(repo_id,filename,**kwargs):
        path=Path(r['model_path'])/'dino-config.json'
        if repo_id!='facebook/dino-vitb16' or filename!='config.json' or not path.is_file():raise ValueError('The pinned DINO configuration is missing. Repair this model installation.')
        return str(path)
    tokenizer.hf_hub_download=local_config
    from tsr.system import TSR
    requested=r.get('device','cpu')
    if requested=='cuda' and not torch.cuda.is_available():
        raise RuntimeError('TripoSR selected CUDA, but PyTorch could not initialize it.')
    device='cuda:0' if requested=='cuda' else 'cpu';started=time.perf_counter();model=TSR.from_pretrained(r['model_path'],config_name='config.yaml',weight_name='model.ckpt').to(device);model.renderer.set_chunk_size(4096)
    metrics={'device':device,'adapter':'TripoSR','load_seconds':time.perf_counter()-started}
    if r.get('mode')!='load':
        from PIL import Image
        image=Image.open(r['image']).convert('RGBA');background=Image.new('RGBA',image.size,(128,128,128,255));background.alpha_composite(image);image=background.convert('RGB')
        started=time.perf_counter()
        with torch.no_grad():codes=model([image],device=device);mesh=model.extract_mesh(codes,True,resolution=int(r.get('resolution',192)))[0]
        mesh.export(r['output']);metrics.update(seconds_per_mesh=time.perf_counter()-started,vertices=len(mesh.vertices),triangles=len(mesh.faces),resolution=int(r.get('resolution',192)))
    else:metrics['validation']='TripoSR checkpoint loaded locally'
    Path(r['metrics']).write_text(json.dumps(metrics,indent=2),encoding='utf-8')
if __name__=='__main__':run(json.loads(Path(sys.argv[1]).read_text(encoding='utf-8')))

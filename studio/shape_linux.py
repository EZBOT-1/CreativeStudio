"""Runs under WSL. Generated source goes only to GeoFunc's isolated worker."""
from pathlib import Path
import os,sys,subprocess,hashlib,urllib.request,tempfile,json,shutil

home=Path.home()/'.local/share/creative-studio'
blender=home/'blender-5.0.1-linux-x64/blender'
env=home/'geofunc/bin/python'
def setup():
    home.mkdir(parents=True,exist_ok=True)
    if not blender.is_file():
        archive=home/'blender.tar.xz'
        urllib.request.urlretrieve('https://download.blender.org/release/Blender5.0/blender-5.0.1-linux-x64.tar.xz',archive)
        with archive.open('rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!='8019580ee1b7262e505f4196a00237ccf743c88d205b38d34201510676e60b09':raise ValueError('Blender checksum mismatch')
        subprocess.run(['tar','xf',archive,'-C',home],check=True)
        archive.unlink()
    subprocess.run([sys.executable,'-m','venv',env.parent.parent],check=True)
    subprocess.run([env,'-m','pip','install','geofunc==1.0.2'],check=True)
    subprocess.run([blender,'--version'],check=True)

def build(src,out):
    import geofunc
    if os.getuid()==0:raise RuntimeError('Use a non-root Ubuntu account for sandboxed geometry.')
    with tempfile.TemporaryDirectory(dir='/tmp') as td:
        model=Path(td)/'out.glb'
        result=geofunc.run(Path(src),str(model),seed_key='program',blender=str(blender),timeout=600,mem_gb=12,sandbox=True,strict=True)
        if not result.get('ok'):raise RuntimeError(result.get('error','GeoFunc validation failed'))
        shutil.copyfile(model,out)

def blip(folder,dest,res,seed,geometry,text,*images):
    import gc
    root=Path(folder)
    repo=home/'BLIP-3D'
    sys.path.insert(0,str(repo))
    config=Path(dest)/'paths.json'
    config.write_text(json.dumps(dict(data_root='',manifests='',runs=folder,hf_cache=folder,
        trellis2_ckpt=str(root/'decoders'),ss_decoder=str(root/'decoders/ckpts/ss_dec_conv3d_16l8_fp16'))))
    os.environ.update(HF_HUB_OFFLINE='1',BLIP3D_PATHS=str(config))
    from blip3d.utils import backend
    backend.setup('eval')
    import torch
    from blip3d.infer import pipeline as P
    class Towers(dict):
        current=None
        tower=None
        def release(self):
            self.tower=self.current=None
            pipe.encoder=None
            gc.collect()
            torch.cuda.empty_cache()
        def __getitem__(self,k):
            if k not in self:raise KeyError(k)
            if self.current!=k:
                self.release()
                self.tower=P.load_tower(k.split('_')[0],str(root/(k+'_ema')),device='cuda',layout='released',**({'resolution':1024} if '_1024' in k else {}))
                self.current=k
            return self.tower
    high=res=='1024'
    keys=['ss','shape']+(['shape_1024']+([] if geometry=='1' else ['tex_1024']) if high else ['tex'])
    towers=Towers.fromkeys(keys)
    pipe=P.Pipeline('cascade_1024' if high else 'separate',towers=towers)
    hr=None
    if text:prep=pipe.prep_text(text)
    elif len(images)==1:
        prep=pipe.prep_render(images[0])
        if high:hr=pipe.prep_render(images[0],dino_size=1024)
    else:prep=pipe.prep_renders(images)
    with torch.inference_mode():
        lat=pipe.generate(prep,seed=int(seed),prep_1024=hr)
        towers.release()
        if lat.info.get('empty'):raise ValueError('Empty geometry. Try another seed.')
        if high and lat.info.get('resolution',1024)!=1024:raise RuntimeError('Requested 1024 geometry could not be retained.')
        files=pipe.export(lat,dest)
        Path(files['shape_glb' if geometry=='1' else 'glb']).rename(Path(dest)/'model.glb')

if __name__=='__main__':
    action=sys.argv[1]
    if action=='setup':setup()
    elif action in ('build','blip'):
        py=env if action=='build' else home/'blip/bin/python'
        if not py.is_file():raise RuntimeError('Missing Linux runtime '+str(py))
        if Path(sys.prefix)!=py.parent.parent:os.execv(py,[str(py),'-I',*sys.argv])
        (build if action=='build' else blip)(*sys.argv[2:])

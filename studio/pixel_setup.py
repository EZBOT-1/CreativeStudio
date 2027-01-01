"""Pinned PixelArtistry dependencies isolated from the user's current ComfyUI."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import os,json,hashlib,requests,threading
from runtime_setup import Setup
from job_control import Cancelled

class PixelSetup:
    def __init__(self,app,state,event,approved=False,assets=None):
        self.setup=Setup(app,state,event,approved=approved);self.app=Path(app);self.root=self.app.parent;self.state=state;self.event=event;self.assets=Path(assets or self.app/'assets');self.manifest=json.loads((self.assets/'pixel-backends.json').read_text(encoding='utf-8'));self.base=self.root/'PixelBackends';self.runtime=self.root/'Runtimes/pixel-comfy'
    def ensure(self):
        if not self.setup.approved:raise PermissionError('Approve the pinned PixelArtistry setup plan first.')
        from gpu_distribution import pixel_cuda_selection,pixel_runtime_family
        _,choice,token,blackwell=pixel_cuda_selection(self.app,check_runtime=False)
        self.setup.env['CUDA_VISIBLE_DEVICES']=token
        from backend_registry import connect
        connect(self.app,self.base,created=not self.base.exists())
        connect(self.app,self.runtime,created=not self.runtime.exists())
        marker=self.base/'runtime-ready.json';signature=hashlib.sha256((self.assets/'pixel-backends.json').read_bytes()).hexdigest()
        try:ready=json.loads(marker.read_text(encoding='utf-8'))
        except (OSError,ValueError):ready={}
        if ready.get('manifest_sha256')==signature and pixel_runtime_family(self.app) in (None,blackwell) and (self.runtime/'Scripts/python.exe').is_file():
            self.setup.plan_steps(1);self.setup.step('Checking the shared PixelArtistry runtime…')
            try:
                self.setup.command([self.runtime/'Scripts/python.exe','-c','import torch,natten,cumesh,gguf,o_voxel; from gguf.quants import dequantize; assert torch.cuda.is_available(); assert float(torch.ones(4,device="cuda").sum())==4'])
                self.setup.complete_step()
                return str(self.runtime/'Scripts/python.exe')
            except Cancelled:raise
            except Exception:self.setup.message('Repairing the shared PixelArtistry runtime…')
        if marker.is_file():marker.unlink()
        self.setup.plan_steps(8);self.setup.step('Preparing ComfyUI and Python…')
        self.setup.comfy_source(self.manifest.get('comfy_core',{}).get('revision'))
        py=self.setup.ensure_python_venv(self.runtime,'3.12');uv=self.setup.uv()
        self.setup.complete_step()
        self.setup.message('Preparing the compatible CUDA runtime…')
        self.setup.torch(py,version='2.8.0',strict_cuda='cu128',selection=choice)
        files=[]
        for source in self.manifest['sources']:
            for f in source['files']:files.append({**f,'repo':source['repository'],'revision':source['revision'],'destination':str(self.base/'nodes'/source['directory']/f['name'])})
        wheelmeta=self.manifest['wheels']
        for f in wheelmeta['files']:files.append({**f,'repo':wheelmeta['repository'],'revision':wheelmeta['revision'],'destination':str(self.base/'wheels'/Path(f['name']).name)})
        natten=self.manifest['natten'];f=next(f for f in natten['files'] if f['blackwell']==blackwell);natten_path=self.base/'natten'/Path(f['name']).name
        files.append({**f,'repo':natten['repository'],'revision':natten['revision'],'destination':str(natten_path)})
        count=0;lock=threading.Lock()
        def fetch(f):
            nonlocal count
            self.setup.check();path=Path(f['destination']);path.parent.mkdir(parents=True,exist_ok=True)
            def valid(data):return len(data)==f['size'] and hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()==f['git_sha1']
            if not path.is_file() or not valid(path.read_bytes()):
                url='https://raw.githubusercontent.com/'+f['repo']+'/'+f['revision']+'/'+f['name'];error=None
                for attempt in range(3):
                    self.setup.check()
                    try:
                        response=requests.get(url,timeout=(20,60));response.raise_for_status();data=response.content
                        if not valid(data):raise ValueError('Source checksum mismatch: '+f['name'])
                        temporary=path.with_suffix(path.suffix+'.download');temporary.write_bytes(data);temporary.replace(path);break
                    except (requests.RequestException,ValueError) as failure:
                        error=failure
                        if attempt==2:raise
                        if self.event.wait(attempt+1):raise Cancelled()
            with lock:count+=1;self.state.update(message=f'Preparing PixelArtistry backend files · {count}/{len(files)} verified',files_completed=count,files_total=len(files),percent=count*100/max(1,len(files)))
        self.setup.step('Preparing pinned PixelArtistry source files…')
        with ThreadPoolExecutor(max_workers=8) as pool:list(pool.map(fetch,files))
        self.setup.complete_step()
        constraints=self.base/'constraints.txt';constraints.write_text('torch==2.8.0+cu128\ntorchvision==0.23.0+cu128\ntorchaudio==2.8.0+cu128\nnumpy<3\ntransformers==5.2.0\n',encoding='utf-8')
        self.setup.message('Installing isolated workflow dependencies…')
        command=[uv,'pip','install','--python',py,'--constraint',constraints,'-r',self.root/'ComfyUI_windows_portable/ComfyUI/requirements.txt',
            'gguf>=0.13','triton-windows>=3.4,<3.5','trimesh','moderngl','glcontext','xatlas','scipy','meshlib','pymeshlab','opencv-python','open3d','plotly','rembg','rectpack','sdnq','threadpoolctl','modelscope','huggingface-hub','diffusers','numpy<3','plyfile','easydict','igraph','networkx','imageio','imageio-ffmpeg','omegaconf','ninja']
        command.extend(['zstandard','https://github.com/EasternJournalist/utils3d/archive/eeafc2786ec603b2e4f491538c8f2583637905f5.zip']);self.setup.command(command)
        self.setup.complete_step()
        self.setup.message('Installing matching CUDA geometry wheels…');self.setup.command([uv,'pip','install','--python',py,'--no-deps',*sorted((self.base/'wheels').glob('*.whl')),natten_path])
        self.setup.complete_step()
        naf=self.manifest['naf'];archive=self.setup.download('https://github.com/'+naf['repository']+'/archive/'+naf['revision']+'.zip','naf-'+naf['revision']+'.zip');self.setup.unzip(archive,self.base/'source')
        checkpoint=naf['checkpoint'];weight=self.setup.download(checkpoint['url'],'naf_release.pth',checkpoint.get('sha256') or None)
        from model_storage import managed_folder
        hub=managed_folder(self.app,'PixelBackends/torch')/'hub/checkpoints';hub.mkdir(parents=True,exist_ok=True)
        import shutil
        if not (hub/'naf_release.pth').is_file():shutil.copy2(weight,hub/'naf_release.pth')
        self.setup.complete_step()
        self.setup.command([py,'-c','import torch,triton,gguf,nvdiffrast,cumesh,o_voxel,moderngl; from gguf.quants import dequantize; assert torch.cuda.is_available(); x=torch.ones(4,device="cuda"); assert float((x+x).sum())==8; print(torch.__version__,torch.cuda.get_device_name(0))'])
        self.setup.complete_step()
        (self.base/'runtime-ready.json').write_text(json.dumps({'manifest_sha256':signature,'runtime':'Python 3.12 / PyTorch 2.8 CUDA 12.8','dependencies':'import and CUDA checks passed','workflow_inference':'recorded separately per workflow','natten_blackwell':blackwell},indent=2));return str(py)

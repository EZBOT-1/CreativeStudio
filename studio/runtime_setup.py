"""On-demand setup for shared engines and the reference transcription runtime."""
from pathlib import Path
import os,requests,zipfile,shutil,hashlib,time,json,socket
from job_control import run as run_job,Cancelled

class Setup:
    def __init__(self,app,state,event,approved=False):
        self.approved=approved
        self.app=Path(app);self.root=self.app.parent;self.state=state;self.event=event
        self.cache=self.root/'installer-cache';self.cache.mkdir(exist_ok=True)
        from worker_environment import isolated_python_environment
        self.env=isolated_python_environment()
        self.env.update(PYTHONNOUSERSITE='1',UV_PYTHON_INSTALL_DIR=str(self.root/'Runtimes/python'),UV_CACHE_DIR=str(self.root/'uv-cache'),UV_LINK_MODE='copy',PYTHONIOENCODING='utf-8')
        from accounts import token
        credential=token(self.app)
        if credential:self.env['HF_TOKEN']=credential
    def message(self,text):self.state.update(message=text,percent=None,eta=None)
    def plan_steps(self,total):
        self.state.update(runtime_steps_total=total,runtime_steps_completed=0,runtime_percent=0)
    def step(self,message):
        self.message(message);self.state['setup_active']=True
    def complete_step(self):
        total=self.state.get('runtime_steps_total')
        if total:
            done=min(total,self.state.get('runtime_steps_completed',0)+1)
            self.state.update(runtime_steps_completed=done,runtime_percent=100*done/total,setup_active=False)
    def check(self):
        if self.event.is_set():raise Cancelled()
    def torch(self,py,version='2.11.0',strict_cuda=None,*,selection=None):
        from auto_device import select
        choice = selection if selection is not None else select(version=version,strict_cuda=strict_cuda)
        if not choice['compatible']:raise RuntimeError(choice['reason'])
        self.vcredist();self.step('Installing PyTorch and CUDA dependencies…');self.pip(py,*choice['packages'],index=choice['index']);self.complete_step()
        check='import torch; x=torch.ones(8,device="'+choice['device']+'"); assert float((x+x).sum())==16; print(torch.__version__,x.device)'
        self.step('Testing the selected PyTorch device…');self.command([py,'-c',check]);self.complete_step()
        marker=Path(py).parent.parent/'torch-selection.json';marker.write_text(json.dumps(choice,indent=2),encoding='utf-8')
        suffix='+cu'+choice['cuda'] if choice['cuda'] else '+cpu'
        (marker.parent/'torch-constraints.txt').write_text('\n'.join(p+suffix for p in choice['packages'])+'\n',encoding='utf-8');return choice
    def vcredist(self):
        if os.name!='nt':return
        system=Path(os.environ.get('SystemRoot','C:/Windows'))/'System32'
        if all((system/name).is_file() for name in ['vcruntime140.dll','vcruntime140_1.dll','msvcp140.dll']):return
        exe=self.download('https://aka.ms/vs/17/release/vc_redist.x64.exe','vc_redist.x64.exe')
        self.message('Installing the Microsoft C++ runtime. Windows may request administrator permission.')
        # Verify Microsoft's Authenticode signature before invoking the installer.
        script=self.cache/'Install-MicrosoftRuntime.ps1';script.write_text("param([string]$Installer)\n$s=Get-AuthenticodeSignature -LiteralPath $Installer; if($s.Status -ne 'Valid' -or $s.SignerCertificate.Subject -notlike '*Microsoft Corporation*'){throw 'Microsoft runtime signature verification failed'}; $p=Start-Process -FilePath $Installer -ArgumentList '/install','/quiet','/norestart' -Verb RunAs -WindowStyle Hidden -Wait -PassThru; if($p.ExitCode -notin 0,1638,3010){throw ('Microsoft runtime installation failed: '+$p.ExitCode)}",encoding='utf-8')
        self.command(['powershell.exe','-NoProfile','-NonInteractive','-File',script,'-Installer',exe])
    def command(self,args,cwd=None):
        if not self.approved:raise PermissionError('Explicit approval is required before third-party installation code runs')
        self.check();result=run_job(args,self.event,cwd=cwd,timeout=7200,env=self.env)
        stdout, stderr = result.stdout, result.stderr
        for key in ('HF_TOKEN', 'HUGGING_FACE_HUB_TOKEN'):
            secret = self.env.get(key)
            if secret:
                stdout = stdout.replace(secret, '[redacted]')
                stderr = stderr.replace(secret, '[redacted]')
        with (self.app/'engine-setup.log').open('a',encoding='utf-8') as f:
            # Include a readable command outcome and stage without logging argv.
            stage=str(self.state.get('engine_setup') or 'model runtime')
            stage=stage if all(c.isalnum() or c in ' :_-.' for c in stage) else 'model runtime'
            f.write('\n--- Backend setup: '+stage[:100]+' | exit '+str(result.returncode)+' ---\n'+stdout+'\n'+stderr+'\n')
        if result.returncode:
            raise RuntimeError(stderr[-1800:] or stdout[-1800:])
    def download(self,url,name,digest=None):
        try:return self._download(url,name,digest)
        except Cancelled:
            partial=(self.cache/name).with_suffix(Path(name).suffix+'.partial')
            if partial.resolve().parent!=self.cache.resolve():raise ValueError('Invalid runtime cleanup path')
            if partial.is_file():partial.unlink()
            raise
    def _download(self,url,name,digest=None):
        dest=self.cache/name
        if dest.is_file():
            with dest.open('rb') as cached:
                if not digest or hashlib.file_digest(cached,'sha256').hexdigest()==digest:
                    return dest
        self.message('Downloading runtime: '+name)
        self.state.update(runtime_download_name=name,downloaded_bytes=0,total_download_bytes=None,transfer_bytes_per_second=None)
        try:
            for attempt in range(3):
                self.check()
                try:
                    return self._transfer_runtime(url,name,digest,dest,time.monotonic())
                except requests.RequestException as error:
                    status=error.response.status_code if error.response is not None else None
                    if attempt==2 or status is not None and status not in (408,429,500,502,503,504):
                        raise RuntimeError(f'Could not download {name}. Check your connection and retry setup.') from error
                    self.message(f'Retrying download for {name} ({attempt+2}/3)…')
                    if self.event.wait(2**attempt):
                        self.check()
        finally:
            self.state.pop('runtime_download_name',None)

    def _transfer_runtime(self,url,name,digest,dest,started,allow_resume=True):
        import re

        temporary=dest.with_suffix(dest.suffix+'.partial')
        # Only resume an archive whose completed contents have an expected digest.
        offset=temporary.stat().st_size if digest and allow_resume and temporary.is_file() else 0
        headers={'Accept-Encoding':'identity'}
        if offset:
            headers['Range']=f'bytes={offset}-'
        with requests.get(url,stream=True,timeout=(30,45),headers=headers) as response:
            if offset and response.status_code==416:
                temporary.unlink()
                return self._transfer_runtime(url,name,digest,dest,started,False)
            response.raise_for_status()
            if offset and response.status_code==206:
                match=re.fullmatch(r'bytes (\d+)-(\d+)/(\d+)',response.headers.get('content-range',''))
                if not match or int(match[1])!=offset or int(match[2])+1!=int(match[3]):
                    temporary.unlink()
                    return self._transfer_runtime(url,name,digest,dest,started,False)
                total=int(match[3])
            else:
                offset=0
                total=int(response.headers.get('content-length',0))
            done=offset
            if total and shutil.disk_usage(dest.parent).free<total-offset:
                raise RuntimeError(f'Not enough disk space to download {name}. Free at least {(total-offset)/1e9:.2f} GB and retry setup.')
            with temporary.open('ab' if offset else 'wb') as stream:
                for chunk in response.iter_content(1024*1024):
                    self.check()
                    if chunk:
                        stream.write(chunk)
                        done+=len(chunk)
                        self.message(name+f' · {done/1e9:.2f} / {total/1e9:.2f} GB' if total else name+f' · {done/1e9:.2f} GB downloaded')
                        rate=(done-offset)/max(time.monotonic()-started,1)
                        self.state.update(downloaded_bytes=done,total_download_bytes=total or None,transfer_bytes_per_second=rate)
                        if total:
                            self.state.update(percent=round(100*done/total,1),eta=(total-done)/max(rate,1),eta_updated_at=time.time())
        if total and not response.headers.get('content-encoding') and total!=done:
            raise requests.exceptions.ChunkedEncodingError(f'Incomplete download for {name}')
        self.state.pop('runtime_download_name',None)
        self.message('Verifying runtime: '+name)
        if digest:
            with temporary.open('rb') as stream:
                actual=hashlib.file_digest(stream,'sha256').hexdigest()
            if actual!=digest:
                temporary.unlink()
                if offset:
                    return self._transfer_runtime(url,name,digest,dest,time.monotonic(),False)
                raise RuntimeError('Runtime checksum mismatch: '+name)
        temporary.replace(dest)
        return dest
    def release_asset(self,repo,predicate):
        r=requests.get('https://api.github.com/repos/'+repo+'/releases/latest',timeout=30);r.raise_for_status()
        asset=next((a for a in r.json()['assets'] if predicate(a['name'])),None)
        if not asset:raise RuntimeError('Could not find the official Windows runtime for '+repo)
        digest=(asset.get('digest') or '').removeprefix('sha256:') or None
        return self.download(asset['browser_download_url'],asset['name'],digest)
    def unzip(self,archive,dest):
        dest=Path(dest).resolve();created=not dest.exists();dest.mkdir(parents=True,exist_ok=True)
        from backend_registry import connect
        try:connect(self.app,dest,created=created)
        except ValueError:pass
        with zipfile.ZipFile(archive) as z:
            for item in z.infolist():
                self.check();target=(dest/item.filename).resolve()
                if not target.is_relative_to(dest):raise RuntimeError('Invalid archive path')
                z.extract(item,dest)
    def uv(self):
        exe=self.root/'Runtimes/uv/uv.exe'
        if not exe.is_file():
            archive=self.release_asset('astral-sh/uv',lambda n:n=='uv-x86_64-pc-windows-msvc.zip');self.unzip(archive,exe.parent)
        from backend_registry import connect
        connect(self.app,exe.parent)
        return exe
    def python_venv(self, directory, version):
        """Use the physical interpreter rather than the optional Windows junction."""
        uv = self.uv()
        managed = self.root/'Runtimes/python'
        def installed_python():
            candidates = []
            for path in managed.glob(f'cpython-{version}.*-windows-x86_64-none'):
                patch = path.name.split('-')[1].rsplit('.', 1)[-1]
                exe = path/'python.exe'
                if patch.isdecimal() and not path.is_symlink() and exe.is_file():
                    candidates.append((int(patch), exe))
            return max(candidates, default=(0, None))[1]

        exe = installed_python()
        if exe is None:
            try:
                self.command([uv,'python','install',version,'--install-dir',managed,'--no-bin','--no-registry'])
            except RuntimeError as error:
                message = str(error).lower()
                if 'minor version link' not in message or not ('os error 448' in message or 'untrusted mount point' in message):
                    raise
                if installed_python() is None:
                    raise RuntimeError('Windows blocked the Python runtime path. Choose a regular local folder on an internal drive. '+str(error)) from error
            exe = installed_python()
        if exe is None:
            raise RuntimeError(f'Could not locate the installed Python {version} interpreter.')
        expected = tuple(map(int, version.split('.')))
        check = f'import sys; assert sys.version_info[:2] == {expected}'
        try:
            self.command([exe,'-I','-c',check])
            self.command([exe,'-I','-m','venv','--without-pip','--copies',directory])
            self.command([Path(directory)/'Scripts/python.exe','-I','-c',check+
                          '; assert sys.prefix != sys.base_prefix'])
        except (OSError, RuntimeError) as error:
            raise RuntimeError(f'Python {version} could not start during runtime setup at {directory}. '
                               f'Base interpreter: {exe}. {error}') from error

    def ensure_python_venv(self, directory, version):
        from backend_registry import connect
        import uuid
        directory = Path(directory)
        managed = self.root/'Runtimes/python'
        py = directory/'Scripts/python.exe'
        if (directory/'pyvenv.cfg').is_file():
            try:
                expected = tuple(map(int, version.split('.')))
                self.command([py,'-I','-c',f'import sys; assert sys.version_info[:2] == {expected} and sys.prefix != sys.base_prefix'])
                self.command([self.uv(),'pip','list','--python',py])
                return py
            except (OSError, RuntimeError) as error:
                message = str(error).lower()
                broken = ('os error 448' in message or 'untrusted mount point' in message or
                          'trampoline failed to spawn' in message or
                          isinstance(error, FileNotFoundError) or not py.is_file() or
                          'assertionerror' in message or 'no python at' in message or
                          'unable to create process' in message)
                if not broken:
                    raise
                self.message('Rebuilding the broken Python environment. Model downloads are kept.')
                if directory.resolve() != directory.absolute():
                    raise RuntimeError('The runtime folder is redirected. Choose a regular local installation folder.') from error
                directory.rename(directory.with_name(directory.name+'-backup-'+uuid.uuid4().hex[:8]))
        elif py.is_file():
            raise RuntimeError(f'Cannot repair {directory}: its virtual environment configuration is missing.')
        connect(self.app,managed,created=not managed.exists())
        self.python_venv(directory,version)
        self.command([self.uv(),'pip','list','--python',py])
        return py

    def python(self,directory):
        self.vcredist()
        from backend_registry import connect
        directory=Path(directory);created=not directory.exists()
        py=Path(directory)/'Scripts/python.exe'
        self.ensure_python_venv(directory,'3.11')
        connect(self.app,directory,created=created)
        return py
    def pip(self,py,*packages,index=None,links=None):
        self.message('Installing runtime dependencies…');args=[self.uv(),'pip','install','--python',py,*packages]
        constraints=Path(py).parent.parent/'torch-constraints.txt'
        if constraints.is_file() and not any(str(p).startswith('torch==') for p in packages):args+=['--constraint',constraints]
        if index:args+=['--index-url',index]
        if links:args+=['--find-links',links]
        self.command(args)
    def source(self,name,dest):
        from io import BytesIO
        from runtime_source_archive import read_archive
        manifest=json.loads((self.app/'assets/runtime-packages.json').read_text())
        from runtime_source_archive import PINS
        filename='source-'+name+'.zip'
        if filename not in PINS or manifest.get(filename)!=PINS[filename][1]:raise RuntimeError('Optional source archive manifest mismatch')
        self.unzip(BytesIO(read_archive(self.app,filename,self.check)),dest)
    def voice(self,breeze=False):
        if breeze and not (self.root/'breeze-tts-main/infer.py').is_file():
            from runtime_source_archive import archive
            archive(self.app,'source-breeze.zip',self.check)
        legacy=self.root/'Chatterbox/runtime2/python.exe';modern=self.root/'Runtimes/voice/Scripts/python.exe'
        py=self.python(self.root/'Runtimes/voice')
        ready=py.parent.parent/'ready.json'
        if not ready.is_file():
            choice=self.torch(py,version='2.11.0')
            self.pip(py,'qwen-tts==0.1.1','transformers==4.57.3','soundfile>=0.13','numpy>=2')
            ready.write_text(json.dumps({'device_selection':choice}),encoding='utf-8')
        if breeze and not (self.root/'breeze-tts-main/infer.py').is_file():self.source('breeze',self.root/'breeze-tts-main')
    def music(self):
        base=self.root/'ACE-Step-1.5-main';py=base/'.venv/Scripts/python.exe'
        if music_runtime_ready(base):
            return
        self.source('ace',base)
        py=self.python(base/'.venv')
        self.torch(py,version='2.7.1')
        self.pip(py,'transformers==4.57.6','diffusers==0.37.1','accelerate==1.12.0','gradio==6.2.0','soundfile==0.13.1','vector-quantize-pytorch==1.27.20','einops==0.8.2','loguru==0.7.3','numba==0.63.1','diskcache==5.6.3','numpy<3','scipy','pyyaml','omegaconf','safetensors','matplotlib','peft','toml','torchao==0.16.0','torchcodec==0.10.0')
        self.step('Testing the ACE-Step music backend…')
        self.command([py,'-c',
            'from acestep.handler import AceStepHandler; from acestep.llm_inference import LLMHandler; '
            'from acestep.inference import GenerationParams, GenerationConfig, generate_music'],cwd=base)
        self.command([py,'-E','-s','-X','utf8','-m','acestep.acestep_v15_pipeline','--help'],cwd=base)
        (base/'.venv/creative-studio-ready.json').write_text(
            json.dumps({'source_sha256':json.loads((self.app/'assets/runtime-packages.json').read_text())['source-ace.zip']}),
            encoding='utf-8')
    def comfy_source(self,revision=None):
        directory=self.root/'ComfyUI_windows_portable/ComfyUI'
        from backend_registry import connect
        if (directory/'main.py').is_file() and (directory/'requirements.txt').is_file():
            connect(self.app,directory);return directory
        created=not directory.exists()
        if revision is None:
            response=requests.get('https://api.github.com/repos/Comfy-Org/ComfyUI/commits/master',timeout=30);response.raise_for_status();revision=response.json()['sha']
        archive=self.download('https://github.com/Comfy-Org/ComfyUI/archive/'+revision+'.zip','comfy-'+revision+'.zip');staging=self.cache/('comfy-'+revision);self.unzip(archive,staging)
        candidates=list(staging.glob('*/main.py'))
        if len(candidates)!=1:raise RuntimeError('Official ComfyUI source layout changed.')
        shutil.copytree(candidates[0].parent,directory,dirs_exist_ok=True)
        connect(self.app,directory,created=created);return directory
    def comfy_portable(self,base):
        from tempfile import TemporaryDirectory
        from backend_registry import connect

        tar=Path(os.environ['SystemRoot'])/'System32/tar.exe'
        archive=self.release_asset('Comfy-Org/ComfyUI',lambda name:name=='ComfyUI_windows_portable_nvidia.7z')
        self.message('Extracting the verified ComfyUI archive…')
        with TemporaryDirectory(prefix='comfy-extract-',dir=self.cache) as temporary:
            self.command([tar,'-xf',archive,'-C',temporary])
            staged=Path(temporary)/base.name
            python=staged/'python_embeded/python.exe'
            main=staged/'ComfyUI/main.py'
            if not python.is_file() or not main.is_file():
                raise RuntimeError('The official ComfyUI archive is missing its Python runtime or application.')
            self.message('Testing the ComfyUI CUDA runtime…')
            self.command([python,'-s','-c',
                          'import torch; x=torch.ones(8,device="cuda"); assert float((x+x).sum())==16; print(torch.__version__,torch.cuda.get_device_name())'])
            self.check()
            created=not base.exists()
            if created:
                staged.rename(base)
            else:
                # Preserve model junctions, workflows, custom nodes, and user files
                # created by an install that was interrupted before provisioning.
                data_dirs={'models','input','output','temp','user','custom_nodes'}
                def existing_data(folder,names):
                    if Path(folder)==staged:
                        return ['python_embeded']
                    if Path(folder)==main.parent:
                        return [name for name in names if name in data_dirs and (base/'ComfyUI'/name).exists()]
                    return []
                shutil.copytree(staged,base,dirs_exist_ok=True,ignore=existing_data)
                self.promote_comfy_python(base,python.parent)
            connect(self.app,base,created=created)

    def promote_comfy_python(self,base,extracted):
        import uuid

        runtime=base/'python_embeded'
        if base.resolve()!=base or runtime.exists() and runtime.resolve()!=runtime:
            raise RuntimeError('ComfyUI Python uses a redirected folder. Choose a regular folder for the runtime.')
        old=base/('python_embeded-incomplete-'+uuid.uuid4().hex[:8])
        if runtime.exists():
            runtime.rename(old)
        try:
            extracted.rename(runtime)
        except OSError:
            if old.exists():
                old.rename(runtime)
            raise

    def comfy(self):
        base=self.root/'ComfyUI_windows_portable'
        portable=base/'python_embeded'
        managed=self.root/'Runtimes/comfy/Scripts/python.exe'
        from auto_device import select
        choice=select()
        if not (portable_comfy_ready(base) or (managed.is_file() and
                (managed.parent.parent/'device-selection.json').is_file() and (base/'ComfyUI/main.py').is_file())):
            tar=Path(os.environ.get('SystemRoot','C:/Windows'))/'System32/tar.exe'
            use_portable=(tar.is_file() and (portable.exists() or not (base/'ComfyUI/main.py').is_file())
                          and choice['device']=='cuda' and (choice.get('driver_cuda_api') or 0)>=13000
                          and (choice.get('compute_capability') or 0)>=7.5)
            if use_portable:
                self.comfy_portable(base)
            else:
                directory=self.comfy_source()
                py=self.python(managed.parent.parent)
                self.torch(py)
                self.pip(py,'-r',str(directory/'requirements.txt'))
                (managed.parent.parent/'device-selection.json').write_text(json.dumps(choice),encoding='utf-8')
        workflow=base/'ComfyUI/user/default/workflows/Pixal3D-TRELLIS2.json';workflow.parent.mkdir(parents=True,exist_ok=True)
        if not workflow.exists():shutil.copy2(self.app/'assets/Pixal3D-TRELLIS2.json',workflow)
    def llm(self,reviewed=None):
        base=self.root/'Ollama';exe=base/'ollama.exe'
        if not exe.is_file():
            if reviewed is None:archive=self.release_asset('ollama/ollama',lambda n:n=='ollama-windows-amd64.zip')
            else:
                if reviewed!=ollama_chat_setup_plan():raise ValueError('The official Ollama release changed; review the setup again.')
                archive=self.download(reviewed['url'],reviewed['name'],reviewed['sha256'])
                if archive.stat().st_size!=reviewed['bytes']:raise ValueError('Ollama archive size did not match the reviewed release.')
            self.unzip(archive,base)
        from model_storage import assistant_weights, managed_folder
        model=assistant_weights(self.root,self.app)
        if not model.is_file():return
        self.message('Registering the local assistant model…')
        env=os.environ.copy();env.update(OLLAMA_HOST='127.0.0.1:11435',OLLAMA_MODELS=str(managed_folder(self.app, 'Ollama/models')))
        import subprocess
        try:
            with socket.create_connection(('127.0.0.1',11435),timeout=1):pass
        except OSError:subprocess.Popen([str(exe),'serve'],env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        for _ in range(60):
            self.check()
            try:
                with socket.create_connection(('127.0.0.1',11435),timeout=1):break
            except OSError:time.sleep(1)
        from tempfile import NamedTemporaryFile
        with NamedTemporaryFile(prefix='CreativeModelfile-', dir=model.parent,
                                mode='w',encoding='utf-8',delete=False) as target:
            target.write('FROM ./'+model.name+'\nPARAMETER num_ctx 4096\n')
            modelfile=Path(target.name)
        try:
            result=run_job([exe,'create','creative-prompt','-f',modelfile],self.event,cwd=model.parent,timeout=300,env=env)
            if result.returncode:
                raise RuntimeError((result.stderr or result.stdout)[-1200:])
        finally:
            modelfile.unlink(missing_ok=True)
    def manual(self):
        from manual_rig import find_blender
        if find_blender():return
        self.message('Finding the Blender background binding runtime…')
        import re
        html=requests.get('https://download.blender.org/release/Blender5.2/',timeout=30);html.raise_for_status()
        names=re.findall(r'href="(blender-[0-9.]+-windows-x64.zip)"',html.text)
        if not names:raise RuntimeError('Blender download not found')
        name=max(names,key=lambda name:tuple(int(part) for part in name.split('-')[1].split('.')))
        archive=self.download('https://download.blender.org/release/Blender5.2/'+name,name)
        self.unzip(archive,self.root/'Blender')
        blender=find_blender()
        if not blender:raise RuntimeError('The Blender archive did not contain blender.exe.')
        self.command([blender,'--version'])
    def rigging(self):
        base=self.root/'UniRig'
        marker=base/'installation.json'
        if marker.is_file() and (base/'.venv/Scripts/python.exe').is_file() and (
                base/'src/model/michelangelo/models/tsal/sal_perceiver.py').is_file():return
        from model_storage import managed_folder
        if not all((managed_folder(self.app,'UniRig/checkpoints')/path).is_file() for path in (
            'skeleton/articulation-xl_quantization_256/model.ckpt','skin/articulation-xl/model.ckpt')):
            raise RuntimeError('Install UniRig from Manage Models to download the two required checkpoints.')
        self.source('unirig',base);py=self.python(base/'.venv')
        self.torch(py,version='2.7.1')
        self.pip(py,'numpy==1.26.4','transformers==4.51.3','python-box','einops','omegaconf','pytorch_lightning==2.5.2','lightning==2.5.2','addict','timm','fast-simplification','bpy==4.2.0','trimesh','open3d','pyrender','huggingface_hub<1','wandb','psutil','spconv-cu124==2.3.8','nvidia-cuda-runtime-cu12','nvidia-cuda-nvrtc-cu12','nvidia-cublas-cu12','nvidia-cusparse-cu12','nvidia-curand-cu12','nvidia-cusolver-cu12','torch_scatter==2.1.2+pt27cpu','torch_cluster==1.6.3+pt27cpu',links='https://data.pyg.org/whl/torch-2.7.0+cpu.html')
        shutil.copytree(base/'flash_attn_shim',base/'.venv/Lib/site-packages/flash_attn',dirs_exist_ok=True)
        example=self.download('https://media.githubusercontent.com/media/VAST-AI-Research/UniRig/main/examples/giraffe.glb','unirig-test.glb')
        self.message('Testing AI rigging on CUDA…');self.command([py,self.app/'rig_worker.py',base,example,base/'test-output/giraffe-rigged.glb'])
        marker.write_text(json.dumps({'backend':'UniRig','cuda_test':'passed'}))
    def ensure(self,kind):
        if not self.approved:raise PermissionError('Review and approve the engine setup plan before executing installation code')
        if kind=='wangp':
            from supratex_windows import install
            return install(self)
        if kind=='trellis-v1':
            return self.trellis_v1()
        if kind=='editor':
            py=self.python(self.root/'Runtimes/video-editor');self.pip(py,'imageio-ffmpeg==0.6.0');self.command([py,'-c','import imageio_ffmpeg, subprocess; subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-version"],check=True)']);return
        if kind=='transcription':
            self.voice()
            py=self.root/'Runtimes/voice/Scripts/python.exe'
            self.pip(py,'scipy>=1.15,<2')
            self.message('Preparing and verifying offline reference transcription…')
            self.command([py,self.app/'transcribe_worker.py','--prepare',self.root])
            return
        {'voice':self.voice,'breeze':lambda:self.voice(True),'music':self.music,'comfy':self.comfy,'llm':self.llm,'rigging':self.rigging,'manual':self.manual,'postprocessing':self.postprocessing}[kind]()
    def trellis_v1(self):
        from native_mesh_worker import trellis_v1_requirements
        from auto_device import local_hardware

        reason=trellis_v1_requirements(local_hardware())
        if reason:raise RuntimeError(reason)
        base=self.root/'Runtimes/trellis-v1'
        source=base/'code'
        self.plan_steps(5)
        self.step('Downloading and verifying the TRELLIS v1 Windows runtime…')
        name='NEW_v40_py311_trellis_stableprojectorz.zip'
        release='https://github.com/IgorAherne/trellis-stable-projectorz/releases/download/latest/'
        archive=self.download(release+name,name,'4059c95d85d62525f6c4423175f87365d8c85e0f9bea37d2f00ed5980db29f57')
        if not (source/'trellis/pipelines/trellis_image_to_3d.py').is_file():
            self.unzip(archive,base)
        self.complete_step()
        self.step('Preparing isolated Python and CUDA…')
        py=self.python(source/'.venv')
        self.pip(py,'torch==2.7.0','torchvision==0.22.0','torchaudio==2.7.0',index='https://download.pytorch.org/whl/cu128')
        self.complete_step()
        self.step('Installing compatible TRELLIS dependencies…')
        self.pip(py,'-r',str(source/'requirements.txt'),'xformers==0.0.30',
                 'https://github.com/EasternJournalist/utils3d/archive/9a4eb15e4021b67b12c460c7057d642626897ec8.zip',
                 *map(str,sorted((source/'whl').glob('*.whl'))))
        xformers=py.parent.parent/'Lib/site-packages/xformers'
        for folder in (xformers,xformers/'flash_attn_3'):
            if (folder/'pyd').is_file() and not (folder/'_C.pyd').exists():(folder/'pyd').replace(folder/'_C.pyd')
        self.complete_step()
        self.step('Checking TRELLIS v1 imports and CUDA…')
        self.command([py,self.app/'native_mesh_worker.py','trellis-v1','--check'],cwd=source)
        self.complete_step()
        self.step('Registering the TRELLIS v1 runtime…')
        (self.app/'trellis-v1-runtime.txt').write_text(str(source),encoding='utf-8')
        self.complete_step()
    def postprocessing(self):
        py=self.python(self.root/'Runtimes/postprocessing')
        self.pip(py,'numpy==2.4.6','scipy==1.17.1','trimesh==5.2.0','lxml>=5,<7','networkx>=3,<4','rtree==1.4.1','manifold3d==3.5.4','pymeshlab==2025.7.post1','pymeshfix==0.18.1','pillow==13.0.0')
        self.message('Testing local mesh adapters…');result=run_job([py,self.app/'mesh_kernel.py','--probe'],self.event,timeout=120,env=self.env)
        if result.returncode:raise RuntimeError(result.stderr[-1800:])
        (self.root/'Runtimes/postprocessing/validation.json').write_text(result.stdout.strip(),encoding='utf-8')

PACK_ENGINES={'voice_qwen':'voice','voice_breeze':'breeze','music':'music','llm':'llm','pixal':'comfy','trellis':'comfy','image':'comfy','dream8':'comfy','dreamxl':'comfy','sdxlturbo':'comfy','sdturbo':'comfy','refiner':'comfy','rig_ai':'rigging'}
PACK_ENGINES.update({k:'comfy' for k in ['hy3d20','hy3d21','hy3dmv','hy3dmvturbo']})

COMPONENTS = (
    ('editor', 'Video tools and FFmpeg'),
    ('llm', 'Ollama for local chat'),
    ('comfy', 'ComfyUI for image and 3D workflows'),
    ('pixel', 'PixelArtistry for 3D and texturing'),
    ('breeze', 'Qwen and Breeze voice tools'),
    ('transcription', 'Offline voice reference transcription'),
    ('music', 'ACE-Step music tools'),
    ('manual', 'Blender for manual rigging'),
    ('postprocessing', '3D repair and post-processing tools'),
    ('rigging', 'UniRig automatic rigging'),
    ('wangp', 'WanGP for SUPRA-Tex'),
    ('hi3d', 'Hi3D 1.0 geometry refinement'),
)

def music_runtime_ready(base):
    core=(base/'.venv/Scripts/python.exe',base/'acestep/handler.py')
    if not all(path.is_file() for path in core):
        return False
    return (base/'.venv/Scripts/acestep.exe').is_file() or (
        (base/'.venv/creative-studio-ready.json').is_file()
        and (base/'acestep/models/mlx/dit_generate.py').is_file())


def portable_comfy_ready(base):
    python=base/'python_embeded'
    return all(path.is_file() for path in (
        base/'ComfyUI/main.py', python/'python.exe',
        python/'Lib/site-packages/torch/__init__.py',
    ))


def installed_components(root, app=None):
    from manual_rig import find_blender
    from transcribe_worker import installed as transcription_installed
    from supratex_windows import runtime as wangp_runtime
    from hi3d_refinement import assets_installed as hi3d_installed

    runtime = root/'Runtimes'
    comfy = root/'ComfyUI_windows_portable'
    editor = runtime/'video-editor'
    music = root/'ACE-Step-1.5-main'
    return {
        'editor': bool(shutil.which('ffmpeg')) or any(
            path.is_file() for path in (editor/'Lib/site-packages/imageio_ffmpeg/binaries').glob('ffmpeg*.exe')),
        'llm': (root/'Ollama/ollama.exe').is_file(),
        'comfy': portable_comfy_ready(comfy) or (
            (comfy/'ComfyUI/main.py').is_file() and (runtime/'comfy/Scripts/python.exe').is_file()
            and (runtime/'comfy/device-selection.json').is_file()),
        'pixel': (runtime/'pixel-comfy/Scripts/python.exe').is_file()
                 and (root/'PixelBackends/runtime-ready.json').is_file(),
        'breeze': all((root/path).is_file() for path in (
            'Runtimes/voice/Scripts/python.exe', 'Runtimes/voice/ready.json', 'breeze-tts-main/infer.py')),
        'transcription': (runtime/'voice/Scripts/python.exe').is_file() and transcription_installed(root),
        'music': music_runtime_ready(music),
        'manual': find_blender() is not None,
        'postprocessing': (runtime/'postprocessing/Scripts/python.exe').is_file()
                          and (runtime/'postprocessing/validation.json').is_file(),
        'rigging': (root/'UniRig/.venv/Scripts/python.exe').is_file() and (root/'UniRig/installation.json').is_file(),
        'wangp': app is not None and wangp_runtime(app) is not None,
        'hi3d': app is not None and hi3d_installed(app),
    }

COMPONENT_CONTENTS = {
    'editor': 'Python video environment and FFmpeg.',
    'llm': 'Ollama Windows service files. Chat models are chosen separately.',
    'comfy': 'ComfyUI with its own Python and compatible PyTorch runtime.',
    'pixel': 'Isolated ComfyUI, PixelArtistry nodes, CUDA packages and the NAF support checkpoint.',
    'breeze': 'Python voice environment, PyTorch, Qwen TTS packages and Breeze code.',
    'transcription': 'Whisper Tiny English checkpoint and its voice runtime dependencies.',
    'music': 'ACE-Step code, Python environment, PyTorch and audio libraries.',
    'manual': 'Blender for mesh operations and manual rigging.',
    'postprocessing': 'Python mesh editing, repair and export libraries.',
    'rigging': 'UniRig code, CUDA dependencies and two model checkpoints via Manage Models.',
    'wangp': 'WanGP code, portable Python, PyTorch CUDA and texturing libraries. SUPRA-Tex weights download separately on first use.',
    'hi3d': 'Downloads the base geometry model and ComfyUI nodes (about 7 GB). Higher-resolution weights are separate.',
}

def component_plan(root, app):
    from auto_device import local_hardware, select
    from hi3d_refinement import status as hi3d_status

    pixel = select(strict_cuda='cu128')
    rigging = select(version='2.7.1')
    components = []
    installed = installed_components(root, app)
    for kind, name in COMPONENTS:
        if kind == 'pixel':
            details = {
                'sources': ['Pinned ComfyUI and PixelArtistry dependencies', 'Pinned CUDA wheels and NAF helper checkpoint'],
                'runs': 'Installs the isolated runtime and validates CUDA and native imports.',
            }
        elif kind == 'hi3d':
            status = hi3d_status(app, local_hardware())
            needs_comfy = status['setup_needed'] and not installed['comfy']
            details = {
                'sources': ['Pinned Hi3D publisher weights and Hi3D ComfyUI nodes'],
                'runs': 'Downloads and verifies the base model and its nodes.',
                'requires': ['comfy'] if needs_comfy else [],
                'download_bytes': 6_980_000_000,
                'block_reason': status['message'] if not status['can_install'] and not needs_comfy else None,
            }
        else:
            details = setup_plan(kind, root, app)
        reason = None
        if kind == 'pixel' and not pixel['compatible']:
            reason = pixel['reason']
        elif kind == 'rigging' and (not rigging['compatible'] or rigging['device'] != 'cuda'):
            reason = 'UniRig automatic rigging requires a supported CUDA device. ' + rigging['reason']
        elif kind == 'rigging' and not installed[kind]:
            reason = 'Set up with the UniRig model and its checkpoints in Manage Models.'
        elif details.get('block_reason'):
            reason = details['block_reason']
        elif details.get('device_selection', {}).get('compatible') is False:
            reason = details['device_selection']['reason']
        components.append({'kind': kind, 'name': name, 'installed': installed[kind], 'skip_reason': reason,
                           'optional':kind in {'wangp','hi3d','rigging'},'deferred':kind=='rigging' and not installed[kind] and rigging['compatible'] and rigging['device']=='cuda','contents':COMPONENT_CONTENTS[kind],**details})
    available = [item for item in components if not item['installed'] and not item['skip_reason']]
    return {
        'destination': str(root),
        'notice': ('Sets up the shared tools for this computer in one task. Setup can download several gigabytes '
                   'and Windows may ask for permission to install the Microsoft C++ runtime. '
                   'Includes offline transcription for voice references. Pick starter models after setup. '
                   'Some optional models need extra dependencies or account access.'),
        'components': components,
        'missing_count': len(available),
        'recommended_missing_count': sum(not item['optional'] for item in available),
    }

def select_components(components, kinds=None):
    if kinds is None:
        return [item for item in components if not item.get('optional')]
    if not isinstance(kinds,list) or not kinds or any(not isinstance(kind,str) for kind in kinds):
        raise ValueError('Choose at least one component to install.')
    requested=set(kinds)
    if requested-{item['kind'] for item in components}:
        raise ValueError('One or more selected components are unknown.')
    for item in components:
        if item['kind'] in requested:
            requested.update(item.get('requires', ()))
    return [item for item in components if item['kind'] in requested]

def install_components(app, state, event, components):
    from pixel_setup import PixelSetup

    enabled = [item for item in components if not item['installed'] and not item['skip_reason']]
    skipped = [item['name'] + ' — ' + item['skip_reason'] for item in components if not item['installed'] and item['skip_reason'] and not item.get('deferred')]
    failures = []
    state.update(components_total=len(enabled), components_completed=0)
    for index, item in enumerate(enabled):
        if event.is_set():
            raise Cancelled()
        state.update(component=item['name'], message='Preparing ' + item['name'] + '…',
                     percent=None, eta=None, stage=None, files_total=None, files_completed=None,
                     downloaded_bytes=None, total_download_bytes=None, transfer_bytes_per_second=None,
                     runtime_steps_total=None, runtime_steps_completed=0, setup_active=False)
        try:
            if item['kind'] == 'pixel':
                PixelSetup(app, state, event, approved=True).ensure()
            elif item['kind']=='hi3d':
                from auto_device import local_hardware
                from hi3d_refinement import install, status
                check=status(app, local_hardware())
                if not check['can_install']:
                    raise RuntimeError(check['message'])
                if not check['installed']:
                    install(app,state,event)
            else:
                Setup(app, state, event, approved=True).ensure(item['kind'])
            if not installed_components(Path(app).parent, app)[item['kind']]:
                raise RuntimeError('Setup finished but verification failed. Run repair from Settings.')
        except Cancelled:
            raise
        except Exception as error:
            failures.append((item['name'], str(error)))
        state['components_completed'] = index + 1
    if event.is_set():
        raise Cancelled()
    return failures, skipped

def ollama_chat_setup_plan():
    """Pin reviewed official Windows runtime bytes before accepting model setup."""
    import re
    with requests.get('https://api.github.com/repos/ollama/ollama/releases/latest',timeout=(5,15),allow_redirects=False) as response:
        response.raise_for_status();release=response.json()
    tag=release.get('tag_name','')
    if not isinstance(tag,str) or not re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+',tag) or release.get('draft') or release.get('prerelease'):
        raise ValueError('No verified stable Windows Ollama release was found.')
    name='ollama-windows-amd64.zip';url='https://github.com/ollama/ollama/releases/download/'+tag+'/'+name
    assets=[a for a in release.get('assets',[]) if a.get('name')==name and a.get('browser_download_url')==url and a.get('state')=='uploaded']
    if len(assets)!=1:raise ValueError('The official Windows Ollama archive is unavailable.')
    asset=assets[0];digest=asset.get('digest','');size=asset.get('size')
    if not isinstance(digest,str) or not re.fullmatch(r'sha256:[a-fA-F0-9]{64}',digest) or type(size) is not int or not 0<size<8*1024**3:
        raise ValueError('The Ollama archive has no verified size and SHA-256.')
    return {'version':tag[1:],'name':name,'url':url,'sha256':digest[7:].lower(),'bytes':size}

def setup_plan(kind,root,app):
    if kind=='pixel':
        from auto_device import select
        choice=select(strict_cuda='cu128')
        return {'engine':kind,'destination':str(root/'Runtimes/pixel-comfy'),
                'notice':COMPONENT_CONTENTS[kind],'requires_code_approval':True,
                'block_reason':None if choice['compatible'] else choice['reason'],
                'sources':['ComfyUI','PixelArtistry','PyPI','PyTorch CUDA 12.8'],
                'runs':'Checks and repairs the isolated PixelArtistry backend.'}
    if kind=='wangp':
        from supratex_windows import setup_plan as wangp_plan
        return wangp_plan(app)
    if kind=='trellis-v1':
        from auto_device import local_hardware
        from native_mesh_worker import trellis_v1_requirements
        return {'engine':kind,'destination':str(root/'Runtimes/trellis-v1'),
                'notice':('Downloads and installs an isolated Windows CUDA runtime. It uses a 312 MB verified archive '
                          'and several GB of Python packages. The first generation also downloads official model weights.'),
                'block_reason':trellis_v1_requirements(local_hardware()),'requires_code_approval':True,
                'sources':['Stable Projectorz TRELLIS v40 (published SHA-256 verified)','PyPI','PyTorch CUDA 12.8','Pinned utils3d'],
                'runs':'Installs in an isolated environment and verifies CUDA before enabling generation.'}
    if kind=='editor':return {'engine':'editor','destination':str(root/'Runtimes/video-editor'),'notice':'Installs a separate Python environment and the imageio-ffmpeg binary package for local video edits. Existing models are preserved. A language model from the library is needed to interpret edit descriptions.','requires_code_approval':True,'sources':['PyPI imageio-ffmpeg Windows wheel and its included FFmpeg binary'],'packages':['imageio-ffmpeg==0.6.0'],'runs':'Installs the reviewed package and executes FFmpeg -version. Model weights are not downloaded.'}
    if kind=='transcription':
        from transcribe_worker import REPOSITORY,REVISION
        return {'engine':kind,'destination':str(root/'Transcription/whisper-tiny.en'),
                'sources':[REPOSITORY+' at '+REVISION,'PyPI SciPy'],
                'runs':'Installs the verified English speech recognition model for offline voice-reference transcription.'}
    recipes={
      'voice':{'sources':['QwenLM/Qwen3-TTS via qwen-tts package','PyTorch CUDA 12.8 wheels'],'packages':['torch==2.11.0','torchaudio==2.11.0','qwen-tts==0.1.1','transformers==4.57.3','soundfile>=0.13','numpy>=2'],'runs':'Installs compatible packages in a separate voice runtime.'},
      'breeze':{'sources':['Packaged Breeze source (checksum verified)','Qwen3-TTS voice dependencies'],'packages':['torch==2.11.0','torchaudio==2.11.0','qwen-tts==0.1.1','transformers==4.57.3','soundfile>=0.13','numpy>=2'],'runs':'Extracts packaged Breeze inference source. Existing runtime is reused.'},
      'music':{'sources':['Packaged ACE-Step source (checksum verified)','PyTorch CUDA 12.8 wheels'],'packages':['torch==2.7.1','torchaudio==2.7.1','torchvision==0.22.1','transformers==4.57.6','diffusers==0.37.1','accelerate==1.12.0','gradio==6.2.0','soundfile==0.13.1','vector-quantize-pytorch==1.27.20','einops==0.8.2','loguru==0.7.3','numba==0.63.1','diskcache==5.6.3','numpy<3','scipy','pyyaml','omegaconf','safetensors','matplotlib','peft','toml','torchao==0.16.0','torchcodec==0.10.0'],'runs':'Installs dependencies in the isolated ACE-Step .venv.'},
      'comfy':{'sources':['Official Comfy-Org/ComfyUI Windows NVIDIA portable release','Packaged built-in workflow'],'packages':['py7zr (archive extraction)'],'runs':'Extracts ComfyUI. Additional model-specific Comfy nodes may require separate setup; a new PC is not marked tested.'},
      'llm':{'sources':['Official ollama/ollama Windows release'],'packages':[],'runs':'Starts a localhost Ollama server, registers the existing GGUF as creative-prompt. No remote inference.'},
      'manual':{'sources':['Official download.blender.org Windows x64 release'],'packages':[],'runs':'Uses existing Blender if present; otherwise downloads Blender for background mesh operations.'},
      'rigging':{'sources':['Packaged VAST-AI-Research/UniRig source (checksum verified)','Official giraffe example','PyTorch/PyG wheels'],'packages':['torch==2.7.1','torchvision==0.22.1','numpy==1.26.4','transformers==4.51.3','python-box','einops','omegaconf','pytorch_lightning==2.5.2','lightning==2.5.2','addict','timm','fast-simplification','bpy==4.2.0','trimesh','open3d','pyrender','huggingface_hub<1','wandb','psutil','spconv-cu124==2.3.8','nvidia-cuda-runtime-cu12','nvidia-cuda-nvrtc-cu12','nvidia-cublas-cu12','nvidia-cusparse-cu12','nvidia-curand-cu12','nvidia-cusolver-cu12','torch_scatter==2.1.2+pt27cpu','torch_cluster==1.6.3+pt27cpu'],'runs':'Installs isolated dependencies, executes UniRig CUDA skeleton + skin inference on the official giraffe, validates exported weights.'}}
    recipes['postprocessing']={'sources':['PyPI binary mesh-library packages'],'packages':['numpy==2.4.6','scipy==1.17.1','trimesh==5.2.0','lxml>=5,<7','networkx>=3,<4','rtree==1.4.1','manifold3d==3.5.4','pymeshlab==2025.7.post1','pymeshfix==0.18.1','pillow==13.0.0'],'runs':'Installs isolated dependencies and executes mesh repair, self-intersection, watertightness and solid-volume tests on generated fixtures.'}
    selected=dict(recipes[kind])
    if kind in {'voice','breeze','music','rigging'}:
        from auto_device import select
        choice=select(version='2.7.1' if kind in {'music','rigging'} else '2.11.0')
        selected['device_selection']=choice;selected['packages']=choice.get('packages',[])+[p for p in selected['packages'] if not p.startswith(('torch==','torchvision==','torchaudio=='))]
        selected['sources']=[s.replace('PyTorch CUDA 12.8 wheels','PyTorch wheels selected for this hardware: '+str(choice.get('index'))) for s in selected['sources']]
    return {'engine':kind,'destination':str(root),'notice':'Installs or repairs the selected local runtime. Existing models and settings are preserved. Review the sources and code actions below.','requires_code_approval':True,**selected}

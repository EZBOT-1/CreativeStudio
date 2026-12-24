"""Shared model preview preparation and in-app landmark rigging."""
from pathlib import Path
import base64,struct,tempfile,subprocess,json,shutil,uuid,threading,time,math
from manual_rig import find_blender
from job_control import run as run_job, Cancelled

class RiggingService:
    def __init__(self,directory,queue=None):
        self.directory=Path(directory);self.source=None
        self.queue=queue;self.cancel_event=threading.Event()
        self.state={'running':False,'message':'Choose a model to begin.','url':None,'result':None,'started_at':0,'finished_at':0,'ai_ready':self.ai_ready()}
    def ai_ready(self):
        base=self.directory.parent/'UniRig'
        return all((base/path).is_file() for path in (
            'installation.json','.venv/Scripts/python.exe','src/model/michelangelo/models/tsal/sal_perceiver.py'))
    def prepare_drop(self,name,data):
        if self.state['running']:raise RuntimeError('Wait for rigging to finish.')
        name=Path(str(name)).name
        if not name.lower().endswith('.glb') or not isinstance(data,str) or len(data)>134_000_000 or not data.startswith('data:') or ',' not in data:
            raise ValueError('Drop one self-contained GLB under 100 MB.')
        raw=base64.b64decode(data.split(',',1)[1],validate=True)
        if not 20<=len(raw)<=100_000_000:raise ValueError('The GLB size is invalid.')
        magic,version,total,length,kind=struct.unpack_from('<4sIIII',raw)
        if (magic,version,total,kind)!=(b'glTF',2,len(raw),0x4E4F534A) or length>len(raw)-20:
            raise ValueError('Choose a valid GLB file.')
        scene=json.loads(raw[20:20+length])
        if not scene.get('meshes') or any(item.get('uri') and not item['uri'].startswith('data:') for item in [*scene.get('images',[]),*scene.get('buffers',[])]):
            raise ValueError('The GLB must contain a mesh and embed all assets.')
        safe=''.join(char if char.isalnum() or char in ' -_' else '_' for char in Path(name).stem)[:80].strip()
        with tempfile.TemporaryDirectory() as folder:
            source=Path(folder)/('Model '+safe+'.glb')
            source.write_bytes(raw)
            return self.prepare(source)
    def prepare_viewer_drop(self,name,data):
        from viewer_drop import decode, validate_file, gltf_scene
        from timeline_project import _plain
        if self.state['running']:
            raise RuntimeError('Wait for rigging to finish.')
        ext,raw,label=decode(name,data)
        kind,raw=validate_file(ext,raw)
        with tempfile.TemporaryDirectory(prefix='studio-viewer-import-') as folder:
            src=Path(folder)/('source'+ext)
            src.write_bytes(raw)
            preview=src
            if kind!='splat' and ext!='.glb':
                preview=Path(folder)/'preview.glb'
                if ext=='.3mf':
                    from mesh_service import convert_3mf
                    convert_3mf(self.directory.parent,src,preview)
                else:
                    blender=find_blender()
                    if not blender:
                        raise RuntimeError('Install Blender from the 3D Viewer supported formats panel.')
                    script=self.directory/'blender_viewer_drop.py'
                    result=run_job([blender,'--background','--factory-startup','--disable-autoexec',
                                    '--python-exit-code','1','--python',script,'--',src,preview],
                                   threading.Event(),timeout=180)
                    if result.returncode or not preview.is_file():
                        raise ValueError('Blender could not read visible geometry from this file.')
                if not 0<preview.stat().st_size<=150_000_000:
                    raise ValueError('The converted preview exceeds the viewer limit.')
                gltf_scene(preview.read_bytes(),True)
            if self.state['running']:
                raise RuntimeError('Wait for rigging to finish.')
            # Source files and intermediate converter outputs are never published.
            cache=self.directory/'generated'
            cache.mkdir(exist_ok=True);_plain(cache,True)
            previews=cache/'rigging'
            previews.mkdir(exist_ok=True);_plain(previews,True)
            target=previews/uuid.uuid4().hex
            target.mkdir()
            result=target/('Viewer preview'+preview.suffix)
            shutil.copyfile(preview,result)
        self.source=result if kind=='mesh' else None
        notes={'mesh':'Model ready. The original file was not changed.',
               'points':'PLY point positions ready. This file has no mesh faces.',
               'splat':'Gaussian splat ready. Mesh tools do not apply to splats.'}
        if ext in {'.obj','.fbx'}:
            notes['mesh']+=' External textures are not loaded from dropped files.'
        self.state.update(message=notes[kind],url=result.relative_to(self.directory).as_posix(),
                          result=str(result),original_mesh_result=str(result) if kind=='mesh' else None,
                          preview_model=None,name=label,viewer_kind=kind)
        return dict(self.state)

    def prepare(self,source):
        if self.state['running']:raise RuntimeError('Wait for rigging to finish')
        path=Path(source).resolve()
        if not path.is_file() or path.suffix.lower() not in {'.glb','.gltf','.fbx','.obj','.stl','.ply','.blend','.usd','.usda','.usdc','.usdz','.abc','.3mf'}:raise ValueError('Choose a GLB, glTF, FBX, OBJ, STL, PLY, Blender, USD, Alembic, or 3MF file')
        folder=self.directory/'generated/rigging'/uuid.uuid4().hex;folder.mkdir(parents=True)
        target=folder/(path.stem+'.glb')
        if path.suffix.lower()=='.glb':shutil.copy2(path,target)
        elif path.suffix.lower()=='.3mf':
            from mesh_service import convert_3mf
            convert_3mf(self.directory.parent,path,target)
        else:self._blender(path,target)
        self.source=target;self.state.update(message='Model ready. Rotate, zoom, and pan to inspect it.',url=target.relative_to(self.directory).as_posix(),result=str(target),original_mesh_result=str(target),name=target.name,viewer_kind='mesh',preview_model=None)
        return dict(self.state)
    def _blender(self,source,target,points=None):
        exe=find_blender()
        if not exe:raise RuntimeError('Install Blender from the Rigging tab to import this file or bind joints.')
        args=[str(exe),'--background','--factory-startup','--disable-autoexec','--python',str(self.directory/'blender_landmark_rig.py'),'--',str(source),str(target)]
        if points is not None:
            data=target.with_suffix('.joints.json');data.write_text(json.dumps(points));args.append(str(data))
        result=run_job(args,self.cancel_event,timeout=600)
        target.with_suffix('.log').write_text(result.stdout+'\n'+result.stderr,encoding='utf-8')
        if result.returncode or not target.is_file():raise RuntimeError((result.stderr+'\n'+result.stdout)[-1400:])
    def bind(self,points):
        if self.state['running']:return 'Rigging is already running.'
        if not self.source:return 'Choose a model first.'
        allowed={'pelvis','chest','neck','head'}|{s+'_'+j for s in ('left','right') for j in ('shoulder','elbow','wrist','hand','hip','knee','ankle','toe')}
        if not isinstance(points,dict) or 'pelvis' not in points or any(k not in allowed or not isinstance(v,list) or len(v)!=3 or any(not isinstance(n,(float,int)) or isinstance(n,bool) or not math.isfinite(n) for n in v) for k,v in points.items()):return 'Place valid joint markers first.'
        chains=[{'chest','neck','head'}]+[{side+'_'+x for x in limb} for side in ('left','right') for limb in [('shoulder','elbow','wrist'),('hip','knee','ankle')]]
        if any(chain.intersection(points) and not chain.issubset(points) for chain in chains):return 'Place all the joints for each selected body part.'
        if len(points)<4:return 'Select a body part and place its joints first.'
        self.cancel_event.clear();source=self.source;target=source.with_name(source.stem+'-rigged-'+uuid.uuid4().hex[:6]+'.glb')
        self.state.update(running=True,message='Building skeleton and binding weights…',started_at=time.time(),finished_at=0)
        def task():
            try:
                self._blender(source,target,points)
                log=target.with_suffix('.log').read_text(encoding='utf-8')
                method=' Distance-based fallback weights were used; review deformation before animating.' if 'BINDING_METHOD=distance' in log else ' Automatic heat weighting passed validation.'
                self.state.update(result=str(target),url=target.relative_to(self.directory).as_posix(),name=target.name,message='Rigged model ready. Inspect it and choose Save.'+method)
            except Cancelled:self.state['message']='Rigging canceled.'
            except Exception as error:self.state['message']='Rigging failed: '+str(error)
            finally:self.state.update(running=False,finished_at=time.time())
        if self.queue:self.queue.submit('rigging','Landmark rigging',task,self.state,self.cancel_event)
        else:threading.Thread(target=task,daemon=True).start()
        return 'Added to Tasks.'
    def cancel(self):
        if not self.state['running']:return 'No rigging task is running.'
        if self.queue and self.queue.cancel_queued('rigging'):return 'Queued rigging task removed.'
        self.cancel_event.set();self.state['message']='Canceling rigging…';return self.state['message']
    def auto(self):
        if self.state['running']:return 'A rigging task is already running or queued.'
        if not self.source:return 'Open a model first.'
        if not self.ai_ready():return 'Install or repair UniRig from Manage Models first.'
        base=self.directory.parent/'UniRig';self.cancel_event.clear();source=self.source;target=source.with_name(source.stem+'-ai-rigged-'+uuid.uuid4().hex[:6]+'.glb')
        self.state.update(running=True,message='Predicting skeleton and skin weights…',started_at=time.time(),finished_at=0)
        def task():
            try:
                import os
                from gpu_distribution import primary_cuda_environment
                result=run_job([base/'.venv/Scripts/python.exe',self.directory/'rig_worker.py',base,source,target],
                               self.cancel_event,timeout=3600,env={**os.environ,**primary_cuda_environment(app=self.directory)})
                target.with_suffix('.log').write_text(result.stdout+'\n'+result.stderr,encoding='utf-8')
                if result.returncode or not target.is_file():raise RuntimeError((result.stderr+'\n'+result.stdout)[-1700:] or 'UniRig returned no weighted model.')
                from rig_worker import validate_glb
                bones=validate_glb(target)
                self.state.update(result=str(target),url=target.relative_to(self.directory).as_posix(),name=target.name,message=f'AI rig ready: {bones} joints. Inspect it and choose Save.')
            except Cancelled:self.state['message']='AI rigging canceled.'
            except Exception as error:self.state['message']='AI rigging failed: '+str(error)
            finally:self.state.update(running=False,finished_at=time.time())
        if self.queue:self.queue.submit('rigging','AI rigging',task,self.state,self.cancel_event)
        else:threading.Thread(target=task,daemon=True).start()
        return 'Added to Tasks.'

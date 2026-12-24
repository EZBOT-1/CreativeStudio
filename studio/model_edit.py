"""Recoverable static mesh editing using the application's Blender runtime."""
import json,math,threading,uuid
from pathlib import Path
from manual_rig import find_blender
from job_control import run,Cancelled


class ModelEdit:
    def __init__(self,app,tasks):
        self.app=Path(app);self.tasks=tasks;self.event=threading.Event();self.lock=threading.RLock()
        self.history=[];self.cursor=-1;self.history_floor=0;self.state={'running':False,'message':'Open a model or use an Edit model button.'}

    def open(self,source):
        with self.lock:
            if self.state.get('running'):raise ValueError('Finish or cancel the current edit first.')
            path=Path(source).resolve()
            if not path.is_file() or path.suffix.lower() not in {'.glb','.gltf','.obj','.stl','.ply','.fbx','.blend'}:raise ValueError('Choose a supported 3D model.')
            self.history=[str(path)];self.cursor=0;self.history_floor=1
            from mesh_output import print_texture_pitch
            self.state={'running':False,'result':str(path),'supratex_input_pitch':print_texture_pitch(path),
                        'message':'Original loaded. Edits create separate static copies.'}
            return self.start('prepare',{})

    def clear(self):
        with self.lock:
            if self.state.get('running'):
                raise ValueError('Finish or cancel the current edit first.')
            self.history=[]
            self.cursor=-1;self.history_floor=0
            self.state={'running':False,'message':'Open a model to begin.'}

    def start(self,operation,values):
        allowed={'prepare','resize','bevel','boolean','text','rotate','place'}
        if operation not in allowed:raise ValueError('Choose a supported edit.')
        values=dict(values or {})
        # Every numeric value is bounded before invoking the worker.
        for key,value in values.items():
            if isinstance(value,(int,float)) and (not math.isfinite(value) or abs(value)>10000):raise ValueError('Use finite measurements within 10,000 mm.')
        if len(str(values.get('text','')))>200:raise ValueError('Keep text within 200 characters.')
        if len(json.dumps(values))>10000:raise ValueError('The edit settings are too large.')
        with self.lock:
            if self.state.get('running'):raise ValueError('Finish or cancel the current edit first.')
            if self.cursor<0:raise ValueError('Open a model first.')
            blender=find_blender()
            if not blender:raise ValueError('Install the shared Blender mesh tools from Install / Repair.')
            source=Path(self.history[self.cursor]);folder=self.app/'generated/model-edits'/uuid.uuid4().hex;folder.mkdir(parents=True)
            target=folder/'Edited-model.glb';config=folder/'edit.json'
            config.write_text(json.dumps({'source':str(source),'output':str(target),'operation':operation,'settings':values}),encoding='utf-8')
            self.event.clear();self.state.update(running=True,started_at=0,finished_at=0,message='Preparing '+operation+'...',overall_percent=None)
            def task():
                result=run([blender,'--background','--factory-startup','--disable-autoexec','--python',self.app/'blender_model_edit.py','--',config],self.event,timeout=240)
                (folder/'operation.log').write_text(result.stdout+'\n'+result.stderr,encoding='utf-8')
                if result.returncode or not target.is_file():raise RuntimeError('The edit could not be completed. '+(result.stderr or result.stdout)[-1200:])
                if self.event.is_set():raise Cancelled()
                report=json.loads((folder/'dimensions.json').read_text(encoding='utf-8'))
                with self.lock:
                    self.history=self.history[:self.cursor+1]+[str(target)];self.cursor+=1
                    if operation=='rotate':
                        self.state.pop('supratex_input_pitch',None)
                    self.state.update(result=str(target),preview_model=str(target),dimensions_mm=report['dimensions_mm'],message='Edit saved as a new copy.',overall_percent=100)
                from mesh_output import record,read_generator,saved_reference
                record(target,read_generator(source),app=self.app,reference=saved_reference(self.app,source))
            self.tasks.submit('model-edit',operation.title()+' 3D model',task,self.state,self.event,resource='cpu')
        return 'Added to Tasks.'

    def convert_splat(self, source, resolution):
        if type(resolution) is not int or resolution not in (128,256,384):
            raise ValueError('Choose a supported mesh resolution.')
        base=self.app.parent/'ComfyUI_windows_portable/ComfyUI'
        python=base.parent/'python_embeded/python.exe'
        if not python.is_file():
            python=self.app.parent/'Runtimes/comfy/Scripts/python.exe'
        if not python.is_file() or not (base/'comfy_extras/nodes_gaussian_splat.py').is_file():
            raise ValueError('Install or repair the shared ComfyUI engine to convert splats.')
        source=Path(source).resolve()
        from dashboard_outputs import output_kind
        if not source.is_file() or output_kind(source)!='Gaussian splat':
            raise ValueError('Choose a Gaussian splat in SPZ, SPLAT, KSPLAT or Gaussian PLY format.')
        with self.lock:
            if self.state.get('running'):
                raise ValueError('Finish or cancel the current edit first.')
            folder=self.app/'generated/model-edits'/uuid.uuid4().hex
            folder.mkdir(parents=True)
            from output_names import filename
            target=folder/filename(source.stem+' mesh','.glb')
            self.event.clear()
            self.state.update(running=True,message='Preparing Gaussian splat',generation_stage='Converting splat',prompt_id=None)

            def task():
                from mesh_output import read_generator, record, saved_reference, triangle_count
                from generation_records import link_mesh_variant
                from gpu_distribution import primary_cuda_environment
                import os
                self.state.update(generation_detail='Extracting a colored triangle surface')
                result=run([python,'-s',self.app/'splat_to_mesh_worker.py',source,target,resolution],self.event,
                           cwd=base,env={**os.environ,**primary_cuda_environment(app=self.app)},timeout=900)
                (folder/'operation.log').write_text(result.stdout+'\\n'+result.stderr,encoding='utf-8')
                if result.returncode or not target.is_file() or not triangle_count(target):
                    raise RuntimeError('Splat conversion failed. '+(result.stderr or result.stdout)[-900:])
                report=json.loads((folder/'dimensions.json').read_text(encoding='utf-8'))
                record(target,read_generator(source) or 'Gaussian splat conversion',app=self.app,reference=saved_reference(self.app,source))
                link_mesh_variant(self.app,target,source)
                with self.lock:
                    self.history=[str(target),str(target)];self.cursor=1
                    self.state.update(result=str(target),preview_model=str(target),dimensions_mm=report['dimensions_mm'],
                                      message='GLB mesh ready to edit.',overall_percent=100)
            self.tasks.submit('model-edit','Convert Gaussian splat to GLB',task,self.state,self.event)
        return 'Added to Tasks.'

    def snapshot(self):
        from task_timing import snapshot
        from urllib.parse import quote
        with self.lock:
            value=snapshot(self.state);source=Path(value['result']) if value.get('result') else None
            if source and source.is_relative_to(self.app.resolve()):
                value['url']=quote(source.relative_to(self.app.resolve()).as_posix())
                from mesh_output import triangle_count
                value['triangles']=triangle_count(source)
            value.update(can_undo=self.cursor>self.history_floor,can_redo=self.cursor+1<len(self.history),edits=max(0,self.cursor-self.history_floor))
            return value

    def undo(self,redo=False):
        with self.lock:
            if self.state.get('running'):raise ValueError('Finish or cancel the current edit first.')
            target=self.cursor+(1 if redo else -1)
            if not self.history_floor<=target<len(self.history):return self.snapshot()
            self.cursor=target;path=Path(self.history[target]);self.state.update(result=str(path),preview_model=str(path),message='History restored.')
            self.state.pop('dimensions_mm',None);self.state.pop('triangles',None)
            report=path.parent/'dimensions.json'
            if report.is_file():self.state['dimensions_mm']=json.loads(report.read_text(encoding='utf-8'))['dimensions_mm']
            return self.snapshot()

    def cancel(self):
        self.event.set();self.tasks.cancel_queued('model-edit');return 'Cancel requested. Your last saved model is preserved.'

    def adopt(self,source,dimensions=None):
        path=Path(source).resolve()
        if not path.is_file() or not path.is_relative_to((self.app/'generated').resolve()):raise ValueError('Choose a generated processing result.')
        with self.lock:
            self.history=self.history[:self.cursor+1]+[str(path)];self.cursor+=1
            self.state.update(result=str(path),preview_model=str(path),message='Processed copy loaded. Undo restores the previous model.')
            self.state.pop('original_mesh_result',None)
            if dimensions:self.state['dimensions_mm']=dimensions

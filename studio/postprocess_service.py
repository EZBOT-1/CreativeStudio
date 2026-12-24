"""Queued, cancellable local processing. Original input is never overwritten."""
from pathlib import Path
import json,threading,uuid,shutil,time,os
from job_control import run,Cancelled
from manual_rig import find_blender
from printers import Printers
from postprocess_contract import OPERATIONS,PRESETS,DEFAULTS,validate_settings
class PostProcessing:
    def __init__(self,app,queue):
        self.app=Path(app);self.root=self.app.parent;self.queue=queue;self.printers=Printers(app);self.event=threading.Event();self.state={'running':False,'message':'Choose processing options.','started_at':0,'finished_at':0};self.owner=None
    def configuration(self):
        try:saved=json.loads((self.app/'postprocessing-settings.json').read_text(encoding='utf-8'))
        except (OSError,ValueError):saved={}
        return {'operations':list(OPERATIONS.values()),'presets':PRESETS,'settings':{**DEFAULTS,**saved},'printers':self.printers.list(),'tools':self.tools()}
    def save_settings(self,settings):
        if not isinstance(settings,dict) or len(json.dumps(settings))>30000:raise ValueError('Invalid processing configuration')
        (self.app/'postprocessing-settings.json').write_text(json.dumps(settings,indent=2),encoding='utf-8');return 'Saved'
    def tools(self):
        py=self.root/'Runtimes/postprocessing/Scripts/python.exe';record=self.root/'Runtimes/postprocessing/validation.json'
        try:validated=json.loads(record.read_text())
        except (OSError,ValueError):validated={}
        rows=[{'name':'Blender / QuadriFlow','available':bool(find_blender()),'status':'Installed; background export/repair tested in this session' if find_blender() else 'Missing','backend':str(find_blender() or '')}]
        for name in ['trimesh','pymeshlab','pymeshfix','manifold3d']:
            rows.append({'name':name,'available':bool(py.is_file() and name in validated),'status':'Functional test passed · '+validated[name]['version'] if py.is_file() and name in validated else 'Install and test repair libraries'})
        for name,exes in {'OrcaSlicer':['orca-slicer','OrcaSlicer'],'PrusaSlicer':['prusa-slicer','prusaslicer'],'Bambu Studio':['bambu-studio'],'Instant Meshes':['InstantMeshes'],'Open3D':['open3d'],'MeshLib':['meshlib'],'CGAL':['CGAL'],'libigl':['libigl']}.items():
            found=next((shutil.which(exe) for exe in exes if shutil.which(exe)),None)
            rows.append({'name':name,'available':bool(found),'status':'Executable found; not an inference/geometry validation' if found else 'Optional; core pipeline uses other local engines','backend':found})
        return rows
    def start(self,owner,settings,approved=False):
        if self.state['running']:return 'Post Processing is already running or queued.'
        if owner.get('running'):return 'Wait for model generation or rigging to finish.'
        printer=self.printers.get(settings.get('printer_id',''));options=validate_settings(settings,printer)
        destructive=set(options['operations'])-{'detail','overhangs','fragile','integrity','printability','compatibility','export','report'}
        if destructive and approved is not True:raise PermissionError('Review and approve the listed geometry changes before processing.')
        original=owner.get('original_mesh_result') or owner.get('preview_model') or owner.get('result')
        source=original if options['input']=='original' else owner.get('preview_model') or owner.get('result')
        if not source or not Path(source).is_file():raise ValueError('Open or generate a 3D model first.')
        blender=find_blender()
        if not blender:raise RuntimeError('Install the Blender background runtime from Check setup.')
        py=self.root/'Runtimes/postprocessing/Scripts/python.exe'
        need={'nonmanifold','internal','floating','watertight','intersections'}.intersection(options['operations'])
        if need and not py.is_file():raise RuntimeError('Install and test repair libraries from Advanced Settings before running these operations.')
        self.save_settings(settings);folder=self.app/'generated/postprocessing'/uuid.uuid4().hex;folder.mkdir(parents=True)
        backup=folder/(Path(source).stem+'-original'+Path(source).suffix);shutil.copy2(source,backup)
        timing_path=self.app/'postprocessing-timings.json';timing_key=','.join(sorted(options['operations']))
        try:timings=json.loads(timing_path.read_text(encoding='utf-8'))
        except (OSError,ValueError):timings={}
        request={'source':str(backup),'folder':str(folder),'options':options,'kernel_python':str(py),'app':str(self.app),'stage_estimates':timings.get(timing_key,{})}
        (folder/'request.json').write_text(json.dumps(request,indent=2),encoding='utf-8')
        self.owner=owner;owner.setdefault('original_mesh_result',original)
        if not owner.get('original_mesh_result'):owner['original_mesh_result']=original
        self.event.clear();state=self.state={'running':True,'message':'Queued for local Post Processing.','started_at':0,'finished_at':0,'original_url':backup.relative_to(self.app).as_posix(),'folder':str(folder),'report':None,'processed_url':None}
        def task():
            stopped=threading.Event()
            def progress():
                path=folder/'progress.json'
                updated=0
                while not stopped.wait(.4):
                    try:
                        modified=path.stat().st_mtime
                        if modified==updated:continue
                        p=json.loads(path.read_text())
                        state.update(message=p['message'],stage_percent=p['percent'],overall_percent=p['percent'],
                                     stages=p.get('stages'),total_eta=p.get('eta'),eta_updated_at=modified)
                        updated=modified
                    except (OSError,ValueError):pass
            monitor=threading.Thread(target=progress,daemon=True);monitor.start()
            try:
                env=os.environ.copy();env.update(OMP_NUM_THREADS=str(int(options['threads'])),MKL_NUM_THREADS=str(int(options['threads'])))
                result=run([blender,'--background','--factory-startup','--disable-autoexec','--threads',str(int(options['threads'])),'--python',self.app/'blender_postprocess.py','--',folder/'request.json'],self.event,timeout=3600,env=env)
                (folder/'worker.log').write_text(result.stdout+'\n'+result.stderr,encoding='utf-8')
                report=json.loads((folder/'report.json').read_text(encoding='utf-8')) if (folder/'report.json').exists() else None
                if result.returncode or not report or report.get('status')=='failed':raise RuntimeError((report or {}).get('error') or (result.stderr+'\n'+result.stdout)[-1800:])
                timings[timing_key]=report.get('stage_seconds',{});timing_path.write_text(json.dumps(timings,indent=2),encoding='utf-8')
                state.update(report=report,processed_url=Path(report['preview']).relative_to(self.app).as_posix(),result=report['preview'],exports=report.get('exports',[]),stage_percent=100,message='Processed copy ready.'+(' Review '+str(len(report['warnings']))+' warning(s).' if report['warnings'] else ' Review in your slicer before printing.'))
            except Cancelled:state['message']='Post Processing canceled. Your original is unchanged.'
            except Exception as error:state.update(message='Post Processing failed: '+str(error),error=str(error))
            finally:stopped.set();monitor.join(timeout=1)
        state['task_id']=self.queue.submit('postprocessing','3D Post Processing',task,state,self.event)
        return 'Added Post Processing to Tasks.'
    def cancel(self):self.event.set();self.queue.cancel_queued('postprocessing');return 'Cancel requested.'
    def apply(self):
        if self.state.get('running') or not self.state.get('result'):raise ValueError('Finish processing before using the result.')
        path=Path(self.state['result']);self.owner.update(result=str(path),preview_model=str(path),message='Processed model ready. Original preserved.')
        if 'url' in self.owner:self.owner.update(url=path.relative_to(self.app).as_posix(),name=path.name)
        return 'Processed model is now in the workspace.'

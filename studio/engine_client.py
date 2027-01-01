"""Narrow, per-process MCP facade. No paths, network, admin calls, clones or arbitrary graphs."""
from engine_registry import mode_for,redact
from creative_engine import dispatch
from pathlib import Path

class Client:
    def __init__(self,api):
        self.api=api
        self.job_id=None
        self.issued=set()

    def invoke(self,name,args):
        response=dispatch(self.api,name,args)
        if not response.get('ok'):raise ValueError(redact(response.get('error','Engine task failed.')))
        return response['data']

    def status(self,cancel=False):
        if not self.job_id:return {'running':False,'message':'No engine job in this session.'}
        job=self.invoke('cancel' if cancel else 'job',{'id':self.job_id})
        view={k:job[k] for k in ('id','model','stage','status','metrics','elapsed_seconds','stage_percent','route','error','bytes') if k in job}
        if job.get('file') and job.get('status')=='completed':
            view['result']='generated/'+job['file']
        if job.get('text'):view['text']=job['text'][:20000]
        view.update(engine_api=1,running=job['status'] in ('queued','loading','running','canceling'))
        return view

    def catalog(self):
        rows=[]
        for item in self.invoke('models',{}):
            if item.get('state')!='installed' or item.get('route')!='native' or item.get('integrity') in ('unverified','changed'):continue
            actions=[k for k in item.get('actions',{}) if k in ('prompt','edit','tts','media','mesh')]
            if item.get('can_submit') and 'prompt' not in actions:actions.append('prompt')
            if not actions:continue
            rows.append(dict(id=item['id'],name=item['name'],route='native',actions=actions,
                        inputs={k:item.get('actions',{}).get(k,[]) for k in actions},
                        presets={k:v for k,v in item.get('presets',{}).items() if k in actions}))
        for item in self.invoke('shape_models',{}):
            names=['image_to_shape']
            if item['noncommercial']:names.append('text_to_shape')
            rows.append(dict(item,actions=names if item.get('hardware_ready',True) else []))
        return {'mode':mode_for(self.api._catalog().app),'models':rows}

    def submit(self,args):
        if type(args)!=dict or args.get('approved') is not True:raise PermissionError('Approve the exact local job first.')
        if self.status()['running']:raise ValueError('This engine session is busy.')
        if mode_for(self.api._catalog().app)=='external':raise ValueError('External mode is selected. Use a supported external workflow.')
        action=args.get('action')
        model=args.get('model')
        if type(model)!=str or type(action)!=str:raise ValueError('Specify a model and an operation.')
        if set(args)-{'model','action','approved','prompt','input_job','views','preset','noncommercial_confirmed','seed','geometry_only'}:
            raise ValueError('Unsupported engine option.')
        request={k:v for k,v in args.items() if k not in ('action','model','input_job')}
        if 'prompt' in args and (type(args['prompt'])!=str or len(args['prompt'])>20000):raise ValueError('Invalid prompt.')
        previous=args.get('input_job')
        if 'input_job' in args and (type(previous)!=str or previous not in self.issued):raise ValueError('Select a result from this MCP session.')
        views=args.get('views',[])
        if type(views)!=list or len(views)>3 or any(type(v)!=str or v not in self.issued for v in views):
            raise ValueError('Choose up to three additional views from this MCP session.')
        if (model,action) in {('birefnet','remove_background'),('whisper-tiny-en','transcribe')}:
            if not previous or set(request)!={'approved'}:raise ValueError('Choose a single completed result.')
            op=action
            request['id']=previous
        else:
            row=next((r for r in self.catalog()['models'] if r['id']==model),None)
            if not row or action not in row['actions']:raise ValueError('Choose an installed native model and compatible task.')
            if action in ('image_to_shape','text_to_shape'):
                op=action
                request['model']=model
                if previous:request['id']=previous
            else:
                op='run_model'
                required=row['inputs'][action]
                if len(required)!=int(bool(previous)):raise ValueError('Choose the required session input for this task.')
                if previous:request[required[0]+'_job']=previous
                request.update(id=model,action=action)
        result=self.invoke(op,request)
        self.job_id=result['job_id']
        self.issued.add(self.job_id)
        return dict(job_id=self.job_id,route='native',engine_api=1)

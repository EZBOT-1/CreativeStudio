"""Expose already reviewed fixed-geometry services in the Engine session.
No new inference or automatic routing. Same explicit Native and device gates.
"""
from pathlib import Path
import importlib,threading
from engine_policy import declare
from job_control import Cancelled
MODELS={'trellis-native-512':('trellis_native_service',{'mesh_resolution':512,'mesh_sampling_steps':12}), 'vecshape-native':('vecshape_native_service',{}), 'pixal-wangp-1536':('pixal_wangp_service',{'mesh_resolution':1536,'mesh_sampling_steps':12})}
def service(ident):return importlib.import_module(MODELS[ident][0])
def hardware_snapshot():
 from auto_device import local_hardware
 return local_hardware()
def rows(app,hardware=None):
 h=hardware_snapshot() if hardware is None else hardware;out=[]
 for ident in MODELS:
  svc=service(ident);status=svc.status(app,hardware=h)
  out.append({'id':ident,'name':svc.NAME,'route':'native','runtime':status.get('provider','Fixed local geometry'),'state':'installed' if status.get('files_ready') else 'incomplete','fixed_geometry':True,'explicit_native':True,'hardware_ready':status.get('hardware_ready'),'ready':status.get('ready') is True,'hardware_message':status['message'],'mesh_verified':False,'output':'glb','noncommercial':False})
 return out

def submit(engine,p):
 if set(p)!={'id','model','approved'} or p.get('approved') is not True or p.get('model') not in MODELS or not isinstance(p.get('id'),str) or not p['id']:raise PermissionError('Approve one completed reference for the exact fixed geometry profile.')
 ident=p['model'];app=engine.catalog.app;svc=service(ident);svc.require_mode(app);status=svc.status(app,hardware=hardware_snapshot())
 if not status.get('ready'):raise ValueError(status['message'])
 from engine_models import _grant
 source=_grant(engine,p['id'],'image');settings=dict(MODELS[ident][1]);state={};event=threading.Event();declare(state,'native',ident)
 def work():
  if event.is_set():raise Cancelled()
  # Recheck the session grant and exact file before invoking the existing reviewed service.
  if _grant(engine,p['id'],'image')!=source:raise ValueError('The selected image changed after submission.')
  svc.generate(app,source,settings,state,event)
 key=engine.queue.submit('engine-image:'+ident,svc.NAME,work,state,event);engine.grants[key]=ident;return {'job_id':key}

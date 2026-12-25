"""Phone-side display estimates, never persisted and never extrapolated across stages.
Native engine ETA is preferred only when its scope and measured progress are known.
"""
from collections import OrderedDict
from threading import RLock
import time,math

def number(value,lo=0,hi=100):
    return float(value) if type(value) in (int,float) and math.isfinite(value) and lo<=value<=hi else None

def elapsed(started,finished=0,*,now=None):
    now=time.time() if now is None else now
    start=number(started,1,now+2);end=number(finished,1,now+2) or now
    return round(end-start) if start is not None and end>=start else None

def safe_stage(value):
    stage=value.casefold() if isinstance(value,str) else ''
    for labels,name in ((('waiting','wait for'),'Waiting for engine'),(('pause',),'Paused'),(('queue',),'Queued'),(('saving','finishing','decoding','export'),'Finishing'),(('download','transfer'),'Downloading'),(('loading','load model'),'Loading model'),(('sampling','generating','rendering'),'Generating'),(('training','epoch'),'Training'),(('validat','verif'),'Validating'),(('prepar','setting up','initializ'),'Preparing')):
        if any(token in stage for token in labels):return name
    return ''

class EtaSamples:
    def __init__(self):self.rows=OrderedDict();self.lock=RLock()
    def clear(self,key):
        with self.lock:self.rows.pop(key,None)
    def sample(self,key,scope,value,native=None,*,now=None,allow_infer=False,blocked=False):
        """Result seconds, state; stall and backwards/reset never emit stale numbers."""
        now=time.monotonic() if now is None else now
        value=number(value)
        with self.lock:
            if blocked or value is None or value<=0 or value>=100 or not key:
                self.rows.pop(key,None);return None,'unknown' if value is None or blocked else 'calculating'
            row=self.rows.get(key)
            if row is None or row[0]!=scope or value<row[1]:
                self.rows[key]=(scope,value,now,now,[(now,value)])
                while len(self.rows)>128:self.rows.popitem(last=False)
                # A backwards counter or changed stage invalidates every earlier sample.
                if row is not None:return None,'calculating'
                return (round(native),'estimated') if number(native,1,86400) is not None else (None,'calculating')
            _,old,_,changed,samples=row
            if value>old:
                changed=now;samples=[(t,v) for t,v in samples if now-t<=90]+[(now,value)];samples=samples[-8:]
            self.rows[key]=(scope,value,now,changed,samples);self.rows.move_to_end(key)
            if now-changed>25:return None,'stalled'
            if number(native,1,86400) is not None:return round(native),'estimated'
            if allow_infer and len(samples)>=3:
                dt=samples[-1][0]-samples[0][0];dv=samples[-1][1]-samples[0][1]
                if dt>=2 and dv>=2:
                    estimate=(100-value)*dt/dv
                    if number(estimate,1,86400) is not None:return round(estimate),'estimated'
            return None,'calculating'

def safe_token_usage(usage,direct=None):
    out={};usage=usage if isinstance(usage,dict) else {}
    for key in ('prompt_tokens','generated_tokens','total_tokens'):
        value=usage.get(key)
        if type(value) is int and 0<=value<=10**12:out[key]=value
    rate=number(usage.get('tokens_per_second'),0,1e9)
    if rate is None:rate=number(direct,0,1e9)
    if rate is not None:out['tokens_per_second']=rate
    return out

def task_eta(tracker,row,section,progress,started):
    status=row.get('status');stage=safe_stage(row.get('stage'));timing=elapsed(started,row.get('finished_at'))
    out={'stage':stage,'stage_percent':None,'progress_scope':'overall','elapsed_seconds':timing,'remaining_seconds':None,'eta_scope':None,'eta_state':'unknown'}
    usage=safe_token_usage(row.get('usage'),row.get('tokens_per_second'))
    if usage:out['usage']=usage
    ident=row.get('id');key=('task',str(ident)[:240],started) if isinstance(ident,str) and ident else None
    if status!='running' or row.get('paused') or stage in ('Waiting for engine','Paused','Queued'):
        if key:tracker.clear(key)
        if status=='queued':out['stage']='Queued'
        return out
    native=row.get('eta');native_scope=row.get('eta_scope')
    blocked=bool(row.get('eta_overdue'))
    if blocked: native=None
    done=number(row.get('downloaded_bytes'),0,1e15);total=number(row.get('total_download_bytes'),1,1e15)
    stage_progress=number(row.get('stage_percent'))
    value=None;scope=None;infer=False
    if done is not None and total is not None and done<=total and (native_scope=='file transfer' or stage=='Downloading' or row.get('model_download')):
        value=100*done/total;scope='transfer';infer=True
        out.update(downloaded_bytes=int(done),total_download_bytes=int(total))
        speed=number(row.get('transfer_bytes_per_second'),0,1e12)
        if speed is not None:out['transfer_bytes_per_second']=int(speed)
    elif stage_progress is not None and stage in ('Generating','Training') and section not in ('external','mcp'):
        value=stage_progress;scope='stage';infer=True
    elif native_scope=='current stage' and stage_progress is not None and stage and section not in ('external','mcp'):
        value=stage_progress;scope='stage'
    elif progress is not None and native_scope is None and number(native,1,86400) is not None and section not in ('external','mcp'):
        # Native total ETA may be history-based; report as estimate only, no overall extrapolation.
        value=progress;scope='task'
    if scope in ('transfer','stage'):
        out['stage_percent']=round(value);out['progress_scope']=scope
    if scope:
        matching=(scope=='transfer' and native_scope=='file transfer' or scope=='stage' and native_scope=='current stage' or scope=='task' and native_scope is None)
        remaining,state=tracker.sample(key,(scope,stage,total if scope=='transfer' else None),value,native if matching else None,allow_infer=infer,blocked=blocked)
        out.update(remaining_seconds=remaining,eta_scope=scope,eta_state=state)
    elif key:tracker.clear(key)
    return out

def image_eta(tracker,creative,progress):
    key=('phone-image',)
    if not progress:tracker.clear(key);return None
    started=creative.get('started_at',0);out=dict(progress,elapsed_seconds=elapsed(started),remaining_seconds=None,eta_scope=None,eta_state='unknown')
    value=number(progress.get('percent'))
    if progress.get('stopping') or progress.get('stage')!='Generating image' or creative.get('engine_waiting') or creative.get('queued'):
        tracker.clear(key);return out
    native=creative.get('stage_eta')
    remaining,state=tracker.sample(key,('image-stage',started,creative.get('generation_stage')),value,native,allow_infer=True,blocked=bool(creative.get('eta_overdue')))
    out.update(remaining_seconds=remaining,eta_scope='stage',eta_state=state);return out

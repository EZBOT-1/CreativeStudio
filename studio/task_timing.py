"""Persist durations only, never prompts. Estimates are not benchmark ratings."""
from pathlib import Path
import json,threading,sys,time
lock=threading.Lock();path=(Path(sys.executable).resolve().parent if getattr(sys,'frozen',False) else Path(__file__).resolve().parent)/'task-timings.json'
def history():
    try:return json.loads(path.read_text())
    except (OSError,ValueError):return {}
def estimate(key):
    values=history().get(key,[])
    return sorted(values)[len(values)//2] if values else None

def countdown(seconds, updated, now):
    if seconds is None:return None
    age=max(0,now-updated) if updated is not None else 0
    return seconds-age if age<min(seconds,90) else None

def update_transfer(state, done, total, *, now=None):
    """Track bytes added during this transfer, including resumed downloads."""
    now=time.time() if now is None else now
    previous=state.get('_transfer_sample')
    if previous is None or previous[1]!=total or done<previous[0]:
        state.update(_transfer_sample=(done,total,now,None),eta=None,transfer_bytes_per_second=None)
    elif done>previous[0] and now-previous[2]>=.5:
        rate=(done-previous[0])/(now-previous[2])
        if previous[3] is not None:rate=.35*rate+.65*previous[3]
        state.update(_transfer_sample=(done,total,now,rate),eta_updated_at=now,
                     eta=(total-done)/rate if done<total else None,transfer_bytes_per_second=rate)
    state.update(downloaded_bytes=done,total_download_bytes=total)
    if done>=total:state['eta']=None

def snapshot(state, now=None):
    result=dict(state)
    result.pop('_transfer_sample',None)
    result.pop('timing_pause_started',None)
    result.pop('timing_paused_seconds',None)
    if not result.get('running',result.get('status')=='running'):
        result.update(total_eta=None,stage_eta=None,eta=None)
        return result
    if result.get('queued') or result.get('paused') or result.get('engine_waiting'):
        result.update(total_eta=None,stage_eta=None,eta=None)
        if result.get('engine_waiting'):
            result['generation_detail']=result.get('engine_wait_detail') or 'Waiting for the local engine to respond'
        return result
    now=time.time() if now is None else now
    updated=result.get('eta_updated_at')
    for key in ('total_eta','stage_eta','eta'):
        result[key]=countdown(result.get(key),updated,now)
    result['eta_overdue']=any(state.get(key) and result[key] is None for key in ('total_eta','stage_eta','eta'))
    expected=result.get('estimated_total_s')
    started=result.pop('timing_started_at',None) or result.get('started_at')
    if result.get('total_eta') is None and result.get('stage_eta') is None and expected is not None and started:
        remaining=expected-(now-started-state.get('timing_paused_seconds',0))
        result['total_eta']=remaining if remaining>0 else None
        result['eta_overdue']=remaining<=0
    return result
def record(key,seconds):
    with lock:
        data=history();data.setdefault(key,[]).append(round(seconds,2));data[key]=data[key][-12:]
        temporary=path.with_suffix('.tmp');temporary.write_text(json.dumps(data),encoding='utf-8');temporary.replace(path)

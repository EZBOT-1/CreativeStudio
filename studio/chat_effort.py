"""Capability-aware local Ollama reasoning controls. No inference in discovery."""
import concurrent.futures, threading, time
import requests
from chat_workspace import OLLAMA
LEVELS=((1,'Low',('low',)),(2,'Medium',('medium',)),(3,'High',('high',)),
        (4,'Extra high',('xhigh','extra_high')),(5,'Ultra',('ultra',)))
BUDGETS=(0,1536,3072,6144,8192,10240)
RESPONSE_GUIDANCE=('', 'Keep the response brief unless necessary to answer accurately.', 'Provide a direct, moderately detailed answer.', 'Explain the important details and useful examples.', 'Provide an extended, well-structured explanation.', 'Give a comprehensive answer where relevant; avoid irrelevant filler.')
_CACHE={}; _LOCK=threading.Lock()
def native_levels(meta, tag=''):
    thinking=meta.get('thinking') or {}
    values=thinking.get('values') if isinstance(thinking,dict) else None
    if not isinstance(values,list):return []
    muse='muse-glimmer-1.5' in str(tag).lower()
    levels=[{'value':i,'label':label,'wire':wire} for i,label,aliases in LEVELS
            if not (muse and i==5) and (wire:=next((v for v in aliases if v in values),None))]
    return levels if len(levels)>1 else []
def local_controls(meta,tag=''):
    levels=native_levels(meta,tag)
    return {'reasoning_supported':bool(levels),'thinking_levels':levels,
            'response_effort_supported':True,'response_budgets':list(BUDGETS[1:])}
def choose_thinking(meta,effort,tag=''):
    levels=native_levels(meta,tag)
    if not levels:return False
    # Nearest advertised lower level; a missing low option maps to actual minimum.
    return max((row for row in levels if row['value']<=effort),
               key=lambda row:row['value'],default=levels[0])['wire']
def verified_controls(installed,version=None):
    # A single metadata-only POST to /show per exact installed digest on cache miss.
    # Bounded TTL, bounded parallelism, no model loading, no untrusted UI input.
    def one(item):
        tag,digest=item; key=(tag,digest,version); now=time.monotonic()
        with _LOCK:
            cached=_CACHE.get(key)
            if cached and now-cached[0]<300:return tag,cached[1]
        try:
            with requests.Session() as client:
                client.trust_env=False
                reply=client.post(OLLAMA+'show',json={'model':tag},timeout=(1,2))
                reply.raise_for_status(); meta=reply.json()
                if not isinstance(meta,dict):meta={}
        except (requests.RequestException,ValueError):meta={}
        controls=local_controls(meta,tag)
        with _LOCK:
            if len(_CACHE)>=256:_CACHE.clear()
            _CACHE[key]=(now,controls)
        return tag,controls
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        return dict(pool.map(one, list(installed.items())[:120]))

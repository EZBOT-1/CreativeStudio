"""Cheap, coalesced display-only loopback probes; never controls a scheduler."""
from concurrent.futures import ThreadPoolExecutor
import threading
import time

import requests


_ENDPOINTS=(('ComfyUI',8188,'system_stats'),('PixelArtistry',8190,'system_stats'),('Ollama',11435,'api/ps'))


def _probe(endpoint):
    name,port,path=endpoint
    try:
        with requests.Session() as client:
            client.trust_env=False
            response=client.get(f'http://127.0.0.1:{port}/{path}',timeout=.5,allow_redirects=False)
            if response.status_code!=200:
                return None
            if name!='Ollama':
                return name,None
            data=response.json()
            models=data.get('models') if isinstance(data,dict) else None
            if not isinstance(models,list):
                return None
            return name,[row['name'] for row in models if isinstance(row,dict) and isinstance(row.get('name'),str) and row['name']]
    except (requests.RequestException,ValueError):
        return None


def _copy(status):
    return {name:list(value) if isinstance(value,list) else value for name,value in status.items()}


class BackendStatus:
    def __init__(self,probe=_probe,clock=time.monotonic,fresh_seconds=1.0):
        self._probe=probe;self._clock=clock;self._ttl=fresh_seconds
        self._condition=threading.Condition()
        self._updated=float('-inf');self._refreshing=False;self._status={}

    def snapshot(self):
        with self._condition:
            if self._clock()-self._updated<self._ttl:
                return _copy(self._status)
            if self._refreshing:
                if not self._condition.wait_for(lambda:not self._refreshing,timeout=1.25):
                    return {}
                return _copy(self._status)
            self._refreshing=True
        result={}
        try:
            # Three independent engines. One unresponsive engine should not
            # delay ready signals for the others by three serial timeouts.
            with ThreadPoolExecutor(max_workers=len(_ENDPOINTS),thread_name_prefix='studio-status') as pool:
                for reply in pool.map(self._probe,_ENDPOINTS):
                    if reply is not None:
                        name,data=reply
                        result[name]=data
        finally:
            with self._condition:
                self._status=result
                self._updated=self._clock()
                self._refreshing=False
                self._condition.notify_all()
        return _copy(result)


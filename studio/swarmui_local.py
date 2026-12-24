"""Explicit read-only localhost SwarmUI protocol probe; no generation or forwarding.

Primary sources: https://github.com/mcmonkeyprojects/SwarmUI/blob/master/docs/API.md
and docs/APIRoutes/{BasicAPIFeatures,ModelsAPI}.md.
"""
from http.client import HTTPConnection, HTTPException
import json
import re


DEFAULT_PORT=7801
_ROUTE_LIMITS={'GetNewSession':64*1024,'GetCurrentStatus':128*1024,'ListModels':2*1024**2}
_COUNTERS=('waiting_gens','loading_models','waiting_backends','live_gens')
_STATES={'idle','unknown','disabled','loading','running','some_loading','errored','all_disabled','empty'}


def _port(value):
    if type(value) is not int or not 1024<=value<=65535:
        raise ValueError('Enter a local SwarmUI port between 1024 and 65535.')
    return value


def _post(port,route,body):
    if route not in _ROUTE_LIMITS:
        raise ValueError('This SwarmUI operation is not permitted.')
    # Literal IP, no system proxies/DNS, no redirects, no custom headers,
    # no caller-provided URL/path, and a bounded response body.
    conn=HTTPConnection('127.0.0.1',_port(port),timeout=3)
    cap=_ROUTE_LIMITS[route]
    try:
        conn.request('POST','/API/'+route,body=json.dumps(body).encode('utf-8'),
                     headers={'Content-Type':'application/json','Accept':'application/json','Accept-Encoding':'identity'})
        response=conn.getresponse()
        if response.status in (401,403):
            raise ValueError('This SwarmUI session requires authorization. Authenticated endpoints are not supported by this inspector.')
        if response.status!=200:
            raise ValueError(f'Local SwarmUI returned HTTP {response.status}. No redirects are followed.')
        if not response.getheader('Content-Type','').split(';',1)[0].strip().lower()=='application/json':
            raise ValueError('The selected port did not return SwarmUI JSON.')
        if response.getheader('Content-Encoding','identity').lower()!='identity':
            raise ValueError('The local response is encoded in an unsupported way.')
        data=response.read(cap+1)
        if len(data)>cap:
            raise ValueError('The local SwarmUI response exceeds the inspector limit.')
        try:
            payload=json.loads(data.decode('utf-8'))
        except (UnicodeError,ValueError,RecursionError) as exc:
            raise ValueError('The selected port did not return valid SwarmUI JSON.') from exc
    except (OSError,HTTPException) as exc:
        raise ValueError('No usable SwarmUI response from this localhost port.') from exc
    finally:
        conn.close()
    if not isinstance(payload,dict):
        raise ValueError('The local endpoint does not match the SwarmUI API shape.')
    if payload.get('error') or payload.get('error_id'):
        raise ValueError('SwarmUI rejected this read-only request. Check permissions and version in its UI.')
    return payload


def _text(value,n=140):
    return ''.join(char for char in value if char.isprintable())[:n] if isinstance(value,str) else ''


def _name(name):
    if not isinstance(name,str) or not 1<=len(name)<=240 or any(ord(c)<32 or c in '\\:?#' for c in name):
        return False
    return all(part not in {'','.','..'} for part in name.split('/'))


def inspect(port=DEFAULT_PORT):
    """Fresh SwarmUI API session scoped to these status/inventory calls only."""
    port=_port(port)
    session=_post(port,'GetNewSession',{})
    token=session.get('session_id')
    version=session.get('version')
    if not isinstance(token,str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,256}',token) or not isinstance(version,str) or not re.fullmatch(r'\d+\.\d+(?:\.\d+){0,3}(?:[ A-Za-z0-9._+-]{0,30})',version):
        raise ValueError('The response did not contain the documented SwarmUI session and version.')
    status=_post(port,'GetCurrentStatus',{'session_id':token})
    counters=status.get('status')
    backend=status.get('backend_status')
    code=backend.get('status') if isinstance(backend,dict) else None
    if not isinstance(counters,dict) or any(type(counters.get(key)) is not int or not 0<=counters[key]<=2**31-1 for key in _COUNTERS) or not isinstance(code,str) or code not in _STATES:
        raise ValueError('The local backend returned an unsupported status shape.')
    inventory=_post(port,'ListModels',{'session_id':token,'path':'','depth':4,'subtype':'Stable-Diffusion',
                                        'allowRemote':False,'dataImages':False})
    files=inventory.get('files')
    if not isinstance(files,list):
        raise ValueError('The local SwarmUI inventory has an unsupported shape.')
    models=[];seen=set();truncated=False
    for model in files:
        if not isinstance(model,dict) or model.get('local') is not True:
            continue
        name=model.get('name')
        if not _name(name) or name in seen:
            continue
        if len(models)>=150:
            truncated=True
            break
        seen.add(name)
        models.append({'name':name,'architecture':_text(model.get('architecture')),
                       'license':_text(model.get('license')),'loaded':model.get('loaded') is True})
    return {'address':f'http://127.0.0.1:{port}','version':version,'backend_status':backend['status'],
            'counts':{key:counters[key] for key in _COUNTERS},'models':models,'truncated':truncated}


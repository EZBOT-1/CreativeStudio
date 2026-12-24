"""Read-only inspector for an existing InvokeAI server on literal IPv4 loopback."""
from http.client import HTTPConnection, HTTPException
import json
import re

DEFAULT_PORT=9090
VERSION='/api/v1/app/version'
STATUS='/api/v1/queue/default/status'
MODELS='/api/v2/models/?model_type=main'
MISSING='/api/v2/models/missing'
_PATHS={VERSION:16384,STATUS:65536,MODELS:2*1024**2,MISSING:2*1024**2}
_COUNTS=('pending','in_progress','completed','failed','canceled','total')


def _get(port,path,optional=False):
    if path not in _PATHS:
        raise ValueError('This InvokeAI operation is not permitted.')
    if type(port) is not int or not 1024<=port<=65535:
        raise ValueError('Enter a local InvokeAI port from 1024 to 65535.')
    conn=HTTPConnection('127.0.0.1',port,timeout=3)
    limit=_PATHS[path]
    try:
        conn.request('GET',path,headers={'Accept':'application/json','Accept-Encoding':'identity'})
        response=conn.getresponse()
        if response.status in (401,403):
            raise ValueError('This InvokeAI server requires login or permission. This inspector does not use credentials.')
        if response.status==404 and optional:
            return None
        if response.status!=200:
            raise ValueError(f'InvokeAI returned HTTP {response.status}. No redirects are followed.')
        if response.getheader('Content-Type','').split(';',1)[0].strip().lower()!='application/json':
            raise ValueError('This local port did not return the documented InvokeAI JSON format.')
        if response.getheader('Content-Encoding','identity').lower()!='identity':
            raise ValueError('The local response uses an unsupported encoding.')
        data=response.read(limit+1)
        if len(data)>limit:
            raise ValueError('InvokeAI response is too large for the local inspector.')
        try:
            parsed=json.loads(data.decode('utf-8'))
        except (ValueError,UnicodeError,RecursionError) as exc:
            raise ValueError('The local endpoint did not return valid InvokeAI JSON.') from exc
    except (OSError,HTTPException) as exc:
        raise ValueError('No usable InvokeAI response from this localhost port.') from exc
    finally:
        conn.close()
    if not isinstance(parsed,dict):
        raise ValueError('InvokeAI returned an unsupported API shape.')
    return parsed


def _text(value):
    return ''.join(c for c in value if c.isprintable())[:160] if isinstance(value,str) else ''


def _models(payload):
    models=payload.get('models')
    if not isinstance(models,list):
        raise ValueError('InvokeAI returned an unsupported model inventory.')
    return models


def inspect(port=DEFAULT_PORT):
    version=_get(port,VERSION).get('version')
    if not isinstance(version,str) or not re.fullmatch(r'\d+\.\d+(?:\.\d+){0,3}(?:[A-Za-z0-9._+ -]{0,30})',version):
        raise ValueError('The selected local port did not report an InvokeAI version.')
    rows=_models(_get(port,MODELS))
    absent=_get(port,MISSING,optional=True)
    missing=(None if absent is None else {row['key'] for row in _models(absent) if isinstance(row,dict) and isinstance(row.get('key'),str)})
    status=_get(port,STATUS,optional=True)
    counts=None
    if status is not None:
        queue=status.get('queue')
        if not isinstance(queue,dict) or any(type(queue.get(key)) is not int or not 0<=queue[key]<=2**31-1 for key in _COUNTS):
            raise ValueError('InvokeAI returned an unsupported status shape.')
        counts={key:queue[key] for key in _COUNTS}
    result=[];seen=set();truncated=False
    for model in rows:
        if (not isinstance(model,dict) or model.get('type')!='main' or model.get('format')=='external'
                or model.get('base')=='external' or model.get('provider_id')):
            continue
        key=model.get('key')
        if not isinstance(key,str) or not key or key in seen or not _text(model.get('name')):
            continue
        if len(result)>=150:
            truncated=True
            break
        seen.add(key)
        result.append({'name':_text(model['name']),'base':_text(model.get('base')),'format':_text(model.get('format')),
                      'presence':'not checked' if missing is None else 'missing files' if key in missing else 'not flagged missing',
                      'license':_text(model.get('license'))})
    return {'address':f'http://127.0.0.1:{port}','version':version,'counts':counts,'models':result,'truncated':truncated}


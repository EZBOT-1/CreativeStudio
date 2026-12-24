"""Explicit Streamable HTTP inspection and bounded manual calls on loopback."""
import hashlib
import json
import math
import threading
import time
import re
import requests
from urllib3.exceptions import HTTPError as StreamError

LATEST = '2025-11-25'
SUPPORTED = {LATEST, '2025-06-18', '2025-03-26'}
LIMIT = 512 * 1024
MAX_TOOLS = 100


def _rpc(request_id, method, params=None):
    message = {'jsonrpc': '2.0', 'method': method}
    if request_id is not None:
        message['id'] = request_id
    if params is not None:
        message['params'] = params
    return message


def _clean(text, limit):
    return ' '.join(''.join(c if c.isprintable() else ' ' for c in str(text)[:limit]).split())


def _decode(response, request_id, check=lambda:None):
    media = response.headers.get('Content-Type', '').split(';', 1)[0].strip().lower()
    coding = response.headers.get('Content-Encoding', 'identity').strip().lower()
    if coding not in {'','identity'}:
        raise ValueError('Local MCP response must be uncompressed.')
    if media not in {'application/json','text/event-stream'}:
        raise ValueError('Local MCP server did not return JSON or an event stream.')
    chunks=bytearray()
    consumed=0
    fields=[]
    while True:
        check()
        part=response.raw.read1(min(8192,LIMIT-consumed+1),decode_content=False)
        check()
        if not part:
            break
        consumed+=len(part)
        if consumed>LIMIT:
            raise ValueError('Local MCP response is too large.')
        chunks.extend(part)
        if media=='text/event-stream':
            if b'\n' not in chunks:
                continue
            lines=chunks.split(b'\n')
            chunks=lines.pop()
            for line in lines:
                line=line.rstrip(b'\r')
                if line.startswith(b'data:'):
                    fields.append(line[5:].removeprefix(b' '))
                elif not line and fields:
                    item=json.loads(b'\n'.join(fields))
                    fields.clear()
                    if isinstance(item,dict) and item.get('id')==request_id and 'method' not in item:
                        return item
    if media=='application/json':
        item=json.loads(chunks)
        if isinstance(item,dict) and item.get('id')==request_id:
            return item
        raise ValueError('Local MCP response did not match the request.')
    raise ValueError('The local MCP event stream ended without the expected reply.')


def _exchange(port, selected=None, args=None, check=lambda:None, *, advertise=False):
    if type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError('Choose a loopback server port between 1024 and 65535.')
    url = f'http://127.0.0.1:{port}/mcp'
    header = {'Accept': 'application/json, text/event-stream', 'Accept-Encoding': 'identity'}
    with requests.Session() as session:
        session.trust_env = False

        def post(message):
            check()
            return session.post(url,json=message,headers=header,stream=True,timeout=(2,5),allow_redirects=False)

        def response_result(response, ident):
            if response.status_code != 200:
                raise ValueError(f'Local MCP server returned HTTP {response.status_code}.')
            reply = _decode(response, ident, check)
            if reply.get('jsonrpc') != '2.0' or not isinstance(reply.get('result'),dict):
                raise ValueError('The local MCP request failed or returned an unsupported result.')
            return reply['result']

        try:
            with post(_rpc(1,'initialize',{'protocolVersion':LATEST,'capabilities':{},
                            'clientInfo':{'name':'Creative Studio local inspector','version':'1.0'}})) as response:
                init = response_result(response,1)
                sid = response.headers.get('MCP-Session-Id')
                version = init.get('protocolVersion')
                if version not in SUPPORTED:
                    raise ValueError('The local server negotiated an unsupported Streamable HTTP version.')
                header['MCP-Protocol-Version'] = version
                if sid:
                    if not re.fullmatch(r'[!-~]{1,256}',sid):
                        raise ValueError('Local MCP server sent an invalid session identifier.')
                    header['MCP-Session-Id'] = sid

            with post(_rpc(None,'notifications/initialized')) as response:
                if response.status_code != 202:
                    raise ValueError(f'Local server did not acknowledge initialization (HTTP {response.status_code}).')
            capabilities = init.get('capabilities')
            server = init.get('serverInfo')
            server = server if isinstance(server,dict) else {}
            result = {'name':_clean(server.get('name','Local MCP server'),100),'version':version,'tools':[],'truncated':False}
            if not isinstance(capabilities,dict) or 'tools' not in capabilities:
                if selected is not None:
                    raise ValueError('This local server no longer offers tools.')
                return result
            with post(_rpc(2,'tools/list')) as response:
                listing = response_result(response,2)
            rows = listing.get('tools')
            if not isinstance(rows,list):
                raise ValueError('The local MCP server did not return a valid tool list.')
            result['truncated'] = len(rows)>MAX_TOOLS or bool(listing.get('nextCursor'))
            if selected is not None:
                name, proof = selected
                candidates = [row for row in rows[:MAX_TOOLS] if isinstance(row,dict) and row.get('name')==name]
                if len(candidates)!=1 or candidates[0].get('name')!=name:
                    raise ValueError('The selected tool is no longer uniquely listed. Inspect again.')
                public = _invocable(candidates[0])
                if not public or public['proof']!=proof:
                    raise ValueError('The tool permissions or schema changed. Inspect again.')
                _values(public['schema'],args)
                with post(_rpc(3,'tools/call',{'name':name,'arguments':args})) as response:
                    payload = response_result(response,3)
                check()
                # Return only bounded plain JSON strings; the browser never interprets resources,
                # URLs, HTML, images, tool requests, or any other embedded instructions.
                text = json.dumps(payload, ensure_ascii=True, indent=2, allow_nan=False)
                return dict(error=payload.get('isError') is True,text=text[:32768],truncated=len(text)>32768)
            counts={}
            for row in rows[:MAX_TOOLS]:
                if isinstance(row,dict) and isinstance(row.get('name'),str):
                    counts[row['name']]=counts.get(row['name'],0)+1
            for row in rows[:MAX_TOOLS]:
                if isinstance(row,dict) and isinstance(row.get('name'),str):
                    item={'name':_clean(row['name'],150),'description':_clean(row.get('description',''),450)}
                    if advertise and counts[row['name']]==1 and (slot:=_invocable(row)):
                        item['call']=slot
                    result['tools'].append(item)
            return result
        except (requests.RequestException, StreamError, OSError) as error:
            check()
            raise ValueError('Could not contact the running local MCP endpoint. Check its loopback port and Streamable HTTP mode.') from error
        finally:
            if 'MCP-Session-Id' in header:
                try:
                    with session.delete(url,headers=header,stream=True,timeout=(1,1),allow_redirects=False):
                        pass
                except requests.RequestException:
                    pass



def inspect_local(port, *, advertise_calls=False):
    return _exchange(port,advertise=advertise_calls)


# Intentionally implement only a fail-closed JSON Schema subset. Unknown constraints,
# unrestricted objects, references, unions, and file/resource inputs are inspect-only.
_COMMON={'type','title','description','default','enum'}
_KEYS={
    'object':{'properties','required','additionalProperties'},
    'array':{'items','minItems','maxItems'},
    'string':{'minLength','maxLength'},
    'integer':{'minimum','maximum'},
    'number':{'minimum','maximum'},
    'boolean':set(),
    'null':set(),
}
_NAME=re.compile(r'[A-Za-z0-9_.-]{1,120}')
_TOKEN=re.compile(r'[a-f0-9]{32}')
_PROOF=re.compile(r'[a-f0-9]{64}')
_busy=threading.Lock()
_sessions={}


def _schema(s,depth=0,budget=None):
    if budget is None:
        budget=[48]
    budget[0]-=1
    if depth>4 or budget[0]<0 or not isinstance(s,dict):
        raise ValueError('The tool schema is too complex for manual calling.')
    kind=s.get('type')
    if not isinstance(kind,str) or kind not in _KEYS or set(s)-(_COMMON|_KEYS[kind]):
        raise ValueError('The tool uses unsupported schema features.')
    if kind=='object':
        props=s.get('properties',{})
        required=s.get('required',[])
        if (not isinstance(props,dict) or len(props)>16 or not isinstance(required,list)
                or len(required)>16 or not all(isinstance(k,str) and k in props for k in required)
                or s.get('additionalProperties',False) is not False):
            raise ValueError('The tool does not have a bounded, fixed property schema.')
        for key,sub in props.items():
            if not _NAME.fullmatch(key):
                raise ValueError('A tool argument has an unsupported property name.')
            _schema(sub,depth+1,budget)
    elif kind=='array':
        _schema(s.get('items'),depth+1,budget)
    for low,high in (('minItems','maxItems'),('minLength','maxLength'),('minimum','maximum')):
        for key in (low,high):
            if key in s:
                number=s[key]
                if (type(number) not in ({int} if key not in {'minimum','maximum'} else {int,float})
                        or abs(number)>10**15 or not math.isfinite(number)
                        or (key not in {'minimum','maximum'} and number<0)):
                    raise ValueError('A tool argument has unsupported bounds.')
        if low in s and high in s and s[low]>s[high]:
            raise ValueError('A tool argument has inconsistent bounds.')
    enum=s.get('enum')
    if 'enum' in s and (not isinstance(enum,list) or not 1<=len(enum)<=32
                       or any(type(v) not in {str,int,float,bool,type(None)} for v in enum)):
        raise ValueError('The tool uses unsupported choice values.')


def _values(schema,value,where='arguments'):
    kind=schema['type']
    if kind=='object':
        props=schema.get('properties',{})
        if (type(value) is not dict or set(value)-set(props)
                or set(schema.get('required',[]))-set(value)):
            raise ValueError(f'{where} must use the listed properties and include required values.')
        for key,item in value.items():
            _values(props[key],item,f'{where}.{key}')
    elif kind=='array':
        if type(value) is not list or not schema.get('minItems',0)<=len(value)<=min(schema.get('maxItems',32),32):
            raise ValueError(f'{where} has an invalid number of items.')
        for item in value:
            _values(schema['items'],item,where+' item')
    elif kind=='string':
        if (type(value) is not str or not schema.get('minLength',0)<=len(value)<=min(schema.get('maxLength',4000),4000)
                or any(ord(c)<32 and c not in '\n\t' for c in value)):
            raise ValueError(f'{where} is not a valid bounded string.')
    elif kind in {'integer','number'}:
        if (type(value) not in ({int} if kind=='integer' else {int,float}) or abs(value)>10**15
                or not math.isfinite(value) or not schema.get('minimum',-10**15)<=value<=schema.get('maximum',10**15)):
            raise ValueError(f'{where} is not a number in the supported range.')
    elif kind=='boolean' and type(value) is not bool or kind=='null' and value is not None:
        raise ValueError(f'{where} has the wrong type.')
    if 'enum' in schema and not any(type(n) is type(value) and n==value for n in schema['enum']):
        raise ValueError(f'{where} is not one of the listed values.')


def _invocable(row):
    name, anns, schema = row.get('name'),row.get('annotations'),row.get('inputSchema')
    if (not isinstance(name,str) or not _NAME.fullmatch(name) or not isinstance(anns,dict)
            or anns.get('readOnlyHint') is not True or anns.get('openWorldHint') is not False
            or anns.get('destructiveHint') is True):
        return None
    try:
        _schema(schema)
        if schema['type']!='object':
            return None
        record=json.dumps([name,row.get('description',''),schema,anns],
                          sort_keys=True,ensure_ascii=True,allow_nan=False)
        if len(record)>12000:
            return None
        return dict(schema=schema,proof=hashlib.sha256(record.encode()).hexdigest())
    except (ValueError,TypeError,RecursionError):
        return None


def _pairs(items):
    result={}
    for key,value in items:
        if key in result:
            raise ValueError('Duplicate JSON argument property.')
        result[key]=value
    return result


def call_local(port,name,proof,raw_args,approved,call_id):
    if approved is not True:
        raise ValueError('Confirm this one local tool call first.')
    if (not isinstance(name,str) or not _NAME.fullmatch(name) or
            not isinstance(proof,str) or not _PROOF.fullmatch(proof) or
            not isinstance(call_id,str) or not _TOKEN.fullmatch(call_id)):
        raise ValueError('Inspect and select a callable local tool first.')
    if not isinstance(raw_args,str) or len(raw_args)>16000 or len(raw_args.encode('utf8','replace'))>16000:
        raise ValueError('Arguments must be JSON text within 16 KB.')
    try:
        args=json.loads(raw_args,object_pairs_hook=_pairs)
    except (ValueError,RecursionError) as error:
        raise ValueError('Use valid JSON arguments with unique property names.') from error
    if type(args) is not dict:
        raise ValueError('Arguments must be one JSON object.')
    stop=threading.Event()
    with _busy:
        if _sessions:
            raise ValueError('Wait for the current local MCP call to end.')
        _sessions[call_id]=stop
    end=time.monotonic()+15

    def check():
        if stop.is_set():
            raise ValueError('Stopped waiting. The local server may already have run the call.')
        if time.monotonic()>end:
            raise ValueError('Local MCP response time exceeded the limit.')

    try:
        return _exchange(port,(name,proof),args,check)
    finally:
        with _busy:
            _sessions.pop(call_id,None)


def cancel_local(call_id):
    if not isinstance(call_id,str) or not _TOKEN.fullmatch(call_id):
        return False
    with _busy:
        event=_sessions.get(call_id)
        if event is None:
            return False
        event.set()
        return True

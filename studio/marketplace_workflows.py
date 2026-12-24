"""Marketplace workflow discovery and conservative SDXL checkpoint reuse.
All publisher requests are bounded read-only metadata/JSON/header requests. No
publisher scripts, model full downloads, node installs, or generation occur here.
"""
from pathlib import PurePosixPath, Path
from urllib.parse import quote, urljoin, urlsplit
import hashlib
import json
import re
import struct

import requests
from model_discovery import valid_repo
from workflow_editor import CHECKPOINTS, graph_for

MAX_JSON=4_800_000
HEADER_CAP=4*1024**2
BASE_REPO='stabilityai/stable-diffusion-xl-base-1.0'
BASE_FILE='sd_xl_base_1.0.safetensors'
HEX40=re.compile(r'[a-f0-9]{40}\Z')
HEX64=re.compile(r'[a-f0-9]{64}\Z')
SAFE_PART=re.compile(r'[A-Za-z0-9_. -]{1,180}\Z')
FLOATS={'F16','BF16','F32'}
# These two exact SDXL keys are not learned conditioning weights required by
# ComfyUI. Its CLIP embeddings directly add position_embedding.weight and
# SDXL's exporter synthesizes position_ids. SDClipModel initializes logit_scale;
# conditioning never reads it and the full-model loader excludes its absence
# from missing-weight warnings (clip_model.py, supported_models.py, sd1_clip.py, sd.py).
SDXL_OPTIONAL=frozenset({'conditioner.embedders.0.transformer.text_model.embeddings.position_ids',
                         'conditioner.embedders.1.model.logit_scale'})
DTYPES={'F16':2,'BF16':2,'F32':4,'I64':8,'I32':4,'I16':2,'I8':1,'U64':8,'U32':4,'U16':2,'U8':1,'BOOL':1}


def safe_path(name):
    if not isinstance(name,str) or not name or len(name)>500 or '\\' in name:return False
    p=PurePosixPath(name)
    return not p.is_absolute() and len(p.parts)<=8 and all(x not in {'.','..'} and SAFE_PART.fullmatch(x) for x in name.split('/'))


def _url(repo,rev,name):
    return f'https://huggingface.co/{repo}/resolve/{rev}/'+quote(name,safe='/')


def _stream(client,url,limit,byte_range=None):
    for _ in range(7):
        parsed=urlsplit(url);host=parsed.hostname or ''
        if parsed.scheme!='https' or parsed.netloc!=host or not (host in {'huggingface.co','hf.co'} or host.endswith(('.huggingface.co','.hf.co'))):
            raise ValueError('Publisher redirected outside the trusted Hugging Face file service.')
        headers={'Accept-Encoding':'identity'}
        if byte_range:headers['Range']=f'bytes={byte_range[0]}-{byte_range[1]}'
        with client.get(url,headers=headers,stream=True,allow_redirects=False,timeout=(7,12)) as response:
            if response.status_code in {301,302,303,307,308}:
                url=urljoin(url,response.headers.get('Location',''));continue
            if byte_range:
                start,end,total=byte_range
                if response.status_code!=206 or response.headers.get('Content-Range','')!=f'bytes {start}-{end}/{total}':
                    raise ValueError('The publisher did not honor the bounded model header request.')
            elif response.status_code!=200:
                raise ValueError('Publisher metadata or workflow could not be read.')
            chunks=[];n=0
            for chunk in response.iter_content(65536):
                n+=len(chunk)
                if n>limit:raise ValueError('Publisher response exceeds the safe inspection limit.')
                chunks.append(chunk)
            result=b''.join(chunks)
            if byte_range and len(result)!=limit:raise ValueError('Model header response was incomplete.')
            return result
    raise ValueError('Too many publisher redirects.')


def _metadata(client,repo):
    data=json.loads(_stream(client,'https://huggingface.co/api/models/'+valid_repo(repo)+'?blobs=true',MAX_JSON))
    if not isinstance(data,dict) or data.get('private') or data.get('gated') or not HEX40.fullmatch(str(data.get('sha',''))):
        raise ValueError('Only public publisher models with a pinned revision can be inspected.')
    return data


def _manifest(data):
    out={}
    for item in data.get('siblings',[]):
        if not isinstance(item,dict):continue
        name=item.get('rfilename');lfs=item.get('lfs') or {};size=item.get('size') or lfs.get('size')
        if safe_path(name) and type(size) is int and size>0:
            out[name]={'name':name,'size':size,'sha256':lfs.get('sha256','')}
    return out


def _unique(pairs):
    out={}
    for key,value in pairs:
        if key in out:raise ValueError('Duplicate model header key.')
        out[key]=value
    return out


def tensor_schema(client,repo,rev,file):
    size=file['size'];url=_url(repo,rev,file['name'])
    if size<16 or not HEX64.fullmatch(str(file.get('sha256',''))):raise ValueError('Pinned Safetensors checksum unavailable.')
    n=struct.unpack('<Q',_stream(client,url,8,(0,7,size)))[0]
    if not 2<=n<=HEADER_CAP or n+8>=size:raise ValueError('Safetensors header size is invalid.')
    raw=_stream(client,url,n,(8,7+n,size));data=json.loads(raw,object_pairs_hook=_unique)
    if not isinstance(data,dict):raise ValueError('Invalid Safetensors header.')
    meta=data.pop('__metadata__',{});schema={};intervals=[]
    if not isinstance(meta,dict) or len(data)<100:raise ValueError('Not a complete standalone checkpoint.')
    for name,tensor in data.items():
        if not isinstance(tensor,dict):raise ValueError('Invalid tensor declaration.')
        shape=tensor.get('shape');offset=tensor.get('data_offsets');dtype=tensor.get('dtype');elements=1
        if not isinstance(shape,list) or not 0<=len(shape)<=8 or any(type(x) is not int or not 0<x<=2**31 for x in shape) or dtype not in DTYPES:
            raise ValueError('Unsupported tensor shape or precision.')
        for x in shape:elements*=x
        if not isinstance(offset,list) or len(offset)!=2 or any(type(x) is not int for x in offset) or not 0<=offset[0]<offset[1]<=size-n-8 or offset[1]-offset[0]!=elements*DTYPES[dtype]:
            raise ValueError('Tensor offsets and declared shape disagree.')
        intervals.append(tuple(offset));schema[name]=(tuple(shape),'FLOAT' if dtype in FLOATS else dtype)
    end=0
    for first,last in sorted(intervals):
        if first!=end:raise ValueError('Tensor data contains overlaps or gaps.')
        end=last
    if end!=size-n-8:raise ValueError('Incomplete tensor payload declaration.')
    # Full model, dual text encoder conditioning, and VAE are all required.
    if not all(any(k.startswith(prefix) for k in schema) for prefix in ('model.diffusion_model.','conditioner.embedders.0.','conditioner.embedders.1.','first_stage_model.')):
        raise ValueError('Not a full SDXL text-to-image checkpoint.')
    return schema


def schema_compatible(candidate, baseline):
    # Only these two exact omissions may differ. Optional tensors that are
    # present still have to match, and any extra or altered key is rejected.
    return (baseline.keys()-candidate.keys() <= SDXL_OPTIONAL and
            candidate.keys() <= baseline.keys() and
            all(baseline[key]==value for key,value in candidate.items()))


def _graph(data):
    for g in (data,data.get('workflow') if isinstance(data,dict) else None,data.get('prompt') if isinstance(data,dict) else None):
        if not isinstance(g,dict):continue
        if isinstance(g.get('nodes'),list) and 0<len(g['nodes'])<=350 and all(isinstance(n,dict) and isinstance(n.get('type'),str) and type(n.get('id')) in (int,str) for n in g['nodes']):
            return g,[n['type'] for n in g['nodes']]
        if 0<len(g)<=350 and all(isinstance(n,dict) and isinstance(n.get('class_type'),str) and isinstance(n.get('inputs'),dict) for n in g.values()):
            return g,[n['class_type'] for n in g.values()]
    raise ValueError('This JSON is not a supported ComfyUI workflow.')


def _license(data):
    card=data.get('cardData') or {}
    value=card.get('license') or next((t[8:] for t in data.get('tags',[]) if isinstance(t,str) and t.startswith('license:')),None)
    return value[:100] if isinstance(value,str) and value else 'See publisher terms'


def _base_declared(data):
    card=data.get('cardData') or {};base=card.get('base_model');base=[base] if isinstance(base,str) else base
    return data.get('pipeline_tag')=='text-to-image' and base==[BASE_REPO] and card.get('base_model_relation') in (None,'finetune','merge')


def discover(repo, client=None):
    repo=valid_repo(repo)
    if client is None:
        with requests.Session() as session:
            session.trust_env=False
            return discover(repo,session)
    data=_metadata(client,repo);rev=data['sha'];manifest=_manifest(data);license_name=_license(data)
    result={'repo':repo,'revision':rev,'license':license_name,'workflows':[],'compatible':[],'reason':''}
    # Look only at bounded JSON files in workflow/example locations of the
    # selected publisher repo. Never follow links embedded in the graph.
    files=[f for f in manifest.values() if f['name'].lower().endswith('.json') and f['size']<=MAX_JSON and re.search(r'(^|/)(workflows?|examples?)(/|[-_.])|workflow[^/]*\.json$',f['name'],re.I)]
    for file in files[:8]:
        try:
            raw=_stream(client,_url(repo,rev,file['name']),min(MAX_JSON,file['size']+16));graph,kinds=_graph(json.loads(raw));
        except (ValueError,TypeError,requests.RequestException):continue
        # Bind only exact, unique publisher filenames. The dependency importer
        # still verifies the pinned revision and hash before any transfer.
        weights={}
        for weight in manifest.values():
            if not weight['name'].lower().endswith(('.safetensors','.gguf')) or not HEX64.fullmatch(str(weight['sha256'])):continue
            leaf=weight['name'].rsplit('/',1)[-1]
            weights[leaf]=None if leaf in weights else _url(repo,rev,weight['name'])
        result['workflows'].append({'name':file['name'],'source':_url(repo,rev,file['name']),'graph':graph,'nodes':sorted(set(kinds))[:50],'mode':'review-only','weight_sources':{name:src for name,src in weights.items() if src}})
        # Avoid returning several megabytes of arbitrary graph data in one result.
        if len(json.dumps(result).encode('utf8'))>MAX_JSON:
            result['workflows'].pop();break
    if result['workflows']:
        result['reason']='Publisher workflow found. Review the graph and its dependencies; imported custom nodes are never installed or executed automatically.'
        return result
    if files:
        result['reason']='Publisher workflow JSON was listed but could not be verified. No substitute was made.'
        return result
    if not _base_declared(data):
        result['reason']='No publisher workflow found. Only a declared SDXL base text-to-image checkpoint with matching full tensor schema can currently be adapted automatically.'
        return result
    candidates=[f for f in manifest.values() if '/' not in f['name'] and f['name'].lower().endswith('.safetensors') and f['size']>=1_000_000_000 and HEX64.fullmatch(str(f['sha256']))][:5]
    if not candidates:
        result['reason']='No complete standalone Safetensors checkpoint with a pinned checksum is available.';return result
    try:
        official=_metadata(client,BASE_REPO);template_file=_manifest(official).get(BASE_FILE)
        if not template_file:raise ValueError('Official baseline metadata unavailable.')
        baseline=tensor_schema(client,BASE_REPO,official['sha'],template_file)
    except (ValueError,TypeError,requests.RequestException):
        result['reason']='The official SDXL checkpoint header could not be verified.';return result
    for file in candidates:
        try:
            schema=tensor_schema(client,repo,rev,file)
            if not schema_compatible(schema,baseline):continue
        except (ValueError,TypeError,requests.RequestException):continue
        # Use exactly the existing SDXL graph and change only the one verified
        # checkpoint loader field. Never edit the existing template or weights.
        graph=graph_for(None,{'id':'sdxl','file':None},None)
        old=CHECKPOINTS['sdxl'][1]
        if graph['1']!={'class_type':'CheckpointLoaderSimple','inputs':{'ckpt_name':old}}:raise ValueError('SDXL workflow contract changed.')
        # Unique namespace avoids collisions with other publishers or revisions.
        target='Marketplace/'+repo+'/'+rev[:10]+'/'+file['name']
        graph['1']['inputs']['ckpt_name']=str(Path(target))
        result['compatible'].append({'mode':'compatible','name':file['name'],'graph':graph,'source':_url(repo,rev,file['name']),
           'repo':repo,'revision':rev,'license':license_name,'size':file['size'],'sha256':file['sha256'],'folder':'checkpoints','target':target,
           'baseline':BASE_REPO+'@'+official['sha'],'tensor_count':len(schema),'optional_omissions':sorted(baseline.keys()-schema.keys()),'workflow':'Stable Diffusion XL text-to-image','old_weight':old,'node':'CheckpointLoaderSimple / ckpt_name'})
    result['reason']='All required model tensor names, shapes and dtype classes match the official SDXL checkpoint. Only two known optional CLIP entries may be absent. The existing workflow can be copied with only its checkpoint replaced; output quality is untested.' if result['compatible'] else 'No complete checkpoint exactly matched the baseline tensor schema. No workflow was substituted.'
    return result
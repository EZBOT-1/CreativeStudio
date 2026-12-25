"""Verify exact public Ollama tags and run tests with an isolated model store."""
import hashlib
import io
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

from job_control import Cancelled, stop_process

SMOKE_TEST_VERSION=2

# Registry aliases are candidates. Only a local-weight manifest enables a run.
FAMILIES = (
    ('coding,reasoning,vision','qwen3.8','27b'),
    ('coding,reasoning,vision','qwen3.6','27b 35b'),
    ('coding','qwen3-coder-next','80b'),
    ('coding','qwen3-coder','30b'),
    ('coding','qwen2.5-coder','0.5b 1.5b 3b 7b 14b 32b'),
    ('coding','devstral','24b'),
    ('coding','devstral-small-2','24b'),
    ('coding','codestral','22b'),
    ('coding,reasoning','gpt-oss','20b'),
    ('coding,reasoning','glm-4.7-flash','30b'),
    ('coding','deepseek-coder','1.3b 6.7b'),
    ('coding','deepseek-coder-v2','16b'),
    ('coding','starcoder2','3b 7b 15b'),
    ('coding','codegemma','2b 7b'),
    ('coding','codellama','7b 13b 34b'),
    ('coding','granite-code','3b 8b 20b'),
    ('coding,chat','phi4','14b'),
    ('coding','stable-code','3b'),
    ('coding','replit-code','3b'),
    ('chat,reasoning','qwen3','0.6b 1.7b 4b 8b 14b 30b 32b'),
    ('chat,vision','qwen3.5','0.8b 2b 4b 9b 27b 35b'),
    ('chat','qwen2.5','0.5b 1.5b 3b 7b 14b 32b 72b'),
    ('chat','llama3','8b 70b'),
    ('chat','llama3.1','8b 70b'),
    ('chat','llama3.2','1b 3b'),
    ('chat','llama3.3','70b'),
    ('chat','gemma2','2b 9b 27b'),
    ('chat','gemma3','1b'),
    ('chat,vision','gemma3','4b 12b 27b'),
    ('chat,vision','gemma4','e2b e4b 12b 26b 31b'),
    ('reasoning','deepseek-r1','1.5b 7b 8b 14b 32b 70b'),
    ('chat','deepseek-v2','16b'),
    ('chat','phi3','3.8b 14b'),
    ('chat','phi3.5','3.8b 42b'),
    ('chat','phi4-mini','3.8b'),
    ('chat','mistral','7b'),
    ('chat','mistral-nemo','12b'),
    ('chat','mistral-small','22b 24b'),
    ('chat','ministral','3b 8b'),
    ('chat','mixtral','8x7b'),
    ('chat','glm4','9b'),
    ('chat','yi','6b 9b 34b'),
    ('chat','yi:yi-1.5','6b 9b 34b'),
    ('chat','internlm2.5','1.8b 7b 20b'),
    ('chat','falcon','7b 11b 40b'),
    ('chat','falcon3','1b 3b 7b 10b'),
    ('chat','granite3-dense','2b 3b 8b'),
    ('chat','olmo2','7b 13b 32b'),
    ('chat','smollm2','135m 360m 1.7b'),
    ('chat','smollm3','3b'),
    ('chat','tinyllama','1.1b'),
    ('chat','stablelm2','1.6b 12b'),
    ('chat','stablelm-zephyr','3b'),
    ('chat','openelm','270m 450m 1.1b 3b'),
    ('chat','rwkv','1b 3b 7b 14b'),
    ('chat','command-r','35b'),
    ('chat','command-r-plus','104b'),
    ('chat','solar','10.7b'),
    ('chat','exaone3.5','2.4b 7.8b 32b'),
    ('vision','qwen2.5vl','3b 7b 32b 72b'),
    ('vision','qwen3-vl','2b 4b 8b 30b 32b'),
    ('vision','llama3.2-vision','11b 90b'),
    ('vision','minicpm-v','2.6 4.5'),
    ('vision','phi3.5-vision','4.2b'),
    ('vision','phi4-multimodal','5.6b'),
    ('vision','llava','7b 13b 34b'),
    ('vision','llava-next','7b 13b 34b'),
    ('vision','llava-onevision','0.5b 7b 72b'),
    ('vision','internvl2','1b 2b 4b 8b 26b 40b'),
    ('vision','moondream','1b 2b'),
    ('vision','smolvlm','256m 500m 2.2b'),
    ('vision','florence2','base large'),
    ('vision','deepseek-vl2','tiny small 27b'),
    ('vision','pixtral','12b'),
)
ALIASES = {'qwen3-coder-next:80b':'qwen3-coder-next:latest','glm-4.7-flash:30b':'glm-4.7-flash:latest',
           'devstral:24b':'devstral:latest','codestral:22b':'codestral:latest','phi4:14b':'phi4:latest',
           'tinyllama:1.1b':'tinyllama:latest','phi4-mini:3.8b':'phi4-mini:latest',
           'llama3.3:70b':'llama3.3:latest','solar:10.7b':'solar:latest','moondream:2b':'moondream:latest',
           'smollm3:3b':'smollm3:latest','minicpm-v:2.6':'minicpm-v:8b'}


QWEN4_TAG = 'qwen4:35b-a3b'


def runtime_requirement(row, version):
    minimum = row.get('requires')
    if not minimum:
        return ''
    def parts(value):
        return tuple(map(int, re.findall(r'\d+', value.split('-',1)[0])[:3]))
    if version and parts(version) >= parts(minimum):
        return ''
    return f'Requires Ollama {minimum} or later.'


def runtime_version(base):
    with requests.Session() as session:
        session.trust_env=False
        try:
            response=session.get(base+'version',timeout=2)
            response.raise_for_status()
            return response.json().get('version')
        except (requests.RequestException,ValueError):
            return None


MUSE_KEY='Muse Glimmer 1.5 30B Uncensored'
MUSE_REPO='AtomicChat/Muse-Glimmer-1.5-30B-Uncensored-GGUF'
MUSE_TAG='hf.co/'+MUSE_REPO+':Q4_K_M'
MUSE={'key':MUSE_KEY,'tag':MUSE_TAG,'features':['chat','vision'],'quantization':'Q4_K_M',
      'parameters':'27.9B','bytes':20784502245,'state':'Verified',
      'url':'https://huggingface.co/'+MUSE_REPO,
      'revision':'sha256:b58a21f9f959e25b4fb370b5cebbe78e0a739a2b9a0bc36e64effa4a45ca74e8'}

# These tags are separate published weights, not conversions of the installed model.
MUSE_PROJECTOR='sha256:c59b3318db3e93dda9c60a651b4fcbff81451540946b5ee46ea1dfe1a8d146c7'
MUSE_VARIANTS={
    'IQ2_XXS':(7955190976, 'e276c981177ad76c800ffddeb91430a5aee8c89acc20f1d4f6dbbc203316d9d6', 'Lower memory', '', 3849174048),
    'IQ2_XS':(8713868480, '205230d283b27562125ea803718f3a6ecc609b5d12573546ca17a1153f750717', 'Lower memory', '', 3849174048),
    'IQ2_S':(9130803648, '2c16b7343b44afd42c0c2d32d628ad08f352c83e6dc27dda60decccb6ba3a737', 'Lower memory', '', 3849174048),
    'Q2_K':(10686723520, '0b4dd0dbfdd5fdc981aaeb5e4248f427b94a9496b17a3e266b0e3fa7399ba6e9', 'Lower memory', '', 3849174048),
    'IQ3_XXS':(11142406592, 'ea4ebcef8c4090f1680733495f98aff51dd2eb3728f2d6b9b34c7a1b1d3e81d9', 'Balanced', '', 3849174048),
    'Q3_K_M':(13680542176, 'f0683380ee9dc1b22fcf3d70b9a684ca9561c5fb3e3440a64996e3e09ac20ef3', 'Balanced', '', 3849174048),
    'IQ4_XS':(15218454464, 'be1dfc821e7e89b16e372dff19dd22302385d3dde77ecf9c0e4290695734f9c7', 'Higher quality', '', 3849174048),
    'Q5_K_M':(19811400416, '5a2784cd68d257d42f2507a78ca6da02e13106ccd9dd054e3f64fc8d730878a1', 'Higher quality', '', 3849174048),
    'Q6_K':(22867239904, '090ef24490baf0a13ce916e9e9f0144fe0bd451981b9f0e3cb3a27e76b498ef4', 'Higher quality', '', 3849174048),
    'Q8_0':(29612982752, '804a11de4dda3d941ff43a3e3fb279288d0d5cf27a92a1e0624ec807b3dd20d7', 'Higher quality', '', 3849174048),
    'RCO-7460M-IQ2_XXS_RXS':(7459971264, '2275fae5cdac851d5c3420b20be505d5be8760ab7004cad2e08a12fdd81136d5', 'Experimental optimized quant', '96ae317bb6741636efe642451abe709c223b6d435977b0ba3134e0483ad2f057', 3852786720),
    'RCO-8700M-IQ2_XXS_RM':(8699840960, '851d622f3d1d3571a660aa7f5afbc9f49846fa2ca2319f65d66f9e3f9563ea12', 'Experimental optimized quant', '96ae317bb6741636efe642451abe709c223b6d435977b0ba3134e0483ad2f057', 3852786720),
    'RCO-9800M-IQ2_XXS_RL':(9799984576, '3a54d089720938448777a44ae8a9dd546b64bc7d2b90558e26facf34ca613b86', 'Experimental optimized quant', '96ae317bb6741636efe642451abe709c223b6d435977b0ba3134e0483ad2f057', 3852786720),
    'RCO-10650M-IQ3_S_RCO':(10649952448, '4f6695bf45e374ca2115ba8c8c2989314474f6d72f16bd2af273a53f2ddf69f8', 'Experimental optimized quant', '96ae317bb6741636efe642451abe709c223b6d435977b0ba3134e0483ad2f057', 3852786720),
    'Q4_K_M':(16935316192,'8550cacbb313e343263de526873a3b2300da712b92e7600be4e3b1301c7381a3','Higher quality','',3849174048),
    'IQ3_S':(12524102336,'941fd0ab6ac8eb3ba01f5be1a962608163010f981213f29bc9c7e9c0c834f388','Balanced','',3849174048),
    'IQ2_M':(9845178816,'f1dd056f021fe6d74ecbfc1b24e27e4bc7d48213cb9dc6bbc40565bc11d188c6','Lower memory','',3849174048),
    'GSQ-RCO-7950M-IQ2_XXS_S':(7949829568,'0caea143a0a77ed5ddce4221e2de6d09802fe788ec6647052108eae297cc15e6','Ultra-low, experimental','96ae317bb6741636efe642451abe709c223b6d435977b0ba3134e0483ad2f057',3852786720),
}


def muse_candidates():
    return [{**MUSE, 'tag':f'hf.co/{MUSE_REPO}:{quant}', 'quantization':quant,
             'key': MUSE_KEY if quant=='Q4_K_M' else f'{MUSE_KEY} ({quant})',
             'bytes':weights+projector+12_005 if quant!='Q4_K_M' else MUSE['bytes'],
             'revision': MUSE['revision'] if quant=='Q4_K_M' else None,
             'quantization_group':MUSE_KEY,'quantization_tier':tier,
             'family':'muse-glimmer-1.5','family_name':'Muse Glimmer 1.5',
             'weight_bytes':weights,'projector_bytes':projector,
             'vram_estimate_bytes':int((weights+projector)*1.2+1.5*1024**3),
             'reasoning_supported':False,'license':'apache-2.0'}
            for quant,(weights,_,tier,_,projector) in MUSE_VARIANTS.items()]


BONSAI_KEY = 'bonsai-2.5:27b' 
BONSAI_TAG = 'frob/ternary-bonsai-2.5:27b'
BONSAI_WEIGHTS = 'sha256:84496171ca79d4d33fb45612a2afd8303ec494baf916281023b7dc9cb3b3b9fa'


def candidates():
    return [*muse_candidates(),{'key':BONSAI_KEY, 'tag':BONSAI_TAG, 'features':['chat','coding','reasoning']},
            {'key':QWEN4_TAG, 'tag':QWEN4_TAG, 'features':['chat','coding','reasoning','vision'],
             'requires':'0.40.21'}, *[{'key':f'{family.replace(":yi-1.5","-1.5")}:{size}',
             'tag':ALIASES.get(f'{family}:{size}',f'{family}:{size}'),'features':features.split(',')}
            for features,family,sizes in FAMILIES for size in sizes.split()]]


def estimate_fit(row,hardware):
    gpu=max((device.get('vram_gb') or 0 for device in hardware.get('gpus',[])),default=0)
    if not hardware.get('cuda_driver_detected'):gpu=0
    ram=hardware.get('ram_gb') or 0
    if hardware.get('scanning'):
        return {**row,'fit':'Waiting for the hardware scan','compatible':False}
    working=row['bytes']/(1024**3)*1.2+1.5
    fit='GPU likely' if working<=gpu*.8 else 'Works with CPU offloading (estimated)' if gpu and working<=gpu*.75+ram*.60 else 'Works on CPU (estimated)' if working<=ram*.60 else 'Exceeds estimated memory budget'
    return {**row,'fit':fit,'compatible':fit!='Exceeds estimated memory budget'}


def catalog_snapshot(app,hardware):
    try:
        rows=json.loads((Path(app)/'assets'/'ollama-catalog.json').read_text(encoding='utf-8'))
        known={row['key']:row for row in rows}
    except (OSError,ValueError,KeyError,TypeError):
        known={}
    results=[]
    for candidate in candidates():
        snapshot=known.get(candidate['key'],{})
        row={**candidate,**snapshot} if snapshot.get('tag')==candidate['tag'] else candidate
        if candidate.get('family')=='muse-glimmer-1.5':
            # Immutable publisher-pinned metadata must not be replaced by an older discovery cache.
            row.update({k:candidate[k] for k in ('family','family_name','weight_bytes','projector_bytes','vram_estimate_bytes','reasoning_supported','quantization','quantization_group','quantization_tier','license')})
        if row.get('state')=='Verified':row=estimate_fit(row,hardware)
        results.append({'state':'Registry check pending',**row})
    return results


def verify(row,hardware):
    name,tag=row['tag'].split(':',1)
    if ':' in tag:return {**row,'state':'No verified Ollama library tag'}
    bonsai = row['tag']==BONSAI_TAG
    muse=name=='hf.co/'+MUSE_REPO and tag in MUSE_VARIANTS
    if '/' in name and not (bonsai or muse):
        return {**row,'state':'No verified Ollama library tag'}
    repository = name if bonsai else 'library/'+name
    url=f'https://registry.ollama.ai/v2/{repository}/manifests/{tag}'
    if muse:url='https://huggingface.co/v2/'+MUSE_REPO+'/manifests/'+tag
    try:
        reply=requests.get(url,timeout=(4,7),allow_redirects=False)
        if reply.status_code==404:return {**row,'state':'No verified Ollama library tag'}
        reply.raise_for_status()
        document=reply.json()
        layers=document['layers']
        weights=[layer for layer in layers if layer.get('mediaType')=='application/vnd.ollama.image.model']
        if muse:
            expected_size,expected_hash,_,projector_hash,projector_size=MUSE_VARIANTS[tag]
            projector_digest=('sha256:'+projector_hash) if projector_hash else MUSE_PROJECTOR
            actual_projector=[(l.get('size'),l.get('digest')) for l in layers
                              if l.get('mediaType')=='application/vnd.ollama.image.projector']
            if ([(w.get('size'),w.get('digest')) for w in weights]!=[(expected_size,'sha256:'+expected_hash)]
                or actual_projector!=[(projector_size,projector_digest)]):
                return {**row,'state':'Publisher model or projector changed; refresh verification'}
        if bonsai and [layer.get('digest') for layer in weights] != [BONSAI_WEIGHTS]:
            return {**row,'state':'Publisher weight checksum did not match'}
        if not weights:return {**row,'state':'No downloadable local weights'}
        size=sum(layer['size'] for layer in layers)+document.get('config',{}).get('size',0)
        if not 0<size<1_000_000_000_000:raise ValueError('Unexpected registry model size.')
        revision=reply.headers.get('Docker-Content-Digest') or 'sha256:'+hashlib.sha256(reply.content).hexdigest()
        config=document.get('config',{})
        # Preserve the exact reviewed registry layer identities for opt-in
        # local blob reuse. Missing/invalid layer metadata never authorizes a copy.
        verified_layers=[{'digest':layer.get('digest'),'size':layer.get('size')} for layer in [config,*layers] if isinstance(layer,dict)]
        identity={}
        if 0<config.get('size',0)<=65536 and re.fullmatch(r'sha256:[0-9a-f]{64}',config.get('digest','')):
            try:
                metadata=requests.get(url.split('/manifests/',1)[0]+'/blobs/'+config['digest'],timeout=(3,5))
                if metadata.ok and len(metadata.content)<=65536:
                    info=metadata.json()
                    identity={'parameters':info.get('model_type'),'quantization':info.get('file_type')}
                    if info.get('requires'):
                        identity['requires']=info['requires']
            except (requests.RequestException,ValueError,AttributeError):
                pass
        if muse:
            selected=next(r for r in muse_candidates() if r['tag']==row['tag'])
            return estimate_fit({**selected,'revision':revision,'bytes':size,'verified_layers':verified_layers},hardware)
        return estimate_fit({**row,**identity,'state':'Verified','bytes':size,'revision':revision,
                             'url':f'https://ollama.com/{repository}:{tag}','verified_layers':verified_layers},hardware)
    except (requests.RequestException,ValueError,KeyError,TypeError):
        return {**row,'state':'Registry verification unavailable'}


def discover(hardware):
    with ThreadPoolExecutor(max_workers=8) as pool:
        return list(pool.map(lambda row:verify(row,hardware),candidates()))


def hardware_key(hardware):
    return (hardware.get('cpu'),hardware.get('ram_gb'),
            tuple((gpu.get('name'),gpu.get('vram_gb'),gpu.get('driver_version')) for gpu in hardware.get('gpus',[])))


def backend_stamp(executable):
    try:
        stat=Path(executable).stat()
        return f'{stat.st_size}:{stat.st_mtime_ns}'
    except OSError:
        return None


def safe_download_error(error):
    return re.sub(r'(?i)(https?://[^\s"\'<>?]+)\?[^\s"\'<>]+',r'\1',str(error))


def pull(base, tag, event, report):
    status='connecting to Ollama'
    for attempt in range(2):
        if event.is_set():raise Cancelled()
        try:
            with requests.Session() as session:
                session.trust_env=False
                # Ollama can spend minutes verifying large layers without emitting another event.
                with session.post(base+'pull',json={'model':tag,'stream':True},timeout=(5,300),stream=True) as response:
                    response.raise_for_status()
                    for line in response.iter_lines():
                        if event.is_set():raise Cancelled()
                        if not line:continue
                        entry=json.loads(line)
                        if entry.get('error'):
                            detail=safe_download_error(entry['error'])
                            if any(reason in detail.casefold() for reason in
                                   ('tls handshake timeout','i/o timeout','connection reset','temporary failure','unexpected eof',
                                    'connectex:', 'connection timed out', 'did not properly respond')):
                                raise requests.ConnectionError(detail)
                            raise RuntimeError(detail)
                        status=entry.get('status') or status
                        report({**entry,'status':status})
                        if status=='success':return
                raise requests.ConnectionError('the progress stream ended before success')
        except (requests.ConnectionError,requests.Timeout,requests.exceptions.ChunkedEncodingError) as error:
            if event.is_set():raise Cancelled() from error
            if attempt:raise RuntimeError(f'Download stopped during {status}: {safe_download_error(error)}') from None
            report({'status':f'Reconnecting to resume after {status}'})


def preserve_empty_muse_resume(store,tag,event):
    # A forced shutdown can leave empty Ollama range metadata; Ollama replies EOF.
    # Only publisher-pinned Muse layers can be repaired here, and nothing is deleted.
    import stat,uuid
    prefix='hf.co/'+MUSE_REPO+':'
    if not tag.startswith(prefix) or tag[len(prefix):] not in MUSE_VARIANTS:return []
    size,weight,_,projector,projector_size=MUSE_VARIANTS[tag[len(prefix):]]
    expected={weight:size,(projector or MUSE_PROJECTOR.removeprefix('sha256:')):projector_size}
    root=Path(store).absolute()
    def original(path):
        try:
            st=path.lstat()
            return not stat.S_ISLNK(st.st_mode) and not (getattr(st,'st_file_attributes',0)&getattr(stat,'FILE_ATTRIBUTE_REPARSE_POINT',0)) and path.resolve(strict=True)==path
        except OSError:return False
    if not root.is_dir() or not original(root):return []
    blobs=root/'blobs'
    if not blobs.is_dir() or not original(blobs):return []
    selected={}
    for digest,expected_size in expected.items():
        if not re.fullmatch(r'[0-9a-f]{64}',digest):continue
        final=blobs/('sha256-'+digest);partial=blobs/(final.name+'-partial')
        if os.path.lexists(final) or not partial.is_file() or not original(partial) or partial.stat().st_size!=expected_size:continue
        markers=list(blobs.glob(partial.name+'-*'))
        if not markers or len(markers)>256 or any(not re.fullmatch(re.escape(partial.name)+r'-\d+',m.name) or not m.is_file() or not original(m) or m.stat().st_size!=0 for m in markers):continue
        selected[digest]=[(p,p.stat().st_size,p.stat().st_mtime_ns) for p in [partial,*markers]]
    if not selected:return []
    # Never disturb a layer if another downloader starts touching it.
    if event.wait(2):raise Cancelled()
    for digest,files in list(selected.items()):
        if os.path.lexists(blobs/('sha256-'+digest)) or any(not original(p) or p.stat().st_size!=n or p.stat().st_mtime_ns!=t for p,n,t in files):selected.pop(digest)
    if not selected:return []
    backup=root/'Interrupted Downloads'
    if os.path.lexists(backup) and (not backup.is_dir() or not original(backup)):raise ValueError('Interrupted-download backup location is redirected.')
    backup.mkdir(exist_ok=True)
    if not original(backup):raise ValueError('Interrupted-download backup location is redirected.')
    preserved=[]
    for digest,files in selected.items():
        destination=backup/('Muse-'+digest[:12]+'-'+uuid.uuid4().hex[:12])
        destination.mkdir();assert original(destination)
        moved=[]
        try:
            for p,n,t in files:
                if event.is_set():raise Cancelled()
                if not original(p) or p.stat().st_size!=n or p.stat().st_mtime_ns!=t:raise RuntimeError('A model transfer changed during recovery. Retry after it stops.')
                dest=destination/p.name
                if os.path.lexists(dest):raise RuntimeError('Recovery destination already exists.')
                p.rename(dest);moved.append((p,dest))
        except Exception:
            for p,dest in reversed(moved):
                if not os.path.lexists(p):dest.rename(p)
            raise
        preserved.append('sha256:'+digest)
    return preserved


def pull_with_resume_repair(base,tag,event,report,store):
    try:return pull(base,tag,event,report)
    except RuntimeError as error:
        if str(error).strip().casefold()!='eof':raise
        repaired=preserve_empty_muse_resume(store,tag,event)
        if not repaired:raise
        report({'status':'Recovered corrupted resume metadata; retrying the unfinished layer.','repaired_digests':repaired})
        return pull(base,tag,event,report)


def answer_matches(answer,capability):
    text=answer.strip().casefold().replace('**','').replace('`','')
    if capability=='code completion':
        return bool(re.fullmatch(r'(?:return\s+)?(?:a\s*\+\s*b|b\s*\+\s*a|\(\s*(?:a\s*\+\s*b|b\s*\+\s*a)\s*\))',text.splitlines()[0].strip())) if text else False
    text=re.sub(r'\\boxed\{([^{}]+)\}',r'\1',text).replace('$','')
    for delimiter in (r'\(',r'\)',r'\[',r'\]'):
        text=text.replace(delimiter,'')
    text=text.strip(' .!\"')
    final=re.search(r'(?:^|\n)\s*(?:the )?(?:final )?answer\s*:\s*([^\n]+)\Z',text)
    if final:text=final[1].strip(' .!\"')
    if capability=='vision':
        return bool(re.fullmatch(r'(?:(?:the (?:picture|image|color|square)|it) (?:is|shows) (?:a (?:solid )?)?)?(?:solid )?red(?: (?:color|square|background))?',text))
    expression=r'(?:two plus two|the sum of (?:two|2) and (?:two|2))'
    prefix=rf'(?:(?:the (?:final |correct )?answer(?: to (?:what is )?two plus two)? is|a short answer is|it is|{expression} (?:equals|is)|2\s*\+\s*2\s*=)[\s.:…]*)?'
    expected=re.compile(prefix+r'(?:4|four)')
    # Accept repeated correct answers, but never overlook a conflicting value.
    return bool(expected.fullmatch(text)) or all(expected.fullmatch(sentence.strip())
                                                for sentence in re.split(r'[.!](?:\s+|$)',text))


def smoke_test(base,row,event,keep_alive='2m',quick=False):
    from PIL import Image
    with requests.Session() as session:
        session.trust_env=False
        detail=session.post(base+'show',json={'model':row['tag']},timeout=(5,45))
        detail.raise_for_status()
        model=detail.json()
        capabilities=model.get('capabilities') or []
        vision='vision' in capabilities
        completion=not vision and ('insert' in capabilities or row['tag'].split(':')[0]=='starcoder2' or row['tag']=='codegemma:2b')
        capability='vision' if vision else 'code completion' if completion else 'instruction following'
        expected='red' if vision else 'a + b' if completion else '4'
        request={'model':row['tag'],'stream':True,'keep_alive':keep_alive,
                 'options':{'temperature':0,'num_ctx':2048,'num_predict':64 if completion else 256}}
        if completion:
            request.update(prompt='def add(a, b):\n    return',raw=True)
        else:
            prompt='What color is the square? Answer with the color.' if vision else 'What is the sum of two and two? Give a short answer.'
            message={'role':'user','content':prompt}
            if vision:
                buffer=io.BytesIO();Image.new('RGB',(224,224),(220,20,20)).save(buffer,format='PNG')
                message['images']=[b64encode(buffer.getvalue()).decode('ascii')]
            request['messages']=[message]
        thinking=(model.get('thinking') or {}).get('values',[])
        if not completion:request['think']='low' if 'low' in thinking and False not in thinking else False
        endpoint='generate' if completion else 'chat'
        if vision and row['tag'].split(':',1)[0]=='moondream':
            request.pop('messages')
            request.update(prompt='What color is this image?',images=message['images'])
            endpoint='generate'
        start=time.monotonic()
        for trial in range(2):
            text=[]
            final={}
            if event.is_set():raise Cancelled()
            with session.post(base+endpoint,json=request,stream=True,timeout=(5,120 if quick else 300)) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if event.is_set():raise Cancelled()
                    if not line:continue
                    chunk=json.loads(line)
                    if chunk.get('error'):raise RuntimeError(str(chunk['error']))
                    text.append(chunk.get('response','') if endpoint=='generate' else chunk.get('message',{}).get('content',''))
                    if chunk.get('done'):final=chunk
            answer=''.join(text).strip()
            if answer.startswith('<think>'):
                answer=answer.split('</think>',1)[-1].strip() if '</think>' in answer else ''
            passed=bool(final and answer_matches(answer,capability))
            if passed or completion or answer and final.get('done_reason')!='length':break
            if vision and not answer and endpoint=='chat':
                request.pop('messages')
                request.update(prompt='What color is this image?',images=message['images'])
                endpoint='generate'
            elif not final:break
            else:
                request['options']['num_predict']=384 if quick else 768
                if True in thinking or not thinking and 'thinking' in capabilities:request['think']=True
        responded=bool(final and answer)
        detail='The model returned an incorrect or unrecognized answer.' if responded else 'Ollama did not return a complete final answer.'
        elapsed=final.get('eval_duration',0) or 0
        metrics={'load_seconds':round((final.get('load_duration') or 0)/1e9,2)} if final else {}
        if elapsed:metrics['tokens_per_second']=round((final.get('eval_count') or 0)*1e9/elapsed,2)
        return {'status':'Passed' if passed else 'Failed','stage':'inference','inference_status':'Passed' if responded else 'Failed','endpoint':endpoint,
                'answer':answer[:300],'expected':expected,'capability':capability,'seconds':round(time.monotonic()-start,2),
                'details':model.get('details',{}),'capabilities':capabilities,'smoke_test_version':SMOKE_TEST_VERSION,**metrics,
                **({'detail':detail} if not passed else {})}


class TemporaryModelStore(tempfile.TemporaryDirectory):
    def cleanup(self):
        # A Windows runner can release its mapped weights shortly after exit.
        for attempt in range(12):
            try:
                super().cleanup()
                return
            except PermissionError as error:
                if getattr(error,'winerror',None)!=32 or attempt==11:
                    raise
                stop_temporary_runners(Path(self.name).resolve())
                time.sleep(min(.2*(attempt+1),1))


def stop_temporary_runners(directory):
    if os.name!='nt':
        return
    from psutil import Error, process_iter, wait_procs

    prefix=str(directory).casefold()+os.sep
    storage=(prefix+'models').rstrip(os.sep)
    owned=[]
    for process in process_iter(['name','cmdline']):
        try:
            name=(process.info['name'] or '').casefold()
            if name not in {'ollama.exe','llama-server.exe','ollama_llama_server.exe'}:
                continue
            args=process.info['cmdline'] or []
            paths=(arg.partition('=')[2] if arg.startswith('--') and '=' in arg else arg for arg in args)
            owned_by_path=any(path.strip('"').casefold().replace('/',os.sep).startswith(prefix) for path in paths)
            if not owned_by_path:
                try: owned_by_path=process.environ().get('OLLAMA_MODELS','').replace('/',os.sep).casefold().rstrip(os.sep)==storage
                except Error: pass
            if owned_by_path:
                process.kill()
                owned.append(process)
        except Error:
            continue
    if owned:
        wait_procs(owned,timeout=2)


def test_temporary(ollama,row,event,report,scratch=None,exercise=None,quick=False):
    if not Path(ollama).is_file():raise ValueError('Install the Ollama backend first.')
    if shutil.disk_usage(scratch or tempfile.gettempdir()).free<row['bytes']+1_000_000_000:
        raise ValueError('The temporary drive has insufficient free space for this test.')
    with TemporaryModelStore(prefix='CreativeStudio-Ollama-test-',dir=scratch) as temporary:
        directory=Path(temporary).resolve()
        storage=directory/'models'
        with socket.socket() as port_socket:
            port_socket.bind(('127.0.0.1',0))
            port=port_socket.getsockname()[1]
        base=f'http://127.0.0.1:{port}/api/'
        env={**os.environ,'OLLAMA_HOST':f'127.0.0.1:{port}','OLLAMA_MODELS':str(storage),
             'OLLAMA_KEEP_ALIVE':'0','OLLAMA_MAX_LOADED_MODELS':'1','OLLAMA_NUM_PARALLEL':'1'}
        with (directory/'server.log').open('wb') as output:
            child=subprocess.Popen([str(ollama),'serve'],env=env,stdout=output,stderr=subprocess.STDOUT,
                                   creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            finished=threading.Event()
            def cancel_worker():
                while not finished.is_set():
                    if event.wait(.25):
                        if not finished.is_set():stop_process(child)
                        return
            monitor=threading.Thread(target=cancel_worker,daemon=True)
            monitor.start()
            stage='startup'
            try:
                with requests.Session() as client:
                    client.trust_env=False
                    for _ in range(40):
                        if event.wait(.4):raise Cancelled()
                        if child.poll() is not None:raise RuntimeError('The isolated Ollama server did not start.')
                        try:
                            probe=client.get(base+'tags',timeout=.6)
                            if probe.ok and probe.json().get('models')==[]:break
                        except requests.RequestException:pass
                    else:raise RuntimeError('The isolated Ollama store did not become ready.')
                stage='download'
                report({'status':'Downloading model into the temporary store'})
                pull(base,row['tag'],event,report)
                stage='inference'
                report({'status':'Loading model and checking inference'})
                measured=smoke_test(base,row,event,quick=quick)
                if exercise and measured.get('inference_status')=='Passed':
                    measured['integration']=exercise(base)
            except Cancelled:raise
            except Exception as error:
                if event.is_set():raise Cancelled() from error
                measured={'status':'Failed','stage':stage,'detail':str(error)[:1200],'smoke_test_version':SMOKE_TEST_VERSION}
            finally:
                finished.set()
                monitor.join()
                stop_process(child)
                try:
                    child.wait(timeout=10)
                finally:
                    stop_temporary_runners(directory)
            measured['temporary_bytes']=sum(path.stat().st_size for path in directory.rglob('*') if path.is_file())
    if directory.exists():raise RuntimeError('The isolated store could not be cleaned up.')
    return {**measured,'temporary_store_removed':True}

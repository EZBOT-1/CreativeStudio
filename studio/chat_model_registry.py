"""Chat's pinned local models, backed by the existing verified Ollama catalog."""
import requests

from chat_workspace import OLLAMA
from ollama_library import MUSE_KEY, BONSAI_KEY, QWEN4_TAG, catalog_snapshot, estimate_fit, hardware_key, runtime_requirement


ASSISTANT_PROFILE = 'studio:assistant'
ASSISTANT_TAG = 'creative-prompt:latest'
ASSISTANT_NAME = 'Creative Studio AI'
ASSISTANT_CATALOG_ID = 'qwen3-4b'
ASSISTANT_BYTES = 2497280256
ASSISTANT_DESCRIPTION = 'Built-in text assistant profile. Uses base Qwen3 4B Q4_K_M with Creative Studio guidance; not fine-tuned.'
def assistant_present(app):
    from pathlib import Path
    from model_storage import assistant_weights
    app=Path(app)
    try:return assistant_weights(app.parent,app).stat().st_size==ASSISTANT_BYTES
    except OSError:return False


FEATURED = {
    'qwen3.8:27b': ('Qwen3.8 27B', 'Advanced reasoning and coding'),
    'devstral-small-2:24b': ('Devstral Small 2 24B', 'Software engineering and multi-file editing'),
    'qwen3-coder:30b': ('Qwen3-Coder 30B-A3B', 'Coding and project development'),
    'gpt-oss:20b': ('GPT-OSS 20B', 'General coding, reasoning, and tool use'),
    'qwen2.5-coder:14b': ('Qwen2.5-Coder 14B', 'Fast, efficient coding'),
    MUSE_KEY: (MUSE_KEY, 'AtomicChat · Q4_K_M with image projector. Runtime support needs an inference test.'),
}
MODEL_NAMES = {
    BONSAI_KEY:'Bonsai 2.5 27B',
    QWEN4_TAG:'Qwen4 35B-A3B',
    'qwen3-coder-next:80b':'Qwen3-Coder-Next 80B-A3B',
    'qwen3.6:27b':'Qwen3.6 27B',
    'qwen3.6:35b':'Qwen3.6 35B-A3B',
    'glm-4.7-flash:30b':'GLM-4.7-Flash 30B-A3B',
    'devstral:24b':'Devstral Small 24B',
    'codestral:22b':'Codestral 22B',
    'deepseek-coder-v2:16b':'DeepSeek-Coder-V2-Lite 16B',
    'phi4:14b':'Phi-4 14B',
    'stable-code:3b':'Stable Code 3B',
    'replit-code:3b':'Replit Code 3B',
}


def display_model(raw,profile=None):
    # Display only server-owned receipt identifiers, never the generated text.
    import re
    tag=re.sub(r'[^a-zA-Z0-9./:_+@() -]','',str(raw or ''))[:200].strip()
    low=tag.removeprefix('ollama:').lower()
    if not low or not any(ch.isalnum() for ch in low):return 'Unknown local model'
    if low in {'creative-prompt','creative-prompt:latest'}:
        return 'Creative Studio AI (Qwen3 4B)' if profile==ASSISTANT_PROFILE else 'Qwen3 4B'
    if low.startswith('hf.co/atomicchat/muse-glimmer-1.5-30b-uncensored-gguf:'):
        return 'Muse Glimmer 1.5'
    if low in {'qwen3:4b','qwen3:4b-q4_k_m'}:return 'Qwen3 4B'
    if low in FEATURED:return FEATURED[low][0]
    if low in MODEL_NAMES:return MODEL_NAMES[low]
    if low.startswith('hf.co/') and '/' in tag:
        return tag.rsplit('/',1)[-1][:120]
    return tag[:120]


def installed_inventory():
    with requests.Session() as client:
        client.trust_env = False
        response = client.get(OLLAMA + 'tags', timeout=2)
        response.raise_for_status()
        return {row['name']: row for row in response.json().get('models', []) if row.get('name')}


def installed_tags():
    return {name: row.get('digest') for name,row in installed_inventory().items()}


def auto_coding_tag(app, hardware, installed, tested, backend):
    ranking = []
    for row in catalog_snapshot(app,hardware):
        tag=row['tag']
        if 'coding' not in row['features'] or not row.get('compatible') or tag not in installed:
            continue
        result=tested.get('ollama:'+tag,{})
        digest=(installed.get(tag) or '').removeprefix('sha256:')
        if (not digest or result.get('status')!='Passed' or 'tools' not in result.get('capabilities',[]) or
            (result.get('revision') or '').removeprefix('sha256:')!=digest or
            result.get('backend_stamp')!=backend or hardware_key(result.get('hardware',{}))!=hardware_key(hardware)):
            continue
        speed=result.get('tokens_per_second')
        if isinstance(speed,(int,float)) and speed>0:
            ranking.append((row['key'] in FEATURED,speed,tag))
    return max(ranking)[-1] if ranking else 'creative-prompt'


def selector_rows(app, hardware, installed, reachable, tested=None, sizes=None, backend=None, version=None, controls=None):
    from chat_effort import local_controls
    controls=controls or {}
    catalog = {row['key']: row for row in catalog_snapshot(app, hardware)}
    rows = []
    used = set()
    used_digests = set()
    replacements=('qwen2.5-coder:7b','qwen2.5-coder:3b','qwen2.5-coder:1.5b','qwen2.5-coder:0.5b',
                  'qwen3:4b','qwen3:1.7b','qwen3:0.6b','smollm2:135m')
    for key in dict.fromkeys([*FEATURED, *replacements, *catalog]):
        row = catalog[key]
        featured = key in FEATURED or key in {BONSAI_KEY,QWEN4_TAG}
        tag = row['tag']
        if key not in {BONSAI_KEY,QWEN4_TAG} and not row.get('family') and tag not in installed and (row.get('state')!='Verified' or not row.get('compatible')):
            continue
        revision = (row.get('revision') or '').removeprefix('sha256:')
        existing = tag if tag in installed else None if row.get('family') else next(
            (name for name, digest in installed.items() if revision and digest and
             name.startswith(tag.split(':')[0] + ':') and digest.removeprefix('sha256:') == revision), None)
        name, summary = FEATURED.get(key, (MODEL_NAMES.get(key,key), ''))
        if row.get('quantization_group'):
            name=f"{row['quantization_group']} ({row['quantization']})"
            summary=f"AtomicChat | {row['quantization_tier']}. Separate model files; runtime fit is estimated."
        if key==BONSAI_KEY:
            summary='PrismML Q2_0 weights, served through a verified Ollama registry package.'
        if existing in used or not featured and revision and revision in used_digests:
            continue
        if existing:
            used.add(existing)
        if revision:
            used_digests.add(revision)
        engine_block = runtime_requirement(row,version) if not existing and reachable else ''
        if key==QWEN4_TAG:
            summary='Qwenâ€™s multimodal mixture-of-experts release. The Q4_K_M package is about 37 GB.'
        check=(tested or {}).get('ollama:'+existing,{}) if existing else {}
        failed=bool(existing and check.get('inference_status')=='Failed' and
                    (check.get('revision') or '').removeprefix('sha256:')==(installed.get(existing) or '').removeprefix('sha256:'))
        measured=check.get('tokens_per_second') if backend and check.get('backend_stamp')==backend and check.get('status')=='Passed' and (check.get('revision') or '').removeprefix('sha256:')==(installed.get(existing) or '').removeprefix('sha256:') and hardware_key(check.get('hardware',{}))==hardware_key(hardware) else None
        rows.append({'key': key, 'name': name, 'description': summary, 'features': row['features'],
                     'bytes': row.get('bytes') or (sizes or {}).get(existing) or 0, 'featured': featured,'tokens_per_second':measured,
                     'id': 'ollama:' + existing if existing else None,
                     'status': 'Installed · last test failed' if failed else 'Installed' if existing else 'Checking Ollama' if not reachable else
                     engine_block or row.get('fit', row['state']) if engine_block or row.get('state') != 'Verified' or not row.get('compatible') else 'Not installed',
                     'fit': engine_block or row.get('fit'),
                     'installable': (not engine_block or key==QWEN4_TAG) and not existing and row.get('state') == 'Verified' and row.get('compatible') is True,
                     'backend_setup_required':not backend, 'backend_checking':not reachable and bool(backend),
                     **{k:row[k] for k in ('family','family_name','quantization','quantization_group','quantization_tier','weight_bytes','projector_bytes','vram_estimate_bytes','reasoning_supported','license') if k in row},
                     **((controls.get(existing) or local_controls({},existing)) if existing else {})})
    for name, digest in installed.items():
        if name in used or (digest or '').removeprefix('sha256:') in used_digests:
            continue
        model_bytes=(sizes or {}).get(name)
        model_bytes=model_bytes if isinstance(model_bytes,int) and model_bytes>0 else 0
        fit=estimate_fit({'bytes':model_bytes},hardware)['fit'] if model_bytes else 'Hardware fit unknown'
        if digest:
            used_digests.add(digest.removeprefix('sha256:'))
        label='Qwen3 4B · Built-in' if name=='creative-prompt:latest' else name
        rows.append({'id': 'ollama:' + name, 'name': label, 'status': 'Installed',
                     'bytes': model_bytes, 'fit': fit,**(controls.get(name) or local_controls({},name))})
    assistant_ready=ASSISTANT_TAG in installed or assistant_present(app)
    assistant_fit=estimate_fit({'bytes':ASSISTANT_BYTES},hardware)
    rows.append({'key':ASSISTANT_PROFILE,'id':ASSISTANT_PROFILE if assistant_ready else None,
                 'name':ASSISTANT_NAME,'description':ASSISTANT_DESCRIPTION,'profile':True,'catalog_id':ASSISTANT_CATALOG_ID,
                 'bytes':ASSISTANT_BYTES,'installable':not assistant_ready and assistant_fit['compatible'],
                 'backend_setup_required':not backend,'backend_checking':not reachable and bool(backend),
                 'status':'Available on local backend' if ASSISTANT_TAG in installed else 'Base model on disk; backend not verified' if assistant_ready else 'Not installed',
                 'fit':assistant_fit['fit'],
                 **((controls.get(ASSISTANT_TAG) or local_controls({},ASSISTANT_TAG)) if assistant_ready else {})})
    promoted=sum(row.get('featured',False) for row in rows)
    for row in rows:
        if promoted>=len(FEATURED):break
        if row.get('key') in replacements and not row.get('featured'):
            row['featured']=True
            promoted+=1
    return sorted(rows,key=lambda row:(not row.get('profile'),not row.get('featured'),
                0 if row.get('featured') else -row.get('bytes',0)))


"""Resolve an explicit creative model using only already-eligible installed rows."""
import re

def normalized(value):
    return re.sub(r'[^a-z0-9]','',str(value or '').casefold())

def family(value):
    key=normalized(value)
    if key in {'direct3d11','direct311','direct3dv311','direct3dversion311','direct3dv3version11','direct3dv3native11','direct3d1dot1'}:return 'direct3dv311'
    if key in {'direct3d','direct3dv3','direct3','direct3d3'}:return 'direct3dv3'
    if key in {'paint21','paint2point1','hunyuanpaint21','hunyuan3dpaint21','hunyuan3d21paint'}:return 'paint21'
    if key in {'flux2','fluxtwo','flux2klein','fluxtwoklein'}:return 'flux2'
    if key in {'pixal3d','pixel3d','pixal'}:return 'pixal3d'
    if key in {'sdxl','sdxlbase','sdxlturbo','step1x','step1x3d','trellis2','direct3dv311'}:return key
    if key in {'kokoro','kokoro82m','qwen3tts','qwen3tts17b','qwen3tts06b','qwen3ttsvoicedesign','voxcpm2','fish audiodrama3'.replace(' ',''),'kitten tts2'.replace(' ',''),'mossttsnano','neuttsmini1','zonos3mini','longcataudiodit2','reverbtts','breeze'}:return key
    return None

def matches(name, rows):
    if not isinstance(name,str) or not 0<len(name.strip())<=100:return []
    k=normalized(name)
    valid=[r for r in rows if isinstance(r,dict) and isinstance(r.get('id'),str) and isinstance(r.get('name'),str)]
    exact=[r for r in valid if k in {normalized(r['id']),normalized(r['name'])}]
    if exact and family(name)!='pixal3d':return exact
    f=family(name)
    out=[]
    for r in valid:
      a,b=normalized(r['id']),normalized(r['name'])
      if ((f=='pixal3d' and (a in {'pixal','pixalgguf'} or 'pixal3d' in b))
          or (f=='flux2' and ('flux2' in a or 'flux2' in b))
          or (f=='sdxl' and ('sdxl' in a or 'sdxl' in b))
          or (f=='sdxlbase' and ('sdxlbase' in a or 'sdxlbase' in b))
          or (f=='sdxlturbo' and ('sdxlturbo' in a or 'sdxlturbo' in b))
          or (f in {'step1x','step1x3d'} and ('step1x' in a or 'step1x' in b))
          or (f in {'trellis2','direct3dv311','direct3dv3','paint21'} and (f in a or f in b) and (f!='direct3dv3' or 'direct3dv311' not in a+b))
          or (f in {'kokoro','kokoro82m','qwen3tts','qwen3tts17b','qwen3tts06b','qwen3ttsvoicedesign','voxcpm2','fishaudiodrama3','kittentts2','mossttsnano','neuttsmini1','zonos3mini','longcataudiodit2','reverbtts','breeze'} and (f in a or f in b))):
        out.append(r)
    if f=='pixal3d':
        # Base Pixal3D is distinct from Pixal3D GGUF, on an exact requested base name.
        canonical=[r for r in out if normalized(r['id'])=='pixal']
        if len(canonical)==1:return canonical
    if not exact and not out and f=='direct3dv311':
        # Version 1.1 is a separate refinement model; never match Direct3D V3.
        out=[r for r in valid if any(family(v)=='direct3dv311' for v in (r['id'],r['name']))]
    if not exact and not out and k.startswith('flux2') and k!='flux2':
        qualifiers=[x for x in ('9b','4b','klein','base','gguf','fp8','q40') if x in k]
        if qualifiers:
            out=[r for r in valid if 'flux2' in (normalized(r['id'])+normalized(r['name']))
                 and all(x in (normalized(r['id'])+normalized(r['name'])) for x in qualifiers)]
    if not exact and not out and k in {'pixal3dgguf','pixel3dgguf'}:
        out=[r for r in valid if normalized(r['id'])=='pixalgguf' or
             'pixal3d' in normalized(r['name']) and 'gguf' in normalized(r['name'])]
    return list({r['id']:r for r in (out or exact)}.values())

_SUFFIX=re.compile(r'\s+(?:using|with|via)\s+(.+?)\s*[.!?]*$',re.I|re.S)
_PREFIX=re.compile(r'^\s*(?:(?:can|could|would|will) you\s+)?(?:please\s+)?use\s+(.{1,100}?)\s+to\s+(.+)$',re.I|re.S)
def requested_model(text, rows=()):
    """Split a known engine suffix, explicit model marker, or leading use X to action."""
    if not isinstance(text,str) or len(text)>4000:return None,text
    p=_PREFIX.fullmatch(text)
    if p and re.match(r'^(?:please\s+)?(?:make|generate|create|build|design|render|model|draw|turn|convert|transform|compose|synthesize)',p[2],re.I):
        return p[1].strip(),p[2].strip()
    # Check each possible suffix, so “car with a spoiler using FLUX.2” keeps the spoiler.
    for marker in reversed(list(re.finditer(r'\s+(?:using|with|via)\s+',text,re.I))):
        prefix,t=text[:marker.start()].strip(),text[marker.end():].strip().rstrip(' .!?')
        if not 0<len(t)<=100 or '\n' in t:continue
        tagged=re.match(r'^(?:the\s+)?(?:model|engine|workflow)\s+(.+)$',t,re.I)
        quoted=len(t)>=3 and t[0] in "'\"" and t[-1]==t[0]
        known=family(t) or re.fullmatch(r'(?:FLUX[ .-]*2(?:[ .-]+Klein(?:[ .-]+Base)?)?(?:[ .-]+(?:[49]B|FP8|GGUF|Q4_0)){1,4}|Pixal[ -]*3D[ -]+(?:GGUF|FP16)|FLUX[ .-]*1[ .-]+(?:Schnell|Dev|Kontext))',t,re.I)
        # Also recognize an exact installed name unknown to the built-in alias
        # table. Near matches must be single, very high-confidence, and have
        # exactly the same version digits. Never select a near model version.
        exact_rows=matches(t,rows)
        if not exact_rows and re.fullmatch(r'[A-Za-z][A-Za-z0-9 ._+-]{3,90}',t):
            from difflib import SequenceMatcher
            key=normalized(t)
            digits=re.findall(r'\d+',key)
            candidates=[]
            for row in rows:
                if not isinstance(row,dict) or not isinstance(row.get('name'),str):continue
                name=normalized(row['name'])
                if not name or not digits or re.findall(r'\d+',name)!=digits:continue
                if len(key)>=7 and SequenceMatcher(None,key,name).ratio()>=.92:candidates.append(row)
            if len(candidates)==1:
                return candidates[0]['name'],prefix
        # A versioned engine-like token explicitly introduced with "using"
        # remains a named override even if it is not installed.
        unresolved=bool(re.fullmatch(r'[A-Za-z][A-Za-z0-9_.+-]*(?:[ -][A-Za-z0-9_.+-]+){0,3}',t)
                   and re.search(r'\d+\.\d+|\b(?:GGUF|FP8|FP16|BF16|INT8|[0-9]+B)\b',t,re.I)
                   and 'using' in text[marker.start():marker.end()].casefold())
        if tagged or known or quoted or exact_rows or unresolved:
          return tagged[1].strip() if tagged else t[1:-1].strip() if quoted else t,prefix
    return None,text


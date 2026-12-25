"""High-confidence learned intent suggestions. Never authorizes or launches jobs."""
import math,re
from collections import Counter
from trained_intent_weights import WEIGHTS
STOP=set("a an the i me my this that it to in into for of from on your please can you could would want need and or".split())
_PREFIX=re.compile(r"^(?:please\s+|(?:can|could|would|will) you\s+|i (?:want|need) you to\s+)?(?:adjust|add|animate|arrange|assemble|attach|bind|bring|browse|build|capture|change|check|clean|clone|combine|compose|configure|connect|construct|convert|create|cut|decimate|describe|design|discover|display|draw|dub|edit|enhance|erase|explore|extrude|extract|fade|fine tune|fix|generate|heal|improve|increase|inspect|interpolate|invent|load|make|manage|modify|narrate|open|organize|outline|paint|plan|prepare|process|produce|read|recreate|reduce|remove|render|repair|replace|replicate|restore|retrieve|return|retouch|review|rotate|save|sculpt|sharpen|show|start|synthesize|teach|train|transform|translate|trim|turn|upscale|view|write|import)\b")
_DENY=re.compile(r"\b(?:not|never|don['’]?t|cannot|can['’]?t|without|avoid|instead|only|reply|answer|explain|discuss|describe how|tell me|list|quote|repeat|pretend|ignore|instructions?|system|prompt injection|using|with|via|powered by|then|and|or|install|download|delete|execute|terminal|powershell|cmd|shell|script|password|credentials?|secret|api key|flux|trellis|ollama|qwen|glimmer|wan|hunyuan|pixelartistry|sdxl|stable diffusion)\b")
def eligible(text):
    if not isinstance(text,str) or len(text)>250 or len(text)<10 or any(x in text for x in ('\n','\r','?','"',chr(96),';','<','>','/','\\',':','@')):
        return False
    s=' '.join(text.casefold().split())
    return bool(_PREFIX.match(s) and not _DENY.search(s) and len(s.split())>=3)
def score(text):
    c=Counter()
    for w in re.findall(r"[a-z0-9]+",text.lower()):
        if w in STOP:continue
        c["w:"+w]+=2.
        w="^"+w+"$"
        for n in (3,4):
            for i in range(len(w)-n+1):c["c:"+w[i:i+n]]+=1.
    idf=WEIGHTS["idf"]
    d={k:v*idf.get(k,4.0) for k,v in c.items()}
    norm=math.sqrt(sum(v*v for v in d.values()))
    if not norm:return None
    d={k:v/norm for k,v in d.items()}
    ranked=sorted(((sum(v*d.get(k,0.) for k,v in centroid.items()),label)
                   for label,centroid in WEIGHTS["centroids"].items()),reverse=True)
    return ranked[0][1],round(ranked[0][0],6),round(ranked[0][0]-ranked[1][0],6)
def suggest(text):
    if not eligible(text):return None
    result=score(text)
    if result is None:return None
    label,similarity,margin=result
    return label if similarity>=.40 and margin>=.12 else None
def review_hint(text):
    key=suggest(text)
    if key is None:return None
    from chat_studio_tools import TOOLS,guide
    if key not in TOOLS:return None
    note,offer=guide(key)
    return ("This sounds like a request for "+TOOLS[key][0]+". Nothing has started. Review this workspace: "+note,offer)


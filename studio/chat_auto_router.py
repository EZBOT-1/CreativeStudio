"""Turn-scoped routing over the verified, installed local model inventory."""
import re
from concurrent.futures import ThreadPoolExecutor
from ollama_library import estimate_fit, hardware_key, runtime_requirement

GAME=re.compile(r'\b(?:(?:make|build|create|develop|design|plan|prototype)\b.{0,80}\b(?:game|godot|unity|unreal|roblox)\b|game development|game design|(?:godot|unity|unreal|roblox)\s+(?:project|prototype|game))',re.I|re.S)
CODE=re.compile(r'\b(?:debug|refactor|source code|stack\s*trace|traceback|unit\s+tests?|implement|sql query|python|javascript|typescript|rust|c\+\+|gdscript|react|git diff|repository|code review|fix (?:this |the )?(?:bug|code|script))\b|(?:^|\n)\s*```[a-z]*',re.I)
REASON=re.compile(r'\b(?:calculate|solve|derive|prove|logic puzzle|mathematical|step[- ]by[- ]step|reason through|compare.{0,45}trade[- ]offs)\b',re.I|re.S)
LABEL={'chat':'General chat','coding':'Coding','game':'Game planning','vision':'Vision','reasoning':'Reasoning'}


def project_turn_mode(text,mode,has_project):
    """Auto may access a chosen project only for an actual project request."""
    if mode not in {'auto','chat','read','review'}:return mode
    text=' '.join(str(text or '').strip().split())
    if re.fullmatch(r'(?:hi|hey|hello|yo|good (?:morning|afternoon|evening)|goodbye|bye|thanks|thank you|thx|how are you|what.s up|hey there|hello there)[.!?\s]*',text,re.I):
        return 'chat'
    if mode!='auto':return mode
    if not has_project or not text:return 'chat'
    from chat_intent import creative_intent
    from chat_studio_tools import parse as parse_studio
    if creative_intent(text) or parse_studio(text):return 'chat'
    if re.match(r'^(?:(?:can|could|would) you\s+)?(?:show me how|tell me how|teach me|explain how)\b',text,re.I):return 'chat'
    if re.match(r'^(?:how (?:do|can|would|should) (?:i|we)|explain how|teach me|what is|what are|why is|why are)\b',text,re.I):
        if not re.search(r'\b(?:this|my|our|the selected)\s+(?:project|code|file|game|app|repo)\b|\b[\w-]+\.(?:html|js|py|gd|json|css|ts|cs|rs|cpp)\b',text,re.I):return 'chat'
    target=r'\b(?:project|repo(?:sitory)?|code|files?|folder|game|app|website|script|bug|error|feature|level|menu|button|ui|tests?|index\.html|[\w-]+\.(?:html|js|py|gd|json|css|ts|cs|rs|cpp))\b'
    prefix=r'^(?:(?:hey|hi)[,!]?\s+)?(?:(?:can|could|would|will) you\s+|(?:i want|i need) you to\s+)?(?:please\s+)?'
    if re.match(prefix+r'(?:read|inspect|review|check|look at|look through|find|list|examine|analyze|analyse|show|explain)\b',text,re.I) and re.search(target,text,re.I):return 'read'
    if re.match(prefix+r'(?:what|how|why)\b',text,re.I) and re.search(r'\b(?:this|my|our|the selected)\s+(?:project|code|file|game|app|repo)\b|\b[\w-]+\.(?:html|js|py|gd|json|css|ts|cs|rs|cpp)\b',text,re.I):return 'read'
    if re.match(prefix+r'(?:make|build|create|develop|code|write|generate|implement|fix|repair|debug|edit|change|modify|update|add|remove|refactor|improve|optimize|rename|replace|delete)\b',text,re.I) and (re.search(target,text,re.I) or re.search(r'\b(?:it|this|that)\b',text,re.I)):
        if re.search(r'\b(?:image|photo|picture|3d model|song|voiceover|video)\b',text,re.I) and not re.search(r'\b(?:project|code|file|game|app|website|script)\b',text,re.I):return 'chat'
        return 'review'
    return 'chat'


def intent(text,mode,visual,effort):
    if visual:return 'vision'
    if GAME.search(text[:6000]):return 'game'
    if mode!='chat' or CODE.search(text[:6000]):return 'coding'
    if REASON.search(text[:6000]) or type(effort) is int and effort>=3:return 'reasoning'
    return 'chat'


def media(service,options,retry):
    ids=options.get('media_ids',[])
    if not isinstance(ids,list) or len(ids)>6 or any(not isinstance(row,str) for row in ids):
        raise ValueError('Choose up to six current attachments.')
    chosen=[service.attachments.get(ident,{}) for ident in ids]
    if not chosen and (retry or options.get('use_previous_attachments') is True):
        chosen=next((m['attachment_data'] for m in reversed(service.messages) if m.get('attachment_data')),[])
    return any(row.get('kind')=='image' or
               row.get('kind')=='video' and options.get('voice_reference_only') is not True for row in chosen)


def _revision(value):
    return (value or '').removeprefix('sha256:') if isinstance(value,(str,type(None))) else ''


def shortlist(inventory,catalog,tested,hardware,backend,role,offload,runtime=None):
    """Rank memory feasibility and registered task fit, not model names or claimed benchmark scores."""
    ready={row['tag']:row for row in catalog if row.get('state')=='Verified'}
    rules={row['tag']:row for row in catalog}
    ranked=[]
    for name,pkg in inventory.items():
        # These can be selected manually, but are not implicit defaults.
        if re.search(r'uncensored|(?:^|[._/-])abliterated\b',name,re.I):
            continue
        bytes_=pkg.get('size')
        rev=_revision(pkg.get('digest'))
        if type(bytes_) is not int or not 0<bytes_ or not rev:
            continue
        rule=rules.get(name,{})
        if runtime_requirement(rule,runtime):
            continue
        card=ready.get(name,{})
        stated=_revision(card.get('revision'))
        features=set(card.get('features',[])) if stated and rev==stated else set()
        stamp=tested.get('ollama:'+name,{})
        same_version=bool(_revision(stamp.get('revision'))==rev and stamp.get('backend_stamp')==backend and
                          hardware_key(stamp.get('hardware') or {})==hardware_key(hardware))
        if same_version and stamp.get('inference_status')=='Failed':
            continue
        passing=same_version and stamp.get('status')=='Passed'
        if passing and not features:
            features.update(rule.get('features',[]))
        fit=estimate_fit({'bytes':bytes_},hardware)
        category=fit['fit']
        if not fit['compatible']:
            continue
        if category=='GPU likely':
            memory=3
        elif category=='Works with CPU offloading (estimated)' and offload and bytes_<=18*1024**3:
            memory=2
        elif category=='Works on CPU (estimated)' and bytes_<=8*1024**3:
            memory=2
        else:
            continue
        wanted='coding' if role=='game' else role
        matches=int(wanted in features)
        # Prefer a moderate local model for short general replies. A smoke test proves
        # readiness, not answer quality. Unknown custom tags stay last among viable picks.
        general_cost=-abs(bytes_/1024**3-4.5)
        specialization=matches
        ranked.append(((specialization,memory,bool(passing),general_cost if role=='chat' else -bytes_,name),
                       name,features,memory))
    return sorted(ranked,key=lambda row:row[0],reverse=True)


def choose(inventory,catalog,tested,hardware,backend,role,offload,probe,*,builtin_ready=False,runtime=None):
    rows=shortlist(inventory,catalog,tested,hardware,backend,role,offload,runtime)
    if not rows:
        return ('llm',None) if builtin_ready and role!='vision' else (None,None)
    # For images, even a known family is not enough: only the exact installed
    # runtime's vision capability can authorize sending image bytes to that tag.
    with ThreadPoolExecutor(max_workers=4) as pool:
        caps=list(pool.map(lambda row:probe(row[1]),rows[:12]))
    choices=[]
    for row,detail in zip(rows[:12],caps):
        _,name,features,memory=row
        if not detail or not ({'completion','chat','vision','thinking'}&set(detail)):
            continue
        if role=='vision' and 'vision' not in detail:
            continue
        rank=row[0]
        dedicated=('thinking' in detail or 'reasoning' in features) if role=='reasoning' else (
                    'coding' in features if role in {'coding','game'} else 'vision' in detail if role=='vision' else 'chat' in features)
        choices.append(((bool(dedicated),*rank),name,detail))
    if not choices:
        return ('llm',None) if builtin_ready and role!='vision' else (None,None)
    if builtin_ready and role in {'chat','reasoning','game','coding'} and not any(row[0][0] for row in choices):
        return 'llm',None
    _,name,detail=max(choices,key=lambda row:row[0])
    return ('llm' if name=='creative-prompt:latest' and role!='vision' else 'ollama:'+name),detail

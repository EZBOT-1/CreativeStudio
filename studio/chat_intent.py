"""Route explicit creative requests before asking the local language model."""
import re



# Normalize explicit user commands only; never interpret quoted/example text,
# explanations, or a language model's output as an executable instruction.
_CASUAL_PREFIX=re.compile(r"^(?:(?:hey|hi)[,!\s]+)?(?:(?:can|could|would|will)\s+(?:you|u)\s+|(?:i\s+(?:want|need|would like)\s+you\s+to|i'd\s+like\s+you\s+to|are\s+you\s+able\s+to)\s+)?(?:please\s+)?(?:(?:actually|now|just)\s+)*",re.I)
_MEDIA_KIND=r'(?:photos?|photographs?|pictures?|pics?|images?|illustrations?|artwork|concept art|visuals?|logos?|wallpapers?|posters?|portraits?|renders?|3\s*[- ]?\s*d\s*(?:models?|meshes|objects?|assets?)?|models?|meshes|videos?|animations?|movies?|short films?|songs?|music|instrumentals?|soundtracks?|voiceovers?|voice-overs?|narrations?|speech|tts)'
_MEDIA_STYLE=r'(?:(?:real|actual|proper|high[- ]quality|high[- ]resolution|realistic|photorealistic|cinematic|detailed|stylized|stylised|beautiful|cool|professional|simple|low[- ]poly|2d|hd|4k|new|another)\s+)*'
def canonical_creative_command(text):
    if not isinstance(text,str) or len(text)>2000 or not text.strip() or '\n' in text.strip() or text.lstrip().startswith(("'",'"','\x60','>')):return text
    raw=' '.join(text.replace('\u2019',"'").split())
    if re.search(r"\b(?:don't|do not|never|without actually|instead of)\s+(?:make|create|generate|draw|build|design|render|model|turn|convert|transform|produce|edit|remove|change)\b",raw,re.I):return text
    raw=re.sub(r'^(\s*(?:(?:can|could|would|will)\s+(?:you|u)\s+)?(?:please\s+)?(?:make|create|generate|build|draw|render|edit))\s*[.!]\s+(?=(?:a|an|me|the|this|that|it)\b)',r'\1 ',raw,flags=re.I)
    prefix=_CASUAL_PREFIX.match(raw);body=raw[prefix.end():] if prefix else raw
    lead=raw[:prefix.end()].strip() if prefix else ''
    body=re.sub(r'^(?:genrate|genarate|generat)\b','generate',body,flags=re.I)
    body=re.sub(r'^(?:creat|crate)\b','create',body,flags=re.I)
    body=re.sub(r'^(?:mak|maek)\b','make',body,flags=re.I)
    polite='Can you ' if re.search(r'\b(?:can|could|would|will)\s+(?:you|u)\b|are you able to',lead,re.I) else ''
    desire=re.match(r"^(?:i\s+(?:want|need|would like)|i'd\s+like)\s+(?=(?:a|an|the|some)\s+)",body,re.I)
    if desire:body='make '+body[desire.end():]
    punct='?' if raw.endswith('?') else ''
    command=body.rstrip(' .?!')
    def out(v,target):return polite+v+' '+target+punct
    convert=re.fullmatch(r'(?:turn|convert|transform|make)\s+(?P<ref>it|this|that|(?:(?:the|this|that|my|last|previous|latest|same|generated)\s+)+(?:image|photo|picture))\s+(?:(?:into|to|as)\s+)?(?:an?\s+|the\s+)?(?:3\s*[- ]?\s*d(?:\s+(?:model|mesh|object|asset))?|model|mesh)(?P<tail>\s+(?:using|with|via)\s+.+)?',command,re.I)
    if convert:
        ref=convert['ref'];tail=convert['tail'] or ''
        if re.search(r'\b(?:image|photo|picture)\b',ref,re.I):ref='the latest image'
        return out('turn',ref+' into a 3D model'+tail)
    draw=re.fullmatch(r'(?:draw|illustrate|sketch)\s+(?:(?:me|for me)\s+)?(.+)',command,re.I)
    if draw and not re.match(r'(?:how|why|what|whether|steps?|instructions?)\b',draw[1],re.I):return out('generate','an image of '+draw[1])
    m=re.fullmatch(r'(?P<verb>make|create|generate|build|design|render|produce|model|compose|synthesize)\s+(?:(?:me|for me)\s+)?(?:an?\s+|the\s+|some\s+)?(?P<style>'+_MEDIA_STYLE+r')(?P<kind>'+_MEDIA_KIND+r')(?:(?:\s+(?:of|showing|depicting|about|for|from|based on|saying|with|using|via)\s+)(?P<subject>.+))?',command,re.I)
    if not m:return polite+body if (body!=raw and (lead or desire)) else raw
    kind=' '.join(m['kind'].casefold().split());subject=(m['subject'] or '').strip();style=m['style'].strip()
    if (kind in {'model','models','mesh','meshes'} and re.match(r'(?:predict(?:ing)?|classif(?:y|ying)|forecast(?:ing)?|train(?:ing)?|data|statistics|regression|machine learning|language|financial|mathematical)\b',subject,re.I)) or re.search(r'\b(?:in|using|with)\s+(?:python|javascript|typescript|sql|pytorch|tensorflow|code)\b',command,re.I):return text
    if re.match(r'^(?:3\s*[- ]?\s*d|model|mesh)',kind,re.I):target='a 3D model'
    elif re.match(r'^(?:video|animation|movie|short film)',kind):target='a video'
    elif re.match(r'^(?:music|song|instrumental|soundtrack)',kind):target='music'
    elif re.match(r'^(?:voiceover|voice-over|narration|speech|tts)',kind):target='a voiceover'
    else:
        target='an image'
        if kind in ('logos','logo','posters','poster','wallpapers','wallpaper','portraits','portrait','concept art','artwork','renders','render'):
            if subject:subject=kind.rstrip('s')+' of '+subject
            else:return out('generate',target+' of a '+kind.rstrip('s'))
    if subject:
        # Retain engine suffix instead of treating its name as the subject.
        engine=re.search(r'\s+(?:using|with|via)\s+.+$',command,re.I)
        if not re.search(r'\s+(?:of|showing|depicting|about|for|from|based on|saying)\s+',command,re.I) and engine:return out('generate',target+engine[0])
        if style:
            article=re.match(r'^(an?|the)\s+(.+)',subject,re.I)
            subject=(article[1]+' '+style+' '+article[2]) if article else style+' '+subject
        if target=='a 3D model' and re.search(r'\s+from\s+',command,re.I) and re.match(r'(?:(?:the|this|that|my|last|previous|latest|same|generated)\s+)+(?:image|photo|picture)\b',subject,re.I):
            return out('turn','the latest image into a 3D model'+(engine[0] if engine else ''))
        target+=(' saying ' if target=='a voiceover' else ' of ')+subject
    return out('generate',target)


def named_creative_request(text, rows=()):
    from creative_model_target import requested_model
    name,prompt=requested_model(text,rows)
    if name and creative_intent(prompt) in {'image','image-to-3d','text-to-3d','video','voice','music'}:
        return name,prompt
    return None,text



def accepts_creation(text):
    return bool(re.fullmatch(r'\s*(?:yes(?:[ ,]+please)?|sure|go ahead|do it|start generation)[.!\s]*',text,re.I))


def missing_creative_subject(text):
    text=canonical_creative_command(text)
    question=re.fullmatch(
        r'\s*(?:(?:can|could|would|will) you\s+|are you able to\s+)?(?:please\s+)?'
        r'(?:make|create|generate|build)\s+(?:me\s+)?(?:an?\s+)?'
        r'(?P<kind>images?|pictures?|photos?|illustrations?|3[ -]?d\s+(?:models?|meshes|mesh|assets?))'
        r'(?:\s+for me)?[?.!\s]*',text,re.I)
    if question:return 'text-to-3d' if question['kind'].startswith('3') else 'image'
    vague=re.fullmatch(r'\s*(?:Can you\s+)?generate\s+(an image|a 3D model)\s+of\s+(?:something|anything|a thing)[?.!\s]*',text,re.I)
    if vague:return 'text-to-3d' if '3D' in vague[1] else 'image'
    return None


def image_capability_question(text):
    match=re.fullmatch(
        r'\s*(?:can|could|does|do|is|are)\s+([^?\n]{1,100}?)\s+'
        r'(?:(?:able to|capable of|support(?:s)?|have)\s+)?'
        r'(?:(?:make|create|generate|render)(?:s|ing)?\s+(?:me\s+)?(?:an?\s+)?'
        r'(?:images?|pictures?|photos?|illustrations?)|(?:text[ -]to[ -]image|image generation))'
        r'(?:\s+(?:by itself|natively|for me))?[?.!\s]*',text,re.I)
    if not match:return False
    subject=match[1].strip()
    return bool(re.fullmatch(r'(?:you|it|this|that|this app|creative studio|the app|(?:the |this |that |my )?(?:selected |current |chat |vision )*model)',subject,re.I)
                or re.match(r'(?:atomicchat/)?(?:muse|meta(?:\s+glimmer)?|glimmer|gpt|claude|chatgpt)\b',subject,re.I)
                or re.search(r'\b(?:model|llm|vision)\b',subject,re.I))


def image_offer_followup(text, groups=()):
    if re.fullmatch(r'\s*(?:no(?:[ ,]+thanks)?|nope|never mind|cancel|stop)[.!\s]*',text,re.I):
        return 'decline',''
    yes=re.match(r'^\s*(?:yes|yeah|yep|yup|sure|go ahead|do it)(?=$|[\s,.!:;-])(?:[\s,.!:;-]+please\b)?[\s,.!:;-]*',text,re.I)
    line=text[yes.end():].strip() if yes else text
    if yes and (line.startswith('?') or re.match(r'^(?:but|if|only if|unless|how|what|why|which|can|could|would|should|is|are|do|does|not|don.t)\b',line,re.I)):
        return 'unrelated',''
    if yes and (not line or re.fullmatch(r'(?:use|try)(?: the| an?)? image (?:generation )?model[.!\s]*',line,re.I)):
        return 'approve',''
    name=re.sub(r'^(?:like|with|using|what about|how about)\s+', '',line,flags=re.I).strip(' ?.!')
    if not yes and re.match(r'(?:atomicchat/)?(?:muse|meta\s+glimmer|glimmer)\b',name,re.I):return 'model-question',''
    _,prompt=named_creative_request(line)
    subject=(prompt if creative_intent(prompt)=='image' and not missing_creative_subject(prompt)
             else creative_description_followup(line,groups))
    return ('approve' if yes else 'describe',subject) if subject else ('unrelated','')


def flat_cutout_request(text):
    return bool(re.search(r'\b(?:flat[ -]+(?:(?:2[ -]?d|3[ -]?d)[ -]+)?(?:cutout|model|image|badge|shape)|cut[ -]?out|extrud(?:e|ed))\b',text,re.I))


def creative_intent(text, has_image=False):
    text=canonical_creative_command(text)
    text = ' '.join(str(text).casefold().replace('’', "'").split())
    if text.rstrip('.!') in {'tts','text to speech','text-to-speech','voice cloning'}:
        return 'voice'
    if not text or re.search(r"\b(?:don't|do not|never|without actually)\s+(?:make|create|generate|draw|build|turn|convert|render|model)\b", text):
        return None
    if re.match(r'^(?:please\s+)?(?:how\b|why\b|what\b|which\b|explain\b|tell me how\b|show me how\b|help me (?:learn|understand)\b|can (?:i|this app|creative studio)\b)', text):
        return None
    request = re.match(
        r'^(?:(?:hey|hi)[,!]?\s+)?(?:(?:can|could|would|will) you\s+|(?:i want|i need|i would like) you to\s+)?'
        r'(?:please\s+)?(?:help me\s+)?'
        r'(?P<verb>make|create|generate|build|design|render|model|turn|convert|transform|draw|illustrate|compose|synthesize|say|read aloud)\b\s*(?P<target>.*)',
        text,
    )
    if not request:
        return None
    verb, target = request['verb'], request['target']
    if re.match(r'(?:(?:me|for me|an?|the|real|actual)\s+)*(?:image|photo|picture|3[ -]?d|video|music|voice)\s+(?:prompt|editor|generator|generation app|generation software|app|application|script|program|plugin|website|tutorial|guide|instructions?)\b',target,re.I):return None
    if re.search(r'\b(?:in|using|with)\s+(?:python|javascript|typescript|sql|pytorch|tensorflow|code)\b',target,re.I):return None
    if verb in {'make','turn','convert','transform'} and re.fullmatch(r'(?:(?:it|this|that)\s+)?into\s+(?:an?\s+)?(?:image|picture|photo)',target):
        return 'image'
    named_only=re.fullmatch(r'(?:(?:me|for me|a|an|the)\s+)*(?:images?|pictures?|photos?|illustrations?|3[ -]?d\s+(?:models?|meshes|assets?))\s+(?:using|with|via|like|through|on)\s+(.+?)[?.!]*',target,re.I)
    if named_only and (_MODEL_ONLY.match(named_only[1]) or re.search(r'\b(?:model|engine|backend)\b',named_only[1],re.I)):
        return None
    if has_image and flat_cutout_request(target):return 'image-to-3d'
    lead = re.sub(r'^(?:(?:me|for me|a|an|the|this|that)\s+)+', '', target)
    # An image of a mesh is still an image request.
    if verb in {'draw', 'illustrate'} or re.match(r'(?:images?|pictures?|illustrations?|photos?)\b', lead) and not re.search(r'\binto\s+(?:a\s+)?3[ -]?d\b', lead):
        return 'image'
    if re.match(r'(?:video|animation|movie|short film)\b',lead):return 'video'
    if re.search(r'\b(?:3[ -]?d\s*(?:model|mesh|asset|object|figurine)?|mesh|text[ -]to[ -]3d)\b', target):
        reference = has_image or bool(re.search(r'\b(?:from|using|based on) (?:this|that|the|my|an?|attached) (?:reference |uploaded )?(?:image|picture|photo)\b', target))
        return 'image-to-3d' if reference else 'text-to-3d'
    if re.match(r'(?:song|music|instrumental|melody|soundtrack|beat|tune|piece of music)\b', lead):
        return 'music'
    if verb in {'say','read aloud'} or re.match(r'(?:speech|tts|voiceover|voice-over|voice (?:recording|clip)|text[ -]to[ -]speech|narration)\b', lead):
        return 'voice'
    return None


# A named refinement model is not a general-purpose mesh generator. Only
# explicit user creation/edit commands can enter this path. Keep these aliases
# tied to the shipped native routing, never infer capabilities from an LLM.
_TOOL_LEAD=re.compile(
    r'^\s*(?:(?:hey|hi)[,!\s]+)?(?:(?:can|could|would|will) you\s+|'
    r'(?:i want|i need|i would like) you to\s+|are you able to\s+)?'
    r'(?:please\s+)?(?:(?:actually|now)\s+)*(?P<verb>make|create|generate|'
    r'build|design|render|produce|model|turn|convert|transform|refine|texture|color|colour|paint|draw|illustrate|compose|synthesize)\b\s*(?P<body>.+)',re.I)
_TOOL_NEGATIVE=re.compile(r"\b(?:don't|do not|never|without actually|instead of)\s+(?:make|create|generate|build|design|render|produce|turn|convert|transform|refine|texture|color|colour|paint)\b",re.I)
_SOFTWARE_SUBJECT=re.compile(r'^(?:(?:me|for me|a|an|the)\s+)*(?:python|javascript|typescript|c\+\+|code|script|program|software|app|application|game|website|web app|plugin|extension|algorithm|tutorial|guide|instructions?|walkthrough|prompt|machine learning|language model|data model|database)\b',re.I)
_DIRECT11=re.compile(r'(?<![\w.])direct[\s_-]*3\s*d?\s*[-_ ]*(?:v(?:ersion)?\s*3\s*[-_ ]*)?1\s*[. ]\s*1(?![\w.])',re.I)
_PAINT21=re.compile(r'(?<![\w.])(?:(?:hunyuan\s*(?:3\s*d)?\s*(?:2\s*[. ]\s*1\s*)?)?paint)\s*[-_ ]*2\s*[. ]\s*1(?![\w.])',re.I)
_MESH_NAMED=re.compile(r'(?<!\w)(?:pix(?:al|el)\s*[-_ ]*3\s*d|trellis\s*[-_. ]*2|step\s*1\s*x\s*[-_ ]*3\s*d|direct\s*3\s*d(?:\s*[-_ ]*v\s*3)?|hunyuan\s*3\s*d)(?!\w)',re.I)
def _tool_command(text):
    if not isinstance(text,str) or len(text)>2000 or not text.strip() or text.lstrip().startswith(("'",'"','\x60','>')):return None
    if _TOOL_NEGATIVE.search(text) or '\n' in text.strip():return None
    hit=_TOOL_LEAD.fullmatch(text.strip())
    if not hit or _SOFTWARE_SUBJECT.match(hit['body']):return None
    if re.match(r'(?:(?:me|for me|a|an|the)\s+)*(?:steps?|instructions?|guide|prompt|example|tutorial)\b',hit['body'],re.I):return None
    return hit

def normalize_tool_request(text):
    """Conservative spelling/phrasing normalization for the actual studio routes."""
    text=canonical_creative_command(text)
    hit=_tool_command(text)
    if not hit:return text
    verb,body=hit['verb'],hit['body']
    clean=body.rstrip(' .!?')
    prefix=text[:hit.start('verb')].strip()
    polarity='?' if text.rstrip().endswith('?') else ''
    def formatted(v,b):return (prefix+' ' if prefix else '')+v+' '+b+polarity
    named_mesh=bool(_MESH_NAMED.search(clean) or _DIRECT11.search(clean) or _PAINT21.search(clean))
    # "turn this into a model with Pixal3D" has an explicit mesh identity.
    if named_mesh and verb.casefold() in {'turn','convert','transform','make'}:
        match=re.fullmatch(r'(?P<ref>this|that|it|(?:the |this |that |my |last |previous )?(?:image|picture|photo))\s+(?:into|to)\s+(?:an? |the )?model(?P<tail>\s+(?:using|with|via)\s+.+)',clean,re.I)
        if match:return formatted(verb,match['ref']+' into a 3D model'+match['tail'])
    # Already-canonical "3D model of" / "3D mesh of" stays unchanged.
    match=re.fullmatch(r'(?:(?:me|for me)\s+)?(?:an? |the )?(?:actual |real )?(?:model|mesh|object)\s+(?:of|showing|depicting|from|based on)\s+(.+)',clean,re.I)
    if match and (named_mesh or re.search(r'\b(?:car|vehicle|dragon|figurine|statue|robot|building|sculpture|character|toy|house|chair|table|animal|ship|spaceship|plane|castle|artifact|asset)\b',match[1],re.I)):
        return formatted('make','a 3D model of '+match[1])
    match=re.fullmatch(r'(?:(?:me|for me)\s+)?(?:an? |the )?3\s*[- ]?d\s+(.+)',clean,re.I)
    if match and not re.match(r'(?:model|mesh|object|asset)\b',match[1],re.I):
        return formatted('make','a 3D model of '+match[1])
    # Permit common image/media wording while preserving the requested engine.
    match=re.fullmatch(r'(?:(?:me|for me)\s+)?(?:an? |the )?(?:real |actual )?(?:image|picture|photo|artwork|illustration|video|animation|movie|music|song|instrumental|soundtrack|voiceover|voice|speech|narration)\s+(?:of|showing|depicting|about|saying|for|from)\s+(.+)',clean,re.I)
    if match and verb.casefold()=='produce':return formatted('generate',clean)
    if verb.casefold()=='design' and re.match(r'(?:(?:me|for me)\s+)?(?:an? |the )?(?:image|picture|video|song|music|3[ -]?d model)\b',clean,re.I):
        return formatted('create',clean)
    return text

def mesh_finish_request(text):
    """Return the requested mesh refinement / texture plan, not a guess."""
    hit=_tool_command(text)
    if not hit:return None
    body=hit['body'];verb=hit['verb'].casefold()
    d11=bool(_DIRECT11.search(body));paint=bool(_PAINT21.search(body))
    if not (d11 or paint):return None
    # The named engines must be specified as tools, not a subject of a picture,
    # comparison, example, code, or advice. Only recognize execution context.
    if not re.search(r'\b(?:using|with|via|and|then)\b',body,re.I):return None
    if re.match(r'(?:(?:me|for me)\s+)?(?:an? |the )?(?:image|picture|photo|video|illustration)\b',body,re.I) and not re.search(r'\b(?:into|as)\s+(?:a\s+)?3[- ]?d\b',body,re.I):return None
    if verb not in {'refine','texture','color','colour','paint'} and not re.search(r'\b(?:model|mesh|3\s*[- ]?d|object)\b',body,re.I):
        return None
    request=normalize_tool_request(text)
    nhit=_tool_command(request)
    clean=(nhit['body'] if nhit else body).rstrip(' .!?')
    # Removing the engine selections from the prompt avoids rendering model
    # names into an image. Only consume a tool suffix containing a known name.
    parts=list(re.finditer(r'\s+(?:using|with|via)\s+',clean,re.I))
    def tool_suffix(m):
        seg=clean[m.end():].strip()
        return bool(_DIRECT11.match(seg) or _PAINT21.match(seg) or _MESH_NAMED.match(seg))
    first=next((m for m in parts if tool_suffix(m)),None)
    subject=clean[:first.start()] if first else clean
    subject=re.sub(r'^(?:(?:me|for me|a|an|the)\s+)*3\s*[- ]?d\s+(?:model|mesh|object|asset)\s*(?:of|showing|depicting|from|based on)?\s*','',subject,flags=re.I)
    subject=re.sub(r'^(?:(?:me|for me|a|an|the)\s+)*(?:model|mesh|object)\s+(?:of|showing|depicting|from|based on)\s+','',subject,flags=re.I)
    if verb in {'refine','texture','paint','color','colour','turn','convert','transform'} or re.fullmatch(r'(?:it|this|that|the (?:model|mesh|image|picture)|(?:this|that) (?:model|mesh|image|picture))',subject,re.I):
        subject=''
    # A specifically selected base model must never be silently replaced.
    requested_base=None
    for segment in re.split(r'\s+(?:using|with|via|and|then)\s+',clean,flags=re.I)[1:]:
        if _DIRECT11.match(segment) or _PAINT21.match(segment):continue
        named=_MESH_NAMED.match(segment)
        if named:
            requested_base=named[0]+(re.match(r'\s+(?:GGUF|FP16)',segment[named.end():],re.I)[0] if re.match(r'\s+(?:GGUF|FP16)',segment[named.end():],re.I) else '')
            break
    return {'direct3d11':d11,'paint21':paint,'subject':subject.strip(' .!?')[:1400],'requested_base':requested_base}

def finish_preparation(api,plan,choices):
    """Build an explicit review for reference/coarse creation only.
       Alignment and model license approval are not assumed by Chat."""
    d11,paint=plan['direct3d11'],plan['paint21']
    names='Direct3D-V3 1.1'+(' + Hunyuan3D Paint 2.1' if paint else '') if d11 else 'Hunyuan3D Paint 2.1'
    notes=[f'{names} are selected.' if d11 and paint else f'{names} is selected.']
    if d11:
        notes.append('Direct3D-V3 1.1 refines an existing coarse GLB using an aligned front-view PNG. It does not generate a mesh directly from text.')
        getter=getattr(api,'direct3d11_setup_status',None)
        try:ready=bool(callable(getter) and getter().get('ready'))
        except (ValueError,RuntimeError,OSError,TypeError):ready=False
        if not ready:notes.append('Direct3D 1.1 setup is not ready on the PC. Set it up in Model Editing before refinement.')
    if paint:
        getter=getattr(api,'paint_status',None)
        try:status=getter() if callable(getter) else {}
        except (ValueError,RuntimeError,OSError,TypeError):status={}
        notes.append('Paint 2.1 needs the matching reference image and a static triangle GLB. Accept its terms explicitly in Model Editing before texturing.')
        if not status.get('ready'):notes.append('Connect the complete Paint 2.1 checkpoints and compatible WanGP runtime on the PC first.')
    notes.append('In Model Editing, confirm the coarse GLB and the aligned PNG, run Direct3D 1.1 refinement if requested, then run Paint 2.1 if requested. Chat will not guess alignment or accept terms for you.')
    if not plan['subject']:
        notes.append('Tell me what object to create if you do not already have the coarse GLB and reference image.')
        return ' '.join(notes),None
    from paint_windows import MESH_MODELS
    # Coarse generators here must be usable for a static mesh, rather than
    # Gaussian splats, a flat cutout, or an unresolved downloadable model.
    installed=[r for r in choices.get('mesh',[]) if r['id'] in MESH_MODELS and isinstance(r.get('name'),str)]
    images=choices.get('image',[])
    if not installed or not images:
        missing=('an installed image-generation model' if not images else '')+(' and ' if not images and not installed else '')+('an installed compatible static mesh generator' if not installed else '')
        notes.append('To prepare the coarse mesh and its reference, install '+missing+' in Manage Models, then ask again. No generation started.')
        return ' '.join(notes),None
    if plan.get('requested_base'):
        from creative_model_target import matches
        named=matches(plan['requested_base'],installed)
        if len(named)!=1:
            notes.append('The explicitly requested base model ('+plan['requested_base']+') is not installed, is incompatible, or needs an exact variant. Choose it in 3D Studio. No alternative model was selected.')
            return ' '.join(notes),None
        installed=named
    preferred=next((r for ident in ('pixal','trellis','pixal-gguf','trellis-gguf','hy3d21','hy3d20','step1x-3d','direct3d-v3') for r in installed if r['id']==ident),installed[0])
    img=images[0]
    prompt=('A single full object, front three-quarter reference view, neutral simple background, no text, '+plan['subject'])[:1950]
    notes.append(f'Preparation only: use {img["name"]} to generate the reference and {preferred["name"]} to generate the coarse mesh? This does not run Direct3D refinement or Paint. Review and approve this prerequisite first.')
    return ' '.join(notes),{'action':'text-to-3d','prompt':prompt,'mesh':preferred['id'],'image':img['id'],'mesh_name':preferred['name'],'preparation_only':True}

# Resolve only explicit references to ideas in this same conversation.
_ORDINALS=dict(zip('first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth'.split(),range(1,21)))
_NUMBERS=dict(zip('one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty'.split(),range(1,21)))
_STEP1X=re.compile(r'\bstep\s*(?:1\s*x\s*)?[- ]*3\s*d\b|\bstep\s*1\s*x\b',re.I)
_NUMBERED=re.compile(r'^\s*(?:#{1,6}\s+|[-*•]\s+)?(?:\*\*)?(\d{1,2})\s*[.)\]:-]\s*(?:\*\*\s*)?(.+?)\s*$')
_OFFER=re.compile(r'(?:representation|render|image|picture|model)\s+of\s+(?:this |the )?\*\*([^*\n]{3,100})\*\*\s*(?:concept|idea)?',re.I)
_STOP=set('a an the of that this it idea option one concept model design using image picture 3d please me'.split())

def _plain_idea(text):
    text=re.sub(r'\[([^\]\n]{1,180})\]\([^()\n]*\)',r'\1',str(text or ''))
    text=re.sub(r'(?i)https?://[^\s]+','',text)
    text=re.sub(r'^[#>\-*•]+\s*','',text.strip())
    return ' '.join(text.replace('**','').replace(chr(96),'').split()).strip(' -:;')

def _idea_title(line):
    match=re.match(r'^\s*\*\*([^*\n]{2,110})\*\*',line)
    if match:return _plain_idea(match[1])
    return _plain_idea(re.split(r'\s+[—–-]\s+|(?<=\w):(?=\s)|[.?!](?=\s)',line,maxsplit=1)[0])[:92]

def _idea_answer(text):
    rows={};current=None
    raw=str(text or '')[:10000]
    for line in raw.splitlines():
        match=_NUMBERED.match(line)
        if match:
            n=int(match[1]);title=_idea_title(match[2]);detail=_plain_idea(match[2])
        elif line.lstrip().startswith('|'):
            cols=[_plain_idea(x) for x in line.strip().strip('|').split('|')]
            if len(cols)<2 or not re.fullmatch(r'#?\d{1,2}',cols[0]):continue
            n=int(cols[0].lstrip('#'));title=cols[1][:92];detail=' — '.join(cols[1:])
        else:
            if current and line.strip() and not re.match(r'^\s*(?:#{1,6}\s|Would you like|Which one|Let me know|If you want)',line,re.I):
                current['description']=(current['description']+' '+_plain_idea(line))[:1250]
            continue
        if title and 0<n<=50:
            current=rows.setdefault(n,{'n':n,'title':title,'description':detail[:1250]})
    matches=list(_OFFER.finditer(raw))
    if not matches:
        headings=[m for m in re.finditer(r'(?im)^\s*#{2,4}\s+(?:\*\*)?([^\n*:]{4,90})(?:\*\*)?\s*$',raw)
                  if not re.match(r'(?i)(overview|summary|steps?|materials?|final details|lighting|concept breakdown|next steps)$',m[1].strip())]
        if len(headings)==1 and len(rows)<2:matches=headings
    single=None
    if matches:
        name=_plain_idea(matches[-1][1]).strip('“”"')
        description=' '.join(_plain_idea(line) for line in raw.splitlines()
          if not re.match(r'^\s*(?:Would you like|Which one|Let me know|If you want|Do you want)',line,re.I))[:1500]
        if name and len(description)>len(name)+20:
            single={'n':0,'title':name,'description':description}
    return list(rows.values()) if len(rows)>=2 else [],single

def creative_idea_groups(history):
    groups=[]
    for i in range(len(history)-1,max(-1,len(history)-17),-1):
        row=history[i]
        if row.get('role')!='assistant' or row.get('artifact') or row.get('creation'):continue
        items,single=_idea_answer(row.get('content'))
        if not items and not single:continue
        earlier=history[i-1] if i else {}
        original=_plain_idea(earlier.get('content'))[:420] if earlier.get('role')=='user' else ''
        request=original if re.search(r'\b(?:colors?|colour|print|filament|styles?|materials?|background|gradient|without|with|low.poly|pbr)\b',original,re.I) else ''
        groups.append({'items':items,'single':single,'request':request})
        if len(groups)>=3:break
    return groups

def _creative_subject(text,forced=False):
    s=_STEP1X.sub('',str(text or ''))
    s=' '.join(re.sub(r'\b(?:using|with|in|on)\s*(?=of\b|from\b|based on\b|$)','',s,flags=re.I).split())
    ask=re.match(r'^(?:(?:can you|could you|would you|please|i want you to|i need you to)\s+)*(?:make|create|generate|draw|render|model|build|turn|convert|design)\s+(?:me\s+)?',s,re.I)
    if not ask and not forced:return ''
    if ask:s=s[ask.end():]
    s=re.sub(r'^(?:an?|the)\s+','',s,flags=re.I)
    s=re.sub(r'^(?:images?|pictures?|illustrations?|photos?|3\s*[- ]?d\s*(?:models?|meshes|assets?|objects?)?|render|mesh)\b\s*','',s,flags=re.I)
    return re.sub(r'^(?:of|from|based on)\s+','',s,flags=re.I).strip(' .!?')[:500]

def _idea_score(subject,title):
    from difflib import SequenceMatcher
    def terms(s):return [w for w in re.findall(r'[a-z]+',s.lower()) if len(w)>2 and w not in _STOP]
    a,b=terms(subject),terms(title)
    if not a or not b or len(a)>6:return 0
    matches=sum(1 for x in a if any(x==y or len(x)>=5 and len(y)>=5 and SequenceMatcher(None,x,y).ratio()>=.79 for y in b))
    return ((25 if a==b else 0)+matches*5+len(a)/len(b)) if matches==len(a) else 0

def resolve_creative_reference(text,groups,forced=False):
    subject=_creative_subject(text,forced)
    if not subject or re.search(r'\b(?:literal|typography|numeral|digit|standalone number)\b',subject,re.I):return None,''
    parts=re.split(r'\s*(?:,?\s+but\s+|,\s+(?=make|change|keep|add|remove)|\s+(?=with\s+(?:a\s+)?(?:new|different)\b))',subject,maxsplit=1,flags=re.I)
    target=re.sub(r'\s+(?:as|in|into)\s+(?:an?\s+)?3[ -]?d(?:\s+(?:model|mesh|asset))?$', '',parts[0],flags=re.I).strip()
    change=parts[1].strip() if len(parts)>1 else ''
    digit=re.fullmatch(r'(?:the\s+)?(?:number\s+|#\s*|option\s+|idea\s+|item\s+|pick\s+)?([0-9]{1,2})(?:st|nd|rd|th)?(?:\s+(?:one|option|idea|item|from (?:the|your) list))?',target,re.I)
    named=re.fullmatch(r'(?:the\s+)?(?:(number|option|idea|item)\s+)?([a-z]+)(?:\s+(?:one|option|idea|item|from (?:the|your) list))?',target,re.I)
    n=int(digit[1]) if digit else (_ORDINALS.get(named[2].lower()) or (_NUMBERS.get(named[2].lower()) if named[1] else None)) if named else None
    if n is not None:
        group=next((x for x in groups if x['items']),None)
        if group:
            idea=next((x for x in group['items'] if x['n']==n),None)
            if idea:return {**idea,'request':group['request'],'change':change},''
            return None,f"I don’t see idea {n} in the latest list. Available numbers: "+', '.join(str(x['n']) for x in group['items'][:12])+'.'
        if re.search(r'[#]|\b(?:number|option|idea|item|from the list)\b',target,re.I):return None,'Which idea list do you mean? Paste its title or description.'
        return None,''
    if re.search(r'\b(?:make a new|new design|from scratch|ignore the previous|not the previous)\b',text,re.I):return None,''
    if not re.match(r'(?i)^(?:the|that|this|your|our|earlier|previous)\b',target) and not re.search(r'(?i)\b(?:one|concept|from (?:your|the) list)\b',target) and not forced and (bool(re.match(r'(?i)^(?:a|an)\s+',target)) or len(re.findall(r'[a-z]+',target,re.I))>3):return None,''
    for group in groups:
        items=[*group['items'],*([group['single']] if group.get('single') else [])]
        matches=sorted(((_idea_score(target,x['title']),i,x) for i,x in enumerate(items)),reverse=True)
        if not matches or not matches[0][0]:continue
        best=matches[0]
        if len(matches)>1 and matches[1][0]==best[0]:
            return None,'Which one: '+', '.join(x['title'] for score,_,x in matches if score==best[0])+'?'
        return {**best[2],'request':group['request'],'change':change},''
    return None,''

def previous_visual_design(text,history):
    target=_creative_subject(text,forced=True).strip()
    if re.fullmatch(r'(?:make|turn|convert|transform)\s+(?:(?:it|this|that)\s+)?into\s+(?:an?\s+)?(?:image|picture|photo)',text.strip().rstrip('.!?'),re.I):target='it'
    if not re.fullmatch(r'(?:that|it|this|that one|that design|the previous design)',target,re.I):
        return None,''
    last=next((row for row in reversed(history) if row.get('role')=='assistant'),{})
    if last.get('artifact') or last.get('creation'):
        return None,'Which design should I use? Name the idea or attach the reference.'
    content=str(last.get('content',''))[:4500]
    items,single=_idea_answer(content)
    if len(items)>1:
        return None,'Which design do you mean: '+', '.join(row['title'] for row in items[:6])+'?'
    if single:return {**single,'request':'','change':''},''
    prior=next((row for row in reversed(history) if row.get('role')=='user'),{})
    previous=str(prior.get('content',''))
    if len(content.strip())>=54 and (re.search(r'\b(?:describ\w*|design|idea|concept|look like)\b',previous,re.I) or
                                    _VISUAL_DETAIL.search(content)):
        details=' '.join(_plain_idea(line) for line in content.splitlines()
                         if not re.match(r'^\s*(?:Would you like|Which one|Let me know)',line,re.I))
        if len(details)>42:
            return {'title':_idea_title(content.splitlines()[0])[:80] or 'the previous design',
                    'description':details[:1350],'request':'','change':''},''
    return None,'Which design should I use? Name the idea or attach the reference.'


def select_chat_image(history,text):
    # Select an actual same-thread successful image, never a path typed in chat.
    rows=[(i,(turn.get('artifact') or {}).get('url')) for i,turn in enumerate(history)
          if (turn.get('artifact') or {}).get('kind')=='Image' and (turn.get('artifact') or {}).get('url')]
    if not rows:return None,False
    last_assistant=max((i for i,turn in enumerate(history) if turn.get('role')=='assistant'),default=-1)
    if rows[-1][0]==last_assistant or re.search(r'\b(?:last|latest|most recent) (?:generated )?(?:image|picture|photo)\b',text,re.I):
        return rows[-1][1],False
    unique=list(dict.fromkeys(path for _,path in rows))
    return (unique[0],False) if len(unique)==1 else (None,True)


def creative_review_text(creation):
    """Show the concrete engine input when a language model is not used."""
    action=creation['action']
    label={'image':'Image','text-to-3d':'3D model','image-to-3d':'Image-to-3D'}[action]
    prompt=' '.join(str(creation.get('prompt','')).split())
    if not prompt:
        return f'{label} review. Use the selected reference and choose a model.'
    subject=creation.get('resolved_idea')
    if subject:
        return f'{label} review for {subject}: {prompt[:520]}'+('…' if len(prompt)>520 else '')
    return f'{label} review: {prompt[:520]}'+('…' if len(prompt)>520 else '')


def creative_reference_prompt(idea,action):
    label='3D model' if action in ('text-to-3d','image-to-3d') else 'image'
    prompt=f"{label} of {idea['title']}. Selected design: {idea['description'][:1350]}."
    if idea.get('request'):prompt+=f" Original design requirements: {idea['request'][:300]}."
    suffix=f" Latest changes take priority: {idea['change'][:250]}." if idea.get('change') else ''
    return prompt[:1980-len(suffix)].rstrip()+suffix

# A capability question leaves a pending invitation, not permission to treat
# the next conversational utterance as a tool prompt.
_MODEL_ONLY = re.compile(
    r'^(?:meta\s+)?(?:muse\s+)?(?:glimmer|llama|muse)\b|^(?:qwen|gemma|ollama|flux|sdxl|stable\s+diffusion|'
    r'step\s*1\s*x|trellis|gpt|claude|chatgpt|midjourney|dall[ -]?e)(?:\b|[\d.])',re.I)
_FOLLOWUP_TALK = re.compile(
    r"^(?:(?:but|and|well|so)\s+)*(?:no|cancel|never mind|thanks?|actually|can|could|should|would|will|"
    r"does|do you|do i|how|what|which|why|is|are|tell me|i mean|just asking|use|using|via|with|"
    r"like\s+(?!an?\s|my\s|our\s)|similar to\s+(?!an?\s|my\s|our\s))\b",re.I)
_VISUAL_DETAIL = re.compile(
    r'\b(?:in|on|under|above|overlooking|standing|flying|wearing|beside|inside|surrounded by|'
    r'with|at sunset|on a|cinematic|photorealistic|watercolor|background|lighting|low[ -]poly)\b', re.I)


def creative_description_followup(text, groups=()):
    """Return a prompt only for a clear answer to a request for a subject."""
    prompt=' '.join(str(text or '').split()).strip()
    if not prompt or '?' in prompt or _FOLLOWUP_TALK.match(prompt):
        return ''
    prompt=re.sub(r'^(?:like|similar to)\s+(?=(?:a|an|my|our)\s+)', '',prompt,flags=re.I)
    lead=re.sub(r'^(?:(?:of|a|an|the|my|our)\s+)+','',prompt,flags=re.I)
    if not lead or _MODEL_ONLY.match(lead) or re.search(r'\b(?:models?|engines?|backends?|quantizations?|versions?)\s*(?:like|named|called|by|v?\d)',lead,re.I):
        return ''
    idea,question=resolve_creative_reference(prompt,groups,forced=True)
    if idea or question:
        return prompt
    if re.match(r'^(?:of\s+|(?:a|an|my|our)\s+|(?:portrait|scene|illustration|photograph|concept art)\s+(?:of|showing)\s+)',prompt,re.I):
        return '' if re.fullmatch(r'(?:model|image|picture|photo|example|thing|anything|similar one|different one|new one|another one|same one|yes|no)',lead,re.I) else prompt
    # Omit articles only when real visual details are present, rather than
    # assuming a bare phrase (e.g. a model name) describes an image.
    if len(re.findall(r'\b\w+\b',prompt))>=4 and _VISUAL_DETAIL.search(prompt):
        return prompt
    return ''

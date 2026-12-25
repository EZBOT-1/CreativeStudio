"""Deterministic phone-user consent and active-chat context for real image jobs.

A local text model is never asked to execute an explicit image request. This
layer recognizes only complete generation commands and the supported polite
forms; it neither interprets arbitrary assistant instructions nor searches past
conversations. The Image Studio dispatcher remains the authority on models,
jobs, artifacts and failures.
"""
import re
import time

_ACTION=r'(?:generate|make|draw|create|render|illustrate|produce)'
_IMAGE=r'(?:(?:me|for me) )?(?:an? |the )?(?:(?:actual|real|proper|visual) )?(?:image|picture|photo|illustration|artwork)'
_REFERENCE=r'(?:it|this|that|(?:this|that|the|your) (?:idea|suggestion|concept|image description|description|design|response|answer|prompt|message)(?: above)?|(?:(?:the|your|this|that) )?(?:previous|last|above|current|generated) (?:idea|suggestion|concept|image description|description|design|response|answer|prompt|message)|the above|(?:(?:this|that|the) (?:thing|idea|concept|design|image description|description) (?:that )?)?(?:what )?(?:you|it|the ai|the chat|creative studio(?: ai)?) (?:just |previously |earlier )?(?:said|says|wrote|writes|described|describes|suggested|came up with|told me|gave me)(?: (?:just now|earlier|before|above))?|what (?:you|it|the ai|the chat|creative studio(?: ai)?) (?:just |previously )?(?:said|says|wrote|writes|described|describes|suggested|came up with|told me|gave me)(?: (?:just now|earlier|before|above))?)'
_CONTEXT_WORD=re.compile(_REFERENCE,re.I)
_REQUEST=re.compile(r'(?:(?:hey|hi)[, ]+)?(?:(?P<polite>can|could|would|will) you\s+|(?:i (?:want|need|would like) you to|are you able to)\s+)?(?:please\s+)?(?P<command>.+)',re.I)
_GENERATE=re.compile(rf'{_ACTION} {_IMAGE}(?: (?:of|for|from|showing|depicting|based on) (?P<subject>.+))?',re.I)
_CONVERT=re.compile(rf'(?:turn|convert|make|transform) (?P<subject>{_REFERENCE}) (?:into|to) {_IMAGE}(?: for me)?',re.I)
_BACKGROUND=re.compile(r'(?:(?:remove|erase|delete|cut out|isolate) (?:the |this |that |its )?background(?: (?:from|of|in|behind) (?:(?:the |this |that |my |last |previous )?(?:image|photo|picture|artwork)|it|this|that|(?:(?:the|this|that) )?(?:last|previous) (?:image|photo|picture)))?|make (?:it|this|that|(?:the|this|that) (?:image|picture|photo)) (?:background )?transparent|remove (?:the )?background (?:on|using)(?: the)? cpu)(?: (?:for me|please))?',re.I)
_ELLIPTICAL=re.compile(rf'(?:turn|convert|make|transform) (?:into|to) {_IMAGE}(?: for me)?',re.I)
_DRAW=re.compile(rf'(?:draw|illustrate) (?P<subject>{_REFERENCE})(?: for me)?',re.I)
_CAPABILITY=re.compile(r'(?:(?:can|could|would|will) (?:you|creative studio|this app)|does (?:this app|creative studio)) (?:actually )?(?:generate|make|draw|create|render|support) (?:real |actual )?(?:images?|pictures?|photos?|illustrations?|image generation)(?: for me)?',re.I)
_YES=re.compile(r'(?:yes|yeah|yep|yup|sure)(?:[, ]+(?:please|go ahead|do it|make it|generate it|start(?: it)?))?|go ahead|do it|start generation',re.I)
_NEGATIVE=re.compile(r'\b(?:don.t|do not|never|without actually|instead of)\s+(?:make|create|generate|draw|turn|convert|transform|render|illustrate|produce)\b',re.I)
_UNSPECIFIED=re.compile(r'(?:(?:the |this |that |your )?(?:one|thing|option|idea|description|concept)|(?:the )?(?:first|second|third|fourth|last|next|other|\d+)(?: (?:one|idea|option|concept))?|(?:number|option|idea) \d+|something|anything|nothing)',re.I)
_META_SUBJECT=re.compile(r'^(?:what|how|why|whether|if|which)\b',re.I)
_MULTI_REQUEST=re.compile(r'\b(?:list (?:of )?(?:\w+ ){0,3}(?:ideas|options|concepts|designs)|(?:give|suggest|show|think of|come up with) (?:me )?(?:\d+|two|three|four|five|several|multiple|some|different) (?:\w+ ){0,3}(?:ideas|options|concepts|designs)|choose between|compare)\b',re.I)
_MULTI_RESPONSE=re.compile(r'\b(?:which (?:one|idea|concept|design|option)|choose (?:one|an option|between)|pick (?:one|your favorite|an option)|any of (?:these|them)|which do you prefer)\b',re.I)
_NUMBERED=re.compile(r'(?m)^\s*(?:[*#-]+\s+)?(?:\*\*)?\d{1,2}[.)]\s+')
_CHOICE_HEADER=re.compile(r'(?mi)^\s*(?:[*#-]+\s+)?(?:\*\*)?(?:option|idea|concept|design)\s+\d+\b')
_VISUAL_REQUEST=re.compile(r'\b(?:visual|image|picture|photo|illustration|artwork|art|design|concept|character|creature|vehicle|car|bugatti|phoenix|landscape|cityscape|environment|scene|architecture|logo|poster|wallpaper|colors?|colours?|aesthetic|style|draw|render|portrait|sculpture|model|outfit|costume|building|robot|dragon|sword|bird)\b',re.I)
_VISUAL_DETAIL=re.compile(r'\b(?:visual|image description|scene|background|foreground|palette|lighting|colors?|colours?|holographic|neon|blue|golden|red|green|black|white|purple|copper|silver|sleek|futuristic|cyberpunk|cinematic|detailed|metallic|glowing|glow|bright|dark|shadow|shadows|texture|textured|treads|wheel|wheels|feathers|telescope|frost|feather|mountains?|landscape|architecture|wings?|clouds?|car|vehicle|bugatti|phoenix|bird|robot|city|street|portrait|material|materials|shape|silhouette|pattern|patterns|wooden|ceramic|steel|dramatic|aerodynamic)\b',re.I)
_META_ONLY=re.compile(r'^(?:yes|sure|okay|ok|all right|great|sounds good|i can help|i cannot|i can.t|i don.t|i am unable|as an? ai|sorry|please provide|tell me|i need|to (?:make|create|generate|render) (?:an? )?(?:image|picture))\b',re.I)
_NON_VISUAL=re.compile(r'\b(?:password|passcode|authtoken|access token|api key|sign.in code|private key|secret key|pairing code|credit card)\b',re.I)
_INSTRUCTIONS=re.compile(r'(?mi)^\s*(?:#{1,6}\s*|[-*]\s*)?(?:step\s+\d+|steps to|instructions|how to (?:make|create|generate)|installation|install the model|run this command|open the .* (?:menu|tab)|select the .* (?:model|file))\b')
_TRAILER=re.compile(r'^(?:ready to (?:create|generate)|would you like|do you want(?: me)?|want me to|let me know|if you want|which (?:one|option|idea)|you can use(?: this)? (?:prompt|description))\b',re.I)
_LEADIN=re.compile(r'^(?:here(?: is| are|.s)|sure[,!: ]|of course[,!: ]|absolutely[,!: ]|i (?:can help|can.t|cannot|can not)|as an? ai|sorry[,!: ])',re.I)
_EXAMPLE=re.compile(r'^(?:example|sample) (?:image |art |visual )?(?:description|prompt)(?:\b|$)',re.I)
_MAX_PROMPT=1950


def rows(state):
    return [(x.get('role'),x.get('content')) for x in state.get('messages',[]) if isinstance(x,dict)]


def _plain(line):
    """Keep visual words, remove decorative Markdown/emoji/URLs from the prompt."""
    line=re.sub(r'\[([^\]\n]{1,180})\]\([^()\n]*\)',r'\1',line)
    line=re.sub(r'https?://\S+','',line,flags=re.I)
    line=re.sub(r'^[\s#>*_~\-•\U0001F000-\U0001FAFF\u2600-\u27bf]+','',line)
    line=re.sub(r'^\d{1,2}[.)]\s+','',line)
    return ' '.join(line.replace('**','').replace('__','').replace(chr(96),'').split()).strip(' "“”')


def _clip_words(text,size):
    if len(text)<=size:return text
    return text[:size+1].rsplit(' ',1)[0].rstrip(' ,;:-') or text[:size]


def _description(text):
    # Remove nonvisual boilerplate and follow-up offers. If a long answer also
    # has a ready-to-use example, the earlier full details take priority over
    # redundant prose. Keep any *additional* section from the whole answer.
    result=[]
    example=[]
    in_example=False
    for raw in text[:16000].splitlines():
        line=_plain(raw)
        if not line:continue
        if _TRAILER.match(line):break
        if _EXAMPLE.match(line):
            in_example=True
            continue
        if not result and not example and _LEADIN.match(line):
            # Some models put the entire visual sentence on the same line as
            # "Here's the description:". Keep the content after the colon.
            if ':' in line:
                line=line.split(':',1)[1].strip()
                if not line or not _VISUAL_DETAIL.search(line):continue
            else:
                line=re.sub(r'^(?:here(?: is|.s)|sure[,!: ]|of course[,!: ]|absolutely[,!: ])\s*','',line,flags=re.I).strip()
                if len(set(x.casefold() for x in _VISUAL_DETAIL.findall(line)))<2 or _META_ONLY.match(line):continue
        (example if in_example else result).append(line)
    details=' '.join(result)
    if len(details)>40 and len(set(x.casefold() for x in _VISUAL_DETAIL.findall(details)))>=3:
        parts=result
    else:
        parts=result+example
    text=' '.join(parts)
    if len(text)<=_MAX_PROMPT:return text
    # The backend enforces 2,000 characters. Preserve coverage of the entire
    # structured response, not merely its first paragraph: share the budget
    # proportionally between sections, maintaining whole words.
    if len(parts)>1:
        factor=(_MAX_PROMPT-(len(parts)-1))/max(sum(map(len,parts)),1)
        text=' '.join(_clip_words(part,max(1,int(len(part)*factor))) for part in parts)
        if len(text)<=_MAX_PROMPT:return text
    # Single unstructured long response: keep the exact leading and ending
    # visual language rather than silently dropping all of the last details.
    head=_clip_words(text,1450)
    tail=text[-(_MAX_PROMPT-len(head)-3):].partition(' ')[2]
    return (head+' '+tail)[:_MAX_PROMPT].strip()


class PhoneImageIntent:
    def __init__(self):
        self.reset()
    def reset(self):
        self.session=None
        self.prior=None
        self.pending=None
        self.note=''
        self.active_model=''
        self.pending_model=None
        self.confirmed_model=None
        self.cancel_requested=False
        self.pending_background=None
        self.pending_named=False
        self.confirmed_named=False
        self.pending_mesh=None
        self.pending_media=None
        self.pending_resize=None
        self.pending_image_edit=None
    def sync(self,session):
        if self.session!=session:
            self.reset()
            self.session=session
    def accepted_chat(self, text, baseline, result):
        # Only for checking a just-accepted turn against the actual history.
        # Never treat a failed or merely submitted request as a visual prompt.
        if isinstance(result,dict) and result.get('error'):return
        self.prior=(text,baseline)

    def _context(self,state):
        # The server supplies only the active phone conversation. Take its
        # last completed pair, including persisted phone chats after reconnect;
        # never search older turns or desktop chats for an image idea.
        messages=[x for x in state.get('messages',[]) if isinstance(x,dict)]
        if len(messages)<2:return ''
        user,assistant=messages[-2:]
        if user.get('role')!='user' or assistant.get('role')!='assistant':return ''
        if assistant.get('artifact') or assistant.get('creation') or assistant.get('offer'):return ''
        question=user.get('content')
        answer=assistant.get('content')
        if not isinstance(question,str) or not isinstance(answer,str):return ''
        if not question.strip() or not answer.strip():return ''
        if self.prior is not None:
            submitted,base=self.prior
            now=rows(state)
            # Reject stale context if the accepted turn hasn't appended its
            # own completed assistant answer (failed/cancelled/incomplete).
            if now==base or now[-2][1]!=submitted:return ''
        if _NON_VISUAL.search(question) or _NON_VISUAL.search(answer):return ''
        if _INSTRUCTIONS.search(answer):return ''
        if re.search(r'(?i)^\s*(?:what|which|why|how|does|can)\b.{0,90}\b(?:model|engine|backend|installation|settings|software|license|pricing|requirements)\b',question) and not re.search(r'\b(?:visual|image) description\b',answer,re.I):return ''
        if _MULTI_REQUEST.search(question) or (len(_NUMBERED.findall(answer))>1 and re.search(r'\b(?:ideas|options|concepts|designs)\b',question,re.I)) or len(_CHOICE_HEADER.findall(answer))>1 or (_MULTI_RESPONSE.search(answer) and (len(_NUMBERED.findall(answer))>1 or len(_CHOICE_HEADER.findall(answer))>1 or re.search(r'\b(?:ideas|options|concepts|designs)\b',answer,re.I))):return ''
        # It must look like a coherent creative description, not an answer
        # containing a single incidental visual noun or a generic offer.
        description=_description(answer)
        if len(description)<25 or _META_ONLY.match(description):return ''
        details=set(x.casefold() for x in _VISUAL_DETAIL.findall(description))
        if len(details)<2:return ''
        if not (_VISUAL_REQUEST.search(question) or len(details)>=4 or re.search(r'\b(?:image|visual) description\b',answer,re.I)):return ''
        return description

    def background(self,text,state):
        if not isinstance(text,str) or len(text)>2000:
            self.pending_background=None
            return None
        clean=' '.join(text.replace('’',"'").split()).strip(' ?!.')
        if _YES.fullmatch(clean):
            pending,self.pending_background=self.pending_background,None
            if not pending:return None
            if time.monotonic()>pending[0]:return ('note','That background removal confirmation expired. Ask again.')
            recent=self._latest_image(state)
            if recent!=pending[1]:return ('note','The selected phone image has changed. Choose the image again.')
            return ('background',recent)
        self.pending_background=None
        if _NEGATIVE.search(clean) or re.search(r"\b(?:don.t|do not|never)\s+(?:remove|erase|delete|cut out|make)\b",clean,re.I):return None
        request=_REQUEST.fullmatch(clean)
        if request is None:return None
        command=re.sub(r'^(?:actually\s+|now\s+)+','',request['command'],flags=re.I)
        if not _BACKGROUND.fullmatch(command):return None
        self.pending=None;self.pending_model=None
        image=self._latest_image(state)
        if not image:return ('note','Choose an image in Image Editing, then use Remove plain background (CPU). The original is preserved.')
        if request['polite'] or text.strip().endswith('?') or re.match(r'are you able to\b',clean,re.I):
            self.pending_background=(time.monotonic()+120,image)
            return ('note','Remove the last image’s plain background on the CPU and save a new copy? Reply yes to start. Complex backgrounds may need a dedicated model.')
        return ('background',image)

    @staticmethod
    def _latest_image(state,allow_older=False):
        # Deliberately only the active phone transcript's newest assistant
        # image. Never accept a client-supplied file URL or scan old chats.
        for row in reversed(state.get('messages',[])):
            if not isinstance(row,dict) or row.get('role')!='assistant':continue
            asset=row.get('artifact')
            if not isinstance(asset,dict) or asset.get('kind')!='Image':
                if allow_older:continue
                return None
            url=asset.get('url')
            if isinstance(url,str) and url.startswith('generated/'):return url
            return None
        return None

    def mesh_request(self,text,state):
        if not isinstance(text,str) or len(text)>2000:
            self.pending_mesh=None
            return None
        from chat_intent import normalize_tool_request
        text=normalize_tool_request(text)
        clean=' '.join(text.split()).rstrip(' ?!.')
        if _YES.fullmatch(clean):
            pending,self.pending_mesh=self.pending_mesh,None
            if not pending:return None
            if time.monotonic()>pending[0]:return ('note','That 3D confirmation expired. Ask again.')
            if rows(state)!=pending[1]:return ('note','The current phone chat has changed. Ask again.')
            return ('launch',pending[2])
        self.pending_mesh=None
        if _NEGATIVE.search(clean):return None
        req=_REQUEST.fullmatch(clean)
        if not req:return None
        command=re.sub(r'^(?:actually\s+|now\s+)+','',req['command'],flags=re.I)
        model=r'(?:an? |the )?(?:actual |real )?3[- ]?d (?:model|mesh|object|asset)'
        convert=re.fullmatch(rf'(?:turn|convert|make|transform)(?: (?P<subject>{_REFERENCE}|(?:(?:the|this|that|last|previous|latest|same|generated) )*(?:image|picture|photo)))? (?:into|to) {model}(?: for me)?',command,re.I)
        create=re.fullmatch(rf'(?:make|create|generate|build|render|produce) (?:me )?{model}(?: (?:of|from|showing|based on) (?P<subject>.+))?',command,re.I)
        match=convert or create
        if not match:return None
        subject=match['subject']
        reference=not subject or _CONTEXT_WORD.fullmatch(subject) or re.fullmatch(r'(?:(?:the|this|that|last|previous|latest|same|generated) )*(?:image|picture|photo)',subject,re.I)
        previous=self._latest_image(state,allow_older=bool(subject and re.search(r'\b(?:last|latest|previous|same|generated)\b',subject,re.I))) if reference else None
        prompt='Create a 3D model from the selected image.' if previous else (self._context(state) if reference else subject)
        if not prompt:return ('note','Choose an image in 3D Studio, or tell me what kind of 3D model to create.')
        return ('review',{'action':'image-to-3d' if previous else 'text-to-3d','prompt':prompt,'reference':previous})
        
    def check(self,text,state,explicit_image=False):
        self.note=''
        self.active_model=''
        self.confirmed_model=None
        self.confirmed_named=False
        self.cancel_requested=False
        if not isinstance(text,str) or len(text)>2000:
            self.pending=None
            self.pending_model=None
            return ('note','Enter an image prompt of up to 2,000 characters.') if explicit_image else None
        from chat_intent import normalize_tool_request
        text=normalize_tool_request(text)
        phrase=' '.join(text.replace('’',"'").split()).strip()
        clean=phrase.rstrip(' ?!.')
        if _YES.fullmatch(clean):
            pending,self.pending=self.pending,None
            self.confirmed_model,self.pending_model=self.pending_model,None
            self.confirmed_named,self.pending_named=self.pending_named,False
            if pending is None:return ('note','There is no image pending confirmation. Enter what the image should show.') if explicit_image else None
            if time.monotonic()>pending[0]:return ('note','That image confirmation expired. Ask again with the image idea.')
            return ('launch',pending[1])
        self.pending=None
        self.pending_model=None
        self.pending_named=False
        if _NEGATIVE.search(clean):return ('note','Image mode is selected. Choose Auto Chat for a conversation, or enter an image description.') if explicit_image else None
        matched=_REQUEST.fullmatch(clean)
        command=matched['command'] if matched else ''
        command=re.sub(r'^(?:actually\s+|now\s+)+','',command,flags=re.I)
        # A trailing "please" is politeness, not part of the image subject.
        command=re.sub(r'[, ]+please$','',command,flags=re.I)
        intent=_GENERATE.fullmatch(command) or _CONVERT.fullmatch(command) or _DRAW.fullmatch(command)
        capability=bool(_CAPABILITY.fullmatch(clean))
        elliptical=bool(_ELLIPTICAL.fullmatch(command))
        if not intent and not capability and not elliptical and not explicit_image:return None
        supplied=intent['subject'] if intent else None
        if explicit_image and not (intent or capability or elliptical):
            if re.match(r'^(?:(?:please|can you|could you|would you)\s+)?(?:what|how|why|which|when|where|explain|describe how|tell me how|can|could|does|do)\b',clean,re.I):
                return ('note','Image mode is selected. Choose Auto Chat for questions, or enter a visual description.')
            supplied=clean

        if supplied and supplied.casefold()=='me' and command.casefold().endswith(' for me'):supplied=None
        if supplied and (re.search(r'\?\s*\w',supplied) or _META_SUBJECT.match(supplied) and not _CONTEXT_WORD.fullmatch(supplied)):
            return ('note','Tell me what you want the image to show or which previous idea to use.')
        if supplied and _UNSPECIFIED.fullmatch(supplied) and not _CONTEXT_WORD.fullmatch(supplied):
            return ('note','Tell me which idea the image should show. You can name or paste the description.')
        referential=not supplied or bool(_CONTEXT_WORD.fullmatch(supplied))
        prompt=self._context(state) if referential else supplied.strip()
        if not prompt:
            return ('note','The phone can generate images with a compatible model installed on your PC. Tell me what you want the image to show, or name or paste the particular idea.')
        if capability or phrase.endswith('?') or (matched and matched['polite']) or re.match(r'are you able to\b',clean,re.I):
            self.pending=(time.monotonic()+120,prompt)
            return ('note','Use Image Studio to make an image from that idea? Reply yes to start.')
        return ('launch',prompt)



def cancel_owned_phone_record(queue,record,*,request_interrupt=True):
    """Cancel only the exact creative queue record attached to this phone chat.

    A section name isn't ownership: an older phone image may have finished
    before a new desktop image using that same section starts. Never cancel
    that new job (nor a catalog install or another chat). Workers use their
    own cancellation event; ComfyUI is interrupted only when the very same
    record still owns the sole engine prompt, without other queued work.
    """
    import threading
    with queue.condition:
        if not record or not any(row is record for row in queue.records) or record['status'] not in ('queued','running'):
            return 'No creative task is running.'
        event=record['event']
        event.set()
        for pending in list(queue.pending):
            if pending is record:
                queue.pending.remove(pending)
                record['state'].update(running=False,queued=False,message='Queued phone task canceled.',finished_at=time.time())
                record['state']=dict(record['state'])
                record['status']='canceled'
                return 'Queued phone task canceled.'
        state=record['state']
        state['message']='Canceling phone task.'
        ident=state.get('prompt_id')
        port=state.get('port',8188)
    if request_interrupt and ident and port in (8188,8190):
        def interrupt():
            import requests
            try:
                def owned():
                    return (queue.active is record and record['status']=='running' and record['state'] is state
                            and state.get('prompt_id')==ident and event.is_set())
                with queue.condition:
                    if not owned():return
                origin=f'http://127.0.0.1:{port}'
                # Delete is prompt-specific. Unlike /interrupt it cannot
                # affect any newly queued or unrelated external prompt.
                requests.post(origin+'/queue',json={'delete':[ident]},timeout=2)
                q=requests.get(origin+'/queue',timeout=2).json()
                running=q.get('queue_running',[])
                with queue.condition:
                    if not owned() or len(running)!=1 or running[0][1]!=ident or q.get('queue_pending'):return
                    requests.post(origin+'/interrupt',json={},timeout=2)
            except (requests.RequestException,ValueError,IndexError,TypeError,AttributeError):pass
        threading.Thread(target=interrupt,daemon=True).start()
    return 'Cancel requested for the current phone task.'

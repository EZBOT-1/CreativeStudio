"""Bounded read-only phone model projection and exact, local-only selection rules."""
import re

REQUIRED={'image':('image',),'text-to-3d':('image','mesh'),'image-to-3d':('mesh',),
          'music':('media',),'voice':('media',),'video':('media',)}
NATIVE={
    ('image','image'):{'image','dreamxl','dream8','sdxlturbo','sdturbo'},
    ('text-to-3d','image'):{'image','dreamxl','dream8','sdxlturbo','sdturbo'},
    ('text-to-3d','mesh'):{'pixal','trellis','pixal-gguf','trellis-gguf','hy3d21','hy3d20'},
    ('image-to-3d','mesh'):{'pixal','trellis','pixal-gguf','trellis-gguf','hy3d21','hy3d20','flat-cutout','blip512','blip1024','vecshape-native','trellis-native-512','pixal-wangp-1536'},
    ('music','media'):{'music'},('voice','media'):{'voice_qwen','voice_breeze'},
    ('video','media'):set(),
}
FIXED_GEOMETRY={'vecshape-native','trellis-native-512','pixal-wangp-1536'}
# Reviewed actual adapter/recipe pairs only; never trust imported runtime claims.
CATALOG={
  ('image-to-3d','mesh','triposr'):('3D','triposr','stabilityai/TripoSR','5b521936b01fbe1890f6f9baed0254ab6351c04a'),
  ('music','media','audioldm-2'):('Music','diffusers-audio','cvssp/audioldm2','c8e7e189d324425c05c4c2f81214041ef4107983'),
  # Both native adapters passed isolated real CPU speech generation. The
  # paired-phone path allows these exact pinned TTS recipes only.
  ('voice','media','piper-tts'):('TTS','piper-tts','rhasspy/piper-voices','e7229f7d33a10e145e109b886d661984201ac3c4'),
  ('voice','media','kokoro-82m'):('TTS','kokoro-tts','hexgrad/Kokoro-82M','f3ff3571791e39611d31c381e3a41a3af07b4987'),
  ('voice','media','moss-tts-nano'):('TTS','moss-onnx-tts','OpenMOSS-Team/MOSS-TTS-Nano-100M-ONNX','1a901c370ea95b087bb36ed0b6e227c51c9801ef'),
  ('voice','media','zonos3-mini'):('TTS','zonos3-ggml','Zyphra/ZONOS3-Mini','8843977b1f3340c2bd8d7082692809ad5189e33c'),
  # Native desktop VoiceDesign and VoxCPM2 have shipped dispatch-backed
  # capabilities. Only these exact installed recipes can be used remotely.
  ('voice','media','qwen3-tts-voice-design'):('TTS','qwen-tts','Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign','5ecdb67327fd37bb2e042aab12ff7391903235d3'),
  ('voice','media','voxcpm2'):('TTS','voxcpm2-tts','openbmb/VoxCPM2','7936080b41163874f38610f46f438e2c0757f9fd'),
}
CATEGORIES={'Images','3D','Music','TTS','Video','LLMs','Rigging','Transcription',
            'Coding','World Models','Texturing','Audio','Audio Editing','Image Editing','Video Editing','Voice-to-Voice',
            'Sound Effects','3D Editing','3D Printing'}
SLOTS={
    'Images':(('image','image'),('text-to-3d','image')),
    'Image Editing':(('image-edit','image'),),
    '3D':(('image-to-3d','mesh'),('text-to-3d','mesh')),
    'Music':(('music','media'),),'TTS':(('voice','media'),),'Video':(('video','media'),),
    'LLMs':(('chat','model'),),
}
CATEGORY_BY_SLOT={('image','image'):'Images',('image-edit','image'):'Images',
                  ('text-to-3d','image'):'Images',('image-to-3d','mesh'):'3D',
                  ('text-to-3d','mesh'):'3D',('music','media'):'Music',
                  ('voice','media'):'TTS',('video','media'):'Video',('chat','model'):'LLMs',('vision','model'):'LLMs'}
SAFE_ID=re.compile(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,179}')
SAFE_TAG=re.compile(r'ollama:[A-Za-z0-9_][A-Za-z0-9_.:/-]{0,177}')
CONTROL=re.compile(r'[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]')
PATH_OR_SECRET=re.compile(r'(?:[A-Za-z]:[\\/]|\\\\|(?:^|[\s(])/(?:Users|home|mnt|tmp|var|opt|etc|private|Volumes)/|(?:https?|file)://|(?:token|password|api[_-]?key)\s*[:=])',re.I)
STATUS_REASON={
    'ready':'Selectable on this phone.',
    'desktop-only':'Installed. Open this model in Creative Studio on the PC.',
    'setup-required':'Not installed. Set this model up on the PC.',
    'unavailable':'Not available on this PC or not verified.',
}

def identifier(value):
    if not isinstance(value,str):return None
    if SAFE_ID.fullmatch(value):return value
    if SAFE_TAG.fullmatch(value) and not any(p in {'','..','.'} for p in value[7:].split('/')):
        return value
    return None

def label(value,fallback='Local model'):
    if not isinstance(value,str) or PATH_OR_SECRET.search(value):return fallback
    return CONTROL.sub('',value).strip()[:120] or fallback

def healthy(row):
    return (row.get('installed') is True and not any(row.get(k) for k in
        ('setup_required','hardware_blocked','hardware_ineligible','reference_only','local_path')))

def approved_catalog(row,action,key):
    ident=row.get('id')
    recipe=CATALOG.get((action,key,ident))
    return (recipe is not None and healthy(row) and row.get('source_verified') is True
            and row.get('generate_enabled') is True and
            tuple(row.get(name) for name in ('category','adapter','repo','revision'))==recipe)

def quantization_metadata(row):
    if row.get('family')!='muse-glimmer-1.5':return {}
    from ollama_library import MUSE_VARIANTS
    q=row.get('quantization')
    if q not in MUSE_VARIANTS:return {}
    weights,_,tier,_,projector=MUSE_VARIANTS[q]
    return {'family':'muse-glimmer-1.5','family_name':'Muse Glimmer 1.5','quantization':q,
            'weight_bytes':weights,'projector_bytes':projector,'bytes':weights+projector+12_005,
            'vram_estimate_bytes':int((weights+projector)*1.2+1.5*1024**3),
            'reasoning_supported':False,'fit':label(row.get('fit'),'Hardware fit not measured'),
            'quantization_tier':tier,'status':label(row.get('status'),'Not installed')}

def effort_metadata(row):
    from chat_effort import BUDGETS, LEVELS
    if not str(row.get('id','')).startswith('ollama:') and row.get('id')!='studio:assistant':return {}
    known={i:(label,aliases) for i,label,aliases in LEVELS}
    levels=[]
    for item in row.get('thinking_levels',[]) if isinstance(row.get('thinking_levels'),list) else []:
        if not isinstance(item,dict):continue
        i=item.get('value');wire=item.get('wire')
        if type(i) is int and i in known and wire in known[i][1] and not any(x['value']==i for x in levels):
            levels.append({'value':i,'label':known[i][0],'wire':wire})
    levels=sorted(levels,key=lambda x:x['value']) if row.get('reasoning_supported') is True and len(levels)>1 else []
    return {'reasoning_supported':bool(levels),'thinking_levels':levels,'response_effort_supported':True,'response_budgets':list(BUDGETS[1:])}

def choice(row):
    if not isinstance(row,dict):return None
    ident=identifier(row.get('id'))
    if not ident:return None
    choice={'id':ident,'name':label(row.get('name')),**quantization_metadata(row),**effort_metadata(row)}
    if row.get('reference_required') is True:choice['reference_required']=True
    tasks=row.get('voice_tasks',[])
    if isinstance(tasks,list):
        tasks=[t for t in ('tts','clone','design') if t in tasks]
        if tasks:choice['voice_tasks']=tasks
        if 'clone' in tasks:choice['reference_allowed']=True
    if row.get('supports_delivery') is True:choice['supports_delivery']=True
    speed=row.get('voice_speed')
    if ident=='catalog:kokoro-82m' and isinstance(speed,dict) and speed.get('min')==.5 and speed.get('max')==2 and speed.get('step')==.05 and speed.get('default')==1:
        choice['voice_speed']={'min':.5,'max':2,'step':.05,'default':1}
    group=row.get('group')
    if group in ('Fastest','Balanced','High quality'):choice['group']=group
    return choice

def select_options(action,choices,templates,catalog_rows):
    out={'image':[],'mesh':[],'media':[]}
    for key in REQUIRED[action]:
        ids=set()
        for row in choices.get(key,[]):
            item=choice(row)
            if not item or item['id'] in ids or any(row.get(x) for x in ('setup_required','hardware_blocked','hardware_ineligible')):
                continue
            ident=item['id']
            if ident.startswith('template-'):
                eligible=ident[9:] in templates
            elif ident.startswith('catalog:'):
                wanted=ident[8:]
                matches=[r for r in catalog_rows if isinstance(r,dict) and r.get('id')==wanted]
                eligible=len(matches)==1 and approved_catalog(matches[0],action,key)
            else:eligible=ident in NATIVE[(action,key)]
            if ident in FIXED_GEOMETRY:
                # These fixed profiles are explicitly enabled only by current desktop Native admission.
                eligible=eligible and action=='image-to-3d' and key=='mesh' and row.get('image_to_3d_only') is True
                if eligible:
                    item['geometry_only']=True
                    item['requires_transparent_reference']=ident=='trellis-native-512'
            if not eligible:continue
            ids.add(ident)
            out[key].append(item)
    return out

def inventory(catalog_rows,ready):
    # Map aliases of builtin engine IDs/catalog IDs without counting twice.
    seen, output, represented = set(),[],set()
    def append(ident,name,category,status,installed,slots,actions):
        slot_rows=[{'action':action,'key':key} for action,key in sorted(slots)]
        output.append({'id':ident,'name':name,'category':category,'status':status,'installed':installed,
                       'reason':STATUS_REASON[status],'actions':sorted(actions),'slots':slot_rows})
    for row in catalog_rows:
        if not isinstance(row,dict):continue
        ident=identifier(row.get('id'))
        if not ident or ident in seen:continue
        seen.add(ident)
        aliases={ident,'catalog:'+ident,'template-'+ident}
        aliases.update(value for name in ('legacy_id','pixel_id') if (value:=identifier(row.get(name))))
        tag=identifier('ollama:'+row['tag']) if isinstance(row.get('tag'),str) else None
        if tag:aliases.add(tag)
        matches=aliases & ready.keys()
        if matches and all(value in represented for value in matches):continue
        active=set().union(*(ready[value] for value in matches))
        checked=row.get('installed') is True or bool(matches)
        if active:status='ready'
        elif row.get('hardware_blocked') or row.get('hardware_ineligible'):status='unavailable'
        elif checked:status='desktop-only'
        elif row.get('source_verified') is True and row.get('install_enabled') is True:
            status='setup-required'
        else:status='unavailable'
        category=row.get('category')
        if category not in CATEGORIES:category='Other'
        slots=active or set(SLOTS.get(category,()))
        # Do not suggest unrelated authoring flows for reference-only add-ons/refiners.
        if category=='3D' and row.get('reference_only'):slots=set()
        represented.update(matches)
        append(ident,label(row.get('name')),category,status,checked,slots,{action for action,_ in active})
        if row.get('adapter') and row.get('name') and row.get('category'):
            from engine_registry import summarize
            output[-1].update(engine_api=1,route=summarize(row)['route'])
    for ident,active in ready.items():
        if ident in represented or ident=='flat-cutout':continue
        name=ready.names[ident]
        category=CATEGORY_BY_SLOT.get(sorted(active)[0],'Other')
        append(ident,name,category,'ready',True,active,{action for action,_ in active})
    output.sort(key=lambda row:(row['category'].casefold(),0 if row['status']=='ready' else 1,row['name'].casefold(),row['id']))
    counts={key:sum(row['status']==key for row in output) for key in STATUS_REASON}
    counts['installed']=sum(row['installed'] for row in output)
    counts['total']=len(output)
    return output,counts

class Ready(dict):
    def __init__(self):super().__init__();self.names={}
    def add(self,items,action,key):
        for item in items:
            self.setdefault(item['id'],set()).add((action,key))
            self.names.setdefault(item['id'],item['name'])

# Phone Manage Models is separate from ready-only creative and Chat pickers.
# Only reviewed, bundled native adapters without repository-code setup qualify.
PHONE_INSTALL_RECIPES={item[2]:recipe for item,recipe in CATALOG.items() if item[2]=='zonos3-mini'}
# All pip-driven native recipes stay PC-only: their transitive dependency downloads are not fully enumerated.
_REPO=re.compile(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}")
_HEX40=re.compile(r"[a-f0-9]{40}")
_HEX64=re.compile(r"[a-f0-9]{64}")
_SAFE_FILE=re.compile(r"[A-Za-z0-9_./() +\-]{1,240}")
_SAFE_PACKAGE=re.compile(r"[A-Za-z0-9_.,+<>=!~\[\] :/\-]{1,220}")
def _positive_bytes(value):
    return value if type(value) is int and 0<=value<=20_000_000_000_000 else None

def phone_install_eligible(row):
    recipe=PHONE_INSTALL_RECIPES.get(row.get('id'))
    return bool(recipe and row.get('source_verified') is True and row.get('install_enabled') is True
        and row.get('in_app_adapter') is True and row.get('installed') is not True
        and not any(row.get(field) for field in ('reference_only','local_path','legacy_id','pixel_id','template','gated','hardware_blocked','hardware_ineligible','setup_required'))
        and tuple(row.get(name) for name in ('category','adapter','repo','revision'))==recipe
        and label(row.get('license'),'')!='')

def manage_catalog_rows(catalog_rows,allow_install):
    rows=[];seen=set()
    for row in catalog_rows:
        if not isinstance(row,dict) or row.get('local_path'):continue
        ident=identifier(row.get('id'))
        if not ident or ident in seen:continue
        seen.add(ident)
        installed=row.get('installed') is True
        category=row.get('category')
        status='installed' if installed else 'unavailable' if any(row.get(f) for f in ('hardware_blocked','hardware_ineligible','reference_only')) or row.get('source_verified') is not True or row.get('install_enabled') is not True else 'setup-required'
        remote=bool(allow_install and phone_install_eligible(row))
        reason='Installed on your PC; use an available Studio model picker.' if installed else 'Review the verified model and runtime before installing on your PC.' if remote else 'Open Manage Models on the PC to review setup and dependencies.' if status=='setup-required' else 'This model is not verified for installation on this PC.'
        if ident=='media-real-esrgan' and not installed and status=='setup-required':
            reason='On your PC, open Manage Models, search Real-ESRGAN x4, and review its ComfyUI setup and 67.0 MB model checkpoint before installing. The PC installer may also prepare its runtime. Once installed, return to the phone and reconnect to use 4x upscaling.'
        rows.append({'id':ident,'name':label(row.get('name')),'category':category if category in CATEGORIES else 'Other',
                     'status':status,'status_label':label(row.get('status'),'Installed' if installed else 'Setup required'),
                     'license':label(row.get('license'),'License not reported'),'backend':label(row.get('backend'),'Backend not reported'),
                     'compatibility':label(row.get('compatibility'),'Hardware fit not measured'),
                     'download_bytes':_positive_bytes(row.get('download_bytes')),'install_available':remote,'reason':reason})
    return sorted(rows,key=lambda r:(r['category'].casefold(),0 if r['status']=='installed' else 1,r['name'].casefold()))

def phone_install_review(row,plan):
    """Validate the desktop-generated plan, then project no local paths, secrets or executable commands."""
    if not phone_install_eligible(row) or not isinstance(plan,dict) or plan.get('access_required'):
        raise ValueError('This model requires setup in Creative Studio on the PC.')
    ident=row['id'];runtime=plan.get('runtime');files=plan.get('files')
    if (plan.get('model_id')!=ident or not _HEX32.fullmatch(str(plan.get('id',''))) or plan.get('license')!=row.get('license')
            or plan.get('requires_code_approval') is not True or not isinstance(runtime,dict)
            or runtime.get('trust_remote_code') is not False or runtime.get('repository_code') is not False
            or not isinstance(files,list) or not 1<=len(files)<=200):
        raise ValueError('The verified install details are unavailable. Review this model on the PC.')
    allowed={(row['repo'],row['revision'])}
    from zonos_native import MODEL_FILES,SOURCE_REVISION,MODEL_REVISION
    if (runtime.get('adapter')!='zonos3-ggml' or runtime.get('source_revision')!=SOURCE_REVISION or runtime.get('model_revision')!=MODEL_REVISION
            or runtime.get('device')!='cpu' or runtime.get('packages')!=[] or runtime.get('torch_packages')!=[]
            or len(files)!=len(MODEL_FILES) or row.get('license')!='apache-2.0'):
        raise ValueError('The bundled runtime or model manifest needs to be reviewed on the PC.')
    projected=[];seen=set()
    for f in files:
        if not isinstance(f,dict):raise ValueError('The model manifest is unavailable.')
        repo=f.get('repo');revision=f.get('revision');name=f.get('name');size=_positive_bytes(f.get('size'))
        if ((repo,revision) not in allowed or not _REPO.fullmatch(str(repo)) or not _HEX40.fullmatch(str(revision))
                or not isinstance(name,str) or not _SAFE_FILE.fullmatch(name) or any(part in ('','.','..') for part in name.split('/'))
                or name.lower().endswith(('.py','.pyc','.exe','.dll','.bat','.cmd','.ps1','.sh','.ipynb','.zip'))
                or size is None or not size or not (_HEX64.fullmatch(str(f.get('sha256',''))) or _HEX40.fullmatch(str(f.get('git_sha1',''))))):
            raise ValueError('The model file manifest needs to be reviewed on the PC.')
        if name in seen or MODEL_FILES.get(name)!=(size,f.get('sha256')):raise ValueError('The model manifest no longer matches the reviewed recipe.')
        seen.add(name)
        projected.append({'repo':repo,'revision':revision,'name':name,'bytes':size})
    remaining=_positive_bytes(plan.get('download_bytes'));free=_positive_bytes(plan.get('disk_free_bytes'))
    if remaining is None or free is None or remaining>sum(f['bytes'] for f in projected) or free<remaining*1.1+2_000_000_000:
        raise ValueError('The disk-space review is unavailable or there is not enough free space.')
    # The model card is revision-pinned, not a client-supplied address.
    return {'id':ident,'name':label(row.get('name')),'license':label(plan.get('license')),
            'publisher':row['repo'],'revision':row['revision'],'files':projected,
            'download_bytes':remaining,'disk_free_bytes':free,'runtime':label(runtime.get('adapter'),'Native runtime'),
            'device':'CPU','packages':[],
            'notice':'Downloads only the listed pinned model files and verifies the bundled native CPU runtime. No additional packages or repository executable code will be downloaded.'}
_HEX32=re.compile(r'[a-f0-9]{32}')

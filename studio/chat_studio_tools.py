"""The desktop assistant's allowlist of real Studio features. No LLM tool execution."""
import re
from uuid import uuid4

# An open route is never an execution permission. Only the three reviewed operations
# defined below can launch through this registry.
TOOLS={
    'home': ('Home',('home','dashboard','studio home'),'See your workspaces, local activity and setup from Home.'),
    'chat': ('Chat',('chat','chat studio','chat history'),'Open local Chat to use installed models and review suggested Studio actions.'),
    'image': ('Image Studio',('image studio','image generation','generate images','make images'),'Choose an installed image model and enter a prompt in Image Studio.'),
    'three': ('3D Studio',('3d studio','3d generation','generate 3d models'),'Choose an installed image-to-3D workflow and source. A selectable model does not imply its runtime is set up.'),
    'multiview': ('Multi-view',('multi-view','multi view','multiple views'),'Open Multi-view for a supported 3D workflow. Add the required angles before running it.'),
    'flat-cutout': ('Flat 3D Cutout',('flat 3d cutout','flat cutout','3d silhouette'),'Remove a plain background or turn a selected silhouette into a flat 3D cutout.'),
    'layered-relief': ('Layered Relief',('layered relief','layered 3d relief'),'Choose a source image and adjust layer depth before exporting a relief.'),
    'assistant': ('Creative Assistant',('creative assistant','planning assistant'),'Open Creative Assistant for the guided local creation workspace.'),
    'media': ('Media Tools',('media tools','local media tools'),'Choose media and an installed processing tool. Opening the panel does not edit files.'),
    'editor': ('AI Video Editor',('ai video editor','video processing'),'Choose a local video, then check which processing runtimes are installed.'),
    'workflow-editor': ('Workflow Editor',('workflow editor','comfyui editor'),'Open the ComfyUI editor for known local workflows; no workflow runs from this shortcut.'),
    'marketplace': ('Marketplace',('marketplace','model marketplace'),'Browse catalog entries and inspect source and setup requirements before installing.'),
    'repositories': ('Backends & Repositories',('backends','repositories','backends and repositories'),'Review configured local runtimes and their readiness. Nothing is installed or started by opening this page.'),
    'settings': ('Settings',('settings','preferences','studio settings'),'Review available preferences. Opening Settings does not change them.'),
    'image-edit': ('Image Editing',('image editing','image editor','edit images','upscale images','image upscaling','remove backgrounds','image layers','inpainting'),
                   'Edit, remove backgrounds, or upscale. Select an image and the operation in Image Editing. Model-based edits need a compatible installed model.'),
    'viewer': ('3D Viewer',('3d viewer','model viewer','view 3d models','inspect 3d models'),
               'Inspect a model in the 3D Viewer. Choose or drop your model there.'),
    'mesh-edit': ('3D Editing',('3d editing','mesh editing','mesh repair','repair meshes'),
                  'Repair, resize, or simplify a mesh in 3D Editing. Choose the model first.'),
    'rigging': ('Rigging & Animation',('rigging','rigging and animation','animation rigging','rig characters'),
                'Place joints, bind a character, or review its animations. Select an asset and the rigging method first.'),
    'printing': ('3D Printing',('3d printing','print preparation','prepare 3d prints'),
                 'Inspect a model and prepare print copies. You choose print settings; this does not send a job to a printer.'),
    'world': ('World Studio',('world studio','world generation','make worlds','generate worlds','generate maps','procedural world','procedural worlds'),
              'Build editable procedural scenes with Blender, or choose a supported local world runtime. Not every world model supports editable meshes.'),
    'timeline': ('Timeline Editor',('timeline editor','video timeline','multitrack editing','edit videos','video editing','video editor'),
                 'Arrange local stills, videos, audio tracks and captions, then export an MP4 in Timeline Editor. Select project and clips there.'),
    'director': ('Director Studio',('director studio','director','storyboarding','storyboards','make storyboards','create storyboards','shot lists'),
                 'Write a script and shot list, then attach media or review a supported single-shot generation. Creating the storyboard does not render a film.'),
    'audio-edit': ('Audio Editing',('audio editing','audio editor','edit audio','trim audio','audio studio'),
                   'Trim and adjust a local audio file. Choose the recording and range in Audio Editing.'),
    'transcription': ('Transcription',('transcription','transcribe audio','transcribe video','transcribe recordings'),
                      'Transcribe recordings with a compatible installed local model. Select the recording first.'),
    'restoration': ('Audio Restoration',('audio restoration','restore audio','dereverberation','remove reverb'),
                    'Use a supported local restoration model on a recording you choose.'),
    'sound-effects': ('Sound Effects',('sound effects','generate sound effects','make sound effects'),
                      'Select an installed sound-effects model, prompt and duration.'),
    'character': ('Character Studio',('character studio','character profiles','character sheets','character reference sheets'),
                  'Manage reusable character profiles and references. Open a profile or choose the source asset there.'),
    'training': ('Training Studio',('training studio','train models','train loras','lora training','model training','training datasets'),
                 'Prepare datasets and review compatible local training recipes. Training needs explicit dataset, runtime and settings approval.'),
    'game': ('Game Creation Studio',('game creation studio','game studio','game creation','godot starter','build games','make games','build a game','make a game','create a game'),
             'Build an editable Godot starter after choosing the output folder and assets; this does not generate a finished game.'),
    'workflows': ('Workflow Studio',('workflow studio','local workflow canvas','build workflows','run workflows','workflows','workflow templates'),
                  'Build typed local workflows, review reusable templates, and start only a selected, approved plan.'),
    'imports': ('Custom Workflows',('custom workflows','comfyui workflow','import workflows','import comfyui workflows'),
                'Import a local JSON or a public GitHub ComfyUI workflow as data; dependencies and execution are separate.'),
    'mcp': ('MCP',('mcp','mcp tools','mcp activity','mcp jobs','external ai jobs'),
            'Inspect MCP job and connection metadata. This chat does not call or register arbitrary MCP servers.'),
    'models': ('Manage Models',('manage models','model manager','model catalog','installed models'),
               'See supported models, installed files, setup and updates. This does not install a model.'),
    'tasks': ('Downloads & Tasks',('tasks','task list','downloads and tasks','downloads & tasks','generation progress'),
              'See local task and download status. Opening Tasks does not start a job.'),
    'coding': ('Coding Studio',('coding studio','coding tools','git review','git status','project fix'),
               'Open your selected project for code and Git review. No terminal commands or project writes are authorized from this shortcut.'),
    'video': ('Video Studio',('video studio','video generation','generate videos','make videos'),
              'Generate with a compatible installed local video model. Some workflows require reference media.'),
    'voice': ('Voice Studio',('voice studio','voice generation','text to speech','voice cloning','generate speech'),
              'Generate speech with a compatible local voice model. Some models require a reference clip you have permission to use.'),
    'voice-tts': ('Text to Speech',('text to speech studio','preset speech'),'Create local speech from text using a compatible installed text-to-speech model.'),
    'voice-clone': ('Voice Cloning',('voice cloning studio','clone voice'),'Use a reference recording or authorized voice profile; compatible local cloning model required.'),
    'voice-design': ('Voice Design',('voice design','design voice'),'Describe a voice with a compatible installed voice design model.'),
    'voice-changer': ('Voice Changer',('voice changer','voice conversion'),'Review local voice conversion setup; a verified compatible voice-changing adapter is required.'),
    'voice-dialogue': ('Multi-Speaker Dialogue',('multi speaker dialogue','multi-speaker dialogue','dialogue generator'),'Arrange and generate independent lines using supported local voice models.'),
    'voice-audiobook': ('Audiobook Generator',('audiobook generator','audiobook studio'),'Split narration into editable passages and synthesize with an installed model.'),
    'voice-dubbing': ('Dubbing',('voice dubbing','dubbing studio'),'Import timed cues or transcriptions and align authorized local recordings.'),
    'voice-library': ('Voice Library',('voice library','voice profiles'),'Manage authorized local voice reference profiles.'),
    'voice-enhancement': ('Audio Enhancement',('audio enhancement','voice enhancement'),'Inspect and edit local audio with waveform controls and non-destructive processing.'),
    'music': ('Music Studio',('music studio','music generation','generate music','make music'),
              'Generate music with a compatible installed local model.'),
}

_ALIASES={alias:key for key,(_,aliases,_) in TOOLS.items() for alias in aliases}
_TYPES={'studio-guide','studio-job'}
_WORLD=re.compile(r'(?:generate|build|create|make) (?:me )?(?:a |an )?procedural (city|dystopian|fantasy|industrial|landscape|interior)(?: (?:world|scene|environment|map))?(?: (?:(?:at|size) )?(\d{1,3}) ?(?:m|meters?|metres?))?(?: (?:with )?seed (\d{1,10}))?')
_RESIZE=re.compile(r'resize (?:(?:my|the|this|that|attached|last|previous) )?(?:image|photo|picture) to (\d{1,5})\s*[x×]\s*(\d{1,5})(?: (?:px|pixels))?')
_BACKGROUND=re.compile(
    r'(?:remove|erase|strip) (?:the )?(?:image )?backgrounds?'
    r'(?: (?:from|of|in) (?:(?:(?:my|the|this|that|attached|last|previous|current) )*(?:image|photo|picture)|(?:it|this|that)))?'
    r'(?: (?:using|with|on) (?:the )?(?P<engine>cpu(?: background remov(?:er|al))?|birefnet|gpu)(?: mode)?)?'
)
_PREFIX=re.compile(r'^(?:(?:can|could|would|will) you )?(?:please )?')
_NAV=re.compile(r'(?:open|show me|take me to|go to|switch to) (?:the )?(.+)')
_CAP=re.compile(r'(?:can you|does creative studio|does this app|can creative studio|can this app|how (?:can|do) i|what can i do with|tell me about) (?:open |use |support |do |the )?(.+)')
_ALL=re.compile(r'(?:what (?:studio )?tools (?:can you use|are available|do you have)|(?:list|show me) (?:all )?(?:the )?(?:available )?(?:studio |creative studio )?tools|what can creative studio do|what can you do(?: in creative studio)?)')


def capability_context():
    return ("\nCreative Studio workspaces you can explain or point users to: "+", ".join(tool[0] for tool in TOOLS.values())+
            ". Workspace availability is not proof a particular model or runtime is installed. "
            "Only the app may display approval controls and actual job receipts. Do not claim to have opened, "
            "run, installed or accessed any tool or file unless the app confirms it. Ordinary replies are not tool calls.")


def parse(text):
    if not isinstance(text,str) or len(text)>400 or '\n' in text:
        return None
    phrase=' '.join(text.strip().casefold().split()).rstrip(' .?!')
    target=_PREFIX.sub('',phrase,count=1)
    if _ALL.fullmatch(phrase) or _ALL.fullmatch(target):
        return ('list',None,None)
    matched=_NAV.fullmatch(target)
    if matched and matched[1] in _ALIASES:
        return ('guide',_ALIASES[matched[1]],None)
    matched=_CAP.fullmatch(phrase)
    if matched and matched[1] in _ALIASES:
        return ('guide',_ALIASES[matched[1]],None)
    if phrase.startswith(('what ','how ','does ','do not ','don’t ',"don't ")):
        return None
    for expression,action in ((_RESIZE,'resize'),(_BACKGROUND,'background'),(_WORLD,'world')):
        matched=expression.fullmatch(target)
        if not matched:
            continue
        # A bare capability question phrased with a concrete subject is a proposed action,
        # never an execution. A future explicit approval is still required.
        if action=='resize':
            w,h=map(int,matched.groups())
            return ('job','image-edit',{'operation':action,'width':w,'height':h})
        if action=='background':
            return ('job','image-edit',{'operation':'background' if matched['engine'] in {'birefnet','gpu'} else 'background-cpu'})
        theme,width,seed=matched.groups()
        return ('job','world',{'operation':'world','theme':theme,'size':int(width or 64),'seed':int(seed or 42)})
    if re.fullmatch(r'(?:trim|edit|upscale|remove|restore|transcribe) .+',target):
        if re.match(r'(?:trim|edit) .*\b(?:audio|recording)\b',target):
            return ('guide','audio-edit',None)
        if re.match(r'transcribe .*\b(?:audio|recording|video)\b',target):
            return ('guide','transcription',None)
        if re.match(r'(?:edit|upscale) .*\b(?:image|photo|picture)\b',target):
            return ('guide','image-edit',None)
    return None


def nav(key):
    return {'key':key,'label':TOOLS[key][0]}


def guide(key):
    if key is None:
        labels=", ".join(row[0] for row in TOOLS.values())
        return ("I can point you to these local workspaces: "+labels+
                ". Ask for a specific tool, or ask to remove an image background, resize an image, or build a procedural world for review.",
                None)
    return TOOLS[key][2],{'action':'studio-guide','workspace':nav(key)}


def image_source(service,media_ids):
    choices=[service.attachments[item] for item in dict.fromkeys(media_ids)
             if service.attachments.get(item,{}).get('kind')=='image']
    if len(choices)>1 or media_ids and not choices:
        return None,None
    if choices:
        return {'attachment':choices[0]['id']},choices[0]
    for message in reversed(service.messages):
        asset=message.get('artifact') or {}
        if asset.get('kind')=='Image' and asset.get('url'):
            return {'url':asset['url']},None
        prior=[item for item in message.get('attachment_data',[]) if item.get('kind')=='image']
        if len(prior)>1:
            return None,None
        if len(prior)==1:
            return {'attachment':prior[0]['id']},None
    return None,None


def review(api,service,key,settings,media_ids):
    action=settings['operation']
    payload={**settings}
    attachment=None
    if action=='world':
        from world_procedural import settings as check_world
        check_world(payload['theme'],payload['size'],payload['seed'],'balanced')
        if not api.world_procedural_capabilities().get('available'):
            return "Procedural worlds need a local Blender runtime. Open World Studio to review its setup.",guide(key)[1],None
        intro=(f"Review: build a {payload['theme']} procedural world, {payload['size']} m, seed "
               f"{payload['seed']}, Balanced. This runs locally in Blender and saves new scene files.")
    else:
        source,attachment=image_source(service,media_ids)
        if not source:
            return "Attach one image, or open Image Editing to choose the source.",guide(key)[1],None
        payload['source']=source
        if action=='resize':
            if any(not 1<=payload[id]<=8192 for id in ('width','height')) or payload['width']*payload['height']>30_000_000:
                raise ValueError('Choose dimensions up to 8,192 pixels and 30 megapixels.')
            intro=(f"Review: resize the selected image to {payload['width']} × {payload['height']} pixels. "
                   "This saves a new copy and may change the aspect ratio.")
        elif action=='background-cpu':
            intro=("Review: remove the selected image's plain background on your CPU. "
                   "No model is loaded, and the original stays unchanged.")
        else:
            if not api._studio_background_ready():
                return "Background removal needs the local BiRefNet dependency. Open Image Editing for setup.",guide(key)[1],None
            intro="Review: remove the selected image's background using the local BiRefNet model. The original stays unchanged."
    return intro,{"action":"studio-job","workspace":nav(key),"ticket":uuid4().hex,"plan":payload},attachment

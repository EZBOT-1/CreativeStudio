"""Local MCP tools for Creative Studio's bundled workflows."""
import json
import re
from configparser import ConfigParser, Error as ConfigError
import sys
import threading
import time
from uuid import uuid4
from external_tasks import ExternalTask, mcp_client_label
from pathlib import Path

VERSIONS = {'2024-11-05', '2025-03-26', '2025-06-18', '2025-11-25'}
STRING = {'type': 'string', 'minLength': 1}

TOOLS = [
    ('list_workflows', 'List bundled local generation workflows and missing checkpoints.', {}, []),
    ('workflow_inputs', 'Get the input slots for a workflow by ID.', {'workflow_id': STRING}, ['workflow_id']),
    ('generate', 'Queue a bundled workflow and return immediately. Use generation_status to get the output.',
     {'workflow_id': STRING, 'prompt': {'type': 'string'},
      'inputs': {'type': 'object', 'additionalProperties': STRING}}, ['workflow_id']),
    ('generate_procedural_world', 'Build an editable Blender and GLB world locally on CPU. This is procedural, not an AI model. Poll generation_status.',
     {'theme': {'enum': ['city','dystopian','fantasy','industrial','landscape','interior']},
      'size': {'type': 'number', 'minimum': 16, 'maximum': 160},
      'seed': {'type': 'integer', 'minimum': 0, 'maximum': 2147483647},
      'quality': {'enum': ['speed','balanced','quality','maximum']}}, []),
    ('list_voice_models', 'List installed, implemented CPU text-to-speech models available to this local session.', {}, []),
    ('generate_speech', 'Queue local CPU-only text to speech using an explicit installed model or Auto. Requires approval. No voice cloning, arbitrary references or cloud service. Poll generation_status.',
     {'text':{'type':'string','minLength':1,'maxLength':4000},'model':STRING,'approved':{'type':'boolean'},'preset':{'enum':['speed','balanced','quality']},'language':STRING},['text','model','approved']),
    ('list_engine_models','Show installed native candidates and permitted job types for this private session. No installation or model changes.',{},[]),
    ('run_engine_model','Submit one approved native task. Use the exact model and action from list_engine_models. Chain this session’s completed outputs by ID only. Also accepts birefnet/remove_background or whisper-tiny-en/transcribe when provisioned. BLIP requires explicit noncommercial confirmation. Poll generation_status.',
     {'model':STRING,'action':STRING,'approved':{'type':'boolean'},'input_job':STRING,'prompt':{'type':'string','maxLength':20000},
      'views':{'type':'array','maxItems':3,'items':STRING},'geometry_only':{'type':'boolean'},'seed':{'type':'integer','minimum':0,'maximum':4294967295},
      'preset':{'enum':['Fast','Balanced','Quality']},'noncommercial_confirmed':{'type':'boolean'}},['model','action','approved']),
    ('generation_status', 'Get progress and the output path for this session’s most recent job.', {}, []),
    ('cancel_generation', 'Cancel this session’s current job.', {}, []),
]


def installed_version(app):
    """Report the Inno-stamped version rather than a stale source literal."""
    try:
        path=Path(app)/'studio-version.ini'
        with path.open('rb') as stream:
            encoded=stream.read(513)
        if len(encoded)>512:
            return '0.0.0'
        config=ConfigParser(interpolation=None)
        for encoding in ('utf-8-sig','utf-16'):
            try:
                config.read_string(encoded.decode(encoding))
                break
            except UnicodeError:
                continue
        value=config.get('Creative Studio','Version',fallback='').strip()
        return value if re.fullmatch(r'[0-9]{1,6}(?:\.[0-9]{1,6}){2,3}',value) else '0.0.0'
    except (OSError,ValueError,ConfigError):
        return '0.0.0'


def serve(templates,voice_api=None):
    app_version=installed_version(templates.app)
    from engine_registry import mode_for,require_route
    base = templates.root / 'ComfyUI_windows_portable/ComfyUI/models'
    entries = {entry['id']: entry for entry in templates.entries
               if entry.get('source_verified') and not entry.get('pixel_runtime')}

    client = 'MCP client'
    world = None
    world_worker = None
    world_cancel = None
    engine=None
    if callable(getattr(voice_api,'_catalog',None)):
        from engine_client import Client
        engine=Client(voice_api)
    latest = None
    voice = None
    voice_worker = None

    def start_world(args):
        nonlocal world, world_worker, world_cancel, latest
        from job_control import Cancelled
        from manual_rig import find_blender
        from world_procedural import generate, settings
        from world_studio import _write

        if set(args) - {'theme','size','seed','quality'}:
            raise ValueError('Use only the documented world settings.')
        if 'size' in args and type(args['size']) not in {float,int}:
            raise ValueError('World size must be a number.')
        if 'seed' in args and type(args['seed']) is not int:
            raise ValueError('Use a whole-number seed.')
        cfg = settings(**args)
        blender = find_blender()
        if not blender:
            raise ValueError('Install the Blender mesh runtime in Install / Repair.')
        app = Path(templates.app).resolve()
        generated = app / 'generated'
        base = generated / 'worlds'
        for folder in (generated, base):
            # Do not follow a junction or symlink that redirects the write outside its app.
            if folder.resolve() != folder:
                raise ValueError('World output folders must not redirect outside the app.')
        folder = base / uuid4().hex
        folder.mkdir(parents=True)
        receipt = ExternalTask(app, 'Procedural world', source='mcp', client=client, tool='generate_procedural_world')
        row = dict(folder=str(folder), state='Building scene', model='procedural',
                   description=f"{cfg['theme']} / {cfg['size']} m / seed {cfg['seed']}",
                   log=str(folder/'generation.log'), started_at=time.time())
        _write(folder/'job.json',row)
        current = dict(running=True, message='Queued', model_id='procedural', job_id=receipt.id,
                       overall_percent=None, result=None)
        world = current
        latest = 'world'
        cancel = threading.Event()
        world_cancel = cancel
        finished = threading.Event()

        def publish(status, message, output=''):
            try:
                receipt.update(status,message,100 if status=='finished' else None,
                               stage='Building editable geometry' if status=='running' else '', output=output)
            except OSError:
                pass

        def pulse():
            while not finished.wait(1):
                publish('running','Building an editable world in Blender.')

        def work():
            outcome = 'failed'
            output = None
            message = 'Procedural world failed; see generation.log.'
            publish('running','Building an editable world in Blender.')
            heartbeat = threading.Thread(target=pulse, daemon=True)
            heartbeat.start()
            try:
                metadata = generate(blender, folder, cancel=cancel, **cfg)
                row.update(state='Complete', outputs=['world.blend','world.glb'], metadata=metadata)
                output = str(folder/'world.glb')
                outcome, message = 'finished', 'Editable world saved as GLB and Blender project.'
            except Cancelled:
                row['state'] = 'Canceled'
                outcome, message = 'canceled', 'Procedural world canceled.'
            except Exception:
                row['state'] = 'Failed; see generation.log'
            finally:
                finished.set()
                heartbeat.join()
                row['finished_at'] = time.time()
                try:
                    _write(folder/'job.json', row)
                except OSError:
                    outcome, output, message = 'failed', None, 'Could not save the world job record.'
                publish(outcome, message, 'world.glb' if output else '')
                current.update(running=False, message=message, result=output,
                               overall_percent=100 if output else None,
                               blender_project=str(folder/'world.blend') if output else None)

        publish('queued','Queued for local Blender.')
        world_worker = threading.Thread(target=work, name='mcp-procedural-world', daemon=True)
        world_worker.start()
        return {'message':'Added to Tasks.','job_id':receipt.id}

    def voice_models():
        if voice_api is None:return []
        return [dict({k:r[k] for k in ('id','name','languages','license','native_rate','benchmark_rtf','commercial_allowed') if k in r},engine_api=1,route='native')
                for r in voice_api.voice_studio_models() if r.get('installed') and r.get('cpu') and 'tts' in r.get('capabilities',[])]

    def start_voice(args):
        nonlocal voice,voice_worker,latest
        if voice_api is None:raise ValueError('This session does not provide a voice runtime.')
        if set(args)-{'text','model','approved','preset','language'} or args.get('approved') is not True:
            raise ValueError('Approve a local text-to-speech task before starting.')
        text=args.get('text');model=args.get('model')
        if not isinstance(text,str) or not text.strip() or len(text)>4000:raise ValueError('Use 1 to 4,000 characters of speech.')
        if model!='auto' and model not in {r['id'] for r in voice_models()}:raise ValueError('Choose an installed CPU text-to-speech model from list_voice_models.')
        request={'mode':'tts','model':model,'text':text,'approved':True,'settings':{'preset':args.get('preset','balanced'),'device':'cpu'}}
        if args.get('language'):request['settings']['language']=args['language']
        message=voice_api.voice_studio_start(request)
        if message!='Added to Tasks.':raise RuntimeError(message)
        receipt=ExternalTask(templates.app,'Voice generation (CPU)',source='mcp',client=client,tool='generate_speech')
        voice={'running':True,'message':'Voice generation queued.','model_id':model,'job_id':receipt.id,'overall_percent':None,'result':None}
        latest='voice';current=voice
        receipt.update('queued','Queued for local CPU speech generation.')
        def monitor():
            while True:
                try:
                    status=voice_api.voice_studio_status();result=status.get('result') or {};url=result.get('url');running=status.get('running',False)
                    path=None
                    if isinstance(url,str) and url.startswith('generated/'):
                        home=Path(templates.app).resolve();candidate=(home/url).resolve()
                        if candidate.is_relative_to(home/'generated') and candidate.is_file():path=str(candidate)
                    current.update(running=running,message=status.get('message','Voice job finished.'),model_id=status.get('model') or model,overall_percent=status.get('progress'),result=path)
                    outcome='running' if running else 'finished' if path else 'canceled' if 'cancel' in current['message'].lower() else 'failed'
                    receipt.update(outcome,current['message'],100 if outcome=='finished' else current['overall_percent'],status.get('eta'),stage='Local CPU speech generation' if running else '',output=Path(path).name if path else '')
                    if not running:return
                except Exception as exc:
                    current.update(running=False,message='Voice task could not be monitored.',result=None)
                    receipt.update('failed',str(exc));return
                threading.Event().wait(.75)
        voice_worker=threading.Thread(target=monitor,daemon=True);voice_worker.start()
        return {'message':'Added to Tasks.','job_id':receipt.id}

    def call(name, args):
        nonlocal latest
        if not isinstance(args,dict):
            raise ValueError('Tool arguments must be an object.')
        if name in {'generate','generate_procedural_world','generate_speech','run_engine_model'} and (
                latest=='engine' and engine.status()['running'] or
                templates.state['running'] or world is not None and world['running'] or voice is not None and voice['running']):
            raise ValueError('This MCP session already has a job running.')
        if name in ('list_engine_models','run_engine_model'):
            if engine is None:raise ValueError('This MCP session has no local engine.')
            if name=='list_engine_models':
                if args:raise ValueError('No options expected.')
                return engine.catalog()
            ticket=engine.submit(args)
            latest='engine'
            return ticket
        if latest=='engine' and name in ('generation_status','cancel_generation'):
            return engine.status(name=='cancel_generation')
        if name in ('generate','generate_speech'):
            require_route(mode_for(templates.app),'external' if name=='generate' else 'native')
        if name == 'generate_procedural_world':
            return start_world(args)
        if name == 'list_voice_models':return voice_models()
        if name == 'generate_speech':return start_voice(args)
        if name == 'list_workflows':
            return [{'id': key, 'name': entry['name'], 'category': entry['category'],
                     'engine_api':1, 'route':'external',
                     'missing_files': [f['destination_name'] for f in entry['template_files']
                                       if not (base / f['directory'] / f['destination_name']).is_file()]}
                    for key, entry in entries.items()]
        if name == 'generation_status':
            if latest == 'voice':return dict(voice,engine_api=1,route='native')
            if latest == 'world':
                return world.copy()
            current={k: templates.state.get(k) for k in
                    ('running', 'message', 'model_id', 'overall_percent', 'generation_detail', 'total_eta', 'result')}
            if latest=='template':
                from creative_engine import metrics
                current.update(engine_api=1,route='external',metrics=metrics(templates.state))
            return current
        if name == 'cancel_generation':
            if latest == 'voice':return {'message':voice_api.voice_studio_cancel() if voice['running'] else 'No job is running.'}
            if latest == 'world':
                if world['running']:
                    world_cancel.set()
                    return {'message': 'Cancel requested for this session’s world.'}
                return {'message':'No job is running.'}
            if templates.state['running']:
                # A global engine interrupt can hit a different client's prompt.
                # Cancel local work, and remove only our own queued prompt by ID.
                templates.event.set()
                templates.queue.cancel_queued('templates',templates.event)
                ident = templates.state.get('prompt_id')
                if ident:
                    try:
                        import requests
                        entry=entries.get(templates.state.get('model_id'))
                        port=templates.port(entry) if entry and callable(getattr(templates,'port',None)) else 8188
                        if port in (8188,8190):requests.post(f'http://127.0.0.1:{port}/queue',json={'delete':[ident]},timeout=3)
                    except requests.RequestException:
                        pass
                    return {'message': 'Canceled local waiting and requested removal of this queued prompt. An already-running engine prompt may finish.'}
                return {'message': 'Cancel requested.'}
            return {'message':'No job is running.'}
        if name not in {'workflow_inputs', 'generate'}:
            raise ValueError('Unknown tool.')
        ident = args.get('workflow_id')
        if ident not in entries:
            raise ValueError('Choose an ID from list_workflows.')
        if name == 'generate' and templates.state['running']:
            raise ValueError('This MCP session already has a job running.')
        missing = [f['destination_name'] for f in entries[ident]['template_files']
                   if not (base / f['directory'] / f['destination_name']).is_file()]
        if missing:
            raise ValueError('Install this workflow in Manage Models first. Missing: ' + ', '.join(missing))
        fields = templates.fields(ident)
        if name == 'workflow_inputs':
            return fields
        uploads = args.get('inputs', {})
        if not isinstance(uploads, dict):
            raise ValueError('Inputs must map slot IDs to local file paths.')
        supported = {'image': {'.png','.jpg','.jpeg','.webp','.bmp','.tif','.tiff'},
                     'video': {'.mp4','.mov','.webm','.mkv'},
                     'audio': {'.wav','.mp3','.flac','.m4a','.ogg'}}
        slots = {field['id']: field['kind'] for field in fields}
        paths = {}
        for slot, filename in uploads.items():
            path = Path(filename)
            if slot not in slots or not path.is_absolute() or not path.is_file() or path.suffix.lower() not in supported.get(slots[slot], set()):
                raise ValueError('Choose a valid local media file for input ' + slot)
            paths[slot] = path
        for slot, path in paths.items():
            templates.upload(ident, slot, path)
        task = ExternalTask(templates.app, entries[ident]['name'], source='mcp', client=client, tool='generate',
                            recipe=entries[ident]['name'])

        def publish(status, message, percent=None, eta=None, **extra):
            try:
                task.update(status, message, percent, eta, **extra)
            except OSError:
                # A temporarily unavailable desktop should not block generation.
                pass

        publish('queued', 'Waiting for the local workflow.')
        try:
            message = templates.start(ident, str(args.get('prompt', '')))
            latest = 'template'
        except Exception as error:
            publish('failed', str(error))
            raise
        state = templates.state
        cancellation = templates.event

        def monitor():
            pause = threading.Event()
            while True:
                snapshot = state.copy()
                running = snapshot.get('running')
                result = snapshot.get('result')
                status = ('running' if snapshot.get('started_at') and not snapshot.get('queued') else 'queued') if running else (
                    'finished' if result else 'canceled' if cancellation.is_set() else 'failed')
                publish(status, snapshot.get('message', ''), 100 if status == 'finished' else snapshot.get('overall_percent'),
                        snapshot.get('total_eta'), stage=snapshot.get('generation_stage'),
                        output=Path(result).name if result and not running else '')
                if not running:
                    return
                pause.wait(.75)

        threading.Thread(target=monitor, name='mcp-job-progress', daemon=True).start()
        return {'message': message, 'job_id': task.id}

    def reply(message):
        nonlocal client
        if not isinstance(message, dict):
            return {'error': {'code': -32600, 'message': 'Invalid request'}}
        method = message.get('method')
        params = message.get('params') or {}
        if method == 'initialize':
            version = params.get('protocolVersion')
            info = params.get('clientInfo')
            if isinstance(info, dict) and isinstance(info.get('name'), str):
                client = mcp_client_label(info['name'])
            return {'result': {'protocolVersion': version if version in VERSIONS else '2025-11-25',
                               'capabilities': {'tools': {}},
                               'serverInfo': {'name': 'creative-studio', 'version': app_version}}}
        if method == 'ping':
            return {'result': {}}
        if method == 'tools/list':
            return {'result': {'tools': [
                {'name': name, 'description': description,
                 'inputSchema': {'type': 'object', 'properties': props, 'required': required, 'additionalProperties': False}}
                for name, description, props, required in TOOLS if (voice_api is not None or name not in {'list_voice_models','generate_speech'}) and (engine or name not in {'run_engine_model','list_engine_models'})]}}
        if method == 'tools/call':
            try:
                result = call(params.get('name'), params.get('arguments') or {})
                return {'result': {'content': [{'type': 'text', 'text': json.dumps(result, ensure_ascii=False)}]}}
            except Exception as error:
                return {'result': {'isError': True, 'content': [{'type': 'text', 'text': str(error)}]}}
        return {'error': {'code': -32601, 'message': 'Method not found'}}

    for line in sys.stdin.buffer:
        try:
            message = json.loads(line)
        except ValueError:
            response = {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': 'Parse error'}}
        else:
            if isinstance(message, dict) and 'id' not in message:
                continue
            request_id = message.get('id') if isinstance(message, dict) else None
            response = {'jsonrpc': '2.0', 'id': request_id}
            try:
                response.update(reply(message))
            except (ValueError, TypeError, AttributeError):
                response['error'] = {'code': -32602, 'message': 'Invalid params'}
        sys.stdout.write(json.dumps(response, ensure_ascii=True) + '\n')
        sys.stdout.flush()
    if engine is not None and latest=='engine':
        try:
            if engine.status()['running']:engine.status(True)
        except (ValueError,OSError):pass
    if world is not None and world['running']:
        world_cancel.set()
        world_worker.join(timeout=15)
    if voice is not None and voice['running']:
        voice_api.voice_studio_cancel();voice_worker.join(timeout=15)
    if templates.state['running']:
        call('cancel_generation', {})

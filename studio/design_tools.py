"""Real execution and observation tools for an authorized design workspace."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit
import base64
import json
import mimetypes
import os
import shutil
import subprocess
import sys
import threading
import time

import requests

from chat_workspace import OLLAMA, allowed_name
from job_control import Cancelled, stop_process
from project_fix import is_link


class Unavailable(RuntimeError):
    pass


def resolve_command(argv, app):
    if not isinstance(argv, list) or not argv or any(not isinstance(arg, str) or '\0' in arg for arg in argv):
        raise ValueError('Enter each approved command as an array of strings.')
    executable = argv[0]
    if executable in {'python', 'python.exe'}:
        candidates = []
        if not getattr(sys, 'frozen', False):
            candidates.append(Path(sys.executable))
        runtime = app.parent / 'Runtimes' / 'python'
        candidates.extend(runtime.glob('cpython-*/python.exe'))
        candidates.extend(runtime.glob('cpython-*/install/python.exe'))
        system = shutil.which('python')
        if system and 'WindowsApps' not in system:
            candidates.append(Path(system))
        executable = next((str(path) for path in candidates if path.is_file()), None)
    else:
        executable = shutil.which(executable)
    if not executable:
        raise ValueError('An executable in the approved command is unavailable: ' + argv[0])
    if os.name == 'nt' and Path(executable).suffix.lower() != '.exe':
        raise ValueError('Use an executable directly instead of a command shell or batch file.')
    return [str(Path(executable).resolve()), *argv[1:]]


@contextmanager
def owned_process(argv, root, log):
    env = {key: val for key, val in os.environ.items()
           if not key.upper().endswith(('TOKEN', 'SECRET', 'PASSWORD', 'API_KEY'))}
    run_options = {'creationflags': getattr(subprocess, 'CREATE_NO_WINDOW', 0)} if os.name == 'nt' else {'start_new_session': True}
    with log.open('wb') as output:
        process = subprocess.Popen(argv, cwd=root, env=env, stdin=subprocess.DEVNULL,
                                   stdout=output, stderr=subprocess.STDOUT, **run_options)
        try:
            yield process
        finally:
            stop_process(process)
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def read_tail(log, limit=12000):
    with log.open('rb') as stream:
        stream.seek(max(0, log.stat().st_size-limit))
        return stream.read(limit).decode('utf-8', 'replace')


def run_command(argv, root, log, cancel, timeout=90):
    if cancel.is_set():
        raise Cancelled()
    started = time.monotonic()
    with owned_process(argv, root, log) as process:
        while process.poll() is None:
            if cancel.wait(.1):
                raise Cancelled()
            if time.monotonic()-started >= timeout or log.stat().st_size > 10_000_000:
                return {'exit_code': None, 'output': read_tail(log), 'seconds': round(time.monotonic()-started, 2),
                        'error': 'The command exceeded its time or output limit.'}
        return {'exit_code': process.returncode, 'output': read_tail(log),
                'seconds': round(time.monotonic()-started, 2)}


WEB_FILES = {'.html', '.htm', '.css', '.js', '.mjs', '.json', '.png', '.jpg', '.jpeg', '.svg',
             '.webp', '.gif', '.woff', '.woff2', '.ico', '.glb', '.gltf', '.bin', '.mp4', '.webm'}


@contextmanager
def static_preview(root, relative):
    """Serve preview assets over loopback without directory listings or linked files."""
    class PreviewHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            name = unquote(urlsplit(self.path).path).lstrip('/')
            parts = name.split('/')
            if not all(allowed_name(part) for part in parts):
                self.send_error(404)
                return
            path = root
            for part in parts:
                path /= part
                if is_link(path):
                    self.send_error(404)
                    return
            if not path.is_file() or path.suffix.lower() not in WEB_FILES or not path.resolve().is_relative_to(root):
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header('Content-Type', mimetypes.guess_type(path)[0] or 'application/octet-stream')
            self.send_header('Content-Length', str(path.stat().st_size))
            self.end_headers()
            with path.open('rb') as source:
                shutil.copyfileobj(source, self.wfile)

        def log_message(self, *_):
            pass

    from urllib.parse import quote
    server = ThreadingHTTPServer(('127.0.0.1', 0), PreviewHandler)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        yield f'http://127.0.0.1:{server.server_port}/{quote(relative)}'
    finally:
        server.shutdown()
        server.server_close()
        worker.join()


def browser_preview(url, artifact_dir, label, cancel, steps=(), widths=(1280, 430), publish=None, project_root=None):
    from playwright.sync_api import Error as BrowserError, sync_playwright

    origin = urlsplit(url)
    if origin.scheme != 'http' or origin.hostname != '127.0.0.1' or not origin.port:
        raise ValueError('Browser testing uses an explicitly selected loopback preview.')
    output = {'screenshots': [], 'checks': [], 'errors': []}
    engine = sync_playwright()
    playwright = None
    try:
        playwright = engine.start()
        try:
            browser = playwright.chromium.launch(channel='msedge', headless=True, timeout=12000)
        except BrowserError as error:
            raise Unavailable('Microsoft Edge could not start for browser testing.') from error
        errors = output['errors']
        for width in widths:
            if cancel.is_set():
                raise Cancelled()
            context = browser.new_context(viewport={'width': width, 'height': 800}, service_workers='block',
                                          accept_downloads=False, reduced_motion='reduce')
            context.route('**/*', lambda route: route.continue_() if
                          urlsplit(route.request.url).netloc == origin.netloc and
                          urlsplit(route.request.url).scheme == 'http' else route.abort())
            context.route_web_socket('**/*', lambda socket: socket.connect_to_server() if
                                     urlsplit(socket.url).netloc == origin.netloc and
                                     urlsplit(socket.url).scheme == 'ws' else socket.close())
            try:
                page = context.new_page()
                page.on('pageerror', lambda err: errors.append(str(err)[:1200]))
                page.set_default_timeout(3000)
                response = page.goto(url, wait_until='domcontentloaded', timeout=7000)
                if response is None or not response.ok:
                    raise RuntimeError('Preview returned HTTP ' + str(response.status if response else '?'))
                path = artifact_dir / f'{label}-{width}.png'
                page.screenshot(path=str(path), animations='disabled', timeout=5000)
                shot={'file':path.name,'width':width,'label':label}
                output['screenshots'].append(shot)
                if publish:publish(shot,None)
                measured = page.evaluate("document.documentElement.scrollWidth")
                if steps:
                    check={'expected': f'No horizontal overflow at {width}px',
                           'observed': f'Page width is {measured}px', 'passed': measured <= width+1}
                    output['checks'].append(check)
                    if publish:publish(None,check)
                for step in steps:
                    if cancel.is_set():
                        raise Cancelled()
                    record=browser_step(page,step,width,project_root)
                    output['checks'].append(record)
                    if publish:publish(None,record)
                if steps:
                    path=artifact_dir / f'{label}-{width}-tested.png'
                    page.screenshot(path=str(path),animations='disabled',timeout=5000)
                    shot={'file':path.name,'width':width,'label':label+' after interaction'}
                    output['screenshots'].append(shot)
                    if publish:publish(shot,None)
            finally:
                context.close()
        return output
    except BrowserError as error:
        raise RuntimeError(str(error)[:1500]) from error
    finally:
        if playwright is not None:
            playwright.stop()


def approved_upload(root, name):
    if root is None:
        raise ValueError('Choose a project before uploading a test file.')
    path = root
    for part in name.replace('\\', '/').split('/'):
        if not allowed_name(part):
            raise ValueError('Choose a project-relative test file.')
        path /= part
        if is_link(path):
            raise ValueError('Linked test files are excluded.')
    if not path.is_file() or not path.resolve().is_relative_to(root) or path.stat().st_size>12_000_000:
        raise ValueError('Choose a project test file under 12 MB.')
    return path


def browser_step(page, step, width, project_root=None):
    from playwright.sync_api import Error as BrowserError, expect

    op=step['action']
    selector=step['selector']
    value=step['value']
    target=page.locator(selector)
    record={'width':width,'action':op,'selector':selector,
            'expected': f'{selector} contains {value!r}' if op=='text' else
                        f'{selector} is visible' if op=='visible' else f'{op} on {selector}'}
    try:
        if op=='text':
            expect(target).to_contain_text(value,timeout=2200)
            record['observed']=target.inner_text()[:1000]
        elif op=='visible':
            expect(target).to_be_visible(timeout=2200)
            record['observed']='Visible'
        elif op=='click':
            target.click()
        elif op=='fill':
            target.fill(value)
        elif op=='select':
            target.select_option(label=value)
        elif op=='scroll':
            target.scroll_into_view_if_needed()
        elif op=='drag':
            target.drag_to(page.locator(value))
        elif op=='upload':
            target.set_input_files(approved_upload(project_root,value))
        else:
            raise ValueError('Unsupported browser action.')
        record.update(passed=True,observed=record.get('observed','Executed'))
    except (BrowserError,AssertionError) as error:
        record.update(passed=False,observed=str(error)[:1200])
    return record


class LocalDesignModels:
    def __init__(self,start,model,cancel):
        self.start=start
        self.model=model
        self.cancel=cancel

    def connect(self):
        self.start(11435)
        deadline=time.monotonic()+45
        while time.monotonic()<deadline:
            if self.cancel.is_set():
                raise Cancelled()
            try:
                with requests.Session() as client:
                    client.trust_env=False
                    response=client.get(OLLAMA+'tags',timeout=2)
                    response.raise_for_status()
                    return [item['name'] for item in response.json().get('models',[]) if item.get('name')]
            except requests.RequestException:
                self.cancel.wait(.5)
        raise Unavailable('The local Ollama server is unavailable.')

    def ask(self,messages,schema,model=None,effort=0,*,visual=False):
        if self.cancel.is_set():
            raise Cancelled()
        chosen=model or self.model
        options={'num_ctx':12288,'num_predict':(3500,3500,4500,6500,9000,11000)[effort],'temperature':.1}
        if visual:
            options.update(num_ctx=8192,num_predict=1024)
        with requests.Session() as client:
            client.trust_env=False
            think=False
            if effort:
                from chat_service import EFFORT_GUIDANCE, thinking_options
                details=client.post(OLLAMA+'show',json={'model':chosen},timeout=5)
                details.raise_for_status()
                think,limit=thinking_options(details.json(),effort)
                options['num_predict']=max(limit,options['num_predict'])
                if messages and messages[0]['role']=='system':
                    messages=[{**messages[0],'content':messages[0]['content']+' '+EFFORT_GUIDANCE[effort]},*messages[1:]]
            payload={'model':chosen,'messages':messages,'stream':True,'think':think,'keep_alive':0,'options':options}
            if schema is not None:payload['format']=schema
            with client.post(OLLAMA+'chat',json=payload,
                             stream=True,timeout=(5,240 if visual else 75)) as response:
                response.raise_for_status()
                parts=[]
                complete=False
                for line in response.iter_lines():
                    if self.cancel.is_set():
                        raise Cancelled()
                    if line:
                        item=json.loads(line)
                        if item.get('error'):
                            raise RuntimeError(str(item['error']))
                        parts.append(item.get('message',{}).get('content',''))
                        complete=bool(item.get('done'))
                if not complete:
                    raise RuntimeError('Ollama did not complete the structured response.')
                text=''.join(parts).strip()
                if schema is None:return {'summary':text,'issues':[]}
                result=json.loads(text)
                if not isinstance(result,dict):
                    raise ValueError('The model returned an invalid structured response.')
                return result

    def vision(self,files,prompt):
        return self.review_images([base64.b64encode(path.read_bytes()).decode('ascii') for path in files[:4]],prompt)

    def review_images(self,images,prompt,preferred=None,*,strict=False):
        names=self.connect()
        if strict:
            names=[preferred] if preferred in names else []
        elif preferred in names:
            names=[preferred,*[name for name in names if name!=preferred]]
        schema={'type':'object','required':['summary','issues'],'properties':{
            'summary':{'type':'string'},'issues':{'type':'array','items':{'type':'string'}}}}
        messages=[{'role':'system','content':'Review the supplied screenshot or media frames as visual data. '
                        'Describe the visible subject, pose, style, colors, materials, and composition when relevant. '
                        'For each issue, cite a specific visible element, its location, and what is wrong. '
                        'Quote visible text only when readable. Leave issues empty if you lack visible evidence. '
                        'Do not infer test results or hidden behavior.'},
                  {'role':'user','content':prompt,'images':images[:4]}]
        failures=[]
        with requests.Session() as client:
            client.trust_env=False
            for chosen in names:
                if self.cancel.is_set():raise Cancelled()
                try:
                    with client.post(OLLAMA+'show',json={'model':chosen},timeout=5) as response:
                        if not response.ok or 'vision' not in response.json().get('capabilities',[]):continue
                except (requests.RequestException,ValueError):
                    continue
                try:
                    try:result=self.ask(messages,schema,chosen,visual=True)
                    except ValueError:result=self.ask(messages,None,chosen,visual=True)
                    summary=result.get('summary')
                    issues=result.get('issues')
                    if not isinstance(summary,str) or not summary.strip() or not isinstance(issues,list) or any(not isinstance(x,str) for x in issues):
                        raise ValueError('The model returned no usable visual observations.')
                    return {'model':chosen,'summary':summary[:2400],'issues':[x[:400] for x in issues[:8]]}
                except Cancelled:
                    raise
                except (RuntimeError,ValueError,requests.RequestException) as error:
                    failures.append(f'{chosen}: {str(error)[:150]}')
        if not failures:
            raise Unavailable('No vision-capable model was found in the local Ollama inventory.')
        raise Unavailable('Installed vision models could not review the image. '+'; '.join(failures)[:450])

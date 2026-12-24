"""Opt-in, checksum-verified public Hugging Face weights for imported workflows."""
import asyncio
import hashlib
import json
import os
import re
import secrets
import shutil
import tempfile
import time
from pathlib import Path
from threading import Event, Thread, Lock
from urllib.parse import quote, unquote, urljoin, urlsplit

import requests

FOLDERS = frozenset("checkpoints diffusion_models text_encoders vae loras controlnet clip_vision upscale_models embeddings audio_encoders model_patches vae_approx style_models classifiers geometry_estimation background_removal".split())
ALIASES = {"unet": "diffusion_models", "clip": "text_encoders"}
APP_HOSTS = {"127.0.0.1:8188", "127.0.0.1:8190"}
MAX_BYTES = 48 * 1024**3
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_. -]{0,119}\Z")
RESERVED = re.compile(r"(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)")
REF = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}\Z")
plans = {}
jobs = {}
journal_lock = Lock()


def checkpoint(base):
    return Path(base).resolve() / '.creative-studio-import-download.json'


def write_checkpoint(base, key, plan):
    path = checkpoint(base)
    with journal_lock:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.studio-import-journal-', suffix='.tmp', mode='w',
                                         encoding='utf-8', delete=False) as file:
            scratch = Path(file.name)
            json.dump({'id':key, 'plan':{k:v for k,v in plan.items() if k!='expires'}},file)
        try:os.replace(scratch,path)
        finally:scratch.unlink(missing_ok=True)


def clear_checkpoint(base, key):
    path = checkpoint(base)
    with journal_lock:
        try: record=json.loads(path.read_text(encoding='utf-8'))
        except (OSError,ValueError):return
        if record.get('id') == key:
            path.unlink(missing_ok=True)


def partial_file(target, checksum):
    token=hashlib.sha256((target.name+'|'+checksum).encode()).hexdigest()[:24]
    partial=target.parent/('.studio-import-'+token+'.part')
    if partial.resolve()!=partial:
        raise ValueError('The saved download points to a redirected file.')
    return partial


def component(value):
    return bool(NAME.fullmatch(value) and not value.endswith((".", " ")) and not RESERVED.match(value))


def parse_source(value):
    url = urlsplit(str(value))
    if url.scheme != "https" or url.netloc.lower() != "huggingface.co" or url.query or url.fragment:
        raise ValueError("Only public Hugging Face model file links are supported for direct download.")
    owner, repo, action, ref, *parts = [unquote(part) for part in url.path.lstrip("/").split("/")]
    if not parts or len(parts) > 10 or action not in {"resolve", "blob"} or not all(REF.fullmatch(p) for p in (owner, repo, ref)):
        raise ValueError("Use a Hugging Face link to the exact model file.")
    if not all(component(p) for p in parts):
        raise ValueError("The publisher file has an unsupported path.")
    return owner + "/" + repo, ref, "/".join(parts)


def target_file(base, folder, name):
    folder = ALIASES.get(folder, folder)
    parts = name.replace("\\", "/").split("/")
    if folder not in FOLDERS or len(parts) > 5 or not all(component(p) for p in parts):
        raise ValueError("This model location is not supported for direct installation.")
    if Path(parts[-1]).suffix.lower() not in {".safetensors", ".gguf"}:
        raise ValueError("Direct install only supports .safetensors and .gguf weights.")
    base = Path(base).resolve()
    target = base.joinpath(folder, *parts)
    if target.resolve() != target or not target.is_relative_to(base):
        raise ValueError("This model folder redirects outside its normal path. Use your model manager instead.")
    return folder, target


def session():
    client = requests.Session()
    client.trust_env = False
    return client


def metadata(client, endpoint, **params):
    with client.get("https://huggingface.co/api/models/" + endpoint, params=params, timeout=(5, 7), allow_redirects=False) as response:
        if response.status_code in (401, 403, 404):
            raise ValueError("This source is unavailable or requires publisher access.")
        if response.status_code != 200:
            raise ValueError("Could not verify the Hugging Face source (HTTP %s)." % response.status_code)
        return response.json()


def plan_model(base, data):
    source = data.get("url", "")
    if not isinstance(source, str) or len(source) > 1800:
        raise ValueError("Invalid publisher link.")
    folder, target = target_file(base, str(data.get("folder", "")), str(data.get("name", "")))
    if target.exists():
        raise ValueError("A file with that name already exists; no file was overwritten.")
    repo, ref, path = parse_source(source)
    if path.rsplit("/", 1)[-1].casefold() != target.name.casefold():
        raise ValueError("Publisher filename does not exactly match the workflow dependency.")
    with session() as client:
        info = metadata(client, repo + "/revision/" + quote(ref, safe=""), blobs="true")
    revision = info.get("sha", "")
    sibling = next((x for x in info.get("siblings", []) if x.get("rfilename") == path), {})
    checksum = (sibling.get("lfs") or {}).get("sha256", "")
    size = sibling.get("size") or (sibling.get("lfs") or {}).get("size")
    if not re.fullmatch(r"[a-f0-9]{40}", revision) or not re.fullmatch(r"[a-f0-9]{64}", checksum) or type(size) is not int or not 0 < size <= MAX_BYTES:
        raise ValueError("No verified file size and SHA-256 were available, or the file is above 48 GiB.")
    anchor = next((p for p in (target.parent, *target.parents) if p.is_dir()), None)
    fragment=partial_file(target,checksum)
    existing=fragment.stat().st_size if fragment.is_file() else 0
    if anchor is None or shutil.disk_usage(anchor).free < size-min(size,existing) + 256*1024**2:
        raise ValueError("Not enough free disk space for this file.")
    url = "https://huggingface.co/%s/resolve/%s/%s" % (repo, revision, quote(path, safe="/"))
    card = info.get("cardData") or {}
    license_name = str(card.get("license") or next((tag[8:] for tag in info.get("tags", []) if tag.startswith("license:")), "See publisher terms"))[:100]
    return dict(repo=repo, url=url, name=str(data["name"]), folder=folder, target=str(target), size=size,
                sha256=checksum, revision=revision, license=license_name, expires=time.monotonic()+600)


def response_stream(client, url, offset=0):
    for _ in range(7):
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        if (parsed.scheme != "https" or parsed.netloc != host or not
                (host in {"huggingface.co", "hf.co"} or host.endswith((".huggingface.co", ".hf.co")))):
            raise ValueError("Download redirected outside Hugging Face's servers.")
        response = client.get(url, stream=True, allow_redirects=False, timeout=(10, 45),
                              headers={"Accept-Encoding":"identity",**({"Range":f"bytes={offset}-"} if offset else {})})
        if response.status_code in {301, 302, 303, 307, 308}:
            url = urljoin(url, response.headers.get("Location", ""))
            response.close()
            continue
        if response.status_code not in (200,206):
            status = response.status_code
            response.close()
            raise ValueError("Publisher download failed (HTTP %s)." % status)
        return response
    raise ValueError("Too many publisher redirects.")


def download(base, plan, job, ticket=None):
    partial=None
    remove=False
    try:
        _, target = target_file(base, plan["folder"], plan["name"])
        target.parent.mkdir(parents=True, exist_ok=True)
        partial=partial_file(target,plan['sha256'])
        offset=partial.stat().st_size if partial.is_file() else 0
        if offset>plan['size']:
            partial.unlink()
            offset=0
        if target.exists() or shutil.disk_usage(target.parent).free < plan["size"]-offset + 256*1024**2:
            raise ValueError("The file already exists or there is not enough free disk space.")
        digest=hashlib.sha256()
        job['received']=offset
        if offset:
            with partial.open('rb') as existing:
                for block in iter(lambda:existing.read(2*1024**2),b''):
                    if job['stop'].is_set():raise InterruptedError()
                    digest.update(block)
        if offset<plan['size']:
            with session() as client, response_stream(client,plan['url'],offset) as response:
                if response.status_code==206:
                    if response.headers.get('Content-Range')!=f"bytes {offset}-{plan['size']-1}/{plan['size']}":
                        raise ValueError('Publisher did not honor the saved download offset.')
                else:
                    # Range not supported. Deliberately restart rather than appending.
                    offset=0
                    digest=hashlib.sha256()
                    job['received']=0
                with partial.open('ab' if offset else 'wb') as handle:
                    for block in response.iter_content(2*1024**2):
                        if job['stop'].is_set():raise InterruptedError()
                        job['received']+=len(block)
                        if job['received']>plan['size']:
                            remove=True
                            raise ValueError('The download exceeded its published size.')
                        digest.update(block)
                        handle.write(block)
        if job['stop'].is_set():raise InterruptedError()
        if job['received'] != plan['size']:
            raise ValueError('The download ended early. Partial data was kept.')
        if digest.hexdigest()!=plan['sha256']:
            remove=True
            raise ValueError('The file checksum did not match. The invalid partial was removed.')
        if target_file(base,plan['folder'],plan['name'])[1]!=target:
            raise ValueError('The model destination changed.')
        os.link(partial,target)
        remove=True
        if ticket:clear_checkpoint(base,ticket)
        job.update(state='complete',message='Installed and checksum verified.')
    except InterruptedError:
        remove=True
        if ticket:clear_checkpoint(base,ticket)
        job.update(state='cancelled',message='Cancelled. No model was installed.')
    except (OSError,ValueError,requests.RequestException) as exc:
        msg=str(exc) if type(exc) is ValueError else 'Download interrupted. Partial data was kept.'
        job.update(state='failed',message=msg)
    finally:
        if partial and remove:
            try:partial.unlink(missing_ok=True)
            except OSError:pass


def begin_download(base,key,plan):
    while len(jobs)>=12:jobs.pop(next(iter(jobs)))
    job=jobs[key]=dict(state='running',received=0,size=plan['size'],message='Downloading',stop=Event())
    Thread(target=download,args=(base,plan,job,key),daemon=True).start()
    return job


def install_routes():
    import folder_paths
    from aiohttp import web
    from server import PromptServer

    @PromptServer.instance.routes.post("/creative-studio/model-import/{command}")
    async def importer(request):
        host = request.headers.get("Host", "")
        if (host not in APP_HOSTS or request.remote not in {"127.0.0.1", "::1"} or
                request.headers.get("Origin") != "http://" + host or
                request.headers.get("X-Creative-Studio-Import") != "1" or
                request.content_type != "application/json"):
            raise web.HTTPForbidden()
        if not 0 < (request.content_length or 0) < 8192:
            raise web.HTTPBadRequest()
        try:
            data = await request.json()
            if not isinstance(data, dict):
                raise ValueError("Invalid request.")
            base = folder_paths.models_dir
            command = request.match_info["command"]
            if command == "plan":
                plan = await asyncio.to_thread(plan_model, base, data)
                for key in list(plans):
                    if plans[key]["expires"] < time.monotonic() or len(plans) >= 30:
                        plans.pop(key, None)
                key = secrets.token_urlsafe(22)
                plans[key] = plan
                return web.json_response({**{k: v for k,v in plan.items() if k not in {"expires", "target"}}, "id": key})
            key = data.get("id")
            if not isinstance(key, str):
                raise ValueError("Missing download reference.")
            if command == "start":
                if data.get("approved") is not True:
                    raise ValueError("Download approval is required.")
                plan = plans.get(key)
                if not plan or plan["expires"] < time.monotonic():
                    raise ValueError("This review expired. Check the file again before downloading.")
                if any(x["state"] == "running" for x in jobs.values()):
                    raise ValueError("A workflow model is already downloading.")
                write_checkpoint(base,key,plan)
                plans.pop(key,None)
                job=begin_download(base,key,plan)
            elif command=='resume':
                job=jobs.get(key)
                if not job or job['state']=='failed':
                    if any(x['state']=='running' for x in jobs.values()):
                        raise ValueError('A workflow model is already downloading.')
                    try:record=json.loads(checkpoint(base).read_text(encoding='utf-8'))
                    except (OSError,ValueError):
                        return web.json_response({'state':'not-pending','message':'No unfinished workflow model download.'})
                    if record.get('id')!=key:
                        return web.json_response({'state':'not-pending','message':'No unfinished workflow model download.'})
                    saved=record.get('plan')
                    if not isinstance(saved,dict):
                        raise ValueError('The saved download record is damaged.')
                    _,target=target_file(base,str(saved.get('folder','')),str(saved.get('name','')))
                    if target.is_file() and target.stat().st_size==saved.get('size'):
                        def existing_digest():
                            with target.open('rb') as stream:
                                return hashlib.file_digest(stream,'sha256').hexdigest()
                        if await asyncio.to_thread(existing_digest)==saved.get('sha256'):
                            clear_checkpoint(base,key)
                            return web.json_response({'state':'complete','size':saved['size'],'received':saved['size'],'message':'Already installed and checksum verified.'})
                    plan=await asyncio.to_thread(plan_model,base,saved)
                    if any(plan[k]!=saved.get(k) for k in ('revision','sha256','size','target','url')):
                        raise ValueError('The approved file or destination changed. Review this download again.')
                    active=jobs.get(key)
                    if active and active['state']=='running':job=active
                    elif any(x['state']=='running' for x in jobs.values()):raise ValueError('Another workflow model is already downloading.')
                    else:job=begin_download(base,key,plan)
            elif command in {"status","cancel"}:
                job = jobs.get(key)
                if not job:
                    raise ValueError("This download is no longer listed.")
                if command == 'cancel':
                    clear_checkpoint(base,key)
                    if job['state']=='running':job['stop'].set()
            else:
                raise ValueError("Unknown action.")
            return web.json_response({k:v for k,v in job.items() if k != "stop"})
        except ValueError as exc:
            return web.json_response({"error": str(exc)[:250]})
        except (OSError, requests.RequestException):
            return web.json_response({"error": "The model source or destination could not be reached."})

"""Bounded parallel, resumable, hash-verified model transfers."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor,as_completed
import threading,time,hashlib,requests,json
from job_control import Cancelled
_transfers=threading.BoundedSemaphore(8)
_paths_lock=threading.Lock();_paths={}

def cleanup_folders(paths,managed_root):
    import shutil
    managed_root=Path(managed_root).resolve()
    for value in paths:
        path=Path(value)
        if path.resolve()!=path or not path.is_relative_to(managed_root) or path==managed_root:raise ValueError('Unsafe cancellation cleanup path')
        with _paths_lock:
            active=any(guard.locked() and Path(name).is_relative_to(path) for name,guard in _paths.items())
            if not active and path.is_dir():shutil.rmtree(path)

def cleanup_install(root,fresh_files,fresh_folders,protected=None):
    root=Path(root).resolve();protected={str(Path(p).resolve()) for p in protected or []}
    for value in fresh_files:
        path=Path(value)
        if path.resolve()!=path or not path.is_relative_to(root):raise ValueError('Invalid model cancellation path')
        with _paths_lock:
            guard=_paths.get(str(path))
            if str(path) not in protected and not (guard and guard.locked()) and path.is_file():path.unlink()
    safe=[folder for folder in fresh_folders if not any(Path(p).is_relative_to(folder) for p in protected)]
    cleanup_folders(safe,root)

def verified(path,file):
    if not path.is_file() or path.stat().st_size!=file['size']:return False
    digest=hashlib.sha256() if file.get('sha256') else hashlib.sha1()
    if not file.get('sha256'):digest.update(('blob '+str(file['size'])+'\0').encode())
    with path.open('rb') as source:
        for block in iter(lambda:source.read(8*1024*1024),b''):digest.update(block)
    return digest.hexdigest()==(file.get('sha256') or file.get('git_sha1'))

def download_ranges(url, auth, partial, size, event, report):
    """Try three connections for a large file within the global connection limit."""
    import shutil
    import tempfile
    if size < 256 * 1024**2 or partial.exists():
        return False
    reserved = 0
    try:
        for _ in range(2):
            if not _transfers.acquire(blocking=False):
                return False
            reserved += 1
        # Probe the final host before allocating temporary segment files.
        with requests.get(url, headers={**auth, 'Range':'bytes=0-0', 'Accept-Encoding':'identity'},
                          stream=True, timeout=(15, 20)) as response:
            if response.status_code != 206 or response.headers.get('Content-Range') != f'bytes 0-0/{size}':
                return False
        with tempfile.TemporaryDirectory(prefix='model-ranges-', dir=partial.parent) as temporary:
            def segment(index):
                first, end = size * index // 3, size * (index + 1) // 3
                target = Path(temporary)/str(index)
                headers = {**auth,'Range':f'bytes={first}-{end-1}','Accept-Encoding':'identity'}
                with requests.get(url,headers=headers,stream=True,timeout=(15,30)) as response:
                    if response.status_code != 206 or response.headers.get('Content-Range') != f'bytes {first}-{end-1}/{size}':
                        raise ValueError('Server did not return the requested range')
                    count = 0
                    with target.open('wb') as out:
                        for chunk in response.iter_content(1024*1024):
                            if event.is_set():raise Cancelled()
                            count += len(chunk)
                            if count > end-first:raise ValueError('Oversized model range')
                            out.write(chunk)
                            report(len(chunk))
                    if count != end-first:raise ValueError('Incomplete model range')
                return target
            with ThreadPoolExecutor(max_workers=3) as pool:
                parts = list(pool.map(segment, range(3)))
            with partial.open('wb') as out:
                for part in parts:
                    if event.is_set():raise Cancelled()
                    with part.open('rb') as source:shutil.copyfileobj(source,out,1024*1024)
                    part.unlink()
        return True
    except (requests.RequestException, ValueError, OSError):
        return False
    finally:
        for _ in range(reserved):_transfers.release()


def download(files,state,event,headers=None,workers=8,cleanup_roots=None,app=None,resumable=False):
    from shared_weights import candidates,reuse
    index=candidates(app,files) if app else {}
    external_index=candidates(app,files,external_only=True) if app else {}
    external={path for candidates_for_size in external_index.values() for path in candidates_for_size}
    for size,paths in external_index.items():index.setdefault(size,[]).extend(paths)
    digests={}
    digest_guard=threading.Lock()
    cleanup_roots=[Path(p).resolve() for p in cleanup_roots or [] if not Path(p).exists()]
    initial_partials={str(Path(f['destination']).with_suffix(Path(f['destination']).suffix+'.catalog-download').resolve()) for f in files if Path(f['destination']).with_suffix(Path(f['destination']).suffix+'.catalog-download').exists()}
    unique={str(Path(f['destination']).resolve()):f for f in files};files=sorted(unique.values(),key=lambda file:file['size'],reverse=True);sizes={f['destination']:f['size'] for f in files};done={k:0 for k in sizes};finished=set();active=set();lock=threading.Lock();started=time.monotonic();total=sum(sizes.values());received=0
    def progress():
        count=sum(done.values());elapsed=max(.01,time.monotonic()-started)
        state.update(stage='Download',files_completed=len(finished),files_total=len(files),files_active=len(active),downloaded_bytes=count,total_download_bytes=total,
            percent=round(100*count/total,1) if total else 100,overall_percent=round(100*count/max(total,1)/3,1),
            eta=(total-count)/(received/elapsed) if received and count<total else None,eta_updated_at=time.time(),transfer_bytes_per_second=round(received/elapsed),message=f'Downloading · {count/1e9:.2f} / {total/1e9:.2f} GB · {len(finished)}/{len(files)} files verified · {len(active)} active'+(f' · {received/elapsed/1e6:.1f} MB/s' if received else ''))
    def transfer_locked(f):
        nonlocal received
        if event.is_set():raise Cancelled()
        path=Path(f['destination']);key=f['destination'];path.parent.mkdir(parents=True,exist_ok=True);partial=path.with_suffix(path.suffix+'.catalog-download')
        if verified(path,f):
            with lock:done[key]=f['size'];finished.add(key);progress()
            return
        with digest_guard:
            matching={f['size']:list(index.get(f['size'],[]))}
        if reuse(path,f,matching,event,app=app,external=external):
            with lock:
                state['reused_bytes']=state.get('reused_bytes',0)+f['size']
                done[key]=f['size'];finished.add(key);progress()
            return
        with lock:active.add(key);progress()
        try:
            restart_from_zero = False
            for attempt in range(3):
                if event.is_set():raise Cancelled()
                offset=partial.stat().st_size if not restart_from_zero and partial.is_file() else 0
                if offset>f['size']:partial.unlink();offset=0
                with lock:done[key]=offset;progress()
                try:
                    if offset<f['size']:
                        url=f.get('url') or f"https://huggingface.co/{f['repo']}/resolve/{f['revision']}/{f['name']}?download=true"
                        from urllib.parse import urlparse
                        parsed=urlparse(url)
                        if parsed.scheme!='https' or parsed.hostname not in {'huggingface.co','www.modelscope.ai','modelscope.cn','github.com'}:raise ValueError('Unapproved model download host')
                        auth=(headers or {}) if parsed.hostname=='huggingface.co' else {}
                        def report_segment(count):
                            nonlocal received
                            with lock:
                                received+=count;done[key]+=count;progress()
                        if not resumable and not restart_from_zero and attempt==0 and workers>=3 and len(files)<workers and not offset and download_ranges(url,auth,partial,f['size'],event,report_segment):
                            pass
                        else:
                            with lock:done[key]=offset;progress()
                            with requests.get(url,headers={**auth,'Accept-Encoding':'identity',**({'Range':f'bytes={offset}-'} if offset else {})},stream=True,timeout=(30,60)) as response:
                                if offset and response.status_code == 416:
                                    # Remote no longer accepts this offset. Keep the existing
                                    # partial until a replacement response has valid headers.
                                    restart_from_zero = True
                                response.raise_for_status()
                                if response.status_code==206:
                                    expected=f'bytes {offset}-{f["size"]-1}/{f["size"]}'
                                    if response.headers.get('Content-Range')!=expected:
                                        if offset:
                                            restart_from_zero = True
                                        raise ValueError('Server did not honor the saved download offset.')
                                elif response.status_code==200:
                                    offset=0
                                else:raise ValueError('Unexpected download response.')
                                with partial.open('ab' if offset else 'wb') as target:
                                    # If the replacement itself pauses, resume its new prefix.
                                    restart_from_zero = False
                                    for chunk in response.iter_content(1024*1024):
                                        if event.is_set():raise Cancelled()
                                        if chunk:
                                            target.write(chunk);offset+=len(chunk)
                                            with lock:received+=len(chunk);done[key]=min(offset,f['size']);progress()
                    if not verified(partial,f):
                        if partial.is_file():partial.unlink()
                        raise ValueError('Checksum verification failed for '+f['name'])
                    partial.replace(path)
                    with lock:done[key]=f['size'];finished.add(key);progress()
                    return
                except (requests.RequestException,ValueError):
                    if attempt==2:raise
                    if event.wait(1+attempt):raise Cancelled()
        except Exception:
            event.set();raise
        finally:
            with lock:active.discard(key);progress()
    def transfer(f):
        with _paths_lock:path_lock=_paths.setdefault(str(Path(f['destination']).resolve()),threading.Lock())
        while not path_lock.acquire(timeout=.2):
            if event.is_set():raise Cancelled()
        try:
            while not _transfers.acquire(timeout=.2):
                if event.is_set():raise Cancelled()
            try:
                if not app or not f.get('sha256'):return transfer_locked(f)
                with digest_guard:
                    guard=digests.setdefault(f['sha256'],threading.Lock())
                with guard:
                    transfer_locked(f)
                    with digest_guard:
                        index.setdefault(f['size'],[]).append(Path(f['destination']))
            finally:_transfers.release()
        finally:path_lock.release()
    with ThreadPoolExecutor(max_workers=max(1,min(workers,8))) as pool:
        errors=[]
        for future in as_completed([pool.submit(transfer,file) for file in files]):
            try:future.result()
            except Exception as error:errors.append(error)
        if event.is_set() and not errors:errors.append(Cancelled())
        if errors:
            failure=next((error for error in errors if not isinstance(error,Cancelled)),errors[0])
            if isinstance(failure,Cancelled) and not resumable:
                # Every transfer has joined before touching its owned files.
                # Existing folders and pre-existing resume data remain intact.
                for file in files:
                    path=Path(file['destination']);part=path.with_suffix(path.suffix+'.catalog-download').resolve()
                    with _paths_lock:guard=_paths.setdefault(str(path.resolve()),threading.Lock())
                    if guard.acquire(blocking=False):
                        try:
                            if part.is_file():part.unlink()
                        finally:guard.release()
                import shutil
                for root in cleanup_roots:
                    # Only a specific model folder recorded as absent before
                    # this request can be removed; never an existing/shared root.
                    if root.is_dir() and len(root.parts)>3:shutil.rmtree(root)
                state['cancellation_cleanup']='New model folders and incomplete files removed; existing shared data kept.'
            raise failure
    if app and finished:
        from shared_weights import connect_background
        connect_background(app)
    return {'verified_files':len(finished),'bytes':total}

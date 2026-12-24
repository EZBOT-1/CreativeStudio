import requests,pathlib,hashlib,time,sys,os
def fetch(root,repo,rev,groups=(),report=print,only=None):
    info=requests.get('https://huggingface.co/api/models/'+repo+'/revision/'+rev+'?blobs=true',timeout=30)
    info.raise_for_status()
    for row in info.json()['siblings']:
        name=row['rfilename']
        if only is not None and name not in only:continue
        if name.startswith('.') or name.startswith('assets/') or ('/' in name and name.split('/')[0] not in groups):continue
        dst=root/name
        if not dst.resolve().is_relative_to(root.resolve()):raise ValueError(name)
        dst.parent.mkdir(parents=True,exist_ok=True)
        tmp=dst.with_suffix(dst.suffix+'.part')
        size=row['size']
        def valid(path):
            if not path.exists() or path.stat().st_size!=size:return False
            if row.get('lfs'):
                with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()==row['lfs']['sha256']
            return hashlib.sha1(b'blob '+str(size).encode()+b'\0'+path.read_bytes()).hexdigest()==row['blobId']
        if valid(dst):continue
        for i in range(5):
            if valid(tmp):break
            n=tmp.stat().st_size if tmp.exists() and tmp.stat().st_size<size else 0
            try:
                with requests.get('https://huggingface.co/'+repo+'/resolve/'+rev+'/'+name,headers={'Range':f'bytes={n}-'} if n else {},stream=True,timeout=90) as r:
                    if r.status_code not in (200,206):raise RuntimeError('Download HTTP '+str(r.status_code)+' for '+name)
                    if r.status_code==206 and not r.headers.get('Content-Range','').startswith(f'bytes {n}-'):raise RuntimeError('Wrong data range')
                    with tmp.open('ab' if r.status_code==206 else 'wb') as f:
                        for chunk in r.iter_content(4194304):
                            f.write(chunk)
                            if f.tell()%134217728<len(chunk) or f.tell()==size:report(f'{name} {f.tell()}/{size}')
                break
            except (requests.RequestException,RuntimeError) as exc:
                if i==4:raise RuntimeError('Could not download '+name+' ('+type(exc).__name__+')') from None
                time.sleep(2+i)
        if not valid(tmp):raise RuntimeError('Integrity check failed for '+name)
        os.replace(tmp,dst)
CAS=('Dyfcalid/code-any-shape-4b','6d3cb28aff374fb8b54148b7d9e088ff0a48af74')
BLIP=('weikaih/BLIP-3D','49cecaf99d8e9f1b716429fa45a31712c41431d9')
if __name__=='__main__':fetch(pathlib.Path(sys.argv[1]),*CAS)

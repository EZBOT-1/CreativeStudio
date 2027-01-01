"""Private bounded parent/worker protocol; not a general command service."""
from pathlib import Path
import hashlib,json,os,re,stat,threading,time,uuid,secrets,shutil
SCHEMA=1
MAX_REQUEST=1024
MAX_JSON=65536
MAX_INPUT=32_000_000
MAX_RESULT=150_000_000
HEX32=re.compile('[a-f0-9]{32}')
HEX64=re.compile('[a-f0-9]{64}')

def canonical(value):
 return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode()
def sha(path):
 with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def identity_sha(value):
 return hashlib.sha256(canonical(value)).hexdigest()
def safe(path,base=None,folder=False):
 p=Path(path)
 if not p.is_absolute() or '..' in p.parts or p.resolve(strict=True)!=p or str(p).startswith(('\\\\','//')):
  raise ValueError('Original local path required')
 if base is not None and not p.is_relative_to(base):raise ValueError('Private path escaped')
 for x in (p,*p.parents):
  s=x.lstat()
  if x.is_symlink() or getattr(s,'st_file_attributes',0)&0x400:raise ValueError('Redirected private path')
 if not (stat.S_ISDIR(p.stat().st_mode) if folder else stat.S_ISREG(p.stat().st_mode)):
  raise ValueError('Invalid private file type')
 return p
def read_json(path,limit=MAX_JSON):
 with safe(path).open('rb') as f:raw=f.read(limit+1)
 if len(raw)>limit:raise ValueError('Oversized private protocol document')
 value=json.loads(raw)
 if not isinstance(value,dict):raise ValueError('Invalid protocol JSON')
 return value
def write_new(path,value):
 if path.exists() or path.is_symlink():raise FileExistsError('Expected fresh private protocol result')
 temp=path.with_name('.'+path.name+'-'+uuid.uuid4().hex)
 try:
  payload=canonical(value)
  if len(payload)>MAX_JSON:raise ValueError('Oversized private document')
  with temp.open('xb') as f:f.write(payload)
  if os.name=='nt':temp.rename(path)
  else:os.link(temp,path)
 finally:temp.unlink(missing_ok=True)
def parse_request(line,session,identity):
 if len(line)>MAX_REQUEST or not line.endswith(b'\n'):raise ValueError('Invalid bounded request')
 msg=json.loads(line)
 if type(msg)!=dict or set(msg)!={'schema','session','identity','job','input_sha256'} or type(msg['schema'])!=int or msg['schema']!=SCHEMA or msg['session']!=session or msg['identity']!=identity:
  raise ValueError('Invalid session or request shape')
 if not all(isinstance(msg[k],str) for k in ('job','input_sha256')) or not HEX32.fullmatch(msg['job']) or not HEX64.fullmatch(msg['input_sha256']):
  raise ValueError('Invalid private job identity')
 return msg
def job_for(root,request):
 base=safe(root/'jobs',root,folder=True)
 job=safe(base/request['job'],base,folder=True)
 ref=safe(job/'input'/'reference.png',job)
 if ref.stat().st_size>MAX_INPUT or ref.stat().st_size<=0 or sha(ref)!=request['input_sha256']:
  raise ValueError('Prepared input identity or size differs')
 if any((job/n).exists() or (job/n).is_symlink() for n in ('result.glb','result.tmp','report.json','reply.json','stage.txt')):
  raise ValueError('Job output already exists')
 return job,ref
def validate_reply(root,request):
 job=safe(root/'jobs'/request['job'],root,folder=True)
 msg=read_json(job/'reply.json')
 required={'schema','session','identity','job','input_sha256','result_sha256','result_bytes','status'}
 if set(msg)!=required or any(msg.get(k)!=request[k] for k in ('schema','session','identity','job','input_sha256')) or msg['status']!='ok':
  raise ValueError('Worker reply identity or status failed')
 if type(msg['result_bytes'])!=int or not 1<=msg['result_bytes']<=MAX_RESULT or not isinstance(msg['result_sha256'],str) or not HEX64.fullmatch(msg['result_sha256']):
  raise ValueError('Invalid bounded output metadata')
 result=safe(job/'result.glb',job)
 if result.stat().st_size!=msg['result_bytes'] or sha(result)!=msg['result_sha256']:
  raise ValueError('Result bytes failed exact verification')
 return result,job
class Cancelled(RuntimeError):pass

class Session:
 """Serial exclusive process, idle expiration and immutable identity.
 Factory returns a context manager that owns/terminates only its own process.
 """
 def __init__(self,root,factory,*,idle_seconds=45,max_jobs=3,timeout=1800,poll_seconds=.12):
  if not 0<idle_seconds<=60 or not 1<=max_jobs<=3 or not 0<timeout<=1800 or not 0<poll_seconds<=1:
   raise ValueError('Outside bounded persistent research limits')
  self.root=safe(Path(root),folder=True);self.factory=factory;self.idle_seconds=idle_seconds;self.max_jobs=max_jobs;self.timeout=timeout;self.poll_seconds=poll_seconds
  self.lock=threading.Lock();self.manager=None;self.proc=None;self.key=None;self.session=None;self.workspace=None;self.jobs=0;self.timer=None;self.serial=0;self.last_workspace=None
 def _close(self):
  if self.timer:self.timer.cancel();self.timer=None
  proc,manager=self.proc,self.manager
  self.proc=self.manager=self.key=self.session=self.workspace=None;self.jobs=0
  if proc is not None:
   try:
    if proc.stdin is not None:proc.stdin.close()
    proc.wait(timeout=2)
   except (OSError,TimeoutError):
    pass
   except __import__('subprocess').TimeoutExpired:
    pass
   finally:
    manager.__exit__(None,None,None)
 def release(self,serial=None):
  if not self.lock.acquire(False):return False
  try:
   if serial is not None and serial!=self.serial:return False
   exists=self.proc is not None
   self._close();return exists
  finally:self.lock.release()
 def _start(self,identity,event):
  self.workspace=self.root/uuid.uuid4().hex;self.workspace.mkdir()
  self.last_workspace=self.workspace
  (self.workspace/'jobs').mkdir()
  self.session=secrets.token_hex(32);self.key=identity_sha(identity);self.jobs=0
  write_new(self.workspace/'session.json',{'schema':SCHEMA,'session':self.session,'identity':identity,'identity_sha256':self.key})
  self.manager=self.factory(self.workspace,event,identity)
  try:self.proc=self.manager.__enter__()
  except BaseException:
   self.manager=self.proc=self.key=self.workspace=self.session=None
   raise
  if self.proc.stdin is None:self._close();raise RuntimeError('Missing private stdin pipe')
 def run(self,identity,reference,event,poll=lambda job:None):
  # Avoid indefinite queued callers when cancellation races the session lock.
  while not self.lock.acquire(timeout=.1):
   if event.is_set():raise Cancelled('Canceled waiting for the private worker')
  try:
   if event.is_set():
    self._close();raise Cancelled('Canceled before worker dispatch')
   self.serial+=1
   if self.timer:self.timer.cancel();self.timer=None
   key=identity_sha(identity)
   if self.proc is None or self.proc.poll() is not None or self.key!=key or self.jobs>=self.max_jobs:
    self._close();self._start(identity,event)
   warm=self.jobs>0;job=None
   try:
    p=safe(Path(reference))
    if not 0<p.stat().st_size<=MAX_INPUT:raise ValueError('Prepared input exceeds bound')
    jobid=uuid.uuid4().hex;job=self.workspace/'jobs'/jobid;job.mkdir();(job/'input').mkdir()
    before=sha(p)
    target=job/'input'/'reference.png'
    with p.open('rb') as src,target.open('xb') as dst:
     for block in iter(lambda:src.read(1024*1024),b''):
      if event.is_set():raise Cancelled('Canceled staging reference')
      dst.write(block)
    if sha(target)!=before or sha(p)!=before:raise ValueError('Prepared reference changed during staging')
    request={'schema':SCHEMA,'session':self.session,'identity':self.key,'job':jobid,'input_sha256':before}
    line=canonical(request)+b'\n'
    if len(line)>MAX_REQUEST:raise ValueError('Oversized request')
    if event.is_set():raise Cancelled('Canceled before private worker request')
    self.proc.stdin.write(line);self.proc.stdin.flush()
    deadline=time.monotonic()+self.timeout
    reply=job/'reply.json'
    while not reply.exists():
     if event.wait(self.poll_seconds):raise Cancelled('Canceled persistent worker job')
     if self.proc.poll() is not None and not reply.exists():raise RuntimeError('Private worker exited without verified reply')
     if time.monotonic()>deadline:raise TimeoutError('Bounded private worker time exceeded')
     poll(job)
    if event.is_set():raise Cancelled('Canceled before result admission')
    result,job=validate_reply(self.workspace,request)
    if event.is_set():raise Cancelled('Canceled before result admission')
    self.jobs+=1
    # Limit jobs per process and protect against stale idle timers.
    if self.jobs>=self.max_jobs:self._close()
    else:
     serial=self.serial;self.timer=threading.Timer(self.idle_seconds,self.release,(serial,));self.timer.daemon=True;self.timer.start()
    return result,job,warm
   except BaseException:
    if job is not None:
     try:(job/'cancel').touch(exist_ok=False)
     except OSError:pass
    self._close();raise
  finally:self.lock.release()


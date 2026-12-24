"""Read-only World Studio setup diagnostics and supervised file-integrity tasks."""
import hashlib
import os
import re
import subprocess
import threading
from pathlib import Path, PurePosixPath

import vggt_local

HOST_GUIDE="https://learn.microsoft.com/en-us/windows/wsl/install"
HOST_HELP="https://learn.microsoft.com/en-us/windows/wsl/basic-commands"
SETUP={
 "worldgen":{
  "name":"WorldGen","docs":"https://github.com/ZiYang-xie/WorldGen",
  "license":"https://github.com/ZiYang-xie/WorldGen/blob/main/LICENSE",
  "file":"src/worldgen/worldgen.py",
  "dependencies":"Isolated Linux environment with compatible PyTorch, PyTorch3D, Open3D and the publisher's supported dependencies. Model pipeline can need additional gated FLUX access.",
  "baseline":"The low-memory mode is upstream. Actual Windows/WSL RTX 5060 Ti inference is not certified."
 },
 "hunyuan":{
  "name":"HunyuanWorld 1.0","docs":"https://github.com/Tencent-Hunyuan/HunyuanWorld-1.0",
  "license":"https://github.com/Tencent-Hunyuan/HunyuanWorld-1.0/blob/main/LICENSE",
  "file":"demo_panogen.py","extra":"demo_scenegen.py",
  "dependencies":"Publisher's separate Linux environment, model files and FLUX access. The reference environment uses an older CUDA/PyTorch stack; select a compatible Blackwell build only after upstream compatibility is verified.",
  "baseline":"Existing connector requires about 23.5 GiB or more reported VRAM, so it does not enable a 16 GiB RTX 5060 Ti."
 }
}


def _decode(blob):
    if isinstance(blob,str):
        return blob
    blob=blob or b""
    if blob[:2] in (b"\xff\xfe",b"\xfe\xff"):
        return blob.decode("utf-16",errors="replace")
    if b"\0" in blob:
        return blob.decode("utf-16le",errors="replace")
    return blob.decode("utf-8-sig",errors="replace")


def _exe():
    return Path(os.environ.get("SystemRoot",r"C:\Windows"))/"System32"/"wsl.exe"


def _run(args):
    return subprocess.run([str(x) for x in args],capture_output=True,timeout=15,
                          creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))


def _distributions(text):
    rows=[]
    for line in text.splitlines():
        line=line.strip()
        default=line.startswith("*")
        hit=re.fullmatch(r"([A-Za-z0-9][A-Za-z0-9_.-]{0,79})\s+(.+?)\s+([12])",line.lstrip("*").strip())
        if hit:
            rows.append({"name":hit[1],"version":int(hit[3]),"default":default})
    return rows


def wsl_host():
    """List only: do not start a distro, install WSL or change a Windows setting."""
    exe=_exe()
    base={"guide":HOST_GUIDE,"commands":HOST_HELP,"distros":[],"changed":False}
    if os.name!="nt" or not exe.is_file():
        return {**base,"state":"Unavailable","action":"Use Windows and install WSL 2 using Microsoft's guide."}
    try:
        response=_run([exe,"--list","--verbose"])
    except subprocess.TimeoutExpired:
        return {**base,"state":"Timed out","action":"Confirm Windows startup or any required restart has finished, then retry."}
    except OSError:
        return {**base,"state":"Unavailable","action":"Windows could not launch the WSL status command."}
    output=_decode(response.stdout)+"\n"+_decode(response.stderr)
    data=_distributions(output) if response.returncode==0 else []
    if not data:
        return {**base,"state":"No confirmed WSL 2 distro",
                "action":"Check WSL and finish installing or launching a Linux distribution. If Windows requested a restart, restart before retrying."}
    if not any(row["version"]==2 for row in data):
        return {**base,"distros":data,"state":"WSL 1 only",
                "action":"Use a WSL 2 distribution. Follow Microsoft's guide to configure or convert it."}
    return {**base,"distros":data,"state":"WSL 2 listed",
            "action":"Choose a listed WSL 2 distribution, then review its official model setup instructions."}


def model_plan(model):
    if not isinstance(model,str) or model not in SETUP:
        raise ValueError("Choose WorldGen or HunyuanWorld.")
    row=SETUP[model]
    return {k:v for k,v in row.items() if k not in ("file","extra")}


def _linux(value):
    if not isinstance(value,str) or len(value)>512 or not value.startswith("/") or value.startswith("//"):
        raise ValueError("Use an absolute Linux path inside the selected distro.")
    if (any(ord(char)<32 or char in "\\\\" for char in value) or
        any(part in ("..",".","") for part in value.rstrip("/").split("/")[1:])):
        raise ValueError("Use a valid absolute Linux path without traversal.")
    result=PurePosixPath(value)
    if result==PurePosixPath("/"):
        raise ValueError("Select a dedicated project or virtual-environment path.")
    return result


def check_wsl_paths(model,distro,repo,python,approved=False):
    if approved is not True:
        raise PermissionError("Approve starting the selected WSL distribution for read-only file checks.")
    row=model_plan(model)
    status=wsl_host()
    if not any(distro==item["name"] and item["version"]==2 for item in status["distros"]):
        raise ValueError("Use a confirmed WSL 2 distribution from the status check.")
    repo,interpreter=_linux(repo),_linux(python)
    if interpreter.parent.name!="bin" or not re.fullmatch(r"python(?:3(?:\.[0-9]+)?)?",interpreter.name):
        raise ValueError("Use the absolute bin/python executable in a separate Linux Python environment.")
    record=SETUP[model]
    base=[_exe(),"--distribution",distro,"--exec","/usr/bin/test"]
    specs=[("Checkout folder","-d",repo),("Publisher module / script","-f",repo/record["file"])]
    if record.get("extra"):
        specs.append(("Publisher scene script","-f",repo/record["extra"]))
    specs.append(("Isolated-environment Python executable","-x",interpreter))
    checks=[]
    for label,flag,target in specs:
        try:
            run=_run([*base,flag,target])
            ready=run.returncode==0
        except (OSError,subprocess.TimeoutExpired):
            ready=False
        checks.append({"label":label,"ready":ready})
    def exists(target):
        try:return _run([*base,"-f",target]).returncode==0
        except (OSError,subprocess.TimeoutExpired):return False
    prefix=interpreter.parent.parent
    isolated=exists(prefix/"pyvenv.cfg") or exists(prefix/"conda-meta"/"history")
    checks.append({"label":"Isolated venv or Conda marker","ready":isolated})
    return {"ready":all(c["ready"] for c in checks),"checks":checks,
            "note":"File existence only. Source provenance, dependencies, weights and GPU must still be verified.",
            "publisher":row["name"],"changed":False}



def model_readiness(model,hardware):
    plan=model_plan(model)
    minimum=10 if model=='worldgen' else 23.5
    devices=[float(row.get('vram_gb') or 0) for row in hardware.get('gpus',[]) if isinstance(row,dict)]
    vram=max(devices,default=0)
    # Hardware snapshot is advisory; the existing WSL CUDA preflight remains authoritative.
    known=bool(devices and vram>0 and not hardware.get('scanning'))
    blocked=known and vram<minimum
    return {**plan,'minimum_vram_gib':minimum,'vram_gib':vram if known else None,
            'hardware_blocked':blocked,'model':model,'alternative':'WorldGen' if model=='hunyuan' else 'Procedural world builder',
            'message':f'This PC reports {vram:g} GiB VRAM. {plan["name"]} requires at least {minimum:g} GiB in the current connector.' if blocked else
                'GPU memory meets the initial threshold; installed dependencies, CUDA architecture and model weights still require checks.' if known else
                "GPU memory has not been confirmed. The WSL runtime CUDA check remains required."}


def discover_wsl(model, hardware, saved=None, approved=False):
    """Read-only bounded discovery of existing installs. Never install a distro,
    execute a candidate interpreter, follow arbitrary searches or download weights."""
    plan=model_readiness(model,hardware)
    if plan['hardware_blocked']:
        return {**plan,'state':'Hardware blocked','candidates':[],'changed':False}
    if approved is not True:
        raise PermissionError('Approve the read-only scan of installed WSL 2 distributions first.')
    host=wsl_host()
    distros=[d for d in host['distros'] if d['version']==2 and not d['name'].lower().startswith('docker-desktop')]
    if not distros:
        return {**plan,'state':host['state'],'message':host['action'],'candidates':[],'changed':False}
    saved=saved if isinstance(saved,dict) and saved.get('model')==model else {}
    distros=sorted(distros,key=lambda row:(row['name']!=saved.get('distro'),not row['default'],row['name'].casefold()))
    record=SETUP[model]; name='WorldGen' if model=='worldgen' else 'HunyuanWorld-1.0'
    candidates=[]; searched=[];errors=[];cache_hints=[]
    # All tokens except validated saved paths are program constants. No user strings
    # are interpolated into shell source; POSIX paths remain separate argv.
    script=r'''set -f
name=$1; module=$2; extra=$3; savedrepo=$4; savedpython=$5
case "$name" in WorldGen) envname=worldgen;; *) envname=HunyuanWorld;; esac
hub="${HF_HUB_CACHE:-${HF_HOME:-$HOME/.cache/huggingface}/hub}"
flux=0;hy=0
[ ! -d "$hub/models--black-forest-labs--FLUX.1-dev/snapshots" ] || flux=1
[ ! -d "$hub/models--tencent--HunyuanWorld-1/snapshots" ] || hy=1
printf 'CACHE	%s	%s
' "$flux" "$hy"

for repo in "$savedrepo" "$HOME/$name" "$HOME/CreativeStudio/$name" "$HOME/LocalAI/$name" "$HOME/AI/$name" "$HOME/projects/$name" "$HOME/.local/share/CreativeStudio/worlds/$name"; do
  [ -n "$repo" ] && [ -f "$repo/$module" ] || continue
  [ -z "$extra" ] || [ -f "$repo/$extra" ] || continue
  found=0
  for py in "$savedpython" "$repo/.venv/bin/python" "$repo/venv/bin/python" "$repo/env/bin/python" "$HOME/miniconda3/envs/$name/bin/python" "$HOME/miniconda3/envs/$(printf %s "$name" | tr '[:upper:]' '[:lower:]')/bin/python" "$HOME/miniconda3/envs/$envname/bin/python" "$HOME/anaconda3/envs/$name/bin/python" "$HOME/.local/share/CreativeStudio/worlds/$name/.venv/bin/python"; do
    [ -n "$py" ] && [ -x "$py" ] || continue
    prefix=${py%/bin/python}
    [ -f "$prefix/pyvenv.cfg" ] || [ -f "$prefix/conda-meta/history" ] || continue
    printf '%s	%s
' "$repo" "$py"
    found=1
  done
  [ "$found" = 1 ] || printf '%s	
' "$repo"
done'''
    for distro in distros[:4]:
        name_os=distro['name']; searched.append(name_os)
        known_repo=known_python=''
        if name_os==saved.get('distro'):
            try:known_repo=str(_linux(saved.get('repo')))
            except ValueError:pass
            try:known_python=str(_linux(saved.get('python')))
            except ValueError:pass
        try:
            result=_run([_exe(),'--distribution',name_os,'--exec','/bin/sh','-c',script,
                         'studio-discover',name,record['file'],record.get('extra',''),known_repo,known_python])
        except (OSError,subprocess.TimeoutExpired):
            errors.append(name_os);continue
        if result.returncode!=0:
            errors.append(name_os);continue
        for line in _decode(result.stdout).splitlines()[:80]:
            path,sep,py=line.partition('	')
            if path=='CACHE' and py in ('0	0','0	1','1	0','1	1'):
                flux,hy=py.split('	');cache_hints.append({'distro':name_os,'flux_cache_found':flux=='1','hunyuan_cache_found':hy=='1'});continue
            if not sep:continue
            try:repo=str(_linux(path));python=str(_linux(py)) if py else ''
            except ValueError:continue
            if python and (PurePosixPath(python).parent.name!='bin' or not re.fullmatch(r'python(?:3(?:\.[0-9]+)?)?',PurePosixPath(python).name)):continue
            row={'distro':name_os,'repo':repo,'python':python,'runtime_files_found':bool(python),
                 'weights_verified':False,'source_verified':False}
            if row not in candidates:candidates.append(row)
    candidates.sort(key=lambda row:(not row['runtime_files_found'],row['distro']!=saved.get('distro'),row['repo']!=saved.get('repo'),row['python']!=saved.get('python')))
    ready=[row for row in candidates if row['runtime_files_found']]
    if ready:
        message='Existing checkout and isolated Python found. Review publisher terms, then verify its runtime before generation.'
        state='Local setup found'
    elif candidates:
        message='A model checkout was found, but its isolated Python environment is missing. Follow the official setup instructions to install its dependencies.'
        state='Runtime setup needed'
    else:
        message='No existing checkout and environment found in the usual dedicated folders. Use the publisher setup instructions, then select Find setup again or choose an existing location in Advanced.'
        state='Model setup needed'
    if errors:message+=' Some Linux distributions did not respond.'
    return {**plan,'state':state,'message':message,'candidates':candidates[:24],
            'searched':searched,'cache_hints':cache_hints,'changed':False}


def vg_folder(folder):
    folder=Path(folder).absolute()
    vggt_local._plain(folder,True)
    flags={}
    for label,chain,size in [
      ("runtime_present",("venv","Scripts","python.exe"),None),
      ("weight_size_matches",("weights","model.safetensors"),vggt_local.WEIGHT_SIZE)
    ]:
        path=folder
        try:
            for element in chain[:-1]:
                path/=element;vggt_local._plain(path,True)
            info=vggt_local._plain(path/chain[-1])
            flags[label]=info.st_size==size if size else info.st_size>0
        except FileNotFoundError:
            flags[label]=False
    return {"folder":str(folder),**flags,"verified_inference":False}


class VggtSetup:
    def __init__(self,app,queue):
        self.app=Path(app).resolve()
        self.queue=queue
        self.selected=None
        self.lock=threading.RLock()
        self.event=threading.Event()
        self.state={}

    def inspect(self,selected=None):
        """A selected alternate folder is diagnostic only; it doesn't become runnable."""
        with self.lock:
            if self.state.get("running"):
                raise ValueError("Wait for the verification job or cancel it in Tasks.")
            expected=vggt_local.installation(self.app)
            if selected is not None:
                observed=vg_folder(selected)
                self.selected=Path(observed["folder"])
            elif self.selected is not None:
                observed=vg_folder(self.selected)
            else:
                observed={k:expected[k] for k in ("runtime_present","weight_size_matches","verified_inference")}
                observed["folder"]=expected["runtime_folder"]
            return {**observed,"expected_folder":expected["runtime_folder"],
                    "default_location":os.path.normcase(observed["folder"])==os.path.normcase(expected["runtime_folder"]),
                    "license":expected["license"],"expected_bytes":expected["expected_bytes"]}

    def start_verify(self,approved=False,noncommercial=False):
        if approved is not True or noncommercial is not True:
            raise PermissionError("Approve the file integrity check and confirm this is the public noncommercial checkpoint.")
        with self.lock:
            selected=self.inspect()
            if not selected["weight_size_matches"]:
                raise ValueError("The official-size model.safetensors is missing. This check does not download it.")
            folder=Path(selected["folder"])
            vggt_local._plain(folder,True);vggt_local._plain(folder/"weights",True)
            source=folder/"weights"/"model.safetensors"
            self.event.clear()
            size=vggt_local.WEIGHT_SIZE
            self.state={"running":False,"message":"Waiting to verify weight file.","generation_stage":"Verify official local checkpoint",
                        "weight_verified":False,"source_folder":str(folder)}
            state=self.state
            event=self.event
            def work():
                from job_control import Cancelled
                digest=hashlib.sha256();num=0
                start=vggt_local._plain(source)
                state.update(message="Reading the local VGGT weights. No download or model code runs.")
                with source.open("rb") as reader:
                    while chunk:=reader.read(4*1024*1024):
                        if event.is_set():
                            raise Cancelled("Weight verification canceled.")
                        num+=len(chunk)
                        if num>size:
                            raise ValueError("The weight file changed during verification.")
                        digest.update(chunk)
                        state["overall_percent"]=100*num/size
                end=vggt_local._plain(source)
                if event.is_set():
                    raise Cancelled("Weight verification canceled.")
                if num!=size or (start.st_size,start.st_mtime_ns)!=(end.st_size,end.st_mtime_ns):
                    raise ValueError("The weight file changed during verification.")
                if digest.hexdigest()!=vggt_local.WEIGHT_SHA:
                    raise ValueError("The SHA-256 differs from the publisher's official public VGGT checkpoint.")
                state.update(weight_verified=True,message="Official public VGGT checkpoint checksum verified. Runtime and inference were not tested.")
            state["task_id"]=self.queue.submit("world-setup:vggt","Verify VGGT checkpoint",work,state,event,resource="cpu")
            return self.status()

    def status(self):
        s=self.state
        return {k:s.get(k) for k in ("running","message","overall_percent","weight_verified","source_folder","task_id")}

    def cancel(self):
        if self.state.get("running"):
            self.event.set()
        return self.status()

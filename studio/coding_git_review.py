"""Bounded local Git review. Git reads metadata/objects only; Python compares worktree."""
from difflib import unified_diff
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
from threading import Thread

MAX_BLOB=160_000
MAX_LIST=4_000_000
MAX_FILES=420
MAX_DIFF=50_000
OID=re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")
REPARSE=getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",0x400)


def _linked(path):
    try:
        info=path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info,"st_file_attributes",0)&REPARSE)


def _check_repo(project):
    root=project.root
    metadata=root/".git"
    if _linked(root) or _linked(metadata) or not metadata.is_dir():
        raise ValueError("Choose the root of an ordinary local Git repository, not a subfolder, worktree pointer or linked checkout.")
    for path in (metadata/"commondir",metadata/"gitdir",metadata/"objects"/"info"/"alternates",
                 metadata/"objects"/"info"/"http-alternates",metadata/"config.worktree"):
        if os.path.lexists(path):
            raise ValueError("This Git repository uses shared or external metadata; scoped review is unavailable.")
    # Do not let linked metadata redirect Git object/config reads beyond the selected checkout.
    checked=0
    def unreadable(error):
        raise ValueError("Git metadata could not be checked for linked files.") from error
    for parent, dirs, files in os.walk(metadata,followlinks=False,onerror=unreadable):
        checked+=len(dirs)+len(files)
        if checked>50000:
            raise ValueError("Repository metadata exceeds the scoped review limit.")
        for name in (*dirs,*files):
            if _linked(Path(parent)/name):
                raise ValueError("Linked Git metadata is not supported by scoped review.")
    config=metadata/"config"
    if not config.is_file() or config.stat().st_size>64_000:
        raise ValueError("The local Git metadata could not be safely reviewed.")
    text=config.read_text(encoding="utf-8-sig",errors="replace")
    if re.search(r'(?im)^\s*\[\s*include(?:if)?(?:[ \t."\\\]]|$)',text):
        raise ValueError("External Git configuration includes are not supported.")
    if re.search(r'(?im)^\s*(?:worktree|worktreeconfig|partialclone|promisor)\s*(?:=|$)',text):
        raise ValueError("Git worktree redirection or partial-clone configuration is not supported.")
    return metadata


def _git(root,metadata,arguments,cap,allow_missing=False):
    exe=shutil.which("git.exe" if os.name=="nt" else "git")
    if not exe:
        raise ValueError("Install Git for scoped repository review.")
    env={key:value for key,value in os.environ.items() if not key.upper().startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1",GIT_CONFIG_GLOBAL=os.devnull,GIT_TERMINAL_PROMPT="0",
               GIT_NO_REPLACE_OBJECTS="1",GIT_NO_LAZY_FETCH="1",GIT_OPTIONAL_LOCKS="0")
    cmd=[exe,"--no-pager","--no-optional-locks","--git-dir="+str(metadata),
         "--work-tree="+str(root),"-c","core.fsmonitor=false","-c","core.hooksPath="+os.devnull,
         "-c","protocol.allow=never",*arguments]
    with subprocess.Popen(cmd,cwd=root,env=env,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                          creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)) as proc:
        result=[]
        def read():
            try:
                result.append(proc.stdout.read(cap+1))
                if len(result[0])>cap:
                    proc.kill()
            except OSError:
                proc.kill()
        reader=Thread(target=read,daemon=True)
        reader.start()
        try:
            code=proc.wait(timeout=12)
        except subprocess.TimeoutExpired:
            proc.kill();proc.wait()
            raise ValueError("Scoped Git metadata review timed out.")
        finally:
            reader.join(timeout=2)
        if not result or len(result[0])>cap:
            raise ValueError("Git output exceeds the scoped review size limit.")
        if code:
            if allow_missing:
                return None
            raise ValueError("Git could not safely read selected repository metadata.")
        return result[0]


def _safe(project,name,missing_ok=False):
    """The existing user project filename, suffix, link and bounding rules still apply."""
    if not name or len(name)>350 or "\\" in name or any(ord(char)<32 for char in name):
        return None
    try:
        result=project.path(name,missing_ok=missing_ok)
    except (ValueError,OSError):
        return None
    if result.exists() and (not result.is_file() or _linked(result)):
        return None
    return result


def _map(project,body,tree):
    files={}
    for row in body.split(b"\0"):
        if not row:
            continue
        meta,sep,path=row.partition(b"\t")
        if not sep:
            raise ValueError("Invalid Git metadata.")
        parts=meta.decode("ascii").split()
        if len(parts)!=3:
            raise ValueError("Invalid Git metadata.")
        mode,kind,oid=parts if tree else (parts[0],parts[2],parts[1])
        if not OID.fullmatch(oid) or mode not in ("100644","100755") or kind!=("blob" if tree else "0"):
            continue  # no symlink, submodule, or unmerged entry contents
        try:
            name=path.decode("utf-8",errors="strict")
        except UnicodeError:
            continue
        if _safe(project,name,missing_ok=True):
            files[name]=oid
    return files


def _local_data(path):
    if path is None or not path.exists():
        return None,False
    if _linked(path):
        return None,True
    try:
        if path.stat().st_size>MAX_BLOB:
            return None,True
        with path.open("rb") as file:
            raw=file.read(MAX_BLOB+1)
        if len(raw)>MAX_BLOB or b"\0" in raw:
            return None,True
        raw.decode("utf-8-sig")
        return raw,False
    except (OSError,UnicodeError):
        return None,True


def _same(raw,oid):
    if raw is None or oid is None:return False
    alg=hashlib.sha1 if len(oid)==40 else hashlib.sha256
    def digest(data):
        return alg(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
    return digest(raw)==oid or (b"\r\n" in raw and digest(raw.replace(b"\r\n",b"\n"))==oid)


def _blob(project,metadata,oid):
    if oid is None:return ""
    if not OID.fullmatch(oid):raise ValueError("Invalid Git object identity.")
    size=_git(project.root,metadata,["cat-file","-s",oid],100)
    if not size.strip().isdigit() or int(size)>MAX_BLOB:
        return None
    raw=_git(project.root,metadata,["cat-file","blob",oid],MAX_BLOB)
    if len(raw)!=int(size) or b"\0" in raw:
        return None
    try:
        return raw.decode("utf-8-sig").replace("\r\n","\n")
    except UnicodeError:
        return None


def review(project,mode):
    if mode not in ("status","diff","staged"):
        raise ValueError("Choose scoped status, unstaged diff or staged diff.")
    metadata=_check_repo(project);root=project.root
    stage=_map(project,_git(root,metadata,["ls-files","--stage","-z","--"],MAX_LIST),False)
    head_id=_git(root,metadata,["rev-parse","--verify","HEAD"],128,allow_missing=True)
    if head_id is None:
        head={}
    else:
        oid=head_id.strip().decode("ascii")
        if not OID.fullmatch(oid):raise ValueError("Unexpected Git HEAD object.")
        head=_map(project,_git(root,metadata,["ls-tree","-r","-z",oid,"--"],MAX_LIST),True)
    names=set(stage)|set(head)
    # App-safe files only, not Git's general ignore/filter/attributes logic. Never
    # ask Git to read or fingerprint untrusted worktree content (custom filters).
    if mode=="status":
        names.update(project.index())
    summary=[]
    sections=[]
    excluded=0
    displayed=0
    for name in sorted(names)[:MAX_FILES]:
        path=_safe(project,name,missing_ok=True)
        if path is None:continue
        old,mid=head.get(name),stage.get(name)
        chosen=" " if old==mid else "A" if old is None else "D" if mid is None else "M"
        if mode=="staged":
            if chosen==" ":continue
            before,after=_blob(project,metadata,old),_blob(project,metadata,mid)
        else:
            file,ineligible=_local_data(path)
            if ineligible:
                excluded+=1
                continue
            if file is None:
                if mid is None and chosen==" ":continue
                current="D" if mid is not None else " "
            elif mid is None:
                current="?" if old is None else "A"
            else:
                current=" " if _same(file,mid) else "M"
            if mode=="status":
                if chosen!=" " or current!=" ":
                    summary.append(("??" if current=="?" else chosen+current)+" "+name)
                continue
            if current in (" ","?"):
                continue
            before=_blob(project,metadata,mid)
            after=None if file is None else file.decode("utf-8-sig").replace("\r\n","\n")
            if file is None:after=""
        if before is None or after is None:
            excluded+=1
            continue
        patch="".join(unified_diff(before.splitlines(keepends=True),after.splitlines(keepends=True),
                                   fromfile="a/"+name if before else "/dev/null",
                                   tofile="b/"+name if after else "/dev/null",lineterm="\n"))
        if patch:
            if displayed+len(patch)>MAX_DIFF:
                sections.append(patch[:max(0,MAX_DIFF-displayed)]+"\n[Diff output capped at 50,000 characters.]\n")
                break
            displayed+=len(patch)
            sections.append(patch)
    value=("\n".join(summary) if mode=="status" else "".join(sections)).strip()
    limits="Scoped review: supported UTF-8 source files only; sensitive/linked paths, submodules, binary changes and Git attributes/ignore rules are not shown."
    if len(names)>MAX_FILES or excluded:
        limits+=" Some files exceeded the review limits or were not UTF-8."
    return (value or "No matching changes in the scoped review.")+"\n\n"+limits

"""Session-local change review and audited rollback for Project Fix."""
from collections import OrderedDict
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path, PureWindowsPath
import stat
import time
from uuid import uuid4

REPARSE=getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",0x400)
MAX_FILE=160_000


def _linked(info):
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info,"st_file_attributes",0)&REPARSE)


def _identity(root):
    if root.parent==root or root==Path.home().resolve():
        raise ValueError("Choose a specific project folder.")
    info=root.lstat()
    if _linked(info) or not stat.S_ISDIR(info.st_mode) or root.resolve()!=root:
        raise ValueError("The selected project folder moved or is linked.")
    return info.st_dev,info.st_ino


def safe_file(root,rel):
    """Read only an already existing, regular, unlinked source in the selected folder."""
    from project_fix import IGNORED,SENSITIVE,SOURCE_TYPES
    if not isinstance(rel,str) or "\\" in rel or len(rel)>350:
        raise ValueError("Choose a regular project-relative source file.")
    path=root
    parts=rel.split("/")
    for index,part in enumerate(parts):
        if (not part or part.startswith(".") or part.casefold() in IGNORED or
            SENSITIVE.search(part) or ":" in part or part.rstrip(" .")!=part or
            any(ord(c)<32 for c in part) or PureWindowsPath(part).is_reserved()):
            raise ValueError("Sensitive or outside project paths are not allowed.")
        path/=part
        try:
            info=path.lstat()
        except OSError as error:
            raise ValueError("A reviewed source path no longer exists.") from error
        if _linked(info):
            raise ValueError("Linked source paths cannot be changed.")
        last=index==len(parts)-1
        if last and (not stat.S_ISREG(info.st_mode) or info.st_nlink>1 or info.st_size>MAX_FILE):
            raise ValueError("Choose a regular unlinked UTF-8 source file under 160 KB.")
        if not last and not stat.S_ISDIR(info.st_mode):
            raise ValueError("Source path is not inside a normal project folder.")
    if path.resolve()!=path or not path.is_relative_to(root) or path.suffix.lower() not in SOURCE_TYPES:
        raise ValueError("Only supported source files inside the selected project can be changed.")
    return path


def _hash(data):
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class Change:
    file: str
    before: bytes
    after: bytes
    diff: str
    base_sha: str
    applied_sha: str


class ReviewSession:
    """Keep bounded per-project undo snapshots in memory; never write hidden backups."""
    def __init__(self):
        self.projects=OrderedDict()
        self.root=None
        self.identity=None
        self.pending=None

    def select(self,path):
        source=Path(path).absolute()
        # Reject an explicitly selected junction before canonicalization.
        if _linked(source.lstat()):
            raise ValueError("Choose the project folder itself, not a linked project path.")
        root=source.resolve(strict=True)
        identity=_identity(root)
        self.root,self.identity,self.pending=root,identity,None
        key=(root,identity)
        self.projects.setdefault(key,{"history":[],"checkpoints":[]})
        self.projects.move_to_end(key)
        while len(self.projects)>12:
            self.projects.popitem(last=False)
        return root

    def _check_root(self,root):
        if self.root!=root or _identity(root)!=self.identity:
            raise ValueError("The selected project folder changed. Reopen the correct project.")

    def _project(self):
        return self.projects.get((self.root,self.identity),{"history":[],"checkpoints":[]})

    def _receipt(self,action,ticket,changes):
        data=self._project()
        entry={"action":action,"ticket":ticket,"at":time.time(),
               "files":[{"file":c.file,"base_sha256":c.base_sha,"applied_sha256":c.applied_sha} for c in changes]}
        data["history"].append(entry)
        data["history"][:]=data["history"][-30:]

    def prepare(self,root,raw_changes):
        self._check_root(root)
        if not 1<=len(raw_changes)<=8:
            raise ValueError("Review one to eight edits per change set.")
        changes=[]
        for path,(before,after,diff) in raw_changes.items():
            try:
                relative=Path(path).relative_to(root).as_posix()
            except ValueError as error:
                raise ValueError("An edit refers outside the selected project.") from error
            checked=safe_file(root,relative)
            if type(before) is not bytes or type(after) is not bytes:
                raise ValueError("Project Fix can review changes to existing source files only.")
            for version in (before,after):
                if len(version)>MAX_FILE or b"\0" in version:
                    raise ValueError("Review supported UTF-8 source files under 160 KB.")
                try:
                    version.decode("utf-8-sig")
                except UnicodeError as error:
                    raise ValueError("Review only UTF-8 source files.") from error
            base_sha=_hash(before)
            self._match(checked,base_sha)
            changes.append(Change(relative,before,after,diff,base_sha,_hash(after)))
        ticket=uuid4().hex
        self.pending=(ticket,tuple(changes))
        self._receipt("Prepared for review",ticket,changes)
        return [{"file":c.file,"diff":c.diff,"base_sha256":c.base_sha,"applied_sha256":c.applied_sha}
                for c in changes]

    @staticmethod
    def _match(path,expected):
        with path.open("rb") as stream:
            body=stream.read(MAX_FILE+1)
        if len(body)>MAX_FILE or _hash(body)!=expected:
            raise ValueError("A source file changed after review. No conflicting version was overwritten.")

    def _commit(self,changes,reverse):
        from project_fix import replace
        root=self.root
        self._check_root(root)
        # Verify every input first, so one conflict doesn't leave partial changes.
        for item in changes:
            self._match(safe_file(root,item.file),item.applied_sha if reverse else item.base_sha)
        applied=[]
        try:
            for item in changes:
                self._check_root(root)
                path=safe_file(root,item.file)
                self._match(path,item.applied_sha if reverse else item.base_sha)
                replace(path,item.before if reverse else item.after)
                applied.append(item)
        except Exception:
            # Roll back only what still matches the version this operation just wrote.
            for item in reversed(applied):
                try:
                    self._check_root(root)
                    path=safe_file(root,item.file)
                    self._match(path,item.base_sha if reverse else item.applied_sha)
                    replace(path,item.after if reverse else item.before)
                except (OSError,ValueError):
                    pass
            raise

    def apply(self,ticket,approved=False):
        if approved is not True:
            raise PermissionError("Review and explicitly approve this exact change set.")
        if not self.pending or self.pending[0]!=ticket:
            raise ValueError("The review changed. Open the current change set before applying.")
        changes=self.pending[1]
        self._commit(changes,False)
        checkpoint={"id":ticket,"created_at":time.time(),"changes":changes}
        entries=self._project()["checkpoints"]
        entries.append(checkpoint);entries[:]=entries[-8:]
        self.pending=None
        self._receipt("Applied after approval",ticket,changes)

    def discard(self,ticket):
        if not self.pending or self.pending[0]!=ticket:
            raise ValueError("There is no matching pending change set to discard.")
        self._receipt("Discarded without applying",ticket,self.pending[1])
        self.pending=None

    def undo(self,ticket,approved=False):
        if approved is not True:
            raise PermissionError("Confirm rollback of this exact checkpoint.")
        if self.pending:
            raise ValueError("Discard or apply the pending review before undoing a checkpoint.")
        entries=self._project()["checkpoints"]
        if not entries or entries[-1]["id"]!=ticket:
            raise ValueError("Only the latest unchanged checkpoint for this project can be undone.")
        changes=entries[-1]["changes"]
        self._commit(changes,True)
        entries.pop()
        self._receipt("Undone after explicit confirmation",ticket,changes)

    def state(self):
        data=self._project()
        entry=data["checkpoints"][-1] if data["checkpoints"] else None
        return {"review":self.pending[0] if self.pending else None,
                "undo":bool(entry),"checkpoint":entry["id"] if entry else None,
                "checkpoint_files":[item.file for item in entry["changes"]] if entry else [],
                "audit":list(reversed(data["history"]))}

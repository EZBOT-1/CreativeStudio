"""Storyboard storage and explicit media assembly; nothing here generates media."""
import json
import pathlib
import re
import shutil
import tempfile
from uuid import uuid4

from timeline_bridge import TimelineBridge
from timeline_project import TimelineProject, _plain, _relative_media, validate as validate_timeline

_FPS={24,25,30,50,60}
DEFAULT={"schema":1,"title":"Untitled film","script":"","width":1080,"height":1920,"fps":30,"scenes":[]}


def _exact(row,keys):
    if not isinstance(row,dict) or set(row)!=set(keys):
        raise ValueError("Unsupported Director project data.")


def _text(value,limit):
    if not isinstance(value,str) or len(value)>limit or "\0" in value:
        raise ValueError("A field is too long or contains invalid text.")
    return value.strip()


def _int(value,low,high):
    if type(value) is not int or not low<=value<=high:
        raise ValueError("Shot timing must be a whole-frame value within the project limit.")
    return value


def validate(document):
    _exact(document,DEFAULT)
    if type(document["schema"]) is not int or document["schema"]!=1:
        raise ValueError("Unsupported Director project version.")
    width,height,fps=document["width"],document["height"],document["fps"]
    validate_timeline({"schema":1,"width":width,"height":height,"fps":fps,"picture":[],"audio":[]})
    scenes=document["scenes"]
    if not isinstance(scenes,list) or len(scenes)>32:
        raise ValueError("A Director project can store up to 32 shots.")
    checked=[]
    keys=set()
    for scene in scenes:
        _exact(scene,{"id","name","script","prompt","camera","length","visual","audio"})
        ident=scene["id"]
        if not isinstance(ident,str) or not re.fullmatch(r'[a-f0-9]{32}',ident) or ident in keys:
            raise ValueError("Each shot needs a unique identity.")
        keys.add(ident)
        length=_int(scene["length"],1,1800*fps)
        visual=scene["visual"]
        if visual is not None:
            _exact(visual,{"kind","media","trim"})
            if visual["kind"] not in ("video","image"):
                raise ValueError("Choose a video or still for the picture track.")
            _relative_media(visual["media"],visual["kind"])
            _int(visual["trim"],0,0 if visual["kind"]=="image" else 1800*fps-length)
        audio=scene["audio"]
        if audio is not None:
            _exact(audio,{"media","trim","volume"})
            _relative_media(audio["media"],"audio")
            _int(audio["trim"],0,1800*fps-length)
            if type(audio["volume"]) not in (int,float) or not 0<=audio["volume"]<=4:
                raise ValueError("Shot audio volume must be between 0 and 4.")
        checked.append({"id":ident,"name":_text(scene["name"],100) or "Untitled shot",
                        "script":_text(scene["script"],3000),"prompt":_text(scene["prompt"],3000),
                        "camera":_text(scene["camera"],2000),"length":length,"visual":visual,"audio":audio})
    if sum(c["length"] for c in checked)>1800*fps:
        raise ValueError("Project running time cannot exceed 30 minutes.")
    return {"schema":1,"title":_text(document["title"],120) or "Untitled film",
            "script":_text(document["script"],24000),"width":width,"height":height,"fps":fps,"scenes":checked}


class DirectorProject(TimelineProject):
    def save(self,document):
        value=validate(document)
        target=self.root/"director.json"
        if target.exists() or target.is_symlink():
            _plain(target)
        with tempfile.NamedTemporaryFile(dir=self.root,mode="w",encoding="utf-8",delete=False) as stream:
            temp=pathlib.Path(stream.name)
            try:
                json.dump(value,stream,ensure_ascii=False,indent=2)
            except BaseException:
                stream.close()
                temp.unlink(missing_ok=True)
                raise
        try:
            temp.replace(target)
        finally:
            temp.unlink(missing_ok=True)
        return value

    def load(self):
        target=self.root/"director.json"
        if _plain(target).st_size>1_500_000:
            raise ValueError("Director project manifest is larger than supported.")
        return validate(json.loads(target.read_text(encoding="utf-8")))


class DirectorBridge(TimelineBridge):
    """Reuse the native timeline media-import rules and managed folder pattern."""
    def __init__(self,app,timeline):
        super().__init__(app,None,lambda: None)
        self.root=self.app/"director-projects"
        self.timeline=timeline

    def _project(self,ident):
        if not isinstance(ident,str) or not re.fullmatch(r'[a-f0-9]{32}',ident):
            raise ValueError("Choose a saved Director project.")
        return DirectorProject(self._root()/ident)

    def create(self):
        with self.lock:
            ident=uuid4().hex
            folder=self._root()/ident
            folder.mkdir()
            (folder/"media").mkdir()
            project=DirectorProject(folder)
            return self._describe(ident,project,project.save(DEFAULT))

    def projects(self):
        with self.lock:
            rows=[]
            for candidate in self._root().iterdir():
                try:
                    project=self._project(candidate.name)
                    manifest=project.root/"director.json"
                    updated=_plain(manifest).st_mtime
                    rows.append({"id":candidate.name,"updated":updated,"title":project.load()["title"]})
                except (OSError,ValueError,RecursionError):
                    continue
            return sorted(rows,key=lambda r:r["updated"],reverse=True)

    def _shot_sources(self,project,document):
        from timeline_project import Clip
        sources={}
        for shot in document["scenes"]:
            for data in (shot["visual"],shot["audio"]):
                if data is not None:
                    media=data["media"];kind=data.get("kind","audio")
                    sources[media]=project.media_path(Clip(kind,media,0,0,1))
        return sources

    def save(self,ident,document):
        with self.lock:
            project=self._project(ident)
            data=validate(document)
            self._shot_sources(project,data)
            return project.save(data)

    def assemble(self,ident,allow_gaps=False):
        """Publish a separate editable timeline, with no actual content fabricated."""
        with self.lock,self.timeline.lock:
            project=self._project(ident)
            director=project.load()
            sources=self._shot_sources(project,director)
            if not any(c["visual"] is not None for c in director["scenes"]):
                raise ValueError("Attach an actual still or video to at least one shot.")
            missing=sum(c["visual"] is None for c in director["scenes"])
            if missing and allow_gaps is not True:
                raise ValueError(f"{missing} shots have no picture. Attach media or explicitly allow black gaps.")
            # Timeline program length runs to the end of its last clip. Don't silently
            # truncate unsupplied trailing storyboard scenes.
            last=director["scenes"][-1]
            if not last["visual"] and not last["audio"]:
                raise ValueError("Attach a visual or audio asset to the final shot so its full duration is retained.")
            timeline={"schema":1,"width":director["width"],"height":director["height"],"fps":director["fps"],
                      "picture":[],"audio":[[]]}
            position=0
            for shot in director["scenes"]:
                if shot["visual"]:
                    timeline["picture"].append({**shot["visual"],"start":position,"length":shot["length"]})
                if shot["audio"]:
                    timeline["audio"][0].append({**shot["audio"],"kind":"audio","start":position,"length":shot["length"]})
                position+=shot["length"]
            validate_timeline(timeline)
            # Use an isolated temporary project on the same target volume. Once the
            # durable assembly and all assets exist, rename as one published project.
            root=self.timeline._root()
            total=sum(_plain(source).st_size for source in sources.values())
            if shutil.disk_usage(root).free<total+16_000_000:
                raise OSError("Not enough disk space to assemble an independent timeline copy.")
            key=uuid4().hex
            with tempfile.TemporaryDirectory(dir=root,prefix=".director-assembly-") as staging:
                folder=pathlib.Path(staging)/"project"
                folder.mkdir()
                (folder/"media").mkdir()
                for name,source in sources.items():
                    shutil.copyfile(source,folder/name)
                TimelineProject(folder).save(timeline)
                folder.rename(root/key)
            row=self.timeline.open(key)
            row["missing_picture"]=missing
            return row

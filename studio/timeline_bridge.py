"""Managed projects and task queue bridge for the native Video Studio timeline."""
import pathlib
import re
import shutil
import threading
from uuid import uuid4

from timeline_project import TimelineProject, _EXTENSIONS, _plain, export_profile, validate

DEFAULT = {"schema":1,"width":1080,"height":1920,"fps":30,"picture":[],"audio":[]}
IMPORT_CAP = 500_000_000


class TimelineBridge:
    def __init__(self, app, queue, ffmpeg):
        self.app = pathlib.Path(app).resolve()
        self.root = self.app/"timeline-projects"
        self.queue = queue
        self.ffmpeg = ffmpeg
        self.jobs = {}
        self.events = {}
        self.lock = threading.RLock()

    def _root(self):
        self.root.mkdir(exist_ok=True)
        _plain(self.root, True)
        return self.root

    def _project(self, ident):
        if not isinstance(ident,str) or not re.fullmatch(r'[a-f0-9]{32}',ident):
            raise ValueError("Choose a saved timeline project.")
        folder = self._root()/ident
        return TimelineProject(folder)

    def _describe(self, ident, project, document=None):
        media = []
        sources = project.root/"media"
        _plain(sources,True)
        for path in sorted(sources.iterdir(),key=lambda x:x.name.casefold()):
            try:
                size = _plain(path).st_size
            except (OSError,ValueError):
                continue
            if path.name.startswith(".") or not 0<size<=IMPORT_CAP:
                continue
            kinds = [k for k,extensions in _EXTENSIONS.items() if path.suffix.lower() in extensions]
            if kinds:
                media.append({"filename":path.name,"media":"media/"+path.name,"kinds":kinds})
        exports = project.root/"exports"
        output = []
        if exports.exists():
            _plain(exports,True)
            for path in sorted(exports.glob("*.mp4"),reverse=True):
                try:
                    if _plain(path).st_size>32:
                        output.append({"name":path.name,"url":path.relative_to(self.app).as_posix()})
                except (OSError,ValueError):
                    continue
        return {"id":ident,"document":project.load() if document is None else document,
                "media":media,"exports":output,"ffmpeg":bool(self.ffmpeg())}

    def create(self):
        with self.lock:
            ident = uuid4().hex
            folder = self._root()/ident
            folder.mkdir()
            (folder/"media").mkdir()
            project = TimelineProject(folder)
            doc = project.save(DEFAULT)
            return self._describe(ident,project,doc)

    def projects(self):
        with self.lock:
            rows = []
            for path in self._root().iterdir():
                if not re.fullmatch(r'[a-f0-9]{32}',path.name):
                    continue
                try:
                    _plain(path,True)
                    manifest = path/"timeline.json"
                    row = _plain(manifest)
                    rows.append({"id":path.name,"updated":row.st_mtime})
                except (OSError,ValueError):
                    continue
            return sorted(rows,key=lambda r:r["updated"],reverse=True)

    def open(self, ident):
        with self.lock:
            return self._describe(ident,self._project(ident))

    def save(self, ident, document):
        with self.lock:
            self._idle(ident)
            project = self._project(ident)
            # Resolve every clip in this project before writing, not just when exporting.
            from timeline_project import validate
            checked = validate(document)
            for clip in (*checked.picture,*(clip for track in checked.audio for clip in track)):
                project.media_path(clip)
            return project.save(checked.record())

    def import_files(self, ident, selected):
        """Trusted native-dialog result only; never expose this method itself to JS."""
        selected = tuple(selected)
        if not 1<=len(selected)<=12:
            raise ValueError("Choose up to 12 media files at once.")
        with self.lock:
            self._idle(ident)
            project = self._project(ident)
            folder = project.root/"media"
            _plain(folder,True)
            candidates = []
            for value in selected:
                source = pathlib.Path(value)
                props = _plain(source)
                suffix = source.suffix.lower()
                if not any(suffix in values for values in _EXTENSIONS.values()) or not 0<props.st_size<=IMPORT_CAP:
                    raise ValueError("Use supported media files no larger than 500 MB each.")
                title = re.sub(r'[^a-zA-Z0-9_. -]+','-',source.stem).strip(' .-') or 'Clip'
                candidates.append((source,folder/(uuid4().hex[:10]+'-'+title[:80]+suffix)))
            if sum(source.stat().st_size for source,_ in candidates)>IMPORT_CAP:
                raise ValueError("Import no more than 500 MB at a time.")
            copies = []
            remaining=IMPORT_CAP
            try:
                for source,target in candidates:
                    with source.open("rb") as reader, target.open("xb") as writer:
                        copies.append(target)
                        while data:=reader.read(1024*1024):
                            remaining-=len(data)
                            if remaining<0:
                                raise ValueError("The selected file grew beyond the import limit.")
                            writer.write(data)
            except BaseException:
                for copy in copies:
                    copy.unlink(missing_ok=True)
                raise
            return self._describe(ident,project)["media"]

    def _idle(self,ident):
        if self.jobs.get(ident,{}).get("running"):
            raise ValueError("Finish or cancel the timeline export before making changes.")

    def start(self, ident, output, options=None):
        with self.lock:
            project = self._project(ident)
            if any(job.get("running") for job in self.jobs.values()):
                raise ValueError("Finish or cancel the current timeline export first.")
            executable = self.ffmpeg()
            if not executable:
                raise ValueError("Install the Video Editor FFmpeg tools first.")
            draft=validate(project.load())
            if not draft.picture:
                raise ValueError("Save a picture clip before exporting.")
            profile=export_profile(draft,options)
            options=dict(options) if options is not None else None
            job = {"running":True,"message":"Preparing export.","result":None,
                   "engine_waiting":True,"generation_stage":"Timeline export"}
            event = threading.Event()
            self.jobs[ident] = job
            self.events[ident] = event
            def work():
                job.update(message="Rendering with local FFmpeg.",engine_waiting=True)
                target = project.export(executable,output,event,options)
                job.update(result=target.relative_to(self.app).as_posix(),message="Export ready to preview.")
            try:
                job["task_id"] = self.queue.submit("timeline:"+ident,f"Timeline export · {profile.width}x{profile.height} at {profile.fps} FPS",work,job,event,resource="cpu")
            except BaseException:
                self.jobs.pop(ident,None)
                self.events.pop(ident,None)
                raise
            return self.status(ident)

    def status(self,ident):
        self._project(ident)
        row = self.jobs.get(ident,{})
        return {"running":bool(row.get("running")),"message":row.get("message",""),
                "result":row.get("result"),"task_id":row.get("task_id")}

    def cancel(self,ident):
        with self.lock:
            row=self.status(ident)
            if row["running"] and ident in self.events:
                self.events[ident].set()
            return self.status(ident)

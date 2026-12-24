"""Single-shot approved local Director generation; existing queue and shipped graphs only."""
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import tempfile
import threading
import time
from uuid import uuid4

from asset_handoff import describe
from timeline_bridge import IMPORT_CAP
from timeline_project import Clip, _EXTENSIONS, _plain

MODELS={
    "pixel-image-klein-gguf":"image", "pixel-image-klein-fp8":"image",
    "pixel-image-qwen21":"image", "template-text-to-video-wan":"video",
}
ID=re.compile(r"[a-f0-9]{32}")
ACTIVE={"Starting","Queued","Running"}


class ShotGeneration:
    def __init__(self,director,queue,templates,installed,ffmpeg):
        self.director=director
        self.app=director.app
        self.queue=queue
        self.templates=templates
        self.installed=installed
        self.ffmpeg=ffmpeg
        self.active={}

    def choices(self):
        service=self.templates()
        catalog={row["id"]:row for row in service.entries}
        output=[]
        for kind,category in (("image","Images"),("video","Video")):
            installed={row["id"]:row for row in self.installed(category)}
            for ident,key in MODELS.items():
                entry=catalog.get(ident)
                if not entry or key!=kind or entry["category"]!=category:
                    continue
                option=installed.get(entry.get("legacy_id"))
                if not option or any(option.get(k) for k in ("setup_required","install_required","remote","cloud",
                                                              "hardware_blocked","hardware_ineligible")):
                    continue
                output.append({"id":ident,"name":entry["name"],"kind":kind})
        return output

    def _shot(self,project,shot_id):
        document=project.load()
        shot=next((row for row in document["scenes"] if row["id"]==shot_id),None)
        if not shot:
            raise ValueError("Choose a shot that is saved in this film.")
        return document,shot

    def _path(self,project,shot_id,create=False):
        if not isinstance(shot_id,str) or not ID.fullmatch(shot_id):
            raise ValueError("Choose a saved shot.")
        directory=project.root/"shot-jobs"
        if create:
            directory.mkdir(exist_ok=True)
        _plain(directory,True)
        return directory/(shot_id+".json")

    @staticmethod
    def _load(path):
        if _plain(path).st_size>40_000:
            raise ValueError("The shot receipt exceeds its size limit.")
        data=json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data,dict) or data.get("schema")!=1 or data.get("shot")!=path.stem:
            raise ValueError("The shot receipt is not valid.")
        return data

    @staticmethod
    def _save(path,data):
        if path.exists() or path.is_symlink():
            _plain(path)
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False,mode="w",encoding="utf-8") as stream:
            temp=Path(stream.name)
            try:
                json.dump(data,stream,ensure_ascii=False)
                stream.flush()
                os.fsync(stream.fileno())
            except BaseException:
                stream.close()
                temp.unlink(missing_ok=True)
                raise
        try:
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)

    def _plan(self,project,shot_id,model,seed):
        _,shot=self._shot(project,shot_id)
        if not isinstance(model,str) or model not in MODELS or type(seed) is not int or not 0<=seed<=4294967295:
            raise ValueError("Choose an installed local model and a whole seed between 0 and 4,294,967,295.")
        if not 1<=len(shot["prompt"])<=2000:
            raise ValueError("Save a visual prompt between 1 and 2,000 characters.")
        choice=next((row for row in self.choices() if row["id"]==model),None)
        if not choice:
            raise ValueError("This local prompt-only model is no longer ready.")
        if choice["kind"]=="video" and not self.ffmpeg():
            raise ValueError("Install the Video Editor FFmpeg tools to validate generated video.")
        plan={"film":project.root.name,"shot":shot_id,"model":choice["id"],"name":choice["name"],"kind":choice["kind"],
              "prompt":shot["prompt"],"seed":seed,"previous_visual":shot["visual"]}
        plan["review"]=sha256(json.dumps(plan,ensure_ascii=True,sort_keys=True).encode("ascii")).hexdigest()
        return plan

    def review(self,ident,shot_id,model,seed):
        with self.director.lock:
            return self._plan(self.director._project(ident),shot_id,model,seed)

    def start(self,ident,shot_id,model,seed,review,approved=False):
        if approved is not True:
            raise PermissionError("Approve the reviewed prompt, local model and seed before generating.")
        with self.director.lock:
            project=self.director._project(ident)
            plan=self._plan(project,shot_id,model,seed)
            if plan["review"]!=review:
                raise ValueError("The shot or model changed. Review the current plan again.")
            if self.active:
                raise ValueError("Finish or cancel the current Director generation before starting another.")
            path=self._path(project,shot_id,True)
            if not path.exists() and len(list(path.parent.glob("*.json")))>=128:
                raise ValueError("This film has reached its generation receipt limit.")
            key="director:"+uuid4().hex
            event=threading.Event()
            state={"running":False,"gpu_tab":"image" if plan["kind"]=="image" else "video"}
            receipt={**plan,"schema":1,"status":"Starting","task_id":None,"asset":None,
                     "message":"Submitting the reviewed shot to Tasks."}
            with self.queue.condition:
                message=self.templates().start(model,plan["prompt"],
                    {"preset":"Balanced","seed":seed,"noise_seed":seed},state,event,key,builtin_only=True)
                record=next((row for row in reversed(self.queue.records)
                             if row["key"]==key and row["event"] is event),None)
                if not record:
                    raise RuntimeError(message or "The selected model did not submit a local job.")
                receipt.update(task_id=record["id"],status="Queued",message="Added to Tasks.")
                try:
                    self._save(path,receipt)
                except BaseException:
                    event.set()
                    self.queue.cancel_queued(key)
                    raise
            self.active[receipt["task_id"]]=(key,event,record)
            threading.Thread(target=self._finish,args=(path,receipt,record),daemon=True).start()
            return self._display(receipt)

    def _result(self,kind,result):
        if not isinstance(result,str) or not result:
            raise ValueError("The engine finished without a saved asset.")
        raw=Path(result)
        # Do not resolve first; the asset contract must check each component for links.
        if not raw.is_absolute() or not raw.is_relative_to(self.app):
            raise ValueError("The model output was outside the generated media library.")
        ref=describe(self.app,raw.relative_to(self.app).as_posix(),provenance=False)
        if ref.kind!=kind or "."+ref.format not in _EXTENSIONS[kind] or ref.size_bytes>IMPORT_CAP:
            raise ValueError("The model did not return a supported local asset under 500 MB.")
        duration=None
        if kind=="image":
            from PIL import Image
            with Image.open(raw) as picture:
                if picture.width>8192 or picture.height>8192:
                    raise ValueError("The generated image exceeds the supported dimensions.")
                picture.verify()
        else:
            ffmpeg=self.ffmpeg()
            if not ffmpeg:
                raise ValueError("Video validation tools are unavailable.")
            from timeline_project import TimelineProject
            duration,_=TimelineProject._probe(None,ffmpeg,Clip("video","",0,0,1),raw,threading.Event())
            if not duration or not math.isfinite(duration):
                raise ValueError("The generated video has no measurable duration.")
        return {"path":ref.asset,"size":ref.size_bytes,"modified_ns":str(ref.modified_ns),"seconds":duration}

    def _finish(self,path,receipt,record):
        task_id=receipt["task_id"]
        try:
            while record["status"] in {"queued","running"} or record["state"].get("running"):
                time.sleep(.12)
            if record["status"]=="finished":
                asset=self._result(receipt["kind"],record["state"].get("result"))
                receipt.update(status="Ready",message="Output validated. Review it before attaching.",asset=asset)
            elif record["status"]=="canceled":
                receipt.update(status="Canceled",message="Generation canceled.")
            else:
                receipt.update(status="Failed",message="Generation failed. See the matching task for details.")
        except (OSError,ValueError,RuntimeError) as error:
            receipt.update(status="Failed",message=str(error) if isinstance(error,ValueError)
                           else "Could not validate the completed generated media.")
        finally:
            with self.director.lock:
                try:
                    if self._load(path).get("task_id")==task_id:
                        self._save(path,receipt)
                finally:
                    self.active.pop(task_id,None)

    @staticmethod
    def _display(row):
        return {k:row.get(k) for k in ("shot","model","name","kind","prompt","seed","status","task_id",
                                        "asset","message")}

    def status(self,ident,shot_id):
        with self.director.lock:
            project=self.director._project(ident)
            try:
                row=self._load(self._path(project,shot_id))
            except FileNotFoundError:
                return None
            if row["status"] in ACTIVE:
                live=self.active.get(row["task_id"])
                row.update(status=("Queued" if live[2]["status"]=="queued" else "Running") if live else "Interrupted",
                           message=(live[2]["state"].get("generation_stage") or "See Tasks for progress.")
                           if live else "The app closed or the task was interrupted. Generate again when ready.")
            return self._display(row)

    def cancel(self,ident,shot_id,task_id):
        with self.director.lock:
            row=self.status(ident,shot_id)
            if row and row["task_id"]==task_id and task_id in self.active:
                key,event,record=self.active[task_id]
                if record["status"] in {"queued","running"}:
                    event.set()
                    self.queue.cancel_queued(key)

    def attach(self,ident,shot_id,task_id,approved=False):
        if approved is not True:
            raise PermissionError("Approve attaching the completed shot output.")
        with self.director.lock:
            project=self.director._project(ident)
            path=self._path(project,shot_id)
            row=self._load(path)
            if row["task_id"]!=task_id or row["status"]!="Ready":
                raise ValueError("Choose the current finished shot generation.")
            doc,shot=self._shot(project,shot_id)
            if shot["prompt"]!=row["prompt"] or shot["visual"]!=row["previous_visual"]:
                raise ValueError("This shot's prompt or picture changed. Generate again or use Import media.")
            data=row["asset"]
            ref=describe(self.app,data["path"],provenance=False)
            if (ref.kind,ref.size_bytes,str(ref.modified_ns))!=(row["kind"],data["size"],data["modified_ns"]):
                raise ValueError("The generated asset changed. Generate again.")
            if ref.kind=="video" and data["seconds"]+.01<shot["length"]/doc["fps"]:
                raise ValueError("The generated clip is shorter than this shot. Shorten the shot and try again.")
            source=self.app/ref.asset
            folder=project.root/"media"
            _plain(folder,True)
            target=folder/(uuid4().hex[:10]+"-director-"+("still" if ref.kind=="image" else "shot")+"."+ref.format)
            created=False
            try:
                with source.open("rb") as reader,target.open("xb") as writer:
                    created=True
                    remaining=ref.size_bytes
                    while data:=reader.read(1024*1024):
                        remaining-=len(data)
                        if remaining<0:
                            raise ValueError("The generated asset changed during attachment.")
                        writer.write(data)
                after=describe(self.app,ref.asset,provenance=False)
                if remaining or (after.size_bytes,after.modified_ns)!=(ref.size_bytes,ref.modified_ns):
                    raise ValueError("The generated asset changed during attachment.")
                shot["visual"]={"kind":ref.kind,"media":"media/"+target.name,"trim":0}
                updated=self.director.save(ident,doc)
            except BaseException:
                if created:
                    target.unlink(missing_ok=True)
                raise
            self._save(path,{**row,"status":"Attached","message":"Added to the saved shot."})
            return self.director._describe(ident,project,updated)

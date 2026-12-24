"""Local reusable snapshots of the app's supported workflow canvas only."""
import json
from hashlib import sha256
import re
import stat
import tempfile
import threading
import time
from pathlib import Path
from uuid import uuid4

from custom_workflows import MODEL_FIELDS, STEPS, plan

TOKEN = re.compile(r"\{\{([A-Za-z][A-Za-z0-9_]{0,31})\}\}")
KEY = re.compile(r"[a-f0-9]{32}")
OPTIONS = {"use_hi3d","use_ultratex","use_supratex","supratex_size","supratex_max_faces",
           "supratex_seed","supratex_finish","supratex_orientation"}
REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


def _plain(path, folder=False):
    props=path.lstat()
    if getattr(props,"st_file_attributes",0)&REPARSE or stat.S_ISLNK(props.st_mode):
        raise ValueError("Linked templates and receipts are not supported.")
    if not (stat.S_ISDIR if folder else stat.S_ISREG)(props.st_mode):
        raise ValueError("Choose a local template or receipt file.")
    return props


def _name(value,limit):
    if not isinstance(value,str) or not value.strip() or len(value)>limit or "\0" in value:
        raise ValueError("Enter a nonempty template name or variable label.")
    return value.strip()


def _variables(raw,names):
    if not isinstance(raw,list) or len(raw)!=len(names) or len(raw)>12:
        raise ValueError("Define each variable once; use up to 12 variables.")
    result={}
    for row in raw:
        if not isinstance(row,dict) or set(row)!={"name","type","label"}:
            raise ValueError("Invalid template variable definition.")
        key,kind=row["name"],row["type"]
        if not isinstance(key,str) or key not in names or key in result or kind not in ("text","integer","boolean"):
            raise ValueError("Define each used prompt variable once with a supported type.")
        result[key]={"type":kind,"name":key,"label":_name(row["label"],64)}
    return [result[name] for name in names]


def _encode_value(schema,value):
    kind=schema["type"]
    if kind=="text" and isinstance(value,str) and 0<len(value.strip())<=800 and "\0" not in value:
        return value.strip()
    if kind=="integer" and type(value) is int and -2147483648<=value<=2147483647:
        return str(value)
    if kind=="boolean" and type(value) is bool:
        return "true" if value else "false"
    raise ValueError(f"Enter a valid {kind} for {schema['label']}.")


def _graph(nodes,edges):
    # The runner owns topology validation. Persist only fields this runner understands.
    plan(nodes,edges)
    clean=[]
    names={}
    for source in nodes:
        node={key:source[key] for key in ("id","kind","text","models",*sorted(OPTIONS)) if key in source}
        if node["kind"]=="prompt":
            for key in TOKEN.findall(node.get("text","")):
                names.setdefault(key,None)
        clean.append(node)
    return clean,edges,list(names)


class Templates:
    def __init__(self,app,runner,choices,*,storage):
        self.app=Path(app).resolve()
        self.root=Path(storage).absolute()
        self.runner=runner
        self.choices=choices
        self.lock=threading.RLock()
        self.active=set()

    def _folder(self,kind):
        self.root.mkdir(exist_ok=True)
        _plain(self.root,True)
        folder=self.root/kind
        folder.mkdir(exist_ok=True)
        _plain(folder,True)
        return folder

    def _path(self,kind,key):
        if not isinstance(key,str) or not KEY.fullmatch(key):
            raise ValueError("Choose a saved template or workflow run.")
        return self._folder(kind)/(key+".json")

    def _read(self,path):
        if _plain(path).st_size>900_000:
            raise ValueError("Workflow record is too large.")
        row=json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(row,dict) or row.get("schema") not in (1,2):
            raise ValueError("Unsupported workflow record.")
        return row

    def _write(self,path,row):
        if path.exists() or path.is_symlink():
            _plain(path)
        with tempfile.NamedTemporaryFile(dir=path.parent,mode="w",encoding="utf-8",delete=False) as stream:
            tmp=Path(stream.name)
            try:
                json.dump(row,stream,ensure_ascii=False)
            except BaseException:
                stream.close()
                tmp.unlink(missing_ok=True)
                raise
        try:
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)

    def save(self,name,nodes,edges,variables):
        nodes,edges,names=_graph(nodes,edges)
        definitions=_variables(variables,names)
        row={"schema":1,"id":uuid4().hex,"name":_name(name,100),"nodes":nodes,"edges":edges,
             "variables":definitions,"created_at":time.time()}
        with self.lock:
            self._write(self._path("templates",row["id"]),row)
        return self.view(row["id"])

    def _read_list(self,kind):
        rows=[]
        files=sorted(self._folder(kind).glob("*.json"),key=lambda item:item.lstat().st_mtime,reverse=True)
        for file in files[:120]:
            try:
                if KEY.fullmatch(file.stem):
                    rows.append(self._read(file))
            except (ValueError,OSError,RecursionError):
                continue
        return rows

    def list(self):
        with self.lock:
            return [{key:row.get(key) for key in ("id","name","created_at")} for row in self._read_list("templates")]

    def _template(self,id):
        row=self._read(self._path("templates",id))
        if row.get("schema")!=1 or row.get("id")!=id:
            raise ValueError("This template record is damaged.")
        nodes,edges,names=_graph(row["nodes"],row["edges"])
        return {**row,"nodes":nodes,"edges":edges,"variables":_variables(row["variables"],names)}

    def rename(self,id,name):
        name=_name(name,100)
        if any(ord(ch)<32 or ord(ch)==127 for ch in name):
            raise ValueError("Workflow names cannot contain control characters.")
        with self.lock:
            row=self._template(id)
            self._write(self._path("templates",id),{**row,"name":name})
        return self.view(id)

    def view(self,id):
        with self.lock:
            row=self._template(id)
            return {key:row[key] for key in ("id","name","created_at","variables")}

    def _check(self,order):
        avail={}
        rows=[]
        for node,kind,_,_,models in order:
            if kind=="prompt":
                continue
            if kind not in avail:
                avail[kind]=self.choices(kind)
            for group,label in MODEL_FIELDS[kind].items():
                selected=models.get(group)
                options=avail[kind].get(group,[])
                row=next((option for option in options if option.get("id")==selected),{})
                state="Available"
                if not selected:
                    state="Choose an explicit model in the canvas"
                elif (":" in selected and
                      not selected.startswith(("ollama:","catalog:"))) or "cloud" in selected.casefold():
                    state="Not a supported local model"
                elif not row:
                    state="Not found in the supported local inventory"
                elif any(row.get(key) for key in ("cloud","remote","setup_required","reference_required","install_required","hardware_blocked","hardware_ineligible")) or row.get("installed") is False:
                    state="Model requires setup, a reference input, or supported hardware"
                elif selected.startswith("ollama:") and row.get("status")!="Installed":
                    state="Not confirmed ready by the installed Ollama inventory"
                rows.append({"node":node,"kind":kind,"label":label,"model":selected,"state":state,"ready":state=="Available"})
            for flag in ("use_hi3d","use_ultratex","use_supratex"):
                if models.get(flag) is True:
                    rows.append({"node":node,"kind":kind,"label":flag,"state":"Run optional refiners from the original canvas","ready":False})
        return rows

    def inspect(self,id,values):
        with self.lock:
            row=self._template(id)
            schema=row["variables"]
            if not isinstance(values,dict) or set(values)!={p["name"] for p in schema}:
                raise ValueError("Fill in each template variable.")
            resolved={p["name"]:_encode_value(p,values[p["name"]]) for p in schema}
            nodes=[{**n,"text":TOKEN.sub(lambda m:resolved[m[1]],n.get("text",""))}
                   if n["kind"]=="prompt" else n for n in row["nodes"]]
            order=plan(nodes,row["edges"])
            checks=self._check(order)
            return row,nodes,checks

    def validate(self,id,values):
        row,nodes,checks=self.inspect(id,values)
        order=plan(nodes,row["edges"])
        return {"name":row["name"],"dependencies":checks,"review":self._fingerprint(order),
                "ready":all(item["ready"] for item in checks),"steps":self._review_steps(order)}

    @staticmethod
    def _fingerprint(order):
        return sha256(json.dumps(order,ensure_ascii=True,sort_keys=True,separators=(",",":")).encode("ascii")).hexdigest()

    @staticmethod
    def _review_steps(order):
        return [{"id":ident,"kind":kind,"label":STEPS[kind][0],"input_from":source,
                 "output_type":STEPS[kind][2],"prompt":text if kind=="prompt" else "",
                 "models":models} for ident,kind,text,source,models in order]

    def _pack(self,step,result):
        _,kind,text,_,_=step
        output=STEPS[kind][2]
        if output=="text":
            if not isinstance(result,str) or not result.strip() or len(result)>5500 or "\0" in result:
                raise ValueError("The workflow text output was empty or exceeded the checkpoint limit.")
            if kind=="prompt" and result!=text:
                raise ValueError("The prompt does not match the reviewed input.")
            return {"text":result}
        from asset_handoff import describe
        reference=describe(self.app,result.get("url") if isinstance(result,dict) else None,provenance=False)
        # 3D templates can finish in a mesh or the studio's supported splat variant.
        if reference.kind not in {"Image":{"image"},"3D":{"mesh","splat"},"Audio":{"audio"}}[output]:
            raise ValueError("The engine returned an unexpected artifact type.")
        return {"asset":reference.asset,"type":reference.kind,
                "size":reference.size_bytes,"modified_ns":str(reference.modified_ns)}

    def _unpack(self,step,value):
        if not isinstance(value,dict):
            raise ValueError("A workflow checkpoint is invalid.")
        result=value.get("text") if STEPS[step[1]][2]=="text" else {"url":value.get("asset")}
        if self._pack(step,result)!=value:
            raise ValueError("A completed workflow output changed. Start a new reviewed run.")
        return result

    def start(self,id,values,approved=False,review=None):
        if approved is not True:
            raise PermissionError("Review and run the local template explicitly.")
        row,nodes,checks=self.inspect(id,values)
        order=plan(nodes,row["edges"])
        stamp=self._fingerprint(order)
        if review is not None and review!=stamp:
            raise ValueError("This workflow changed. Review the current plan before running.")
        if not all(item["ready"] for item in checks):
            raise ValueError("This template has dependencies that are not ready.")
        key=uuid4().hex
        receipt={"schema":2,"id":key,"template":id,"name":row["name"],"status":"Starting",
                 "created_at":time.time(),"finished_at":None,"steps":[],"attempt":1,
                 "plan":{"nodes":nodes,"edges":row["edges"],"review":stamp},"completed":{}}
        with self.lock:
            return self._launch(receipt,order,{})

    def _launch(self,receipt,order,completed):
        key=receipt["id"]
        path=self._path("runs",key)
        if self.active or self.runner.snapshot()["status"]=="Running":
            raise ValueError("Wait for the current workflow to finish.")
        self._write(path,receipt)
        self.active.add(key)

        def checkpoint(step,result):
            value=self._pack(step,result)
            with self.lock:
                updated={**receipt["completed"],step[0]:value}
                self._write(path,{**receipt,"completed":updated})
                receipt["completed"]=updated

        def finish(snapshot):
            outputs=[]
            for ident,kind,_,_,_ in order:
                state=snapshot.get("steps",{}).get(ident,{})
                datum=receipt["completed"].get(ident,{})
                outputs.append({"kind":kind,"status":"Done" if datum else state.get("status","Not run"),
                                "asset":datum.get("asset")})
            final={**receipt,"status":snapshot["status"],"steps":outputs,"finished_at":time.time()}
            with self.lock:
                try:
                    self._write(path,final)
                finally:
                    self.active.discard(key)
        try:
            state=self.runner.start(key,receipt["plan"]["nodes"],receipt["plan"]["edges"],on_finish=finish,
                                    checkpoint=checkpoint,completed=completed)
        except Exception:
            self.active.discard(key)
            self._write(path,{**receipt,"status":"Not started","finished_at":time.time()})
            raise
        return {"id":key,"status":state["status"]}

    def resume(self,key,approved=False,attempt=None):
        if approved is not True:
            raise PermissionError("Approve continuing the reviewed local plan explicitly.")
        with self.lock:
            row=self._read(self._path("runs",key))
            if row.get("schema")!=2 or row.get("id")!=key or row.get("status") not in {
                "Canceled","Failed","Starting","Not started"
            } or key in self.active or type(attempt) is not int or attempt!=row.get("attempt"):
                raise ValueError("Refresh and choose a current paused or interrupted workflow.")
            if attempt>=50:
                raise ValueError("Restart from the template after 50 attempts.")
            nodes,edges,_=_graph(row["plan"]["nodes"],row["plan"]["edges"])
            order=plan(nodes,edges)
            if self._fingerprint(order)!=row["plan"]["review"]:
                raise ValueError("The reviewed workflow record changed. Start from the template.")
            saved=row["completed"]
            if not isinstance(saved,dict) or set(saved)!={step[0] for step in order[:len(saved)]}:
                raise ValueError("The workflow checkpoint is inconsistent.")
            completed={step[0]:self._unpack(step,saved[step[0]]) for step in order[:len(saved)]}
            checks=self._check(order[len(saved):])
            if not all(item["ready"] for item in checks):
                raise ValueError("A remaining workflow step needs a local model that is not ready.")
            return self._launch({**row,"status":"Starting","attempt":attempt+1,"finished_at":None,"steps":[]},
                                order,completed)

    def runs(self):
        with self.lock:
            current=self.runner.snapshot()
            rows=self._read_list("runs")
            for row in rows:
                if row.get("status")=="Starting":
                    if row.get("id") in self.active:
                        row["status"]="Running" if current["status"]=="Running" else "Recording result"
                    else:
                        row["status"]="Interrupted"
                if row.get("schema")==2:
                    try:
                        doc=row.pop("plan")
                        saved=row.pop("completed")
                        order=plan(doc["nodes"],doc["edges"])
                        row["review_steps"]=self._review_steps(order)
                        row["resume_available"]=row["status"] in {"Canceled","Failed","Interrupted","Not started"}
                        if not row["steps"]:
                            row["steps"]=[{"kind":kind,"status":"Done" if ident in saved else
                                          current.get("steps",{}).get(ident,{}).get("status","Not run")
                                              if row["status"]=="Running" else "Not run",
                                          "asset":saved.get(ident,{}).get("asset")}
                                          for ident,kind,_,_,_ in order]
                    except (AttributeError,KeyError,TypeError,ValueError):
                        row.update(status="Invalid record",resume_available=False)
            return rows

    def cancel(self,key):
        if not isinstance(key,str) or not KEY.fullmatch(key):
            raise ValueError("Choose a running workflow receipt.")
        self.runner.cancel(expected_id=key)

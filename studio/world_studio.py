"""World Studio's opt-in connector to Tencent's documented Linux CLI."""
import json
import os
from pathlib import Path
import re
import subprocess
import threading
from uuid import uuid4

_lock = threading.Lock()
_active = set()
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _base(config):
    distro = config.get("distro", "")
    root, python = (str(config.get(k, "")) for k in ("repo", "python"))
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", distro) or distro.startswith("-"):
        raise ValueError("Enter your installed WSL distribution name.")
    for value in (root, python):
        if not value.startswith("/") or value.startswith("//") or any(c in value for c in "\r\n\0"):
            raise ValueError("Enter absolute Linux paths for the Tencent folder and its Python.")
    exe = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "wsl.exe"
    return [str(exe), "-d", distro, "--cd", root, "--exec"], python


def _read(app):
    try:
        return json.loads((Path(app) / "world-studio.json").read_text(encoding="utf8"))
    except (OSError, ValueError):
        return {}


def _write(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf8")
    tmp.replace(path)


def check(app, distro, repo, python, model='hunyuan'):
    if model not in ('hunyuan', 'worldgen'):
        raise ValueError('Unknown world model')
    cfg = {"distro": distro.strip(), "repo": repo.strip(), "python": python.strip(), "model": model}
    argv, interpreter = _base(cfg)
    setup = ("import worldgen,open3d,pytorch3d; assert callable(worldgen.WorldGen);" if model == "worldgen" else
             "assert all(pathlib.Path(f).is_file() for f in ['demo_panogen.py','demo_scenegen.py']), 'Tencent CLI not found';")
    code = ("import pathlib,torch,json,re;" + setup +
            "assert torch.cuda.is_available(), 'CUDA not available in WSL';"
            "cap=torch.cuda.get_device_capability(0);"
            "arch='sm_'+str(cap[0])+str(cap[1]);"
            "compiled=torch.cuda.get_arch_list();"
            "print(json.dumps({'gpu':torch.cuda.get_device_name(0),'vram':round(torch.cuda.get_device_properties(0).total_memory/1024**3,1),'capability':list(cap),'compiled_architectures':compiled,'arch_supported':arch in compiled or arch+'a' in compiled}))")
    result = subprocess.run(argv + [interpreter, "-c", code], capture_output=True, text=True, errors="replace",
                            timeout=30, creationflags=_NO_WINDOW)
    if result.returncode != 0:
        raise ValueError("WSL preflight failed. Verify your distribution, Tencent checkout, Python environment and CUDA.")
    gpu = json.loads(result.stdout.splitlines()[-1])
    cfg["eligible"] = gpu["vram"] >= (10 if model == "worldgen" else 23.5) and gpu.get("arch_supported", False)
    gpu["eligible"] = cfg["eligible"]
    with _lock:
        _write(Path(app) / "world-studio.json", cfg)
    return gpu


def status(app):
    home = Path(app) / "generated" / "worlds"
    with _lock:
        rows = []
        for path in sorted(home.glob("*/job.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:25]:
            try:
                row = json.loads(path.read_text(encoding="utf8"))
            except (OSError, ValueError):
                continue
            if row.get("state") in ("Panorama", "Building scene") and str(path.parent) not in _active:
                row["state"] = "Interrupted or running in a different Studio session"
            row["id"]=path.parent.name
            rows.append(row)
        return {"config": _read(app), "jobs": rows}


def start(app, prompt, approved, model="hunyuan",*,queue=None):
    from engine_registry import mode_for,require_route
    from job_control import managed_process,Cancelled
    require_route(mode_for(app),'external')
    event=threading.Event()
    state={}
    def invoke(command,stdout,**unused):
        if queue is None:
            return subprocess.run(command,stdout=stdout,**unused)
        with managed_process(command,event,stdout=stdout) as process:
            while process.poll() is None:
                if event.wait(.3):raise Cancelled()
            if process.returncode:raise RuntimeError('World worker failed.')

    if approved is not True:
        raise ValueError("Confirm generation and potential upstream model downloads first.")
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 3000:
        raise ValueError("Enter a prompt of 1–3000 characters.")
    with _lock:
        if _active:
            raise ValueError("A local world job is already running.")
        cfg = _read(app)
        if cfg.get("eligible") is not True or cfg.get("model", "hunyuan") != model:
            raise ValueError("Check a compatible environment first. This connector does not start downloads below the selected model’s memory threshold or on an unsupported CUDA architecture.")
        argv, interpreter = _base(cfg)
        out = (Path(app) / "generated" / "worlds" / uuid4().hex).resolve()
        out.mkdir(parents=True)
        path = out / "job.json"
        row = {"id":out.name, "folder": str(out), "state": "Starting", "model": model, "log": str(out / "generation.log")}
        _write(path, row)
        _active.add(str(out))

    def update(label):
        state.update(message=label,generation_stage=label)
        with _lock:
            row["state"] = label
            _write(path, row)

    def work():
        try:
            linux = subprocess.check_output(argv + ["wslpath", "-a", str(out)], text=True,
                                            timeout=15, creationflags=_NO_WINDOW).strip()
            with (out / "generation.log").open("wb") as log:
                if model == "worldgen":
                    update("Building WorldGen PLY mesh")
                    code = ("import sys,torch,open3d;"
                            "from worldgen import WorldGen;"
                            "generator=WorldGen(mode='t2s',device=torch.device('cuda'),low_vram=True);"
                            "mesh=generator.generate_world(sys.argv[1],return_mesh=True);"
                            "assert len(mesh.vertices) and len(mesh.triangles), 'Empty scene mesh';"
                            "assert open3d.io.write_triangle_mesh(sys.argv[2],mesh), 'PLY export failed'")
                    invoke(argv + [interpreter, "-c", code, prompt, linux + "/world.ply"],
                                   stdout=log, stderr=subprocess.STDOUT, check=True, creationflags=_NO_WINDOW)
                else:
                    update("Panorama")
                    invoke(argv + [interpreter, "demo_panogen.py", "--prompt", prompt,
                                          "--output_path", linux], stdout=log, stderr=subprocess.STDOUT,
                                   check=True, creationflags=_NO_WINDOW)
                    if not (out / "panorama.png").is_file():
                        raise RuntimeError("Panorama missing")
                    update("Building scene")
                    invoke(argv + [interpreter, "demo_scenegen.py", "--image_path", linux + "/panorama.png",
                                          "--classes", "outdoor", "--output_path", linux],
                                   stdout=log, stderr=subprocess.STDOUT, check=True, creationflags=_NO_WINDOW)
            files = sorted(str(p.relative_to(out)) for p in out.rglob("*") if p.is_file() and
                           p.suffix.lower() in {".ply", ".glb", ".gltf", ".obj", ".spz", ".splat"})
            if not files:
                raise RuntimeError("No supported scene output")
            row["outputs"] = files[:100]
            state.update(result=str(out/files[0]))
            update("Complete")
        except Cancelled:
            update("Canceled")
        except Exception:
            update("Failed; see generation.log")
        finally:
            with _lock:
                _active.discard(str(out))

    if queue is None:
        threading.Thread(target=work, daemon=True).start()
    else:
        from engine_policy import declare
        declare(state,'external',model)
        def skipped():
            with _lock:
                _active.discard(str(out))
                row["state"]="Canceled" if event.is_set() else "Failed before launch"
                _write(path,row)
        with queue.condition:
            try:
                task=queue.submit('world',model+' world generation',work,state,event)
                next(r for r in queue.records if r['id']==task)['skipped']=skipped
            except Exception:
                skipped()
                raise
    return row.copy()

 
def models(app):
    builtin = {
        "worldgen": {"name": "WorldGen", "repository": "https://github.com/ZiYang-xie/WorldGen",
                     "category": "world-generation", "modes": ["Text to world"], "outputs": ["PLY mesh"]},
        "hunyuan": {"name": "HunyuanWorld 1.0", "repository": "https://github.com/Tencent-Hunyuan/HunyuanWorld-1.0",
                    "category": "world-generation", "modes": ["Text to world"], "outputs": ["Scene assets"]},
    }
    try:
        rows = json.loads((Path(app) / "assets" / "world-model-compatibility.json").read_text(encoding="utf8"))["models"]
    except (OSError, ValueError, KeyError):
        rows = []
    found = {}
    cfg = _read(app)
    for item in rows:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            continue
        repo = str(item.get("repository", "")).lower().rstrip("/")
        if "marble" in item["name"].lower() or "worldlabs.ai" in repo:
            continue
        key = {"worldgen":"worldgen", "hunyuanworld-1-0":"hunyuan"}.get(item.get("id"), "")
        if key and repo != builtin[key]["repository"].lower():
            key = ""
        ready = cfg.get("model", "hunyuan") == key and cfg.get("eligible") is True
        found[key or item.get("id", repo or item["name"])] = {
            **item, "connector": key, "preflight_passed": bool(key and ready),
        }
    for key, item in builtin.items():
        if key not in found:
            found[key] = {"id":key, **item, "connector":key,
                          "preflight_passed":cfg.get("model", "hunyuan")==key and cfg.get("eligible") is True}
    return sorted(found.values(), key=lambda row:(not bool(row.get("connector")),row["name"].casefold()))


def output_url(app, ident, file):
    from urllib.parse import quote
    if not isinstance(ident, str) or not re.fullmatch(r"[0-9a-f]{32}", ident):
        raise ValueError("Invalid World Studio job.")
    manifest=file=="export-manifest.json"
    if not isinstance(file, str) or (not manifest and Path(file).suffix.lower() not in {".glb", ".gltf", ".ply", ".obj", ".blend", ".stl", ".spz", ".splat"}):
        raise ValueError("The editor supports self-contained GLB/glTF and triangle PLY.")
    app = Path(app).resolve()
    root = (app / "generated" / "worlds").resolve()
    world = (root / ident).resolve()
    if world.parent != root or not world.is_relative_to(app):
        raise ValueError("Invalid World Studio output folder.")
    result = (world / file).resolve()
    if not result.is_relative_to(world) or not result.is_file():
        raise ValueError("World file unavailable.")
    if manifest:
        record=world/"job.json"
        if record.is_symlink() or not record.is_file() or record.stat().st_size>128_000:
            raise ValueError("World export manifest is unavailable.")
        data=json.loads(record.read_text(encoding="utf8"))
        if data.get("model")!="game-export" or data.get("state")!="Complete" or file not in data.get("outputs",[]):
            raise ValueError("World export manifest is unavailable.")
    return "./" + quote(result.relative_to(app).as_posix(), safe="/")

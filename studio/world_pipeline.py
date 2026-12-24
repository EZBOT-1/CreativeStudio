"""Conservative local World Studio routing and Blender-backed mesh preparation."""
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

QUALITY = {"speed": 0, "balanced": 1, "quality": 2, "maximum": 3}
INPUT_FORMATS = {".glb", ".gltf", ".obj", ".ply", ".stl"}


def route(models, *, input_type, output_type, vram_gib=None, ram_gib=None,
          disk_gib=None, quality="balanced"):
    """Choose among explicitly verified, installed, local backend profiles.

    A model record has id, installed, local, verified, inputs, outputs, and
    profiles. Each profile has quality and measured/documented *_gib minima;
    zero explicitly means no requirement. Missing metrics never imply a fit.
    """
    if quality not in QUALITY:
        raise ValueError("Unknown quality preference.")
    wanted = QUALITY[quality]
    fits, rejected = [], {}
    for model in models:
        ident = model["id"]
        if not all(model.get(flag) is True for flag in ("installed", "local", "verified")):
            rejected[ident] = "Needs an installed, verified local backend."
            continue
        if input_type not in model.get("inputs", ()) or output_type not in model.get("outputs", ()):
            rejected[ident] = "Input/output combination not supported."
            continue
        for profile in model.get("profiles", ()):
            level = QUALITY.get(profile.get("quality"))
            if level is None:
                continue
            pairs = [(profile.get(key), value) for key, value in
                     zip(("vram_gib", "ram_gib", "disk_gib"), (vram_gib, ram_gib, disk_gib))]
            if not all(isinstance(need, (int, float)) and math.isfinite(need) and need >= 0
                       and (need == 0 or isinstance(available, (int, float)) and available >= need)
                       for need, available in pairs):
                continue
            fits.append((abs(level - wanted), level > wanted, pairs[0][0], ident, profile))
        if not any(f[3] == ident for f in fits):
            rejected[ident] = "No documented profile fits available memory and disk."
    if not fits:
        return {"selected": None, "rejected": rejected}
    best = min(fits, key=lambda f: f[:4])
    return {"selected": {"model": best[3], "profile": dict(best[4])}, "rejected": rejected}


def process_mesh(blender, source, destination, *, cleanup=False, decimate_ratio=1.0):
    """Export editable triangle geometry as a new GLB, preserving the source."""
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if not source.is_file() or source.suffix.lower() not in INPUT_FORMATS:
        raise ValueError("Choose an existing GLB, glTF, OBJ, mesh PLY, or STL.")
    if source == destination or destination.exists() or destination.suffix.lower() != ".glb":
        raise ValueError("Choose a new .glb destination.")
    if not math.isfinite(decimate_ratio) or not .05 <= decimate_ratio <= 1:
        raise ValueError("Decimation ratio must be between 0.05 and 1.")
    if not destination.parent.is_dir():
        raise ValueError("The output directory does not exist.")
    with tempfile.TemporaryDirectory(prefix=".creative-world-", dir=destination.parent) as d:
        temp = Path(d)
        request = temp / "request.json"
        request.write_text(json.dumps({
            "source": str(source), "output": str(temp / "result.glb"),
            "report": str(temp / "report.json"), "cleanup": cleanup is True,
            "ratio": decimate_ratio
        }), encoding="utf8")
        result = subprocess.run([str(blender), "-b", "--factory-startup",
                                 "--disable-autoexec", "--python-exit-code", "13",
                                 "--python", str((Path(sys.executable) if getattr(sys, "frozen", False) else Path(__file__)).with_name("world_mesh_worker.py")),
                                 "--", str(request)], capture_output=True, text=True,
                                errors="replace", timeout=900,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if result.returncode or not (temp / "report.json").is_file():
            raise ValueError("Blender could not process this mesh: " + (result.stderr or result.stdout)[-1500:])
        report = json.loads((temp / "report.json").read_text(encoding="utf8"))
        with (temp / "result.glb").open("rb") as src, destination.open("xb") as out:
            shutil.copyfileobj(src, out)
        return {**report, "path": str(destination)}



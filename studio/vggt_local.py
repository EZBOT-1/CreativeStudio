"""Bounded native VGGT inference adapter. No installation, downloads, or mesh synthesis."""
import hashlib
import json
import math
import os
from pathlib import Path
import stat
import struct
import subprocess
import sys
import warnings

REVISION_INFO="https://huggingface.co/facebook/VGGT-1B/blob/1e89c8f/model.safetensors"
CHECKPOINT="https://huggingface.co/facebook/VGGT-1B"
COMMERCIAL="https://huggingface.co/facebook/VGGT-1B-Commercial"
REPO="https://github.com/facebookresearch/vggt"
WEIGHT_SHA="f164acf60724910d8fe1578bb499d800850c7bb0948db7555c413f9fbe60467e"
WEIGHT_SIZE=5026367224
POINT_LIMIT=250_000
REPARSE=getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",0x400)
EXPECTED=("property float x","property float y","property float z","property uchar red",
          "property uchar green","property uchar blue")


def _plain(path,folder=False):
    info=path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info,"st_file_attributes",0)&REPARSE:
        raise ValueError("Linked VGGT files and folders are not accepted.")
    if not (stat.S_ISDIR if folder else stat.S_ISREG)(info.st_mode):
        raise ValueError("Use an ordinary VGGT file or folder.")
    return info


def installation(app):
    """Check an isolated installation's layout without importing any model code."""
    home=Path(app).resolve().parent/"Runtimes"/"world-vggt"
    python=home/"venv"/"Scripts"/"python.exe"
    weights=home/"weights"/"model.safetensors"
    for folder in [home.parent,home]:
        if folder.exists() or folder.is_symlink():
            _plain(folder,True)
    python_ready=weight_size_matches=False
    try:
        for folder in [home/"venv",home/"venv"/"Scripts"]:
            _plain(folder,True)
        python_ready=_plain(python).st_size>0
    except FileNotFoundError:
        pass
    try:
        _plain(home/"weights",True)
        weight_size_matches=_plain(weights).st_size==WEIGHT_SIZE
    except FileNotFoundError:
        pass
    return {"status":"Local files found; runtime and weights not yet verified" if python_ready and weight_size_matches
            else "Official local setup required",
            "runtime_present":python_ready,"weight_size_matches":weight_size_matches,
            "repository":REPO,"model":CHECKPOINT,"commercial":COMMERCIAL,
            "runtime_folder":str(home),"expected_bytes":WEIGHT_SIZE,"output":"Colored PLY point cloud, relative scale",
            "license":"Original checkpoint is CC BY-NC 4.0; commercial checkpoint is separately gated.",
            "verified_inference":False}


def _validate_weights(file,path_digest=WEIGHT_SHA,path_size=WEIGHT_SIZE):
    if _plain(file).st_size!=path_size:
        raise ValueError("VGGT weight byte count does not match the official checkpoint.")
    with file.open("rb") as stream:
        value=hashlib.file_digest(stream,"sha256").hexdigest()
    if value!=path_digest:
        raise ValueError("VGGT weight SHA-256 does not match the official checkpoint.")


def _input_count(paths,device):
    if device not in ("cpu","cuda"):
        raise ValueError("Choose CPU or CUDA for this local reconstruction.")
    if not isinstance(paths,(tuple,list)) or not 2<=len(paths)<=(2 if device=="cpu" else 4):
        raise ValueError("Use exactly two overlapping views for CPU, or two to four for CUDA.")


def prepare_views(paths,destination,device):
    """Accept ordered native-picker Paths only; decode/rewrite without EXIF or other metadata."""
    from PIL import Image, ImageOps
    _input_count(paths,device)
    destination=Path(destination)
    _plain(destination,True)
    normalized=[]
    seen=set()
    for index,name in enumerate(paths):
        path=Path(name)
        size=_plain(path).st_size
        if not size or size>20_000_000 or path.suffix.lower() not in {".jpg",".jpeg",".png",".webp"}:
            raise ValueError("Use local PNG, JPEG, or WebP photographs no larger than 20 MB each.")
        with warnings.catch_warnings():
            warnings.simplefilter("error",Image.DecompressionBombWarning)
            try:
                with Image.open(path) as picture:
                    if picture.format not in ("JPEG","PNG","WEBP") or getattr(picture,"n_frames",1)!=1:
                        raise ValueError("Use still JPEG, PNG or WebP photographs only.")
                    if min(picture.size)<64 or picture.width*picture.height>24_000_000:
                        raise ValueError("Use photographs between 64 pixels per side and 24 megapixels.")
                    rgb=ImageOps.exif_transpose(picture).convert("RGB")
            except (Image.DecompressionBombError,Image.DecompressionBombWarning) as err:
                raise ValueError("That image exceeds safe decode limits.") from err
        rgb.thumbnail((1600,1600))
        digest=hashlib.sha256(struct.pack('<II',*rgb.size)+rgb.tobytes()).digest()
        if digest in seen:
            raise ValueError("Choose different overlapping views, not duplicate images.")
        seen.add(digest)
        normalized.append(rgb)
    chosen=[]
    for index,im in enumerate(normalized):
        target=destination/("view-%02d.png"%index)
        with target.open("xb") as stream:
            im.save(stream,format="PNG")
        chosen.append(target)
    return chosen


def validate_cloud(path):
    """Verify this adapter's exact binary PLY vertex layout. A mesh is rejected."""
    path=Path(path)
    props=_plain(path)
    with path.open("rb") as stream:
        def line():
            try:
                return stream.readline(160).decode("ascii").strip()
            except UnicodeError as error:
                raise ValueError("Invalid native reconstruction PLY header.") from error
        if line()!="ply" or line()!="format binary_little_endian 1.0":
            raise ValueError("Output is not the adapter's point-cloud PLY.")
        row=line()
        if not row.startswith("element vertex ") or not row.rsplit(" ",1)[-1].isdigit():
            raise ValueError("Invalid point count.")
        count=int(row.rsplit(" ",1)[-1])
        if not 32<=count<=POINT_LIMIT or tuple(line() for _ in EXPECTED)!=EXPECTED or line()!="end_header":
            raise ValueError("Invalid point geometry or unintended non-point data.")
        start=stream.tell()
        if props.st_size-start!=count*15:
            raise ValueError("Point cloud is incomplete.")
        bounds=[[math.inf,-math.inf] for _ in range(3)]
        for point in struct.iter_unpack("<fffBBB",stream.read()):
            for i,coordinate in enumerate(point[:3]):
                if not math.isfinite(coordinate) or abs(coordinate)>1e6:
                    raise ValueError("Point coordinates are not finite or inside display bounds.")
                bounds[i][0]=min(bounds[i][0],coordinate)
                bounds[i][1]=max(bounds[i][1],coordinate)
        if sum(b-a>1e-6 for a,b in bounds)<2:
            raise ValueError("Point cloud has degenerate spatial extent.")
        return {"points":count,"bounds":bounds,"has_faces":False,"output_type":"point-cloud","scale":"relative"}


def run_local(app,paths,destination,*,device,approved=False,noncommercial=False):
    """Internal adapter, called only after the owner approves this installed backend and images."""
    if approved is not True or noncommercial is not True:
        raise PermissionError("Explicitly approve this local backend and confirm noncommercial use of this checkpoint.")
    _input_count(paths,device)
    ready=installation(app)
    if not (ready["runtime_present"] and ready["weight_size_matches"]):
        raise ValueError("Install the documented official VGGT environment and checkpoint first.")
    home=Path(ready["runtime_folder"])
    interpreter=home/"venv"/"Scripts"/"python.exe"
    weights=home/"weights"/"model.safetensors"
    out=Path(destination).absolute()
    out.mkdir(parents=True,exist_ok=True)
    _plain(out,True)
    if any(out.iterdir()):
        raise ValueError("Create a new empty reconstruction folder.")
    _validate_weights(weights)
    views=out/"inputs"
    views.mkdir()
    accepted=prepare_views(paths,views,device)
    script=Path(sys.executable).resolve().parent/"vggt_local.py" if getattr(sys,"frozen",False) else Path(__file__).resolve()
    env={k:v for k,v in os.environ.items() if k.upper() in {"SYSTEMROOT","WINDIR","PATH","TEMP","TMP","LOCALAPPDATA","PROGRAMFILES","PROGRAMFILES(X86)","PROGRAMDATA"}}
    env.update(HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1",HF_DATASETS_OFFLINE="1")
    if device=="cpu":
        env["CUDA_VISIBLE_DEVICES"]=""
    args=[str(interpreter),"-I",str(script),"--local-worker",str(weights),str(out/"reconstruction.ply"),device,
          *(str(v) for v in accepted)]
    with (out/"generation.log").open("xb") as log:
        proc=subprocess.run(args,stdout=log,stderr=subprocess.STDOUT,cwd=out,env=env,
                            timeout=1200,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    if proc.returncode:
        raise RuntimeError("VGGT local inference stopped; no point cloud was published. See generation.log.")
    result=validate_cloud(out/"reconstruction.ply")
    result.update(model="facebook/VGGT-1B",checkpoint_sha256=WEIGHT_SHA,device=device,views=len(accepted),
                  outputs=["reconstruction.ply"],editable_mesh=False)
    (out/"reconstruction.json").write_text(json.dumps(result,indent=2),encoding="utf-8")
    return result


def _write_ply(output,positions,colors):
    import numpy as np
    positions=np.asarray(positions,dtype=np.float32)
    colors=np.asarray(colors,dtype=np.uint8)
    if positions.ndim!=2 or positions.shape[1]!=3 or positions.shape!=colors.shape or not 32<=len(positions)<=POINT_LIMIT:
        raise ValueError("Unexpected native point reconstruction output.")
    if not np.all(np.isfinite(positions)) or (np.abs(positions)>1e6).any():
        raise ValueError("Point coordinates are outside display bounds.")
    data=np.empty(len(positions),dtype=np.dtype([("xyz","<f4",(3,)),("rgb","u1",(3,))],align=False))
    data["xyz"]=positions;data["rgb"]=colors
    header=["ply","format binary_little_endian 1.0",f"element vertex {len(positions)}",*EXPECTED,"end_header",""]
    temp=output.with_suffix(".partial")
    try:
        with temp.open("xb") as stream:
            stream.write("\n".join(header).encode("ascii"));data.tofile(stream)
        validate_cloud(temp)
        if output.exists() or output.is_symlink():
            raise FileExistsError("An existing output is never overwritten.")
        temp.replace(output)
    finally:
        temp.unlink(missing_ok=True)


def _worker(weights,output,device,paths):
    import contextlib
    import numpy as np
    import torch
    from safetensors.torch import load_model
    from vggt.models.vggt import VGGT
    from vggt.utils.load_fn import load_and_preprocess_images
    _input_count(paths,device)
    if device=="cuda":
        if not torch.cuda.is_available():
            raise RuntimeError("Native CUDA is unavailable in the approved VGGT runtime.")
        major,minor=torch.cuda.get_device_capability(0)
        tag=f"sm_{major}{minor}"
        if tag not in torch.cuda.get_arch_list() and tag+"a" not in torch.cuda.get_arch_list():
            raise RuntimeError(f"The installed PyTorch wheel does not list {tag}; a supported CUDA wheel is required.")
        if torch.cuda.mem_get_info(0)[0]<12*1024**3:
            raise RuntimeError("Fewer than 12 GiB of free CUDA memory. Exit GPU jobs or select CPU with two views.")
        # Verify at least a real supported kernel, rather than assumptions from reported capabilities.
        if float(torch.ones(4,device="cuda").sum().item())!=4:
            raise RuntimeError("CUDA smoke test failed.")
        dtype=torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
        precision=torch.autocast("cuda",dtype=dtype)
    else:
        torch.set_num_threads(min(6,os.cpu_count() or 1))
        precision=contextlib.nullcontext()
    model=VGGT().eval()
    load_model(model,str(weights),strict=True,device="cpu")
    model=model.to(device)
    images=load_and_preprocess_images(paths).to(device)
    with torch.inference_mode(),precision:
        result=model(images)
    xyz=result["world_points"][0].float().cpu().numpy().reshape(-1,3)
    conf=result["world_points_conf"][0].float().cpu().numpy().reshape(-1)
    rgb=(np.clip(images.permute(0,2,3,1).float().cpu().numpy(),0,1)*255).astype(np.uint8).reshape(-1,3)
    if len(xyz)!=len(conf) or len(xyz)!=len(rgb):
        raise RuntimeError("Point dimensions differ from the official VGGT output contract.")
    mask=np.isfinite(xyz).all(axis=1)&(np.abs(xyz)<=1e6).all(axis=1)&np.isfinite(conf)
    if not mask.any():
        raise RuntimeError("VGGT did not return finite points.")
    cut=np.percentile(conf[mask],50)
    ids=np.flatnonzero(mask&(conf>=cut))
    if len(ids)>POINT_LIMIT:
        ids=ids[np.linspace(0,len(ids)-1,POINT_LIMIT,dtype=np.int64)]
    _write_ply(Path(output),xyz[ids],rgb[ids])


if __name__=="__main__" and len(sys.argv)>5 and sys.argv[1]=="--local-worker":
    _worker(*sys.argv[2:5],sys.argv[5:])

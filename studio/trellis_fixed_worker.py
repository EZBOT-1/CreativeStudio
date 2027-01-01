"""TRELLIS.2 Q6 direct proof worker; intentionally not registered in released app.
Runs only a single prepared-alpha 512 image on one NVIDIA CUDA device. Geometry by
default; optional experimental PBR path mirrors reviewed Pixel material/UV calls.
No workflow, server, custom-node discovery, model downloader, or installation.
"""
from __future__ import annotations
import argparse, hashlib, importlib.util, json, math, os, re, socket, stat, sys, time
from pathlib import Path

WORKSPACE=Path(__file__).resolve().parent
CORE_SHA="5339e747e77970b6b700137e830c9be1f9e2dbf56af88473acbc7daccfedb1fa"
BACKENDS_SHA="b130cef0fc8491092455e3e29d922ffcaf90c398f5b075459a58cd278f1329f1"
MODELS_SHA="407f827b06950eaa69fd177eb01752c3aa0302cae80c5b4df0418639c06953f7"
MATERIAL_SHA="711dde00077ca2ebcd3538ed3d668c4c6e4a63262d75c6334d40f09d4cdee45a"
GEOMETRY_NAMES={
    "ss_dec_conv3d_16l8_fp16", "ss_flow_img_dit_1_3B_64_bf16",
    "shape_dec_next_dc_f16c32_fp16", "slat_flow_img2shape_dit_1_3B_512_bf16",
}
TEXTURE_NAMES={"tex_dec_next_dc_f16c32_fp16","slat_flow_imgshape2tex_dit_1_3B_512_bf16"}
DINO_DIR="facebook/dinov3-vitl16-pretrain-lvd1689m"
PLUGINS={"ComfyUI-Trellis2-GGUF","ComfyUI-GGUF"}

def sha(path:Path,git=False):
    h=hashlib.sha1() if git else hashlib.sha256()
    with path.open("rb") as stream:
        if git:h.update(b"blob "+str(path.stat().st_size).encode()+b"\0")
        while True:
            data=stream.read(4*1024*1024)
            if not data:break
            h.update(data)
    return h.hexdigest()

def pinned_json(path,expected):
    if sha(path)!=expected:raise ValueError("Reviewed descriptor changed: "+path.name)
    return json.loads(path.read_text(encoding="utf-8"))

def safe(base:Path,rel:str):
    g=Path(rel)
    if g.is_absolute() or ".." in g.parts:raise ValueError("Unsafe relative file path.")
    path=(base/g).resolve(strict=True)
    if not path.is_relative_to(base.resolve(strict=True)) or not path.is_file():
        raise ValueError("Pinned file escaped its local library.")
    return path

def strict_model_root(path):
    path=Path(path)
    if (not path.is_absolute() or '..' in path.parts or str(path).startswith(('\\\\','//'))
            or path.resolve(strict=True)!=path or not path.is_dir()):
        raise ValueError('TRELLIS.2 requires an original local model folder.')
    for piece in (path,*path.parents):
        info=piece.lstat()
        if piece.is_symlink() or getattr(info,'st_file_attributes',0)&0x400:
            raise ValueError('TRELLIS.2 cannot use a redirected model folder.')
    return path

def safe_weight(base,rel):
    path=safe(base,rel)
    if path!=base/Path(rel):raise ValueError('TRELLIS.2 model file was redirected.')
    for piece in (path,*path.parents):
        if not piece.is_relative_to(base):break
        info=piece.lstat()
        if piece.is_symlink() or getattr(info,'st_file_attributes',0)&0x400:
            raise ValueError('TRELLIS.2 model file was redirected.')
    if not stat.S_ISREG(path.lstat().st_mode):raise ValueError('Missing reviewed TRELLIS.2 regular model file.')
    return path

def weight_signature(path):
    s=path.stat();return (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)

def check_weights(root,stamps):
    for rel,expected in stamps.items():
        if weight_signature(safe_weight(root,rel))!=expected:
            raise ValueError('Reviewed TRELLIS.2 model file changed during generation.')

def valid(path:Path,row):
    if path.stat().st_size != row["size"]:raise ValueError("Incomplete installed input: "+path.name)
    if row.get("sha256"):
        actual=sha(path); expected=row["sha256"]
    elif row.get("git_sha1"):
        actual=sha(path,git=True);expected=row["git_sha1"]
    else:raise ValueError("Missing hash for: "+path.name)
    if actual.lower()!=expected.lower():raise ValueError("Installed input checksum mismatch: "+path.name)
    return actual

def selected_weight(name,texture):
    if name in {"pipeline.json","config.json","preprocessor_config.json","model.safetensors"}:return True
    names=GEOMETRY_NAMES|(TEXTURE_NAMES if texture else set())
    return any(name==stem+suffix for stem in names for suffix in (".json",".safetensors","_Q6_K.gguf"))

def verify(home,studio,texture=False,progress=lambda *_:None,models_root=None):
    home=home.resolve(strict=True);studio=studio.resolve(strict=True)
    core=home/"ComfyUI_windows_portable/ComfyUI"
    models=strict_model_root(Path(models_root) if models_root is not None else home/"Models/ComfyUI"); native=home/"PixelBackends/nodes"
    runtime=home/"Runtimes/pixel-comfy"
    back=pinned_json(studio/"assets/pixel-backends.json",BACKENDS_SHA)
    catalog=pinned_json(studio/"assets/pixel-models.json",MODELS_SHA)
    cp=pinned_json(WORKSPACE/"core-pins.json",CORE_SHA)
    material=studio/"trellis_native.py"
    if sha(material)!=MATERIAL_SHA:raise ValueError("Reviewed material loader changed.")
    marker=json.loads((native.parent/"runtime-ready.json").read_text())
    if marker.get("manifest_sha256")!=BACKENDS_SHA:raise ValueError("Pinned Pixel runtime not verified.")
    sel=json.loads((runtime/"torch-selection.json").read_text())
    if (sel.get("compatible"),sel.get("device"),sel.get("torch"),sel.get("cuda"))!=(True,"cuda","2.8.0","128"):
        raise ValueError("No compatible reviewed CUDA geometry runtime.")
    if not (runtime/"Scripts/python.exe").is_file():raise ValueError("Runtime is incomplete.")
    # Verify source pins from existing approved descriptor and only those two plugin trees.
    sources={}
    for src in back["sources"]:
        if src["directory"] not in PLUGINS:continue
        base=native/src["directory"]
        rows={}
        for f in src["files"]:
            path=safe(base,f["name"]);valid(path,f);rows[f["name"]]=f["git_sha1"]
        expected={n.replace("\\","/") for n in rows if n.endswith(".py")}
        actual={p.relative_to(base).as_posix() for p in base.rglob("*.py") if "__pycache__" not in p.parts}
        if actual!=expected:raise ValueError("Extra or missing Python in reviewed plugin: "+src["directory"])
        sources[src["directory"]]={"revision":src["revision"],"count":len(rows)}
    if set(sources)!=PLUGINS:raise ValueError("Reviewed plugin pins absent.")
    progress("plugins",len(sources))
    for n,r in cp["files"].items():
        f=safe(core,n)
        if f.stat().st_size!=r["bytes"] or sha(f)!=r["sha256"]:raise ValueError("Reviewed local Comfy helper changed: "+n)
    # Includes the helper package trees imported by quantization implementation.
    for folder in ("comfy","comfy_api","comfy_execution","comfy_extras"):
        base=core/folder
        actual={p.relative_to(core).as_posix() for p in base.rglob("*.py") if "__pycache__" not in p.parts}
        if not actual.issubset(cp["files"]):raise ValueError("Unreviewed executable Python in helper tree "+folder)
    progress("helpers",len(cp["files"]))
    entry=next(r for r in catalog if r["id"]=="trellis-gguf")
    weights={}; model_paths={};stamps={}
    for row in entry["files"]:
        name=row["destination_name"];directory=row["directory"].replace("\\","/")
        if directory not in {"Trellis2",DINO_DIR} or not selected_weight(name,texture):continue
        path=safe_weight(models,directory+"/"+name)
        progress("verify",name)
        rel=directory+"/"+name;before=weight_signature(path)
        weights[rel]={"bytes":row["size"],"sha256_or_git_sha1":valid(path,row)}
        if weight_signature(safe_weight(models,rel))!=before:raise ValueError('TRELLIS.2 model file changed during verification.')
        stamps[rel]=before
        if directory=="Trellis2":model_paths[name]=path
    allowed=GEOMETRY_NAMES|(TEXTURE_NAMES if texture else set())
    for stem in allowed:
        suffix="_Q6_K.gguf" if stem.endswith("_bf16") else ".safetensors"
        if stem+".json" not in model_paths or stem+suffix not in model_paths:raise ValueError("Incomplete model group: "+stem)
    if not {"pipeline.json"} <= model_paths.keys():raise ValueError("Missing local pipeline.")
    if not {DINO_DIR+"/"+f for f in ("config.json","model.safetensors","preprocessor_config.json")} <= weights.keys():
        raise ValueError("Incomplete local DINOv3.")
    # Runtime import itself is only performed by a future explicitly selected single-GPU proof.
    package_dirs=["torch","torchvision","transformers","safetensors","gguf","cumesh","o_voxel","nvdiffrast","flex_gemm","triton","trimesh","PIL","numpy","cv2"]
    site=runtime/"Lib/site-packages"
    for item in package_dirs:
        if not (site/item).exists():raise ValueError("Missing runtime package: "+item)
    report={"proof_only":True,"plain_512_single_alpha":True,"textures_requested":texture,
            "sources":sources,"helper_revision":cp["revision"],"helper_version":cp["version"],"helper_count":len(cp["files"]),
            "runtime_marker":marker,"runtime_cuda_selection":sel,"installed_weight_groups":len(allowed),"weight_pins":weights,
            "verified_bytes":sum(x["bytes"] for x in weights.values()),"gpu_tested":False}
    return core,models,native,runtime,material,model_paths,stamps,report

def check_cancel(job):
    if (job/"cancel").exists():raise InterruptedError("Proof cancelled.")

def prepare_reference(path):
    """Match the current reviewed single-image Trellis PreProcessImage node crop/padding."""
    import numpy as np
    from PIL import Image,ImageOps
    with Image.open(path) as source:
        im=ImageOps.exif_transpose(source)
        if im.mode!="RGBA" and "transparency" not in im.info:raise ValueError("Use a prepared image with genuine foreground alpha; no background downloader.")
        im=im.convert("RGBA")
    if max(im.size)>2048:
        scale=2048/max(im.size)
        im=im.resize((max(1,int(im.width*scale)),max(1,int(im.height*scale))),Image.Resampling.LANCZOS)
    alpha=np.array(im)[:,:,3]
    if alpha.min()==255:raise ValueError("Opaque input; supply the foreground alpha prepared by existing background remover.")
    rows,cols=np.nonzero(alpha>0.8*255)
    if not len(rows):raise ValueError("No opaque foreground in reference.")
    cx=(cols.min()+cols.max())/2;cy=(rows.min()+rows.max())/2
    size=int(max(cols.max()-cols.min(),rows.max()-rows.min()))
    if size<2:raise ValueError("Foreground is too small.")
    rgb=np.asarray(im.crop((cx-size//2,cy-size//2,cx+size//2,cy+size//2))).astype(np.float32)/255
    rgb=(rgb[:,:,:3]*rgb[:,:,3:4]*255).astype(np.uint8)
    return ImageOps.expand(Image.fromarray(rgb),border=12,fill=(0,0,0))

def verify_geometry(vertices,faces):
    import numpy as np
    v=np.asarray(vertices);f=np.asarray(faces)
    if v.ndim!=2 or v.shape[1]!=3 or f.ndim!=2 or f.shape[1]!=3 or len(v)<3 or len(f)<1:
        raise ValueError("Mesh is empty or malformed.")
    if not np.isfinite(v).all() or not np.issubdtype(f.dtype,np.integer) or f.min()<0 or f.max()>=len(v):
        raise ValueError("Invalid vertices or triangle indices.")
    if not np.isfinite(np.ptp(v,axis=0)).all() or np.max(np.ptp(v,axis=0))<=1e-8:raise ValueError("Degenerate mesh bounds.")
    if not np.any(np.linalg.norm(np.cross(v[f[:,1]]-v[f[:,0]],v[f[:,2]]-v[f[:,0]]),axis=1)>1e-12):
        raise ValueError("Mesh has no nondegenerate triangles.")
    return v,f

def has_embedded_pbr(data):
    import struct
    if len(data)<20 or data[:4]!=b"glTF":return False
    version,length=struct.unpack_from("<II",data,4)
    chunk_size,chunk_type=struct.unpack_from("<II",data,12)
    if version!=2 or length!=len(data) or chunk_type!=0x4E4F534A or 20+chunk_size>length:return False
    doc=json.loads(data[20:20+chunk_size].decode("utf-8"))
    textures=doc.get("textures",[]);images=doc.get("images",[])
    def embedded(info):
        if not isinstance(info,dict):return False
        idx=info.get("index")
        if type(idx)!=int or not 0<=idx<len(textures):return False
        src=textures[idx].get("source")
        if type(src)!=int or not 0<=src<len(images):return False
        return "bufferView" in images[src] and images[src].get("mimeType") in {"image/png","image/jpeg","image/webp"}
    return any(embedded(m.get("pbrMetallicRoughness",{}).get("baseColorTexture")) and
               embedded(m.get("pbrMetallicRoughness",{}).get("metallicRoughnessTexture")) for m in doc.get("materials",[]))

def setup_env(job,gpu,core,models,plugin):
    if not re.fullmatch(r"(?:\d{1,3}|GPU-[a-fA-F0-9-]{36})",gpu):raise ValueError("Choose one physical NVIDIA GPU index or UUID.")
    if "torch" in sys.modules:raise RuntimeError("GPU selection must precede importing Torch.")
    os.environ.update(CUDA_VISIBLE_DEVICES=gpu,CUDA_DEVICE_ORDER="PCI_BUS_ID",HF_HUB_OFFLINE="1",
                      TRANSFORMERS_OFFLINE="1",HF_HUB_DISABLE_TELEMETRY="1",PYTHONDONTWRITEBYTECODE="1",
                      ATTN_BACKEND="sdpa",SPARSE_ATTN_BACKEND="sdpa",TRITON_CACHE_DIR=str(job/"triton"),
                      TORCHINDUCTOR_CACHE_DIR=str(job/"inductor"),TORCH_HOME=str(job/"torch"),PYTORCH_CUDA_ALLOC_CONF="backend:native",
                      HF_HOME=str(job/"hf"),TMP=str(job/"temp"),TEMP=str(job/"temp"))
    for path in ("temp","input","output","user","triton","inductor","torch","hf"): (job/path).mkdir(exist_ok=True)
    def deny(*a,**k):raise RuntimeError("Network is disabled for this offline proof.")
    socket.create_connection=deny;socket.socket.connect=deny;socket.socket.connect_ex=deny
    sys.dont_write_bytecode=True
    sys.path.insert(0,str(core));sys.path.insert(0,str(plugin))
    sys.argv=["trellis-fixed","--base-directory",str(job),"--models-directory",str(models),"--user-directory",str(job/"user"),
              "--offline","--disable-all-custom-nodes","--disable-auto-launch","--disable-async-offload",
              "--disable-dynamic-vram","--disable-fast-disk","--reserve-vram","2","--disable-cuda-malloc"]
    os.chdir(job)

def local_loader(manager, paths, allowed):
    def resolve(name,enable_gguf=False,gguf_quant="Q6_K",precision=None):
        if name not in allowed:raise ValueError("Unreviewed model requested: "+str(name))
        if name.endswith("_bf16"):
            if not enable_gguf or gguf_quant.removeprefix("GGUF_")!="Q6_K":
                raise ValueError("Only reviewed Q6_K quantization is permitted.")
            return str(paths[name+".json"]),str(paths[name+"_Q6_K.gguf"]),True
        return str(paths[name+".json"]),str(paths[name+".safetensors"]),False
    manager.resolve_local_path=resolve
    def prohibit(*_,**__):raise RuntimeError("Model installation/download is prohibited in this proof.")
    manager.ensure_model_files=prohibit
    return resolve

def load_from_path(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);sys.modules[name]=module
    spec.loader.exec_module(module);return module

def run(args, verified):
    core,models,native,runtime,material,paths,stamps,report=verified
    if Path(sys.executable).resolve()!=(runtime/"Scripts/python.exe").resolve():
        raise ValueError("Run with the reviewed PixelArtistry Python runtime.")
    job=args.job.resolve(strict=True)
    if not job.is_relative_to(WORKSPACE) or job==WORKSPACE:
        raise ValueError("Use a separate job subdirectory in this proof workspace.")
    ref=safe(job,"input/reference.png")
    if (job/"result.glb").exists() or (job/"result.tmp").exists() or (job/"report.json").exists():
        raise ValueError("Use a fresh job; no existing outputs are overwritten.")
    if not 2<=args.steps<=50 or not 0<=args.seed<=0x7fffffff:raise ValueError("Bounded steps/seed required.")
    check_cancel(job);t=time.monotonic();last=t;stages={}
    def stage(name):
        nonlocal last
        check_cancel(job);now=time.monotonic();stages[name]=now-last;last=now
        p=job/"stage.tmp";p.write_text(name,encoding="ascii");p.replace(job/"stage.txt")
        print("STAGE",name,flush=True)
    stage("Prepare offline worker")
    check_weights(models,stamps)
    setup_env(job,args.gpu,core,models,native/"ComfyUI-Trellis2-GGUF")
    import comfy.options
    comfy.options.enable_args_parsing()
    import torch
    if not torch.cuda.is_available() or torch.cuda.device_count()!=1:raise RuntimeError("Exactly one compatible CUDA device is required.")
    torch.cuda.set_device(0);device=torch.device("cuda:0")
    if torch.__version__.split("+")[0]!="2.8.0" or torch.version.cuda!="12.8":raise RuntimeError("Installed torch/CUDA differs from pinned runtime.")
    cc=torch.cuda.get_device_capability(device)
    expected=float(report["runtime_cuda_selection"]["compute_capability"])
    if 10*cc[0]+cc[1]!=round(10*expected):raise RuntimeError("Selected GPU compute capability differs from verified runtime.")
    free,total=torch.cuda.mem_get_info(device)
    if free<12*2**30:raise RuntimeError("Need at least 12 GiB currently free on selected CUDA device.")
    torch.cuda.reset_peak_memory_stats(device)
    def no_hub(*_,**__):raise RuntimeError("Remote torch hub loader blocked.")
    torch.hub.load=no_hub
    torch.backends.cuda.matmul.allow_tf32=True;torch.backends.cudnn.allow_tf32=True
    torch.backends.cudnn.benchmark=False;torch.set_float32_matmul_precision("high")
    import folder_paths
    if Path(folder_paths.models_dir).resolve()!=models.resolve():raise RuntimeError("Unexpected model library.")
    from trellis2_gguf import models as tm
    from trellis2_gguf.pipelines import Trellis2ImageTo3DPipeline
    allowed=GEOMETRY_NAMES|(TEXTURE_NAMES if args.texture else set())
    manager=load_from_path("trellis2_model_manager",native/"ComfyUI-Trellis2-GGUF/model_manager.py")
    local_loader(manager,paths,allowed)
    # Reject any silently missing learned parameters in the reviewed upstream loader.
    original_load=torch.nn.Module.load_state_dict
    def checked_load(self,*a,**k):
        result=original_load(self,*a,**k)
        if type(self).__module__.startswith("trellis2_gguf.models"):
            learned=set(dict(self.named_parameters()))
            missing=set(result.missing_keys)&learned
            if missing:raise ValueError("Unrestored learned TRELLIS parameters: "+str(sorted(missing)[:8]))
        return result
    torch.nn.Module.load_state_dict=checked_load
    original_factory=tm.from_pretrained
    def checked_factory(path,*a,**kw):
        check_cancel(job)
        if Path(path).name not in allowed or kw.get("isPixal3D") or kw.get("enable_sdnq"):
            raise ValueError("Unexpected model or backend requested.")
        if Path(path).is_dir() or Path(str(path)+"_quantization_config.json").exists():
            raise ValueError("Unexpected alternate model directory/cache.")
        return original_factory(path,*a,**kw)
    tm.from_pretrained=checked_factory
    if args.texture:
        # Existing frozen application patch restores full native material weights strictly.
        compat=load_from_path("studio_trellis_native",material);compat.wrap_loader(tm)
        original_tex=Trellis2ImageTo3DPipeline.sample_tex_slat
        def sample_tex(pipe,cond,flow_model,shape_slat,*a,**kw):
            if getattr(flow_model,"_studio_native",False):
                shape_slat=type(shape_slat)(feats=shape_slat.feats.as_subclass(torch.Tensor),
                                            coords=shape_slat.coords.as_subclass(torch.Tensor))
            return original_tex(pipe,cond,flow_model,shape_slat,*a,**kw)
        Trellis2ImageTo3DPipeline.sample_tex_slat=sample_tex
    import numpy as np,trimesh
    image=prepare_reference(ref);image.save(job/"condition.png")
    stage("Load pinned TRELLIS.2 pipeline")
    pipe=Trellis2ImageTo3DPipeline.from_pretrained(str(models/"Trellis2"),
        keep_models_loaded=False,enable_gguf=True,gguf_quant="Q6_K",precision=None,
        enable_sdnq=False,sdnq_use_quantized_matmul=False,sdnq_torch_compile=False,isPixal3D=False)
    pipe.low_vram=True;pipe.to(device)
    check_weights(models,stamps)
    labels=["Image conditioning","Sparse shape","Structured shape"]+(["Material sampling"] if args.texture else [])+["Decode"]
    class Progress:
        i=0
        def update(self,n=1):
            self.i+=n
            stage(labels[min(max(self.i-1,0),len(labels)-1)])
    with torch.no_grad():
        mesh=pipe.run(image=image,seed=args.seed,pipeline_type="512",preprocess_image=False,
            sparse_structure_sampler_params={"steps":args.steps},shape_slat_sampler_params={"steps":args.steps},
            tex_slat_sampler_params={"steps":max(args.steps,12)},sparse_structure_resolution=32,
            max_num_tokens=49152,max_views=1,generate_texture_slat=args.texture,use_tiled=True,
            pbar=Progress(),sampler="euler")[0]
        stage("Validate decoded geometry")
        v,f=verify_geometry(mesh.vertices.detach().cpu().numpy(),mesh.faces.detach().cpu().numpy())
        if args.texture:
            import o_voxel
            if mesh.attrs is None or len(mesh.attrs)==0 or len(mesh.attrs)!=len(mesh.coords) or mesh.attrs.shape[-1]<6:
                raise ValueError("Missing material channels or mismatched voxel coordinates.")
            if not torch.isfinite(mesh.attrs).all().item():raise ValueError("Non-finite material channels.")
            grid=round(1/float(mesh.voxel_size))
            if grid<=0:raise ValueError("Invalid material grid.")
            stage("Bake native voxel material")
            result=o_voxel.postprocess.to_glb(vertices=mesh.vertices,faces=mesh.faces,attr_volume=mesh.attrs,
                coords=mesh.coords,attr_layout=mesh.layout,grid_size=grid,aabb=[[-.5,-.5,-.5],[.5,.5,.5]],
                decimation_target=2000000,texture_size=1024,remesh=True,remesh_band=1,remesh_project=0,use_tqdm=True)
        else:
            # Current reviewed mesh-only export rotates the mesh +90 degrees around X.
            v=v[:,[0,2,1]].copy();v[:,2]*=-1
            result=trimesh.Trimesh(vertices=v,faces=f,process=False)
        stage("Export GLB")
        data=result.export(file_type="glb")
        if not isinstance(data,bytes) or data[:4]!=b"glTF":raise ValueError("Invalid GLB output.")
        import io
        check=trimesh.load(io.BytesIO(data),file_type="glb",force="scene",process=False)
        geoms=list(check.geometry.values())
        if not geoms:raise ValueError("GLB contains no mesh.")
        total_faces=0
        for g in geoms:
            _v,_f=verify_geometry(g.vertices,g.faces);total_faces+=len(_f)
        if args.texture and not has_embedded_pbr(data):raise ValueError("Native export lacks both embedded PBR texture maps.")
        check_cancel(job)
        check_weights(models,stamps)
        temp=job/"result.tmp";temp.write_bytes(data);check_cancel(job);temp.replace(job/"result.glb")
        stage("Complete")
        report.update(gpu_tested=True,gpu=torch.cuda.get_device_name(device),resolution=512,steps=args.steps,seed=args.seed,
                      result_triangles=total_faces,output_bytes=len(data),output_sha256=hashlib.sha256(data).hexdigest(),
                      original_mesh_triangles=len(f),peak_reserved_gib=torch.cuda.max_memory_reserved(device)/2**30,
                      peak_allocated_gib=torch.cuda.max_memory_allocated(device)/2**30,seconds=time.monotonic()-t,stages=stages,
                      texture_verified=bool(args.texture and has_embedded_pbr(data)),output_has_pbr=has_embedded_pbr(data))
        p=job/"report.tmp";p.write_text(json.dumps(report,indent=2),encoding="utf8");p.replace(job/"report.json")
        print(json.dumps(report,indent=2),flush=True)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--home",type=Path,required=True);parser.add_argument("--studio",type=Path,required=True)
    parser.add_argument("--models",type=Path,help="Resolved approved local model folder from Creative Studio")
    parser.add_argument("--check",action="store_true",help="CPU-only pin/dependency checks; never imports torch")
    parser.add_argument("--job",type=Path);parser.add_argument("--gpu");parser.add_argument("--steps",type=int,default=12)
    parser.add_argument("--seed",type=int,default=0);parser.add_argument("--texture",action="store_true")
    args=parser.parse_args()
    if not args.check and (args.job is None or args.gpu is None or args.models is None):parser.error("Generation requires --job, --gpu and the approved --models folder.")
    verified=verify(args.home,args.studio,args.texture,lambda a,b:print(a,b,flush=True),models_root=args.models)
    if args.check:print(json.dumps(verified[-1],indent=2),flush=True)
    else:run(args,verified)

if __name__=="__main__":main()


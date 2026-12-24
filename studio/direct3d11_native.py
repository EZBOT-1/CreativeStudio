"""Preparation only: Direct3D-V3 1.1 native 512 INT8 geometry refinement.

No network, downloads, model loading, or execution occurs here. A trusted
existing local Comfy backend must supply live metadata. The caller owns the
app's job queue, licensed-install decision, and temporary file lifecycle.
"""
import copy
import json
import os
import re
import stat
import struct
from pathlib import Path

MIN_COMFY = (0, 49, 0)
MODEL = "direct3d_v3_1.1_512_int8_convrot.safetensors"
ENCODER = "dino_v3_vit_h_bf16.safetensors"
NODES = frozenset(("LoadImage", "Load3D", "Get3DComponents", "CLIPVisionLoader",
                   "Direct3DV3Conditioning", "UNETLoader", "KSampler",
                   "Direct3DV3Decode", "SaveGLB"))
GLB_MAX = 40_000_000
JSON_MAX = 2_000_000
_ALLOWED_EXTENSIONS = frozenset(("KHR_materials_unlit",))


def validate_proxy_glb(path, *, max_bytes=GLB_MAX, max_triangles=250_000):
    """Reject external resources, extension loaders, and oversized GLBs."""
    path = Path(path)
    info = path.lstat()
    if (path.suffix.lower() != ".glb" or not stat.S_ISREG(info.st_mode)
        or getattr(info, "st_file_attributes", 0) & 0x400 or not 36 <= info.st_size <= max_bytes):
        raise ValueError("Choose a regular standalone GLB no larger than 40 MB.")
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        if (opened.st_dev, opened.st_ino, opened.st_size) != (info.st_dev, info.st_ino, info.st_size):
            raise ValueError("The selected GLB changed during validation.")
        header = stream.read(20)
        magic, version, total, js_len, js_magic = struct.unpack("<4sIII4s", header)
        if (magic != b"glTF" or version != 2 or total != info.st_size or js_magic != b"JSON"
            or js_len % 4 or not 4 <= js_len <= JSON_MAX or 28 + js_len > total):
            raise ValueError("The selected GLB container is invalid.")
        try:
            doc = json.loads(stream.read(js_len))
        except (ValueError, RecursionError) as exc:
            raise ValueError("The selected GLB metadata is invalid.") from exc
        binary_size, binary_tag = struct.unpack("<I4s", stream.read(8))
    if binary_size % 4 or binary_tag != b"BIN\0" or 28 + js_len + binary_size != total:
        raise ValueError("Use a self-contained GLB with one internal BIN chunk.")
    if not isinstance(doc, dict) or not isinstance(doc.get("asset"), dict):
        raise ValueError("The selected GLB has no glTF asset declaration.")
    stack = [doc]
    while stack:
        item = stack.pop()
        if isinstance(item, dict):
            if "uri" in item or any(x in item for x in ("sparse", "skins", "animations")):
                raise ValueError("Use a static self-contained GLB without external resources, sparse data, skins or animations.")
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    for key in ("extensionsUsed", "extensionsRequired"):
        values = doc.get(key, [])
        if not isinstance(values, list) or any(not isinstance(v, str) or v not in _ALLOWED_EXTENSIONS for v in values):
            raise ValueError("Convert the mesh to an uncompressed standalone GLB first.")
    buffers = doc.get("buffers", [])
    meshes = doc.get("meshes", [])
    accessors = doc.get("accessors", [])
    if not (isinstance(buffers, list) and len(buffers) == 1 and isinstance(buffers[0], dict)
            and type(buffers[0].get("byteLength")) is int and 0 < buffers[0]["byteLength"] <= binary_size
            and isinstance(meshes, list) and 0 < len(meshes) <= 48 and isinstance(accessors, list)):
        raise ValueError("The selected GLB has no supported mesh buffers.")
    count = 0
    for mesh in meshes:
        if not isinstance(mesh, dict) or not isinstance(mesh.get("primitives"), list):
            raise ValueError("Invalid GLB mesh primitives.")
        for prim in mesh["primitives"]:
            if not isinstance(prim, dict) or prim.get("mode", 4) != 4 or not isinstance(prim.get("attributes"), dict):
                raise ValueError("Convert non-triangle primitives to triangles first.")
            accessor = prim.get("indices", prim["attributes"].get("POSITION"))
            if type(accessor) is not int or not 0 <= accessor < len(accessors) or not isinstance(accessors[accessor], dict):
                raise ValueError("Invalid GLB geometry accessor.")
            length = accessors[accessor].get("count")
            if type(length) is not int or length <= 0 or length % 3:
                raise ValueError("Invalid GLB triangle count.")
            count += length // 3
            if count > max_triangles:
                raise ValueError("The GLB exceeds this profile's triangle limit.")
    if not count:
        raise ValueError("The selected GLB has no triangles.")
    return {"triangles": count, "bytes": info.st_size}


def check_runtime(system_stats, schema, *, encoder_reviewed=False):
    system = system_stats.get("system", {})
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", str(system.get("comfyui_version", "")))
    if not match or tuple(map(int, match.groups())) < MIN_COMFY:
        raise ValueError("Direct3D-V3 1.1 native needs ComfyUI 0.49.0 or newer. Your legacy Direct3D workflow is unchanged.")
    if not NODES.issubset(schema):
        raise ValueError("This Comfy backend does not expose the built-in Direct3D 1.1 mesh nodes.")
    if not encoder_reviewed:
        raise ValueError("Review the separate DINOv3 license and install the verified encoder first.")
    for kind, field, name in (("UNETLoader", "unet_name", MODEL), ("CLIPVisionLoader", "clip_name", ENCODER)):
        entry = schema[kind].get("input", {}).get("required", {}).get(field, [])
        if not entry or not isinstance(entry[0], list) or name not in entry[0]:
            raise ValueError("The compatible backend does not see " + name)
    return True


def build_graph(template, system_stats, schema, *, proxy_name, image_name, encoder_reviewed=False):
    """Bind only caller-generated basenames inside private Comfy input slots."""
    check_runtime(system_stats, schema, encoder_reviewed=encoder_reviewed)
    if not re.fullmatch(r"3d/qa-[0-9a-f]{32}\.glb", proxy_name):
        raise ValueError("Expected a staged GLB name, not a source path.")
    if not re.fullmatch(r"qa-[0-9a-f]{32}\.png", image_name):
        raise ValueError("Expected a staged PNG name, not a source path.")
    graph=copy.deepcopy(template)
    if set(graph) != set(map(str,range(1,10))) or {n["class_type"] for n in graph.values()} != NODES:
        raise ValueError("Unexpected refinement template.")
    if (graph["6"]["inputs"].get("unet_name") != MODEL or graph["4"]["inputs"].get("clip_name") != ENCODER or graph["5"]["inputs"].get("resolution") != "512"):
        raise ValueError("Unexpected checkpoint or resolution in refinement template.")
    graph["1"]["inputs"]["image"]=image_name
    graph["2"]["inputs"]["model_file"]=proxy_name
    for k in ("image","mask","normal"):
        graph["2"]["inputs"]["image"][k]=image_name
    for node in graph.values():
        kind=node["class_type"]
        inputs=node["inputs"]
        req=schema[kind].get("input",{}).get("required",{})
        opt=schema[kind].get("input",{}).get("optional",{})
        if not set(req).issubset(inputs) or not set(inputs).issubset(req|opt):
            raise ValueError("Incompatible live node inputs: "+kind)
    return graph



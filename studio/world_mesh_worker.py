"""Executed by a trusted local Blender process, never by the application renderer."""
import json
import math
from pathlib import Path
import struct
import sys

import bpy
import bmesh

req = json.loads(Path(sys.argv[sys.argv.index("--") + 1]).read_text(encoding="utf8"))
source = req["source"]
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)
ext = Path(source).suffix.lower()
if ext in (".gltf", ".glb"):
    bpy.ops.import_scene.gltf(filepath=source)
elif ext == ".obj":
    bpy.ops.wm.obj_import(filepath=source)
elif ext == ".stl":
    bpy.ops.wm.stl_import(filepath=source)
elif ext == ".ply":
    bpy.ops.wm.ply_import(filepath=source)
else:
    raise ValueError("Unsupported mesh format")

meshes = [o for o in bpy.context.scene.objects if o.type == "MESH" and len(o.data.polygons)]
if not meshes:
    raise ValueError("Input contains no mesh faces. Point clouds and Gaussian splats are not editable mesh input.")
for obj in list(bpy.context.scene.objects):
    if obj.type == "MESH" and obj not in meshes:
        bpy.data.objects.remove(obj, do_unlink=True)


def stats():
    deps = bpy.context.evaluated_depsgraph_get()
    totals = {"objects": len(meshes), "vertices": 0, "triangles": 0}
    for obj in meshes:
        evaluated = obj.evaluated_get(deps)
        mesh = evaluated.to_mesh()
        try:
            mesh.calc_loop_triangles()
            if any(not math.isfinite(value) for v in mesh.vertices for value in (evaluated.matrix_world @ v.co)):
                raise ValueError("Non-finite mesh coordinates")
            totals["vertices"] += len(mesh.vertices)
            totals["triangles"] += len(mesh.loop_triangles)
        finally:
            evaluated.to_mesh_clear()
    return totals


before = stats()
for obj in meshes:
    if req["cleanup"]:
        obj.data = obj.data.copy()
        bm = bmesh.new()
        try:
            bm.from_mesh(obj.data)
            bmesh.ops.dissolve_degenerate(bm, dist=1e-7, edges=list(bm.edges))
            bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
            bm.to_mesh(obj.data)
            obj.data.update()
        finally:
            bm.free()
    if req["ratio"] < 1:
        modifier = obj.modifiers.new("Creative Studio optimization", "DECIMATE")
        modifier.ratio = req["ratio"]

bpy.context.view_layer.update()
after = stats()
if not after["triangles"]:
    raise ValueError("The result has no faces.")
bpy.ops.export_scene.gltf(filepath=req["output"], export_format="GLB", export_apply=True)
out = Path(req["output"])
with out.open("rb") as f:
    signature, version, length = struct.unpack("<4sII", f.read(12))
if signature != b"glTF" or version != 2 or length != out.stat().st_size:
    raise ValueError("Invalid GLB export.")
Path(req["report"]).write_text(json.dumps({"before": before, "after": after,
    "format": "glb", "cleaned": req["cleanup"], "decimate_ratio": req["ratio"]}), encoding="utf8")


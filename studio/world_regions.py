"""Deterministic adjacent terrain for CreativeStudio's saved procedural landscapes."""
import json
import math
import os
from pathlib import Path
import random
import stat
import struct
import subprocess
import sys

DIRECTIONS={"east":(1,0),"west":(-1,0),"north":(0,1),"south":(0,-1)}
LIMIT=8
_REPARSE=getattr(stat,"FILE_ATTRIBUTE_REPARSE_POINT",0x400)


def _plain(path,folder=False):
    props=path.lstat()
    if stat.S_ISLNK(props.st_mode) or getattr(props,"st_file_attributes",0)&_REPARSE:
        raise ValueError("Linked world files cannot be extended.")
    if not (stat.S_ISDIR if folder else stat.S_ISREG)(props.st_mode):
        raise ValueError("Choose a saved procedural landscape.")
    return props


def configuration(source):
    from world_procedural import settings,QUALITY
    _plain(source,True)
    if _plain(source/"world.json").st_size>64_000:
        raise ValueError("Invalid procedural world metadata.")
    original=json.loads((source/"world.json").read_text(encoding="utf-8"))
    if not isinstance(original,dict) or original.get("theme")!="landscape":
        raise ValueError("Only the procedural Landscape preset supports adjacent expansion.")
    _plain(source/"world.blend")
    cfg=settings(original["theme"],original["size"],original["seed"],original["quality"])
    regions=original.get("regions",[[0,0]])
    if not isinstance(regions,list) or not 1<=len(regions)<=LIMIT:
        raise ValueError("Invalid landscape region registry.")
    cells=set()
    for cell in regions:
        if not isinstance(cell,list) or len(cell)!=2 or not all(type(x) is int and -LIMIT<x<LIMIT for x in cell):
            raise ValueError("Invalid landscape region coordinates.")
        cells.add(tuple(cell))
    if len(regions)!=len(cells) or (0,0) not in cells:
        raise ValueError("Invalid landscape origin or duplicate regions.")
    cfg["samples"]=24+QUALITY[cfg["quality"]]*8
    cfg["regions"]=[list(c) for c in sorted(cells)]
    return cfg


def _target(cells,direction):
    if not isinstance(direction,str) or direction not in DIRECTIONS:
        raise ValueError("Choose north, south, east or west.")
    if len(cells)>=LIMIT:
        raise ValueError(f"This workflow supports at most {LIMIT} terrain regions.")
    dx,dy=DIRECTIONS[direction]
    x,y=sorted(cells,key=lambda cell:(-(cell[0]*dx+cell[1]*dy),abs(cell[1] if dx else cell[0]),cell))[0]
    return [x+dx,y+dy]


def extend(blender,source,destination,direction):
    source=Path(source).absolute()
    cfg=configuration(source)
    target=_target(cfg["regions"],direction)
    out=Path(destination).absolute()
    out.mkdir(parents=True,exist_ok=True)
    _plain(out,True)
    if any((out/name).exists() or (out/name).is_symlink() for name in ("world.blend","world.glb","world.json","generation.log")):
        raise FileExistsError("An expansion never overwrites a world.")
    src=(Path(sys.executable).resolve().parent/"world_regions.py"
         if getattr(sys,"frozen",False) else Path(__file__).resolve())
    with (out/"generation.log").open("xb") as log:
        args=[str(blender),"-b","--factory-startup","--disable-autoexec",str(source/"world.blend"),
              "--python-exit-code","1","--python",str(src),"--",str(out),
              json.dumps({**cfg,"target":target,"direction":direction})]
        proc=subprocess.run(args,stdout=log,stderr=subprocess.STDOUT,timeout=300,
                            creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    meta=out/"world.json"
    if proc.returncode or not meta.is_file():
        tail=(out/"generation.log").read_bytes()[-4000:].decode(errors="replace")
        # Only our seam-specific diagnostic is promoted; Blender details stay in the log.
        reject=next((txt.split("REGION: ",1)[1] for txt in reversed(tail.splitlines()) if "REGION: " in txt),None)
        raise RuntimeError(reject or "Landscape expansion failed; see generation.log.")
    data=json.loads(meta.read_text(encoding="utf-8"))
    glb=out/"world.glb"
    with glb.open("rb") as reader:
        magic,version,length=struct.unpack("<4sII",reader.read(12))
    if (magic,version,length)!=(b"glTF",2,glb.stat().st_size) or not (out/"world.blend").is_file():
        raise RuntimeError("The expanded editable landscape output is invalid.")
    return data


def _elevation(x,y,span):
    return span*.05*(math.sin(x/span*11)*math.cos(y/span*8)+math.sin((x+y)/span*19)*.33)+span*.025


def _pos(cell,i,j,n,span):
    x=(cell[0]-.5+i/n)*span
    y=(cell[1]-.5+j/n)*span
    return x,y,_elevation(x,y,span)


def _blender_scene(out,cfg):
    import bpy
    from mathutils import Vector
    scene=bpy.context.scene
    span=cfg["size"];n=cfg["samples"];target=tuple(cfg["target"])
    reference={(0,0):bpy.data.objects.get("Editable terrain mesh")}
    if reference[(0,0)] is None:
        raise ValueError("REGION: The original editable landscape mesh is missing.")
    for ob in scene.objects:
        cell=(ob.get("cs_landscape_region_x"),ob.get("cs_landscape_region_y"))
        if all(type(value) is int for value in cell) and cell!=(0,0):
            if cell in reference:
                raise ValueError("REGION: Duplicate saved landscape terrain regions.")
            reference[cell]=ob
    if set(reference)!={tuple(c) for c in cfg["regions"]}:
        raise ValueError("REGION: Saved landscape region geometry does not match its registry.")
    collection=bpy.data.collections.new("Landscape Region %d, %d"%target)
    scene.collection.children.link(collection)
    parent=bpy.data.objects.new("Landscape Region %d, %d"%target,None);collection.objects.link(parent)
    parent.empty_display_size=.35
    mesh=bpy.data.meshes.new("Seam-matched terrain grid")
    coords=[_pos(target,i,j,n,span) for j in range(n+1) for i in range(n+1)]

    def index(i,j):
        return j*(n+1)+i

    connections=[]
    tolerance=max(.00004,span*1e-6)
    for side,(dx,dy) in DIRECTIONS.items():
        adjacent=(target[0]+dx,target[1]+dy)
        if adjacent not in reference:
            continue
        ob=reference[adjacent]
        if ob.type!="MESH" or len(ob.data.vertices)!=(n+1)**2 or len(ob.data.polygons)!=n*n:
            raise ValueError("REGION: A neighboring terrain grid has been changed; expansion requires its original grid.")
        bpy.context.view_layer.update()
        pairs=[]
        for k in range(n+1):
            if dx:
                a=index(n if dx>0 else 0,k);b=index(0 if dx>0 else n,k)
            else:
                a=index(k,n if dy>0 else 0);b=index(k,0 if dy>0 else n)
            # Verify real source geometry in world coordinates, not just formula assumptions.
            existing=ob.matrix_world@ob.data.vertices[b].co
            expected=Vector(coords[a])
            diff=(existing-expected).length
            if diff>tolerance:
                raise ValueError("REGION: A neighboring terrain edge has moved; expand its original procedural version.")
            coords[a]=tuple(existing)
            pairs.append(diff)
        connections.append({"neighbor":list(adjacent),"side":side,"vertices":n+1,
                            "max_input_deviation_metres":max(pairs)})
    if not connections:
        raise ValueError("REGION: Expansion terrain must touch at least one saved edge.")
    faces=[(index(i,j),index(i+1,j),index(i+1,j+1),index(i,j+1)) for j in range(n) for i in range(n)]
    mesh.from_pydata(coords,[],faces);mesh.update()
    material=bpy.data.materials.get("Meadow")
    if material:
        mesh.materials.append(material)
    terrain=bpy.data.objects.new("Editable extension terrain",mesh);collection.objects.link(terrain)
    terrain.parent=parent
    terrain["cs_landscape_region_x"]=target[0]
    terrain["cs_landscape_region_y"]=target[1]

    rng=random.Random(f"{cfg['seed']}:{target[0]}:{target[1]}")
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    surface=BVHTree.FromPolygons([Vector(v) for v in coords],faces)
    presets=[]
    for label,shape,material in [("Region pine trunk","trunk","Timber"),("Region pine crown","pine","Foliage"),
                                 ("Region granite","stone","Stone")]:
        # One prototype mesh per category, shared by editable instances.
        if shape=="trunk":
            bpy.ops.mesh.primitive_cylinder_add(vertices=7,radius=1,depth=2)
        elif shape=="pine":
            bpy.ops.mesh.primitive_cone_add(vertices=7,radius1=1,radius2=0,depth=2)
        else:
            bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1,radius=1)
        ob=bpy.context.object
        data=ob.data
        data.name=label+" prototype"
        mat=bpy.data.materials.get(material)
        if mat:
            data.materials.append(mat)
        bpy.data.objects.remove(ob,do_unlink=True)
        presets.append((label,data))

    def add(prototype,loc,scale):
        name,data=presets[prototype]
        obj=bpy.data.objects.new(name,data);collection.objects.link(obj)
        obj.parent=parent;obj.location=loc;obj.scale=scale
        obj.rotation_euler.z=rng.uniform(0,math.tau)

    radius=span/2-2.4
    for i in range(18+(n-32)):
        x=target[0]*span+rng.uniform(-radius,radius)
        y=target[1]*span+rng.uniform(-radius,radius)
        hit,*_=surface.ray_cast(Vector((x,y,span)),Vector((0,0,-1)))
        if hit is None:
            continue
        z=hit.z
        if i%4==0 or z<.05:
            add(2,(x,y,z+.09),(.48,.34,.26))
        else:
            scale=rng.uniform(.65,1.05)
            add(0,(x,y,z+.65*scale),(.10,.10,.65*scale))
            add(1,(x,y,z+1.8*scale),(.72*scale,.72*scale,1.02*scale))

    bpy.context.view_layer.update()
    bounds={}
    for ob in collection.objects:
        if ob.type=="MESH":
            coords_world=[ob.matrix_world@Vector(part) for part in ob.bound_box]
            for i,axis in enumerate("xyz"):
                lo=min(v[i] for v in coords_world);hi=max(v[i] for v in coords_world)
                previous=bounds.get(axis,(lo,hi))
                bounds[axis]=[min(previous[0],lo),max(previous[1],hi)]
    for i,axis in enumerate("xy"):
        if bounds[axis][0]<(target[i]-.5)*span-tolerance or bounds[axis][1]>(target[i]+.5)*span+tolerance:
            raise RuntimeError("REGION: Generated region geometry crosses its tile boundary.")
    # Reposition the copy's overview camera to show the full enlarged region set.
    cells=[*cfg["regions"],list(target)]
    cam=scene.camera
    if cam:
        center=Vector((sum(c[0] for c in cells)*span/len(cells),sum(c[1] for c in cells)*span/len(cells),0))
        coverage=span*(1+max(max(c[i] for c in cells)-min(c[i] for c in cells) for i in range(2)))
        cam.location=center+Vector((.85*coverage,-.9*coverage,.75*coverage))
        cam.rotation_euler=(center-cam.location).to_track_quat("-Z","Y").to_euler()
    bpy.ops.wm.save_as_mainfile(filepath=str(out/"world.blend"),compress=True)
    bpy.ops.export_scene.gltf(filepath=str(out/"world.glb"),export_format="GLB",export_cameras=False,export_lights=False)
    objects=[o for o in scene.objects if o.type=="MESH"]
    data={**cfg,"workflow":"Deterministic terrain expansion - not AI inference",
          "regions":sorted(cells),"new_region":list(target),"seams":connections,"new_region_bounds":bounds,
          "mesh_objects":len(objects),"triangles_estimate":sum(sum(max(0,len(f.vertices)-2) for f in o.data.polygons) for o in objects),
          "outputs":["world.glb","world.blend"],"unit":"metres",
          "limitations":["Only the saved procedural Landscape preset",
                         "No road, city, arbitrary mesh or reconstruction stitching",
                         "Terrain edges share positions; normals may expose a lighting seam",
                         "No streaming, collision or game-engine optimization"]}
    (out/"world.json").write_text(json.dumps(data,indent=2),encoding="utf-8")


if __name__=="__main__" and "--" in sys.argv:
    at=sys.argv.index("--")
    _blender_scene(Path(sys.argv[at+1]),json.loads(sys.argv[at+2]))

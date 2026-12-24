"""Editable deterministic procedural environment workflow (not an AI model)."""
import json
import math
import os
from pathlib import Path
import random
import subprocess
import sys

THEMES = ('city','dystopian','fantasy','industrial','landscape','interior')
QUALITY = {'speed':1,'balanced':2,'quality':3,'maximum':4}


def settings(theme='city', size=64, seed=42, quality='balanced'):
    if theme not in THEMES:
        raise ValueError('Choose a supported procedural environment theme.')
    size = float(size)
    if not math.isfinite(size) or not 16 <= size <= 160:
        raise ValueError('World size must be 16-160 metres.')
    if quality not in QUALITY:
        raise ValueError('Unknown procedural quality preset.')
    seed = int(seed)
    if not 0 <= seed <= 2147483647:
        raise ValueError('Seed must be between 0 and 2147483647.')
    return dict(theme=theme, size=size, seed=seed, quality=quality)


def generate(blender, destination, *, cancel=None, theme='city', size=64, seed=42, quality='balanced'):
    """Generate real .blend plus GLB from an installed Blender runtime."""
    if not blender or not Path(blender).is_file():
        raise ValueError('Install the Blender runtime from Install / Repair before generating.')
    cfg=settings(theme,size,seed,quality)
    destination=Path(destination).resolve()
    destination.mkdir(parents=True,exist_ok=True)
    if any((destination/n).exists() for n in ('world.blend','world.glb','world.json')):
        raise ValueError('Choose an empty output folder; existing projects are not overwritten.')
    src=(Path(sys.executable).resolve().parent / "world_procedural.py") if getattr(sys,"frozen",False) else Path(__file__).resolve()
    log=destination/'generation.log'
    with log.open('wb') as f:
        argv=[str(blender),'-b','--factory-startup','--disable-autoexec','--python',str(src),'--',
              str(destination),json.dumps(cfg)]
        if cancel is None:
            returncode=subprocess.run(argv,stdout=f,stderr=subprocess.STDOUT,
                        creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),timeout=300).returncode
        else:
            import time
            from job_control import Cancelled, managed_process
            argv[2:2]=['-t','2']
            deadline=time.monotonic()+300
            with managed_process(argv,cancel,stdout=f,stdin=subprocess.DEVNULL) as proc:
                while proc.poll() is None:
                    if cancel.wait(.10):
                        raise Cancelled('Procedural world canceled.')
                    if time.monotonic() >= deadline:
                        raise TimeoutError('Procedural world timed out.')
                if cancel.is_set():
                    raise Cancelled('Procedural world canceled.')
                returncode=proc.returncode
    result=destination/'world.json'
    if returncode or not result.is_file():
        raise RuntimeError('Procedural environment failed; see generation.log.')
    metadata=json.loads(result.read_text(encoding='utf8'))
    if metadata.get('mesh_objects',0)<1 or not (destination/'world.glb').is_file() or not (destination/'world.blend').is_file():
        raise RuntimeError('No valid editable world was exported.')
    return metadata


def scene(destination,cfg):
    import bpy
    from mathutils import Vector
    rng=random.Random(cfg['seed']);theme=cfg['theme'];span=cfg['size'];detail=QUALITY[cfg['quality']]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc=bpy.context.scene
    sc.unit_settings.system='METRIC';sc.unit_settings.scale_length=1
    def group(n):
        c=bpy.data.collections.new(n);sc.collection.children.link(c);return c
    cols={n:group(n) for n in ('Terrain & streets','Architecture','Interiors','Vegetation','Props','Lighting & camera')}
    def mat(n,color,rough=.76,metal=0):
        m=bpy.data.materials.new(n);m.diffuse_color=(*color,1);m.use_nodes=True
        p=m.node_tree.nodes.get('Principled BSDF');p.inputs['Base Color'].default_value=(*color,1)
        p.inputs['Roughness'].default_value=rough;p.inputs['Metallic'].default_value=metal
        return m
    materials={
        'asphalt':mat('Asphalt',(.075,.085,.09)), 'paving':mat('Concrete',(.44,.41,.36)),
        'grass':mat('Meadow',(.16,.29,.095)), 'wood':mat('Timber',(.29,.16,.075)),
        'leaf':mat('Foliage',(.11,.28,.085)), 'leaf2':mat('Young leaves',(.19,.36,.10)),
        'dark':mat('Steel',(.115,.13,.14),.45,.65), 'roof':mat('Roof tile',(.32,.115,.075)),
        'glass':mat('Reflective blue window',(.12,.28,.39),.16,.5),
        'wall':mat('Plaster',(.61,.55,.45)), 'stone':mat('Stone',(.28,.30,.28)),
        'yellow':mat('Road markings',(.75,.54,.10)), 'white':mat('White enamel',(.82,.79,.74)),
        'red':mat('Clay red',(.37,.12,.09)), 'water':mat('Water proxy',(.07,.25,.34),.17,.25),
        'fabric':mat('Upholstery',(.16,.28,.31)), 'earth':mat('Earth',(.21,.17,.12)),
    }
    palette=[mat('Facade %d'%i,col,.69) for i,col in enumerate(((.58,.50,.39),(.42,.46,.47),(.52,.32,.25),(.36,.42,.34),(.70,.66,.56)))]
    # Reuse one mesh for repeated boxes of each material; nonuniform transforms remain editable.
    meshes={}
    def box(n,loc,dims,m,collection='Architecture',angle=0):
        material=materials[m] if isinstance(m,str) else m
        k=material.name
        if k not in meshes:
            me=bpy.data.meshes.new('Cube / '+k)
            v=[(a*.5,b*.5,c*.5) for a,b,c in ((-1,-1,-1),(1,-1,-1),(1,1,-1),(-1,1,-1),(-1,-1,1),(1,-1,1),(1,1,1),(-1,1,1))]
            me.from_pydata(v,[],[(0,3,2,1),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)])
            me.materials.append(material);me.update();meshes[k]=me
        o=bpy.data.objects.new(n,meshes[k]);cols[collection].objects.link(o)
        o.location=loc;o.scale=dims;o.rotation_euler.z=angle;return o
    def link_primitive(n,loc,scale,m,col,shape='cone'):
        if shape=='cone':bpy.ops.mesh.primitive_cone_add(vertices=7,radius1=1,radius2=0,depth=2,location=loc)
        else:bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1,radius=1,location=loc)
        o=bpy.context.object;o.name=n;o.scale=scale;o.data.materials.append(materials[m])
        for old in list(o.users_collection):old.objects.unlink(o)
        cols[col].objects.link(o);return o
    def tree(x,y,z=0,scale=1):
        box('Tree trunk',(x,y,z+.8*scale),(.24*scale,.24*scale,1.6*scale),'wood','Vegetation')
        for k in range(2):
            link_primitive('Pine canopy',(x,y,z+(2.3+k*.9)*scale),(1.1*scale*(1-.26*k),1.1*scale*(1-.26*k),1.1*scale),'leaf' if k==0 else 'leaf2','Vegetation')
    def facade(x,y,w,d,h,m,style):
        # Individual floors, doors and windows remain editable elements.
        z=h/2
        box('Structure',(x,y,z),(w,d,h),m)
        box('Foundation',(x,y,.18),(w+.32,d+.28,.35),'paving')
        box('Roof cap',(x,y,h+.12),(w+.4,d+.4,.25),'roof' if style=='fantasy' else 'dark')
        rows=max(1,int(h/3.1))
        columns=max(1,int(w/1.9))
        for side in (-1,1):
            yy=y+side*(d/2+.08)
            for floor in range(rows):
                zz=1.82+floor*3.1
                if zz>h-.6:continue
                for j in range(columns):
                    xx=x+(j-(columns-1)/2)*(w/columns)
                    if floor==0 and j==columns//2 and side==-1:continue
                    box('Window frame',(xx,yy,zz),(1.18,.15,1.28),'dark')
                    box('Window pane',(xx,yy+side*.10,zz),(.98,.06,1.08),'glass')
                    box('Window mullion',(xx,yy+side*.15,zz),(.045,.04,1.12),'dark')
                    box('Sill',(xx,yy+side*.16,zz-.68),(1.3,.32,.13),'paving')
            box('Door',(x,yy,1.0),(1.2,.18,2.0),'wood')
            box('Entrance step',(x,yy+side*.23,.10),(1.8,.8,.2),'paving')
            box('Horizontal cornice',(x,yy,h-.26),(w+.08,.24,.19),'stone')
        if style=='industrial' or theme=='dystopian':
            for k in range(2):
                box('Roof ventilation',(x+(k-.5)*w*.28,y,h+.48),(1.3,1.1,.7),'dark','Props')
        if theme=='dystopian':
            for k in range(3):
                xx=x+rng.uniform(-w*.35,w*.35);yy=y-d/2-.22
                for j in range(3):
                    box('Vine patch',(xx+j*.08,yy, h*(.65-.13*j)),(.21,.18,h*.13),'leaf','Vegetation',rng.uniform(-.22,.22))
    def furnished_room(x,y,w,d):
        z=0
        box('Room floor',(x,y,.08),(w,d,.16),'wood','Interiors')
        box('Back wall',(x,y+d/2,1.5),(w,.22,3),'wall','Interiors')
        box('Left wall',(x-w/2,y,1.5),(.22,d,3),'wall','Interiors')
        box('Right wall',(x+w/2,y,1.5),(.22,d,3),'wall','Interiors')
        # open front is an intentional cutaway, not an enclosed room
        box('Sofa seat',(x-w*.22,y+d*.29,.55),(w*.34,.95,.36),'fabric','Interiors')
        box('Sofa back',(x-w*.22,y+d*.35,.95),(w*.34,.21,.75),'fabric','Interiors')
        for side in (-1,1):box('Sofa arm',(x-w*.22+side*w*.16,y+d*.29,.83),(.19,.95,.43),'fabric','Interiors')
        box('Table',(x-w*.14,y+.15,.66),(1.6,.85,.12),'wood','Interiors')
        for dx in (-.61,.61):
            for dy in (-.29,.29):box('Table leg',(x-w*.14+dx,y+.15+dy,.34),(.11,.11,.62),'wood','Interiors')
        for k in range(3):box('Kitchen cabinet',(x+w*.27,y-d*.24+k*.62,.47),(.60,.56,.92),'white','Interiors')
        box('Counter',(x+w*.27,y-d*.24+.62,.99),(.7,1.75,.12),'stone','Interiors')
        box('Shelf',(x+w*.32,y+d*.33,1.1),(1.0,.36,.12),'wood','Interiors')
        for k in range(4):box('Book',(x+w*.32+(k-1.5)*.20,y+d*.33,1.3),(.14,.24,.32),'red' if k%2 else 'fabric','Interiors')
    if theme=='interior':
        box('Ground slab',(0,0,-.25),(span,span,.5),'paving','Terrain & streets')
        rooms=min(4,max(1,int(span/18)))
        for j in range(rooms):
            furnished_room((j-(rooms-1)/2)*13,0,10,10)
        for j in range(rooms-1):
            box('Connecting walkway',((j-(rooms-2)/2)*13, -5.8,.08),(13,2,.16),'paving','Terrain & streets')
    elif theme=='landscape':
        n=24+detail*8
        def elevation(x,y):
            return span*.05*(math.sin(x/span*11)*math.cos(y/span*8)+math.sin((x+y)/span*19)*.33)+span*.025
        vertices=[]
        for j in range(n+1):
            yy=(j/n-.5)*span
            for i in range(n+1):
                xx=(i/n-.5)*span;vertices.append((xx,yy,elevation(xx,yy)))
        faces=[(j*(n+1)+i,j*(n+1)+i+1,(j+1)*(n+1)+i+1,(j+1)*(n+1)+i) for j in range(n) for i in range(n)]
        me=bpy.data.meshes.new('Seeded terrain surface');me.from_pydata(vertices,[],faces);me.materials.append(materials['grass']);me.update()
        ob=bpy.data.objects.new('Editable terrain mesh',me);cols['Terrain & streets'].objects.link(ob)
        box('Lake surface',(0,0,-span*.015),(span*.42,span*.28,.08),'water','Terrain & streets')
        for _ in range(20+detail*20):
            x,y=[rng.uniform(-span*.46,span*.46) for _ in range(2)];z=elevation(x,y)
            if z>.1 and (abs(x)>span*.20 or abs(y)>span*.14):tree(x,y,z,rng.uniform(.7,1.5))
        for _ in range(15+detail*5):
            x,y=[rng.uniform(-span*.46,span*.46) for _ in range(2)];z=elevation(x,y)
            link_primitive('Granite rock',(x,y,z+.3),(.75,.52,.4),'stone','Props','rock')
    else:
        box('Terrain slab',(0,0,-.20),(span,span,.4),'grass','Terrain & streets')
        grid=max(2,min(5,round(span/19)))
        pitch=span/grid;road=max(4,min(7,pitch*.27)); block=pitch-road
        for i in range(grid+1):
            point= -span/2+i*pitch
            box('North-south road',(point,0,.035),(road,span,.07),'asphalt','Terrain & streets')
            box('East-west road',(0,point,.04),(span,road,.08),'asphalt','Terrain & streets')
            for sign in (-1,1):
                box('Pavement',(point+sign*(road/2+.50),0,.12),(1,span,.24),'paving','Terrain & streets')
                box('Pavement',(0,point+sign*(road/2+.50),.12),(span,1,.24),'paving','Terrain & streets')
            for j in range(grid*3):
                pos=-span/2+(j+.5)*pitch/3
                box('Centre lane marking',(point,pos,.09),(.12,pitch*.13,.018),'yellow','Terrain & streets')
        for i in range(grid):
            for j in range(grid):
                x=-span/2+(i+.5)*pitch;y=-span/2+(j+.5)*pitch
                if (i+j)%7==0:
                    box('Pocket park',(x,y,.1),(block-.6,block-.6,.2),'grass','Terrain & streets')
                    for t in range(3):
                        tree(x+(t-1)*block*.24,y+block*.18,.12,.85)
                    box('Park bench',(x,y-block*.23,.65),(2.5,.6,.18),'wood','Props')
                    continue
                h=rng.uniform(4.8,10.0 if theme=='fantasy' else 18.0)
                if theme=='industrial':h=rng.uniform(4.5,7.5)
                w,d=(block*.72,block*.72)
                facade(x,y,w,d,h,rng.choice(palette),theme)
                if theme=='fantasy':
                    # Watertight triangular roof prism, overhanging each side.
                    a=w/2+.2;b=d/2+.18;ridge=h+w*.23
                    verts=[(x-a,y-b,h),(x+a,y-b,h),(x,y-b,ridge),
                           (x-a,y+b,h),(x+a,y+b,h),(x,y+b,ridge)]
                    mesh=bpy.data.meshes.new('Closed pitched roof')
                    mesh.from_pydata(verts,[],[(0,2,1),(3,4,5),(0,3,5,2),(1,2,5,4),(0,1,4,3)])
                    mesh.materials.append(materials['roof']);mesh.update()
                    roof=bpy.data.objects.new('Pitched tile roof',mesh);cols['Architecture'].objects.link(roof)
                if detail>1:
                    tree(x-block*.42,y-block*.40,.1,.75)
                if detail>2 and i%2==0:
                    box('Lamp post',(x+block*.40,y+block*.40,1.8),(.12,.12,3.6),'dark','Props')
                    box('Lantern',(x+block*.40,y+block*.40,3.65),(.35,.35,.35),'white','Props')
    # Preserve a meaningful parent-child scene hierarchy in the GLB.
    # Parents stay at the scene origin, so existing world transforms do not change.
    for category,col in cols.items():
        if category=='Lighting & camera':continue
        objects=list(col.objects)
        if not objects:continue
        category_root=bpy.data.objects.new(category,None);col.objects.link(category_root)
        category_root.empty_display_size=.25
        groups={}
        for obj in objects:
            group_key=None
            if theme not in ('interior','landscape') and category in ('Architecture','Vegetation','Props','Interiors'):
                ix=max(0,min(grid-1,int((obj.location.x+span/2)/pitch)))
                iy=max(0,min(grid-1,int((obj.location.y+span/2)/pitch)))
                group_key=(ix,iy)
            elif theme=='interior' and category=='Interiors':
                group_key=(round(obj.location.x/13),0)
            if group_key is not None:
                if group_key not in groups:
                    empty=bpy.data.objects.new('Region %d / %d'%(group_key[0]+1,group_key[1]+1),None);col.objects.link(empty)
                    empty.parent=category_root;empty.empty_display_size=.25;groups[group_key]=empty
                obj.parent=groups[group_key]
            else:obj.parent=category_root
    # Render/edit friendly camera and lighting, no heavy animation or render requirement.
    light=bpy.data.lights.new('Sun','SUN');light.energy=2.6;lamp=bpy.data.objects.new('Sun',light)
    cols['Lighting & camera'].objects.link(lamp);lamp.rotation_euler=(.48,-.32,-.6)
    world=bpy.data.worlds.new('World');world.use_nodes=True;world.node_tree.nodes['Background'].inputs[0].default_value=(.25,.34,.49,1);world.node_tree.nodes['Background'].inputs[1].default_value=.45;sc.world=world
    cam=bpy.data.objects.new('Overview camera',bpy.data.cameras.new('Overview camera'))
    cols['Lighting & camera'].objects.link(cam);cam.location=(span*.9,-span*.95,span*.7);cam.rotation_euler=(-cam.location).to_track_quat('-Z','Y').to_euler();sc.camera=cam
    sc.render.resolution_x=1600;sc.render.resolution_y=900
    meshes_in_scene=[o for o in sc.objects if o.type=='MESH']
    metadata={**cfg,'workflow':'Deterministic procedural environment - not an AI inference model',
              'mesh_objects':len(meshes_in_scene),'triangles_estimate':sum(sum(max(0,len(f.vertices)-2) for f in o.data.polygons) for o in meshes_in_scene),
              'outputs':['world.glb','world.blend'],'unit':'metres',
              'limitations':['Reflective opaque pane proxies, not physically verified glass','No collision/navmesh optimization or engine performance guarantee','Interiors preset is an open-front cutaway; city buildings are exterior geometry']}
    bpy.ops.wm.save_as_mainfile(filepath=str(destination/'world.blend'),compress=True)
    # Exclude camera/lights from exchange geometry, retain them in .blend.
    bpy.ops.export_scene.gltf(filepath=str(destination/'world.glb'),export_format='GLB',export_cameras=False,export_lights=False)
    (destination/'world.json').write_text(json.dumps(metadata,indent=2),encoding='utf8')


if __name__=='__main__' and '--' in sys.argv:
    pos=sys.argv.index('--')
    scene(Path(sys.argv[pos+1]),json.loads(sys.argv[pos+2]))


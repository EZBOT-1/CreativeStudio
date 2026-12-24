"""Bounded static subset of Sand3D, not a Python or Sand3D runtime.

Input is text. The only executable operations are this module's pure geometry
functions. A caller must supply explicit approval; unsupported constructs fail.
Length units for this subset are millimeters; the GLB uses meters and Y-up.
"""
import ast
import inspect
import json
import math
import re
import struct
from dataclasses import dataclass, replace

class Unsupported(ValueError):
    pass

def require(ok, message):
    if not ok: raise Unsupported(message)

def number(value):
    require(type(value) in (int,float) and abs(value)<=10000,'Expected finite bounded number')
    return float(value)

def name(value):
    require(type(value) is str and re.fullmatch(r'[a-zA-Z0-9 _-]{1,64}',value),'Invalid geometry name')
    return value

def point(seq):
    require(type(seq) is tuple and len(seq)==3,'Expected XYZ coordinate')
    return tuple(map(number,seq))

@dataclass
class Mesh:
    name: str
    vertices: tuple
    indices: tuple
    color: str = '#b8c1cf'

@dataclass(frozen=True)
class Station:
    z: float
    w: float
    d: float
    x: float
    y: float
    n: float

@dataclass(frozen=True)
class Profile:
    w: float
    d: float
    n: float = 2

@dataclass(frozen=True)
class LoftEnd:
    profile: Profile
    offset: tuple
    rx: float

@dataclass(frozen=True)
class Grid:
    offsets: tuple

@dataclass(frozen=True)
class Frame:
    origin: tuple
    normal: tuple = (0.,0.,1.)

@dataclass(frozen=True)
class Spline:
    points: tuple
    tangents: tuple | None = None

def station(z,w,d,x=0,y=0,n=2):
    z,w,d,x,y,n=map(number,(z,w,d,x,y,n))
    require(w>0 and d>0 and 1<=n<=8,'Unsupported station dimensions/exponent')
    return Station(z,w,d,x,y,n)

def ellipse(w,d):
    w,d=number(w),number(d)
    require(w>0 and d>0,'Invalid ellipse dimensions')
    return Profile(w,d)

def section(s):
    result=[]
    for i in range(32):
        a=math.tau*i/32
        x,y=math.cos(a),math.sin(a)
        result.append((s.x+s.w/2*math.copysign(abs(x)**(2/s.n),x),
                       s.y+s.d/2*math.copysign(abs(y)**(2/s.n),y),s.z))
    return tuple(result)

def join_rings(label,rings):
    require(2<=len(rings)<=96,'Unsupported ring count')
    n=32
    idx=[]
    for j in range(len(rings)-1):
        for i in range(n):
            a=j*n+i;b=j*n+(i+1)%n
            idx.extend((a,b,b+n,a,b+n,a+n))
    end=(len(rings)-1)*n
    for i in range(1,n-1):
        idx.extend((0,i+1,i,end,end+i,end+i+1))
    return Mesh(name(label),tuple(v for r in rings for v in r),tuple(idx))

def loft(label,*sections):
    require(2<=len(sections)<=24 and all(type(s) is Station for s in sections[:-1])
            and type(sections[-1]) in (Station,LoftEnd),'Only bounded station lofts and one final rotated ellipse supported')
    rings=list(map(section,sections[:-1]))
    last=sections[-1]
    heights=[s.z for s in sections[:-1]]
    if type(last) is LoftEnd:
        x,y,z=last.offset
        a=math.radians(last.rx)
        endpoint=section(station(0,last.profile.w,last.profile.d,n=last.profile.n))
        ring=tuple((x+u,y+v*math.cos(a),z+v*math.sin(a)) for u,v,_ in endpoint)
        rings.append(ring)
        heights.append(z)
    else:
        rings.append(section(last));heights.append(last.z)
    require(all(b>a for a,b in zip(heights,heights[1:])),'Station heights must increase')
    return join_rings(label,rings)

def cone(label,d,h,d2=0):
    d,h,d2=map(number,(d,h,d2))
    require(d>0 and h>0 and d2>0,'Only positive-diameter cone frustums are supported')
    return loft(label,station(0,d,d),station(h,d2,d2))

def group(label,*items):
    name(label)
    require(1<=len(items)<=24,'Invalid group size')
    require(all(type(x) is Mesh or type(x) is tuple and all(type(y) is Mesh for y in x) for x in items),'Group needs geometry')
    result=tuple(mesh for item in items for mesh in ((item,) if type(item) is Mesh else item))
    require(len(result)<=32,'Mesh count exceeds cap')
    return result

def at(item,x=0,y=0,z=0,rx=0,on=None):
    offset=point((x,y,z));rx=number(rx)
    if type(item) is Profile:
        require(on is None and abs(rx)<=30,'Only a small X-tilt for loft endpoint is supported')
        return LoftEnd(item,offset,rx)
    if on is not None:
        require(type(item) is Mesh and type(on) is Grid and offset==(0,0,0) and rx==0,
                'Only a mesh replicated on a simple grid is supported')
        return tuple(at(replace(item,name=item.name+' '+str(i+1)),*o) for i,o in enumerate(on.offsets))
    require(rx==0,'Rotation is supported only on the final planar loft profile')
    def move(m):
        return replace(m,vertices=tuple(tuple(number(a+b) for a,b in zip(v,offset)) for v in m.vertices))
    if type(item) is Mesh:return move(item)
    return tuple(map(move,group('translated',item)))

def material(mesh,label,color):
    require(type(mesh) is Mesh,'Only mesh colors supported')
    name(label)
    require(type(color) is str and re.fullmatch(r'#[0-9a-fA-F]{6}',color),'Invalid material color')
    mesh.color=color
    return mesh

def spline(points,tangents=None):
    require(type(points) is tuple and 2<=len(points)<=12,'Unsupported spline size')
    if tangents is not None:
        require(type(tangents) is tuple and len(tangents)==2,'Expected two endpoint tangents')
        tangents=tuple(map(point,tangents))
        require(all(abs(t[0])<1e-8 and math.hypot(*t)>1e-8 for t in tangents),'Only planar, nonzero tangents supported')
    return Spline(tuple(map(point,points)),tangents)

def delta(a,b):
    return tuple(y-x for x,y in zip(a,b))

def unit(vec):
    n=math.hypot(*vec)
    require(n>0.00001,'Zero-length path segment')
    return tuple(x/n for x in vec)

def sweep(label,profile,path):
    require(type(profile) is Profile and type(path) is Spline,'Only ellipse along spline is supported')
    # Sample local cubic Catmull-Rom through the authored control points. This is
    # explicitly approximation, not the upstream SDK's sweep/tangent guarantee.
    p=path.points
    samples=[]
    for i in range(len(p)-1):
        a,b,c,d=p[max(0,i-1)],p[i],p[i+1],p[min(len(p)-1,i+2)]
        dt1=tuple((z-x)/2 for x,z in zip(a,c))
        dt2=tuple((z-x)/2 for x,z in zip(b,d))
        if path.tangents is not None:
            chord=math.dist(b,c)
            if i==0:dt1=tuple(v*chord for v in unit(path.tangents[0]))
            if i==len(p)-2:dt2=tuple(v*chord for v in unit(path.tangents[1]))
        for step in range(6):
            t=step/6
            samples.append(tuple((2*t**3-3*t*t+1)*x+(t**3-2*t*t+t)*u+(-2*t**3+3*t*t)*y+(t**3-t*t)*v
                                 for x,y,u,v in zip(b,c,dt1,dt2)))
    samples.append(p[-1])
    require(all(abs(v[0]-samples[0][0])<1e-8 for v in samples),'Only planar YZ sweeps supported')
    rings=[]
    for i,origin in enumerate(samples):
        tx,ty,tz=unit(delta(samples[max(i-1,0)],samples[min(i+1,len(samples)-1)]))
        ring=[]
        for j in range(32):
            a=j*math.tau/32
            rad=profile.d/2*math.sin(a)
            ring.append((origin[0]+profile.w/2*math.cos(a),origin[1]+tz*rad,origin[2]-ty*rad))
        rings.append(tuple(ring))
    return join_rings(label,rings)

def superellipse(w,d,n=2):
    s=station(0,w,d,n=n)
    return Profile(s.w,s.d,s.n)

def extrude(label,profile,h):
    require(type(profile) is Profile,'Expected a supported geometric profile')
    return loft(label,station(0,profile.w,profile.d,n=profile.n),station(h,profile.w,profile.d,n=profile.n))

def wire(label,path,d):
    dia=number(d)
    return sweep(label,ellipse(dia,dia),path)

def frame(origin,normal=(0,0,1)):
    return Frame(point(origin),unit(point(normal)))

def cylinder(label,d,h):
    return cone(label,d,h,d)

def grid(nx,ny,px,py):
    nx,ny,px,py=map(number,(nx,ny,px,py))
    require(nx in (1,2,3,4) and ny in (1,2,3,4) and nx*ny<=8 and px>0 and py>0,
            'Invalid or oversized small grid')
    return Grid(tuple(((u-(nx-1)/2)*px,(v-(ny-1)/2)*py,0.)
                      for u in range(int(nx)) for v in range(int(ny))))

OPS={'at':at,'loft':loft,'cone':cone,'station':station,'assembly':group,'group':group,'material':material,
     'ellipse':ellipse,'sweep':sweep,'spline':spline,'Frame':frame,'superellipse':superellipse,'extrude':extrude,'wire':wire,'grid':grid,'cylinder':cylinder}

class Parser:
    def __init__(self,text,allow_losses):
        require(type(text) is str and len(text)<=18000 and text.count('\n')<=300,'Program exceeds limits')
        try:self.tree=ast.parse(text)
        except (SyntaxError,ValueError,RecursionError) as e:raise Unsupported('Invalid program syntax') from e
        require(sum(1 for _ in ast.walk(self.tree))<=1920,'Program exceeds AST budget')
        allowed=(ast.Module,ast.Import,ast.alias,ast.FunctionDef,ast.arguments,ast.arg,ast.Assign,
                 ast.Expr,ast.Return,ast.Name,ast.Load,ast.Store,ast.Constant,ast.Attribute,
                 ast.Call,ast.keyword,ast.Tuple,ast.List,ast.BinOp,ast.UnaryOp,
                 ast.Add,ast.Sub,ast.Mult,ast.Div,ast.UAdd,ast.USub)
        for node in ast.walk(self.tree):
            require(type(node) in allowed,'Unsupported syntax: '+type(node).__name__)
            if type(node) is ast.Import:
                require(node is self.tree.body[0],'Nested imports are not allowed')
            if type(node) is ast.Attribute:
                require(type(node.value) is ast.Name and node.value.id=='s3d'
                        and node.attr in {*OPS,'fillet','pocket','split','join','shell'},'Unsupported attribute')
            if type(node) is ast.Name:
                require('__' not in node.id,'Private names are not allowed')
        self.defs={};self.remaining=2800;self.vertices_budget=36_000
        self.stack=[];self.losses=[];self.allow_losses=allow_losses
    def build(self):
        body=self.tree.body
        require(len(body)>1 and type(body[0]) is ast.Import and len(body[0].names)==1 and
                (body[0].names[0].name,body[0].names[0].asname)==('sand3d','s3d'),
                'Expected Sand3D marker (not executed)')
        for node in body[1:]:
            require(type(node) is ast.FunctionDef and not node.decorator_list and not node.returns and
                    not getattr(node,'type_params',()),'Only plain top-level geometry definitions allowed')
            require(re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,47}',node.name) and '__' not in node.name and
                    node.name not in self.defs,'Invalid unique function name')
            self.defs[node.name]=node
        for node in ast.walk(self.tree):
            if type(node) is ast.Call and type(node.func) is ast.Name:
                require(node.func.id in self.defs,'Unknown geometry function: '+node.func.id)
        # Dust emits the entry function first. No implicit top-level calls.
        meshes=self.invoke(next(iter(self.defs)),[],{})
        return group('output',meshes),self.losses
    def invoke(self,key,args,kwargs):
        require(key in self.defs and key not in self.stack and len(self.stack)<12,'Unknown or recursive geometry function')
        node=self.defs[key];a=node.args
        require(not (a.posonlyargs or a.kwonlyargs or a.vararg or a.kwarg) and
                all(not x.annotation and '__' not in x.arg for x in a.args),'Unsupported function signature')
        params=[x.arg for x in a.args]
        require(len(args)<=len(params) and set(kwargs)<=set(params[len(args):]),'Invalid function arguments')
        env=dict(zip(params[len(params)-len(a.defaults):],(self.expr(x,{},0) for x in a.defaults)))
        env.update(zip(params,args));env.update(kwargs)
        require(len(env)==len(params),'Missing geometry function argument')
        self.stack.append(key)
        try:
            for i,stmt in enumerate(node.body):
                if type(stmt) is ast.Assign and len(stmt.targets)==1 and type(stmt.targets[0]) is ast.Name:
                    target=stmt.targets[0].id
                    require('__' not in target,'Invalid geometry variable')
                    env[target]=self.expr(stmt.value,env,0)
                elif type(stmt) is ast.Expr and type(stmt.value) is ast.Call:
                    self.expr(stmt.value,env,0)
                elif type(stmt) is ast.Return and i==len(node.body)-1:
                    return self.expr(stmt.value,env,0)
                else:raise Unsupported('Unsupported geometry statement')
            raise Unsupported('Geometry function must return a value')
        finally:self.stack.pop()
    def expr(self,n,env,depth):
        self.remaining-=1
        require(self.remaining>=0 and depth<32,'Expression budget exceeded')
        sub=lambda x:self.expr(x,env,depth+1)
        if type(n) is ast.Constant:
            if type(n.value) is str:
                require(len(n.value)<=64,'String too long');return n.value
            return number(n.value)
        if type(n) is ast.Name:
            require(n.id in env,'Undefined geometry symbol')
            return env[n.id]
        if type(n) in (ast.Tuple,ast.List):
            require(len(n.elts)<=24,'List too long')
            return tuple(map(sub,n.elts))
        if type(n) is ast.UnaryOp and type(n.op) in (ast.UAdd,ast.USub):
            val=number(sub(n.operand));return -val if type(n.op) is ast.USub else val
        if type(n) is ast.BinOp and type(n.op) in (ast.Add,ast.Sub,ast.Mult,ast.Div):
            a,b=number(sub(n.left)),number(sub(n.right))
            if type(n.op) is ast.Div:require(b!=0,'Invalid division')
            return number({ast.Add:lambda:a+b,ast.Sub:lambda:a-b,ast.Mult:lambda:a*b,ast.Div:lambda:a/b}[type(n.op)]())
        if type(n) is ast.Call:
            key=n.func
            require(len(n.args)+len(n.keywords)<=25 and all(k.arg is not None for k in n.keywords),'Call exceeds budget')
            kwargs={k.arg:sub(k.value) for k in n.keywords}
            require(len(kwargs)==len(n.keywords),'Duplicate geometry arguments')
            args=list(map(sub,n.args))
            if type(key) is ast.Name:return self.invoke(key.id,args,kwargs)
            require(type(key) is ast.Attribute and type(key.value) is ast.Name and key.value.id=='s3d',
                    'Calls must target known geometry functions')
            if key.attr in ('pocket','fillet','split','join','shell'):
                require(self.allow_losses,'Unsupported Sand3D edit: '+key.attr)
                return self.omit(key.attr,args,kwargs)
            fn=OPS.get(key.attr)
            require(fn is not None,'Unsupported Sand3D call: '+key.attr)
            try:inspect.signature(fn).bind(*args,**kwargs)
            except TypeError as e:raise Unsupported('Invalid '+key.attr+' parameters') from e
            if key.attr in {'sweep','wire'}:
                require(self.allow_losses,'Spline sweep requires explicit approximate-preview approval')
            result=fn(*args,**kwargs)
            if key.attr in {'loft','cone','sweep','wire','extrude','cylinder'} or key.attr=='at' and type(result) in (Mesh,tuple):
                count=len(result.vertices) if type(result) is Mesh else sum(len(x.vertices) for x in result)
                self.vertices_budget-=count
                require(self.vertices_budget>=0,'Geometry work exceeds budget')
            return result
        raise Unsupported('Unsupported expression: '+type(n).__name__)
    def omit(self,key,args,kw):
        if key=='fillet':
            require(len(args)==1 and type(args[0]) is Mesh and set(kw)=={'r','edges'} and number(kw['r'])>0
                    and kw['edges']=='top','Unsupported fillet variant')
        elif key=='join':
            targets=args[1] if len(args)==2 else None
            require(len(args)==2 and type(args[0]) is Mesh and type(targets) is tuple and
                    1<=len(targets)<=8 and all(type(m) is Mesh and m is not args[0] for m in targets) and not kw,
                    'Unsupported join variant')
            dest=args[0]
            added=sum(len(m.vertices) for m in targets)
            self.vertices_budget-=added
            require(len(dest.vertices)+added<=3072 and self.vertices_budget>=0,'Merged mesh exceeds budget')
            for m in targets:
                first=len(dest.vertices)
                dest.vertices+=m.vertices
                dest.indices+=tuple(first+k for k in m.indices)
            self.losses.append('Boolean union approximated by retained overlapping mesh islands on '+dest.name)
            return dest
        elif key=='shell':
            require(len(args)==1 and type(args[0]) is Mesh and set(kw)=={'t','open'}
                    and number(kw['t'])>0 and kw['open']=='end','Unsupported shell variant')
        elif key=='split':
            require(len(args)==1 and type(args[0]) is Mesh and set(kw)=={'frame','keep'}
                    and type(kw['frame']) is Frame and kw['keep']=='below','Unsupported split variant')
        else:
            require(len(args)==2 and type(args[0]) is Mesh and type(args[1]) is Profile and set(kw)=={'depth','on'}
                    and number(kw['depth'])>0 and type(kw['on']) is Frame,'Unsupported pocket variant')
        self.losses.append(key+' omitted on '+args[0].name)
        return args[0]

def to_glb(meshes,disclosure):
    data=bytearray(); views=[]; access=[]; parts=[]; nodes=[]; mats=[]
    def accessor(content,component,kind,amount,mins=None,maxs=None):
        off=len(data);data.extend(content);data.extend(b'\0'*(-len(data)%4))
        views.append({'buffer':0,'byteOffset':off,'byteLength':len(content)})
        row={'bufferView':len(views)-1,'componentType':component,'count':amount,'type':kind}
        if mins is not None:row.update(min=mins,max=maxs)
        access.append(row)
        return len(access)-1
    for m in meshes:
        xyz=[(number(x)/1000,number(z)/1000,-number(y)/1000) for x,y,z in m.vertices]
        require(3<=len(xyz)<=3072 and max(m.indices)<len(xyz),'Invalid mesh')
        mins=[min(v[i] for v in xyz) for i in range(3)];maxs=[max(v[i] for v in xyz) for i in range(3)]
        pos=accessor(b''.join(struct.pack('<3f',*v) for v in xyz),5126,'VEC3',len(xyz),mins,maxs)
        indices=accessor(struct.pack('<'+'H'*len(m.indices),*m.indices),5123,'SCALAR',len(m.indices))
        rgb=[int(m.color[i:i+2],16)/255 for i in (1,3,5)]
        rgb=[c/12.92 if c<=.04045 else ((c+.055)/1.055)**2.4 for c in rgb]
        mats.append({'pbrMetallicRoughness':{'baseColorFactor':rgb+[1],'metallicFactor':0,'roughnessFactor':.6}})
        nodes.append({'name':m.name,'mesh':len(parts)})
        parts.append({'name':m.name,'primitives':[{'attributes':{'POSITION':pos},'indices':indices,'material':len(mats)-1}]})
    doc={'asset':{'version':'2.0','generator':'CreativeStudio restricted Dust mesh preview'},'scene':0,
         'scenes':[{'nodes':list(range(len(nodes)))}],'nodes':nodes,'meshes':parts,'materials':mats,
         'buffers':[{'byteLength':len(data)}],'bufferViews':views,'accessors':access,'extras':{'creativeStudioDustPreview':disclosure}}
    buf=json.dumps(doc,separators=(',',':')).encode('utf-8');buf+=b' '*(-len(buf)%4)
    return struct.pack('<4sII',b'glTF',2,28+len(buf)+len(data))+struct.pack('<I4s',len(buf),b'JSON')+buf+struct.pack('<I4s',len(data),b'BIN\0')+data

def convert(program,*,approved=False,allow_losses=False):
    require(approved is True,'Approve a local editable mesh preview first')
    meshes,losses=Parser(program,allow_losses is True).build()
    disclosure={'output_type':'Editable tessellated GLB preview',
                           'approximations':['Station lofts and planar spline sweeps/wires are tessellated; spline endpoint tangent lengths are approximated. Not exact CAD.'],
                           'omissions':losses,'mesh_parts':len(meshes),
                           'vertices':sum(len(m.vertices) for m in meshes),
                           'triangles':sum(len(m.indices)//3 for m in meshes)}
    return to_glb(meshes,disclosure),disclosure


def review(api, program, approximate=False):
    """Build only in memory, issue one short-lived review, never save here."""
    import time
    import uuid
    # Invalid/new reviews expire the previous approval surface.
    api._dust_preview_plan=None
    glb,report=convert(program,approved=True,allow_losses=approximate is True)
    token=uuid.uuid4().hex
    api._dust_preview_plan=(token,time.monotonic()+300,glb,approximate is True)
    return dict(report,token=token)

def save(api, app, token, approved=False, approve_omissions=False):
    """Save a reviewed plan exactly once to a newly created app-owned folder."""
    import os
    import stat
    import time
    from pathlib import Path
    item=getattr(api,'_dust_preview_plan',None)
    require(type(token) is str and item is not None and token==item[0] and time.monotonic()<item[1],
            'Review this Dust program again before saving')
    require(approved is True and (not item[3] or approve_omissions is True),
            'Approve the preview and its listed limitations before saving')
    api._dust_preview_plan=None
    app=Path(app).resolve(strict=True)
    parent=app/'generated'
    parent.mkdir(exist_ok=True)
    attr=parent.lstat()
    require(stat.S_ISDIR(attr.st_mode) and not parent.is_symlink()
            and not getattr(attr,'st_file_attributes',0)&stat.FILE_ATTRIBUTE_REPARSE_POINT,
            'Generated output directory was redirected')
    # Direct child with a collision-resistant, server-owned name. No user paths.
    folder=parent/('dust-preview-'+item[0])
    folder.mkdir()
    output=folder/'Dust Preview.glb'
    with output.open('xb') as file:
        file.write(item[2])
    return {'url':output.relative_to(app).as_posix()}


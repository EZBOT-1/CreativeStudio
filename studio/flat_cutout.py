"""Trace image silhouettes and create colored, editable flat 3D cutouts."""
from collections import Counter, deque
import json, math, uuid
from pathlib import Path
from PIL import Image
from job_control import run, Cancelled
from manual_rig import find_blender


def prompt_options(text):
    import re
    values={}
    for key,words in [('width_mm','wide|width'),('height_mm','high|height|tall'),('thickness_mm','thick|thickness'),('rounding_mm','rounded|rounding|bevel|edge radius')]:
        match=re.search(r'(\d+(?:\.\d+)?)\s*mm\s*(?:'+words+r')\b',text,re.I)
        if match:values[key]=float(match[1])
    return values


def options(values):
    values=values or {}
    result={}
    for key,default,low,high in [('width_mm',100,1,1000),('thickness_mm',3,.2,100),
                                  ('height_mm',0,0,1000),('rounding_mm',.4,0,20),('corner_mm',2,0,100),
                                  ('detail_mm',.3,.1,1),('color_depth_mm',.6,.1,10),('artwork_raise_mm',.4,0,5),('tolerance',20,0,100),
                                  ('brightness',1,.25,2),('contrast',1,.25,3)]:
        value=float(values.get(key,default))
        if not math.isfinite(value) or not low<=value<=high:
            raise ValueError(f'Choose a valid {key.replace("_"," ")} between {low} and {high}.')
        result[key]=value
    result['background']=values.get('background','auto')
    if result['background'] not in {'auto','alpha','rectangle'}:raise ValueError('Choose a supported background option.')
    import re
    result['edge_color']=values.get('edge_color','#000000')
    if not isinstance(result['edge_color'],str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',result['edge_color']):
        raise ValueError('Choose an edge color.')
    result['rounding_mm']=min(result['rounding_mm'],result['thickness_mm']/2)
    result['attachment']=values.get('attachment','none')
    if result['attachment'] not in {'none','keychain','bookmark'}:
        raise ValueError('Choose a supported top attachment.')
    for key,default,choices in [('edge_style','round',{'square','round','chamfer'}),('corner_style','original',{'original','round','chamfer'})]:
        result[key]=values.get(key,default)
        if result[key] not in choices:raise ValueError('Choose a supported '+key.replace('_',' ')+'.')
    result['color_count']=int(values.get('color_count',4))
    if result['color_count'] not in {2,4,8,16}:raise ValueError('Choose 2, 4, 8 or 16 colors.')
    palette=values.get('palette',[])
    if not isinstance(palette,list) or len(palette)>16 or any(not isinstance(c,str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',c) for c in palette):
        raise ValueError('Enter up to 16 filament colors as #RRGGBB values.')
    result['palette']=[c.upper() for c in dict.fromkeys(palette)]
    return result


def style_contours(data,settings):
    """Round or chamfer polygon corners in physical millimeters."""
    left,top,right,bottom=data['bounds'];sx=settings['width_mm']/(right-left)
    sy=(settings.get('height_mm') or (bottom-top)*sx)/(bottom-top)
    radius=settings.get('corner_mm',0);mode=settings.get('corner_style','original')
    if mode=='original' or not radius:return data
    result=[]
    for contour in data['contours']:
        physical=[(x*sx,y*sy) for x,y in contour];output=[]
        for i,p in enumerate(physical):
            a=physical[i-1];b=physical[(i+1)%len(physical)]
            la=math.dist(a,p);lb=math.dist(b,p)
            if min(la,lb)<1e-7:continue
            u=((a[0]-p[0])/la,(a[1]-p[1])/la);v=((b[0]-p[0])/lb,(b[1]-p[1])/lb)
            angle=math.acos(max(-1,min(1,u[0]*v[0]+u[1]*v[1])))
            if angle<.1 or angle>math.pi-.15:output.append(p);continue
            distance=min(radius/math.tan(angle/2),la*.45,lb*.45)
            first=(p[0]+u[0]*distance,p[1]+u[1]*distance);last=(p[0]+v[0]*distance,p[1]+v[1]*distance)
            if mode=='chamfer':output.extend((first,last));continue
            actual=distance*math.tan(angle/2);bisector=(u[0]+v[0],u[1]+v[1]);length=math.hypot(*bisector)
            center=(p[0]+bisector[0]/length*actual/math.sin(angle/2),p[1]+bisector[1]/length*actual/math.sin(angle/2))
            start=math.atan2(first[1]-center[1],first[0]-center[0]);end=math.atan2(last[1]-center[1],last[0]-center[0])
            change=(end-start+math.pi)%(2*math.pi)-math.pi
            steps=max(2,math.ceil(abs(change)*actual/max(.15,settings.get('detail_mm',.3))))
            for j in range(min(steps,32)+1):
                theta=start+change*j/min(steps,32);output.append((center[0]+actual*math.cos(theta),center[1]+actual*math.sin(theta)))
        if len(output)>=3:result.append([[x/sx,y/sy] for x,y in output])
    return {**data,'contours':result}


def simplify(points,tolerance=1.0):
    """Bounded iterative Douglas-Peucker simplification of an open path."""
    keep={0,len(points)-1};pending=[(0,len(points)-1)]
    while pending:
        first,last=pending.pop()
        if last-first<2:continue
        ax,ay=points[first];bx,by=points[last];dx,dy=bx-ax,by-ay
        denominator=dx*dx+dy*dy
        distance,index=0,None
        for i in range(first+1,last):
            x,y=points[i]
            t=max(0,min(1,((x-ax)*dx+(y-ay)*dy)/denominator)) if denominator else 0
            current=(x-ax-t*dx)**2+(y-ay-t*dy)**2
            if current>distance:distance,index=current,i
        if index is not None and distance>tolerance*tolerance:
            keep.add(index);pending.extend(((first,index),(index,last)))
    return [points[i] for i in sorted(keep)]


def foreground_mask(image,settings,event):
    width,height=image.size;pixels=list(image.getdata())
    mask=bytearray(int(p[3]>=128) for p in pixels)
    if settings['background']=='rectangle':mask=bytearray([1])*(width*height)
    elif settings['background']=='auto' and min(p[3] for p in pixels)==255:
        border=[x for x in range(width)]+[(height-1)*width+x for x in range(width)]
        border += [y*width for y in range(height)]+[y*width+width-1 for y in range(height)]
        background=Counter(pixels[i][:3] for i in border).most_common(1)[0][0]
        def matches(i):return max(abs(pixels[i][c]-background[c]) for c in range(3))<=settings['tolerance']
        pending=deque(i for i in border if matches(i));seen=set(pending)
        while pending:
            if event.is_set():raise Cancelled()
            i=pending.popleft();mask[i]=0;x,y=i%width,i//width
            for j in ([i-1] if x else [])+([i+1] if x+1<width else [])+([i-width] if y else [])+([i+width] if y+1<height else []):
                if j not in seen and matches(j):seen.add(j);pending.append(j)
    return mask


def trace(source,settings,event):
    with Image.open(source) as original:
        image=original.convert('RGBA');image.thumbnail((768,768),Image.Resampling.LANCZOS)
    width,height=image.size
    mask=foreground_mask(image,settings,event)
    filled=[(i%width,i//width) for i,value in enumerate(mask) if value]
    if not filled:raise ValueError('No solid outline found. Adjust background sensitivity or choose Rectangle.')
    minimum_x=min(x for x,y in filled);maximum_x=max(x for x,y in filled)+1
    minimum_y=min(y for x,y in filled);maximum_y=max(y for x,y in filled)+1
    edges={}
    def add(a,b):edges.setdefault(a,[]).append(b)
    for x,y in filled:
        if event.is_set():raise Cancelled()
        i=y*width+x
        if y==0 or not mask[i-width]:add((x,y),(x+1,y))
        if x+1==width or not mask[i+1]:add((x+1,y),(x+1,y+1))
        if y+1==height or not mask[i+width]:add((x+1,y+1),(x,y+1))
        if x==0 or not mask[i-1]:add((x,y+1),(x,y))
    contours=[];directions={(1,0):0,(0,1):1,(-1,0):2,(0,-1):3}
    while edges:
        start=next(iter(edges));current=start;loop=[start];direction=0
        while True:
            choices=edges.get(current)
            if not choices:raise ValueError('The outline could not be closed. Try a cleaner background.')
            def turn(point):
                change=(directions[(point[0]-current[0],point[1]-current[1])]-direction)%4
                return {1:0,0:1,3:2,2:3}[change]
            next_point=min(choices,key=turn);choices.remove(next_point)
            if not choices:del edges[current]
            direction=directions[(next_point[0]-current[0],next_point[1]-current[1])]
            current=next_point;loop.append(current)
            if current==start:break
        area=abs(sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(loop,loop[1:])))/2
        if area<4:continue
        middle=len(loop)//2
        contour=simplify(loop[:middle+1])+simplify(loop[middle:])[1:-1]
        if len(contour)>=3:contours.append(contour)
    if not contours:raise ValueError('The image outline is too small to turn into a model.')
    return {'contours':contours,'image_size':[width,height],
            'bounds':[minimum_x,minimum_y,maximum_x,maximum_y]}


def build(app,source,values,event,state):
    app=Path(app);source=Path(source);settings=options(values)
    blender=find_blender()
    if blender is None:raise ValueError('Install the Blender mesh runtime from Install / Repair to create flat cutouts.')
    folder=app/'generated/flat-cutouts'/uuid.uuid4().hex;folder.mkdir(parents=True)
    state.update(generation_stage='Tracing image outline',message='Following the original outline and rounded corners…')
    data=style_contours(trace(source,settings,event),settings)
    data.update(settings=settings,image=str(source.resolve()),output=str((folder/'flat-cutout.glb').resolve()))
    config=folder/'cutout.json';config.write_text(json.dumps(data),encoding='utf-8')
    state.update(generation_stage='Building colored cutout',message='Adding thickness, rounded edges and the original colors…',overall_percent=33)
    result=run([blender,'--background','--factory-startup','--disable-autoexec','--python',app/'blender_flat_cutout.py','--',config],event,timeout=300)
    (folder/'build.log').write_text(result.stdout+'\n'+result.stderr,encoding='utf-8')
    output=Path(data['output'])
    if result.returncode or not output.is_file():raise RuntimeError('The flat cutout could not be created. '+(result.stderr or result.stdout)[-1000:])
    state.update(generation_stage='Preparing printable colors',message='Building solid filament regions...',overall_percent=65)
    from flat_print import export
    printable=export(app,output,{'colors':settings['color_count']},event)
    from mesh_output import record
    record(output,'Flat 3D Cutout',app=app,reference=source)
    record(printable['preview'],'Flat 3D Cutout',app=app,reference=source)
    state.update(result=str(output),preview_model=printable['preview'],print_source=str(output),print_report=printable['report'],generation_stage='Done',overall_percent=100,
                 message='Printable color parts ready. Export 3MF to keep the filament parts; GLB is a preview and STL has no colors.')
    return output

def remove_plain_background(source,values,event):
    from PIL import ImageChops
    settings=options(values)
    settings['background']='auto'
    with Image.open(source) as original:
        image=original.convert('RGBA')
    if image.getchannel('A').getextrema()[0]<255:
        return image
    working=image.copy();working.thumbnail((1536,1536),Image.Resampling.LANCZOS)
    mask=foreground_mask(working,settings,event)
    alpha=Image.frombytes('L',working.size,bytes(value*255 for value in mask))
    if not alpha.getbbox():
        raise ValueError('No foreground remained. Lower Background sensitivity and try again.')
    alpha=alpha.resize(image.size,Image.Resampling.LANCZOS)
    image.putalpha(ImageChops.multiply(image.getchannel('A'),alpha))
    return image

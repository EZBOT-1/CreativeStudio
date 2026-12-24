"""Create actual colored print volumes, with a matching GLB preview."""
import heapq,json,math
from pathlib import Path
from PIL import Image,ImageDraw,ImageEnhance
from flat_cutout import options
from print_parts import slab,write_3mf,write_glb,stl_bytes
from job_control import Cancelled


def palette_image(image,count,manual=None):
    if manual:
        table=Image.new('P',(1,1));colors=[tuple(int(c[i:i+2],16) for i in (1,3,5)) for c in manual]
        colors=(colors+[colors[-1]]*(256-len(colors)))[:256]
        table.putpalette([v for rgb in colors for v in rgb])
        quantized=image.quantize(palette=table,dither=Image.Dither.NONE)
    else:quantized=image.quantize(colors=count,method=Image.Quantize.MAXCOVERAGE,dither=Image.Dither.NONE)
    used=sorted(set(quantized.getdata()));table=quantized.getpalette()
    palette=['#'+''.join(f'{v:02X}' for v in table[i*3:i*3+3]) for i in used]
    remap={index:i for i,index in enumerate(used)}
    labels=bytes(remap[i] for i in quantized.getdata())
    preview=Image.new('P',image.size);preview.putpalette(([int(c[i:i+2],16) for c in palette for i in (1,3,5)]+[0]*768)[:768]);preview.frombytes(labels)
    return labels,palette,preview.convert('RGB')


def top_attachment(mask, labels, dx, dy, style, edge_index):
    """Join a ring or ribbon slot to a solid section near the top of the art."""
    from PIL import ImageChops
    width,height=mask.size
    diameter=9 if style=='keychain' else 8
    hole_width,hole_height=(4,4) if style=='keychain' else (5,2.6)
    if width*dx < diameter:
        raise ValueError(f'Make the artwork at least {diameter} mm wide to fit the top attachment.')
    radius_x=math.ceil(diameter/(2*dx))
    neck=max(2,math.ceil(2/dx))
    top=mask.getbbox()[1]
    candidates=[]
    for y in range(top,min(height,top+max(1,math.ceil(8/dy)))):
        for x in range(radius_x,width-radius_x+1):
            if all(mask.getpixel((xx,y)) for xx in range(x-neck//2,x-neck//2+neck)):
                score=(y-top)*dy+abs(x-width/2)*dx*.12
                candidates.append((score,x,y))
        if candidates and (y-top)*dy>min(candidates)[0]:
            break
    if not candidates:
        raise ValueError('The top outline is too narrow for a secure attachment. Enlarge the cutout or choose a wider outline.')
    _,cx,anchor=min(candidates)
    outer_h=diameter if style=='keychain' else 6
    # Place the opening above the artwork and extend a solid neck into the selected row.
    pad=math.ceil((outer_h+1)/dy)
    original=Image.new('1',(width,height+pad))
    original.paste(mask,(0,pad))
    tab=Image.new('1',original.size);draw=ImageDraw.Draw(tab)
    cy=pad-outer_h/(2*dy)-.5/dy
    outer=(cx-diameter/(2*dx),cy-outer_h/(2*dy),cx+diameter/(2*dx),cy+outer_h/(2*dy))
    hole=(cx-hole_width/(2*dx),cy-hole_height/(2*dy),cx+hole_width/(2*dx),cy+hole_height/(2*dy))
    if style=='keychain':
        draw.ellipse(outer,fill=1)
    else:
        draw.rounded_rectangle(outer,radius=max(1,round(1/max(dx,dy))),fill=1)
    draw.rectangle((cx-neck//2,cy,cx-neck//2+neck-1,anchor+pad),fill=1)
    if style=='keychain':
        draw.ellipse(hole,fill=0)
    else:
        draw.rounded_rectangle(hole,radius=max(1,round(.8/max(dx,dy))),fill=0)
    merged=ImageChops.logical_or(original,tab)
    padded_labels=bytes([edge_index])*(width*pad)+labels
    return merged,padded_labels


def export(app,source,values,event):
    app=Path(app);source=Path(source);data=json.loads((source.parent/'cutout.json').read_text(encoding='utf-8'))
    settings=options(data['settings']);count=int((values or {}).get('colors',settings['color_count']))
    if count not in {2,4,8,16}:raise ValueError('Choose 2, 4, 8 or 16 printable colors.')
    target_dir=source.parent/'print-export';target_dir.mkdir(exist_ok=True)
    target=target_dir/'Colored-print.3mf';cache=target_dir/'print-report.json'
    if target.is_file() and cache.is_file():
        report=json.loads(cache.read_text(encoding='utf-8'))
        if report.get('format_version')==4 and report.get('requested_colors')==count:
            return {'path':str(target),'preview':str(target_dir/'Print-preview.glb'),'report':report,'format_note':report['note']}
    left,top,right,bottom=data['bounds'];width_mm=settings['width_mm'];height_mm=settings['height_mm'] or width_mm*(bottom-top)/(right-left)
    resolution=max(settings['detail_mm'],math.sqrt(width_mm*height_mm/120000))
    width=max(2,math.ceil(width_mm/resolution));height=max(2,math.ceil(height_mm/resolution));dx=width_mm/width;dy=height_mm/height
    mask=Image.new('1',(width,height));draw=ImageDraw.Draw(mask)
    contours=sorted(data['contours'],key=lambda c:abs(sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(c,c[1:]+c[:1]))),reverse=True)
    for contour in contours:
        area=sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(contour,contour[1:]+contour[:1]))
        draw.polygon([((x-left)*width/(right-left),(y-top)*height/(bottom-top)) for x,y in contour],fill=int(area>0))
    active=bytearray(bool(v) for v in mask.getdata())
    if not any(active):raise ValueError('No printable outline remained. Increase the model size or detail.')
    with Image.open(data['image']) as opened:
        original=opened.convert('RGBA');iw,ih=data['image_size']
        crop=original.crop((round(left*original.width/iw),round(top*original.height/ih),round(right*original.width/iw),round(bottom*original.height/ih)))
        background=Image.new('RGB',crop.size,settings['edge_color']);background.paste(crop,mask=crop.getchannel('A'))
    artwork=ImageEnhance.Contrast(ImageEnhance.Brightness(background.resize((width,height),Image.Resampling.LANCZOS)).enhance(settings['brightness'])).enhance(settings['contrast'])
    labels,palette,preview=palette_image(artwork,count,settings['palette'])
    edge=settings['edge_color'].upper()
    if edge not in palette and len(palette)>=count and not settings['palette']:
        labels,palette,preview=palette_image(artwork,count-1)
    if edge not in palette:palette.append(edge)
    edge_index=palette.index(edge)
    if settings['attachment']!='none':
        mask,labels=top_attachment(mask,labels,dx,dy,settings['attachment'],edge_index)
        width,height=mask.size
        active=bytearray(bool(v) for v in mask.getdata())
    thickness=settings['thickness_mm'];radius=0 if settings['edge_style']=='square' else min(settings['rounding_mm'],thickness*.45)
    # A flat underside supports bed adhesion; only the upper rim is beveled.
    depth=min(thickness*.8,max(settings['color_depth_mm'],radius+.1));base=thickness-depth
    seeds=set();points=set()
    for i,on in enumerate(active):
        if not on:continue
        x,y=i%width,i//width;corners=((x,y),(x+1,y),(x+1,y+1),(x,y+1));points.update(corners)
        exposed=(y==0 or not active[i-width],x+1==width or not active[i+1],y+1==height or not active[i+width],x==0 or not active[i-1])
        for j,on_edge in enumerate(exposed):
            if on_edge:seeds.update((corners[j],corners[(j+1)%4]))
    distances={p:0.0 for p in seeds};pending=[(0.0,p) for p in seeds];heapq.heapify(pending)
    while pending and radius:
        if event.is_set():raise Cancelled()
        distance,p=heapq.heappop(pending)
        if distance!=distances[p]:continue
        for ox,oy in ((-1,0),(1,0),(0,-1),(0,1),(-1,-1),(-1,1),(1,-1),(1,1)):
            q=(p[0]+ox,p[1]+oy);value=distance+math.hypot(ox*dx,oy*dy)
            if q in points and value<=radius and value<distances.get(q,float('inf')):
                distances[q]=value;heapq.heappush(pending,(value,q))
    def upper(x,y):
        distance=min(radius,distances.get((x,y),radius))
        rise=distance if settings['edge_style']=='chamfer' else math.sqrt(max(0,radius*radius-(radius-distance)**2))
        return thickness-radius+rise
    region=bytearray(labels)
    for i,on in enumerate(active):
        if not on:continue
        x,y=i%width,i//width
        if radius and min(distances.get(p,radius) for p in ((x,y),(x+1,y),(x+1,y+1),(x,y+1)))<radius:region[i]=edge_index
    parts=[]
    vertices,faces=slab(active,width,height,dx,dy,lambda x,y:0,lambda x,y:base,event)
    parts.append({'name':'Base and back '+edge,'color':edge,'vertices':vertices,'faces':faces})
    for index,color in enumerate(palette):
        colored=bytearray(bool(on and region[i]==index) for i,on in enumerate(active))
        if not any(colored):continue
        lift=0 if index==edge_index else settings['artwork_raise_mm']
        vertices,faces=slab(colored,width,height,dx,dy,lambda x,y:base,lambda x,y:upper(x,y)+lift,event)
        parts.append({'name':'Filament '+str(index+1)+' '+color,'color':color,'vertices':vertices,'faces':faces})
    if event.is_set():raise Cancelled()
    write_3mf(target,parts,palette,'Colored flat print');write_glb(target_dir/'Print-preview.glb',parts)
    (target_dir/'Geometry.stl').write_bytes(stl_bytes(parts))
    with __import__('zipfile').ZipFile(target_dir/'Separate-color-parts.zip','w',__import__('zipfile').ZIP_DEFLATED) as archive:
        for i,part in enumerate(parts):archive.writestr(f'{i+1:02d}-{part["color"][1:]}.stl',stl_bytes([part]))
    pixels=[tuple(int(palette[region[i]][c:c+2],16) for c in (1,3,5)) for i in range(width*height)];preview=Image.new('RGBA',(width,height));preview.putdata([(*pixels[i],255 if active[i] else 0) for i in range(width*height)]);preview.save(target_dir/'Print-colors.png')
    note='Solid color parts with filament numbers. Open the 3MF as a multipart model in Bambu Studio and match its colors to your filaments. STL has geometry only.'
    total_height=max(vertex[2] for part in parts for vertex in part['vertices'])
    x0,y0,x1,y1=mask.getbbox()
    report={'format_version':4,'requested_colors':count,'triangles':sum(len(p['faces']) for p in parts),'colors':palette,'parts':len(parts),'edge_color':edge,'dimensions_mm':[(x1-x0)*dx,(y1-y0)*dy,total_height],'resolution_mm':round(max(dx,dy),4),'color_depth_mm':round(depth,4),'artwork_raise_mm':settings['artwork_raise_mm'],'attachment':settings['attachment'],'note':note}
    cache.write_text(json.dumps(report,indent=2),encoding='utf-8')
    (target_dir/'Filament-plan.txt').write_text(note+'\n\n'+'\n'.join(f'{i+1}. {color}' for i,color in enumerate(palette))+'\nAll STL parts use the same origin. Import together and retain their positions.\n',encoding='utf-8')
    return {'path':str(target),'preview':str(target_dir/'Print-preview.glb'),'report':report,'format_note':note}

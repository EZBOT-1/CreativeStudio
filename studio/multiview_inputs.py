"""Prepare supplied views without inventing unseen sides of an object."""
from PIL import Image,ImageOps
from pathlib import Path
import uuid
ORDER=('front','left','back','right')

def detect_layout(path):
    """Conservative contact-sheet detection, not semantic angle recognition."""
    from PIL import ImageChops,ImageStat
    with Image.open(path) as source:
        im=ImageOps.exif_transpose(source).convert('RGBA');im.thumbnail((256,256))
        bg=Image.new('RGBA',im.size,'white');bg.alpha_composite(im);im=bg.convert('RGB')
        corners=[im.getpixel(p) for p in [(0,0),(im.width-1,0),(0,im.height-1),(im.width-1,im.height-1)]]
        color=tuple(sorted(c[i] for c in corners)[2] for i in range(3))
        diff=ImageChops.difference(im,Image.new('RGB',im.size,color));mask=diff.convert('L').point(lambda p:255 if p>28 else 0)
        w,h=im.size
        def occupied(box):return ImageStat.Stat(mask.crop(box)).mean[0]/255
        def gap(axis,fraction):
            n=w if axis==0 else h;c=round(n*fraction);r=max(1,round(n*.008))
            return occupied((max(0,c-r),0,min(w,c+r),h) if axis==0 else (0,max(0,c-r),w,min(h,c+r)))<.018
        for layout,cols,rows in [('row',4,1),('column',1,4),('grid',2,2)]:
            if not .4<(w/cols)/(h/rows)<2.5:continue
            if not all(gap(0,i/cols) for i in range(1,cols)) or not all(gap(1,i/rows) for i in range(1,rows)):continue
            cells=[occupied((round(c*w/cols),round(r*h/rows),round((c+1)*w/cols),round((r+1)*h/rows))) for r in range(rows) for c in range(cols)]
            if all(.04<v<.85 for v in cells):return layout
    return None

def split_views(path,folder,layout='auto'):
    if layout=='single':return None
    if layout=='auto':layout=detect_layout(path)
    if not layout:return None
    if layout not in {'row','column','grid'}:raise ValueError('Choose automatic, four columns, four rows or 2×2.')
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True);result={}
    with Image.open(path) as source:
        source=ImageOps.exif_transpose(source).convert('RGBA');w,h=source.size;cols,rows={'row':(4,1),'column':(1,4),'grid':(2,2)}[layout]
        for index,view in enumerate(ORDER):
            c,r=index%cols,index//cols;part=folder/(uuid.uuid4().hex+'-'+view+'.png')
            source.crop((round(c*w/cols),round(r*h/rows),round((c+1)*w/cols),round((r+1)*h/rows))).save(part);result[view]=part
    return result

def preview(path,maximum=None):
    import base64
    if maximum:
        import io
        with Image.open(path) as source:
            image=ImageOps.exif_transpose(source).convert('RGBA');image.thumbnail((maximum,maximum))
            output=io.BytesIO();image.save(output,format='PNG',compress_level=1);data=output.getvalue()
    else:data=Path(path).read_bytes()
    return {'name':Path(path).name,'url':'data:image/png;base64,'+base64.b64encode(data).decode()}

def compose(paths,folder):
    sheet=Image.new('RGB',(4096,1024),'white')
    for index,path in enumerate(paths):
        with Image.open(path) as source:
            source=ImageOps.exif_transpose(source).convert('RGBA');source.thumbnail((1024,1024));tile=Image.new('RGBA',(1024,1024),'white');tile.alpha_composite(source,((1024-source.width)//2,(1024-source.height)//2));sheet.paste(tile.convert('RGB'),(index*1024,0))
    path=Path(folder)/(uuid.uuid4().hex+'-views.png');path.parent.mkdir(parents=True,exist_ok=True);sheet.save(path);return path

def from_sheet(path,folder):
    paths=[];folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    with Image.open(path) as source:
        width,height=source.size;ratio=width/height
        for index in range(4):
            if .65<=ratio<=1.55:
                col,row=index%2,index//2;box=(round(col*width/2),round(row*height/2),round((col+1)*width/2),round((row+1)*height/2))
            elif ratio<.65:box=(0,round(index*height/4),width,round((index+1)*height/4))
            else:box=(round(index*width/4),0,round((index+1)*width/4),height)
            part=folder/(uuid.uuid4().hex+'.png');source.crop(box).save(part);paths.append(part)
    try:return compose(paths,folder)
    finally:
        for part in paths:part.unlink(missing_ok=True)

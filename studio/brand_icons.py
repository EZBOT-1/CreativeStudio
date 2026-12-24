"""Fixed Creative Studio badge variants; never decode arbitrary icon user input."""
from functools import lru_cache
from pathlib import Path
from io import BytesIO
import base64,re
from PIL import Image,ImageDraw
STYLES=('original','simple','solid')
DEFAULT_COLOR='#9b87ff'
HEX=re.compile(r'#[0-9a-fA-F]{6}')
SIZES=((16,16),(20,20),(24,24),(32,32),(40,40),(48,48),(64,64),(128,128),(256,256))
def validated(style,color):
    if style not in STYLES:raise ValueError('Choose Original, Simple, or Solid.')
    if not isinstance(color,str) or not HEX.fullmatch(color):raise ValueError('Choose a valid icon color.')
    return style,color.lower()
def selected(preferences):
    style=preferences.get('icon_style','original')
    color=preferences.get('accent',DEFAULT_COLOR) if style=='simple' else preferences.get('icon_color',DEFAULT_COLOR)
    return validated(style,color)
def ink(color):
    components=[int(color[i:i+2],16)/255 for i in (1,3,5)]
    linear=[v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in components]
    return '#101523' if sum(a*b for a,b in zip(linear,(.2126,.7152,.0722)))>.179 else '#f5f8ff'
def _points(*parts):return tuple((round(x*4),round(y*4)) for x,y in parts)
def _rounded_polygon(vertices,radius):
    # Smooth each convex corner without moving its straight sides. Supersample
    # the path, then LANCZOS downsample; the original colors remain exact.
    from math import hypot
    result=[]
    for i,current in enumerate(vertices):
        before=vertices[i-1];after=vertices[(i+1)%len(vertices)]
        def inset(other):
            length=hypot(other[0]-current[0],other[1]-current[1])
            fraction=min(radius/length,.45)
            return tuple(current[j]+(other[j]-current[j])*fraction for j in (0,1))
        a,b=inset(before),inset(after)
        for step in range(17):
            t=step/16
            result.append(tuple(round(4*((1-t)**2*a[j]+2*t*(1-t)*current[j]+t*t*b[j])) for j in (0,1)))
    return tuple(result)

@lru_cache(maxsize=24)
def raster(style,color):
    """Trace the recognizable rounded cube and central four-point sparkle."""
    style,color=validated(style,color)
    if style=='original':raise ValueError('Original uses the unchanged branded asset.')
    canvas=Image.new('RGBA',(1024,1024),(0,0,0,0));draw=ImageDraw.Draw(canvas)
    # The logo's source artwork is a rounded isometric cube in a rounded badge,
    # with the original four-point star at its center. Keep its defining geometry.
    rgb=color
    outline=_rounded_polygon(((128,35),(208,79),(208,177),(128,222),(48,177),(48,79)),24)
    if style=='solid':
        draw.rounded_rectangle((64,64,960,960),radius=272,fill=rgb)
        contrast=ink(rgb)
        left=_rounded_polygon(((128,46),(199,86),(199,170),(128,210),(57,170),(57,86)),20)
        draw.polygon(left,fill=contrast)
        # Neutral cutouts retain the original cube's three visible planes and star.
        stroke=rgb
        draw.line(_points((57,86),(128,126),(199,86)),fill=stroke,width=24,joint='curve')
        draw.line(_points((128,126),(128,210)),fill=stroke,width=24)
        star=rgb
    else:
        draw.line(outline+(outline[0],),fill=rgb,width=48,joint='curve')
        draw.line(_points((48,79),(128,126),(208,79)),fill=rgb,width=36,joint='curve')
        draw.line(_points((128,126),(128,222)),fill=rgb,width=36)
        star=rgb
    # Fixed, gently curved eight-point approximation of the original sparkle.
    sparkle=_points((128,82),(139,111),(169,122),(139,133),(128,163),(117,133),(87,122),(117,111))
    draw.polygon(sparkle,fill=star)
    if style=='solid':
        from PIL import ImageChops
        mask=Image.new('L',canvas.size,0)
        ImageDraw.Draw(mask).rounded_rectangle((64,64,960,960),radius=272,fill=255)
        canvas.putalpha(ImageChops.multiply(canvas.getchannel('A'),mask))
    return canvas.resize((256,256),Image.Resampling.LANCZOS)
@lru_cache(maxsize=24)
def encoded(style,color):
    image=raster(style,color)
    png=BytesIO();image.save(png,format='PNG')
    ico=BytesIO();image.save(ico,format='ICO',sizes=SIZES)
    return 'data:image/png;base64,'+base64.b64encode(png.getvalue()).decode('ascii'),ico.getvalue()
def preview(style,color):
    style,color=validated(style,color)
    return {'src':'assets/app-icon.png' if style=='original' else encoded(style,color)[0]}
def icon_source(preferences):
    style,color=selected(preferences)
    return preview(style,color)['src']
def ico_bytes(app,preferences):
    style,color=selected(preferences)
    if style=='original':
        p=Path(app)/'assets/app-icon.ico'
        if not p.is_file():raise ValueError('Original app icon unavailable.')
        return p.read_bytes()
    return encoded(style,color)[1]


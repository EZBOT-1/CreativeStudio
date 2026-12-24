"""Automatic opaque-color layer planning and image relief generation."""
import json,math,uuid
from pathlib import Path
from PIL import Image,ImageEnhance,ImageDraw
from flat_cutout import trace,options,foreground_mask,style_contours
from flat_print import palette_image
from manual_rig import find_blender
from job_control import run,Cancelled


def prepare_image(source,shape,event,folder):
    with Image.open(source) as opened:
        image=opened.convert('RGBA');image.thumbnail((768,768),Image.Resampling.LANCZOS)
    active=foreground_mask(image,shape,event)
    alpha=Image.frombytes('L',image.size,bytes(255 if v else 0 for v in active))
    box=alpha.getbbox()
    if not box:raise ValueError('No visible image outline remained. Adjust background sensitivity or choose Rectangle.')
    image=image.crop(box);alpha=alpha.crop(box);image.putalpha(alpha)
    path=folder/'outline.png';image.save(path)
    contours=trace(path,{'background':'alpha','tolerance':0},event)
    if shape['background']!='rectangle':
        contours=style_contours(contours,shape)
        clipped=Image.new('L',image.size);draw=ImageDraw.Draw(clipped)
        ordered=sorted(contours['contours'],key=lambda c:abs(sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(c,c[1:]+c[:1]))),reverse=True)
        for contour in ordered:
            area=sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(contour,contour[1:]+contour[:1]))
            draw.polygon([tuple(p) for p in contour],fill=255 if area>0 else 0)
        from PIL import ImageChops
        alpha=ImageChops.multiply(alpha,clipped);image.putalpha(alpha)
    return image,alpha,contours['contours']


def build(app,source,values,event,state):
    app=Path(app);values=values or {}
    width=float(values.get('width_mm',150));base=float(values.get('base_mm',1));layer=float(values.get('layer_mm',.2))
    colors=int(values.get('colors',4))
    if not all(math.isfinite(v) for v in (width,base,layer)) or not 10<=width<=1000 or not .4<=base<=10 or not .08<=layer<=.4:
        raise ValueError('Choose a width from 10 to 1000 mm, base from 0.4 to 10 mm and layers from 0.08 to 0.4 mm.')
    if colors not in {2,4,8,16}:raise ValueError('Choose 2, 4, 8 or 16 colors.')
    shape=options(values);per_color=int(values.get('layers_per_color',1));border=float(values.get('border_mm',1))
    silhouette=shape['background']!='rectangle'
    if silhouette:border=0
    if not 1<=per_color<=10 or not math.isfinite(border) or not 0<=border<=20 or 2*border>=width:
        raise ValueError('Use 1–10 layers per color and a border smaller than half the width.')
    requested_height=shape['height_mm']
    if not silhouette and shape['corner_style']!='original':border=max(border,min(shape['corner_mm'],width/4,(requested_height or width)/4))
    if requested_height and requested_height<=2*border:
        raise ValueError('Increase the height or reduce the border/corner size so the artwork has room.')
    base=math.ceil((base-1e-8)/layer)*layer
    step=layer*per_color
    blender=find_blender()
    if blender is None:raise ValueError('Install the shared Blender mesh runtime first.')
    folder=app/'generated/layered-prints'/uuid.uuid4().hex;folder.mkdir(parents=True)
    image,outline_alpha,base_contours=prepare_image(source,shape,event,folder)
    rgb=Image.new('RGB',image.size,'black');rgb.paste(image,mask=image.getchannel('A'))
    rgb=ImageEnhance.Contrast(ImageEnhance.Brightness(rgb).enhance(shape['brightness'])).enhance(shape['contrast'])
    labels_raw,palette_colors,preview=palette_image(rgb,colors,shape['palette'])
    quantized=Image.frombytes('P',rgb.size,labels_raw)
    quantized.putpalette(([int(c[i:i+2],16) for c in palette_colors for i in (1,3,5)]+[0]*768)[:768])
    palette=quantized.getpalette();visible=outline_alpha.tobytes();used=sorted({value for i,value in enumerate(quantized.tobytes()) if visible[i]>=128})
    order=sorted(used,key=lambda i:sum(palette[i*3+c]*weight for c,weight in enumerate((.2126,.7152,.0722))))
    if shape['palette']:order=used
    if values.get('invert') is True:order.reverse()
    ranks={index:rank for rank,index in enumerate(order)}
    labels=bytes(ranks.get(value,0) for value in quantized.tobytes())
    layers=[];plan=[]
    state.update(generation_stage='Planning color layers',message='Choosing the palette and automatic color-change heights...')
    for rank,index in enumerate(order):
        if event.is_set():raise Cancelled()
        color='#'+''.join(f'{v:02X}' for v in palette[index*3:index*3+3])
        z=0 if rank==0 else base+(rank-1)*step
        plan.append({'color':color,'start_mm':round(z,3),'end_mm':round(base+rank*step,3),
                     'first_layer':1 if rank==0 else round(z/layer)+1})
        if rank==0:continue
        alpha=Image.frombytes('L',image.size,bytes(255 if value>=rank and visible[i]>=128 else 0 for i,value in enumerate(labels)))
        masked=Image.new('RGBA',image.size,(255,255,255,0));masked.putalpha(alpha)
        path=folder/f'layer-{rank}.png';masked.save(path)
        try:outlines=trace(path,{'background':'alpha','tolerance':0},event)
        except ValueError as error:
            if 'too small' in str(error) or 'No solid outline' in str(error):continue
            raise
        layers.append({'contours':outlines['contours'],'color':color,'z_mm':z,'height_mm':step})
    request={'output':str((folder/'layered-color-print.glb').resolve()),'print_output':str((folder/'layered-print.3mf').resolve()),
             'width_mm':width,'base_mm':base,'base_color':plan[0]['color'],'layer_mm':layer,
             'image_size':image.size,'height_mm':shape['height_mm'],'border_mm':border,
             'corner_style':shape['corner_style'],'corner_mm':shape['corner_mm'],'layers':layers,
             'base_contours':base_contours if silhouette else None,
             'source_image':str(Path(source).resolve()),'settings':values}
    config=folder/'layered-print.json';config.write_text(json.dumps(request),encoding='utf-8')
    state.update(generation_stage='Building layered print',message='Creating solid color layers and the printable 3MF...',overall_percent=33)
    result=run([blender,'--background','--factory-startup','--disable-autoexec','--python',app/'blender_layered_relief.py','--',config],event,timeout=300)
    (folder/'build.log').write_text(result.stdout+'\n'+result.stderr,encoding='utf-8')
    output=Path(request['output'])
    if result.returncode or not output.is_file() or not Path(request['print_output']).is_file():
        raise RuntimeError('The layered print could not be created. '+(result.stderr or result.stdout)[-1000:])
    text='Filament colors and height changes (opaque layers)\nLayer height: '+str(layer)+' mm\n'+ '\n'.join(f"{i+1}. {row['color']} from {row['start_mm']:g} to {row['end_mm']:g} mm; starts at layer {row['first_layer']}" for i,row in enumerate(plan))
    text+='\n\nUse the 3MF color parts for multi-material printing. For manual changes, insert changes at these heights in your slicer and check its first-layer height. No printer G-code is generated. The preview does not simulate filament transmission.\n'
    (folder/'Color-change-plan.txt').write_text(text,encoding='utf-8')
    preview=preview.convert('RGBA');preview.putalpha(outline_alpha);preview.save(folder/'Print-colors.png')
    from mesh_output import record
    record(output,'Layered Color Print',app=app,reference=source)
    state.update(result=str(output),preview_model=str(output),print_source=str(output),overall_percent=100,filament_plan=text,
                 message='Layered print ready. Match the suggested colors to your filaments in the slicer.')
    return output

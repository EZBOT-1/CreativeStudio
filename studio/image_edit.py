"""Reference conditioning and bounded local image editing."""

import base64
import io
import re
from pathlib import Path
import time
import uuid

from PIL import Image, ImageOps, ImageStat, ImageChops


def open_edit_image(data):
    if len(data) > 100_000_000:
        raise ValueError('Choose an image smaller than 100 MB.')
    with Image.open(io.BytesIO(data)) as image:
        if image.width * image.height > 30_000_000:
            raise ValueError('Choose an image under 30 megapixels.')
        return ImageOps.exif_transpose(image).convert('RGBA')


def edit_png(data):
    prefix = 'data:image/png;base64,'
    if not isinstance(data, str) or not data.startswith(prefix) or len(data) > 140_000_000:
        raise ValueError('Could not read the edited PNG preview.')
    return open_edit_image(base64.b64decode(data[len(prefix):], validate=True))


def reference_edit_instruction(prompt, *, action='edit', selected=False):
    """Scope appearance-only requests to the existing subject, not the canvas."""
    text=prompt.strip()
    lower=text.lower()
    material=bool(re.search(r'\b(?:solid colou?r|single colou?r|one colou?r|uniform colou?r|matte|no reflections?|without reflections?|remove reflections?|reduce reflections?|recolou?r|(?:change|make|paint) (?:the |its )?(?:colou?r|paint|finish|material))\b',lower))
    geometry_or_scene=bool(re.search(r'\b(?:replace|new background|change (?:the )?background|remove (?:the )?background|add (?:a |an |the )?|different (?:shape|angle|camera)|change (?:the )?(?:shape|pose|angle)|rotate|move|crop|solid colou?r background|entire (?:image|canvas)|fill (?:the )?(?:canvas|image))\b',lower))
    preserve=action=='edit' and material and not geometry_or_scene
    prefix='Edit the supplied reference image. Keep all features that are not explicitly requested to change. '
    if preserve:
        prefix+='Modify the existing subject surface color or material only. Preserve the same silhouette, geometry, proportions, camera angle, distinctive parts, edge detail and background. Use soft diffuse shading to retain three-dimensional form; do not turn the subject or the entire image into a flat color swatch. '
        if re.search(r'\b(?:solid colou?r|single colou?r|one colou?r|uniform colou?r|matte|no reflections?|without reflections?)\b',lower):
            prefix+='Apply a consistent matte finish to the existing painted surfaces, keeping the recognizable details and separate parts intact. '
    if selected:prefix+='Limit the adjustment to the selected region. '
    return prefix+text,preserve


def check_preserved_edit(original, edited, selection=None):
    """Reject a collapsed color swatch when an appearance edit must retain detail."""
    size=(128,128)
    base=original.convert('RGBA').resize(size,Image.Resampling.LANCZOS)
    result=edited.convert('RGB').resize(size,Image.Resampling.LANCZOS)
    mask=base.getchannel('A').point(lambda a:255 if a>200 else 0)
    if selection is not None:
        from PIL import ImageChops
        mask=ImageChops.multiply(mask,selection.resize(size,Image.Resampling.BILINEAR).point(lambda a:255 if a>200 else 0))
    if not mask.getbbox() or mask.histogram()[255]<128:return
    before=max(ImageStat.Stat(base.convert('RGB'),mask).stddev)
    after=max(ImageStat.Stat(result,mask).stddev)
    if before>=12 and after<max(3.5,before*.055):
        raise ValueError('The model returned a nearly solid color instead of preserving the subject. The original is unchanged. Try a clearer instruction or a different editing model.')


def square_edit_input(original, selection, size, folder, filename, *, mark=False):
    fitted = ImageOps.contain(original, (size, size), Image.Resampling.LANCZOS)
    x, y = (size-fitted.width)//2, (size-fitted.height)//2
    box = x, y, x+fitted.width, y+fitted.height
    image = Image.new('RGB', (size, size), '#202020')
    image.paste(fitted, box, fitted.getchannel('A'))
    mask = selection.resize(fitted.size, Image.Resampling.BILINEAR)
    if mark:
        image.paste('#cf61ef', box, mask.point(lambda value: round(value*.50)))
    full_mask = Image.new('L', (size, size))
    full_mask.paste(mask, box)
    image.putalpha(ImageOps.invert(full_mask))
    target = Path(folder)/filename
    image.save(target)
    return box


def composite_selected(original, edited, selection, box, size, preserve=False):
    changed = edited.convert('RGBA').resize((size, size), Image.Resampling.LANCZOS).crop(box)
    changed = changed.resize(original.size, Image.Resampling.LANCZOS)
    if preserve:
        check_preserved_edit(original,changed,selection)
        changed.putalpha(original.getchannel('A'))
    return Image.composite(changed, original, selection.resize(original.size, Image.Resampling.BILINEAR))


def merge_background_result(original, output):
    """Preserve the source colors and existing transparency on both backend paths."""
    rgba=original.convert('RGBA')
    if output.size!=rgba.size or output.mode!='RGBA':
        raise ValueError('The background engine returned an invalid mask size or mode.')
    alpha=ImageChops.darker(rgba.getchannel('A'),output.getchannel('A'))
    if not alpha.getbbox():raise ValueError('The background engine returned an empty subject.')
    rgba.putalpha(alpha)
    return rgba


def remove_background(base, original, state, event, *, port=8188):
    import requests
    from comfy_progress import Progress, comfy_failure
    from job_control import Cancelled

    if type(port) is not int or not 1024<=port<=65535:raise ValueError('Invalid local image engine port.')
    token = 'studio-background-' + uuid.uuid4().hex
    prepared = base/'input'/(token+'.png')
    prepared.parent.mkdir(parents=True, exist_ok=True)
    original.save(prepared)
    endpoint = 'http://127.0.0.1:'+str(port)
    graph = {
        'source': {'class_type':'LoadImage','inputs':{'image':prepared.name}},
        'model': {'class_type':'LoadBackgroundRemovalModel','inputs':{'bg_removal_name':'birefnet.safetensors'}},
        'foreground': {'class_type':'RemoveBackground','inputs':{'image':['source',0],'bg_removal_model':['model',0]}},
        'mask': {'class_type':'InvertMask','inputs':{'mask':['foreground',0]}},
        'alpha': {'class_type':'JoinImageWithAlpha','inputs':{'image':['source',0],'alpha':['mask',0]}},
        'save': {'class_type':'SaveImage','inputs':{'filename_prefix':token,'images':['alpha',0]}},
    }
    progress = Progress(state,port)
    try:
        progress.set_graph(graph)
        response = requests.post(endpoint+'/prompt',json={'prompt':graph,'client_id':progress.client},timeout=30)
        if not response.ok:
            raise ValueError('The local image engine could not start background removal. Check its setup. '+response.text[:250])
        prompt_id = response.json()['prompt_id']
        state.update(port=port,prompt_id=prompt_id,message='Removing the background…',generation_stage='Removing background')
        deadline=time.monotonic()+240
        while time.monotonic()<deadline:
            if event.wait(.5):raise Cancelled()
            response=requests.get(endpoint+'/history/'+prompt_id,timeout=10)
            response.raise_for_status()
            result=response.json().get(prompt_id)
            if not result:continue
            if result.get('status',{}).get('status_str')=='error':raise RuntimeError(comfy_failure(result))
            rows=result.get('outputs',{}).get('save',{}).get('images',[])
            output_root=(base/'output').resolve()
            if rows:
                path=(output_root/rows[0].get('subfolder','')/rows[0]['filename']).resolve()
                if path.is_relative_to(output_root) and path.name.startswith(token):
                    with Image.open(path) as image:
                        output=image.convert('RGBA')
                    path.unlink(missing_ok=True)
                    return merge_background_result(original,output)
            raise ValueError('The background model returned no image.')
        raise TimeoutError('Background removal exceeded four minutes.')
    finally:
        progress.close()
        prepared.unlink(missing_ok=True)

def reference_nodes(graph, reference, resolution, vae):
    graph['studio-reference']={'class_type':'LoadImage','inputs':{'image':reference}}
    graph['studio-reference-size']={'class_type':'ImageScale','inputs':{
        'image':['studio-reference',0],'upscale_method':'lanczos','width':resolution,'height':resolution,'crop':'center'}}
    graph['studio-reference-latent']={'class_type':'VAEEncode','inputs':{'pixels':['studio-reference-size',0],'vae':vae}}
    return ['studio-reference-latent',0]


def sd_reference(graph, reference, resolution, masked=False):
    latent=reference_nodes(graph,reference,resolution,['1',2])
    if masked:
        graph['studio-reference-latent']={'class_type':'VAEEncodeForInpaint','inputs':{
            'pixels':['studio-reference',0],'mask':['studio-reference',1],'vae':['1',2],'grow_mask_by':4}}
    graph['5']['inputs'].update(latent_image=latent,denoise=.72)
    graph.pop('4',None)


def flux_reference(graph, reference, resolution, *, preserve=False, schema=None):
    guider=next(node['inputs'] for node in graph.values() if node['class_type']=='CFGGuider')
    vae=next(key for key,node in graph.items() if node['class_type']=='VAELoader')
    latent=reference_nodes(graph,reference,resolution,[vae,0])
    for channel in ('positive','negative'):
        key='studio-edit-'+channel
        graph[key]={'class_type':'ReferenceLatent','inputs':{'conditioning':guider[channel],'latent':latent}}
        guider[channel]=[key,0]

    if preserve and schema is not None and 'SplitSigmasDenoise' in schema:
        # Start from the source latent rather than an empty canvas. The low-sigma
        # portion of the existing model schedule keeps the source geometry.
        samplers=[node['inputs'] for node in graph.values() if node['class_type']=='SamplerCustomAdvanced']
        if len(samplers)==1:
            sampler=samplers[0]
            graph['studio-edit-preserve-sigmas']={'class_type':'SplitSigmasDenoise','inputs':{'sigmas':sampler['sigmas'],'denoise':0.72}}
            sampler.update(latent_image=latent,sigmas=['studio-edit-preserve-sigmas',1])

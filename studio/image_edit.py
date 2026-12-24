"""Reference conditioning and bounded local image editing."""

import base64
import io
from pathlib import Path
import time
import uuid

from PIL import Image, ImageOps


def open_edit_image(data):
    if len(data) > 35_000_000:
        raise ValueError('Choose an image smaller than 35 MB.')
    with Image.open(io.BytesIO(data)) as image:
        if image.width * image.height > 30_000_000:
            raise ValueError('Choose an image under 30 megapixels.')
        return ImageOps.exif_transpose(image).convert('RGBA')


def edit_png(data):
    prefix = 'data:image/png;base64,'
    if not isinstance(data, str) or not data.startswith(prefix) or len(data) > 47_000_000:
        raise ValueError('Could not read the edited PNG preview.')
    return open_edit_image(base64.b64decode(data[len(prefix):], validate=True))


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


def composite_selected(original, edited, selection, box, size):
    changed = edited.resize((size, size), Image.Resampling.LANCZOS).crop(box)
    changed = changed.resize(original.size, Image.Resampling.LANCZOS)
    return Image.composite(changed, original, selection.resize(original.size, Image.Resampling.BILINEAR))


def remove_background(base, original, state, event):
    import requests
    from comfy_progress import Progress, comfy_failure
    from job_control import Cancelled

    token = 'studio-background-' + uuid.uuid4().hex
    prepared = base/'input'/(token+'.png')
    prepared.parent.mkdir(parents=True, exist_ok=True)
    original.save(prepared)
    endpoint = 'http://127.0.0.1:8188'
    graph = {
        'source': {'class_type':'LoadImage','inputs':{'image':prepared.name}},
        'model': {'class_type':'LoadBackgroundRemovalModel','inputs':{'bg_removal_name':'birefnet.safetensors'}},
        'foreground': {'class_type':'RemoveBackground','inputs':{'image':['source',0],'bg_removal_model':['model',0]}},
        'mask': {'class_type':'InvertMask','inputs':{'mask':['foreground',0]}},
        'alpha': {'class_type':'JoinImageWithAlpha','inputs':{'image':['source',0],'alpha':['mask',0]}},
        'save': {'class_type':'SaveImage','inputs':{'filename_prefix':token,'images':['alpha',0]}},
    }
    progress = Progress(state,8188)
    try:
        progress.set_graph(graph)
        response = requests.post(endpoint+'/prompt',json={'prompt':graph,'client_id':progress.client},timeout=30)
        if not response.ok:
            raise ValueError('The local image engine could not start background removal. Check its setup. '+response.text[:250])
        prompt_id = response.json()['prompt_id']
        state.update(port=8188,prompt_id=prompt_id,message='Removing the background…',generation_stage='Removing background')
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
                    return output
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


def flux_reference(graph, reference, resolution):
    guider=next(node['inputs'] for node in graph.values() if node['class_type']=='CFGGuider')
    vae=next(key for key,node in graph.items() if node['class_type']=='VAELoader')
    latent=reference_nodes(graph,reference,resolution,[vae,0])
    for channel in ('positive','negative'):
        key='studio-edit-'+channel
        graph[key]={'class_type':'ReferenceLatent','inputs':{'conditioning':guider[channel],'latent':latent}}
        guider[channel]=[key,0]

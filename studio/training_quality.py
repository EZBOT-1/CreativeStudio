"""Offline image QA metrics and reversible review candidates for Training Studio."""
import base64
from hashlib import sha256
from io import BytesIO
import threading

from job_control import Cancelled
from training_datasets import _directory,_entry,_json_write,_read
from training_diffusers_lora import _json

_LOCK=threading.Lock()


def measure_png(path,expected_digest):
    from PIL import Image, ImageStat
    data=_read(path,76_000_000)
    if sha256(data).hexdigest()!=expected_digest:
        raise ValueError('The managed PNG changed since import.')
    with Image.open(BytesIO(data),formats=['PNG']) as image:
        if getattr(image,'n_frames',1)!=1 or image.width*image.height>25_000_000:
            raise ValueError('Image exceeds managed limits.')
        width,height=image.size
        tiny=image.convert('RGB').resize((64,64),Image.Resampling.LANCZOS)
    with tiny:
        rgb=[round(value,2) for value in ImageStat.Stat(tiny).mean]
        with tiny.convert('L') as gray:
            pixels=list(gray.tobytes())
            hist=gray.histogram()
            mean=ImageStat.Stat(gray).mean[0]
            spread=ImageStat.Stat(gray).stddev[0]
            edge=0
            for y in range(1,63):
                i=y*64
                for x in range(1,63):
                    j=i+x
                    edge+=abs(4*pixels[j]-pixels[j-1]-pixels[j+1]-pixels[j-64]-pixels[j+64])
            edge/=62**2
            with gray.resize((9,8),Image.Resampling.BILINEAR) as dh:
                small=list(dh.tobytes())
        profile=0
        for y in range(8):
            for x in range(8):
                profile=(profile<<1)|int(small[y*9+x]>small[y*9+x+1])
    flags=[]
    if min(width,height)<384:
        flags.append('small-short-edge')
    if max(width,height)/min(width,height)>2.5:
        flags.append('wide-aspect-ratio')
    if mean<26 or mean>229:
        flags.append('extreme-mean-brightness')
    if spread<14:
        flags.append('low-contrast')
    if spread>=14 and edge<4:
        flags.append('low-edge-detail')
    clipping=100*(sum(hist[:6])+sum(hist[250:]))/4096
    return {'width':width,'height':height,'aspect_ratio':round(width/height,4),
            'brightness_0_255':round(mean,2),'contrast_stddev':round(spread,2),
            'edge_detail_0_1020':round(edge,2),'clipped_thumbnail_pct':round(clipping,2),
            'mean_rgb':rgb,'dhash64':f'{profile:016x}','heuristic_flags':flags}


def candidates(records,stop=None):
    pairs=[]
    for i,left in enumerate(records):
        if stop and stop.is_set():
            raise Cancelled('Dataset review canceled.')
        if left.get('error') or left['contrast_stddev']<14:
            continue
        rank=[]
        a=int(left['dhash64'],16)
        for right in records[i+1:]:
            if right.get('error') or right['contrast_stddev']<14:
                continue
            if (abs(left['aspect_ratio']-right['aspect_ratio']) > max(.05,left['aspect_ratio']*.08)
                    or max(abs(x-y) for x,y in zip(left['mean_rgb'],right['mean_rgb']))>18):
                continue
            distance=(a^int(right['dhash64'],16)).bit_count()
            if distance<=4:
                rank.append((distance,right['id']))
        for distance,right in sorted(rank)[:3]:
            if len(pairs)>=256:
                return pairs,True
            pairs.append({'left':left['id'],'right':right,'dhash_hamming_0_64':distance})
    return pairs,False


def review_dataset(store,dataset_id,event=None,progress=None):
    project=store.load(dataset_id)
    source=_directory(store._project_path(dataset_id)/'images')
    rows=[]
    for index,row in enumerate(project['images'],1):
        if event and event.is_set():
            raise Cancelled('Dataset review canceled.')
        record={'id':row['id'],'asset_sha256':row['asset_sha256']}
        try:
            record.update(measure_png(source/(row['id']+'.png'),row['asset_sha256']))
            if (record['width'],record['height'])!=(row['width'],row['height']):
                record['error']='Dimensions did not match import manifest.'
        except (OSError,ValueError,OverflowError,SyntaxError):
            record['error']='Managed image unreadable or changed; reimport it if needed.'
        rows.append(record)
        if progress:
            progress(index,len(project['images']))
    pairs,truncated=candidates(rows,event)
    return {'schema':1,'dataset_id':dataset_id,'rows':rows,'near_duplicate_candidates':pairs,
            'pair_list_truncated':truncated,
            'method':{'thumbnail':'64×64 luma/color features and 9×8 difference hash',
                      'brightness':'Mean luma 0–255; candidate below 26/above 229.',
                      'contrast':'Luma standard deviation; low-contrast candidate below 14.',
                      'edges':'Mean absolute 4-neighbor Laplacian on thumbnail; low-edge candidate below 4 when contrast is sufficient.',
                      'resolution':'Shorter edge below 384 px or width/height ratio greater than 2.5 in either direction.',
                      'duplicates':'dHash Hamming distance ≤4/64 plus similar color and aspect; flat images skipped.'}}


class TrainingQualityApi:
    """Desktop QC queue and user-only explicit dataset exclusions."""

    def training_dataset_quality_status(self,dataset_id):
        store=self._training_store()
        data=store.load(dataset_id)
        target=store._project_path(dataset_id)/'quality.json'
        queue=self._training_task_queue
        with queue.condition:
            active=next((row for row in queue.records if row['key']=='training-quality' and
                         row['state'].get('dataset_id')==dataset_id and row['status'] in ('queued','running')),None)
        resp={'busy':bool(active),'report':None}
        try:
            report=_json(target)
            check={row['id']:row['asset_sha256'] for row in report['rows']}
            if report.get('schema')==1 and report.get('dataset_id')==dataset_id and check=={
                    row['id']:row['asset_sha256'] for row in data['images']}:
                resp['report']=report
        except (OSError,ValueError,TypeError,KeyError):
            pass
        return resp

    def training_dataset_quality_scan(self,dataset_id,approved=False):
        if approved is not True:
            raise PermissionError('Approve a local CPU inspection of the managed dataset first.')
        with _LOCK:
            if self.training_dataset_quality_status(dataset_id)['busy']:
                raise ValueError('Dataset review is already in Tasks.')
            store=self._training_store()
            event=threading.Event()
            state={'generation_stage':'Inspecting managed PNGs','dataset_id':dataset_id}
            def scan():
                def progress(i,n):
                    state.update(overall_percent=round(90*i/max(1,n)),message=f'Checked {i} of {n} images.')
                report=review_dataset(store,dataset_id,event,progress)
                if event.is_set():
                    raise Cancelled('Dataset review canceled.')
                _json_write(store._project_path(dataset_id)/'quality.json',report)
                state.update(message='Local review saved. No source images were removed.')
            return {'task_id':self._training_task_queue.submit('training-quality','Training dataset review',
                         scan,state,event,resource='cpu')}

    def training_dataset_quality_cancel(self,dataset_id):
        queue=self._training_task_queue
        with queue.condition:
            job=next((row for row in queue.records if row['key']=='training-quality' and
                      row['state'].get('dataset_id')==dataset_id and row['status'] in ('queued','running')),None)
            if job:
                job['event'].set()
        return 'Cancellation requested.' if job else 'No review is active for this dataset.'

    def training_dataset_quality_thumbnail(self,dataset_id,image_id):
        from PIL import Image
        store=self._training_store()
        project=store.load(dataset_id)
        row=next((item for item in project['images'] if item['id']==image_id),None)
        if row is None:
            raise ValueError('Image is not in this managed dataset.')
        location=_directory(store._project_path(dataset_id)/'images')
        data=_read(location/(row['id']+'.png'),76_000_000)
        if sha256(data).hexdigest()!=row['asset_sha256']:
            raise ValueError('The managed image changed since import.')
        with Image.open(BytesIO(data),formats=['PNG']) as source:
            if getattr(source,'n_frames',1)!=1 or source.size!=(row['width'],row['height']):
                raise ValueError('The managed preview dimensions changed.')
            source.thumbnail((240,240),Image.Resampling.LANCZOS)
            preview=source.convert('RGB')
            try:
                with BytesIO() as encoded:
                    preview.save(encoded,'PNG')
                    return 'data:image/png;base64,'+base64.b64encode(encoded.getvalue()).decode('ascii')
            finally:
                preview.close()

    def training_dataset_exclude(self,dataset_id,image_id,excluded):
        from training_studio_api import _SESSION_LOCK
        with _SESSION_LOCK:
            return self._training_store().set_exclusion(dataset_id,image_id,excluded)


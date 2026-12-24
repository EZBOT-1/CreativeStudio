"""Private PCM WAV voice dataset preparation only; does not clone voices or train."""
from datetime import datetime,timezone
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import json
import math
import subprocess
import re
import shutil
import tempfile
import threading
import time
import uuid
import wave

from training_datasets import _directory,_entry,_read,_json_write

_MAX_FILE=64*1024**2
_MAX_TOTAL=512*1024**2
_MAX_INPUTS=100
_ID=re.compile(r'[a-f0-9]{32}\Z')
_HASH=re.compile(r'[a-f0-9]{64}\Z')
_LOCK=threading.Lock()
DECLARATIONS={'own-voice':'I own this recording and this is my voice.',
              'granted-permission':'I have permission from the speaker and rights to use this recording.',
              'synthetic-owned':'I own this synthetic voice recording and its permitted training rights.'}


def _wav(path):
    data=_read(path,_MAX_FILE)
    try:
        with wave.open(BytesIO(data),'rb') as audio:
            channels=audio.getnchannels();rate=audio.getframerate();width=audio.getsampwidth();frames=audio.getnframes()
            if (audio.getcomptype()!='NONE' or channels not in (1,2) or not 8000<=rate<=96000
                    or not 1<=width<=4 or not 0.25<=frames/rate<=180):
                raise ValueError('Use uncompressed PCM WAV, 0.25–180 seconds, mono/stereo, 8–96 kHz.')
            pcm=audio.readframes(frames)
            if len(pcm)!=channels*frames*width:
                raise ValueError('WAV data is incomplete.')
    except (wave.Error,EOFError,ZeroDivisionError) as exc:
        raise ValueError('Invalid or unsupported PCM WAV data.') from exc
    digest=sha256(f'{channels}:{rate}:{width}:'.encode())
    digest.update(pcm)
    return {'stream_sha256':digest.hexdigest(),'channels':channels,'sample_rate_hz':rate,
            'sample_width_bits':width*8,'duration_seconds':round(frames/rate,4),'frames':frames},pcm


def _digest_file(path):
    return sha256(_read(path,_MAX_FILE)).hexdigest()


class VoiceDatasets:
    def __init__(self,root):
        parent=_directory(root.parent)
        self.root=parent/root.name
        self.root.mkdir(exist_ok=True)
        self.root=_directory(self.root)

    def _path(self,ident):
        if not isinstance(ident,str) or not _ID.fullmatch(ident):
            raise ValueError('Invalid private WAV dataset ID.')
        return _directory(self.root/ident)

    def create(self,name,files):
        if not isinstance(name,str) or not name.strip() or len(name.strip())>80 or any(ord(c)<32 for c in name):
            raise ValueError('Choose a dataset label of 1–80 characters.')
        if not isinstance(files,list) or not 1<=len(files)<=_MAX_INPUTS:
            raise ValueError('Choose up to 100 approved local PCM WAV files.')
        ident=uuid.uuid4().hex
        staging=Path(tempfile.mkdtemp(prefix='.ingest-',dir=self.root))
        try:
            audio=staging/'audio'
            audio.mkdir()
            rows=[]; skipped=[]; seen=set(); total=0
            for entry in files:
                path,basis=entry
                if basis not in DECLARATIONS:
                    raise ValueError('Set an explicit consent declaration for each recording.')
                try:
                    source=_directory(Path(path).parent)/Path(path).name
                    if source.suffix.lower()!='.wav' or source.is_relative_to(self.root):
                        raise ValueError('Choose local WAV source outside this store.')
                    info,pcm=_wav(source)
                except (OSError,ValueError):
                    skipped.append({'file':Path(path).name,'reason':'Invalid, linked, truncated or out-of-range PCM WAV.'})
                    continue
                digest=info['stream_sha256']
                if digest in seen:
                    skipped.append({'file':source.name,'reason':'Duplicate PCM audio content.'})
                    continue
                filename=digest+'.wav'
                target=audio/filename
                if total+len(pcm)+44>_MAX_TOTAL:
                    raise ValueError('Managed audio exceeds the 512 MiB dataset limit.')
                with wave.open(str(target),'wb') as writer:
                    writer.setnchannels(info['channels']);writer.setframerate(info['sample_rate_hz'])
                    writer.setsampwidth(info['sample_width_bits']//8);writer.writeframes(pcm)
                size=target.stat().st_size;total+=size;seen.add(digest)
                rows.append({'file_name':filename,'source_label':source.name,'bytes':size,'sha256':_digest_file(target),
                             'consent_basis':basis,'user_declared_at':datetime.now(timezone.utc).isoformat(timespec='seconds'),**info})
            if not rows:
                raise ValueError('No approved valid PCM WAV files were found.')
            record={'schema':1,'id':ident,'kind':'private-voice-pcm-preparation','name':name.strip(),
                    'rows':rows,'skipped':skipped,'count':len(rows),'bytes':total}
            _json_write(staging/'manifest.json',record)
            staging.rename(self.root/ident)
            return record
        finally:
            if staging.is_dir():
                shutil.rmtree(staging)

    def load(self,ident):
        path=self._path(ident)
        dataset=json.loads(_read(path/'manifest.json',1024*1024))
        if (not isinstance(dataset,dict) or dataset.get('id')!=ident or dataset.get('schema')!=1
                or dataset.get('kind')!='private-voice-pcm-preparation'):
            raise ValueError('Invalid private PCM dataset manifest.')
        if not isinstance(dataset.get('rows'),list) or not 1<=len(dataset['rows'])<=_MAX_INPUTS:
            raise ValueError('Invalid prepared WAV dataset.')
        for row in dataset['rows']:
            h=row.get('stream_sha256')
            if (not isinstance(h,str) or not _HASH.fullmatch(h) or row.get('file_name')!=h+'.wav'
                    or row.get('consent_basis') not in DECLARATIONS):
                raise ValueError('Invalid saved WAV record.')
            path=_directory(self._path(ident)/'audio')/row['file_name']
            if _entry(path).st_size!=row.get('bytes'):
                raise ValueError('Managed WAV size changed.')
        return dataset

    def list(self):
        result=[]
        for path in self.root.iterdir():
            if _ID.fullmatch(path.name):
                try:
                    d=self.load(path.name)
                    result.append({k:d[k] for k in ('id','name','count','bytes','kind')})
                except (OSError,ValueError,TypeError,KeyError,AttributeError):
                    continue
        return sorted(result,key=lambda x:x['name'].casefold())

    def export(self,ident,parent):
        d=self.load(ident);source=_directory(self._path(ident)/'audio')
        dest=_directory(parent)
        if dest.is_relative_to(self.root):
            raise ValueError('Choose an export directory outside the private voice store.')
        tmp=Path(tempfile.mkdtemp(prefix='.voice-',dir=dest))
        try:
            target=tmp/'audio'
            target.mkdir()
            rows=[]
            for row in d['rows']:
                data=_read(source/row['file_name'],_MAX_FILE)
                if sha256(data).hexdigest()!=row['sha256']:
                    raise ValueError('A stored WAV no longer matches its prepared checksum.')
                with (target/row['file_name']).open('xb') as out:
                    out.write(data)
                rows.append({key:row[key] for key in ('file_name','sample_rate_hz','sample_width_bits','channels',
                                                       'duration_seconds','bytes','sha256','consent_basis')})
            _json_write(tmp/'manifest.json',{'kind':'generic-local-voice-pcm-export','files':rows,
                         'consent_note':'Declarations supplied by the user; not independent consent verification.'})
            final=dest/('voice-pcm-'+ident[:8]+'-'+uuid.uuid4().hex[:8]); tmp.rename(final)
            return {'path':str(final),'count':len(rows)}
        finally:
            if tmp.is_dir():
                shutil.rmtree(tmp)


def _native_wav_selection():
    import webview
    if not webview.windows:
        raise ValueError('Open Creative Studio desktop to choose local WAV files.')
    return webview.windows[0].create_file_dialog(webview.FileDialog.OPEN,allow_multiple=True,file_types=('PCM WAV recordings (*.wav)',))


def find_wangp_probe(app):
    """Never search PATH or run an arbitrary browser-supplied executable."""
    runtime=Path(app).parent/'Runtimes'/'wangp'
    try:
        home=_directory(runtime)
    except (OSError,ValueError):
        return None
    for child in sorted(home.iterdir(),key=lambda p:p.name):
        if not re.fullmatch(r'WanGP-[a-f0-9]{40}',child.name):
            continue
        try:
            probe=_directory(child/'ffmpeg_bins')/'ffprobe.exe'
            if _entry(probe).st_size>100_000:
                return probe
        except (OSError,ValueError):
            continue
    return None


def inspect_local_video(probe,path):
    src=_directory(Path(path).parent)/Path(path).name
    size=_entry(src).st_size
    if src.suffix.lower() not in ('.mp4','.mov') or size>512*1024**2:
        raise ValueError('Only local MP4/MOV clips up to 512 MiB are supported.')
    # Pin the demuxer and disable external MOV data references, protocols,
    # XML/subtitle parsing and arbitrary input selection from the page.
    cmd=[str(probe),'-hide_banner','-v','error','-protocol_whitelist','file',
         '-f','mov','-enable_drefs','0','-use_absolute_path','0','-probesize','4194304',
         '-analyzeduration','5000000','-select_streams','v:0','-show_entries',
         'format=duration:stream=codec_name,width,height,avg_frame_rate','-of','json','-i',str(src)]
    with tempfile.TemporaryFile() as out:
        completed=subprocess.run(cmd,stdin=subprocess.DEVNULL,stdout=out,stderr=subprocess.DEVNULL,
                                 timeout=8, creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if completed.returncode or out.tell()>64*1024:
            raise ValueError('No bounded video metadata was available.')
        out.seek(0)
        parsed=json.loads(out.read(64*1024))
    stream,=parsed.get('streams',[])
    width,height=stream.get('width'),stream.get('height')
    duration=float(parsed.get('format',{}).get('duration',0))
    if type(width) is not int or type(height) is not int or not (0<width<=8192 and 0<height<=8192):
        raise ValueError('Invalid video dimensions.')
    if not math.isfinite(duration) or not 0<duration<=3600:
        raise ValueError('Invalid or out-of-range clip duration.')
    fps=None
    r=stream.get('avg_frame_rate','')
    if isinstance(r,str) and re.fullmatch(r'[0-9]{1,10}/[0-9]{1,10}',r):
        n,d=map(int,r.split('/'))
        if d and 0<n/d<=240:
            fps=round(n/d,3)
    return {'file':src.name,'bytes':size,'width':width,'height':height,'duration_seconds':round(duration,3),
            'avg_fps':fps,'codec':str(stream.get('codec_name','unknown'))[:24]}


class MediaTrainingApi:
    """Only user-picked audio paths, with per-file consent after native choice."""

    def _training_voice_store(self):
        return VoiceDatasets(self._training_run_home()/'VoiceDatasets')

    def training_media_status(self):
        video=bool(find_wangp_probe(self._training_app_directory))
        return {'voice_prepare':True,'voice_train':False,'video_prepare':video,'video_train':False,
                'voice_note':'Local PCM WAV preparation only. No voice clone or trainer is integrated.',
                'video_note':('A managed ffprobe is available for local MP4/MOV metadata review only. No video training, media copy, or conversion.'
                              if video else 'Video review needs the supported WanGP ffprobe runtime. No compatible video trainer is verified.'),
                'declarations':dict(DECLARATIONS)}

    def training_media_video_review(self,approved=False):
        if approved is not True:
            raise PermissionError('Approve reading basic properties of your selected local MP4/MOV clips.')
        probe=find_wangp_probe(self._training_app_directory)
        if probe is None:
            raise ValueError('No supported managed ffprobe executable was detected.')
        import webview
        if not webview.windows:
            raise ValueError('Open Creative Studio desktop to choose video files.')
        selected=webview.windows[0].create_file_dialog(webview.FileDialog.OPEN,allow_multiple=True,
                    file_types=('Local MP4 and MOV videos (*.mp4;*.mov)',))
        if not selected:
            return []
        if len(selected)>4:
            raise ValueError('Choose at most four clips per review.')
        result=[]
        for filename in selected:
            try:
                result.append(inspect_local_video(probe,Path(filename)))
            except (OSError,ValueError,TypeError,subprocess.TimeoutExpired):
                result.append({'file':Path(filename).name,'issue':'Unsupported or invalid clip, or bounded probe timed out.'})
        return result

    def training_media_choose_voice(self):
        selected=_native_wav_selection()
        if not selected:
            return None
        if len(selected)>_MAX_INPUTS:
            raise ValueError('Select at most 100 WAV files in a batch.')
        files={}
        for raw in selected:
            path=Path(raw)
            source=_directory(path.parent)/path.name
            stat=_entry(source)
            if source.suffix.lower()!='.wav' or stat.st_size>_MAX_FILE:
                raise ValueError('Choose only local PCM WAV files up to 64 MiB each.')
            files[uuid.uuid4().hex]=(source,(stat.st_dev,stat.st_ino,stat.st_size,stat.st_mtime_ns))
        with _LOCK:
            key=uuid.uuid4().hex
            self._training_media_pending=(key,time.monotonic(),files)
        return {'token':key,'files':[{'id':ident,'name':path.name,'bytes':path.stat().st_size} for ident,(path,_) in files.items()]}

    def training_media_import_voice(self,token,name,declarations,approved=False):
        if approved is not True:
            raise PermissionError('Approve preparation of the specifically declared recordings.')
        if not isinstance(declarations,dict) or not declarations:
            raise ValueError('Choose a consent declaration for each included file.')
        with _LOCK:
            pending=getattr(self,'_training_media_pending',None)
            if not pending or token!=pending[0] or time.monotonic()-pending[1]>900:
                raise ValueError('Select local PCM WAV media again.')
            self._training_media_pending=None
        if any(key not in pending[2] or not isinstance(value,str) or value not in DECLARATIONS for key,value in declarations.items()):
            raise ValueError('Unknown file or missing consent declaration.')
        chosen=[]
        for key,value in declarations.items():
            path,identity=pending[2][key]
            now=_entry(path)
            if (now.st_dev,now.st_ino,now.st_size,now.st_mtime_ns)!=identity:
                raise ValueError('A recording changed since selection; choose it and review its consent again.')
            chosen.append((path,value))
        return self._training_voice_store().create(name,chosen)

    def training_media_voice_list(self):
        return self._training_voice_store().list()

    def training_media_voice_open(self,ident):
        return self._training_voice_store().load(ident)

    def training_media_voice_export(self,ident):
        from training_studio_api import _choose_folder
        destination=_choose_folder()
        return self._training_voice_store().export(ident,destination) if destination else None


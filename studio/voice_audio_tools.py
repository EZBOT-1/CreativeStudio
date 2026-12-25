"""Bounded, offline audio handling for Voice Studio. No synthesis or network calls.

All source paths enter through native file dialogs or the trusted generated-result
boundary. Browser code receives opaque tokens, never a writable local path. Edits
produce new files, voice profiles have independent immutable reference copies.
"""
from pathlib import Path
from contextlib import contextmanager
from array import array
import audioop
import json
import math
import os
import re
import shutil
import stat
import threading
import uuid
import wave

from job_control import run, Cancelled

EXTENSIONS={'.wav','.mp3','.flac','.ogg','.m4a'}
CODECS={'wav':['-c:a','pcm_s16le'],'mp3':['-c:a','libmp3lame','-q:a','2'],
        'flac':['-c:a','flac'],'ogg':['-c:a','libvorbis','-q:a','5']}
FORMATS='wav,mp3,flac,ogg,mov,mp4,m4a,3gp,3g2,mj2'
LIMIT_BYTES=1024*1024**2
LIMIT_SECONDS=3600
MAX_CLIPS=1000
UID=re.compile(r'^[a-f0-9]{32}$')
EPS=1e-9


def _local(path,extensions=EXTENSIONS):
    if not isinstance(path,(str,Path)):
        raise ValueError('Choose a local audio file.')
    path=Path(path)
    if not path.is_absolute() or str(path).startswith(('\\\\','//')) or path.suffix.lower() not in extensions:
        raise ValueError('Choose a local WAV, MP3, FLAC, OGG or M4A recording.')
    try:
        stamp=path.lstat()
        if (not stat.S_ISREG(stamp.st_mode) or getattr(stamp,'st_file_attributes',0)&0x400 or
            path.resolve(strict=True)!=path or not 0<stamp.st_size<=LIMIT_BYTES):
            raise ValueError('Choose a regular local audio file no larger than 1 GiB.')
    except OSError as exc:
        raise ValueError('Audio file not available.') from exc
    return path


def _number(value,lo,hi,name):
    if type(value) not in (int,float) or not math.isfinite(value) or not lo<=value<=hi:
        raise ValueError('Check '+name+'.')
    return float(value)


def _rate(value):
    if value in (None,'auto','native'):return None
    if type(value) is not int or value not in (8000,16000,22050,24000,32000,44100,48000):
        raise ValueError('Choose native, 8, 16, 22.05, 24, 32, 44.1 or 48 kHz.')
    return value


def _format(value):
    if not isinstance(value,str) or value not in CODECS:raise ValueError('Choose WAV, MP3, FLAC or OGG.')
    return value


def _db(value):
    return round(20*math.log10(max(EPS,value/32768)),2)


def inspect_wav(path):
    """Analyze a PCM16 decoded WAV without loading its full audio into RAM."""
    with wave.open(str(path),'rb') as audio:
        rate=audio.getframerate();channels=audio.getnchannels();frames=audio.getnframes()
        if audio.getsampwidth()!=2 or channels not in (1,2) or not frames or rate<8000 or rate>96000 or frames/rate>LIMIT_SECONDS+.01:
            raise ValueError('Choose nonempty mono or stereo audio under one hour (8–96 kHz).')
        bucket=max(1,math.ceil(frames/512))
        bins=[];peak=clipped=silent_windows=windows=sample_count=0;energy=0
        # Each waveform bin is processed in 20-ms windows for the silence estimate.
        while True:
            chunk=audio.readframes(bucket)
            if not chunk:break
            samples=array('h');samples.frombytes(chunk)
            if os.sys.byteorder!='little':samples.byteswap()
            clipped+=samples.count(32767)+samples.count(-32768)
            minimum,maximum=audioop.minmax(chunk,2);bins.append([round(minimum/32768,5),round(maximum/32768,5)])
            peak=max(peak,abs(minimum),abs(maximum));rms=audioop.rms(chunk,2);count=len(samples);sample_count+=count;energy+=rms*rms*count
            width=max(2,round(rate*.02)*channels*2)
            for offset in range(0,len(chunk),width):
                window=chunk[offset:offset+width];windows+=len(window);silent_windows+=len(window) if audioop.rms(window,2)<=33 else 0
        return {'sample_rate':rate,'channels':channels,'duration':round(frames/rate,6),
                'peak_dbfs':_db(peak),'rms_dbfs':_db(math.sqrt(energy/sample_count)),
                'clipped_samples':clipped,'silent_fraction':round(silent_windows/max(1,windows),4),
                'waveform':bins,'analysis_note':'Measured on PCM16 decoded audio; near-silence is 20 ms RMS ≤ −60 dBFS. Native source rate is preserved unless a new rate is requested.'}


class VoiceAudioTools:
    def __init__(self,app,ffmpeg=None):
        self.app=Path(app).resolve();self.cache=self.app/'generated'/'voice-audio';self.library=self.app/'generated'/'voice-profiles'
        self.explicit_ffmpeg=Path(ffmpeg) if ffmpeg else None
        self._records={};self._generated={};self._lock=threading.RLock();self._operation=threading.Lock();self._event=threading.Event()

    def ffmpeg(self):
        candidates=[self.explicit_ffmpeg,Path(shutil.which('ffmpeg') or '/missing'),
            *self.app.parent.glob('Runtimes/video-editor/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg*.exe')]
        path=next((p for p in candidates if p and p.is_file()),None)
        if path is None:raise ValueError('FFmpeg is not installed. Install the existing Video Editor runtime in Settings; then retry.')
        return path

    @contextmanager
    def _job(self):
        if not self._operation.acquire(blocking=False):raise ValueError('Another Voice Studio audio edit is running.')
        self._event.clear()
        try:yield
        finally:self._operation.release()

    def cancel(self):
        if self._operation.locked():self._event.set();return 'Cancelling audio processing.'
        return 'No audio operation is running.'

    def _run(self,args,timeout=600,cwd=None):
        result=run([str(self.ffmpeg()),'-nostdin','-hide_banner','-loglevel','error','-threads','2','-filter_threads','2',*args],self._event,cwd=cwd,timeout=timeout)
        if result.returncode:raise ValueError('Audio processing failed: '+(result.stderr.strip() or 'FFmpeg returned an error.')[-700:])

    def _in(self,path):
        return ['-protocol_whitelist','file,pipe,crypto,data','-format_whitelist',FORMATS,'-i',str(path)]

    def _folder(self):
        self.cache.mkdir(parents=True,exist_ok=True)
        folder=self.cache/uuid.uuid4().hex;folder.mkdir()
        return folder

    def _decode(self,source,target):
        self._run([*self._in(source),'-map','0:a:0','-vn','-sn','-dn','-t',str(LIMIT_SECONDS+1),'-c:a','pcm_s16le','-n',str(target)])
        return inspect_wav(target)

    def _analysis(self,path):
        if path.suffix.lower()=='.wav':
            try:return inspect_wav(path)
            except (wave.Error,ValueError):pass
        temp=self._folder()/'analysis.wav'
        try:return self._decode(path,temp)
        finally:
            if temp.is_file():temp.unlink()
            try:temp.parent.rmdir()
            except OSError:pass

    def _register(self,path,name=None,analysis=None,token=None):
        path=_local(path);analysis=analysis or self._analysis(path)
        if not path.is_relative_to(self.app/'generated'):
            raise ValueError('Audio must be copied into CreativeStudio before it can be previewed.')
        token=token or uuid.uuid4().hex
        # Persistent profile references and managed files can be resolved after restart.
        descriptor={'token':token,'name':str(name or path.name)[:240],'url':path.relative_to(self.app).as_posix(),**analysis}
        stamp=path.stat()
        with self._lock:self._records[token]=(path,stamp.st_size,stamp.st_mtime_ns,descriptor)
        return dict(descriptor)

    def _source(self,token):
        if not isinstance(token,str) or not UID.fullmatch(token):raise ValueError('Choose audio from Voice Studio.')
        with self._lock:record=self._records.get(token)
        if record is None:
            profile=self._profile(token)
            if not profile:raise ValueError('Audio selection expired. Open the file or voice profile again.')
            return self._source(self._profile_row(profile)['reference']['token'])
        path,size,mtime,descriptor=record
        path=_local(path);current=path.stat()
        if current.st_size!=size or current.st_mtime_ns!=mtime:raise ValueError('Audio changed after it was selected. Open it again.')
        return path,descriptor

    def import_audio(self,path):
        source=_local(path)
        with self._job():
            target=self._folder()/'reference.wav';info=self._decode(source,target)
            return self._register(target,source.name,info)

    def register_generated(self,path):
        """Only trusted generation completion may call this with a result path."""
        source=_local(path)
        if not source.is_relative_to(self.app/'generated'):
            raise ValueError('Generation result is outside the CreativeStudio output folder.')
        stamp=source.stat();key=(str(source),stamp.st_size,stamp.st_mtime_ns)
        with self._lock:
            existing=self._generated.get(key)
            if existing and existing in self._records:return dict(self._records[existing][3])
        with self._job():
            result=self._register(source)
            with self._lock:self._generated[key]=result['token']
            return result

    def _profile(self,ident,include_archived=False):
        if not isinstance(ident,str) or not UID.fullmatch(ident):return None
        path=self.library/ident/'profile.json'
        try:
            stamp=path.lstat()
            if (not stat.S_ISREG(stamp.st_mode) or getattr(stamp,'st_file_attributes',0)&0x400 or
                path.resolve(strict=True)!=path or stamp.st_size>200_000):return None
            data=json.loads(path.read_text(encoding='utf-8'))
            if (data.get('id')!=ident or data.get('authorized') is not True or (data.get('archived') and not include_archived) or
                not isinstance(data.get('name'),str) or not isinstance(data.get('transcript'),str)):return None
            return data
        except (OSError,ValueError,TypeError,AttributeError):return None

    def _profile_row(self,data):
        ident=data['id'];source=self.library/ident/'reference.wav'
        with self._lock:record=self._records.get(ident)
        stamp=source.stat()
        info=dict(record[3]) if record and record[0]==source and record[1]==stamp.st_size and record[2]==stamp.st_mtime_ns else self._register(source,data['name']+' reference',token=ident)
        return {'id':ident,'name':data['name'],'transcript':data['transcript'],'authorized':True,'reference':info}

    def profiles(self):
        if not self.library.exists():return []
        result=[]
        for path in self.library.iterdir():
            if not path.is_dir() or not UID.fullmatch(path.name):continue
            data=self._profile(path.name)
            if data:
                try:result.append(self._profile_row(data))
                except (ValueError,OSError,wave.Error):continue  # Keep damaged assets intact.
        return sorted(result,key=lambda row:row['name'].casefold())

    def save_profile(self,token,name,transcript='',authorized=False):
        if authorized is not True:raise ValueError('Confirm that you have permission to use this voice.')
        if not isinstance(name,str) or not 1<=len(name.strip())<=80 or any(ord(c)<32 for c in name):raise ValueError('Enter a voice name (1–80 characters).')
        if not isinstance(transcript,str) or len(transcript)>12000 or any(ord(c)<32 and c not in '\n\r\t' for c in transcript):raise ValueError('Reference transcript is invalid or too long.')
        with self._job():
            if any(row['name'].casefold()==name.strip().casefold() for row in self.profiles()):raise ValueError('That voice name already exists. Choose a new name to preserve the original.')
            source,info=self._source(token);ident=uuid.uuid4().hex;folder=self.library/ident;folder.mkdir(parents=True)
            target=folder/'reference.wav';info=self._decode(source,target)
            data={'id':ident,'name':name.strip(),'transcript':transcript.strip(),'authorized':True,'archived':False}
            (folder/'profile.json').write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
            return {'id':ident,'name':data['name'],'transcript':data['transcript'],'authorized':True,
                    'reference':self._register(target,data['name']+' reference',info,token=ident)}

    def profile_metadata(self):
        """Safe phone metadata only. Never return reference paths, clips or transcript text."""
        active=[{'id':p['id'],'name':p['name'],'has_transcript':bool(p['transcript'].strip()),'archived':False}
                for p in self.profiles()]
        archived=[]
        for p in self.archived_profiles():
            data=self._profile(p['id'],include_archived=True)
            if data and data.get('archived'):
                archived.append({'id':p['id'],'name':p['name'],'has_transcript':bool(data['transcript'].strip()),'archived':True})
        return active+archived

    def rename_profile(self,ident,name):
        """Rename only the metadata. The original recording, ID and transcript stay unchanged."""
        if not isinstance(name,str) or not 1<=len(name.strip())<=80 or any(ord(c)<32 for c in name):
            raise ValueError('Enter a voice name (1-80 characters).')
        name=name.strip()
        with self._job():
            data=self._profile(ident,include_archived=True)
            if not data:raise ValueError('Choose an existing voice profile.')
            if any(p['id']!=ident and p['name'].casefold()==name.casefold() for p in self.profile_metadata()):
                raise ValueError('That voice name already exists. Choose a different name.')
            # A rename cannot make an invalid voice usable or overwrite any recording.
            path=self.library/ident/'profile.json'
            data['name']=name
            temp=path.with_name('profile-'+uuid.uuid4().hex+'.json')
            try:
                with temp.open('x',encoding='utf-8') as handle:json.dump(data,handle,ensure_ascii=False)
                os.replace(temp,path)
            finally:
                if temp.exists():temp.unlink()
            with self._lock:self._records.pop(ident,None)
            return {'id':ident,'name':name,'has_transcript':bool(data['transcript'].strip()),'archived':bool(data.get('archived'))}

    def remove_profile(self,ident):
        """Archive metadata; never delete the voice recording or other profiles."""
        with self._job():
            data=self._profile(ident)
            if not data:raise ValueError('Choose an existing voice profile.')
            data['archived']=True;path=self.library/ident/'profile.json';temp=path.with_name('profile-'+uuid.uuid4().hex+'.json')
            temp.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8');os.replace(temp,path)
            with self._lock:self._records.pop(ident,None)
            return {'archived':True,'id':ident,'message':'Voice archived; its recording was preserved.'}

    def archived_profiles(self):
        if not self.library.exists():return []
        rows=[]
        for path in self.library.iterdir():
            if path.is_dir() and UID.fullmatch(path.name):
                data=self._profile(path.name,include_archived=True)
                if data and data.get('archived'):
                    rows.append({'id':data['id'],'name':data['name'],'archived':True})
        return sorted(rows,key=lambda row:row['name'].casefold())

    def restore_profile(self,ident):
        with self._job():
            data=self._profile(ident,include_archived=True)
            if not data or not data.get('archived'):raise ValueError('Choose an archived voice profile.')
            if any(row['name'].casefold()==data['name'].casefold() for row in self.profiles()):raise ValueError('An active profile with that name already exists.')
            # Validate that the original retained recording can still be read.
            info=inspect_wav(_local(self.library/ident/'reference.wav'))
            data['archived']=False;path=self.library/ident/'profile.json';temp=path.with_name('profile-'+uuid.uuid4().hex+'.json')
            temp.write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8');os.replace(temp,path)
            return self._profile_row(data)

    def resolve_reference(self,token_or_profile_id):
        return self._source(token_or_profile_id)[0]

    def edit(self,token,settings=None):
        settings={} if settings is None else settings
        allowed={'start','end','gain_db','fade_in','fade_out','remove_silence','normalize','denoise','sample_rate','format','speed','pitch_semitones'}
        if not isinstance(settings,dict) or set(settings)-allowed:raise ValueError('Unknown audio edit option.')
        source,info=self._source(token);duration=info['duration']
        start=_number(settings.get('start',0),0,duration,'start');end=_number(settings.get('end',duration),0,duration,'end')
        if end-start<.001:raise ValueError('Select at least 1 ms of audio.')
        gain=_number(settings.get('gain_db',0),-48,12,'gain');speed=_number(settings.get('speed',1),.5,2,'speed')
        pitch=_number(settings.get('pitch_semitones',0),-12,12,'pitch');out_len=(end-start)/speed
        fade_in=_number(settings.get('fade_in',0),0,min(60,out_len),'fade in');fade_out=_number(settings.get('fade_out',0),0,min(60,out_len),'fade out')
        for flag in ('remove_silence','normalize','denoise'):
            if type(settings.get(flag,False)) is not bool:raise ValueError('Use an on/off value for '+flag+'.')
        target_rate=_rate(settings.get('sample_rate','auto'));fmt=_format(settings.get('format','wav'));filters=[]
        if speed!=1:filters.append(f'atempo={speed:.8g}')
        if pitch:
            factor=2**(pitch/12);native=info['sample_rate'];adjusted=round(native*factor)
            filters.extend([f'asetrate={adjusted}',f'aresample={native}',f'atempo={native/adjusted:.8g}'])
        if settings.get('denoise'):filters.append('afftdn=nr=12:nf=-45')
        if gain:filters.append(f'volume={gain:.8g}dB')
        if fade_in:filters.append(f'afade=t=in:st=0:d={fade_in:.8g}')
        if fade_out:filters.append(f'afade=t=out:st={max(0,out_len-fade_out):.8g}:d={fade_out:.8g}')
        if settings.get('remove_silence'):filters.append('silenceremove=start_periods=1:start_duration=0.15:start_threshold=-55dB:stop_periods=-1:stop_duration=0.3:stop_threshold=-55dB')
        with self._job():
            folder=self._folder();temporary=folder/'effect.wav';rate_args=['-ar',str(target_rate)] if target_rate else []
            # Trim before speed-changing and silence filters; using atrim ensures precisely
            # the original selection is passed to later processing.
            filters=['atrim=start='+str(start)+':end='+str(end),'asetpts=PTS-STARTPTS',*filters]
            args=[*self._in(source),'-map','0:a:0','-vn','-sn','-dn','-af',','.join(filters),*rate_args,'-c:a','pcm_s16le','-n',str(temporary)]
            self._run(args);edited=inspect_wav(temporary);target=folder/('edited.'+fmt)
            peak_gain=max(-48,min(48,-1-edited['peak_dbfs'])) if settings.get('normalize') and edited['peak_dbfs']>-170 else 0
            if fmt=='wav' and peak_gain==0:os.replace(temporary,target);result=edited
            else:
                if fmt=='mp3' and edited['sample_rate'] not in (8000,11025,12000,16000,22050,24000,32000,44100,48000):raise ValueError('MP3 requires a supported sample rate. Choose 44.1 or 48 kHz.')
                self._run([*self._in(temporary),'-map','0:a:0',*(['-af',f'volume={peak_gain:.8g}dB'] if peak_gain else []),*CODECS[fmt],'-n',str(target)])
                result=self._analysis(target);temporary.unlink()
            return self._register(target,analysis=result)

    def stitch(self,lines,fmt='wav',sample_rate='auto'):
        fmt=_format(fmt);rate=_rate(sample_rate)
        if not isinstance(lines,list) or not 1<=len(lines)<=MAX_CLIPS:raise ValueError('Choose 1 to 1,000 audio clips per export.')
        clips=[];total=0
        for row in lines:
            if not isinstance(row,dict) or set(row)-{'token','pause_after_ms'}:raise ValueError('Invalid clip entry.')
            path,info=self._source(row.get('token'));pause=_number(row.get('pause_after_ms',0),0,60000,'pause')/1000
            clips.append((path,info,pause));total+=info['duration']+pause
        if total>LIMIT_SECONDS:raise ValueError('Keep each exported dialogue or narration under one hour.')
        if rate is None:rate=max(info['sample_rate'] for _,info,_ in clips)
        channels=max(info['channels'] for _,info,_ in clips)
        if fmt=='mp3' and rate not in (8000,11025,12000,16000,22050,24000,32000,44100,48000):raise ValueError('MP3 requires a supported sample rate. Choose 44.1 or 48 kHz.')
        with self._job():
            folder=self._folder();parts=[]
            try:
                for index,(source,info,pause) in enumerate(clips):
                    part=folder/f'part-{index:04}.wav';parts.append(part)
                    self._run([*self._in(source),'-map','0:a:0','-ar',str(rate),'-ac',str(channels),*(['-af',f'apad=pad_dur={pause:.8g}'] if pause else []),'-c:a','pcm_s16le','-n',str(part)])
                listing=folder/'clips.txt';listing.write_text(''.join(f"file '{part.name}'\n" for part in parts),encoding='ascii')
                target=folder/('combined.'+fmt)
                self._run(['-protocol_whitelist','file,pipe','-f','concat','-safe','1','-i',str(listing),'-map','0:a:0',*CODECS[fmt],'-n',str(target)])
                return self._register(target)
            finally:
                for part in parts:
                    if part.is_file():part.unlink()
                listing=folder/'clips.txt'
                if listing.is_file():listing.unlink()

    def export(self,token,destination,fmt='wav'):
        fmt=_format(fmt);source,info=self._source(token);target=Path(destination)
        if (not target.is_absolute() or str(target).startswith(('\\\\','//')) or target.suffix.lower()!='.'+fmt or
            target.resolve()==source.resolve() or target.exists() or not target.parent.is_dir()):
            raise ValueError('Choose a new local '+fmt.upper()+' filename, not an existing or original file.')
        if fmt=='mp3' and info['sample_rate'] not in (8000,11025,12000,16000,22050,24000,32000,44100,48000):raise ValueError('MP3 requires a supported rate. Resample to 44.1 or 48 kHz first.')
        with self._job():
            temporary=None;made=False
            try:
                if source.suffix.lower()=='.'+fmt:converted=source
                else:
                    temporary=self._folder()/('export.'+fmt);self._run([*self._in(source),'-map','0:a:0',*CODECS[fmt],'-n',str(temporary)]);converted=temporary
                actual=info if converted==source else self._analysis(converted)
                with target.open('xb') as out,converted.open('rb') as inp:
                    made=True;shutil.copyfileobj(inp,out,1024*1024)
                return {'name':target.name,'format':fmt,'sample_rate':actual['sample_rate'],'channels':actual['channels'],'duration':actual['duration'],'message':'Exported '+target.name}
            except Exception:
                if made and target.is_file():target.unlink()
                raise
            finally:
                if temporary and temporary.is_file():temporary.unlink()
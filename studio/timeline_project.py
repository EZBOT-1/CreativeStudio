"""Version 1 local video/image timeline and separate FFmpeg audio mix.

A single serial picture track supports cuts, stills and black gaps. Independent
audio tracks can overlap. Integer timeline frames avoid cumulative drift.
Only explicitly imported project-local assets can be used by the exporter.
"""
import json
import math
import os
import re
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path

from job_control import run

_SCHEMA = 1
_REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
_FPS = {24, 25, 30, 50, 60}
_EXPORT_PRESETS = {"shorts": (1080,1920), "youtube": (1920,1080), "square": (1080,1080)}


@dataclass(frozen=True)
class ExportProfile:
    width: int
    height: int
    fps: int
    framing: str

_VIDEO = {".mp4": "mov", ".mov": "mov", ".webm": "matroska", ".mkv": "matroska"}
_IMAGE = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg"}
_AUDIO = {".wav": "wav", ".mp3": "mp3", ".flac": "flac", ".m4a": "mov"}
_EXTENSIONS = {"video": _VIDEO, "image": _IMAGE, "audio": _AUDIO}


@dataclass(frozen=True)
class Clip:
    kind: str
    media: str
    start: int
    trim: int
    length: int
    volume: float = 1.0
    source_audio: bool | None = None
    source_volume: float | None = None
    fade_in: int | None = None
    fade_out: int | None = None


@dataclass(frozen=True)
class Timeline:
    width: int
    height: int
    fps: int
    picture: tuple
    audio: tuple
    captions: tuple = ()

    def record(self):
        def clip(c, include_volume):
            result = dict(kind=c.kind, media=c.media, start=c.start, trim=c.trim, length=c.length)
            if include_volume:
                result["volume"] = c.volume
            elif c.source_audio is not None:
                result["source_audio"] = c.source_audio
                if c.source_volume is not None:
                    result["source_volume"] = c.source_volume
            if not include_volume:
                if c.fade_in is not None: result["fade_in"]=c.fade_in
                if c.fade_out is not None: result["fade_out"]=c.fade_out
            return result
        value=dict(schema=_SCHEMA,width=self.width,height=self.height,fps=self.fps,
                   picture=[clip(v,False) for v in self.picture],
                   audio=[[clip(v,True) for v in track] for track in self.audio])
        if self.captions:
            value["captions"]=[dict(start=start,length=length,text=text) for start,length,text in self.captions]
        return value


def _fields(value, allowed, required):
    if not isinstance(value, dict) or not required <= set(value) <= allowed:
        raise ValueError("Unsupported timeline fields.")


def _integer(value, lo, hi):
    if type(value) is not int or not lo <= value <= hi:
        raise ValueError("Expected a whole-frame or dimension value within bounds.")
    return value


def _relative_media(media, kind):
    if not isinstance(media,str) or len(media)>256:
        raise ValueError("Choose locally imported timeline media.")
    fields=media.split("/")
    if len(fields) != 2 or fields[0] != "media" or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_. -]{0,159}',fields[1]):
        raise ValueError("Choose a file inside this timeline's media folder.")
    suffix=Path(fields[1]).suffix.lower()
    if suffix not in _EXTENSIONS[kind] or fields[1].endswith(('.', ' ')):
        raise ValueError("This media format is not supported by the selected track.")
    return fields


def _dimensions(width,height):
    width=_integer(width,64,3840)
    height=_integer(height,64,3840)
    if width % 2 or height % 2 or width*height>3840*2160:
        raise ValueError("Choose even dimensions up to 4K pixel count.")
    return width,height


def export_profile(model, options=None):
    """Validate a separate output canvas and cadence; never rewrite edit time."""
    if options is None:
        options={}
    _fields(options,{"preset","width","height","fps","framing"},set())
    preset=options.get("preset","project")
    if not isinstance(preset,str) or preset not in ("project","custom",*_EXPORT_PRESETS):
        raise ValueError("Choose an available export preset.")
    if preset=="custom":
        width,height=_dimensions(options.get("width"),options.get("height"))
    elif set(options)&{"width","height"}:
        raise ValueError("Choose Custom to specify export dimensions.")
    else:
        width,height=_EXPORT_PRESETS.get(preset,(model.width,model.height))
    fps=options.get("fps",model.fps)
    if type(fps) is not int or fps not in _FPS:
        raise ValueError("Choose a supported export frame rate: 24, 25, 30, 50 or 60.")
    framing=options.get("framing","fit")
    if framing not in ("fit","crop"):
        raise ValueError("Choose Fit with bars or explicit center crop.")
    return ExportProfile(width,height,fps,framing)


def validate(document):
    keys={"schema","width","height","fps","picture","audio"}
    _fields(document,keys|{"captions"},keys)
    if type(document["schema"]) is not int or document["schema"] != _SCHEMA:
        raise ValueError("This timeline project version is not supported.")
    fps = document["fps"]
    if type(fps) is not int or fps not in _FPS:
        raise ValueError("Choose a supported frame rate: 24, 25, 30, 50 or 60.")
    width,height=_dimensions(document["width"],document["height"])
    frames=fps*1800

    def clips(rows,audio):
        if not isinstance(rows,list) or len(rows)>32:
            raise ValueError("Use up to 32 clips in each track.")
        items=[]
        for row in rows:
            required={"kind","media","start","trim","length"}
            _fields(row,required|({"volume"} if audio else {"source_audio","source_volume","fade_in","fade_out"}),required)
            kind=row["kind"]
            if kind not in (("audio",) if audio else ("video","image")):
                raise ValueError("That clip type cannot be placed on this track.")
            _relative_media(row["media"],kind)
            start=_integer(row["start"],0,frames-1)
            trim=_integer(row["trim"],0,frames-1)
            length=_integer(row["length"],1,frames)
            if start+length>frames or trim+length>frames or (kind=="image" and trim):
                raise ValueError("Clip bounds are invalid; still images cannot be source-trimmed.")
            volume=row.get("volume",1.0)
            if type(volume) not in (int,float) or not 0<=volume<=4:
                raise ValueError("Volume must be between 0 and 4.")
            embedded=row.get("source_audio")
            source_volume=row.get("source_volume")
            if "source_audio" in row and (kind!="video" or type(embedded) is not bool):
                raise ValueError("Only video clips can enable or mute embedded source audio.")
            if "source_volume" in row and (embedded is None or type(source_volume) not in (int,float)
                                           or not 0<=source_volume<=4):
                raise ValueError("Source audio volume must be between 0 and 4.")
            fade_in=_integer(row["fade_in"],0,length) if "fade_in" in row else None
            fade_out=_integer(row["fade_out"],0,length) if "fade_out" in row else None
            if (fade_in or 0)+(fade_out or 0)>length:
                raise ValueError("Fade in and fade out must fit without overlap inside the clip.")
            items.append(Clip(kind,row["media"],start,trim,length,float(volume),embedded,
                              float(source_volume) if source_volume is not None else None,fade_in,fade_out))
        items.sort(key=lambda c:c.start)
        if any(a.start+a.length>b.start for a,b in zip(items,items[1:])):
            raise ValueError("Clips in the same track cannot overlap.")
        return tuple(items)

    picture=clips(document["picture"],False)
    audio=document["audio"]
    if not isinstance(audio,list) or len(audio)>4:
        raise ValueError("Use up to four independent audio tracks.")
    audio=tuple(clips(track,True) for track in audio)
    if sum(map(len,audio))+len(picture)>64:
        raise ValueError("Use up to 64 total timeline clips.")
    captions=document.get("captions",[])
    if not isinstance(captions,list) or len(captions)>32:
        raise ValueError("Use up to 32 captions.")
    end=max((clip.start+clip.length for clip in (*picture,*(c for track in audio for c in track))),default=0)
    checked=[]
    for caption in captions:
        keys={"start","length","text"}
        _fields(caption,keys,keys)
        start=_integer(caption["start"],0,max(0,end-1))
        length=_integer(caption["length"],1,max(1,end))
        text=caption["text"]
        if start+length>end or not isinstance(text,str) or not text.strip() or len(text)>160 or text.count("\n")>2:
            raise ValueError("Captions must fit the timeline and have up to 160 characters and three lines.")
        if any(ord(char)<32 and char!="\n" for char in text):
            raise ValueError("Caption contains unsupported control characters.")
        checked.append((start,length,text.strip()))
    checked.sort()
    if any(x[0]+x[1]>y[0] for x,y in zip(checked,checked[1:])):
        raise ValueError("Captions cannot overlap.")
    return Timeline(width,height,fps,picture,audio,tuple(checked))


def _plain(path,directory=False):
    props=path.lstat()
    if stat.S_ISLNK(props.st_mode) or getattr(props,"st_file_attributes",0)&_REPARSE:
        raise ValueError("Links and junctions are not permitted in timeline projects.")
    if not (stat.S_ISDIR if directory else stat.S_ISREG)(props.st_mode):
        raise ValueError("Choose a regular timeline project file or folder.")
    return props


class TimelineProject:
    """Store one versioned project in a trusted existing folder; no app-global state."""

    def __init__(self,folder):
        self.root=Path(folder).absolute()
        _plain(self.root,True)

    def save(self,document):
        timeline=validate(document)
        path=self.root/"timeline.json"
        if path.exists() or path.is_symlink():
            _plain(path)
        with tempfile.NamedTemporaryFile(dir=self.root,prefix="timeline-",suffix=".tmp",
                                         mode="w",encoding="utf-8",delete=False) as stream:
            temp=Path(stream.name)
            try:
                json.dump(timeline.record(),stream,ensure_ascii=False,indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            except BaseException:
                stream.close()
                temp.unlink(missing_ok=True)
                raise
        try:
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
        return timeline.record()

    def load(self):
        path=self.root/"timeline.json"
        if _plain(path).st_size > 64_000:
            raise ValueError("Timeline project is too large.")
        return validate(json.loads(path.read_text(encoding="utf-8"))).record()

    def media_path(self,clip):
        folder,name=_relative_media(clip.media,clip.kind)
        _plain(self.root/folder,True)
        path=self.root/folder/name
        if not 0<_plain(path).st_size<=5_000_000_000:
            raise ValueError("A timeline input is empty or exceeds 5 GB.")
        return path

    def _probe(self,ffmpeg,clip,path,event):
        flags=_format_flags(path,clip.kind)
        process=run([ffmpeg,'-hide_banner','-nostdin',*flags,'-i',path],event,timeout=30)
        text=process.stderr
        expected='Audio' if clip.kind=='audio' else 'Video'
        if not re.search(r'Stream #0:[^\n]+:\s*'+expected+r':',text):
            raise ValueError(f"{path.name} has no decodable {expected.lower()} stream.")
        duration=re.search(r'Duration:\s*(\d+):(\d+):([\d.]+)',text)
        seconds=(int(duration[1])*3600+int(duration[2])*60+float(duration[3])) if duration else None
        return seconds,bool(re.search(r'Stream #0:[^\n]+:\s*Audio:',text))

    def export(self,ffmpeg,basename,event,options=None):
        """Export the saved version, returning a new MP4 path; never overwrite media."""
        if not isinstance(basename,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9 _-]{0,79}\.mp4',basename):
            raise ValueError("Choose a simple MP4 filename.")
        if basename.split(".")[0].upper() in {"CON","PRN","AUX","NUL",*("COM"+str(i) for i in range(1,10)),
                                                               *("LPT"+str(i) for i in range(1,10))}:
            raise ValueError("Choose a nonreserved MP4 filename.")
        model=validate(self.load())
        profile=export_profile(model,options)
        if not model.picture:
            raise ValueError("Add a video clip or still image before exporting.")
        all_clips=(*model.picture,*(c for track in model.audio for c in track))
        paths, durations={}, {}
        for clip in all_clips:
            key=(clip.kind,clip.media)
            if key not in paths:
                paths[key]=self.media_path(clip)
                durations[key]=self._probe(ffmpeg,clip,paths[key],event)
            duration, has_audio = durations[key]
            if clip.source_audio and not has_audio:
                raise ValueError(f"{paths[key].name} has no embedded audio. Disable source audio for this clip.")
            if clip.kind != "image" and (duration is None or (clip.trim+clip.length)/model.fps>duration+.025):
                raise ValueError(f"{paths[key].name} is shorter than the requested source range.")
        exports=self.root/"exports"
        exports.mkdir(exist_ok=True)
        _plain(exports,True)
        target=exports/basename
        if target.exists() or target.is_symlink():
            raise FileExistsError("Choose a new export name; the existing video was not changed.")
        with tempfile.TemporaryDirectory(dir=exports,prefix=".timeline-") as temporary:
            render=Path(temporary)/"result.mp4"
            from shutil import which
            ffmpeg=Path(which(str(ffmpeg)) or ffmpeg).resolve()
            if model.captions:
                (Path(temporary)/"captions.ass").write_text(_caption_ass(model,profile),encoding="utf-8")
            args=_arguments(model,paths,render,profile)
            process=run([ffmpeg,*args],event,cwd=temporary,timeout=7200)
            if process.returncode or not render.is_file() or render.stat().st_size <= 32:
                raise RuntimeError("Timeline render failed: "+process.stderr[-1000:])
            if event.is_set():
                from job_control import Cancelled
                raise Cancelled("Cancelled")
            # Windows rename preserves the existing destination even under concurrent exports.
            if os.name=="nt":
                render.rename(target)
            else:
                os.link(render,target)
        return target


def _format_flags(path,kind):
    flags=['-protocol_whitelist','file','-threads','2']
    if kind=="image":
        codec='png' if path.suffix.lower()=='.png' else 'mjpeg'
        return flags+['-f','image2','-pattern_type','none','-c:v',codec]
    demuxer=_EXTENSIONS[kind][path.suffix.lower()]
    if demuxer=="mov":
        flags+=['-enable_drefs','0']
    return flags+['-f',demuxer]


def _caption_ass(model,profile=None):
    profile=profile or export_profile(model)
    def stamp(frame):
        centiseconds=round(frame*100/model.fps)
        minutes,r=divmod(centiseconds,6000)
        hours,minutes=divmod(minutes,60)
        seconds,part=divmod(r,100)
        return f"{hours}:{minutes:02d}:{seconds:02d}.{part:02d}"
    heading=f"""[Script Info]
ScriptType: v4.00+
PlayResX: {profile.width}
PlayResY: {profile.height}
WrapStyle: 0
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,{max(10,round(profile.height*.052))},&H00FFFFFF,&H00FFFFFF,&H00000000,&H50000000,0,0,0,0,100,100,0,0,1,2,0,2,12,12,{max(5,round(profile.height*.08))},1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    neutral=str.maketrans({"{":"｛","}":"｝",chr(92):"＼"})
    return heading+"".join(f"Dialogue: 0,{stamp(start)},{stamp(start+length)},Default,,0,0,0,,"
                           +text.translate(neutral).replace("\n",chr(92)+"N")+"\n"
                           for start,length,text in model.captions)


def _arguments(model,paths,output,profile=None):
    profile=profile or export_profile(model)
    fps,w,h=model.fps,profile.width,profile.height
    out_fps=profile.fps
    box=(f'scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,'
         f'pad={w}:{h}:(ow-iw)/2:(oh-ih)/2' if profile.framing=="fit" else
         f'scale={w}:{h}:force_original_aspect_ratio=increase:force_divisible_by=2,'
         f'crop={w}:{h}:(iw-ow)/2:(ih-oh)/2')
    def sec(n):
        return format(n/fps,'.9f')
    args=['-hide_banner','-nostdin','-v','error','-filter_complex_threads','2']
    source={}
    for key,path in paths.items():
        source[key]=len(source)
        args+=_format_flags(path,key[0])+['-i',path]
    filters=[]
    picture=[]
    pos=0
    audio=[(c,"audio",c.volume) for track in model.audio for c in track]
    audio.extend((c,"video",c.source_volume if c.source_volume is not None else 1.0)
                 for c in model.picture if c.source_audio)
    total=max(c.start+c.length for c in (*model.picture,*(row[0] for row in audio)))

    def gap(frames):
        label='v'+str(len(picture))
        filters.append(f'color=s={w}x{h}:c=black:r={fps},trim=end_frame={frames},setsar=1[{label}]')
        picture.append(f'[{label}]')

    # FFmpeg fanout of one decoded input is explicit, including repeated clips.
    occurrences={}
    for c, stream in [(c,"v") for c in model.picture]+[(c,"a") for c,_,_ in audio]:
        key=c.kind,c.media,stream
        occurrences[key]=occurrences.get(key,0)+1
    feeds={}
    for key,count in occurrences.items():
        kind,media,stream=key
        i=source[(kind,media)]
        spec=f'[{i}:{stream}:0]'
        if count==1:
            feeds[key]=[spec]
            continue
        group=[f'[in{i}_{stream}_{j}]' for j in range(count)]
        filters.append(spec+('asplit' if stream=='a' else 'split')+'='+str(count)+''.join(group))
        feeds[key]=group

    for clip in model.picture:
        if clip.start>pos:
            gap(clip.start-pos)
        label='v'+str(len(picture))
        src=feeds[(clip.kind,clip.media,"v")].pop(0)
        if clip.kind=="image":
            trim=f'loop=loop={clip.length-1}:size=1:start=0,setpts=N/({fps}*TB)'
        else:
            trim=(f'trim=start={sec(clip.trim)},setpts=PTS-STARTPTS,fps={fps},'
                  f'tpad=stop_mode=clone:stop=2,trim=end_frame={clip.length},setpts=PTS-STARTPTS')
        # Fade frame numbers run on the edit clock after the source trim, never
        # stretch the clip, and never affect its embedded/separate audio streams.
        effects=[]
        if clip.fade_in:
            effects.append(f'fade=t=in:s=0:n={max(1,clip.fade_in-1)}')
        if clip.fade_out == 1:
            effects.append(f"drawbox=x=0:y=0:w=iw:h=ih:t=fill:color=black:enable='eq(n,{clip.length-1})'")
        elif clip.fade_out:
            effects.append(f'fade=t=out:s={clip.length-clip.fade_out}:n={clip.fade_out-1}')
        chain="".join(","+effect for effect in effects)
        filters.append(f'{src}{trim},{box},setsar=1,format=yuv420p{chain}[{label}]')
        picture.append(f'[{label}]')
        pos=clip.start+clip.length
    if pos<total:
        gap(total-pos)
    if out_fps!=fps:
        # Supply a boundary marker so CFR conversion sees the complete final frame.
        gap(3)
    concat=''.join(picture)+f'concat=n={len(picture)}:v=1:a=0'
    if model.captions:
        filters.append(concat+'[picture]')
        concat='[picture]ass=filename=captions.ass'
    if out_fps!=fps:
        # Convert cadence after composing trims, gaps and captions in the original clock.
        # The last frame covers the fractional remainder (< one output frame).
        count=(total*out_fps+fps-1)//fps
        filters.append(concat+'[editclock]')
        concat=(f'[editclock]settb=AVTB,setpts=N/({fps}*TB),'
                f'fps={out_fps}:start_time=0:round=up,trim=end_frame={count}')
    filters.append(concat+'[video]')
    mixed=[]
    for i,(clip,kind,volume) in enumerate(audio):
        src=feeds[(kind,clip.media,"a")].pop(0)
        label=f'[audio{i}]'
        filters.append(f'{src}atrim=start={sec(clip.trim)}:duration={sec(clip.length)},'
                       f'asetpts=PTS-STARTPTS,aresample=48000,aformat=sample_rates=48000:channel_layouts=stereo,'
                       f'volume={volume},adelay={round(clip.start*48000/fps)}S:all=1{label}')
        mixed.append(label)
    if mixed:
        filters.append(''.join(mixed)+f'amix=inputs={len(mixed)}:duration=longest:normalize=0,'
                       f'alimiter=limit=0.95:level=0:latency=1,apad,atrim=duration={sec(total)}[audio]')
    args+=['-filter_complex',';'.join(filters),'-map','[video]']
    if mixed:
        args+=['-map','[audio]','-c:a','aac','-b:a','192k']
    args+=['-r',str(out_fps)]
    if out_fps==fps:
        args+=['-t',sec(total)]
    args+=['-c:v','libx264','-pix_fmt','yuv420p','-threads','2',
           '-crf','20','-preset','veryfast','-movflags','+faststart','-n',output]
    return args

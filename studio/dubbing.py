"""Offline subtitle editing and timestamp-aligned dubbing, without voice synthesis."""
from html import escape, unescape
from pathlib import Path
import os
import re
import stat
import tempfile
import wave

from job_control import run


MAX_CUES=300
MAX_MS=2*60*60*1000
MAX_AUDIO_MS=60*60*1000
MAX_SUBTITLE=1_000_000
RATE=48000
FRAME_BYTES=4  # stereo signed 16-bit PCM
TIMECODE=re.compile(r'(?:(\d{1,2}):)?(\d{2}):(\d{2})[,.](\d{3})\Z')


def _time(value):
    match=TIMECODE.fullmatch(value)
    if not match:
        raise ValueError('Use standard SRT/VTT timestamps with millisecond precision.')
    hour,minute,second,ms=map(lambda x:int(x or 0),match.groups())
    if minute>=60 or second>=60:
        raise ValueError('Subtitle timestamp is out of range.')
    return ((hour*60+minute)*60+second)*1000+ms


def cues(rows):
    if not isinstance(rows,list) or not 1<=len(rows)<=MAX_CUES:
        raise ValueError('Use 1 to 300 subtitle cues.')
    result=[]
    for n,row in enumerate(rows,1):
        if not isinstance(row,dict) or not {'start_ms','end_ms','text'} <= row.keys():
            raise ValueError(f'Invalid subtitle cue {n}.')
        start,end,text=row['start_ms'],row['end_ms'],row['text']
        if type(start) is not int or type(end) is not int or not 0<=start<end<=MAX_MS:
            raise ValueError(f'Cue {n}: end must follow start within the two-hour limit.')
        if not isinstance(text,str) or not text.strip() or len(text)>3000 or any(ord(c)<32 and c not in '\t\n\r' for c in text):
            raise ValueError(f'Cue {n}: enter 1 to 3,000 valid characters.')
        clean='\n'.join(line.strip() for line in text.strip().splitlines() if line.strip())
        result.append({'start_ms':start,'end_ms':end,'text':clean})
    return result


def parse(data,extension):
    if extension not in ('.srt','.vtt') or len(data)>MAX_SUBTITLE:
        raise ValueError('Choose a UTF-8 SRT or VTT under 1 MB.')
    try:
        text=data.decode('utf-8-sig').replace('\r\n','\n').replace('\r','\n')
    except UnicodeError as exc:
        raise ValueError('Save subtitles as UTF-8 and try again.') from exc
    if extension=='.vtt':
        header,sep,text=text.partition('\n')
        if not sep or not re.fullmatch(r'WEBVTT(?:[ \t].*)?',header):
            raise ValueError('Invalid WebVTT header.')
        # Standard VTT may have header metadata before its first blank line.
        if text and not text.startswith('\n'):
            _,sep,text=text.partition('\n\n')
            if not sep:
                raise ValueError('WebVTT header must be followed by a blank line.')
    records=[]
    for block in re.split(r'\n[ \t]*\n+',text.strip()):
        lines=block.split('\n')
        if extension=='.vtt' and re.match(r'^(NOTE(?:\s|$)|STYLE$|REGION$)',lines[0]):
            continue
        if '-->' not in lines[0] and len(lines)>1:
            lines=lines[1:]
        if '-->' not in lines[0] or len(lines)<2:
            raise ValueError('Every subtitle cue needs a timing line and text.')
        start,end=lines[0].split('-->',1)
        fields=end.strip().split()
        if not fields:
            raise ValueError('Missing end timestamp.')
        records.append({'start_ms':_time(start.strip()),'end_ms':_time(fields[0]),
            'text':unescape('\n'.join(lines[1:]))})
    return cues(records)


def render(rows,extension):
    if extension not in ('.srt','.vtt'):
        raise ValueError('Choose SRT or VTT.')
    delimiter=',' if extension=='.srt' else '.'
    def stamp(ms):
        sec,ms=divmod(ms,1000)
        minute,sec=divmod(sec,60)
        hour,minute=divmod(minute,60)
        return f'{hour:02}:{minute:02}:{sec:02}{delimiter}{ms:03}'
    blocks=[]
    for n,row in enumerate(sorted(cues(rows),key=lambda item:item['start_ms']),1):
        blocks.append(f"{n}\n{stamp(row['start_ms'])} --> {stamp(row['end_ms'])}\n{escape(row['text'],quote=False)}")
    return ('WEBVTT\n\n' if extension=='.vtt' else '')+'\n\n'.join(blocks)+'\n'


def local_file(path,extensions,limit):
    path=Path(path)
    if not path.is_absolute() or str(path).startswith((chr(92)*2, "//")):
        raise ValueError("Choose a local file, not a network path.")
    try:
        props=path.lstat()
        if (not path.is_absolute() or path.suffix.lower() not in extensions or not 0<props.st_size<=limit
            or not stat.S_ISREG(props.st_mode) or getattr(props,'st_file_attributes',0)&0x400
            or path.resolve(strict=True)!=path):
            raise ValueError('Choose an existing, reasonably sized local file of the supported type.')
    except OSError as exc:
        raise ValueError('The selected file is unavailable.') from exc
    return path


def read_subtitles(path):
    path=local_file(path,{'.vtt','.srt'},MAX_SUBTITLE)
    with path.open('rb') as stream:
        return parse(stream.read(MAX_SUBTITLE+1),path.suffix.lower())


def assemble(ffmpeg, rows, assets, target, event):
    parsed=cues(rows)
    if len(parsed)!=len(assets):
        raise ValueError('Audio clips must correspond to subtitle cues.')
    segments=sorted(zip(parsed,assets),key=lambda pair:pair[0]['start_ms'])
    duration=max(cue['end_ms'] for cue,_ in segments)
    if duration>MAX_AUDIO_MS:
        raise ValueError('Aligned WAV export is limited to one hour.')
    if not any(assets) or sum(asset is not None for asset in assets)>100:
        raise ValueError('Attach between 1 and 100 local WAV clips.')
    target=Path(target)
    if not target.is_absolute() or str(target).startswith((chr(92)*2, "//")):
        raise ValueError("Choose a local WAV path.")
    if target.exists() or target.is_symlink():
        raise ValueError('Choose a new WAV filename. Existing files are not changed.')
    with tempfile.TemporaryDirectory(prefix='dub-',dir=target.parent) as work:
        folder=Path(work); staged=folder/'result.wav'; raw=folder/'cue.pcm'
        cursor=0
        def silence(output,length):
            block=b'\0'*(RATE*FRAME_BYTES)
            while length>0:
                count=min(length,RATE)
                output.writeframesraw(block[:count*FRAME_BYTES])
                length-=count
        with wave.open(str(staged),'wb') as output:
            output.setparams((2,2,RATE,0,'NONE','not compressed'))
            for n,(cue,source) in enumerate(segments,1):
                if source is None:
                    continue
                source=local_file(source,{'.wav'},512*1024**2)
                first,last=[cue[key]*RATE//1000 for key in ('start_ms','end_ms')]
                if first<cursor:
                    raise ValueError(f'Cue {n}: audio overlaps a prior clip. Edit timings before exporting.')
                # Decode only up to one extra frame beyond the legal slot;
                # the extra frames detect overlong audio without truncation.
                limit=(last-first+48)/RATE
                result=run([ffmpeg,'-v','error','-nostdin','-y','-protocol_whitelist','file,pipe','-f','wav',
                            '-i',source,'-map','0:a:0','-t',f'{limit:.8f}','-ac','2','-ar',str(RATE),
                            '-c:a','pcm_s16le','-f','s16le',raw],event,timeout=90)
                if result.returncode or not raw.is_file() or not raw.stat().st_size:
                    raise ValueError(f'Cue {n}: WAV could not be decoded.')
                frames=raw.stat().st_size//FRAME_BYTES
                if raw.stat().st_size%FRAME_BYTES or frames>last-first:
                    raise ValueError(f'Cue {n}: WAV is longer than its cue. Extend the cue or use a shorter clip.')
                silence(output,first-cursor)
                with raw.open('rb') as stream:
                    for chunk in iter(lambda:stream.read(256*1024),b''):
                        output.writeframesraw(chunk)
                cursor=first+frames
                raw.unlink()
            silence(output,duration*RATE//1000-cursor)
        if event.is_set():
            raise ValueError('Dubbing export was canceled.')
        # Publish atomically after assembly without replacing an existing file.
        if os.name=='nt':
            staged.rename(target)
        else:
            os.link(staged,target)
    return {'duration_ms':duration,'rate':RATE,'channels':2}


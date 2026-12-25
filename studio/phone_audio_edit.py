import base64, binascii, io, math, tempfile, wave
from pathlib import Path

MAX_BYTES=12_000_000
MAX_SECONDS=300
FORMATS={'wav','mp3','flac','ogg'}

def trim_pcm(data, destination, ffmpeg=None):
    """Phone-only edit of an uploaded PCM16 WAV; no path supplied by phone."""
    if not isinstance(data,dict) or set(data)!={'file','start','end','format'}:
        raise ValueError('Choose a WAV recording, trim range, and export format.')
    entry=data['file']; fmt=data['format']; start=data['start']; end=data['end']
    if (not isinstance(entry,dict) or set(entry)!={'name','data'} or
        not all(isinstance(x,str) for x in entry.values()) or
        not isinstance(fmt,str) or fmt not in FORMATS or
        type(start) not in (int,float) or type(end) not in (int,float) or
        not 0<=start<end<=MAX_SECONDS or end-start<.001):
        raise ValueError('Choose a supported export and a valid start/end range (up to 5 minutes).')
    if len(entry['name'])>200 or any(ch in entry['name'] for ch in ('/','\\',':','\x00')) or Path(entry['name']).suffix.lower()!='.wav':
        raise ValueError('Choose a PCM 16-bit WAV file from this phone.')
    prefix,sep,payload=entry['data'].partition(',')
    if not sep or prefix.lower() not in {'data:audio/wav;base64','data:audio/x-wav;base64','data:audio/wave;base64','data:audio/vnd.wave;base64','data:application/octet-stream;base64','data:;base64'} or not 0<len(payload)<=16_000_000:
        raise ValueError('Choose a WAV file under 12 MB.')
    try:raw=base64.b64decode(payload,validate=True)
    except (ValueError,binascii.Error):raise ValueError('Could not read the uploaded recording.') from None
    if not 0<len(raw)<=MAX_BYTES:raise ValueError('Choose a WAV file under 12 MB.')
    try:
        with wave.open(io.BytesIO(raw),'rb') as source:
            rate=source.getframerate(); channels=source.getnchannels(); frames=source.getnframes()
            if source.getsampwidth()!=2 or source.getcomptype()!='NONE' or channels not in (1,2) or not 8000<=rate<=48000 or not 0<frames/rate<=MAX_SECONDS:
                raise ValueError('Use uncompressed PCM16 WAV, mono or stereo, 8-48 kHz, up to 5 minutes.')
            if end>frames/rate:raise ValueError('The end time is beyond the recording duration.')
            first=round(start*rate); last=round(end*rate)
            if last<=first:raise ValueError('The selected range contains no audio.')
            # Verify the entire declared recording before slicing; reject truncated files.
            pcm=source.readframes(frames)
            if len(pcm)!=frames*channels*2:raise ValueError('The WAV recording is incomplete.')
            cropped=pcm[first*channels*2:last*channels*2]
    except (wave.Error,EOFError,OverflowError,IndexError):raise ValueError('Unsupported or malformed WAV recording. Use PCM 16-bit WAV.') from None
    with tempfile.TemporaryDirectory(prefix='creative-phone-audio-') as staging:
        temp=Path(staging)/'trim.wav'
        with wave.open(str(temp),'wb') as output:
            output.setnchannels(channels);output.setsampwidth(2);output.setframerate(rate);output.writeframes(cropped)
        if fmt=='wav':
            with destination.open('xb') as stream:stream.write(temp.read_bytes())
        else:
            from voice_audio_tools import VoiceAudioTools,CODECS
            codec=VoiceAudioTools(Path(staging),ffmpeg)
            # Only the new, validated PCM file can reach the fixed offline encoder.
            try:
                codec._run(['-protocol_whitelist','file,pipe','-f','wav','-i',str(temp),'-map','0:a:0','-vn','-sn','-dn',*CODECS[fmt],'-n',str(destination)],timeout=45)
            except (ValueError,RuntimeError,OSError):raise ValueError('Audio conversion failed. Try WAV or check the PC audio runtime.') from None
    if not 0<destination.stat().st_size<=MAX_BYTES+65536:
        raise ValueError('The converted file is too large. Choose a shorter range.')
    return {'duration':round((last-first)/rate,6),'start':round(first/rate,6),'end':round(last/rate,6),'format':fmt,'sample_rate':rate,'channels':channels}

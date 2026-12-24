"""Bounded phone microphone recording adapter for the existing local desktop dictation."""
import base64
import binascii
from pathlib import Path
import tempfile
import threading

MAX_BYTES=2_200_000
JSON_LIMIT=3_000_000
MAX_SECONDS=30
FORMATS={"audio/webm":"matroska","audio/mp4":"mov"}

def dictate(api,data):
    # No file path, URL, model selector or argument from the phone is ever used.
    if not isinstance(data,dict) or set(data)!={"audio","mime"}:
        raise ValueError("Invalid microphone recording.")
    mime=data.get("mime")
    if mime not in FORMATS:
        raise ValueError("This microphone audio format isn't supported.")
    encoded=data.get("audio")
    if not isinstance(encoded,str) or not 8<=len(encoded)<=((MAX_BYTES+2)//3)*4:
        raise ValueError("Record a shorter message (up to 30 seconds).")
    try:payload=base64.b64decode(encoded,validate=True)
    except (ValueError,binascii.Error):raise ValueError("The microphone recording is invalid.") from None
    if not 8<=len(payload)<=MAX_BYTES:raise ValueError("Record a shorter message (up to 30 seconds).")
    if mime=="audio/webm" and payload[:4]!=b'\x1a\x45\xdf\xa3':
        raise ValueError("The microphone recording is not valid WebM audio.")
    if mime=="audio/mp4" and payload[4:8]!=b'ftyp':
        raise ValueError("The microphone recording is not valid MP4 audio.")
    ffmpeg=api._editor().ffmpeg()
    if not ffmpeg:raise ValueError("Install Video Editor tools on your PC to use phone dictation.")
    from job_control import run
    event=threading.Event()
    with tempfile.TemporaryDirectory(prefix="studio-phone-dictation-") as folder:
        source=Path(folder)/("recording.webm" if mime=="audio/webm" else "recording.m4a")
        output=Path(folder)/"microphone.webm"
        source.write_bytes(payload)
        # Force demuxer, forbid network protocols and MOV external references, and
        # bound decoded duration. Re-encoding avoids forwarding arbitrary containers.
        demux=["-enable_drefs","0","-use_absolute_path","0"] if mime=="audio/mp4" else []
        try:
            converted=run([ffmpeg,"-nostdin","-loglevel","error","-protocol_whitelist","file",
                           "-f",FORMATS[mime],*demux,"-i",source,"-map","0:a:0","-vn","-sn","-dn",
                           "-t",str(MAX_SECONDS),"-ac","1","-ar","48000","-c:a","libopus","-b:a","32k",
                           "-threads","1","-f","webm",output],event,timeout=35)
        except (OSError,TimeoutError):raise ValueError("The recording could not be decoded. Try a shorter recording.") from None
        if converted.returncode or not output.is_file() or not 4<output.stat().st_size<=MAX_BYTES:
            raise ValueError("The recording could not be decoded. Try a shorter recording.")
        clean=output.read_bytes()
        if clean[:4]!=b'\x1a\x45\xdf\xa3':raise ValueError("The recording could not be decoded.")
        # The same installed Whisper runtime and local-only CPU inference as desktop.
        transcript=api.chat_dictate(base64.b64encode(clean).decode("ascii"))
        if not isinstance(transcript,str):raise ValueError("Local dictation returned an invalid transcript.")
        transcript=transcript.strip()
        if not transcript:raise ValueError("No speech was recognized. Try again or type your message.")
        if len(transcript)>20_000:raise ValueError("The transcript is too long. Record a shorter message.")
        return transcript


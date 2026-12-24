"""Extract bounded, timestamped visual evidence with the installed Video Editor."""
import base64
import re
import tempfile
from pathlib import Path

from job_control import run
from video_editor import Editor


VIDEO_FORMATS = {'.mp4':'mov', '.mov':'mov', '.m4v':'mov', '.webm':'matroska', '.mkv':'matroska'}


def video_thumbnail(app,row,cancel):
    if not row.get('source_path'):return None
    source=Path(row['source_path'])
    ffmpeg=Editor(app,None,None).ffmpeg()
    if not ffmpeg or not source.is_file():return None
    with tempfile.TemporaryDirectory(prefix='creative-video-thumbnail-') as folder:
        target=Path(folder)/'preview.jpg'
        result=run([ffmpeg,'-hide_banner','-nostdin','-protocol_whitelist','file',
                    '-f',VIDEO_FORMATS[Path(row['name']).suffix.lower()],'-i',source,
                    '-an','-frames:v','1','-vf','scale=232:232:force_original_aspect_ratio=decrease',
                    '-threads','1','-q:v','4','-y',target],cancel,cwd=folder,timeout=10)
        if result.returncode==0 and target.is_file():
            return 'data:image/jpeg;base64,'+base64.b64encode(target.read_bytes()).decode('ascii')
    return None


def video_frames(app, row, cancel):
    ffmpeg = Editor(app, None, None).ffmpeg()
    if not ffmpeg:
        raise ValueError('Set up the existing Video Editor tools before reviewing video.')
    with tempfile.TemporaryDirectory(prefix='creative-video-review-') as folder:
        directory = Path(folder)
        if row.get('source_path'):
            source=Path(row['source_path'])
            if not source.is_file():
                raise ValueError('This video moved or was deleted. Attach the video again from its current location.')
        else:
            source=directory/'source'
            source.write_bytes(base64.b64decode(row['content'],validate=True))
        input_args = [ffmpeg, '-hide_banner', '-nostdin', '-protocol_whitelist', 'file', '-f',
                      VIDEO_FORMATS[Path(row['name']).suffix.lower()], '-i', source]
        probe = run(input_args, cancel, cwd=directory, timeout=12)
        duration = re.search(r'Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)', probe.stderr)
        seconds = (int(duration[1])*3600 + int(duration[2])*60 + float(duration[3])) if duration else 0
        stamps = sorted({round(seconds * ratio, 2) for ratio in (.08,.32,.56,.82)}) if seconds else [0]
        images, times = [], []
        for stamp in stamps:
            target = directory / 'frame.jpg'
            target.unlink(missing_ok=True)
            result = run([*input_args, '-ss', str(stamp), '-an', '-frames:v', '1',
                          '-vf', 'scale=768:768:force_original_aspect_ratio=decrease',
                          '-threads', '1', '-q:v', '3', '-y', target],
                         cancel, cwd=directory, timeout=20)
            if result.returncode == 0 and target.is_file():
                images.append(base64.b64encode(target.read_bytes()).decode('ascii'))
                times.append(stamp)
        if not images:
            raise ValueError('FFmpeg could not extract any video frames.')
        return images, times


def extract_reference_audio(app,row,target,cancel):
    ffmpeg=Editor(app,None,None).ffmpeg()
    if not ffmpeg:
        raise ValueError('Install the Video Editor tools to extract reference audio.')
    with tempfile.TemporaryDirectory(prefix='creative-voice-reference-') as folder:
        directory=Path(folder)
        suffix=Path(row['name']).suffix.lower()
        formats={**VIDEO_FORMATS,'.wav':'wav','.mp3':'mp3','.flac':'flac','.ogg':'ogg',
                 '.m4a':'mov','.aac':'aac','.opus':'ogg'}
        if suffix not in formats:
            raise ValueError('Choose a supported audio or video recording.')
        source=Path(row['source_path']) if row.get('source_path') else directory/('source'+suffix)
        if not row.get('source_path'):
            source.write_bytes(base64.b64decode(row['content'],validate=True))
        if not source.is_file():
            raise ValueError('The recording moved or was deleted. Attach it again.')
        target.parent.mkdir(parents=True,exist_ok=True)
        result=run([ffmpeg,'-hide_banner','-nostdin','-protocol_whitelist','file',
                    '-f',formats[suffix],'-i',source,'-map','0:a:0','-t','30',
                    '-ac','1','-ar','24000','-y',target],cancel,cwd=directory,timeout=45)
        if result.returncode or not target.is_file() or target.stat().st_size<=44:
            target.unlink(missing_ok=True)
            raise ValueError('Could not extract a usable audio track from this recording.')

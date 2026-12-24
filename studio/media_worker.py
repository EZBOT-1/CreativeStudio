"""Transcribe a local recording with the installed CTranslate2 checkpoint."""
import sys
from pathlib import Path

from faster_whisper import WhisperModel


def transcribe(model_dir, source, output, profile=None):
    model = WhisperModel(model_dir, device='cpu', compute_type='int8', local_files_only=True)
    segments, _ = model.transcribe(source, beam_size=1 if profile=='conversation' else 3, vad_filter=True)
    lines=[]
    timed=[]
    valid_timings=True
    for segment in segments:
        text=segment.text.strip()
        if not text:
            continue
        lines.append(text)
        if len(timed)>=300:
            valid_timings=False
            continue
        try:
            timed.append({'start_ms':round(float(segment.start)*1000),'end_ms':round(float(segment.end)*1000),'text':text})
        except (AttributeError,TypeError,ValueError,OverflowError):
            valid_timings=False
    if not lines:
        raise ValueError('No speech was recognized in this recording.')
    path=Path(output)
    path.write_text('\n'.join(lines)+'\n',encoding='utf-8')
    if valid_timings:
        from dubbing import render
        try:
            path.with_suffix('.srt').write_text(render(timed,'.srt'),encoding='utf-8')
        except ValueError:
            # Preserve the plain transcript when the result exceeds editor bounds.
            pass


if __name__ == '__main__':
    transcribe(*sys.argv[1:])

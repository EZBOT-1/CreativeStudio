"""Double the frame rate of a local clip with Practical-RIFE v4.22."""
import sys

import imageio_ffmpeg as ffmpeg
import numpy as np
import torch
from torch.nn.functional import pad

from rife422_model import IFNet


def interpolate(weights, source, output, status=None):
    import time
    from pathlib import Path
    started=time.monotonic()
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    model = IFNet()
    checkpoint = torch.load(weights, map_location='cpu', weights_only=True)
    model.load_state_dict({key.removeprefix('module.'): value for key, value in checkpoint.items()})
    model.to(device).eval()

    loaded=time.monotonic()
    last_update=0
    count=0
    frames = ffmpeg.read_frames(source, pix_fmt='rgb24')
    try:
        meta = next(frames)
        width, height = meta['size']
        writer = ffmpeg.write_frames(output, (width, height), fps=2*meta['fps'],
                                     macro_block_size=1, pix_fmt_out='yuv444p', audio_path=source if meta.get('audio_codec') else None,
                                     audio_codec='aac')
        try:
            writer.send(None)
            previous = next(frames)
            writer.send(previous)
            def tensor(frame):
                pixels = np.frombuffer(frame, dtype=np.uint8).copy().reshape(height, width, 3)
                pixels = torch.from_numpy(pixels).to(device).permute(2, 0, 1)[None].float()/255
                return pad(pixels, (0, -width % 32, 0, -height % 32), mode='replicate')
            with torch.inference_mode():
                previous_pixels=tensor(previous)
                for current in frames:
                    current_pixels=tensor(current)
                    _, _, passes = model(torch.cat((previous_pixels,current_pixels), dim=1))
                    previous_pixels=current_pixels
                    rgb = passes[-1][0, :, :height, :width].permute(1, 2, 0)
                    writer.send(rgb.clamp(0, 1).mul(255).round().byte().cpu().numpy().tobytes())
                    writer.send(current)
                    previous = current
                    count+=1
                    if status and time.monotonic()-last_update>.5:
                        last_update=time.monotonic()
                        Path(status).write_text(str(count),encoding='ascii')
                    del passes,rgb
                writer.send(previous)
        finally:
            writer.close()
    finally:
        frames.close()
    if status:
        import json
        Path(status).write_text(json.dumps(dict(model_load_seconds=loaded-started,generation_seconds=time.monotonic()-loaded,
            device=str(device),interpolated_frames=count,source_frames=count+1,
            peak_allocated_vram_gb=torch.cuda.max_memory_allocated()/2**30 if device.type=='cuda' else 0)),encoding='ascii')


if __name__ == '__main__':
    interpolate(*sys.argv[1:])

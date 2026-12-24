"""Double the frame rate of a local clip with Practical-RIFE v4.22."""
import sys

import imageio_ffmpeg as ffmpeg
import numpy as np
import torch
from torch.nn.functional import pad

from rife422_model import IFNet


def interpolate(weights, source, output):
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    model = IFNet()
    checkpoint = torch.load(weights, map_location='cpu', weights_only=True)
    model.load_state_dict({key.removeprefix('module.'): value for key, value in checkpoint.items()})
    model.to(device).eval()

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
                for current in frames:
                    _, _, passes = model(torch.cat((tensor(previous), tensor(current)), dim=1))
                    rgb = passes[-1][0, :, :height, :width].permute(1, 2, 0)
                    writer.send(rgb.clamp(0, 1).mul(255).round().byte().cpu().numpy().tobytes())
                    writer.send(current)
                    previous = current
                writer.send(previous)
        finally:
            writer.close()
    finally:
        frames.close()


if __name__ == '__main__':
    interpolate(*sys.argv[1:])

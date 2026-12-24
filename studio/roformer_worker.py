"""Use the pinned Audio Separator adapter with an explicitly local checkpoint."""
import json
import os
import shutil
import sys
from pathlib import Path

import imageio_ffmpeg
from audio_separator.separator import Separator


def dereverb(model_dir, source, output):
    model_dir, output = Path(model_dir), Path(output)
    ffmpeg = Path(imageio_ffmpeg.get_ffmpeg_exe())
    bin_dir = output/'bin'
    bin_dir.mkdir()
    shutil.copy2(ffmpeg, bin_dir/'ffmpeg.exe')
    os.environ['PATH'] = str(bin_dir) + os.pathsep + os.environ.get('PATH', '')
    checkpoint, = model_dir.glob('*.ckpt')
    config = model_dir/'config.yaml'
    if not config.is_file():
        raise ValueError('The local BS-RoFormer configuration is missing.')

    class LocalSeparator(Separator):
        def download_model_files(self, model_filename):
            return model_filename, 'MDXC', 'BS-RoFormer Dereverb', str(checkpoint), str(config)

    separator = LocalSeparator(model_file_dir=str(model_dir), output_dir=str(output), output_format='WAV')
    separator.load_model(checkpoint.name)
    separator.separate(source)
    names = sorted(path.name for path in output.glob('*.wav'))
    if not names:
        raise RuntimeError('The separator returned no audio stems.')
    (output/'stems.json').write_text(json.dumps(names), encoding='utf-8')


if __name__ == '__main__':
    dereverb(*sys.argv[1:])

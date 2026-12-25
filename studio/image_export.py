"""Desktop image exports, with real format conversion and source preservation."""
import os
import tempfile
from pathlib import Path

FORMATS = {
    'png': ('PNG', '.png', 'PNG image'),
    'jpg': ('JPEG', '.jpg', 'JPEG image (white background)'),
    'webp': ('WEBP', '.webp', 'WebP image'),
}


def encode_image(source, destination, fmt, *, pixel_limit=None):
    """Encode one supported still image from a path or already opened stream."""
    from PIL import Image, ImageOps
    if fmt not in FORMATS:
        raise ValueError('Choose PNG, JPEG, or WebP.')
    encoding = FORMATS[fmt][0]
    with Image.open(source, formats=('PNG','JPEG','WEBP')) as original:
        if pixel_limit is not None and (original.width * original.height > pixel_limit or max(original.size)>16384):
            raise ValueError('Image too large to convert on a phone. Download the original or export on your PC.')
        if getattr(original, 'n_frames', 1) != 1:
            raise ValueError('Animated images cannot be exported as a single image.')
        if original.format not in {'PNG', 'JPEG', 'WEBP'}:
            raise ValueError('This image uses an unsupported file format.')
        image = ImageOps.exif_transpose(original)
        info = {}
        if original.info.get('icc_profile'):
            info['icc_profile'] = original.info['icc_profile']
        if fmt == 'jpg':
            if 'A' in image.getbands() or 'transparency' in image.info:
                rgba = image.convert('RGBA')
                canvas = Image.new('RGBA', rgba.size, (255, 255, 255, 255))
                image = Image.alpha_composite(canvas, rgba).convert('RGB')
            else:
                image = image.convert('RGB')
            info.update(quality=95, subsampling=0)
        elif fmt == 'webp':
            image = image.convert('RGBA' if 'A' in image.getbands() or 'transparency' in image.info else 'RGB')
            info.update(lossless=True)
        elif image.mode not in {'1', 'L', 'LA', 'P', 'RGB', 'RGBA', 'I', 'I;16'}:
            image = image.convert('RGBA' if 'A' in image.getbands() else 'RGB')
        image.save(destination, encoding, **info)


def export_image(source, fmt, folder, suggested_name, choose):
    """Choose a destination, then atomically encode without modifying the source."""
    source = Path(source).resolve()
    if fmt not in FORMATS:
        raise ValueError('Choose PNG, JPEG, or WebP.')
    if not source.is_file() or source.suffix.lower() not in {'.png', '.jpg', '.jpeg', '.webp'}:
        raise ValueError('Choose a completed image from Creative Studio.')
    encoding, suffix, label = FORMATS[fmt]
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    choice = choose(str(folder), Path(suggested_name).stem + suffix, (f'{label} (*{suffix})',))
    if not choice:
        return None
    target = Path(choice[0] if isinstance(choice, (tuple, list)) else choice)
    acceptable = {suffix, '.jpeg'} if fmt == 'jpg' else {suffix}
    if target.suffix.lower() not in acceptable:
        # Do not change the native dialog's target after its overwrite confirmation.
        raise ValueError(f'Use the {suffix} filename extension for this format.')
    if target.resolve() == source:
        raise ValueError('Choose a different filename to keep your original image.')
    temporary = None
    try:
        fd, name = tempfile.mkstemp(prefix='.creative-export-', suffix=suffix, dir=target.parent)
        os.close(fd)
        temporary = Path(name)
        encode_image(source, temporary, fmt)
        os.replace(temporary, target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return str(target)

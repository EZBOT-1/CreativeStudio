"""Local image-only dataset preparation; no network or trainer execution."""
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import itertools
import json
import os
import re
import shutil
import stat
import struct
import tempfile
import unicodedata
import uuid
import warnings

_FORMATS = {'.jpg': 'JPEG', '.jpeg': 'JPEG', '.png': 'PNG', '.webp': 'WEBP', '.bmp': 'BMP'}
_ID = re.compile(r'[0-9a-f]{32}\Z')
_DIGEST = re.compile(r'[0-9a-f]{64}\Z')
_MAX_IMAGE = 32 * 1024**2
_MAX_PIXELS = 25_000_000
_MAX_CAPTION = 8192
_MAX_ENTRIES = 2048
_MAX_DIRECTORY_ENTRIES = 8192
_MAX_MANIFEST = 32 * 1024**2
_MAX_PROJECT_BYTES = 2 * 1024**3


def _entry(path, directory=False):
    s = path.lstat()
    if (getattr(s, 'st_file_attributes', 0) & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400)
            or not (stat.S_ISDIR if directory else stat.S_ISREG)(s.st_mode)):
        raise ValueError('Linked paths and non-regular files are not supported.')
    return s


def _directory(path):
    p = Path(path)
    if not p.is_absolute() or '..' in p.parts:
        raise ValueError('Choose an absolute local folder.')
    if str(p).startswith(('\\\\', '//')):
        raise ValueError('Choose a local folder, not a network or device path.')
    for part in itertools.chain(reversed(p.parents), (p,)):
        _entry(part, directory=True)
    return p.resolve(strict=True)


@contextmanager
def _checked_open(path, limit):
    s = _entry(path)
    if s.st_nlink > 1:
        raise ValueError('Hard-linked files are not supported.')
    if s.st_size > limit:
        raise ValueError('File exceeds size limit.')
    with path.open('rb') as stream:
        now = os.fstat(stream.fileno())
        if not os.path.samestat(s, now) or now.st_size != s.st_size:
            raise ValueError('File changed while opening.')
        yield stream


def _read(path, limit):
    with _checked_open(path, limit) as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError('File exceeds size limit.')
    return data


def _normalize_image(data, expected):
    from PIL import Image, ImageOps
    with warnings.catch_warnings():
        warnings.simplefilter('error', Image.DecompressionBombWarning)
        def inspect(img):
            if img.format != expected:
                raise ValueError('Image content does not match its extension.')
            if img.width * img.height > _MAX_PIXELS:
                raise ValueError('Image exceeds 25 megapixels.')
            if getattr(img, 'n_frames', 1) != 1:
                raise ValueError('Animated images are not supported.')
        with Image.open(BytesIO(data), formats=[expected]) as img:
            inspect(img)
            img.verify()
        with Image.open(BytesIO(data), formats=[expected]) as img:
            inspect(img)
            img.load()
            fixed = ImageOps.exif_transpose(img)
            if 'A' in fixed.getbands() or 'transparency' in fixed.info:
                rgba = fixed.convert('RGBA')
                rgb = Image.new('RGB', rgba.size, (255, 255, 255))
                rgb.paste(rgba, (0, 0), rgba.getchannel('A'))
            else:
                rgb = fixed.convert('RGB')
            # Round-trip pixel bytes into a new image so metadata never reaches the export.
            pixels = rgb.tobytes()
            canonical = Image.frombytes('RGB', rgb.size, pixels)
            identity = sha256(f'{rgb.width}x{rgb.height}:'.encode('ascii'))
            identity.update(pixels)
            return canonical, identity.hexdigest()


def _normalized_caption(text):
    if not isinstance(text, str):
        raise ValueError('Caption must be text.')
    if any(unicodedata.category(c) in ('Cc', 'Cs') and c not in '\r\n\t' for c in text):
        raise ValueError('Caption contains invalid control characters.')
    if len(text.encode('utf-8')) > _MAX_CAPTION:
        raise ValueError('Caption exceeds 8 KiB.')
    return ' '.join(text.split())


def _read_caption(path):
    return _normalized_caption(_read(path, _MAX_CAPTION).decode('utf-8-sig', errors='strict'))


def _json_write(path, value):
    data = json.dumps(value, ensure_ascii=True, indent=2).encode('utf-8')
    if len(data) > _MAX_MANIFEST:
        raise ValueError('Dataset manifest exceeds 32 MiB.')
    fd, temp = tempfile.mkstemp(prefix='.manifest-', dir=path.parent)
    temp = Path(temp)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def _split(rows, validation_percent, seed):
    if type(validation_percent) is not int or not 0 <= validation_percent <= 50:
        raise ValueError('Validation must be an integer from 0 through 50 percent.')
    if type(seed) is not int or not -(2**31) <= seed < 2**31:
        raise ValueError('Seed must be a signed 32-bit integer.')
    included = [row for row in rows if not row.get('excluded',False)]
    sorted_rows = sorted(included, key=lambda item: (sha256(f'{seed}:{item["id"]}'.encode()).digest(), item['id']))
    count = 0
    if validation_percent and len(included) > 1:
        count = min(len(included) - 1, max(1, (len(included) * validation_percent + 50) // 100))
    validation_ids = {item['id'] for item in sorted_rows[:count]}
    return [{**item, 'split': ('excluded' if item.get('excluded',False) else
                              'validation' if item['id'] in validation_ids else 'train')}
            for item in sorted(rows, key=lambda x: x['id'])]


def _safe_label(value):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 100:
        raise ValueError('Dataset name must contain 1–100 characters.')
    if any(unicodedata.category(c) in ('Cc', 'Cs') for c in value):
        raise ValueError('Dataset name contains invalid characters.')
    return value.strip()


class TrainingDatasets:
    """Dataset collections are managed below an explicitly configured app directory."""
    def __init__(self, root):
        self.root = Path(root)

    def _root(self, create=False):
        if create:
            parent = _directory(self.root.parent)
            try:
                (parent / self.root.name).mkdir()
            except FileExistsError:
                pass
        return _directory(self.root)

    def _project_path(self, dataset_id):
        if not isinstance(dataset_id, str) or not _ID.fullmatch(dataset_id):
            raise ValueError('Invalid dataset ID.')
        root = self._root()
        return _directory(root / dataset_id)

    def create(self, name, directory, validation_percent=20, seed=42, import_captions=False):
        from PIL import Image
        name = _safe_label(name)
        _split([], validation_percent, seed)
        if type(import_captions) is not bool:
            raise ValueError('Import captions must be true or false.')
        source = _directory(directory)
        intended = _directory(self.root.parent) / self.root.name
        if source == intended or source.is_relative_to(intended) or intended.is_relative_to(source):
            raise ValueError('Select a folder separate from the managed dataset store.')
        dest = self._root(create=True)
        with os.scandir(source) as scan:
            paths = [source / child.name for child in itertools.islice(scan, _MAX_DIRECTORY_ENTRIES + 1)]
        if len(paths) > _MAX_DIRECTORY_ENTRIES:
            raise ValueError('The selected folder contains too many items. Choose a smaller folder.')
        paths.sort(key=lambda p: (p.name.casefold(), p.name))
        files = [path for path in paths if path.suffix.lower() in _FORMATS]
        if len(files) > _MAX_ENTRIES:
            raise ValueError(f'Select a folder with at most {_MAX_ENTRIES} images.')
        captions = {}
        if import_captions:
            for path in paths:
                if path.suffix.lower() == '.txt':
                    captions.setdefault(path.stem.casefold(), []).append(path)
        dataset_id = uuid.uuid4().hex
        staged = Path(tempfile.mkdtemp(prefix='.import-', dir=dest))
        try:
            assets = staged / 'images'
            assets.mkdir()
            rows, warnings_list, identities = [], [], set()
            byte_total = 0
            for path in files:
                try:
                    image, identity = _normalize_image(_read(path, _MAX_IMAGE), _FORMATS[path.suffix.lower()])
                except (ValueError, OSError, SyntaxError, OverflowError, struct.error,
                        Image.DecompressionBombError, Image.DecompressionBombWarning):
                    warnings_list.append({'file': path.name, 'reason': 'Invalid, linked, unsupported or oversized image.'})
                    continue
                with image:
                    if identity in identities:
                        warnings_list.append({'file': path.name, 'reason': 'Duplicate image pixels.'})
                        continue
                    caption = ''
                    matching = captions.get(path.stem.casefold(), [])
                    if len(matching) == 1:
                        try:
                            caption = _read_caption(matching[0])
                        except (ValueError, OSError):
                            warnings_list.append({'file': matching[0].name, 'reason': 'Invalid, linked or oversized UTF-8 caption.'})
                    elif len(matching) > 1:
                        warnings_list.append({'file': path.name, 'reason': 'Multiple matching captions; none imported.'})
                    saved = assets / (identity + '.png')
                    image.save(saved, 'PNG')
                    size = _entry(saved).st_size
                    byte_total += size
                    if byte_total > _MAX_PROJECT_BYTES or size > 3 * _MAX_PIXELS + 1_000_000:
                        raise ValueError('Normalized dataset exceeds the 2 GiB project limit.')
                    with saved.open('rb') as stream:
                        digest = sha256()
                        for block in iter(lambda: stream.read(1024 * 1024), b''):
                            digest.update(block)
                    rows.append({'id': identity, 'source_name': path.name, 'width': image.width,
                                 'height': image.height, 'asset_sha256': digest.hexdigest(), 'caption': caption})
                    identities.add(identity)
            if not rows:
                raise ValueError('No valid images found. Choose a folder with valid photos or artwork.')
            project = {'schema': 1, 'id': dataset_id, 'name': name, 'validation_percent': validation_percent,
                       'seed': seed, 'images': _split(rows, validation_percent, seed), 'import_warnings': warnings_list}
            _json_write(staged / 'manifest.json', project)
            staged.rename(dest / dataset_id)
            return project
        finally:
            if staged.exists():
                shutil.rmtree(staged)

    def load(self, dataset_id):
        directory = self._project_path(dataset_id)
        project = json.loads(_read(directory / 'manifest.json', _MAX_MANIFEST))
        if not isinstance(project, dict) or project.get('schema') != 1 or project.get('id') != dataset_id:
            raise ValueError('Invalid or unsupported dataset manifest.')
        _safe_label(project.get('name'))
        rows = project.get('images')
        if not isinstance(rows, list) or not 1 <= len(rows) <= _MAX_ENTRIES:
            raise ValueError('Invalid dataset image list.')
        identities = set()
        assets = _directory(directory / 'images')
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError('Invalid dataset image record.')
            identity = row.get('id')
            checksum = row.get('asset_sha256')
            width, height = row.get('width'), row.get('height')
            if (not isinstance(identity, str) or not _DIGEST.fullmatch(identity) or identity in identities
                    or not isinstance(checksum, str) or not _DIGEST.fullmatch(checksum)
                    or type(width) is not int or type(height) is not int or min(width, height) < 1
                    or width * height > _MAX_PIXELS):
                raise ValueError('Invalid or duplicate dataset image record.')
            _normalized_caption(row.get('caption'))
            if type(row.get('excluded',False)) is not bool:
                raise ValueError('Invalid dataset exclusion state.')
            _entry(assets / (identity + '.png'))
            identities.add(identity)
        if not any(not row.get('excluded',False) for row in rows):
            raise ValueError('Dataset must retain at least one included image.')
        if rows != _split(rows, project.get('validation_percent'), project.get('seed')):
            raise ValueError('Invalid dataset split.')
        return project

    def write_caption_draft(self, dataset_id, image_id, caption, *, model, revision, allow_existing=False):
        if not isinstance(image_id, str) or not _DIGEST.fullmatch(image_id):
            raise ValueError('Invalid dataset image ID.')
        text = _normalized_caption(caption)
        if not text:
            raise ValueError('No valid caption was suggested.')
        if not isinstance(model,str) or len(model)>120 or not isinstance(revision,str) or len(revision)>100:
            raise ValueError('Invalid caption provenance.')
        project = self.load(dataset_id)
        for row in project['images']:
            if row['id'] != image_id:
                continue
            if (row['caption'].strip() and not allow_existing) or row.get('caption_draft'):
                return False
            row['caption_draft'] = {'text':text,'model':model,'revision':revision,'status':'pending-review'}
            _json_write(self._project_path(dataset_id) / 'manifest.json', project)
            return True
        raise ValueError('That image is not in this dataset.')

    def set_caption(self, dataset_id, image_id, caption):
        """Update only the selected managed caption; never touch source sidecars."""
        if not isinstance(image_id, str) or not _DIGEST.fullmatch(image_id):
            raise ValueError('Invalid dataset image ID.')
        cleaned = _normalized_caption(caption)
        project = self.load(dataset_id)
        for row in project['images']:
            if row['id'] == image_id:
                row['caption'] = cleaned
                row.pop('caption_draft',None)
                _json_write(self._project_path(dataset_id) / 'manifest.json', project)
                return project
        raise ValueError('That image is not in this dataset.')

    def set_exclusion(self, dataset_id, image_id, excluded):
        if (not isinstance(image_id,str) or not _DIGEST.fullmatch(image_id) or type(excluded) is not bool):
            raise ValueError('Choose a valid image and exclusion state.')
        project = self.load(dataset_id)
        for row in project['images']:
            if row['id'] != image_id:
                continue
            row['excluded'] = excluded
            if not any(not item.get('excluded',False) for item in project['images']):
                raise ValueError('Keep at least one image included in the dataset.')
            project['images'] = _split(project['images'],project['validation_percent'],project['seed'])
            _json_write(self._project_path(dataset_id) / 'manifest.json',project)
            return project
        raise ValueError('That image is not in this dataset.')

    def configure(self, dataset_id, validation_percent, seed):
        """Save a changed split without editing managed images."""
        project = self.load(dataset_id)
        project.update(validation_percent=validation_percent, seed=seed,
                       images=_split(project['images'], validation_percent, seed))
        _json_write(self._project_path(dataset_id) / 'manifest.json', project)
        return project

    def list(self):
        if not self.root.exists():
            return []
        summaries = []
        for path in self._root().iterdir():
            if _ID.fullmatch(path.name):
                try:
                    project = self.load(path.name)
                except (ValueError, OSError):
                    continue
                summaries.append({'id': project['id'], 'name': project['name'], 'count': len(project['images'])})
        return sorted(summaries, key=lambda row: (row['name'].casefold(), row['id']))

    def export(self, dataset_id, directory):
        """Create a new Hugging Face ImageFolder dataset under the selected parent."""
        project = self.load(dataset_id)
        source = self._project_path(dataset_id)
        dest = _directory(directory)
        root = self._root()
        if dest == root or dest.is_relative_to(root):
            raise ValueError('Choose an export folder outside the managed dataset store.')
        staged = Path(tempfile.mkdtemp(prefix='.training-', dir=dest))
        final = dest / f'training-{dataset_id[:10]}-{uuid.uuid4().hex[:8]}'
        try:
            counts = {}
            for split in ('train', 'validation'):
                rows = [row for row in project['images'] if row['split'] == split]
                if not rows:
                    continue
                folder = staged / split
                folder.mkdir()
                with (folder / 'metadata.jsonl').open('w', encoding='utf-8', newline='\n') as manifest:
                    for row in rows:
                        filename = row['id'] + '.png'
                        digest = sha256()
                        with _checked_open(source / 'images' / filename, 3 * _MAX_PIXELS + 1_000_000) as stream:
                            with (folder / filename).open('xb') as out:
                                for block in iter(lambda: stream.read(1024 * 1024), b''):
                                    digest.update(block)
                                    out.write(block)
                        if digest.hexdigest() != row['asset_sha256']:
                            raise ValueError('A managed image was modified. Reimport the dataset to repair it.')
                        manifest.write(json.dumps({'file_name': filename, 'text': row['caption']},
                                                  ensure_ascii=False) + '\n')
                counts[split] = len(rows)
            staged.rename(final)
            return {'path': str(final), 'format': 'huggingface-imagefolder', 'counts': counts}
        finally:
            if staged.exists():
                shutil.rmtree(staged)


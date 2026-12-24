"""Local, versioned character profiles. Files stay at their original paths."""
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import stat
import struct
from uuid import uuid4

FORMATS = {
    'reference': {'.png', '.jpg', '.jpeg', '.webp'},
    'model': {'.glb', '.fbx'},
    'rig': {'.glb', '.fbx'},
    'voice': {'.wav', '.flac', '.mp3'},
}
CONSENT = {'not-recorded', 'declared', 'not-permitted'}
LIMITS = {'reference': 12, 'model': 1, 'rig': 1, 'voice': 1}
TEXT = {'name': 100, 'appearance': 4000, 'clothing': 4000, 'personality': 4000}


def _stamp():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _text(value, maximum):
    if not isinstance(value, str) or len(value) > maximum or any(ord(c) < 32 and c not in '\n\t\r' for c in value):
        raise ValueError('Invalid text or text exceeds the allowed length.')
    return value.strip()


def _file_props(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400 or not info.st_size:
        raise ValueError('Choose an existing, nonempty regular file (not a link).')
    return info


def _format(path, role, info):
    ext = path.suffix.lower()
    if ext not in FORMATS[role]:
        raise ValueError('Choose a supported file type for ' + role + '.')
    with path.open('rb') as source:
        sig = source.read(32)
        if ext == '.glb':
            # Check the container, JSON chunk, mesh or skin declaration, and
            # limit metadata reads. Do not interpret external URIs or buffers.
            if len(sig) < 20:
                raise ValueError('Invalid GLB file.')
            magic, version, total, size, kind = struct.unpack('<4sIIII', sig[:20])
            if (magic, version, kind) != (b'glTF', 2, 0x4E4F534A) or total != info.st_size or size > min(4_000_000, total-20):
                raise ValueError('Invalid or oversized GLB metadata.')
            source.seek(20)
            try:
                gltf = json.loads(source.read(size))
            except (ValueError, UnicodeDecodeError) as exc:
                raise ValueError('Invalid GLB JSON.') from exc
            if not isinstance(gltf, dict):
                raise ValueError('Invalid GLB metadata.')
            key = 'skins' if role == 'rig' else 'meshes'
            if not isinstance(gltf.get(key), list) or not gltf[key]:
                raise ValueError('GLB does not declare a ' + ('skin' if role == 'rig' else 'mesh') + '.')
            return ext, 'skin-declared' if role == 'rig' else 'mesh-declared'
    signatures = {
        '.png': sig.startswith(b'\x89PNG\r\n\x1a\n'),
        '.jpg': sig.startswith(b'\xff\xd8\xff'),
        '.jpeg': sig.startswith(b'\xff\xd8\xff'),
        '.webp': sig.startswith(b'RIFF') and sig[8:12] == b'WEBP',
        '.wav': sig.startswith(b'RIFF') and sig[8:12] == b'WAVE',
        '.mp3': sig.startswith(b'ID3') or len(sig) > 1 and sig[0] == 255 and sig[1] & 0xe0 == 0xe0,
        '.flac': sig.startswith(b'fLaC'),
        '.fbx': sig.startswith(b'Kaydara FBX Binary  \x00\x1a\x00') or sig.startswith(b'; FBX'),
    }
    if not signatures.get(ext):
        raise ValueError('File header does not match the selected format.')
    return ext, 'format-only'


def picked(path, role):
    """Call only with a native-dialog result or a trusted generated reference."""
    if role not in FORMATS:
        raise ValueError('Unknown character asset role.')
    path = Path(path)
    if not path.is_absolute():
        raise ValueError('Choose a file using Browse.')
    try:
        _file_props(path)
        resolved = path.resolve(strict=True)
        if resolved != path:
            raise ValueError('Choose the original file rather than a linked path.')
        props = _file_props(resolved)
        ext, compatibility = _format(resolved, role, props)
    except OSError as exc:
        raise ValueError('The selected file is unavailable.') from exc
    return {'id': uuid4().hex, 'path': str(resolved), 'name': resolved.name, 'role': role,
            'format': ext, 'size': props.st_size, 'mtime_ns': props.st_mtime_ns,
            'compatibility': compatibility}


def public_asset(asset):
    record = {k:v for k,v in asset.items() if k not in {'path', 'mtime_ns'}}
    try:
        props = _file_props(Path(asset['path']))
        record['status'] = 'available' if (props.st_size, props.st_mtime_ns) == (asset['size'], asset['mtime_ns']) else 'changed'
    except (OSError, ValueError):
        record['status'] = 'unavailable'
    return record


class Characters:
    def __init__(self, app):
        self.db = Path(app) / 'character-library.sqlite3'

    def _open(self):
        db = sqlite3.connect(self.db, timeout=8)
        try:
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('CREATE TABLE IF NOT EXISTS characters (id TEXT PRIMARY KEY, current INTEGER NOT NULL, name TEXT NOT NULL, updated TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS revisions (id TEXT NOT NULL REFERENCES characters(id), version INTEGER NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(id,version))')
            db.commit()
        except Exception:
            db.close()
            raise
        return db

    def list(self):
        with closing(self._open()) as db:
            return [dict(id=i, version=v, name=n, updated_at=u) for i,v,n,u in
                    db.execute('SELECT id,current,name,updated FROM characters ORDER BY updated DESC, name')]

    def get(self, ident, version=None):
        with closing(self._open()) as db:
            row = db.execute('SELECT r.payload FROM revisions r JOIN characters c ON c.id=r.id WHERE r.id=? AND r.version=COALESCE(?,c.current)', (ident,version)).fetchone()
        if row is None:
            raise ValueError('That character version is unavailable.')
        profile = json.loads(row[0])
        profile['assets'] = [public_asset(asset) for asset in profile['assets']]
        return profile

    def reference_bytes(self, ident, version, asset_id):
        """Read only an explicitly selected still image from the exact saved profile revision."""
        import os
        if any(not isinstance(x,str) or len(x)!=32 or any(c not in '0123456789abcdef' for c in x)
               for x in (ident,asset_id)) or type(version) is not int or not 1<=version<=2**31-1:
            raise ValueError('Choose a saved character image from the profile.')
        with closing(self._open()) as db:
            record=db.execute('SELECT payload FROM revisions WHERE id=? AND version=?',(ident,version)).fetchone()
        if record is None:
            raise ValueError('That character version is unavailable.')
        asset=next((a for a in json.loads(record[0])['assets'] if a['id']==asset_id and a['role']=='reference'),None)
        if asset is None:
            raise ValueError('Choose an appearance reference in this saved profile.')
        path=Path(asset['path'])
        try:
            before=_file_props(path)
            if path.resolve(strict=True)!=path or (before.st_size,before.st_mtime_ns)!=(asset['size'],asset['mtime_ns']):
                raise ValueError('This image changed. Choose it again in the profile.')
            if before.st_size>16*1024**2:
                raise ValueError('Choose an appearance image below 16 MB.')
            with path.open('rb') as stream:
                opened=os.fstat(stream.fileno())
                if (opened.st_dev,opened.st_ino,opened.st_size,opened.st_mtime_ns)!=(before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns):
                    raise ValueError('This image changed while it was being opened.')
                content=stream.read(16*1024**2+1)
                checked=os.fstat(stream.fileno())
                if len(content)!=before.st_size or (checked.st_size,checked.st_mtime_ns)!=(opened.st_size,opened.st_mtime_ns):
                    raise ValueError('This image changed while it was being read.')
        except OSError as exc:
            raise ValueError('The selected appearance reference is no longer available.') from exc
        return asset['name'],content

    def reference_image(self, ident, version, asset_id, preview=False):
        import base64
        from io import BytesIO
        from PIL import Image, ImageOps
        name,content=self.reference_bytes(ident,version,asset_id)
        with Image.open(BytesIO(content),formats=['PNG','JPEG','WEBP']) as image:
            if image.width>8192 or image.height>8192 or image.width*image.height>16_000_000 or getattr(image,'n_frames',1)!=1:
                raise ValueError('Choose a still image up to 16 megapixels and 8192 pixels per side.')
            # Draft dimensions are deliberately bounded; full Image Editing uses the source size.
            decoded=ImageOps.exif_transpose(image)
            if preview:
                decoded.thumbnail((900,900))
            output=BytesIO()
            decoded.convert('RGBA').save(output,format='PNG')
        if output.tell()>(5 if preview else 27)*1024**2:
            raise ValueError('This image is too large to preview or transfer at this quality.')
        return {'name':name,'url':'data:image/png;base64,'+base64.b64encode(output.getvalue()).decode('ascii')}

    def save(self, data, pending, project_ids=()):
        if not isinstance(data,dict):
            raise ValueError('Invalid character profile.')
        fields = {key:_text(data.get(key,''), size) for key,size in TEXT.items()}
        if not fields['name']:
            raise ValueError('Enter a character name.')
        project = data.get('project_id') or None
        if project is not None and (not isinstance(project,str) or project not in project_ids):
            raise ValueError('Choose an existing CreativeStudio project.')
        consent = data.get('voice_consent', 'not-recorded')
        if not isinstance(consent,str) or consent not in CONSENT:
            raise ValueError('Choose a valid voice consent status.')
        note = _text(data.get('voice_consent_note',''), 2000) if consent == 'declared' else ''
        if consent == 'declared' and not note:
            raise ValueError('Record who granted permission and what it covers. This does not enable voice generation.')
        ids = data.get('asset_ids', [])
        if not isinstance(ids,list) or len(ids) > sum(LIMITS.values()) or any(not isinstance(i,str) for i in ids):
            raise ValueError('Invalid character asset list.')
        ident, current = data.get('id'), data.get('version')
        if ident is not None and (not isinstance(ident,str) or type(current) is not int):
            raise ValueError('Reopen the character profile before saving.')
        with closing(self._open()) as db:
            with db:
                db.execute('BEGIN IMMEDIATE')
                old = {}
                if ident is None:
                    ident, current = uuid4().hex, 0
                else:
                    row = db.execute('SELECT c.current,r.payload FROM characters c JOIN revisions r ON c.id=r.id AND c.current=r.version WHERE c.id=?',(ident,)).fetchone()
                    if row is None or row[0] != current:
                        raise ValueError('This profile changed. Reopen it before saving.')
                    old = {asset['id']:asset for asset in json.loads(row[1])['assets']}
                assets, counts, seen = [], {}, set()
                for asset_id in dict.fromkeys(ids):
                    asset = old.get(asset_id)
                    if asset is None:
                        asset = pending.get(asset_id)
                        if asset is None:
                            raise ValueError('Choose the asset again using Browse.')
                        fresh = picked(asset['path'],asset['role'])
                        if (fresh['size'],fresh['mtime_ns']) != (asset['size'],asset['mtime_ns']):
                            raise ValueError('A selected asset changed. Choose it again.')
                    key = (asset['role'],asset['path'].casefold())
                    if key in seen:
                        continue
                    seen.add(key)
                    role = asset['role']
                    counts[role] = counts.get(role,0)+1
                    if counts[role] > LIMITS[role]:
                        raise ValueError('Too many files for ' + role + '.')
                    assets.append(asset)
                voice_id = next((item['id'] for item in assets if item['role']=='voice'), None)
                if consent == 'declared' and (voice_id is None or data.get('voice_consent_asset_id') != voice_id):
                    raise ValueError('Confirm permission for this specific voice reference.')
                version, updated = current+1, _stamp()
                record = {**fields,'schema':1,'id':ident,'version':version,'updated_at':updated,
                          'project_id':project,'assets':assets,'voice_consent':consent,
                          'voice_consent_note':note,'voice_consent_asset_id':voice_id if consent == 'declared' else None,
                          'voice_generation_enabled':False}
                db.execute('INSERT INTO characters(id,current,name,updated) VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET current=excluded.current,name=excluded.name,updated=excluded.updated',
                           (ident,version,fields['name'],updated))
                db.execute('INSERT INTO revisions VALUES(?,?,?)',(ident,version,json.dumps(record,ensure_ascii=False)))
        return self.get(ident,version)


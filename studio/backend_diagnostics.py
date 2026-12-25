"""Local-only backend health and bounded, redacted diagnostic tails.

Only fixed Creative Studio log locations are accepted, never a caller path.
Read-only inventory is not a dependency import, engine execution or inference test.
"""
from pathlib import Path
import os
import re
import stat

LOGS = {
    'comfy': ('ComfyUI engine', 'logs/engine-8188.log'),
    'pixel': ('PixelArtistry engine', 'logs/engine-8190.log'),
    'hi3d': ('Hi3D engine', 'logs/engine-8191.log'),
    'llm': ('Ollama engine', 'logs/engine-11435.log'),
    'music': ('ACE-Step engine', 'logs/engine-7865.log'),
    'legacy-voice': ('Legacy Qwen voice engine', 'logs/engine-7864.log'),
    'setup': ('Backend setup (all modules)', 'engine-setup.log'),
    'interface': ('Interface errors', 'logs/interface-errors.log'),
    'desktop': ('Desktop runtime', 'logs/desktop-crash.log'),
}
LOG_LIMIT = 24 * 1024
LINE_LIMIT = 200
ENV_SECRETS = ('HF_TOKEN','HUGGING_FACE_HUB_TOKEN','OPENAI_API_KEY','ANTHROPIC_API_KEY',
               'NGROK_AUTHTOKEN','GITHUB_TOKEN','GH_TOKEN','HF_API_TOKEN','ELEVENLABS_API_KEY')
REPARSE = getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0)

def _safe_file(path, app):
    # Deny junctions, links, hardlinks, and non-files along the allowlisted path.
    try:
        if path.resolve(strict=True) != path or not path.is_relative_to(app):
            return None
        for parent in (path, *path.parents):
            info = parent.lstat()
            if parent.is_symlink() or getattr(info, 'st_file_attributes', 0) & REPARSE:
                return None
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            return None
        return info
    except (OSError, ValueError):
        return None

def _redact(text, app):
    from accounts import token
    # Failure to read a secure credential store is not a reason to expose raw logs.
    try:
        account_secret = token(app)
    except Exception:
        return '[Log hidden: credential redaction unavailable.]'
    for secret in (account_secret, *(os.environ.get(key) for key in ENV_SECRETS)):
        if isinstance(secret, str) and len(secret) >= 6:
            text = text.replace(secret, '[redacted]')
    text = re.sub(r'(?im)^.*\b(?:authorization|cookie|set-cookie|api[_ -]?key|access[_ -]?token|refresh[_ -]?token|auth[_ -]?token|password|secret[_ -]?key|(?:hf|ngrok|github)[_ -]?token)\b["\x27]?\s*[:=].*$',
                  '[redacted credential line]', text)
    text = re.sub(r'(?i)\b(?:hf_[\w-]{8,}|sk-[\w-]{12,}|gh[pousr]_[\w-]{8,}|github_pat_[\w-]{8,}|bearer\s+[\w./+=-]{8,})\b', '[redacted]', text)
    text = re.sub(r'(?i)https?://[^\s<>"\']+', '[redacted URL]', text)
    text = re.sub(r'(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b', '[redacted email]', text)
    # Preserve no absolute path: quoted paths can include spaces; unquoted
    # paths are common in package errors; redact whole path-bearing lines if
    # boundary ambiguity would otherwise leave a personal filename exposed.
    text = re.sub(r'(?im)^.*(?:\b[a-z]:[\\/]|\\\\[^\s\\]+\\|/(?:home|Users|mnt|tmp|var|opt|srv|private)/).*$',
                  '[redacted local path line]', text)
    text = re.sub(r'[\x00-\x08\x0b-\x0c\x0e-\x1f\x7f]', '', text)
    return text

def available_logs(app):
    raw = Path(app).absolute()
    return [{'id': key, 'name': label, 'available': _safe_file(raw / relative, raw) is not None}
            for key, (label, relative) in LOGS.items()]

def read_log(app, source):
    if not isinstance(source, str) or source not in LOGS:
        raise ValueError('Choose a listed local diagnostic log.')
    app = Path(app).absolute()
    label, relative = LOGS[source]
    path = app / relative
    before = _safe_file(path, app)
    if before is None:
        return {'name': label, 'available': False, 'text': 'No app-managed log is available yet.', 'truncated': False}
    try:
        flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0)
        with os.fdopen(os.open(path, flags), 'rb') as stream:
            opened = os.fstat(stream.fileno())
            after = _safe_file(path, app)
            if after is None or not os.path.samestat(before, opened) or not os.path.samestat(after, opened):
                raise OSError('Log location changed')
            size = stream.seek(0, 2)
            if size > LOG_LIMIT:
                stream.seek(size - LOG_LIMIT)
            else:
                stream.seek(0)
            data = stream.read(LOG_LIMIT)
        # Drop the potentially partial initial line; never show a partial
        # credential or path whose identifying prefix was truncated.
        if size > LOG_LIMIT:
            data = data.partition(b'\n')[2]
        all_lines = data.decode('utf-8', errors='replace').splitlines()
        truncated = size > LOG_LIMIT or len(all_lines) > LINE_LIMIT
        text = _redact('\n'.join(all_lines[-LINE_LIMIT:]), app)
        return {'name': label, 'available': True, 'text': text or 'No complete log lines in the selected tail.',
                'truncated': truncated}
    except OSError:
        return {'name': label, 'available': False, 'text': 'This log is unavailable or changed while reading. Try refresh.', 'truncated': False}

# Display only documented runtime identities, not a full local path; names and
# settings shared intentionally are not marketed as one env per modality.
ENGINE_ENV = {
    'comfy': ('Dedicated ComfyUI Python (shared by its image, 3D and video workflows)', 'comfy'),
    'pixel': ('Dedicated PixelArtistry Python; separate from standard ComfyUI', 'pixel'),
    'llm': ('Separate Ollama service; no Python packages shared with image or audio engines', 'llm'),
    'music': ('Dedicated ACE-Step virtual environment', 'music'),
    'breeze': ('Voice runtime; shared with reference transcription', 'legacy-voice'),
    'transcription': ('Voice runtime; shared with Breeze', 'legacy-voice'),
    'editor': ('FFmpeg / video-editing runtime or system FFmpeg', 'setup'),
    'postprocessing': ('Dedicated post-processing Python', 'setup'),
    'rigging': ('Dedicated UniRig virtual environment', 'setup'),
    'wangp': ('WanGP runtime; externally connected or managed', 'setup'),
    'hi3d': ('Separate Hi3D process and nodes; uses compatible ComfyUI Python', 'hi3d'),
    'manual': ('Standalone Blender executable; may be an existing installation', 'setup'),
}
PROBES = {'comfy':'ComfyUI', 'pixel':'PixelArtistry', 'llm':'Ollama'}

def describe(row, live):
    ident = row.get('id', '')
    group, _, kind = ident.partition(':')
    log = 'setup'
    if group == 'engine':
        environment, log = ENGINE_ENV.get(kind, ('Shared or not independently verified', 'setup'))
    elif group == 'native':
        if kind == 'transformers-tts':
            environment = 'Dedicated universal audio runtime; shared by supported audio adapters'
        elif kind == 'zonos3-ggml':
            environment = 'Bundled native runtime; no shared Python packages'
        else:
            environment = 'Dedicated native backend runtime'
    elif group == 'special':
        environment = ('Dedicated Direct3D-V3 runtime' if kind == 'direct3d11' else
                       'Uses connected WanGP runtime; no separate Paint environment claimed')
    elif group == 'upstream':
        environment = 'Dedicated backend virtual environment; integration checked separately'
    elif group == 'custom':
        environment = 'User-connected or custom server; dependency isolation not verified by Creative Studio'
    else:
        environment = 'Existing discovered folder; environment isolation not verified'
    ready = bool(row.get('installed'))
    if group == 'engine' and kind in PROBES:
        if PROBES[kind] in live:
            health = 'Local server replied (inference not tested)'
        elif ready:
            health = 'Files detected; local server did not reply (it may be idle or stopped)'
        else:
            health = 'Setup files not detected'
    elif group == 'custom':
        health = 'Connection previously verified' if ready else 'Connection not verified'
    else:
        health = 'Setup files detected (inference not tested)' if ready else 'Setup not detected or incomplete'
    if group == 'custom':
        next_step = 'Start the intended local server and use Verify. The app does not repair that external environment.'
    elif group == 'detected':
        next_step = 'Use Verify to check folder presence; follow that backend’s own setup instructions.'
    elif row.get('block'):
        next_step = 'Review the backend setup requirements before attempting repair.'
    elif group == 'special' and kind == 'paint':
        next_step = 'Review the connected WanGP runtime and Paint model folder.'
    elif ready:
        next_step = 'Use Verify to check this backend. Review the specific setup/repair option if the check fails; other runtimes need not be reinstalled.'
    else:
        next_step = 'Review Install for this backend only. Model weights are managed separately.'
    return {'name': (str(row.get('name','Backend'))[:160] if group not in {'custom','detected'} else 'Custom / existing backend'),
            'environment': environment, 'health': health, 'next_step': next_step, 'preferred_log': log}


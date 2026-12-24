"""Export a bounded, local report of Creative Studio failures."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import re
import shutil


def log_tail(path, parent, limit=48 * 1024):
    try:
        if not path.is_file() or not path.resolve().is_relative_to(parent.resolve()):
            return ''
        with path.open('rb') as stream:
            size = stream.seek(0, 2)
            stream.seek(max(0, size - limit))
            data = stream.read(limit)
        return ('[earlier log lines omitted]\n' if size > limit else '') + data.decode('utf-8', errors='replace')
    except OSError:
        return '[log could not be read]'


def build_report(app, hardware, tasks):
    from accounts import token
    from runtime_setup import installed_components

    app = Path(app)
    root = app.parent
    secrets = [token(app), os.environ.get('HF_TOKEN'), os.environ.get('HUGGING_FACE_HUB_TOKEN')]

    def redact(value):
        for secret in filter(None, secrets):
            value = value.replace(secret, '[redacted]')
        value = re.sub(r'(?i)\bhf_[a-z0-9_-]{8,}\b', '[redacted]', value)
        value = re.sub(r'(?im)\b(?:authorization|cookie|set-cookie)\s*[:=][^\r\n]+', '[redacted header]', value)
        value = re.sub(r'(?i)(https?://[^\s<>"?]+)\?[^\s<>"]+', r'\1?[redacted]', value)
        for path, label in ((app, '<app>'), (root, '<studio data>'), (Path.home(), '<user folder>')):
            if path == path.parent:
                continue
            for form in {str(path), path.as_posix()}:
                value = re.sub(re.escape(form), lambda _: label, value, flags=re.I)
        return re.sub(r'(?i)([a-z]:[\\/]Users[\\/])[^\\/\r\n"<>]+', r'\1<user>', value)

    version_file = app/'studio-version.ini'
    version = log_tail(version_file, app, 512).strip()
    disk = shutil.disk_usage(root)
    info = {key: hardware[key] for key in ('cpu', 'gpus', 'ram_gb', 'cuda_driver_detected', 'cuda_driver_api') if key in hardware}
    info.update(windows=platform.version(), architecture=platform.machine(), free_disk_gb=round(disk.free / 1024**3, 1))
    chunks = ['Creative Studio diagnostics', datetime.now(timezone.utc).isoformat(), version or 'Version unavailable',
              json.dumps(info, indent=2), 'Installed components', json.dumps(installed_components(root), indent=2),
              'Recent task failures']
    for task in tasks[:40]:
        if not isinstance(task, dict) or task.get('status') != 'failed':
            continue
        chunks.extend(str(task.get(key, ''))[:6000] for key in ('title', 'message', 'error_details'))
    for name in ('engine-8188.log', 'engine-8190.log', 'engine-11435.log'):
        content = log_tail(app/'logs'/name, app/'logs')
        if content:
            chunks.extend((name, content))
    jobs = root/'UniRig/jobs'
    try:
        recent = sorted((p for p in jobs.iterdir() if re.fullmatch(r'[0-9a-f]{32}', p.name)
                         and p.is_dir() and p.resolve().is_relative_to(jobs.resolve())),
                        key=lambda p: p.stat().st_mtime, reverse=True)[:3]
    except OSError:
        recent = []
    for index, job in enumerate(recent, 1):
        for stage in range(1, 5):
            content = log_tail(job/f'{stage}.log', jobs, 20 * 1024)
            if content:
                chunks.extend((f'UniRig job {index}, stage {stage}', content))
    return redact('\n\n'.join(chunks)) + '\n'

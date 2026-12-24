"""Read and update explicitly selected local source files."""
from difflib import unified_diff
from hashlib import sha256
from pathlib import Path
import os
import tempfile
from threading import RLock
from uuid import uuid4

SOURCE_TYPES = {'.py', '.js', '.jsx', '.ts', '.tsx', '.html', '.css', '.json', '.md',
                '.txt', '.rs', '.go', '.java', '.cs', '.cpp', '.c', '.h', '.hpp',
                '.gd', '.lua', '.rb', '.php', '.sql', '.toml', '.yaml', '.yml'}


class CodingFiles:
    def __init__(self):
        self.files = {}
        self.reviewed = None
        self.lock = RLock()

    def attach(self, path):
        path = Path(path).resolve(strict=True)
        if path.suffix.lower() not in SOURCE_TYPES or path.name.startswith('.'):
            raise ValueError('Choose a supported source or text file.')
        with self.lock:
            self._read(path)
            ident = uuid4().hex
            self.files[ident] = path
            return {'id': ident, 'name': path.name, 'path': str(path)}

    def _read(self, path):
        with path.open('rb') as file:
            raw = file.read(16001)
        if len(raw) > 16000 or b'\0' in raw:
            raise ValueError('Choose a UTF-8 source file under 16 KB.')
        return raw, raw.decode('utf-8-sig')

    def context(self, ids):
        if not isinstance(ids, list) or len(ids) > 4:
            raise ValueError('Choose at most four source files.')
        with self.lock:
            result = []
            for ident in dict.fromkeys(ids):
                path = self.files[ident]
                _, text = self._read(path)
                result.append({'file': path.name, 'content': text})
            if sum(len(item['content']) for item in result) > 16000:
                raise ValueError('Choose files with at most 16,000 characters in total.')
            return result

    def review(self, ident, text):
        if not isinstance(text, str) or not text.strip() or len(text.encode('utf-8')) > 16000 or '\0' in text:
            raise ValueError('Choose a complete UTF-8 replacement under 16 KB.')
        with self.lock:
            path = self.files[ident]
            raw, original = self._read(path)
            changed = text.replace('\r\n', '\n')
            if '\r\n' in original:
                changed = changed.replace('\n', '\r\n')
            if original.endswith('\n') and not changed.endswith('\n'):
                changed += '\r\n' if '\r\n' in original else '\n'
            diff = ''.join(unified_diff(original.splitlines(keepends=True),
                                        changed.splitlines(keepends=True),
                                        fromfile=path.name, tofile=path.name + ' (proposed)'))
            if not diff:
                raise ValueError('The replacement is identical to the file.')
            ticket = uuid4().hex
            encoding = 'utf-8-sig' if raw.startswith(b'\xef\xbb\xbf') else 'utf-8'
            self.reviewed = (ticket, path, sha256(raw).digest(), changed.encode(encoding))
            return {'ticket': ticket, 'path': str(path), 'diff': diff}

    def apply(self, ticket):
        with self.lock:
            if not self.reviewed or self.reviewed[0] != ticket:
                raise ValueError('Review the proposed changes again.')
            _, path, expected, replacement = self.reviewed
            self.reviewed = None
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
                temporary = Path(file.name)
                try:
                    file.write(replacement)
                    file.close()
                    raw, _ = self._read(path)
                    if sha256(raw).digest() != expected:
                        raise ValueError('The file changed after review. Review the changes again.')
                    os.chmod(temporary, path.stat().st_mode)
                    temporary.replace(path)
                finally:
                    file.close()
                    temporary.unlink(missing_ok=True)
            return 'Applied changes to ' + path.name + '.'

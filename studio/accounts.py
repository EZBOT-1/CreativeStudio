"""Provider credentials encrypted for the current Windows user."""
from pathlib import Path
import os,ctypes,re,requests,tempfile
from ctypes import wintypes

class Blob(ctypes.Structure):
    _fields_=[('size',wintypes.DWORD),('data',ctypes.POINTER(ctypes.c_char))]

def crypt(data,decrypt=False):
    if os.name!='nt':raise RuntimeError('Secure token storage requires Windows DPAPI on this build.')
    buffer=ctypes.create_string_buffer(data);source=Blob(len(data),ctypes.cast(buffer,ctypes.POINTER(ctypes.c_char)));result=Blob()
    dll=ctypes.windll.crypt32;method=dll.CryptUnprotectData if decrypt else dll.CryptProtectData
    method.argtypes=[ctypes.POINTER(Blob),ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,wintypes.DWORD,ctypes.POINTER(Blob)];method.restype=wintypes.BOOL
    if not method(ctypes.byref(source),None,None,None,None,1,ctypes.byref(result)):raise RuntimeError('Windows could not access the protected account credential.')
    try:return ctypes.string_at(result.data,result.size)
    finally:ctypes.windll.kernel32.LocalFree(ctypes.cast(result.data,ctypes.c_void_p))

def _load(app, filename):
    try:return crypt((Path(app)/filename).read_bytes(),True).decode()
    except (OSError,RuntimeError,UnicodeError):return None

def _save(app, filename, value):
    path = Path(app)/filename
    encrypted = crypt(value.encode())
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(encrypted)
            file.close()
            temporary.replace(path)
        finally:
            file.close()
            temporary.unlink(missing_ok=True)

def token(app):
    saved = _load(app, 'hf-account.bin')
    if saved:return saved
    value=os.environ.get('HF_TOKEN')
    if not value:
        try:value=(Path(os.environ.get('HF_HOME',str(Path.home()/'.cache/huggingface')))/'token').read_text().strip()
        except OSError:pass
    return value

def headers(app):
    value=token(app);return {'Authorization':'Bearer '+value} if value else {}

def access_denied(auth,url,name):
    # Distinguish an expired token from a valid account lacking this gated repo.
    status=requests.get('https://huggingface.co/api/whoami-v2',headers=auth,timeout=20,allow_redirects=False).status_code
    if status not in (200,401):
        raise ValueError(f'Hugging Face could not verify your account (HTTP {status}). Retry later. Your saved token is unchanged.')
    return dict(access_required=True,model_url=url,model_name=name,needs_token=status==401,expired=status==401)

def sign_in(app,value):
    value = value.strip() if isinstance(value,str) else ''
    if not isinstance(value,str) or not value.startswith('hf_') or len(value)>500:raise ValueError('Enter a Hugging Face read token.')
    response=requests.get('https://huggingface.co/api/whoami-v2',headers={'Authorization':'Bearer '+value},timeout=20,allow_redirects=False)
    if response.status_code!=200:raise ValueError('Sign-in failed. Check that your token is valid and has read access.')
    name=str(response.json().get('name') or 'Hugging Face user')
    _save(app, 'hf-account.bin', value)
    if _load(app,'hf-account.bin')!=value:
        raise RuntimeError('Windows could not reopen the saved token. Check permissions on the Creative Studio folder.')
    return 'Signed in as '+name+'. Your token is saved for future launches.'

def sign_out(app):
    path=Path(app)/'hf-account.bin'
    if path.is_file():path.unlink()
    return 'Removed the account saved by this app. External Hugging Face CLI and environment credentials remain unchanged.'

def serper_key(app):
    return _load(app, 'serper-account.bin')

def save_serper(app, value):
    value = value.strip() if isinstance(value, str) else ''
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,256}', value):
        raise ValueError('Enter a valid Serper API key.')
    from online_reference import search_google
    try:
        search_google('Google Search', value)
    except requests.RequestException:
        raise RuntimeError('Could not reach Serper to verify the API key. Try again when you are online.') from None
    _save(app, 'serper-account.bin', value)

def clear_serper(app):
    (Path(app)/'serper-account.bin').unlink(missing_ok=True)

"""Local Whisper transcription. Download a pinned, hash-verified bundle once."""
import sys,json,hashlib,tempfile
from pathlib import Path

REPOSITORY='openai/whisper-tiny.en'
REVISION='87c7102498dcde7456f24cfd30239ca606ed9063'
FILES={'model.safetensors','config.json','generation_config.json','preprocessor_config.json',
       'tokenizer.json','tokenizer_config.json','special_tokens_map.json','added_tokens.json',
       'normalizer.json','vocab.json','merges.txt'}

def installed(root):
    folder=Path(root)/'Transcription/whisper-tiny.en'
    return (folder/'verified.json').is_file() and all((folder/name).is_file() for name in FILES)

def prepare(root):
    folder=Path(root)/'Transcription/whisper-tiny.en';folder.mkdir(parents=True,exist_ok=True)
    if installed(root):return folder
    import requests
    response=requests.get(f'https://huggingface.co/api/models/{REPOSITORY}/revision/{REVISION}',
                          params={'blobs':'true'},timeout=40)
    response.raise_for_status()
    model=response.json()
    files={item['rfilename']:item for item in model['siblings'] if item['rfilename'] in FILES}
    if model.get('sha')!=REVISION or files.keys()!=FILES:
        raise ValueError('The pinned transcription model files could not be verified.')
    def verified(path,item):
        size=item['size']
        if not path.is_file() or path.stat().st_size!=size:return False
        expected=(item.get('lfs') or {}).get('sha256')
        digest=hashlib.sha256() if expected else hashlib.sha1(f'blob {size}\0'.encode())
        with path.open('rb') as stream:
            for block in iter(lambda:stream.read(1024*1024),b''):digest.update(block)
        return digest.hexdigest()==(expected or item.get('blobId'))
    for name,item in files.items():
        size=item.get('size',0)
        if not 0<size<=200_000_000:raise ValueError('Unexpected transcription model file size.')
        path=folder/name
        if verified(path,item):continue
        temporary=None
        try:
            with requests.get(f'https://huggingface.co/{REPOSITORY}/resolve/{REVISION}/{name}',
                              stream=True,timeout=(30,120)) as download:
                download.raise_for_status()
                with tempfile.NamedTemporaryFile(dir=folder,suffix='.partial',delete=False) as output:
                    temporary=Path(output.name);received=0
                    for block in download.iter_content(1024*1024):
                        received+=len(block)
                        if received>size:raise ValueError('Unexpected transcription model file size.')
                        output.write(block)
            if not verified(temporary,item):raise ValueError('Transcription file verification failed: '+name)
            temporary.replace(path)
        finally:
            if temporary:temporary.unlink(missing_ok=True)
    (folder/'verified.json').write_text(json.dumps({'repository':REPOSITORY,'revision':REVISION}),encoding='utf-8')
    return folder

def transcribe(root,reference,*,local_only=False):
    import numpy as np,soundfile as sf
    from scipy.signal import resample_poly
    from math import gcd
    if local_only and not installed(root):raise ValueError("Install the local Whisper Tiny English transcription model first.")
    folder=Path(root)/"Transcription/whisper-tiny.en" if local_only else prepare(root)
    audio,rate=sf.read(reference,dtype='float32',always_2d=True);audio=audio.mean(axis=1)
    if not len(audio) or np.max(np.abs(audio))<1e-5:raise ValueError('The reference recording is empty or silent')
    if rate!=16000:
        divisor=gcd(rate,16000);audio=resample_poly(audio,16000//divisor,rate//divisor)
    from transformers import pipeline
    recognizer=pipeline('automatic-speech-recognition',model=str(folder),device=-1,chunk_length_s=25)
    result=recognizer({'array':audio,'sampling_rate':16000})
    text=result['text'].strip()
    if not text:raise ValueError('No speech was recognized. Enter the transcript manually.')
    return text
if __name__=='__main__':
    if sys.argv[1]=='--prepare':
        from scipy.signal import resample_poly
        from transformers import AutoConfig,AutoProcessor
        folder=prepare(sys.argv[2])
        AutoConfig.from_pretrained(folder,local_files_only=True)
        AutoProcessor.from_pretrained(folder,local_files_only=True)
    elif sys.argv[1]=="--local":
        text=transcribe(sys.argv[2],sys.argv[3],local_only=True);Path(sys.argv[4]).write_text(text,encoding="utf-8")
    else:
        text=transcribe(sys.argv[1],sys.argv[2]);Path(sys.argv[3]).write_text(text,encoding='utf-8')

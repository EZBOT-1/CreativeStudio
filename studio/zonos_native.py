"""Draft native ZONOS3 CLI integration; do not enable until real Windows CPU acceptance."""
from pathlib import Path
import hashlib,json,os,re,time
from job_control import run
from voice_audio_tools import VoiceAudioTools,inspect_wav,_local

SOURCE_REVISION='77a3bafdeb2eb2b99d1c15d2bf3339b6062bfc74'
MODEL_REVISION='8843977b1f3340c2bd8d7082692809ad5189e33c'
RUNTIME_MANIFEST_SHA256='0e0e842878e3bf9025b295a7e3e3bd4d7e26ad68bd76ab9bfcaedddb8ee74ae7'
MODEL_FILES={
 'gguf/backbone-ptq.gguf':(663150624,'66fceb6d73a8c30bde80249e4112bb308380ab7f3384fa11c8e4048115e4ceec'),
 'gguf/zac-keep2.gguf':(452325440,'834e5b70b88294afc3c702a478487e0664dcc6b574c16fc6167d72444aabeafd'),
 'gguf/spk-encoder.gguf':(45385728,'9539f340b70be246005403b9c254732e180e85e0b3c57fb1973f0d6bc6c59bdc'),
 'gguf/voices/English/Savannah_en-American_F_1.embedding.npy':(896,'dd81587e66f96fb62da47ef13d5d867de464ca386a83f01b4403cdd19629ca6c')
}
BACKBONE,DECODER,ENCODER,PRESET=MODEL_FILES
def sha(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def _checked_local(base,relative,size=None,digest=None):
    base=Path(base).resolve()
    p=base/relative
    if not p.is_file() or not p.resolve().is_relative_to(base) or p.resolve()!=p or p.is_symlink():
        raise ValueError('Missing or invalid native voice runtime/model file.')
    if size is not None and p.stat().st_size!=size:raise ValueError('The native voice runtime/model file has an unexpected size.')
    if digest and sha(p)!=digest:raise ValueError('The native voice runtime/model file failed integrity verification.')
    return p
def hardware_supported():
    # Microsoft IsProcessorFeaturePresent: SSE4.2=38, AVX=39, AVX2=40, BMI2=60.
    import platform,struct,ctypes
    if os.name!='nt' or platform.machine().casefold() not in ('amd64','x86_64') or struct.calcsize('P')!=8:return False
    try:return all(bool(ctypes.WinDLL('kernel32').IsProcessorFeaturePresent(n)) for n in (38,39,40,60))
    except (OSError,AttributeError):return False
def runtime(app,*,full=False):
    """Only the reviewed bundled build may execute; never arbitrary installed executables."""
    if not hardware_supported():raise ValueError('This native ZONOS3 build needs Windows x64 with AVX2 and BMI2 CPU instruction support.')
    p=Path(app).resolve()/'assets'/'zonos3-ggml'
    m=_checked_local(p,'runtime-manifest.json',digest=RUNTIME_MANIFEST_SHA256)
    data=json.loads(m.read_text(encoding='utf-8'))
    if data.get('source_revision')!=SOURCE_REVISION or data.get('device')!='cpu':raise ValueError('Unrecognized native voice runtime.')
    rows=data.get('files')
    if not isinstance(rows,list) or not rows:raise ValueError('Invalid native voice runtime manifest.')
    found=set()
    for item in rows:
        name=item['path']
        rel=Path(name)
        if rel.is_absolute() or '..' in rel.parts or '\\' in name or name in found:raise ValueError('Invalid native voice runtime manifest path.')
        found.add(name)
        _checked_local(p,name,item['bytes'],item['sha256'] if full else None)
    if 'zonos3-cli.exe' not in found:raise ValueError('Native voice executable is missing.')
    return p/'zonos3-cli.exe'
def ready(app):
    try:runtime(app);return True
    except (OSError,ValueError,TypeError,KeyError):return False
def model_ready(model):
    try:
        for name,(size,_) in MODEL_FILES.items():_checked_local(model,name,size)
        return True
    except (OSError,ValueError):return False
def plan(app):
    exe=runtime(app)
    return {'adapter':'zonos3-ggml','engine':'Bundled official-source ZONOS3 native CPU CLI','device':'cpu','source_revision':SOURCE_REVISION,'model_revision':MODEL_REVISION,'executable':str(exe),'packages':[],'torch_packages':[],'repository_code':False,'trust_remote_code':False,'approval_note':'Verify the bundled native CPU runtime and download only the selected Apache-licensed official GGUF model files.'}
def execute(app,model,folder,prompt,settings,reference,event,mode='generate',job_state=None):
    app=Path(app).resolve();folder=Path(folder).resolve();model=Path(model).resolve()
    if not folder.is_relative_to(app):raise ValueError('Choose an app-owned output folder.')
    exe=runtime(app,full=True)
    for name,(size,digest) in MODEL_FILES.items():_checked_local(model,name,size,digest if mode=='load' else None)
    text='Creative Studio is ready.' if mode=='load' else str(prompt).strip()
    task='tts' if mode=='load' else settings.get('task','tts')
    seed=42 if mode=='load' else settings.get('seed',42)
    if type(seed) not in (int,float) or int(seed)!=seed or not 0<=seed<=2147483647:raise ValueError('Enter a valid nonnegative integer seed.')
    if not text or len(text)>500 or '\0' in text or text=='--request':raise ValueError('Enter a short passage of speech (up to 500 characters).')
    if task not in ('tts','clone') or settings.get('device')=='cuda':raise ValueError('This native ZONOS3 build supports local CPU TTS and speaker-embedding cloning only.')
    output=folder/'speech.wav';folder.mkdir(parents=True,exist_ok=True)
    cmd=[exe,model/BACKBONE,'--cpu','--tts',text,output,'--zac',model/DECODER,'--seed',str(int(seed)),'--max','900']
    env={k:v for k,v in os.environ.items() if not k.startswith('ZONOS3_')}
    env.update(CUDA_VISIBLE_DEVICES='-1',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',SPK_THREADS='4',ZAC_THREADS='4',OMP_NUM_THREADS='4')
    if task=='clone':
        if not reference:raise ValueError('Choose an authorized reference recording.')
        ref=_local(Path(reference),{'.wav'})
        info=inspect_wav(ref)
        if info['duration']>60:raise ValueError('Trim the authorized reference clip to 60 seconds or less.')
        ffmpeg=VoiceAudioTools(app).ffmpeg()
        env['ZONOS3_FFMPEG']=str(ffmpeg)
        cmd+=['--clone',ref,'--speaker-mode','embedding','--spk-encoder',model/ENCODER]
    else:
        if reference and mode!='load':raise ValueError('Reference audio is only accepted for voice cloning.')
        cmd+=['--speaker-embedding',model/PRESET]
    start=time.perf_counter()
    if job_state is not None:job_state.update(message='Running local ZONOS3 CPU speech…',generation_stage='Synthesizing speech',generation_detail='Native CPU model; progress is indeterminate')
    result=run(cmd,event,cwd=exe.parent,timeout=1800,env=env)
    elapsed=time.perf_counter()-start
    log=result.stdout+'\n'+result.stderr;(folder/'worker.log').write_text(log,encoding='utf-8')
    if result.returncode or not output.is_file():raise RuntimeError('The native ZONOS3 CPU worker failed. See Tasks for the local worker log.')
    if not re.search(r'zonos3: backend\s*=\s*CPU(?:\s|\|)',log):raise RuntimeError('The reviewed CPU backend was not confirmed by the native worker.')
    recognized=re.findall(r'tts:\s+(\d+)\s+frames,\s+eos_frame=(-?\d+)',log)
    if not recognized or int(recognized[-1][1])<0:raise RuntimeError('ZONOS3 did not complete its speech before the frame limit. Split the passage into shorter text.')
    info=inspect_wav(output)
    if info['sample_rate']!=44100 or info['channels']!=1 or info['duration']<=0 or info['peak_dbfs']<=-90:raise RuntimeError('The native voice model returned invalid or silent audio.')
    metrics={'device':'cpu','adapter':'zonos3-ggml','dtype':'GGUF Q4-experts/Q8-mixers','configuration':{'task':task,'seed':int(seed)},'wall_seconds':elapsed,'audio_duration_s':info['duration'],'total_real_time_factor':elapsed/info['duration'],'sample_rate':44100,'channels':1,'streaming':False,'note':'Wall time includes model loading, synthesis and decoding; no separate generation or first-audio measurement exposed.'}
    if mode=='load':metrics['validation']='real native CPU speech generated from official preset'
    (folder/'metrics.json').write_text(json.dumps(metrics),encoding='utf-8')
    return {'result':str(output),'metrics':metrics,'url':output.relative_to(app).as_posix()}

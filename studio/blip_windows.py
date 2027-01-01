from pathlib import Path
import sys,os,site,json,time

def read_tower(directory,kind):
    """Map published EMA weights read-only. Windows reserves commit for writable mappings."""
    import torch, mmap, math, warnings
    from blip3d.train import ckpt
    path=Path(directory)/'model.safetensors'
    if not str(directory).endswith('_ema') or path.with_name('ema.safetensors').exists():
        return ckpt.tower_state(directory,kind,use_ema=True)
    types={'C64':torch.complex64,'F32':torch.float32,'F16':torch.float16,'BF16':torch.bfloat16,'I64':torch.int64,'I32':torch.int32,'BOOL':torch.bool,'F64':torch.float64}
    with path.open('rb') as f:
        n=int.from_bytes(f.read(8),'little')
        if not 0<n<=16777216:raise ValueError('Invalid BLIP checkpoint header')
        header=json.loads(f.read(n))
        header.pop('__metadata__',None)
        mapping=mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ)
    sd={}
    cursor=0
    with warnings.catch_warnings():
        warnings.filterwarnings('ignore',message='The given buffer is not writable')
        for name,info in sorted(header.items(),key=lambda p:p[1]['data_offsets'][0]):
            dtype=types[info['dtype']]
            lo,hi=info['data_offsets']
            shape=info['shape']
            count=math.prod(shape)
            if lo!=cursor or hi-lo!=count*dtype.itemsize or hi+n+8>len(mapping) or any(x<0 for x in shape):
                raise ValueError('Invalid BLIP weight '+name)
            cursor=hi
            sd[name]=torch.frombuffer(mapping,dtype=dtype,count=count,offset=8+n+lo).reshape(shape) if count else torch.empty(shape,dtype=dtype)
    if cursor+8+n!=len(mapping):raise ValueError('Incomplete BLIP checkpoint')
    return ckpt.from_v12(sd,kind) if ckpt.is_v12(sd) else sd

def load_sequential(kind,ckpt_dir,device,layout,resolution=512):
    from accelerate import init_empty_weights
    from blip3d.models import flows as F
    import torch
    if kind=='ss':return F.load_tower(kind,ckpt_dir,device=device,layout=layout)
    with init_empty_weights():
        flow=F.build_flow(kind,resolution=resolution)
    sd=read_tower(ckpt_dir,kind)
    values={}
    for name,param in flow.state_dict().items():
        values[name]=sd.pop('flow.'+name).to(device=device,dtype=param.dtype)
    flow.load_state_dict(values,strict=True,assign=True)
    conn=F.Connector()
    conn.load_state_dict({k[10:]:v for k,v in sd.items() if k.startswith('connector.')},strict=True)
    views=F.ViewCodes(table=sd['views.table']).to(device) if 'views.table' in sd else None
    return F.Tower(kind,flow.to(device).eval().requires_grad_(False),conn.to(device).eval().requires_grad_(False),views)

def block_attention(q,k,v,attn_bias=None,**kwargs):
    import torch
    if kwargs or q.shape[0]!=1:raise ValueError('Unexpected sparse attention layout')
    def run(a,b,c):
        return torch.nn.functional.scaled_dot_product_attention(a.transpose(1,2),b.transpose(1,2),c.transpose(1,2)).transpose(1,2)
    if attn_bias is None:return run(q,k,v)
    qs=attn_bias.q_seqinfo.seqstart_py
    ks=attn_bias.k_seqinfo.seqstart_py
    if len(qs)!=len(ks) or qs[-1]!=q.size(1) or ks[-1]!=k.size(1):raise ValueError('Inconsistent sparse blocks')
    return torch.cat([run(q[:,a:b],k[:,c:d],v[:,c:d]) for a,b,c,d in zip(qs,qs[1:],ks,ks[1:])],dim=1)

def warm_file(path,max_blocks=1024):
    """Best-effort read-only Windows file cache. No extra weight tensors or GPU allocations."""
    import threading,ctypes
    stop=threading.Event()
    def low_memory():
        class Memory(ctypes.Structure):
            _fields_=[('length',ctypes.c_uint32),('load',ctypes.c_uint32),('total',ctypes.c_uint64),
                      ('available',ctypes.c_uint64),('rest',ctypes.c_uint64*5)]
        capacity=Memory()
        capacity.length=ctypes.sizeof(capacity)
        return not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(capacity)) or capacity.available<max(14*1024**3,capacity.total//4)
    def read():
        try:
            if os.name!='nt' or low_memory():return
            block=bytearray(4*1024**2)
            with path.open('rb',buffering=0) as f:
                for index in range(max_blocks):
                    if stop.is_set() or index%32==0 and low_memory() or not f.readinto(block):break
        except (AttributeError,OSError):pass
    thread=threading.Thread(target=read,daemon=True)
    thread.start()
    return stop

def blip(folder,dest,res,seed,geometry,text,*images):
    import gc
    started=time.monotonic()
    stages={}
    root=Path(folder)
    repo=Path(os.environ['BLIP_REPO'])
    sys.path.insert(0,str(repo))
    config=Path(dest)/'paths.json'
    config.write_text(json.dumps(dict(data_root='',manifests='',runs=folder,hf_cache=folder,
        trellis2_ckpt=str(root/'decoders'),ss_decoder=str(root/'decoders/ckpts/ss_dec_conv3d_16l8_fp16'))))
    os.environ.update(HF_HUB_OFFLINE='1',BLIP3D_PATHS=str(config))
    from blip3d.utils import backend
    backend.setup('eval',attn='sdpa')
    os.environ.update(SPARSE_ATTN_BACKEND='xformers',FUSED_MODULATE='0')
    import xformers.ops as xops
    xops.memory_efficient_attention=block_attention
    import torch
    from blip3d.infer import pipeline as P
    class Towers(dict):
        current=None
        tower=None
        prefetch=None
        def release(self):
            if self.prefetch is not None:self.prefetch.set()
            self.tower=self.current=None
            pipe.encoder=None
            gc.collect()
            torch.cuda.empty_cache()
        def __getitem__(self,k):
            if k not in self:raise KeyError(k)
            if self.current!=k:
                self.release()
                print(k,flush=True);Path(dest,"stage.txt").write_text(k)
                loading=time.monotonic()
                self.tower=load_sequential(k.split('_')[0],str(root/(k+'_ema')),device='cuda',layout='released',**({'resolution':1024} if '_1024' in k else {}))
                torch.cuda.synchronize()
                stages[k]=time.monotonic()-loading
                self.current=k
                index=keys.index(k)
                if index+1<len(keys) and os.environ.get('CREATIVE_BLIP_PREFETCH','1')=='1':
                    self.prefetch=warm_file(root/(keys[index+1]+'_ema')/'model.safetensors')
            return self.tower
    high=res=='1024'
    keys=['ss','shape']+(['shape_1024']+([] if geometry=='1' else ['tex_1024']) if high else ['tex'])
    towers=Towers.fromkeys(keys)
    pipe=P.Pipeline('cascade_1024' if high else 'separate',towers=towers)
    hr=None
    if text:prep=pipe.prep_text(text)
    elif len(images)==1:
        prep=pipe.prep_render(images[0])
        if high:hr=pipe.prep_render(images[0],dino_size=1024)
    else:prep=pipe.prep_renders(images)
    prepared=time.monotonic()
    with torch.inference_mode():
        lat=pipe.generate(prep,seed=int(seed),prep_1024=hr)
        towers.release()
        if lat.info.get('empty'):raise ValueError('Empty geometry. Try another seed.')
        if high and lat.info.get('resolution',1024)!=1024:raise RuntimeError('Requested 1024 geometry could not be retained.')
        print('export',flush=True)
        export=time.monotonic()
        Path(dest,'stage.txt').write_text('export')
        from safetensors.torch import save_file
        save_file({k:getattr(lat,k).contiguous() for k in ('coords','shape_raw','tex_raw')},str(Path(dest,'latents.safetensors')))
        files=pipe.export(lat,dest)
        Path(files['shape_glb' if geometry=='1' else 'glb']).rename(Path(dest)/'model.glb')


    stats=dict(device='cuda',tower_load_seconds=stages,preparation_seconds=prepared-started,
               generation_seconds=export-prepared,export_seconds=time.monotonic()-export,
               peak_allocated_vram_gb=torch.cuda.max_memory_allocated()/2**30,
               peak_reserved_vram_gb=torch.cuda.max_memory_reserved()/2**30)
    Path(dest,'blip-metrics.json').write_text(json.dumps(stats),encoding='ascii')
    print('Peak reserved MiB',torch.cuda.max_memory_reserved()/2**20)
if __name__=='__main__':
    start=time.monotonic()
    site.addsitedir(os.environ['BLIP_DEPS'])
    blip(*sys.argv[1:])
    print('Seconds',time.monotonic()-start)

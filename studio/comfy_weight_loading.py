"""Windows checkpoint loading for known models with mapping errors."""
import math, time, os, importlib.abc, importlib.machinery, json, logging, sys, mmap, warnings
from pathlib import Path

def _file_progress(path):
    # Report only to the client whose graph is executing. Ordinary mmap loads
    # report the file size but do not pretend to know the bytes resident in RAM.
    def nothing(*_,**__):pass
    try:
        server=sys.modules.get('server')
        instance=getattr(getattr(server,'PromptServer',None),'instance',None)
        sid=getattr(instance,'client_id',None)
        node=getattr(instance,'last_node_id',None)
        if not sid or node is None:return nothing
        total=Path(path).stat().st_size
        if total<=0:return nothing
    except (OSError,TypeError,AttributeError):return nothing
    last=0.0
    def emit(phase,done=None,force=False):
        nonlocal last
        now=time.monotonic()
        if not force and now-last<.18:return
        last=now
        if getattr(instance,'client_id',None)!=sid:return
        try:
            instance.send_sync('creative_studio_model_load',
              {'node':str(node),'file':Path(path).name,'phase':phase,'loaded':done,'total':total},sid)
        except Exception:
            pass
    return emit


class Loader(importlib.abc.Loader):
    def __init__(self, wrapped): self.wrapped=wrapped
    def create_module(self, spec):
        return self.wrapped.create_module(spec) if hasattr(self.wrapped,'create_module') else None
    def exec_module(self, module):
        self.wrapped.exec_module(module)
        original=module.load_torch_file
        def load_without_mmap(path, safe_load=False, device=None, return_metadata=False):
            name = Path(path).name.lower()
            read_only = (sys.platform == 'win32' and name == 'nemotron_labs_image_30b_a3b_w4a8.safetensors'
                         and (device is None or str(device) == 'cpu'))
            clay = sys.platform == 'win32' and name in {
                'qwen_image_2.1_int8_convrot.safetensors', 'qwen3vl_8b_int8_convrot.safetensors',
                'qwen_image_2.1_vae_bf16.safetensors'}
            if clay:
                logging.info('Reading %s into private storage for the Direct3D clay stage.',name)
            report=_file_progress(path)
            if not clay and not read_only and name not in {'pixal3d_int8_convrot.safetensors','trellis_2_int8_convrot.safetensors'}:
                report('loading',force=True)
                try:return original(path, safe_load=safe_load, device=device, return_metadata=return_metadata)
                finally:report('opened',force=True)
            report('mapping' if read_only else 'reading',None if read_only else 0,force=True)
            if read_only:
                logging.info('Loading the Nemotron checkpoint with a read-only Windows file mapping.')
            import torch
            dtypes={'F64':torch.float64,'F32':torch.float32,'F16':torch.float16,'BF16':torch.bfloat16,'I64':torch.int64,'I32':torch.int32,'I16':torch.int16,'I8':torch.int8,'U8':torch.uint8,'BOOL':torch.bool}
            tensors={}
            with open(path,'rb') as f:
                prefix = f.read(8)
                header_size = int.from_bytes(prefix, 'little')
                if len(prefix) != 8 or not 0 < header_size <= 16 * 1024**2:
                    raise ValueError(f'Invalid safetensors header: {name}')
                def unique(pairs):
                    data=dict(pairs)
                    if len(data)!=len(pairs): raise ValueError('Duplicate checkpoint keys')
                    return data
                header=json.loads(f.read(header_size),object_pairs_hook=unique)
                metadata=header.pop('__metadata__',None)
                data_start=8+header_size
                cursor=0
                for key,info in sorted(header.items(),key=lambda pair:pair[1]['data_offsets'][0]):
                    start,end=info['data_offsets']
                    dtype=dtypes.get(info['dtype'])
                    shape=info['shape']
                    if (dtype is None or type(start)!=int or type(end)!=int or start!=cursor
                            or any(type(n)!=int or n<0 for n in shape)
                            or end-start!=math.prod(shape)*dtype.itemsize):
                        raise ValueError(f'Invalid checkpoint tensor {key} in {name}. Repair this model.')
                    cursor=end
                if cursor+data_start!=os.fstat(f.fileno()).st_size:
                    raise ValueError(f'Incomplete checkpoint {name}. Repair this model.')
                mapping = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) if read_only else None
                bytes_read=data_start
                for name,info in header.items():
                    start,end=info['data_offsets']; count=end-start
                    if info['dtype'] not in dtypes:
                        raise ValueError(f'Unsupported checkpoint dtype: {info["dtype"]}')
                    if count == 0:
                        tensors[name]=torch.empty(info['shape'],dtype=dtypes[info['dtype']]); continue
                    dtype=dtypes[info['dtype']]
                    if mapping is not None:
                        with warnings.catch_warnings():
                            warnings.filterwarnings('ignore', message='The given buffer is not writable')
                            tensors[name]=torch.frombuffer(mapping, dtype=dtype, count=count//dtype.itemsize,
                                                           offset=data_start+start).reshape(info['shape'])
                        continue
                    f.seek(data_start+start)
                    buf=bytearray(count)
                    view=memoryview(buf)
                    while view:
                        got=f.readinto(view[:8*1024**2])
                        if not got: raise IOError(f'Unexpected end of checkpoint: {name}')
                        view=view[got:]
                        bytes_read+=got
                        report('reading',bytes_read)
                    tensors[name]=torch.frombuffer(buf,dtype=dtypes[info['dtype']]).reshape(info['shape'])
            report('opened' if read_only else 'read',None if read_only else bytes_read,force=True)
            if device is not None and str(device)!='cpu':
                report('placing',None if read_only else bytes_read,force=True)
                for key in tensors:
                    tensors[key]=tensors[key].to(device)
            return (tensors, metadata) if return_metadata else tensors
        module.load_torch_file=load_without_mmap
class Finder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname != 'comfy.utils': return None
        spec=importlib.machinery.PathFinder.find_spec(fullname,path)
        if spec and spec.loader: spec.loader=Loader(spec.loader)
        return spec
sys.meta_path.insert(0,Finder())


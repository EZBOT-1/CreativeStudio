"""Image-conditioned source generation only. Never import or execute generated files."""
import sys,time,json,ast,os
from pathlib import Path
os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1')
# Overlap I/O with torch imports. This bounded read never copies model files.
if __name__=='__main__' and os.environ.get('CREATIVE_CAS_PREFETCH','1')=='1':
    from blip_windows import warm_file
    prefetch=warm_file(Path(sys.argv[1])/'model.safetensors',max_blocks=2304)
else:prefetch=None
from cas_official import CodeAnyShape
from PIL import Image,ImageOps
import torch
start=time.monotonic()
root,source,target=map(Path,sys.argv[1:4])
if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():raise RuntimeError("Code Any Shape requires BF16 support")
if torch.cuda.mem_get_info()[0]<11*1024**3:raise RuntimeError("Free at least 11 GiB of GPU memory for Code Any Shape")
print(torch.cuda.get_device_name(),flush=True)
image=ImageOps.exif_transpose(Image.open(source)).convert('RGBA')
image=Image.alpha_composite(Image.new('RGBA',image.size,'black'),image).convert('RGB')
load_start=time.monotonic()
try:model=CodeAnyShape(str(root))
finally:
    if prefetch:prefetch.set()
loaded=time.monotonic()
print('Writing GeoFunc',flush=True)
result=model.generate(image,max_new_tokens=int(sys.argv[4]),seed=int(sys.argv[5]),temperature=float(sys.argv[6]))
target.write_text(result.text,encoding='utf8')
meta=dict(model_load_seconds=loaded-load_start,generation_seconds=time.monotonic()-loaded,seconds=time.monotonic()-start,finish=result.finish,tokens=result.n_tokens,peak_vram_mib=torch.cuda.max_memory_reserved()/2**20)
target.with_suffix('.json').write_text(json.dumps(meta))
print(meta)
if result.finish!='stop':raise RuntimeError('Incomplete source retained. Use a higher token limit or another view.')
ast.parse(result.text)

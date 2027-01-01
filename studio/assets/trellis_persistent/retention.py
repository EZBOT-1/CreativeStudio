"""Research-only, bounded learned-module retention on CPU.
The original pipeline still uses keep_models_loaded=False and low_vram=True.
No GPU-resident model is intentionally retained between stages or jobs.
"""
from dataclasses import dataclass
import gc

@dataclass(frozen=True)
class Slot:
 name:str
 image:bool=False
 def get(self,pipe):
  return getattr(pipe,self.name) if self.image else pipe.models[self.name]
 def set(self,pipe,v):
  if self.image:setattr(pipe,self.name,v)
  else:pipe.models[self.name]=v

GROUPS={
 'sparse_structure_model':(Slot('sparse_structure_flow_model'),Slot('sparse_structure_decoder')),
 'image_cond_model':(Slot('image_cond_model',True),),
 'shape_slat_flow_model_512':(Slot('shape_slat_flow_model_512'),),
 'shape_slat_decoder':(Slot('shape_slat_decoder'),),
}

def module_for(value,slot):
 # Reviewed DINOv3 feature extractor is a callable wrapper around .model.
 if slot.image:
  if not hasattr(value,'model'):raise ValueError('Unsupported DINO feature-extractor structure')
  return value.model
 return value

def tensors(value,slot):
 mod=module_for(value,slot)
 if not callable(getattr(mod,'parameters',None)) or not callable(getattr(mod,'buffers',None)):
  raise ValueError('Retained model must expose learned parameters and buffers')
 return list(mod.parameters())+list(mod.buffers())

def cpu_model(value,slot):
 value.to('cpu')
 if any(str(t.device).split(':')[0]!='cpu' for t in tensors(value,slot)):
  raise RuntimeError('Learned model did not fully move to CPU')

def restore_model(value,slot,device,low_vram):
 value.to(device)
 if any(str(t.device).split(':')[0]!=str(device).split(':')[0] for t in tensors(value,slot)):
  raise RuntimeError('Retained model could not restore selected-device tensors')
 if slot.name in ('sparse_structure_decoder','shape_slat_decoder') and hasattr(value,'low_vram'):
  value.low_vram=low_vram
 # Cold reviewed loaders explicitly eval() each model; DINO wrapper has .model.eval().
 module_for(value,slot).eval()

def resident_bytes(cache):
 seen=set();total=0
 for group,values in cache.items():
  for slot,value in zip(GROUPS[group],values):
   for t in tensors(value,slot):
    storage=t.untyped_storage()
    # Storage size includes quantized backing bytes and shared/buffer dedup.
    key=(str(t.device),storage.data_ptr(),storage.nbytes())
    if key not in seen:
     seen.add(key);total+=storage.nbytes()
 return total

class Retention:
 def __init__(self,pipe,available,*,limit_bytes=12*2**30,min_host_bytes=16*2**30,event=lambda:False,rng=None):
  if type(limit_bytes)!=int or limit_bytes<=0 or type(min_host_bytes)!=int or min_host_bytes<0:
   raise ValueError('Invalid retained CPU budget')
  self.pipe=pipe;self.available=available;self.limit_bytes=limit_bytes;self.min_host_bytes=min_host_bytes;self.event=event
  self.cache={};self.original={};self.rng=rng;self.transitions={};self.counts={g:{'cold':0,'warm':0,'released':0,'dropped':0} for g in GROUPS}
  self.closed=False
 def check(self):
  if self.closed or self.event():raise InterruptedError('Persistent TRELLIS canceled or closed')
 def _cleanup(self):
  gc.collect();self.pipe._cleanup_cuda()
 def _load(self,g,original,*a,**kw):
  self.check();slots=GROUPS[g];present=[s.get(self.pipe) is not None for s in slots]
  if any(present) and not all(present):raise RuntimeError('Partial active model group')
  if all(present):return original(*a,**kw)
  cached=self.cache.pop(g,None)
  before=self.rng.state() if self.rng else None
  if cached is not None and self.rng and (g not in self.transitions or not self.rng.equal(before,self.transitions[g][0])):
   cached=None;self.counts[g]['dropped']+=1;self.rng.record(g,'prestate_mismatch_reload',before,before)
  if cached is None:
   self.counts[g]['cold']+=1
   result=original(*a,**kw)
   if self.rng:
    after=self.rng.state();self.transitions[g]=(before,after);self.rng.record(g,'cold_load',before,after)
   if not all(s.get(self.pipe) is not None for s in slots):raise RuntimeError('Cold loader produced incomplete group')
   return result
  if len(cached)!=len(slots):raise RuntimeError('Incomplete retained CPU group')
  for s,v in zip(slots,cached):
   self.check();restore_model(v,s,self.pipe.device,self.pipe.low_vram);s.set(self.pipe,v)
  self.counts[g]['warm']+=1
  result=original(*a,**kw) # Exact loader sees present slots.
  if self.rng:
   observed=self.rng.state()
   if not self.rng.equal(before,observed):raise RuntimeError('Warm model restore unexpectedly consumed RNG; retire worker')
   after=self.transitions[g][1];self.rng.restore(after);self.rng.record(g,'warm_replay',before,after)
  return result
 def _unload(self,g,original,*a,**kw):
  self.check();slots=GROUPS[g];values=tuple(s.get(self.pipe) for s in slots)
  if not any(v is not None for v in values):return original(*a,**kw)
  if any(v is None for v in values) or g in self.cache:raise RuntimeError('Partial or duplicated retained group')
  for s,v in zip(slots,values):self.check();cpu_model(v,s);s.set(self.pipe,None)
  self.cache[g]=values;self.counts[g]['released']+=1
  # Evict only CPU objects; low-VRAM stage scheduling remains unchanged.
  if resident_bytes(self.cache)>self.limit_bytes or self.available()<self.min_host_bytes:
   self.cache.pop(g);self.transitions.pop(g,None);self.counts[g]['dropped']+=1
  values=None;v=None
  self._cleanup()
  return original(*a,**kw)
 def install(self):
  if self.original or self.closed or self.pipe.keep_models_loaded or not self.pipe.low_vram:
   raise ValueError('Pinned low-VRAM unload policy required')
  for slots in GROUPS.values():
   if any(s.get(self.pipe) is not None for s in slots):raise ValueError('Fresh empty pipeline required')
  for g in GROUPS:
   for prefix,fn in (('load_',self._load),('unload_',self._unload)):
    name=prefix+g;original=getattr(self.pipe,name)
    self.original[name]=original
    setattr(self.pipe,name,lambda *a,_g=g,_original=original,_fn=fn,**kw:_fn(_g,_original,*a,**kw))
  return self
 def idle(self):
  self.check()
  if any(v is not None for v in self.pipe.models.values()) or self.pipe.image_cond_model is not None or getattr(self.pipe,'rembg_model',None) is not None:
   raise RuntimeError('Persistent pipeline still has active model slots')
  for group,values in self.cache.items():
   for slot,v in zip(GROUPS[group],values):
    if any(str(t.device).split(':')[0]!='cpu' for t in tensors(v,slot)):
     raise RuntimeError('Idle retained model contains non-CPU tensors')
  if self.available()<self.min_host_bytes:
   for g in self.cache:self.counts[g]['dropped']+=1
   self.cache.clear();self.transitions.clear();self._cleanup()
  return {'groups':sorted(self.cache),'bytes':resident_bytes(self.cache),
          'counts':{g:dict(v) for g,v in self.counts.items()}}
 def close(self):
  if self.closed:return
  self.closed=True
  self.cache.clear();self.transitions.clear()
  for name,original in self.original.items():setattr(self.pipe,name,original)
  self.original.clear()
  # Failed/canceled callers retire the whole isolated worker, including non-CPU residue.
  for slots in GROUPS.values():
   for slot in slots:slot.set(self.pipe,None)
  self._cleanup()

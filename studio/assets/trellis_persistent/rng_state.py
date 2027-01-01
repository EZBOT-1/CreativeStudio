"""Private RNG transition capture/replay. No disk serialization of RNG state."""
import hashlib,random,numpy as np
class RNG:
 def __init__(self,torch,device=None):self.torch=torch;self.device=device;self.events=[]
 def state(self):
  t=self.torch; a=np.random.get_state();return (random.getstate(),(a[0],a[1].copy(),a[2],a[3],a[4]),t.get_rng_state().clone(),None if self.device is None else t.cuda.get_rng_state(self.device).clone())
 def digest(self,s):
  a,b,c,d=s;h=hashlib.sha256();h.update(repr(a).encode());h.update(repr((b[0],b[2],b[3],b[4])).encode());h.update(b[1].tobytes());h.update(c.numpy().tobytes());h.update(b'cpu' if d is None else d.numpy().tobytes());return h.hexdigest()
 def equal(self,a,b):return self.digest(a)==self.digest(b)
 def restore(self,s):
  a,b,c,d=s;random.setstate(a);np.random.set_state(b);self.torch.set_rng_state(c)
  if self.device is not None:
   if d is None:raise ValueError('Missing matching CUDA state')
   self.torch.cuda.set_rng_state(d,self.device)
  if not self.equal(self.state(),s):raise RuntimeError('RNG restoration mismatch')
 def record(self,group,mode,before,after):
  self.events.append({'group':group,'mode':mode,'before':self.digest(before),'after':self.digest(after),'changed':not self.equal(before,after)})

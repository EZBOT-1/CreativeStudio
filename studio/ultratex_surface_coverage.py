"""Bounded CPU-only area-proportional surface sampling of a known glTF and observed atlas mask."""
import argparse,hashlib,json,math,struct
from pathlib import Path
import numpy as np
from PIL import Image
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def load_mesh(path):
 with path.open('rb') as f:
  magic,version,size=struct.unpack('<4sII',f.read(12))
  if magic!=b'glTF' or version!=2 or size!=path.stat().st_size:raise ValueError('Invalid GLB')
  n,kind=struct.unpack('<I4s',f.read(8))
  if kind!=b'JSON' or n>1_000_000:raise ValueError('Unexpected GLB JSON')
  j=json.loads(f.read(n));bn,kind=struct.unpack('<I4s',f.read(8));base=f.tell()
 if kind!=b'BIN\0' or base+bn>size or len(j['meshes'])!=1 or len(j['meshes'][0]['primitives'])!=1:raise ValueError('Unsupported primitive layout')
 prim=j['meshes'][0]['primitives'][0]
 if j.get('nodes')!=[{'mesh':0}]:raise ValueError('Unverified transformed or instanced scene layout')
 material=j['materials'][prim['material']]['pbrMetallicRoughness']['baseColorTexture']
 if material.get('texCoord',0)!=0 or material.get('extensions'):raise ValueError('Unverified texture-coordinate transform')
 if prim.get('mode',4)!=4:raise ValueError('Triangle list required')
 def arr(key,dtype,dim,max_count,component,kind):
  a=j['accessors'][key];v=j['bufferViews'][a['bufferView']]
  count=a['count'];offset=v.get('byteOffset',0)+a.get('byteOffset',0)
  if not 0<count<=max_count or a['componentType']!=component or a['type']!=kind or 'sparse' in a or v.get('buffer')!=0 or 'byteStride' in v:
   raise ValueError('Unsupported accessor format')
  needed=count*dim*np.dtype(dtype).itemsize
  if offset<0 or needed>v['byteLength']-a.get('byteOffset',0) or offset+needed>bn:raise ValueError('Out of bounds accessor')
  return np.memmap(path,mode='r',dtype=dtype,offset=base+offset,shape=(count,dim))
 p=arr(prim['attributes']['POSITION'],'<f4',3,4_000_000,5126,'VEC3')
 uv=arr(prim['attributes']['TEXCOORD_0'],'<f4',2,4_000_000,5126,'VEC2')
 indices=arr(prim['indices'],'<u4',1,15_000_000,5125,'SCALAR')
 if len(p)!=len(uv) or len(indices)%3 or indices.max()>=len(p):raise ValueError('Invalid mesh indexing')
 return p,uv,indices.reshape(-1,3)
def sample_coverage(vertices,uv,indices,mask,count=400_000,seed=313):
 if not 1<=count<=500_000 or mask.ndim!=2 or min(mask.shape)<1 or max(mask.shape)>4096:raise ValueError('Out of bounds test')
 if not np.isfinite(vertices).all() or not np.isfinite(uv).all() or uv.min()<-1e-5 or uv.max()>1+1e-5:raise ValueError('Invalid geometry/UV')
 total_faces=len(indices);cdf=np.empty(total_faces,np.float64);uv_area=0.;area_total=0.;degenerate=0
 for k in range(0,total_faces,65536):
  tri=vertices[indices[k:k+65536]].astype(np.float64);d1=tri[:,1]-tri[:,0];d2=tri[:,2]-tri[:,0]
  area=np.linalg.norm(np.cross(d1,d2),axis=1)*.5
  cdf[k:k+len(area)]=np.cumsum(area)+area_total;area_total=float(cdf[k+len(area)-1])
  s=uv[indices[k:k+65536]].astype(np.float64);x=s[:,1]-s[:,0];y=s[:,2]-s[:,0]
  uarea=np.abs(x[:,0]*y[:,1]-x[:,1]*y[:,0])*.5
  uv_area+=float(uarea.sum());degenerate+=int((uarea<=1e-12).sum())
 if not math.isfinite(area_total) or area_total<=0:raise ValueError('Mesh has no area')
 rng=np.random.default_rng(seed);n_nonzero=n_half=n_strong=0;mean_conf=0.;mean_square=0.
 for k in range(0,count,32768):
  n=min(32768,count-k)
  chosen=np.searchsorted(cdf,rng.random(n)*area_total,side='right')
  tri=uv[indices[chosen]].astype(np.float64)
  # Uniform sampling on the 3D triangle, selected by its world-space area.
  r=np.sqrt(rng.random(n));s=rng.random(n)
  point=(1-r)[:,None]*tri[:,0]+(r*(1-s))[:,None]*tri[:,1]+(r*s)[:,None]*tri[:,2]
  x=np.clip((point[:,0]*mask.shape[1]).astype(np.int64),0,mask.shape[1]-1)
  y=np.clip((point[:,1]*mask.shape[0]).astype(np.int64),0,mask.shape[0]-1)
  # glTF's V-down convention matches original baker atlas; no vertical flip.
  data=mask[y,x];conf=data.astype(np.float64)/255
  n_nonzero+=int((data>0).sum());n_half+=int((data>=128).sum());n_strong+=int((data>=254).sum())
  mean_conf+=float(conf.sum());mean_square+=float((conf*conf).sum())
 out={'samples':count,'seed':seed,'triangles':total_faces,'surface_area':area_total,'uv_triangle_summed_area':uv_area,'degenerate_uv_triangles':degenerate,'full_atlas_nonzero_fraction':float((mask>0).mean())}
 for key,k in [('surface_uv_mask_nonzero',n_nonzero),('surface_uv_mask_half_confidence',n_half),('surface_uv_mask_strong_confidence',n_strong)]:
  p=k/count;out[key]={'fraction':p,'binomial_95_half_width':1.96*math.sqrt(p*(1-p)/count)}
 mean=mean_conf/count;variance=max(0,mean_square/count-mean*mean)
 out['surface_area_weighted_confidence']={'mean':mean,'sampling_95_half_width':1.96*math.sqrt(variance/count)}
 return out
def quality_note(result):
 fraction=result['surface_uv_mask_nonzero']['fraction']
 if fraction<.5:
  return 'Low observed UltraTex surface coverage (about '+str(round(fraction*100))+'%); unobserved surfaces may rely on texture completion. Inspect the model before use.'
 return None

def diagnose(mesh,mask):
 mesh=Path(mesh);mask=Path(mask)
 if mesh.is_symlink() or mask.is_symlink() or mesh.stat().st_size>200_000_000 or mask.stat().st_size>32_000_000:raise ValueError('Coverage diagnostic input exceeds safe bounds')
 v,uv,ix=load_mesh(mesh)
 with Image.open(mask) as im:
  if im.width>4096 or im.height>4096:raise ValueError('Coverage mask exceeds safe dimensions')
  m=np.asarray(im.convert('L'))
 result=sample_coverage(v,uv,ix,m,count=100_000)
 result['method']='Area-weighted 3D surface samples mapped to the saved UV mask; may not recover which tiny faces contributed to shared texels.'
 result['warning']=quality_note(result)
 return result

def tests():
 # 4:1 triangle 3D area, UVs in disjoint atlas halves; a mask covering only
 # the smaller triangle must produce ~20%, not ~50% face count.
 v=np.array([[0,0,0],[2,0,0],[0,2,0],[0,0,1],[1,0,1],[0,1,1]],float)
 uv=np.array([[.05,.1],[.1,.2],[.2,.1],[.7,.3],[.8,.4],[.9,.3]],float)
 ix=np.array([[0,1,2],[3,4,5]]);m=np.zeros((8,8),np.uint8);m[:,4:]=255
 a=sample_coverage(v,uv,ix,m,count=50_000,seed=7)
 assert abs(a['surface_uv_mask_nonzero']['fraction']-.2)<.01
 assert a['full_atlas_nonzero_fraction']==.5
 assert sample_coverage(v,uv,ix,np.ones((8,8),np.uint8)*255,1000)['surface_uv_mask_nonzero']['fraction']==1
 print('CPU area-weight tests PASS')
def main():
 p=argparse.ArgumentParser();p.add_argument('--test',action='store_true');p.add_argument('mesh',nargs='?',type=Path);p.add_argument('mask',nargs='?',type=Path);a=p.parse_args()
 if a.test:tests();return
 if not a.mesh or not a.mask:raise ValueError('Expected explicit private GLB and observed mask')
 v,uv,ix=load_mesh(a.mesh)
 with Image.open(a.mask) as im:m=np.asarray(im.convert('L'))
 out=sample_coverage(v,uv,ix,m)
 out.update(mesh_sha256=sha(a.mesh),mask_sha256=sha(a.mask),method='Area-weighted equal surface sample points and nearest UV observed confidence; original GLB and PNG only, no CUDA. Does not recover which alternate tiny faces contributed to a texel or guarantee texture fidelity.')
 print(json.dumps(out,indent=2))
if __name__=='__main__':main()

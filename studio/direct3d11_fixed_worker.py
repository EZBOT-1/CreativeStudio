"""Fixed Direct3D 1.1 512 INT8 adapter. Directly uses the pinned local compute library; never starts a workflow server."""
import json,os,sys,time
from pathlib import Path

def main():
    # Parent validates the portable runtime, weights and staged local inputs before starting this worker.
    core,model,dino,proxy,image,job=map(Path,sys.argv[1:])
    job=job.resolve(strict=True)
    if proxy.resolve()!=proxy or image.resolve()!=image or not proxy.is_relative_to(job/'input') or not image.is_relative_to(job/'input'):
        raise ValueError('Unexpected private refinement input path.')
    if not model.is_file() or not dino.is_file() or not core.is_dir():raise ValueError('Verified refinement runtime is incomplete.')
    if (job/'fixed-result.glb').exists():raise ValueError('Private output directory must be new.')
    sys.path.insert(0,str(core));os.chdir(job)
    sys.argv=[sys.argv[0],'--base-directory',str(job),'--models-directory',str(model.parent.parent),'--input-directory',str(job/'input'),
              '--output-directory',str(job/'output'),'--temp-directory',str(job/'temp'),'--user-directory',str(job/'user'),
              '--offline','--disable-all-custom-nodes','--disable-auto-launch','--disable-metadata','--reserve-vram','1.25']
    t=time.monotonic();last=t;stages={}
    def stage(label):
        nonlocal last
        now=time.monotonic();stages[label]=now-last;last=now
        p=job/'fixed-stage.tmp';p.write_text(label,encoding='ascii');p.replace(job/'fixed-stage.txt')
    import comfy.options;comfy.options.enable_args_parsing()
    import torch,numpy as np
    from PIL import Image,ImageOps
    import comfy.sd,comfy.clip_vision,nodes
    from comfy_api.latest import Types
    from comfy_extras.nodes_mesh_io import Get3DComponents
    from comfy_extras.nodes_direct3d_v3 import Direct3DV3Conditioning,Direct3DV3Decode
    from comfy_extras.nodes_save_3d import mesh_item_to_glb_bytes
    stage('Loading encoder and proxy')
    if not torch.cuda.is_available():raise RuntimeError('Selected CUDA device unavailable.')
    with torch.inference_mode():
        with Image.open(image) as original:frame=torch.from_numpy(np.array(ImageOps.exif_transpose(original).convert('RGB')).astype(np.float32)/255.0)[None]
        mesh=Get3DComponents.execute(Types.File3D(str(proxy))).result[0]
        clip=comfy.clip_vision.load(str(dino))
        if clip is None:raise RuntimeError('Invalid reviewed DINO encoder.')
        stage('Conditioning geometry')
        positive,negative,latent=Direct3DV3Conditioning.execute(clip,'512',mesh,frame).result
        stage('Loading denoiser')
        unet=comfy.sd.load_diffusion_model(str(model),model_options={})
        if unet is None:raise RuntimeError('Invalid reviewed refinement model.')
        stage('Generating geometry')
        samples=nodes.common_ksampler(unet,2026,15,1,'lcm','simple',positive,negative,latent,denoise=1)[0]
        stage('Decoding geometry')
        result=Direct3DV3Decode.execute(samples).result[0]
        stage('Exporting GLB')
        data=mesh_item_to_glb_bytes(result,0,{})
        if not data or data[:4]!=b'glTF':raise RuntimeError('No valid GLB was generated.')
        (job/'fixed-result.tmp').write_bytes(data)
        (job/'fixed-result.tmp').replace(job/'fixed-result.glb')
        stage('Complete')
        (job/'fixed-metrics.json').write_text(json.dumps({'seconds':time.monotonic()-t,'triangles':int(result.faces.shape[1]),
            'peak_reserved_vram_gb':torch.cuda.max_memory_reserved()/2**30,'stages':stages}),encoding='utf-8')

if __name__=='__main__':main()

"""Isolated worker for local, previously downloaded Paint 2.1 checkpoints."""
import os, sys, shutil
from pathlib import Path

def main():
    root,weights,source,reference,target=map(Path,sys.argv[1:])
    os.environ['HF_HUB_OFFLINE']='1'
    os.environ['TRANSFORMERS_OFFLINE']='1'
    def stage(message):
        target.with_name('paint-progress.txt').write_text(message,encoding='utf8')
    stage('Loading local Paint 2.1 and NVIDIA CUDA')
    sys.path.insert(0,str(root))
    import torch
    if not torch.cuda.is_available():raise RuntimeError('Paint 2.1 requires NVIDIA CUDA.')
    from shared.api import init
    from shared.utils import files_locator
    output=target.parent/'native-output'
    output.mkdir(exist_ok=True)
    session=init(root=root,output_dir=output,console_output=True,console_isatty=False)
    files_locator.set_checkpoints_paths([str(weights),str(root/'ckpts'),str(root)])
    config={'texture_views':'6_512','texture_size':2048,'texture_max_faces':180000,'texture_guidance':3.0}
    stage('Creating texture views and PBR materials')
    result=session.submit_media_postprocessing(str(source),temporal_upsampling='hunyuan3d_paint',
        postprocessing_reference_images=[str(reference)],temporal_postprocessing_parameters=config,seed=42).result()
    if not result.success:raise RuntimeError(str(result.errors))
    stage('Exporting the textured model')
    for name in result.generated_files:
        path=Path(name)
        path=path.resolve() if path.is_absolute() else (output/path).resolve()
        if path.is_relative_to(output.resolve()) and path.suffix.lower()=='.glb' and path.is_file():
            shutil.copyfile(path,target)
            return
    raise RuntimeError('Paint 2.1 returned no GLB.')
if __name__=='__main__':main()

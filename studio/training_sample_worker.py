"""Bundled local SD1.x sample worker. Accepts only app-provided safetensors inputs."""
import os
os.environ.update(CUDA_VISIBLE_DEVICES='',HF_HUB_OFFLINE='1',HF_DATASETS_OFFLINE='1',
                  TRANSFORMERS_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',
                  OMP_NUM_THREADS='2',MKL_NUM_THREADS='2',TOKENIZERS_PARALLELISM='false')

import argparse
import json
from pathlib import Path
from time import perf_counter


def main():
    p=argparse.ArgumentParser()
    p.add_argument('manifest',type=Path)
    args=p.parse_args()
    data=json.loads(args.manifest.read_text(encoding='utf-8'))
    root=args.manifest.resolve().parent
    base=Path(data['base'])

    from diffusers import AutoencoderKL, DDIMScheduler, StableDiffusionPipeline, UNet2DConditionModel
    from safetensors.torch import load_file
    from transformers import CLIPTextModel, CLIPTokenizer
    import torch

    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    dtype=torch.float32
    common={'local_files_only':True,'use_safetensors':True,'torch_dtype':dtype}
    pipe=StableDiffusionPipeline(
        vae=AutoencoderKL.from_pretrained(base/'vae',**common),
        unet=UNet2DConditionModel.from_pretrained(base/'unet',**common),
        text_encoder=CLIPTextModel.from_pretrained(base/'text_encoder',**common),
        tokenizer=CLIPTokenizer.from_pretrained(base/'tokenizer',local_files_only=True),
        scheduler=DDIMScheduler.from_pretrained(base/'scheduler',local_files_only=True),
        safety_checker=None, feature_extractor=None, image_encoder=None, requires_safety_checker=False)
    pipe.to('cpu')
    pipe.enable_attention_slicing()
    pipe.set_progress_bar_config(disable=True)
    total=len(data['choices'])
    measurements=[]
    for idx,row in enumerate(data['choices'],1):
        weights=load_file(row['weights'],device='cpu')
        if not weights or not all(str(key).startswith('unet.') for key in weights):
            raise ValueError('Expected a managed Diffusers UNet LoRA.')
        if not all(tensor.is_floating_point() and bool(torch.isfinite(tensor).all()) for tensor in weights.values()):
            raise ValueError('Invalid or nonfinite LoRA tensors.')
        pipe.load_lora_weights(weights,adapter_name='local_preview')
        generator=torch.Generator(device='cpu').manual_seed(data['seed'])
        start=perf_counter()
        with torch.inference_mode():
            image=pipe(prompt=data['prompt'],height=data['resolution'],width=data['resolution'],
                       num_inference_steps=data['steps'],generator=generator,guidance_scale=6.0).images[0]
        elapsed=perf_counter()-start
        file=f'image-{idx}.png'
        try:
            image.save(root/file,'PNG')
        finally:
            image.close()
        measurements.append({'id':row['id'],'file':file,'seconds':round(elapsed,3)})
        print(f'SAMPLE_PROGRESS {idx}/{total}',flush=True)
        pipe.unload_lora_weights()
    (root/'worker-results.json').write_text(json.dumps({'samples':measurements}),encoding='utf-8')


if __name__=='__main__':
    raise SystemExit(main())


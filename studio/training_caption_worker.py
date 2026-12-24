"""Bundled, local-only Florence-2 inference subprocess for human-reviewed draft captions."""
import os
os.environ.update(CUDA_VISIBLE_DEVICES='', HF_HUB_OFFLINE='1', HF_DATASETS_OFFLINE='1',
                  TRANSFORMERS_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1',
                  TOKENIZERS_PARALLELISM='false', OMP_NUM_THREADS='2', MKL_NUM_THREADS='2')

from pathlib import Path
from io import BytesIO
import argparse
import hashlib
import json
import sys


def emit(item):
    print('CAPTION_RESULT:' + json.dumps(item,ensure_ascii=True),flush=True)


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('local_model',type=Path)
    ap.add_argument('batch_manifest',type=Path)
    args=ap.parse_args()

    from PIL import Image
    import torch
    from transformers import AutoProcessor, Florence2ForConditionalGeneration

    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    processor=AutoProcessor.from_pretrained(str(args.local_model),local_files_only=True,trust_remote_code=False)
    model=Florence2ForConditionalGeneration.from_pretrained(str(args.local_model),local_files_only=True,
                                                            use_safetensors=True)
    model.to('cpu').eval()
    rows=json.loads(args.batch_manifest.read_text(encoding='utf-8'))
    prompt='<CAPTION>'
    for row in rows:
        try:
            path=Path(row['path'])
            with path.open('rb') as stream:
                data=stream.read(76_000_001)
            if len(data)>76_000_000 or hashlib.sha256(data).hexdigest()!=row['sha256']:
                raise ValueError('Managed image changed.')
            with Image.open(BytesIO(data),formats=['PNG']) as source:
                if source.width*source.height>25_000_000:
                    raise ValueError('Image exceeds safe size.')
                image=source.convert('RGB')
            try:
                inputs=processor(text=prompt,images=image,return_tensors='pt')
                with torch.inference_mode():
                    tokens=model.generate(**inputs,max_new_tokens=48,num_beams=1,do_sample=False)
                text=processor.batch_decode(tokens,skip_special_tokens=False)[0]
                response=processor.post_process_generation(text,task=prompt,image_size=image.size)
                caption=response.get(prompt,'')
                if not isinstance(caption,str) or not caption.strip():
                    raise ValueError('Caption model returned no caption.')
                emit({'id':row['id'],'caption':caption[:1000]})
            finally:
                image.close()
        except (OSError,ValueError):
            emit({'id':row['id'],'error':'Image could not be safely read or captioned.'})


if __name__=='__main__':
    raise SystemExit(main())


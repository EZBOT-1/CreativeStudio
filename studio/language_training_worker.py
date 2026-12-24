"""Trusted offline CPU-only Qwen2.5 / PEFT CausalLM training worker."""
import os
os.environ.update(CUDA_VISIBLE_DEVICES='',HF_HUB_OFFLINE='1',HF_DATASETS_OFFLINE='1',
                  TRANSFORMERS_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',
                  TOKENIZERS_PARALLELISM='false', OMP_NUM_THREADS='2',MKL_NUM_THREADS='2')

import argparse
from pathlib import Path
from random import Random
import json
import re
import tempfile


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('job',type=Path)
    parser.add_argument('--resume')
    args=parser.parse_args()
    root=args.job.resolve().parent
    job=json.loads(args.job.read_text(encoding='utf-8'))
    output=root/'output'
    settings=job['settings']
    source=Path(job['base'])

    from peft import get_peft_model, LoraConfig, PeftModel
    from safetensors.torch import load_file,save_file
    from transformers import Qwen2ForCausalLM,AutoTokenizer
    import torch

    torch.set_num_threads(2)
    torch.set_num_interop_threads(1)
    torch.manual_seed(settings['seed'])
    tok=AutoTokenizer.from_pretrained(source,local_files_only=True,trust_remote_code=False)
    base=Qwen2ForCausalLM.from_pretrained(source,local_files_only=True,use_safetensors=True,
                                        torch_dtype=torch.float32)
    base.to('cpu')
    base.config.use_cache=False
    base.gradient_checkpointing_enable(gradient_checkpointing_kwargs={'use_reentrant':False})
    initial=0
    checkpoint=None
    if args.resume:
        if not re.fullmatch(r'checkpoint-[1-9][0-9]{0,4}',args.resume):
            raise ValueError('Invalid managed checkpoint name.')
        checkpoint=output/args.resume
        model=PeftModel.from_pretrained(base,checkpoint,is_trainable=True,local_files_only=True)
        initial=int(args.resume.split('-')[1])
    else:
        model=get_peft_model(base,LoraConfig(task_type='CAUSAL_LM',r=settings['rank'],lora_alpha=settings['rank']*2,
                                            lora_dropout=0.,bias='none',target_modules=['q_proj','v_proj']))
    model.train()
    trainable=[p for p in model.parameters() if p.requires_grad]
    if not trainable:
        raise ValueError('No trainable adapter parameters.')
    optimizer=torch.optim.AdamW(trainable,lr=settings['learning_rate'])

    def save_optimizer(dest):
        state=optimizer.state_dict()
        tensor_dict={'cpu_rng':torch.get_rng_state()}
        for index,slots in state['state'].items():
            for key,value in slots.items():
                if key not in ('step','exp_avg','exp_avg_sq') or not isinstance(value,torch.Tensor):
                    raise ValueError('Unexpected optimizer state type.')
                tensor_dict[f'{index}.{key}']=value.detach().cpu().contiguous()
        save_file(tensor_dict,str(dest/'optimizer.safetensors'))
        (dest/'optimizer.json').write_text(json.dumps({'param_groups':state['param_groups']}),encoding='utf-8')

    def load_optimizer(dest):
        tensors=load_file(str(dest/'optimizer.safetensors'),device='cpu')
        torch.set_rng_state(tensors.pop('cpu_rng'))
        groups=json.loads((dest/'optimizer.json').read_text(encoding='utf-8'))['param_groups']
        restored={}
        for label,tensor in tensors.items():
            index,key=label.split('.',1)
            if not index.isdigit() or key not in ('step','exp_avg','exp_avg_sq'):
                raise ValueError('Unexpected saved optimizer field.')
            restored.setdefault(int(index),{})[key]=tensor
        optimizer.load_state_dict({'state':restored,'param_groups':groups})

    def persist(dest,optimizer_state=False):
        model.save_pretrained(dest,safe_serialization=True)
        path=dest/'adapter_config.json'
        config=json.loads(path.read_text(encoding='utf-8'))
        config['base_model_name_or_path']='Qwen/Qwen2.5-0.5B-Instruct'
        path.write_text(json.dumps(config,indent=2),encoding='utf-8')
        with (dest/'README.md').open('w',encoding='utf-8') as doc:
            doc.write('Local Qwen2.5-0.5B-Instruct PEFT CausalLM LoRA. Inference compatibility and output quality require separate verification.\n')
        if optimizer_state:
            save_optimizer(dest)

    def encode(path):
        result=[]
        skipped=0
        for line in path.read_text(encoding='utf-8').splitlines():
            messages=json.loads(line)['messages']
            prefix=''.join('<|im_start|>'+row['role']+'\n'+row['content']+'<|im_end|>\n' for row in messages[:-1])
            prefix+='<|im_start|>assistant\n'
            context=tok.encode(prefix,add_special_tokens=False)
            completion=tok.encode(messages[-1]['content']+'<|im_end|>',add_special_tokens=False)
            if not completion or len(context)+len(completion)>settings['context_tokens']:
                skipped+=1
                continue
            result.append((context+completion,[-100]*len(context)+completion))
        return result,skipped

    rows,skipped=encode(root/'train.jsonl')
    if not rows:
        raise ValueError('All examples exceed the chosen token context or have invalid completion.')
    order=list(range(len(rows)))
    Random(settings['seed']).shuffle(order)
    if checkpoint:
        load_optimizer(checkpoint)
    print('LLM_META '+json.dumps({'used_rows':len(rows),'skipped_over_context':skipped}),flush=True)
    for step in range(initial+1,settings['steps']+1):
        row=rows[order[(step-1)%len(order)]]
        input_tensor=torch.tensor([row[0]],dtype=torch.long)
        labels=torch.tensor([row[1]],dtype=torch.long)
        optimizer.zero_grad(set_to_none=True)
        loss=model(input_ids=input_tensor,attention_mask=torch.ones_like(input_tensor),labels=labels).loss
        if not bool(torch.isfinite(loss)):
            raise ValueError('Local training produced a non-finite loss.')
        loss.backward()
        torch.nn.utils.clip_grad_norm_(trainable,1.)
        optimizer.step()
        if step%settings['checkpoint_every']==0:
            name=f'checkpoint-{step}'
            temp=Path(tempfile.mkdtemp(prefix='.checkpoint-',dir=output))
            persist(temp,optimizer_state=True)
            temp.rename(output/name)
            print('LLM_CHECKPOINT '+name,flush=True)
        print(f'LLM_STEP {step}/{settings["steps"]} {float(loss.detach()):.6f}',flush=True)
    final=Path(tempfile.mkdtemp(prefix='.final-',dir=output))
    persist(final)
    final.rename(output/'adapter')
    print('LLM_FINISHED',flush=True)


if __name__=='__main__':
    raise SystemExit(main())


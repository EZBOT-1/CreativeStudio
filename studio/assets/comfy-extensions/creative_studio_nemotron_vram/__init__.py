"""Keep two contiguous sections of Nemotron Image on separate CUDA devices."""
import importlib
import logging
import sys
import time

import torch
import torch.nn.functional as F
from comfy import model_management as memory, utils
from comfy.cli_args import LatentPreviewMethod, args
import folder_paths

from nemotron_vram import check_windows_commit, image_token_logits, split_layers


def installed_modules():
    suffix = 'CreativeStudio-Nemotron-8f0d8e2d.nemotron_image.loader'
    loader = next((module for name, module in tuple(sys.modules.items()) if name.endswith(suffix)), None)
    if loader is None:
        raise RuntimeError('Install or repair the Creative Studio Nemotron nodes.')
    package = loader.__package__
    return loader, importlib.import_module(package+'.generate'), importlib.import_module(package+'.vae')


class NemotronImageGenerateSharded:
    @classmethod
    def INPUT_TYPES(cls):
        return {'required': {
            'model_name': (folder_paths.get_filename_list('diffusion_models'),),
            'prompt': ('STRING', {'multiline': True}), 'width': ('INT', {'min': 16, 'max': 4096}),
            'height': ('INT', {'min': 16, 'max': 4096}), 'seed': ('INT', {'min': 0, 'max': 2**64-1}),
            'batch_size': ('INT', {'min': 1, 'max': 64}), 'temperature': ('FLOAT', {'min': 0, 'max': 2}),
            'top_k': ('INT', {'min': 0, 'max': 196560}), 'top_p': ('FLOAT', {'min': 0, 'max': 1}),
            'reserve_gb': ('FLOAT', {'min': .5, 'max': 8}),
        }, 'optional': {'vae': ('VAE',), 'system_prompt': ('STRING',)}}

    RETURN_TYPES = ('LATENT',)
    FUNCTION = 'generate'
    CATEGORY = 'Creative Studio'

    def generate(self, **inputs):
        try:
            return self._generate(**inputs)
        except (torch.OutOfMemoryError, MemoryError):
            # Exit the exception scope before reporting so the model tensors held by
            # the failed call stack can be released before ComfyUI handles the error.
            pass
        raise RuntimeError('The two-GPU image run ran out of memory. Free GPU memory or reduce resolution and retry.')

    @torch.inference_mode()
    def _generate(self, model_name, prompt, width, height, seed, batch_size, temperature, top_k, top_p,
                 reserve_gb, vae=None, system_prompt=None):
        loader, sampling, decoder = installed_modules()
        if torch.cuda.device_count() != 2:
            raise RuntimeError('Restart the Creative Studio image engine with both CUDA GPUs selected.')
        devices = [torch.device('cuda', index) for index in range(2)]
        primary = devices[0]
        check_windows_commit(28)
        path = folder_paths.get_full_path_or_raise('diffusion_models', model_name)
        checkpoint = loader.load_nemotron_image(path, engine='reference', experts_in_ram=False)
        model = checkpoint.model
        system = (importlib.import_module(loader.__package__+'.prompt').SYSTEM_PROMPT
                  if system_prompt is None else system_prompt)
        rows, cols = height // sampling.PATCH, width // sampling.PATCH
        prompt_ids = checkpoint.tokenizer.prompt_ids(prompt, width, height, system)
        forced = sampling.forced_prefix(checkpoint.tokenizer, prompt_ids, width, height)
        capacity = len(forced) + rows * (cols + 1)
        preview = vae if vae is not None and args.preview_method != LatentPreviewMethod.NoPreviews else None
        # The non-vision rows of the language head are never used by image sampling.
        model.__dict__['head_rows'] = None
        dtype = torch.bfloat16
        embeddings = model.embeddings.weight
        vision_start = sampling.VISION_START
        vision_count = model.codebook.shape[0]
        vision = embeddings.narrow(0, vision_start, vision_count)
        prefix = embeddings[torch.tensor([*forced, sampling.VIS_ROW], device=embeddings.device)]
        fixed = vision.nbytes + prefix.nbytes + loader.module_bytes(model.norm_f) + loader.module_bytes(model.lm_head) + model.codebook.nbytes
        sizes = [loader.module_bytes(layer) for layer in model.layers]
        # Attention cache grows with resolution. The remaining reserve covers CUDA temporaries on each device.
        cache = batch_size * capacity * model.config.num_key_value_heads * model.config.head_dim * 4
        for index, layer in enumerate(model.layers):
            if layer.kind == '*':
                sizes[index] += cache
        available = [torch.cuda.mem_get_info(device)[0] - int(reserve_gb * 1024**3) for device in devices]
        boundary = split_layers(sizes, fixed, available)
        if preview is not None:
            decoding = preview.memory_used_decode((1, 24, rows, cols), preview.vae_dtype)
            preview_budget = available.copy()
            preview_budget[preview.device.index or 0] -= decoding + preview.patcher.model_size()
            try:
                boundary = split_layers(sizes, fixed, preview_budget)
            except RuntimeError:
                logging.info('Nemotron will decode the finished image after releasing the model VRAM.')
                preview = None
            else:
                memory.load_models_gpu([preview.patcher], memory_required=decoding, force_full_load=True)
        places = [primary] * boundary + [devices[1]] * (len(sizes) - boundary)
        logging.info('Creative Studio Nemotron VRAM split: %s layers on %s, %s layers on %s',
                     boundary, torch.cuda.get_device_name(primary), len(sizes)-boundary, torch.cuda.get_device_name(devices[1]))
        vision = vision.to(primary)
        prefix = prefix.to(primary)
        del embeddings
        model.embeddings.weight = None
        model.norm_f.to(primary)
        model.lm_head.to(primary)
        model.codebook = model.codebook.to(primary)
        states = []
        for layer, device in zip(model.layers, places):
            memory.throw_exception_if_processing_interrupted()
            check_windows_commit(5)
            with torch.cuda.device(device):
                layer.to(device)
            with torch.cuda.device(device):
                if layer.kind == 'M':
                    state = layer.mixer.new_state(batch_size, device, dtype)
                elif layer.kind == '*':
                    state = layer.mixer.new_state(batch_size, capacity, device, dtype)
                else:
                    state = None
            states.append(state)
        logging.info('Creative Studio Nemotron allocated VRAM: %s MiB',
                     [round(torch.cuda.memory_allocated(device)/1024**2) for device in devices])

        def forward(embedding, position):
            hidden = embedding.to(dtype)
            for layer, device, state in zip(model.layers, places, states):
                if hidden.device != device:
                    hidden = hidden.to(device)
                with torch.cuda.device(device):
                    x = layer.norm(hidden)
                    if layer.kind == 'M':
                        x = layer.mixer.step(x, state)
                    elif layer.kind == '*':
                        x = layer.mixer.step(x, state, position)
                    else:
                        x = layer.mixer(x)
                    hidden = hidden + x
            return model.norm_f(hidden.to(primary))

        position = 0
        def feed(embedding):
            nonlocal position
            memory.throw_exception_if_processing_interrupted()
            hidden = forward(embedding, position)
            position += 1
            return hidden

        progress = utils.ProgressBar(rows)
        codes = torch.empty((batch_size, rows, cols), dtype=torch.long, device=primary)
        generators = [sampling.image_generator(seed, i, primary) for i in range(batch_size)]
        for embedding in prefix[:-1]:
            feed(embedding.expand(batch_size, -1))
        last_preview = 0
        for row in range(rows):
            hidden = feed(prefix[-1].expand(batch_size, -1))
            for col in range(cols):
                logits = image_token_logits(model.lm_head, hidden, vision_count)
                code = torch.cat([sampling.sample(logits[i:i+1], temperature, top_k, top_p, generator)
                                  for i, generator in enumerate(generators)])
                codes[:, row, col] = code
                if row < rows - 1 or col < cols - 1:
                    hidden = feed(F.embedding(code, vision))
            image = None
            if preview is not None and (time.monotonic() - last_preview >= 2 or row == rows - 1):
                image = ('JPEG', decoder.preview_image(preview, codes[0,:row+1], model.codebook), 512)
                last_preview = time.monotonic()
            progress.update_absolute(row+1, rows, image)
        return ({'samples': sampling.codes_to_latent(checkpoint, codes)},)


NODE_CLASS_MAPPINGS = {'NemotronImageGenerateSharded': NemotronImageGenerateSharded}
NODE_DISPLAY_NAME_MAPPINGS = {'NemotronImageGenerateSharded': 'Generate Nemotron Image on Two GPUs'}


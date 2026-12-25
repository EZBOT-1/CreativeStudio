# Creative Studio | Hardware & compatibility

Creative Studio is a free Windows x64 creative workspace. Large AI model weights and optional runtimes are separate downloads. Use this guide to choose a recipe, not as a guarantee that every listed model runs on your computer.

## GPU backends & planning

### NVIDIA CUDA

The primary accelerated path in the managed Windows backends. A compatible installed NVIDIA driver is required; particular compiled kernels require newer architectures/drivers. Detection is not proof of successful inference.

### AMD / Intel graphics

Graphics adapters may be detected for display, but this Windows build does not ship or validate a managed ROCm, DirectML or Vulkan GPU inference route. Do not assume AMD/Intel GPU acceleration. Use CPU-capable recipes, or a separately configured compatible local server only where its integration is supported.

### CPU and RAM offload

CPU-capable models can work without dedicated VRAM; they still need enough RAM and may be much slower. Offloading applies only where the selected runtime/model supports it. Keep extra RAM available for Windows, model loading and context.

### Storage and estimates

All figures in this guide are selected-recipe estimates or explicitly labeled publisher references, not universal minimums or benchmarks. Model weights, runtime packages, cache, resolution, quantization and batch size affect requirements. Download GB is disk storage, not VRAM. Model Library shows individual available estimates and setup/validation status.

## Memory guide by studio

| Studio | Representative VRAM budget | Compatibility and limitations |
| --- | --- | --- |
| Chat & coding | 0 GB VRAM with CPU Qwen3 4B; model-specific for GPU chat. | Start with the built-in 4B assistant recipe (about 8 GB system RAM estimated). Bigger quantized Ollama or llama.cpp models can need much more RAM and/or VRAM; context length and GPU offload change the cost. The model weights are a separate download. |
| Image generation & editing | About 6–8 GB VRAM for selected smaller image recipes; not a minimum. | Existing SD Turbo/SDXL recipes have 6–8 GB working-budget estimates. Larger FLUX, Qwen and custom workflows vary. Some ComfyUI/Diffusers recipes support CPU or RAM offload, often much slower; GPU-specific nodes may not. |
| 3D & texturing | 6 GB VRAM publisher reference for TripoSR; Hunyuan3D 2.0 shape 6 GB, shape + texture 16 GB publisher reference. | Typical app Hunyuan/geometry estimates are 8–12 GB VRAM with 16–48 GB RAM, depending on recipe. Most integrated 3D/texturing/AI rigging routes require CUDA; TripoSR has a CPU-capable adapter. PixelArtistry compiled GPU runtime requires NVIDIA Ampere or later and a CUDA 12.8-capable driver. The Blackwell-only TRELLIS recipe enforces sm_120 and 16 GB VRAM; this does not apply to every TRELLIS variant. |
| Video generation | About 10–12 GB VRAM for selected smaller templates, depending on model. | Examples in the catalog use estimated budgets of 10 GB for selected LTXV/1.3B and 12 GB for selected 5B templates. Resolution and frame count greatly change memory. Some models may require substantially more or GPU-only kernels. RIFE frame interpolation (not text-to-video) has a CPU-capable adapter. |
| Voice & transcription | 0 GB VRAM for supported CPU models; about 1–7 GB VRAM for selected smaller GPU speech recipes. | MOSS-TTS Nano ONNX, ZONOS3 Mini and Faster-Whisper have CPU adapters. Other supported speech adapters can use CUDA or CPU where explicitly supported. Qwen speech recipe is estimated at 7 GB VRAM; Breeze is CUDA-only and estimated at 11 GB. |
| Music & audio | About 4–8 GB VRAM for selected small/medium music recipes. | MusicGen Small/Medium have 4/8 GB estimated GPU budgets. Some MusicGen, AudioLDM and audio postprocessing adapters support CPU. Large or specialized generation recipes are model-dependent and may require CUDA. |
| AI rigging, World & training | No single minimum; AI rigging estimate about 12 GB VRAM, 32 GB RAM. | Manual mesh editing and printing tools are distinct from AI inference. AI world generation and media training depend on their model and runtime; some are reference-only or require additional setup. The local language training worker has a CPU route. |

## Source, license & downloads

### Free app and reviewable source

Creative Studio is distributed as a free beta Windows app. GitHub publishes release-specific source-review snapshots for inspection alongside available release assets. A snapshot may omit compiled components, weights, separately distributed dependencies or assets; it does not by itself establish a fully open-source license or reproducible build. Check release version, terms and third-party model licenses.

### Installer provenance

Current beta installers are not publisher-signed. Windows may identify an unknown publisher. Keep security checks enabled; review the official release, exact installer version, published checksum and source snapshot before running. A matching checksum establishes identity, not proof of safety.

### Optional models and services

The app does not bundle large AI weights. Some models require publisher access or specific licenses; optional connected services may have separate terms or charges. A catalog entry is not proof that a model is installed or locally inference-tested.

## Basis for the estimates

Figures derive from the app recipe planning tables in gpu_recommendations.py, model_memory.py, adapter contracts in adapters.py, GPU gating in auto_device.py and catalog_service.py, and runtime selection in comfy_launch.py. Publisher references already recorded by model_memory.py: [TripoSR](https://github.com/VAST-AI-Research/TripoSR), [Hunyuan3D 2.0](https://github.com/Tencent-Hunyuan/Hunyuan3D-2). These are references, not fresh benchmark results. See the selected model in the app for details.

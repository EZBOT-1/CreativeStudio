# World Studio compatibility matrix

Research inventory, not an installation or benchmark report. All entries lack end-to-end target-hardware certification in this inventory. No redistribution clearance is implied. Interactive video and splats are not editable meshes.

| Tool | Category | Output | Requirements and caveats |
|---|---|---|---|
| [HY-World 2.0](https://github.com/Tencent-Hunyuan/HY-World-2.0) | world | Editable mesh; Gaussian splats | Publisher releases generation code and WorldStereo weights; CUDA distributed/FlashAttention pipeline; 16 GB not demonstrated |
| [HunyuanWorld 1.0](https://github.com/Tencent-Hunyuan/HunyuanWorld-1.0) | world | Layered scene mesh | Released adapters; gated FLUX base; publisher tested Linux Python 3.10 Torch 2.5 CUDA 12.4 |
| [HunyuanWorld 1.0 Lite](https://github.com/Tencent-Hunyuan/HunyuanWorld-1.0) | world | Layered scene mesh | Same upstream project with quantization and cache; 4090 example, not a verified 16 GB baseline |
| [WorldGen](https://github.com/ZiYang-xie/WorldGen) | world | PLY mesh or Gaussian splat | Upstream low-VRAM mode reports about 10 GB; requires compatible Torch/PyTorch3D/depth stack and FLUX access; Windows/Blackwell inference unverified |
| [Matrix-3D 5B](https://github.com/SkyworkAI/Matrix-3D#pretrained-models) | world | Panoramic video and Gaussian splat PLY | Reference only. Publisher: full pipeline minimum 16 GB, 5B video 19 GB or 12 GB managed, optimization reconstruction 10 GB. Gated LoRA, separate mixed-format Wan/MoGe checkpoints, native Linux CUDA dependencies; no 5060 Ti certification. |
| [WonderWorld](https://github.com/KovenYu/WonderWorld) | expansion | Gaussian splats | Research CUDA pipeline; separate diffusion/depth dependencies; 16 GB unverified |
| [FlashWorld](https://github.com/imlixinyang/FlashWorld) | world | SPZ/PLY Gaussian splat; optional MP4 | Reference only. Publisher: 9 GB VRAM at about 10 min on an A800 with T5 + VAE offload; host RAM and Windows/WSL/Blackwell not verified. Official 20.94 GB CC BY-NC-SA checkpoint uses unrestricted pickle loading; no safe publisher tensor release found. |
| [HunyuanWorld Voyager](https://github.com/Tencent-Hunyuan/HunyuanWorld-Voyager) | expansion | RGB-D video; reconstruction | Released weights; publisher table lists 60 GB for 540p |
| [SceneDreamer](https://github.com/FrozenBurning/SceneDreamer) | environment | Rendered landscapes; neural scene representation | Published checkpoint at https://huggingface.co/FrozenBurning/SceneDreamer; legacy CUDA pipeline |
| [SceneDreamer360](https://scenedreamer360.github.io/) | environment | Gaussian splats | Research demonstrated; released runnable repository and weights not independently verified |
| [Text2Room](https://github.com/lukasHoel/text2room) | environment | Textured mesh | Published pipeline using pretrained diffusion and depth models; 16 GB unverified |
| [Text2NeRF](https://github.com/eckertzhang/Text2NeRF) | environment | NeRF | Published research implementation; legacy CUDA, diffusion and depth stack; 16 GB unverified |
| [LucidDreamer](https://github.com/luciddreamer-cvlab/LucidDreamer#usage) | environment | Gaussian splat PLY | Reference only. Full demo about 15 GB; SD 1.5 mini VRAM not reported. Experimental Windows recipe uses Torch 2.0.1/CUDA 11.8 with native rasterizer/KNN; Blackwell unverified. |
| [DreamScene360](https://github.com/ShijieZhou-UCLA/DreamScene360) | environment | Gaussian splats | Published refinement pipeline; paper uses GPT-4V for text stage, not eligible as default free local text workflow |
| [RealmDreamer](https://github.com/jaidevshriram/realmdreamer) | environment | Gaussian splats | Published pipeline optimizes splats per scene using pretrained diffusion; 16 GB unverified |
| [SceneScape](https://scenescape.github.io/) | environment | Projected scene geometry; rendered sequence | Official research pipeline; not engine-ready assets; supported Windows stack unverified |
| [Infinigen](https://github.com/princeton-vl/infinigen) | procedural | Editable Blender geometry and materials | Procedural, not model weights; BSD-3-Clause code; Linux/macOS upstream setup; RAM usage depends on scene |
| [Infinigen Indoors](https://github.com/princeton-vl/infinigen/blob/main/docs/source/HelloRoom.md) | procedural | Editable furnished Blender scene | Same BSD-3-Clause project; no separate weights; no native app validation |
| [WorldMirror 2.0](https://github.com/Tencent-Hunyuan/HY-World-2.0) | reconstruction | Scene depth, camera estimates, reconstruction | Published WorldMirror-2 inference and weights; use documented backend only; 16 GB unverified |
| [WorldMirror 1.0](https://github.com/Tencent-Hunyuan/HunyuanWorld-Mirror) | reconstruction | Points, depth and cameras; Gaussian reconstruction where supported | Published inference/weights; memory scales with views; 16 GB unverified |
| [VGGT](https://github.com/facebookresearch/vggt) | reconstruction | Depth; points; cameras; tracks | Published checkpoints; memory scales with view count; review exact checkpoint license (not a new world generator) |
| [DUSt3R](https://github.com/naver/dust3r) | reconstruction | Point maps and scene reconstruction | Published checkpoints; review noncommercial terms for code/checkpoints; not a text generator |
| [MASt3R](https://github.com/naver/mast3r) | reconstruction | 3D correspondences; point maps | Published checkpoints; review checkpoint and research-use terms; not a text generator |
| [Spann3R](https://github.com/HengyiWang/spann3r) | reconstruction | Point cloud | Published v1.01 checkpoint and DUSt3R dependency; check both licenses; 16 GB unverified |
| [HunyuanWorld 1.5](https://github.com/Tencent-Hunyuan/HY-WorldPlay) | interactive | Interactive video | Same model family as WorldPlay; lightweight/offload path documented, not an editable mesh |
| [Matrix-Game 2.0](https://github.com/SkyworkAI/Matrix-Game/blob/main/Matrix-Game-2/README.md) | interactive | Interactive video | Checkpoint release; tested Linux with at least 24 GB NVIDIA VRAM and 64 GB RAM |
| [GameCraft](https://github.com/Tencent-Hunyuan/Hunyuan-GameCraft-1.0) | interactive | Interactive game video | Published research code/checkpoints; CUDA runtime; 16 GB unverified |
| [Oasis](https://oasis-model.github.io/) | interactive | Interactive video | Open 500M variant distinguished from hosted model; 16 GB and commercial-use verification pending |
| [NVIDIA Cosmos](https://github.com/nvidia-cosmos/cosmos-predict2.5) | interactive | Generated video | Linux/CUDA reference stack; Apache-2.0 code, model terms separately; not mesh output |
| [WorldPlay](https://github.com/Tencent-Hunyuan/HY-WorldPlay) | interactive | Interactive video | Alias/family of HunyuanWorld 1.5; 5B variant published; offload and hardware suitability depend on variant |

### External WanGP references

WorldMirror 2.0 and the installed WanGP v20.21 MapAnything mode reconstruct overlapping views; their point clouds or splats are not editable meshes. LingBot-Map 2.0 was not declared by the connected version. Hy-Nomas and EVOKE are interactive video, not world assets. Creative Studio does not start these external routes, bundle their weights or certify 16 GB fit. Consult the model cards and [WanGP model docs](https://github.com/deepbeepmeep/WanGP/blob/main/docs/MODELS.md) for version and license.

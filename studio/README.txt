Creative Studio

Creative Studio is a free Windows x64 beta creative workspace.
Open Home > Hardware & compatibility for GPU/CPU support, example VRAM budgets,
and source/installer details, or read Hardware Compatibility.md.
Individual model requirements and licenses vary; a catalog entry is not
a guarantee of installation or inference support. Release-specific public
source-review snapshots do not imply a fully open-source license.

Open Creative Studio from the Windows Start menu. Models are optional and are
stored beside the app, under the Creative Studio data folder (existing installations may retain LocalAI). The installer contains the GUI, preview
renderer, and small engine source packages, but no AI model weights.

Use Model library for integrated models, or Discover more models to search public
repositories. Discovery downloads are files only: a compatible app adapter is
still needed for models outside the integrated list. Public download availability
does not mean unrestricted commercial licensing. Each listing shows its license.

Downloading an integrated model also prepares its required runtime on demand.
These runtimes can be several GB in addition to the model file sizes shown.
Install/update engine buttons are available in Check setup. Most managed GPU
generation recipes target NVIDIA CUDA; selected model adapters support CPU
inference or RAM offload. Review Hardware & compatibility before downloading.
AMD/Intel GPU acceleration is not validated by this Windows build.

Image to 3D accepts a dropped or selected image. The Creative assistant first
offers 1-8 image choices, then sends the selected image to 3D. Print-friendly mode
changes only the image prompt; it does not repair meshes or certify printability.

Rigging includes automatic UniRig prediction and manual joint placement with
selectable body parts. Manual binding uses Blender in the background. The viewer
supports dragging to rotate, scrolling to zoom, and Shift-drag/right-drag to pan.

GPU tasks run one at a time. Tasks in the header shows running and queued work.
Progress percentages apply to the current reported stage. Voice/music loading
stages may have no percentage. Cancel stops app-owned work and keeps downloaded
model fragments for resume. Completed results remain available for preview/save.

Third-party engines retain their own licenses. Packaged engine source and license
files are available in assets/source-*.zip. model-viewer uses Apache-2.0; its
license is in assets/model-viewer.LICENSE. Model licenses apply separately.
Creative Studio 0.3

Open Creative Studio from the Windows Start menu. The app scans CPU, RAM,
graphics hardware and VRAM during startup. Click the hardware badge for details.

The installer contains the desktop app, interface and optional runtime source
packages, not large AI model weights. Use Model library to choose downloads.
Review the exact files, disk space, license and code approval before installing.
Verified source metadata does not mean a checkpoint was inference-tested.
Models over the detected GPU budget are hidden by default. Show models that need
CPU offloading reveals supported offload candidates; unsupported recipes remain
labeled and disabled. Hardware budgets are estimates, not guarantees.

Each creation page has a Model picker for compatible installed models. Settings
are integrated with the app theme. The Tasks menu shows queued jobs, progress,
elapsed time and cancellation. GPU-heavy work and model loading are serialized.

View 3D Model and Rigging share the same orbit/pan/zoom viewer. The 3D tools can
inspect topology, repair bounded holes, export GLB/OBJ/STL/3MF/FBX/PLY/BLEND, or
simplify a copy using a triangle target slider and number box. The original is
preserved. Actual output counts are reported; exact targets are not guaranteed.

UltraTex texturing can be selected separately with Use UltraTex: Yes/No on mesh
generation pages. The 3D & texturing page supports calibrated 6 or 10 views.
Ordinary image prompts are preserved; printing wording is added only when the
Prepare for 3D printing checkbox is enabled. PixelArtistry image workflows also
appear in the model library and installed image model picker.

PixelArtistry dependencies use an isolated runtime and reuse existing ComfyUI
model paths. The first model install can prepare Python, tools and a compatible
PyTorch package on demand. GPU drivers must already be installed. Publisher-gated
free checkpoints require the user's own publisher permission and sign-in.

Downloads show downloaded/total GB, speed and estimated remaining time. Cancel
removes newly created model download files and folders while preserving existing
models and files shared by another installed or active model.

Mirror rigging reflects matching enabled joints across an adjustable plane.
Manual binding falls back to normalized distance weights if automatic heat
weights fail. Review deformation before using a fallback rig in animation.
The local 3D rig editor supports selectable joints/bones, pose controls, undo,
keyframes, clip playback and exporting an edited animated GLB copy.

Prepare for 3D printing changes the image prompt only. Geometry tools do not
guarantee printability or recognize all missing anatomical/semantic parts.

The app is Windows x64 software. CPU inference is available only where a model's
adapter supports it; CUDA-only 3D/rigging models require a compatible NVIDIA GPU.
Other computers need their own runtime/model validation. Managed local inference
runs on your own hardware; optional connected services may have separate charges.
License conditions and hardware/storage limits still apply.

Standardized benchmarks are optional and require code approval. Missing speed
and quality ratings are shown as Not rated. Quality reviews are separate from
speed measurements. Existing models, ComfyUI workflows and user settings are
preserved during an upgrade.


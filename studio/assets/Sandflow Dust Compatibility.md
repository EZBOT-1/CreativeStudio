# Sandflow Dust: publisher metadata and isolated program-only graphs

Sandflow Dust 9B, 4B and 2B generate editable Sand3D Python for a single object from text or visual reference. Creative Studio's supplied graph is text-to-program only. It previews source as data; it never evaluates it or installs a code execution environment. Separately, Custom Workflows > Dust Mesh Preview can convert a supported bounded subset of a saved program into an editable, tessellated GLB. It interprets geometry operations as data, never runs the original script, and requires separate explicit approval before saving. Approximate preview lists omitted operations; it is not an exact CAD, playable game asset or printability guarantee. No model or node pack is bundled. To run a generation-only graph, a compatible local ComfyUI 0.47.0 or later with a reviewed Dust Generate node setup and the exact selected model file is required. Publisher recommends 32 GB RAM. Windows RTX 5060 Ti fit and inference have not yet been validated.

Model source revision: 661eb1441408f8989e78e9b1c923aac6bd4bf538. Official weights are CC BY-NC 4.0; the node pack is Apache-2.0. Check each exact file size and hash in Manage Models. The full publisher example includes a separate node that executes generated Python. Upstream's Windows checks are not a full OS sandbox; Creative Studio does not run or enable that executor. In-app download approval, when offered, is only for the exact tensor file.

- https://huggingface.co/Sandflow/dust-research-v1-comfyui
- https://huggingface.co/Sandflow/dust-research-v1-comfyui/blob/661eb1441408f8989e78e9b1c923aac6bd4bf538/SHA256SUMS
- https://github.com/Sandflow-ai/comfyui-dust#security

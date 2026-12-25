# Third-party notices and asset provenance

Third-party source, runtime packages, weights, library code, workflow layout/metadata and other assets have different licenses. No blanket license applies to everything listed here. The audited snapshot retains licenses and notices with included source where established; no model weights or compiled runtime assets are distributed. Check the actual upstream license and access terms for each model and dependency. The external source references below are informational and are not instructions to install unreviewed code. New license files were retrieved from pinned public upstream revisions; see `third-party-licenses/license-provenance.json` for exact URLs, revision, size and SHA-256.

## Included vendor files and derivatives

| Component | Scope and notices |
|---|---|
| three.js 0.187.0 | Original JS distribution and selected examples, MIT, `studio/assets/three/LICENSE` and version metadata. [Upstream](https://github.com/mrdoob/three.js). |
| Draco | Unchanged generated decoder JavaScript, Apache-2.0, `third-party-licenses/LICENSE-DRACO.txt`; separate `.wasm` binary omitted. [Upstream](https://github.com/google/draco). |
| meshoptimizer | MIT, original meshopt decoder module and embedded copyright, `third-party-licenses/LICENSE-MESHOPT.txt`. Some vendor JS distribution files carry embedded implementation data; these are vendor code distributions, not first-party source. [Upstream](https://github.com/zeux/meshoptimizer). |
| Spark 2.4.0 | MIT, original distribution and `studio/assets/spark/LICENSE` with npm provenance. [Upstream](https://github.com/sparkjsdev/spark). |
| model-viewer | Apache-2.0, `studio/assets/model-viewer.LICENSE`, original notices preserved. Its bundled Lit BSD-3-Clause and three.js MIT notices retained with full upstream license texts. [Upstream](https://github.com/google/model-viewer). |
| Comfy Org workflow templates | MIT, official and adapted graph layouts/configuration metadata retained. `third-party-licenses/LICENSE-COMFY-WORKFLOW-TEMPLATES.txt`. Local comparisons matched template identifiers/node graphs and exact or adapted official template metadata. [Upstream](https://github.com/Comfy-Org/workflow_templates). |
| PixelArtistry Print, UltraTex and Direct3D graph layout | MIT scopes for the workflow layouts/notes, not blanket model/node licensing. `third-party-licenses/LICENSE-PIXELARTISTRY-PRINT.txt`, `LICENSE-PIXELARTISTRY-ULTRATEX.txt`, and `studio/assets/direct3d/LICENSE` with pinned manifest. [Print](https://github.com/pixelartistry/PixelArtistry-Image-to-3D-Print), [UltraTex](https://github.com/pixelartistry/PixelArtistry-UltraTex). Model weights and nodes use separate terms; some model variants are non-commercial or research-only. |
| GameAsset-Tex-4B | Pinned workflow and full code/weight license notices, `studio/assets/workflows/gameasset-LICENSE.txt` and `gameasset-NOTICE.txt`; MIT code and Apache-2.0 weights as separately stated by publisher. No weights/node install included. [Upstream](https://github.com/studie-tech/GameAsset-Tex-4B). |
| Practical-RIFE v4.22 | Adapted source `studio/rife422_model.py`, accompanying warp/worker code; MIT notice `studio/assets/Practical-RIFE.LICENSE`. Checkpoint intentionally omitted. [Upstream](https://github.com/hzwer/Practical-RIFE). |
| Native phone helper dependencies | Associated first-party Go helper source plus original dependency license inventory and full notices under `studio/assets/phone-direct/licenses/` (Pion and linked modules). No binary included. |
| ZONOS3 Mini / vendor header notices | Exact upstream build provenance, compatibility patch, license/notices, and selected licensed header source with embedded notices as present in original source. CLI binary omitted. `studio/assets/zonos3-ggml/`. |
| CPU sensors | First-party C# probe and LibreHardwareMonitor notice/license retained; runtime libraries omitted. See `studio/assets/cpu-sensors/`. |

License copies are scoped to the respective third-party materials. Project branding remains part of the CreativeStudio project; this snapshot makes no separate trademark grant.

## Omitted model/engine source archives

The exact v0.9.284 packaged source archives are omitted, not silently relicensed. Their original filenames/sizes/hashes are listed in `OMITTED-FILES.csv`. The corresponding adapters remain in the application source. Some archives are separately repackaged and contain nested components; original source clones are not byte-identical replacement artifacts.

| Artifact | Upstream project / observed license caveats |
|---|---|
| source-ace.zip | [ACE-Step 1.5](https://github.com/ACE-Step/ACE-Step-1.5): MIT; nested nano-vllm MIT. |
| source-breeze.zip | [Breeze-TTS](https://github.com/breezeblue-ai/breeze-tts): Apache-2.0. |
| source-triposr.zip | [TripoSR](https://github.com/VAST-AI-Research/TripoSR): MIT. |
| source-unirig.zip | [UniRig](https://github.com/VAST-AI-Research/UniRig): MIT with nested Michelangelo GPL and Pointcept MIT; not an entirely MIT archive. |
| blip-inference.zip | [BLIP-3D](https://github.com/SalesforceAIResearch/BLIP-3D): CC BY-NC 4.0, with nested TRELLIS.2 MIT; non-commercial restrictions apply. |

Nemotron's duplicated workflow JSON was omitted conservatively while its local GPL-derived workflow and NVIDIA model/license notices are preserved as reference under `studio/assets/nemotron-image/`. The OrcaSlicer-derived printer dataset was omitted because extracted-data redistribution terms require further review; [OrcaSlicer upstream is AGPL-3.0](https://github.com/OrcaSlicer/OrcaSlicer/blob/main/LICENSE.txt). Restore these through an appropriate, separately reviewed and licensed source, if needed. No model licenses have been translated into a blanket commercial-use statement.

All retained Python/JavaScript first-party application files are intended to be inspectable; original embedded upstream notices are preserved. A local license/provenance audit is not a guarantee of clean-room authorship or legal clearance for public release. The project owner should review terms and the application license decision before publishing.


Krea 2 Raw and Turbo are catalog references only; no Krea weights or executable inference adapter are included. See the catalog for upstream access and license terms.

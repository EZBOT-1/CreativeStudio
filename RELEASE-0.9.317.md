# CreativeStudio v0.9.317 (Beta)

A free Windows x64 workspace for local AI image, video, 3D, voice, music, chat and workflows.

## Highlights
- Explicit supported Native/External model choices and precise profile selection without silently substituting models or lowering named quality.
- Automatic approved-library discovery, exact verification of large checkpoints, visible per-file progress and cancel/retry.
- Existing-model reuse with identity and integrity checks; no unnecessary automatic downloads of already available files.
- Improved Engine 3D mesh generation and texturing routes, status feedback, same-session task reconnect and targeted cancellation.
- Better maintenance isolation, safe model changes and clear missing/changed/unverified prerequisite diagnostics.

## Measured development checks
Native Pixal3D generated an actual geometry-only GLB with 499,248 triangles through an isolated CreativeStudio production-service test (254.36 seconds worker time, 475.19 seconds including verification and admission, 4.39 GiB peak reserved). Exact checkpoint identities and worker outputs were independently validated. This is not a result for every machine or model.

GameAsset-Tex-4B completed a real external texture reference at reduced 512 resolution, 10 views and a 1024 atlas. Experimental native replay executed both sampler passes but failed the declared equivalence threshold and was slower. The existing external provider remains the appropriate route; full-resolution results and a complete native texture backend are not established by this test.

TRELLIS2 matched a previous external output byte-for-byte; warm external was 39.66 seconds versus warm native 65.92 seconds on the tested setup. Automatic routing is retained, not promoted on the basis of a Native label alone.

## Verification and limitations
193 CPU tests, 54 source UI checks, 54 extracted UI checks and four local phone ownership tests passed. All 1,181 extracted installer entries matched exact compiled build inputs; private identifier checks and compiled module checks were performed. This is a beta, unsigned installer, not a claim that every catalog model works. Installer execution on a clean machine and live GPU inference using this exact installer remain unverified. Some models require separately obtained compatible runtimes/weights, GPU memory, or license acceptance. Native GameAsset is not a production route. No model checkpoints are supplied by the source snapshot; the installer retains only the publisher-licensed MIT Practical-RIFE interpolation checkpoint.

The public beta no longer redistributes five optional historical engine source bundles; use an existing compatible licensed installation or provide the exact reviewed local archive. Original benchmark and generic printer examples replace unresolved datasets, while upgrades preserve existing printer files. Affected optional setup fails closed with an exact local-file instruction and never silently substitutes an archive.

## Install or update
Download the Windows x64 setup asset, verify its checksum, and run it after reviewing the unsigned publisher warning. Existing app settings and connected model libraries should be backed up first. Install Update in Settings > General can select a newer official release. If an issue occurs, keep a backup and return to your previous official compatible release. Never delete or reinitialize your current model library simply to update. In Settings > Model Connections, locate approved existing model folders and verify exact files before use.

The matching tagged source is a review snapshot, not a complete reproducible installer build. See [BUILD.md](BUILD.md), [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md), and [LICENSE-NOTICE.md](LICENSE-NOTICE.md). Third-party models and dependencies remain subject to their own license terms.

Windows setup size: 164,731,286 bytes  
SHA-256: 56A31FDE9B14E9DF78C0F7AA3F615AC2AE0B8EB0F1960EEE19696D76A1DCCAC7

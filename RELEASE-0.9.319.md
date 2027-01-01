# CreativeStudio v0.9.319 (Beta)

This Windows x64 update combines the model-verification recovery fix prepared in 0.9.318 with improved approved ComfyUI library reuse.

## Changes
- A completed model-file verification no longer leaves controls permanently locked when a catalog refresh fails. Its result remains visible, the cached stale actions stay blocked, and Refresh can be retried without resubmitting a job. Duplicate submissions are prevented.
- Exact verified weights at the top level of an approved ComfyUI models folder and in reviewed model categories are now eligible for reuse. Unknown directories, redirected paths, revoked sources and corrupt files are excluded. Shared originals remain independently owned and are not deleted.
- Existing compatible external/native routes, options and model-storage policies are preserved. No new model weights or optional source archives were added.

## Verification and limitations
197 CPU tests (including four phone ownership tests), 16 new physical disk reuse cases and 82 relevant existing regression checks passed. Some of the 82 overlap with the main suite. Nine source UI suites and nine exact extracted UI suites passed, each including eight verification-recovery scenarios. All 1,183 inertly extracted installer payload entries matched their compiled inputs; exact privacy checks and comparison against the prior reviewed release passed. A resource-only test of the extracted compiled app reported application readiness in an isolated profile. Real filesystem reuse tests used synthetic exact-file fixtures, not a user's library; directory junctions were exercised directly and file reparse metadata was simulated because the test host lacked file-symlink privilege.

This is an unsigned beta installer. Clean-machine installation, live GPU inference, and every optional model/backend on this exact build remain unverified. Native GameAsset texture replay is still experimental; previously compatible external routes remain appropriate. The reviewed source and installer retain the prior dependency omissions and licensing constraints. The embedded notes describe private-candidate preparation; this public release carries the identical verified installer bytes.

## Install or update
Download the Windows setup and verify its SHA-256 against the checksum asset. Back up existing settings and model-library configuration first; do not delete existing model files simply to update. Settings > General > Check for Updates can select the newer official release. Windows may show an unsigned publisher warning. The matching tagged source is a review snapshot rather than a complete reproducible installer dependency distribution; see BUILD.md and THIRD-PARTY-NOTICES.md.

Windows setup size: 164,742,515 bytes  
SHA-256: 8C0AF294453C7D055B60ED5AFE275FA96522CED2319D281466AE96CC7DAA56BC

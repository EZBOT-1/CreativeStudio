# Source review and build notes

This source snapshot is for inspection of the actual v0.9.319 application. It intentionally leaves out large binaries, checkpoints, external source archives and selected separately licensed assets. It is **not** a complete build-from-scratch dependency distribution; do not claim a byte-identical published installer can be rebuilt from this directory alone.

## Desktop Python environment

The reference build used Windows x64 CPython 3.11.18, PyInstaller 6.22.3, pywebview 6.2.1 and Inno Setup. NumPy 2.4.6 (CPython 3.11 x64) was additionally included with its distribution licenses for this build. Versions of the directly used desktop libraries from the reference environment are recorded in `requirements-desktop.txt`. Optional studios use separate runtime environments with their own packages; do not install every model-specific Python package into this desktop environment.

For source inspection, use a disposable working copy, not a folder containing existing CreativeStudio settings/models. Commands below assume CPython 3.11 x64 and its launcher are installed on Windows, shell at repository root:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-desktop.txt
.\.venv\Scripts\python.exe -B studio\studio.py --verify-installation
```

The last command checks required UI resources, icon and component availability. It creates `studio/install-verification.json` and does not perform AI inference. Optional backends may report unavailable. A successful static resource check is not a full functional smoke test.

Running the desktop GUI from source uses `studio/studio.py`, which sets its source directory as the app folder and expects data/backends adjacent to it. The source launcher `studio/Start-Creative-Studio.bat` is preserved from the release and expects the packaged executable/runtime layout. Do not run source scripts as administrator unless specifically required and understood. Some backend installers require network access. Use a separate empty test/data directory to avoid mixing your development environment with an existing installed copy, and review setup requests before approving:

```powershell
.\.venv\Scripts\python.exe -B studio\studio.py
```

WebView2 Runtime is required for a normal Windows embedded browser. Obtain the official Microsoft runtime from [WebView2](https://developer.microsoft.com/microsoft-edge/webview2/). Source GUI operation may lack some vendor readers, decoding, optional workflow definitions and backend integrations because the original optional assets are intentionally excluded.

## Packaging

The original `CreativeStudio.spec` and `CreativeStudio.iss` are retained unchanged for review. Build tools and exact versions can be inspected in `requirements-build.txt`. In a clean environment, after restoring every dependency/input filename referenced by the original scripts under its appropriate terms:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm --workpath .build --distpath studio-dist CreativeStudio.spec
# With Inno Setup installed, compile CreativeStudio.iss using its ISCC compiler.
```

The original Inno script includes Microsoft WebView2 and Visual C++ redistributable setup files as separate inputs. Obtain official redistributables, confirm terms and source checksums, place under the exact expected names used in the script. PyInstaller and Inno packaging from this snapshot were **not** rerun as a standalone clean-room build. The installer script may require separately restored exact assets and any associated license documentation. Do not remove or circumvent hash/integrity checks simply to get a build to work.

## Optional native helpers and external dependencies

- Direct download helper: `native/phone-direct/{main.go,go.mod,go.sum}`. The adjacent historical release helper binary and independent rebuild had the same hash as the exact v0.9.317 frozen binary. The binary is not included here. Build using Go 1.27.5 x64 Windows and pinned module dependencies; see `go.mod` and `go.sum`, and `studio/assets/phone-direct/licenses/`. A newly built helper is not automatically accepted until its actual tested identity matches the pin in `studio/rtc_pion_pin.py`; no clean-room rebuild is claimed. The source references the helper path `studio/assets/phone-direct/CreativeStudioDirectTransfer.exe`.
- CPU temperature probe: `studio/assets/cpu-sensors/CpuTemperatureProbe.cs` is first-party C# source. Obtain LibreHardwareMonitor 0.9.6 and its compatible dependencies separately from [upstream](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor/tree/v0.9.6); no DLLs or compiled probe were bundled in this source snapshot.
- ZONOS3 Mini: the pinned upstream revision, compiler/build provenance and notices are in `studio/assets/zonos3-ggml/runtime-manifest.json` and `notices/`. See [upstream source revision](https://github.com/Zyphra/ZONOS3-Mini/tree/77a3bafdeb2eb2b99d1c15d2bf3339b6062bfc74). The output CLI is not included; optional features require a separately prepared and checked runtime.
- Draco decoding: third-party decoder JavaScript and notices are retained, but `draco_decoder.wasm` is not. Restore the matching version separately from three.js package provenance (`studio/assets/three/version.json`) under its license for WASM decoding.
- Practical-RIFE adapted code is retained with its MIT license. The `rife422.pth` checkpoint is excluded; obtain only an authorized matching checkpoint if using interpolation.
- External source archives are not included (`source-ace.zip`, `source-breeze.zip`, `source-triposr.zip`, `source-unirig.zip`, `blip-inference.zip`). See [third-party source references](THIRD-PARTY-NOTICES.md) and original hashes in `OMITTED-FILES.csv` and `studio/assets/runtime-packages.json`. An upstream clone alone will not reproduce the exact repackaged archive bytes; restore the original separately reviewed artifact or prepare/revalidate a legitimate new package, not an unchecked substitute.
- The standalone Nemotron workflow JSON files are retained byte-for-byte from the pinned upstream revision with separate GPL/NOTICE and applicable NVIDIA model terms. No Nemotron weights are included. The old extracted OrcaSlicer-derived printer dataset is not distributed; fresh installs include two original illustrative generic profiles. Import or create your verified printer settings. Existing installed printer profiles are preserved.
- The previous unresolved benchmark image was replaced with an original author-created procedural geometry fixture. Its exact hash and provenance are included; compare only identical fixture/configuration results.

Model catalogs and workflow schemas are included for inspection. They declare download URLs and adapter options but do not supply model weights, an inference server, GPU drivers or access credentials. Choose only publisher-supported model/runtime combinations for your machine. No running AI service or background GPU workload is required to review the source files.


## Optional local engine source archives

The public beta neither redistributes nor downloads the five listed historical source ZIPs automatically. For fresh setup of an affected optional backend, use an existing compatible licensed verified installation, or independently obtain an authorized exact archive and place it in Runtimes/SourceArchives beside the CreativeStudio app folder (legacy installed exact assets remain accepted). See OPTIONAL-SOURCE-ARCHIVES.csv for exact names, checksums and upstream references. The app fails closed before extraction when files are absent or changed. An upstream clone alone is not asserted to reproduce the exact historical archive; no unchecked substitute is accepted. Existing already-ready compatible runtime routes continue to work.

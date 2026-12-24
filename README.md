# CreativeStudio | v0.9.257 source review snapshot

CreativeStudio is a Windows x64 workspace for running local AI and creative tools. It provides interfaces for image and video generation/editing, 3D generation and texturing, rigging, 3D printing preparation, local chat/coding assistance, voice and audio, workflow management, and optional phone connectivity. Model and runtime availability depend on the installed backends, the selected model and its license, the machine's hardware, and successful setup. Not every catalog entry is an installed, tested model.

## Inspect the application before running it

- [Desktop entry point](studio/studio.py), [desktop interface](studio/index.html), [chat](studio/chat_service.py), [workflow definitions](studio/assets/workflows/), [model catalog](studio/assets/catalog.json), [backend setup](studio/backend_setup.py), [model downloads](studio/model_downloads.py), [phone web service](studio/studio_web.py), [local MCP server](studio/studio_mcp.py).
- [GameAsset-Tex integration](studio/gameasset_tex.py) and [isolated Triton setup](studio/gameasset_triton.py) show the model/dependency review and download logic.
- [Associated native phone helper source](native/phone-direct/) and [CPU temperature probe code](studio/assets/cpu-sensors/CpuTemperatureProbe.cs) are included; compiled helpers and runtime libraries are not.
- [Build and setup notes](BUILD.md), [third-party notices](THIRD-PARTY-NOTICES.md), [source manifest](SOURCE-MANIFEST.json) and [exact omissions](OMITTED-FILES.csv).

This is an inspectable source **snapshot**, not the entire installer payload, a turnkey standalone build, or a bit-for-bit reproducibility claim. Retained release-input files are copied byte-for-byte from the verified v0.9.257 source. Compiled executables, DLLs, runtime bundles, AI checkpoints, and selected assets with unresolved separate redistribution rights were excluded. The associated Go helper source and publication documentation are identified separately. Optional functionality can remain unavailable until its separately licensed assets, tools, models, and other compatible dependencies are restored. No private conversations, personal project files, API credentials, installer executables, or model downloads belong in this source tree.

## Download the application

The Windows installer is a separate release asset, not source code. The verified local v0.9.257 release installer had the following identity:

- Filename: `Creative Studio Setup 0.9.257.exe`
- Size: 153,894,042 bytes
- SHA-256: `C4C1C4D5E4825D90E3469E33B19B7E67944AFD43B27C7C66BBD47539EB311752`
- Windows digital signature: **not signed**.

Check the hash of the installer obtained through a trusted release channel; the hash identifies these bytes, not a publisher signature or proof of safety. Do not bypass OS security warnings merely because a hash is published. The source archive does not establish that an arbitrary installer was built from this source.

## Models and security

Model setup is optional. Local inference may require several GB of model weights and runtime packages, publisher sign-in, and hardware-specific dependencies. Model catalog links and available metadata are not a license grant or an inference-test guarantee. Third-party model and code licenses apply separately. The app may run external engines and invoke tools or install third-party workflows/dependencies after review. Review the specific code and weights before installation; third-party node code is executable and neither static inspection nor a checksum guarantees safety.

The v0.9.257 GameAsset-Tex setup uses pinned publisher revisions and checksums, separate dependency approval, an isolated compatible Triton/Python supplement, and avoids replacing shared ComfyUI Python. That automatic setup currently targets Windows x64 embedded CPython 3.13.14 and PyTorch 2.14.1+cu130 only. Existing backends are not replaced automatically. The app's readiness and verified-output status are distinct. Other combinations require independent validation.

Phone access is optional. It requires a host computer and supported connection configuration; keep authentication enabled. Do not publish paired devices, account data, relay tokens, logs, or local service addresses. Local generation does not mean all setup and model downloads work offline.

## Scope and license

No blanket open-source license is granted here for the CreativeStudio application code. The project owner has not yet selected one. Third-party portions retain their own notices and terms. See [LICENSE-NOTICE.md](LICENSE-NOTICE.md) and [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md). Model weight licenses and optional external engines have different restrictions. The presence of a source link does not establish permission to redistribute or use a model commercially.


## Release trailer

https://github.com/user-attachments/assets/f20d345a-bd94-4420-8745-55bfad8abd06

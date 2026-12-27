<p align="center">
  <img src="studio/assets/app-icon.png" alt="CreativeStudio logo" width="100">
</p>

<h1 align="center">CreativeStudio</h1>
<p align="center"><strong>Your all-in-one local AI creative suite.</strong></p>
<p align="center">
  <a href="https://github.com/EZBOT-1/CreativeStudio/releases/tag/v0.9.289"><strong>Download for Windows</strong></a> ·
  <a href="#release-trailer">Watch the trailer</a> ·
  <a href="https://github.com/EZBOT-1/CreativeStudio/issues">Share feedback</a>
</p>

CreativeStudio brings images, 3D models, video, music, voices, AI assistants, and automated workflows together in one free Windows application. Explore what local AI can do without having to juggle a different interface for every creative task.

## Release trailer

https://github.com/user-attachments/assets/f20d345a-bd94-4420-8745-55bfad8abd06

## One studio. Endless possibilities.

| Studio | What you can create |
| --- | --- |
| **Image Studio** | Generate, edit, upscale images and remove backgrounds. |
| **3D Studio** | Create meshes from images or text, texture models, and prepare assets for 3D printing. |
| **Rigging & Animation** | Prepare characters and bring 3D assets to life. |
| **Video Studio** | Explore text-to-video, image-to-video and video tools. |
| **Voice Studio** | Generate narration, clone and design compatible voices, transcribe audio, and manage saved voice profiles in one workspace. |
| **Music Studio** | Create music and sound effects with supported models. |
| **AI Chat & Coding** | Work with local AI assistants, project files and creative tools. |
| **Workflow Studio** | Connect compatible models and tools into reusable creative workflows. |

## Built around your hardware

- **GitHub updates:** Get notified when a newer Windows installer is published or check manually at the top of Settings > General. Choose Install Update to download and verify the installer; Windows may ask for approval before installation.
- **Local AI:** Run supported models on your own computer. Manage Models now includes a Voice-to-Voice category with four external runtime references; live conversation adapters are not integrated yet.
- **One model library:** Detect and reuse exact verified local weight files, and connect existing backends in Settings > Model Connections. Some files require a verified local copy.
- **GPU memory management:** Automatically release supported idle models between jobs, or use Free VRAM. Active tasks and external backends are left alone.
- **Creative control:** Choose the tools and settings that fit your project.
- **Simple and advanced modes:** Start with the essentials or customize your workspace.
- **Mobile connectivity:** Connect a supported phone to CreativeStudio running on your PC. Manage shared chats, reuse authorized voices, review compatible models and workflows, edit selected image regions, trim audio, and inspect session 3D models. Some advanced desktop functions still require the PC.

## Get started

**[Download CreativeStudio v0.9.289](https://github.com/EZBOT-1/CreativeStudio/releases/tag/v0.9.289)** — Windows x64 beta

1. Open the release and download the Windows installer.
2. Launch CreativeStudio and choose your workspace mode.
3. Select a supported model and let CreativeStudio guide you through its setup.
4. Start creating!

Model downloads and initial setup may require an internet connection. GPU and memory requirements vary by model; an NVIDIA GPU is recommended for many intensive generation tasks. Some integrations require additional setup, and not every catalog entry has been tested.

## Explore the project

This repository shares the application source for v0.9.289, including the desktop interface, model management, chat, workflow tools, and backend integrations. You can explore how CreativeStudio works and review the code directly.

- [Hardware and compatibility guide](studio/Hardware%20Compatibility.md)
- [Build and setup guide](BUILD.md)
- [Application source](studio/)
- [Model catalog](studio/assets/catalog.json)
- [Workflow definitions](studio/assets/workflows/)
- [Source manifest](SOURCE-MANIFEST.json) and [separate dependencies](OMITTED-FILES.csv)
- [Third-party notices](THIRD-PARTY-NOTICES.md)

The source snapshot is intended for review and development. Model weights and certain separately distributed runtime assets are not included, so rebuilding the complete installer requires restoring compatible dependencies as documented.

## Help shape CreativeStudio

CreativeStudio is in active beta, and community feedback makes a difference. If you try it, share what worked well, report bugs, or suggest a model or feature in [Issues](https://github.com/EZBOT-1/CreativeStudio/issues).

## Release details

The Windows installer is currently unsigned. Windows may display a publisher warning; review the release and verify the installer checksum before running it.

- Version: v0.9.289 (Beta)
- Installer size: 154,698,436 bytes
- SHA-256: `CECD69C35BB08C6D0ADF360C28E12E5292C73FDDED11FE27F733786822FC3F71`

Third-party models, code and dependencies have their own applicable licenses. See the [license notice](LICENSE-NOTICE.md) and [third-party notices](THIRD-PARTY-NOTICES.md).


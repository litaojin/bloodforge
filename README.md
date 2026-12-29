# BloodForge

**English** · [简体中文](README.zh-CN.md)

BloodForge is a scriptable 3D scene-building and previsualization tool for video production. The geometry core is written in Blood. Stage can open supported Blender files, inspect scenes, and render stills and video **without installing Blender or `bpy`**.

## Install with an agent

Copy this prompt into a terminal-capable agent after the [v0.6.0 public preview](https://github.com/litaojin/bloodforge/releases/tag/v0.6.0) is published. The target is Ubuntu 24.04 on Linux x86-64 and ARM64: two archives, each containing one standalone executable, with a shared `SHA256SUMS`. There are no Windows or macOS builds. No GitHub sign-in is needed to download the preview once published.

```text
Set up BloodForge from https://github.com/litaojin/bloodforge and load its product skill at skills/bloodforge/SKILL.md. Carry out the installation, not just a list of commands.

1. Detect my OS, Linux distribution and CPU architecture. Download the matching binary archive and shared SHA256SUMS from the official v0.6.0 release without signing in. If the release or a compatible build is unavailable, or a download fails, stop and report the blocker. Do not request credentials or silently substitute another version.
2. Verify the archive against the exact filename's entry in SHA256SUMS before extraction. It should contain only bloodforge. Install it in a user-owned location without sudo and without replacing an existing binary unless I approve. Use the released executable, not the source-tree launcher. Python, Blender, and the Blood compiler are not needed for native commands; only MP4 needs FFmpeg with libx264 on PATH.
3. Read the product skill from the repository revision that contains this README; older binary tags might not contain it. Register and load it using your agent's supported skill mechanism and active profile. If persistent skills are unavailable, read and apply it in this session and tell me it was not installed persistently.
4. Run the installed binary with `stage inspect` on the repository's `core/tests/fixtures/color.blend` and check that it returns scene JSON. Report the installed release tag, binary path, skill status, and actual test result. Then use the skill for my requested scene task, or show me one next command if I haven't supplied a scene.
```

## Features

- Build parametric meshes with `.bf` scripts and assemble scenes, lights, cameras, and motion tracks with `.bfs.json` projects.
- Open Blender 5.2 `.blend` files directly, including Zstandard-compressed files. Stage reads supported scene data in place, without a GLB conversion or a required look sidecar.
- Import and export GLB, with support for a defined subset of meshes, materials, cameras, lights, and transform animation.
- Render fast clay or color previews, or use optional Mitsuba path tracing with CPU OIDN denoising. The [Autumn walkthrough example](examples/autumn/README.md) demonstrates `layout`, `clay`, and `color` on the same camera path. Those three EGL modes are an example, not a general `--mode` CLI yet.

## Quick start from source

For source development, use the [Blood](https://github.com/anomalyco/blood) already on your `PATH`, plus Clang 16+, Make, and [`uv`](https://docs.astral.sh/uv/). The project does not pin a local Blood version or require upgrades before development. The source-tree Stage workflows below use Python 3.12; legacy `.blend` workflows use a separate Python 3.13 environment. FFmpeg is required for MP4 encoding only.

```sh
make
make stage-setup
mkdir -p out

sh bloodforge stage inspect examples/room/room.bfs.json
sh bloodforge stage snapshot examples/room/room.bfs.json --camera Wide -o out/room.png
sh bloodforge stage video examples/room/room.bfs.json --camera Follow -o out/room.mp4
```

## Render a `.blend` file directly

```sh
bloodforge stage inspect /path/to/scene.blend
bloodforge stage beauty /path/to/scene.blend --width 800 --spp 24 -o native.png
```

These commands use the installed binary (or `bin/bloodforge` after `make`) and the saved active camera and aspect ratio by default. CPU denoising and beauty video remain source-tree workflows; see the [Stage guide](stage/README.md).

## Compatibility and limits

- **Native `.blend` support is read-only.** Stage reads supported saved meshes, lights, perspective cameras, and basic materials. In static scenes, native clay/color video cuts on camera-bound timeline marker frames and supports direct whole-frame location and XYZ Euler keys with Constant, Linear, or Bézier interpolation. It does not evaluate general Blender animation, modifiers, constraints, or arbitrary shader graphs. Inspection reports unsupported features and approximations; renders are not guaranteed to match Cycles.
- Stage scene exchange uses the documented [GLB subset](stage/README.md#exchange-limits). Use `stage inspect` for `.blend` and GLB files, and `stage export` for GLB export. The top-level `build` command exports `.bf` geometry to OBJ, STL, or JSON.

The former `bpy` bridge and top-level `convert` command have been removed. Use `stage inspect` or `stage beauty` directly on a `.blend`; use `stage export` on a `.bfs.json` project to produce GLB. Writing `.blend` files is no longer offered.

## Documentation and development

- [Repository layout: what each file does](docs/repository-layout.md)
- [Native Blood migration and single-executable target](docs/native-migration.md)
- [Roadmap](PLAN.md)
- [Command-line manual](pages/cli.en.md)
- [BloodForge agent skill](skills/bloodforge/SKILL.md)
- [Stage user guide](stage/README.md) · [`.bf` geometry language](core/README.md)
- [Render mode design](stage/render-modes-design.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md)

Run `make test` for the geometry core and CLI, or `make native-setup native-test` for the standalone Stage suite. See the contribution guide for optional renderer checks.

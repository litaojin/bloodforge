# BloodForge

**English** · [简体中文](README.zh-CN.md)

BloodForge is a scriptable 3D scene-building and previsualization tool for video production. The geometry core is written in Blood. Stage can open supported Blender files, inspect scenes, and render stills and video **without installing Blender or `bpy`**.

## Features

- Build parametric meshes with `.bf` scripts and assemble scenes, lights, cameras, and motion tracks with `.bfs.json` projects.
- Open Blender 5.2 `.blend` files directly, including Zstandard-compressed files. Stage reads supported scene data in place, without a GLB conversion or a required look sidecar.
- Import and export GLB, with support for a defined subset of meshes, materials, cameras, lights, and transform animation.
- Render fast clay or color previews, or use optional Mitsuba path tracing with CPU OIDN denoising. The [Autumn walkthrough example](examples/autumn/README.md) demonstrates `layout`, `clay`, and `color` on the same camera path. Those three EGL modes are an example, not a general `--mode` CLI yet.

## Quick start

The tested setup is Linux x86-64. Use the [Blood](https://github.com/anomalyco/blood) already on your `PATH`, plus Clang 16+, Make, and [`uv`](https://docs.astral.sh/uv/). The project does not pin a local Blood version or require upgrades before development. Stage's standard environment uses Python 3.12; direct `.blend` input uses a separate Python 3.13 environment. FFmpeg is required for MP4 encoding only.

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
make native-setup
sh bloodforge stage inspect /path/to/scene.blend
sh bloodforge stage beauty /path/to/scene.blend --width 800 --spp 24 -o out/native.png
```

Stage uses the saved active camera and aspect ratio unless you override them. For optional CPU denoising, run `make denoise-setup` and add `--denoise` to `stage beauty` or `stage video --beauty`.

## Compatibility and limits

- **Native `.blend` support is read-only.** Stage reads supported saved meshes, lights, perspective cameras, and basic materials. It does not evaluate Blender modifiers, constraints, animation, or arbitrary shader graphs. Inspection reports unsupported features and approximations; renders are not guaranteed to match Cycles.
- Stage scene exchange uses the documented [GLB subset](stage/README.md#exchange-limits). Use `stage inspect` for `.blend` and GLB files, and `stage export` for GLB export. The top-level `build` command exports `.bf` geometry to OBJ, STL, or JSON.

The former `bpy` bridge and top-level `convert` command have been removed. Use `stage inspect` or `stage beauty` directly on a `.blend`; use `stage export` on a `.bfs.json` project to produce GLB. Writing `.blend` files is no longer offered.

## Documentation and development

- [Repository layout: what each file does](docs/repository-layout.md)
- [Native Blood migration and single-executable target](docs/native-migration.md)
- [Roadmap](PLAN.md)
- [Stage user guide](stage/README.md) · [`.bf` geometry language](core/README.md)
- [Render mode design](stage/render-modes-design.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md)

Run `make test` for the geometry core and CLI, or `make native-setup native-test` for the standalone Stage suite. See the contribution guide for optional renderer checks.

# BloodForge

**English** · [简体中文](README.zh-CN.md)

BloodForge is a scriptable 3D scene-building and previsualization tool for video production. The geometry core is written in Blood. Stage can open supported Blender files, inspect scenes, and render stills and video **without installing Blender or `bpy`**.

## Install with an agent

Copy this prompt into a terminal-capable agent to install the [v0.6.0 public preview](https://github.com/litaojin/bloodforge/releases/tag/v0.6.0). The target is Ubuntu 24.04 on Linux x86-64 and ARM64: two archives, each containing one standalone executable, with a shared `SHA256SUMS`. There are no Windows or macOS builds. No GitHub sign-in is needed to download the preview.

```text
Set up BloodForge from https://github.com/litaojin/bloodforge and load its product skill at skills/bloodforge/SKILL.md. Carry out the installation, not just a list of commands.

1. Detect my OS, Linux distribution and CPU architecture. Download the matching binary archive and shared SHA256SUMS from the official v0.6.0 release without signing in. If the release or a compatible build is unavailable, or a download fails, stop and report the blocker. Do not request credentials or silently substitute another version.
2. Verify the archive against the exact filename's entry in SHA256SUMS before extraction. It should contain only bloodforge. Install it in a user-owned location without sudo and without replacing an existing binary unless I approve. Use the released executable, not the source-tree launcher. Python, Blender, and the Blood compiler are not needed for native commands; only MP4 needs FFmpeg with libx264 on PATH.
3. Read the product skill from the repository revision that contains this README; older binary tags might not contain it. Register and load it using your agent's supported skill mechanism and active profile. If persistent skills are unavailable, read and apply it in this session and tell me it was not installed persistently.
4. Run the installed binary with `stage inspect` on the repository's `core/tests/fixtures/color.blend` and check that it returns scene JSON. Report the installed release tag, binary path, skill status, and actual test result. Then use the skill for my requested scene task, or show me one next command if I haven't supplied a scene.
```

## Features

- Build parametric meshes with `.bf` scripts and assemble scenes, lights, cameras, and motion tracks with `.bfs.json` projects.
- Source builds: Blender 4.5 `stage video` previews support saved camera cuts and lens keys, object transforms and visibility, and limited rigid bone parenting, relative mesh shape keys and POLY growth. Use `--lit-color --backend egl` for hardware or `--color` for CPU. Missing cameras are not invented. Review warnings for omitted text and base-mesh substitutions. This is not a Cycles or full dependency-graph evaluation.
- Inspect and render saved-camera base-mesh Clay, unlit Color, and path-traced Beauty stills directly from Blender 4.5 LTS and 5.2 `.blend` files, raw or Zstandard-compressed. Color and Beauty support simple packed sRGB PNG/JPEG base-color textures using the saved render UV map. Stage reads the scene in place, without GLB conversion or a look sidecar.
- Source build, Blender 5.3: raw/Zstandard inspection and CPU Clay/Color previews. Video samples saved camera cuts and mesh children of one ordinary EMPTY with location and optional quaternion keys (unit scale, no delta transforms, constraints, drivers or NLA). Mesh vertices remain static in local space. Two-segment Bevel and open uncapped round 3D POLY are supported within preview limits. Text is omitted with a diagnostic. For GPU video select `--lit-color --backend egl` instead of `--color`. This uploads local meshes once, updates model matrices and shadows as poses change, and uses a fixed preview light, not Cycles lighting. No arbitrary object animation. Set `BLOODFORGE_TEST_STRICT_EGL=1` alongside `BLENDER53` to test hardware playback. For longer trusted clips use `--extended-work`. Run the optional authoring test with `BLENDER53=/path/to/blender make test`.
- Source builds: Linux Blender 5.2 lit Color video can use one [saved Sun](docs/native-migration.md#blender-52-saved-sun--blender-52-保存的太阳光) for directional color, intensity and hard shadows. Without a visible Sun, the built-in preview light is unchanged. This is not Cycles or Eevee lighting.
- Export `.bfs.json` projects to GLB and inspect a defined GLB subset.
- Render clay previews from `.bfs.json` projects, clay or unlit color previews from supported `.blend` files, and path-traced Blender stills with the built-in CPU renderer. See the [Autumn example](examples/autumn/README.md) for direct `.blend` usage with a private scene.

## Quick start from source

To build from source, use the [Blood](https://github.com/anomalyco/blood) already on your `PATH`, Clang 16+, and Make. The project does not pin a local Blood version or require upgrades before development. Running the built CLI does not require Python; only MP4 needs FFmpeg with `libx264` on `PATH`.

```sh
make
mkdir -p out

bin/bloodforge examples/beacon.bf > out/beacon.json
bin/bloodforge stage inspect examples/room/room.bfs.json
bin/bloodforge stage snapshot examples/room/room.bfs.json --clay --camera Wide -o out/room.png
bin/bloodforge stage video examples/room/room.bfs.json --clay --camera Follow --end 0.5 -o out/room.mp4
```

In a source checkout, `sh bloodforge` forwards arguments to `bin/bloodforge` after `make`.

## Render a `.blend` file directly

```sh
bloodforge stage inspect /path/to/scene.blend
bloodforge stage beauty /path/to/scene.blend --width 800 --spp 24 -o native.png
```

Use the installed binary (or `bin/bloodforge` after `make`). Stills use the saved active camera and aspect ratio by default. See the [Stage guide](stage/README.md) for preview modes and supported inputs.

Source builds also export [aligned linear depth](stage/README.md#aligned-linear-depth-source-build), [camera-space normals](stage/README.md#aligned-camera-space-normals-source-build), and [object IDs](stage/README.md#aligned-object-ids-source-build) from supported `.blend` video timelines without FFmpeg. These passes [see through supported static, directly connected Glass BSDF faces](stage/README.md#data-pass-surface-policy) and otherwise retain the saved base geometry.

For supported Blender 5.2 `.blend` scenes with saved camera cuts or direct mesh location keys, source builds also offer [`stage finals`](stage/README.md#resumable-path-traced-finals-source-build): time first/middle/last frames, render linear EXRs, and resume without replacing verified frames.

## Compatibility and limits

- **Native `.blend` support is read-only.** Stage reads supported saved meshes, lights, perspective cameras, and basic materials. Stills support a [limited static mesh Bevel subset](stage/README.md#static-mesh-bevels). In static scenes, native clay/color video cuts on camera-bound timeline marker frames and supports direct whole-frame location and XYZ Euler keys with Constant, Linear, or Bézier interpolation. It does not evaluate general Blender animation, other modifiers, constraints, or arbitrary shader graphs. Inspection reports unsupported features and approximations; renders are not guaranteed to match Cycles.
- Stage inspects `.blend`, `.bfs.json`, and the documented [GLB subset](stage/README.md#exchange-limits). Only `.bfs.json` projects can be exported to GLB. GLB rendering and re-export are not supported.
- Run `bloodforge INPUT.bf` to write mesh JSON to stdout. There are no top-level `build`, `inspect`, or `convert` subcommands, and no OBJ, STL, or `.blend` output. Older or gzip-compressed Blender files, direct path-traced MP4, look sidecars, and denoising are unsupported.

## Documentation and development

- [Repository layout: what each file does](docs/repository-layout.md)
- [Native runtime scope and renderer limits](docs/native-migration.md)
- [Roadmap](PLAN.md)
- [Command-line manual](pages/cli.en.md)
- [BloodForge agent skill](skills/bloodforge/SKILL.md)
- [Stage user guide](stage/README.md) · [`.bf` geometry language](core/README.md)
- [Render mode design](stage/render-modes-design.md) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md)

Run `make test` for the native tests and standard-library Python CLI harness. No virtual environment or package installation is needed; see the [contribution guide](CONTRIBUTING.md) for test tools.

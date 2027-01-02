# BloodForge

**English** · [简体中文](README.zh-CN.md)

BloodForge is a scriptable 3D scene-building and previsualization tool for video production. The geometry core is written in Blood. Stage can open supported Blender files, inspect scenes, and render stills and video **without installing Blender or `bpy`**.

## Install with an agent

The [v0.10.0 release page](https://github.com/litaojin/bloodforge/releases/tag/v0.10.0) lists native CLI packages for **Linux x86_64, Linux ARM64, and macOS ARM64**. Use its platform table and installer, including the checksum file named for your archive. Each CLI package contains only `bloodforge`; FFmpeg is not bundled.

CPU finals need no GPU. For experimental **single-GPU project finals** only, verify `bloodforge-v0.10.0-linux-x86_64-cuda-sm89.tar.gz` separately against its exact `SHA256SUMS` entry. Install its sole file, `bloodforge-cuda-v1.so`, beside the real CLI without replacing an existing file. Requires NVIDIA SM 8.9, a compatible driver, NVML and the CUDA 13 shared runtime.

Copy this prompt into a terminal-capable agent, or follow the [CLI and Hermes setup guide](pages/cli.en.md#install-the-release). Once installed, try the [Night Shift single-shot retake](pages/night-shift-retake.md). For v0.11.0 or a matching source build, see [static GLB and Blender handoff](tools/README.md).

```text
Install BloodForge from https://github.com/litaojin/bloodforge/releases/tag/v0.10.0. Carry out the installation, not just a list of commands.
1. Detect my OS, OS version and CPU architecture. Use the official release page’s platform table to download the matching CLI archive and its checksum file anonymously. Report incompatible or unavailable downloads; do not request credentials or change versions.
2. Verify the archive against the exact filename's entry in the selected checksum file before extraction. It should contain only bloodforge. Install it in a user-owned location without sudo and without replacing an existing binary unless I approve. Use the released executable, not the source-tree launcher. Python, Blender, and the Blood compiler are not needed for native commands; only MP4 needs FFmpeg with libx264 on PATH. Linux lit Color also needs the selected EGL/OpenGL driver.
3. Read the product skill at https://raw.githubusercontent.com/litaojin/bloodforge/main/skills/bloodforge/SKILL.md and confirm it covers v0.10.0. Register and load it using your agent's supported skill mechanism and active profile. If persistent skills are unavailable, read and apply it in this session and tell me it was not installed persistently.
4. From outside the checkout, run the installed binary with `stage inspect` on https://raw.githubusercontent.com/litaojin/bloodforge/v0.10.0/core/tests/fixtures/color.blend after downloading it. Check `blender_version`, `scene`, and `objects` in the JSON. Report the release tag, binary path, skill status and actual result. Then use the skill for my requested scene task, or show one next command if I haven't supplied a scene.
```

## v0.10.0 features

- Share `.bf` geometry across projects and model rims and handles with [`torus` and `half_torus`](core/README.md#round-trim-source-build). Animate camera translation and aim with `SMOOTHSTEP` or `SPLINE`, and key light color and intensity.
- Bake two-bone motion with `stage ik` or lock a foot or prop with `stage attach`. Both print tracks; neither edits the project. Export `stage review` notes as JSON, SRT or ASS and check measured contact timing.
- Reuse unchanged frames with `--shot-cache` for untextured hardware EGL shot lists. Project EXR finals support sRGB base-color maps and animated point and directional lights.

- Build parametric meshes with `.bf` scripts and assemble scenes, lights, cameras, and motion tracks with `.bfs.json` projects.
- Blender 4.5 `stage video` previews support saved camera cuts and lens keys, object transforms and visibility, and limited rigid bone parenting, relative mesh shape keys and POLY growth. Use `--lit-color --backend egl` for hardware or `--color` for CPU. Missing cameras are not invented. Review warnings for omitted text and base-mesh substitutions. This is not a Cycles or full dependency-graph evaluation.
- Inspect and render saved-camera base-mesh Clay, unlit Color, and path-traced Beauty stills directly from Blender 4.5 LTS and 5.2 `.blend` files, raw or Zstandard-compressed. Color and Beauty support simple packed sRGB PNG/JPEG base-color textures using the saved render UV map. Stage reads the scene in place, without GLB conversion or a look sidecar.
- Blender 5.3: raw/Zstandard inspection and CPU Clay/Color previews. Video samples saved camera cuts and mesh children of one ordinary EMPTY with location and optional quaternion keys (unit scale, no delta transforms, constraints, drivers or NLA). Mesh vertices remain static in local space. Two-segment Bevel and open uncapped round 3D POLY are supported within preview limits. Text is omitted with a diagnostic. For Linux GPU video select `--lit-color --backend egl` instead of `--color`. This uploads local meshes once, updates model matrices and shadows as poses change, and uses a fixed preview light, not Cycles lighting. No arbitrary object animation. For longer trusted clips use `--extended-work`.
- Linux Blender 5.2 lit Color video can use one [saved Sun](docs/native-migration.md#blender-52-saved-sun--blender-52-保存的太阳光) for directional color, intensity and hard shadows. Without a visible Sun, the built-in preview light is unchanged. This is not Cycles or Eevee lighting.
- Blender 5.2 LTS supports bounded location keys on local, unparented meshes in CPU Clay/Color, Linux EGL lit Color, the three CPU data passes and resumable EXR finals, with saved camera cuts. See the [CLI manual](pages/cli.en.md) for mode limits.

- Export `.bfs.json` projects to GLB and inspect a defined GLB subset.
- Use [native shot lists](stage/README.md) with `stage video --shots`.
- [Night Shift](stage/README.md#night-shift): author a three-shot short and compare two independent retakes.
- Export [CPU depth, camera normals and object IDs](stage/README.md#project-numeric-passes-source-build) for the same shot list, without FFmpeg.
- [Path-trace the shot list](stage/README.md#project-finals-source-build) with `stage finals PROJECT.bfs.json --shots`. CPU by default, experimental optional CUDA on Linux SM 8.9. Resume linear EXRs without replacing verified frames. Opaque solids or sRGB base-color maps, default white ambient, optional animated point and directional lights with hard shadows.
- [Key motion to events](stage/README.md#event-keys-source-build) and inspect a project pose with `stage inspect PROJECT.bfs.json --frame 108`.
- Render clay previews from `.bfs.json` projects, clay or unlit color previews from supported `.blend` files, and path-traced Blender stills with the built-in CPU renderer.

## Quick start from source

To build from source, use the [Blood](https://github.com/anomalyco/blood) already on your `PATH`, Clang 16+, and Make. The project does not pin a local Blood version or require upgrades before development. Running the built CLI does not require Python; only MP4 needs FFmpeg with `libx264` on `PATH`.

The optional Linux source build, `make vulkan`, embeds experimental [Vulkan previews](docs/vulkan-clay.md) and [resumable project finals](docs/vulkan-finals.md) in one `bloodforge` executable. Finals accept 1–64 selected shot-list frames within documented scene and work limits. No BloodForge sidecar is needed; explicit Vulkan rendering still needs the system loader and driver. CPU remains the default. Verification is limited to Mesa llvmpipe; physical GPUs and release packages have not been qualified.

```sh
make
mkdir -p out

bin/bloodforge examples/beacon.bf > out/beacon.json
bin/bloodforge stage inspect examples/room/room.bfs.json
bin/bloodforge stage snapshot examples/room/room.bfs.json --clay --camera Wide -o out/room.png
bin/bloodforge stage video examples/room/room.bfs.json --clay --camera Follow --end 0.5 -o out/room.mp4
```

In a source checkout, `sh bloodforge` forwards arguments to `bin/bloodforge` after `make`.

In current source builds, `bin/bloodforge capabilities` reports which render routes are ready in this environment. Use [`--json`](pages/cli.en.md#environment-capabilities-source-builds) for automation; neither form needs a scene or changes backend selection.

## Render a `.blend` file directly

```sh
bloodforge stage inspect /path/to/scene.blend
bloodforge stage beauty /path/to/scene.blend --width 800 --spp 24 -o native.png
```

Use the installed binary (or `bin/bloodforge` after `make`). Stills use the saved active camera and aspect ratio by default. See the [Stage guide](stage/README.md) for preview modes and supported inputs.

In v0.10.0, `stage preflight` checks scene admission for a selected `.blend` preview mode without rendering, opening a graphics device, or starting the encoder. `stage video` also exports [aligned linear depth](stage/README.md#aligned-linear-depth-source-build), [camera-space normals](stage/README.md#aligned-camera-space-normals-source-build), and [object IDs](stage/README.md#aligned-object-ids-source-build) from supported `.blend` video timelines without FFmpeg. These passes [see through supported static, directly connected Glass BSDF faces](stage/README.md#data-pass-surface-policy) and otherwise retain the saved base geometry.

For supported Blender 5.2 `.blend` scenes with saved camera cuts or direct mesh location keys, v0.10.0 also offers [`stage finals`](stage/README.md#resumable-path-traced-finals-source-build): time first/middle/last frames, render linear EXRs, and resume without replacing verified frames.

v0.10.0 also supports aligned CPU data passes and `stage finals` for eligible Blender 4.5 scenes with a saved camera timeline and local, unparented base meshes. Direct location keys and constant boolean render visibility keys are supported within the documented limits.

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

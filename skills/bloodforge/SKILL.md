---
name: bloodforge
description: Use BloodForge to inspect and render Blender scenes.
---

# BloodForge

Use this skill when a user wants to inspect a supported Blender scene, render a still, or make a clay or color camera preview without starting Blender.

## Install and verify

1. Check the target OS, Linux distribution and architecture before downloading from the official [v0.6.0 public preview](https://github.com/litaojin/bloodforge/releases/tag/v0.6.0). The target is Ubuntu 24.04 on Linux x86-64 (`x86_64`) and ARM64 (`aarch64`). Do not assume macOS, Windows, or older Linux compatibility. Download without GitHub sign-in. If there is no compatible asset or a download fails, report the blocker without requesting credentials or substituting another version.
2. Download the matching archive and the shared `SHA256SUMS` from that release. Verify the manifest entry for the exact archive filename before extraction. Confirm the archive contains only `bloodforge`. Install without sudo in a user-owned directory such as `~/.local/bin`, or invoke the binary by its absolute path. Do not silently overwrite an existing binary. The native routes below do not require Python, Blender, or the Blood compiler.
3. Run `bloodforge stage inspect INPUT.blend` against a supported disposable scene and check that it returns JSON with the Blender version and scene inventory. With a checkout of this repository, `core/tests/fixtures/color.blend` is a small smoke-test input. Do not use a user's production source as a writable scratch file.

## Choose the native command

Use the installed executable, or `bin/bloodforge` after `make` if the user requested a source build. The checkout launcher `sh bloodforge` only forwards to that binary. Replace `Scene.blend` and output names with actual, quoted paths. Create the output directory first and choose new output names; preserve the input.

```sh
bloodforge stage inspect 'Scene.blend'
bloodforge stage snapshot 'Scene.blend' --clay --width 640 -o 'clay.png'
bloodforge stage snapshot 'Scene.blend' --color --width 640 -o 'color.png'
bloodforge stage beauty 'Scene.blend' --width 640 --spp 24 -o 'beauty.png'
bloodforge stage video 'Animated.blend' --color --width 640 -o 'preview.mp4'
```

- **Inspect** first when the active camera, supported objects, or saved frame is unclear. Read `.blend` directly; do not add a GLB conversion or `look.json` as a prerequisite.
- **Clay** is for camera framing and geometry. **Color** is an unlit base-color preview, not a Blender shader evaluation. **Beauty** is the native CPU still renderer; report its approximations instead of promising Cycles parity.
- For `.bf` scripts use `bloodforge INPUT.bf` for mesh JSON on stdout. Only `.bfs.json` projects export to GLB; GLB is otherwise inspection-only. Do not offer OBJ/STL, older Blender formats, `--look`, or `--denoise` as alternate workflows.
- **Video** also accepts `--clay`. It needs FFmpeg with the `libx264` encoder on `PATH`. Use an otherwise static scene with local, unparented, unconstrained perspective cameras. Omit `--camera` for `.blend` video. Camera-bound timeline markers cut on the marker frame; the earliest eligible marker also sets the opening shot, and the saved active camera is used if switching is disabled or no marker is eligible. Cameras may be fixed or use direct whole-frame location and XYZ Euler keys with Constant, Linear, or Bézier interpolation (saved handles). Object animation, fractional keys, drivers, NLA, animated optics, and direct path-traced MP4 are unsupported. Checkout fixtures `core/tests/fixtures/camera-cuts-three-shot.blend` and `core/tests/fixtures/camera-bezier-shot.blend` exercise cuts and Bézier motion. Do not silently replace an unsupported request with a still or a different renderer.
- **Finals** is a [source-build command](../../stage/README.md#resumable-path-traced-finals-source-build), not in v0.6.0. Probe the exact intended trim and quality with `stage finals FILE.blend --probe` before rendering to a new directory. After an interruption, use the same binary, input bytes, trim, and quality with `--resume -o DIRECTORY`; do not overwrite an invalid frame or remove the lock while a writer is active. Verify ordered float EXRs and encode any review MP4 separately.
- Check the command's exit status and the requested output before reporting success. For images or video, verify the output is decodable; for video also verify the frame count and rate when a probe is available. Report output paths and any material, geometry, or camera limitations the command actually reported.

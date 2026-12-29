---
name: bloodforge
description: Use BloodForge to inspect and render Blender scenes.
---

# BloodForge

Use this skill when a user wants to inspect a supported Blender scene, render a still, or make a clay or color camera preview without starting Blender.

## Install and verify

1. Check the target OS and architecture before downloading. Use the official [BloodForge Releases](https://github.com/litaojin/bloodforge/releases). The `v0.5.0` preview provides Linux x86-64 (`x86_64`) and ARM64 (`aarch64`) archives, verified on Ubuntu 24.04.4. Choose the exact matching archive; do not assume macOS, Windows, or older Linux compatibility. If the private release cannot be accessed with authorized GitHub credentials, report the blocker.
2. Download the corresponding checksum and verify the archive before extraction. `v0.5.0` x86-64 uses `SHA256SUMS`; ARM64 uses `bloodforge-v0.5.0-linux-arm64.tar.gz.sha256`. Confirm the archive contains only `bloodforge`. Install without sudo in a user-owned directory such as `~/.local/bin`, or invoke the binary by its absolute path. Do not silently overwrite an existing binary. The native routes below do not require Python, Blender, or the Blood compiler.
3. Run `bloodforge stage inspect INPUT.blend` against a supported disposable scene and check that it returns JSON with the Blender version and scene inventory. With a checkout of this repository, `core/tests/fixtures/color.blend` is a small smoke-test input. Do not use a user's production source as a writable scratch file.

## Choose the native command

Use the installed executable, not the repository's `sh bloodforge` launcher. Replace `Scene.blend` and output names with actual, quoted paths. Create the output directory first and choose new output names; preserve the input.

```sh
bloodforge stage inspect 'Scene.blend'
bloodforge stage snapshot 'Scene.blend' --clay --width 640 -o 'clay.png'
bloodforge stage snapshot 'Scene.blend' --color --width 640 -o 'color.png'
bloodforge stage beauty 'Scene.blend' --width 640 --spp 24 -o 'beauty.png'
bloodforge stage video 'Animated.blend' --color --width 640 -o 'preview.mp4'
```

- **Inspect** first when the active camera, supported objects, or saved frame is unclear. Read `.blend` directly; do not add a GLB conversion or `look.json` as a prerequisite.
- **Clay** is for camera framing and geometry. **Color** is an unlit base-color preview, not a Blender shader evaluation. **Beauty** is the native CPU still renderer; report its approximations instead of promising Cycles parity.
- **Video** also accepts `--clay`. It needs FFmpeg with the `libx264` encoder on `PATH`. In v0.5.0 use a static scene with a supported single unparented perspective camera and direct whole-frame Constant/Linear location or XYZ Euler keys. Camera cuts, Bézier curves, drivers, and NLA are not supported. The checkout fixture `core/tests/fixtures/camera-video-direct.blend` exercises this route. Do not silently replace an unsupported animated scene with a still or a different renderer.
- Check the command's exit status and the requested output before reporting success. For images or video, verify the output is decodable; for video also verify the frame count and rate when a probe is available. Report output paths and any material, geometry, or camera limitations the command actually reported.

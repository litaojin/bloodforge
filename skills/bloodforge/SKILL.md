---
name: bloodforge
description: Inspect, preflight, and render Blender scenes with BloodForge.
---

# BloodForge

Use this skill to inspect scenes and render previews, data passes or finals without starting Blender. It covers the released **v0.8.0 prerelease**, not whatever happens to be in the source checkout. See the [English CLI manual](../../pages/cli.en.md) or [简体中文手册](../../pages/index.md) in the repository revision that contains this skill.

## Install and verify

1. Detect the OS, version and CPU architecture. From the public [v0.8.0 prerelease](https://github.com/litaojin/bloodforge/releases/tag/v0.8.0), download `SHA256SUMS` and exactly one `bloodforge-v0.8.0-<target>.tar.gz`, where `<target>` is `linux-x86_64`, `linux-arm64` or `macos-arm64` (Apple Silicon). No account is needed. There is no Intel Mac or Windows build. The native CPU validation used Ubuntu Base 24.04.4 and macOS 26.7.1, not a minimum-OS or Gatekeeper test. The Mac build is ad hoc signed, not notarized; never disable system protections. On failure or no compatible package, report the blocker instead of soliciting credentials or silently substituting another build.
2. Before extracting, verify exactly the matching archive filename's entry in `SHA256SUMS`. The archive contains only the executable `bloodforge`. Install in a user-owned location without `sudo` or silently overwriting an installation. Use its absolute path or ensure `PATH` selects that executable, not the source launcher. The release tag plus the verified checksum identifies the version; do not use `--version` with v0.8.0.
3. From an unrelated working directory use the installed executable for `bloodforge stage inspect INPUT.blend` and validate the scene JSON (`blender_version`, `scene`, and `objects`). If no input is supplied, use the public `core/tests/fixtures/color.blend` from the v0.8.0 tag. Report the tag, installed path, skill status and actual smoke result. Do not copy over or modify a user's original scene.

## Choose the native command

Native CPU commands need no Python, Blender, or Blood compiler. MP4 requires FFmpeg with `libx264` on `PATH`. Linux lit Color needs the selected EGL/OpenGL driver; strict `egl` never silently falls back to software. Use the installed executable below. `bin/bloodforge` after `make` is an alternative only when the user requested building from source. Quote paths and create the output parent directory first; use unused destinations for new outputs.

```sh
bloodforge stage inspect 'Scene.blend'
bloodforge stage snapshot 'Scene.blend' --clay --width 640 -o 'clay.png'
bloodforge stage snapshot 'Scene.blend' --color --width 640 -o 'color.png'
bloodforge stage beauty 'Scene.blend' --width 640 --spp 24 --depth 4 -o 'beauty.png'
bloodforge stage preflight 'Animated.blend' --color --width 640
bloodforge stage video 'Animated.blend' --color --width 640 -o 'preview.mp4'
```

- Only with a source build supporting shot lists, use `stage video PROJECT.bfs.json --shots --clay -o edit.mp4` instead of `--camera NAME` for authored cuts. Keep trims on integer frames. Not in v0.8.0.
- Source only: use `stage inspect PROJECT.bfs.json --frame N` on both sides of cuts and event keys. Compare `active_shot`, `active_camera`, `events`, `positions` and `world_transforms`; check the dependent pose, not just the marker. Frame tracks cannot be exported to GLB.
- Source only: keep the clean full edit. Run `stage review PROJECT.bfs.json --notes NOTES.json --format json|srt|ass [--debug]` to stdout. Use version 1 framing per shot, contiguous action/check cues and one event/object/surface. Compare `passed`, `actual_frame`, `delta_frames` and `gap_m` for an upright box/cylinder landing on a level axis-aligned box. A miss is null, not a CLI error. Reload ASS over the unchanged footage; verify Chinese glyphs and cut timing.
- Inspect first when the camera or saved frame is unclear. `.blend` inspection is an inventory, not evaluated animation. Do not add a GLB conversion or `look.json` as a prerequisite. For `.bf` scripts use `bloodforge INPUT.bf` for mesh JSON on stdout. Only `.bfs.json` projects export to GLB; GLB is otherwise inspection-only. Do not offer OBJ/STL, `--look`, or `--denoise` as alternate workflows.
- Clay is for camera framing and geometry; Color is an unlit base-color preview; Beauty is the CPU still path tracer, not Cycles. For a camera-less supported static mesh use explicit `--fixed-camera` with `stage snapshot --clay` only when requested. It does not choose framing automatically.
- Use `stage preflight` for `.blend` Clay, Color, or Linux lit Color, with the same mode, backend, trim and dimensions as video but no `-o`. Admission JSON exits 0; a scene refusal exits 1 with JSON; usage errors exit 2 without JSON. Admission is not a render, device, budget, encoder, or fidelity guarantee. MP4 widths/heights must be even. Omit `--camera` for `.blend` video; camera-bound markers select saved cuts. The start must align to a frame, and the end is exclusive relative to the saved timeline start. Supported Blender 5.2 LTS local, unparented mesh `location` keys can drive CPU Clay/Color and Linux EGL lit Color; this does not add arbitrary Blender animation or transform keys. See the release manual for per-version limits.
- For CPU `.blend` numeric passes, use separate `stage video` invocations with `--linear-depth`, `--camera-normals`, or `--object-ids`. Match preview trim and dimensions. They need no FFmpeg and have a distinct first-opaque-surface policy. No data-pass EGL route.
- Source builds only: on a native project use `stage video PROJECT.bfs.json --shots --linear-depth -o edit.bdepth`, `--camera-normals` → `.bnormals`, or `--object-ids` → `.bids`. Use one mode per call with matching dimensions and frame-aligned `--time`/`--end` seconds. No camera override, scaled camera, preview flags, EGL or FFmpeg. Check `index`, `source_frame`, `shot`, `camera` and exact zero masks. Depth is axial metres, normals use triangle winding (right/up/backward), IDs follow `.bf` mesh order starting at 1. Reverse PFM rows before comparing to top-first IDs. Limit each file to 512 MiB.
- For finals, run `stage finals FILE.blend --probe` with the intended trim and quality, then replace `--probe` by `-o DIRECTORY` for a new job. After an interruption use the same binary, input bytes, trim, quality and directory with `--resume -o DIRECTORY`. Never overwrite invalid frames or remove a lock while a writer is active. Check ordered linear float EXRs; encode any review MP4 separately.
- Source builds only: `stage finals PROJECT.bfs.json --shots --width 320 --height 180 --spp 4 --depth 2 --threads 4 --probe` checks every selected frame and times up to three. Use the same output/resume procedure as above. Preserve both JSON and `.bf` bytes. Check `bfSavedFrame` against the absolute project clock and `bfClipIndex` against the trim. [CPU path tracing](../../stage/README.md#project-finals-source-build) requires rigid active cameras, opaque solid colors and fixed studio lighting. Reject textures or authored lights; do not substitute EGL or freeze motion.
- Verify the actual exit status and output before reporting success. Decode images and videos independently if tools are available; check MP4 frame count and rate. Report output paths and observed limitations, not assumed Cycles parity or support from an unrelated build.

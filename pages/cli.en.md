# BloodForge command-line manual

**English** · [简体中文](index.md) · [Project home](../README.md) · [v0.10.0 release page](https://github.com/litaojin/bloodforge/releases/tag/v0.10.0)

This manual covers the **v0.10.0 prerelease** executable. Here `bloodforge` means the unpacked executable, not the identically named checkout script. Native commands need no Python, Blender, or Blood compiler. Only MP4 encoding needs FFmpeg with `libx264` on `PATH`; Linux lit Color also needs the selected EGL/OpenGL driver.

## Install the release

The [v0.10.0](https://github.com/litaojin/bloodforge/releases/tag/v0.10.0) prerelease targets **Linux x86_64**. `bloodforge-v0.10.0-linux-x86_64.tar.gz` contains only `bloodforge`. No ARM build is promised; for older packages see [v0.9.0](https://github.com/litaojin/bloodforge/releases/tag/v0.9.0). FFmpeg is not bundled.

CPU finals need no GPU. For experimental **single-GPU project finals** only, verify `bloodforge-v0.10.0-linux-x86_64-cuda-sm89.tar.gz` separately against its exact `SHA256SUMS` entry. Install its sole file, `bloodforge-cuda-v1.so`, beside the real CLI without replacing an existing file. Requires NVIDIA SM 8.9, a compatible driver, NVML and the CUDA 13 shared runtime. For `stage finals PROJECT.bfs.json --shots`, set `CUDA_VISIBLE_DEVICES` to the full UUID of one authorized idle GPU and pass that same UUID with `--backend cuda --device "$CUDA_VISIBLE_DEVICES"` after exporting it. Omit `--threads`. Even `--probe` uses the device. No automatic fallback, `.blend` CUDA rendering or cross-backend resume.

Once the assets are available, download the CLI archive and `SHA256SUMS` from the release page to a fresh directory. Run this in `sh` there. No login or `sudo` is needed; an existing install directory stops the install.

```sh
(
  set -eu
  platform=$(uname -sm)
  case "$platform" in
    'Linux x86_64') target=linux-x86_64 ;;
    *) printf 'No v0.10.0 archive for %s\n' "$platform" >&2; exit 1 ;;
  esac
  archive="bloodforge-v0.10.0-$target.tar.gz"
  dest="$HOME/.local/opt/bloodforge/v0.10.0"
  tmp=$(mktemp -d "${TMPDIR:-/tmp}/bloodforge.XXXXXXXX")
  trap 'rm -rf "$tmp"' EXIT
  cp "$archive" SHA256SUMS "$tmp/"
  cd "$tmp"
  awk -v file="$archive" '$2 == file { print; n++ } END { if (n != 1) exit 1 }' \
    SHA256SUMS > selected.sha256
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum -c selected.sha256
  else
    shasum -a 256 -c selected.sha256
  fi
  test "$(tar -tzf "$archive")" = bloodforge
  tar -xzf "$archive"
  test -f bloodforge && test ! -L bloodforge && test -x bloodforge || exit 1
  mkdir -p "$(dirname "$dest")"
  mkdir "$dest"
  install -m 0755 bloodforge "$dest/bloodforge"
)
```

After a successful install, run `export PATH="$HOME/.local/opt/bloodforge/v0.10.0:$PATH"` in the current shell or call `bloodforge` by its absolute path in that directory. This release has no standalone `--version` command: identify the version by the verified archive's release tag, then check execution with the inspection below.

## Blender inspection and stills

Create and enter a new output directory outside the checkout. Set `fixtures` to the absolute path to the v0.10.0 [public fixtures](https://github.com/litaojin/bloodforge/tree/v0.10.0/core/tests/fixtures), available in the release source archive without building it. Use unused output paths. The first command should write scene JSON.

```sh
bloodforge stage inspect "$fixtures/color.blend" > scene.json
bloodforge stage snapshot "$fixtures/color.blend" --clay --width 160 -o clay.png
bloodforge stage snapshot "$fixtures/color.blend" --color --width 160 -o color.png
bloodforge stage beauty "$fixtures/beauty-point.blend" --width 160 --spp 4 --depth 2 -o beauty.png
```

- `stage inspect` reads `.blend`, `.bfs.json` and `.glb`. Blender inspection reports saved inventory; `--time` samples supported projects and GLB timelines, not Blender animation.
- Stills default to the saved current frame and active perspective camera. Use `--camera NAME` for another saved camera. If only one dimension is given, the other follows the saved aspect. Clay shows framing and geometry; Color supports a limited packed PNG/JPEG base-color texture subset. CPU Beauty supports samples, path depth, threads and exposure; it is not Cycles.
- Native input is read-only. Blender 4.5 LTS, 5.2 and 5.3 support differs by mode; see the [Stage guide](../stage/README.md#direct-blender-file-input) for bounded 4.5 and 5.3 animation. Stills support a [static mesh Bevel subset](../stage/README.md#static-mesh-bevels) with 2, 3 or 5 segments, not arbitrary modifiers, constraints or shader graphs.

### Fixed framing for camera-less meshes

```sh
bloodforge stage snapshot "$fixtures/fixed-clay.blend" --clay \
  --fixed-camera 2,-8,3,0,0,1.5,43 --width 144 --height 96 -o fixed-clay.png
```

Pass one comma-separated argument to `--fixed-camera`: `EYE_X,EYE_Y,EYE_Z,TARGET_X,TARGET_Y,TARGET_Z,VFOV_DEGREES`. Eye and target are finite coordinates in Blender world units. The camera looks from eye to target with world +Z as up; coincident points and directions parallel to Z are rejected. The lens is a centered perspective with a **vertical** field of view strictly between 0 and 180 degrees (subject to numeric limits). Horizontal framing uses the output dimensions and saved pixel aspect. The near and far planes are at view depths 0.01 and 10000 Blender units.

This option only works on native `.blend` `stage snapshot --clay` for static meshes, using the existing saved scene and authored geometry. It does not evaluate animation or automatically fit the model. The source file is never changed. Do not combine it with `--camera NAME`; a saved active camera, camera-bound marker, or local camera object in the scene makes the command refuse fixed framing. It also refuses scenes with linked object or collection members whose contents cannot be verified without opening external libraries. Fixed framing can tessellate mesh faces with up to 1024 corners within a snapshot-wide work limit. Omitting the option preserves the normal saved-camera path and the missing-camera error. Color, Beauty, video, and finals do not accept it.

## Video preflight and MP4

Use the same mode, trim and dimensions for preflight and video. This fixture yields seven H.264 frames at 160×96 and 4 fps. Substitute `--clay` for `--color` in both commands to test clay. On Linux, lit Color uses `--lit-color --backend egl` (strict hardware, no fallback) or `--lit-color --backend egl-software` (explicit software). macOS has no EGL render path.

```sh
shot="$fixtures/camera-cuts-three-shot.blend"
bloodforge stage preflight "$shot" --color --time .5 --end 2.25 --width 160 --height 96
bloodforge stage video "$shot" --color --time .5 --end 2.25 --width 160 --height 96 -o preview.mp4
```

- [Preflight](../stage/README.md#blender-video-preflight-source-builds) checks scene admission for the requested mode. It returns JSON on admission (exit 0) or refusal (exit 1); usage errors exit 2 with no JSON. It does not write output, render, access graphics devices or start FFmpeg. Admission does not guarantee draw budgets, device support, encoding or fidelity.
- Omit `--camera` for `.blend` video. It follows saved cameras and camera-bound marker cuts. `--time` and `--end` are relative to the saved range start; the start must align to a frame, the end is exclusive, and dimensions must be even. MP4 is silent.
- For raw or Zstandard Blender 5.2 LTS saves, CPU Clay/Color and Linux EGL lit Color accept bounded direct whole-frame `location` keys (Constant, Linear or Bézier) on local, unparented base meshes. Static rotation and scale are retained; this slice does not add rotation or scale animation, armatures, general parenting, constraints, drivers or NLA. Linux EGL can use one eligible saved Sun; without a visible Sun it retains the built-in preview light. This is not Blender lighting parity.

## Aligned data passes

Run each CPU `.blend` export separately. It shares saved frames, camera and cuts with a matching preview, but writes one data file and needs no FFmpeg. Linear depth is camera-forward distance along −Z in metres; normals are camera-space geometric normals; IDs are saved-object integers. The 5.2 mesh location-key subset is supported within the [first-opaque-surface policy and format limits](../stage/README.md#data-pass-surface-policy); the passes do not evaluate glass refraction.

For Blender 4.5, data passes and CPU finals accept a narrower subset than preview: saved camera timelines and local unparented base meshes, including bounded direct location and constant boolean render visibility keys.

```sh
bloodforge stage video "$shot" --linear-depth --time .5 --end 2.25 --width 160 --height 96 -o shot.bdepth
bloodforge stage video "$shot" --camera-normals --time .5 --end 2.25 --width 160 --height 96 -o shot.bnormals
bloodforge stage video "$shot" --object-ids --time .5 --end 2.25 --width 160 --height 96 -o shot.bids
```

## Resumable linear EXR finals

`--probe` traces first, middle and last sample frames at the requested settings and prints estimated timing JSON without publishing files. It is not video preflight. The render writes an ordered linear float EXR sequence to a new directory. The 5.2 mesh location-key subset must meet the [separate finals scene and work limits](../stage/README.md#resumable-path-traced-finals-source-build); preview admission is not enough.

```sh
bloodforge stage finals "$shot" --time .5 --end 2.25 --width 160 --height 96 --spp 4 --depth 2 --probe
bloodforge stage finals "$shot" --time .5 --end 2.25 --width 160 --height 96 --spp 4 --depth 2 -o finals
```

If interrupted, wait for the writer to stop and resume with the same executable, input bytes, settings and directory. Verified frames are not rewritten; invalid or mismatched frames are not overwritten. Do not remove an active job's lock. Encode any review MP4 separately.

```sh
bloodforge stage finals "$shot" --time .5 --end 2.25 --width 160 --height 96 --spp 4 --depth 2 --resume -o finals
```

From the v0.10.0 source root, use the installed executable. [Project finals](../stage/README.md#project-finals-source-build) follow the native shot list, event keys and parent animation on CPU. Use rigid cameras, opaque materials and optionally one unbounded point and one directional light. PNG/JPEG base-color maps require `uv_axes`; preserve texture bytes for resume. Both trims are frame-aligned seconds, end exclusive. Replace `--probe` with `-o night-job` to render, or `--resume -o night-job` after interruption. Keep both the project and `.bf` bytes unchanged.

```sh
bloodforge stage inspect examples/night-shift/night.bfs.json --frame 108
bloodforge stage finals examples/night-shift/night.bfs.json --shots --width 320 --height 180 --spp 4 --depth 2 --threads 4 --probe
```

## Command reference

| Task | Command | Result |
|---|---|---|
| Inspect a scene | `bloodforge stage inspect INPUT [--time SECONDS]` | JSON on stdout |
| Render a clay or color preview | `bloodforge stage snapshot SCENE.blend --clay -o OUT.png` | PNG; use `--color` for unlit color |
| Path-trace a still | `bloodforge stage beauty SCENE.blend -o OUT.png` | PNG |
| Preview camera motion | `bloodforge stage video ANIMATED.blend --color -o OUT.mp4` | H.264 MP4; `--clay` is also available |
| Export GLB | `bloodforge stage export PROJECT.bfs.json -o OUT.glb` | GLB |
| Run a parametric mesh script | `bloodforge INPUT.bf` | Mesh JSON on stdout |
| Check video admission | `bloodforge stage preflight SCENE.blend --color` | JSON; no render |
| Export aligned data | `bloodforge stage video SCENE.blend --linear-depth -o OUT.bdepth` | Also `--camera-normals` and `--object-ids` |
| Path-trace finals | `bloodforge stage finals SCENE.blend -o OUT_DIR` | Linear EXR sequence with checkpoint |

## BloodForge projects and GLB

Run these examples from the repository root with unused paths under `out/`. Keep the `.bfs.json` project and its referenced assets together.

```sh
mkdir -p out
bloodforge examples/beacon.bf > out/beacon.json
bloodforge stage inspect examples/room/room.bfs.json --time 1.5
bloodforge stage snapshot examples/room/room.bfs.json --clay --camera Wide -o out/room.png
bloodforge stage video examples/room/room.bfs.json --clay --camera Follow --end 0.5 -o out/follow.mp4
bloodforge stage export examples/room/room.bfs.json -o out/room.glb
bloodforge stage inspect out/room.glb --time 1.5
```

These project clay examples select `--clay` and `--camera`. Stage supports GLB inspection and `.bfs.json` → GLB export, not GLB rendering or re-export. Run `.bf` scripts directly for mesh JSON; there are no top-level `build` or `inspect` subcommands or OBJ/STL output. See the [Stage guide](../stage/README.md) for format limits.

For project video use `--shots` instead of `--camera NAME` to follow the [shot list](../stage/README.md). Use frame-aligned seconds for `--time` and exclusive `--end`; trims preserve scene motion.

`bloodforge stage video PROJECT.bfs.json --shots --linear-depth --width 320 --height 180 -o edit.bdepth` exports axial metres. Run again with `--camera-normals` and `.bnormals` for signed winding normals, or `--object-ids` and `.bids` for mesh IDs stable across cuts and trims. Use the same frame-aligned seconds and dimensions for each. `frames` gives clip `index`, scene `source_frame`, `shot` and `camera`. [CPU only, rigid cameras, 512 MiB per file](../stage/README.md#project-numeric-passes-source-build); no preview flags or encoder.

Run `bloodforge stage inspect PROJECT.bfs.json --frame 108` instead of `--time` to see the shot ID, camera name (both null without cuts), event frames and 3×4 world matrices alongside positions. [Event keys](../stage/README.md#event-keys-source-build) use `frames` instead of `times` on a track. Each key is an integer or a single reference such as `{"event":"cup_lands","offset":-1}`. Use unique event IDs and strictly increasing resolved keys in `[0, duration × fps)`; duration must span whole frames. Cuts still use literal integers. GLB export refuses frame tracks.

### Motion, lighting and preview reuse

[Shared geometry](../stage/README.md#shared-geometry-source-build) accepts a list of project-relative `.bf` files with unique object names. Preserve all of them for resume. On camera `translation` and `look_at`, `SMOOTHSTEP` stops at each key; `SPLINE` carries velocity through interior keys and may overshoot. `light.color` uses linear RGB, `light.intensity` a nonnegative scalar. Inspect `light_radiance` at keyed frames.

See the [Stage guide](../stage/README.md) for argument order. In a **copy**, append the four tracks from `stage ik` for two untracked root segments. For `stage attach`, replace the target’s translation and rotation tracks with the two printed tracks. Both sample absolute integer frames `[start,end)`; rebake after changing controls. Neither is a live constraint or a collision test.

For untextured project `stage video --shots --lit-color --backend egl`, add `--shot-cache DIR` with a dedicated, trusted directory and a fresh MP4 path each time. Check `bloodforge shot:` diagnostics after success. Cache hits still require hardware setup and FFmpeg encoding. Budget disk space for RGB frames; there is no eviction.

For a finals-only copy, `finals_look` controls indirect environment color and strength, exposure in stops before EXR output and an optional disk emitter in place of the point. Other project commands reject this field. Start a new job after changing it.

### Director review

For a full shot-list project, use these [example files and limits](../stage/README.md#director-review-source-build). Keep clean footage unchanged; regenerate sidecars without rendering. `notes.json` v1 maps every shot ID to a `framing` label, covers the edit with contiguous `[start,end)` action/check cues (integer or event plus offset), and names a single contact event, object and surface.

```sh
bloodforge stage review examples/night-shift/night.bfs.json --notes examples/night-shift/notes.json --format json > review.json
bloodforge stage review examples/night-shift/night.bfs.json --notes examples/night-shift/notes.json --format srt > review.srt
bloodforge stage review examples/night-shift/night.bfs.json --notes examples/night-shift/notes.json --format ass --debug > debug.ass
```

Choose `json`, editable `srt` or styled `ass`; append `--debug` for world coordinates, displacement and signed gap. A level, axis-aligned box must support the whole upright box/cylinder. Compare measured `actual_frame` with `expected_frame`; `delta_frames` is positive for late contact, null for a miss. Check `passed`, not exit status. Play ASS over the same untrimmed video with a CJK font. White shows intent, green a verified landing, red a mismatch.

## Troubleshooting

- **Command not found:** check the architecture and install path, or run the unpacked binary by absolute path. Do not substitute the source-tree launcher.
- **Unsupported option:** use split values such as `--width 640` for native renders, not `--width=640`. Select `--clay` or `--color` explicitly for previews.
- **MP4 failure:** check for FFmpeg with `libx264`, even dimensions, and a supported camera and time span. If the clip exceeds the work limit, shorten it or reduce its resolution.
- **Diagnosing errors:** check the exit status and stderr. Do not mistake an existing output file for a new result.

[BloodForge agent skill](../skills/bloodforge/SKILL.md) · [Native support and limits](../docs/native-migration.md)

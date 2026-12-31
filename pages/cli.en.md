# BloodForge command-line manual

**English** · [简体中文](index.md) · [Project home](../README.md) · [v0.6.0 release page](https://github.com/litaojin/bloodforge/releases/tag/v0.6.0)

This manual covers the **v0.6.0 native executable** for the public preview, targeting Ubuntu 24.04 on Linux x86-64 (`x86_64`) and ARM64 (`aarch64`). There are no Windows or macOS builds. Download the matching archive and the shared `SHA256SUMS` without signing in to GitHub. Verify the manifest entry for your exact archive filename before extraction. `bloodforge` below means the unpacked executable (`./bloodforge` or its absolute path if needed), not the identically named source-tree script.

Native commands need no Python, Blender, or Blood compiler. Only MP4 needs FFmpeg with `libx264` on `PATH`. Create output directories first and choose unused output paths.

## Command reference

| Task | Command | Result |
|---|---|---|
| Inspect a scene | `bloodforge stage inspect INPUT [--time SECONDS]` | JSON on stdout |
| Check Blender video admission | `bloodforge stage preflight ANIMATED.blend --color` | JSON on stdout; no video |
| Render a clay or color preview | `bloodforge stage snapshot SCENE.blend --clay -o OUT.png` | PNG; use `--color` for unlit color |
| Path-trace a still | `bloodforge stage beauty SCENE.blend -o OUT.png` | PNG |
| Preview camera motion | `bloodforge stage video ANIMATED.blend --color -o OUT.mp4` | H.264 MP4; `--clay` is also available |
| Export GLB | `bloodforge stage export PROJECT.bfs.json -o OUT.glb` | GLB |
| Run a parametric mesh script | `bloodforge INPUT.bf` | Mesh JSON on stdout |

## Blender scenes: inspection, stills, and video

```sh
bloodforge stage inspect 'Scene.blend' > 'scene.json'
bloodforge stage snapshot 'Scene.blend' --clay --width 640 -o 'clay.png'
bloodforge stage snapshot 'Scene.blend' --color --width 640 -o 'color.png'
bloodforge stage beauty 'Scene.blend' --width 640 --spp 24 --depth 4 -o 'beauty.png'
bloodforge stage video 'Animated.blend' --color --width 640 -o 'preview.mp4'
bloodforge stage preflight 'Animated.blend' --color --width 640
```

- **Inspect** supports `.blend`, `.bfs.json`, and `.glb`. Blender inspection reports the saved scene, camera, frame range, and object inventory, not evaluated animation. Use `--time` to sample supported `.bfs.json` or GLB timelines.
- **Video preflight** (source builds) supports native `.blend` with `--clay`, `--color`, or `--lit-color --backend egl|egl-software`. Use the same trim and dimensions as `stage video`, without `-o`. JSON reports scene admission (exit 0) or the first confirmed blocker (exit 1); usage errors exit 2 without JSON. No frames are rendered, no graphics context is opened, and no encoder runs. See [the Stage guide](../stage/README.md#blender-video-preflight-source-builds) for the JSON fields and what admission does not guarantee.
- **Stills** use the saved current frame. Set `--width W` or `--height H` to derive the other dimension from the saved aspect ratio, or provide both. Use `--camera NAME` to select another saved perspective camera. For a snapshot, choose exactly one of `--clay` (geometry and framing) or `--color` (supported unlit colors and packed textures).
- **Beauty** accepts `--spp N` (samples per pixel), `--depth N` (path depth), `--threads N` (1–64, automatic by default), and `--exposure STOPS`. It approximates Blender materials and lighting; it is not Cycles. `--look`, `--denoise`, and beauty video are unsupported.
- **Video** uses camera-bound timeline markers and cuts on the marker frame, without blending. The earliest eligible marker also supplies the opening shot before its frame. Unbound markers and statically render-hidden targets do not cut; on a tie, the first eligible marker in saved order wins. If switching is disabled or no marker is eligible, the saved active camera is used. Omit `--camera`: the cameras actually sampled must be local, unparented, unconstrained perspective cameras.
- **Camera motion** in otherwise static scenes can use direct whole-frame `location` and XYZ Euler rotation keys with Constant, Linear, or Bézier interpolation. Bézier uses the saved handles; the earlier key sets the interpolation for each segment. Fractional keys, drivers, NLA, and animated optics are unsupported.
- **Video range** defaults to the whole saved timeline at the saved integer FPS. `--time SECONDS` and `--end SECONDS` are relative to the starting frame. Start must align to a frame, the end is exclusive, and both dimensions must be even. MP4 output is silent.

Native `stage inspect`, `stage snapshot --clay` / `--color`, and `stage beauty` read little-endian 64-bit Blender 4.5 LTS and 5.2 files, raw or Zstandard-compressed, with no GLB conversion or `look.json`. Color supports direct packed sRGB PNG/JPEG base-color textures using the saved render UV map. Unsupported bindings on 4.5 report the material and use its saved color; external images are not opened. Other `.blend` render modes require 5.2. Stills support one clamped 3- or 5-segment static mesh Angle/Offset Bevel; other modifiers, arbitrary shader graphs, and general animation are not evaluated.

### Fixed framing for camera-less meshes (unreleased)

With the current source checkout built (`make core`), run from the repository root:

```sh
./bloodforge stage snapshot core/tests/fixtures/fixed-clay.blend --clay \
  --fixed-camera 2,-8,3,0,0,1.5,43 --width 144 --height 96 -o fixed-clay.png
```

Pass one comma-separated argument to `--fixed-camera`: `EYE_X,EYE_Y,EYE_Z,TARGET_X,TARGET_Y,TARGET_Z,VFOV_DEGREES`. Eye and target are finite coordinates in Blender world units. The camera looks from eye to target with world +Z as up; coincident points and directions parallel to Z are rejected. The lens is a centered perspective with a **vertical** field of view strictly between 0 and 180 degrees (subject to numeric limits). Horizontal framing uses the output dimensions and saved pixel aspect. The near and far planes are at view depths 0.01 and 10000 Blender units.

This option only works on native `.blend` `stage snapshot --clay` for static meshes, using the existing saved scene and authored geometry. It does not evaluate animation or automatically fit the model. The source file is never changed. Do not combine it with `--camera NAME`; a saved active camera, camera-bound marker, or local camera object in the scene makes the command refuse fixed framing. It also refuses scenes with linked object or collection members whose contents cannot be verified without opening external libraries. Fixed framing can tessellate mesh faces with up to 1024 corners within a snapshot-wide work limit. Omitting the option preserves the normal saved-camera path and the missing-camera error. Color, Beauty, video, and finals do not accept it.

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

`.bfs.json` previews require `--clay` and `--camera`. Stage supports GLB inspection and `.bfs.json` → GLB export, not GLB rendering or re-export. Run `.bf` scripts directly for mesh JSON; there are no top-level `build` or `inspect` subcommands or OBJ/STL output. See the [Stage guide](../stage/README.md) for format limits.

## Troubleshooting

- **Command not found:** check the architecture and install path, or run the unpacked binary by absolute path. Do not substitute the source-tree launcher.
- **Unsupported option:** use split values such as `--width 640` for native renders, not `--width=640`. Select `--clay` or `--color` explicitly for previews.
- **MP4 failure:** check for FFmpeg with `libx264`, even dimensions, and a supported camera and time span. If the clip exceeds the work limit, shorten it or reduce its resolution.
- **Diagnosing errors:** check the exit status and stderr. Do not mistake an existing output file for a new result.

[BloodForge agent skill](../skills/bloodforge/SKILL.md) · [Native support and limits](../docs/native-migration.md)

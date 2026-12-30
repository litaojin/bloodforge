# Blender-free scene authoring and previs

Stage runs in the native `bloodforge` executable. It does not require Python, Blender, or `bpy`. PNGs are encoded in-process; only MP4 needs FFmpeg with `libx264` on `PATH`. Create output directories first and choose unused output paths.

## BloodForge projects

From the repository root, build with `make` and run:

```sh
mkdir -p out
bin/bloodforge stage inspect examples/room/room.bfs.json --time 1.5
bin/bloodforge stage snapshot examples/room/room.bfs.json --clay --camera Wide --time 1.5 -o out/room.png
bin/bloodforge stage video examples/room/room.bfs.json --clay --camera Follow --end 0.5 -o out/follow.mp4
bin/bloodforge stage video examples/room/room.bfs.json --layout --camera Follow --end 0.5 -o out/framing.mp4
bin/bloodforge stage video examples/room/room.bfs.json --lit-color --backend egl-software --camera Wide -o out/room-lit.mp4
bin/bloodforge stage export examples/room/room.bfs.json -o out/room.glb
bin/bloodforge stage inspect out/room.glb --time 1.5
```

Project snapshots and videos require `--camera`. `--clay` previews geometry and samples camera and object animation with uniform face shading. On Linux, project video also supports experimental `--lit-color --backend egl` or explicitly selected `egl-software`. It uploads mesh geometry and textures once, then samples the same camera and parent-child animation as clay. It uses the first authored directional light and first authored point light in node order (linear RGB color × intensity), plus a fixed ambient term. The directional light emits along local −Z and its world-space shadow map redraws when mesh transforms or its direction change. When neither light is present, the built-in directional light is used. Additional directionals, additional points and spots are reported and skipped; transparency, metallic and roughness shading are not evaluated. `--timings` includes transform sampling, any shadow redraw, draw and readback in each `egl_render` frame; input, preparation, static upload and encoding are measured separately.

The point light samples its world position, uses inverse-square falloff with a 0.1 m minimum distance and fades smoothly to zero at its optional `range` in metres. Its six 512×512 depth faces occupy 6 MiB of texture storage and redraw when mesh transforms or the sampled point position change, not when only the camera or directional light moves. Opaque occluders block only the point contribution, leaving ambient and directional lighting intact. These are hard preview shadows: casters inside the near plane are clipped, and depth bias can hide fine contact shadows far from the light. A point-shadow redraw can submit geometry once per cube face; this work is not charged to the existing camera-pass triangle limit. This does not change `.blend` lighting or either backend's explicit selection.

`--layout` is a CPU video-only framing diagnostic for `.bfs.json` and `.blend`. It renders the same geometry, camera and timeline as `--clay`, then adds a one-pixel white safe-frame outline 10% in from each edge (rounded down) before encoding. The guide is visible in the resulting MP4; it does not crop, resize, or change scene visibility. Select `--layout` instead of `--clay`, `--color`, or `--lit-color`. Clean modes never draw the guide.

A `.bfs.json` project is the editable source. Its `version` is `1`. `geometry` points to a `.bf` file relative to the project. Nodes named in the `.bf` become meshes automatically. A node record of the same name can assign a material, planar `uv_axes` (`xy`, `xz`, or `yz`), parent, or local transform without changing the Blood source. `textures` maps names to local PNG/JPEG assets. `materials` maps names to linear `base_color` RGBA plus optional `metallic`, `roughness`, and named base-color `texture`.

Coordinates are right-handed, Z up, metres. The shared time base is seconds plus integer `fps`. Node translation and scale use XYZ; rotation is quaternion XYZW. Cameras use local −Z forward and +Y up; `look_at` derives the initial rotation in the node's parent space. Each camera has vertical field of view in degrees and near/far distances. Lights have `type` of `point`, `spot`, or `directional`; spot `inner`/`outer` angles are radians. Node animations are separate `translation`, `rotation`, and `scale` tracks with sorted `times` and matching `values`; the default interpolation is `LINEAR` with quaternion SLERP, or set `STEP`. A `look_at` is not a live constraint: key camera rotation independently when needed.

## Direct Blender file input

Use the installed `bloodforge` or substitute `bin/bloodforge` after `make`. The native SDNA reader opens 64-bit little-endian Blender 5.2 files, raw or Zstandard-compressed, read-only. No GLB conversion is required. Older Blender files and gzip are unsupported.

```sh
bloodforge stage inspect /path/to/scene.blend
bloodforge stage snapshot /path/to/scene.blend --clay --width 800 -o clay.png
bloodforge stage snapshot /path/to/scene.blend --color --width 800 -o color.png
bloodforge stage beauty /path/to/scene.blend --width 800 --spp 24 -o beauty.png
bloodforge stage video /path/to/animated.blend --color --width 640 -o preview.mp4
bloodforge stage video /path/to/animated.blend --lit-color --backend egl --width 640 -o lit.mp4
```

- **Inspect** returns JSON with `scope: "saved_scene_inventory"`: saved active scene, camera, resolution, frame range, and object inventory. It does not decode geometry or evaluate animation.
- **Snapshot** renders saved base meshes at the saved frame. Select `--clay` for geometry and framing, or `--color` for opaque unlit base colors and supported packed sRGB PNG/JPEG textures. Color prefers the saved Eevee or Cycles material output over `All`; for other engines it checks `All` only.
- **Beauty** path-traces a saved `.blend` frame in-process on the CPU. It supports basic Principled materials, packed base-color textures, and saved point, sun, and area lights. It reports approximations, not Cycles parity. `--spp`, `--depth`, `--threads`, and `--exposure` control still rendering. There is no `--look`, `--denoise`, or beauty video.
- **Stills** use the saved active perspective camera and dimensions by default. `--camera NAME` selects a different saved perspective camera. If only `--width` or `--height` is set, the other dimension follows the saved aspect ratio. They do not evaluate modifiers, arbitrary shaders, constraints, or general animation.
- **Video** requires `--clay`, `--color`, `--layout`, or `--lit-color` with an explicit backend. All modes use saved camera-bound timeline markers for hard cuts. The earliest eligible marker supplies the opening shot; if none is eligible or camera switching is disabled, the saved active camera is used. Do not pass `--camera`. In an otherwise static scene, local, unparented, unconstrained perspective cameras may be fixed or use direct whole-frame location and XYZ Euler keys with Constant, Linear, or Bézier interpolation. The default range is the full saved timeline at the saved integer FPS. `--time` (frame-aligned) and `--end` (exclusive) are seconds relative to the saved start; dimensions must be even. See [native renderer limits](../docs/native-migration.md#native-blender-camera-video--原生-blender-摄影机视频) for details.
- **Experimental lit-color video** on Linux reuses the supported `.blend` geometry, opaque base colors and packed textures with a fixed directional light and a static world-space shadow map. It does not evaluate saved lights, transparent shading, PBR, or arbitrary Blender shaders. The hardware `egl` backend requires an accessible DRM render node and a working EGL OpenGL 3.3 core pbuffer; `egl-software` explicitly selects a Mesa EGL software device for correctness checks. There is no automatic fallback in either direction. The renderer, API versions and render node (if any) are printed to stderr. `--timings` separates EGL initialization, static upload/shadow preparation, per-frame draw/readback, and encoder stages. CPU modes do not load EGL. Lit previews are video-only.

Strict hardware EGL passed the [fixed Autumn performance benchmark](../PLAN.md#m1c--pass-the-autumn-gate--完成秋林验收) on NVIDIA GB10 and RTX 4090: 1280×720 at 24 fps, all 120 frames independently decoded on each host. This used a derived scene with baked geometry and an authored camera move; it does not establish video compatibility with the unmodified `.blend`, support on other hardware, or a ranking of the two GPUs.

For CPU `.blend` video (`--clay`, `--color`, or `--layout`), `--cpu-frame-workers 2` allows up to two in-flight frames; the default is `1`. The default job budget cannot reserve two full per-frame raster budgets, so pairing is useful with `--extended-work` on trusted local clips. The worker option itself does not change any work limit or render setting. A final unpaired frame or a frame without enough remaining budget to reserve a pair runs serially. Frames are encoded in timeline order. With `--timings`, `raster_pair` measures both frames together at the first frame's index; `raster` measures one serial frame. These stages exclude the `--layout` overlay. The worker option does not apply to EGL.

## Exchange limits

The [native GLB inspector](../core/glb_read.md) checks the active scene and rejects unsupported inputs rather than silently omitting inspected features. Use `stage inspect` to read GLB and optionally sample its timeline with `--time`. GLB rendering and GLB-to-GLB export are unsupported.

`stage export PROJECT.bfs.json -o OUTPUT.glb` embeds PNG/JPEG textures, writes indexed triangles with optional planar UV0, preserves the hierarchy, perspective cameras, punctual lights and one LINEAR/STEP TRS clip, and refuses to overwrite an existing output. It does not generate normals; procedural projects do not supply authored normals. A GLB does not recover the original `.bf` primitives or native Blender node graphs.

If exporting from Blender for inspection, use the supported GLB subset. Export cameras and lights if needed; animation mode **Scene** with **Split by Object** disabled keeps the shot in one animation rather than creating one clip per object.

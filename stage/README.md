# Blender-free scene authoring and previs

Project/GLB inspection, project-to-GLB export, `.bfs.json` clay previews, and supported `.blend` clay and unlit color snapshots run without Python. The transitional lit preview uses Python 3.12 with NumPy and Pillow, or a separate Python 3.13 environment for direct `.blend` input. Stage does not load `bpy` or start Blender. FFmpeg with `libx264` is needed to encode MP4, but not PNG. Use the path tracer for offline rendering.

```sh
make
make stage-setup
mkdir -p out
sh bloodforge stage inspect examples/room/room.bfs.json --time 1.5
sh bloodforge stage snapshot examples/room/room.bfs.json --camera Wide --time 1.5 -o out/room.png
sh bloodforge stage video examples/room/room.bfs.json --camera Follow --clay -o out/follow.mp4
sh bloodforge stage export examples/room/room.bfs.json -o out/room.glb
sh bloodforge stage inspect out/room.glb --time 1.5
```

## Project format

Build with `make` and run `bin/bloodforge stage inspect FILE.bfs.json --time SECONDS`, `bin/bloodforge stage export FILE.bfs.json -o OUTPUT.glb`, or `bin/bloodforge stage inspect FILE.glb --time SECONDS`. Native `snapshot` and `video` accept `.bfs.json` with explicit `--clay` and `--camera`; they show geometry, camera and object animation, with uniform face shading rather than authored materials or scene lighting. The repository launcher routes these forms to the native executable. GLB previews and look overrides still use the existing Python runtime during the [native migration](../docs/native-migration.md).

For a read-only inventory from a supported Blender 5.2 file, call `bin/bloodforge stage inspect FILE.blend` directly. This native report has `scope: "saved_scene_inventory"`. It lists the saved active scene, camera, resolution, frame range, and objects without decoding geometry, evaluating the scene, or loading external libraries. Use `sh bloodforge stage inspect FILE.blend` for the transitional Python reader and the separate `native_blend` report.

`bloodforge stage snapshot FILE.blend --clay -o OUTPUT.png` renders saved base meshes at the saved frame, using the active perspective camera and render dimensions by default. With only `--width` or `--height`, the other dimension follows the saved aspect. `--camera NAME` selects a different saved perspective camera. The renderer uses saved object transforms and excludes render-hidden objects and recognized volume-only or glass surfaces; it does not evaluate curves, modifiers, constraints, animation, or shaders.

`./bloodforge stage snapshot FILE.blend --color -o OUTPUT.png` renders the saved frame with unlit base colors and supported direct, packed sRGB PNG/JPEG textures. It prefers the saved Eevee or Cycles material output over `All`; for other engines it checks `All` only. It is an opaque material check, not a Blender lighting or shader preview. It does not change no-flag preview routing.

`bloodforge stage video FILE.blend --color -o OUTPUT.mp4` (or `--clay`) follows timeline markers bound to supported perspective cameras, cutting on the marker frame. With no camera markers it uses the saved active camera. Cameras can be fixed or use direct `location` and XYZ Euler keys at whole frames with Constant, Linear, or Bézier interpolation in an otherwise static scene. The native executable reads raw or Zstandard little-endian Blender 5.2 files and invokes only FFmpeg with `libx264` to encode the MP4. It uses the saved start/end frames at scene FPS by default, not the saved current frame. `--time SECONDS` and exclusive `--end SECONDS` are relative to the first saved frame; `--time` must align to a frame. Output dimensions must be even. Fractional keys, NLA, drivers, parented or constrained cameras, animated optics and non-static geometry are rejected. Color video rejects animation and drivers on assigned materials or their node trees. Rendering counts raster work across the whole clip and reuses decoded packed textures. Explicit `--clay` and `--color` requests do not fall back to Python. See the [native migration notes](../docs/native-migration.md) for limits and routing rules.

`./bloodforge stage beauty FILE.blend --width 640 --height 360 --spp 8 --depth 4 -o OUTPUT.png` path-traces a supported Blender 5.2 saved frame directly by default. The built-in renderer supports basic Principled materials, embedded PNG/JPEG base-color textures, and saved point, sun, and area lights; it prints coverage and approximation counts. Legacy-only options such as `--look` and `--denoise` still use the Python route.

A `.bfs.json` project is the editable source. Its `version` is `1`. `geometry` points to a `.bf` file relative to the project; Blood compiles the procedural geometry. Nodes named in the `.bf` become meshes automatically. A node record of the same name can assign a material, planar `uv_axes` (`xy`, `xz`, or `yz`), parent, or local transform without changing the Blood source. `textures` maps names to local PNG/JPEG assets. `materials` maps names to linear `base_color` RGBA plus optional `metallic`, `roughness`, and named base-color `texture`.

Coordinates are right-handed, Z up, metres. The shared time base is seconds plus integer `fps`. Node translation and scale use XYZ; rotation is quaternion XYZW. Cameras use local −Z forward and +Y up; `look_at` is a convenience for deriving the initial rotation in the node's parent space. Each camera has vertical field of view in degrees and near/far distances. Lights have `type` of `point`, `spot`, or `directional`; spot `inner`/`outer` angles are radians. Node animations are separate `translation`, `rotation`, and `scale` tracks with sorted `times` and matching `values`; the default interpolation is `LINEAR` with quaternion SLERP, or set `STEP`. A `look_at` is not a live constraint: key camera rotation independently when needed. Render the same timeline from either camera without resimulating any movement.

## Direct Blender file input (optional)

```sh
make native-setup
sh bloodforge stage inspect /path/to/scene.blend
sh bloodforge stage beauty /path/to/scene.blend --width 800 --spp 24 -o out/native.png
```

The Stage CLI decodes the native file directly with a standalone SDNA reader; it never launches Blender or imports `bpy`. No intermediary GLB or look sidecar is required. It uses the saved active camera and original frame aspect unless overridden. Inspection includes a `native_blend` compatibility report; renders print this report to stderr. This path is read-only and is not a complete implementation of Blender's scene evaluator. Do not assume that a readable datablock implies evaluated constraints, rigs, modifiers or identical shader graphs. Rendering a native project with external assets may require those original assets, not a conversion sidecar.

Tested against Blender 5.2 (including Zstandard compression). The reader uses Blender Asset Tracer (GPL-3.0-or-later) as a separately installed dependency. It reads saved static mesh geometry, material slots and UVs, perspective cameras, basic Principled materials, supported images and lights. It does not evaluate curves, text, constraints, animation, modifiers, or arbitrary node graphs. Treat renders as compatibility previews; area emitters are geometric and can appear in the image or in reflections. Run `make native-test` after setup. To reproduce the workstation acceptance, run `.native-venv/bin/python -E tests/check_native_autumn.py /path/to/Autumn-Panoramic-Study.blend /path/to/new-preview.png`.

## Offline beauty renders (optional)

The existing `snapshot` and `video` commands use the fast rasterizer by default. For path tracing, install the independent Mitsuba 3 runtime into the Stage environment:

```sh
make beauty-setup
sh bloodforge stage beauty examples/room/room.bfs.json --camera Wide --time 1.5 --spp 32 -o out/room-beauty.png
sh bloodforge stage video examples/room/room.bfs.json --camera Follow --beauty --spp 8 --end 0.5 -o out/follow-beauty.mp4
```

Both paths use the same animation and cameras. `--depth` sets path depth; `--exposure` adjusts exposure in stops. `--look path/to/look.json` is an optional render-only sidecar for material overrides, extra rectangular area lights, and world lighting/fog. See `examples/room/beauty-look.json`. Sidecar PNG/JPEG paths are relative to that sidecar; colors are linear RGB. Fog is bounded by a world-axis-aligned box (`min`, `max`, `density` in inverse metres, `color`). The sidecar is intentionally separate from portable GLB. Procedural Blender shaders, light power, and volumetric networks are not reproduced by raw GLB import.

Use `make denoise-setup` and add `--denoise` to `stage beauty` or `stage video --beauty`. Intel Open Image Denoise runs on the CPU using the linear HDR color buffer before exposure and tone mapping. The feature is optional, requires no GPU or Blender, and is verified for Linux x86-64. It is color-only and per-frame; it can soften very fine detail at low sample counts and does not guarantee temporal stability. It does not remove scene artifacts such as visible emitter geometry.

## Exchange limits

The [native GLB inspector](../core/glb_read.md) checks the active scene and rejects unsupported inputs rather than silently omitting them. Native export from `.bfs.json` embeds PNG/JPEG textures, writes indexed triangles with optional planar UV0, preserves the hierarchy, perspective cameras, punctual lights and one LINEAR/STEP TRS clip, and refuses to overwrite an existing output. It does not generate normals; procedural projects do not supply authored normals. GLB-to-GLB export and rendering from GLB still use the Python implementation described below.

GLB supports indexed triangles, normals/UV0, opaque previews with base-color texture, the metal/roughness factors, perspective cameras, point/spot/directional lights, and one TRS animation with LINEAR/STEP interpolation. The renderer previews direct lighting and visibility, not cast shadows, transparency, volumetrics, or global illumination. Blender-specific nodes, rigs, constraints and editor state are not reconstructed. Import reports unsupported optional information and rejects unsupported required extensions, matrix nodes, and sparse accessors. For fixed-aspect cameras, match the Blender shot's aspect when choosing preview dimensions.

`make stage-test` checks this path without Blender. For the reverse handoff from Blender, export as GLB with cameras/lights enabled, animation mode **Scene**, and **Split by Object** disabled. This keeps the shot in one animation instead of creating one clip per object.

`stage inspect`, `snapshot`, `video`, and `export` can also read GLB. Compatible data can move in either direction without Blender on the BloodForge side. A GLB does not recover original `.bf` primitives, source code, or native Blender node graphs.

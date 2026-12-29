# Repository layout

**English** · [简体中文](repository-layout.zh-CN.md)

This guide explains every version-controlled file in BloodForge. It covers source files, examples, tests, and project configuration, not machine-local build products or the original Autumn Blender scene.

```text
.github/          CI and contribution templates
core/             Blood geometry executable and core tests
docs/             Repository-wide documentation
examples/         Sample scenes and reproducible experiments
pages/            User command-line manuals
skills/           Agent skills for using BloodForge
stage/            Independent scene I/O, timeline, and rendering
tests/            CLI, format, and renderer regression tests
```

## How the pieces fit together

1. The release executable starts in [`core/main.blood`](../core/main.blood). It runs `.bf` scripts and dispatches native Stage commands without Python.
2. Native Stage inspects `.blend`, `.bfs.json` and GLB, exports projects to GLB, and renders supported `.blend` files directly. The native CPU preview and still beauty routes run in-process; FFmpeg encodes MP4.
3. The source-tree [`bloodforge` launcher](../bloodforge) also exposes legacy routes via [`bloodforge.py`](../bloodforge.py) and [`stage/cli.py`](../stage/cli.py), including the optional Mitsuba and OIDN workflows. These are not part of the standalone package.

Supported scene and rendering workflows do not require `bpy`. The Autumn EGL comparison is an example script, not the standard Stage renderer.

## Repository root

| File | Purpose |
|---|---|
| [`.gitignore`](../.gitignore) | Keeps environments, caches, output directories, and generated or personal scene/media files out of Git. |
| [`README.md`](../README.md) | English landing page, quick start, and compatibility summary. |
| [`README.zh-CN.md`](../README.zh-CN.md) | Simplified Chinese version of the landing page. |
| [`CHANGELOG.md`](../CHANGELOG.md) | Release milestones and known limits. |
| [`CONTRIBUTING.md`](../CONTRIBUTING.md) | Contribution workflow, test commands, and guidance on what not to commit. |
| [`PLAN.md`](../PLAN.md) | Bilingual release scope, verification status, and package gates. |
| [`Makefile`](../Makefile) | Builds the Blood geometry executable and defines environment setup and test targets. |
| [`bloodforge`](../bloodforge) | Shell launcher; selects the independent Stage/native environment or system Python for mesh commands. |
| [`bloodforge.py`](../bloodforge.py) | Python entry point. Runs the Blood executable, inspects `.bf` meshes and exports OBJ, STL or JSON, or dispatches to Stage. |
| [`requirements-stage.txt`](../requirements-stage.txt) | NumPy and Pillow dependencies for the Stage preview renderer and image handling. |
| [`requirements-native.txt`](../requirements-native.txt) | Blender Asset Tracer and Zstandard for direct, read-only `.blend` input without `bpy`. |
| [`requirements-beauty.txt`](../requirements-beauty.txt) | Mitsuba and Dr.Jit for the optional path tracer. |
| [`requirements-denoise.txt`](../requirements-denoise.txt) | CPU Open Image Denoise bindings used by `--denoise`. |
| [`requirements-preview.txt`](../requirements-preview.txt) | ModernGL and EGL context dependencies used by the Autumn comparison example. |

## `.github/` — GitHub configuration

| File | Purpose |
|---|---|
| [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) | Linux CI: verifies and installs the pinned Blood toolchain and runs core and standalone Stage tests. |
| [`.github/ISSUE_TEMPLATE/bug.md`](../.github/ISSUE_TEMPLATE/bug.md) | Bug report template for commands, expected and actual behavior, environment, and safe reproduction inputs. |
| [`.github/ISSUE_TEMPLATE/feature.md`](../.github/ISSUE_TEMPLATE/feature.md) | Feature request template for the use case, proposal, acceptance check, and trade-offs. |
| [`.github/pull_request_template.md`](../.github/pull_request_template.md) | PR template for scope, verification, and related issues. |

## `docs/` — repository-wide documentation

| File | Purpose |
|---|---|
| [`docs/repository-layout.md`](repository-layout.md) | This file map and entry-point guide. |
| [`docs/repository-layout.zh-CN.md`](repository-layout.zh-CN.md) | Simplified Chinese version of the file map and entry-point guide. |
| [`docs/native-migration.md`](native-migration.md) | Bilingual migration order and acceptance gates for the single native executable. |

## `pages/` — User manuals

| File | Purpose |
|---|---|
| [`pages/index.md`](../pages/index.md) | Simplified Chinese CLI reference, examples, compatibility, and troubleshooting. |
| [`pages/cli.en.md`](../pages/cli.en.md) | English version of the CLI manual. |

## `skills/` — Agent instructions

| File | Purpose |
|---|---|
| [`skills/bloodforge/SKILL.md`](../skills/bloodforge/SKILL.md) | Guides agents through verified binary installation, native command selection, and output checks. |

## `core/` — Blood geometry executable

| File | Purpose |
|---|---|
| [`core/.gitignore`](../core/.gitignore) | Ignores the executable when built directly under `core/`. |
| [`core/README.md`](../core/README.md) | `.bf` command syntax, parameter limits, transform order, and executable contract. |
| [`core/package.blood`](../core/package.blood) | Blood package manifest and main entry point. |
| [`core/main.blood`](../core/main.blood) | Parses `.bf` geometry commands, builds and transforms primitive meshes, and emits a JSON scene. |
| [`core/inspect.blood`](../core/inspect.blood) | Native inspection dispatch, shared `.bfs.json` loading, and project reports. |
| [`core/glb_read.blood`](../core/glb_read.blood) | GLB container parsing, active scene traversal, and inspection reports. |
| [`core/glb_read_animation.blood`](../core/glb_read_animation.blood) | GLB animation channel evaluation and interpolation. |
| [`core/glb_read_assets.blood`](../core/glb_read_assets.blood) | Validation of GLB accessors, meshes and related assets. |
| [`core/glb_read.md`](../core/glb_read.md) | Supported native GLB inspection subset and known limits. |
| [`core/glb_write.blood`](../core/glb_write.blood) | Native project-to-GLB export, geometry, hierarchy and animation. |
| [`core/glb_write_materials.blood`](../core/glb_write_materials.blood) | Material, texture, camera and light export helpers. |
| [`core/blend_container.blood`](../core/blend_container.blood) | Reads and validates raw or Zstandard-compressed Blender 5.2 containers and block headers. |
| [`core/blend_dna.blood`](../core/blend_dna.blood) | Parses SDNA schemas and reads typed datablock fields. |
| [`core/blend_inspect.blood`](../core/blend_inspect.blood) | Resolves saved scenes, view layers and object inventories for native inspection. |
| [`core/blend_preview.blood`](../core/blend_preview.blood) | Resolves saved transforms and perspective cameras and renders Blender clay snapshots. |
| [`core/blend_preview_mesh.blood`](../core/blend_preview_mesh.blood) | Decodes saved mesh attributes and triangulates polygons. |
| [`core/blend_preview_materials.blood`](../core/blend_preview_materials.blood) | Identifies saved volume and glass surfaces to omit from clay rendering. |
| [`core/blend_beauty.blood`](../core/blend_beauty.blood) | Native beauty CLI and Blender scene assembly. |
| [`core/blend_camera_animation.blood`](../core/blend_camera_animation.blood) | Reads and samples supported Blender camera keys, including saved Bézier handles. |
| [`core/blend_camera_animation_tests.blood`](../core/blend_camera_animation_tests.blood) | Native unit tests for camera interpolation. |
| [`core/blend_video.blood`](../core/blend_video.blood) | Native Blender video command, camera marker selection, and frame rendering. |
| [`core/blend_beauty_materials.blood`](../core/blend_beauty_materials.blood) | Reads supported materials, packed textures, lights and World settings. |
| [`core/blend_beauty_world.blood`](../core/blend_beauty_world.blood) | Reads supported World backgrounds, directional gradients, and camera-ray branches. |
| [`core/native/beauty.c`](../core/native/beauty.c) | In-process CPU BVH path tracer. |
| [`core/native/vendor/stb_image.h`](../core/native/vendor/stb_image.h) | Vendored PNG/JPEG decoder with upstream license. |
| [`core/native/vendor/README.md`](../core/native/vendor/README.md) | Decoder provenance and local memory-limit changes. |
| [`core/preview.blood`](../core/preview.blood) | Native clay preview options, scene preparation and in-process PNG encoding. |
| [`core/preview_raster.blood`](../core/preview_raster.blood) | Perspective clipping, depth-buffer rasterization and clay face shading. |
| [`core/preview_video.blood`](../core/preview_video.blood) | Samples the timeline and streams RGB frames to FFmpeg for H.264 MP4. |
| [`core/stage_output.blood`](../core/stage_output.blood) | Publishes staged outputs without replacing existing files. |
| [`core/stage_transform.blood`](../core/stage_transform.blood) | Native transform matrices, camera orientation, and keyframe interpolation. |
| [`core/stage_validation.blood`](../core/stage_validation.blood) | Validates native scene inputs such as cameras, lights, textures, materials, and mesh bindings. |
| [`core/main_tests.blood`](../core/main_tests.blood) | Native Blood tests for the geometry implementation. |
| [`core/tests/test_core.py`](../core/tests/test_core.py) | Runs the compiled program to check winding, topology, transforms, and malformed input. |
| [`core/tests/test_stage.py`](../core/tests/test_stage.py) | Subprocess tests for the native Stage executable, including invalid projects and unsafe asset paths. |
| [`core/tests/test_glb_read.py`](../core/tests/test_glb_read.py) | Native GLB reader tests, including malformed and unsupported input. |
| [`core/tests/test_glb_write.py`](../core/tests/test_glb_write.py) | Native export content, portability, and output safety tests. |
| [`core/tests/test_preview.py`](../core/tests/test_preview.py) | Native preview tests for clipping, occlusion, encoding and failure handling. |
| [`core/tests/test_blend_inspect.py`](../core/tests/test_blend_inspect.py) | Verifies native Blender inventory, compressed/raw parity, and invalid-input handling. |
| [`core/tests/test_blend_color.py`](../core/tests/test_blend_color.py) | Checks saved-frame base colors, packed textures, clipping, and occlusion. |
| [`core/tests/test_blend_preview.py`](../core/tests/test_blend_preview.py) | Tests saved-frame Blender clay snapshots, camera options, and geometry handling. |
| [`core/tests/test_blend_beauty.py`](../core/tests/test_blend_beauty.py) | Tests native beauty rendering, authored lights, textures and indirect light. |
| [`core/tests/test_blend_beauty_targets.py`](../core/tests/test_blend_beauty_targets.py) | Checks Cycles output selection for materials and World. |
| [`core/tests/test_blend_beauty_world.py`](../core/tests/test_blend_beauty_world.py) | Tests World lighting, camera backgrounds and unsupported branch handling. |
| [`core/tests/test_texture_decode.py`](../core/tests/test_texture_decode.py) | Builds and runs the standalone texture decoder tests. |
| [`core/tests/texture_decode.c`](../core/tests/texture_decode.c) | C harness for image decoding and allocation limits. |
| [`core/tests/fixtures/author_beauty.py`](../core/tests/fixtures/author_beauty.py) | Regenerates the authored fixtures using Blender for testing only. |
| [`core/tests/fixtures/author_beauty_targets.py`](../core/tests/fixtures/author_beauty_targets.py) | Regenerates the shader target fixtures using Blender for testing only. |
| [`core/tests/fixtures/author_beauty_world.py`](../core/tests/fixtures/author_beauty_world.py) | Regenerates the World graph fixtures using Blender for testing only. |
| [`core/tests/fixtures/author_color.py`](../core/tests/fixtures/author_color.py) | Regenerates the packed-texture color fixtures offline. |
| [`core/tests/fixtures/author_camera_video.py`](../core/tests/fixtures/author_camera_video.py) | Generates the original camera-video fixtures and reference data with Blender. |
| [`core/tests/fixtures/author_camera_cuts.py`](../core/tests/fixtures/author_camera_cuts.py) | Generates the camera-cut fixtures and evaluated reference data with Blender. |
| [`core/tests/fixtures/author_camera_bezier.py`](../core/tests/fixtures/author_camera_bezier.py) | Generates the Bézier camera fixture and evaluated reference data with Blender. |
| [`core/tests/fixtures/camera-cuts-three-shot.blend`](../core/tests/fixtures/camera-cuts-three-shot.blend) | Fixed → moving → fixed perspective shots with camera-bound timeline markers. |
| [`core/tests/fixtures/camera-cuts-orthographic.blend`](../core/tests/fixtures/camera-cuts-orthographic.blend) | Variant with an unsupported orthographic camera at a later cut. |
| [`core/tests/fixtures/camera-cuts-oracle.json`](../core/tests/fixtures/camera-cuts-oracle.json) | Blender-evaluated reference samples for the camera cuts. |
| [`core/tests/fixtures/camera-bezier-shot.blend`](../core/tests/fixtures/camera-bezier-shot.blend) | Perspective camera shot with authored Bézier handles. |
| [`core/tests/fixtures/camera-bezier-oracle.json`](../core/tests/fixtures/camera-bezier-oracle.json) | Blender-evaluated reference samples for the Bézier shot. |
| [`core/tests/fixtures/camera-video-direct.blend`](../core/tests/fixtures/camera-video-direct.blend) | Baseline single-camera direct animation. |
| [`core/tests/fixtures/camera-video-oracle.json`](../core/tests/fixtures/camera-video-oracle.json) | Blender-evaluated reference data for the baseline camera. |
| [`core/tests/fixtures/camera-video-bezier.blend`](../core/tests/fixtures/camera-video-bezier.blend) | Single-camera fixture with a Bézier segment. |
| [`core/tests/fixtures/camera-video-cut.blend`](../core/tests/fixtures/camera-video-cut.blend) | Single camera bound to a saved timeline marker. |
| [`core/tests/fixtures/camera-video-fractional.blend`](../core/tests/fixtures/camera-video-fractional.blend) | Unsupported fractional-frame Constant key. |
| [`core/tests/fixtures/camera-video-lens.blend`](../core/tests/fixtures/camera-video-lens.blend) | Unsupported animated lens property. |
| [`core/tests/fixtures/camera-video-parent.blend`](../core/tests/fixtures/camera-video-parent.blend) | Unsupported parented camera. |
| [`core/tests/fixtures/camera-video-nla.blend`](../core/tests/fixtures/camera-video-nla.blend) | Unsupported camera NLA strip. |
| [`core/tests/fixtures/camera-video-mesh.blend`](../core/tests/fixtures/camera-video-mesh.blend) | Unsupported mesh-object animation. |
| [`core/tests/fixtures/camera-video-material.blend`](../core/tests/fixtures/camera-video-material.blend) | Unsupported animation on a material ID. |
| [`core/tests/fixtures/camera-video-node-color.blend`](../core/tests/fixtures/camera-video-node-color.blend) | Unsupported animated Base Color input. |
| [`core/tests/fixtures/camera-video-backdrop.blend`](../core/tests/fixtures/camera-video-backdrop.blend) | Large backdrop geometry for the clip-wide raster work limit. |
| [`core/tests/fixtures/camera-video-packed.blend`](../core/tests/fixtures/camera-video-packed.blend) | Packed texture sampling across video frames. |
| [`core/tests/test_blend_camera_cuts_basic.py`](../core/tests/test_blend_camera_cuts_basic.py) | Smoke-tests acceptance of a saved camera bound to a timeline marker. |
| [`core/tests/test_blend_video.py`](../core/tests/test_blend_video.py) | Tests native MP4, including cut and Bézier frames against Blender references in both modes. |
| [`core/tests/fixtures/color.blend`](../core/tests/fixtures/color.blend) | Saved color preview scene with packed textures and overlapping geometry. |
| [`core/tests/fixtures/color-reversed.blend`](../core/tests/fixtures/color-reversed.blend) | Same color preview fixture with reversed draw order. |
| [`core/tests/fixtures/color-target-cycles.blend`](../core/tests/fixtures/color-target-cycles.blend) | Color preview fixture saved with Cycles as the render engine. |
| [`core/tests/fixtures/color-target-eevee.blend`](../core/tests/fixtures/color-target-eevee.blend) | Color preview fixture saved with Eevee as the render engine. |
| [`core/tests/fixtures/color-target-workbench.blend`](../core/tests/fixtures/color-target-workbench.blend) | Color preview fixture for generic material output selection. |
| [`core/tests/fixtures/beauty-world-camera.blend`](../core/tests/fixtures/beauty-world-camera.blend) | Camera-only directional gradient fixture. |
| [`core/tests/fixtures/beauty-world-direct.blend`](../core/tests/fixtures/beauty-world-direct.blend) | Directional Background connected directly to World Output. |
| [`core/tests/fixtures/beauty-world-lighting.blend`](../core/tests/fixtures/beauty-world-lighting.blend) | Lamp-free receiver lit by a directional World branch. |
| [`core/tests/fixtures/beauty-world-unsupported.blend`](../core/tests/fixtures/beauty-world-unsupported.blend) | Unsupported World color interpolation fixture. |
| [`core/tests/fixtures/beauty-target-eevee-only.blend`](../core/tests/fixtures/beauty-target-eevee-only.blend) | Checks that Eevee-only shaders are ignored. |
| [`core/tests/fixtures/beauty-target-exact.blend`](../core/tests/fixtures/beauty-target-exact.blend) | Checks priority for an exact Cycles output. |
| [`core/tests/fixtures/beauty-target-fallback.blend`](../core/tests/fixtures/beauty-target-fallback.blend) | Checks fallback to an All-target output. |
| [`core/tests/fixtures/author-tile.jpg`](../core/tests/fixtures/author-tile.jpg) | Source JPEG tile for the packed texture fixture. |
| [`core/tests/fixtures/beauty-dark.blend`](../core/tests/fixtures/beauty-dark.blend) | Scene with no contributing authored light. |
| [`core/tests/fixtures/beauty-indirect.blend`](../core/tests/fixtures/beauty-indirect.blend) | Scene for indirect illumination from emissive geometry. |
| [`core/tests/fixtures/beauty-jpg.blend`](../core/tests/fixtures/beauty-jpg.blend) | Scene with a packed JPEG texture. |
| [`core/tests/fixtures/beauty-png.blend`](../core/tests/fixtures/beauty-png.blend) | Scene with a packed PNG texture. |
| [`core/tests/fixtures/beauty-point.blend`](../core/tests/fixtures/beauty-point.blend) | Scene with a point light. |
| [`core/tests/fixtures/beauty-sun.blend`](../core/tests/fixtures/beauty-sun.blend) | Scene with a sun light. |
| [`core/tests/fixtures/nested.bfs.json`](../core/tests/fixtures/nested.bfs.json) | Small nested scene used to verify native world transforms and animation. |

## `stage/` — independent scene I/O and rendering

| File | Purpose |
|---|---|
| [`stage/README.md`](../stage/README.md) | Stage command reference, project format, setup options, and compatibility limits. |
| [`stage/render-modes-design.md`](../stage/render-modes-design.md) | Design for layout, clay, color, and final modes, including planned control passes and performance targets. |
| [`stage/cli.py`](../stage/cli.py) | Implements `stage inspect`, `export`, `snapshot`, `video`, and `beauty`; handles atomic outputs and starts FFmpeg for MP4. |
| [`stage/scene.py`](../stage/scene.py) | Loads `.bfs.json` projects, validates scene data, samples keyframes, and computes world transforms. |
| [`stage/glb.py`](../stage/glb.py) | Reads and writes the supported GLB subset, including geometry, materials, cameras, lights, and transform animation. |
| [`stage/blend_binary.py`](../stage/blend_binary.py) | Validates native `.blend` containers, bounds decompression, and exposes read-only Blender data blocks. |
| [`stage/blend_scene.py`](../stage/blend_scene.py) | Maps the saved Blender scene and view layer to Stage nodes, transforms, cameras, and lights; records imported and unsupported features. |
| [`stage/blend_mesh.py`](../stage/blend_mesh.py) | Decodes native mesh attributes, triangulates faces, and preserves material slots and UV seams. |
| [`stage/blend_look.py`](../stage/blend_look.py) | Reads supported native material and image data, maps basic world and fog settings, and reports approximations. |
| [`stage/render.py`](../stage/render.py) | CPU rasterizer for Stage's fast clay and color stills and video frames. |
| [`stage/beauty.py`](../stage/beauty.py) | Configures the independent Mitsuba path tracer and converts rendered HDR frames to display images. |
| [`stage/beauty_materials.py`](../stage/beauty_materials.py) | Maps Stage's textures, material parameters, glass, and emission to Mitsuba. |
| [`stage/look.py`](../stage/look.py) | Validates and applies an optional render-only look file; this is not required for native `.blend` input. |
| [`stage/denoise.py`](../stage/denoise.py) | Runs the CPU OIDN filter on linear HDR RGB frames before tone mapping. |

## `examples/` — sample projects and reproduction scripts

| File | Purpose |
|---|---|
| [`examples/beacon.bf`](../examples/beacon.bf) | Small standalone `.bf` scene for geometry and legacy export checks. |
| [`examples/room/room.bf`](../examples/room/room.bf) | Procedural meshes for the demo room, furniture, and walking proxy. |
| [`examples/room/room.bfs.json`](../examples/room/room.bfs.json) | Editable Stage scene using those meshes; adds materials, lights, motion tracks, and two camera views. |
| [`examples/room/beauty-look.json`](../examples/room/beauty-look.json) | Optional path-tracing overrides for the demo room. |
| [`examples/room/grid.png`](../examples/room/grid.png) | Small bundled texture used by the room scene. |
| [`examples/room/make_texture.py`](../examples/room/make_texture.py) | Recreates the room texture with Pillow. |
| [`examples/autumn/README.md`](../examples/autumn/README.md) | Documents the direct native walkthrough comparison and how to reproduce it. |
| [`examples/autumn/render_modes.py`](../examples/autumn/render_modes.py) | Reads the original `.blend` and renders matching layout, clay, and color frame sequences with the EGL example rasterizer. |
| [`examples/autumn/camera_path.py`](../examples/autumn/camera_path.py) | Defines the interior camera path shared by all three preview modes. |

## `tests/` — CLI, interoperability, and renderer checks

| File | Purpose |
|---|---|
| [`tests/test_cli.py`](../tests/test_cli.py) | Tests legacy command behavior, export formats, overwrite protection, and error output. |
| [`tests/test_stage_cli.py`](../tests/test_stage_cli.py) | Tests the independent Stage launcher, scene inspection, and missing-camera errors. |
| [`tests/test_stage_blood_inspect.py`](../tests/test_stage_blood_inspect.py) | Compares native Stage inspection with the Python reference and checks the launcher with no Python on PATH. |
| [`tests/test_stage_blood_glb.py`](../tests/test_stage_blood_glb.py) | Tests two-way native/Python GLB interoperability and launcher routing without a virtual environment. |
| [`tests/test_stage_blood_beauty.py`](../tests/test_stage_blood_beauty.py) | Tests default native beauty routing and retained Python options. |
| [`tests/test_stage_blood_preview.py`](../tests/test_stage_blood_preview.py) | Exercises authored-room PNG and MP4 preview through a launcher without Python. |
| [`tests/test_stage_scene.py`](../tests/test_stage_scene.py) | Checks `.bfs.json` loading, interpolation, hierarchy, and camera orientation. |
| [`tests/test_stage_native_cli.py`](../tests/test_stage_native_cli.py) | Checks direct `.blend` CLI errors and the read-only boundary. |
| [`tests/test_stage_blend_mesh.py`](../tests/test_stage_blend_mesh.py) | Tests serialized Blender containers, mesh attributes, triangulation, material slots, and UVs. |
| [`tests/test_stage_blend_scene.py`](../tests/test_stage_blend_scene.py) | Tests saved scene and collection selection, transforms, cameras, lights, and compatibility reporting. |
| [`tests/test_stage_blend_look.py`](../tests/test_stage_blend_look.py) | Checks native material, environment, fog and image handling, including relative-path restrictions. |
| [`tests/test_stage_glb.py`](../tests/test_stage_glb.py) | Checks GLB structure, coordinate conversion, material and camera exchange, and timeline round trips. |
| [`tests/test_stage_two_sided.py`](../tests/test_stage_two_sided.py) | Checks that two-sided materials survive GLB exchange and reflect light from the back in Mitsuba. |
| [`tests/test_stage_render.py`](../tests/test_stage_render.py) | Pixel tests for CPU preview depth, lighting, clipping, textures, and camera motion. |
| [`tests/test_stage_beauty.py`](../tests/test_stage_beauty.py) | Pixel tests for real Mitsuba renders, including lighting, fog, transparency-related paths, and camera behavior. |
| [`tests/test_stage_beauty_materials.py`](../tests/test_stage_beauty_materials.py) | Tests real Mitsuba materials, normal maps, wood, HDR emission, and glass. |
| [`tests/test_stage_look.py`](../tests/test_stage_look.py) | Tests render-only look files and related command validation. |
| [`tests/test_stage_denoise.py`](../tests/test_stage_denoise.py) | Checks OIDN on HDR data and the `--denoise` CLI behavior. |
| [`tests/check_native_autumn.py`](../tests/check_native_autumn.py) | Runs the direct-read and render acceptance check with only a copy of the original Autumn `.blend` in the input directory. |

## Generated and local-only directories

`bin/` contains compiled executables; `out/` contains generated models, images, and videos. `.stage-venv/` is the regular Stage environment, `.native-venv/` is the independent native-reader environment. Caches and the original `Autumn-Panoramic-Study.blend` are not tracked. See the [contribution guide](../CONTRIBUTING.md) for test and artifact conventions.

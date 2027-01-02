# Repository layout

**English** · [简体中文](repository-layout.zh-CN.md)

Every tracked file is listed once below, in Git index order. See [PLAN.md](../PLAN.md) for delivery gates.

```text
.github/          CI and contribution templates
core/             Native executable, tests, and fixtures
docs/             Repository-wide documentation
examples/         Sample scenes and reproducible experiments
pages/            User command-line manuals
skills/           Agent skills for using BloodForge
stage/            Stage user guide and render mode design
tools/            Optional Blender handoff and its tests
```

## How the pieces fit together

1. The release executable starts in [`core/main.blood`](../core/main.blood). It runs `.bf` scripts and dispatches native Stage commands without Python.
2. Stage reads `.blend`, `.bfs.json` and GLB. Native projects support shot lists, review, CPU data passes and CPU or optional CUDA finals. EGL handles lit previews; FFmpeg encodes MP4. Linux source builds can opt into Vulkan for `.blend` and project Clay stills and MP4, and for bounded, resumable project finals sequences verified only on llvmpipe.
3. The source-tree [`bloodforge` launcher](../bloodforge) forwards arguments to `bin/bloodforge` built by `make`. Python is used only for tests, fixture tooling, and the separately invoked Blender handoff.

Supported scene and rendering workflows do not require `bpy`.

## `.github/ISSUE_TEMPLATE`

| File | Purpose |
|---|---|
| [`.github/ISSUE_TEMPLATE/bug.md`](../.github/ISSUE_TEMPLATE/bug.md) | Bug report template for commands, expected and actual behavior, environment, and safe reproduction inputs. |
| [`.github/ISSUE_TEMPLATE/feature.md`](../.github/ISSUE_TEMPLATE/feature.md) | Feature request template for the use case, proposal, acceptance check, and trade-offs. |

## `.github`

| File | Purpose |
|---|---|
| [`.github/pull_request_template.md`](../.github/pull_request_template.md) | PR template for scope, verification, and related issues. |

## `.github/workflows`

| File | Purpose |
|---|---|
| [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) | Linux CI: verifies and installs the pinned Blood toolchain and runs core and standalone Stage tests. |

## `.`

| File | Purpose |
|---|---|
| [`.gitignore`](../.gitignore) | Keeps environments, caches, output directories, and generated or personal scene/media files out of Git. |
| [`CHANGELOG.md`](../CHANGELOG.md) | Release milestones and known limits. |
| [`CONTRIBUTING.md`](../CONTRIBUTING.md) | Contribution workflow, test commands, and guidance on what not to commit. |
| [`Makefile`](../Makefile) | Builds the ordinary CLI, embedded Linux Vulkan CLI, and developer modules; runs tests. |
| [`PLAN.md`](../PLAN.md) | Bilingual release scope, verification status, and package gates. |
| [`README.md`](../README.md) | English landing page, quick start, and compatibility summary. |
| [`README.zh-CN.md`](../README.zh-CN.md) | Simplified Chinese version of the landing page. |
| [`bloodforge`](../bloodforge) | Source-tree shell launcher for `bin/bloodforge`. |

## `core`

| File | Purpose |
|---|---|
| [`core/.gitignore`](../core/.gitignore) | Ignores the executable when built directly under `core/`. |
| [`core/README.md`](../core/README.md) | `.bf` command syntax, parameter limits, transform order, and executable contract. |
| [`core/blend_beauty.blood`](../core/blend_beauty.blood) | Native beauty CLI and Blender scene assembly. |
| [`core/blend_beauty_lights.blood`](../core/blend_beauty_lights.blood) | Read saved lights for Beauty. |
| [`core/blend_beauty_materials.blood`](../core/blend_beauty_materials.blood) | Reads supported materials, packed textures, lights and World settings. |
| [`core/blend_beauty_world.blood`](../core/blend_beauty_world.blood) | Reads supported World backgrounds, directional gradients, and camera-ray branches. |
| [`core/blend_bevel.blood`](../core/blend_bevel.blood) | Validate static bevel settings. |
| [`core/blend_bevel_tests.blood`](../core/blend_bevel_tests.blood) | Tests: Validate static bevel settings. |
| [`core/blend_bone45.blood`](../core/blend_bone45.blood) | Resolve rigid bone parenting in 4.5. |
| [`core/blend_camera_animation.blood`](../core/blend_camera_animation.blood) | Reads and samples supported Blender camera keys, including saved Bézier handles. |
| [`core/blend_camera_animation_tests.blood`](../core/blend_camera_animation_tests.blood) | Native unit tests for camera interpolation. |
| [`core/blend_container.blood`](../core/blend_container.blood) | Read raw and Zstandard Blender headers and blocks. |
| [`core/blend_data_materials.blood`](../core/blend_data_materials.blood) | Select first opaque surfaces for data passes. |
| [`core/blend_depth.blood`](../core/blend_depth.blood) | Write and publish depth, normals and IDs. |
| [`core/blend_dna.blood`](../core/blend_dna.blood) | Parses SDNA schemas and reads typed datablock fields. |
| [`core/blend_finals.blood`](../core/blend_finals.blood) | Coordinate tracing, checkpoints and resume. |
| [`core/blend_finals_tests.blood`](../core/blend_finals_tests.blood) | Tests: Coordinate tracing, checkpoints and resume. |
| [`core/blend_inspect.blood`](../core/blend_inspect.blood) | Resolves saved scenes, view layers and object inventories for native inspection. |
| [`core/blend_motion45.blood`](../core/blend_motion45.blood) | Sample Blender 4.5 object motion. |
| [`core/blend_motion45_tests.blood`](../core/blend_motion45_tests.blood) | Tests: Sample Blender 4.5 object motion. |
| [`core/blend_packed_color_tests.blood`](../core/blend_packed_color_tests.blood) | Tests: Packed base color. |
| [`core/blend_parent_motion.blood`](../core/blend_parent_motion.blood) | Evaluate parent transforms. |
| [`core/blend_parent_motion_tests.blood`](../core/blend_parent_motion_tests.blood) | Tests: Evaluate parent transforms. |
| [`core/blend_preview.blood`](../core/blend_preview.blood) | Resolves saved scene, view layer, transforms and perspective cameras for Blender snapshots. |
| [`core/blend_preview_curve.blood`](../core/blend_preview_curve.blood) | Prepare curve geometry for previews. |
| [`core/blend_preview_materials.blood`](../core/blend_preview_materials.blood) | Identifies saved volume and glass surfaces to omit from clay rendering. |
| [`core/blend_preview_mesh.blood`](../core/blend_preview_mesh.blood) | Decodes saved mesh attributes and triangulates polygons. |
| [`core/blend_shapes45.blood`](../core/blend_shapes45.blood) | Sample relative shape keys. |
| [`core/blend_shapes45_tests.blood`](../core/blend_shapes45_tests.blood) | Tests: Sample relative shape keys. |
| [`core/blend_static_color.blood`](../core/blend_static_color.blood) | Adapts saved geometry and per-face materials to the shared static Color model. |
| [`core/blend_static_color_tests.blood`](../core/blend_static_color_tests.blood) | Checks normalized slot, topology and transform values across Blender versions. |
| [`core/blend_trim45_tests.blood`](../core/blend_trim45_tests.blood) | Tests: Partial POLY growth. |
| [`core/blend_video.blood`](../core/blend_video.blood) | Native Blender video command, camera marker selection, and frame rendering. |
| [`core/blend_video_camera45.blood`](../core/blend_video_camera45.blood) | Sample 4.5 camera poses and optics. |
| [`core/blend_video_curve.blood`](../core/blend_video_curve.blood) | Prepare animated curve previews. |
| [`core/blend_video_preflight.blood`](../core/blend_video_preflight.blood) | Report preview admission without drawing. |
| [`core/blend_video_sun.blood`](../core/blend_video_sun.blood) | Read the saved preview Sun. |
| [`core/blend_video_tracks.blood`](../core/blend_video_tracks.blood) | Decode video animation tracks. |
| [`core/blend_video_vulkan_lit.blood`](../core/blend_video_vulkan_lit.blood) | Admit static solid Blender scenes and prepare embedded Vulkan lit geometry and camera matrices. |
| [`core/blend_video_workers.blood`](../core/blend_video_workers.blood) | Schedule CPU preview frame pairs. |
| [`core/capabilities.blood`](../core/capabilities.blood) | Scene-free render route inventory, encoder check, and versioned reports. |
| [`core/finals_exr.blood`](../core/finals_exr.blood) | Encode linear EXR frames and metadata. |
| [`core/glb_read.blood`](../core/glb_read.blood) | GLB container parsing, active scene traversal, and inspection reports. |
| [`core/glb_read.md`](../core/glb_read.md) | Supported native GLB inspection subset and known limits. |
| [`core/glb_read_animation.blood`](../core/glb_read_animation.blood) | GLB animation channel evaluation and interpolation. |
| [`core/glb_read_assets.blood`](../core/glb_read_assets.blood) | Validation of GLB accessors, meshes and related assets. |
| [`core/glb_write.blood`](../core/glb_write.blood) | Native project-to-GLB export, geometry, hierarchy and animation. |
| [`core/glb_write_materials.blood`](../core/glb_write_materials.blood) | Material, texture, camera and light export helpers. |
| [`core/inspect.blood`](../core/inspect.blood) | Native inspection dispatch, shared `.bfs.json` loading, and project reports. |
| [`core/main.blood`](../core/main.blood) | Parses `.bf` geometry commands, builds and transforms primitive meshes, and emits a JSON scene. |
| [`core/main_tests.blood`](../core/main_tests.blood) | Native Blood tests for the geometry implementation. |

## `core/native`

| File | Purpose |
|---|---|
| [`core/native/beauty.c`](../core/native/beauty.c) | In-process CPU BVH path tracer. |
| [`core/native/beauty_cuda.h`](../core/native/beauty_cuda.h) | Load the optional CUDA module. |
| [`core/native/beauty_trace.h`](../core/native/beauty_trace.h) | Shared CPU and device tracing routines. |
| [`core/native/beauty_vulkan_finals.h`](../core/native/beauty_vulkan_finals.h) | Bridges host-built scene data into Vulkan finals and records the embedded or legacy renderer identity for resume. |
| [`core/native/capabilities.c`](../core/native/capabilities.c) | Bounded EGL and Vulkan synthetic probes with in-memory readback. |
| [`core/native/capabilities.h`](../core/native/capabilities.h) | Private native capability probe contract. |
| [`core/native/cuda_abi.h`](../core/native/cuda_abi.h) | Versioned CUDA module interface. |
| [`core/native/finals.cu`](../core/native/finals.cu) | CUDA project tracing kernels and device checks. |
| [`core/native/mesh_bevel.c`](../core/native/mesh_bevel.c) | Generate beveled mesh geometry. |
| [`core/native/preview_egl.c`](../core/native/preview_egl.c) | Create EGL contexts, upload geometry and render lit shadows. |
| [`core/native/preview_egl.h`](../core/native/preview_egl.h) | Private EGL route and backend diagnostics interface. |
| [`core/native/preview_material.h`](../core/native/preview_material.h) | Native preview material definitions. |
| [`core/native/preview_vulkan.c`](../core/native/preview_vulkan.c) | Optional Linux Vulkan Clay rasterizer, device selection, and RGB readback. |
| [`core/native/preview_vulkan.h`](../core/native/preview_vulkan.h) | Versioned interface and status codes for the Vulkan module. |
| [`core/native/preview_vulkan_lit.h`](../core/native/preview_vulkan_lit.h) | Embedded lit raster pipeline's fixed-light projection and shadow pass. |
| [`core/native/preview_vulkan_loader.c`](../core/native/preview_vulkan_loader.c) | Dispatches explicit Vulkan raster requests to embedded code or to the legacy adjacent module. |

## `core/native/shaders`

| File | Purpose |
|---|---|
| [`core/native/shaders/camera_normals.frag`](../core/native/shaders/camera_normals.frag) | Writes the signed winding normal to a Vulkan float attachment. |
| [`core/native/shaders/camera_normals.vert`](../core/native/shaders/camera_normals.vert) | Passes the camera-space face normal as a flat vertex attribute. |
| [`core/native/shaders/clay.frag`](../core/native/shaders/clay.frag) | Vulkan Clay fragment shader for flat grayscale output. |
| [`core/native/shaders/clay.vert`](../core/native/shaders/clay.vert) | Vulkan Clay vertex shader for host-projected positions and reverse depth. |
| [`core/native/shaders/color.frag`](../core/native/shaders/color.frag) | Vulkan unlit Color fragment shader for wrapped, linear-light packed texture filtering and RGB output. |
| [`core/native/shaders/color.vert`](../core/native/shaders/color.vert) | Vulkan unlit Color vertex shader carrying reverse depth and perspective UV terms. |
| [`core/native/shaders/finals.comp`](../core/native/shaders/finals.comp) | Vulkan compute shader for camera rays, BVH traversal, and two-bounce transport. |
| [`core/native/shaders/linear_depth.frag`](../core/native/shaders/linear_depth.frag) | Writes Vulkan camera-axis linear depth in metres. |
| [`core/native/shaders/lit.frag`](../core/native/shaders/lit.frag) | Shades solid surfaces and samples the fixed world-space shadow map. |
| [`core/native/shaders/lit.vert`](../core/native/shaders/lit.vert) | Projects world geometry into the saved camera. |
| [`core/native/shaders/lit_shadow.vert`](../core/native/shaders/lit_shadow.vert) | Projects world geometry into the fixed light's shadow map. |
| [`core/native/shaders/object_ids.frag`](../core/native/shaders/object_ids.frag) | Writes the winning mesh ID into an unsigned integer attachment. |
| [`core/native/shaders/object_ids.vert`](../core/native/shaders/object_ids.vert) | Passes the exact mesh definition ID alongside the clipped position and reversed depth. |

## `core/native/vendor`

| File | Purpose |
|---|---|
| [`core/native/vendor/README.md`](../core/native/vendor/README.md) | Decoder provenance and local memory-limit changes. |
| [`core/native/vendor/stb_image.h`](../core/native/vendor/stb_image.h) | Vendored PNG/JPEG decoder with upstream license. |

## `core/native` (continued)

| File | Purpose |
|---|---|
| [`core/native/vulkan_depth_resolve.c`](../core/native/vulkan_depth_resolve.c) | Reconstructs saved Blender axial depth at the logical pixel center from Vulkan's winning triangle key. |
| [`core/native/vulkan_dispatch.h`](../core/native/vulkan_dispatch.h) | Vulkan function tables resolved from the host loader for the embedded raster and compute paths. |
| [`core/native/vulkan_finals.c`](../core/native/vulkan_finals.c) | Optional Linux Vulkan finals device selection, compute dispatch, and float readback. |
| [`core/native/vulkan_finals_abi.h`](../core/native/vulkan_finals_abi.h) | Versioned Vulkan finals interface and host/shader data layout. |
| [`core/native/vulkan_runtime.c`](../core/native/vulkan_runtime.c) | Lazily opens the system Vulkan loader and tracks submissions whose completion is unknown. |
| [`core/native/vulkan_runtime.h`](../core/native/vulkan_runtime.h) | Internal loader and quarantine interface shared by the embedded Vulkan paths. |

## `core` (continued)

| File | Purpose |
|---|---|
| [`core/package.blood`](../core/package.blood) | Blood package manifest and main entry point. |
| [`core/preview.blood`](../core/preview.blood) | Native clay preview options, scene preparation and in-process PNG encoding. |
| [`core/preview_egl.blood`](../core/preview_egl.blood) | EGL rendering interface for lit previews. |
| [`core/preview_raster.blood`](../core/preview_raster.blood) | Perspective clipping, depth-buffer rasterization and clay face shading. |
| [`core/preview_video.blood`](../core/preview_video.blood) | Samples the timeline and streams RGB frames to FFmpeg for H.264 MP4. |
| [`core/preview_vulkan.blood`](../core/preview_vulkan.blood) | Normalizes extreme reciprocal depths and hands triangles to the optional Vulkan rasterizer. |
| [`core/project_data.blood`](../core/project_data.blood) | Prepare shot-list manifests and data budgets. |
| [`core/project_data_vulkan.blood`](../core/project_data_vulkan.blood) | Adapts native Stage shot-list frames to Vulkan depth, camera normals and object ID outputs. |
| [`core/project_finals.blood`](../core/project_finals.blood) | Bake shot geometry for CPU or CUDA finals. |
| [`core/project_preview_egl.blood`](../core/project_preview_egl.blood) | Prepare project poses and lights for EGL. |
| [`core/shot_cache.blood`](../core/shot_cache.blood) | Key and verify reusable shot RGB records. |
| [`core/stage_attach.blood`](../core/stage_attach.blood) | Bake rigid attachment tracks. |
| [`core/stage_contact.blood`](../core/stage_contact.blood) | Measure object landing against a support. |
| [`core/stage_events.blood`](../core/stage_events.blood) | Resolve named events and frame offsets into validated animation keys. |
| [`core/stage_ik.blood`](../core/stage_ik.blood) | Bake two-bone IK tracks. |
| [`core/stage_output.blood`](../core/stage_output.blood) | Publishes staged outputs without replacing existing files. |
| [`core/stage_review.blood`](../core/stage_review.blood) | Validate director notes and report timing. |
| [`core/stage_subtitles.blood`](../core/stage_subtitles.blood) | Format SRT and ASS review cues. |
| [`core/stage_transform.blood`](../core/stage_transform.blood) | Native transform matrices, camera orientation, and keyframe interpolation. |
| [`core/stage_validation.blood`](../core/stage_validation.blood) | Validates native scene inputs such as cameras, lights, textures, materials, and mesh bindings. |
| [`core/static_color.blood`](../core/static_color.blood) | Rasterizes normalized saved topology, transforms, camera and colors without consulting Blender metadata. |

## `core/tests`

| File | Purpose |
|---|---|
| [`core/tests/egl_device_check.c`](../core/tests/egl_device_check.c) | Check EGL device selection and cleanup. |
| [`core/tests/egl_index_check.c`](../core/tests/egl_index_check.c) | Check indexed EGL uploads. |
| [`core/tests/egl_shadow_check.c`](../core/tests/egl_shadow_check.c) | Check EGL shadow updates. |
| [`core/tests/fail_depth_close.c`](../core/tests/fail_depth_close.c) | Inject data-pass close failure. |
| [`core/tests/fail_finals_decode_alloc.c`](../core/tests/fail_finals_decode_alloc.c) | Inject allocation failure during texture decoding. |
| [`core/tests/fail_project_write.c`](../core/tests/fail_project_write.c) | Inject write faults only on the selected project depth or object-ID staging file. |

## `core/tests/fixtures`

| File | Purpose |
|---|---|
| [`core/tests/fixtures/author-tile.jpg`](../core/tests/fixtures/author-tile.jpg) | Source JPEG tile for the packed texture fixture. |
| [`core/tests/fixtures/author_beauty.py`](../core/tests/fixtures/author_beauty.py) | Regenerates the authored fixtures using Blender for testing only. |
| [`core/tests/fixtures/author_beauty_decode_exhausted.py`](../core/tests/fixtures/author_beauty_decode_exhausted.py) | Generate fixtures for beauty decode exhausted. |
| [`core/tests/fixtures/author_beauty_targets.py`](../core/tests/fixtures/author_beauty_targets.py) | Regenerates the shader target fixtures using Blender for testing only. |
| [`core/tests/fixtures/author_beauty_world.py`](../core/tests/fixtures/author_beauty_world.py) | Regenerates the World graph fixtures using Blender for testing only. |
| [`core/tests/fixtures/author_blender45_data.py`](../core/tests/fixtures/author_blender45_data.py) | Generate fixtures for blender45 data. |
| [`core/tests/fixtures/author_blender45_finals.py`](../core/tests/fixtures/author_blender45_finals.py) | Generate fixtures for blender45 finals. |
| [`core/tests/fixtures/author_blender45_finals_precision.py`](../core/tests/fixtures/author_blender45_finals_precision.py) | Generate fixtures for blender45 finals precision. |
| [`core/tests/fixtures/author_blender45_inspect.py`](../core/tests/fixtures/author_blender45_inspect.py) | Generate fixtures for blender45 inspect. |
| [`core/tests/fixtures/author_blender45_still.py`](../core/tests/fixtures/author_blender45_still.py) | Generate fixtures for blender45 still. |
| [`core/tests/fixtures/author_blender45_visibility.py`](../core/tests/fixtures/author_blender45_visibility.py) | Generate fixtures for blender45 visibility. |
| [`core/tests/fixtures/author_blender52_clay.py`](../core/tests/fixtures/author_blender52_clay.py) | Generate fixtures for blender52 clay. |
| [`core/tests/fixtures/author_blender52_egl.py`](../core/tests/fixtures/author_blender52_egl.py) | Generate fixtures for blender52 egl. |
| [`core/tests/fixtures/author_blender52_moving_passes.py`](../core/tests/fixtures/author_blender52_moving_passes.py) | Generate fixtures for blender52 moving passes. |
| [`core/tests/fixtures/author_blender_lts.py`](../core/tests/fixtures/author_blender_lts.py) | Generate fixtures for blender lts. |
| [`core/tests/fixtures/author_camera_bezier.py`](../core/tests/fixtures/author_camera_bezier.py) | Generates the Bézier camera fixture and evaluated reference data with Blender. |
| [`core/tests/fixtures/author_camera_cuts.py`](../core/tests/fixtures/author_camera_cuts.py) | Generates the camera-cut fixtures and evaluated reference data with Blender. |
| [`core/tests/fixtures/author_camera_video.py`](../core/tests/fixtures/author_camera_video.py) | Generates the original camera-video fixtures and reference data with Blender. |
| [`core/tests/fixtures/author_color.py`](../core/tests/fixtures/author_color.py) | Regenerates the packed-texture color fixtures offline. |
| [`core/tests/fixtures/author_depth.py`](../core/tests/fixtures/author_depth.py) | Generate fixtures for depth. |
| [`core/tests/fixtures/author_fixed_clay.py`](../core/tests/fixtures/author_fixed_clay.py) | Camera-less folded-mesh fixture and Blender projection and ray-cast reference. |
| [`core/tests/fixtures/author_fixed_clay_links.py`](../core/tests/fixtures/author_fixed_clay_links.py) | Generate fixtures for fixed clay links. |
| [`core/tests/fixtures/author_fixed_clay_ngon.py`](../core/tests/fixtures/author_fixed_clay_ngon.py) | Generate fixtures for fixed clay ngon. |
| [`core/tests/fixtures/author_glass.py`](../core/tests/fixtures/author_glass.py) | Generate fixtures for glass. |
| [`core/tests/fixtures/author_motion53.py`](../core/tests/fixtures/author_motion53.py) | Generate fixtures for motion53. |
| [`core/tests/fixtures/author_normals.py`](../core/tests/fixtures/author_normals.py) | Generate fixtures for normals. |
| [`core/tests/fixtures/author_object_ids.py`](../core/tests/fixtures/author_object_ids.py) | Generate fixtures for object ids. |
| [`core/tests/fixtures/author_open_poly_45.py`](../core/tests/fixtures/author_open_poly_45.py) | Generate fixtures for open poly 45. |
| [`core/tests/fixtures/author_packed_color.py`](../core/tests/fixtures/author_packed_color.py) | Generate fixtures for packed color. |
| [`core/tests/fixtures/author_round_poly.py`](../core/tests/fixtures/author_round_poly.py) | Generate fixtures for round poly. |
| [`core/tests/fixtures/author_static_beauty.py`](../core/tests/fixtures/author_static_beauty.py) | Generate fixtures for static beauty. |
| [`core/tests/fixtures/author_static_bevel.py`](../core/tests/fixtures/author_static_bevel.py) | Generate fixtures for static bevel. |
| [`core/tests/fixtures/author_static_color.py`](../core/tests/fixtures/author_static_color.py) | Authors, audits and reopens the equivalent Color fixtures and records independent saved scene and material-region values. |
| [`core/tests/fixtures/author_two_segment_bevel.py`](../core/tests/fixtures/author_two_segment_bevel.py) | Generate fixtures for two segment bevel. |
| [`core/tests/fixtures/author_video_bevel.py`](../core/tests/fixtures/author_video_bevel.py) | Generate fixtures for video bevel. |
| [`core/tests/fixtures/author_video_bevel_texture.py`](../core/tests/fixtures/author_video_bevel_texture.py) | Generate fixtures for video bevel texture. |
| [`core/tests/fixtures/author_video_poly.py`](../core/tests/fixtures/author_video_poly.py) | Generate fixtures for video poly. |
| [`core/tests/fixtures/author_video_quad.py`](../core/tests/fixtures/author_video_quad.py) | Generate fixtures for video quad. |
| [`core/tests/fixtures/author_vulkan_blend_depth_winner.py`](../core/tests/fixtures/author_vulkan_blend_depth_winner.py) | Save and reopen opposite-wound triangles at controlled D32 separations. |
| [`core/tests/fixtures/author_vulkan_blend_lit.py`](../core/tests/fixtures/author_vulkan_blend_lit.py) | Authors the static solid and rejection cases and measures saved-camera lighting witnesses. |
| [`core/tests/fixtures/author_vulkan_blend_normals.py`](../core/tests/fixtures/author_vulkan_blend_normals.py) | Author and reopen a moving, mirrored gear across a Blender camera cut. |
| [`core/tests/fixtures/beauty-dark.blend`](../core/tests/fixtures/beauty-dark.blend) | Scene with no contributing authored light. |
| [`core/tests/fixtures/beauty-decode-exhausted.blend`](../core/tests/fixtures/beauty-decode-exhausted.blend) | Saved input for beauty decode exhausted. |
| [`core/tests/fixtures/beauty-indirect.blend`](../core/tests/fixtures/beauty-indirect.blend) | Scene for indirect illumination from emissive geometry. |
| [`core/tests/fixtures/beauty-jpg.blend`](../core/tests/fixtures/beauty-jpg.blend) | Scene with a packed JPEG texture. |
| [`core/tests/fixtures/beauty-png.blend`](../core/tests/fixtures/beauty-png.blend) | Scene with a packed PNG texture. |
| [`core/tests/fixtures/beauty-point.blend`](../core/tests/fixtures/beauty-point.blend) | Scene with a point light. |
| [`core/tests/fixtures/beauty-sun.blend`](../core/tests/fixtures/beauty-sun.blend) | Scene with a sun light. |
| [`core/tests/fixtures/beauty-target-eevee-only.blend`](../core/tests/fixtures/beauty-target-eevee-only.blend) | Checks that Eevee-only shaders are ignored. |
| [`core/tests/fixtures/beauty-target-exact.blend`](../core/tests/fixtures/beauty-target-exact.blend) | Checks priority for an exact Cycles output. |
| [`core/tests/fixtures/beauty-target-fallback.blend`](../core/tests/fixtures/beauty-target-fallback.blend) | Checks fallback to an All-target output. |
| [`core/tests/fixtures/beauty-world-camera.blend`](../core/tests/fixtures/beauty-world-camera.blend) | Camera-only directional gradient fixture. |
| [`core/tests/fixtures/beauty-world-direct.blend`](../core/tests/fixtures/beauty-world-direct.blend) | Directional Background connected directly to World Output. |
| [`core/tests/fixtures/beauty-world-lighting.blend`](../core/tests/fixtures/beauty-world-lighting.blend) | Lamp-free receiver lit by a directional World branch. |
| [`core/tests/fixtures/beauty-world-unsupported.blend`](../core/tests/fixtures/beauty-world-unsupported.blend) | Unsupported World color interpolation fixture. |
| [`core/tests/fixtures/blender45-inspect-oracle.json`](../core/tests/fixtures/blender45-inspect-oracle.json) | Expected results for blender45 inspect. |
| [`core/tests/fixtures/blender45-inspect-zstd.blend`](../core/tests/fixtures/blender45-inspect-zstd.blend) | Saved input for blender45 inspect zstd. |
| [`core/tests/fixtures/blender45-inspect.blend`](../core/tests/fixtures/blender45-inspect.blend) | Saved input for blender45 inspect. |
| [`core/tests/fixtures/blender45-still-oracle.json`](../core/tests/fixtures/blender45-still-oracle.json) | Expected results for blender45 still. |
| [`core/tests/fixtures/blender45-still-zstd.blend`](../core/tests/fixtures/blender45-still-zstd.blend) | Saved input for blender45 still zstd. |
| [`core/tests/fixtures/blender45-still.blend`](../core/tests/fixtures/blender45-still.blend) | Saved input for blender45 still. |
| [`core/tests/fixtures/camera-bezier-oracle.json`](../core/tests/fixtures/camera-bezier-oracle.json) | Blender-evaluated reference samples for the Bézier shot. |
| [`core/tests/fixtures/camera-bezier-shot.blend`](../core/tests/fixtures/camera-bezier-shot.blend) | Perspective camera shot with authored Bézier handles. |
| [`core/tests/fixtures/camera-cuts-oracle.json`](../core/tests/fixtures/camera-cuts-oracle.json) | Blender-evaluated reference samples for the camera cuts. |
| [`core/tests/fixtures/camera-cuts-orthographic.blend`](../core/tests/fixtures/camera-cuts-orthographic.blend) | Variant with an unsupported orthographic camera at a later cut. |
| [`core/tests/fixtures/camera-cuts-three-shot.blend`](../core/tests/fixtures/camera-cuts-three-shot.blend) | Fixed → moving → fixed perspective shots with camera-bound timeline markers. |
| [`core/tests/fixtures/camera-video-backdrop.blend`](../core/tests/fixtures/camera-video-backdrop.blend) | Large backdrop geometry for the clip-wide raster work limit. |
| [`core/tests/fixtures/camera-video-bezier.blend`](../core/tests/fixtures/camera-video-bezier.blend) | Single-camera fixture with a Bézier segment. |
| [`core/tests/fixtures/camera-video-cut.blend`](../core/tests/fixtures/camera-video-cut.blend) | Single camera bound to a saved timeline marker. |
| [`core/tests/fixtures/camera-video-direct.blend`](../core/tests/fixtures/camera-video-direct.blend) | Baseline single-camera direct animation. |
| [`core/tests/fixtures/camera-video-fractional.blend`](../core/tests/fixtures/camera-video-fractional.blend) | Unsupported fractional-frame Constant key. |
| [`core/tests/fixtures/camera-video-lens.blend`](../core/tests/fixtures/camera-video-lens.blend) | Unsupported animated lens property. |
| [`core/tests/fixtures/camera-video-material.blend`](../core/tests/fixtures/camera-video-material.blend) | Unsupported animation on a material ID. |
| [`core/tests/fixtures/camera-video-mesh.blend`](../core/tests/fixtures/camera-video-mesh.blend) | Unsupported mesh-object animation. |
| [`core/tests/fixtures/camera-video-nla.blend`](../core/tests/fixtures/camera-video-nla.blend) | Unsupported camera NLA strip. |
| [`core/tests/fixtures/camera-video-node-color.blend`](../core/tests/fixtures/camera-video-node-color.blend) | Unsupported animated Base Color input. |
| [`core/tests/fixtures/camera-video-oracle.json`](../core/tests/fixtures/camera-video-oracle.json) | Blender-evaluated reference data for the baseline camera. |
| [`core/tests/fixtures/camera-video-packed.blend`](../core/tests/fixtures/camera-video-packed.blend) | Packed texture sampling across video frames. |
| [`core/tests/fixtures/camera-video-parent.blend`](../core/tests/fixtures/camera-video-parent.blend) | Unsupported parented camera. |
| [`core/tests/fixtures/color-reversed.blend`](../core/tests/fixtures/color-reversed.blend) | Same color preview fixture with reversed draw order. |
| [`core/tests/fixtures/color-target-cycles.blend`](../core/tests/fixtures/color-target-cycles.blend) | Color preview fixture saved with Cycles as the render engine. |
| [`core/tests/fixtures/color-target-eevee.blend`](../core/tests/fixtures/color-target-eevee.blend) | Color preview fixture saved with Eevee as the render engine. |
| [`core/tests/fixtures/color-target-workbench.blend`](../core/tests/fixtures/color-target-workbench.blend) | Color preview fixture for generic material output selection. |
| [`core/tests/fixtures/color.blend`](../core/tests/fixtures/color.blend) | Saved color preview scene with packed textures and overlapping geometry. |
| [`core/tests/fixtures/depth-scaled.blend`](../core/tests/fixtures/depth-scaled.blend) | Saved input for depth scaled. |
| [`core/tests/fixtures/first-opaque-glass.blend`](../core/tests/fixtures/first-opaque-glass.blend) | Saved input for first opaque glass. |
| [`core/tests/fixtures/fixed-clay-library.blend`](../core/tests/fixtures/fixed-clay-library.blend) | Saved input for fixed clay library. |
| [`core/tests/fixtures/fixed-clay-linked-collection.blend`](../core/tests/fixtures/fixed-clay-linked-collection.blend) | Saved input for fixed clay linked collection. |
| [`core/tests/fixtures/fixed-clay-linked-object.blend`](../core/tests/fixtures/fixed-clay-linked-object.blend) | Saved input for fixed clay linked object. |
| [`core/tests/fixtures/fixed-clay-ngon-oracle.json`](../core/tests/fixtures/fixed-clay-ngon-oracle.json) | Expected results for fixed clay ngon. |
| [`core/tests/fixtures/fixed-clay-ngon.blend`](../core/tests/fixtures/fixed-clay-ngon.blend) | Saved input for fixed clay ngon. |
| [`core/tests/fixtures/fixed-clay-oracle.json`](../core/tests/fixtures/fixed-clay-oracle.json) | Camera-less folded-mesh fixture and Blender projection and ray-cast reference. |
| [`core/tests/fixtures/fixed-clay.blend`](../core/tests/fixtures/fixed-clay.blend) | Camera-less folded-mesh fixture and Blender projection and ray-cast reference. |
| [`core/tests/fixtures/glb-animation.glb`](../core/tests/fixtures/glb-animation.glb) | Reference GLB and expected samples for independent animation reader coverage. |
| [`core/tests/fixtures/glb-animation.oracle.json`](../core/tests/fixtures/glb-animation.oracle.json) | Reference GLB and expected samples for independent animation reader coverage. |
| [`core/tests/fixtures/glb-assets.glb`](../core/tests/fixtures/glb-assets.glb) | Reference GLB and expected reports for independent asset reader coverage. |
| [`core/tests/fixtures/glb-assets.oracle.json`](../core/tests/fixtures/glb-assets.oracle.json) | Reference GLB and expected reports for independent asset reader coverage. |
| [`core/tests/fixtures/nested.bfs.json`](../core/tests/fixtures/nested.bfs.json) | Small nested scene used to verify native world transforms and animation. |
| [`core/tests/fixtures/normals-winding.blend`](../core/tests/fixtures/normals-winding.blend) | Saved input for normals winding. |
| [`core/tests/fixtures/object-ids.blend`](../core/tests/fixtures/object-ids.blend) | Saved input for object ids. |
| [`core/tests/fixtures/open-poly-45-fixed-zstd.blend`](../core/tests/fixtures/open-poly-45-fixed-zstd.blend) | Saved input for open poly 45 fixed zstd. |
| [`core/tests/fixtures/open-poly-45-oracle.json`](../core/tests/fixtures/open-poly-45-oracle.json) | Expected results for open poly 45. |
| [`core/tests/fixtures/open-poly-45-zstd.blend`](../core/tests/fixtures/open-poly-45-zstd.blend) | Saved input for open poly 45 zstd. |
| [`core/tests/fixtures/open-poly-45.blend`](../core/tests/fixtures/open-poly-45.blend) | Saved input for open poly 45. |
| [`core/tests/fixtures/packed-color-45-zstd.blend`](../core/tests/fixtures/packed-color-45-zstd.blend) | Saved input for packed color 45 zstd. |
| [`core/tests/fixtures/packed-color-45.blend`](../core/tests/fixtures/packed-color-45.blend) | Saved input for packed color 45. |
| [`core/tests/fixtures/packed-color-52.blend`](../core/tests/fixtures/packed-color-52.blend) | Saved input for packed color 52. |
| [`core/tests/fixtures/packed-color-oracle.json`](../core/tests/fixtures/packed-color-oracle.json) | Expected results for packed color. |
| [`core/tests/fixtures/round-poly-clay.blend`](../core/tests/fixtures/round-poly-clay.blend) | Saved input for round poly clay. |
| [`core/tests/fixtures/round-poly-hairpin-a-triangles.blend`](../core/tests/fixtures/round-poly-hairpin-a-triangles.blend) | Saved input for round poly hairpin a triangles. |
| [`core/tests/fixtures/round-poly-hairpin-a.blend`](../core/tests/fixtures/round-poly-hairpin-a.blend) | Saved input for round poly hairpin a. |
| [`core/tests/fixtures/round-poly-hairpin-b-triangles.blend`](../core/tests/fixtures/round-poly-hairpin-b-triangles.blend) | Saved input for round poly hairpin b triangles. |
| [`core/tests/fixtures/round-poly-hairpin-b.blend`](../core/tests/fixtures/round-poly-hairpin-b.blend) | Saved input for round poly hairpin b. |
| [`core/tests/fixtures/round-poly-hairpin-c-triangles.blend`](../core/tests/fixtures/round-poly-hairpin-c-triangles.blend) | Saved input for round poly hairpin c triangles. |
| [`core/tests/fixtures/round-poly-hairpin-c.blend`](../core/tests/fixtures/round-poly-hairpin-c.blend) | Saved input for round poly hairpin c. |
| [`core/tests/fixtures/round-poly-linked.blend`](../core/tests/fixtures/round-poly-linked.blend) | Saved input for round poly linked. |
| [`core/tests/fixtures/round-poly-oracle.json`](../core/tests/fixtures/round-poly-oracle.json) | Expected results for round poly. |
| [`core/tests/fixtures/round-poly-reference.blend`](../core/tests/fixtures/round-poly-reference.blend) | Saved input for round poly reference. |
| [`core/tests/fixtures/round-poly-unsupported.blend`](../core/tests/fixtures/round-poly-unsupported.blend) | Saved input for round poly unsupported. |
| [`core/tests/fixtures/static-beauty-45-emitters.blend`](../core/tests/fixtures/static-beauty-45-emitters.blend) | Saved input for static beauty 45 emitters. |
| [`core/tests/fixtures/static-beauty-45-off.blend`](../core/tests/fixtures/static-beauty-45-off.blend) | Saved input for static beauty 45 off. |
| [`core/tests/fixtures/static-beauty-45-zstd.blend`](../core/tests/fixtures/static-beauty-45-zstd.blend) | Saved input for static beauty 45 zstd. |
| [`core/tests/fixtures/static-beauty-45.blend`](../core/tests/fixtures/static-beauty-45.blend) | Saved input for static beauty 45. |
| [`core/tests/fixtures/static-beauty-52.blend`](../core/tests/fixtures/static-beauty-52.blend) | Saved input for static beauty 52. |
| [`core/tests/fixtures/static-beauty-oracle.json`](../core/tests/fixtures/static-beauty-oracle.json) | Expected results for static beauty. |
| [`core/tests/fixtures/static-bevel-45-zstd.blend`](../core/tests/fixtures/static-bevel-45-zstd.blend) | Saved input for static bevel 45 zstd. |
| [`core/tests/fixtures/static-bevel-45.blend`](../core/tests/fixtures/static-bevel-45.blend) | Saved input for static bevel 45. |
| [`core/tests/fixtures/static-bevel-oracle.json`](../core/tests/fixtures/static-bevel-oracle.json) | Expected results for static bevel. |
| [`core/tests/fixtures/static-color-45-zstd.blend`](../core/tests/fixtures/static-color-45-zstd.blend) | Synthetic Blender 4.5 raw/Zstandard and 5.2 raw Color fixtures with mesh and object material slots. |
| [`core/tests/fixtures/static-color-45.blend`](../core/tests/fixtures/static-color-45.blend) | Synthetic Blender 4.5 raw/Zstandard and 5.2 raw Color fixtures with mesh and object material slots. |
| [`core/tests/fixtures/static-color-52.blend`](../core/tests/fixtures/static-color-52.blend) | Synthetic Blender 4.5 raw/Zstandard and 5.2 raw Color fixtures with mesh and object material slots. |
| [`core/tests/fixtures/static-color-oracle.json`](../core/tests/fixtures/static-color-oracle.json) | Authors, audits and reopens the equivalent Color fixtures and records independent saved scene and material-region values. |
| [`core/tests/fixtures/two-segment-bevel-45-zstd.blend`](../core/tests/fixtures/two-segment-bevel-45-zstd.blend) | Saved input for two segment bevel 45 zstd. |
| [`core/tests/fixtures/two-segment-bevel-45.blend`](../core/tests/fixtures/two-segment-bevel-45.blend) | Saved input for two segment bevel 45. |
| [`core/tests/fixtures/two-segment-bevel-52-zstd.blend`](../core/tests/fixtures/two-segment-bevel-52-zstd.blend) | Saved input for two segment bevel 52 zstd. |
| [`core/tests/fixtures/two-segment-bevel-52.blend`](../core/tests/fixtures/two-segment-bevel-52.blend) | Saved input for two segment bevel 52. |
| [`core/tests/fixtures/two-segment-bevel-oracle.json`](../core/tests/fixtures/two-segment-bevel-oracle.json) | Expected results for two segment bevel. |
| [`core/tests/fixtures/video-bevel-oracle.json`](../core/tests/fixtures/video-bevel-oracle.json) | Expected results for video bevel. |
| [`core/tests/fixtures/video-bevel-textured-oracle.json`](../core/tests/fixtures/video-bevel-textured-oracle.json) | Expected results for video bevel textured. |
| [`core/tests/fixtures/video-bevel-textured.blend`](../core/tests/fixtures/video-bevel-textured.blend) | Saved input for video bevel textured. |
| [`core/tests/fixtures/video-bevel-three.blend`](../core/tests/fixtures/video-bevel-three.blend) | Saved input for video bevel three. |
| [`core/tests/fixtures/video-bevel-unsupported.blend`](../core/tests/fixtures/video-bevel-unsupported.blend) | Saved input for video bevel unsupported. |
| [`core/tests/fixtures/video-folded-quad-oracle.json`](../core/tests/fixtures/video-folded-quad-oracle.json) | Expected results for video folded quad. |
| [`core/tests/fixtures/video-folded-quad.blend`](../core/tests/fixtures/video-folded-quad.blend) | Saved input for video folded quad. |
| [`core/tests/fixtures/video-poly-clip-limit.blend`](../core/tests/fixtures/video-poly-clip-limit.blend) | Saved input for video poly clip limit. |
| [`core/tests/fixtures/video-poly-fixed-clip-limit.blend`](../core/tests/fixtures/video-poly-fixed-clip-limit.blend) | Saved input for video poly fixed clip limit. |
| [`core/tests/fixtures/video-poly-hidden.blend`](../core/tests/fixtures/video-poly-hidden.blend) | Saved input for video poly hidden. |
| [`core/tests/fixtures/video-poly-material.blend`](../core/tests/fixtures/video-poly-material.blend) | Saved input for video poly material. |
| [`core/tests/fixtures/video-poly-oracle.json`](../core/tests/fixtures/video-poly-oracle.json) | Expected results for video poly. |
| [`core/tests/fixtures/video-poly-parented.blend`](../core/tests/fixtures/video-poly-parented.blend) | Saved input for video poly parented. |
| [`core/tests/fixtures/video-poly-raw.blend`](../core/tests/fixtures/video-poly-raw.blend) | Saved input for video poly raw. |
| [`core/tests/fixtures/video-poly-unsupported.blend`](../core/tests/fixtures/video-poly-unsupported.blend) | Saved input for video poly unsupported. |
| [`core/tests/fixtures/video-poly-zstd.blend`](../core/tests/fixtures/video-poly-zstd.blend) | Saved input for video poly zstd. |
| [`core/tests/fixtures/video-poly.md`](../core/tests/fixtures/video-poly.md) | Explain the POLY video fixtures. |

## `core/tests` (continued)

| File | Purpose |
|---|---|
| [`core/tests/test_blend_beauty.py`](../core/tests/test_blend_beauty.py) | Tests native beauty rendering, authored lights, textures and indirect light. |
| [`core/tests/test_blend_beauty_targets.py`](../core/tests/test_blend_beauty_targets.py) | Checks Cycles output selection for materials and World. |
| [`core/tests/test_blend_beauty_world.py`](../core/tests/test_blend_beauty_world.py) | Tests World lighting, camera backgrounds and unsupported branch handling. |
| [`core/tests/test_blend_camera_cuts_basic.py`](../core/tests/test_blend_camera_cuts_basic.py) | Smoke-tests acceptance of a saved camera bound to a timeline marker. |
| [`core/tests/test_blend_color.py`](../core/tests/test_blend_color.py) | Checks saved-frame base colors, packed textures, clipping, and occlusion. |
| [`core/tests/test_blend_depth.py`](../core/tests/test_blend_depth.py) | CLI regression checks: blend depth. |
| [`core/tests/test_blend_finals.py`](../core/tests/test_blend_finals.py) | CLI regression checks: blend finals. |
| [`core/tests/test_blend_first_opaque.py`](../core/tests/test_blend_first_opaque.py) | CLI regression checks: blend first opaque. |
| [`core/tests/test_blend_inspect.py`](../core/tests/test_blend_inspect.py) | Verifies native Blender inventory, compressed/raw parity, and invalid-input handling. |
| [`core/tests/test_blend_normals.py`](../core/tests/test_blend_normals.py) | CLI regression checks: blend normals. |
| [`core/tests/test_blend_object_ids.py`](../core/tests/test_blend_object_ids.py) | CLI regression checks: blend object ids. |
| [`core/tests/test_blend_preview.py`](../core/tests/test_blend_preview.py) | Tests saved-frame Blender clay snapshots, camera options, and geometry handling. |
| [`core/tests/test_blend_round_poly.py`](../core/tests/test_blend_round_poly.py) | CLI regression checks: blend round poly. |
| [`core/tests/test_blend_video.py`](../core/tests/test_blend_video.py) | Tests native MP4, including cut and Bézier frames against Blender references in both modes. |
| [`core/tests/test_blend_video_bevel.py`](../core/tests/test_blend_video_bevel.py) | CLI regression checks: blend video bevel. |
| [`core/tests/test_blend_video_poly.py`](../core/tests/test_blend_video_poly.py) | CLI regression checks: blend video poly. |
| [`core/tests/test_blend_video_preflight.py`](../core/tests/test_blend_video_preflight.py) | CLI regression checks: blend video preflight. |
| [`core/tests/test_blend_video_quad.py`](../core/tests/test_blend_video_quad.py) | CLI regression checks: blend video quad. |
| [`core/tests/test_blender45_data.py`](../core/tests/test_blender45_data.py) | CLI regression checks: blender45 data. |
| [`core/tests/test_blender45_finals.py`](../core/tests/test_blender45_finals.py) | CLI regression checks: blender45 finals. |
| [`core/tests/test_blender45_inspect.py`](../core/tests/test_blender45_inspect.py) | CLI regression checks: blender45 inspect. |
| [`core/tests/test_blender45_open_poly.py`](../core/tests/test_blender45_open_poly.py) | CLI regression checks: blender45 open poly. |
| [`core/tests/test_blender45_still.py`](../core/tests/test_blender45_still.py) | CLI regression checks: blender45 still. |
| [`core/tests/test_blender45_video_geometry.py`](../core/tests/test_blender45_video_geometry.py) | CLI regression checks: blender45 video geometry. |
| [`core/tests/test_blender52_clay.py`](../core/tests/test_blender52_clay.py) | CLI regression checks: blender52 clay. |
| [`core/tests/test_blender52_egl.py`](../core/tests/test_blender52_egl.py) | CLI regression checks: blender52 egl. |
| [`core/tests/test_blender52_moving_finals.py`](../core/tests/test_blender52_moving_finals.py) | CLI regression checks: blender52 moving finals. |
| [`core/tests/test_blender52_moving_passes.py`](../core/tests/test_blender52_moving_passes.py) | CLI regression checks: blender52 moving passes. |
| [`core/tests/test_blender_lts.py`](../core/tests/test_blender_lts.py) | CLI regression checks: blender lts. |
| [`core/tests/test_capabilities.py`](../core/tests/test_capabilities.py) | Checks environment reports with absent dependencies and real software drivers. |
| [`core/tests/test_core.py`](../core/tests/test_core.py) | Runs the compiled program to check winding, topology, transforms, and malformed input. |
| [`core/tests/test_events.py`](../core/tests/test_events.py) | Frame inspection, event-driven contact, trim timing and rejected references. |
| [`core/tests/test_fixed_clay.py`](../core/tests/test_fixed_clay.py) | Tests fixed Clay framing, camera refusal, clipping, and unchanged saved-camera bytes. |
| [`core/tests/test_glb_read.py`](../core/tests/test_glb_read.py) | Native GLB reader tests, including malformed and unsupported input. |
| [`core/tests/test_glb_write.py`](../core/tests/test_glb_write.py) | Native export content, portability, and output safety tests. |
| [`core/tests/test_launcher.py`](../core/tests/test_launcher.py) | Verifies the shell launcher and native CLI without a Python runtime on `PATH`. |
| [`core/tests/test_light_tracks.py`](../core/tests/test_light_tracks.py) | CLI regression checks: light tracks. |
| [`core/tests/test_motion53.py`](../core/tests/test_motion53.py) | CLI regression checks: motion53. |
| [`core/tests/test_night_shift.py`](../core/tests/test_night_shift.py) | Shot retakes, cache checks and independent full-render comparison. |
| [`core/tests/test_packed_color.py`](../core/tests/test_packed_color.py) | CLI regression checks: packed color. |
| [`core/tests/test_preview.py`](../core/tests/test_preview.py) | Native preview tests for clipping, occlusion, encoding and failure handling. |
| [`core/tests/test_project_finals.py`](../core/tests/test_project_finals.py) | Read back motion, cuts and trims; test all-frame admission, job identity and live interruption/resume. |
| [`core/tests/test_project_passes.py`](../core/tests/test_project_passes.py) | Independent binary readback of moving winners, clipped normals, trims, cuts and refusal cleanup. |
| [`core/tests/test_shot_cache.py`](../core/tests/test_shot_cache.py) | CLI regression checks: shot cache. |
| [`core/tests/test_stage.py`](../core/tests/test_stage.py) | Subprocess tests for the native Stage executable, including invalid projects and unsafe asset paths. |
| [`core/tests/test_stage_attach.py`](../core/tests/test_stage_attach.py) | CLI regression checks: stage attach. |
| [`core/tests/test_stage_ik.py`](../core/tests/test_stage_ik.py) | CLI regression checks: stage ik. |
| [`core/tests/test_stage_review.py`](../core/tests/test_stage_review.py) | Synthetic review, contact failures and subtitle clock checks. |
| [`core/tests/test_static_beauty.py`](../core/tests/test_static_beauty.py) | CLI regression checks: static beauty. |
| [`core/tests/test_static_bevel.py`](../core/tests/test_static_bevel.py) | CLI regression checks: static bevel. |
| [`core/tests/test_static_color.py`](../core/tests/test_static_color.py) | Compares cross-version saved material regions with an independent projected ray oracle. |
| [`core/tests/test_texture_decode.py`](../core/tests/test_texture_decode.py) | Builds and runs the standalone texture decoder tests. |
| [`core/tests/test_two_segment_bevel.py`](../core/tests/test_two_segment_bevel.py) | CLI regression checks: two segment bevel. |
| [`core/tests/test_video45.py`](../core/tests/test_video45.py) | CLI regression checks: video45. |
| [`core/tests/test_video45_motion.py`](../core/tests/test_video45_motion.py) | CLI regression checks: video45 motion. |
| [`core/tests/test_vulkan_blend_depth.py`](../core/tests/test_vulkan_blend_depth.py) | Verifies Vulkan `.blend` depth, scene units, cuts, first-opaque visibility, and failure cleanup. |
| [`core/tests/test_vulkan_blend_ids.py`](../core/tests/test_vulkan_blend_ids.py) | Verifies saved Blender Vulkan object IDs, shared meshes, first-opaque winners, trims, and failure cleanup. |
| [`core/tests/test_vulkan_blend_lit.py`](../core/tests/test_vulkan_blend_lit.py) | Checks embedded Vulkan Blender lit readback, shadows, preflight, and failure cleanup. |
| [`core/tests/test_vulkan_blend_normals.py`](../core/tests/test_vulkan_blend_normals.py) | Verifies saved Blender Vulkan signed winding normals, depth winners, motion, cuts, and atomic failure cleanup. |
| [`core/tests/test_vulkan_blend_video.py`](../core/tests/test_vulkan_blend_video.py) | Checks Vulkan `.blend` Clay and Color MP4 motion, trim, timestamps and admission, plus submission failure cleanup including Layout. |
| [`core/tests/test_vulkan_clay.py`](../core/tests/test_vulkan_clay.py) | Checks Vulkan Clay coverage, depth winners, numeric refusal and optional module failures. |
| [`core/tests/test_vulkan_color.py`](../core/tests/test_vulkan_color.py) | Checks saved Vulkan Color PNG materials, packed UVs, occlusion, wait failures, no-clobber and CPU parity. |
| [`core/tests/test_vulkan_finals.py`](../core/tests/test_vulkan_finals.py) | Checks software Vulkan finals admission, EXR readback, resume, and failure handling. |
| [`core/tests/test_vulkan_layout_video.py`](../core/tests/test_vulkan_layout_video.py) | Checks saved and project Vulkan Layout MP4, exact safe-frame RGB, trim and cut clocks, refusals and CPU parity. |
| [`core/tests/test_vulkan_project_depth.py`](../core/tests/test_vulkan_project_depth.py) | Checks Vulkan Stage depth values, coverage, frame clocks, and failure cleanup. |
| [`core/tests/test_vulkan_project_ids.py`](../core/tests/test_vulkan_project_ids.py) | Checks exact Vulkan Stage object IDs, cut/trim stability, work limits and failure cleanup. |
| [`core/tests/test_vulkan_project_normals.py`](../core/tests/test_vulkan_project_normals.py) | Checks signed Vulkan Stage camera normals, exact masks and IDs, shot trims and failure cleanup. |
| [`core/tests/test_vulkan_project_video.py`](../core/tests/test_vulkan_project_video.py) | Checks Vulkan project Clay MP4 motion, cuts, timestamps, work limits and cleanup. |
| [`core/tests/test_vulkan_single.py`](../core/tests/test_vulkan_single.py) | Verifies the standalone Linux Vulkan CLI, lazy loading, pending-work cleanup, and build/checkpoint identity. |
| [`core/tests/texture_decode.c`](../core/tests/texture_decode.c) | C harness for image decoding and allocation limits. |
| [`core/tests/verify_finals.py`](../core/tests/verify_finals.py) | Independently inspect EXR sequences. |
| [`core/tests/vulkan_finals_faults.c`](../core/tests/vulkan_finals_faults.c) | Test shim for Vulkan allocation limits and fence failures. |
| [`core/tests/vulkan_wait_inject.c`](../core/tests/vulkan_wait_inject.c) | Injects wait failures after a real Vulkan submission to verify safe cleanup. |

## `docs`

| File | Purpose |
|---|---|
| [`docs/candidate-package-validation.md`](../docs/candidate-package-validation.md) | Historical native package checks and limitations. |
| [`docs/dynamic-shot-baseline.md`](../docs/dynamic-shot-baseline.md) | Dynamic shot workload and comparison criteria. |
| [`docs/native-migration.md`](../docs/native-migration.md) | Native runtime scope and renderer limits. |
| [`docs/repository-layout.md`](../docs/repository-layout.md) | English file guide. |
| [`docs/repository-layout.zh-CN.md`](../docs/repository-layout.zh-CN.md) | Simplified Chinese file guide. |
| [`docs/test_verify_candidate_linux.py`](../docs/test_verify_candidate_linux.py) | CLI regression checks: verify candidate linux. |
| [`docs/test_verify_candidate_shot.py`](../docs/test_verify_candidate_shot.py) | CLI regression checks: verify candidate shot. |
| [`docs/verify-candidate-linux.py`](../docs/verify-candidate-linux.py) | Check an unpacked Linux candidate in a minimal userland. |
| [`docs/verify-candidate-shot.py`](../docs/verify-candidate-shot.py) | Exercise the candidate on a complete shot. |
| [`docs/vulkan-clay.md`](../docs/vulkan-clay.md) | Build and run experimental Vulkan Clay, Layout MP4, and saved Blender unlit Color previews; explains numeric and mode limits. |
| [`docs/vulkan-finals.md`](../docs/vulkan-finals.md) | Build and test experimental Vulkan project finals; documents sequence limits, resume and software-only verification. |

## `examples/autumn`

| File | Purpose |
|---|---|
| [`examples/autumn/README.md`](../examples/autumn/README.md) | Direct Blender input walkthrough. |

## `examples`

| File | Purpose |
|---|---|
| [`examples/beacon.bf`](../examples/beacon.bf) | Small standalone beacon script that emits mesh JSON. |

## `examples/night-shift`

| File | Purpose |
|---|---|
| [`examples/night-shift/night.bf`](../examples/night-shift/night.bf) | Original Night Shift geometry. |
| [`examples/night-shift/night.bfs.json`](../examples/night-shift/night.bfs.json) | Cameras, animation and event-driven landing. |
| [`examples/night-shift/notes.json`](../examples/night-shift/notes.json) | Chinese action cues and contact check. |

## `examples/room`

| File | Purpose |
|---|---|
| [`examples/room/grid.png`](../examples/room/grid.png) | Small bundled texture used by the room scene. |
| [`examples/room/make_texture.py`](../examples/room/make_texture.py) | Recreates the room texture with Pillow. |
| [`examples/room/room.bf`](../examples/room/room.bf) | Procedural meshes for the demo room, furniture, and walking proxy. |
| [`examples/room/room.bfs.json`](../examples/room/room.bfs.json) | Editable Stage scene using those meshes; adds materials, lights, motion tracks, and two camera views. |

## `pages`

| File | Purpose |
|---|---|
| [`pages/cli.en.md`](../pages/cli.en.md) | English version of the CLI manual. |
| [`pages/index.md`](../pages/index.md) | Simplified Chinese CLI reference, examples, compatibility, and troubleshooting. |
| [`pages/night-shift-retake.md`](../pages/night-shift-retake.md) | Bilingual walkthrough for retaking only the middle shot. |

## `skills/bloodforge`

| File | Purpose |
|---|---|
| [`skills/bloodforge/SKILL.md`](../skills/bloodforge/SKILL.md) | Guides agents through verified binary installation, native command selection, and output checks. |

## `stage`

| File | Purpose |
|---|---|
| [`stage/README.md`](../stage/README.md) | Stage commands, project format, and compatibility limits. |
| [`stage/render-modes-design.md`](../stage/render-modes-design.md) | Design for layout, clay, color, and final modes, including planned control passes and performance targets. |

## `tools`

| File | Purpose |
|---|---|
| [`tools/README.md`](../tools/README.md) | Bilingual guide to frozen-frame GLB and editable Blender handoff. |
| [`tools/blender_handoff.py`](../tools/blender_handoff.py) | Optional companion that bakes a Stage project into an editable `.blend`. |
| [`tools/build_vulkan.py`](../tools/build_vulkan.py) | Builds shaders and native code into one reproducible Linux ELF with a finals build identity. |
| [`tools/check_vulkan.sh`](../tools/check_vulkan.sh) | Verifies the standalone Linux x86-64 Vulkan executable in CI or locally using lavapipe. |

## `tools/tests`

| File | Purpose |
|---|---|
| [`tools/tests/check_blender_handoff.py`](../tools/tests/check_blender_handoff.py) | Runs inside Blender to verify reopened handoffs and retakes. |
| [`tools/tests/test_blender_handoff.py`](../tools/tests/test_blender_handoff.py) | Drives the end-to-end handoff tests with explicit Blender and BloodForge executables. |

## Generated and local-only directories

`bin/` holds the executable and optional module; `out/` holds renders and exports. Keep caches and local assets outside Git. See [Contributing](../CONTRIBUTING.md).

# Experimental Vulkan project finals

This optional Linux source-build feature has been verified only with Mesa llvmpipe software Vulkan. Hardware and release packages have not been qualified.

The default finals renderer is unchanged. The optional Linux build runs the bounded native project integrator as headless Vulkan 1.1 compute. It uses four storage buffers, coherent mapped host/device memory, and manual traversal of the existing host-built BVH; it does not need a window, a graphics queue, or ray-query extensions. The device generates jittered camera rays, two-bounce solid-material transport, and the final sampled escape. At each surface hit it evaluates the point light and traces an any-hit shadow ray from the normal-offset surface to the light. Only opaque geometry closer than the light blocks the contribution. The host prepares the scene and writes the readback as the existing linear float32 EXR.

This renderer accepts **1–64 selected frames** of a native project shot list (`.bfs.json --shots`), up to 256 pixels per side, 64 spp, 4,096 triangles, 512 meshes/materials, and exactly `--depth 2`. The complete interval must also fit `frames × width × height × spp × depth ≤ 67,108,864`, even for a sparse probe or resume. It supports opaque untextured solids with zero or one authored `point` light. It samples mesh transforms, the selected camera and its optics at cuts, and the light's world position and linear color × intensity on the project frame clock. Finite `range`, disk emitters, directional/spot lights, and extra lights are refused, even at zero intensity. Exposure and constant indirect environment are supported, distinct from the fixed visible background. Blender stills/finals and automatic backend selection are not supported. `--threads` is CPU-only, and `--device` is CUDA-only. There is no fallback.

## Build and run

Build the Linux Vulkan executable with Python 3, Blood, Clang, an archiver, Vulkan headers and `glslangValidator`:

```sh
make vulkan   # GLSLANG, VULKAN_CPPFLAGS and VULKAN_EXE are overridable
```

Distribute just `bin/bloodforge`. Compute and its shader are embedded alongside the separate Clay/Color raster renderer. The system loader (`libvulkan.so.1`) and driver/ICD are required only when rendering with Vulkan and are not linked at build time. See the [launch environment and driver trust guidance](vulkan-clay.md#build-and-run).

For an 8 fps project, this selects source frames 2–7 inclusive and writes run indices 0–5. `--end` is exclusive. The interval may cross shot cuts:

```sh
VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/lvp_icd.x86_64.json \
  bin/bloodforge stage finals scene.bfs.json --shots --time .25 --end 1 \
  --width 64 --height 64 --spp 4 --depth 2 --backend vulkan-software -o output
```

`vulkan-software` requires one eligible Vulkan CPU device; `vulkan` requires one eligible discrete or integrated GPU. Only the Mesa llvmpipe software lane has been exercised. The CLI logs the actual device, UUIDs and per-frame completed compute/fence/readback counts, including point shadow rays. The host validates **every selected frame** before opening the Vulkan loader or touching the job directory. A `--probe` traces only first/lower-middle/last (unique) and writes no files. The same device context and fixed-capacity buffers serve the job: each traced frame rebuilds and uploads its current triangles, BVH, materials and light, and completes readback before the next frame can reuse those buffers.

To resume, rerun with the same input, trim, settings and output directory plus `--resume`. `job.txt` binds the backend and renderer to the actual Vulkan device/driver and the embedded build identity. Resume validates all expected retained EXRs before rendering any missing frames and never replaces completed files. A failed dispatch publishes no EXR for that frame; previously published frames and the matching checkpoint remain usable. This is process-interruption recovery, not a guarantee of power-loss durability.

The build hashes the Blood and native inputs (including model preparation, transitive native headers and shaders), tool versions, and the linked ELF built with a zeroed revision. This captures compiler, linker, standard library and SDK effects on generated code. Generated build paths are normalized so separate clean builds from the same revision with the same toolchain, SDK, target and flags can produce identical bytes. An incompatible build, including a changed toolchain or legacy sidecar-module identity, is refused before any frame is published on resume. There is no cross-toolchain, cross-device, or cross-distribution reproducibility promise.

## Developer checks

Use the [single-executable checks](vulkan-clay.md#build-and-run) for embedding, lazy loading and quarantined fence observations. Point `BLOODFORGE_TEST_VULKAN_SINGLE_REBUILD` at a clean same-toolchain build from another source/output directory to compare ELF bytes and resume a missing frame. Build again with `-DBF_VKF_TILE_ROWS=9` in `VULKAN_CPPFLAGS` and another `VULKAN_EXE`; set `BLOODFORGE_TEST_VULKAN_SINGLE_RETILE` to that binary to prove equal pixels but incompatible checkpoints. `BLOODFORGE_TEST_VULKAN_SINGLE_LEGACY` points at the frozen pre-embedding CLI with its original adjacent finals module. For additional mismatch controls, `BLOODFORGE_TEST_VULKAN_SINGLE_PREPARATION` points at an otherwise identical build whose `project_final_camera` changes the fixed camera background, and `BLOODFORGE_TEST_VULKAN_SINGLE_TOOLCHAIN` points at a build with a changed toolchain.

`BLOODFORGE_TEST_VULKAN_ICD` opts `test_vulkan_finals` into software Vulkan. Set `BLOODFORGE_CORE` to the absolute test binary and `BLOODFORGE_TEST_VULKAN_LAYOUT=embedded` for the single-file build. The tests run the CLI with an empty tool path and decode EXR independently. Set `BLOODFORGE_TEST_B3SUM` to the absolute `b3sum` executable if it is not on the test runner's PATH. Use `VK_INSTANCE_LAYERS=VK_LAYER_KHRONOS_validation` if available.

- For the embedded build, set `BLOODFORGE_TEST_REAL_VULKAN_LOADER` to the absolute system loader path. The suite builds a test-only loader proxy that forwards the real Vulkan proc tables except for the two fault hooks. For the legacy CLI/module pair, compile `core/tests/vulkan_finals_faults.c` as an independent shared object (`-shared -fPIC`, the Vulkan header include path, and `-ldl`) and set `BLOODFORGE_TEST_VULKAN_FAULT_SO` to that file. Both exercise admission limits and early and late timeout/device-loss responses; the latter inject return status **after** real fence completion, not a real hang or device loss. The separate pending-work tests keep a real fence unsignaled to check safe teardown.

- For the legacy lane, compile a second module with `-DBF_VKF_TILE_ROWS=9` in `VULKAN_CPPFLAGS` and a different `VULKAN_OUT`; point `BLOODFORGE_TEST_VULKAN_RETILE_SO` at it. The 65×67 test requires identical rows, but refuses a cross-module resume.
- Set `BLOODFORGE_TEST_VULKAN_UNLIT_CORE` to the frozen unlit CLI with its original adjacent module to check module compatibility, checkpoint rejection after a module change, and frozen CPU output.
- To check oracle sensitivity, rebuild only a private module copy changing the `transport` test from `!trace(r,false,h,invalid)` to `bounce!=0 || !trace(r,false,h,invalid)`. The behind-camera absorber must stop working and the secondary-blocker test must fail even though primary Vulkan tracing still runs.
- The point-light oracle compares decoded float RGB to an analytic receiver and the CPU backend. It places an opaque blocker between the receiver and light, then moves the light or puts the blocker beyond it. Removing the `trace` call in `point_direct` (but retaining the shadow counter) must fail the blocked receiver check.
- The sequence tests compare offset-trim scanlines across two cuts with independently checked moving landmarks, verify a real stopped job excludes a competing resume, then force `SIGKILL`. They validate the retained prefix, require unchanged inode/mtime/ctime and file digests on resume, and compare every EXR and checkpoint with an uninterrupted run.

```sh
PYTHONPATH=core/tests python3 -m unittest -v test_vulkan_finals
```

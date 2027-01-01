# Experimental Vulkan project finals (single-frame slice)

This optional Linux source-build feature has been verified only with Mesa llvmpipe software Vulkan. Hardware and release packages have not been qualified.

The default finals renderer is unchanged. The optional Linux module runs the unlit native project integrator as headless Vulkan 1.1 compute. It uses four storage buffers, coherent mapped host/device memory, and manual traversal of the existing host-built BVH; it does not need a window, a graphics queue, or ray-query extensions. The device generates jittered camera rays and two-bounce solid-material transport, including the final sampled escape. The host only prepares the scene and writes the readback as the existing linear float32 EXR.

This slice accepts **one selected project frame** (`.bfs.json --shots`), up to 256 pixels per side, 64 spp, 4,096 triangles, 512 meshes/materials, and exactly `--depth 2`. Only opaque solids with no textures or authored lights are admitted. Exposure and constant indirect environment are supported, distinct from the fixed visible background. Blender stills/finals, multi-frame jobs and automatic backend selection are not supported by this module. `--threads` is CPU-only, and `--device` is CUDA-only. There is no fallback.

## Build and run

Build the standalone core normally; separately build the optional adjacent module with a C compiler, Vulkan headers/loader, and `glslangValidator`:

```sh
make core
make vulkan-finals-module   # GLSLANG, VULKAN_CPPFLAGS, VULKAN_LIBS and VULKAN_OUT are overridable
```

Place `bloodforge-vulkan-finals-v1.so` alongside the actual CLI executable (not in the job directory); replace it by rename, not by editing a live module in place. The core alone does not link Vulkan. This is separate from the Vulkan Clay module.

For an 8 fps project, `.125` selects one frame from the start. Substitute the appropriate one-frame interval for other clocks:

```sh
VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/lvp_icd.x86_64.json \
  bin/bloodforge stage finals scene.bfs.json --shots --end .125 \
  --width 64 --height 64 --spp 4 --depth 2 --backend vulkan-software -o output
```

`vulkan-software` requires one eligible Vulkan CPU device; `vulkan` requires one eligible discrete or integrated GPU. Only the Mesa llvmpipe software lane has been exercised. The CLI logs the actual device and UUIDs and completed compute/fence/readback counts. A probe dispatches without creating an output directory. Resume requires the same backend and renderer, compatible Vulkan device/driver identity, and the same module bytes. No EXR is published on a failed dispatch; with the same settings and module, a checkpoint left by a failed dispatch can be resumed. This is not a cross-device float or checkpoint compatibility promise.

## Developer checks

`BLOODFORGE_TEST_VULKAN_ICD` opts `test_vulkan_finals` into software Vulkan. Set `BLOODFORGE_CORE` to the absolute test binary. The tests run the CLI with an empty tool path and decode EXR independently. Set `BLOODFORGE_TEST_B3SUM` to the absolute `b3sum` executable if it is not on the test runner's PATH. Use `VK_INSTANCE_LAYERS=VK_LAYER_KHRONOS_validation` if available. Optional controls:

- Compile a second module with `-DBF_VKF_TILE_ROWS=9` in `VULKAN_CPPFLAGS` and a different `VULKAN_OUT`; point `BLOODFORGE_TEST_VULKAN_RETILE_SO` at it. The 65×67 test requires identical rows, but refuses a cross-module resume.
- Compile `core/tests/vulkan_finals_faults.c` as an independent shared object (`-shared -fPIC`, the Vulkan header include path, and `-ldl`). Point `BLOODFORGE_TEST_VULKAN_FAULT_SO` at it to exercise admission limits and explicit timeout/device-loss responses after a real dispatch. The latter cases inject the fence return status; they do not assert that the software driver really hung or lost a device.
- To check oracle sensitivity, rebuild only a private module copy changing the `transport` test from `!trace(r,false,h,invalid)` to `bounce!=0 || !trace(r,false,h,invalid)`. The behind-camera absorber must stop working and the secondary-blocker test must fail even though primary Vulkan tracing still runs.

```sh
PYTHONPATH=core/tests python3 -m unittest -v test_vulkan_finals
```

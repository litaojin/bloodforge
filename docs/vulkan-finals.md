# Experimental Vulkan finals / 实验性 Vulkan 终稿

This optional Linux source-build feature has been verified only with Mesa llvmpipe software Vulkan. Hardware and release packages have not been qualified.

The default finals renderer is unchanged. The optional Linux module runs the bounded native project integrator as headless Vulkan 1.1 compute. It uses four storage buffers, coherent mapped host/device memory, and manual traversal of the existing host-built BVH; it does not need a window, a graphics queue, or ray-query extensions. The device generates jittered camera rays, runs two-bounce transport and the final sampled escape, and evaluates direct lighting and any-hit shadow rays. Point shadows stop at the light; directional shadows have no distance limit and use the same normal-offset origin. The host prepares the scene and writes the readback as the existing linear float32 EXR.

The project route accepts **1–64 selected frames** of a native project shot list (`.bfs.json --shots`), up to 256 pixels per side, 64 spp, 4,096 triangles, 512 meshes/materials, and exactly `--depth 2`. The complete interval must also fit `frames × width × height × spp × depth ≤ 67,108,864`, even for a sparse probe or resume. Opaque solid and base-color-textured materials support up to one authored `point` and one authored `directional` light, separately or together. Each light uses linear color × intensity and contributes independently at each hit: inverse-square point lighting traces only to the light; directional lighting follows the evaluated local +Z axis (toward the light) without position or distance falloff and traces beyond the camera's far plane. The mixed variants still use four storage buffers; the scene buffer adds a 32-byte directional record and the shader may trace up to two shadow rays per hit. Mesh transforms, the active camera and its optics at cuts, and light transforms and radiance use the existing project frame clock. Finite `range`, disk emitters, spot lights, and extra lights are refused even at zero intensity. Exposure and constant indirect environment are supported, distinct from the fixed visible background. Automatic backend selection remains unsupported. `--threads` is CPU-only, and `--device` is CUDA-only. There is no fallback.

**工程点光与方向光。** 不透明纯色或基础色纹理工程均可各用一盏 `point` 点光和一盏 `directional` 方向光，可单独使用或叠加。沿用工程帧时钟采样含父级变换的灯光位置、朝向及线性色乘强度。点光按距离平方反比衰减，阴影射线到光源为止；方向光使用求值后的局部 +Z 轴（指向光源），没有距离衰减，阴影射线不受灯光位置或摄影机远裁剪面限制。两盏灯在命中点独立追踪阴影并累加线性贡献。混合光照仍使用四个存储缓冲区，场景缓冲区增加 32 字节的方向光记录，每次命中最多追踪两条阴影射线。不支持有限 `range`、圆盘、聚光或额外灯光，即使其强度为零；不回退至 CPU，也不自动选择后端。

**Project textures / 工程纹理.** Use the CPU route's existing project-relative `textures` declarations (sRGB PNG/JPEG), material `texture` and linear `base_color` tint, and mesh `uv_axes` (`xy`, `xz`, or `yz`). No new texture types or Blender texture admission. The host decodes source bytes once, packs top-first RGB8 texels and the sRGB-to-linear lookup table, and uploads them at module open. The compute shader interpolates face-corner UVs at each hit, wraps both axes, flips V once, and filters four half-texel-centered samples in linear light before multiplying the tint. Both direct and indirect transport use the result. A job may declare up to 256 images and **1,048,576 decoded texels total**, including unused declarations. Unsupported input, decode failures, atlas overflow, a module without the texture extension, and insufficient device storage/allocation limits fail before job access.

采用 CPU 路径已有的工程相对路径 `textures` 声明（sRGB PNG/JPEG）、材质 `texture` 与线性 `base_color` 色调，以及网格 `uv_axes`（`xy`、`xz` 或 `yz`）。未增加纹理类型，也未扩大 Blender 纹理准入。主机解码源字节一次，将从顶部开始的 RGB8 纹素与 sRGB 转线性查找表随模块初始化上传。计算着色器在每次命中时插值面角 UV，重复寻址且只翻转一次 V，在半纹素中心约定下以线性光双线性过滤，再乘以材质色调；直接和间接光传输均使用该结果。每个任务最多声明 256 张图像、共 **1,048,576 个解码纹素**（包括未引用的声明）。不支持的输入、解码失败、图集超限、缺少所需扩展的模块或设备存储／分配限制不足，均在访问任务目录前报错。

## Build and run

Build the standalone core normally; separately build the optional adjacent module with a C compiler, Vulkan headers/loader, and `glslangValidator`:

```sh
make core
make vulkan-finals-module   # GLSLANG, VULKAN_CPPFLAGS, VULKAN_LIBS and VULKAN_OUT are overridable
```

Place `bloodforge-vulkan-finals-v1.so` alongside the actual CLI executable (not in the job directory); replace it by rename, not by editing a live module in place. The core alone does not link Vulkan. This is separate from the Vulkan Clay module.

For an 8 fps project, this selects source frames 2–7 inclusive and writes run indices 0–5. `--end` is exclusive. The interval may cross shot cuts:

```sh
VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/lvp_icd.x86_64.json \
  bin/bloodforge stage finals scene.bfs.json --shots --time .25 --end 1 \
  --width 64 --height 64 --spp 4 --depth 2 --backend vulkan-software -o output
```

`vulkan-software` requires one eligible Vulkan CPU device; `vulkan` requires one eligible discrete or integrated GPU. Only the Mesa llvmpipe software lane has been exercised. The CLI logs the actual device, UUIDs and per-frame completed compute/fence/readback counts, including shadow rays. The host validates **every selected frame** before opening the module or touching the job directory. A `--probe` traces only first/lower-middle/last (unique) and writes no files. The same device context and fixed-capacity buffers serve the job: each traced frame rebuilds and uploads its current triangles, BVH, materials and light, and completes readback before the next frame can reuse those buffers.

To resume, rerun with the same input, trim, settings and output directory plus `--resume`. `job.txt` binds the backend and renderer to the actual Vulkan device/driver revision and loaded module bytes. Textured and directional project jobs additionally bind the exact CLI executable bytes; the textured source fingerprint covers the exact image bytes used for decoding, sorted by declaration name. Directional-plus-texture jobs have their own pipeline and renderer identity and require the combined module extension: separate texture and directional exports in an older module are not enough. Missing extensions fail before device initialization or opening the job. A module with different bytes changes the checkpoint identity even for unlit jobs. Resume validates all expected retained EXRs before rendering any missing frames, and never replaces completed files. A failed dispatch publishes no EXR for that frame; previously published frames and the matching checkpoint remain usable. This is process-interruption recovery, not a guarantee of power-loss durability or cross-device checkpoint compatibility.

Mixed jobs use `*-stage-mixed-1` or `*-stage-mixed-texture-1`, both with the same executable binding as directional jobs. Each requires its own matching module open/render pair; older modules that support the lights individually refuse mixed jobs before device initialization or job access. The single-light pipeline code, module entry points and renderer policy names are unchanged. Rebuilding the module changes its byte fingerprint; even jobs on old policies do not resume across that change. Rebuilding the CLI alone also changes the identity of jobs that bind its bytes.

续渲时须保持输入、区间、参数和输出目录不变，并添加 `--resume`。工程纹理、方向光及混合光照任务额外绑定实际 CLI 可执行文件字节；纹理任务源指纹按声明名称排序，纳入实际用于解码的图像字节。混合光照纯色和纹理任务分别采用 `*-stage-mixed-1` 与 `*-stage-mixed-texture-1`，各自要求模块提供相应的初始化和渲染入口；仅支持单灯的旧模块会在初始化设备或访问任务之前拒绝。单灯管线代码、模块入口和渲染策略名不变，但模块字节或设备／驱动变化仍会拒绝续渲；仅重建 CLI 也会改变绑定其字节的任务标识。失败帧不发布 EXR，已完成帧保持不变。

## Saved Blender finals sequences / Blender 保存文件序列终稿

Select **1–64 frames** on the saved `.blend` clock (`--time` is frame-aligned and relative to the saved range start; `--end` is exclusive). Saved cuts choose the active static perspective camera at each frame, including its pose, focal length, lens shift and clipping planes. This route accepts local Blender 5.2 raw or Zstandard saves, static unparented base meshes and the unchanged [Vulkan Beauty shading subset](vulkan-beauty.md): opaque, untextured, isotropic materials; no visible lights; no World or supported constant World branches with default ray visibility. Camera and mesh animation, modifiers (including Bevel), shape keys, curves, holdouts and other evaluated geometry remain unsupported. Limits: 1–4,096 triangles, at most 512 materials, 256 pixels per side, 1–64 spp and exactly **`--depth 2`**. The full interval must satisfy `frames × width × height × spp × depth ≤ 67,108,864`. Do not pass `--camera`, `--exposure`, `--threads`, `--device` or `--shots`.

沿用 `.blend` 保存时钟选择 **1–64 帧**（`--time` 相对于保存帧范围的起点且必须对齐帧，`--end` 不包含终点）。每帧按保存的切镜选择静态透视摄影机，并使用其位姿、焦距、镜头偏移和裁剪平面。支持本地 Blender 5.2 原始或 Zstandard 保存文件、无父级的静态基础网格，以及未扩大的 [Vulkan Beauty 着色子集](vulkan-beauty.md)：不透明、无纹理、各向同性材质；无可渲染灯光；无 World，或使用默认射线可见性的受支持常量 World 分支。仍不支持摄影机或网格动画、修改器（包括 Bevel）、形态键、曲线、遮罩及其他需求值的几何。限制为 1–4,096 个三角形、最多 512 个材质、每边最多 256 像素、每像素 1–64 个样本，且必须指定 **`--depth 2`**。整个区间须满足 `帧数 × 宽 × 高 × 每像素样本数 × 深度 ≤ 67,108,864`。不要传入 `--camera`、`--exposure`、`--threads`、`--device` 或 `--shots`。

```sh
VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/lvp_icd.x86_64.json \
  bin/bloodforge stage finals core/tests/fixtures/beauty-indirect.blend \
  --end .125 --width 97 --height 65 --spp 32 --depth 2 --backend vulkan-software -o output
```

This writes `frame-000000.exr` through `frame-000002.exr` as linear float32 RGB (Rec.709 primaries, D65), with no Beauty tone mapping, display transfer or exposure adjustment. Each file carries its clip-relative index, absolute saved-frame number, job fingerprint and scanline digest. The CPU validates the whole interval before opening Vulkan or touching the destination, even for `--probe` (first/lower-middle/last only, no output) or `--resume`. Resume requires identical source bytes (raw and Zstandard are different jobs even when their pixels match), effective settings, renderer, module and device/driver. Matching old single-frame jobs remain resumable. No CPU fallback; a failed frame publishes no partial EXR and leaves completed frames intact. Mesa llvmpipe is the only verified backend lane; process interruption is not a power-loss guarantee.

该示例输出 `frame-000000.exr` 至 `frame-000002.exr`，均为线性 float32 RGB（Rec.709 原色、D65），不应用 Beauty 的色调映射、显示传递函数或曝光调整。每个文件记录片段内索引、绝对保存帧号、任务指纹及扫描行摘要。CPU 在打开 Vulkan 或访问目标目录之前检查整个区间；`--probe`（只追踪首帧、偏前的中间帧和尾帧，不写文件）与 `--resume` 也不例外。续渲要求源文件字节（原始与 Zstandard 保存即使像素相同也是不同任务）、有效设置、渲染器、模块及设备／驱动均一致。匹配的旧单帧任务仍可续渲。失败的帧不发布不完整的 EXR，不改写已完成帧，也不回退至 CPU。仅在 Mesa llvmpipe 上验证；进程中断恢复不等同于断电恢复保证。

## Developer checks

`BLOODFORGE_TEST_VULKAN_ICD` opts `test_vulkan_finals` and `test_vulkan_blend_finals` into software Vulkan. Set `BLOODFORGE_CORE` to the absolute test binary. The tests run the CLI with an empty tool path and decode EXR independently. For the saved cut/optics control, set `BLENDER52_LTS` to Blender 5.2.6. The raw/Zstandard parity control also uses `zstd` if available on the test runner's PATH. Set `BLOODFORGE_TEST_B3SUM` to the absolute `b3sum` executable if it is not on the test runner's PATH. Use `VK_INSTANCE_LAYERS=VK_LAYER_KHRONOS_validation` if available. Optional controls:

- Compile a second module with `-DBF_VKF_TILE_ROWS=9` in `VULKAN_CPPFLAGS` and a different `VULKAN_OUT`; point `BLOODFORGE_TEST_VULKAN_RETILE_SO` at it. The 65×67 test requires identical rows, but refuses a cross-module resume.
- Compile `core/tests/vulkan_finals_faults.c` as an independent shared object (`-shared -fPIC`, the Vulkan header include path, and `-ldl`). Point `BLOODFORGE_TEST_VULKAN_FAULT_SO` at it to exercise admission limits and early and late timeout/device-loss responses. These inject the return status after a real fence completes; they do not assert that the software driver actually hung or lost a device.
- Set `BLOODFORGE_TEST_VULKAN_UNLIT_CORE` to the frozen unlit CLI with its original adjacent module to check module compatibility, checkpoint rejection after a module change, and frozen CPU output.
- Set `BLOODFORGE_TEST_VULKAN_BLEND_SINGLE_CORE` to the frozen one-frame Blender Vulkan CLI with its identical adjacent module to check old checkpoint and EXR compatibility. The fence interposer also lets the Blender sequence test stop a live job during frame two, check the job lock, kill it with `SIGKILL`, and verify the resumed suffix against an uninterrupted run.
- To check oracle sensitivity, rebuild only a private module copy changing the `transport` test from `!trace(r,false,h,invalid)` to `bounce!=0 || !trace(r,false,h,invalid)`. The behind-camera absorber must stop working and the secondary-blocker test must fail even though primary Vulkan tracing still runs.
- The point-light oracle compares decoded float RGB to an analytic receiver and the CPU backend. It places an opaque blocker between the receiver and light, then moves the light or puts the blocker beyond it. Removing the `trace` call in `point_direct` (but retaining the shadow counter) must fail the blocked receiver check.
- The directional oracle checks HDR, parent rotation and animated radiance on a nonzero trim, with near and distant off-camera blockers and sparse resume. Set `BLOODFORGE_TEST_VULKAN_PREDIRECTIONAL_CORE` to the frozen pre-directional CLI to test explicit refusal with its adjacent module. The fence interposer also exercises directional failure and replay.
- Project texture checks use an independent jittered-ray, UV, sRGB and BRDF oracle on a non-symmetric 3×2 PNG with HDR point radiance; a separate JPEG/no-light case checks indirect shading and a nonzero atlas offset. They also check atlas exact-fit/overflow, byte changes to assets and ELF files, and resume after an injected late failure. Set `BLOODFORGE_TEST_VULKAN_PRETEXTURE_CORE` to the frozen pre-texture CLI to check older module refusal.
- The combined oracle checks tinted PNG UVs, HDR, animated direction and an off-camera blocker, plus JPEG indirect lighting at a nonzero atlas offset and sparse resume. Set `BLOODFORGE_TEST_VULKAN_PRECOMBINED_CORE` to the frozen pre-combined CLI with its original adjacent module to test early refusal and compare legacy EXR and ABI behavior. / 组合测试验证 PNG 纹理 UV、线性色调、HDR、动画方向和画外遮挡，并检查 JPEG 图集非首项的间接光与缺帧续渲。设置此变量指向组合功能加入前的 CLI（旁置其原模块），可检验提前拒绝及原有 EXR 和 ABI 行为。
- The mixed oracle separates each light's HDR contribution for solids and tinted PNGs, with blockers before the point light, beyond it, and beyond the camera for the directional light. The fault interposer checks the extra 32 bytes at the atlas storage-range boundary. Set `BLOODFORGE_TEST_VULKAN_PREMIXED_CORE` to the frozen pre-mixed CLI with its original adjacent module to check early refusal, legacy bytes and resume. / 混合光照测试分别验证纯色和 PNG 纹理上两盏灯的 HDR 贡献，分别在点光之前、点光之后及摄影机远裁剪面之外放置遮挡物。故障注入检查图集存储范围边界新增的 32 字节。此变量指向混合功能加入前的 CLI（旁置原模块），用于验证提前拒绝、旧输出字节及续渲。
- The sequence tests compare offset-trim scanlines across two cuts with independently checked moving landmarks, verify a real stopped job excludes a competing resume, then force `SIGKILL`. They validate the retained prefix, require unchanged inode/mtime/ctime and file digests on resume, and compare every EXR and checkpoint with an uninterrupted run.

```sh
PYTHONPATH=core/tests python3 -m unittest -v test_vulkan_finals test_vulkan_blend_finals
```

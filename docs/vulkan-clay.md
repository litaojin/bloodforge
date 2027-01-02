# Experimental Vulkan Clay, Layout, unlit Color, Stage depth, IDs and camera normals (Linux source builds)

`bloodforge stage snapshot ... --clay` uses the CPU by default. Add `--backend vulkan` to request a discrete or integrated Vulkan GPU, or `--backend vulkan-software` to request a Vulkan CPU device explicitly. Neither mode falls back. For `.blend`, the existing saved-frame camera options, including the camera-less `--fixed-camera` route, still apply. For `.bfs.json`, `--camera NAME` is required and `--time` samples the project's hierarchy and tracks in seconds, not its shot list. An ordinary CPU build needs no Vulkan headers, shader compiler, loader or driver.

## Build and run

From the checkout root, `make vulkan` builds **one** `bin/bloodforge` with Vulkan raster and [finals compute](vulkan-finals.md) embedded. Copy just the executable. `VULKAN_EXE=/absolute/output/bloodforge` keeps the optional build separate from `make core` and `make test`, which build the ordinary CLI. The opt-in build uses Python, Blood, a C compiler, Khronos Vulkan headers and `glslangValidator`; use `GLSLANG=/path/to/glslangValidator` and `VULKAN_CPPFLAGS=-I/path/to/include` for a job-local SDK. The GLSL sources are compiled offline to embedded SPIR-V. No Vulkan library is required to link or to run CPU commands. On explicit Vulkan rendering only, the CLI opens the system `libvulkan.so.1` and uses the device driver/ICD; neither is distributed with BloodForge. It does not load or extract a BloodForge module or read a shader file at runtime. FFmpeg is still needed for MP4.

This is a Linux source-build feature tested on x86-64 with Mesa llvmpipe, not a hardware or multi-platform release qualification. The older `vulkan-module` and `vulkan-finals-module` targets are retained for developer comparison and legacy ABI tests, not required for the embedded build.

**Launch trust.** A single file does not make the system graphics stack self-contained or sandboxed. The ELF loader can use `LD_LIBRARY_PATH`, `LD_PRELOAD` and `LD_AUDIT`. On explicit Vulkan requests the host Vulkan loader can also select native code through `VK_DRIVER_FILES` (or `VK_ICD_FILENAMES` on older loaders), `VK_ADD_DRIVER_FILES`, layer overrides such as `VK_LAYER_PATH`, and the system/user ICD and implicit-layer searches. Launch from a trusted environment and use only trusted loaders, ICD manifests, drivers and layers. For controlled service launches, set a known `HOME`/XDG configuration and build a small allowlisted environment **before** exec; do not copy arbitrary caller-provided overrides. An explicit ICD manifest is useful for reproducible tests, not a sandbox. When allowing MP4, use a trusted `PATH` for FFmpeg too.

```sh
./bloodforge stage snapshot core/tests/fixtures/blender45-still.blend \
  --clay --backend vulkan -o hardware.png
./bloodforge stage snapshot examples/room/room.bfs.json \
  --clay --camera Wide --time 1.5 --backend vulkan-software -o room.png
./bloodforge stage video core/tests/fixtures/camera-cuts-three-shot.blend \
  --clay --backend vulkan-software --time .5 --end 2.25 --width 160 --height 96 --timings -o cuts.mp4
./bloodforge stage video examples/room/room.bfs.json \
  --clay --camera Follow --backend vulkan-software --end .5 --timings -o room.mp4
```

A successful run prints the output path and identifies the selected device and hardware/software mode on stderr. The embedded CLI diagnoses a missing system loader or entry point separately from instance/ICD initialization failure and unsuitable devices. None of these errors or a render failure publishes a PNG. Existing no-clobber output rules apply. Device selection takes the first eligible enumerated device; there is no device selector in this slice.

Run the packaging and rendering tests against the embedded executable. Use the trusted system paths for your distribution; this example is for x86-64 Mesa on Ubuntu. The test-only loader shim inserts an unsignaled event into the actual affected command buffer, verifies `vkGetFenceStatus == VK_NOT_READY` before both injected failures and at immediate exit, and checks for teardown attempts and partial output. It does not simulate a real device loss. This is a software correctness test, not hardware acceptance.

```sh
icd=/usr/share/vulkan/icd.d/lvp_icd.x86_64.json
BLOODFORGE_CORE="$PWD/bin/bloodforge" BLOODFORGE_TEST_VULKAN_LAYOUT=embedded \
BLOODFORGE_TEST_VULKAN_SINGLE_ICD="$icd" BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD="$icd" \
BLOODFORGE_TEST_VULKAN_ICD="$icd" \
BLOODFORGE_TEST_REAL_VULKAN_LOADER=/usr/lib/x86_64-linux-gnu/libvulkan.so.1 \
python3 -m unittest discover -s core/tests -p 'test_vulkan_*.py' -v
```

The route-specific suites share their pixel, clock and admission checks. Use `BLOODFORGE_TEST_VULKAN_LAYOUT=embedded` for the single executable; leave it unset (or set `legacy`) for the ordinary CLI and the developer-only adjacent modules. Missing-module/ABI checks, old renderer IDs and direct-symbol preload faults are for the legacy layout. The embedded full suite needs SDK headers for the shim (pass `VULKAN_CPPFLAGS` for a job-local SDK), `strace`/`readelf` for lazy loading, and a working sandbox for the no-loader test. FFmpeg with `libx264` is needed to encode; the tests use FFprobe to independently verify timestamps and FFmpeg to decode. Set `BLENDER45_LTS`, `BLENDER52_LTS` and `BLENDER53` to the corresponding authoring executables to exercise the generated raw/Zstandard Blender animation fixtures. Blender is not a runtime dependency.

Run the loader-unavailable control as a non-root user. It defaults to `bwrap` with private namespaces. GitHub CI sets `BLOODFORGE_TEST_NO_LOADER_SANDBOX=docker` because hosted Ubuntu can deny Bubblewrap's UID map setup; use the same setting locally with access to a local Docker daemon. Both use a read-only minimal root with the host ELF dependencies, the exact executable and fixture, and one writable output directory. Docker imports the staged root directly (no image pull) and runs without external network access. An unavailable selected sandbox fails the embedded gate.

BloodForge still prepares and tessellates geometry, clips and projects triangles, and computes flat Clay shades on the host. Vulkan rasterizes the triangle list into an offscreen RGBA8 color image with D32 reverse depth, then transfers completed pixels to a host-visible buffer. BloodForge writes RGB8 PNGs or streams RGB8 frames to FFmpeg. There is no window, surface, graphics API translation, or CPU raster fallback. Software and hardware Vulkan can differ from CPU Clay at subpixel edges and nearly equal depths.

CPU and Vulkan Clay use the same 150,000,000-sample per-frame raster work limit: small triangles are charged by bounding-box area and larger ones by conservative screen-space scanline spans, with a minimum charge of one per row. Vulkan computes these charges without evaluating CPU pixel coverage, depth tests or colors. Separately, the Vulkan module submits one contiguous vertex buffer, capped at 1,000,000 triangles after clipping (48 MB of vertex data per copy, plus up to 24 MB of temporary host depths when rescaling is needed). Scenes within the CPU work limit can still exceed this vertex storage cap; use CPU Clay for those scenes.

If the camera clip range risks D32 underflow, BloodForge scales all submitted reciprocal depths by one power of two before converting to binary32. The common scale preserves affine depth interpolation and ordering before binary32 rounding, without adding a bias or clamping small depths. If even the largest such scale that keeps the nearest submitted vertex at or below `1` leaves any submitted vertex below `2^-126` (the smallest normal D32 depth), the still or clip fails before publishing. CPU Clay remains available for these scenes; Vulkan does not cover the full CPU Clay numeric range.

## Saved Blender unlit Color PNG

```sh
./bin/bloodforge stage snapshot core/tests/fixtures/color.blend \
  --color --backend vulkan-software -o color.png
```

Omit `--backend` for the unchanged CPU Color renderer. Explicit `vulkan` requests hardware; explicit `vulkan-software` requests a Vulkan CPU device. There is no fallback or `auto`. Color snapshots use the saved perspective camera or `--camera NAME`, not `--fixed-camera`. This is unlit Color, not Blender shading or lighting.

The host shares the CPU Color still's saved-engine material policy, geometry, corner UVs, clipping, work charge and packed PNG/JPEG decoding. The Vulkan graphics pipeline does coverage and D32 reverse-depth testing. Its fragment shader repeat-wraps perspective-correct UVs, flips V once for top-first texels, decodes sRGB, filters four texels in linear light and encodes RGB8 sRGB. It does not tint the supported direct image binding. Untextured fragments use the same resolved sRGB material swatches. Only geometry and decoded texels are uploaded, not a CPU-shaded frame. Readback completes before the unchanged atomic no-clobber PNG publication.

The 1,000,000 clipped-triangle cap is separate from the shared raster work limit (96 MB of vertex data per copy, plus temporary host depths when rescaling). Decoded images are staged once per referenced image ID, within the existing 32 Mi-texel cap. Vulkan coverage at subpixel edges, near-equal depth winners and texture interpolation can differ from CPU Color; in particular, binary32 interpolants lose subtexel precision on extreme UV spans. The same D32 range refusal as Clay applies.

For the independent Color oracle and still wait-failure tests, run the software test command above with `-p test_vulkan_color.py`. Also set `BLOODFORGE_TEST_VULKAN_COLOR_PRIOR` to an absolute frozen pre-change executable to compare CPU PNG bytes.

## Saved `.blend` Clay and unlit Color MP4

```sh
./bloodforge stage video core/tests/fixtures/camera-video-packed.blend \
  --color --backend vulkan-software --time .25 --end 1 --timings -o packed.mp4
```

Each Vulkan route uses the corresponding CPU mode's saved-scene admission, material policy, geometry, motion, camera cuts, frame-aligned start, exclusive end and clip-relative timestamps. It uses the same FFmpeg/H.264 pipeline and atomic no-clobber publication. A failed frame or encoder aborts the clip; no partial MP4 is published. Color video requires the `bf_vulkan_color_session_open_v1` module entry point in addition to the shared video draw/close ABI; rebuild an older module rather than falling back to a still render or to CPU Color. `--cpu-frame-workers` does not apply, even if set to `1`.

One session per clip retains the selected device, pipeline, attachments, command buffer and bounded reusable vertex/readback buffers. The host still samples geometry and cameras, clips, projects, and supplies resolved material or Clay swatches. Frames that need a draw upload the triangle stream anew, use hardware rasterization (or the explicit Vulkan software driver) and wait for completed readback before feeding FFmpeg. The Color shader is the same as for Color PNG; it samples packed textures on the device without CPU pixel shading. The immutable texture store is built once from the union of valid image bindings in prepared triangles, not just from the first camera's visible triangles. The CPU decoded cache and device store can coexist. There is no GPU animation or pipelined readback. `--timings` reports `vulkan_init` once and `vulkan_render` per actual draw through completed readback; the existing proven-static RGB reuse may skip redundant draws. This is not a performance claim.

Saved MP4 retains the CPU limits: even dimensions up to 8,192 per axis and 16 Mi pixels per frame, 1,800 frames and 400 million output pixels per clip, a 384 MiB prepared-geometry cache, and 20 million source triangles per frame. The default clip limits are 30 million projections, 30 million source triangles and 150 million scanline samples; `--extended-work` raises these three to 300 million, 300 million and 6 billion respectively, not the 150-million per-frame scanline limit.

Vulkan additionally caps each submission at 1,000,000 clipped triangles: 48 MB Clay or 96 MB Color per vertex copy, plus up to 24 MB of temporary host depths when rescaling, and Color's store of at most 256 decoded images and 32 Mi texels (96 MiB RGB plus padding and metadata). Device allocation/format restrictions, D32 representability and float32 edge/UV differences still apply; a CPU-admitted scene is not guaranteed to render on Vulkan. Preflight reports the selected backend and scene admission only; it does not load the module, check graphics or draw-time limits, or spawn FFmpeg.

## Saved Blender fixed-light MP4

Use an embedded Linux `make vulkan` build and a local Blender **5.2** save (raw or Blender-native Zstandard). For an eligible save:

```sh
bin/bloodforge stage preflight scene.blend --lit-color --backend vulkan-software --time .25 --end 1
bin/bloodforge stage video scene.blend --lit-color --backend vulkan-software --time .25 --end 1 --timings -o lit.mp4
```

Use `--backend vulkan` for a single eligible discrete or integrated Vulkan GPU; `vulkan-software` explicitly requires a Vulkan CPU device. Neither falls back. Preflight checks the exact selected saved-camera interval, material and geometry admission, and triangle work without opening Vulkan, running FFmpeg, or touching a destination. It does not test device/driver or encoder readiness. No legacy raster module supports this route.

This profile uses one fixed world-space directional light and one 2048² shadow map for the entire clip. Only local static base meshes with ordinary camera/shadow visibility and opaque solid materials (direct Principled Base Color or no slot) are supported. No authored lighting, packed textures, moving meshes, or Blender shader evaluation. The saved perspective timeline may move or cut within the existing camera rules. The limit is one million uploaded triangles and a cumulative 30 million triangles (300 million with `--extended-work`), including the initial shadow draw. RGBA readback completes before each RGB encoder write; no partial MP4 is published. In `--timings`, `vulkan_init` includes the initial shadow and `vulkan_render` includes each completed camera draw/readback.

The shadow and all selected cameras share one translated, world-aligned origin, snapped to a 256-unit grid near the first selected camera. Mesh and camera translations are rebased in float64 before any vertex or projection data is narrowed. Preflight and video reject camera centers or mesh vertices beyond ±16,384 units per axis from that origin, and triangles whose float32 upload collapses them or changes their area vector by more than 1/64. Geometry is not dropped to fit these limits. This cannot recover detail already rounded in the Blender save; raster edges, depth ties and shadow bias still have finite precision. These restrictions do not apply to existing CPU or EGL paths.

Every selected saved camera must have `near >= 2^-126`, `near >= far/65536`, and distinct finite float32 near/far distances. When the combined projection is poorly conditioned, the color pass subtracts the camera center before applying the projection axes and evaluates Vulkan clip depth as `(eyeDepth - near) * far/(far-near)`. The shadow map and lighting still use the shared world-aligned positions. If the caster bounds can overlap the depth interval, the conservative eye-depth and near-plane rounding error must be at most 1/16 of that interval. This may refuse a safe scene whose bounds are too broad; the error names the saved frame and occurs before Vulkan, FFmpeg or destination access. A trim can change the shared origin and therefore admission. This does not promise exact classification at a clip-plane boundary or exact separation of nearly coincident surfaces.

For this embedded Linux route, SIGINT and SIGTERM during staging cancel before publication, exiting with 130 or 143 after encoder and staging cleanup. While waiting for an accepted Vulkan submission the renderer checks for cancellation between 50 ms waits on the same fence. If completion is still unknown, it leaves the driver resources intact and bypasses native exit destructors. Cancellation is cooperative, not a watchdog for a stuck driver call; an encoder pipe operation already in progress retains its existing timeout. Once atomic publication starts, cancellation does not undo it. SIGKILL, process crashes and power loss are not covered by staging cleanup.

**Blender 固定光源预览**：仅限 `make vulkan` 内嵌 Linux 构建和 Blender 5.2 原始／Zstandard 存档。仅支持静态本地基础网格、普通摄影机和阴影可见性以及不透明纯色材质（直接 Principled Base Color 或空槽）；不支持保存灯光、贴图和网格动画。不改变已有摄影机时间线或切镜规则。`stage preflight` 使用同一场景准入，不加载 Vulkan、不启动 FFmpeg、不写入文件，也不保证设备或编码器就绪。一次生成 2048² 固定世界空间阴影图；上限为一百万上传三角形和累计三千万（三亿：`--extended-work`），含一次阴影绘制。显式选择硬件或软件，不回退；每帧完成回读再编码，失败不发布部分文件。旧旁加载模块不支持此路径。

阴影与所有选中摄影机共享一个平移后的场景原点（首个选中摄影机附近的 256 单位网格点）；先用 float64 平移，再转换为 float32。相对原点任一轴超出 ±16,384 单位、或三角形转换后退化或面积向量变化超过 1/64 时，预检与渲染均拒绝，不会丢弃几何体。CPU/EGL 不受此限制。暂存阶段收到 SIGINT/SIGTERM 时，清理编码器及暂存文件后以 130/143 退出；尚未确认完成的 Vulkan 提交保留资源并跳过驱动析构。取消不能中断卡死的驱动调用，不能回滚已经开始的原子发布，也不覆盖 SIGKILL 或断电。

每个选中的摄影机须满足 `near >= 2^-126`、`near >= far/65536`，且两个裁剪距离转换为 float32 后仍有限且不同。组合投影精度不足时，颜色通道先减去摄影机中心再投影；阴影与光照仍使用同一世界对齐空间。若投影深度范围可能与裁剪区间重叠，眼空间深度和近裁剪面的保守舍入误差不得超过裁剪跨度的 1/16。超限在访问 Vulkan、FFmpeg 或输出路径之前报出存档帧号；裁切片段可能改变原点和准入结果。裁剪边界和几乎重合的表面仍受有限精度影响。

## Native project Clay MP4

Use either `--camera NAME` or `--shots` with `--clay --backend vulkan|vulkan-software`. Named-camera video samples the same project time as CPU Clay, including subframe starts. `--shots` requires a valid shot list and frame-aligned trim endpoints; cuts and tracks sample absolute project frames, but the MP4 starts at presentation time zero. Both routes use the same project evaluator, clipping, FFmpeg/H.264 pipeline and no-clobber publication as CPU Clay. There is no project preflight or Vulkan shot cache.

The clip uses one Vulkan session. Project Clay retains its per-frame scanline work limit without borrowing the `.blend` cumulative raster quota. With `--timings`, `vulkan_render` includes scene sampling through completed readback, while `bloodforge raster:` describes host geometry and work charges only, with CPU coverage and depth writes both zero. An admitted trim can still fail during a later frame or encoding; no partial MP4 is published.

## Layout MP4 / 构图参考线 MP4

```sh
./bloodforge stage video core/tests/fixtures/camera-cuts-three-shot.blend \
  --layout --backend vulkan-software --time .5 --end 2.25 --width 160 --height 96 -o layout-cuts.mp4
./bloodforge stage video examples/room/room.bfs.json \
  --layout --camera Follow --backend vulkan-software --end .5 -o layout-room.mp4
# For a project with an authored shot list, replace --camera NAME with --shots
# and use frame-aligned trim endpoints.
```

Layout defaults to CPU. On Linux source builds, `--backend vulkan` requests hardware and `--backend vulkan-software` requests software explicitly; neither falls back. Vulkan draws the neutral geometry with the existing Clay pipeline. The host adds only the existing one-pixel white guide, 10% in from each edge (rounded down), to the finished RGB before FFmpeg. The guide does not change dimensions or timestamps, and there is no CPU geometry rasterization on the Vulkan route. Layout keeps its own scene admission: Blender 4.5, saved mesh location keys, and preview-only curve, folded-quad and Bevel support are not enabled. `.blend` uses saved cameras and cuts; projects accept a named camera or `--shots`. Work limits and atomic no-clobber publication are unchanged. Layout is video-only; no Layout preflight, CPU frame-worker option on Vulkan, shot cache, or `auto` selection is added.

Layout 默认使用 CPU。Linux 源码构建可显式用 `--backend vulkan` 请求硬件，或用 `--backend vulkan-software` 请求软件设备，均不回退。Vulkan 沿用白模管线光栅化几何；回读完成后，主机只在交给 FFmpeg 的 RGB 上叠加原有的一像素白框（距各边 10%，向下取整），不在 CPU 上光栅化几何，也不改变尺寸或时间戳。Layout 的准入不变：不开放 Blender 4.5、已保存的网格位移关键帧，以及预览专用的曲线、折叠四边形和 Bevel 扩展。`.blend` 使用保存的摄影机与切镜；原生工程可指定 `--camera NAME` 或使用 `--shots`，后者要求截取边界对齐帧。工作量上限及原子发布、不覆盖既有文件的规则不变。不新增 Layout 静帧、预检、Vulkan 下的 CPU 帧工作线程选项、镜头缓存或 `auto` 选择。

Run `test_vulkan_layout_video.py` with the software test command above. It captures real FFmpeg input, verifies the exact guide against clean Vulkan Clay, and decodes the MP4 independently. Set `BLOODFORGE_TEST_VULKAN_LAYOUT_PRIOR` to an absolute frozen pre-change executable for CPU MP4 byte comparisons. 此测试逐帧比较真实编码输入中的白框及干净白模，并独立解码检查 MP4；可指定改动前的可执行文件，逐字节比对 CPU MP4。软件验证不代表硬件验证。

## Native project linear depth

```sh
bin/bloodforge stage video PROJECT.bfs.json --shots --linear-depth \
  --backend vulkan-software --width 67 --height 49 -o clip.bdepth
```

This route uses the [project data admission, clock, and v1 file format](../stage/README.md#project-numeric-passes-source-build). It never invokes FFmpeg. A single session retains the strict device selection for the clip. The host samples transforms, clips triangles against the camera frustum and charges the existing aggregate candidate limit, without computing pixel coverage or winners. Vulkan tests reversed reciprocal depth with strict D32 `GREATER` (first equal device depth wins), and the fragment shader reconstructs positive camera-axis metres into `R32_SFLOAT`. Readback is synchronized and packed as bottom-first binary32 PFM. The background bit pattern is zero. Handled failures discard staging, including after completed frames.

This experimental path additionally bounds the clipped triangle stream to one million triangles per frame, and requires the submitted axial distances and the scaled reciprocal span to fit normal binary32. Use the unchanged CPU default for inputs outside this range or when CPU edge/near-tie behavior is required. Raster coverage can differ at subpixel edges. `auto`, numeric preflight, and resume are not enabled. The Linux Vulkan executable embeds the shader and opens no standalone shader file at runtime.

After `make vulkan`, run the independent moving/cut depth oracle and failure checks with:

```sh
BLOODFORGE_CORE="$PWD/bin/bloodforge" \
BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD=/usr/share/vulkan/icd.d/lvp_icd.x86_64.json \
python3 -m unittest discover -s core/tests -p test_vulkan_project_depth.py -v
```

Set `VULKAN_CPPFLAGS` if the wait-failure test needs non-system headers. Set `BLOODFORGE_TEST_DEPTH_BASELINE` to a frozen pre-change executable to include the byte-for-byte CPU control.

## Native Blender linear depth

```sh
bin/bloodforge stage video core/tests/fixtures/camera-cuts-three-shot.blend \
  --linear-depth --backend vulkan-software --time .5 --end 2.25 -o clip.bdepth
```

Omit `--backend` for CPU, or use `--backend vulkan` for an eligible hardware device. The embedded Linux Vulkan path uses the [saved Blender data clock, geometry and material profile](../stage/README.md#aligned-linear-depth-source-build), not the wider preview profile: 4.5 supports the bounded location and render-visibility subset, and 5.2 supports the bounded location subset. Eligible static Glass faces are skipped before submission. The host clips in Blender units and charges the original CPU work limits. Vulkan determines visibility with strict reversed `D32_SFLOAT` depth testing and writes the winning clipped triangle's key to `R32_UINT`; an equal device depth keeps the first writer. After synchronized readback, the host evaluates only the winner's unquantized reciprocal-depth plane at the logical pixel center and converts to camera-axis metres using the saved unit scale. It does not recompute visibility or use the quantized device depth as the measured value. The `.bdepth` v1 manifest, bottom-first little-endian PFM and exact zero background are unchanged. The triangle key is unrelated to the saved object ID exported by the separate [integer pass](#native-blender-object-ids). There is no fallback or FFmpeg; failed frames, writes or closes do not publish partial data or replace an existing file.

In addition to the unchanged Blender budgets, Vulkan admits at most 1,000,000 clipped triangles per frame (48 MB per vertex copy, up to 24 MB of binary64 depths and 48 MB of logical binary64 XY data, not total process memory). Submitted vertex distances in metres must be in `[2^-126, (2-2^-23) × 2^127]`; the scaled reciprocal span must be representable in normal D32. If a device-selected triangle cannot produce a positive, representable and sufficiently precise depth at a logical pixel center, the whole export refuses without publishing. This can occur where the hardware covers a subpixel edge that its unquantized triangle does not cover. Use the CPU default if you need its numeric range, edge behavior or very close depth winners.

**Blender Vulkan 线性深度**：`vulkan` 只选择合适的实体 GPU，`vulkan-software` 只选择软件设备，省略 `--backend` 则沿用 CPU；不自动回退。沿用 Blender 数据通道的机位、时间线、基础网格、运动与材质规则，符合条件的直连静态 Glass 面在提交前跳过。CPU 保留投影、裁剪和工作量计数，不判定像素可见性。Vulkan 用严格反向 `D32_SFLOAT` 深度测试判定胜出三角形（深度相同取先提交者），并用 `R32_UINT` 记录其编号。同步读回后，主机只在真实像素中心计算胜出三角形未量化的倒数深度平面，再按场景单位换算为米；不重新计算遮挡，也不读取量化后的设备深度作为测量值。`.bdepth` v1 格式不变（小端单通道 PFM、从底行开始、全零背景）。不调用 FFmpeg；失败不发布部分文件、不覆盖已有文件。裁剪后每帧最多一百万三角形；顶点轴向距离和缩放后的倒数深度需满足既有正规 binary32 范围。若设备胜出的三角形无法在真实像素中心得出正、可表示且精度足够的深度（例如设备在亚像素边缘处覆盖了未量化三角形之外的中心），整个导出明确拒绝；如需 CPU 的范围或边缘规则，请用默认 CPU。此路径的三角形编号与[独立整数通道](#native-blender-object-ids)的保存物体编号无关。

Run `test_vulkan_blend_depth.py` with the same test environment as the project depth suite above. Set `BLOODFORGE_TEST_VULKAN_LAYOUT=embedded` and `BLOODFORGE_TEST_REAL_VULKAN_LOADER` to the absolute system loader for the embedded fence fault check, or run `tools/check_vulkan.sh` which configures both. Set `BLENDER45_LTS` and `BLENDER52_LTS` to the pinned 4.5.18 and 5.2.6 executables for the additional raw/Zstandard movement and admission checks; Blender is only used to author and reopen test inputs.

## Native Blender camera normals

```sh
bin/bloodforge stage video core/tests/fixtures/camera-cuts-three-shot.blend \
  --camera-normals --backend vulkan-software --time .5 --end 2.25 -o clip.bnormals
```

CPU remains the default. Explicit `vulkan` selects eligible hardware; `vulkan-software` selects a software device. Neither falls back. Blender's saved timeline, trim, narrow geometry and animation profile, and [first-opaque surface policy](../stage/README.md#data-pass-surface-policy) are unchanged. Each tessellated triangle carries its signed camera-space winding normal (right, up, backward) through clipping, including after mirrored or nonuniform transforms. The existing [normals pipeline](#native-project-camera-normals) selects the winner with strict reversed `D32_SFLOAT` `GREATER` and reads signed XYZ from the float attachment. There is no CPU per-pixel winner, Blender runtime, or FFmpeg. The existing `.bnormals` v1 format stores bottom-first RGB float32 little-endian PFM frames with zero background bits and is published atomically without replacing an existing destination.

The Vulkan route retains the saved-depth vertex distance and D32 range checks above but does not reconstruct metric depth. A device-covered sliver can therefore produce a normal and ID even when metric depth certification refuses the corresponding export. Coverage at subpixel edges and very close depth winners may differ from CPU. In addition to the Blender data limits the normal vertex stream is capped at 48 MB per frame (666,666 clipped triangles).

**Blender Vulkan 相机法线**：默认仍使用 CPU；显式 `vulkan` 选择符合条件的实体 GPU，`vulkan-software` 选择软件设备，均不自动回退。沿用保存的时间线、裁剪、基础网格及首个不透明表面规则。镜像或非均匀缩放后按变换后的三角形绕序求单位法线；裁剪不改变法线。设备通过严格反向 D32 深度测试选定片元，读回有符号的右、上、后三个分量，按 `.bnormals` v1 写入自底向上的小端 RGB float32 PFM，背景位全零。不在 CPU 逐像素判定覆盖，不调用 Blender 或 FFmpeg；失败不发布部分文件，也不覆盖已有结果。每帧最多上传 48 MB（666,666 个裁剪后三角形）；保留顶点距离和 D32 范围检查，但不重建像素中心的数值深度。细长三角形可能正常输出法线和 ID，而深度认证仍拒绝输出。亚像素边缘和深度极接近处可能与 CPU 不同。

Run `test_vulkan_blend_normals.py` in the same environment as the saved-depth suite, with `BLOODFORGE_TEST_BLEND_NORMALS_BASELINE` for CPU byte parity. The pinned Blender lanes reopen raw and Zstandard saves across motion and a hard camera cut.

## Native Blender object IDs

```sh
bin/bloodforge stage video core/tests/fixtures/first-opaque-glass.blend \
  --object-ids --backend vulkan-software --time .25 --end .75 -o clip.bids
```

CPU remains the default. Explicit `vulkan` selects eligible hardware; `vulkan-software` selects a software device. Neither falls back. This uses Blender's narrow [data-pass geometry and material rules](../stage/README.md#data-pass-surface-policy), not the wider preview profile. Different saved objects sharing one mesh retain distinct IDs. The clock, trim and camera labels, saved-order object table, and top-first `u32le` `.bids` format are unchanged.

Vulkan uses the same clipped positions and strict reversed `D32_SFLOAT` test as saved Blender depth, including its scene-unit scale, normal-depth limits and one-million clipped-triangle cap. Equal device depths keep the first writer. `R32_UINT` holds the winning **object ID**, not the diagnostic depth triangle key. Zero is background. IDs do not reconstruct metric depth, so on a sliver covered by the device they can succeed even if depth certification refuses the corresponding export. Exact IDs do not imply identical CPU or cross-device coverage at subpixel edges and near depth ties. No FFmpeg; failed exports discard staging and never replace an existing output.

**Blender Vulkan 物体 ID**：省略 `--backend` 时沿用 CPU；显式 `vulkan` 选择符合条件的实体 GPU，`vulkan-software` 选择软件设备，均不回退。沿用 Blender 数据通道的窄几何和材质规则、保存顺序编号、切镜和截取时钟；共享网格的不同物体仍有不同编号。设备沿用深度通道的裁剪位置、场景单位、正规深度限制和严格反向 D32 深度测试，设备深度相同取先提交者。`R32_UINT` 保存物体编号而不是深度三角形编号；背景为零，`.bids` 自顶向下写入小端 `uint32`。ID 不重建数值深度，因此细长三角形可能正常输出 ID 而无法通过深度认证。亚像素边缘与极近深度的胜出面可能与 CPU 或其他设备不同。不调用 FFmpeg；失败清理临时文件且不覆盖已有结果。

Run `test_vulkan_blend_ids.py` in the same environment as the saved-depth suite, with `BLOODFORGE_TEST_IDS_BASELINE` for CPU byte parity. Hardware oracle runs require `BLOODFORGE_TEST_BLEND_IDS_HARDWARE_MODEL` and an independently verified single exposed GPU.

## Native project object IDs

```sh
bin/bloodforge stage video PROJECT.bfs.json --shots --object-ids \
  --backend vulkan-software --width 67 --height 49 -o clip.bids
```

Omit `--backend` for CPU, or explicitly request `vulkan` for an eligible hardware device. Native Stage uses the same opaque mesh evaluation, camera cuts and trims, aggregate work limits and atomic no-clobber writer for both backends. The integer vertex attribute carries the one-based `.bf` definition ID, including gaps from meshes outside the camera frustum. With strict reversed D32 `GREATER`, the first fragment at an equal device depth wins. The fragment shader writes the winning ID directly into a zero-cleared `R32_UINT` attachment; synchronized readback stores raw top-first `u32le`, with no FFmpeg or CPU pixel visibility.

The Vulkan route requires the new object-IDs session entry point and graphics support for `R32_UINT` and `D32_SFLOAT` attachments. Like the depth route it permits at most one million clipped triangles per frame. If necessary, it scales all reciprocal depths by one power of two; unrepresentable D32 spans are refused. ID values are exact; coverage and near-tie decisions can differ at subpixel edges or where depths round differently. Verification is on Mesa llvmpipe, not physical hardware.

**工程物体 ID**：上述命令使用显式软件 Vulkan；`vulkan` 只选择符合条件的硬件设备，省略 `--backend` 则沿用 CPU 默认路径，不自动回退。网格按 `.bf` 定义顺序从 1 编号，切镜、裁剪及不入镜的网格不会导致重新编号。GPU 进行严格的反向 D32 深度测试，设备深度完全相等时保留先提交的三角形；`R32_UINT` 直接记录胜出的整数 ID，零为背景，按自顶向下的小端 uint32 写入 `.bids`。不调用 FFmpeg，不在 CPU 计算像素可见性；失败丢弃临时文件且不覆盖已有结果。裁剪后每帧最多一百万三角形；超出 D32 可表达范围时拒绝，亚像素边缘或深度极接近时可能与 CPU 不同。仅验证 Mesa llvmpipe，未验证实体显卡。

```sh
BLOODFORGE_CORE="$PWD/bin/bloodforge" \
BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD=/usr/share/vulkan/icd.d/lvp_icd.x86_64.json \
python3 -m unittest discover -s core/tests -p test_vulkan_project_ids.py -v
```

Set `BLOODFORGE_TEST_IDS_BASELINE` to include CPU byte comparison with a frozen pre-change executable.

## Native project camera normals

```sh
bin/bloodforge stage video PROJECT.bfs.json --shots --camera-normals \
  --backend vulkan-software --width 89 --height 71 -o clip.bnormals
```

Omit `--backend` for CPU, or use `--backend vulkan` for strict hardware selection. Scene admission, frame-aligned trims, the v1 manifest and no-clobber publication are shared with CPU. Vulkan selects coverage and the depth winner; the original triangle's signed, unit winding normal in camera right/up/backward axes survives clipping unchanged. No face-forwarding, display encoding or FFmpeg is used. The zero-cleared `R32G32B32A32_SFLOAT` attachment is read back as bottom-first, little-endian RGB PFM in `.bnormals`.

This route requires graphics support for `R32G32B32A32_SFLOAT` and `D32_SFLOAT` attachments. It uses six float32 words per vertex within the existing 12-million-word cap (at most 666,666 clipped triangles per frame). Unrepresentable D32 depth spans fail without publication; subpixel coverage or extremely close depth winners may differ from CPU. This does not enable Vulkan normals for Blender saves.

**工程相机法线**：默认 CPU；可显式选择硬件或软件 Vulkan，不自动回退。裁剪前原始三角形的绕序决定有符号的单位法线，轴为相机右、上、后，不按朝向翻转，不做显示映射。背景为零，输出为自底向上的小端 RGB PFM，不调用 FFmpeg。相机切换、整帧裁剪及不覆盖发布规则不变；裁剪后每帧最多 666,666 个三角形。此选项不适用于 Blender 保存文件的 Vulkan 数值通道。

Run `test_vulkan_project_normals.py` with the embedded software test environment above. Its independent box-plane oracle checks signed normals, exact masks and IDs, winding at clipping and depth ties, and an offset trim across a cut.

## Vulkan submission failure cleanup

A failed submission wait aborts the frame with the original Vulkan error. Unless the device is already known lost, the renderer makes one 100 ms fence wait to verify completion for cleanup only. If neither completion nor device loss can be established, the session and its Vulkan resources (including Color's descriptor and texture buffer) are left intact until process exit. The CLI prints the error and exits with status 1 after application-level cleanup, bypassing native exit destructors that could race the still-running driver. The still is not published, and normal encoder and staging cleanup still runs for both `.blend` and project clips.

## Render-mode boundaries

The dispatch starts in [`core/main.blood`](../core/main.blood), with preview options and routing in [`core/preview.blood`](../core/preview.blood).

| Route | Current implementation and port boundary |
| --- | --- |
| `.blend` and project Clay PNG | `render_blend_mode` in [`blend_preview.blood`](../core/blend_preview.blood) and the project's `draw_project` share `preview_fill` in [`preview_raster.blood`](../core/preview_raster.blood). Both can opt into `vulkan_clay_frame` and the Vulkan raster/readback module. |
| `.blend` Color PNG | [`static_color.blood`](../core/static_color.blood) resolves materials and corner UVs. CPU by default; explicit Vulkan rasterizes and samples packed texels in [`color.frag`](../core/native/shaders/color.frag). |
| `.blend` Clay and unlit Color MP4 | `render_blend_video` in [`blend_video.blood`](../core/blend_video.blood) prepares saved-scene geometry and camera timelines; `publish_preview_video` in [`preview_video.blood`](../core/preview_video.blood) draws and streams RGB to FFmpeg. CPU by default, or explicit Vulkan. |
| Project Clay MP4 | `draw_project` in [`preview_raster.blood`](../core/preview_raster.blood) evaluates the scene for the selected camera and time. [`preview_video.blood`](../core/preview_video.blood) streams CPU or explicit Vulkan frames through the same FFmpeg pipeline. |
| `.blend` and project Layout MP4 | CPU by default, or explicit Vulkan Clay with the same host-side safe-frame overlay. Layout admission stays narrower than `.blend` Clay. Project unlit Color is not added. |
| `.blend` and project Lit Color MP4 | [`preview_egl.blood`](../core/preview_egl.blood) and [`project_preview_egl.blood`](../core/project_preview_egl.blood) submit to [`native/preview_egl.c`](../core/native/preview_egl.c), which owns OpenGL geometry, material/texture, lighting/shadow passes and readback. `egl` and `egl-software` remain unchanged. The [fixed-light Vulkan route](#saved-blender-fixed-light-mp4) is limited to eligible `.blend` saves, not projects. |
| `.blend` and project shot-list depth/normals/IDs | CPU numeric rasterization is the default. All three numeric passes for both inputs can use the explicit Vulkan raster/readback adapter in [`project_data_vulkan.blood`](../core/project_data_vulkan.blood), with the same publisher and frame manifests. |
| `.blend` Beauty PNG and `.blend`/project Finals EXR | [`blend_beauty.blood`](../core/blend_beauty.blood), [`blend_finals.blood`](../core/blend_finals.blood), and [`project_finals.blood`](../core/project_finals.blood) own scene/camera preparation, resume and publication. [`native/beauty.c`](../core/native/beauty.c) owns CPU tracing. Project shot-list Finals can opt into [CUDA](../core/native/finals.cu) or the separate [experimental Vulkan finals module](vulkan-finals.md), verified only on llvmpipe. The Clay raster module does not implement a path tracer. |

`.blend` video preflight in [`blend_video_preflight.blood`](../core/blend_video_preflight.blood) is admission only: it does not open a graphics device or render. Inspection and frozen GLB export likewise do not render.

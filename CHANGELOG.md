# Changelog

## 0.11.0 — prerelease / 预发布版 · [#67](https://github.com/litaojin/bloodforge/issues/67)

- `stage export PROJECT.bfs.json --frame N -o OUTPUT.glb` freezes the evaluated zero-based project frame, including event-relative motion and the camera selected by the shot list. The output contains no animation; export without `--frame` is unchanged.
- The optional [Blender handoff companion](tools/README.md) creates an editable `.blend` with meshes, basic materials, sampled transforms and camera cuts. The native CLI still has no Blender or Python runtime dependency.
- `stage export PROJECT.bfs.json --frame N -o OUTPUT.glb` 按零基帧号定格工程姿态，计入事件相对动作及镜头表选中的机位。输出不含动画；不带 `--frame` 时原有导出行为不变。
- 可选的 [Blender 交接工具](tools/README.md) 输出可编辑 `.blend`，保留网格、基础材质、逐帧姿态和切镜。原生 CLI 仍不依赖 Blender 或 Python。

## 0.10.0 — prerelease / 预发布版 · [#64](https://github.com/litaojin/bloodforge/issues/64)

- Share `.bf` geometry across projects and model rims and handles with `torus` and `half_torus`. Animate camera translation and aim with `SMOOTHSTEP` or `SPLINE`, and key light color and intensity.
- Bake two-bone motion with `stage ik` or lock a foot or prop with `stage attach`. Both print tracks; neither edits the project. Export `stage review` notes as JSON, SRT or ASS and check measured contact timing.
- Reuse unchanged frames with `--shot-cache` for untextured hardware EGL shot lists. Project EXR finals support sRGB base-color maps and animated point and directional lights.
- For a finals-only copy, `finals_look` controls indirect environment color and strength, exposure in stops before EXR output and an optional disk emitter in place of the point. Other project commands reject this field. Start a new job after changing it.

- 多个工程可共享 `.bf` 几何；用 `torus` 和 `half_torus` 制作杯沿和把手。摄影机平移和朝向支持 `SMOOTHSTEP` 与 `SPLINE`，灯光颜色和强度可设关键帧。
- `stage ik` 烘焙双骨动作，`stage attach` 锁定脚步或道具。两者只输出轨道，不改写工程。用 `stage review` 导出 JSON、SRT 或 ASS，核对实测接触时间。
- 无贴图的硬件 EGL 镜头表可用 `--shot-cache` 复用未变帧。工程 EXR 终稿支持 sRGB 基色贴图和动画点光、方向光。
- 在终稿专用副本中，`finals_look` 可设置间接环境光颜色和强度、EXR 输出前的曝光补偿，以及替代点光的圆盘光源。其他工程命令拒绝此字段。修改后另开作业。

The [v0.10.0](https://github.com/litaojin/bloodforge/releases/tag/v0.10.0) prerelease targets **Linux x86_64**. `bloodforge-v0.10.0-linux-x86_64.tar.gz` contains only `bloodforge`. No ARM build is promised; for older packages see [v0.9.0](https://github.com/litaojin/bloodforge/releases/tag/v0.9.0). FFmpeg is not bundled. CPU finals need no GPU. For experimental **single-GPU project finals** only, verify `bloodforge-v0.10.0-linux-x86_64-cuda-sm89.tar.gz` separately against its exact `SHA256SUMS` entry. Install its sole file, `bloodforge-cuda-v1.so`, beside the real CLI without replacing an existing file. Requires NVIDIA SM 8.9, a compatible driver, NVML and the CUDA 13 shared runtime.

[v0.10.0](https://github.com/litaojin/bloodforge/releases/tag/v0.10.0) 预发布版面向 **Linux x86_64**。`bloodforge-v0.10.0-linux-x86_64.tar.gz` 仅含 `bloodforge`。不承诺提供 ARM 构建；旧包见 [v0.9.0](https://github.com/litaojin/bloodforge/releases/tag/v0.9.0)。不捆绑 FFmpeg。 CPU 终稿无需 GPU。仅在试用**单卡工程终稿**时，才需按 `SHA256SUMS` 中对应文件名另行校验 `bloodforge-v0.10.0-linux-x86_64-cuda-sm89.tar.gz`，将唯一文件 `bloodforge-cuda-v1.so` 放在实际可执行文件旁，不覆盖已有文件。需要 NVIDIA SM 8.9、兼容驱动、NVML 和 CUDA 13 共享运行库。

## Earlier development through v0.9.0 / 截至 v0.9.0 的开发记录

- Saved-camera `stage snapshot --clay` renders a limited subset of Blender 4.5 LTS round-beveled 3D POLY curves with uncapped open ends, from raw and Zstandard saves. Other modes and the Blender 5.2 curve subset are unchanged. / `stage snapshot --clay` 使用保存的相机渲染 Blender 4.5 LTS 中圆形倒角、开放且无端盖的部分 3D POLY 曲线，支持未压缩与 Zstandard 保存文件。其他模式及 Blender 5.2 曲线支持范围不变。
- Native `.blend` `stage snapshot --clay` accepts explicit `--fixed-camera` framing for camera-less static meshes. It does not modify inputs or replace saved cameras. / 原生 `.blend` 白模静帧可用 `--fixed-camera` 为无相机静态网格显式构图，不修改输入，也不替换保存的相机。
- Native `.blend` Clay, Color, and Beauty stills share a limited local static mesh Bevel path for clamped 2/3/5-segment Angle/Offset bevels. Other modifiers, including downstream Weighted Normal, remain unevaluated. / 原生 `.blend` 白模、彩色和 Beauty 静帧支持有限的本地静态网格倒角（角度限制、偏移量、重叠限制，2、3 或 5 段）；仍不求值加权法线等其他修改器。
- `stage inspect` and `stage snapshot --clay` now read raw or Zstandard-compressed 64-bit little-endian Blender 4.5 LTS saves directly. Clay uses the saved scene, view layer and perspective camera with authored base meshes and object-parent transforms; it reports the saved frame without evaluating animation. / `stage inspect` 和 `stage snapshot --clay` 现可直接读取未压缩或 Zstandard 压缩的 Blender 4.5 LTS 小端 64 位保存文件。白模使用保存的场景、视图层和透视相机，读取基础网格与普通对象父级变换；报告保存帧但不求值动画。
- `stage snapshot --color` now reads static face-material assignments and unlit base colors from Blender 4.5 LTS, including direct packed sRGB PNG/JPEG textures using the render UV layer. Unsupported Base Color bindings name the affected material and use its saved socket default. / `stage snapshot --color` 现可读取 Blender 4.5 LTS 中保存的逐面材质与无光照基础颜色，包括使用渲染 UV 图层且直接连接的内嵌 sRGB PNG/JPEG 贴图。不支持的基础颜色绑定会报告材质名并使用保存的插口默认值。
- `stage beauty` reads saved Blender 4.5 LTS perspective stills with authored base meshes, supported materials, point/sun/area lights and World lighting/background. No fill lights are added. / `stage beauty` 支持 Blender 4.5 LTS 保存的透视静帧，读取基础网格、受支持的材质、点光源／太阳光／面光源及世界光照与背景，不添加补光。
- Source-built `stage finals` samples saved Blender 4.5 LTS perspective camera pose and focal length per frame, including hard cuts, and direct `location` and constant boolean `hide_render` keys on eligible base meshes. Raw and Zstandard saves can produce resumable linear EXRs. / 源码构建的 `stage finals` 逐帧采样 Blender 4.5 LTS 保存的透视摄影机姿态与焦距，跟随硬切，并支持符合限制的基础网格直接 `location` 和常量布尔 `hide_render` 关键帧。未压缩与 Zstandard 保存文件均可输出可续跑的线性 EXR。
- `stage video --layout` adds an opt-in framing guide to the native CPU clay render for `.blend` and `.bfs.json`, without changing saved camera motion or clean modes. / `.blend` 和 `.bfs.json` 视频可显式用 `--layout` 在 CPU 白模上加构图安全框，不改已保存的运镜或干净输出。
- Linux video has an experimental explicit EGL lit-color mode for `.blend` and `.bfs.json`. Projects reuse uploaded geometry and textures and support shadows from one authored directional light and one authored point light. `.blend` uses fixed directional lighting. A hardware request never falls back to software. / Linux 的 `.blend` 和 `.bfs.json` 视频支持实验性的显式 EGL 光照模式。工程复用已上传的几何和贴图，支持一个自定义方向光和一个点光投射阴影；`.blend` 使用固定方向光。硬件请求不回退到软件。
- Native `.blend` video reuses screen projections for triangles wholly in view. Trusted local clips may explicitly opt into `--extended-work` for larger job-wide budgets without changing frame limits or render settings. / 原生 `.blend` 视频复用完全在视锥内的三角形的屏幕投影；可信的本地片段可显式使用 `--extended-work` 放宽作业累计预算，不改单帧上限或渲染设置。
- CPU `.blend` video accepts `--cpu-frame-workers 2` for bounded two-frame batches when the remaining budget permits. Serial is still the default; encoded order and work limits are unchanged. / CPU `.blend` 视频可显式启用 `--cpu-frame-workers 2`，只在剩余预算充足时成对渲染；默认仍串行，编码顺序和工作上限不变。
- Native `.blend` video reuses frustum plane classifications at shared vertices and skips unchanged clipping passes. Intersecting faces keep the original clipping and interpolation order. / 原生 `.blend` 视频复用共享顶点的视锥分类，跳过不会改变几何的裁剪步骤；相交面保留原有裁剪与插值顺序。
- The native preview raster narrows wide triangle scans before the existing pixel tests. `.blend` video `--timings` also reports per-frame raster work. / 原生预览在原有逐像素判定前收窄宽三角形的扫描范围；`.blend` 视频的 `--timings` 另报逐帧光栅工作量。
- Native `.blend` video supports optional `--timings` diagnostics on stderr for input, scene setup, frame work and FFmpeg interaction. / 原生 `.blend` 视频可用 `--timings` 在 stderr 分段记录读入、场景准备、逐帧工作和 FFmpeg 交互耗时。
- Native `.blend` video prepares static mesh positions, triangulation, material bindings and corner UVs once per clip. Camera projection and clipping remain per frame, with separate preparation, cache memory and render work limits. / 原生 `.blend` 视频在每段开始时只准备一次静态网格坐标、三角化、材质绑定和面角 UV；相机投影和裁剪仍逐帧执行，准备、缓存内存和渲染工作量分别设限。
- The source checkout now runs the same native CLI as the standalone executable. `bloodforge INPUT.bf` writes mesh JSON to stdout. The Python CLI, its setup targets, top-level `build` and `inspect`, and OBJ/STL output were removed. GLB rendering and re-export, older Blender compatibility, Mitsuba and OIDN workflows, `--look`, and beauty video have no replacement in the current CLI.
- 源码目录现使用与独立可执行程序相同的原生 CLI。`bloodforge INPUT.bf` 将网格 JSON 写到标准输出。已移除 Python CLI 及其环境安装目标、顶层 `build` 和 `inspect` 以及 OBJ/STL 输出。当前 CLI 不提供 GLB 渲染和转存、旧版 Blender 兼容、Mitsuba 和 OIDN 流程、`--look` 或 beauty 视频的替代功能。

## 0.6.0 — public preview / 公开预览版

- Native Blender clay/color MP4 previews follow timeline markers bound to supported perspective cameras and cut on the marker frame. If no marker is eligible or camera switching is disabled, they use the saved active camera.
- Direct whole-frame location and XYZ Euler keys now support Bézier interpolation using Blender's saved handles, in addition to Constant and Linear. Object animation and beauty video remain unsupported in the native executable.
- Release target: one standalone `bloodforge` executable per Ubuntu 24.04 Linux archive (x86-64 and ARM64), with one shared `SHA256SUMS`. No Python, Blender, or Blood toolchain is needed; only MP4 needs FFmpeg with `libx264`. Local feature checks passed; archive verification and publication are pending. No Windows or macOS build.

- 原生 Blender 白模和彩色 MP4 按绑定受支持透视相机的时间线标记切镜，在标记帧硬切。没有符合条件的标记或关闭相机切换时，使用保存的活动相机。
- 直接设置的位置与 XYZ 欧拉旋转整帧关键帧，除常量和线性插值外，还支持按 Blender 保存的控制柄做贝塞尔插值。原生程序仍不支持物体动画或 beauty 视频。
- 发布目标：Ubuntu 24.04 Linux x86-64 和 ARM64 压缩包各含一个独立的 `bloodforge`，共用一份 `SHA256SUMS`。无需 Python、Blender 或 Blood 工具链；只有 MP4 依赖带 `libx264` 的 FFmpeg。功能已通过本地验证，归档验收与发布尚未完成。不提供 Windows 或 macOS 构建。

## 0.5.0 — native Linux preview

- Added direct native Blender 5.2 scene inspection and clay, unlit color, and offline beauty stills. Supported `.blend` files are opened read-only without Python, Blender, a GLB conversion, or a sidecar.
- Added clay and color H.264 preview video for a single perspective camera in a static scene, with supported whole-frame Constant/Linear location and XYZ Euler keys. MP4 requires FFmpeg with `libx264`. Camera cuts and Bézier curves remain unsupported.
- Local development uses the Blood compiler already on `PATH`, without a project toolchain pin.

- Removed the retired `bpy` bridge, the `convert` command, and old conversion and rendering prototypes. The source checkout at that release still offered top-level `.bf` mesh export to OBJ, STL and JSON.

## 0.4.0 — initial repository baseline

- Blood-authored procedural geometry and a Blender-independent Stage scene/timeline.
- Direct read-only `.blend` input: Blender 5.2/Zstandard fixture, native cameras, meshes, lights and basic material interpretation, with limitation reporting.
- GLB exchange, CPU raster previews, standalone Mitsuba path tracing, and optional CPU OIDN.
- Reproducible `layout`/`clay`/`color` comparison as an EGL example, not a general `--mode` CLI yet.
- Known gaps: Blender modifiers, animation and arbitrary shader graphs are not evaluated; no native `.blend` writer; software-raster preview did not meet the 30-second target on the benchmark fixture.

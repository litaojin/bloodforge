# Changelog

## Unreleased / 未发布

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

- Removed the retired `bpy` bridge, the `convert` command, and old Autumn conversion and rendering prototypes. The source checkout at that release still offered top-level `.bf` mesh export to OBJ, STL and JSON.

## 0.4.0 — initial repository baseline

- Blood-authored procedural geometry and a Blender-independent Stage scene/timeline.
- Direct read-only `.blend` input: Blender 5.2/Zstandard fixture, native cameras, meshes, lights and basic material interpretation, with limitation reporting.
- GLB exchange, CPU raster previews, standalone Mitsuba path tracing, and optional CPU OIDN.
- Reproducible Autumn `layout`/`clay`/`color` comparison as an EGL example, not a general `--mode` CLI yet. Authored Autumn source and rendered media are not included.
- Known gaps: Blender modifiers, animation and arbitrary shader graphs are not evaluated; no native `.blend` writer; software-raster preview did not meet the 30-second target on the Autumn fixture.

# BloodForge roadmap / 后续规划

## v0.6.0 — Public preview / 公开预览版

- **Locally verified:** native clay/color MP4 hard cuts on camera-bound markers and direct whole-frame camera Bézier interpolation. Tests compare a fixed → moving → fixed three-shot scene and a Bézier shot with Blender-evaluated reference data in both modes. Keep the read-only, static-scene and perspective-camera limits; object animation, modifiers and beauty video are out of scope.
- **已在本地验证：**原生白模和彩色 MP4 在相机绑定标记帧硬切，并支持直接设置的整帧相机关键帧做贝塞尔插值。两种模式均对照 Blender 求值数据，验证固定 → 移动 → 固定三镜头场景和贝塞尔运镜。保留只读、静态场景及透视相机限制；不纳入物体动画、修改器或 beauty 视频。
- **Published and verified:** [v0.6.0](https://github.com/litaojin/bloodforge/releases/tag/v0.6.0) ships standalone Linux x86-64 and ARM64 archives with a shared `SHA256SUMS`. Both unpacked binaries passed `.blend` inspection, clay/color and beauty PNG, and clay/color MP4 on native Ubuntu 24.04.4 without Python, Blender, or Blood. MP4 requires FFmpeg with `libx264`. No Windows or macOS build.
- **已发布并验收：**[v0.6.0](https://github.com/litaojin/bloodforge/releases/tag/v0.6.0) 提供 Linux x86-64 和 ARM64 的独立程序压缩包，共用 `SHA256SUMS`。两种架构均在没有 Python、Blender 或 Blood 的原生 Ubuntu 24.04.4 上通过 `.blend` 检查、白模／彩色及 beauty PNG、白模／彩色 MP4 验收。MP4 需要带 `libx264` 的 FFmpeg。不提供 Windows 或 macOS 版本。
- No further milestone is agreed. / 后续里程碑尚未确定。

## v0.5.0 — Initial native Linux preview (historical) / 首个原生 Linux 预览版（历史）

Freeze the current native features: read-only Blender 5.2 scene inspection, clay/color PNG, still beauty, and single-camera clay/color MP4. Ship one Linux x86-64 executable plus a checksum; only MP4 needs an external FFmpeg with `libx264`. Verify the archived binary on Ubuntu 24.04, with Python, Blender, and Blood absent. Use the development machine's current `blood` without a project pin or automatic upgrade.

冻结当前原生功能：只读检查 Blender 5.2 场景、白模和彩色 PNG、单帧 beauty，以及单相机白模和彩色 MP4。交付一个 Linux x86-64 可执行文件和校验值；只有 MP4 依赖带 `libx264` 的 FFmpeg。验收使用 Ubuntu 24.04 上从压缩包解出的程序，不安装 Python、Blender 或 Blood。本地开发继续用环境当前的 `blood`，不锁版、不自动升级。

The original preview shipped x86-64 first; an ARM64 archive was added later under the same tag. / 首次发布先提供 x86-64，之后在同一标签下补充了 ARM64 压缩包。

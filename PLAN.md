# BloodForge roadmap / 后续规划

## v0.5.0 — Native Linux preview / 原生 Linux 预览版

Freeze the current native features: read-only Blender 5.2 scene inspection, clay/color PNG, still beauty, and single-camera clay/color MP4. Ship one Linux x86-64 executable plus a checksum; only MP4 needs an external FFmpeg with `libx264`. Verify the archived binary on Ubuntu 24.04, with Python, Blender, and Blood absent. Use the development machine's current `blood` without a project pin or automatic upgrade.

冻结当前原生功能：只读检查 Blender 5.2 场景、白模和彩色 PNG、单帧 beauty，以及单相机白模和彩色 MP4。交付一个 Linux x86-64 可执行文件和校验值；只有 MP4 依赖带 `libx264` 的 FFmpeg。验收使用 Ubuntu 24.04 上从压缩包解出的程序，不安装 Python、Blender 或 Blood。本地开发继续用环境当前的 `blood`，不锁版、不自动升级。

## Next release gate — Linux x86-64 and arm64 / 下一版发布门槛

- Keep the verified Linux x86-64 build and add Linux arm64. Build from the same tagged source and verify the checksum and unpacked executable on the native architecture before publishing. Defer Windows and macOS.
- 保留已验收的 Linux x86-64，补齐 Linux ARM64。在相同标签源码基础上构建，校验压缩包，并在对应架构上实际运行解包后的程序，通过后才发布。Windows 和 macOS 暂缓。

## Next feature — Native camera cuts / 下一项功能：原生多镜头切换

- Read Blender timeline markers that bind cameras. Switch on the marker frame without blending. Retain the current static-scene and perspective-camera constraints; accept fixed cameras and supported whole-frame Constant/Linear location and XYZ Euler keys.
- Compare a fixed → moving → fixed three-shot Blender fixture at the frame before, on, and after each cut. Verify both MP4 modes, unchanged input, and unchanged single-camera output. Reject unsupported camera targets explicitly.
- 读取 Blender 时间线上绑定相机的标记，在标记帧直接切换，不混合。沿用静态场景和透视相机范围；支持固定相机及现有整帧线性／常量位置与 XYZ 欧拉旋转关键帧。
- 用 Blender 制作固定 → 移动 → 固定三镜头夹具，对照每个切点前一帧、切点帧、后一帧，验收两种 MP4、原件不变及单镜头无回归；不支持的相机明确报错。

## Later / 后续

- Add Bézier camera interpolation with Blender-evaluated reference samples before broadening animation support. Object animation, modifiers, and beauty video remain out of scope for the camera-cut milestone.
- 下一轮用 Blender 求值结果做逐帧对照，再加入贝塞尔相机插值。物体动画、修改器和 beauty 视频不纳入多镜头阶段。
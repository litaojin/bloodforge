# BloodForge

[English](README.md) · **简体中文**

BloodForge 是面向视频制作的脚本式 3D 搭景和预演工具。几何核心用 Blood 编写。Stage **不需要安装 Blender 或 `bpy`**，即可打开受支持的 Blender 文件、检查场景并渲染图片与视频。

## 让 Agent 安装

[v0.10.0 发布页](https://github.com/litaojin/bloodforge/releases/tag/v0.10.0)提供 **Linux x86_64、Linux ARM64 和 macOS ARM64** 原生 CLI 包。按发布页的平台表和安装代码操作，下载对应的校验文件。每个 CLI 包只含 `bloodforge`，不捆绑 FFmpeg。

CPU 终稿无需 GPU。仅在试用**单卡工程终稿**时，才需按 `SHA256SUMS` 中对应文件名另行校验 `bloodforge-v0.10.0-linux-x86_64-cuda-sm89.tar.gz`，将唯一文件 `bloodforge-cuda-v1.so` 放在实际可执行文件旁，不覆盖已有文件。需要 NVIDIA SM 8.9、兼容驱动、NVML 和 CUDA 13 共享运行库。

将提示词复制给能操作终端的 Agent，或参照 [CLI 和 Hermes 安装说明](pages/index.md#手动安装发布版)。安装后可试做[《夜班》单镜重拍](pages/night-shift-retake.md)。

```text
请从 https://github.com/litaojin/bloodforge/releases/tag/v0.10.0 安装 BloodForge。请实际安装，不要只列命令。
1. 检测我的操作系统、版本和架构。以官方发布页的平台表为准，匿名下载匹配的 CLI 包及对应校验文件。不兼容或不可下载时说明原因，不索要凭证、不切换版本。
2. 用对应校验文件中与压缩包文件名完全匹配的条目校验后再解压，包内应只有 bloodforge。在用户可写位置安装，不用 sudo，未经允许不覆盖已有程序。使用发布的二进制，不用源码启动脚本。原生命令不需要 Python、Blender 或 Blood 编译器；只有 MP4 需要 PATH 上带 libx264 的 FFmpeg。Linux 光照彩色另需所选 EGL/OpenGL 驱动。
3. 读取产品技能 https://raw.githubusercontent.com/litaojin/bloodforge/main/skills/bloodforge/SKILL.md，确认它涵盖 v0.10.0。按你的技能机制在当前配置中注册并加载它。不支持持久化技能时，在当前会话读取并遵循，并明确告诉我没有持久安装。
4. 下载 https://raw.githubusercontent.com/litaojin/bloodforge/v0.10.0/core/tests/fixtures/color.blend，在与源码无关的目录用安装好的程序执行 `stage inspect`，检查 JSON 的 `blender_version`、`scene` 和 `objects`。报告发布标签、程序路径、技能状态和实际验证结果。然后按技能处理我指定的场景；若我还没提供场景，给一条可直接运行的命令。
```

## v0.10.0 功能

- 多个工程可共享 `.bf` 几何；用 [`torus` 和 `half_torus`](core/README.md#round-trim-source-build) 制作杯沿和把手。摄影机平移和朝向支持 `SMOOTHSTEP` 与 `SPLINE`，灯光颜色和强度可设关键帧。
- `stage ik` 烘焙双骨动作，`stage attach` 锁定脚步或道具。两者只输出轨道，不改写工程。用 `stage review` 导出 JSON、SRT 或 ASS，核对实测接触时间。
- 无贴图的硬件 EGL 镜头表可用 `--shot-cache` 复用未变帧。工程 EXR 终稿支持 sRGB 基色贴图和动画点光、方向光。

- 用 `.bf` 脚本生成参数化网格，用 `.bfs.json` 工程组织场景、灯光、摄影机和运动轨道。
- Blender 4.5 `stage video` 预览支持保存的切镜、焦距关键帧、物体变换和显隐，以及部分刚性骨骼父子关系、网格相对形态键和 POLY 生长动画。硬件预览用 `--lit-color --backend egl`，CPU 彩色预览用 `--color`。无相机时不会自行添加机位。请检查文字省略和回退到基础网格的提示；这不是 Cycles 或完整依赖图求值。
- 直接检查 Blender 4.5 LTS 和 5.2 的 `.blend` 文件，也可用保存的相机渲染基础网格白模、无光照彩色静帧或路径追踪 Beauty 静帧；支持未压缩和 Zstandard 压缩。彩色和 Beauty 静帧支持使用保存的渲染 UV 图层对简单的内嵌 sRGB PNG/JPEG 基础颜色贴图采样。Stage 直接读取场景，无需转成 GLB 或另配外观文件。
- Blender 5.3 支持原始及 Zstandard 文件检查和 CPU 白模、无光照彩色预览。视频按保存机位切镜，支持单层普通空物体带动网格子物体，读取位置及可选的四元数关键帧（单位缩放、无增量变换、约束、驱动或 NLA）。网格局部顶点保持不变。支持预览范围内的两段倒角及开口无端盖圆截面三维 POLY 曲线。文字会跳过并提示。Linux GPU 视频用 `--lit-color --backend egl` 替代 `--color`。局部网格只上传一次，随姿态更新模型矩阵和阴影，使用固定预览灯，不等同于 Cycles 光照。不支持任意对象动画。较长的可信片段可用 `--extended-work`。
- Linux Blender 5.2 光照彩色视频可读取一个[保存的太阳光](docs/native-migration.md#blender-52-saved-sun--blender-52-保存的太阳光)，使用其方向、颜色、强度和硬阴影。无可见太阳光时沿用内置预览光源，不等同于 Cycles 或 Eevee 光照。
- Blender 5.2 LTS 支持本地无父级网格的有限位移关键帧，适用于 CPU 白模／彩色、Linux EGL 光照彩色、三个 CPU 数据通道和可续跑的 EXR 终稿；保留保存切镜。详细限制见[命令行手册](pages/index.md)。
- 将 `.bfs.json` 工程导出为 GLB，并检查约定范围内的 GLB 文件。
- 支持 `stage video --shots` 按[原生镜头表](stage/README.md)切镜。
- [《夜班》](stage/README.md#night-shift)：用原生工程生成三镜短片，比较两次独立重拍。
- 按同一镜头表导出 [CPU 深度、相机空间法线与对象 ID](stage/README.md#project-numeric-passes-source-build)，无需 FFmpeg。
- 可用 `stage finals PROJECT.bfs.json --shots` [按镜头表做路径追踪](stage/README.md#project-finals-source-build)，默认 CPU，Linux SM 8.9 可选实验性 CUDA。续跑线性 EXR 序列时保留已校验的帧。不透明纯色或 sRGB 基色贴图、默认白色环境光，可选点光和方向光动画与硬阴影。
- 支持[事件关键帧](stage/README.md#event-keys-source-build)，可用 `stage inspect PROJECT.bfs.json --frame 108` 检查工程姿态。
- 为 `.bfs.json` 工程渲染白模预览，为受支持的 `.blend` 渲染白模或无光照彩色预览，也可用内置 CPU 路径追踪器渲染 Blender 单帧。

## 从源码开始

从源码构建时，使用当前 `PATH` 上的 [Blood](https://github.com/anomalyco/blood)、Clang 16+ 和 Make。项目不锁定本地 Blood 版本，开发前也无需升级。构建后的 CLI 不需要 Python；只有编码 MP4 才需要 `PATH` 上带 `libx264` 的 FFmpeg。

在 Linux 上从源码运行 `make vulkan`，可将实验性的 [Vulkan 预览](docs/vulkan-clay.md)和[可续渲的工程终稿](docs/vulkan-finals.md)编入一个 `bloodforge` 可执行文件。终稿支持镜头表中选定的 1–64 帧，另有场景及计算量限制。不需要 BloodForge 附带的模块；显式使用 Vulkan 渲染时仍需要系统加载器和驱动。默认仍使用 CPU。目前仅在 Mesa llvmpipe 上验证，尚未验证实体 GPU 或发布包。

```sh
make
mkdir -p out

bin/bloodforge examples/beacon.bf > out/beacon.json
bin/bloodforge stage inspect examples/room/room.bfs.json
bin/bloodforge stage snapshot examples/room/room.bfs.json --clay --camera Wide -o out/room.png
bin/bloodforge stage video examples/room/room.bfs.json --clay --camera Follow --end 0.5 -o out/room.mp4
```

在源码目录中执行 `make` 后，`sh bloodforge` 会将参数原样传给 `bin/bloodforge`。

当前源码版的 `bin/bloodforge capabilities` 会报告此环境中已就绪的渲染方式。自动化可使用 [`--json`](pages/index.md#environment-capabilities-source-builds)；两种形式都不需要场景，也不会改变后端选择。

## 直接渲染 `.blend`

```sh
bloodforge stage inspect /path/to/scene.blend
bloodforge stage beauty /path/to/scene.blend --width 800 --spp 24 -o native.png
```

以上命令使用已安装的二进制（或 `make` 生成的 `bin/bloodforge`）。单帧渲染默认使用保存的活动摄影机与画幅比例。预览模式及输入范围见 [Stage 指南](stage/README.md)。

v0.10.0 的 `stage preflight` 可先检查指定预览模式是否接受 `.blend`，不启动渲染、图形设备或编码器。`stage video` 还可从受支持的 `.blend` 视频时间线导出[逐帧对齐的线性深度](stage/README.md#aligned-linear-depth-source-build)、[摄影机空间法线](stage/README.md#aligned-camera-space-normals-source-build)和[物体 ID](stage/README.md#aligned-object-ids-source-build)，无需 FFmpeg。这三种数据通道会[跳过受支持的静态直连 Glass BSDF 面](stage/README.md#data-pass-surface-policy)，其余面保留为基础网格几何。

对于带有已保存的摄影机切换或直接网格位移关键帧、且满足渲染限制的 Blender 5.2 `.blend` 场景，v0.10.0 的 [`stage finals`](stage/README.md#resumable-path-traced-finals-source-build) 可试跑首、中、末帧估时，输出线性 EXR 序列，并在恢复时保留已校验的帧。

v0.10.0也为符合限制的 Blender 4.5 场景提供对齐的 CPU 数据通道和 `stage finals`。场景须有保存的摄影机时间线；受支持的网格为本地、无父级的基础网格，可使用直接位移和常量布尔渲染显隐关键帧。

## 兼容范围与限制

- **原生 `.blend` 目前只读。** Stage 读取受支持的已保存网格、灯光、透视摄影机和基础材质。静帧支持[有限的静态网格倒角](stage/README.md#static-mesh-bevels)。在静态场景中，原生白模和彩色视频在相机绑定标记帧硬切，并支持直接设置的位置与 XYZ 欧拉旋转整帧关键帧，插值可用常量、线性或贝塞尔。不求值通用 Blender 动画、其他修改器、约束或任意材质节点图。检查命令会列出不支持或被近似的内容；渲染结果不保证与 Cycles 一致。
- Stage 可检查 `.blend`、`.bfs.json` 和文档约定的 [GLB 子集](stage/README.md#exchange-limits)。只有 `.bfs.json` 工程可导出为 GLB；不支持渲染或转存 GLB。
- `bloodforge INPUT.bf` 将网格 JSON 写到标准输出。没有顶层 `build`、`inspect` 或 `convert` 子命令，不输出 OBJ、STL 或 `.blend`。不支持旧版或 gzip 压缩的 Blender 文件、直出路径追踪 MP4、外观配置文件或降噪。

## 文档与开发

- [仓库目录与文件说明](docs/repository-layout.zh-CN.md)
- [原生运行范围与渲染限制](docs/native-migration.md)
- [后续规划](PLAN.md)
- [命令行手册](pages/index.md)
- [BloodForge Agent 技能](skills/bloodforge/SKILL.md)
- [Stage 使用指南](stage/README.md) · [`.bf` 几何脚本](core/README.md)
- [渲染模式设计](stage/render-modes-design.md) · [更新日志](CHANGELOG.md) · [贡献指南](CONTRIBUTING.md)

使用 `make test` 运行原生测试和仅依赖 Python 标准库的 CLI 测试。不需要虚拟环境或安装 Python 包；测试工具详见[贡献指南](CONTRIBUTING.md)。

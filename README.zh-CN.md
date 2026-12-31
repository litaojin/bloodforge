# BloodForge

[English](README.md) · **简体中文**

BloodForge 是面向视频制作的脚本式 3D 搭景和预演工具。几何核心用 Blood 编写。Stage **不需要安装 Blender 或 `bpy`**，即可打开受支持的 Blender 文件、检查场景并渲染图片与视频。

## 让 Agent 安装

将下面的提示词复制给能操作终端的 Agent，安装公开的 [v0.8.0 预发布版](https://github.com/litaojin/bloodforge/releases/tag/v0.8.0)，或参照[手动安装](pages/index.md#手动安装发布版)。提供 Linux x86-64、Linux ARM64 和 Apple Silicon macOS 压缩包，不提供 Windows 或 Intel Mac 版。每个包仅含一个 `bloodforge` 可执行程序。[原生 CPU 验证环境](docs/candidate-package-validation.md)为两种 Linux 架构的 Ubuntu Base 24.04.4，以及 Apple Silicon 的 macOS 26.7.1。Mac 二进制为 ad hoc 签名，未公证；请保持系统安全保护开启。

```text
请从 https://github.com/litaojin/bloodforge 安装 BloodForge，并读取和加载产品技能 skills/bloodforge/SKILL.md。请实际安装，不要只列命令。

1. 检测我的操作系统、系统版本和 CPU 架构，无需登录即可从官方 v0.8.0 发布页下载匹配的二进制压缩包和共用的 SHA256SUMS。如果该版本未发布、没有兼容构建或下载失败，停止并说明原因。不要索要凭证，也不要擅自换用其他版本。
2. 用 SHA256SUMS 中与压缩包文件名完全匹配的条目校验后再解压，包内应只有 bloodforge。在用户可写位置安装，不用 sudo，未经允许不覆盖已有程序。使用发布的二进制，不用源码启动脚本。Mac 版未公证，不更改系统安全设置。原生命令不需要 Python、Blender 或 Blood 编译器；只有 MP4 需要 PATH 上带 libx264 的 FFmpeg。Linux 光照彩色另需所选 EGL/OpenGL 驱动。
3. 从包含这份 README 的仓库版本读取产品技能，不使用 v0.8.0 二进制标签中的旧版技能。按你的技能机制在当前配置中注册并加载它。不支持持久化技能时，在当前会话读取并遵循，并明确告诉我没有持久安装。
4. 在与源码无关的目录用安装好的程序对 v0.8.0 标签下的公开夹具 `core/tests/fixtures/color.blend` 执行 `stage inspect`，确认返回场景 JSON。报告安装所用的发布标签、程序路径、技能状态和实际验证结果。然后按技能处理我指定的场景；若我还没提供场景，给一条可直接运行的命令。
```

## v0.8.0 功能

- 用 `.bf` 脚本生成参数化网格，用 `.bfs.json` 工程组织场景、灯光、摄影机和运动轨道。
- Blender 4.5 `stage video` 预览支持保存的切镜、焦距关键帧、物体变换和显隐，以及部分刚性骨骼父子关系、网格相对形态键和 POLY 生长动画。硬件预览用 `--lit-color --backend egl`，CPU 彩色预览用 `--color`。无相机时不会自行添加机位。请检查文字省略和回退到基础网格的提示；这不是 Cycles 或完整依赖图求值。
- 直接检查 Blender 4.5 LTS 和 5.2 的 `.blend` 文件，也可用保存的相机渲染基础网格白模、无光照彩色静帧或路径追踪 Beauty 静帧；支持未压缩和 Zstandard 压缩。彩色和 Beauty 静帧支持使用保存的渲染 UV 图层对简单的内嵌 sRGB PNG/JPEG 基础颜色贴图采样。Stage 直接读取场景，无需转成 GLB 或另配外观文件。
- Blender 5.3 支持原始及 Zstandard 文件检查和 CPU 白模、无光照彩色预览。视频按保存机位切镜，支持单层普通空物体带动网格子物体，读取位置及可选的四元数关键帧（单位缩放、无增量变换、约束、驱动或 NLA）。网格局部顶点保持不变。支持预览范围内的两段倒角及开口无端盖圆截面三维 POLY 曲线。文字会跳过并提示。Linux GPU 视频用 `--lit-color --backend egl` 替代 `--color`。局部网格只上传一次，随姿态更新模型矩阵和阴影，使用固定预览灯，不等同于 Cycles 光照。不支持任意对象动画。较长的可信片段可用 `--extended-work`。
- Linux Blender 5.2 光照彩色视频可读取一个[保存的太阳光](docs/native-migration.md#blender-52-saved-sun--blender-52-保存的太阳光)，使用其方向、颜色、强度和硬阴影。无可见太阳光时沿用内置预览光源，不等同于 Cycles 或 Eevee 光照。
- Blender 5.2 LTS 支持本地无父级网格的有限位移关键帧，适用于 CPU 白模／彩色、Linux EGL 光照彩色、三个 CPU 数据通道和可续跑的 EXR 终稿；保留保存切镜。详细限制见[命令行手册](pages/index.md)。
- 将 `.bfs.json` 工程导出为 GLB，并检查约定范围内的 GLB 文件。
- 源码版支持 `stage video --shots` 按[原生镜头表](stage/README.md)切镜（不含 v0.8.0）。
- [《夜班》](stage/README.md#night-shift)：用原生工程生成三镜短片，比较两次独立重拍（源码版）。
- 源码版按同一镜头表导出 [CPU 深度、相机空间法线与对象 ID](stage/README.md#project-numeric-passes-source-build)，无需 FFmpeg。
- 源码版可用 `stage finals PROJECT.bfs.json --shots` [按镜头表做 CPU 路径追踪](stage/README.md#project-finals-source-build)，续跑线性 EXR 序列时保留已校验的帧。仅支持不透明纯色材质和固定棚拍光照。
- 源码版支持[事件关键帧](stage/README.md#event-keys-source-build)，可用 `stage inspect PROJECT.bfs.json --frame 108` 检查工程姿态。
- 为 `.bfs.json` 工程渲染白模预览，为受支持的 `.blend` 渲染白模或无光照彩色预览，也可用内置 CPU 路径追踪器渲染 Blender 单帧。[秋林书房示例](examples/autumn/README.md)说明如何直接使用私有 `.blend` 场景。

## 从源码开始

从源码构建时，使用当前 `PATH` 上的 [Blood](https://github.com/anomalyco/blood)、Clang 16+ 和 Make。项目不锁定本地 Blood 版本，开发前也无需升级。构建后的 CLI 不需要 Python；只有编码 MP4 才需要 `PATH` 上带 `libx264` 的 FFmpeg。

```sh
make
mkdir -p out

bin/bloodforge examples/beacon.bf > out/beacon.json
bin/bloodforge stage inspect examples/room/room.bfs.json
bin/bloodforge stage snapshot examples/room/room.bfs.json --clay --camera Wide -o out/room.png
bin/bloodforge stage video examples/room/room.bfs.json --clay --camera Follow --end 0.5 -o out/room.mp4
```

在源码目录中执行 `make` 后，`sh bloodforge` 会将参数原样传给 `bin/bloodforge`。

## 直接渲染 `.blend`

```sh
bloodforge stage inspect /path/to/scene.blend
bloodforge stage beauty /path/to/scene.blend --width 800 --spp 24 -o native.png
```

以上命令使用已安装的二进制（或 `make` 生成的 `bin/bloodforge`）。单帧渲染默认使用保存的活动摄影机与画幅比例。预览模式及输入范围见 [Stage 指南](stage/README.md)。

v0.8.0 的 `stage preflight` 可先检查指定预览模式是否接受 `.blend`，不启动渲染、图形设备或编码器。`stage video` 还可从受支持的 `.blend` 视频时间线导出[逐帧对齐的线性深度](stage/README.md#aligned-linear-depth-source-build)、[摄影机空间法线](stage/README.md#aligned-camera-space-normals-source-build)和[物体 ID](stage/README.md#aligned-object-ids-source-build)，无需 FFmpeg。这三种数据通道会[跳过受支持的静态直连 Glass BSDF 面](stage/README.md#data-pass-surface-policy)，其余面保留为基础网格几何。

对于带有已保存的摄影机切换或直接网格位移关键帧、且满足渲染限制的 Blender 5.2 `.blend` 场景，v0.8.0 的 [`stage finals`](stage/README.md#resumable-path-traced-finals-source-build) 可试跑首、中、末帧估时，输出线性 EXR 序列，并在恢复时保留已校验的帧。

v0.8.0 之后的源码构建版也为符合限制的 Blender 4.5 场景提供对齐的 CPU 数据通道和 `stage finals`。场景须有保存的摄影机时间线；受支持的网格为本地、无父级的基础网格，可使用直接位移和常量布尔渲染显隐关键帧。v0.8.0 发布包不包含此项 Blender 4.5 扩展。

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

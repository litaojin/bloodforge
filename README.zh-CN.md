# BloodForge

[English](README.md) · **简体中文**

BloodForge 是面向视频制作的脚本式 3D 搭景和预演工具。几何核心用 Blood 编写。Stage **不需要安装 Blender 或 `bpy`**，即可打开受支持的 Blender 文件、检查场景并渲染图片与视频。

## 让 Agent 安装

将下面的提示词复制给能操作终端的 Agent。[v0.5.0 预览版](https://github.com/litaojin/bloodforge/releases/tag/v0.5.0)提供 Linux x86-64 和 ARM64 单文件可执行程序，已在 Ubuntu 24.04.4 上验收。访问仓库和 Release 需要 GitHub 授权。

```text
请从 https://github.com/litaojin/bloodforge 安装 BloodForge，并读取和加载产品技能 skills/bloodforge/SKILL.md。请实际安装，不要只列命令。

1. 检测我的操作系统和 CPU 架构，从官方 Releases 下载匹配的二进制压缩包及其 SHA-256 校验值。没有有效访问权限或兼容版本时，停止并告诉我缺什么。使用已授权的 GitHub 登录，不要让我在聊天里粘贴凭证。
2. 校验归档后再解压，包内应只有 bloodforge。在用户可写位置安装，不用 sudo，未经允许不覆盖已有程序。使用发布的二进制，不用源码启动脚本。原生命令不需要 Python、Blender 或 Blood 编译器；只有 MP4 需要带 libx264 的 FFmpeg。
3. 从包含这份 README 的仓库版本读取产品技能，旧的二进制标签可能不含技能。按你的技能机制在当前配置中注册并加载它。不支持持久化技能时，在当前会话读取并遵循，并明确告诉我没有持久安装。
4. 用安装好的程序对仓库里的 `core/tests/fixtures/color.blend` 执行 `stage inspect`，确认返回场景 JSON。报告安装版本、程序路径、技能状态和实际验证结果。然后按技能处理我指定的场景；若我还没提供场景，给一条可直接运行的命令。
```

## 功能

- 用 `.bf` 脚本生成参数化网格，用 `.bfs.json` 工程组织场景、灯光、摄影机和运动轨道。
- 直接打开 Blender 5.2 的 `.blend` 文件，包括 Zstandard 压缩文件。Stage 直接读取支持的场景数据，不需要转成 GLB，也不要求另配外观文件。
- 双向交换 GLB，支持约定范围内的网格、材质、摄影机、灯光和变换动画。
- 快速渲染白模或彩模预览，也可用 Mitsuba 路径追踪与 CPU OIDN 降噪。[秋林书房示例](examples/autumn/README.md)用同一条摄影机轨迹演示搭景 `layout`、白模 `clay` 和彩模 `color`。这三种 EGL 模式目前是示例，还没有统一的 `--mode` 命令行入口。

## 从源码开始

从源码开发时，使用当前 `PATH` 上的 [Blood](https://github.com/anomalyco/blood)，以及 Clang 16+、Make 和 [`uv`](https://docs.astral.sh/uv/)。项目不锁定本地 Blood 版本，开发前也无需升级。下列源码 Stage 流程使用 Python 3.12；旧版 `.blend` 流程使用隔离的 Python 3.13 环境。只有编码 MP4 才需要 FFmpeg。

```sh
make
make stage-setup
mkdir -p out

sh bloodforge stage inspect examples/room/room.bfs.json
sh bloodforge stage snapshot examples/room/room.bfs.json --camera Wide -o out/room.png
sh bloodforge stage video examples/room/room.bfs.json --camera Follow -o out/room.mp4
```

## 直接渲染 `.blend`

```sh
bloodforge stage inspect /path/to/scene.blend
bloodforge stage beauty /path/to/scene.blend --width 800 --spp 24 -o native.png
```

以上命令使用已安装的二进制（或 `make` 生成的 `bin/bloodforge`），默认使用工程保存的活动摄影机与画幅比例。CPU 降噪与 beauty 视频仍走源码流程，详见 [Stage 指南](stage/README.md)。

## 兼容范围与限制

- **原生 `.blend` 目前只读。** Stage 读取受支持的已保存网格、灯光、透视摄影机和基础材质。原生白模和彩色视频会按绑定相机的时间线标记切镜，并采样受支持的相机关键帧，但不求值通用 Blender 动画、修改器、约束或任意材质节点图。检查命令会列出不支持或被近似的内容；渲染结果不保证与 Cycles 一致。
- Stage 使用文档约定的 [GLB 子集](stage/README.md#exchange-limits)。使用 `stage inspect` 检查 `.blend` 和 GLB，使用 `stage export` 导出 GLB。顶层 `build` 命令可将 `.bf` 几何导出为 OBJ、STL 或 JSON。

旧 `bpy` 桥和顶层 `convert` 命令已移除。检查或渲染 `.blend` 请直接用 `stage inspect` 或 `stage beauty`；导出 GLB 请对 `.bfs.json` 工程使用 `stage export`。不再提供 `.blend` 写出功能。

## 文档与开发

- [仓库目录与文件说明](docs/repository-layout.zh-CN.md)
- [原生 Blood 迁移与单程序交付目标](docs/native-migration.md)
- [后续规划](PLAN.md)
- [命令行手册](pages/index.md)
- [BloodForge Agent 技能](skills/bloodforge/SKILL.md)
- [Stage 使用指南](stage/README.md) · [`.bf` 几何脚本](core/README.md)
- [渲染模式设计](stage/render-modes-design.md) · [更新日志](CHANGELOG.md) · [贡献指南](CONTRIBUTING.md)

使用 `make test` 验证几何核心和 CLI，使用 `make native-setup native-test` 验证独立 Stage。可选渲染器的测试见贡献指南。

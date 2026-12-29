# BloodForge

[English](README.md) · **简体中文**

BloodForge 是面向视频制作的脚本式 3D 搭景和预演工具。几何核心用 Blood 编写。Stage **不需要安装 Blender 或 `bpy`**，即可打开受支持的 Blender 文件、检查场景并渲染图片与视频。

## 功能

- 用 `.bf` 脚本生成参数化网格，用 `.bfs.json` 工程组织场景、灯光、摄影机和运动轨道。
- 直接打开 Blender 5.2 的 `.blend` 文件，包括 Zstandard 压缩文件。Stage 直接读取支持的场景数据，不需要转成 GLB，也不要求另配外观文件。
- 双向交换 GLB，支持约定范围内的网格、材质、摄影机、灯光和变换动画。
- 快速渲染白模或彩模预览，也可用 Mitsuba 路径追踪与 CPU OIDN 降噪。[秋林书房示例](examples/autumn/README.md)用同一条摄影机轨迹演示搭景 `layout`、白模 `clay` 和彩模 `color`。这三种 EGL 模式目前是示例，还没有统一的 `--mode` 命令行入口。

## 快速开始

已验证的平台是 Linux x86-64。使用当前 `PATH` 上的 [Blood](https://github.com/anomalyco/blood)，以及 Clang 16+、Make 和 [`uv`](https://docs.astral.sh/uv/)。项目不锁定本地 Blood 版本，开发前也无需升级。Stage 的常规环境使用 Python 3.12，直接读取 `.blend` 使用隔离的 Python 3.13 环境。只有编码 MP4 才需要 FFmpeg。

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
make native-setup
sh bloodforge stage inspect /path/to/scene.blend
sh bloodforge stage beauty /path/to/scene.blend --width 800 --spp 24 -o out/native.png
```

默认使用工程保存的活动摄影机和画幅比例，可手动覆盖。需要 CPU 降噪时，运行 `make denoise-setup`，然后给 `stage beauty` 或 `stage video --beauty` 加上 `--denoise`。

## 兼容范围与限制

- **原生 `.blend` 目前只读。** Stage 读取受支持的已保存网格、灯光、透视摄影机和基础材质，不求值 Blender 的修改器、约束、动画或任意材质节点图。检查命令会列出不支持或被近似的内容；渲染结果不保证与 Cycles 一致。
- Stage 使用文档约定的 [GLB 子集](stage/README.md#exchange-limits)。使用 `stage inspect` 检查 `.blend` 和 GLB，使用 `stage export` 导出 GLB。顶层 `build` 命令可将 `.bf` 几何导出为 OBJ、STL 或 JSON。

旧 `bpy` 桥和顶层 `convert` 命令已移除。检查或渲染 `.blend` 请直接用 `stage inspect` 或 `stage beauty`；导出 GLB 请对 `.bfs.json` 工程使用 `stage export`。不再提供 `.blend` 写出功能。

## 文档与开发

- [仓库目录与文件说明](docs/repository-layout.zh-CN.md)
- [原生 Blood 迁移与单程序交付目标](docs/native-migration.md)
- [后续规划](PLAN.md)
- [Stage 使用指南](stage/README.md) · [`.bf` 几何脚本](core/README.md)
- [渲染模式设计](stage/render-modes-design.md) · [更新日志](CHANGELOG.md) · [贡献指南](CONTRIBUTING.md)

使用 `make test` 验证几何核心和 CLI，使用 `make native-setup native-test` 验证独立 Stage。可选渲染器的测试见贡献指南。

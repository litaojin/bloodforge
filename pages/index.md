# BloodForge 命令行手册

**简体中文** · [English](cli.en.md) · [项目首页](../README.zh-CN.md) · [v0.6.0 发布页](https://github.com/litaojin/bloodforge/releases/tag/v0.6.0)

本手册适用于公开预览版的 **v0.6.0 原生可执行文件**，目标平台为 Ubuntu 24.04 Linux x86-64（`x86_64`）和 ARM64（`aarch64`）。不提供 Windows 或 macOS 版本。无需登录 GitHub 即可下载匹配的压缩包和共用的 `SHA256SUMS`，按完全匹配的文件名校验后再解压。下文的 `bloodforge` 指解出的程序（不在 `PATH` 时，用 `./bloodforge` 或绝对路径），不是源码目录里的同名脚本。

原生命令不需要 Python、Blender 或 Blood；只有 MP4 编码需要 `PATH` 上带 `libx264` 的 FFmpeg。先创建输出目录，不要复用已有的输出文件名。

## 命令速查

| 要做什么 | 命令 | 输出 |
|---|---|---|
| 检查场景 | `bloodforge stage inspect INPUT [--time SECONDS]` | JSON 写到标准输出 |
| 白模或彩色预览 | `bloodforge stage snapshot SCENE.blend --clay -o OUT.png` | PNG；将 `--clay` 换为 `--color` 可选无光照彩色 |
| 单帧离线路径追踪 | `bloodforge stage beauty SCENE.blend -o OUT.png` | PNG |
| 白模或彩色相机视频 | `bloodforge stage video ANIMATED.blend --color -o OUT.mp4` | H.264 MP4；也可用 `--clay` |
| 导出 GLB | `bloodforge stage export PROJECT.bfs.json -o OUT.glb` | GLB |
| 运行参数化网格脚本 | `bloodforge INPUT.bf` | 网格 JSON 写到标准输出 |

## Blender 场景：检查、单帧与视频

```sh
bloodforge stage inspect 'Scene.blend' > 'scene.json'
bloodforge stage snapshot 'Scene.blend' --clay --width 640 -o 'clay.png'
bloodforge stage snapshot 'Scene.blend' --color --width 640 -o 'color.png'
bloodforge stage beauty 'Scene.blend' --width 640 --spp 24 --depth 4 -o 'beauty.png'
bloodforge stage video 'Animated.blend' --color --width 640 -o 'preview.mp4'
```

- **检查**支持 `.blend`、`.bfs.json`、`.glb`。`.blend` 报告已保存的场景、相机、帧范围与对象清单；不是任意时间点的动画求值。`--time` 用于 `.bfs.json` 或 GLB 的受支持时间采样。
- **单帧**用保存时的当前帧。`--width W`、`--height H` 可指定尺寸，只填一项时按保存的画幅计算另一项；`--camera NAME` 可选其他已保存的透视相机。`--clay` 用于检查几何与构图，`--color` 显示支持的无光照底色与内嵌贴图。两种模式只选一种。
- **Beauty** 支持 `--spp N`（每像素采样数）、`--depth N`（路径深度）、`--threads N`（1–64，默认自动）、`--exposure STOPS`。渲染使用 BloodForge 的近似材质和灯光，不保证与 Cycles 一致。不支持 `--look`、`--denoise` 或 beauty 视频。
- **视频**跟随绑定相机的时间线标记，在标记帧硬切，不混合。最早符合条件的标记也决定该标记帧之前的开场镜头。未绑定相机的标记及绑定到静态设为渲染隐藏的相机的标记不会触发切镜；同帧有多个符合条件的标记时，按保存顺序取第一个。关闭切换或没有符合条件的标记时，使用保存的活动相机。不要传 `--camera`：实际采样的相机须是本地、无父级、无约束的透视相机。
- **相机运动**只支持静态场景中直接设置的 `location` 和 XYZ 欧拉旋转整帧关键帧，可用常量、线性或贝塞尔插值。贝塞尔插值使用保存的控制柄，每段的插值方式由较早的关键帧决定。不支持分数帧关键帧、驱动器、NLA 或镜头参数动画。
- **视频范围**默认涵盖整个保存的时间线，按保存的整数帧率输出。`--time SECONDS` 和 `--end SECONDS` 均相对于起始帧；起点必须对齐整帧，结束时间不含该时刻，宽高必须为偶数。输出的 MP4 不含音频。

`stage inspect`、`stage snapshot --clay` / `--color` 和 `stage beauty` 只读打开 Blender 4.5 LTS 和 5.2 的小端 64 位 `.blend` 文件，支持未压缩和 Zstandard 压缩，无需转 GLB 或提供 `look.json`。彩色静帧支持使用保存的渲染 UV 图层对直接连接的内嵌 sRGB PNG/JPEG 基础颜色贴图采样。4.5 遇到不支持的绑定时会报告材质名并使用保存的颜色，不打开外部图片。其他 `.blend` 渲染模式要求 5.2。静帧支持单个带重叠限制、3 或 5 段的静态网格角度／偏移倒角；不求值其他修改器、任意节点图或通用 Blender 动画。

## BloodForge 工程和 GLB

从仓库根目录运行以下例子；`out/` 中请使用未占用的文件名。`.bfs.json` 并非单文件场景，需保留工程引用的资产。

```sh
mkdir -p out
bloodforge examples/beacon.bf > out/beacon.json
bloodforge stage inspect examples/room/room.bfs.json --time 1.5
bloodforge stage snapshot examples/room/room.bfs.json --clay --camera Wide -o out/room.png
bloodforge stage video examples/room/room.bfs.json --clay --camera Follow --end 0.5 -o out/follow.mp4
bloodforge stage export examples/room/room.bfs.json -o out/room.glb
bloodforge stage inspect out/room.glb --time 1.5
```

`.bfs.json` 预览须指定 `--clay` 和 `--camera`。Stage 支持 GLB 检查和 `.bfs.json` → GLB 导出，不支持渲染或转存 GLB。直接运行 `.bf` 脚本会输出网格 JSON；没有顶层 `build` 或 `inspect` 子命令，也不输出 OBJ 或 STL。格式限制见 [Stage 指南](../stage/README.md)。

## 常见问题

- **找不到命令**：检查架构和安装路径，或用解压后的程序绝对路径运行；不要误用源码启动脚本。
- **不支持选项**：原生渲染示例使用 `--width 640` 这种分开的写法，不用 `--width=640`。预览明确指定 `--clay` 或 `--color`。
- **MP4 失败**：确认 FFmpeg 有 `libx264`、画面宽高为偶数，并检查相机和帧范围。若提示超出工作量限制，缩短片段或降低分辨率。
- **排查失败**：检查退出状态和标准错误。不要把已有输出文件当成本次产物。

[BloodForge Agent 技能](../skills/bloodforge/SKILL.md) · [原生能力与限制](../docs/native-migration.md)

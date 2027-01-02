# BloodForge 命令行手册

**简体中文** · [English](cli.en.md) · [项目首页](../README.zh-CN.md) · [v0.10.0 发布页](https://github.com/litaojin/bloodforge/releases/tag/v0.10.0)

本手册适用于 **v0.10.0 预发布版**的原生可执行文件。下文的 `bloodforge` 指解压出的程序，不是源码目录中的同名脚本。原生命令不需要 Python、Blender 或 Blood 编译器。只有 MP4 编码需要 `PATH` 上带 `libx264` 的 FFmpeg；Linux 光照彩色另需 EGL/OpenGL 驱动。

## 手动安装发布版

[v0.10.0 发布页](https://github.com/litaojin/bloodforge/releases/tag/v0.10.0)提供 **Linux x86_64、Linux ARM64 和 macOS ARM64** 原生 CLI 包。按发布页的平台表和安装代码操作，下载对应的校验文件。每个 CLI 包只含 `bloodforge`，不捆绑 FFmpeg。

CPU 终稿无需 GPU。仅在试用**单卡工程终稿**时，才需按 `SHA256SUMS` 中对应文件名另行校验 `bloodforge-v0.10.0-linux-x86_64-cuda-sm89.tar.gz`，将唯一文件 `bloodforge-cuda-v1.so` 放在实际可执行文件旁，不覆盖已有文件。需要 NVIDIA SM 8.9、兼容驱动、NVML 和 CUDA 13 共享运行库。 运行 `stage finals PROJECT.bfs.json --shots` 前，将 `CUDA_VISIBLE_DEVICES` 设为一张获准使用的空闲卡的完整 UUID 并导出，再加 `--backend cuda --device "$CUDA_VISIBLE_DEVICES"`，去掉 `--threads`。`--probe` 也会用卡。不自动回退，不支持 `.blend` CUDA 渲染或跨后端续跑。

在空目录下载匹配的归档和校验文件，然后运行[发布页的安装代码](https://github.com/litaojin/bloodforge/releases/tag/v0.10.0)。无需登录或 `sudo`；它不会覆盖现有安装。安装后直接使用 `~/.local/opt/bloodforge/v0.10.0/bloodforge` 或将其目录加入 `PATH`。此版本没有独立的 `--version`；用已校验的归档确定版本，再执行下方检查。

**Hermes 持久安装示例：**运行 `hermes skills install https://raw.githubusercontent.com/litaojin/bloodforge/main/skills/bloodforge/SKILL.md`，再在新进程运行 `hermes skills list`，确认 `bloodforge` 已启用。随后在会话中加载它。CLI 压缩包不含 Skill。

可用发布版完成[《夜班》单镜重拍](night-shift-retake.md)，从制作预览到修订一镜。

## Blender 检查和静帧

在源码树之外新建并进入一个输出目录，将 `fixtures` 设为 v0.10.0 [公开夹具目录](https://github.com/litaojin/bloodforge/tree/v0.10.0/core/tests/fixtures)的绝对路径。此目录可来自发布页的源码压缩包，无需构建。输出均用未占用的路径；第一条应写出场景 JSON。

```sh
bloodforge stage inspect "$fixtures/color.blend" > scene.json
bloodforge stage snapshot "$fixtures/color.blend" --clay --width 160 -o clay.png
bloodforge stage snapshot "$fixtures/color.blend" --color --width 160 -o color.png
bloodforge stage beauty "$fixtures/beauty-point.blend" --width 160 --spp 4 --depth 2 -o beauty.png
```

- `stage inspect` 读取 `.blend`、`.bfs.json` 或 `.glb`。对 `.blend` 只报告保存的场景和物体等清单；`--time` 用于受支持的工程和 GLB 时间线，不是 Blender 动画求值。
- 静帧默认使用保存的当前帧和活动透视相机；可用 `--camera NAME` 选其他保存相机，只给宽或高时按保存的画幅计算另一项。Clay 检查构图和几何；Color 支持有限的内嵌 PNG/JPEG 底色贴图。Beauty 为 CPU 路径追踪静帧，可调采样数、路径深度、线程和曝光；并非 Cycles。
- 原生读取只读。Blender 4.5 LTS、5.2 和 5.3 的各模式范围不同；4.5 和 5.3 的部分动画另见 [Stage 指南](../stage/README.md#direct-blender-file-input)。静帧支持有限的 2、3 或 5 段[静态网格倒角](../stage/README.md#static-mesh-bevels)；不支持任意修改器、约束或材质节点图。

### 无相机网格的固定构图

```sh
bloodforge stage snapshot "$fixtures/fixed-clay.blend" --clay \
  --fixed-camera 2,-8,3,0,0,1.5,43 --width 144 --height 96 -o fixed-clay.png
```

`--fixed-camera` 接收一个逗号分隔的参数：`EYE_X,EYE_Y,EYE_Z,TARGET_X,TARGET_Y,TARGET_Z,VFOV_DEGREES`。相机位置和目标点是 Blender 世界单位下的有限坐标。相机从指定位置看向目标，以世界 +Z 为上；不接受两点重合或视线与 Z 轴平行。镜头为无偏移透视投影，**垂直**视场角须大于 0°、小于 180°（还须满足数值限制）。水平画幅由输出尺寸和保存的像素宽高比决定。近、远裁剪面分别位于视线深度 0.01 和 10000 Blender 单位处。

此选项仅适用于原生 `.blend` 的静态网格白模静帧（`stage snapshot --clay`），沿用已保存的场景和建模数据。不求值动画、不自动适配模型，也不会修改源文件。不能与 `--camera NAME` 同用；场景已有活动相机、绑定相机的时间线标记或本地相机对象时会拒绝固定构图。如果场景成员包含必须打开外部库才能确认内容的链接对象或集合，也会拒绝。固定构图的三角剖分支持最多 1024 个角点的网格面，并受整张静帧的计算量上限约束。省略选项时，正常使用保存相机，无相机时仍照常报错。彩色静帧、Beauty、视频和终稿均不接受此选项。

<a id="environment-capabilities-source-builds"></a>

## 环境能力（源码构建）

```sh
bin/bloodforge capabilities
bin/bloodforge capabilities --json
```

无需场景。CPU 静帧、EXR 终稿和三个数值通道不依赖 FFmpeg 或 GPU。为验证 MP4 是否就绪，探测使用 `PATH` 上的 `ffmpeg` 和 `libx264` 编码一帧 H.264，再解码校验；总限时三秒，不生成文件，也不需要 FFprobe。Linux 上分别执行限时的微型绘制或计算并回读结果，检查严格的 EGL/OpenGL、Vulkan 光栅化各路径和 Vulkan 终稿计算。软件后端验证成功不代表硬件可用。Vulkan 计算探测仅检查基本管线，不验证可选点光或场景特性。CUDA 会列出，但不探测。

如果 `SIGINT` 或 `SIGTERM` 中断 FFmpeg 探测，BloodForge 会先清理自身启动的 FFmpeg 进程组，再由该信号终止，不输出报告。收到 `SIGKILL` 时无法执行清理；主动离开该进程组的辅助进程也不在清理范围内。

JSON v1 包含 `schema_version`、`backends`、`encoder` 和 `modes`。用后端 `id` 和模式的 `(id, backend)` 作为键。每种模式列出命令 `route`、输入 `inputs`（`blend`、`project` 或 `project-shots`）、输出 `output`、状态 `status`、原因 `reason`、说明 `detail` 和输入准入 `input_admission`。后端或编码器都可能阻止该模式，两项检查结果可单独查看。Vulkan 光栅化后端摘要取自白模静帧；彩色静帧、白模视频和彩色视频分别检查各自的绘制或会话路径。`ready` 表示内置或通过小规模探测，`unsupported` 表示环境条件不满足，`unverified` 表示未检查或未能确认。自动化应匹配 `reason`，而非说明文字 `detail` 或设备名称。生成报告即退出 0，即使部分模式不可用；用法错误退出 2 且不输出报告。

`.blend` 彩色 MP4 的两个条目（`color-video`，后端为 `vulkan-raster` 或 `vulkan-raster-software`）要求在同一个彩色视频会话中用合成的打包纹理绘制并回读两帧 8×8 图像，确认两帧均符合预期（每个后端限时四秒），并通过独立的 FFmpeg 编解码检查。旧模块可能通过白模视频和彩色静帧探测，却缺少彩色视频会话 ABI；可用 `make vulkan` 重新构建。这只验证当前环境，不保证任何指定场景能通过准入，也不表示默认选择 Vulkan。

对于 Vulkan 终稿，`finals-frame` 报告单帧微型计算探测结果。`finals-sequence` 列出[有明确限额的原生工程渲染路径](../docs/vulkan-finals.md)，但即使单帧就绪，序列仍为 `unverified`（`not_probed`）：本命令不验证序列准入、发布或续跑。前置条件的诊断见对应的计算后端条目。软件 Vulkan 的结果不能证明硬件可用。

所有路径的准入均为 `input-dependent`。此命令不打开场景，不生成成品或断点，不使用渲染缓存，也不改变默认后端或回退规则。要验证**指定的 `.blend` 文件能否进入受支持的预览路径**，请使用相同模式和参数执行 `stage preflight`。两者都不保证整项任务符合预算或与 Blender 画面一致。

## 视频预检和 MP4

预检与视频使用同样的模式、裁剪和尺寸；下面的样例输出七帧 H.264 视频（160×96，4 fps）。将两条命令的 `--color` 同时换为 `--clay` 可验证白模。Linux 带光照模式用 `--lit-color --backend egl`（严格硬件，不自动回退）或 `--lit-color --backend egl-software`（显式软件）。macOS 不支持 EGL 渲染。

```sh
shot="$fixtures/camera-cuts-three-shot.blend"
bloodforge stage preflight "$shot" --color --time .5 --end 2.25 --width 160 --height 96
bloodforge stage video "$shot" --color --time .5 --end 2.25 --width 160 --height 96 -o preview.mp4
```

- [预检](../stage/README.md#blender-video-preflight-source-builds)只检查输入能否进入该模式：输出 JSON，接受退出 0，拒绝退出 1，用法错误退出 2 且无 JSON。不写输出、不渲染、不访问图形设备、不启动 FFmpeg。它不保证后续工作预算、设备、编码或画面匹配。
- `.blend` 视频不传 `--camera`，沿用保存相机和绑定时间线标记的硬切。`--time` 与 `--end` 相对于保存的起始帧，起点须对齐整帧，结束时刻不含在内；宽高须为偶数。MP4 不含音频。
- 对 Blender 5.2 LTS 原始或 Zstandard 保存文件，CPU 白模／彩色及 Linux EGL 光照彩色支持受限的本地无父级基础网格直接 `location` 整帧键（常量、线性或贝塞尔）。保留静态旋转和缩放；不新增旋转或缩放动画、骨骼、通用父级、约束、驱动或 NLA。Linux EGL 可用一个符合条件的保存 Sun，无可见 Sun 时保留默认预览光；不等于 Blender 光照。

## 对齐的数据通道

三个 CPU `.blend` 导出分别运行；与同设置的预览对齐保存帧、机位和切镜，但各自只写一个数据文件，不需要 FFmpeg。线性深度沿相机 −Z，以米为单位；法线是相机空间几何法线；对象 ID 是保存对象的整数标识。支持上述 5.2 位移子集，且须满足[首个不透明表面及输出格式约定](../stage/README.md#data-pass-surface-policy)；它不是玻璃折射求值。

Blender 4.5 的数据通道与 CPU 终稿比预览限制更多：使用保存的相机时间线与本地无父级基础网格，有限支持直接位移及常量布尔渲染显隐关键帧。

```sh
bloodforge stage video "$shot" --linear-depth --time .5 --end 2.25 --width 160 --height 96 -o shot.bdepth
bloodforge stage video "$shot" --camera-normals --time .5 --end 2.25 --width 160 --height 96 -o shot.bnormals
bloodforge stage video "$shot" --object-ids --time .5 --end 2.25 --width 160 --height 96 -o shot.bids
```

## 可续跑的线性 EXR 终稿

`--probe` 按同样设置试跑首、中、末帧，输出估时 JSON，不发布文件；它不是视频预检。实际渲染输出有序的线性浮点 EXR 到新目录。5.2 网格位移受[终稿自身的场景和工作量限制](../stage/README.md#resumable-path-traced-finals-source-build)，不等同于预览能力。

```sh
bloodforge stage finals "$shot" --time .5 --end 2.25 --width 160 --height 96 --spp 4 --depth 2 --probe
bloodforge stage finals "$shot" --time .5 --end 2.25 --width 160 --height 96 --spp 4 --depth 2 -o finals
```

若出片中断，等原进程停止后，使用相同二进制、输入字节、参数和目录续跑。已验证的帧不重写，损坏或不匹配的帧不会被覆盖。不要删除活动作业的锁；需要审看片时单独编码 MP4。

```sh
bloodforge stage finals "$shot" --time .5 --end 2.25 --width 160 --height 96 --spp 4 --depth 2 --resume -o finals
```

在 v0.10.0 源码根目录使用已安装的程序。[工程终稿](../stage/README.md#project-finals-source-build) 在 CPU 上按镜头表、事件关键帧和父子层级采样。使用刚性机位与不透明材质；可选一个无范围限制的点光和一个方向光。PNG/JPEG 基色纹理需指定 `uv_axes`，续跑须保留贴图原始字节。起止秒数须对齐整帧，不含结束帧。将 `--probe` 换成 `-o night-job` 开始渲染，中断后换成 `--resume -o night-job`，不要改动工程或 `.bf` 文件的任何字节。

```sh
bloodforge stage inspect examples/night-shift/night.bfs.json --frame 108
bloodforge stage finals examples/night-shift/night.bfs.json --shots --width 320 --height 180 --spp 4 --depth 2 --threads 4 --probe
```

## 命令速查

| 要做什么 | 命令 | 输出 |
|---|---|---|
| 检查场景 | `bloodforge stage inspect INPUT [--time SECONDS]` | JSON 写到标准输出 |
| 白模或彩色预览 | `bloodforge stage snapshot SCENE.blend --clay -o OUT.png` | PNG；将 `--clay` 换为 `--color` 可选无光照彩色 |
| 单帧离线路径追踪 | `bloodforge stage beauty SCENE.blend -o OUT.png` | PNG |
| 白模或彩色相机视频 | `bloodforge stage video ANIMATED.blend --color -o OUT.mp4` | H.264 MP4；也可用 `--clay` |
| 导出 GLB | `bloodforge stage export PROJECT.bfs.json -o OUT.glb` | GLB |
| 运行参数化网格脚本 | `bloodforge INPUT.bf` | 网格 JSON 写到标准输出 |
| 视频准入检查 | `bloodforge stage preflight SCENE.blend --color` | JSON，不渲染 |
| 环境能力检查（源码版） | `bloodforge capabilities [--json]` | 环境就绪报告，无需场景 |
| 对齐数据通道 | `bloodforge stage video SCENE.blend --linear-depth -o OUT.bdepth` | 另有 `--camera-normals`、`--object-ids` |
| 路径追踪终稿 | `bloodforge stage finals SCENE.blend -o OUT_DIR` | 带检查点的线性 EXR 序列 |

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

上述工程白模预览指定 `--clay` 和 `--camera`。Stage 支持 GLB 检查和 `.bfs.json` → GLB 导出，不支持渲染或转存 GLB。直接运行 `.bf` 脚本会输出网格 JSON；没有顶层 `build` 或 `inspect` 子命令，也不输出 OBJ 或 STL。格式限制见 [Stage 指南](../stage/README.md)。

工程视频可用 `--shots` 替代 `--camera NAME`，按[镜头表](../stage/README.md)切换机位。`--time`、`--end` 用秒表示且须对齐整帧，结束帧不含在内，裁剪不重置动作。

`bloodforge stage video PROJECT.bfs.json --shots --linear-depth --width 320 --height 180 -o edit.bdepth` 输出轴向米制深度。改用 `--camera-normals` 和 `.bnormals` 得到按绕序的相机空间法线，或 `--object-ids` 和 `.bids` 得到跨切镜和裁剪稳定的网格 ID。三次须用相同的整帧起止秒数和尺寸。`frames` 给出片内 `index`、工程帧 `source_frame`、`shot`、`camera`。[默认 CPU，Linux 可显式使用 Vulkan；刚性机位、单文件上限 512 MiB](../stage/README.md#project-numeric-passes-source-build)，不混用预览选项，无需编码器。

用 `bloodforge stage inspect PROJECT.bfs.json --frame 108` 替代 `--time`，在 `positions` 之外查看镜头 ID、机位名（无镜头表时两者均为 null）、事件帧和 3×4 世界变换矩阵。按[事件关键帧示例](../stage/README.md#event-keys-source-build)声明顶层 `"events":[{"id":"cup_lands","frame":108}]`，在需要的轨道上用 `frames` 替代 `times`，每项为整数帧或单层引用（如 `{"event":"cup_lands","offset":-1}`，即第 107 帧）。事件 ID 唯一，偏移为有符号整数，解算后的键须严格递增。时长须对应整帧，事件、键和检查帧均在 `[0, duration × fps)` 内。切点仍须写整数。GLB 动画导出不支持帧轨道；源码构建可用 `bloodforge stage export PROJECT.bfs.json --frame 108 -o OUT.glb` 定格，保留该镜头的机位，不写动画。

### 动作、灯光与预览复用

[共享几何](../stage/README.md#shared-geometry-source-build)可按工程相对路径列出多个 `.bf`，对象名须全局唯一，续跑须保留所有文件。摄影机 `translation` 和 `look_at` 轨道用 `SMOOTHSTEP` 可逐键停稳，`SPLINE` 在中间键保持速度连续，但可能过冲。`light.color` 用线性 RGB，`light.intensity` 用非负数；在关键帧检查 `light_radiance`。

参数顺序见 [Stage 指南](../stage/README.md)。在**副本**中，为两个无轨道的根骨段追加 `stage ik` 输出的四条轨道；`stage attach` 输出的两条轨道则要替换目标原有的平移和旋转轨道。两者按绝对整数帧 `[start,end)` 采样，改动控制节点后须重新烘焙；不是实时约束，也不检查碰撞。

无贴图工程用 `stage video --shots --lit-color --backend egl` 时，可加 `--shot-cache DIR`，使用专用可信目录，每次指定新的 MP4 路径。成功后查看 `bloodforge shot:` 诊断。命中仍需初始化硬件并用 FFmpeg 编码；请为 RGB 帧预留空间，缓存不自动清理。

在终稿专用副本中，`finals_look` 可设置间接环境光颜色和强度、EXR 输出前的曝光补偿，以及替代点光的圆盘光源。其他工程命令拒绝此字段。修改后另开作业。

### 导演审片

保留干净整片，不重新渲染。使用带镜头表的原生工程和[配套样例及限制](../stage/README.md#director-review-source-build)。`notes.json` 版本 1 的 `framing` 按镜头 ID 逐一填写景别；`cues` 用连续半开区间 `[start,end)` 覆盖整片，填写 `action` 和 `check`，端点可写整数帧或事件加一层整数偏移。`contact` 指定一个事件、接触物和承托面。例如 144 帧、事件在第 108 帧：

```json
{"version":1,"framing":{"entry":"全景"},
 "cues":[{"start":0,"end":{"event":"cup_lands","offset":0},"action":"放下杯子","check":"运动方向"},
         {"start":108,"end":144,"action":"松手","check":"杯底贴桌"}],
 "contact":{"event":"cup_lands","object":"Foot","surface":"TableTop"}}
```

```sh
bloodforge stage review examples/night-shift/night.bfs.json --notes examples/night-shift/notes.json --format json > review.json
bloodforge stage review examples/night-shift/night.bfs.json --notes examples/night-shift/notes.json --format srt > review.srt
bloodforge stage review examples/night-shift/night.bfs.json --notes examples/night-shift/notes.json --format ass --debug > debug.ass
```

任选 JSON、可编辑 SRT 或带样式 ASS；末尾加 `--debug` 显示世界坐标、逐帧位移和有符号间隙。仅支持竖直箱体或圆柱落在水平、轴对齐的箱体上，投影须完全落在台面内。从上方接近后首次接触为 `actual_frame`，须与 `expected_frame` 一致并持续到片尾。`delta_frames` 为实测减预期，延迟为正，未落地时实测和差值均为 null。看 `passed` 而非退出码。用支持中文字体的播放器在未裁剪原片上加载 ASS，白色为意图，绿色为实测通过，红色为不符。

## 常见问题

- **找不到命令**：检查架构和安装路径，或用解压后的程序绝对路径运行；不要误用源码启动脚本。
- **不支持选项**：原生渲染示例使用 `--width 640` 这种分开的写法，不用 `--width=640`。预览明确指定 `--clay` 或 `--color`。
- **MP4 失败**：确认 FFmpeg 有 `libx264`、画面宽高为偶数，并检查相机和帧范围。若提示超出工作量限制，缩短片段或降低分辨率。
- **排查失败**：检查退出状态和标准错误。不要把已有输出文件当成本次产物。

[BloodForge Agent 技能](../skills/bloodforge/SKILL.md) · [原生能力与限制](../docs/native-migration.md)

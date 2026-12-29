# 仓库目录与文件说明

[English](repository-layout.md) · **简体中文**

本文按目录说明 BloodForge 中所有受 Git 跟踪文件的用途，包括源代码、示例、测试和项目配置。本地构建产物和秋林书房的原始 Blender 工程不在此列。

```text
.github/          CI 和贡献模板
core/             Blood 几何程序及核心测试
docs/             仓库级文档
examples/         示例场景及可复现实验
pages/            面向用户的命令行手册
skills/           BloodForge 的 Agent 技能
stage/            独立场景读写、时间线和渲染
tests/            命令、文件格式和渲染回归测试
```

## 各部分如何协作

1. 发布版程序从 [`core/main.blood`](../core/main.blood) 进入，可运行 `.bf` 脚本和分派原生 Stage 命令，不需要 Python。
2. 原生 Stage 可检查 `.blend`、`.bfs.json` 和 GLB，将工程导出为 GLB，并直接渲染受支持的 `.blend`。原生 CPU 预览和单帧 beauty 在进程内运行；MP4 由 FFmpeg 编码。
3. 源码目录中的 [`bloodforge` 启动脚本](../bloodforge)还会通过 [`bloodforge.py`](../bloodforge.py) 和 [`stage/cli.py`](../stage/cli.py) 提供旧版路径，包括可选的 Mitsuba 和 OIDN 流程。这些不包含在独立发布包中。

所有受支持的场景和渲染流程都不需要 `bpy`。秋林书房的 EGL 对照渲染是示例，不是 Stage 的默认渲染器。

## 仓库根目录

| 文件 | 用途 |
|---|---|
| [`.gitignore`](../.gitignore) | 排除虚拟环境、缓存、输出目录，以及生成的或本地的场景和视频文件。 |
| [`README.md`](../README.md) | 默认英文首页，包含快速开始和兼容范围。 |
| [`README.zh-CN.md`](../README.zh-CN.md) | 简体中文首页。 |
| [`CHANGELOG.md`](../CHANGELOG.md) | 记录版本里程碑和已知限制。 |
| [`CONTRIBUTING.md`](../CONTRIBUTING.md) | 说明贡献流程、测试命令和不应提交的内容。 |
| [`PLAN.md`](../PLAN.md) | 双语版本范围、验证状态及发布包验收条件。 |
| [`Makefile`](../Makefile) | 编译 Blood 几何程序，提供环境安装和测试命令。 |
| [`bloodforge`](../bloodforge) | Shell 启动脚本，根据命令选择常规 Stage、原生读取环境或系统 Python。 |
| [`bloodforge.py`](../bloodforge.py) | Python 命令入口：调用 Blood 程序、处理 `.bf` 网格检查与 OBJ、STL、JSON 导出，或转交 Stage。 |
| [`requirements-stage.txt`](../requirements-stage.txt) | Stage 预览和图像处理所需的 NumPy、Pillow 依赖。 |
| [`requirements-native.txt`](../requirements-native.txt) | 直接只读打开 `.blend` 所需的 Blender Asset Tracer 和 Zstandard，不包含 `bpy`。 |
| [`requirements-beauty.txt`](../requirements-beauty.txt) | 可选路径追踪器所需的 Mitsuba 和 Dr.Jit。 |
| [`requirements-denoise.txt`](../requirements-denoise.txt) | `--denoise` 所用的 CPU Open Image Denoise 绑定。 |
| [`requirements-preview.txt`](../requirements-preview.txt) | 秋林书房对照示例使用的 ModernGL 和 EGL 上下文依赖。 |

## `.github/` — GitHub 配置

| 文件 | 用途 |
|---|---|
| [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) | Linux 持续集成：校验并安装锁定版本的 Blood 工具链，运行核心和独立 Stage 测试。 |
| [`.github/ISSUE_TEMPLATE/bug.md`](../.github/ISSUE_TEMPLATE/bug.md) | 缺陷模板：记录运行命令、预期与实际结果、环境和可分享的复现输入。 |
| [`.github/ISSUE_TEMPLATE/feature.md`](../.github/ISSUE_TEMPLATE/feature.md) | 功能建议模板：记录场景、方案、验收条件和取舍。 |
| [`.github/pull_request_template.md`](../.github/pull_request_template.md) | PR 模板：记录变更范围、验证结果和关联议题。 |

## `docs/` — 仓库级文档

| 文件 | 用途 |
|---|---|
| [`docs/repository-layout.md`](repository-layout.md) | 英文仓库文件索引和入口说明。 |
| [`docs/repository-layout.zh-CN.md`](repository-layout.zh-CN.md) | 本文：简体中文仓库文件索引和入口说明。 |
| [`docs/native-migration.md`](native-migration.md) | 双语迁移计划，以及单个原生可执行程序的验收条件。 |

## `pages/` — 用户手册

| 文件 | 用途 |
|---|---|
| [`pages/index.md`](../pages/index.md) | 简体中文命令速查、示例、兼容范围和故障排查。 |
| [`pages/cli.en.md`](../pages/cli.en.md) | 英文命令行手册。 |

## `skills/` — Agent 技能

| 文件 | 用途 |
|---|---|
| [`skills/bloodforge/SKILL.md`](../skills/bloodforge/SKILL.md) | 指导 Agent 校验并安装二进制、选择原生命令并检查输出。 |

## `core/` — Blood 几何可执行模块

| 文件 | 用途 |
|---|---|
| [`core/.gitignore`](../core/.gitignore) | 排除直接在 `core/` 下构建的几何可执行文件。 |
| [`core/README.md`](../core/README.md) | 说明 `.bf` 语法、参数范围、变换顺序和命令输入输出约定。 |
| [`core/package.blood`](../core/package.blood) | Blood 包清单，声明主程序入口。 |
| [`core/main.blood`](../core/main.blood) | 解析 `.bf` 几何指令，构建和变换基本网格，输出 JSON 场景。 |
| [`core/inspect.blood`](../core/inspect.blood) | 原生检查入口、共用 `.bfs.json` 加载和工程检查报告。 |
| [`core/glb_read.blood`](../core/glb_read.blood) | 解析 GLB 容器、遍历活动场景并生成检查报告。 |
| [`core/glb_read_animation.blood`](../core/glb_read_animation.blood) | GLB 动画轨道的求值与插值。 |
| [`core/glb_read_assets.blood`](../core/glb_read_assets.blood) | 校验 GLB 数据访问器、网格及相关资产。 |
| [`core/glb_read.md`](../core/glb_read.md) | 原生 GLB 检查支持的子集及已知限制。 |
| [`core/glb_write.blood`](../core/glb_write.blood) | 原生工程转 GLB，写入几何、层级和动画。 |
| [`core/glb_write_materials.blood`](../core/glb_write_materials.blood) | 导出材质、贴图、相机和灯光的辅助函数。 |
| [`core/blend_container.blood`](../core/blend_container.blood) | 读取并校验未压缩或 Zstandard 压缩的 Blender 5.2 容器及块头。 |
| [`core/blend_dna.blood`](../core/blend_dna.blood) | 解析 SDNA 模式并读取带类型的数据块字段。 |
| [`core/blend_inspect.blood`](../core/blend_inspect.blood) | 解析已保存的场景、视图层和对象清单。 |
| [`core/blend_preview.blood`](../core/blend_preview.blood) | 解析保存的对象变换和透视摄影机，渲染 Blender 白模图。 |
| [`core/blend_preview_mesh.blood`](../core/blend_preview_mesh.blood) | 读取保存的网格属性并将多边形三角化。 |
| [`core/blend_preview_materials.blood`](../core/blend_preview_materials.blood) | 识别白模渲染中应跳过的体积和玻璃表面。 |
| [`core/blend_beauty.blood`](../core/blend_beauty.blood) | 原生离线渲染命令和 Blender 场景装配。 |
| [`core/blend_camera_animation.blood`](../core/blend_camera_animation.blood) | 读取和采样受支持的 Blender 相机关键帧，包括保存的贝塞尔控制柄。 |
| [`core/blend_camera_animation_tests.blood`](../core/blend_camera_animation_tests.blood) | 相机原生插值的单元测试。 |
| [`core/blend_video.blood`](../core/blend_video.blood) | Blender 原生视频命令、按标记选择相机及逐帧渲染。 |
| [`core/blend_beauty_materials.blood`](../core/blend_beauty_materials.blood) | 读取受支持的材质、内嵌贴图、灯光和世界设置。 |
| [`core/blend_beauty_world.blood`](../core/blend_beauty_world.blood) | 读取受支持的 World 背景、方向渐变及镜头光线分支。 |
| [`core/native/beauty.c`](../core/native/beauty.c) | 进程内 CPU BVH 路径追踪器。 |
| [`core/native/vendor/stb_image.h`](../core/native/vendor/stb_image.h) | 随源码分发的 PNG/JPEG 解码器，内含上游许可证。 |
| [`core/native/vendor/README.md`](../core/native/vendor/README.md) | 解码器来源及本地内存限制修改。 |
| [`core/preview.blood`](../core/preview.blood) | 原生白模预览参数、场景准备及进程内 PNG 编码。 |
| [`core/preview_raster.blood`](../core/preview_raster.blood) | 透视裁剪、深度缓冲光栅化和白模面着色。 |
| [`core/preview_video.blood`](../core/preview_video.blood) | 采样时间线，将 RGB 帧送入 FFmpeg 编码为 H.264 MP4。 |
| [`core/stage_output.blood`](../core/stage_output.blood) | 发布暂存产物且不替换已有文件。 |
| [`core/stage_transform.blood`](../core/stage_transform.blood) | 原生变换矩阵、相机朝向和关键帧插值。 |
| [`core/stage_validation.blood`](../core/stage_validation.blood) | 校验原生场景的摄影机、灯光、贴图、材质和网格绑定。 |
| [`core/main_tests.blood`](../core/main_tests.blood) | 用 Blood 编写的原生几何测试。 |
| [`core/tests/test_core.py`](../core/tests/test_core.py) | 运行编译后的程序，检查面绕序、拓扑、变换和非法输入。 |
| [`core/tests/test_stage.py`](../core/tests/test_stage.py) | 原生 Stage 子进程测试，覆盖非法工程和不安全的资产路径。 |
| [`core/tests/test_glb_read.py`](../core/tests/test_glb_read.py) | 原生 GLB 读取测试，覆盖格式不合法和不支持的输入。 |
| [`core/tests/test_glb_write.py`](../core/tests/test_glb_write.py) | 测试原生 GLB 导出的内容、可移植性和输出安全性。 |
| [`core/tests/test_preview.py`](../core/tests/test_preview.py) | 测试原生预览的裁剪、遮挡、编码和报错行为。 |
| [`core/tests/test_blend_inspect.py`](../core/tests/test_blend_inspect.py) | 验证原生 Blender 对象清单、压缩与未压缩结果一致性及错误输入。 |
| [`core/tests/test_blend_color.py`](../core/tests/test_blend_color.py) | 验证保存帧底色、内嵌贴图、裁剪和遮挡。 |
| [`core/tests/test_blend_preview.py`](../core/tests/test_blend_preview.py) | 验证 Blender 保存帧白模图、摄影机选项和几何处理。 |
| [`core/tests/test_blend_beauty.py`](../core/tests/test_blend_beauty.py) | 测试原生离线渲染、场景灯光、贴图和间接光。 |
| [`core/tests/test_blend_beauty_targets.py`](../core/tests/test_blend_beauty_targets.py) | 验证材质和世界着色器的 Cycles 输出选择。 |
| [`core/tests/test_blend_beauty_world.py`](../core/tests/test_blend_beauty_world.py) | 验证 World 照明、镜头背景和不受支持的分支。 |
| [`core/tests/test_texture_decode.py`](../core/tests/test_texture_decode.py) | 构建并运行独立贴图解码测试。 |
| [`core/tests/texture_decode.c`](../core/tests/texture_decode.c) | 验证图像解码与内存分配上限的 C 测试程序。 |
| [`core/tests/fixtures/author_beauty.py`](../core/tests/fixtures/author_beauty.py) | 仅供测试使用：用 Blender 重新生成测试场景。 |
| [`core/tests/fixtures/author_beauty_targets.py`](../core/tests/fixtures/author_beauty_targets.py) | 仅供测试使用：用 Blender 重新生成着色器目标场景。 |
| [`core/tests/fixtures/author_beauty_world.py`](../core/tests/fixtures/author_beauty_world.py) | 仅供测试使用：用 Blender 重新生成 World 节点场景。 |
| [`core/tests/fixtures/author_color.py`](../core/tests/fixtures/author_color.py) | 离线重新生成带内嵌贴图的彩色预览测试场景。 |
| [`core/tests/fixtures/author_camera_video.py`](../core/tests/fixtures/author_camera_video.py) | 用 Blender 生成最初的相机视频测试场景和参考数据。 |
| [`core/tests/fixtures/author_camera_cuts.py`](../core/tests/fixtures/author_camera_cuts.py) | 用 Blender 生成切镜测试场景和求值参考数据。 |
| [`core/tests/fixtures/author_camera_bezier.py`](../core/tests/fixtures/author_camera_bezier.py) | 用 Blender 生成贝塞尔运镜测试场景和求值参考数据。 |
| [`core/tests/fixtures/camera-cuts-three-shot.blend`](../core/tests/fixtures/camera-cuts-three-shot.blend) | 固定 → 移动 → 固定的三个透视镜头，由时间线标记绑定相机。 |
| [`core/tests/fixtures/camera-cuts-orthographic.blend`](../core/tests/fixtures/camera-cuts-orthographic.blend) | 后续切点切到不受支持的正交相机的变体。 |
| [`core/tests/fixtures/camera-cuts-oracle.json`](../core/tests/fixtures/camera-cuts-oracle.json) | Blender 求值得到的切镜参考采样。 |
| [`core/tests/fixtures/camera-bezier-shot.blend`](../core/tests/fixtures/camera-bezier-shot.blend) | 带有自定义贝塞尔控制柄的透视运镜。 |
| [`core/tests/fixtures/camera-bezier-oracle.json`](../core/tests/fixtures/camera-bezier-oracle.json) | Blender 求值得到的贝塞尔运镜参考采样。 |
| [`core/tests/fixtures/camera-video-direct.blend`](../core/tests/fixtures/camera-video-direct.blend) | 单相机直接动画基准。 |
| [`core/tests/fixtures/camera-video-oracle.json`](../core/tests/fixtures/camera-video-oracle.json) | Blender 求值得到的基准相机参考数据。 |
| [`core/tests/fixtures/camera-video-bezier.blend`](../core/tests/fixtures/camera-video-bezier.blend) | 含贝塞尔插值片段的单相机测试场景。 |
| [`core/tests/fixtures/camera-video-cut.blend`](../core/tests/fixtures/camera-video-cut.blend) | 绑定到已保存时间线标记的单台相机。 |
| [`core/tests/fixtures/camera-video-fractional.blend`](../core/tests/fixtures/camera-video-fractional.blend) | 不受支持的分数帧常量关键帧。 |
| [`core/tests/fixtures/camera-video-lens.blend`](../core/tests/fixtures/camera-video-lens.blend) | 不受支持的镜头参数动画。 |
| [`core/tests/fixtures/camera-video-parent.blend`](../core/tests/fixtures/camera-video-parent.blend) | 不受支持的带父级相机。 |
| [`core/tests/fixtures/camera-video-nla.blend`](../core/tests/fixtures/camera-video-nla.blend) | 不受支持的相机 NLA 片段。 |
| [`core/tests/fixtures/camera-video-mesh.blend`](../core/tests/fixtures/camera-video-mesh.blend) | 不受支持的网格对象动画。 |
| [`core/tests/fixtures/camera-video-material.blend`](../core/tests/fixtures/camera-video-material.blend) | 不受支持的材质数据块动画。 |
| [`core/tests/fixtures/camera-video-node-color.blend`](../core/tests/fixtures/camera-video-node-color.blend) | 不受支持的底色节点输入动画。 |
| [`core/tests/fixtures/camera-video-backdrop.blend`](../core/tests/fixtures/camera-video-backdrop.blend) | 用于测试整段光栅化预算的大面积背景网格。 |
| [`core/tests/fixtures/camera-video-packed.blend`](../core/tests/fixtures/camera-video-packed.blend) | 跨视频帧采样内嵌贴图。 |
| [`core/tests/test_blend_camera_cuts_basic.py`](../core/tests/test_blend_camera_cuts_basic.py) | 冒烟验证原生程序接受绑定到时间线标记的已保存相机。 |
| [`core/tests/test_blend_video.py`](../core/tests/test_blend_video.py) | 测试原生 MP4，在两种模式下对照 Blender 参考数据验证切镜与贝塞尔运镜。 |
| [`core/tests/fixtures/color.blend`](../core/tests/fixtures/color.blend) | 含内嵌贴图与重叠几何的彩色预览测试场景。 |
| [`core/tests/fixtures/color-reversed.blend`](../core/tests/fixtures/color-reversed.blend) | 绘制顺序反转的同一彩色预览测试场景。 |
| [`core/tests/fixtures/color-target-cycles.blend`](../core/tests/fixtures/color-target-cycles.blend) | 保存为 Cycles 渲染引擎的彩色预览测试场景。 |
| [`core/tests/fixtures/color-target-eevee.blend`](../core/tests/fixtures/color-target-eevee.blend) | 保存为 Eevee 渲染引擎的彩色预览测试场景。 |
| [`core/tests/fixtures/color-target-workbench.blend`](../core/tests/fixtures/color-target-workbench.blend) | 验证通用材质输出选择的彩色预览测试场景。 |
| [`core/tests/fixtures/beauty-world-camera.blend`](../core/tests/fixtures/beauty-world-camera.blend) | 仅在镜头中可见的方向渐变测试场景。 |
| [`core/tests/fixtures/beauty-world-direct.blend`](../core/tests/fixtures/beauty-world-direct.blend) | 方向背景直连 World Output 的测试场景。 |
| [`core/tests/fixtures/beauty-world-lighting.blend`](../core/tests/fixtures/beauty-world-lighting.blend) | 由 World 方向分支照亮、没有灯具的测试场景。 |
| [`core/tests/fixtures/beauty-world-unsupported.blend`](../core/tests/fixtures/beauty-world-unsupported.blend) | 不受支持的 World 颜色插值测试场景。 |
| [`core/tests/fixtures/beauty-target-eevee-only.blend`](../core/tests/fixtures/beauty-target-eevee-only.blend) | 验证跳过仅供 Eevee 使用的着色器。 |
| [`core/tests/fixtures/beauty-target-exact.blend`](../core/tests/fixtures/beauty-target-exact.blend) | 验证优先选用 Cycles 专用输出。 |
| [`core/tests/fixtures/beauty-target-fallback.blend`](../core/tests/fixtures/beauty-target-fallback.blend) | 验证回退到 All 通用输出。 |
| [`core/tests/fixtures/author-tile.jpg`](../core/tests/fixtures/author-tile.jpg) | 用于制作内嵌贴图测试场景的 JPEG 图块。 |
| [`core/tests/fixtures/beauty-dark.blend`](../core/tests/fixtures/beauty-dark.blend) | 没有有效光源的测试场景。 |
| [`core/tests/fixtures/beauty-indirect.blend`](../core/tests/fixtures/beauty-indirect.blend) | 验证发光几何间接照明的测试场景。 |
| [`core/tests/fixtures/beauty-jpg.blend`](../core/tests/fixtures/beauty-jpg.blend) | 内嵌 JPEG 贴图的测试场景。 |
| [`core/tests/fixtures/beauty-png.blend`](../core/tests/fixtures/beauty-png.blend) | 内嵌 PNG 贴图的测试场景。 |
| [`core/tests/fixtures/beauty-point.blend`](../core/tests/fixtures/beauty-point.blend) | 点光源测试场景。 |
| [`core/tests/fixtures/beauty-sun.blend`](../core/tests/fixtures/beauty-sun.blend) | 太阳光测试场景。 |
| [`core/tests/fixtures/nested.bfs.json`](../core/tests/fixtures/nested.bfs.json) | 用于验证层级世界变换和动画的小型场景。 |

## `stage/` — 独立场景读写与渲染

| 文件 | 用途 |
|---|---|
| [`stage/README.md`](../stage/README.md) | Stage 命令、场景格式、环境安装选项及兼容范围。 |
| [`stage/render-modes-design.md`](../stage/render-modes-design.md) | 搭景、白模、彩模和终稿模式的设计，包括计划中的控制通道和性能目标。 |
| [`stage/cli.py`](../stage/cli.py) | 实现 `stage inspect`、`export`、`snapshot`、`video` 和 `beauty`，以原子方式发布输出，并调用 FFmpeg 编码 MP4。 |
| [`stage/scene.py`](../stage/scene.py) | 加载 `.bfs.json` 工程、校验场景、采样关键帧并计算世界变换。 |
| [`stage/glb.py`](../stage/glb.py) | 读写受支持的 GLB 子集，包括几何、材质、摄影机、灯光和变换动画。 |
| [`stage/blend_binary.py`](../stage/blend_binary.py) | 校验原生 `.blend` 容器，限制解压大小，并提供只读 Blender 数据块。 |
| [`stage/blend_scene.py`](../stage/blend_scene.py) | 将保存的 Blender 场景和视图层映射为 Stage 节点、变换、摄影机和灯光，并记录导入统计和不支持项。 |
| [`stage/blend_mesh.py`](../stage/blend_mesh.py) | 解码原生网格属性，将面三角化，保留材质槽和 UV 接缝。 |
| [`stage/blend_look.py`](../stage/blend_look.py) | 读取受支持的原生材质与图像，映射基础环境光和雾设置，并报告近似。 |
| [`stage/render.py`](../stage/render.py) | Stage 的 CPU 光栅渲染器，用于快速白模和彩模静帧或视频帧。 |
| [`stage/beauty.py`](../stage/beauty.py) | 配置独立 Mitsuba 路径追踪器，将渲染后的 HDR 帧转换为可显示图像。 |
| [`stage/beauty_materials.py`](../stage/beauty_materials.py) | 将 Stage 的贴图、材质参数、玻璃与发光映射到 Mitsuba。 |
| [`stage/look.py`](../stage/look.py) | 校验并应用可选的外观覆盖文件；直接读取 `.blend` 时不需要它。 |
| [`stage/denoise.py`](../stage/denoise.py) | 在色调映射前，对线性 HDR RGB 帧运行 CPU OIDN 降噪。 |

## `examples/` — 示例工程与复现脚本

| 文件 | 用途 |
|---|---|
| [`examples/beacon.bf`](../examples/beacon.bf) | 小型信标场景，用于检查几何和旧版导出。 |
| [`examples/room/room.bf`](../examples/room/room.bf) | 生成演示房间、家具和走位代理人的网格。 |
| [`examples/room/room.bfs.json`](../examples/room/room.bfs.json) | 可编辑的 Stage 房间工程，引用上述网格并添加材质、灯光、运动轨道和两个机位。 |
| [`examples/room/beauty-look.json`](../examples/room/beauty-look.json) | 房间示例的可选路径追踪外观覆盖。 |
| [`examples/room/grid.png`](../examples/room/grid.png) | 房间示例使用的小型内置纹理。 |
| [`examples/room/make_texture.py`](../examples/room/make_texture.py) | 用 Pillow 重新生成房间纹理。 |
| [`examples/autumn/README.md`](../examples/autumn/README.md) | 说明秋林书房的原生直读运镜对照及复现步骤。 |
| [`examples/autumn/render_modes.py`](../examples/autumn/render_modes.py) | 直接读取原始 `.blend`，用 EGL 示例渲染器输出同轨迹的搭景、白模和彩模序列。 |
| [`examples/autumn/camera_path.py`](../examples/autumn/camera_path.py) | 定义三种预览模式共用的室内摄影机轨迹。 |

## `tests/` — 命令、互操作与渲染验证

| 文件 | 用途 |
|---|---|
| [`tests/test_cli.py`](../tests/test_cli.py) | 测试旧版命令、导出格式、覆盖保护和错误输出。 |
| [`tests/test_stage_cli.py`](../tests/test_stage_cli.py) | 测试独立 Stage 启动入口、场景检查和缺少机位时的报错。 |
| [`tests/test_stage_blood_inspect.py`](../tests/test_stage_blood_inspect.py) | 对比原生 Stage 检查与 Python 参考实现，并验证 PATH 不含 Python 时的启动行为。 |
| [`tests/test_stage_blood_glb.py`](../tests/test_stage_blood_glb.py) | 验证 Blood 与 Python 双向 GLB 互操作，以及无虚拟环境的启动路由。 |
| [`tests/test_stage_blood_beauty.py`](../tests/test_stage_blood_beauty.py) | 验证 `beauty` 默认原生分派，以及仍由 Python 提供的选项。 |
| [`tests/test_stage_blood_preview.py`](../tests/test_stage_blood_preview.py) | 验证无 Python 环境的启动器能将房间工程预览为 PNG 和 MP4。 |
| [`tests/test_stage_scene.py`](../tests/test_stage_scene.py) | 检查 `.bfs.json` 加载、关键帧插值、场景层级和摄影机朝向。 |
| [`tests/test_stage_native_cli.py`](../tests/test_stage_native_cli.py) | 检查原生 `.blend` 的命令行错误提示，以及只读边界。 |
| [`tests/test_stage_blend_mesh.py`](../tests/test_stage_blend_mesh.py) | 测试序列化 Blender 容器、网格属性、三角化、材质槽和 UV。 |
| [`tests/test_stage_blend_scene.py`](../tests/test_stage_blend_scene.py) | 测试保存的场景与集合选择、变换、摄影机、灯光和兼容性报告。 |
| [`tests/test_stage_blend_look.py`](../tests/test_stage_blend_look.py) | 检查原生材质、环境、雾、图像读取和相对路径限制。 |
| [`tests/test_stage_glb.py`](../tests/test_stage_glb.py) | 检查 GLB 结构、坐标转换、材质和摄影机交换，以及时间线往返。 |
| [`tests/test_stage_two_sided.py`](../tests/test_stage_two_sided.py) | 检查双面材质能否经过 GLB 保留，并在 Mitsuba 中从背面反射光线。 |
| [`tests/test_stage_render.py`](../tests/test_stage_render.py) | CPU 快速预览的像素测试，覆盖深度、光照、裁剪、贴图和摄影机运动。 |
| [`tests/test_stage_beauty.py`](../tests/test_stage_beauty.py) | 对真实 Mitsuba 渲染做像素测试，检查光照、雾、透明边界和摄影机行为。 |
| [`tests/test_stage_beauty_materials.py`](../tests/test_stage_beauty_materials.py) | 测试 Mitsuba 材质、法线贴图、木纹、HDR 发光和玻璃。 |
| [`tests/test_stage_look.py`](../tests/test_stage_look.py) | 测试渲染外观覆盖文件和相关命令参数校验。 |
| [`tests/test_stage_denoise.py`](../tests/test_stage_denoise.py) | 检查 OIDN 对 HDR 数据的处理和 `--denoise` 命令行行为。 |
| [`tests/check_native_autumn.py`](../tests/check_native_autumn.py) | 在输入目录中只放一份秋林书房原始 `.blend` 的副本，验收直接读取和实际渲染。 |

## 生成目录和仅本地使用的内容

`bin/` 存放编译后的程序，`out/` 存放生成的模型、图像和视频。`.stage-venv/` 是常规 Stage 环境，`.native-venv/` 是独立原生读取环境。缓存和 `Autumn-Panoramic-Study.blend` 原件不入库。有关测试和产物约定，见[贡献指南](../CONTRIBUTING.md)。

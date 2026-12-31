# 仓库目录与文件说明

[English](repository-layout.md) · **简体中文**

本文按目录说明 BloodForge 中所有受 Git 跟踪文件的用途，包括源代码、示例、测试和项目配置。本地构建产物和秋林书房的原始 Blender 工程不在此列。

```text
.github/          CI 和贡献模板
core/             原生程序、测试与测试数据
docs/             仓库级文档
examples/         示例场景及可复现实验
pages/            面向用户的命令行手册
skills/           BloodForge 的 Agent 技能
stage/            Stage 用户指南及渲染模式设计稿
```

## 各部分如何协作

1. 发布版程序从 [`core/main.blood`](../core/main.blood) 进入，可运行 `.bf` 脚本和分派原生 Stage 命令，不需要 Python。
2. 原生 Stage 可检查 `.blend`、`.bfs.json` 和 GLB，将工程导出为 GLB，渲染工程白模预览，并直接渲染受支持的 `.blend`。原生 CPU 预览和单帧 beauty 在进程内运行；MP4 由 FFmpeg 编码。
3. 源码目录下的 [`bloodforge` 启动脚本](../bloodforge)将参数原样传给 `make` 生成的 `bin/bloodforge`。Python 仅用于测试和测试数据工具。

所有受支持的场景和渲染流程都不需要 `bpy`。

## 仓库根目录

| 文件 | 用途 |
|---|---|
| [`.gitignore`](../.gitignore) | 排除虚拟环境、缓存、输出目录，以及生成的或本地的场景和视频文件。 |
| [`README.md`](../README.md) | 默认英文首页，包含快速开始和兼容范围。 |
| [`README.zh-CN.md`](../README.zh-CN.md) | 简体中文首页。 |
| [`CHANGELOG.md`](../CHANGELOG.md) | 记录版本里程碑和已知限制。 |
| [`CONTRIBUTING.md`](../CONTRIBUTING.md) | 说明贡献流程、测试命令和不应提交的内容。 |
| [`PLAN.md`](../PLAN.md) | 双语版本范围、验证状态及发布包验收条件。 |
| [`Makefile`](../Makefile) | 构建原生程序，运行 Blood 测试及仅依赖 Python 标准库的 CLI 测试。 |
| [`bloodforge`](../bloodforge) | 源码目录下的 Shell 启动脚本，直接调用 `bin/bloodforge`。 |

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
| [`docs/native-migration.md`](native-migration.md) | 双语原生运行范围与渲染限制说明。 |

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
| [`core/blend_container.blood`](../core/blend_container.blood) | 读取并校验未压缩或 Zstandard 压缩的 Blender 4.5 LTS 和 5.2 容器及块头。 |
| [`core/blend_dna.blood`](../core/blend_dna.blood) | 解析 SDNA 模式并读取带类型的数据块字段。 |
| [`core/blend_inspect.blood`](../core/blend_inspect.blood) | 解析已保存的场景、视图层和对象清单。 |
| [`core/blend_preview.blood`](../core/blend_preview.blood) | 解析保存的对象变换和透视摄影机，渲染 Blender 白模图。 |
| [`core/blend_preview_mesh.blood`](../core/blend_preview_mesh.blood) | 读取保存的网格属性并将多边形三角化。 |
| [`core/blend_static_color.blood`](../core/blend_static_color.blood) | 将保存的几何与逐面材质适配到共用的彩色静帧模型。 |
| [`core/static_color.blood`](../core/static_color.blood) | 光栅化统一后的拓扑、变换、相机和颜色，不读取 Blender 元数据。 |
| [`core/blend_static_color_tests.blood`](../core/blend_static_color_tests.blood) | 跨 Blender 版本检查统一后的材质槽、拓扑与变换。 |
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
| [`core/project_data.blood`](../core/project_data.blood), [`core/blend_depth.blood`](../core/blend_depth.blood) | 工程镜头表数值清单与工作量限制；共享 v1 文件写入和关闭检查。 |
| [`core/project_finals.blood`](../core/project_finals.blood), [`core/blend_finals.blood`](../core/blend_finals.blood), [`core/finals_exr.blood`](../core/finals_exr.blood) | 逐帧烘焙工程仿射变换并做 CPU 路径追踪；与 Blender 共用作业、检查点和 EXR 发布流程。 |
| [`core/preview_video.blood`](../core/preview_video.blood) | 采样时间线，将 RGB 帧送入 FFmpeg 编码为 H.264 MP4。 |
| [`core/stage_output.blood`](../core/stage_output.blood) | 发布暂存产物且不替换已有文件。 |
| [`core/stage_events.blood`](../core/stage_events.blood) | 将命名事件和帧偏移解析为经过校验的动画关键帧。 |
| [`core/stage_review.blood`](../core/stage_review.blood), [`core/stage_contact.blood`](../core/stage_contact.blood), [`core/stage_subtitles.blood`](../core/stage_subtitles.blood) | 校验导演笔记，逐帧测量网格接触，输出 JSON、SRT、ASS 旁挂文件。 |
| [`core/stage_transform.blood`](../core/stage_transform.blood) | 原生变换矩阵、相机朝向和关键帧插值。 |
| [`core/stage_validation.blood`](../core/stage_validation.blood) | 校验原生场景的摄影机、灯光、贴图、材质和网格绑定。 |
| [`core/main_tests.blood`](../core/main_tests.blood) | 用 Blood 编写的原生几何测试。 |
| [`core/tests/test_core.py`](../core/tests/test_core.py) | 运行编译后的程序，检查面绕序、拓扑、变换和非法输入。 |
| [`core/tests/test_events.py`](../core/tests/test_events.py) | 验证逐帧检查、事件驱动接触、裁剪时钟及非法引用拒绝。 |
| [`core/tests/test_stage.py`](../core/tests/test_stage.py) | 原生 Stage 子进程测试，覆盖非法工程和不安全的资产路径。 |
| [`core/tests/test_stage_review.py`](../core/tests/test_stage_review.py) | 合成审片、接触反例及字幕时钟测试。 |
| [`core/tests/test_launcher.py`](../core/tests/test_launcher.py) | 验证 Shell 启动脚本与原生 CLI，无需 Python 运行时。 |
| [`glb-animation.glb`](../core/tests/fixtures/glb-animation.glb), [`glb-animation.oracle.json`](../core/tests/fixtures/glb-animation.oracle.json) | 用于独立验证 GLB 动画读取和采样的参考数据。 |
| [`glb-assets.glb`](../core/tests/fixtures/glb-assets.glb), [`glb-assets.oracle.json`](../core/tests/fixtures/glb-assets.oracle.json) | 用于独立验证 GLB 资产读取的参考数据。 |
| [`core/tests/test_glb_read.py`](../core/tests/test_glb_read.py) | 原生 GLB 读取测试，覆盖格式不合法和不支持的输入。 |
| [`core/tests/test_glb_write.py`](../core/tests/test_glb_write.py) | 测试原生 GLB 导出的内容、可移植性和输出安全性。 |
| [`core/tests/test_preview.py`](../core/tests/test_preview.py) | 测试原生预览的裁剪、遮挡、编码和报错行为。 |
| [`core/tests/test_project_passes.py`](../core/tests/test_project_passes.py) | 独立读回运动遮挡、裁剪法线、非零起点和切镜，检查拒绝与清理。 |
| [`core/tests/test_project_finals.py`](../core/tests/test_project_finals.py) | 读回运动、切镜和裁剪，验证全帧准入、作业标识、真实中断与续跑。 |
| [`core/tests/test_blend_inspect.py`](../core/tests/test_blend_inspect.py) | 验证原生 Blender 对象清单、压缩与未压缩结果一致性及错误输入。 |
| [`core/tests/test_blend_color.py`](../core/tests/test_blend_color.py) | 验证保存帧底色、内嵌贴图、裁剪和遮挡。 |
| [`core/tests/test_static_color.py`](../core/tests/test_static_color.py) | 使用独立的相机射线参考，比较不同版本保存文件的材质区域。 |
| [`core/tests/test_blend_preview.py`](../core/tests/test_blend_preview.py) | 验证 Blender 保存帧白模图、摄影机选项和几何处理。 |
| [`core/tests/test_fixed_clay.py`](../core/tests/test_fixed_clay.py) | 验证白模固定构图、已有相机拒绝、裁剪与保存相机图像的逐字节一致性。 |
| [`core/tests/test_blend_beauty.py`](../core/tests/test_blend_beauty.py) | 测试原生离线渲染、场景灯光、贴图和间接光。 |
| [`core/tests/test_blend_beauty_targets.py`](../core/tests/test_blend_beauty_targets.py) | 验证材质和世界着色器的 Cycles 输出选择。 |
| [`core/tests/test_blend_beauty_world.py`](../core/tests/test_blend_beauty_world.py) | 验证 World 照明、镜头背景和不受支持的分支。 |
| [`core/tests/test_texture_decode.py`](../core/tests/test_texture_decode.py) | 构建并运行独立贴图解码测试。 |
| [`core/tests/texture_decode.c`](../core/tests/texture_decode.c) | 验证图像解码与内存分配上限的 C 测试程序。 |
| [`core/tests/fixtures/author_beauty.py`](../core/tests/fixtures/author_beauty.py) | 仅供测试使用：用 Blender 重新生成测试场景。 |
| [`core/tests/fixtures/author_beauty_targets.py`](../core/tests/fixtures/author_beauty_targets.py) | 仅供测试使用：用 Blender 重新生成着色器目标场景。 |
| [`core/tests/fixtures/author_beauty_world.py`](../core/tests/fixtures/author_beauty_world.py) | 仅供测试使用：用 Blender 重新生成 World 节点场景。 |
| [`core/tests/fixtures/author_color.py`](../core/tests/fixtures/author_color.py) | 离线重新生成带内嵌贴图的彩色预览测试场景。 |
| [`author_fixed_clay.py`](../core/tests/fixtures/author_fixed_clay.py)、[`fixed-clay.blend`](../core/tests/fixtures/fixed-clay.blend)、[`fixed-clay-oracle.json`](../core/tests/fixtures/fixed-clay-oracle.json) | 无相机折叠网格夹具，以及 Blender 投影和射线相交参考。 |
| [`author_static_color.py`](../core/tests/fixtures/author_static_color.py)、[`static-color-oracle.json`](../core/tests/fixtures/static-color-oracle.json) | 创建、审计并重读等价的彩色静帧测试场景，记录独立的保存场景和材质区域参考值。 |
| [`static-color-45.blend`](../core/tests/fixtures/static-color-45.blend)、[`static-color-45-zstd.blend`](../core/tests/fixtures/static-color-45-zstd.blend)、[`static-color-52.blend`](../core/tests/fixtures/static-color-52.blend) | 合成的 Blender 4.5 未压缩／Zstandard 与 5.2 未压缩彩色测试文件，包含网格材质槽和对象材质槽。 |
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

## `stage/` — 用户指南与设计

| 文件 | 用途 |
|---|---|
| [`stage/README.md`](../stage/README.md) | Stage 命令、场景格式及兼容范围。 |
| [`stage/render-modes-design.md`](../stage/render-modes-design.md) | 搭景、白模、彩模和终稿模式的设计，包括计划中的控制通道和性能目标。 |

## `examples/` — 示例工程与复现脚本

| 文件 | 用途 |
|---|---|
| [`examples/beacon.bf`](../examples/beacon.bf) | 输出网格 JSON 的小型独立信标脚本。 |
| [`examples/room/room.bf`](../examples/room/room.bf) | 生成演示房间、家具和走位代理人的网格。 |
| [`examples/room/room.bfs.json`](../examples/room/room.bfs.json) | 可编辑的 Stage 房间工程，引用上述网格并添加材质、灯光、运动轨道和两个机位。 |
| [`examples/night-shift/night.bf`](../examples/night-shift/night.bf) | 《夜班》原创几何。 |
| [`examples/night-shift/night.bfs.json`](../examples/night-shift/night.bfs.json) | 机位、动作与落杯事件。 |
| [`examples/night-shift/notes.json`](../examples/night-shift/notes.json) | 中文动作提示与落杯检查。 |
| [`core/tests/test_night_shift.py`](../core/tests/test_night_shift.py) | 逐镜重拍、缓存验证和独立整片渲染比对。 |
| [`examples/room/grid.png`](../examples/room/grid.png) | 房间示例使用的小型内置纹理。 |
| [`examples/room/make_texture.py`](../examples/room/make_texture.py) | 用 Pillow 重新生成房间纹理。 |
| [`examples/autumn/README.md`](../examples/autumn/README.md) | 说明如何直接检查和渲染私有秋林书房场景。 |
所有受支持的场景和渲染流程都不需要 `bpy`。

## 生成目录和仅本地使用的内容

`bin/` 存放编译后的程序，`out/` 存放生成的模型、图像和视频。缓存和 `Autumn-Panoramic-Study.blend` 原件不入库。有关测试和产物约定，见[贡献指南](../CONTRIBUTING.md)。

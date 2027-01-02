# 仓库目录与文件说明

[English](repository-layout.md) · **简体中文**

下表按 Git 索引顺序逐一说明所有跟踪文件。交付条件见 [PLAN.md](../PLAN.md)。

```text
.github/          CI 和贡献模板
core/             原生程序、测试与测试数据
docs/             仓库级文档
examples/         示例场景及可复现实验
pages/            面向用户的命令行手册
skills/           BloodForge 的 Agent 技能
stage/            Stage 用户指南及渲染模式设计稿
tools/            可选 Blender 交接工具及其测试
```

## 各部分如何协作

1. 发布版程序从 [`core/main.blood`](../core/main.blood) 进入，可运行 `.bf` 脚本和分派原生 Stage 命令，不需要 Python。
2. Stage 读取 `.blend`、`.bfs.json` 与 GLB。原生工程支持镜头表、审片、CPU 数据通道、CPU 或可选 CUDA 终稿。EGL 负责光照预览，FFmpeg 编码 MP4。Linux 源码构建可为 `.blend` 和原生工程的白模静帧及 MP4 显式启用 Vulkan，也可试用仅在 llvmpipe 上验证过、受帧数及计算量限制的 Vulkan 工程终稿续渲。
3. 源码目录下的 [`bloodforge` 启动脚本](../bloodforge)将参数原样传给 `make` 生成的 `bin/bloodforge`。Python 仅用于测试、测试数据工具和单独运行的 Blender 交接工具。

所有受支持的场景和渲染流程都不需要 `bpy`。

## `.github/ISSUE_TEMPLATE`

| 文件 | 用途 |
|---|---|
| [`.github/ISSUE_TEMPLATE/bug.md`](../.github/ISSUE_TEMPLATE/bug.md) | 缺陷模板：记录运行命令、预期与实际结果、环境和可分享的复现输入。 |
| [`.github/ISSUE_TEMPLATE/feature.md`](../.github/ISSUE_TEMPLATE/feature.md) | 功能建议模板：记录场景、方案、验收条件和取舍。 |

## `.github`

| 文件 | 用途 |
|---|---|
| [`.github/pull_request_template.md`](../.github/pull_request_template.md) | PR 模板：记录变更范围、验证结果和关联议题。 |

## `.github/workflows`

| 文件 | 用途 |
|---|---|
| [`.github/workflows/ci.yml`](../.github/workflows/ci.yml) | Linux 持续集成：校验并安装锁定版本的 Blood 工具链，运行核心和独立 Stage 测试。 |

## `.`

| 文件 | 用途 |
|---|---|
| [`.gitignore`](../.gitignore) | 排除虚拟环境、缓存、输出目录，以及生成的或本地的场景和视频文件。 |
| [`CHANGELOG.md`](../CHANGELOG.md) | 记录版本里程碑和已知限制。 |
| [`CONTRIBUTING.md`](../CONTRIBUTING.md) | 说明贡献流程、测试命令和不应提交的内容。 |
| [`Makefile`](../Makefile) | 构建普通 CLI、内嵌 Vulkan 的 Linux CLI 及开发用模块，并运行测试。 |
| [`PLAN.md`](../PLAN.md) | 双语版本范围、验证状态及发布包验收条件。 |
| [`README.md`](../README.md) | 默认英文首页，包含快速开始和兼容范围。 |
| [`README.zh-CN.md`](../README.zh-CN.md) | 简体中文首页。 |
| [`bloodforge`](../bloodforge) | 源码目录下的 Shell 启动脚本，直接调用 `bin/bloodforge`。 |

## `core`

| 文件 | 用途 |
|---|---|
| [`core/.gitignore`](../core/.gitignore) | 排除直接在 `core/` 下构建的几何可执行文件。 |
| [`core/README.md`](../core/README.md) | 说明 `.bf` 语法、参数范围、变换顺序和命令输入输出约定。 |
| [`core/blend_beauty.blood`](../core/blend_beauty.blood) | 原生离线渲染命令和 Blender 场景装配。 |
| [`core/blend_beauty_lights.blood`](../core/blend_beauty_lights.blood) | 读取 Beauty 保存灯光。 |
| [`core/blend_beauty_materials.blood`](../core/blend_beauty_materials.blood) | 读取受支持的材质、内嵌贴图、灯光和世界设置。 |
| [`core/blend_beauty_world.blood`](../core/blend_beauty_world.blood) | 读取受支持的 World 背景、方向渐变及镜头光线分支。 |
| [`core/blend_bevel.blood`](../core/blend_bevel.blood) | 校验静态倒角参数。 |
| [`core/blend_bevel_tests.blood`](../core/blend_bevel_tests.blood) | 测试：校验静态倒角参数。 |
| [`core/blend_bone45.blood`](../core/blend_bone45.blood) | 解析 4.5 刚性骨骼父级。 |
| [`core/blend_camera_animation.blood`](../core/blend_camera_animation.blood) | 读取和采样受支持的 Blender 相机关键帧，包括保存的贝塞尔控制柄。 |
| [`core/blend_camera_animation_tests.blood`](../core/blend_camera_animation_tests.blood) | 相机原生插值的单元测试。 |
| [`core/blend_container.blood`](../core/blend_container.blood) | 读取原始和 Zstandard 格式的 Blender 文件头与数据块。 |
| [`core/blend_data_materials.blood`](../core/blend_data_materials.blood) | 为数据通道筛选首个不透明表面。 |
| [`core/blend_depth.blood`](../core/blend_depth.blood) | 写入并发布深度、法线和 ID。 |
| [`core/blend_dna.blood`](../core/blend_dna.blood) | 解析 SDNA 模式并读取带类型的数据块字段。 |
| [`core/blend_finals.blood`](../core/blend_finals.blood) | 调度追踪、检查点与续跑。 |
| [`core/blend_finals_tests.blood`](../core/blend_finals_tests.blood) | 测试：调度追踪、检查点与续跑。 |
| [`core/blend_inspect.blood`](../core/blend_inspect.blood) | 解析已保存的场景、视图层和对象清单。 |
| [`core/blend_motion45.blood`](../core/blend_motion45.blood) | 采样 Blender 4.5 物体运动。 |
| [`core/blend_motion45_tests.blood`](../core/blend_motion45_tests.blood) | 测试：采样 Blender 4.5 物体运动。 |
| [`core/blend_packed_color_tests.blood`](../core/blend_packed_color_tests.blood) | 测试：内嵌基色。 |
| [`core/blend_parent_motion.blood`](../core/blend_parent_motion.blood) | 求值父节点变换。 |
| [`core/blend_parent_motion_tests.blood`](../core/blend_parent_motion_tests.blood) | 测试：求值父节点变换。 |
| [`core/blend_preview.blood`](../core/blend_preview.blood) | 解析保存的对象变换和透视摄影机，渲染 Blender 白模图。 |
| [`core/blend_preview_curve.blood`](../core/blend_preview_curve.blood) | 准备预览用曲线几何。 |
| [`core/blend_preview_materials.blood`](../core/blend_preview_materials.blood) | 识别白模渲染中应跳过的体积和玻璃表面。 |
| [`core/blend_preview_mesh.blood`](../core/blend_preview_mesh.blood) | 读取保存的网格属性并将多边形三角化。 |
| [`core/blend_shapes45.blood`](../core/blend_shapes45.blood) | 采样相对形态键。 |
| [`core/blend_shapes45_tests.blood`](../core/blend_shapes45_tests.blood) | 测试：采样相对形态键。 |
| [`core/blend_static_color.blood`](../core/blend_static_color.blood) | 将保存的几何与逐面材质适配到共用的彩色静帧模型。 |
| [`core/blend_static_color_tests.blood`](../core/blend_static_color_tests.blood) | 跨 Blender 版本检查统一后的材质槽、拓扑与变换。 |
| [`core/blend_trim45_tests.blood`](../core/blend_trim45_tests.blood) | 测试：POLY 生长裁剪。 |
| [`core/blend_video.blood`](../core/blend_video.blood) | Blender 原生视频命令、按标记选择相机及逐帧渲染。 |
| [`core/blend_video_camera45.blood`](../core/blend_video_camera45.blood) | 采样 4.5 相机姿态与光学参数。 |
| [`core/blend_video_curve.blood`](../core/blend_video_curve.blood) | 准备曲线动画预览。 |
| [`core/blend_video_preflight.blood`](../core/blend_video_preflight.blood) | 报告预览准入结果而不绘图。 |
| [`core/blend_video_sun.blood`](../core/blend_video_sun.blood) | 读取保存的预览太阳光。 |
| [`core/blend_video_tracks.blood`](../core/blend_video_tracks.blood) | 解析视频动画轨道。 |
| [`core/blend_video_vulkan_lit.blood`](../core/blend_video_vulkan_lit.blood) | 检查 Blender 静态纯色场景，准备内嵌 Vulkan 光照预览的几何和摄影机矩阵。 |
| [`core/blend_video_workers.blood`](../core/blend_video_workers.blood) | 调度双帧 CPU 预览。 |
| [`core/capabilities.blood`](../core/capabilities.blood) | 无需场景的渲染方式清单、编码器检查和带版本的报告。 |
| [`core/finals_exr.blood`](../core/finals_exr.blood) | 编码线性 EXR 帧与元数据。 |
| [`core/glb_read.blood`](../core/glb_read.blood) | 解析 GLB 容器、遍历活动场景并生成检查报告。 |
| [`core/glb_read.md`](../core/glb_read.md) | 原生 GLB 检查支持的子集及已知限制。 |
| [`core/glb_read_animation.blood`](../core/glb_read_animation.blood) | GLB 动画轨道的求值与插值。 |
| [`core/glb_read_assets.blood`](../core/glb_read_assets.blood) | 校验 GLB 数据访问器、网格及相关资产。 |
| [`core/glb_write.blood`](../core/glb_write.blood) | 原生工程转 GLB，写入几何、层级和动画。 |
| [`core/glb_write_materials.blood`](../core/glb_write_materials.blood) | 导出材质、贴图、相机和灯光的辅助函数。 |
| [`core/inspect.blood`](../core/inspect.blood) | 原生检查入口、共用 `.bfs.json` 加载和工程检查报告。 |
| [`core/main.blood`](../core/main.blood) | 解析 `.bf` 几何指令，构建和变换基本网格，输出 JSON 场景。 |
| [`core/main_tests.blood`](../core/main_tests.blood) | 用 Blood 编写的原生几何测试。 |

## `core/native`

| 文件 | 用途 |
|---|---|
| [`core/native/beauty.c`](../core/native/beauty.c) | 进程内 CPU BVH 路径追踪器。 |
| [`core/native/beauty_cuda.h`](../core/native/beauty_cuda.h) | 加载可选 CUDA 模块。 |
| [`core/native/beauty_trace.h`](../core/native/beauty_trace.h) | CPU 和设备共用的追踪例程。 |
| [`core/native/beauty_vulkan_finals.h`](../core/native/beauty_vulkan_finals.h) | 将主机准备的场景数据交给 Vulkan 终稿渲染器，记录内嵌版本或旧模块的续跑标识。 |
| [`core/native/capabilities.c`](../core/native/capabilities.c) | 限时执行 EGL 和 Vulkan 微型验证，并在内存中回读结果。 |
| [`core/native/capabilities.h`](../core/native/capabilities.h) | 原生环境探测的内部接口。 |
| [`core/native/cuda_abi.h`](../core/native/cuda_abi.h) | 带版本的 CUDA 模块接口。 |
| [`core/native/finals.cu`](../core/native/finals.cu) | 工程追踪 CUDA 内核与设备检查。 |
| [`core/native/mesh_bevel.c`](../core/native/mesh_bevel.c) | 生成倒角网格几何。 |
| [`core/native/preview_egl.c`](../core/native/preview_egl.c) | 创建 EGL 上下文、上传几何并绘制光照与阴影。 |
| [`core/native/preview_egl.h`](../core/native/preview_egl.h) | EGL 渲染路径与后端诊断的内部接口。 |
| [`core/native/preview_material.h`](../core/native/preview_material.h) | 原生预览材质定义。 |
| [`core/native/preview_vulkan.c`](../core/native/preview_vulkan.c) | Linux 可选 Vulkan 白模光栅化、设备选择及 RGB 像素回读。 |
| [`core/native/preview_vulkan.h`](../core/native/preview_vulkan.h) | Vulkan 模块的版本化接口与状态码。 |
| [`core/native/preview_vulkan_lit.h`](../core/native/preview_vulkan_lit.h) | 内嵌 Vulkan 固定光源投影与阴影绘制。 |
| [`core/native/preview_vulkan_loader.c`](../core/native/preview_vulkan_loader.c) | 将显式 Vulkan 光栅请求转发给内嵌实现或可执行文件旁的旧模块。 |

## `core/native/shaders`

| 文件 | 用途 |
|---|---|
| [`core/native/shaders/camera_normals.frag`](../core/native/shaders/camera_normals.frag) | 将有符号的绕序法线写入 Vulkan 浮点附件。 |
| [`core/native/shaders/camera_normals.vert`](../core/native/shaders/camera_normals.vert) | 以平面顶点属性传递相机空间面法线。 |
| [`core/native/shaders/clay.frag`](../core/native/shaders/clay.frag) | 输出平面灰度着色的 Vulkan 白模片元着色器。 |
| [`core/native/shaders/clay.vert`](../core/native/shaders/clay.vert) | 接收主机投影坐标及反向深度的 Vulkan 白模顶点着色器。 |
| [`core/native/shaders/color.frag`](../core/native/shaders/color.frag) | Vulkan 无光照彩色片元着色器，在线性光空间重复采样打包纹理并输出 RGB。 |
| [`core/native/shaders/color.vert`](../core/native/shaders/color.vert) | Vulkan 无光照彩色顶点着色器，传递反向深度及透视校正所需的 UV 数据。 |
| [`core/native/shaders/finals.comp`](../core/native/shaders/finals.comp) | Vulkan 计算着色器：生成摄影机射线、遍历 BVH 并计算两次反弹的光传输。 |
| [`core/native/shaders/linear_depth.frag`](../core/native/shaders/linear_depth.frag) | 输出以米为单位的 Vulkan 相机轴向线性深度。 |
| [`core/native/shaders/lit.frag`](../core/native/shaders/lit.frag) | 着色纯色表面并采样固定世界空间阴影图。 |
| [`core/native/shaders/lit.vert`](../core/native/shaders/lit.vert) | 将世界坐标几何投影到保存的摄影机。 |
| [`core/native/shaders/lit_shadow.vert`](../core/native/shaders/lit_shadow.vert) | 将世界坐标几何投影到固定光源阴影图。 |
| [`core/native/shaders/object_ids.frag`](../core/native/shaders/object_ids.frag) | 将深度测试胜出的网格 ID 写入无符号整数附件。 |
| [`core/native/shaders/object_ids.vert`](../core/native/shaders/object_ids.vert) | 传递裁剪后的位置、反向深度及精确的网格定义 ID。 |

## `core/native/vendor`

| 文件 | 用途 |
|---|---|
| [`core/native/vendor/README.md`](../core/native/vendor/README.md) | 解码器来源及本地内存限制修改。 |
| [`core/native/vendor/stb_image.h`](../core/native/vendor/stb_image.h) | 随源码分发的 PNG/JPEG 解码器，内含上游许可证。 |

## `core/native`（续）

| 文件 | 用途 |
|---|---|
| [`core/native/vulkan_depth_resolve.c`](../core/native/vulkan_depth_resolve.c) | 根据 Vulkan 胜出三角形编号，在真实像素中心重建 Blender 轴向深度。 |
| [`core/native/vulkan_dispatch.h`](../core/native/vulkan_dispatch.h) | 为内嵌光栅和计算路径提供从系统加载器解析的 Vulkan 函数表。 |
| [`core/native/vulkan_finals.c`](../core/native/vulkan_finals.c) | 可选 Linux Vulkan 终稿实现：选择设备、提交计算并读回浮点结果。 |
| [`core/native/vulkan_finals_abi.h`](../core/native/vulkan_finals_abi.h) | 带版本的 Vulkan 终稿接口及主机与着色器的数据布局。 |
| [`core/native/vulkan_runtime.c`](../core/native/vulkan_runtime.c) | 按需打开系统 Vulkan 加载器，跟踪无法确认完成的提交。 |
| [`core/native/vulkan_runtime.h`](../core/native/vulkan_runtime.h) | 内嵌 Vulkan 路径共用的加载器和隔离接口。 |

## `core`（续）

| 文件 | 用途 |
|---|---|
| [`core/package.blood`](../core/package.blood) | Blood 包清单，声明主程序入口。 |
| [`core/preview.blood`](../core/preview.blood) | 原生白模预览参数、场景准备及进程内 PNG 编码。 |
| [`core/preview_egl.blood`](../core/preview_egl.blood) | 光照预览 EGL 渲染接口。 |
| [`core/preview_raster.blood`](../core/preview_raster.blood) | 透视裁剪、深度缓冲光栅化和白模面着色。 |
| [`core/preview_video.blood`](../core/preview_video.blood) | 采样时间线，将 RGB 帧送入 FFmpeg 编码为 H.264 MP4。 |
| [`core/preview_vulkan.blood`](../core/preview_vulkan.blood) | 缩放极端范围的倒数深度，并将三角形传给可选 Vulkan 光栅渲染器。 |
| [`core/project_data.blood`](../core/project_data.blood) | 准备镜头表清单和数据预算。 |
| [`core/project_data_vulkan.blood`](../core/project_data_vulkan.blood) | 将原生 Stage 镜头表的帧接入 Vulkan 线性深度、相机法线及物体 ID 输出。 |
| [`core/project_finals.blood`](../core/project_finals.blood) | 为 CPU 或 CUDA 终稿烘焙镜头几何。 |
| [`core/project_preview_egl.blood`](../core/project_preview_egl.blood) | 为 EGL 准备工程姿态和灯光。 |
| [`core/shot_cache.blood`](../core/shot_cache.blood) | 生成并校验镜头 RGB 缓存键和记录。 |
| [`core/stage_attach.blood`](../core/stage_attach.blood) | 烘焙刚性附着轨道。 |
| [`core/stage_contact.blood`](../core/stage_contact.blood) | 测量物体落在承托面上的时间。 |
| [`core/stage_events.blood`](../core/stage_events.blood) | 将命名事件和帧偏移解析为经过校验的动画关键帧。 |
| [`core/stage_ik.blood`](../core/stage_ik.blood) | 烘焙双骨 IK 轨道。 |
| [`core/stage_output.blood`](../core/stage_output.blood) | 发布暂存产物且不替换已有文件。 |
| [`core/stage_review.blood`](../core/stage_review.blood) | 校验导演笔记并报告时序。 |
| [`core/stage_subtitles.blood`](../core/stage_subtitles.blood) | 生成 SRT 与 ASS 审片字幕。 |
| [`core/stage_transform.blood`](../core/stage_transform.blood) | 原生变换矩阵、相机朝向和关键帧插值。 |
| [`core/stage_validation.blood`](../core/stage_validation.blood) | 校验原生场景的摄影机、灯光、贴图、材质和网格绑定。 |
| [`core/static_color.blood`](../core/static_color.blood) | 光栅化统一后的拓扑、变换、相机和颜色，不读取 Blender 元数据。 |

## `core/tests`

| 文件 | 用途 |
|---|---|
| [`core/tests/egl_device_check.c`](../core/tests/egl_device_check.c) | 验证 EGL 选卡和清理。 |
| [`core/tests/egl_index_check.c`](../core/tests/egl_index_check.c) | 验证 EGL 索引上传。 |
| [`core/tests/egl_shadow_check.c`](../core/tests/egl_shadow_check.c) | 验证 EGL 阴影更新。 |
| [`core/tests/fail_depth_close.c`](../core/tests/fail_depth_close.c) | 注入数据通道关闭失败。 |
| [`core/tests/fail_finals_decode_alloc.c`](../core/tests/fail_finals_decode_alloc.c) | 注入贴图解码分配失败。 |
| [`core/tests/fail_project_write.c`](../core/tests/fail_project_write.c) | 仅对指定的项目深度或对象 ID 暂存文件注入写入故障。 |

## `core/tests/fixtures`

| 文件 | 用途 |
|---|---|
| [`core/tests/fixtures/author-tile.jpg`](../core/tests/fixtures/author-tile.jpg) | 用于制作内嵌贴图测试场景的 JPEG 图块。 |
| [`core/tests/fixtures/author_beauty.py`](../core/tests/fixtures/author_beauty.py) | 仅供测试使用：用 Blender 重新生成测试场景。 |
| [`core/tests/fixtures/author_beauty_decode_exhausted.py`](../core/tests/fixtures/author_beauty_decode_exhausted.py) | 生成 beauty decode exhausted 测试场景。 |
| [`core/tests/fixtures/author_beauty_targets.py`](../core/tests/fixtures/author_beauty_targets.py) | 仅供测试使用：用 Blender 重新生成着色器目标场景。 |
| [`core/tests/fixtures/author_beauty_world.py`](../core/tests/fixtures/author_beauty_world.py) | 仅供测试使用：用 Blender 重新生成 World 节点场景。 |
| [`core/tests/fixtures/author_blender45_data.py`](../core/tests/fixtures/author_blender45_data.py) | 生成 blender45 data 测试场景。 |
| [`core/tests/fixtures/author_blender45_finals.py`](../core/tests/fixtures/author_blender45_finals.py) | 生成 blender45 finals 测试场景。 |
| [`core/tests/fixtures/author_blender45_finals_precision.py`](../core/tests/fixtures/author_blender45_finals_precision.py) | 生成 blender45 finals precision 测试场景。 |
| [`core/tests/fixtures/author_blender45_inspect.py`](../core/tests/fixtures/author_blender45_inspect.py) | 生成 blender45 inspect 测试场景。 |
| [`core/tests/fixtures/author_blender45_still.py`](../core/tests/fixtures/author_blender45_still.py) | 生成 blender45 still 测试场景。 |
| [`core/tests/fixtures/author_blender45_visibility.py`](../core/tests/fixtures/author_blender45_visibility.py) | 生成 blender45 visibility 测试场景。 |
| [`core/tests/fixtures/author_blender52_clay.py`](../core/tests/fixtures/author_blender52_clay.py) | 生成 blender52 clay 测试场景。 |
| [`core/tests/fixtures/author_blender52_egl.py`](../core/tests/fixtures/author_blender52_egl.py) | 生成 blender52 egl 测试场景。 |
| [`core/tests/fixtures/author_blender52_moving_passes.py`](../core/tests/fixtures/author_blender52_moving_passes.py) | 生成 blender52 moving passes 测试场景。 |
| [`core/tests/fixtures/author_blender_lts.py`](../core/tests/fixtures/author_blender_lts.py) | 生成 blender lts 测试场景。 |
| [`core/tests/fixtures/author_camera_bezier.py`](../core/tests/fixtures/author_camera_bezier.py) | 用 Blender 生成贝塞尔运镜测试场景和求值参考数据。 |
| [`core/tests/fixtures/author_camera_cuts.py`](../core/tests/fixtures/author_camera_cuts.py) | 用 Blender 生成切镜测试场景和求值参考数据。 |
| [`core/tests/fixtures/author_camera_video.py`](../core/tests/fixtures/author_camera_video.py) | 用 Blender 生成最初的相机视频测试场景和参考数据。 |
| [`core/tests/fixtures/author_color.py`](../core/tests/fixtures/author_color.py) | 离线重新生成带内嵌贴图的彩色预览测试场景。 |
| [`core/tests/fixtures/author_depth.py`](../core/tests/fixtures/author_depth.py) | 生成 depth 测试场景。 |
| [`core/tests/fixtures/author_fixed_clay.py`](../core/tests/fixtures/author_fixed_clay.py) | 无相机折叠网格夹具，以及 Blender 投影和射线相交参考。 |
| [`core/tests/fixtures/author_fixed_clay_links.py`](../core/tests/fixtures/author_fixed_clay_links.py) | 生成 fixed clay links 测试场景。 |
| [`core/tests/fixtures/author_fixed_clay_ngon.py`](../core/tests/fixtures/author_fixed_clay_ngon.py) | 生成 fixed clay ngon 测试场景。 |
| [`core/tests/fixtures/author_glass.py`](../core/tests/fixtures/author_glass.py) | 生成 glass 测试场景。 |
| [`core/tests/fixtures/author_motion53.py`](../core/tests/fixtures/author_motion53.py) | 生成 motion53 测试场景。 |
| [`core/tests/fixtures/author_normals.py`](../core/tests/fixtures/author_normals.py) | 生成 normals 测试场景。 |
| [`core/tests/fixtures/author_object_ids.py`](../core/tests/fixtures/author_object_ids.py) | 生成 object ids 测试场景。 |
| [`core/tests/fixtures/author_open_poly_45.py`](../core/tests/fixtures/author_open_poly_45.py) | 生成 open poly 45 测试场景。 |
| [`core/tests/fixtures/author_packed_color.py`](../core/tests/fixtures/author_packed_color.py) | 生成 packed color 测试场景。 |
| [`core/tests/fixtures/author_round_poly.py`](../core/tests/fixtures/author_round_poly.py) | 生成 round poly 测试场景。 |
| [`core/tests/fixtures/author_static_beauty.py`](../core/tests/fixtures/author_static_beauty.py) | 生成 static beauty 测试场景。 |
| [`core/tests/fixtures/author_static_bevel.py`](../core/tests/fixtures/author_static_bevel.py) | 生成 static bevel 测试场景。 |
| [`core/tests/fixtures/author_static_color.py`](../core/tests/fixtures/author_static_color.py) | 创建、审计并重读等价的彩色静帧测试场景，记录独立的保存场景和材质区域参考值。 |
| [`core/tests/fixtures/author_two_segment_bevel.py`](../core/tests/fixtures/author_two_segment_bevel.py) | 生成 two segment bevel 测试场景。 |
| [`core/tests/fixtures/author_video_bevel.py`](../core/tests/fixtures/author_video_bevel.py) | 生成 video bevel 测试场景。 |
| [`core/tests/fixtures/author_video_bevel_texture.py`](../core/tests/fixtures/author_video_bevel_texture.py) | 生成 video bevel texture 测试场景。 |
| [`core/tests/fixtures/author_video_poly.py`](../core/tests/fixtures/author_video_poly.py) | 生成 video poly 测试场景。 |
| [`core/tests/fixtures/author_video_quad.py`](../core/tests/fixtures/author_video_quad.py) | 生成 video quad 测试场景。 |
| [`core/tests/fixtures/author_vulkan_blend_depth_winner.py`](../core/tests/fixtures/author_vulkan_blend_depth_winner.py) | 保存并重开绕序相反的三角形，验证 D32 深度相等和相邻时的胜出面。 |
| [`core/tests/fixtures/author_vulkan_blend_lit.py`](../core/tests/fixtures/author_vulkan_blend_lit.py) | 生成静态纯色场景、拒绝样例及保存摄影机的独立光照采样。 |
| [`core/tests/fixtures/author_vulkan_blend_normals.py`](../core/tests/fixtures/author_vulkan_blend_normals.py) | 生成并重开带镜像变换、位移动画及切镜的 Blender 齿轮场景。 |
| [`core/tests/fixtures/beauty-dark.blend`](../core/tests/fixtures/beauty-dark.blend) | 没有有效光源的测试场景。 |
| [`core/tests/fixtures/beauty-decode-exhausted.blend`](../core/tests/fixtures/beauty-decode-exhausted.blend) | beauty decode exhausted 的 Blender 测试输入。 |
| [`core/tests/fixtures/beauty-indirect.blend`](../core/tests/fixtures/beauty-indirect.blend) | 验证发光几何间接照明的测试场景。 |
| [`core/tests/fixtures/beauty-jpg.blend`](../core/tests/fixtures/beauty-jpg.blend) | 内嵌 JPEG 贴图的测试场景。 |
| [`core/tests/fixtures/beauty-png.blend`](../core/tests/fixtures/beauty-png.blend) | 内嵌 PNG 贴图的测试场景。 |
| [`core/tests/fixtures/beauty-point.blend`](../core/tests/fixtures/beauty-point.blend) | 点光源测试场景。 |
| [`core/tests/fixtures/beauty-sun.blend`](../core/tests/fixtures/beauty-sun.blend) | 太阳光测试场景。 |
| [`core/tests/fixtures/beauty-target-eevee-only.blend`](../core/tests/fixtures/beauty-target-eevee-only.blend) | 验证跳过仅供 Eevee 使用的着色器。 |
| [`core/tests/fixtures/beauty-target-exact.blend`](../core/tests/fixtures/beauty-target-exact.blend) | 验证优先选用 Cycles 专用输出。 |
| [`core/tests/fixtures/beauty-target-fallback.blend`](../core/tests/fixtures/beauty-target-fallback.blend) | 验证回退到 All 通用输出。 |
| [`core/tests/fixtures/beauty-world-camera.blend`](../core/tests/fixtures/beauty-world-camera.blend) | 仅在镜头中可见的方向渐变测试场景。 |
| [`core/tests/fixtures/beauty-world-direct.blend`](../core/tests/fixtures/beauty-world-direct.blend) | 方向背景直连 World Output 的测试场景。 |
| [`core/tests/fixtures/beauty-world-lighting.blend`](../core/tests/fixtures/beauty-world-lighting.blend) | 由 World 方向分支照亮、没有灯具的测试场景。 |
| [`core/tests/fixtures/beauty-world-unsupported.blend`](../core/tests/fixtures/beauty-world-unsupported.blend) | 不受支持的 World 颜色插值测试场景。 |
| [`core/tests/fixtures/blender45-inspect-oracle.json`](../core/tests/fixtures/blender45-inspect-oracle.json) | blender45 inspect 的预期结果。 |
| [`core/tests/fixtures/blender45-inspect-zstd.blend`](../core/tests/fixtures/blender45-inspect-zstd.blend) | blender45 inspect zstd 的 Blender 测试输入。 |
| [`core/tests/fixtures/blender45-inspect.blend`](../core/tests/fixtures/blender45-inspect.blend) | blender45 inspect 的 Blender 测试输入。 |
| [`core/tests/fixtures/blender45-still-oracle.json`](../core/tests/fixtures/blender45-still-oracle.json) | blender45 still 的预期结果。 |
| [`core/tests/fixtures/blender45-still-zstd.blend`](../core/tests/fixtures/blender45-still-zstd.blend) | blender45 still zstd 的 Blender 测试输入。 |
| [`core/tests/fixtures/blender45-still.blend`](../core/tests/fixtures/blender45-still.blend) | blender45 still 的 Blender 测试输入。 |
| [`core/tests/fixtures/camera-bezier-oracle.json`](../core/tests/fixtures/camera-bezier-oracle.json) | Blender 求值得到的贝塞尔运镜参考采样。 |
| [`core/tests/fixtures/camera-bezier-shot.blend`](../core/tests/fixtures/camera-bezier-shot.blend) | 带有自定义贝塞尔控制柄的透视运镜。 |
| [`core/tests/fixtures/camera-cuts-oracle.json`](../core/tests/fixtures/camera-cuts-oracle.json) | Blender 求值得到的切镜参考采样。 |
| [`core/tests/fixtures/camera-cuts-orthographic.blend`](../core/tests/fixtures/camera-cuts-orthographic.blend) | 后续切点切到不受支持的正交相机的变体。 |
| [`core/tests/fixtures/camera-cuts-three-shot.blend`](../core/tests/fixtures/camera-cuts-three-shot.blend) | 固定 → 移动 → 固定的三个透视镜头，由时间线标记绑定相机。 |
| [`core/tests/fixtures/camera-video-backdrop.blend`](../core/tests/fixtures/camera-video-backdrop.blend) | 用于测试整段光栅化预算的大面积背景网格。 |
| [`core/tests/fixtures/camera-video-bezier.blend`](../core/tests/fixtures/camera-video-bezier.blend) | 含贝塞尔插值片段的单相机测试场景。 |
| [`core/tests/fixtures/camera-video-cut.blend`](../core/tests/fixtures/camera-video-cut.blend) | 绑定到已保存时间线标记的单台相机。 |
| [`core/tests/fixtures/camera-video-direct.blend`](../core/tests/fixtures/camera-video-direct.blend) | 单相机直接动画基准。 |
| [`core/tests/fixtures/camera-video-fractional.blend`](../core/tests/fixtures/camera-video-fractional.blend) | 不受支持的分数帧常量关键帧。 |
| [`core/tests/fixtures/camera-video-lens.blend`](../core/tests/fixtures/camera-video-lens.blend) | 不受支持的镜头参数动画。 |
| [`core/tests/fixtures/camera-video-material.blend`](../core/tests/fixtures/camera-video-material.blend) | 不受支持的材质数据块动画。 |
| [`core/tests/fixtures/camera-video-mesh.blend`](../core/tests/fixtures/camera-video-mesh.blend) | 不受支持的网格对象动画。 |
| [`core/tests/fixtures/camera-video-nla.blend`](../core/tests/fixtures/camera-video-nla.blend) | 不受支持的相机 NLA 片段。 |
| [`core/tests/fixtures/camera-video-node-color.blend`](../core/tests/fixtures/camera-video-node-color.blend) | 不受支持的底色节点输入动画。 |
| [`core/tests/fixtures/camera-video-oracle.json`](../core/tests/fixtures/camera-video-oracle.json) | Blender 求值得到的基准相机参考数据。 |
| [`core/tests/fixtures/camera-video-packed.blend`](../core/tests/fixtures/camera-video-packed.blend) | 跨视频帧采样内嵌贴图。 |
| [`core/tests/fixtures/camera-video-parent.blend`](../core/tests/fixtures/camera-video-parent.blend) | 不受支持的带父级相机。 |
| [`core/tests/fixtures/color-reversed.blend`](../core/tests/fixtures/color-reversed.blend) | 绘制顺序反转的同一彩色预览测试场景。 |
| [`core/tests/fixtures/color-target-cycles.blend`](../core/tests/fixtures/color-target-cycles.blend) | 保存为 Cycles 渲染引擎的彩色预览测试场景。 |
| [`core/tests/fixtures/color-target-eevee.blend`](../core/tests/fixtures/color-target-eevee.blend) | 保存为 Eevee 渲染引擎的彩色预览测试场景。 |
| [`core/tests/fixtures/color-target-workbench.blend`](../core/tests/fixtures/color-target-workbench.blend) | 验证通用材质输出选择的彩色预览测试场景。 |
| [`core/tests/fixtures/color.blend`](../core/tests/fixtures/color.blend) | 含内嵌贴图与重叠几何的彩色预览测试场景。 |
| [`core/tests/fixtures/depth-scaled.blend`](../core/tests/fixtures/depth-scaled.blend) | depth scaled 的 Blender 测试输入。 |
| [`core/tests/fixtures/first-opaque-glass.blend`](../core/tests/fixtures/first-opaque-glass.blend) | first opaque glass 的 Blender 测试输入。 |
| [`core/tests/fixtures/fixed-clay-library.blend`](../core/tests/fixtures/fixed-clay-library.blend) | fixed clay library 的 Blender 测试输入。 |
| [`core/tests/fixtures/fixed-clay-linked-collection.blend`](../core/tests/fixtures/fixed-clay-linked-collection.blend) | fixed clay linked collection 的 Blender 测试输入。 |
| [`core/tests/fixtures/fixed-clay-linked-object.blend`](../core/tests/fixtures/fixed-clay-linked-object.blend) | fixed clay linked object 的 Blender 测试输入。 |
| [`core/tests/fixtures/fixed-clay-ngon-oracle.json`](../core/tests/fixtures/fixed-clay-ngon-oracle.json) | fixed clay ngon 的预期结果。 |
| [`core/tests/fixtures/fixed-clay-ngon.blend`](../core/tests/fixtures/fixed-clay-ngon.blend) | fixed clay ngon 的 Blender 测试输入。 |
| [`core/tests/fixtures/fixed-clay-oracle.json`](../core/tests/fixtures/fixed-clay-oracle.json) | 无相机折叠网格夹具，以及 Blender 投影和射线相交参考。 |
| [`core/tests/fixtures/fixed-clay.blend`](../core/tests/fixtures/fixed-clay.blend) | 无相机折叠网格夹具，以及 Blender 投影和射线相交参考。 |
| [`core/tests/fixtures/glb-animation.glb`](../core/tests/fixtures/glb-animation.glb) | 用于独立验证 GLB 动画读取和采样的参考数据。 |
| [`core/tests/fixtures/glb-animation.oracle.json`](../core/tests/fixtures/glb-animation.oracle.json) | 用于独立验证 GLB 动画读取和采样的参考数据。 |
| [`core/tests/fixtures/glb-assets.glb`](../core/tests/fixtures/glb-assets.glb) | 用于独立验证 GLB 资产读取的参考数据。 |
| [`core/tests/fixtures/glb-assets.oracle.json`](../core/tests/fixtures/glb-assets.oracle.json) | 用于独立验证 GLB 资产读取的参考数据。 |
| [`core/tests/fixtures/nested.bfs.json`](../core/tests/fixtures/nested.bfs.json) | 用于验证层级世界变换和动画的小型场景。 |
| [`core/tests/fixtures/normals-winding.blend`](../core/tests/fixtures/normals-winding.blend) | normals winding 的 Blender 测试输入。 |
| [`core/tests/fixtures/object-ids.blend`](../core/tests/fixtures/object-ids.blend) | object ids 的 Blender 测试输入。 |
| [`core/tests/fixtures/open-poly-45-fixed-zstd.blend`](../core/tests/fixtures/open-poly-45-fixed-zstd.blend) | open poly 45 fixed zstd 的 Blender 测试输入。 |
| [`core/tests/fixtures/open-poly-45-oracle.json`](../core/tests/fixtures/open-poly-45-oracle.json) | open poly 45 的预期结果。 |
| [`core/tests/fixtures/open-poly-45-zstd.blend`](../core/tests/fixtures/open-poly-45-zstd.blend) | open poly 45 zstd 的 Blender 测试输入。 |
| [`core/tests/fixtures/open-poly-45.blend`](../core/tests/fixtures/open-poly-45.blend) | open poly 45 的 Blender 测试输入。 |
| [`core/tests/fixtures/packed-color-45-zstd.blend`](../core/tests/fixtures/packed-color-45-zstd.blend) | packed color 45 zstd 的 Blender 测试输入。 |
| [`core/tests/fixtures/packed-color-45.blend`](../core/tests/fixtures/packed-color-45.blend) | packed color 45 的 Blender 测试输入。 |
| [`core/tests/fixtures/packed-color-52.blend`](../core/tests/fixtures/packed-color-52.blend) | packed color 52 的 Blender 测试输入。 |
| [`core/tests/fixtures/packed-color-oracle.json`](../core/tests/fixtures/packed-color-oracle.json) | packed color 的预期结果。 |
| [`core/tests/fixtures/round-poly-clay.blend`](../core/tests/fixtures/round-poly-clay.blend) | round poly clay 的 Blender 测试输入。 |
| [`core/tests/fixtures/round-poly-hairpin-a-triangles.blend`](../core/tests/fixtures/round-poly-hairpin-a-triangles.blend) | round poly hairpin a triangles 的 Blender 测试输入。 |
| [`core/tests/fixtures/round-poly-hairpin-a.blend`](../core/tests/fixtures/round-poly-hairpin-a.blend) | round poly hairpin a 的 Blender 测试输入。 |
| [`core/tests/fixtures/round-poly-hairpin-b-triangles.blend`](../core/tests/fixtures/round-poly-hairpin-b-triangles.blend) | round poly hairpin b triangles 的 Blender 测试输入。 |
| [`core/tests/fixtures/round-poly-hairpin-b.blend`](../core/tests/fixtures/round-poly-hairpin-b.blend) | round poly hairpin b 的 Blender 测试输入。 |
| [`core/tests/fixtures/round-poly-hairpin-c-triangles.blend`](../core/tests/fixtures/round-poly-hairpin-c-triangles.blend) | round poly hairpin c triangles 的 Blender 测试输入。 |
| [`core/tests/fixtures/round-poly-hairpin-c.blend`](../core/tests/fixtures/round-poly-hairpin-c.blend) | round poly hairpin c 的 Blender 测试输入。 |
| [`core/tests/fixtures/round-poly-linked.blend`](../core/tests/fixtures/round-poly-linked.blend) | round poly linked 的 Blender 测试输入。 |
| [`core/tests/fixtures/round-poly-oracle.json`](../core/tests/fixtures/round-poly-oracle.json) | round poly 的预期结果。 |
| [`core/tests/fixtures/round-poly-reference.blend`](../core/tests/fixtures/round-poly-reference.blend) | round poly reference 的 Blender 测试输入。 |
| [`core/tests/fixtures/round-poly-unsupported.blend`](../core/tests/fixtures/round-poly-unsupported.blend) | round poly unsupported 的 Blender 测试输入。 |
| [`core/tests/fixtures/static-beauty-45-emitters.blend`](../core/tests/fixtures/static-beauty-45-emitters.blend) | static beauty 45 emitters 的 Blender 测试输入。 |
| [`core/tests/fixtures/static-beauty-45-off.blend`](../core/tests/fixtures/static-beauty-45-off.blend) | static beauty 45 off 的 Blender 测试输入。 |
| [`core/tests/fixtures/static-beauty-45-zstd.blend`](../core/tests/fixtures/static-beauty-45-zstd.blend) | static beauty 45 zstd 的 Blender 测试输入。 |
| [`core/tests/fixtures/static-beauty-45.blend`](../core/tests/fixtures/static-beauty-45.blend) | static beauty 45 的 Blender 测试输入。 |
| [`core/tests/fixtures/static-beauty-52.blend`](../core/tests/fixtures/static-beauty-52.blend) | static beauty 52 的 Blender 测试输入。 |
| [`core/tests/fixtures/static-beauty-oracle.json`](../core/tests/fixtures/static-beauty-oracle.json) | static beauty 的预期结果。 |
| [`core/tests/fixtures/static-bevel-45-zstd.blend`](../core/tests/fixtures/static-bevel-45-zstd.blend) | static bevel 45 zstd 的 Blender 测试输入。 |
| [`core/tests/fixtures/static-bevel-45.blend`](../core/tests/fixtures/static-bevel-45.blend) | static bevel 45 的 Blender 测试输入。 |
| [`core/tests/fixtures/static-bevel-oracle.json`](../core/tests/fixtures/static-bevel-oracle.json) | static bevel 的预期结果。 |
| [`core/tests/fixtures/static-color-45-zstd.blend`](../core/tests/fixtures/static-color-45-zstd.blend) | 合成的 Blender 4.5 未压缩／Zstandard 与 5.2 未压缩彩色测试文件，包含网格材质槽和对象材质槽。 |
| [`core/tests/fixtures/static-color-45.blend`](../core/tests/fixtures/static-color-45.blend) | 合成的 Blender 4.5 未压缩／Zstandard 与 5.2 未压缩彩色测试文件，包含网格材质槽和对象材质槽。 |
| [`core/tests/fixtures/static-color-52.blend`](../core/tests/fixtures/static-color-52.blend) | 合成的 Blender 4.5 未压缩／Zstandard 与 5.2 未压缩彩色测试文件，包含网格材质槽和对象材质槽。 |
| [`core/tests/fixtures/static-color-oracle.json`](../core/tests/fixtures/static-color-oracle.json) | 创建、审计并重读等价的彩色静帧测试场景，记录独立的保存场景和材质区域参考值。 |
| [`core/tests/fixtures/two-segment-bevel-45-zstd.blend`](../core/tests/fixtures/two-segment-bevel-45-zstd.blend) | two segment bevel 45 zstd 的 Blender 测试输入。 |
| [`core/tests/fixtures/two-segment-bevel-45.blend`](../core/tests/fixtures/two-segment-bevel-45.blend) | two segment bevel 45 的 Blender 测试输入。 |
| [`core/tests/fixtures/two-segment-bevel-52-zstd.blend`](../core/tests/fixtures/two-segment-bevel-52-zstd.blend) | two segment bevel 52 zstd 的 Blender 测试输入。 |
| [`core/tests/fixtures/two-segment-bevel-52.blend`](../core/tests/fixtures/two-segment-bevel-52.blend) | two segment bevel 52 的 Blender 测试输入。 |
| [`core/tests/fixtures/two-segment-bevel-oracle.json`](../core/tests/fixtures/two-segment-bevel-oracle.json) | two segment bevel 的预期结果。 |
| [`core/tests/fixtures/video-bevel-oracle.json`](../core/tests/fixtures/video-bevel-oracle.json) | video bevel 的预期结果。 |
| [`core/tests/fixtures/video-bevel-textured-oracle.json`](../core/tests/fixtures/video-bevel-textured-oracle.json) | video bevel textured 的预期结果。 |
| [`core/tests/fixtures/video-bevel-textured.blend`](../core/tests/fixtures/video-bevel-textured.blend) | video bevel textured 的 Blender 测试输入。 |
| [`core/tests/fixtures/video-bevel-three.blend`](../core/tests/fixtures/video-bevel-three.blend) | video bevel three 的 Blender 测试输入。 |
| [`core/tests/fixtures/video-bevel-unsupported.blend`](../core/tests/fixtures/video-bevel-unsupported.blend) | video bevel unsupported 的 Blender 测试输入。 |
| [`core/tests/fixtures/video-folded-quad-oracle.json`](../core/tests/fixtures/video-folded-quad-oracle.json) | video folded quad 的预期结果。 |
| [`core/tests/fixtures/video-folded-quad.blend`](../core/tests/fixtures/video-folded-quad.blend) | video folded quad 的 Blender 测试输入。 |
| [`core/tests/fixtures/video-poly-clip-limit.blend`](../core/tests/fixtures/video-poly-clip-limit.blend) | video poly clip limit 的 Blender 测试输入。 |
| [`core/tests/fixtures/video-poly-fixed-clip-limit.blend`](../core/tests/fixtures/video-poly-fixed-clip-limit.blend) | video poly fixed clip limit 的 Blender 测试输入。 |
| [`core/tests/fixtures/video-poly-hidden.blend`](../core/tests/fixtures/video-poly-hidden.blend) | video poly hidden 的 Blender 测试输入。 |
| [`core/tests/fixtures/video-poly-material.blend`](../core/tests/fixtures/video-poly-material.blend) | video poly material 的 Blender 测试输入。 |
| [`core/tests/fixtures/video-poly-oracle.json`](../core/tests/fixtures/video-poly-oracle.json) | video poly 的预期结果。 |
| [`core/tests/fixtures/video-poly-parented.blend`](../core/tests/fixtures/video-poly-parented.blend) | video poly parented 的 Blender 测试输入。 |
| [`core/tests/fixtures/video-poly-raw.blend`](../core/tests/fixtures/video-poly-raw.blend) | video poly raw 的 Blender 测试输入。 |
| [`core/tests/fixtures/video-poly-unsupported.blend`](../core/tests/fixtures/video-poly-unsupported.blend) | video poly unsupported 的 Blender 测试输入。 |
| [`core/tests/fixtures/video-poly-zstd.blend`](../core/tests/fixtures/video-poly-zstd.blend) | video poly zstd 的 Blender 测试输入。 |
| [`core/tests/fixtures/video-poly.md`](../core/tests/fixtures/video-poly.md) | 说明 POLY 视频夹具。 |

## `core/tests`（续）

| 文件 | 用途 |
|---|---|
| [`core/tests/test_blend_beauty.py`](../core/tests/test_blend_beauty.py) | 测试原生离线渲染、场景灯光、贴图和间接光。 |
| [`core/tests/test_blend_beauty_targets.py`](../core/tests/test_blend_beauty_targets.py) | 验证材质和世界着色器的 Cycles 输出选择。 |
| [`core/tests/test_blend_beauty_world.py`](../core/tests/test_blend_beauty_world.py) | 验证 World 照明、镜头背景和不受支持的分支。 |
| [`core/tests/test_blend_camera_cuts_basic.py`](../core/tests/test_blend_camera_cuts_basic.py) | 冒烟验证原生程序接受绑定到时间线标记的已保存相机。 |
| [`core/tests/test_blend_color.py`](../core/tests/test_blend_color.py) | 验证保存帧底色、内嵌贴图、裁剪和遮挡。 |
| [`core/tests/test_blend_depth.py`](../core/tests/test_blend_depth.py) | 命令行回归测试：blend depth。 |
| [`core/tests/test_blend_finals.py`](../core/tests/test_blend_finals.py) | 命令行回归测试：blend finals。 |
| [`core/tests/test_blend_first_opaque.py`](../core/tests/test_blend_first_opaque.py) | 命令行回归测试：blend first opaque。 |
| [`core/tests/test_blend_inspect.py`](../core/tests/test_blend_inspect.py) | 验证原生 Blender 对象清单、压缩与未压缩结果一致性及错误输入。 |
| [`core/tests/test_blend_normals.py`](../core/tests/test_blend_normals.py) | 命令行回归测试：blend normals。 |
| [`core/tests/test_blend_object_ids.py`](../core/tests/test_blend_object_ids.py) | 命令行回归测试：blend object ids。 |
| [`core/tests/test_blend_preview.py`](../core/tests/test_blend_preview.py) | 验证 Blender 保存帧白模图、摄影机选项和几何处理。 |
| [`core/tests/test_blend_round_poly.py`](../core/tests/test_blend_round_poly.py) | 命令行回归测试：blend round poly。 |
| [`core/tests/test_blend_video.py`](../core/tests/test_blend_video.py) | 测试原生 MP4，在两种模式下对照 Blender 参考数据验证切镜与贝塞尔运镜。 |
| [`core/tests/test_blend_video_bevel.py`](../core/tests/test_blend_video_bevel.py) | 命令行回归测试：blend video bevel。 |
| [`core/tests/test_blend_video_poly.py`](../core/tests/test_blend_video_poly.py) | 命令行回归测试：blend video poly。 |
| [`core/tests/test_blend_video_preflight.py`](../core/tests/test_blend_video_preflight.py) | 命令行回归测试：blend video preflight。 |
| [`core/tests/test_blend_video_quad.py`](../core/tests/test_blend_video_quad.py) | 命令行回归测试：blend video quad。 |
| [`core/tests/test_blender45_data.py`](../core/tests/test_blender45_data.py) | 命令行回归测试：blender45 data。 |
| [`core/tests/test_blender45_finals.py`](../core/tests/test_blender45_finals.py) | 命令行回归测试：blender45 finals。 |
| [`core/tests/test_blender45_inspect.py`](../core/tests/test_blender45_inspect.py) | 命令行回归测试：blender45 inspect。 |
| [`core/tests/test_blender45_open_poly.py`](../core/tests/test_blender45_open_poly.py) | 命令行回归测试：blender45 open poly。 |
| [`core/tests/test_blender45_still.py`](../core/tests/test_blender45_still.py) | 命令行回归测试：blender45 still。 |
| [`core/tests/test_blender45_video_geometry.py`](../core/tests/test_blender45_video_geometry.py) | 命令行回归测试：blender45 video geometry。 |
| [`core/tests/test_blender52_clay.py`](../core/tests/test_blender52_clay.py) | 命令行回归测试：blender52 clay。 |
| [`core/tests/test_blender52_egl.py`](../core/tests/test_blender52_egl.py) | 命令行回归测试：blender52 egl。 |
| [`core/tests/test_blender52_moving_finals.py`](../core/tests/test_blender52_moving_finals.py) | 命令行回归测试：blender52 moving finals。 |
| [`core/tests/test_blender52_moving_passes.py`](../core/tests/test_blender52_moving_passes.py) | 命令行回归测试：blender52 moving passes。 |
| [`core/tests/test_blender_lts.py`](../core/tests/test_blender_lts.py) | 命令行回归测试：blender lts。 |
| [`core/tests/test_capabilities.py`](../core/tests/test_capabilities.py) | 测试依赖缺失与真实软件驱动下的环境报告。 |
| [`core/tests/test_core.py`](../core/tests/test_core.py) | 运行编译后的程序，检查面绕序、拓扑、变换和非法输入。 |
| [`core/tests/test_events.py`](../core/tests/test_events.py) | 验证逐帧检查、事件驱动接触、裁剪时钟及非法引用拒绝。 |
| [`core/tests/test_fixed_clay.py`](../core/tests/test_fixed_clay.py) | 验证白模固定构图、已有相机拒绝、裁剪与保存相机图像的逐字节一致性。 |
| [`core/tests/test_glb_read.py`](../core/tests/test_glb_read.py) | 原生 GLB 读取测试，覆盖格式不合法和不支持的输入。 |
| [`core/tests/test_glb_write.py`](../core/tests/test_glb_write.py) | 测试原生 GLB 导出的内容、可移植性和输出安全性。 |
| [`core/tests/test_launcher.py`](../core/tests/test_launcher.py) | 验证 Shell 启动脚本与原生 CLI，无需 Python 运行时。 |
| [`core/tests/test_light_tracks.py`](../core/tests/test_light_tracks.py) | 命令行回归测试：light tracks。 |
| [`core/tests/test_motion53.py`](../core/tests/test_motion53.py) | 命令行回归测试：motion53。 |
| [`core/tests/test_night_shift.py`](../core/tests/test_night_shift.py) | 逐镜重拍、缓存验证和独立整片渲染比对。 |
| [`core/tests/test_packed_color.py`](../core/tests/test_packed_color.py) | 命令行回归测试：packed color。 |
| [`core/tests/test_preview.py`](../core/tests/test_preview.py) | 测试原生预览的裁剪、遮挡、编码和报错行为。 |
| [`core/tests/test_project_finals.py`](../core/tests/test_project_finals.py) | 读回运动、切镜和裁剪，验证全帧准入、作业标识、真实中断与续跑。 |
| [`core/tests/test_project_passes.py`](../core/tests/test_project_passes.py) | 独立读回运动遮挡、裁剪法线、非零起点和切镜，检查拒绝与清理。 |
| [`core/tests/test_shot_cache.py`](../core/tests/test_shot_cache.py) | 命令行回归测试：shot cache。 |
| [`core/tests/test_stage.py`](../core/tests/test_stage.py) | 原生 Stage 子进程测试，覆盖非法工程和不安全的资产路径。 |
| [`core/tests/test_stage_attach.py`](../core/tests/test_stage_attach.py) | 命令行回归测试：stage attach。 |
| [`core/tests/test_stage_ik.py`](../core/tests/test_stage_ik.py) | 命令行回归测试：stage ik。 |
| [`core/tests/test_stage_review.py`](../core/tests/test_stage_review.py) | 合成审片、接触反例及字幕时钟测试。 |
| [`core/tests/test_static_beauty.py`](../core/tests/test_static_beauty.py) | 命令行回归测试：static beauty。 |
| [`core/tests/test_static_bevel.py`](../core/tests/test_static_bevel.py) | 命令行回归测试：static bevel。 |
| [`core/tests/test_static_color.py`](../core/tests/test_static_color.py) | 使用独立的相机射线参考，比较不同版本保存文件的材质区域。 |
| [`core/tests/test_texture_decode.py`](../core/tests/test_texture_decode.py) | 构建并运行独立贴图解码测试。 |
| [`core/tests/test_two_segment_bevel.py`](../core/tests/test_two_segment_bevel.py) | 命令行回归测试：two segment bevel。 |
| [`core/tests/test_video45.py`](../core/tests/test_video45.py) | 命令行回归测试：video45。 |
| [`core/tests/test_video45_motion.py`](../core/tests/test_video45_motion.py) | 命令行回归测试：video45 motion。 |
| [`core/tests/test_vulkan_blend_depth.py`](../core/tests/test_vulkan_blend_depth.py) | 验证 Vulkan `.blend` 深度、场景单位、切镜、首个不透明表面及失败清理。 |
| [`core/tests/test_vulkan_blend_ids.py`](../core/tests/test_vulkan_blend_ids.py) | 验证 Vulkan Blender 物体 ID、共享网格、首个不透明表面、截取及失败清理。 |
| [`core/tests/test_vulkan_blend_lit.py`](../core/tests/test_vulkan_blend_lit.py) | 检查内嵌 Vulkan Blender 光照回读、阴影、预检及失败清理。 |
| [`core/tests/test_vulkan_blend_normals.py`](../core/tests/test_vulkan_blend_normals.py) | 验证 Vulkan Blender 有符号绕序法线、深度胜出结果、运动、切镜及原子失败清理。 |
| [`core/tests/test_vulkan_blend_video.py`](../core/tests/test_vulkan_blend_video.py) | 检查 Vulkan `.blend` 白模和彩色 MP4 的动画、截取、时间戳和准入，以及包括 Layout 在内的提交故障清理。 |
| [`core/tests/test_vulkan_clay.py`](../core/tests/test_vulkan_clay.py) | 检查 Vulkan 白模覆盖、深度遮挡、超出数值范围时的拒绝行为及可选模块错误。 |
| [`core/tests/test_vulkan_color.py`](../core/tests/test_vulkan_color.py) | 检查 Vulkan 彩色静帧的材质、打包纹理 UV、遮挡、等待故障、禁止覆盖及 CPU 字节一致性。 |
| [`core/tests/test_vulkan_finals.py`](../core/tests/test_vulkan_finals.py) | 检查软件 Vulkan 终稿的准入、EXR 读回、续跑和错误处理。 |
| [`core/tests/test_vulkan_layout_video.py`](../core/tests/test_vulkan_layout_video.py) | 检查 Blender 存档和原生工程的 Vulkan Layout MP4：精确的 RGB 安全框、截取与切镜时间、拒绝行为及 CPU 字节一致性。 |
| [`core/tests/test_vulkan_project_depth.py`](../core/tests/test_vulkan_project_depth.py) | 检查 Vulkan Stage 深度值、覆盖范围、帧时钟和故障清理。 |
| [`core/tests/test_vulkan_project_ids.py`](../core/tests/test_vulkan_project_ids.py) | 检查 Vulkan Stage 精确物体 ID、切镜和裁剪稳定性、工作量上限及故障清理。 |
| [`core/tests/test_vulkan_project_normals.py`](../core/tests/test_vulkan_project_normals.py) | 检查 Vulkan Stage 有符号相机法线、精确遮罩和 ID、镜头裁剪及故障清理。 |
| [`core/tests/test_vulkan_project_video.py`](../core/tests/test_vulkan_project_video.py) | 检查 Vulkan 原生工程白模 MP4 的动画、切镜、时间戳、工作量上限及失败清理。 |
| [`core/tests/test_vulkan_single.py`](../core/tests/test_vulkan_single.py) | 验证单文件 Linux Vulkan CLI、按需加载、未完成提交的安全清理以及构建与续跑标识。 |
| [`core/tests/texture_decode.c`](../core/tests/texture_decode.c) | 验证图像解码与内存分配上限的 C 测试程序。 |
| [`core/tests/verify_finals.py`](../core/tests/verify_finals.py) | 独立检查 EXR 序列。 |
| [`core/tests/vulkan_finals_faults.c`](../core/tests/vulkan_finals_faults.c) | 测试 Vulkan 内存分配上限和栅栏等待故障的注入模块。 |
| [`core/tests/vulkan_wait_inject.c`](../core/tests/vulkan_wait_inject.c) | 在实际 Vulkan 提交后注入等待故障，验证资源清理的安全性。 |

## `docs`

| 文件 | 用途 |
|---|---|
| [`docs/candidate-package-validation.md`](../docs/candidate-package-validation.md) | 历次原生包验证及限制。 |
| [`docs/dynamic-shot-baseline.md`](../docs/dynamic-shot-baseline.md) | 动态镜头负载与对比标准。 |
| [`docs/native-migration.md`](../docs/native-migration.md) | 原生运行范围与渲染限制。 |
| [`docs/repository-layout.md`](../docs/repository-layout.md) | 英文文件指南。 |
| [`docs/repository-layout.zh-CN.md`](../docs/repository-layout.zh-CN.md) | 简体中文文件指南。 |
| [`docs/test_verify_candidate_linux.py`](../docs/test_verify_candidate_linux.py) | 命令行回归测试：verify candidate linux。 |
| [`docs/test_verify_candidate_shot.py`](../docs/test_verify_candidate_shot.py) | 命令行回归测试：verify candidate shot。 |
| [`docs/verify-candidate-linux.py`](../docs/verify-candidate-linux.py) | 在精简环境验证解包后的 Linux 候选程序。 |
| [`docs/verify-candidate-shot.py`](../docs/verify-candidate-shot.py) | 验证候选程序的完整镜头输出。 |
| [`docs/vulkan-clay.md`](../docs/vulkan-clay.md) | 实验性 Vulkan 白模、Layout MP4 和 Blender 存档无光照彩色预览的构建、运行及限制。 |
| [`docs/vulkan-finals.md`](../docs/vulkan-finals.md) | 实验性 Vulkan 工程终稿的构建和测试说明，注明序列限制、续渲及仅验证软件设备。 |

## `examples/autumn`

| 文件 | 用途 |
|---|---|
| [`examples/autumn/README.md`](../examples/autumn/README.md) | 直接读取 Blender 文件的用法。 |

## `examples`

| 文件 | 用途 |
|---|---|
| [`examples/beacon.bf`](../examples/beacon.bf) | 输出网格 JSON 的小型独立信标脚本。 |

## `examples/night-shift`

| 文件 | 用途 |
|---|---|
| [`examples/night-shift/night.bf`](../examples/night-shift/night.bf) | 《夜班》原创几何。 |
| [`examples/night-shift/night.bfs.json`](../examples/night-shift/night.bfs.json) | 机位、动作与落杯事件。 |
| [`examples/night-shift/notes.json`](../examples/night-shift/notes.json) | 中文动作提示与落杯检查。 |

## `examples/room`

| 文件 | 用途 |
|---|---|
| [`examples/room/grid.png`](../examples/room/grid.png) | 房间示例使用的小型内置纹理。 |
| [`examples/room/make_texture.py`](../examples/room/make_texture.py) | 用 Pillow 重新生成房间纹理。 |
| [`examples/room/room.bf`](../examples/room/room.bf) | 生成演示房间、家具和走位代理人的网格。 |
| [`examples/room/room.bfs.json`](../examples/room/room.bfs.json) | 可编辑的 Stage 房间工程，引用上述网格并添加材质、灯光、运动轨道和两个机位。 |

## `pages`

| 文件 | 用途 |
|---|---|
| [`pages/cli.en.md`](../pages/cli.en.md) | 英文命令行手册。 |
| [`pages/index.md`](../pages/index.md) | 简体中文命令速查、示例、兼容范围和故障排查。 |
| [`pages/night-shift-retake.md`](../pages/night-shift-retake.md) | 仅重拍《夜班》中间镜头的双语操作指南。 |

## `skills/bloodforge`

| 文件 | 用途 |
|---|---|
| [`skills/bloodforge/SKILL.md`](../skills/bloodforge/SKILL.md) | 指导 Agent 校验并安装二进制、选择原生命令并检查输出。 |

## `stage`

| 文件 | 用途 |
|---|---|
| [`stage/README.md`](../stage/README.md) | Stage 命令、场景格式及兼容范围。 |
| [`stage/render-modes-design.md`](../stage/render-modes-design.md) | 搭景、白模、彩模和终稿模式的设计，包括计划中的控制通道和性能目标。 |

## `tools`

| 文件 | 用途 |
|---|---|
| [`tools/README.md`](../tools/README.md) | 单帧 GLB 和可编辑 Blender 交接的双语指南。 |
| [`tools/blender_handoff.py`](../tools/blender_handoff.py) | 将 Stage 工程烘焙为可编辑 `.blend` 的可选工具。 |
| [`tools/build_vulkan.py`](../tools/build_vulkan.py) | 将着色器和原生代码编入可复现的单文件 Linux ELF，并生成终稿构建标识。 |
| [`tools/check_vulkan.sh`](../tools/check_vulkan.sh) | 在 CI 或本机使用 lavapipe 验证独立的 Linux x86-64 Vulkan 可执行文件。 |

## `tools/tests`

| 文件 | 用途 |
|---|---|
| [`tools/tests/check_blender_handoff.py`](../tools/tests/check_blender_handoff.py) | 在 Blender 内检查重新打开的交接文件及重拍结果。 |
| [`tools/tests/test_blender_handoff.py`](../tools/tests/test_blender_handoff.py) | 使用明确指定的 Blender 与 BloodForge 可执行文件运行端到端交接测试。 |

## 生成目录和仅本地使用的内容

`bin/` 存放程序和可选模块；`out/` 存放渲染和导出结果。缓存和本地素材不入库。参见[贡献指南](../CONTRIBUTING.md)。

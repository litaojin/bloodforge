# Native Blood runtime / 原生运行范围

[Project home](../README.md) · [项目首页](../README.zh-CN.md)

## Distribution and scope / 交付与范围

Each release archive contains one `bloodforge` executable. In a source checkout, the shell launcher forwards to the same executable built by `make`. The CLI does not need Python, Blender, or Blood at runtime. See the [roadmap](../PLAN.md) for package acceptance and release status.

每个发布包只含一个 `bloodforge` 可执行程序。源码目录下的 Shell 启动脚本会直接调用 `make` 构建的同一程序。CLI 运行时不需要 Python、Blender 或 Blood。发布与验收状态见[路线图](../PLAN.md)。

Run `bloodforge INPUT.bf` for mesh JSON on stdout. Inspect `.bfs.json`, the [supported GLB subset](../core/glb_read.md), and saved Blender 5.2 scenes. Export `.bfs.json` to self-contained GLB. Render `.bfs.json` clay previews or Blender clay and unlit color previews and beauty stills. PNG is encoded in-process; MP4 needs FFmpeg with `libx264` on `PATH`. There are no top-level `build` or `inspect` subcommands, OBJ/STL output, lit raster previews, GLB rendering or re-export, older `.blend` workflows, `--look`, `--denoise`, or beauty video. Python is reserved for tests and fixture tooling.

`bloodforge INPUT.bf` 将网格 JSON 写到标准输出。可检查 `.bfs.json`、[受支持的 GLB 子集](../core/glb_read.md)和 Blender 5.2 保存场景；可将 `.bfs.json` 导出为自包含 GLB，渲染 `.bfs.json` 白模预览，以及 Blender 白模、无光照彩色预览和 beauty 单帧。PNG 在进程内编码；MP4 需要 `PATH` 上带 `libx264` 的 FFmpeg。不支持顶层 `build` 或 `inspect` 子命令、OBJ/STL 输出、带光照的光栅预览、GLB 渲染或转存、旧版 `.blend` 工作流、`--look`、`--denoise` 或 beauty 视频。Python 仅用于测试和测试数据工具。

The `.blend` reader accepts only 64-bit little-endian Blender 5.2 files, raw or Zstandard-compressed, with 256 MiB input and decoded size limits and an 8 MiB Zstandard window limit. Gzip is unsupported. Inspection and stills use the saved frame (`--time` omitted or zero).

`.blend` 仅支持 64 位小端 Blender 5.2 文件，可为未压缩或 Zstandard 压缩；输入和解压数据各限 256 MiB，Zstandard 窗口限 8 MiB。不支持 gzip。检查与单帧渲染使用保存帧（省略 `--time` 或设为 0）。

```sh
make
bin/bloodforge examples/beacon.bf
bin/bloodforge stage inspect examples/room/room.bfs.json --time 1.5
mkdir -p out
bin/bloodforge stage export examples/room/room.bfs.json -o out/room.glb
bin/bloodforge stage inspect out/room.glb --time 1.5
bin/bloodforge stage snapshot examples/room/room.bfs.json --camera Wide --clay -o out/room.png
bin/bloodforge stage video examples/room/room.bfs.json --camera Follow --clay --end 0.5 -o out/room.mp4
# For a saved Blender 5.2 scene:
bin/bloodforge stage inspect /path/to/Scene.blend
bin/bloodforge stage snapshot /path/to/Scene.blend --clay --width 800 -o out/scene.png
bin/bloodforge stage snapshot /path/to/Scene.blend --color --width 800 -o out/scene-color.png
bin/bloodforge stage video /path/to/Animated.blend --color -o out/camera-preview.mp4
bin/bloodforge stage beauty /path/to/Scene.blend --width 640 --height 360 --spp 32 --depth 4 --threads 8 -o out/beauty.png
```

Explicit `.blend` `snapshot --color` uses the same saved camera and base geometry as clay, with unlit, opaque sRGB output. It prefers the saved scene's Eevee or Cycles Material Output target over `All`. For other engines it checks `All` only. It reads direct Principled Base Color (including supported packed sRGB PNG/JPEG with UVs) or falls back to saved diffuse when the selected graph is missing or unsupported. Lights, World, transparency and Blender view transforms are not applied. The packed texture count in color and beauty reports distinct images bound to submitted triangles, not whether any pixel or ray sampled them.

明确指定 `.blend` 的 `snapshot --color` 时，使用与白模相同的保存相机与基础几何，输出不透明、无光照的 sRGB PNG。优先选择场景所保存的 Eevee 或 Cycles 材质输出目标，再考虑 `All`；其他引擎只检查 `All`。读取直接连接的 Principled 底色（包括支持的 UV 与内嵌 sRGB PNG/JPEG）；没有匹配的输出或不支持所选节点图时，回退到保存的漫反射色。不应用灯光、World、透明度或 Blender 显示变换。色彩快照和 `beauty` 的纹理计数仅统计绑定到已提交三角形的不同内嵌图像，不代表图像实际可见或被采样。

### Native Blender camera video / 原生 Blender 摄影机视频

- `stage video FILE.blend --clay|--color -o OUTPUT.mp4` accepts only raw or Zstandard 64-bit little-endian Blender 5.2. It reads the original without modifying it or creating conversion files. FFmpeg with `libx264` is the only external runtime command. Output is silent H.264 and is published without replacing an existing file.
- The video cuts on camera-bound timeline marker frames. The earliest eligible marker also supplies the opening frames before that marker. Unbound markers and statically render-hidden targets do not cut; on a tie, the first eligible marker in saved list order wins. If switching is disabled or no marker is eligible, the saved active camera is used. Sampled cameras must be local, unparented, unconstrained perspective cameras. An animated camera uses XYZ Euler rotation and unit scale with default delta transforms. Its animation must be one direct, full-influence action with one layer, one slot and one unshifted, unbounded keyframe strip. Only `location` and `rotation_euler` channels, with strictly ordered whole-frame Constant, Linear, or Bézier keys and constant extrapolation, are supported. Bézier uses the saved handles; the interpolation mode on the earlier key controls each segment. Unkeyed components use saved values. Fractional keys, camera overrides, animated camera data, drivers, NLA, curve modifiers, and other interpolation/extrapolation modes are rejected.
- Renderable geometry must be local, unparented static base meshes, without shape keys, constraints, modifiers, instances, or simulations. Scene animation, sequencer strips, linked IDs, background scenes, render borders and multiview are rejected. Color video also rejects animation or drivers on assigned materials and their embedded node trees. The raster uses the same clay or opaque unlit color rules as snapshots; it does not evaluate Blender shaders, lighting, compositing, motion blur, or depth of field. Materials and packed texture results are reused across frames.
- Frame zero of the video is the saved scene start, not the current frame. The default includes the saved end frame. `--time SECONDS` and exclusive `--end SECONDS` are relative to the saved start; `--time` must align to a frame, and the range must contain at least one saved frame. The saved frame step and FPS base must both be 1, with no time remapping and 1–120 fps. Dimensions default to the saved render size after percentage scaling; both must be even. The entire job is capped at 1,800 frames, 400 million output pixels, 150 million raster candidate pixels (including overdraw), 30 million vertex-plus-corner visits, and separate mesh metadata and tessellation limits. Shorten the range, lower resolution, or simplify the scene if a work limit is exceeded.
- Select exactly one of `--clay` or `--color`. This is not a general Blender timeline evaluator.

原生 MP4 仅支持 Blender 5.2 的小端原始或 Zstandard 文件，以只读方式读取原件，唯一外部命令是带 `libx264` 的 FFmpeg。场景仅支持本地静态基础网格；视频在绑定相机的时间线标记帧硬切，没有符合条件的标记或关闭切换时使用保存的活动相机。相机须是本地、无父级或约束的透视相机。带动画的相机使用 XYZ 欧拉角，只允许单个直接动作中的位置和旋转通道，以及位于整数帧的常量、线性或贝塞尔关键帧；贝塞尔求值使用文件中保存的控制柄。拒绝动画镜头参数、驱动器、NLA、修改器及不受支持的时间语义；彩色视频也拒绝已分配材质及其节点树上的动画或驱动器。时间从保存的开始帧计算，默认包含结束帧；`--time` 须对齐帧，`--end` 为开区间端点。要求整数帧率、步长 1、无时间重映射且宽高均为偶数。光栅化候选像素上限为整段视频累计 1.5 亿（含重复绘制），材质及内嵌贴图跨帧复用。必须明确选择 `--clay` 或 `--color`，不能同时使用。

The native beauty renderer is an in-process CPU path tracer. It supports saved perspective cameras, basic mesh geometry, basic Principled materials, packed sRGB PNG/JPEG base-color textures, and point, sun and area lights. It reports unsupported inputs and approximations on stderr. It does not evaluate animation, modifiers, arbitrary procedural shaders, volumes or refraction, and it does not match Cycles. `stage beauty FILE.blend` prints the output path on success and refuses to overwrite an existing PNG.

原生 `beauty` 使用进程内 CPU 路径追踪器，支持保存的透视摄影机、基础网格、基础 Principled 材质、内嵌 sRGB PNG/JPEG 底色贴图，以及点光、太阳光和面光。不支持的输入与近似处理会输出到 stderr；不求值动画、修改器、任意程序化着色器、体积或折射，不等同于 Cycles。`stage beauty FILE.blend` 成功时输出文件路径，不覆盖已有 PNG。

`--threads N` selects 1–64 total CPU workers. On Linux, omission uses the process's CPU affinity where available; macOS uses the online CPU count and has not been exercised. Other platforms render serially. Set an explicit count when CPU quotas are lower than CPU affinity. Changing the worker count does not change sample order within each pixel; the Linux Autumn benchmark produced byte-identical PNGs at one and eight workers.

`--threads N` 可指定 1–64 个 CPU 工作线程。Linux 默认优先使用进程的 CPU 亲和性；macOS 使用在线 CPU 数量，尚未实测。其他平台串行渲染。CPU 配额低于亲和性允许的核心数时，建议显式指定线程数。线程数不改变单个像素的采样顺序；Linux 秋林实测中，单线程与八线程的 PNG 逐字节一致。

Native World shading supports a constant Background or `Normal → Separate XYZ (Z) → clamped linear Map Range → linear two-stop RGB Color Ramp → Background`. A `Light Path: Is Camera Ray` mix may select separate camera and lighting branches. Autumn uses that split: the blue-gray gradient is visible to the camera, and its existing constant Background lights the scene. This is not an atmospheric model. Unsupported branches are black with a diagnostic; World volumes are not evaluated.

原生 World 着色支持恒定背景，也支持 `Normal → Separate XYZ (Z) → 钳位线性 Map Range → 双色标线性 RGB Color Ramp → Background`。可通过 `Light Path: Is Camera Ray` 分开选择镜头和照明分支。秋林使用这个分支：镜头看见蓝灰渐变，场景照明仍由原有的恒定背景提供。这不是大气模型。不支持的分支输出黑色并提示；不求值 World 体积。

## Earlier Linux trial archive (historical) / 早期 Linux 试用包（历史）

The earlier Linux x86-64 saved-frame trial archive contained only `bloodforge`. It was exercised on a clean Ubuntu 24.04.4 userland (glibc 2.39) without Python, Blender, the Blood toolchain, or the repository launcher. It predated native Blender video; this check does not verify subsequent preview archives. See the [CLI manual](../pages/cli.en.md) for current release instructions.

早期 Linux x86-64 单帧试用包只包含 `bloodforge`。它已在未安装 Python、Blender 或 Blood 工具链的干净 Ubuntu 24.04.4 用户态（glibc 2.39）验证，无需仓库启动脚本。该试用包早于原生 Blender 视频，此验收不涵盖后续预览包。当前发布说明见[命令行手册](../pages/index.md)。

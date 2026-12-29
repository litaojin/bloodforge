# Native Blood migration

[Project home](../README.md) · [项目首页](../README.zh-CN.md)

## Distribution goal / 交付目标

One `bloodforge` executable per platform. Runtime does not require Python, Blender, or a separate `bloodforge-core` executable. FFmpeg and native rendering libraries may remain external or bundled dependencies; this is not a static-linking requirement.

每个平台交付一个 `bloodforge` 主程序。产品运行不依赖 Python、Blender 或单独的 `bloodforge-core`。FFmpeg 和原生渲染库仍可作为系统或随包依赖；不以全部静态链接为目标。

## Delivery order / 迁移顺序

| Slice | Acceptance gate |
|---|---|
| **1. Native project inspection / 原生场景检查** | Build `bin/bloodforge` and run `stage inspect FILE.bfs.json --time SECONDS`. Compare cameras, lights, mesh counts, tracks and world positions against the Python reference, including rotations and parent transforms. The native process does not invoke Python. |
| **2. Native GLB and preview / GLB 与快速预览** | Read and write the supported GLB subset and render preview frames from the same executable. Use native renderer/encoder interfaces; keep the first-party room and Autumn shot checks. |
| **3. Native `.blend` and offline rendering / `.blend` 与离线渲染** | Replace the Python data reader and render bindings with independently tested native components. Repeat the original `.blend`-only Autumn run without Python, Blender, GLB conversion or an auxiliary look file. |
| **4. Package and retire transition paths / 打包与移除过渡入口** | Build a platform package, verify the supported commands inside a clean runtime image, and remove the replaced launch paths. Keep Python tests and example tooling separate from production requirements. |

Native today: inspect `.bfs.json`, the [supported GLB subset](../core/glb_read.md), and saved Blender 5.2 scenes; export `.bfs.json` to self-contained GLB; render `.bfs.json` clay previews and saved Blender 5.2 clay, unlit color, or beauty PNGs. PNG is encoded in process; `.bfs.json` clay MP4 needs FFmpeg with `libx264` on `PATH`. The transitional Python routes still provide lit previews, GLB previews, GLB-to-GLB export, older or animated `.blend` workflows, and beauty options such as `--look`, `--denoise`, and video.

目前已原生化 `.bfs.json`、[受支持的 GLB 子集](../core/glb_read.md)及 Blender 5.2 保存场景的检查、`.bfs.json` 到自包含 GLB 的导出、`.bfs.json` 白模预览，以及 Blender 5.2 保存帧的白模、无光照彩色预览和离线 PNG 渲染。PNG 在进程内编码；`.bfs.json` 白模 MP4 需要 `PATH` 上带 `libx264` 的 FFmpeg。带光照预览、GLB 预览和转存、旧版或动画 `.blend` 工作流，以及 `--look`、`--denoise` 和离线视频仍由过渡 Python 入口提供。

The native executable reads saved-scene inventories and renders clay snapshots directly from 64-bit little-endian Blender 5.2 files. Raw and Zstandard containers are supported, with 256 MiB input and decoded size limits and an 8 MiB Zstandard window limit. Both commands use the saved frame (`--time` omitted or zero). The launcher routes explicit `.blend` clay snapshots to the native executable, but retains the distinct Python converted-scene inspection and other `.blend` preview modes. It also uses the Python preview for recognized older headers, gzip containers, or nonzero snapshot times; it does not retry native parse, render, or I/O failures. Older headers inside Zstandard must still fit the native decoder's limits before they can be recognized.

原生程序可直接读取 64 位小端 Blender 5.2 文件的保存场景清单，也可输出白模 PNG。支持未压缩与 Zstandard；输入和解压数据各限 256 MiB，Zstandard 窗口限 8 MiB。两个命令都使用保存帧（`--time` 省略或为 0）。仓库启动脚本将明确指定 `--clay` 的 `.blend` 单帧预览交给原生程序；转换后场景检查及其他 `.blend` 预览模式仍保留 Python 路径。识别到旧版文件头、gzip 压缩或非零快照时间时，也会使用 Python 预览；原生解析、渲染或 I/O 失败时不重试。Zstandard 内的旧版文件头须满足原生解码限制才能被识别。

```sh
make
bin/bloodforge stage inspect examples/room/room.bfs.json --time 1.5
mkdir -p out
bin/bloodforge stage export examples/room/room.bfs.json -o out/room.glb
bin/bloodforge stage inspect out/room.glb --time 1.5
bin/bloodforge stage snapshot examples/room/room.bfs.json --camera Wide --clay -o out/room.png
bin/bloodforge stage video examples/room/room.bfs.json --camera Follow --clay -o out/room.mp4
# For a saved Blender 5.2 scene:
bin/bloodforge stage inspect /path/to/Scene.blend
bin/bloodforge stage snapshot /path/to/Scene.blend --clay --width 800 -o out/scene.png
./bloodforge stage snapshot /path/to/Scene.blend --color --width 800 -o out/scene-color.png
./bloodforge stage beauty /path/to/Scene.blend --width 640 --height 360 --spp 32 --depth 4 --threads 8 -o out/beauty.png
```

Explicit `.blend` `snapshot --color` uses the same saved camera and base geometry as clay, with unlit, opaque sRGB output. It prefers the saved scene's Eevee or Cycles Material Output target over `All`. For other engines it checks `All` only. It reads direct Principled Base Color (including supported packed sRGB PNG/JPEG with UVs) or falls back to saved diffuse when the selected graph is missing or unsupported. Lights, World, transparency and Blender view transforms are not applied. The packed texture count in color and beauty reports distinct images bound to submitted triangles, not whether any pixel or ray sampled them. Explicit color requests go to the core for option validation; only its compatibility status (78) routes recognized legacy containers or positive times to the separate lit Python preview. No-flag routing is unchanged.

明确指定 `.blend` 的 `snapshot --color` 时，使用与白模相同的保存相机与基础几何，输出不透明、无光照的 sRGB PNG。优先选择场景所保存的 Eevee 或 Cycles 材质输出目标，再考虑 `All`；其他引擎只检查 `All`。读取直接连接的 Principled 底色（包括支持的 UV 与内嵌 sRGB PNG/JPEG）；没有匹配的输出或不支持所选节点图时，回退到保存的漫反射色。不应用灯光、World、透明度或 Blender 显示变换。色彩快照和 `beauty` 的纹理计数仅统计绑定到已提交三角形的不同内嵌图像，不代表图像实际可见或被采样。显式色彩请求由原生核心验证选项；仅在核心返回兼容状态码 78 时，才对可识别的旧格式或正数时间转入独立的 Python 光照预览。不指定 `--color` 时启动器默认行为不变。

The native beauty renderer is an in-process CPU path tracer. It supports saved perspective cameras, basic mesh geometry, basic Principled materials, packed sRGB PNG/JPEG base-color textures, and point, sun and area lights. It reports unsupported inputs and approximations on stderr. It does not evaluate animation, modifiers, arbitrary procedural shaders, volumes or refraction, and it does not match Cycles. The source launcher defaults to native for `stage beauty FILE.blend` with native options and no time or zero time. The native route prints the output path and refuses to overwrite an existing PNG. `--look`, `--denoise`, recognized legacy formats, and positive sample times still use the transition path; that time route does not imply native animation support. Native argument, read, render and write failures do not trigger a Python retry.

原生 `beauty` 使用进程内 CPU 路径追踪器，支持保存的透视摄影机、基础网格、基础 Principled 材质、内嵌 sRGB PNG/JPEG 底色贴图，以及点光、太阳光和面光。不支持的输入与近似处理会输出到 stderr；不求值动画、修改器、任意程序化着色器、体积或折射，不等同于 Cycles。仓库启动器的 `stage beauty FILE.blend` 在只用原生选项且省略 `--time` 或时间为零时默认走原生路径；成功时输出文件路径，不覆盖已有 PNG。`--look`、`--denoise`、可识别的旧格式及正数采样时间仍走过渡路径，不代表原生支持动画。原生参数、读取、渲染及写入错误均不回退到 Python。

`--threads N` selects 1–64 total CPU workers. On Linux, omission uses the process's CPU affinity where available; macOS uses the online CPU count and has not been exercised. Other platforms render serially. Set an explicit count when CPU quotas are lower than CPU affinity. Changing the worker count does not change sample order within each pixel; the Linux Autumn benchmark produced byte-identical PNGs at one and eight workers.

`--threads N` 可指定 1–64 个 CPU 工作线程。Linux 默认优先使用进程的 CPU 亲和性；macOS 使用在线 CPU 数量，尚未实测。其他平台串行渲染。CPU 配额低于亲和性允许的核心数时，建议显式指定线程数。线程数不改变单个像素的采样顺序；Linux 秋林实测中，单线程与八线程的 PNG 逐字节一致。

Native World shading supports a constant Background or `Normal → Separate XYZ (Z) → clamped linear Map Range → linear two-stop RGB Color Ramp → Background`. A `Light Path: Is Camera Ray` mix may select separate camera and lighting branches. Autumn uses that split: the blue-gray gradient is visible to the camera, and its existing constant Background lights the scene. This is not an atmospheric model. Unsupported branches are black with a diagnostic; World volumes are not evaluated.

原生 World 着色支持恒定背景，也支持 `Normal → Separate XYZ (Z) → 钳位线性 Map Range → 双色标线性 RGB Color Ramp → Background`。可通过 `Light Path: Is Camera Ray` 分开选择镜头和照明分支。秋林使用这个分支：镜头看见蓝灰渐变，场景照明仍由原有的恒定背景提供。这不是大气模型。不支持的分支输出黑色并提示；不求值 World 体积。

## Linux native preview package / Linux 原生试用包

The Linux x86-64 trial archive contains `bloodforge` only. It was exercised on a clean Ubuntu 24.04.4 userland (glibc 2.39) without Python, Blender, the Blood toolchain, or the repository launcher. Older distributions are not verified. To try it, verify the archive and extract it into an empty directory:

Linux x86-64 试用包只包含 `bloodforge`。已在未安装 Python、Blender 或 Blood 工具链的干净 Ubuntu 24.04.4 用户态（glibc 2.39）验证，无需仓库启动脚本。未验证更旧的发行版。请先校验压缩包，再解包到空目录：

```sh
sha256sum -c SHA256SUMS
mkdir bloodforge-native
tar -xzf bloodforge-linux-x86_64.tar.gz -C bloodforge-native
./bloodforge-native/bloodforge stage beauty /path/to/Scene.blend --width 640 --height 360 --spp 32 -o beauty.png
```

The `bin/bloodforge` examples above also apply to the extracted executable. FFmpeg is optional and not bundled; the clay MP4 command requires `libx264`. Repository transition paths remain separate and are not shipped in this archive.

上面的 `bin/bloodforge` 示例也适用于解压出的程序。试用包不附带 FFmpeg；仅白模 MP4 命令需要带 `libx264` 的 FFmpeg。仓库里的过渡入口单独保留，不包含在此包中。

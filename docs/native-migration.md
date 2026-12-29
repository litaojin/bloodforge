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

Native today: inspect `.bfs.json` and the [supported GLB subset](../core/glb_read.md), export `.bfs.json` to self-contained GLB, and render `.bfs.json` clay previews. PNG is encoded in process; MP4 needs FFmpeg with `libx264` on `PATH`. The transitional Python paths still handle colored/textured previews, GLB and `.blend` previews, GLB-to-GLB export, and offline rendering.

目前已原生化 `.bfs.json` 和[受支持的 GLB 子集](../core/glb_read.md)的场景检查、`.bfs.json` 到自包含 GLB 的导出，以及 `.bfs.json` 的白模预览。PNG 在进程内编码；MP4 需要 `PATH` 上带 `libx264` 的 FFmpeg。材质预览、GLB 和 `.blend` 预览、GLB 转存 GLB 和离线渲染仍使用过渡期 Python 实现。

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
bin/bloodforge stage beauty /path/to/Scene.blend --width 640 --height 360 --spp 32 --depth 4 --threads 8 -o out/beauty.png
```

Native `beauty` uses an in-process CPU path tracer. It supports saved perspective cameras, base meshes, basic Principled materials, packed sRGB PNG/JPEG base-color textures, and point, sun and area lights. It reports unsupported inputs and approximations on stderr. It does not evaluate animation, modifiers, procedural shaders, volumes or refraction, and it does not match Cycles. The repository shell launcher retains the transitional `beauty` route, including its `--look` and `--denoise` options; call `bin/bloodforge` explicitly for the native route.

原生 `beauty` 使用进程内 CPU 路径追踪器，支持保存的透视摄影机、基础网格、基础 Principled 材质、内嵌 sRGB PNG/JPEG 底色贴图，以及点光、太阳光和面光。不支持的输入与近似处理会输出到 stderr；不求值动画、修改器、程序化着色器、体积或折射，不等同于 Cycles。仓库 Shell 启动器仍保留含 `--look` 与 `--denoise` 的过渡版 `beauty`；使用原生路线请直接调用 `bin/bloodforge`。

`--threads N` selects 1–64 total CPU workers. On Linux, omission uses the process's CPU affinity where available; macOS uses the online CPU count and has not been exercised. Other platforms render serially. Set an explicit count when CPU quotas are lower than CPU affinity. Changing the worker count does not change sample order within each pixel; the Linux Autumn benchmark produced byte-identical PNGs at one and eight workers.

`--threads N` 可指定 1–64 个 CPU 工作线程。Linux 默认优先使用进程的 CPU 亲和性；macOS 使用在线 CPU 数量，尚未实测。其他平台串行渲染。CPU 配额低于亲和性允许的核心数时，建议显式指定线程数。线程数不改变单个像素的采样顺序；Linux 秋林实测中，单线程与八线程的 PNG 逐字节一致。

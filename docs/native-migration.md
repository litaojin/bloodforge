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

Native today: inspect `.bfs.json` and the [supported GLB subset](../core/glb_read.md), and export `.bfs.json` to self-contained GLB. GLB inspection reports scene data; it does not open the scene in a native renderer. The legacy Python paths still handle preview, `.blend` input, GLB-to-GLB export, and offline rendering.

目前已原生化 `.bfs.json` 和[受支持的 GLB 子集](../core/glb_read.md)的场景检查，以及 `.bfs.json` 到自包含 GLB 的导出。GLB 检查仅报告场景数据，不使用原生渲染器。预览、`.blend` 输入、GLB 转存 GLB 和离线渲染仍使用过渡期 Python 实现。

```sh
make
bin/bloodforge stage inspect examples/room/room.bfs.json --time 1.5
mkdir -p out
bin/bloodforge stage export examples/room/room.bfs.json -o out/room.glb
bin/bloodforge stage inspect out/room.glb --time 1.5
```

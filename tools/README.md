# Editable Blender handoff / 可编辑 Blender 交接

Use the [Night Shift project](../examples/night-shift) to try both kinds of delivery. / 用公开《夜班》工程试用两种交接方式。

## One frozen frame / 单帧 GLB

Requires v0.11.0 or a source build that supports `stage export --frame`; the v0.10.0 executable cannot run this command. / 需要 v0.11.0 或支持 `stage export --frame` 的源码构建，v0.10.0 不支持该命令。

```sh
mkdir -p out
bloodforge stage export examples/night-shift/night.bfs.json --frame 108 -o out/night-108.glb
```

The frame number is zero-based. This file contains the landed pose, basic materials and the Close camera, with no animation. Import it as glTF in Blender or a compatible viewer. / 帧号从零开始。该文件保存落杯姿态、基础材质和近景相机，不含动画。可在 Blender 或兼容查看器中按 glTF 导入。

## Editable project / 编辑整段动画

From the BloodForge source or v0.11.0 tag checkout, with Python 3, Blender **5.3.x**, and a native BloodForge CLI (v0.10.0 or newer): / 在 BloodForge 源码或 v0.11.0 标签目录内，准备 Python 3、Blender **5.3.x** 及 v0.10.0 或更新的原生 CLI：

```sh
mkdir -p out
python3 tools/blender_handoff.py \
  --blender "$(command -v blender)" --bloodforge "$(command -v bloodforge)" \
  --input examples/night-shift/night.bfs.json \
  --output out/night-shift.blend --width 320 --height 180
```

Open the saved file in Blender. The first Blender frame is 1; camera cuts occur at frames 49 and 97 and the cup landing marker is at 109. Meshes, materials, cameras and sampled transform keys remain editable. The operator refuses an existing output. This is separate from the standalone CLI and does not require Blender or Python for other commands. / 用 Blender 打开文件。时间线从 1 开始，49 和 97 切镜，109 是落杯标记。网格、材质、相机和采样后的变换关键帧均可编辑，工具不覆盖已有输出。其依赖不影响独立 CLI 的其他命令。

Scope: version-1 Z-up metre projects with contiguous shots, supported `.bf` primitives and opaque PBR factors. Up to 600 frames, 256 nodes, 65,536 node-frames and 150,000 triangles. Frames are baked, not a lossless copy of the original event or interpolation graph. / 支持范围：有连续镜头表、受支持的 `.bf` 几何及不透明 PBR 参数的 Z 朝上米制 v1 工程。上限 600 帧、256 节点、65,536 节点帧与 150,000 三角面。逐帧烘焙，不保留原事件或插值图的无损往返。
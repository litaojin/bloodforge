# BloodForge

**Stage 0.4** 是独立的脚本式视频搭景和预演工具。无 Blender 或 `bpy` 也可直接打开并渲染受支持的 `.blend` 场景、编辑 Stage 时间线、双向交换 GLB。需要玻璃、软阴影、间接光和雾时，可启用 Mitsuba 路径追踪。原生 `.blend` 当前只读。请从 [Stage 使用指南](stage/README.md) 开始。

## 0.1 网格命令和可选 Blender 桥

一个面向脚本和 AI 助手的无界面 3D 建模工具。**建模核心用 Blood 0.0.25 写成**：读取简单场景脚本、构造三角网格、计算变换。Python 负责 CLI 和文件交换；只有读写 `.blend` / `.glb` 才需要可选的 Blender Python 运行时。

## 启动

```sh
make               # 编译 Blood 核心；需要 Blood 0.0.25 / Clang 16+
make blender       # 可选；uv + Python 3.13，安装 bpy 到项目 .venv
mkdir -p out
sh bloodforge build examples/beacon.bf -o out/beacon.blend
sh bloodforge inspect out/beacon.blend
sh bloodforge convert out/beacon.blend -o out/beacon.glb
sh bloodforge build examples/beacon.bf -o out/beacon.obj  # 不需要 bpy
```

`build` 读取 `.bf`；`convert` 读取 `.blend` 或 `.glb`；两者都支持输出 `.blend`、`.glb`、`.obj`、`.stl` 或 `.json`。`inspect` 也可直接检查 `.bf`，输出对象数目明细、顶点和三角面数、整体包围盒。目标文件存在时默认拒绝覆盖；显式 `--force` 才覆盖。输入文件不会被就地重写。

## `.bf` 场景脚本

一行一条命令，`#` 可引入注释。名称由 ASCII 字母或下划线开头，后续可用字母、数字、下划线及短横线；不得重名。几何以原点为中心生成，Z 向上，长度以米为单位。RGB 取值 0–1。

```text
# 指令    名称      参数
box       base      0.6 0.4 0.1      # X Y Z 尺寸
cylinder  post      0.08 0.4 48      # 半径 高度 侧边数
sphere    cap       0.12 48 24       # 半径 经向分段 纬向分段
move      base      0 0 0.05         # X Y Z 位移
move      post      0 0 0.30
move      cap       0 0 0.55
scale     cap       1 1 0.7          # X Y Z 正比例
rotate    cap       0 15 0           # X Y Z 旋转角，单位度
color     cap       1 0.25 0.06      # R G B
```

同一对象的同类指令以最后一条为准。应用变换的固定顺序是局部缩放 → X/Y/Z 依次旋转 → 平移；不同类指令在脚本里的先后顺序不影响结果。完整参数范围参见 [核心文档](core/README.md)。

## 兼容范围

- `.blend` 是用真正的 Blender 运行时写出的原生文件，不是把 OBJ 改后缀。导出的模型在 Blender 中是独立、可编辑的三角网格对象；用 Blender 5.2.3 或更新版本可避免版本向后兼容问题。
- 从 `.blend` / `.glb` 导入的是网格几何，不是完整场景。矩阵被烘焙进网格；只保留每个网格对象的一种基础颜色，不保留骨骼、动画、灯光、相机、贴图或完整材质节点。输入 Blender 文件禁用自动脚本，但这不是沙箱，只打开可信文件。GLB 按格式惯例采用 Y-up，应用的内部/OBJ/JSON 坐标均为 Z-up。
- OBJ、STL 是几何出口，不保留颜色。STL 文件格式本身无单位；本工具输出的数值按米解释。示例是装配体，不是已经做过布尔融合的可打印实体。
- 这版不是 Bob/Sculta 或 Blender 的全功能替代；没有 GPU 渲染、交互式 GUI、CAD/STEP、布尔运算、原脚本兼容层。模型的源参数保存在 `.bf`，不是存在 Blender 修改器中。

## 白模预览

用项目里的 Blender 运行时渲染现有 `.blend`，不修改模型文件：

```sh
.venv/bin/python bridge/clay_preview.py out/beacon.blend out/beacon-preview
# 加 --frames 72 可同时输出绕场一圈的 72 张 PNG，按 24 fps 编码即为 3 秒视频。
```

## 验证

```sh
make test    # Blood 核心测试 + CLI 单元测试
make smoke   # 需要 make blender；真实 Blender/GLB/OBJ/STL 端到端测试
```

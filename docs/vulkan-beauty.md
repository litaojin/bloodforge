# Experimental saved Blender Vulkan Beauty / 实验性 Blender Vulkan Beauty 静帧

`stage beauty` still defaults to CPU. This optional Linux source-build path shares the native saved-scene reader and CPU-built BVH with CPU Beauty, but the Vulkan 1.1 compute shader generates and intersects rays, shades surfaces, traces indirect paths and accumulates linear RGB. After synchronized readback, the host checks finite radiance and applies the existing exposure-aware Beauty display pipeline (Reinhard → sRGB → RGB8). It writes the same top-first, opaque PNG format with the same no-clobber publisher. Neither Blender nor Python is needed at runtime. This is not Cycles/AgX fidelity, `.blend` EXR support, or a release/hardware qualification.

`stage beauty` 默认仍使用 CPU。此 Linux 源码构建的可选路径复用原生保存场景读取器与 CPU 构建的 BVH，但主射线生成、求交、表面着色、间接路径和线性 RGB 累积由 Vulkan 1.1 计算着色器执行。同步回读后，主机检查辐亮度为有限值，再对已应用曝光的结果沿用 Beauty 显示映射（Reinhard → sRGB → RGB8），以同一不覆盖发布器写出从顶行开始的不透明 PNG。运行时不需要 Blender 或 Python。不代表 Cycles/AgX 一致性、`.blend` EXR 支持或发行包／硬件验证。

## Supported subset / 支持范围

- Local little-endian Blender **5.2** raw or Blender Zstandard save. The saved authored state (`--time 0`), active or named perspective camera, saved view-layer membership, frame dimensions/aspect and camera shifts use the existing Beauty still adapter. No timeline sampling.
- Static unparented base meshes and camera; flat geometric normals. Opaque untextured surfaces: slotless neutral, saved non-node swatches, or directly connected Principled with native constant Base Color, Roughness, Metallic and Emission. No visible Light objects. Use no World (black) or a supported constant World, including the native `Is Camera Ray` split when both branches are constant.
- 1–4,096 triangles, up to 512 prepared materials, at most 256 pixels per side, 1–64 samples/pixel and **`--depth 2`**. `--exposure` works as on CPU; `--threads` is CPU-only. Unsupported versions, linked IDs, animation/drivers, evaluated geometry (modifiers, shape keys, parenting, constraints, instancing), ray-visibility/holdout overrides, depth of field, render borders, multiview, transparent film, sequencer/compositor, lights, texture/unsupported surface graphs and directional World are declined before dispatch or publication. There is no CPU substitution or `auto`. `vulkan-software` requires a Vulkan CPU device; `vulkan` requires a discrete/integrated GPU. Only Mesa llvmpipe software compute has been exercised.

- 本地小端 **Blender 5.2** 原始文件或 Blender Zstandard 保存文件。沿用 Beauty 静帧适配器的保存状态（`--time 0`）、保存的活动或指定名称透视摄影机、保存视图层成员、分辨率／像素宽高比与镜头偏移。不采样时间线。
- 静态、无父级的基础网格和摄影机，使用平面几何法线。不透明无纹理表面：无槽时的中性材质、保存的无节点材质色，或直接连接且底色、粗糙度、金属度及自发光为常量的 Principled。不接受可渲染灯光对象。支持无 World（黑色）或原生支持的常量 World，包括相机射线与间接光都为常量的 `Is Camera Ray` 分支。
- 1–4,096 个三角形、最多 512 个准备后的材质、每边最多 256 像素、每像素 1–64 个样本，且必须指定 **`--depth 2`**。`--exposure` 与 CPU 相同，`--threads` 仅限 CPU。在计算或发布前拒绝不支持的版本、链接 ID、动画／驱动、需求值的几何（修改器、形态键、父级、约束、实例）、射线可见性／遮罩覆盖、景深、渲染边界、多视图、透明胶片、序列编辑／合成、灯光、纹理／不受支持的表面图及方向性 World。不回退到 CPU，不支持 `auto`。`vulkan-software` 要求 Vulkan CPU 设备，`vulkan` 要求独立或集成 GPU。仅验证了 Mesa llvmpipe 软件计算。

Vulkan Beauty and [saved Blender Vulkan finals](vulkan-finals.md) require isotropic Principled: the saved `Anisotropic` input must be unlinked and zero. For a saved World, all Cycles World ray visibility settings must remain enabled (the default): `camera`, `diffuse`, `glossy`, `transmission`, `shadow`, and `scatter`. A disabled setting is refused rather than ignored. These checks run before opening the Vulkan device or accessing the destination; CPU behavior is unchanged.

Vulkan Beauty 和 Blender Vulkan 终稿要求 Principled 材质为各向同性：保存的 `Anisotropic` 输入必须未连接且为零。若存在保存的 World，所有 Cycles World 射线可见性设置都必须保持启用（默认值）：摄影机（`camera`）、漫反射（`diffuse`）、光泽反射（`glossy`）、透射（`transmission`）、阴影（`shadow`）和体积散射（`scatter`）。任何一项禁用都会拒绝渲染，不会忽略该设置。此检查在打开 Vulkan 设备或访问输出路径前执行，不改变 CPU 行为。

## Build, render, test / 构建、渲染与验证

With Vulkan headers, a system loader/driver, a C compiler and `glslangValidator`, build the existing [compute module](vulkan-finals.md) alongside the real executable. The SDK and module are not required for CPU. / 准备 Vulkan 头文件、系统加载器和驱动、C 编译器及 `glslangValidator`，将已有的[计算模块](vulkan-finals.md) 构建到实际可执行文件旁。CPU 不依赖 SDK 或模块。

```sh
make core vulkan-finals-module
export BLOODFORGE_TEST_VULKAN_ICD=/usr/share/vulkan/icd.d/lvp_icd.x86_64.json
VK_ICD_FILENAMES="$BLOODFORGE_TEST_VULKAN_ICD" \
  bin/bloodforge stage beauty core/tests/fixtures/beauty-indirect.blend \
  --backend vulkan-software --depth 2 --spp 32 -o beauty.png
BLOODFORGE_CORE="$PWD/bin/bloodforge" PYTHONPATH=core/tests \
  python3 -m unittest -v test_vulkan_blend_beauty
```

The CLI reports the actual compute device and completed dispatch/fence/readback counts. The test independently decodes PNG and compares a primary HDR emitter, a black miss and a receiver lit only by secondary rays. The tracked `beauty-vulkan-*.blend` fixtures cover isotropic material, a camera-visible constant World, and the corresponding admission refusals without Blender at test time. Set `BLENDER52_LTS` to Blender 5.2.6 for generated raw/Zstandard saves, the independent reopened-camera ray oracle, and additional scene rejections. / CLI 报告实际计算设备与已完成的调度、栅栏同步和回读计数。测试独立解码 PNG，核对主射线击中的 HDR 发光面、未命中的黑色背景和仅由次级射线照亮的接收面。仓库中的 `beauty-vulkan-*.blend` 用例无需 Blender 即可验证各向同性材质、摄影机可见的常量 World 及对应的拒绝行为。将 `BLENDER52_LTS` 指向 Blender 5.2.6 可额外测试生成的原始／压缩文件、重开文件后的独立摄影机射线校验及更多场景拒绝项。

To witness raw linear HDR before the display transform, use the optional test-only module and set `BLOODFORGE_TEST_VULKAN_BEAUTY_WITNESS_SO` to its absolute path. This module uses the same compiled shader and captures the completed float32 readback; the test compares the resulting PNG bytes to the uninstrumented module. Do not install the witness module as the production module. / 如需验证显示映射前的原始线性 HDR，可构建仅供测试的模块并将其绝对路径赋给 `BLOODFORGE_TEST_VULKAN_BEAUTY_WITNESS_SO`。该模块使用同一着色器，记录完成的 float32 回读数据；测试将 PNG 与未插桩模块逐字节比较。不要将此验证模块作为正式模块安装。

```sh
cc -std=c11 -O2 -fPIC -shared -Ibin/vulkan-finals-shaders \
  core/tests/vulkan_beauty_witness.c -Wl,-z,defs -l:libvulkan.so.1 \
  -o bin/vulkan-beauty-witness.so
export BLOODFORGE_TEST_VULKAN_BEAUTY_WITNESS_SO="$PWD/bin/vulkan-beauty-witness.so"
```

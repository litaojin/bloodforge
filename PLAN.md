# BloodForge roadmap / 后续规划

## v0.10.0 prerelease / 预发布版 · [#64](https://github.com/litaojin/bloodforge/issues/64)

Previous package / 上一版：[v0.9.0](https://github.com/litaojin/bloodforge/releases/tag/v0.9.0). Target / 目标：[v0.10.0](https://github.com/litaojin/bloodforge/releases/tag/v0.10.0) · Linux x86_64. See the [change log](CHANGELOG.md) for features. The source tree does not establish that a package is available. / 功能见[更新记录](CHANGELOG.md)。源码已包含相关功能不代表已发布二进制包。

## Resume in a new session / 新会话接手

> Read [CONTRIBUTING.md](CONTRIBUTING.md), check `git status --short --branch`, `git log -8 --oneline`, live issues, PRs, `origin/main` and release assets. Resume the first unmet gate below. Record commands, revisions, results and remaining gaps. Do not repeat a completed release. / 阅读[贡献指南](CONTRIBUTING.md)，核对工作树、近期提交、线上 Issue、PR、主分支及发布资产。继续首个未通过的门槛，记录命令、版本、结果与缺口；不要重复发版。

For source changes, use the agreed Blood toolchain on `PATH`; record `blood --version`, run `blood check` and `blood lint` in `core/`, and run `make test` from the root. Follow the [contribution guide](CONTRIBUTING.md) to enable the LTS, FFmpeg and EGL coverage that matches the change; record skips separately. A released-package check uses the checksum-verified unpacked executable from an unrelated directory, not the checkout launcher or a local rebuild.

改源码时用 `PATH` 上约定的 Blood 工具链；记录 `blood --version`，在 `core/` 跑 `blood check`、`blood lint`，在根目录跑 `make test`。按[贡献指南](CONTRIBUTING.md)启用与变更有关的 LTS、FFmpeg、EGL 测试，单列跳过项。验发行包时从与源码无关的目录运行已验校验和的解包程序，不用源码启动脚本或本地重建来替代。

## Acceptance / 验收

1. **Next: integration.** Replay [Night Shift](stage/README.md#night-shift) on the reviewed tree. Check cuts at 48 and 96, measured landing at 108, aligned passes and interrupted EXR resume. Inspect the actual review result, not just exit status. / **下一步：集成。** 在复审树上复跑《夜班》，检查第 48、96 帧切镜、第 108 帧实测落杯、数据通道对齐和 EXR 中断续跑；核对审片结果而非仅看退出码。
2. **Parallel: package checks.** Test the Linux x86_64 CLI without the module. Verify inspection, PNG, MP4 with external FFmpeg, missing encoder refusal and the [manual install](pages/cli.en.md#install-the-release) twice. Verify the optional SM 8.9 module separately on hardware, including device selection and resume. No substitute software run. / **并行：包验证。** 不装模块验证 Linux x86_64 的检查、PNG、外部 FFmpeg 编码 MP4、缺少编码器时的拒绝；按[手册](pages/index.md#手动安装发布版)安装两次，确保不覆盖。可选 SM 8.9 模块另用硬件验证选卡和续跑，不用软件结果替代。
3. **Distribution.** Compare the release tag, unpacked binaries, per-archive SHA-256 and public downloads. Defer ARM and other targets until separately authorized and tested natively. / **分发。** 核对标签、解包程序、逐包 SHA-256 和公开下载。ARM 与其他平台须另行授权并原生验收。

<a id="m1c--pass-the-autumn-gate--完成秋林验收"></a>

## Reconciled gates / 已核对的历史门槛

| Gate / 门槛 | Scope actually closed / 实际闭环范围 |
| --- | --- |
| Static Blender import / Blender 静态导入 | [#3](https://github.com/litaojin/bloodforge/issues/3) and [#11](https://github.com/litaojin/bloodforge/issues/11) closed for the bounded saved-scene/static-mesh and explicit camera-less Clay routes. [#20](https://github.com/litaojin/bloodforge/issues/20), [#24](https://github.com/litaojin/bloodforge/issues/24) and [#26](https://github.com/litaojin/bloodforge/issues/26) added selected Bevel/POLY cases; not general modifier or dependency-graph evaluation. / 有限的保存场景及静态网格导入、无相机时显式白模取景已闭环；后续只扩展指定 Bevel／POLY 子集，并非通用依赖图求值。 |
| M1 preview modes / 预览模式 | [#1](https://github.com/litaojin/bloodforge/issues/1) closed: Layout, Clay and Color acceptance used public `.blend` and `.bfs.json` cases, explicit software EGL and strict Linux hardware EGL. Keep CPU Color (unlit) distinct from EGL lit Color. / 公开夹具通过三种模式及显式软件、严格硬件 EGL 验收；CPU 无光照与 EGL 带光照不可混报。 |
| M1 performance vs. native original / 性能与原件 | [#2](https://github.com/litaojin/bloodforge/issues/2) closed for the fixed 120-frame 720p/24 fps benchmark **derivative**, not for original-file rendering. The historical CPU baseline and <30 s hardware target for that derivative are not pending implementation tasks. [#28](https://github.com/litaojin/bloodforge/issues/28) subsequently closed the separate original-input Clay, Color and hardware-lit preview gate. That did not add or prove an authored moving-camera shot on the original. / 性能副本通过固定 120 帧门槛；不要重开旧 CPU 基线或把副本计为原件。#28 另行完成原件三种预览；不等于给原件补造或验证了保存运镜。 |
| M2 numeric passes and finals / 对齐数据与终稿 | [#4](https://github.com/litaojin/bloodforge/issues/4) closed for CPU `.blend` passes and resumable finals, including independent numeric checks, cut alignment and EXR resume. [#41](https://github.com/litaojin/bloodforge/issues/41) and [#47](https://github.com/litaojin/bloodforge/issues/47) extended those paths to bounded 5.2 mesh location keys. `.bfs.json` and EGL data passes, general refraction and arbitrary animation were outside that acceptance. / CPU `.blend` 数值通道及可续跑终稿已通过；后续接入有限的 5.2 网格位移。不含工程／EGL 数据通道、通用折射或任意动画。 |
| Blender 5.2 preview and baseline / 5.2 预览及基线 | [#33](https://github.com/litaojin/bloodforge/issues/33), [#35](https://github.com/litaojin/bloodforge/issues/35), [#37](https://github.com/litaojin/bloodforge/issues/37), [#39](https://github.com/litaojin/bloodforge/issues/39), [#43](https://github.com/litaojin/bloodforge/issues/43) closed: bounded mesh location keys, mode-aware preflight and one eligible saved Sun on Linux EGL. [#45](https://github.com/litaojin/bloodforge/issues/45) recorded a [separate dynamic-shot baseline](docs/dynamic-shot-baseline.md), not a new throughput guarantee. / 有限网格位移、按模式预检和 Linux EGL 单个合格 Sun 已交付；动态镜头报告是指定负载基线，不是新吞吐承诺。 |
| Package checks / 包验证 | [Historical validation](docs/candidate-package-validation.md) is not evidence for v0.10.0. / 以往平台验证不能替代本次验收。 |

## Delivery boundaries / 交付边界

- **Issue** defines a reproducible input, acceptance test and non-goals. **PR** delivers one independently verifiable slice from an isolated topic branch; record actual checks and require independent review and green Linux CI on the exact PR head before merge. Recheck the merged tree and replay the relevant acceptance. Never push directly to `main`. / Issue 定义可复现输入、验收及非目标；PR 在独立分支交付一个可验证切片，记录实测，独立复审和该 PR 确切提交的 Linux CI 通过后方可合并。合入后核对树，并复跑相关验收；不直推 `main`。
- **Release** is a separate decision and requires distinct authorization. Test exact tagged native archives and checksums for each intended target before publishing; never move a published tag. / 发版另行授权；发布前逐平台验收从确切标签构建的原生包及校验和，不移动已发布标签。
- Preserve the native read-only `.blend` contract: format adapters interpret saved data for the shared scene model, not a Blender dependency-graph replacement. No Blender/Python runtime or intermediate GLB. A `.blend` writer, broad animation, more platforms and GPU data passes require separate scope and evidence. / 保持原生只读：格式适配层为统一场景模型解释保存数据，不替代 Blender 依赖图，不引入 Blender／Python 运行时或中间 GLB。`.blend` 写入、广泛动画、新平台及 GPU 数据通道另行立项。

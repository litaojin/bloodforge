# BloodForge roadmap / 后续规划

## Resume in a new session / 新会话接手

> Open the BloodForge checkout and read this plan and [CONTRIBUTING.md](CONTRIBUTING.md). Check `git status --short --branch`, `git log -8 --oneline`, the live Issues/PRs, and the current `origin/main` before branching. The reference package is [v0.8.0 prerelease](https://github.com/litaojin/bloodforge/releases/tag/v0.8.0), tagged at `96cebe983ec3f4d952a4dc8403ed188fd74b3243`; do not assume `main` still equals it. Reconcile this locally verified work with the current delivery state before opening the next slice. Record the exact source and executable, commands, actual results and outstanding gates. Preserve other worktrees and keep private inputs, paths, raw receipts and media out of Git and public reports.
>
> 打开 BloodForge 工作树，先读本计划及[贡献指南](CONTRIBUTING.md)。开工前核对 `git status --short --branch`、`git log -8 --oneline`、线上 Issue／PR 和当前 `origin/main`。参考包为 [v0.8.0 预发布版](https://github.com/litaojin/bloodforge/releases/tag/v0.8.0)，标签对应 `96cebe983ec3f4d952a4dc8403ed188fd74b3243`，不能假定 `main` 仍在该提交。先对照本地验收与当前交付状态，再开下一切片。交接标明源码、可执行文件、命令、实际结果和剩余门槛；不覆盖其他工作树，不公开私有输入、路径、原始回执或媒体。

For source changes, use the agreed Blood toolchain on `PATH`; record `blood --version`, run `blood check` and `blood lint` in `core/`, and run `make test` from the root. Follow the [contribution guide](CONTRIBUTING.md) to enable the LTS, FFmpeg and EGL coverage that matches the change; record skips separately. A released-package check uses the checksum-verified unpacked executable from an unrelated directory, not the checkout launcher or a local rebuild.

改源码时用 `PATH` 上约定的 Blood 工具链；记录 `blood --version`，在 `core/` 跑 `blood check`、`blood lint`，在根目录跑 `make test`。按[贡献指南](CONTRIBUTING.md)启用与变更有关的 LTS、FFmpeg、EGL 测试，单列跳过项。验发行包时从与源码无关的目录运行已验校验和的解包程序，不用源码启动脚本或本地重建来替代。

## Create video / 创造视频

Source only, after #51: [native shot lists](stage/README.md) (#52) compare a moving edit and its trims with single-camera RGB before encoding. [Event keys and frame inspection](stage/README.md#event-keys-source-build) (#54) check a synthetic contact moving from 108 to 120 against an unchanged parent track and fixed cuts. Next: a three-shot original with two independent revisions. Numeric passes and resumable EXR for native projects follow film acceptance.

#51 后源码版：[原生镜头表](stage/README.md)（#52）在编码前比对运动整片、逐镜和单机位 RGB。[事件关键帧与逐帧检查](stage/README.md#event-keys-source-build)（#54）用合成场景验证接触从 108 帧延到 120 帧，父轨道与切点不变。接下来验收原创三镜短片和两个独立改版，之后再接原生工程数值通道及可续跑 EXR。

## Previous milestone / 上一里程碑

| Priority / 优先级 | Slice / 切片 | Acceptance and status / 验收与状态 |
| --- | --- | --- |
| P0-01 | v0.8.0 install and CLI documentation / 安装及命令行文档 | Align both READMEs and CLI manuals, the product skill and this plan. Verify the official Linux x86-64 archive against `SHA256SUMS`, run the new manual examples outside the checkout, and check links. Archive, examples and independent review passed. / 对齐双语 README、手册、产品技能及本计划。核对官方 Linux x86-64 压缩包及 `SHA256SUMS`，在源码树外执行新示例并检查链接；验包、示例及独立复审均通过。 |
| P0-02 | Reproducible whole-shot regression / 可复现动态镜头回归 | On one public 5.2.6 scene authored raw and Zstandard, match Color preflight, CPU Color MP4, three numeric passes and linear EXR on the same trimmed moving shot and hard cut. Check saved-frame winners against Blender and MP4 timestamps with an independent decoder; interrupt and resume finals, preserving verified frames and reproducing uninterrupted EXRs byte for byte. Run the same focused check on the verified v0.8.0 Linux x86-64 binary and a source build; record results separately. [Contribution guide](CONTRIBUTING.md). / 用 Blender 5.2.6 生成公开原始及 Zstandard 场景，对同一带位移和硬切的裁剪镜头核对 Color 预检、CPU Color MP4、三种数值通道、线性 EXR；用 Blender 独立核对命中面，解码核对时戳，打断后续跑保留已完成帧并逐字节重现不中断的 EXR。分别记录发行包与源码构建的专项结果。 |

**Local milestone status:** P0-01 and P0-02 passed independent review and are integrated locally. The source candidate also passed the bounded Blender 4.5 original-shot gate: CPU Color at 720p, numerical passes at 480×270, and 120 linear EXRs at 480×270 with byte-identical recovery after interruption. The stricter decoded-motion gate on the 480×270 product MP4 failed; the 720p preview is separate evidence. The new whole-shot package gate passed on native Linux x86-64 using the actual v0.8.0 package; the new ARM64 lanes were not run. No merge or release is implied.

**本地里程碑状态：** P0-01 和 P0-02 已独立复审并本地整合。源码候选也通过了限定范围内的 Blender 4.5 原件验收：720p CPU Color、480×270 数值通道、480×270 的 120 张线性 EXR；中断后续跑逐字节一致。480×270 产品 MP4 未过严格解码运动门槛，720p 预览另计。新整镜头验包在 Linux x86-64 上以实发 v0.8.0 通过；本轮未运行两个 ARM64 目标。不代表已合并或发布。

Do not schedule rotation, scale, wider parenting or new platforms from inventories alone. Require a reproducible gap in an accepted input, a public control and an independent comparison. / 不仅凭特性清单安排旋转、缩放、更广父级或新平台；先取得约定输入上的可复现缺口、公开对照及独立参考。

## Reconciled gates / 已核对的历史门槛

| Gate / 门槛 | Scope actually closed / 实际闭环范围 |
| --- | --- |
| Static Blender import / Blender 静态导入 | [#3](https://github.com/litaojin/bloodforge/issues/3) and [#11](https://github.com/litaojin/bloodforge/issues/11) closed for the bounded saved-scene/static-mesh and explicit camera-less Clay routes. [#20](https://github.com/litaojin/bloodforge/issues/20), [#24](https://github.com/litaojin/bloodforge/issues/24) and [#26](https://github.com/litaojin/bloodforge/issues/26) added selected Bevel/POLY cases; not general modifier or dependency-graph evaluation. / 有限的保存场景及静态网格导入、无相机时显式白模取景已闭环；后续只扩展指定 Bevel／POLY 子集，并非通用依赖图求值。 |
| M1 preview modes / 预览模式 | [#1](https://github.com/litaojin/bloodforge/issues/1) closed: Layout, Clay and Color acceptance used public `.blend` and `.bfs.json` cases, explicit software EGL and strict Linux hardware EGL. Keep CPU Color (unlit) distinct from EGL lit Color. / 公开夹具通过三种模式及显式软件、严格硬件 EGL 验收；CPU 无光照与 EGL 带光照不可混报。 |
| M1 performance vs. native original / 性能与原件 | [#2](https://github.com/litaojin/bloodforge/issues/2) closed for the fixed 120-frame 720p/24 fps benchmark **derivative**, not for original-file rendering. The historical CPU baseline and <30 s hardware target for that derivative are not pending implementation tasks. [#28](https://github.com/litaojin/bloodforge/issues/28) subsequently closed the separate original-input Clay, Color and hardware-lit preview gate. That did not add or prove an authored moving-camera shot on the original. / 性能副本通过固定 120 帧门槛；不要重开旧 CPU 基线或把副本计为原件。#28 另行完成原件三种预览；不等于给原件补造或验证了保存运镜。 |
| M2 numeric passes and finals / 对齐数据与终稿 | [#4](https://github.com/litaojin/bloodforge/issues/4) closed for CPU `.blend` passes and resumable finals, including independent numeric checks, cut alignment and EXR resume. [#41](https://github.com/litaojin/bloodforge/issues/41) and [#47](https://github.com/litaojin/bloodforge/issues/47) extended those paths to bounded 5.2 mesh location keys. `.bfs.json` and EGL data passes, general refraction and arbitrary animation were outside that acceptance. / CPU `.blend` 数值通道及可续跑终稿已通过；后续接入有限的 5.2 网格位移。不含工程／EGL 数据通道、通用折射或任意动画。 |
| Blender 5.2 preview and baseline / 5.2 预览及基线 | [#33](https://github.com/litaojin/bloodforge/issues/33), [#35](https://github.com/litaojin/bloodforge/issues/35), [#37](https://github.com/litaojin/bloodforge/issues/37), [#39](https://github.com/litaojin/bloodforge/issues/39), [#43](https://github.com/litaojin/bloodforge/issues/43) closed: bounded mesh location keys, mode-aware preflight and one eligible saved Sun on Linux EGL. [#45](https://github.com/litaojin/bloodforge/issues/45) recorded a [separate dynamic-shot baseline](docs/dynamic-shot-baseline.md), not a new throughput guarantee. / 有限网格位移、按模式预检和 Linux EGL 单个合格 Sun 已交付；动态镜头报告是指定负载基线，不是新吞吐承诺。 |
| Package gate / 包门槛 | [#49](https://github.com/litaojin/bloodforge/issues/49) closed with [native candidate validation](docs/candidate-package-validation.md) for Linux x86-64, Linux ARM64 and Apple Silicon. See the [v0.8.0 release notes](https://github.com/litaojin/bloodforge/releases/tag/v0.8.0) for the published archive set and CPU scope. No Windows, Intel Mac, broader OS baseline, Gatekeeper, notarization or universal GPU claim. / 三平台原生 CPU 候选已验收，发布资产及范围以 v0.8.0 发布说明为准。无 Windows、Intel Mac、更广系统基线、Gatekeeper、公证或通用 GPU 承诺。 |

Historical benchmarks and earlier prereleases remain in the [tagged roadmap snapshot](https://github.com/litaojin/bloodforge/blob/v0.8.0/PLAN.md); the statuses above supersede its older “next” and “blocked” notes. / 旧实验记录与早期预发布仍在标签快照中；其旧「下一步」与「阻塞」状态以上表为准。

## Delivery boundaries / 交付边界

- **Issue** defines a reproducible input, acceptance test and non-goals. **PR** delivers one independently verifiable slice from an isolated topic branch; record actual checks and require independent review and green Linux CI on the exact PR head before merge. Recheck the merged tree and replay the relevant acceptance. Never push directly to `main`. / Issue 定义可复现输入、验收及非目标；PR 在独立分支交付一个可验证切片，记录实测，独立复审和该 PR 确切提交的 Linux CI 通过后方可合并。合入后核对树，并复跑相关验收；不直推 `main`。
- **Release** is a separate decision and requires distinct authorization. Test exact tagged native archives and checksums for each intended target before publishing; never move a published tag. / 发版另行授权；发布前逐平台验收从确切标签构建的原生包及校验和，不移动已发布标签。
- Preserve the native read-only `.blend` contract: format adapters interpret saved data for the shared scene model, not a Blender dependency-graph replacement. No Blender/Python runtime or intermediate GLB. A `.blend` writer, broad animation, more platforms and GPU data passes require separate scope and evidence. / 保持原生只读：格式适配层为统一场景模型解释保存数据，不替代 Blender 依赖图，不引入 Blender／Python 运行时或中间 GLB。`.blend` 写入、广泛动画、新平台及 GPU 数据通道另行立项。

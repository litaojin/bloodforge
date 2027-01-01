# Native Blood runtime / 原生运行范围

[Project home](../README.md) · [项目首页](../README.zh-CN.md)

## Distribution and scope / 交付与范围

Each release archive contains one `bloodforge` executable. In a source checkout, the shell launcher forwards to the same executable built by `make`. The CLI does not need Python, Blender, or Blood at runtime. See the [roadmap](../PLAN.md) for package acceptance and release status.

每个发布包只含一个 `bloodforge` 可执行程序。源码目录下的 Shell 启动脚本会直接调用 `make` 构建的同一程序。CLI 运行时不需要 Python、Blender 或 Blood。发布与验收状态见[路线图](../PLAN.md)。

Run `bloodforge INPUT.bf` for mesh JSON on stdout. Inspect `.bfs.json`, the [supported GLB subset](../core/glb_read.md), and saved Blender scenes. Export `.bfs.json` to self-contained GLB. Snapshots support clay for both scene formats and unlit color for `.blend`; `.blend` also supports CPU path-traced beauty stills and [resumable linear EXR finals](../stage/README.md#resumable-path-traced-finals-source-build). Video adds CPU `--layout` and experimental Linux EGL `--lit-color` for both scene formats. PNG and EXR are encoded in-process; MP4 needs FFmpeg with `libx264` on `PATH`. There are no top-level `build` or `inspect` subcommands, OBJ/STL output, lit raster stills, GLB rendering or re-export, `--look`, `--denoise`, or direct path-traced MP4. Python is reserved for tests and fixture tooling.

`bloodforge INPUT.bf` 将网格 JSON 写到标准输出。可检查 `.bfs.json`、[受支持的 GLB 子集](../core/glb_read.md)和 Blender 保存场景，并将 `.bfs.json` 导出为自包含 GLB。两种场景格式均可渲染白模快照；`.blend` 另支持无光照彩色快照、CPU 路径追踪 beauty 单帧与[可续跑的线性 EXR 终稿](../stage/README.md#resumable-path-traced-finals-source-build)。两种场景格式的视频另支持 CPU `--layout` 和实验性的 Linux EGL `--lit-color`。PNG 与 EXR 在进程内编码；MP4 需要 `PATH` 上带 `libx264` 的 FFmpeg。不支持顶层 `build` 或 `inspect` 子命令、OBJ/STL 输出、带光照的光栅单帧、GLB 渲染或转存、`--look`、`--denoise` 或直出路径追踪 MP4。Python 仅用于测试和测试数据工具。

`stage inspect`, `stage snapshot --clay` / `--color`, and `stage beauty` accept 64-bit little-endian Blender 4.5 LTS and 5.2 `.blend` files. Color reads saved face-material assignments and samples supported packed sRGB PNG/JPEG textures. On 4.5 the supported binding is direct Image Texture Color to Principled Base Color, using the mesh's render UV layer with no mapping transform. Unsupported bindings name the affected material and use its saved socket default. Other `.blend` render modes accept only 5.2. Raw or Zstandard-compressed input is supported, with 256 MiB input and decoded size limits and an 8 MiB Zstandard window limit. Gzip is unsupported. Inspection and stills use the saved frame (omit `--time` or use 0).

`stage inspect`、`stage snapshot --clay` / `--color` 和 `stage beauty` 支持 64 位小端 Blender 4.5 LTS 和 5.2 的 `.blend` 文件。彩色静帧读取保存的逐面材质，并对支持的内嵌 sRGB PNG/JPEG 贴图采样。4.5 支持图像纹理的 Color 直接连接到 Principled Base Color，使用网格的渲染 UV 图层，不做映射变换。不支持的绑定会报告材质名并使用保存的插口默认值。其他 `.blend` 渲染模式只支持 5.2。支持未压缩和 Zstandard 压缩；输入和解压数据各限 256 MiB，Zstandard 窗口限 8 MiB。不支持 gzip。检查与单帧渲染使用保存帧（省略 `--time` 或设为 0）。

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

`snapshot --clay` includes the [supported static round POLY subset](../stage/README.md#direct-blender-file-input). Explicit `.blend` `snapshot --color` shares the saved camera and the [static mesh bevel subset](../stage/README.md#static-mesh-bevels), with unlit, opaque sRGB output. It prefers the saved scene's Eevee or Cycles Material Output target over `All`. For other engines it checks `All` only. It reads direct Principled Base Color (including supported packed sRGB PNG/JPEG with UVs) or falls back to saved diffuse when the selected graph is missing or unsupported. Lights, World, transparency and Blender view transforms are not applied. The packed texture count in color and beauty reports distinct images bound to submitted triangles, not whether any pixel or ray sampled them.

`snapshot --clay` 也可渲染[受支持的静态圆形倒角 POLY 曲线](../stage/README.md#direct-blender-file-input)。`.blend` 的 `snapshot --color` 使用相同的保存相机和[静态网格倒角子集](../stage/README.md#static-mesh-bevels)，输出不透明、无光照的 sRGB PNG。优先选择场景所保存的 Eevee 或 Cycles 材质输出目标，再考虑 `All`；其他引擎只检查 `All`。读取直接连接的 Principled 底色（包括支持的 UV 与内嵌 sRGB PNG/JPEG）；没有匹配的输出或不支持所选节点图时，回退到保存的漫反射色。不应用灯光、World、透明度或 Blender 显示变换。色彩快照和 `beauty` 的纹理计数仅统计绑定到已提交三角形的不同内嵌图像，不代表图像实际可见或被采样。

### Native Blender camera video / 原生 Blender 摄影机视频

The following describes the Blender 5.2 MP4 path. On current source builds, CPU Clay, CPU Color, Linux EGL lit Color and the [aligned CPU data passes](../stage/README.md#data-pass-surface-policy) sample [a limited subset of local mesh location keys](../stage/README.md#direct-blender-file-input). Data passes write lossless files without FFmpeg and still require base mesh geometry. When sampling mesh location keys, they refuse opaque folded quads that need preview-only tessellation, including on stationary meshes in the same scene.

本节描述 Blender 5.2 的 MP4 路径。当前源码构建的 CPU 白模、CPU 彩色、Linux EGL 光照彩色和[对齐 CPU 数据通道](../stage/README.md#data-pass-surface-policy)支持[受限的本地网格位置关键帧](../stage/README.md#direct-blender-file-input)。数据通道仍只支持基础网格，无需 FFmpeg 即可导出无损文件。采样网格位置关键帧时，若场景中有不透明的折叠四边面需要预览专用的三角化回退，数据通道会拒绝导出，即使该面属于静止网格。

- `stage video FILE.blend` accepts only raw or Zstandard 64-bit little-endian Blender 5.2. It reads the input without modifying it or creating conversion files. FFmpeg with `libx264` is the only external runtime command. Output is silent H.264 and is published without replacing an existing file.
- The video cuts on camera-bound timeline marker frames. The earliest eligible marker also supplies the opening frames before that marker. Unbound markers and statically render-hidden targets do not cut; on a tie, the first eligible marker in saved list order wins. If switching is disabled or no marker is eligible, the saved active camera is used. Sampled cameras must be local, unparented, unconstrained perspective cameras. An animated camera uses XYZ Euler rotation and unit scale with default delta transforms. Its animation must be one direct, full-influence action with one layer, one slot and one unshifted, unbounded keyframe strip. Only `location` and `rotation_euler` channels, with strictly ordered whole-frame Constant, Linear, or Bézier keys and constant extrapolation, are supported. Bézier uses the saved handles; the interpolation mode on the earlier key controls each segment. Unkeyed components use saved values. Fractional keys, camera overrides, animated camera data, drivers, NLA, curve modifiers, and other interpolation/extrapolation modes are rejected.
- Renderable geometry must be local, unparented static base meshes, without shape keys, constraints, modifiers, instances, or simulations, except for the preview subsets described here. Clay, unlit Color and lit EGL previews also accept [static round 3D POLY curves with saved materials](../stage/README.md#direct-blender-file-input). These preview modes also accept the [three-segment static mesh Bevel subset](../stage/README.md#direct-blender-file-input). Unsupported visible curves or modifier stacks fail. These modes retain resolved nonplanar quads even when the ordinary projected tessellator rejects them; `--layout`, aligned outputs and finals still require base meshes. Scene animation, sequencer strips, linked IDs, background scenes, render borders and multiview are rejected. Both color modes reject animation or drivers on assigned materials and their embedded node trees. Materials and packed texture results are reused across frames. For the static POLY/Bevel video profiles, a single fixed camera across the sampled interval also lets the renderer reuse the first completed RGB frame; the encoder still receives every frame, and the full output-pixel and encoder limits remain in force. No mode runs Blender’s lighting engine or evaluates arbitrary Blender shaders, compositing, motion blur, or depth of field.
- Select exactly one mode: CPU `--clay`, opaque unlit `--color`, clay with a safe-frame guide (`--layout`), or Linux `--lit-color` with explicit `--backend egl` or `--backend egl-software`.
- Times are relative to the saved scene start, not the current frame. The default includes the saved end frame. `--time SECONDS` must align to a frame; `--end SECONDS` is exclusive. The saved frame step and FPS base must both be 1, with no time remapping and 1–120 fps. Dimensions default to the saved render size after percentage scaling; both must be even. All `.blend` video is capped at 1,800 frames and 400 million output pixels. Static geometry is decoded and tessellated once: preparation is capped at 30 million vertices plus corners, with independent metadata and tessellation limits and a 384 MiB cap for cached array payloads (not total process memory).
- CPU modes reproject and clip per draw. They have separate job caps of 30 million vertex projections, 30 million triangle submissions, and 150 million units of raster candidate work (including overdraw). Each draw allows at most 20 million triangle submissions and 150 million raster candidate units. For trusted local jobs, `--extended-work` raises the CPU job budgets to 6 billion candidate units and 300 million each for projections and triangle submissions. It does not change per-draw, preparation, memory or output limits, and it does not speed up rendering. EGL has no CPU raster candidate or vertex projection budget; it checks the static triangle count multiplied by the number of draws against the 30-million `.blend` triangle budget (300 million with `--extended-work`) and has separate geometry staging limits. The fixed-camera reuse described above charges one draw, not one draw per encoded frame.
- `--timings` writes `bloodforge timing: ` followed by a JSON object per measured stage (`stage`, `ns`, `ok`, and zero-based clip-relative `frame` for frame work). `input`, `prepare` and `geometry_cache` cover reading/decompression, SDNA/index and scene setup, and static geometry/material/texture preparation, respectively. CPU `raster` covers a single frame; with two CPU frame workers, `raster_pair` covers two frames at the first frame's index, without a separate render timing for the second. These exclude the `--layout` guide. EGL emits `egl_init`, `egl_upload` and `egl_render` instead of CPU render timings. `encoder_start`, `encoder_write` and `encoder_drain` measure caller wall time for spawn, pipe/backpressure and final wait, not FFmpeg CPU time. `publish` measures final no-clobber publication. Failed measured stages report `ok:false` without publishing an incomplete MP4.

原生 `.blend` MP4 仅支持 Blender 5.2 的小端原始或 Zstandard 文件，以只读方式读取输入，唯一外部命令是带 `libx264` 的 FFmpeg。除上述位移动画子集外，场景要求本地静态基础网格；白模、无光照彩色和 EGL 光照预览另支持[带保存材质槽的静态圆截面 3D POLY 曲线](../stage/README.md#direct-blender-file-input)和[限定的三段静态网格 Bevel](../stage/README.md#static-mesh-bevels)。不支持的可见曲线或启用的修改器堆栈会使任务失败；安全框模式、对齐数据通道和终稿仍只支持基础网格。视频在绑定相机的时间线标记帧硬切，没有符合条件的标记或关闭切换时使用保存的活动相机。相机须是本地、无父级或约束的透视相机。带动画的相机使用 XYZ 欧拉角，只允许单个直接动作中的位置和旋转通道，以及位于整数帧的常量、线性或贝塞尔关键帧；贝塞尔求值使用文件中保存的控制柄。拒绝动画镜头参数、驱动器、NLA、相机修改器及不受支持的时间语义；两种彩色视频也拒绝已分配材质及其节点树上的动画或驱动器，材质及内嵌贴图跨帧复用。各模式均不运行 Blender 光照引擎，也不求值任意 Blender 着色器、合成、运动模糊或景深。必须明确选择一种模式：CPU `--clay`、不透明无光照 `--color`、加安全框的白模 `--layout`，或 Linux `--lit-color` 并显式指定 `--backend egl` 或 `--backend egl-software`。

时间从保存的开始帧计算，默认包含结束帧；`--time` 须对齐帧，`--end` 为开区间端点。要求 1–120 的整数帧率、步长 1、无时间重映射且宽高均为偶数。所有 `.blend` 视频上限为 1800 帧和 4 亿输出像素。静态几何只解码、三角化一次：几何准备上限为 3000 万顶点加面角，元数据和三角化另设工作量上限，缓存数组的上限为 384 MiB（并非进程总内存）。

CPU 模式每次绘制都重新投影和裁剪。整段顶点投影和三角形提交分别限 3000 万，光栅候选工作量限 1.5 亿（含重绘）；单次绘制三角形提交限 2000 万，候选光栅工作量限 1.5 亿。可信本地作业可加 `--extended-work`，把 CPU 整段候选预算提高至 60 亿，顶点投影与三角形提交各提高至 3 亿；单次绘制、准备、内存和输出限制不变，并不加速。EGL 不使用 CPU 候选光栅或顶点投影预算；静态三角形数量乘以绘制次数不得超过 `.blend` 三角形预算 3000 万（加 `--extended-work` 为 3 亿），另有几何暂存上限。使用上述静态曲线或 Bevel 子集且采样区间只有同一台固定相机时，只绘制一次并按一次计费；仍按保存的时间戳编码所有帧，帧数、总输出像素和编码限制不变。否则逐帧绘制。

`.blend` 视频可加 `--timings`。各计时阶段在 stderr 输出 `bloodforge timing: ` 加一行 JSON（`stage`、`ns`、`ok`；逐帧阶段另含从零开始的片段相对帧号 `frame`）。`input` 含读档和解压，`prepare` 含 SDNA／索引、场景验证及相机／网格准备；`geometry_cache` 计静态网格、材质及内嵌贴图准备。CPU 的 `raster` 计单帧工作；启用两个 CPU 帧工作线程后，`raster_pair` 在首帧编号记录两帧合计，第二帧不再单独记录渲染计时。两者均不含 `--layout` 安全框。EGL 不输出 CPU 渲染计时，改为 `egl_init`、`egl_upload` 和 `egl_render`。`encoder_start`、`encoder_write`、`encoder_drain` 是调用方的启动、管道写入／背压及收尾等待耗时，不是 FFmpeg CPU 耗时。`publish` 是最终的无覆盖发布。已计时的失败阶段报告 `ok:false`，不发布未完成 MP4。

Timed CPU `.blend` video also emits `bloodforge raster: ` JSON rows per frame, even when frames share a `raster_pair` timing; EGL emits none. `frame` is clip-relative; `complete:false` means the frame stopped early and its counters are partial. `bbox_pixels` counts pre-narrowing raster bounds, `candidate_work` is the charged span work (at least one per narrowed scanline and including the last rejected charge on budget exhaustion), `covered` counts accepted pixel/triangle pairs including overdraw, and `depth_writes` counts depth passes, not unique pixels. `submitted`, `outside`, and `clipped` count source triangles reaching frustum clipping, fully rejected by it, and partially clipped survivors.

CPU `.blend` 视频计时时还会逐帧输出 `bloodforge raster: ` JSON；两帧共用 `raster_pair` 计时时仍分别输出计数，EGL 不输出这些记录。`frame` 是片段相对帧号；`complete:false` 的计数只覆盖中止前的部分工作。`bbox_pixels` 是收窄前的包围框像素数，`candidate_work` 是实际计费工作量（收窄的扫描行至少计一次，超限时包含最后一笔被拒的计费），`covered` 是含重绘的通过三角形覆盖判定次数，`depth_writes` 是通过深度测试的次数，不是去重像素数。`submitted`、`outside`、`clipped` 分别统计进入视锥裁剪、被完全剔除、和部分裁剪后保留的源三角形。

CPU `.blend` video reuses per-vertex frustum classifications. `fully_inside` counts triangles bypassing clipping; `trivial_outside` counts triangles rejected before creating a clipped polygon (also counted in `outside`); `clip_planes` counts actual polygon clipping passes, not vertex classification tests. After the first plane that intersects a triangle, remaining clipping proceeds in the original order.

`inside_screen_vertices` counts screen coordinates computed once for shared vertices inside the frustum, whether or not a fully inside triangle uses them. Triangles crossing a plane still clip using view-space coordinates and project the resulting vertices.

CPU `.blend` 视频复用逐顶点的视锥分类。`fully_inside` 是完全跳过裁剪的三角形数；`trivial_outside` 是未构造裁剪多边形就剔除的三角形数（也计入 `outside`）；`clip_planes` 是实际执行的多边形裁剪次数，不含顶点分类。遇到首个相交平面后，后续裁剪仍按原顺序执行。

`inside_screen_vertices` 统计视锥内只投影一次的共享顶点，包括可能未被完全在内三角形引用的顶点。跨视锥平面的三角形仍以视空间坐标裁剪，并投影裁剪后的顶点。

### Explicit Linux EGL video / Linux 显式 EGL 视频

`--lit-color --backend egl` requires an accessible hardware DRM render node and a working EGL OpenGL 3.3 core pbuffer. `--backend egl-software` is a separate, explicit Mesa software mode. Both report the renderer on stderr; neither falls back. `.blend` uses a static directional light: the built-in lighting rig by default, or an eligible Blender 5.2 Sun (see below). The renderer builds its world-space shadow map before the first frame and redraws it when sampled mesh transforms change, not on camera cuts alone. The existing `.blend` EGL triangle budget counts camera draws; shadow redraws replay the same bounded geometry. `.bfs.json` keeps geometry and textures on the device and uses the first saved directional and point lights in node order (or a built-in light if neither exists). Additional lights are reported as skipped. Directional shadows redraw when sampled model transforms or light orientation change. Point shadows use a separate 512×512 depth cubemap (6 MiB), updated when a model transform or the point position changes. They affect only the point contribution. `egl_upload` includes any initial shadow preparation and synchronization; `egl_render` includes per-frame updates, drawing and completed RGB readback. A software EGL time is not a GPU time.

`--lit-color --backend egl` 需要能访问的硬件 DRM render node 和可用的 EGL OpenGL 3.3 core pbuffer；`--backend egl-software` 是独立的显式 Mesa 软件模式。两者向 stderr 报告实际渲染器，不自动回退。`.blend` 使用静态方向光：默认为内置预览光源，Blender 5.2 可使用符合条件的保存太阳光（见下文）。在首帧前绘制世界空间阴影；仅在采样到的网格变换变化时重绘，单纯切换相机不会触发重绘。`.blend` 的 EGL 三角形预算按相机绘制计费；重绘阴影会再次提交同一批有上限的几何。`.bfs.json` 复用已上传的几何和贴图，使用首个已保存方向光和首个点光；两者均无才使用内置光源，其余灯光明确报告为跳过。网格变换或方向光朝向改变时重绘方向光阴影。点光使用独立的 512×512 深度立方体贴图（6 MiB），仅在网格变换或点光位置改变时更新，只影响点光的照明贡献。`egl_upload` 含初始阴影准备（若有）和同步，`egl_render` 含逐帧更新、绘制及完成读回。软件 EGL 耗时不能作为硬件成绩。

Strict hardware EGL was validated on NVIDIA GB10 and RTX 4090 on the [fixed Autumn performance derivative](../PLAN.md#m1c--pass-the-autumn-gate--完成秋林验收), with 120 independently decoded frames at 1280×720 and 24 fps on each host. The derivative has baked geometry and an authored camera move. This is not video acceptance of the unmodified Autumn `.blend`.

严格硬件 EGL 已在 NVIDIA GB10 和 RTX 4090 通过[固定秋林性能副本](../PLAN.md#m1c--pass-the-autumn-gate--完成秋林验收)验收；两台均独立解码验证了 1280×720、24 fps 的 120 帧。副本烘焙了几何并加入运镜，不算未修改的秋林 `.blend` 原件视频验收。

#### Blender 5.2 saved Sun / Blender 5.2 保存的太阳光

The [bounded Vulkan lit MP4 route](vulkan-clay.md#saved-blender-lit-color-mp4-first-slice) also uses these Sun rules. Unlike EGL, it refuses other render-visible light types and limits geometry to local unparented base meshes (static or in the supported 5.2 location-only lane). Materials must use opaque solids or supported packed PNG/JPEG base color with saved render UVs.

[受限的 Vulkan 光照 MP4 路径](vulkan-clay.md#saved-blender-lit-color-mp4-first-slice)也使用下列太阳光规则。与 EGL 不同，Vulkan 拒绝其他可见灯型，仅接受本地无父级基础网格（静态或符合 5.2 限定规则的位置动画）；材质仅支持不透明纯色或使用保存的渲染 UV 的内嵌 PNG/JPEG 基色贴图。

On Linux, Blender 5.2 raw and Zstandard `.blend` files can supply one saved Sun to `stage video --lit-color --backend egl|egl-software`. The Sun must be local and render-visible in the saved scene and view layer. Other light types remain ignored. With no visible Sun, the built-in preview light is unchanged. A Sun with zero energy still replaces the built-in light and contributes no direct light. Two or more visible Suns (even if they share light data or one has zero energy) are ambiguous and fail. A statically render-hidden Sun is ignored; one saved hidden but with Object animation or drivers is refused because it can become visible.

Use an unparented Sun with no constraints or animation/drivers on the Object, light data or light shader. Set **Angle** to zero and keep **Cast Shadow**, **Normalize**, the default contribution factors and per-ray flags, and the stock white Emission → Light Output graph (unit strength, active `All` target). Color temperature, custom attenuation, shadow jitter, light/shadow linking, and nondefault light shaders are refused. `stage preflight` uses the same scene checks without opening EGL. An unsupported selected Sun is not replaced with the default light. Blender 4.5 lit videos, project inputs, CPU previews, still Beauty, data passes and finals keep their existing behavior.

The preview uses the normalized saved world-space local `+Z` axis **toward** the source (Blender emits along local `−Z`) in both the diffuse term and world-space shadow map. Position does not affect a Sun. Per channel, `power = saved_linear_RGB * energy * 2^exposure`; `energy` is the authored value (`Lamp.energy_new`), not the legacy compatibility field. Inputs must be finite, RGB in `[0, 1]`, energy nonnegative, exposure in `[-32, 32]`, and exposed energy at most `10^12`. The shader outputs `sRGB(min(1, base_linear * (0.39 + power * abs(dot(face_normal, toward_sun)) * visibility)))`. The ambient term and hard, biased shadow map are existing preview choices, not Blender scene lighting. This is an opaque, two-sided diffuse preview, not Cycles or Eevee photometry, soft shadows, World lighting, Blender color management, or arbitrary shader evaluation. Blender engine shadow-map tuning does not control the EGL map.

在 Linux 上，Blender 5.2 原始或 Zstandard `.blend` 的 `stage video --lit-color --backend egl|egl-software` 可使用保存场景及视图层中一个本地、渲染可见的太阳光。其他灯型仍忽略；无可见太阳光时沿用内置预览光源。能量为零的太阳光仍替代内置光源，但没有直射光。若有多个可见太阳光，即使共享灯光数据或其中一个能量为零，也会拒绝。静态隐藏于渲染的太阳光会忽略；若其物体有动画或驱动器，则因可能变为可见而拒绝。

太阳光须无父级和约束，物体、灯光数据、灯光节点树均不带动画或驱动器。将 **角度**设为零，开启阴影与归一化，保留默认的各项光照贡献系数、光线可见性和白色自发光（强度 1）直连激活的 `All` 灯光输出。色温、自定义衰减、阴影抖动、灯光／阴影链接及非默认灯光节点均会拒绝。`stage preflight` 使用相同的场景检查，不打开 EGL。不支持的已选太阳光不会回退为默认光源。Blender 4.5 光照视频、工程输入、CPU 预览、Beauty 静帧、数据通道和终稿不变。

漫反射和世界空间阴影贴图使用同一方向：将保存的局部 `+Z` 轴变换到世界空间并归一化，指向光源（Blender 沿局部 `−Z` 发光）；位置不影响太阳光。各色通道功率为保存的线性 RGB × 能量 × `2^曝光`，取作者保存的 `Lamp.energy_new` 而非旧兼容值。数值须有限：RGB 为 `[0, 1]`、能量非负、曝光为 `[-32, 32]`，曝光后能量不超过 `10^12`。双面不透明漫反射公式见上文，仍使用 `0.39` 环境项和带偏移的硬阴影贴图。不等同于 Cycles／Eevee 光度、软阴影、World 光照、Blender 色彩管理或任意着色器求值。Blender 引擎的阴影贴图调节不控制 EGL 阴影贴图。

### Saved-frame beauty / 已保存帧的 Beauty 渲染

The native beauty renderer is an in-process CPU path tracer. It supports saved perspective cameras, basic mesh geometry and the same limited static mesh Bevel as Clay and Color, basic Principled materials, packed sRGB PNG/JPEG base-color textures, and point, sun and area lights. It reports unsupported inputs and approximations on stderr. It does not evaluate animation, other modifiers, arbitrary procedural shaders, volumes or refraction, and it does not match Cycles. `stage beauty FILE.blend` prints the output path on success and refuses to overwrite an existing PNG.

原生 `beauty` 使用进程内 CPU 路径追踪器，支持保存的透视摄影机、基础网格、与白模和彩色相同的静态网格倒角子集、基础 Principled 材质、内嵌 sRGB PNG/JPEG 底色贴图，以及点光、太阳光和面光。不支持的输入与近似处理会输出到 stderr；不求值动画、其他修改器、任意程序化着色器、体积或折射，不等同于 Cycles。`stage beauty FILE.blend` 成功时输出文件路径，不覆盖已有 PNG。

`--threads N` selects 1–64 total CPU workers. On Linux, omission uses the process's CPU affinity where available; macOS uses the online CPU count and has not been exercised. Other platforms render serially. Set an explicit count when CPU quotas are lower than CPU affinity. Changing the worker count does not change sample order within each pixel; the Linux Autumn benchmark produced byte-identical PNGs at one and eight workers.

`--threads N` 可指定 1–64 个 CPU 工作线程。Linux 默认优先使用进程的 CPU 亲和性；macOS 使用在线 CPU 数量，尚未实测。其他平台串行渲染。CPU 配额低于亲和性允许的核心数时，建议显式指定线程数。线程数不改变单个像素的采样顺序；Linux 秋林实测中，单线程与八线程的 PNG 逐字节一致。

Native World shading supports a constant Background or `Normal → Separate XYZ (Z) → clamped linear Map Range → linear two-stop RGB Color Ramp → Background`. A `Light Path: Is Camera Ray` mix may select separate camera and lighting branches. Autumn uses that split: the blue-gray gradient is visible to the camera, and its existing constant Background lights the scene. This is not an atmospheric model. Unsupported branches are black with a diagnostic; World volumes are not evaluated.

原生 World 着色支持恒定背景，也支持 `Normal → Separate XYZ (Z) → 钳位线性 Map Range → 双色标线性 RGB Color Ramp → Background`。可通过 `Light Path: Is Camera Ray` 分开选择镜头和照明分支。秋林使用这个分支：镜头看见蓝灰渐变，场景照明仍由原有的恒定背景提供。这不是大气模型。不支持的分支输出黑色并提示；不求值 World 体积。

## Earlier Linux trial archive (historical) / 早期 Linux 试用包（历史）

The earlier Linux x86-64 saved-frame trial archive contained only `bloodforge`. It was exercised on a clean Ubuntu 24.04.4 userland (glibc 2.39) without Python, Blender, the Blood toolchain, or the repository launcher. It predated native Blender video; this check does not verify subsequent preview archives. See the [CLI manual](../pages/cli.en.md) for current release instructions.

早期 Linux x86-64 单帧试用包只包含 `bloodforge`。它已在未安装 Python、Blender 或 Blood 工具链的干净 Ubuntu 24.04.4 用户态（glibc 2.39）验证，无需仓库启动脚本。该试用包早于原生 Blender 视频，此验收不涵盖后续预览包。当前发布说明见[命令行手册](../pages/index.md)。

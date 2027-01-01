# Blender-free scene authoring and previs

The v0.10.0 [CLI manual](../pages/cli.en.md) ([简体中文](../pages/index.md)) covers installation. In source-build examples, replace `bin/bloodforge` with the installed `bloodforge` and keep the example assets together.

Stage runs in the native `bloodforge` executable. It does not require Python, Blender, or `bpy`. PNGs are encoded in-process; only MP4 needs FFmpeg with `libx264` on `PATH`. Create output directories first and choose unused output paths.

## Rigid attachment / 脚锁与持物烘焙

`bloodforge stage attach SCENE.bfs.json NODE PARENT|- REFERENCE|- START END`

* `bloodforge stage attach film.bfs.json Boot0 Actor - 127 138` locks Boot0 in world space, compensating its existing parent Actor.
* `bloodforge stage attach film.bfs.json Cup - Palm 414 535` carries a root Cup with Palm through frame 534. Frame 535 resumes the original authored motion. Author the landing and release to match; the bake does not smooth a discontinuity.

In both space arguments, `-` always means world, never a node named `-`. PARENT must match NODE's direct parent (`-` only for a root); rename a literal `-` parent before baking. At START the bake records NODE's full rigid pose relative to REFERENCE (`-` for world). At each absolute integer frame in [START, END) it follows that reference with the same offset and orientation. Both chains must have unit scale and no scale tracks. NODE cannot be a camera, light, REFERENCE or an ancestor of REFERENCE. A wrong argument count exits 2; rejected input exits 1 without tracks.

Success prints a JSON array of two full-scene tracks. **Replace**, do not append over, NODE's translation and rotation tracks in a copy. Other channels are untouched. Outside the interval this preserves sampled integer poses, not original key structure, event bindings or subframe interpolation. Re-bake after editing the driving motion. No live constraint, collision detection, support inference or limb solver; `stage ik` remains separate.

第一个空间须与当前直属父节点相符，第二个为参考节点。两处的 `-` 始终表示世界，不查找同名节点。只有根节点可用 `-` 作为父空间；若直属父节点名为 `-`，须先改名。取起帧相对位置与朝向，在绝对帧左闭右开区间保持；结束帧恢复原表演，不自动衔接。输出为整段两条标准轨道，应在副本中**替换**目标平移和旋转轨，非追加重复轨。外段仅保证整数帧姿态，不保留事件绑定、原键或亚帧插值。两条父链均要求单位缩放、无缩放轨，不接受反馈或相机、灯光输出。改动作后须重烘焙，碰撞和关节需另验。

## Two-bone track bake / 双骨轨道烘焙

`bloodforge stage ik SCENE.bfs.json ROOT GOAL POLE UPPER LOWER LENGTH_A LENGTH_B MIN_FLEX MAX_FLEX START END`

For example, `bloodforge stage ik arm.bfs.json Shoulder Target Pole Upper Lower .33 .32 12 145 264 576` samples the world positions of the first three named nodes on absolute scene frames [264,576). Pole is a point on the desired elbow side, not a direction. Upper and Lower must be distinct untracked, unit-scale scene roots, not ancestors of the controls. Attach rigid geometry along local +Z starting at zero. Lengths are metres [0.0001,1000]; limits are elbow flexion degrees [0,180], zero straight. Unreachable, straight, fully folded, axial-pole and out-of-limit poses fail rather than stretch. Exit 2 for wrong arity, 1 on bake failure, 0 prints four standard translation/rotation tracks as one JSON array. Append its elements to `tracks` in a copy of the source, then inspect or render. No file mutation, runtime constraint or automatic rebake. Integer samples only: interpolation does not enforce contact, keys hold outside the interval, roll follows the camera up convention (not twist-stabilized). Use a separate hand control for release. No collision avoidance.

前三个节点为肩、腕目标、肘极点；后两个为互异、无父级、单位缩放、无轨道且不影响控制点的骨段。骨段自局部原点沿 +Z，长度单位米，肘屈曲限位单位度。按绝对场景帧左闭右开采样。把标准输出数组中的四条轨道追加到场景副本的 `tracks`；改目标后重新烘焙。不可达、奇异或越限拒绝整段。只保证采样帧，不含稳定扭转、避障或自动松手。

The solver treats distances within `8 × f64 epsilon × max(A,B)` of either reach boundary as singular. Flex limits (tolerance `1e-9` degrees) apply to the triangle, the rounded elbow solution and the actual world segments obtained by sampling the output tracks and transforming fixed-length local +Z endpoints. Large world offsets may make a bend unrepresentable; move controls closer to the origin rather than stretching the bones.

目标距离与任一可达边界之差不超过 `8 × f64 机器精度 × 较长骨长` 时按奇异处理。理论三角形、舍入后的肘点解，以及采样输出轨道并将局部 +Z 固定骨长端点变换到世界空间所得的实际骨段，均须通过屈曲限位（容差 `1e-9` 度）。世界偏移过大时请将控制点移近原点。

## BloodForge projects

From the repository root, build with `make` and run:

```sh
mkdir -p out
bin/bloodforge stage inspect examples/room/room.bfs.json --time 1.5
bin/bloodforge stage snapshot examples/room/room.bfs.json --clay --camera Wide --time 1.5 -o out/room.png
bin/bloodforge stage video examples/room/room.bfs.json --clay --camera Follow --end 0.5 -o out/follow.mp4
bin/bloodforge stage video examples/room/room.bfs.json --layout --camera Follow --end 0.5 -o out/framing.mp4
bin/bloodforge stage video examples/room/room.bfs.json --lit-color --backend egl-software --camera Wide -o out/room-lit.mp4
bin/bloodforge stage export examples/room/room.bfs.json -o out/room.glb
bin/bloodforge stage inspect out/room.glb --time 1.5
```

Project snapshots require `--camera NAME` and sample project time without selecting a shot. Clay snapshots default to CPU; explicit `--backend vulkan` and `--backend vulkan-software` use the [optional Linux Vulkan module](../docs/vulkan-clay.md) without fallback.

For video choose either a single-camera override (ignores any validated cuts) or `--shots`. To try the latter, copy the room directory and add this top-level member to the copy of `room.bfs.json`:

```json
"shots": [
  {"id":"entry", "camera":"Wide", "start":0, "end":24},
  {"id":"walk", "camera":"Follow", "start":24, "end":72}
]
```

Run `bin/bloodforge stage video COPY/room.bfs.json --clay --shots --time 1 --end 3 -o out/walk.mp4` for just the second shot; omit both trims for the edit. The ordered list must cover `[0, duration × fps)` exactly once with nonempty integer ranges, existing camera names and unique IDs (`[A-Za-z_][A-Za-z0-9_-]*`). Duration and both trims in seconds must land on frames. Frame 24 samples all tracks at one second even when it opens the output. The list controls native preview, project numeric passes, project finals and camera selection for frozen GLB export.

Project Clay video defaults to CPU. On Linux source builds, add `--backend vulkan` or `--backend vulkan-software` with either camera selection to use the [optional Vulkan module](../docs/vulkan-clay.md#native-project-clay-mp4), without fallback. Cuts, trims and no-clobber publication are unchanged.

`--clay` previews geometry and samples camera and object animation with uniform face shading. On Linux, project video also supports experimental `--lit-color --backend egl` or explicitly selected `egl-software`. It uploads mesh geometry and textures once, then samples the same camera and parent-child animation as clay. It uses the first authored directional light and first authored point light in node order (linear RGB color × intensity), plus a fixed ambient term. The directional light emits along local −Z and its world-space shadow map redraws when mesh transforms or its direction change. When neither light is present, the built-in directional light is used. Additional directionals, additional points and spots are reported and skipped; transparency, metallic and roughness shading are not evaluated. `--timings` includes transform sampling, any shadow redraw, draw and readback in each `egl_render` frame; input, preparation, static upload and encoding are measured separately.

The point light samples its world position, uses inverse-square falloff with a 0.1 m minimum distance and fades smoothly to zero at its optional `range` in metres. Its six 512×512 depth faces occupy 6 MiB of texture storage and redraw when mesh transforms or the sampled point position change, not when only the camera or directional light moves. Opaque occluders block only the point contribution, leaving ambient and directional lighting intact. These are hard preview shadows: casters inside the near plane are clipped, and depth bias can hide fine contact shadows far from the light. A point-shadow redraw can submit geometry once per cube face; this work is not charged to the existing camera-pass triangle limit. This does not change `.blend` lighting or either backend's explicit selection.

### Project light tracks / 工程灯光轨道

```json
{"node":"Lamp","path":"light.intensity","frames":[0,{"event":"dark","offset":0}],"values":[6,0],"interpolation":"STEP"}
```

Use an existing light node and event. `light.intensity` takes finite nonnegative numbers; `light.color` takes linear RGB triples in [0,1]. Each track replaces its channel, holds the endpoint values outside the keys, and supports `times` or `frames`, default `LINEAR` or `STEP`. With light tracks, `stage inspect` adds `light_radiance` (all light names → sampled RGB × intensity). EGL lit video rejects these tracks on skipped lights. Changing directional radiance also refreshes its shadow map. Also supported by [project finals](#project-finals-source-build). No emissive material animation or GLB light animation export.

The experimental Linux Vulkan project lit source build accepts `--lit-color --backend vulkan` or `vulkan-software` with `--camera NAME` or `--shots`. Both [one static directional light](../docs/vulkan-clay.md#native-project-lit-color-mp4-static-directional-slice) and [one point light](../docs/vulkan-clay.md#native-project-lit-color-mp4-point-slice) accept moving meshes, opaque solids or tinted, projected PNG/JPEG base color. The point route also samples light position (including parent motion), color and intensity. It casts world-space cube shadows and uses EGL's falloff, including its optional static `range`. The [mixed route](../docs/vulkan-clay.md#native-project-lit-color-mp4-mixed-light-motion) accepts one of each, including animated mesh and light transforms and light color/intensity. It refreshes each shadow map independently. All three support camera movement and cuts but not the shot cache. There is no automatic backend selection or fallback. The point and mixed routes have been verified on software Vulkan, not physical GPUs.

Linux 源码构建的 Vulkan 工程光照预览可选一个[静态方向光](../docs/vulkan-clay.md#native-project-lit-color-mp4-static-directional-slice)或一个[点光](../docs/vulkan-clay.md#native-project-lit-color-mp4-point-slice)。两者都支持网格运动、不透明纯色和带基色染色的投影 PNG/JPEG 纹理。点光还支持位置（含父级运动）、颜色与强度动画，使用世界空间立方体阴影和 EGL 的距离衰减（含可选静态 `range`）。[混合光路径](../docs/vulkan-clay.md#native-project-lit-color-mp4-mixed-light-motion)可同时使用一个方向光和一个点光，支持网格和灯光变换及灯光颜色与强度动画，并独立刷新两种阴影贴图。三条路径均支持相机运动与切镜，不支持镜头缓存，不自动选择后端也不回退。点光和混合光路径均仅在软件 Vulkan 上验证，未验证实体显卡。

将上例加入 `tracks`，预先声明灯节点 Lamp 与事件 dark。灯强为非负有限标量，灯色为 [0,1] 线性 RGB。各通道独立覆盖，首尾保持，沿用秒或帧键、线性或阶跃插值。含灯光轨道时 `inspect` 额外列出各灯的线性颜色乘强度。可用于 EGL 光照预览与下述工程终稿；EGL 不接受绑定在跳过灯上的轨道，方向光亮度变化也会重绘阴影。不含自发光材质动画及 GLB 灯光动画导出。

`--layout` is a CPU video-only framing diagnostic for `.bfs.json` and mesh-only `.blend` scenes. It uses Clay shading and the same camera and timeline, then adds a one-pixel white safe-frame outline 10% in from each edge (rounded down) before encoding. The guide is visible in the resulting MP4; it does not crop, resize, or change scene visibility. Select `--layout` instead of `--clay`, `--color`, or `--lit-color`. Clean modes never draw the guide.

A `.bfs.json` project is the editable source. Its `version` is `1`. `geometry` points to a `.bf` file relative to the project. Nodes named in the `.bf` become meshes automatically. A node record of the same name can assign a material, planar `uv_axes` (`xy`, `xz`, or `yz`), parent, or local transform without changing the Blood source. `textures` maps names to local PNG/JPEG assets. `materials` maps names to linear `base_color` RGBA plus optional `metallic`, `roughness`, and named base-color `texture`.

Coordinates are right-handed, Z up, metres. The shared time base is seconds plus integer `fps`. Node translation and scale use XYZ; rotation is quaternion XYZW. Cameras use local −Z forward and +Y up; `look_at` derives the initial rotation in the node's parent space. Each camera has vertical field of view in degrees and near/far distances. Lights have `type` of `point`, `spot`, or `directional`; spot `inner`/`outer` angles are radians. Node animations are separate `translation`, `rotation`, and `scale` tracks with sorted `times` and matching `values`; the default interpolation is `LINEAR` with quaternion SLERP, or set `STEP`. A `look_at` is not a live constraint: key camera rotation independently when needed.

### Shared geometry (source build)

Two projects in the same directory can use `"geometry":["room.bf","assets/robot.bf","assets/cup.bf"]` with different rooms. Each script is independent; object names must be unique across files. List order determines mesh order. Use the existing project nodes for placement, animation and local variants, e.g. `{"name":"Bowl","scale":[1,1,1.1],"material":"Jade"}` with `Jade` defined in that project. To resize a whole assembly, scale its parent node instead. Hierarchies and materials belong to each project, not to the geometry list.

Lists accept 1–64 project-relative scripts (1 MiB and 1,000,000 vertices **total**). A missing or malformed dependency fails the load. Commands reread the files; finals resume rejects changes to any listed file, including comments. Start a new output directory after a revision. The original single string and its checkpoint identity are unchanged. No nested includes or automatic renaming.

### Incremental hardware preview / 逐镜增量预览 (source build)

```sh
mkdir -m 700 out/cache
bin/bloodforge stage video examples/night-shift/night.bfs.json --shots --lit-color --backend egl --shot-cache out/cache --timings -o out/v1.mp4
```

Repeat with the same private directory and a new MP4 path. Compare `bloodforge shot: ` JSON lines on stderr **after successful exit**, by `id` and absolute `[start,end)`. `common` covers the render ABI, actual EGL/GL renderer and DRM node, dimensions, frame interval, ordered geometry bytes and project fields except camera optics. `optics` covers the selected camera projection. `key` combines both with the shot start. Changing a lens affects every shot using that camera. All transforms (including camera motion), tracks, events and shared assets are conservative whole-edit dependencies; unrecognized project fields still fail validation. `rendered`/`reused` count actual frames, not just key matches. Timings use clip-relative `egl_render`/`cache_hit` indices. Without `--shot-cache` every frame renders as before.

Only untextured native shot-list hardware lit video; project ≤4 MiB, geometry ≤1 MiB. A real device and FFmpeg are still required. Setup/upload and full re-encode always run. Each atomic cache entry stores RGB24 plus a 32-byte BLAKE3 checksum bound to the key and absolute frame. Missing or corrupt records redraw; write errors abort the video. Completed entries may survive a failed encode. Use a dedicated trusted directory, not an untrusted exchange: no authentication, eviction or disk quota. Allow `width × height × 3 + 32` bytes per distinct frame, plus filesystem overhead. Clear the directory manually between incompatible builds; maintainers must bump the RGB ABI when rendering semantics change.

同一私有目录重复执行，输出使用新文件名。仅限无外部贴图的原生镜头表、硬件 EGL 光照预览。成功后按镜号比较标准错误中的 `bloodforge shot:` JSON：`common` 为全局依赖，`optics` 为该机位投影，`rendered`/`reused` 为实绘/复用帧数。改焦影响使用该机位的全部镜头；变换、轨道、共享几何等保守全片重算。缺帧或损坏按帧重绘；仍需上传场景并完整编码。缓存不自动清理，不用于不可信来源或终稿。

### Camera stops / 摄影机缓动 (source build)

For a camera's local translation or animated aim, use a zero-tangent cubic Hermite spline:

```json
{"node":"Cam","path":"translation","frames":[0,24,36,60],"values":[[0,-5,2],[0,-4,2],[0,-4,2],[1,-4,2]],"interpolation":"SMOOTHSTEP"}
```

Each straight leg uses `3u² − 2u³` for normalized segment time `u`. Stop at every key; repeat a position to hold. Use `times` or `frames` as usual. This is not a continuous-speed orbit. Animated GLB export refuses this mode rather than silently changing the motion; `stage export --frame` can freeze an evaluated sample.

仅摄影机局部平移和目标轨支持。上例先推近、停 12 帧、再横移；各段直线，关键点两侧速度为零。

### Spatial camera curves / 连续运镜 (source build)

```json
[
  {"node":"Cam","path":"translation","frames":[0,12,36],"values":[[-1,-5,2],[0,-5.1,2],[1,-5,2]],"interpolation":"SPLINE"},
  {"node":"Cam","path":"look_at","frames":[0,36],"values":[[0,0,1],[0.2,0,1]],"interpolation":"SPLINE"}
]
```

Put both entries in `tracks`. `SPLINE` uses cubic Hermite interpolation with zero endpoint velocities and interior velocity `(next position − previous position)/(next time − previous time)`. This gives C¹ position, not constant speed or exact circles. It can overshoot; use SMOOTHSTEP for stops. Both camera channels also accept LINEAR and STEP. An animated `look_at` replaces the initial orientation, sharing the rotation track slot. Aim from the sampled eye in parent space, regardless of track order. A coincident sample fails; avoid the vertical up-axis switch. Static node `look_at` alone still sets only the initial rotation. No object binding, optical focus or depth of field. Animated GLB export refuses animated aim and both cubic modes; frozen export samples them.

以上两轨放入原 `tracks`，用绝对帧或秒。`SPLINE` 首尾停稳，中间速度取前后两点位移除以时间差，速度连续但不保证匀速、正圆或不越界。要停顿用 SMOOTHSTEP。局部平移配合父级运动可跟拍；`look_at` 轨在同一父空间从采样机位瞄准动画目标点，覆盖初始朝向，与旋转轨互斥。眼点与目标重合时报错，避开垂直翻转。只有节点静态 `look_at` 时仍只定初始朝向。不自动绑定物体、不跟焦、不产生景深。GLB 动画导出不支持动态目标和两种三次曲线；定格导出可采样这些轨道。

### Event keys (source build)

Save this as `contact.bfs.json` and run `bin/bloodforge stage inspect contact.bfs.json --frame 108`. Change only the event frame to 120 and repeat: the cup is now 0.1 m above the plane at frame 108 and reaches it at 120.

```json
{
  "version": 1, "fps": 24, "duration": 6,
  "nodes": [{"name":"Cup"}],
  "events": [{"id":"cup_lands","frame":108}],
  "tracks": [{
    "node":"Cup", "path":"translation",
    "frames":[0,72,{"event":"cup_lands","offset":-1},{"event":"cup_lands","offset":0}],
    "values":[[0,0,1],[0,0,0.1],[0,0,0.1],[0,0,0]]
  }]
}
```

Each track uses either `times` (seconds) or `frames`; different tracks may use different forms. Event IDs follow the shot ID syntax and must be unique among events. Events and cuts take absolute integers only. A frame key is an absolute integer or one event ID plus a required signed integer offset. Resolved keys must strictly increase and match `values` one for one. Events, frame keys and `--frame` use `[0, duration × fps)` with a whole-frame duration. Animated GLB export refuses frame tracks; use native previews for motion or frozen GLB export for one evaluated frame.

`--frame` is project-only and exclusive with `--time`. It adds `frame`, `active_shot` and `active_camera` (ID and node name, both null without shots), `events` (ID → frame), and `world_transforms` (node name → three affine rows, implicit fourth row `[0,0,0,1]`). The first three columns include orientation and scale; the last column matches `positions`. Default inspection and `--time` retain the old report.

### Director review (source build)

Keep the clean, full-length shot-list video. `stage review` reads only a native project and a notes file; it writes one sidecar to stdout without rendering or starting an encoder. Edit the notes and repeat. Use the same scene revision and frame-zero video in your player; no video identity check or trim remapping is performed.

For a 24 fps test, save `props.bf`:

```text
box TableTop 1.66 0.9 0.125
move TableTop 0 0 -0.0625
cylinder Foot 0.132 0.044 32
```

Save `edit.bfs.json` beside it:

```json
{"version":1,"fps":24,"duration":6,"geometry":"props.bf",
 "nodes":[{"name":"Wide","camera":{},"translation":[0,-3,1],"look_at":[0,0,0]}],
 "shots":[{"id":"entry","camera":"Wide","start":0,"end":144}],
 "events":[{"id":"cup_lands","frame":108}],
 "tracks":[{"node":"Foot","path":"translation","frames":[0,108],"values":[[0,0,1],[0,0,0.022]]}]}
```

Save `notes.json`:

```json
{"version":1,"framing":{"entry":"全景"},
 "cues":[{"start":0,"end":{"event":"cup_lands","offset":0},"action":"放下杯子","check":"运动方向"},
         {"start":108,"end":144,"action":"松手","check":"杯底贴桌"}],
 "contact":{"event":"cup_lands","object":"Foot","surface":"TableTop"}}
```

```sh
bloodforge stage review edit.bfs.json --notes notes.json --format json > review.json
bloodforge stage review edit.bfs.json --notes notes.json --format srt > review.srt
bloodforge stage review edit.bfs.json --notes notes.json --format ass --debug > debug.ass
```

- Supply exactly one `framing` label per shot and contiguous, nonempty `[start,end)` cues spanning the full edit. An endpoint is an integer frame or one event plus a signed integer offset. Only the final end may equal the frame count. Use plain single-line UTF-8, no controls, angle brackets, braces or backslashes. Maximum display columns: framing 16, shot/camera/event 24 each, object/surface 32 each, action/check 72 each (256 bytes per field).
- One upright box or cylinder over a level box aligned to world X/Y. For every integer frame, transform the real vertices (including `.bf` transforms and sampled parents). `gap_m` = lowest object Z minus highest surface Z. The first fully contained XY footprint within ±1e-8 m of zero after a positive gap above tolerance is the observed landing. `passed` requires that frame to match the event, all earlier gaps to exceed tolerance and contact to hold through the end. No continuous collision test or general physics. Move **only** the second track key to 110 for `delta_frames: 2`; raise its Z to 0.023 for a miss.
- JSON v1 reports `expected_frame`, nullable `actual_frame` and `delta_frames` (actual − expected), and `frames` with zero-based scene and local clocks, shot, camera, intent, containment, signed gap and countdown (expected − frame). Debug adds the world bottom bounds centre and its displacement from the previous sample in metres (no step at frame zero). A mismatch is data, exit 0. Usage errors exit 2; invalid inputs exit 1 before stdout.
- SRT uses nearest milliseconds. ASS floors absolute boundaries to centiseconds at 1280×720. Install Noto Sans CJK SC or a suitable player fallback for Chinese. White is intent, green a measured pass from contact onward, red a failed check. No fonts are embedded.
- Limits: 4 MiB scene, 1 MiB each notes and geometry, one million mesh vertices, 512 MiB scene bytes × frames, five million (nodes + track keys + contact vertices) × frames. Existing Stage duration and fps limits apply.

## Project numeric passes (source build)

Select one pass per command. CPU is the default for all three. These exports follow `--shots`, not a camera override. For all 144 frames of Night Shift:

```sh
mkdir -p out
scene=examples/night-shift/night.bfs.json
bin/bloodforge stage video "$scene" --shots --linear-depth   --width 320 --height 180 -o out/night.bdepth
bin/bloodforge stage video "$scene" --shots --camera-normals --width 320 --height 180 -o out/night.bnormals
bin/bloodforge stage video "$scene" --shots --object-ids     --width 320 --height 180 -o out/night.bids
```

Add `--time 1 --end 3` to each for scene frames 24–71. Both endpoints are frame-aligned seconds; the end is exclusive. Each v1 file uses the binary layout below. `frames` records clip-relative `index`, zero-based scene `source_frame`, `shot` ID and `camera` name. The event clock, hierarchy, clipping, pixel centres and strict depth test are the CPU Clay preview's. All project meshes are opaque; no Blender material policy, lighting or RGB interpretation applies. Zero means background in every pass.

- `.bdepth`: positive camera −Z metres, not ray length. One project unit is one metre (`meters_per_project_unit: 1` replaces `meters_per_blender_unit`). `near_m` and `far_m` follow the selected camera.
- `.bnormals`: winding-defined unit triangle normals in camera axes (right, up, backward), not face-forwarded. Both float passes store little-endian PFM frames bottom row first.
- `.bids`: raw top-first little-endian uint32 frames. `objects` maps consecutive IDs from 1 to `.bf` mesh names in definition order, including invisible meshes. Cuts and trims preserve IDs; reordering geometry can change them.

For all three project `--shots` numeric passes, Linux source builds can also select `--backend vulkan` (discrete or integrated GPU) or `--backend vulkan-software` (Vulkan CPU device). Neither falls back. The v1 manifest and clocks are unchanged. IDs are exact integers and normals are signed geometric unit vectors for the Vulkan depth-test winner; subpixel coverage and very close depth winners can differ from CPU. See [linear depth](../docs/vulkan-clay.md#native-project-linear-depth), [camera normals](../docs/vulkan-clay.md#native-project-camera-normals) and [object IDs](../docs/vulkan-clay.md#native-project-object-ids) for device requirements and limits.

Use new output paths. The writer checks close before atomic no-clobber publication; handled errors remove staging. No FFmpeg, EGL, preview modes, workers, timings, extended work or resume. Active cameras must be rigid in world space (no inherited scale or shear). Dimensions are 32–1920 each, default 640×360. Each command is limited to 1,800 frames, 400 million output pixels and a 512 MiB complete file. Input limits: 4 MiB project, 1 MiB geometry, one million vertices, 1,024 bytes per exported label. Across selected frames: 512 MiB project bytes × frames, five million node/key samples, 30 million projected vertices and 30 million triangles (20 million per frame), 150 million raster candidates. Shorten the trim or simplify the scene if refused.

**工程数值通道**：以上三条命令分别输出《夜班》整片；各加 `--time 1 --end 3` 可取第 24–71 帧。起止秒数须对齐整帧，不含结束帧。`frames` 记录片内 `index`、从零开始的工程帧 `source_frame`、镜头 `shot` 和机位 `camera`。沿用 CPU 白模的事件时钟、层级、裁剪与深度判定，网格视为不透明。深度为相机 −Z 轴向米数（每工程单位一米），法线按三角形绕序，轴向右、上、后；两者为自底向上的小端浮点 PFM。ID 为自顶向下的小端 uint32，`objects` 按 `.bf` 定义顺序从 1 编号，切镜与裁剪不重排。各通道背景均为零。

必须用 `--shots`，每次只选一个通道。机位世界变换不得缩放或剪切；无需编码器，不混用预览、并行、计时或扩展预算选项。默认使用 CPU；Linux 源码构建的三个工程数值通道均可显式选用 `--backend vulkan` 或 `--backend vulkan-software`，不自动回退。设备要求及限制见 [Vulkan 线性深度](../docs/vulkan-clay.md#native-project-linear-depth)、[相机法线](../docs/vulkan-clay.md#native-project-camera-normals)和[物体 ID](../docs/vulkan-clay.md#native-project-object-ids)；亚像素边缘和深度极接近处可能与 CPU 不同。每轴 32–1920，默认 640×360；每次最多 1,800 帧、4 亿像素、512 MiB。工程及几何文件分别限 4 和 1 MiB，最多百万顶点，导出名称每项最多 1,024 字节。裁剪范围内工程字节数乘帧数不超过 512 MiB，节点和键采样最多 500 万，顶点投影及三角形各 3,000 万（单帧三角形最多 2,000 万），光栅候选量 1.5 亿。超限则拒绝，成功关闭才发布，不覆盖旧文件。

## Night Shift

[The project](../examples/night-shift/night.bfs.json) and [geometry](../examples/night-shift/night.bf) need no Blender files. At 24 fps the robot enters in Wide `[0,48)`, approaches the table in Medium `[48,96)` and sets the cup down in Close `[96,144)`. The [Chinese notes](../examples/night-shift/notes.json) check the bottom of `Foot` against `TableTop`. Use fresh output names from the checkout root:

```sh
mkdir -p out
scene=examples/night-shift/night.bfs.json
bin/bloodforge stage video "$scene" --shots --lit-color --backend egl --width 1280 --height 720 -o out/night.mp4
bin/bloodforge stage review "$scene" --notes examples/night-shift/notes.json --format ass > out/night.ass
ffmpeg -n -i out/night.mp4 -vf "scale=864:486,pad=1280:720:208:110:color=0x101720,ass=out/night.ass" -c:v libx264 -pix_fmt yuv420p out/review.mp4
```

The first command uses strict hardware EGL; explicitly substitute `--clay` for `--lit-color --backend egl` for a CPU preview. The overlay needs FFmpeg with libass and a CJK font. Edit notes and rerun just the last two steps. For an independent edit A change **only** Medium's `yfov_degrees` from 25 to 22.8. For B restore the original and change **only** `cup_lands.frame` from 108 to 120. The reach, cup, head and notes move together; the cuts stay fixed. The B approach already differs before the second cut because of interpolation.

**Developer replay** (Linux, Python 3 standard library, FFmpeg and FFprobe; no Python product runtime):

```sh
python3 core/tests/test_night_shift.py egl out/night-run
```

Use `clay` instead of `egl` for CPU. Choose a new directory and allow about 2 GB for raw comparisons. `base`, `tight` and `late` each contain shot MP4s, `film.mp4`, `sheet.png` (frames 0, 47, 48, 72, 95, 96, 107, 108, 109, 119, 120, 143), `review.json` and `plan.json`. The fixture test reuses shots within one run on one fixed renderer, independently of `--shot-cache`. It keeps all transforms, seconds tracks, materials, geometry bytes and settings, drops inactive optics, resolves frame keys through the first key at or beyond each shot end and hashes captured RGB and clips. No external textures. The full-render verification pass (`reference.mp4`) is separate from the edit: A renders only Medium for assembly; B renders Medium and Close. The `asset` control widens an ear and conservatively recomputes all shots. Native `stage video` itself still renders the requested interval.

**中文复跑说明**：从仓库根目录执行上述源码版命令。《夜班》为 24 fps、144 帧，切点 48 和 96。先生成硬件 EGL 净片，再单独导出字幕并叠到副本上；改字只重做后两步。烧录需要带 libass 的 FFmpeg 和中文字体。无 GPU 时显式改用 `--clay`。开发验收命令需要 Linux、Python 3 标准库、FFmpeg、FFprobe 和全新目录；保留约 2 GB 空间。A 只将中景垂直视角从 25° 收到 22.8°，仅重拍中景；B 恢复机位，只把落杯事件从 108 延至 120，插值影响中景尾部和特写。`plan.json` 标明复用与无损摘要；另做独立整片校验，不计入重拍。修改耳朵几何后全部失效。本样例的单次运行复用独立于 `--shot-cache`。

## Direct Blender file input

Use the installed `bloodforge` or substitute `bin/bloodforge` after `make`. `stage inspect`, `stage snapshot --clay` / `--color`, and `stage beauty` open 64-bit little-endian Blender 4.5 LTS (`BLENDER-v405`) and Blender 5.2 files, raw or Zstandard-compressed, read-only. The CLI also supports bounded video previews from 4.5 and 5.3; 4.5 excludes Layout and has stricter limits for aligned data passes. See [finals](#resumable-path-traced-finals-source-build) for its narrower geometry and animation limits. No GLB conversion is required. 32-bit or big-endian files and gzip are unsupported.

For a trusted Blender 4.5 scene, run `bin/bloodforge stage video scene.blend --lit-color --backend egl --extended-work --timings --width 320 --height 180 -o review.mp4` (choose even dimensions matching the saved aspect). The 4.5 EGL extended profile allows 600 million cumulative camera triangles. It samples direct action slots, camera cuts, location, scale, XYZ or quaternion rotation, boolean render visibility and perspective lens keys. Limited subsets cover rigid bone children, one relative Basis shape-key mesh, uncapped POLY end-factor animation and single-slot Workbench diffuse-color keys. Lighting is fixed, text is omitted and unsupported modifiers can fall back to the base mesh with diagnostics. The timeline must already have a camera. Preview output is not a final render.

```sh
bloodforge stage inspect /path/to/scene.blend
bloodforge stage snapshot /path/to/scene.blend --clay --width 800 -o clay.png
bloodforge stage snapshot /path/to/scene.blend --color --width 800 -o color.png
bloodforge stage beauty /path/to/scene.blend --width 800 --spp 24 -o beauty.png
bloodforge stage video /path/to/animated.blend --color --width 640 -o preview.mp4
bloodforge stage video /path/to/animated.blend --clay --backend vulkan-software --width 640 -o clay.mp4
bloodforge stage video /path/to/animated.blend --lit-color --backend egl --width 640 -o lit.mp4
bloodforge stage preflight /path/to/animated.blend --color --width 640
```

- **Inspect** returns JSON with `scope: "saved_scene_inventory"`: saved active scene and view layer, camera, resolution, current frame and frame range, and object and mesh data inventory. It does not decode geometry, evaluate animation, or open external libraries.
- **Snapshot** renders authored base geometry. On 4.5, Clay and Color use the saved scene, view layer, perspective optics and ordinary object-parent transforms; they report the frame and subframe as metadata, not as a claim of animation evaluation. The saved camera's authored pose and optics can differ from Blender's evaluated pose or optics at that frame. Unsupported geometry and non-object parenting are skipped with diagnostics; external libraries are not opened. Saved-camera `--clay` also supports the static round POLY subsets described below. `--color` uses opaque unlit base colors assigned by face; it prefers the saved Eevee or Cycles material output over `All` and checks only `All` for other engines. On 4.5, a single packed sRGB PNG/JPEG can feed Principled Base Color directly from the Image Texture Color output, with flat projection, linear filtering, repeat extension, and the mesh's saved render UV layer (unconnected Vector or direct Texture Coordinate → UV). The editor-active UV layer is not a substitute. Named UV Map nodes, transformed coordinates, external images, and unsupported bindings use the saved socket default with a material-named diagnostic. The existing 5.2 texture path is unchanged. An unsupported surface graph uses saved diffuse color (or neutral gray for an unresolved material); recognized glass/volume-only or disconnected surfaces may be omitted. Output is sRGB, not a Blender color-managed render.
  - **Experimental Vulkan Clay (Linux source builds):** CPU remains the default. For explicit `--backend vulkan` or `--backend vulkan-software`, see [build instructions and limits](../docs/vulkan-clay.md). Neither mode falls back to CPU Clay.
  - **Experimental Vulkan unlit Color (Linux source builds):** `stage snapshot FILE.blend --color --backend vulkan` or `--backend vulkan-software` uses the [optional Color graphics pipeline](../docs/vulkan-clay.md#saved-blender-unlit-color-png), with no fallback. CPU Color remains the default. This applies to stills only and does not add lighting.
- **Beauty** path-traces a saved `.blend` frame in-process on the CPU. It uses Cycles-targeted material outputs (falling back to `All`), regardless of the saved engine. It supports direct Principled base color, roughness, metallic and emission, and the direct packed base-color texture binding described above. It uses saved diffuse color for unsupported surface graphs and socket defaults for unsupported texture inputs; recognized glass, volume-only and disconnected surfaces can be omitted. No external assets or sidecars are opened. `--spp`, `--depth`, `--threads`, and `--exposure` control still rendering. There is no `--look` or `--denoise`; for a path-traced sequence of a supported 5.2 scene, use `stage finals` below, not `stage video`.
  - Lighting uses at most 256 saved lights: point, sun, and rectangular or elliptical area emitters (including square and disk), with saved transforms, RGB, energy and exposure. Spot lights are skipped. Point and sun use idealized hard shadows, and area emitters are sampled but not visible surfaces. Light shader/temperature, point radius, sun angle, narrowed area spread, and a saved no-shadow setting on 4.5 are approximated and diagnosed. No fill lights are added.
  - The scene's saved World supports flat color and direct Background shaders, including the exact clamped linear Z-direction Map Range → two-stop linear RGB ramp pattern. An `Is Camera Ray` mix may route separate supported branches to illumination and the visible background. An unsupported branch is diagnosed and black; it does not replace a supported branch. No arbitrary shader graphs, volumes, Blender view transform or general Cycles parity.
- **Stills** use the saved active perspective camera and dimensions by default. `--camera NAME` selects a different saved perspective camera. If only `--width` or `--height` is set, the other dimension follows the saved aspect ratio. Arbitrary shaders, constraints, and general animation are not evaluated. Clay, Color and Beauty share the [static mesh bevel subset](#static-mesh-bevels) below.
- **Video** requires `--clay`, `--color`, `--layout`, `--lit-color` with an explicit backend, `--linear-depth`, `--camera-normals`, or `--object-ids` (see below). All modes use saved camera-bound timeline markers for hard cuts. The earliest eligible marker supplies the opening shot; if none is eligible or camera switching is disabled, the saved active camera is used. Do not pass `--camera`. In an otherwise static scene, local, unparented, unconstrained perspective cameras may be fixed or use direct whole-frame location and XYZ Euler keys with Constant, Linear, or Bézier interpolation. The default range is the full saved timeline at the saved integer FPS. `--time` (frame-aligned) and `--end` (exclusive) are seconds relative to the saved start; dimensions must be even. See [native renderer limits](../docs/native-migration.md#native-blender-camera-video--原生-blender-摄影机视频) for details.
- **Experimental lit-color video** on Linux reuses the supported `.blend` geometry, opaque base colors and packed textures with a fixed directional light and a world-space shadow map. Static geometry needs only the initial shadow draw; a changed mesh transform updates the shadow, while a camera cut on its own does not. Blender 5.2 lit video can use one [saved Sun](../docs/native-migration.md#blender-52-saved-sun--blender-52-保存的太阳光); without one, or on Blender 4.5, it keeps the built-in preview light. It does not evaluate transparent shading, PBR, or arbitrary Blender shaders. The hardware `egl` backend requires an accessible DRM render node and a working EGL OpenGL 3.3 core pbuffer; `egl-software` explicitly selects a Mesa EGL software device for correctness checks. There is no automatic fallback in either direction. The renderer, API versions and render node (if any) are printed to stderr. `--timings` separates EGL initialization, upload/initial shadow preparation, per-frame updates and draw/readback, and encoder stages. CPU modes do not load EGL. Lit previews are video-only.

Check hardware EGL on the target machine. Timings from a different driver, scene or device do not establish performance for a new shot.

**Vulkan lit Color (Linux source build).** `stage video FILE.blend --lit-color --backend vulkan|vulkan-software` accepts a narrower Blender 5.2 slice: static opaque base meshes, the saved perspective camera timeline, and one eligible [saved Sun](../docs/native-migration.md#blender-52-saved-sun--blender-52-保存的太阳光) or the built-in world-space preview light. Supported packed sRGB PNG/JPEG base-color textures use the saved render corner UVs. Other render-visible lights, mesh motion, curves, modifiers and unsupported texture graphs are refused. Neither explicit backend falls back. See [admission, limits and verification](../docs/vulkan-clay.md#saved-blender-lit-color-mp4-first-slice).

**Vulkan 光照彩色（Linux 源码构建）。** 仅支持 Blender 5.2 的静态不透明基础网格、保存的透视相机时间线，以及一个符合 EGL 规则的静态太阳光或内置预览光源，两者都使用世界空间阴影。受支持的内嵌 sRGB PNG/JPEG 基色贴图使用保存的渲染用面角 UV。不支持其他可见灯光、网格动画、曲线、修改器或其他贴图材质图；显式后端均不回退。

**Blender 5.2 LTS mesh motion.** CPU `stage video --clay` and `--color`, and Linux `stage video --lit-color --backend egl` (or `egl-software`), sample saved `location` keys on render-visible, local, unparented meshes without modifiers or constraints. Each animated mesh needs one direct action with one slot, one layer and an unshifted, unbounded keyframe strip. Integer-frame Constant, Linear and Bézier keys are supported; unkeyed axes and the saved static rotation, scale and delta transforms are preserved. Mesh motion follows the saved frames through camera cuts and trims; lit Color also updates the mesh shadow. Clay keeps its neutral shading. Other mesh animation, including rotation, scale and visibility keys, drivers and NLA, is rejected without publishing. The same subset is checked by `stage preflight` for each supported preview mode. The three aligned CPU data passes also sample these keys, while keeping their base-mesh and first-opaque rules. Layout still rejects these keys, and `stage preflight` does not accept data-pass modes.

**Blender 5.2 LTS 网格位移动画。** CPU `stage video --clay`、`--color` 和 Linux `stage video --lit-color --backend egl`（或 `egl-software`）均可读取本地、渲染可见、无父级、修改器或约束的网格位置关键帧。每个动画网格须使用一个直接动作，且仅有一个槽、一层及一段无时间偏移、无范围限制的关键帧条带。支持整数帧的常量、线性和贝塞尔插值；保留未设关键帧的轴，以及保存的静态旋转、缩放和增量变换。硬切和截取片段时，网格位置跟随保存帧；光照彩色也会更新网格阴影，白模沿用中性着色。旋转、缩放或可见性动画、驱动器和 NLA 等不受支持，遇到时明确拒绝且不出片。`stage preflight` 会按所选支持的预览模式检查同一子集。三个 CPU 对齐数据通道也读取这些关键帧，仍只支持基础网格，并沿用首个不透明表面的规则。安全框仍拒绝这些关键帧，`stage preflight` 不接受数据通道模式。

**Static round POLY curves.**

`snapshot --clay` with a saved perspective camera reads local, unparented legacy Blender 3D Curve objects with POLY splines. On **Blender 4.5 LTS**, raw and Zstandard saves must have open splines with no caps. **Blender 5.2** continues to support closed or capped-open splines instead. Both profiles require a positive full round bevel (resolution 0–32), unsmoothed Minimum twist, unit point radii and zero tilt. Modifiers, constraints, animation or drivers, custom bevel objects or profiles, trim, taper, extrusion, offset, and coincident points or undefined tangents are outside the subset.

Side quads use Blender's local-space diagonal rule. Their triangles share Clay clipping, depth and still work limits with meshes. In Clay stills, unsupported curves, including local objects with linked Curve data, are skipped with an object name and reason; external libraries are never opened. Malformed curve data or exceeded limits fail without publishing. This still support does not apply to `--fixed-camera`, Color, or Beauty.

For Blender 5.2 MP4 only, `--clay`, `--color`, and `--lit-color` also accept the local static round 3D POLY profile above (capped open or cyclic), with saved per-spline material indices, including data slots and object overrides. Clay applies the same coverage policy as for meshes; Color and lit Color use the mesh preview's saved-engine base-color and fallback policy. Textured curve materials requiring generated UVs and animated curve materials in either Color mode are rejected. The authored local transform is applied; parenting, tracking, modifiers, constraints, animation, shape keys, instances, and simulations are not evaluated. Unsupported render-visible curves fail the job rather than being dropped. In these same preview modes, a saved nonplanar mesh quad rejected by the projected polygon tessellator uses Blender's local quad diagonal when noncoplanarity is numerically resolved; this does not add a fallback for larger faces or planar self-intersections. Generated geometry is tessellated once and counts toward the existing preparation, cache, and clip budgets. No support is added to `--layout`, aligned data passes or finals. For previews using this curve or mesh Bevel profile, when the requested interval samples only one fixed camera, the renderer draws once and encodes that same RGB at every saved timestamp. Geometry work is charged for the draw; the full frame-count, output-pixel, and encoder limits still apply. Animated cameras and cuts between distinct cameras keep the per-frame path. EGL uses the same preview light (including the saved Sun subset), not Blender’s lighting engine or shading.

使用保存的透视相机时，Blender 4.5 LTS 的白模静帧支持本地、无父级的开放无端盖 3D POLY 曲线（未压缩或 Zstandard）；Blender 5.2 仍支持闭环或有端盖的开放曲线。两者都要求默认全圆倒角、单位点半径、零倾斜，不求值修改器、约束或动画。超出范围的曲线会报告原因并跳过；数据损坏或超过工作量上限则不输出。固定相机、彩色和 Beauty 静帧不支持此功能。

Blender 5.2 的 `--clay`、`--color` 和 `--lit-color` MP4 预览另支持上述闭环或有端盖的开放圆截面 3D POLY 曲线。按每条样条保存的材质索引取槽，支持曲线数据槽和物体覆盖槽；白模沿用网格的表面取舍规则，两种彩色模式沿用网格的基础颜色和回退规则，但拒绝需要生成 UV 的曲线贴图材质以及带动画或驱动器的曲线材质。使用物体保存的局部变换，不求值父级、跟踪、修改器、约束或动画。不支持的渲染可见曲线会使任务失败，不会静默跳过。生成的几何只三角化一次，计入现有准备、缓存和绘制预算。使用此曲线或下述网格 Bevel 子集时，若选定区间只采样同一台固定相机，则只绘制、计费一次，仍按全部保存时间戳逐帧编码，帧数、总输出像素和编码限制不变；动画相机或切换不同相机时仍逐帧绘制。EGL 使用同一预览光源（包括符合条件的保存太阳光），不求值 Blender 光照引擎或着色。`--layout`、对齐数据通道和终稿不支持此扩展。

For CPU `.blend` video (`--clay`, `--color`, or `--layout`), `--cpu-frame-workers 2` allows up to two in-flight frames; the default is `1`. The default job budget cannot reserve two full per-frame raster budgets, so pairing is useful with `--extended-work` on trusted local clips. The worker option itself does not change any work limit or render setting. A final unpaired frame or a frame without enough remaining budget to reserve a pair runs serially. Frames are encoded in timeline order. With `--timings`, `raster_pair` measures both frames together at the first frame's index; `raster` measures one serial frame. These stages exclude the `--layout` overlay. The worker option does not apply to EGL.

### Blender video preflight (source builds)

Use `stage preflight FILE.blend` with `--clay` (CPU by default, or explicit `--backend vulkan|vulkan-software`), `--color`, or `--lit-color` with explicit `egl`, `egl-software`, `vulkan`, or `vulkan-software` to check **scene admission** before starting a preview. Pass the same `--time`, `--end`, and dimensions you plan to render. These select the same saved camera(s), clip interval, and resolution as `stage video`, including its refusal of `--camera`. `--extended-work` and the applicable `--cpu-frame-workers` are accepted as in video. There is no `-o`, `--timings`, Layout, data pass, project file, or finals preflight. `stage inspect` is still an inventory and its JSON is unchanged.

Preflight reads and decompresses the `.blend` and runs the selected mode's native saved-scene checks: timing and frame/pixel limits, camera cuts and supported animation in the selected interval, visible object and material admission, and CPU-side geometry preparation (including mesh/curve conversion, supported modifiers, tessellation, and applicable packed-material decoding). It can do substantial CPU work. It reports the **first confirmed blocker**. Existing warnings about supported fallbacks or omissions can appear on stderr without causing a refusal.

This command creates no destination, renders no frames, opens no graphics context or device, and starts no encoder. Admission does **not** check graphics staging/upload limits, draw-time work limits, hardware/driver availability, FFmpeg/libx264, output publication, or whether the picture matches Blender. Normal rendering can still fail at those later stages or show approximations and omissions. Admission does not imply that the requested EGL or Vulkan backend is usable on the current machine.

Stdout is one JSON object followed by a newline on admission (exit **0**) or an input/scene refusal (exit **1**):

| Field | Meaning |
| --- | --- |
| `schema_version` | `1` |
| `mode`, `backend` | `clay`, `color`, or `lit-color`; `cpu`, `egl`, `egl-software`, `vulkan`, or `vulkan-software` |
| `admitted` | Boolean scene admission result |
| `diagnostic` | Human-readable reason for refusal, or `null`; do not match on its exact wording |
| `context` | `null` or an object with `object`, `action`, `modifier` (each a saved name or `null` if unknown); control characters in names are displayed as escape sequences |
| `clip` | On admission: `first_frame`, `last_frame` (inclusive saved frame numbers), `frames`, `fps`, `width`, `height`, `cameras` (distinct selected cameras). On refusal: `null` |

Usage errors exit **2**, with a diagnostic on stderr and no JSON. A failure to write stdout exits **1** without a complete report.

Read-only smoke tests with checked-in public fixtures (expected exit 0, then 1; neither needs Blender, FFmpeg, or EGL):

```sh
env -i PATH=/nonexistent bin/bloodforge stage preflight core/tests/fixtures/video-folded-quad.blend --color --width 160 --height 96
env -i PATH=/nonexistent bin/bloodforge stage preflight core/tests/fixtures/video-bevel-unsupported.blend --lit-color --backend egl
```

To repeat the generated 5.2 raw/Zstandard suite, set `BLENDER52_LTS` to Blender 5.2.6 and run the following from the checkout after `make`. With FFmpeg and ffprobe it compares CPU admissions with real video; `BLOODFORGE_TEST_EGL=1` also runs the positive lit cases through software EGL on Linux. On Linux with `strace`, the suite checks that lit preflight opens no EGL/GL libraries or devices and starts no child processes.

```sh
BLOODFORGE_CORE="$PWD/bin/bloodforge" PYTHONPATH=core/tests python3 -m unittest -v test_blend_video_preflight test_blender52_clay
```

### Static mesh bevels

Stills can apply one render-enabled Bevel modifier to a local static mesh, in mesh-local space before the saved object transform. The subset is **Edges**, **Offset**, **Angle**, **Superellipse**, overlap clamp on, exactly 2, 3, or 5 segments, loop slide on, sharp miters, and adjacent intersections. It uses the saved width, angle, and profile (0.05–0.95). It preserves the base face slots and applies the modifier's material override or uses the adjacent face slots for the new surfaces. Generated UVs continue the local source-face UV charts; a single-valued render UV is preserved on every generated corner. Boundary and non-manifold edges are not selected, and meshes with disconnected face fans at a vertex fall back to the base mesh. The clamp uses adjacent face edges, not a global collision solver, and complex junctions use native surface patches, not exact Blender tessellation.

Unsupported configurations and geometry-changing stacks fall back to the authored base mesh with an object-named diagnostic. Disabled modifiers are not evaluated. Downstream Weighted Normal and Bevel's Harden Normals do not prevent geometry preparation and are reported as unevaluated; normals still come from rendered triangles. Generated geometry counts toward the still limits. Blender 5.2 Clay, Color and lit Color video also apply that Bevel profile with exactly three segments, including its material/UV assignments. Unsupported render-enabled profiles, stacks or topology fail video rather than reverting to the base mesh. Downstream Weighted Normal and Harden Normals are reported as unevaluated. `--layout`, aligned data passes and finals do not apply Bevel.

静帧白模、彩色和 Beauty 共用上述本地静态网格倒角子集，仅支持 2、3 或 5 段，使用保存的宽度、角度、轮廓及材质槽。不支持的配置或修改器堆栈会报告对象名并使用基础网格。Blender 5.2 的白模、彩色和 EGL 光照彩色视频也支持此子集，但只接受恰好三段的 Bevel，并保留生成表面的材质槽和 UV；渲染启用的倒角配置、修改器堆栈或拓扑不受支持时直接报错，不回退到基础网格。后续的加权法线修改器和 Bevel 的硬化法线均不求值，会明确报告。`--layout`、对齐数据通道和终稿不应用 Bevel。

## Project finals (source build)

CPU remains the default. The separate [experimental Linux Vulkan finals module](../docs/vulkan-finals.md) supports bounded, resumable `.bfs.json --shots` sequences of up to 64 selected frames with opaque untextured solids and at most one authored point light without `range`. Point lights use hard ray shadows. Only Mesa llvmpipe software Vulkan has been verified; this does not establish hardware or release-package support. The example below uses CPU.

Use a new job directory for each edit. This Night Shift example traces 144 square-pixel frames at 24 fps without Blender, EGL or FFmpeg. Four samples per pixel show the motion but can look noisy.

```sh
mkdir -p out
scene=examples/night-shift/night.bfs.json
bin/bloodforge stage finals "$scene" --shots --width 320 --height 180 --spp 4 --depth 2 --threads 4 --probe
bin/bloodforge stage finals "$scene" --shots --width 320 --height 180 --spp 4 --depth 2 --threads 4 -o out/night-job
# Only after the previous writer has stopped:
bin/bloodforge stage finals "$scene" --shots --width 320 --height 180 --spp 4 --depth 2 --threads 4 --resume -o out/night-job
```

- `--shots` is mandatory. As in project video, `--time 1 --end 3` selects scene frames 24–71, cutting at 48. Both seconds must land on frames. `bfSavedFrame` is the zero-based scene frame; `bfClipIndex` starts at zero for each trim. Compare scanlines rather than headers across trims. No camera or FPS overrides. CPU is the default; see the optional CUDA build below.
- Each frame uses the selected perspective camera and the same event keys, STEP/LINEAR tracks, rotations and parent transforms as preview. Active camera bases must be rigid and right-handed, including parents. Meshes can rotate, translate and scale together. The CPU tracer receives world-space triangles, including each mesh's `.bf` transform, and builds a fresh BVH per frame. Empty geometry and triangles that collapse at tracer precision are errors.
- Named opaque materials take linear `base_color` (default white, alpha must be 1), `roughness` (default 0.7, tracer floor 0.045) and `metallic` (default 0). Unbound meshes use their own `.bf` color. For CPU and CUDA, declare `"textures":{"elm":"grain.png"}`, set `"texture":"elm"` on the material and `"uv_axes":"xy"` (or `xz`, `yz`) on its mesh node. As in EGL, project after `.bf` transforms but before animation. PNG/JPEG RGB8 is treated as sRGB (ignore alpha and profiles), decoded to linear before repeating bilinear filtering, then multiplied by the linear base. No normal or scalar maps. Decode every declaration once under the existing finals limits (256 images, 32 MiB each, 128 MiB packed total, 32 Mi texels retained); errors stop before job access. Policies `cpu-stage-texture-1` and `cuda-stage-texture-1` append each exact file digest in sorted texture-name order to the source hash input. Keep all images unchanged for resume. Default studio illumination remains constant linear white even with lamps off; camera misses return linear RGB `(0.025, 0.035, 0.05)` before exposure. This is not the EGL preview look.
- CPU and CUDA accept at most one `point` without `range` and one `directional`, with hard ray shadows by default. Reject spots, cone angles and extra lights even at zero intensity. Use absolute `frames` or event offsets for light tracks. Sample world transforms and linear color × intensity per frame. Point intensity falls as 1/d² from the transformed origin; directional emission follows transformed local −Z without attenuation. Light position and RGB (after multiplying point RGB by π for the native emitter interface) must fit ±1e13. Without `finals_look`, jobs with lights use `cpu-stage-lamps-1` or `cuda-stage-lamps-1`; CUDA requires a rebuilt module exporting `bf_cuda_lamps_v1`. Unlit jobs retain the original renderer ID and can resume with the original module.
- Width and height are 32–1920 each (default 640×360, missing side follows 16:9, odd sizes allowed). Defaults are 32 spp, depth 8 and automatic workers; use 1–2048 spp, depth 2–32 and 1–64 explicit workers. Reduce settings or trim if rejected. Limits: 4 MiB project, 1 MiB geometry, 1 million vertices, 32,768 meshes and 4 million triangles. At most 1,800 frames, 400 million sequence pixels, 1 billion `pixels × spp × depth` across the clip and 512 MiB estimated EXR storage. Multiply the selected frame count by nodes, track keys and JSON bytes respectively: limits are 1 million, 5 million and 512 MiB. `2 × triangles × frames` must not exceed 30 million, counting both admission and rendering.
- Before opening any job or lock, the renderer prepares **every** selected camera, surface and BVH. `--probe` writes only timing JSON to stdout: `width`, `height`, `fps`, `frames`, `prepare_ns` (includes all-frame admission), `probes` (unique first, lower-middle and last, with `index`, `saved_frame`, `trace_ns` including rebuild) and `estimated_trace_ns` (integer mean × frames, excluding preparation and publication). A later I/O or resource failure remains possible. Exit 2 indicates usage errors, 1 preparation/render/I/O failure, 0 success.
- [EXR and checkpoint](#exr-and-checkpoint) rules below apply. Renderer `cpu-stage-affine-solid-1` binds the fixed studio look and shot policy. `source-blake3` hashes the ASCII tag `bloodforge-stage-finals-v1` followed by the two raw 32-byte BLAKE3 digests of the exact JSON and `.bf` buffers, in that order. Even whitespace changes invalidate resume. Thread count does not affect job identity. Only missing frames are retraced.

**工程终稿**：上例按《夜班》镜头表输出 144 帧线性 EXR，4 spp 可能有噪点。必选 `--shots`；可加 `--time 1 --end 3` 取全局第 24–71 帧，48 帧切镜。`bfSavedFrame` 是从零开始的工程帧，`bfClipIndex` 为片内帧。沿用事件和父子层级动画，逐帧烘焙位移、旋转和缩放，重建 CPU 加速结构。活动透视机位须为右手刚性变换。支持不透明材质，拒绝空几何和退化三角形。CPU/CUDA 均可在 `textures` 声明 PNG/JPEG，在材质以 `texture` 引用，节点指定 `uv_axes`（xy/xz/yz）。按 sRGB 转线性后双线性重复采样，再乘线性基色；忽略图片透明度及色彩配置。粗糙度与金属度仍用标量。续跑绑定全部声明图片的原始字节。固定白色环境光，背景为线性 RGB `(0.025, 0.035, 0.05)`，不与 EGL 预览比色。

CPU 和 CUDA 可叠加一个无 `range` 的点光和一个方向光，默认投射硬阴影。聚光灯、锥角参数及额外的灯即使强度为零也会拒绝。灯轨建议用绝对帧或事件偏移。逐帧按世界变换、线性灯色乘灯强计算；点光从灯原点按距离平方反比衰减，方向光沿局部 −Z 发射。关灯不会关掉默认白色环境光。灯位置及 RGB（点光按接口约定先乘 π）绝对值不超过 1e13。带灯作业使用新标识，须重建 CUDA 模块；无灯旧作业可沿用原模块续跑。

**Optional project-wide finals look / 可选全工程终稿参数** — add this root member to a `stage finals --shots` copy only; other project commands reject it. Omit it for legacy job identity. With it, use `cpu-stage-look-1` / `cuda-stage-look-1` and a new output directory.

```json
"finals_look": {"environment_color":[0.28,0.53,1],"environment_strength":0.106,"exposure_ev":-0.35,"disk_radius":0.135}
```

Linear indirect environment = RGB [0,1] (default white) × strength [0,1000000] (default 1); primary misses keep the separate background. Exposure compensation [-16,16] (default 0) multiplies **all** radiance by 2^EV before float EXR, with no clipping, tone curve or gamma. Use 0 for unexposed values. Radius 0 (default) keeps the point. A world radius [0.0001,1000] replaces it with a one-sided disk emitting along transformed local −Z, normalized for equal far-field axial intensity, not equal off-axis brightness. Directional shadows remain hard. CUDA disk jobs require `bf_cuda_disk_v1`.

仅在终稿副本根部填写，其他工程命令拒绝此字段。环境色强只改间接照明，不替换相机背景；曝光补偿作用于全部线性值，+1 档翻倍，0 档保留原辐亮度。EXR 不做显示映射。正半径将唯一点灯改成沿局部 −Z 的单面圆盘，按世界单位控制半影，离轴亮度也会改变；方向光仍为硬影。参数不随帧变化。

探测、渲染和续跑均在访问作业目录与锁前检查所有选定帧。`--probe` 只对首、中（偶数取靠前者）、末帧实际追踪估时，不写文件。超过上述限制请缩短区间或降低设置。用 `-o` 指定新目录；中断后待原进程退出，再用相同程序、参数、目录加 `--resume`。工程 JSON 和 `.bf` 的原始字节均须保持不变。已完成帧会先校验，损坏或不匹配时拒绝续跑，绝不覆盖。

## Experimental single-GPU project finals / 单卡工程终稿实验

Linux x86_64 only. Use the [prebuilt module](../pages/cli.en.md#install-the-release) or build it as follows. CPU remains the default (`--backend cpu`); it needs neither the module nor CUDA. With an SM 8.9 GPU, NVCC (tested with CUDA 13), NVML development files, `strip`, driver and matching shared CUDA runtime:

```sh
make cuda NVCC=nvcc
# Set GPU to the full UUID of one authorized idle card from nvidia-smi -L.
export CUDA_VISIBLE_DEVICES="${GPU:?set GPU to GPU-xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx}"
bin/bloodforge stage finals examples/night-shift/night.bfs.json --shots \
  --backend cuda --device "$GPU" --time 4.25 --end 4.75 \
  --width 320 --height 180 --spp 8 --depth 3 -o night-cuda
```

Keep the trusted `bloodforge-cuda-v1.so` beside the real executable. No `--threads`, automatic selection, fallback or `.blend` on this path. Textures require `bf_cuda_texture_v1` in the module. The project light limits above apply. `--probe` uses the same device. Admission checks NVML utilization and compute processes before context creation, not an exclusive reservation. Use a dedicated card. CPU still prepares each pose and BVH. The CUDA kernel traces the shared studio model with a 640 MiB explicit frame-buffer allocation limit (excludes context and kernel overhead). Counts on stderr are closest-hit queries, excluding final escape tests. This is not a quality or performance claim. Resume with the same options plus `--resume`; the renderer binds host policy revision, device UUID, exact module BLAKE3 and driver/runtime signature. A changed build may require a new job. Rebuild the module whenever changing shared headers. Opt-in geometry check: set `BLOODFORGE_TEST_CUDA_UUID` to the reserved UUID for `make test` after `make cuda`.

仅限 Linux x86_64、SM 8.9，依赖 CUDA 13 共享运行库、NVML 和驱动。可使用[预编译模块](../pages/index.md#手动安装发布版)或按上例自行构建。先确认获准空闲卡，把完整 UUID 同时传给 `CUDA_VISIBLE_DEVICES` 和 `--device`。利用率与计算进程检查不等于独占锁。可信模块和程序放在一起。CPU 默认不变；显式 CUDA 不接受 `--threads`、不降级。仅工程镜头表、不透明纯色或基色贴图（模块需导出 `bf_cuda_texture_v1`）、环境及上述点光和方向光，CPU 逐帧构建几何和 BVH，GPU 追踪。使用 `--probe` 也会实际用卡。续跑加 `--resume`，绑定版本、设备、模块字节与驱动/运行库，不跨后端复用。此实验不代表终稿画质达标。

## Resumable path-traced finals (source build)

For `.blend` input, use the saved timeline rather than `--shots`:

```sh
mkdir -p out
scene=core/tests/fixtures/camera-cuts-three-shot.blend
bin/bloodforge stage finals "$scene" --time .5 --end 2.25 --spp 32 --depth 4 --probe
bin/bloodforge stage finals "$scene" --time .5 --end 2.25 --spp 32 --depth 4 -o out/finals
# After interruption, same input and settings, same directory:
bin/bloodforge stage finals "$scene" --time .5 --end 2.25 --spp 32 --depth 4 --resume -o out/finals
```

`finals` reuses the CPU still path tracer, materials, packed textures, light and World approximations. It traces the saved `.blend` camera timeline: the same marker cuts, fixed cameras and supported direct whole-frame location/XYZ Euler animation as `stage video`. The example selects saved frames 23–29 at 4 fps, including the cuts at 24 and 29. `--time` must align with a saved frame and `--end` is exclusive; seconds are relative to the saved start. Omit both for the saved range. Omit dimensions to use saved ones, or specify `--width` and/or `--height` (an omitted dimension follows the saved aspect; odd dimensions are allowed). Defaults: 32 samples per pixel, path depth 8, and automatic bounded row workers (`--threads 1..64` to override). No `--camera`, exposure, look, denoising, motion blur, MP4, or EGL options.

Use local, unparented base meshes and static materials, World and unparented lights. For Blender 5.2 raw and Zstandard saves, finals also accept the [same direct mesh `location` keys as preview](#direct-blender-file-input) on render-visible meshes: one direct Action, slot, layer and unshifted keyframe strip, with whole-frame Constant, Linear or Bézier keys. The saved static rotation, scale, delta transforms and unkeyed axes stay in effect. Finals keep the existing still-renderer geometry, material, light and World policies; preview-only tessellation, materials or modifiers are not enabled. Linked IDs, other mesh animation, scene animation, background scenes, instances, modifiers, constraints, simulations, shape keys, and unsupported camera animation/optics are outside scope. The same still-renderer approximations apply: no evaluated Blender depsgraph, general shader/refraction support, Blender color management or Cycles parity.

Blender 4.5 LTS raw and Zstandard saves can use supported perspective camera position, rotation, focal-length animation and hard cuts. Local, unparented base meshes in render-enabled collections can use direct whole-frame `location` and constant boolean `hide_render` keys, alone or together. The Action must bind the Object's saved slot and channel bag and use the same direct strip and supported interpolation rules. An accompanying `hide_viewport` lane is ignored. Render-hidden meshes are absent from primary, bounce and shadow rays for that frame; an object track cannot enable a render-disabled collection. Mesh rotation and scale keys remain unsupported. Finals reject shear on the camera active for a selected frame. / Blender 4.5 LTS 未压缩或 Zstandard 保存文件支持受支持的透视摄影机位置、旋转、焦距与硬切。渲染已启用的集合中，本地、无父级基础网格可单独或同时使用直接整帧 `location` 及常量布尔 `hide_render` 关键帧。Action 必须匹配对象保存的槽与通道包，并满足相同的直接条带及插值限制；伴随的 `hide_viewport` 通道不参与渲染。渲染隐藏的网格当帧不参与主射线、反弹射线或阴影求交；对象关键帧不能解除集合的禁渲染。仍不支持网格旋转、缩放关键帧；若选定帧的活动摄影机发生剪切变形，终稿也会拒绝。

Jobs with mesh tracks submit geometry and prepare materials once, then refit the CPU acceleration structure at each needed frame. The full selected span is limited to 65,536 mesh frame samples, 4 million mesh animation keys and 30 million `submitted triangles × selected frames` (including stationary and hidden triangles). Resume and probe use the same limits as a fresh render. The sequence is also bounded by the native input, geometry and timeline limits and by 16 million pixels per frame, 1 billion aggregate `frames × width × height × spp × depth`, and a conservative 512 MiB EXR size cap (including headers). Shorten the trim or lower settings if rejected. Packed PNG/JPEG preparation has a job-wide cap of 256 decode attempts, 128 MiB packed input, and 128 Mi pixel-work units (including JPEG entropy scans). Exceeding that cap or encountering a decoder allocation failure aborts preparation before publishing anything; unsupported textures still use the existing base-color fallback.

Blender 5.2 原始和 Zstandard 文件的终稿支持与预览相同的直接网格 `location` 关键帧，只限本地、渲染可见、无父级、修改器或约束的基础网格。保留静态旋转、缩放、增量变换和未打关键帧的轴；不引入预览专用的几何或材质能力。运动作业按选定帧更新 CPU 加速结构，最多允许 65,536 个网格姿态样本、400 万个位移关键帧和 3,000 万 `提交的三角形数 × 选定帧数`（含静态三角形）。探测和续跑也按完整选定区间检查这些限制。运动作业使用 `cpu-bvh-4`，静态网格作业仍用 `cpu-bvh-2`；EXR 格式不变，续跑不会混合不同版本的帧。

Finals validate the active camera's native numeric limits at every selected frame before creating output or opening a resume checkpoint. `--probe` applies the same checks, then traces only the unique first, lower-middle and last selected frames at the requested settings. It prints one JSON object with dimensions, saved FPS, frame count, `prepare_ns`, `probes` (`index`, `saved_frame`, `trace_ns`) and `estimated_trace_ns` (integer mean of measured trace times × frame count). It creates no files and cannot be combined with `-o` or `--resume`. Preparation includes load, scene translation, camera sampling and validation, and initial BVH construction; trace samples include any BVH refit and scanline-buffer fill. The extrapolation excludes preparation, exact-source/checkpoint hashing, disk publication and encoding; scene pose, camera and system load can make it inaccurate.

### EXR and checkpoint

- Output is an ordered sequence `frame-000000.exr`, `frame-000001.exr`, … at `index/fps`. Each is a single-part uncompressed OpenEXR v2 scanline image: `R/G/B` float32, upper-left origin, saved pixel aspect (1 for projects), linear Rec.709/sRGB primaries (D65), no alpha or display mapping. Values above 1 are retained. `bfClipIndex` and `bfSavedFrame` are integer attributes; `bfJob` and `bfRowsBlake3` are lowercase hex string attributes. Use a separate color-managed encode for a review MP4; no external process, Python or Blender is required for EXR rendering.
- `-o` names a new directory (its parent must exist; omit any trailing separator). `job.txt` is a canonical record of the input digest (exact `.blend` bytes before decoding or both project inputs as described above), effective dimensions, saved FPS, first selected saved frame and frame count, spp, depth, and explicit checkpoint/renderer/EXR revisions. Blender 4.5 uses `cpu-bvh-45-visibility-1` for mesh visibility tracks, `cpu-bvh-45-location-1` for translation-only mesh tracks and `cpu-bvh-45-camera-1` for static meshes. If Blender's float32 `scale × delta_scale` rounding changes the coefficient of a translating mesh, the job instead uses `cpu-bvh-45-visibility-2` or `cpu-bvh-45-location-2` so a resume cannot mix frames made with different coefficients. / Blender 4.5 位移网格的 `scale × delta_scale` 按 Blender 的 float32 舍入；若系数因此变化，带显隐轨道的作业用 `cpu-bvh-45-visibility-2`，否则用 `cpu-bvh-45-location-2`，避免续跑混用不同系数生成的帧。 Blender 5.2 retains `cpu-bvh-4` for sampled mesh motion and `cpu-bvh-2` for static meshes. The checkpoint and EXR format revisions did not change. The job ID is BLAKE3 of the record bytes. Equivalent settings selecting the same output share an ID; path names and thread scheduling are not part of it. Resume with the same binary and host for deterministic results; cross-build/platform byte parity is not promised.
- `--resume` requires a matching existing `job.txt`, then checks every expected existing EXR for exact length, header, job/frame tags, offset table and BLAKE3 of the scanline records. Invalid, partial or foreign destinations are reported, never overwritten; move the conflicting file aside manually after inspection before trying again. Only absent frames are rendered. A file outside the expected names is not a completion record. Successful jobs print the output-directory path to stdout; failures leave stdout empty and report diagnostics on stderr.
- A nonblocking OS lock on the persistent `.job.txt.lock` serializes writers. Do not delete it or modify the job directory while rendering. Each frame (and the checkpoint) is published only after the private sibling staging file has fully written and closed, using a hard link that never replaces a destination. Use a local filesystem with hard links and advisory locks and a user-controlled parent directory. A process kill can leave hidden `.blood-tmp-*` staging files; they are ignored by resume and can be removed when no writer is active. If killed before checkpoint publication, start in a fresh directory. This is process-interruption recovery, not an adversarial integrity or power-loss durability guarantee.

## Aligned linear depth (source build)

```sh
mkdir -p out
bin/bloodforge stage video core/tests/fixtures/camera-cuts-three-shot.blend \
  --linear-depth --time .5 --end 2.25 -o out/cuts.bdepth
bin/bloodforge stage video core/tests/fixtures/camera-cuts-three-shot.blend \
  --clay --time .5 --end 2.25 -o out/cuts-clay.mp4
```

`--linear-depth` writes a single `.bdepth` file without FFmpeg. CPU is the default. It shares the saved camera clock, cuts, clipping and resolution settings with clay video, but uses the narrower base-mesh admission and [data-pass surface policy](#data-pass-surface-policy) below. On Linux source builds, `--backend vulkan` requests an eligible hardware GPU and `--backend vulkan-software` requests a Vulkan CPU device. There is no fallback or `auto`. These backends preserve the clock, admission and v1 file format, but subpixel coverage and near-tie winners may differ from CPU. See [Vulkan Blender linear depth](../docs/vulkan-clay.md#native-blender-linear-depth) for build and device limits. For project input use `--shots` as above. Stills, EGL, simultaneous preview modes, `--cpu-frame-workers`, `--extended-work`, and `--timings` are not supported for this pass.

**Blender 线性深度**默认用 CPU。Linux 源码构建可显式用 `--backend vulkan` 选择符合条件的实体 GPU，或用 `--backend vulkan-software` 选择 Vulkan 软件设备；不自动回退，也没有 `auto`。两者沿用已保存机位、切镜、裁剪、基础网格与首个不透明表面的规则，以及下述 `.bdepth` v1 格式。Vulkan 不调用 FFmpeg，也不在 CPU 上判定逐像素可见性；亚像素边缘与极近深度的胜出面可能和 CPU 不同。参见 [构建与设备限制](../docs/vulkan-clay.md#native-blender-linear-depth)。Blender 法线仍仅支持 CPU。

Depth is **positive forward distance along camera local −Z, in metres**, not radial distance or normalized device depth. It is computed from the winning raster sample (`near/Z`) before any interpretation of RGB. `None` scene units use the convention 1 Blender unit = 1 m; Metric and Imperial use the saved Blender `scale_length` in metres per Blender unit. A pixel with no surviving surface is exactly positive `0.0` (all-zero bits). Positive samples are rounded to IEEE-754 binary32 and stored losslessly; a positive sample that would round to zero or infinity is an error.

### `.bdepth` v1 file format

1. Eight ASCII bytes `BFDEPTH\n`, then a four-byte unsigned little-endian JSON byte count.
2. Exactly that many bytes of UTF-8 JSON. The manifest contains `format: "bloodforge-linear-depth-v1"`, `width`, `height`, integer `fps`, `units: "m"`, `axis: "camera_-Z"`, `background: 0`, `meters_per_blender_unit`, and `frame_bytes` (complete byte length of each PFM). Its `frames` array is in file order. Each row contains the zero-based clip `index`, signed saved Blender `source_frame`, `camera` object name, and `near_m` and `far_m` clip distances. Clip-relative playback time is `index / fps`.
3. One standard single-channel PFM per manifest frame, back-to-back with no separators or trailer. Each starts with ASCII `Pf\nWIDTH HEIGHT\n-1.0\n`, then exactly `width × height` little-endian binary32 samples. Rows are bottom to top and columns left to right; the cell for top-left-origin raster pixel `(x,y)` samples `(x+0.5,y+0.5)` and lives at PFM row `height-1-y`. An independent reader can extract PFM `i` by copying `frame_bytes` bytes from offset `12 + json_byte_count + i * frame_bytes`.

The usual native `.blend` video caps still apply: 256 MiB input and decoded size, even sides at most 8,192 each, 16 Mi pixels per frame, and at most 1,800 frames and 400 million total frame pixels. Each data file is capped at 512 MiB. The three aligned data passes share the 65,536 mesh-pose sampling limit for supported mesh keys. Clip-wide work limits are 30 million vertex projections, 30 million triangles and 150 million raster candidates; the separate per-frame triangle limit is 20 million before clipping. Vulkan has the additional per-frame upload and numeric limits linked above. The renderer writes one frame at a time into a sibling staging file, then publishes the completed file atomically without replacing an existing destination. Reported render or write errors do not publish partial data. There is no resume or crash-durability guarantee; an abrupt termination may leave a temporary sibling file.

**Blender 4.5 LTS data passes.** The three data outputs accept raw and Blender-native Zstandard saves with the existing 4.5 preview camera sampler (including supported lens keys and saved cuts). Use local, unparented base meshes without modifiers, constraints, instances, simulations or shape keys. Mesh animation is limited to direct saved `location` keys and constant boolean `hide_render` keys; `hide_viewport` does not control render coverage. Collection render exclusions still apply. The data-pass surface policy below is unchanged; preview-only geometry and material handling do not carry over. Blender 4.5 Layout and data-pass preflight are not enabled; `stage finals` has [separate admission rules](#resumable-path-traced-finals-source-build).

**Blender 4.5 LTS 数据通道。** 三个数据通道支持原始及 Blender 原生 Zstandard 文件，沿用 4.5 预览的机位采样（含受支持的焦距关键帧和已保存切镜）。仅接受本地、无父级的基础网格，不求值修改器、约束、实例、模拟或形态键。只支持直接位移（`location`）及常量布尔渲染可见性（`hide_render`）关键帧；`hide_viewport` 不影响渲染覆盖，合集的渲染禁用仍有效。材质仍按下文的数据通道规则处理。不开放 4.5 Layout 或数据通道预检；`stage finals` 有[独立的准入条件](#resumable-path-traced-finals-source-build)。

### Data-pass surface policy

Linear depth, camera normals and object IDs record the **first opaque hit at the raster sample**. In these `.blend` data passes, including Vulkan depth and IDs, a face is skipped when its effective saved material slot (including any object-slot override) uses a static, unmuted Glass BSDF (`ShaderNodeBsdfGlass`) directly linked `BSDF` → `Surface` on the selected Material Output. The saved engine's target (Cycles or Eevee) takes precedence over `All`; for other engines only `All` is considered. The selected output must have no active Volume or Displacement link, and the Glass node must have no linked inputs. The material and its node tree must have no saved animation or drivers. If there is no opaque hit behind supported glass, all three passes write their exact background zero.

This is a coverage rule, not shader evaluation: it does not refract rays, blend surfaces or interpret arbitrary graphs. Diffuse alpha, Principled alpha/transmission, mixed shaders and other optical setups do not make faces transparent to these passes. Unsupported materials are retained as opaque base geometry (including volume-only faces), with one warning per used material when an optical hint is detected on the selected branch or in its diffuse alpha. Detection is non-exhaustive. Clay and color preview keep their existing visual heuristics, which can omit some of these same unsupported faces; pixel coverage can therefore differ even though cameras, cuts and raster samples are aligned.

Blender 4.5 data exports, and Blender 5.2 exports with sampled mesh location keys, refuse an opaque folded quad that needs the preview-only tessellation fallback. This also applies to a stationary mesh in the same scene. The error names the object and its zero-based face index; triangulate that face in the base mesh before exporting. The export stops before staging an output. The Glass filter runs first. Blender 5.2 exports without mesh location keys and the preview modes are unchanged.

## Aligned camera-space normals (source build)

```sh
mkdir -p out
bin/bloodforge stage video core/tests/fixtures/camera-cuts-three-shot.blend \
  --camera-normals --time .5 --end 2.25 -o out/cuts.bnormals
```

`--camera-normals` uses the same serial native CPU `.blend` draw path, camera samples, clipping, and depth winners as the default CPU `--linear-depth`. At each covered pixel it records the **unit geometric normal of the winning tessellated base-mesh triangle**, defined by vertex winding, not flipped to face the camera. The axes are signed camera-local **+X right, +Y up, +Z back toward the camera** (the camera looks along −Z). Background is `(0,0,0)`. Components are stored as binary32 without remapping, gamma, or video compression.

The normal is the cross product of the triangle's edges after the raster's model-to-camera transform, before frustum clipping. The clipped pieces of a triangle carry the same normal; clipping does not create a cap surface. Non-uniform and mirrored transforms are reflected in those transformed edges and their winding; this is not a transform or export of Blender's authored smooth/split/custom shading normals or material normal maps. The [data-pass surface policy](#data-pass-surface-policy) and the supported saved-geometry/camera limits still apply.

### `.bnormals` v1 file format

1. Eight ASCII bytes `BFNORM3\n`, then a four-byte unsigned little-endian JSON byte count.
2. That many bytes of UTF-8 JSON. The manifest has `format: "bloodforge-camera-normals-v1"`, `width`, `height`, integer `fps`, `space: "camera"`, `axes: ["right","up","backward"]`, `normal: "winding-geometric-triangle"`, `background: [0,0,0]`, and `frame_bytes` (complete byte length of each PFM). Ordered `frames` entries give the clip `index`, signed saved Blender `source_frame`, and `camera` object name. Clip-relative playback time is `index / fps`.
3. One RGB PFM per entry with no separators or trailer: ASCII `PF\nWIDTH HEIGHT\n-1.0\n`, then `width × height` little-endian binary32 triples in X, Y, Z order. Rows are bottom to top and columns left to right, with the same pixel centres and frame offset formula as `.bdepth`. The RGB slots contain numbers, not colors.

This pass also uses the native video limits and a 512 MiB cap on the complete file. It uses the same staging, checked close and atomic no-clobber publication as depth, with no FFmpeg dependency. It is exclusive with depth and preview modes and does not support stills, EGL, CPU frame workers, extended work or timings.

## Aligned object IDs (source build)

```sh
mkdir -p out
bin/bloodforge stage video core/tests/fixtures/object-ids.blend --object-ids -o out/objects.bids
```

`--object-ids` records the **saved Blender object** whose triangle won the strict depth test, with the same [data-pass surface policy](#data-pass-surface-policy) as `--linear-depth` and `--camera-normals`. An exact reciprocal-depth tie keeps the earlier draw. Distinct objects sharing a mesh have distinct IDs. Background is exactly `0`; all object IDs are positive and stored losslessly as integers, not colors or floats.

CPU is the default. Linux source builds can explicitly request `--backend vulkan` for an eligible hardware GPU or `--backend vulkan-software` for a Vulkan CPU device. Neither falls back; there is no `auto`. Both use the same narrow Blender admission, clock, saved labels and `.bids` format, with depth testing and integer ID writeout on Vulkan. Coverage at subpixel edges and very close depth winners can differ from CPU. See [Vulkan Blender object IDs](../docs/vulkan-clay.md#native-blender-object-ids) for device and numeric limits.

**Blender 物体 ID** 默认使用 CPU。Linux 源码构建可显式选择 `--backend vulkan`（符合条件的实体 GPU）或 `--backend vulkan-software`（Vulkan 软件设备），不自动回退，不支持 `auto`。沿用已有数值通道的机位、切镜、可见性、基础网格及首个不透明表面规则。共享同一网格的不同物体仍按保存的遍历顺序各自编号；`.bids` 从顶行开始写小端无符号 32 位整数，背景为零。Vulkan 在设备上判定遮挡并写入整数，不使用 FFmpeg；边缘和深度极接近处可能与 CPU 不同。参见 [构建和设备限制](../docs/vulkan-clay.md#native-blender-object-ids)。

IDs are assigned once before face/material filtering, starting at 1 in saved scene traversal order, not sorted by name. The renderer walks the saved active (or first) view layer's collection tree depth-first in saved list order, visiting each collection's saved object links before its children. If no layer collection tree is saved, it walks the scene's master collection tree instead. Excluded layers, render-hidden collections/objects and non-mesh objects do not receive IDs. Repeated links to the same object count only once, at its first encounter. The table can include objects with no winning pixels, including objects whose faces are all filtered out. Linked Blender IDs and evaluated instances are not supported. The table maps these saved-order IDs to saved local object names, not file offsets or memory addresses. IDs are stable for a fixed supported saved input across exports, frames, cameras, clip ranges and resolutions; stability across file edits or re-saves is not promised.

### `.bids` v1 file format

1. Eight ASCII bytes `BFOBJID\n`, then a four-byte unsigned little-endian JSON byte count.
2. That many bytes of UTF-8 JSON. Required manifest fields: `format: "bloodforge-object-ids-v1"`, `width`, `height`, integer `fps`, `encoding: "u32le"`, `row_order: "top-to-bottom"`, `background: 0`, and `frame_bytes: 4 * width * height`. `objects` lists `{ "id": N, "name": "saved object name" }` in ascending ID order. Each ordered `frames` entry contains the zero-based clip `index`, signed saved Blender `source_frame`, and `camera` object name. Clip-relative playback time is `index / fps`.
3. Raw frames, with no frame headers, separators, or trailer. Each pixel is one unsigned 32-bit little-endian integer, rows top to bottom and columns left to right. Pixel `(x,y)` samples `(x+0.5,y+0.5)` and begins at byte `12 + json_byte_count + index * frame_bytes + 4 * (y * width + x)`.

Native video limits and the 512 MiB cap on the complete file apply. Output uses the same checked-close, atomic no-clobber publication as depth and normals, without FFmpeg. The mode is exclusive with other passes and previews, and does not support stills, EGL, CPU frame workers, extended work or timings.

## Exchange limits

The [native GLB inspector](../core/glb_read.md) checks the active scene and rejects unsupported inputs rather than silently omitting inspected features. Use `stage inspect` to read GLB and optionally sample its timeline with `--time`. GLB rendering and GLB-to-GLB export are unsupported.

`stage export PROJECT.bfs.json -o OUTPUT.glb` embeds PNG/JPEG textures, writes indexed triangles with optional planar UV0, preserves the hierarchy, perspective cameras, punctual lights and one LINEAR/STEP TRS clip, and refuses to overwrite an existing output. It does not generate normals; procedural projects do not supply authored normals. A GLB does not recover the original `.bf` primitives or native Blender node graphs.

For a frozen handoff, use a source build:

```sh
mkdir -p out
bin/bloodforge stage export examples/night-shift/night.bfs.json --frame 108 -o out/night-108.glb
```

`--frame` takes a zero-based absolute project frame in `[0, duration × fps)`, not a shot-local frame. It uses the same pose sampler as `stage inspect --frame`, including seconds and event-relative keys. The GLB stores the sampled local transforms and punctual lights, retains the mesh hierarchy and embedded materials and textures, and contains no animation. With a shot list, only its winning camera is exported as a camera (Close at frame 108); other camera nodes retain their transforms and children but no camera payload. Without a shot list, all camera nodes keep their cameras. The output must not exist, and neither Blender nor Python is needed to write it. Omitting `--frame` keeps the existing animated export and its limits.

If exporting from Blender for inspection, use the supported GLB subset. Export cameras and lights if needed; animation mode **Scene** with **Split by Object** disabled keeps the shot in one animation rather than creating one clip per object.

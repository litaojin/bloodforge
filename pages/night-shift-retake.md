# Night Shift: retake just the middle shot / 《夜班》只重拍中镜

Use the [v0.10.0 release executable](https://github.com/litaojin/bloodforge/releases/tag/v0.10.0), FFmpeg with `libx264`, and FFprobe. No source build or GPU is needed. / 使用发布版、带 `libx264` 的 FFmpeg 及 FFprobe。无需源码构建或 GPU。

Get the [public v0.10.0 project](https://github.com/litaojin/bloodforge/tree/v0.10.0/examples/night-shift). Copy `night.bfs.json` to `night-tight.bfs.json` in the same directory so both can use `night.bf`. Change only the `Medium` node’s `camera.yfov_degrees` from `25` to `22.8` in the copy. Set `original` and `revised` to the two projects’ absolute paths and run in a new empty directory. / 取 v0.10.0 的公开工程，原地复制 `night.bfs.json` 为 `night-tight.bfs.json`，共用 `night.bf`。只将副本中 `Medium` 节点的 `camera.yfov_degrees` 从 `25` 改为 `22.8`。将 `original`、`revised` 设为两份工程的绝对路径，在新建空目录运行：

```sh
(
set -eu
B="$HOME/.local/opt/bloodforge/v0.10.0/bloodforge"
render() {
  "$B" stage video "$1" --shots --clay --time "$2" --end "$3" \
    --width 320 --height 180 -o "$4.mp4"
}
render "$original" 0 2 wide
render "$original" 2 4 medium-v1
render "$original" 4 6 close
render "$revised" 2 4 medium-v2
for v in v1 v2; do
  printf "file 'wide.mp4'\nfile 'medium-%s.mp4'\nfile 'close.mp4'\n" "$v" > "edit-$v.ffconcat"
  ffmpeg -nostdin -v error -n -f concat -safe 1 -i "edit-$v.ffconcat" \
    -map 0:v:0 -c copy "night-shift-$v.mp4"
  ffprobe -v error -count_frames -select_streams v:0 \
    -show_entries stream=avg_frame_rate,nb_read_frames "night-shift-$v.mp4"
  ffmpeg -nostdin -v error -n -i "night-shift-$v.mp4" -pix_fmt rgb24 \
    -c:v rawvideo -f framehash -hash sha256 "night-shift-$v.sha256"
done
)
```

Both edits should decode to 144 frames at 24 fps. Compare the hash columns: zero-based frames 0–47 and 96–143 must match; frames 48–95 are the retake. `--end` is exclusive. FFmpeg joins existing streams without re-encoding; this is not the native EGL shot cache. / 两版都应为 24 fps、144 帧。比较哈希列：零基帧号 0–47、96–143 必须一致；48–95 是重拍中镜。`--end` 不包含终点。FFmpeg 只拼接、不重新编码；这不是原生 EGL 镜头缓存。
# Dynamic-shot preview baseline (#45)

One unchanged, privately held Blender original exercised visible object motion on both sides of a saved camera cut. CPU Color, explicit software EGL and strict RTX 4090 EGL all completed the same eight-frame trim at **320 × 180, 24 fps**. This is a small preview baseline, not a feature expansion, final-render comparison, or throughput claim for larger shots.

## Run the benchmark

- Use accepted source `ccd70f6a59062566ed37534937a634415e0ce428` (tree `2ba7608e656ef17347726eaf3228663ff7592f97`). The frozen Linux executable SHA-256 was `f5f18f70fa99f4c727895f68da791534371a1f425b105764e24270fb40e498cf`. Record the digest of the actual executable; a local rebuild need not be byte-identical across toolchains.
- Pick an original with a saved camera marker strictly inside the trim and visible mesh motion within a shot. Reopen it independently to verify both before you accept it as the benchmark. In a private receipt, record source/dependency digests and file identity before and after, absolute saved frame bounds, source rate and pixel aspect. Run against the original paths without resaving; keep all private names, paths, scene fingerprints, frames and logs out of the repo.
- For an eight-frame trim at an integer saved rate, use `START_S = (first - scene_start) / fps` and `END_S = (first - scene_start + 7.75) / fps` with enough decimal precision. This places the exclusive end between the last intended sample and the next sample. Require preflight JSON to match the intended inclusive saved frames, frame count, rate and dimensions for each mode. Start at 160 × 90; repeat admission and smoke at the target size before measuring. Admission alone does not establish a working backend or a publishable clip.

Inside an isolated job (the recorded run used a read-only host filesystem, no network, a writable mode-0700 receipt, and device access for EGL), with `BF` the frozen executable, `SOURCE` the original, `START_S`/`END_S` from the receipt, and `OUT` the private receipt, run in Bash:

```bash
set -euo pipefail
# MODE is one of cpu, software, hardware; TAG is unique on each invocation.
case "$MODE" in
  cpu)      flags=(--color) ;;
  software) flags=(--lit-color --backend egl-software) ;;
  hardware) flags=(--lit-color --backend egl) ;;
  *) exit 2 ;;
esac
args=("$SOURCE" "${flags[@]}" --time "$START_S" --end "$END_S"
      --width 320 --height 180)
"$BF" stage preflight "${args[@]}" > "$OUT/$TAG.preflight.json"
/usr/bin/timeout -k 3 40 /usr/bin/time -f '%e %M %x' -o "$OUT/$TAG.time" -- \
  "$BF" stage video "${args[@]}" -o "$OUT/$TAG.mp4" \
  > "$OUT/$TAG.stdout" 2> "$OUT/$TAG.stderr"
```

Run the hardware job under `sg render -c '…'` with already-authorized device access; do not change group membership or device permissions. Check the actual EGL device line on every EGL render. Independently open its DRM node and resolve the driver via sysfs for strict hardware. Use the same CPU affinity on all routes (here two logical CPUs, with `OMP_NUM_THREADS=2` and `LP_NUM_THREADS=2`); the renderer's `PATH` contained only FFmpeg. Rotate the route order and run sequentially, with one new process per sample. Keep Blender, decoders and the gate outside the timed interval. Make a separate diagnostic run per route with `--timings`; don't use that run as a clean endpoint sample.

FFprobe must enumerate all video frames, not just report stream metadata. On this clip, check H.264, 320 × 180, `time_base=1/12288`, eight presentation timestamps exactly equal to `i/24` after multiplication by the time base, and the cut between output indices 3 and 4 (zero-based). The saved-frame clock and the MP4 clock have different origins. Independently decode all RGB frames and check the byte length (`8 × 320 × 180 × 3 = 1,382,400`):

```bash
set -o pipefail
ffprobe -v error -select_streams v:0 -show_frames \
  -show_entries stream=codec_name,pix_fmt,width,height,time_base,r_frame_rate:frame=best_effort_timestamp \
  -of json "$OUT/$TAG.mp4"
ffmpeg -nostdin -v error -xerror -threads 2 -i "$OUT/$TAG.mp4" \
  -map 0:v:0 -threads 1 -pix_fmt rgb24 -f rawvideo - | wc -c  # use Bash pipefail
```

## Observed performance

Linux x86-64, Xeon Gold 6240. Software: EGL 1.5, OpenGL 4.5, Mesa 23.2.1 / llvmpipe LLVM 15.0.7. Hardware: EGL 1.5, OpenGL 3.3, NVIDIA driver 595.112.07, GeForce RTX 4090, NVIDIA DRM render node confirmed. CPU Color was the native unlit raster route. All used FFmpeg 4.4.2 / libx264 (`fast`, CRF 19, yuv420p).

| Route | Wall seconds, in route-local run order (n=5) | Median wall s | Max RSS median [min, max], KiB |
| --- | --- | ---: | ---: |
| CPU Color | 0.18 / 0.18 / 0.17 / 0.17 / 0.17 | 0.17 | 54,720 [54,720, 55,296] |
| Software EGL lit Color | 0.64 / 0.64 / 0.63 / 0.65 / 0.66 | 0.64 | 152,064 [151,488, 152,640] |
| Strict RTX 4090 EGL lit Color | 0.36 / 0.35 / 0.35 / 0.36 / 0.35 | 0.35 | 75,456 [75,456, 76,032] |

Each sample was **cold process, not cold OS cache**: no cache flush or first-boot condition, and smoke runs preceded timing. Wall time is GNU `time` around the CLI, including encoder wait/publication, excluding sandbox startup. `%M` is the Linux wait-reported maximum RSS for the measured command, which can reflect reaped children; it isn't a sum of simultaneous process RSS, a separate FFmpeg memory measurement, or GPU VRAM. CPU is unlit while EGL is lit, so CPU and EGL are not equal-shading performance comparisons. For this trim, hardware EGL had the shortest completed render stage but higher endpoint wall time than CPU Color.

One diagnostic clip per route, milliseconds. `input`, `prepare`, geometry cache, EGL init/upload, encoder start/drain and publication each had one successful record. Render and pipe write each had eight positive completed records, indices 0–7 in order, and neither EGL run logged a CPU raster fallback.

| Route | Input | Prepare | Cache | EGL init / upload | Render sum / median / max | Encoder start / write sum / drain | Publish |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| CPU | 12.26 | 18.13 | 6.80 | — | 67.13 / 7.82 / 11.97 | 0.33 / 37.67 / 38.75 | 0.03 |
| Software EGL | 10.88 | 17.84 | 8.22 | 63.66 / 63.32 | 396.35 / 50.49 / 63.58 | 0.28 / 30.30 / 42.87 | 0.05 |
| Strict RTX 4090 | 12.16 | 18.28 | 8.19 | 162.27 / 5.97 | 8.02 / 0.72 / 1.81 | 3.75 / 46.82 / 43.70 | 0.04 |

The EGL frame interval includes completed draw and readback. Encoder start, pipe writes and drain are caller wall intervals, not exclusive x264 time; encoding can run concurrently with rendering. These observations neither partition the total nor support deriving an unmeasured stage by subtraction.

## Observed fidelity and limits

- **15/15 timing clips** plus the smoke and diagnostic clips used for this baseline fully decoded. Within each route all seven target-size outputs (five timing, one smoke, one diagnostic) had identical MP4 bytes and ordered RGB bytes. Distinct RGB frame hashes alone were not used as motion evidence. Read-only Blender 4.5.18 reopening confirmed the source clock and camera switch; content and file identity were unchanged after the runs.
- A separate Blender depsgraph oracle used the evaluated saved camera at each source frame and sampled rays at output pixel centers, respecting camera clipping and render-eligible collection paths. It kept interior neighborhoods with unambiguous supported swatches and sampled distinct farther surfaces separately. Decoded 3 × 3 means were checked within 12 RGB8 codes of the source-derived swatch (CPU) or its sampled default lit intensity range (EGL). Cut and occlusion witnesses required distinguishable alternatives (at least 32 codes apart in the sampled color sets); the cut check compared both adjacent frames against both silhouettes' swatches at the same coordinates. Motion witnesses followed rigid local landmarks within each shot, checked that the moved point still won rays, and used the same landmark held at its old world position as a camera-only negative control. The largest displacement among passing witnesses was about **10.3 pixels** at target size.

| Route | Interior geometry swatch checks | Cut-side discriminators | Motion discriminators | Near vs. distinct rear surface |
| --- | ---: | ---: | ---: | ---: |
| CPU Color | 5,290/5,296 | 187/187 | 22/22 | 2,201/2,206 |
| Software EGL | 5,295/5,296 | 93/93 | 20/20 | 1,209/1,209 |
| Strict RTX 4090 EGL | 5,296/5,296 | 93/93 | 20/20 | 1,209/1,209 |

Denominators are witness counts, not unique objects, and checks may overlap. The full sets are not perfect: CPU had six interior and five occlusion misses; software had one interior miss. No causes were established for the misses. Lit and unlit modes have different contrast sets; matching swatches isn't proof of object identity where colors coincide or of numerical depth, complete geometry, material, or Blender lighting parity. **Original-shot shadow fidelity was not tested.** Screening included an invalid out-of-range trim and a second original with inconclusive decoded motion discriminators. A dense Blender reference pass hit its 90 s limit; the bounded sparse oracle completed. Those attempts are not included in the benchmark or treated as runtime compatibility failures.

## Public controls

With `BLOODFORGE_CORE` pointing to the same frozen executable and `BLENDER45_LTS`/`BLENDER52_LTS` pointing to Blender 4.5.18/5.2.6, run from `core/tests`:

```bash
python3 -B -m unittest -v test_blender_lts test_blend_video_preflight  # 15 passed locally
export BLOODFORGE_TEST_EGL=1 BLOODFORGE_TEST_STRICT_EGL=1
export BLOODFORGE_TEST_EGL_RENDERER='NVIDIA GeForce RTX 4090'
sg render -c 'python3 -B -m unittest -v test_blender52_egl'             # 7 passed locally
```

The existing public 5.2 EGL gate includes saved-Sun, moving shadows, strict-device selection and refusal checks; this gives separate fixture evidence, not original-shot shadow acceptance. The accepted runtime predates this baseline; see [PR #44](https://github.com/litaojin/bloodforge/pull/44) and its [Linux CI](https://github.com/litaojin/bloodforge/actions/runs/52911472690/job/163809714014). The benchmark was run locally, not in hosted CI.

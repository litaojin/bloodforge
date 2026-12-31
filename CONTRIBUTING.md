# Contributing

Use a topic branch and an issue or PR with a clear acceptance check. Keep runtime behavior, documentation, and reproducible tests in the same change. Do not publish workstation assets, `.blend` masters, screenshots, rendered media, credentials, local environments, or caches in the repository by default.

Run `make test` for the native Blood tests and the standard-library Python 3 CLI harness. No virtual environment or Python packages are needed. To exercise video tests, have FFmpeg with `libx264` and `ffprobe` on `PATH`. The default local suite uses checked-in fixtures and requires neither Blender nor the private Autumn asset.

Linux CI also runs the Blender LTS compatibility tests discovered by `make test`. To enable both locally, install `zstd` and run `BLENDER45_LTS=/path/to/4.5.18/blender BLENDER52_LTS=/path/to/5.2.6/blender make test`. Unset paths skip the corresponding local tests; a configured executable must report the exact patch version. Each Blender authors and reopens temporary raw and Zstandard saves for Color stills and CPU video. The suite compares decoded image landmarks and saved cuts against Blender's own projections. On 5.2, CPU Clay and Color are also checked for mesh motion, silhouette and occlusion through a saved cut and a fixed-camera offset trim, with independent frame counts and timestamps. Blender remains a test-only dependency. When refreshing LTS pins, update the CI archive checksums, the test versions and this command together.

Linux CI sets `BLOODFORGE_TEST_EGL=1` with Mesa installed (`libegl1`, `libegl-mesa0`, `libgl1-mesa-dri` on Ubuntu). With `BLENDER52_LTS` set, this runs the same Blender 5.2.6 lit-Color regression on explicit software EGL: caster projection through a saved cut and offset trim, moving shadows on a fixed receiver, and decoded frame counts and timestamps. It also checks strict hardware refusal under a Mesa-only EGL configuration. On a machine with a working hardware EGL device, run the same LTS test with `BLOODFORGE_TEST_STRICT_EGL=1` and optionally `BLOODFORGE_TEST_EGL_RENDERER='NVIDIA GeForce RTX 4090'` to require that literal renderer name. A Mesa pass does not count as hardware validation. Mesh rotation keys must still fail in Clay and both Color modes without publishing a video.

Use the Blood compiler already on your `PATH` for local development. Run `blood --version`, `blood check` and `blood lint` in `core/` before the suites above. The maintainer's local `blood --version` is the source of truth for CI, not the newest upstream release. When the local version changes, update `BLOOD_CI_VERSION` and the matching official release and installer checksums in `.github/workflows/ci.yml` before pushing. CI verifies the provisioned compiler version before building; it does not select or override the local compiler.

Rendering changes should distinguish the native reader, render engine, and encoded output. Use the same scene, camera and timeline for A/B checks; report renderer/backend, unsupported features, cold load and steady render timings separately.

With `BLENDER52_LTS` set, `make test` also authors and reopens public raw and Zstandard motion scenes for `stage finals`. It checks decoded linear EXR winners against Blender camera-space rays and the decoded Color preview through a saved cut and nonzero trim. On platforms with job-control signals it stops and kills a real moving render after publication, refuses a competing writer and incompatible resumes, then compares untouched files and the resumed sequence with an uninterrupted render. Blender and FFmpeg are test tools, not finals runtime dependencies.

On Linux, `python3 core/tests/verify_finals.py bin/bloodforge /absolute/new/evidence-directory` separately checks interruption and resume on a checked-in static-mesh scene with saved camera motion, traces native execution with `strace`, and prepares display-mapped PPMs for a separate review encode. Keep the evidence outside the checkout.

`main` is the integration branch. Use tagged prereleases for review baselines. No open-source license has been selected for BloodForge; third-party dependencies retain their own licenses.

### Whole-shot regression against a specific executable

On Linux, use the same test for a source build or an unpacked release (verify the release archive against its published `SHA256SUMS` before unpacking). From the repository root, set `BLENDER52_LTS` to the absolute path to Blender **5.2.6** and `BLOODFORGE_CORE` to the absolute path to the executable you want to test; for a source build, run `make core` first and use `$PWD/bin/bloodforge`.

```sh
: "${BLENDER52_LTS:?set the Blender 5.2.6 executable path}"
: "${BLOODFORGE_CORE:?set the BloodForge executable path}"
BLENDER52_LTS="$BLENDER52_LTS" BLOODFORGE_CORE="$BLOODFORGE_CORE" \
  PYTHONPATH=core/tests python3 -m unittest -v \
  test_blender52_moving_finals.Blender52MovingFinals.test_whole_shot
```

This test requires `zstd`, FFmpeg with `libx264` and float EXR decoding, `ffprobe`, and POSIX process job-control signals. Ordinary `make test` skips this lane when Blender is not configured or job control is unavailable; a configured Blender with the wrong version or missing tools fails. The targeted release gate must report **one passing test**, not a skip.

For each save encoding the native executable runs from a fresh directory outside the checkout: Color preflight, CPU Color MP4, numerical depth/normals/object IDs, then linear EXR. All cover the same 160×96 offset trim (saved frames 12–16 at 24 fps, hard cut at frame 14). The test checks exact decoded MP4 PTS and uses rays from the reopened Blender scene to independently verify motion, both sides of the cut and nearest-surface winners. It suspends and kills a live finals process with a proper subset already published, verifies those files keep their inode, modification time and digest on resume, and checks all resumed EXRs byte-for-byte against an uninterrupted sequence. The test generates its own inputs and removes its temporary outputs; it needs no workstation scene, GPU or additional runtime dependency.

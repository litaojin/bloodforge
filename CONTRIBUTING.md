# Contributing

Use a topic branch and an issue or PR with a clear acceptance check. Keep runtime behavior, documentation, and reproducible tests in the same change. Do not publish workstation assets, `.blend` masters, screenshots, rendered media, credentials, local environments, or caches in the repository by default.

Run `make test` for the native Blood tests and the standard-library Python 3 CLI harness. No virtual environment or Python packages are needed. To exercise video tests, have FFmpeg with `libx264` and `ffprobe` on `PATH`. The default local suite uses checked-in fixtures and requires neither Blender nor the private Autumn asset.

Linux CI also runs the Blender LTS compatibility tests discovered by `make test`. To enable both locally, install `zstd` and run `BLENDER45_LTS=/path/to/4.5.18/blender BLENDER52_LTS=/path/to/5.2.6/blender make test`. Unset paths skip the corresponding local tests; a configured executable must report the exact patch version. Each Blender authors and reopens temporary raw and Zstandard saves for Color stills and CPU video. The suite compares decoded image landmarks and the saved cut against Blender's own projections. The Blender 5.2.6 motion fixture checks mesh location keys across a saved cut and in a fixed-camera subrange. Rotation keys, and mesh motion in Clay or lit Color, must still fail without publishing a video. Blender remains a test-only dependency. When refreshing LTS pins, update the CI archive checksums, the test versions and this command together.

Use the Blood compiler already on your `PATH` for local development. Run `blood --version`, `blood check` and `blood lint` in `core/` before the suites above. The maintainer's local `blood --version` is the source of truth for CI, not the newest upstream release. When the local version changes, update `BLOOD_CI_VERSION` and the matching official release and installer checksums in `.github/workflows/ci.yml` before pushing. CI verifies the provisioned compiler version before building; it does not select or override the local compiler.

Rendering changes should distinguish the native reader, render engine, and encoded output. Use the same scene, camera and timeline for A/B checks; report renderer/backend, unsupported features, cold load and steady render timings separately.

On Linux, `python3 core/tests/verify_finals.py bin/bloodforge /absolute/new/evidence-directory` kills and resumes a real public-fixture finals job, compares it with an uninterrupted render, decodes the EXRs independently, and prepares display-mapped PPMs for a separate review encode. It requires system FFmpeg and `strace`, only for verification. Keep the evidence outside the checkout.

`main` is the integration branch. Use tagged prereleases for review baselines. No open-source license has been selected for BloodForge; third-party dependencies retain their own licenses.

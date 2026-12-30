# Contributing

Use a topic branch and an issue or PR with a clear acceptance check. Keep runtime behavior, documentation, and reproducible tests in the same change. Do not publish workstation assets, `.blend` masters, screenshots, rendered media, credentials, local environments, or caches in the repository by default.

Run `make test` for the native Blood tests and the standard-library Python 3 CLI harness. No virtual environment or package installation is needed. To exercise video tests, have FFmpeg with `libx264` and `ffprobe` on `PATH`. Blender and `bpy` are only needed if regenerating Blender-authored fixtures; the tests use the checked-in fixtures and do not require the private Autumn asset.

Use the Blood compiler already on your `PATH` for local development. Run `blood --version`, `blood check` and `blood lint` in `core/` before the suites above. The maintainer's local `blood --version` is the source of truth for CI, not the newest upstream release. When the local version changes, update `BLOOD_CI_VERSION` and the matching official release and installer checksums in `.github/workflows/ci.yml` before pushing. CI verifies the provisioned compiler version before building; it does not select or override the local compiler.

Rendering changes should distinguish the native reader, render engine, and encoded output. Use the same scene, camera and timeline for A/B checks; report renderer/backend, unsupported features, cold load and steady render timings separately.

On Linux, `python3 core/tests/verify_finals.py bin/bloodforge /absolute/new/evidence-directory` kills and resumes a real public-fixture finals job, compares it with an uninterrupted render, decodes the EXRs independently, and prepares display-mapped PPMs for a separate review encode. It requires system FFmpeg and `strace`, only for verification. Keep the evidence outside the checkout.

`main` is the integration branch. Use tagged prereleases for review baselines. No open-source license has been selected for BloodForge; third-party dependencies retain their own licenses.

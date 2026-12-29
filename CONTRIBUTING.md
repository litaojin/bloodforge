# Contributing

Use a topic branch and an issue or PR with a clear acceptance check. Keep runtime behavior, documentation, and reproducible tests in the same change. Do not publish workstation assets, `.blend` masters, screenshots, rendered media, credentials, local environments, or caches in the repository by default.

Run `make test` for the Blood core and CLI, `make native-setup native-test` for the standalone Stage suite, and `make denoise-setup` before exercising optional CPU OIDN tests. Tests needing the Autumn source skip when that optional asset is absent. Blender is not required for these checks; the explicit `make blender smoke` checks the legacy exchange bridge separately.

Rendering changes should distinguish the native reader, render engine, and encoded output. Use the same scene, camera and timeline for A/B checks; report renderer/backend, unsupported features, cold load and steady render timings separately.

`main` is the integration branch. Use tagged prereleases for review baselines. No open-source license has been selected for this private project; third-party dependencies retain their own licenses.

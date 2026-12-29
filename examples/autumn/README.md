# Autumn Panoramic Study — Stage walkthrough comparison

## Three-mode walkthrough comparison

The prototype renders the same indoor path in `layout`, `clay`, and `color` directly from the original `.blend`, without an export or look sidecar. The `.blend` is an external, optional fixture; it is deliberately not committed. On Linux, EGL needs a GPU driver or Mesa llvmpipe and DejaVu fonts.

```sh
make native-setup
uv pip install --python .native-venv/bin/python -r requirements-preview.txt
.native-venv/bin/python -E examples/autumn/render_modes.py /path/to/Autumn-Panoramic-Study.blend out/autumn-review
# The three directories contain separate 24-fps-intended numbered PNG sequences;
# receipt.json records the actual EGL backend, dimensions, timings and input SHA.
```

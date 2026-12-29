# Autumn Panoramic Study — Stage beauty handoff

## Three-mode walkthrough comparison

The prototype renders the same indoor path in `layout`, `clay`, and `color` directly from the original `.blend`, without an export or look sidecar. The `.blend` is an external, optional fixture; it is deliberately not committed. On Linux, EGL needs a GPU driver or Mesa llvmpipe and DejaVu fonts.

```sh
make native-setup
uv pip install --python .native-venv/bin/python -r requirements-preview.txt
.native-venv/bin/python -E examples/autumn/render_modes.py /path/to/Autumn-Panoramic-Study.blend out/autumn-review
# The three directories contain separate 24-fps-intended numbered PNG sequences;
# receipt.json records the actual EGL backend, dimensions, timings and input SHA.
```

## Offline beauty handoff

`prepare_beauty.py` is a one-time converter for the native Autumn Panoramic Study, not a renderer. It opens the `.blend` with script execution disabled, stages edits in memory, and writes `beauty.glb` plus `look.json` to a **new** directory. It never saves the `.blend`. Run from the Blood Modeler root:

```sh
study=/home/tli/workspace/autumn-panoramic-study
assets="$study/beauty-input"
.venv/bin/python -E -B examples/autumn/prepare_beauty.py \
    "$study/Autumn-Panoramic-Study.blend" "$assets"
python -B examples/autumn/test_beauty_assets.py "$assets" -v
sh bloodforge stage inspect "$assets/beauty.glb" --look "$assets/look.json"
```

The Stage preflight and render are Blender-independent. Use the native 1600:896 viewport aspect to preserve composition. The optional calibration script tunes the look for one hero angle; it leaves the GLB and baseline sidecar untouched:

```sh
make beauty-setup
.stage-venv/bin/python -E examples/autumn/calibrate_look.py "$assets/look.json" "$assets/look-calibrated.json"
sh bloodforge stage beauty "$assets/beauty.glb" --look "$assets/look-calibrated.json" \
    --camera 'Camera 01 | reference composition' --width 1000 --height 560 \
    --spp 192 --depth 10 --exposure 0.7 -o out/autumn-beauty.png
```

- Both native camera nodes and the directional key are exported. The key uses Blender's raw energy, not glTF's photometric conversion factor.
- All 34 architectural panes remain geometry, including bridge deck and balustrade and pavilion front. The two native glazing shader tints are in GLB base colors; the look provides thin-wall dielectric settings. The phone's dark screen material and the opaque bluish bridge backing are not architectural glazing.
- Only dense meshes in the autumn valley collection receive LOD modifiers. Room, furnishings, pavilion, and bridge do not. The fog mesh becomes an analytic box with matching Z-up bounds `[-360,13,-17]` through `[360,495,85]`. A homogeneous density of `0.0055 m⁻¹` approximates the native height-dependent atmosphere; the ambient and scatter colors come from the file.
- Area lights keep native transforms, colors, and dimensions (round lights become equal-area rectangles). Their first-pass radiance is `0.1 × Watts / (π × emitting area in m²)`. Stage represents them as geometric emitters, so one may be directly visible even when the Blender light was not. The multiplier and homogeneous density are adjustable with `--area-scale` and `--fog-density` on regeneration, or by editing the sidecar independently.
- Stage wood presets use the 12 native wood ramps' endpoints. `TEXCOORD_0` carries metric local wood UVs: V along grain, U across, matching the Stage wood shader. The desk and floor use their authored local axes, lamellae and oak reveal follow curved ring arc length, and bridge handrail grain follows its rod axis. No texture assets are baked. Native procedural bump, foliage tint modulation, clearcoat, and camera-only sky gradient are not reproduced by the interchange baseline; this is a Stage test input rather than a pixel-matched native export.

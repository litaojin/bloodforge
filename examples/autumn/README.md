# Autumn Panoramic Study — native Stage example

`Autumn-Panoramic-Study.blend` is an optional private asset, not included in the repository or release. Use only a local copy you are authorized to access. Do not commit or publish the original scene, derived assets, or rendered media.

Use the installed `bloodforge` (or `bin/bloodforge` after `make` from the repository root). Stage opens supported Blender 5.2 files read-only, without Blender, Python, a GLB conversion, or a look sidecar. Inspect the saved scene before rendering; use a supported 64-bit little-endian file, raw or Zstandard-compressed.

```sh
scene='/path/to/Autumn-Panoramic-Study.blend'
mkdir -p out/autumn
bloodforge stage inspect "$scene"
bloodforge stage snapshot "$scene" --clay --width 800 -o out/autumn/clay.png
bloodforge stage snapshot "$scene" --color --width 800 -o out/autumn/color.png
bloodforge stage beauty "$scene" --width 800 --spp 24 -o out/autumn/beauty.png
```

The stills use the saved frame and active perspective camera by default. Choose unused output filenames. `--color` is an unlit check of supported base colors and packed textures; `beauty` is a CPU path-traced still, not a Cycles render.

If your private copy already has a supported saved timeline, it can also produce a clay or color camera preview. The CLI does not create or inject a walkthrough camera path. The sampled cameras and otherwise static scene must meet the [Stage video limits](../../stage/README.md#direct-blender-file-input). MP4 also requires FFmpeg with `libx264` on `PATH`.

```sh
bloodforge stage video "$scene" --color --width 640 --height 360 -o out/autumn/preview.mp4
```

For a public camera-cut example, use the bundled `core/tests/fixtures/camera-cuts-three-shot.blend` in place of the private scene.

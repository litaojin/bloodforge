# Changelog

## Unreleased

- Native Blender clay/color MP4 previews follow timeline markers bound to supported perspective cameras, with hard cuts on marker frames.
- Native camera previews support Blender Bézier interpolation for direct whole-frame location and XYZ Euler keys, using saved handle coordinates. Object animation and beauty video remain out of scope.

## 0.5.0 — native Linux preview

- Added direct native Blender 5.2 scene inspection and clay, unlit color, and offline beauty stills. Supported `.blend` files are opened read-only without Python, Blender, a GLB conversion, or a sidecar.
- Added clay and color H.264 preview video for a single perspective camera in a static scene, with supported whole-frame Constant/Linear location and XYZ Euler keys. MP4 requires FFmpeg with `libx264`. Camera cuts and Bézier curves remain unsupported.
- Local development uses the Blood compiler already on `PATH`, without a project toolchain pin.

- Removed the retired `bpy` bridge, the `convert` command, and old Autumn conversion and rendering prototypes. Use Stage for independent `.blend` reads and GLB exchanges. Top-level `.bf` mesh export to OBJ, STL and JSON remains available.

## 0.4.0 — initial repository baseline

- Blood-authored procedural geometry and a Blender-independent Stage scene/timeline.
- Direct read-only `.blend` input: Blender 5.2/Zstandard fixture, native cameras, meshes, lights and basic material interpretation, with limitation reporting.
- GLB exchange, CPU raster previews, standalone Mitsuba path tracing, and optional CPU OIDN.
- Reproducible Autumn `layout`/`clay`/`color` comparison as an EGL example, not a general `--mode` CLI yet. Authored Autumn source and rendered media are not included.
- Known gaps: Blender modifiers, animation and arbitrary shader graphs are not evaluated; no native `.blend` writer; software-raster preview did not meet the 30-second target on the Autumn fixture.

# Changelog

## Unreleased

- Removed the retired `bpy` bridge, the `convert` command, and old Autumn conversion and rendering prototypes. Use Stage for independent `.blend` reads and GLB exchanges. Top-level `.bf` mesh export to OBJ, STL and JSON remains available.

## 0.4.0 — initial repository baseline

- Blood-authored procedural geometry and a Blender-independent Stage scene/timeline.
- Direct read-only `.blend` input: Blender 5.2/Zstandard fixture, native cameras, meshes, lights and basic material interpretation, with limitation reporting.
- GLB exchange, CPU raster previews, standalone Mitsuba path tracing, and optional CPU OIDN.
- Reproducible Autumn `layout`/`clay`/`color` comparison as an EGL example, not a general `--mode` CLI yet. Authored Autumn source and rendered media are not included.
- Known gaps: Blender modifiers, animation and arbitrary shader graphs are not evaluated; no native `.blend` writer; software-raster preview did not meet the 30-second target on the Autumn fixture.

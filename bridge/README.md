# Blender exchange

From the project root:

```sh
uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python 'bpy==5.2.3'
.venv/bin/python -B -m unittest discover -s bridge -v
```

`bridge.blender_io.read_scene(path)` and `write_scene(scene, path)` accept
`pathlib.Path` values ending in `.blend` or `.glb`. The exchange data is
`{"objects": [{"name": "…", "vertices": [[x,y,z], …], "faces": [[i,j,k], …], "color": [r,g,b]}]}`:
positions in metres, Z up; zero-based triangle indices; one linear RGB color
per object. Unitless Blender scenes are interpreted as one metre per unit.

This module is for a headless Blender worker. It replaces the active scene;
do not call it from a session with unsaved work. No GPU or display is needed.
`.blend` input disables script autorun and does not load the saved UI. This is
not a sandbox for untrusted files. The importer triangulates the active scene's
base meshes and bakes world transforms and units into the vertices. Non-mesh
objects, modifiers, instances, animation, rigs, UVs, and shader graphs do not
round-trip. For color, it uses the first occupied material slot's constant
Principled base color, falling back to diffuse color (or neutral gray if no
material is assigned). `.blend` output has separate editable meshes and
materials and does not produce `.blend1` backups when a path is overwritten.
GLB uses Blender's glTF operator (uncompressed, glTF-standard Y up on disk);
GLB import converts back to Z up. The bpy wheel may log missing optional Draco
and MeshOptimizer libraries; uncompressed GLB exchange does not require them.

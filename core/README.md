# BloodForge core

Builds require Blood on `PATH` and Clang 16+. The project uses the active local compiler and its bundled standard library without a package-level version pin. Run `make test` from the repository root for the native tests and standard-library Python CLI harness. To work directly in `core/`:

```sh
mkdir -p ../bin
blood build -o ../bin/bloodforge
../bin/bloodforge /path/to/scene.bf
blood test
blood check && blood lint
```

The manifest entry is `bloodforge.main`. Run the CLI directly (no `blood run`) when consuming JSON. `make vulkan` builds the optional single-file Linux CLI with [experimental Vulkan previews](../docs/vulkan-clay.md) and [resumable project finals sequences](../docs/vulkan-finals.md). `make core` and `make test` continue to build the ordinary CLI without the Vulkan SDK.

## `.bf` script

```text
# Z up, coordinates and dimensions in meters
box base 2 3 0.4
cylinder post 0.3 1.5 32
sphere cap 0.4 32 16
move post 0 0 0.95
move cap 0 0 1.7
rotate base 0 0 15
scale cap 1 1 0.75
color base 0.2 0.4 0.8
```

| Command | Input bounds (inclusive) |
| --- | --- |
| `box NAME XSIZE YSIZE ZSIZE` | Full dimensions: `0.0001`–`10000` m |
| `cylinder NAME RADIUS HEIGHT SIDES` | Radius and full height: `0.0001`–`10000` m; sides: `3`–`256` |
| `sphere NAME RADIUS SIDES RINGS` | Radius: `0.0001`–`10000` m; sides: `3`–`256`; pole-to-pole latitude divisions: `2`–`256` |
| `torus NAME RADIUS TUBE SEGMENTS SIDES` | Circular path radius and tube radius in m: `0.0001 ≤ TUBE < RADIUS ≤ 10000`; path segments and profile sides each `3`–`256` |
| `half_torus NAME RADIUS TUBE SEGMENTS SIDES` | Same bounds, with SEGMENTS spanning just the half circle |
| `move NAME X Y Z` | Each translation: `-10000`–`10000` m |
| `rotate NAME X Y Z` | Each angle: `-360000`–`360000` degrees |
| `scale NAME X Y Z` | Each local-axis factor: `0.01`–`100` |
| `color NAME R G B` | Each RGB component: `0`–`1`; defaults to `(0.8, 0.8, 0.8)` |

Names are case-sensitive, unique, and match `[A-Za-z_][A-Za-z0-9_-]*`. Create objects before referring to them. Blank lines and `#` comments (including inline) are ignored. Dimensions and values accept ordinary decimal/scientific notation; counts are integers.

Primitives use the local origin as their center of rotation. The setters replace only their own property; the last setter for each property wins. The core bakes vertices in the fixed order local scale, then right-handed rotation X → Y → Z, then translation. Command order across different properties does not change the result.

### Round trim (source build)

Both sweeps follow a circle centered at the origin in XY. The full ring closes without a duplicate seam. The half ring goes from −Y through +X to +Y with flat caps on X=0. For a rounded rim and an upright handle:

```text
torus Rim .148 .013 96 24
scale Rim 1 1 1.73
move Rim 0 0 .314
half_torus Grip .107 .024 48 24
rotate Grip 90 0 0
move Grip .145 0 .184
```

These are separate closed meshes, not a boolean union or a general bevel modifier. Increase the counts for closer views; shading is still per face. Use the supporting base, not the trim, for `stage review` contact checks.

On success stdout contains one JSON document with `objects` in creation order. Each object contains only `name`, `vertices` (`[x,y,z]`), `faces` (outward `[i,j,k]` triangles with zero-based indices), and `color` (`[r,g,b]`). A scene with no objects gives `{"objects":[]}`. Script errors print a 1-based line number to stderr and leave stdout empty. The core does not merge intersecting objects or export Blender, OBJ, or STL files.

# BloodForge core

Requires Blood on `PATH` and Clang 16+. The project uses the active local compiler and its bundled standard library without a package-level version pin. Python 3 is only used by the CLI tests. Run from this directory:

```sh
blood build -o bloodforge-core
./bloodforge-core /path/to/scene.bf
blood test
python3 -B -m unittest discover -s tests -v
blood check && blood lint
```

The manifest entry is `bloodforge.main`. To build to another location, pass `-o PATH`; to test that binary, set `BLOODFORGE_CORE` to its path. Run the CLI directly (no `blood run`) when consuming JSON.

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
| `move NAME X Y Z` | Each translation: `-10000`–`10000` m |
| `rotate NAME X Y Z` | Each angle: `-360000`–`360000` degrees |
| `scale NAME X Y Z` | Each local-axis factor: `0.01`–`100` |
| `color NAME R G B` | Each RGB component: `0`–`1`; defaults to `(0.8, 0.8, 0.8)` |

Names are case-sensitive, unique, and match `[A-Za-z_][A-Za-z0-9_-]*`. Create objects before referring to them. Blank lines and `#` comments (including inline) are ignored. Dimensions and values accept ordinary decimal/scientific notation; counts are integers.

Primitives are centered at their local origin. The setters replace only their own property; the last setter for each property wins. The core bakes vertices in the fixed order local scale, then right-handed rotation X → Y → Z about the local center, then translation. Command order across different properties does not change the result.

On success stdout contains one JSON document with `objects` in creation order. Each object contains only `name`, `vertices` (`[x,y,z]`), `faces` (outward `[i,j,k]` triangles with zero-based indices), and `color` (`[r,g,b]`). A scene with no objects gives `{"objects":[]}`. Script errors print a 1-based line number to stderr and leave stdout empty. The core does not merge intersecting objects or export Blender, OBJ, or STL files.

"""Generate self-authored raw/Zstd 4.5.3 saves and saved-camera ray oracles.

Run with bpy==4.5.3 and zstandard, from /, with HOME=/ and three separate
empty XDG_*_HOME directories. --check-paths only audits the saved payloads.
"""
import base64
import json
import math
import os
from pathlib import Path
import struct
import sys
import zlib

# Python -I deliberately omits the script directory.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from author_static_beauty import audit

ROOT = Path(__file__).resolve().parent
RAW = ROOT / 'static-bevel-45.blend'
ZSTD = ROOT / 'static-bevel-45-zstd.blend'
W, H = 192, 120


def author():
    assert os.environ.get('HOME') == '/'
    dirs = [Path(os.environ[k]) for k in ('XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_CACHE_HOME')]
    assert len({d.resolve() for d in dirs}) == 3 and all(d.is_absolute() and not any(d.iterdir()) for d in dirs)
    assert not any(k.startswith('BLENDER_USER_') for k in os.environ)
    import bpy
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree

    assert bpy.app.version == (4, 5, 3), bpy.app.version_string
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0
    for screen in bpy.data.screens:
        for area in screen.areas:
            for space in area.spaces:
                if space.type == 'FILE_BROWSER' and space.params:
                    space.params.directory = b' ' * 1089
                    space.params.directory = b'/'
    scene = bpy.context.scene
    scene.name = 'Edge Study'
    layer = scene.view_layers.new('Saved Edges')
    bpy.context.window.view_layer = layer
    scene.sequence_editor_clear()
    scene.render.filepath = '/'
    scene.render.engine = 'CYCLES'
    scene.render.resolution_x, scene.render.resolution_y = W, H
    scene.render.resolution_percentage = 100
    scene.frame_set(19)

    def add(name, data):
        ob = bpy.data.objects.new(name, data)
        scene.collection.objects.link(ob)
        return ob

    def swatch(label, color):
        mat = bpy.data.materials.new(label)
        mat.use_nodes = True
        inputs = mat.node_tree.nodes.get('Principled BSDF').inputs
        inputs['Base Color'].default_value = (*color, 1)
        # Emission exposes the primary-hit material without a lighting oracle.
        inputs['Emission Color'].default_value = (*color, 1)
        inputs['Emission Strength'].default_value = 1
        return mat

    def mesh(name, vertices, faces, materials):
        m = bpy.data.meshes.new(name)
        m.from_pydata(vertices, [], faces)
        for label, color in materials:
            m.materials.append(swatch(label, color))
        return add(name, m)

    def bevel(ob, width, segments, angle, profile=0.5):
        mod = ob.modifiers.new('Saved offset', 'BEVEL')
        mod.affect, mod.offset_type, mod.limit_method = 'EDGES', 'OFFSET', 'ANGLE'
        mod.profile_type = 'SUPERELLIPSE'
        mod.use_clamp_overlap = True
        mod.width, mod.segments, mod.angle_limit, mod.profile = width, segments, math.radians(angle), profile
        return mod

    cam = add('Edge Camera', bpy.data.cameras.new('Edge Lens'))
    cam.data.lens = 41
    cam.location = (0, 0, 7.0)
    scene.camera = cam

    # Three intersecting selected edges; short side makes the authored width
    # impossible without overlap clamping. Two faces plus generated bevels
    # have different material slots. The modifier is followed by shading only.
    bpy.ops.mesh.primitive_cube_add(size=2)
    cube = bpy.context.object
    cube.name = 'Clamped Five'
    for v in cube.data.vertices:
        v.co.x *= 0.79
        v.co.y *= 0.22
        v.co.z *= 0.58
    cube.location = (1.02, 0.28, 0.30)
    cube.rotation_euler = (0.51, -0.37, -0.31)
    palette = [('Caps', (1,0,0)), ('Sides', (0,1,0)), ('Five strips', (0,0,1))]
    for label, color in palette:
        cube.data.materials.append(swatch(label, color))
    for p in cube.data.polygons:
        p.material_index = int(abs(p.normal.z) < .5)
    bevel(cube, .48, 5, 35).material = 2
    cube.modifiers.new('Shading only', 'WEIGHTED_NORMAL')

    # Ridge with a shallow fold beyond it: only the high-angle edge changes.
    # The shape is open; unshared edges are not candidates for beveling.
    fold = mesh('Three Ridge', [(-1.94,-.76,-.24),(-1.26,-.76,.72),(-1.26,.80,.72),(-1.94,.80,-.24),
                                (-.62,-.76,-.22),(-.62,.80,-.22),(-.26,-.76,-.56),(-.26,.80,-.56)],
                [(0,1,2,3),(1,4,5,2),(4,6,7,5)],
                [('Left', (1,1,0)),('Right', (1,0,1)),('Shallow', (0,1,1))])
    for i, p in enumerate(fold.data.polygons):
        p.material_index = i
    disabled = fold.modifiers.new('Disabled Solidify', 'SOLIDIFY')
    disabled.show_viewport = disabled.show_render = False
    bevel(fold, .26, 3, 37, .60)

    # This surface lies in front of part of the rounded ridge but behind
    # the authored sharp ridge; a coverage-only comparison cannot detect it.
    mesh('Depth Witness', [(-1.62,-.42,.627),(-.91,-.42,.627),(-.91,.32,.627),(-1.62,.32,.627)],
         [(0,1,2,3)], [('Witness', (0,0,0))])
    mesh('Unsupported Width', [(1.1,-1.25,0),(1.6,-1.25,.15),(1.73,-.86,0),(1.0,-.86,0)],
         [(0,1,2,3)], [('Unsupported', (.5,0,0))])
    bevel(bpy.data.objects['Unsupported Width'], .12, 3, 35).offset_type = 'WIDTH'
    stack = mesh('Unsupported Stack', [(-2.1,-1.25,0),(-1.55,-1.25,0),(-1.55,-.92,0),(-2.1,-.92,0)],
                 [(0,1,2,3)], [('Stack', (0,.5,0))])
    stack.modifiers.new('Upstream Solidify', 'SOLIDIFY').thickness = .2
    bevel(stack, .12, 3, 35)

    def oracle():
        s, layer = bpy.context.scene, bpy.context.view_layer
        cam = s.camera
        graph = bpy.context.evaluated_depsgraph_get()
        objects = sorted((o for o in layer.objects if o.type == 'MESH'), key=lambda o: o.name)
        frame = cam.data.view_frame(scene=s)
        left, right = min(v.x/-v.z for v in frame), max(v.x/-v.z for v in frame)
        bottom, top = min(v.y/-v.z for v in frame), max(v.y/-v.z for v in frame)
        colors = {(28,31,38): 0}

        def snapshot(evaluated):
            entries = []
            for o in objects:
                inst = o.evaluated_get(graph) if evaluated and o.name in {'Clamped Five', 'Three Ridge'} else o
                m = inst.data
                m.calc_loop_triangles()
                pos = [inst.matrix_world @ v.co for v in m.vertices]
                per_slot = []
                for mat in m.materials:
                    rgb = mat.node_tree.nodes.get('Principled BSDF').inputs['Base Color'].default_value
                    color = tuple(round(255*(12.92*k if k < .0031308 else 1.055*k**(1/2.4)-.055)) for k in rgb[:3])
                    per_slot.append(colors.setdefault(color, len(colors)))
                tris = [tuple(t.vertices) for t in m.loop_triangles]
                slots = [per_slot[t.material_index] for t in m.loop_triangles]
                entries.append((BVHTree.FromPolygons(pos, tris, all_triangles=True), slots))
            rows = []
            for y in range(H):
                for x in range(W):
                    d = Vector((left+(x+.5)*(right-left)/W,top-(y+.5)*(top-bottom)/H,-1)).normalized()
                    hits = []
                    for i, (bvh, slots) in enumerate(entries, 1):
                        loc, _, j, distance = bvh.ray_cast(cam.matrix_world.translation, d)
                        if j is not None:
                            hits.append((distance, i, slots[j], cam.matrix_world.translation.z - loc.z))
                    rows.append(min(hits)[1:] if hits else (0, 0, 0))
            return rows

        bpy.context.view_layer.update()
        actual, base = snapshot(True), snapshot(False)
        counts = {o.name: sum(a[0] == i for a in actual) for i, o in enumerate(objects, 1)}
        witness = next(i for i, o in enumerate(objects, 1) if o.name == 'Depth Witness')
        gained = sum(a[0] == witness and b[0] != witness for a,b in zip(actual, base))
        assert gained >= 25 and all(counts.values()), (gained, counts)
        assert {colors[c] for c in ((0,0,255), (255,0,255), (0,255,255), (0,0,0))} <= {a[1] for a in actual}
        packed = b''.join(struct.pack('<BBfBBf', *a, *b) for a, b in zip(actual, base))
        return dict(scene=s.name, layer=layer.name, camera=cam.name, frame=s.frame_current,
                    width=W, height=H, names=[o.name for o in objects], colors=list(colors),
                    gained_witness=gained, rows=base64.b64encode(zlib.compress(packed)).decode('ascii'))

    bpy.ops.wm.save_as_mainfile(filepath=str(RAW), compress=False)
    bpy.ops.wm.save_as_mainfile(filepath=str(ZSTD), compress=True)
    assert ZSTD.read_bytes()[:4] == bytes.fromhex('28b52ffd')
    for p in (RAW, ZSTD):
        audit(p, 45)
    bpy.ops.wm.open_mainfile(filepath=str(RAW), use_scripts=False)
    expected = oracle()
    bpy.ops.wm.open_mainfile(filepath=str(ZSTD), use_scripts=False)
    assert oracle() == expected
    (ROOT / 'static-bevel-oracle.json').write_text(json.dumps(expected, indent=2) + '\n')


if __name__ == '__main__':
    if sys.argv[1:] == ['--check-paths']:
        for path in (RAW, ZSTD):
            audit(path, 45)
    else:
        assert not sys.argv[1:]
        author()

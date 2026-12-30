"""Author and reopen synthetic round POLY saves with bpy==4.5.3 (CPython 3.11).

Use HOME=/ and separate empty XDG_CONFIG_HOME, XDG_CACHE_HOME and XDG_DATA_HOME,
with no BLENDER_USER_* overrides. Run `python -I author_open_poly_45.py` in that
clean environment. `--check-paths` audits the saves without bpy. Authoring and
this audit require `zstd` on PATH; the CLI suite needs neither Blender nor zstd.
"""
import base64
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import zlib

ROOT = Path(__file__).resolve().parent
RAW = ROOT / 'open-poly-45.blend'
ZSTD = ROOT / 'open-poly-45-zstd.blend'
FIXED = ROOT / 'open-poly-45-fixed-zstd.blend'
DIR_SIZE = 1090
DIR = b'/\0' + b' ' * (DIR_SIZE - 3) + b'\0'
NAMES = ('Open tube', 'Rear card', 'Front card')


def audit_payload(raw):
    assert raw.startswith(b'BLENDER-v405')
    assert not re.search(rb'(?i)/(?:home|users|root|tmp|workspaces?)/|[a-z]:[\\/](?:users|workspaces?)[\\/]|(?:\.\./)+Desktop/', raw)
    blocks = []
    pos = 12
    while pos < len(raw):
        code, size, _, tag, count = struct.unpack_from('<4siQii', raw, pos)
        pos += 24
        assert 0 <= size <= len(raw) - pos
        blocks.append((code, tag, count, raw[pos:pos+size]))
        pos += size
    assert blocks[-1][0] == b'ENDB'
    (dna,) = [data for code, _, _, data in blocks if code == b'DNA1']
    pos = 4
    assert dna[:pos] == b'SDNA'

    def strings(tag):
        nonlocal pos
        assert dna[pos:pos+4] == tag
        count, = struct.unpack_from('<I', dna, pos+4)
        pos += 8
        values = []
        for _ in range(count):
            end = dna.index(b'\0', pos)
            values.append(dna[pos:end])
            pos = end+1
        pos = (pos+3) & ~3
        return values

    names, types = strings(b'NAME'), strings(b'TYPE')
    assert dna[pos:pos+4] == b'TLEN'
    sizes = struct.unpack_from(f'<{len(types)}H', dna, pos+4)
    pos = (pos+4+2*len(types)+3) & ~3
    assert dna[pos:pos+4] == b'STRC'
    count, = struct.unpack_from('<I', dna, pos+4)
    pos += 8
    for tag in range(count):
        ty, fields = struct.unpack_from('<HH', dna, pos)
        pos += 4
        if types[ty] != b'FileSelectParams':
            pos += 4*fields
            continue
        offset = 0
        for _ in range(fields):
            ft, fn = struct.unpack_from('<HH', dna, pos)
            pos += 4
            name = names[fn]
            width = 8 if name.startswith((b'*', b'(*')) else sizes[ft]
            for n in re.findall(rb'\[(\d+)\]', name):
                width *= int(n)
            if name.startswith(b'dir['):
                assert types[ft] == b'char' and width == DIR_SIZE
                (directory,) = [data[offset:offset+width] for _, t, n, data in blocks if t == tag and n == 1]
                assert directory == DIR
                print(f'FileSelectParams.dir offset={offset}, width={width}, full neutral padding; no private paths')
                return
            offset += width
    raise AssertionError('missing FileSelectParams.dir')


def audit():
    audit_payload(RAW.read_bytes())
    for path in (ZSTD, FIXED):
        assert path.read_bytes()[:4] == bytes.fromhex('28b52ffd')
        audit_payload(subprocess.check_output(['zstd', '-dc', path]))


def author(bpy):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0
    for screen in bpy.data.screens:
        for area in screen.areas:
            for space in area.spaces:
                if space.type == 'FILE_BROWSER' and space.params:
                    space.params.directory = b' ' * (DIR_SIZE - 1)
                    space.params.directory = b'/'
    scene = bpy.context.scene
    scene.sequence_editor_clear()
    scene.name = 'Tube Study'
    scene.render.resolution_x, scene.render.resolution_y = 242, 154
    scene.render.resolution_percentage = 100
    scene.render.filepath = '//'
    scene.frame_set(12, subframe=0.25)

    def obj(name, data=None):
        o = bpy.data.objects.new(name, data)
        scene.collection.objects.link(o)
        return o

    def tube(name, points):
        c = bpy.data.curves.new(name, 'CURVE')
        c.dimensions, c.twist_mode = '3D', 'MINIMUM'
        c.bevel_depth, c.bevel_resolution = .24, 3
        s = c.splines.new('POLY')
        s.points.add(len(points)-1)
        for p, xyz in zip(s.points, points):
            p.co, p.radius, p.tilt = (*xyz, 1), 1, 0
        return obj(name, c), s

    def card(name, x, y, z):
        d = bpy.data.meshes.new(name)
        d.from_pydata([(x[0], y[0], z), (x[1], y[0], z), (x[1], y[1], z), (x[0], y[1], z)], [], [(0, 1, 2, 3)])
        return obj(name, d)

    cam = obj('Tube Camera', bpy.data.cameras.new('Tube Optics'))
    cam.location.z = 8.0
    cam.data.lens = 47
    scene.camera = cam
    tube_obj, _ = tube(NAMES[0], [(-1.0, .34, 2.3), (-1.36, .44, .25), (-.46, -.27, .18),
                                (.62, .13, .52), (1.57, -.31, .06)])
    tube_obj.rotation_euler.z = .05
    tube_obj.scale = (1.06, .94, 1.0)
    card(NAMES[1], (-.79, .10), (-.57, .33), -.52)
    card(NAMES[2], (.22, .71), (-.43, .46), 1.02)

    def unsupported(name):
        return tube(name, [(-.6, -.92, .4), (.3, -.93, .6), (.9, -.98, .5)])

    unsupported('Capped')[0].data.use_fill_caps = True
    unsupported('Cyclic')[1].use_cyclic_u = True
    unsupported('Profile')[0].data.bevel_mode = 'PROFILE'
    unsupported('Tilt')[1].points[1].tilt = .3
    unsupported('Radius')[1].points[1].radius = .8
    unsupported('Parent')[0].parent = obj('Mount')
    animated, _ = unsupported('Animated')
    animated.keyframe_insert('location', frame=12)
    unsupported('Modified')[0].modifiers.new('Fallback check', 'SUBSURF')
    mixed, _ = unsupported('Mixed')
    s = mixed.data.splines.new('BEZIER')
    s.bezier_points.add(1)
    s.bezier_points[1].co.x = 1
    unsupported('Hidden')[0].hide_render = True
    bpy.ops.wm.save_as_mainfile(filepath=str(RAW), compress=False)
    bpy.ops.wm.save_as_mainfile(filepath=str(ZSTD), compress=True)
    bpy.data.objects.remove(cam, do_unlink=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(FIXED), compress=True)


def oracle(bpy):
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree

    scene = bpy.context.scene
    cam = scene.camera
    w, h = scene.render.resolution_x, scene.render.resolution_y
    frame = cam.data.view_frame(scene=scene)
    left, right = min(v.x/-v.z for v in frame), max(v.x/-v.z for v in frame)
    bottom, top = min(v.y/-v.z for v in frame), max(v.y/-v.z for v in frame)
    assert cam.matrix_world.to_3x3().is_identity

    def evaluated(name):
        obj = bpy.data.objects[name].evaluated_get(bpy.context.evaluated_depsgraph_get())
        me = obj.to_mesh()
        try:
            me.calc_loop_triangles()
            positions = [obj.matrix_world @ v.co for v in me.vertices]
            faces = [tuple(t.vertices) for t in me.loop_triangles]
            return BVHTree.FromPolygons(positions, faces, all_triangles=True), len(faces)
        finally:
            obj.to_mesh_clear()

    trees, triangles = zip(*(evaluated(name) for name in NAMES))
    curve = bpy.data.objects[NAMES[0]].data
    assert not curve.use_fill_caps
    curve.use_fill_caps = True  # counterfactual, never saved
    capped, capped_triangles = evaluated(NAMES[0])
    assert capped_triangles > triangles[0]

    def shade(normal):
        light = -.334*normal.x + .459*normal.y + .835*normal.z
        return int(105 + 125*max(0, min(1, light)))

    shades, mesh_only = bytearray(), bytearray()
    witnesses = {k: [] for k in ('curve_in_front', 'mesh_in_front', 'open_end')}
    for y in range(h):
        for x in range(w):
            ray = Vector((left+(x+.5)*(right-left)/w, top-(y+.5)*(top-bottom)/h, -1))
            origin = cam.matrix_world.translation + cam.data.clip_start*ray
            direction = ray.normalized()
            limit = (cam.data.clip_end-cam.data.clip_start)*ray.length
            hits = []
            for i, tree in enumerate(trees):
                _, normal, face, distance = tree.ray_cast(origin, direction, limit)
                if face is not None:
                    hits.append((distance, i, shade(normal)))
            hits.sort()
            mesh_hits = [hit for hit in hits if hit[1] != 0]
            winner = hits[0][2] if hits else 0
            shades.append(winner)
            mesh_only.append(mesh_hits[0][2] if mesh_hits else 0)
            if len(hits) > 1 and any(hit[1] == 0 for hit in hits):
                other = next(hit for hit in hits if hit[1] != hits[0][1])
                if abs(winner-other[2]) >= 12 and other[0]-hits[0][0] > .1:
                    k = 'curve_in_front' if hits[0][1] == 0 else 'mesh_in_front'
                    witnesses[k].append(y*w+x)
            _, normal, face, distance = capped.ray_cast(origin, direction, limit)
            if face is not None and (not hits or hits[0][0] > distance+.1) and abs(winner-shade(normal)) >= 12:
                witnesses['open_end'].append(y*w+x)
    assert all(len(indices) >= 20 for indices in witnesses.values()), {k: len(v) for k,v in witnesses.items()}

    def encode(data):
        return base64.b64encode(zlib.compress(data)).decode('ascii')

    return dict(width=w, height=h, triangles=dict(zip(NAMES, triangles)),
                shades=encode(shades), mesh_only=encode(mesh_only), witnesses=witnesses)


if __name__ == '__main__':
    if sys.argv[1:] == ['--check-paths']:
        audit()
        sys.exit()
    assert not sys.argv[1:] and os.environ.get('HOME') == '/'
    dirs = [Path(os.environ[k]) for k in ('XDG_CONFIG_HOME', 'XDG_CACHE_HOME', 'XDG_DATA_HOME')]
    assert len(set(dirs)) == 3 and all(d.is_absolute() and d.is_dir() and not any(d.iterdir()) for d in dirs)
    assert not any(key.startswith('BLENDER_USER_') for key in os.environ)
    import bpy
    assert bpy.app.version == (4, 5, 3), bpy.app.version_string
    author(bpy)
    audit()
    bpy.ops.wm.open_mainfile(filepath=str(RAW), use_scripts=False)
    expected = oracle(bpy)
    bpy.ops.wm.open_mainfile(filepath=str(ZSTD), use_scripts=False)
    assert oracle(bpy) == expected
    bpy.ops.wm.open_mainfile(filepath=str(FIXED), use_scripts=False)
    assert bpy.context.scene.camera is None and bpy.data.objects[NAMES[0]].type == 'CURVE'
    print({k: len(v) for k, v in expected['witnesses'].items()}, expected['triangles'])
    (ROOT / 'open-poly-45-oracle.json').write_text(json.dumps(expected, separators=(',', ':'), sort_keys=True) + '\n')

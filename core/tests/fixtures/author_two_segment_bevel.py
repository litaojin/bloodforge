"""Author with bpy 4.5.3 or 5.2.3 and zstandard, cwd=/, HOME=/,
separate empty XDG_CONFIG_HOME, XDG_DATA_HOME, and XDG_CACHE_HOME.
Pass --check-paths to audit without Blender. No private inputs.
"""
import base64
import io
import json
import math
import os
from pathlib import Path
import re
import struct
import sys
import zlib

import zstandard

sys.path.insert(0, str(Path(__file__).resolve().parent))
from author_packed_color import audit, png
from author_static_beauty import schema

ROOT = Path(__file__).resolve().parent
W, H = 264, 165
VARIANTS = (2, 0, 1, 3, 5)
TILE = '//bevel-chart.png'
BLUE = (0, 0, 255)


def files(version):
    return [ROOT / f'two-segment-bevel-{version}{suffix}.blend' for suffix in ('', '-zstd')]


def check_paths(path, version):
    raw = path.read_bytes()
    assert not re.search(rb'(?i)/(?:home|users|root|tmp|workspaces?)/|[a-z]:[\\/](?:users|workspaces?)[\\/]|(?:\.\./)+Desktop/', raw)
    assert os.fsencode(ROOT) not in raw
    audit(str(version), path)
    payload = raw
    if raw.startswith(bytes.fromhex('28b52ffd')):
        with zstandard.ZstdDecompressor().stream_reader(io.BytesIO(raw), read_across_frames=True) as reader:
            payload = reader.read(2_000_001)
        assert len(payload) <= 2_000_000
    dna, blocks = schema(payload, version)
    assert not any(code[:2] in {b'LI', b'TX'} for code in blocks)
    _, image, count = blocks[b'IM\0\0'][0]
    assert len(blocks[b'IM\0\0']) == count == 1
    at, width, kind, is_ptr = dna['Image']['name']
    assert kind == 'char' and not is_ptr
    encoded = TILE.encode()
    assert image[at:at+width] == encoded.ljust(width, b'\0')
    packed_file, = [data for _, data, _ in blocks[b'DATA'] if encoded in data]
    at, width, kind, is_ptr = dna['ImagePackedFile']['filepath']
    assert kind == 'char' and not is_ptr
    field = packed_file[at:at+width]
    assert field.startswith(encoded+b'\0') and set(field[len(encoded)+1:]) <= {0, 32}
    assert payload.count(encoded) == 2
    at, width, _, _ = dna['FileGlobal']['filename']
    assert blocks[b'GLOB'][0][1][at:at+width] == bytes(width)
    at, _, _, _ = dna['Scene']['r']
    offset, width, _, _ = dna['RenderData']['pic']
    field = blocks[b'SC\0\0'][0][1][at+offset:at+offset+width]
    assert field[:2] == b'/\0' and set(field[2:]) <= {0, 32}


def author():
    assert Path.cwd() == Path('/') and os.environ.get('HOME') == '/'
    dirs = [Path(os.environ[k]) for k in ('XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_CACHE_HOME')]
    assert len({d.resolve() for d in dirs}) == 3 and all(d.is_absolute() and not any(d.iterdir()) for d in dirs)
    assert not any(k.startswith('BLENDER_USER_') for k in os.environ)
    import bpy
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree

    assert bpy.app.version in ((4, 5, 3), (5, 2, 3)), bpy.app.version_string
    version = bpy.app.version[0]*10 + bpy.app.version[1]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0
    for screen in bpy.data.screens:
        for area in screen.areas:
            for space in area.spaces:
                if space.type == 'FILE_BROWSER' and space.params:
                    space.params.directory = b' ' * ({45: 1090, 52: 1282}[version]-1)
                    space.params.directory = b'/'
    scene = bpy.context.scene
    scene.name = 'Two Segment Study'
    bpy.context.window.view_layer.name = 'Edge Study'
    scene.sequence_editor_clear()
    scene.render.filepath = ' ' * 1023
    scene.render.filepath = '/'
    scene.render.engine = 'CYCLES'
    scene.render.resolution_x, scene.render.resolution_y = W, H
    scene.render.resolution_percentage = 100
    scene.frame_set(21)

    def add(name, data):
        ob = bpy.data.objects.new(name, data)
        scene.collection.objects.link(ob)
        return ob

    def swatch(label, color):
        mat = bpy.data.materials.new(label)
        if version == 45:
            mat.use_nodes = True
        inputs = mat.node_tree.nodes.get('Principled BSDF').inputs
        inputs['Base Color'].default_value = (*color, 1)
        inputs['Emission Color'].default_value = (*color, 1)
        inputs['Emission Strength'].default_value = 1
        return mat

    def mesh(name, vertices, faces, materials):
        m = bpy.data.meshes.new(name)
        m.from_pydata(vertices, [], faces)
        for label, color in materials:
            m.materials.append(swatch(label, color))
        return add(name, m)

    def bevel(ob, width, segments=2, profile=.5):
        mod = ob.modifiers.new('Saved bevel', 'BEVEL')
        mod.affect, mod.offset_type, mod.limit_method = 'EDGES', 'OFFSET', 'ANGLE'
        mod.use_clamp_overlap = True
        mod.width, mod.segments, mod.angle_limit, mod.profile = width, segments, math.radians(37), profile
        return mod

    cam = add('Study Camera', bpy.data.cameras.new('Study Lens'))
    cam.data.lens = 41
    cam.location = (0, 0, 7)
    scene.camera = cam

    bpy.ops.mesh.primitive_cube_add(size=2)
    cube = bpy.context.object
    cube.name = 'Two Segment Corner'
    for v in cube.data.vertices:
        v.co.x *= .86
        v.co.y *= .68
        v.co.z *= .77
    cube.location = (1.09, .12, 0)
    cube.rotation_euler = (.51, -.51, -.31)
    for label, color in [('Cap', (1,0,0)), ('Side', (0,1,0)), ('Override', (0,0,1))]:
        cube.data.materials.append(swatch(label, color))
    for p in cube.data.polygons:
        p.material_index = int(abs(p.normal.z) < .5)
    # Only the generated faces use this packed chart. A missing UV, a wrong
    # layer, or a socket fallback cannot produce blue on those faces.
    uv = cube.data.uv_layers.new(name='Bevel chart')
    for loop in uv.uv:
        loop.vector = (.25, .75)
    uv.active_render = True
    image = bpy.data.images.new('Bevel tile', 2, 2)
    image.source, image.filepath = 'FILE', TILE
    packed = png(((BLUE, (255,0,0)), ((0,255,0), (255,255,0))))
    image.pack(data=packed, data_len=len(packed))
    packed_file, = image.packed_files
    packed_file.filepath = ' ' * 1023
    packed_file.filepath = TILE
    image.colorspace_settings.name = 'sRGB'
    tree = cube.data.materials[2].node_tree
    base = tree.nodes.get('Principled BSDF').inputs['Base Color']
    base.default_value = (1, 0, 1, 1)
    texture = tree.nodes.new('ShaderNodeTexImage')
    texture.image = image
    tree.links.new(texture.outputs['Color'], base)
    bevel(cube, .47).material = 2

    # An open ridge with a second, below-limit fold and a non-circular profile.
    ridge = mesh('Two Segment Ridge', [(-1.94,-.76,-.24),(-1.26,-.76,.72),(-1.26,.80,.72),(-1.94,.80,-.24),
                                       (-.62,-.76,-.22),(-.62,.80,-.22),(-.26,-.76,-.56),(-.26,.80,-.56)],
                 [(0,1,2,3),(1,4,5,2),(4,6,7,5)],
                 [('Left', (1,1,0)), ('Right', (1,0,1)), ('Shallow', (0,1,1))])
    for i, p in enumerate(ridge.data.polygons):
        p.material_index = i
    bevel(ridge, .43, profile=.63)
    # Black is a distinct nearest-surface witness, not the Clay/Color background.
    mesh('Depth Witness', [(-1.62,-.45,.638),(-.89,-.45,.638),(-.89,.38,.638),(-1.62,.38,.638)],
         [(0,1,2,3)], [('Witness', (0,0,0))])
    control = mesh('Unsupported Six', [(-1.3,-1.45,0),(-.9,-1.45,.2),(-.9,-1.04,.2),(-1.3,-1.04,0),
                                       (-.50,-1.45,0),(-.50,-1.04,0)],
                   [(0,1,2,3),(1,4,5,2)], [('Control', (1,1,1))])
    bevel(control, .17, segments=6)

    def oracle():
        s, layer = bpy.context.scene, bpy.context.view_layer
        cam = s.camera
        targets = {layer.objects[name].name: layer.objects[name].modifiers[0]
                   for name in ('Two Segment Corner', 'Two Segment Ridge')}
        objects = sorted((o for o in layer.objects if o.type == 'MESH'), key=lambda o: o.name)
        frame = cam.data.view_frame(scene=s)
        left, right = min(v.x/-v.z for v in frame), max(v.x/-v.z for v in frame)
        bottom, top = min(v.y/-v.z for v in frame), max(v.y/-v.z for v in frame)
        rays = [Vector((left+(x+.5)*(right-left)/W, top-(y+.5)*(top-bottom)/H, -1)).normalized()
                for y in range(H) for x in range(W)]
        def slot_color(material):
            base = material.node_tree.nodes.get('Principled BSDF').inputs['Base Color']
            if base.is_linked:
                assert material.name == 'Override' and base.links[0].from_node.image.filepath == TILE
                return BLUE  # Generated chart is constant at the upper-left texel center.
            return tuple(round(k*255) for k in base.default_value[:3])

        palette = [(28,31,38)] + sorted({slot_color(m) for o in objects for m in o.data.materials})

        def snapshot(segments):
            layer.update()
            graph = bpy.context.evaluated_depsgraph_get()
            entries = []
            for o in objects:
                inst = o.evaluated_get(graph) if segments and o.name in targets else o
                m = inst.data
                m.calc_loop_triangles()
                pos = [inst.matrix_world @ v.co for v in m.vertices]
                slots = [palette.index(slot_color(mat)) for mat in m.materials]
                tris = [tuple(t.vertices) for t in m.loop_triangles]
                entries.append((BVHTree.FromPolygons(pos, tris, all_triangles=True),
                                [slots[t.material_index] for t in m.loop_triangles], len(tris)))
            rows = []
            for direction in rays:
                hits = []
                for i, (bvh, slots, _) in enumerate(entries, 1):
                    loc, _, j, distance = bvh.ray_cast(cam.matrix_world.translation, direction)
                    if j is not None:
                        hits.append((distance, i, slots[j], cam.matrix_world.translation.z-loc.z))
                rows.append(min(hits)[1:] if hits else (0, 0, 0))
            payload = b''.join(struct.pack('<BBf', *row) for row in rows)
            return dict(triangles=sum(entry[2] for entry in entries),
                        rows=base64.b64encode(zlib.compress(payload, 9)).decode('ascii'))

        assert all(m.segments == 2 for m in targets.values())
        variants = {}
        for n in VARIANTS:
            if n:
                for m in targets.values():
                    m.segments = n
            variants[str(n)] = snapshot(n)
        return dict(width=W, height=H, scene=s.name, layer=layer.name, camera=cam.name,
                    frame=s.frame_current, names=[o.name for o in objects], colors=palette, variants=variants)

    raw, zstd = files(version)
    bpy.ops.wm.save_as_mainfile(filepath=str(raw), compress=False)
    bpy.ops.wm.save_as_mainfile(filepath=str(zstd), compress=True)
    assert zstd.read_bytes().startswith(bytes.fromhex('28b52ffd'))
    for path in (raw, zstd):
        check_paths(path, version)
    bpy.ops.wm.open_mainfile(filepath=str(raw), use_scripts=False)
    expected = oracle()
    bpy.ops.wm.open_mainfile(filepath=str(zstd), use_scripts=False)
    assert oracle() == expected
    reference = ROOT / 'two-segment-bevel-oracle.json'
    if reference.exists():
        assert json.loads(reference.read_text()) == json.loads(json.dumps(expected))
    else:
        reference.write_text(json.dumps(expected, indent=2)+'\n')


if __name__ == '__main__':
    if sys.argv[1:] == ['--check-paths']:
        for version in (45, 52):
            for path in files(version):
                check_paths(path, version)
    else:
        assert not sys.argv[1:]
        author()

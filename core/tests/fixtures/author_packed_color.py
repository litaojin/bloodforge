"""Generate self-authored packed Color fixtures using bpy 4.5.3 and 5.2.3.

Run with Python -I and HOME=/, from a neutral working directory, with distinct
empty XDG_CONFIG_HOME, XDG_CACHE_HOME and XDG_DATA_HOME. Authoring and --audit
require the standard library and zstandard; --audit does not import Blender.
"""
import base64
import json
import math
import os
from pathlib import Path
import re
import struct
import sys
import zlib

ROOT = Path(__file__).resolve().parent
HEAD = {'45': b'BLENDER-v405', '52': b'BLENDER17-01v0502'}
TILES = (((205, 97, 43), (69, 179, 132)), ((43, 81, 224), (151, 119, 73)))
SECOND = (((36, 196, 93), (114, 63, 184)), ((199, 84, 133), (87, 162, 50)))


def audit(tag, path):
    data = path.read_bytes()
    if path.stem.endswith('-zstd'):
        import io
        import zstandard
        assert data.startswith(bytes.fromhex('28b52ffd'))
        with zstandard.ZstdDecompressor().stream_reader(io.BytesIO(data), read_across_frames=True) as reader:
            data = reader.read(4 * 1024 * 1024 + 1)
        assert len(data) <= 4 * 1024 * 1024
    assert data.startswith(HEAD[tag])
    assert os.fsencode(ROOT) not in data
    assert not re.search(rb'(?i)/(?:home|users|root|workspaces?|tmp)/|[a-z]:[\\/](?:users|workspaces?)[\\/]|(?:\.\./)+Desktop/', data)
    pos = len(HEAD[tag])
    header = struct.Struct('<4siQii' if tag == '45' else '<4siQqq')
    blocks = []
    while True:
        code, a, _, b, count = header.unpack_from(data, pos)
        length, dna = (a, b) if tag == '45' else (b, a)
        pos += header.size
        assert 0 <= length <= len(data) - pos
        if code == b'ENDB':
            break
        blocks.append((code, dna, count, data[pos:pos+length]))
        pos += length
    assert pos == len(data)
    schema, = (payload for code, _, _, payload in blocks if code == b'DNA1')
    offset = 4
    assert schema[:4] == b'SDNA'

    def names(label):
        nonlocal offset
        assert schema[offset:offset+4] == label
        n, = struct.unpack_from('<I', schema, offset+4)
        words = schema[offset+8:].split(b'\0', n)[:n]
        offset = (offset + 8 + sum(len(w)+1 for w in words) + 3) & ~3
        return words

    fields, types = names(b'NAME'), names(b'TYPE')
    assert schema[offset:offset+4] == b'TLEN'
    sizes = struct.unpack_from(f'<{len(types)}H', schema, offset+4)
    offset = (offset + 4 + len(types)*2 + 3) & ~3
    assert schema[offset:offset+4] == b'STRC'
    n, = struct.unpack_from('<I', schema, offset+4)
    offset += 8
    layout = None
    for index in range(n):
        kind, num = struct.unpack_from('<HH', schema, offset)
        offset += 4
        if types[kind] == b'FileSelectParams':
            at = 0
            for member, field in struct.iter_unpack('<HH', schema[offset:offset+4*num]):
                name = fields[field]
                width = (8 if b'*' in name else sizes[member]) * math.prod(map(int, re.findall(rb'\[(\d+)\]', name)))
                if name.startswith(b'dir['):
                    assert layout is None and types[member] == b'char'
                    layout = (index, sizes[kind], at, width)
                at += width
            assert at == sizes[kind]
        offset += 4*num
    index, stride, at, width = layout
    assert width == {'45': 1090, '52': 1282}[tag]
    found = 0
    for _, dna, count, payload in blocks:
        if dna != index:
            continue
        assert len(payload) == count * stride
        for row in range(count):
            start = row*stride + at
            directory = payload[start:start+width]
            assert directory[:2] == b'/\0' and set(directory[2:]) <= {0, 32}
            found += 1
    assert found > 0
    print(f'{path.name}: {found} full-width directory fields ({width} bytes) audited')


def fixture_files(tag):
    return [ROOT / f'packed-color-{tag}{suffix}.blend' for suffix in (('', '-zstd') if tag == '45' else ('',))]


def png(tiles):
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind+data))
    rows = b''.join(b'\0' + bytes(c for p in row for c in p) for row in tiles)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 2, 2, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(rows)) + chunk(b'IEND', b'')


def linear(c):
    v = c/255
    return v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4


def srgb(x):
    return math.floor(255*(12.92*x if x <= .0031308 else 1.055*x**(1/2.4)-.055)+.5)


def sample(tiles, u, v):
    x, y = 2*(u % 1)-.5, 2*(1-v % 1)-.5
    ix, iy = math.floor(x), math.floor(y)
    return [srgb(sum(linear(tiles[(iy+j) % 2][(ix+i) % 2][c]) * (1-abs(x-ix-i)) * (1-abs(y-iy-j))
                     for i in range(2) for j in range(2))) for c in range(3)]


def author():
    if sys.argv[1:] or os.environ.get('HOME') != '/':
        sys.exit('Use the clean authoring environment documented above.')
    dirs = [Path(os.environ.get('XDG_'+kind+'_HOME', '')) for kind in ('CONFIG', 'CACHE', 'DATA')]
    assert all(d.is_absolute() and d.is_dir() and not any(d.iterdir()) for d in dirs)
    assert len(set(map(Path.resolve, dirs))) == 3
    assert not any(key.startswith('BLENDER_USER_') for key in os.environ)
    import bpy
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree

    tag, width = {(4, 5, 3): ('45', 1090), (5, 2, 3): ('52', 1282)}[bpy.app.version]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0
    for screen in bpy.data.screens:
        for area in screen.areas:
            for space in area.spaces:
                if space.type == 'FILE_BROWSER' and space.params:
                    space.params.directory = b' ' * (width - 1)
                    space.params.directory = b'/'
    scene = bpy.context.scene
    scene.name = 'Packed Color Plates'
    scene.sequence_editor_clear()
    scene.render.filepath = '/'
    scene.render.engine = 'CYCLES'
    scene.render.resolution_x, scene.render.resolution_y = 144, 96
    scene.frame_set(9)
    cam = bpy.data.objects.new('Saved Camera', bpy.data.cameras.new('Perspective'))
    cam.location = (0, 0, 6)
    cam.data.lens = 36
    scene.collection.objects.link(cam)
    scene.camera = cam

    def image(name, tiles, colorspace='sRGB', packed=True):
        name_on_disk = 'absent-fixture-image.png'
        payload = png(tiles)
        # Only the authored bytes go in the file: no external image need exist.
        value = bpy.data.images.new(name, 2, 2)
        value.source = 'FILE'
        value.filepath = '//' + name_on_disk
        if packed:
            value.pack(data=payload, data_len=len(payload))
        value.colorspace_settings.name = colorspace
        return value

    shared = image('Shared chart', TILES)
    secondary = image('Independent chart', SECOND)
    noncolor = image('Raw chart', TILES, 'Non-Color')
    external = image('External chart', TILES, packed=False)

    def material(name, img, base, coord=None):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        m.diffuse_color = (.7, .1, .6, 1)
        tree = m.node_tree
        base_socket = tree.nodes.get('Principled BSDF').inputs['Base Color']
        base_socket.default_value = (*base, 1)
        node = tree.nodes.new('ShaderNodeTexImage')
        node.image = img
        tree.links.new(node.outputs['Color' if coord != 'Alpha' else 'Alpha'], base_socket)
        if coord in ('UV', 'Generated'):
            texcoord = tree.nodes.new('ShaderNodeTexCoord')
            tree.links.new(texcoord.outputs[coord], node.inputs['Vector'])
        if coord == 'Named':
            uvmap = tree.nodes.new('ShaderNodeUVMap')
            uvmap.uv_map = 'Missing chart layer'
            tree.links.new(uvmap.outputs['UV'], node.inputs['Vector'])
        return m

    implicit = material('Implicit UV chart', shared, (.82, .025, .01))
    explicit = material('Explicit UV chart', shared, (.02, .07, .8), 'UV')
    generated = material('Generated coordinates', shared, (.55, .025, .42), 'Generated')
    raw = material('Non-color binding', noncolor, (.02, .64, .36))
    named = material('Missing named layer', shared, (.45, .21, .03), 'Named')
    linked = material('Unpacked file binding', external, (.07, .22, .72))
    other = material('Second image chart', secondary, (.6, .09, .025))
    alpha = material('Alpha binding', shared, (.09, .52, .72), 'Alpha')

    def grid(name, left, bottom, materials, charts=True):
        # Adjacent quads share vertex IDs but have independently assigned loops.
        n = len(materials)
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata([(left+i*1.25, bottom+y, (i%3)*.18) for y in (0, 1.4) for i in range(n+1)], [],
                         [(i, i+1, i+n+2, i+n+1) for i in range(n)])
        o = bpy.data.objects.new(name, mesh)
        scene.collection.objects.link(o)
        for m in materials:
            mesh.materials.append(m)
        for p in mesh.polygons:
            p.material_index = p.index
        if charts:
            # Editor-active layer is deliberately not the render layer.
            decoy = mesh.uv_layers.new(name='Editor-only decoy', do_init=False)
            render = mesh.uv_layers.new(name='Render chart', do_init=False)
            for loop in mesh.loops:
                decoy.uv[loop.index].vector = (.75, .25)
            for p in mesh.polygons:
                a, b = (.02, .92) if p.index % 2 == 0 else (.79, -.09)
                for i, uv in zip(p.loop_indices, ((a,.04), (b,.04), (b,.91), (a,.91))):
                    render.uv[i].vector = uv
            mesh.uv_layers.active = decoy
            render.active_render = True

    grid('A shared-corner charts', -2.5, .21, [implicit, implicit, explicit, generated])
    grid('B unsupported and independent charts', -2.5, -1.57, [raw, named, linked, alpha])
    grid('C no UV', 1.5, -1.92, [implicit], False)
    grid('D second image', -3.9, -1.13, [other])
    grid('E reused texture after second decode', -3.9, .35, [explicit])

    def oracle():
        s = bpy.context.scene
        cam = s.camera
        w, h = s.render.resolution_x, s.render.resolution_y
        slopes = [(v.x/-v.z, v.y/-v.z) for v in cam.data.view_frame(scene=s)]
        lo, hi = min(x for x,y in slopes), max(x for x,y in slopes)
        bot, top = min(y for x,y in slopes), max(y for x,y in slopes)
        tris, vertices, painters, labels = [], [], [], ['background']
        for o in sorted((o for o in s.objects if o.type == 'MESH'), key=lambda o:o.name):
            mesh = o.data
            mesh.calc_loop_triangles()
            layer = next((v for v in mesh.uv_layers if v.active_render), None)
            if layer:
                assert layer.name == 'Render chart' and mesh.uv_layers.active.name == 'Editor-only decoy'
            for tri in mesh.loop_triangles:
                verts = [o.matrix_world @ mesh.vertices[i].co for i in tri.vertices]
                tris.append(tuple(range(len(vertices), len(vertices)+3)))
                vertices.extend(verts)
                m = o.material_slots[mesh.polygons[tri.polygon_index].material_index].material
                base = m.node_tree.get_output_node(s.render.engine).inputs['Surface'].links[0].from_node.inputs['Base Color']
                edge = base.links[0]
                tex = edge.from_node
                link = tex.inputs['Vector'].links
                uv = not link or (link[0].from_node.type == 'TEX_COORD' and link[0].from_socket.identifier == 'UV')
                chart = None
                if layer and uv and edge.from_socket.identifier == 'Color' and tex.image.colorspace_settings.name == 'sRGB' and tex.image.packed_file:
                    chart = TILES if tex.image.name == 'Shared chart' else SECOND
                    assert tex.image.packed_file.data == png(chart)
                label = o.name + '/' + str(tri.polygon_index) + '/' + m.name
                if label not in labels:
                    labels.append(label)
                painters.append((verts, [tuple(layer.uv[i].vector) for i in tri.loops] if chart else None,
                                 chart, [srgb(c) for c in base.default_value[:3]], labels.index(label)))
        tree = BVHTree.FromPolygons(vertices, tris, all_triangles=True)
        rgb, owners = bytearray(), bytearray()
        for y in range(h):
            for x in range(w):
                ray = cam.matrix_world.to_3x3() @ Vector((lo+(x+.5)*(hi-lo)/w, top-(y+.5)*(top-bot)/h, -1))
                hit, _, i, _ = tree.ray_cast(cam.matrix_world.translation, ray.normalized())
                if i is None:
                    rgb.extend((28,31,38))
                    owners.append(0)
                    continue
                verts, uv, chart, base, owner = painters[i]
                owners.append(owner)
                if chart:
                    first, second, off = verts[1]-verts[0], verts[2]-verts[0], hit-verts[0]
                    normal = first.cross(second)
                    b = off.cross(second).dot(normal)/normal.length_squared
                    c = first.cross(off).dot(normal)/normal.length_squared
                    u, v = ((1-b-c)*uv[0][k]+b*uv[1][k]+c*uv[2][k] for k in range(2))
                    rgb.extend(sample(chart, u, v))
                else:
                    rgb.extend(base)
        assert all(owners.count(i) > 150 for i in range(1, len(labels)))
        return dict(width=w, height=h, labels=labels, rgb=encode(rgb), owners=encode(owners))

    def encode(data):
        return base64.b64encode(zlib.compress(data, level=9)).decode('ascii')

    reports = []
    for i, path in enumerate(fixture_files(tag)):
        bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=bool(i))
        audit(tag, path)
    for path in fixture_files(tag):
        bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False)
        reports.append(oracle())
    assert all(r == reports[0] for r in reports)
    expected = ROOT / 'packed-color-oracle.json'
    if expected.exists():
        assert json.loads(expected.read_text()) == reports[0], 'independent reopened version mismatch'
    else:
        expected.write_text(json.dumps(reports[0], indent=2) + '\n')


if __name__ == '__main__':
    if sys.argv[1:] == ['--audit']:
        for tag in HEAD:
            for path in fixture_files(tag):
                audit(tag, path)
    else:
        author()

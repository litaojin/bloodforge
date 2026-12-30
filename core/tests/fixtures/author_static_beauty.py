"""Generate synthetic saved Beauty fixtures and an independent reopen oracle.

Run with bpy 4.5.3 and 5.2.3 (plus zstandard), using Python -I from `/`, with
HOME=/ and separate empty XDG_CONFIG_HOME, XDG_CACHE_HOME, XDG_DATA_HOME.
`--check-paths` audits every raw/decompressed fixture without bpy.
"""
import io
import json
import math
import os
from pathlib import Path
import re
import struct
import sys

import zstandard

ROOT = Path(__file__).resolve().parent
HEADERS = {45: b'BLENDER-v405', 52: b'BLENDER17-01v0502'}


def schema(data, version):
    """Resolve serialized field offsets and widths (not ctypes host layouts)."""
    little = version == 45
    header = HEADERS[version]
    assert data.startswith(header)
    fmt = struct.Struct('<4siQii' if little else '<4siQqq')
    blocks = {}
    pos = len(header)
    while pos + fmt.size <= len(data):
        code, a, _, b, count = fmt.unpack_from(data, pos)
        length, index = (a, b) if little else (b, a)
        pos += fmt.size
        assert 0 <= length <= len(data) - pos
        if code == b'ENDB':
            break
        blocks.setdefault(code, []).append((index, data[pos:pos+length], count))
        pos += length
    dna = blocks[b'DNA1'][0][1]
    pos = 4
    strings = []
    for label in (b'NAME', b'TYPE'):
        assert dna[pos:pos+4] == label
        count, = struct.unpack_from('<I', dna, pos+4)
        pos += 8
        values = dna[pos:].split(b'\0', count)[:count]
        strings.append([x.decode('ascii') for x in values])
        pos = (pos + sum(len(x)+1 for x in values) + 3) & ~3
    names, types = strings
    assert dna[pos:pos+4] == b'TLEN'
    widths = struct.unpack_from(f'<{len(types)}H', dna, pos+4)
    pos = (pos + 4 + 2*len(types) + 3) & ~3
    assert dna[pos:pos+4] == b'STRC'
    count, = struct.unpack_from('<I', dna, pos+4)
    pos += 8
    layout = {}
    for index in range(count):
        typ, members = struct.unpack_from('<HH', dna, pos)
        pos += 4
        offset = 0
        fields = {}
        for _ in range(members):
            field, declaration = struct.unpack_from('<HH', dna, pos)
            pos += 4
            name = names[declaration]
            is_ptr = '*' in name.partition('[')[0]
            size = (8 if is_ptr else widths[field]) * math.prod(map(int, re.findall(r'\[(\d+)\]', name)))
            fields[name.lstrip('*').split('[')[0]] = (offset, size, types[field], is_ptr)
            offset += size
        if types[typ] == 'FileSelectParams':
            assert offset == widths[typ]
            fields['_record'] = (index, offset)
        layout[types[typ]] = fields
    return layout, blocks


def audit(path, version):
    source = path.read_bytes()
    data = source
    if data.startswith(bytes.fromhex('28b52ffd')):
        with zstandard.ZstdDecompressor().stream_reader(io.BytesIO(data), read_across_frames=True) as reader:
            data = reader.read(2_000_001)
        assert len(data) <= 2_000_000
    assert not re.search(rb'(?i)/(?:home|users|root|workspaces?|tmp)/|[a-z]:[\\/](?:users|workspaces?)[\\/]|(?:\.\./)+Desktop/', data)
    assert os.fsencode(ROOT) not in data
    dna, blocks = schema(data, version)
    assert not any(code[:2] in {b'LI', b'IM'} for code in blocks)
    directory, width, kind, ptr = dna['FileSelectParams']['dir']
    assert kind == 'char' and not ptr and width == {45: 1090, 52: 1282}[version]
    params, stride = dna['FileSelectParams']['_record']
    scanned = 0
    for rows in blocks.values():
        for index, payload, count in rows:
            if index != params:
                continue
            assert len(payload) == count * stride
            for row in range(count):
                start = row*stride + directory
                field = payload[start:start+width]
                assert field[:2] == b'/\0' and set(field[2:]) <= {0, 32}
                scanned += 1
    assert scanned > 0
    # Print declared names/types/widths, without any authored path or payload.
    light = dna['Lamp']
    fields = ['type', 'mode', 'r', 'g', 'b', 'exposure', 'radius', 'sun_angle', 'area_shape',
              'area_size', 'area_sizey', 'area_spread', 'nodetree']
    fields += sorted(name for name in light if name.startswith('energy'))
    def shape(record, names):
        return {name: (record[name][1], record[name][2]) for name in names}
    print(path.name, 'FileSelectParams.dir', scanned, 'rows of width', width, 'Lamp', shape(light, fields),
          'World', shape(dna['World'], ['use_nodes', 'horr', 'horg', 'horb', 'nodetree']))


def author():
    import bpy
    from bpy_extras.object_utils import world_to_camera_view
    from mathutils import Vector

    version = {(4, 5, 3): 45, (5, 2, 3): 52}[bpy.app.version]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0
    for screen in bpy.data.screens:
        for area in screen.areas:
            for space in area.spaces:
                if space.type == 'FILE_BROWSER' and space.params:
                    space.params.directory = b' ' * ({45: 1090, 52: 1282}[version] - 1)
                    space.params.directory = b'/'
    scene = bpy.context.scene
    scene.name = 'Shadow Study'
    layer = scene.view_layers.new('Saved Lighting')
    bpy.context.window.view_layer = layer
    scene.sequence_editor_clear()
    scene.render.filepath = '/'
    # Color would use the saved engine; Beauty must still select Cycles.
    scene.render.engine = 'BLENDER_EEVEE_NEXT' if version == 45 else 'BLENDER_EEVEE'
    scene.render.resolution_x, scene.render.resolution_y = 96, 64
    scene.render.pixel_aspect_x = 1.2
    scene.frame_set(23, subframe=.25)

    def obj(name, data=None):
        o = bpy.data.objects.new(name, data)
        scene.collection.objects.link(o)
        return o

    def material(name, base, emission=None):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        node = m.node_tree.nodes.get('Principled BSDF')
        node.inputs['Base Color'].default_value = (*base, 1)
        node.inputs['Roughness'].default_value = .95
        if emission:
            node.inputs['Emission Color'].default_value = (*emission, 1)
            node.inputs['Emission Strength'].default_value = .6
            # An active Eevee-only output would make the caster green in Beauty.
            cycle = m.node_tree.nodes.new('ShaderNodeOutputMaterial')
            cycle.target = 'CYCLES'
            m.node_tree.links.new(node.outputs[0], cycle.inputs['Surface'])
            eevee = m.node_tree.get_output_node('ALL')
            eevee.target = 'EEVEE'
            alt = m.node_tree.nodes.new('ShaderNodeBsdfPrincipled')
            alt.inputs['Emission Color'].default_value = (0, 1, 0, 1)
            alt.inputs['Emission Strength'].default_value = 2
            m.node_tree.links.new(alt.outputs[0], eevee.inputs['Surface'])
            eevee.is_active_output = True
            assert m.node_tree.get_output_node('CYCLES') == cycle
        return m

    def quad(name, hx, hy, material):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata([(-hx,-hy,0), (hx,-hy,0), (hx,hy,0), (-hx,hy,0)], [], [(0,1,2,3)])
        mesh.materials.append(material)
        return obj(name, mesh)

    quad('Receiver', 1.8, .95, material('Chalk', (.48, .4, .31)))
    caster = quad('Caster', .32, .38, material('Unused mesh slot', (.1, .8, .1)))
    caster.material_slots[0].link = 'OBJECT'
    caster.material_slots[0].material = material('Red marker', (.32,.03,.025), (.7,.005,.002))
    rig = obj('Mount')
    rig.location = (.35, .0, .85)
    caster.parent = rig
    caster.location.y = -.06
    camera = obj('Saved Perspective', bpy.data.cameras.new('Shifted lens'))
    camera.location = (0, 0, 5)
    camera.data.lens = 40
    camera.data.shift_x, camera.data.shift_y = .037, -.021
    camera.data.clip_start, camera.data.clip_end = .5, 12.
    scene.camera = camera
    sun = obj('Amber Sun', bpy.data.lights.new('Amber emitter', 'SUN'))
    sun.rotation_euler.y = math.radians(50)
    sun.data.energy, sun.data.exposure = .7, 1.0
    sun.data.color, sun.data.angle = (1, .73, .38), 0
    spot = obj('Ignored Spot', bpy.data.lights.new('Excluded from Beauty', 'SPOT'))
    spot.location.z, spot.data.energy = 2, 3000

    world = bpy.data.worlds.new('Two World Branches')
    scene.world = world
    world.use_nodes = True
    tree = world.node_tree
    environment = tree.nodes.get('Background')
    environment.inputs['Color'].default_value = (.018,.041,.012,1)
    environment.inputs['Strength'].default_value = .7
    backdrop = tree.nodes.new('ShaderNodeBackground')
    backdrop.inputs['Color'].default_value = (.019,.072,.31,1)
    backdrop.inputs['Strength'].default_value = .65
    mix = tree.nodes.new('ShaderNodeMixShader')
    ray = tree.nodes.new('ShaderNodeLightPath')
    tree.links.new(ray.outputs['Is Camera Ray'], mix.inputs[0])
    tree.links.new(environment.outputs[0], mix.inputs[1])
    tree.links.new(backdrop.outputs[0], mix.inputs[2])
    tree.links.new(mix.outputs[0], tree.get_output_node('CYCLES').inputs['Surface'])

    def display(x):
        y = x / (1+x)
        return round(255 * (12.92*y if y <= .0031308 else 1.055*y**(1/2.4)-.055))

    def oracle(flavor):
        s, view = bpy.context.scene, bpy.context.view_layer
        cam = s.camera
        marker, receiver, light = (view.objects[name] for name in ('Caster','Receiver','Amber Sun'))
        w, h = s.render.resolution_x, s.render.resolution_y
        def xy(p):
            q = world_to_camera_view(s, cam, p)
            return [round(float(q.x*w), 4), round(float((1-q.y)*h), 4)]
        def corners(o):
            return [o.matrix_world @ v.co for v in o.data.vertices]
        direction = light.matrix_world.to_3x3() @ Vector((0,0,1))
        raised = corners(marker)
        # Project the parallel-light footprint onto the receiver's z=0 plane.
        footprint = [v - direction * (v.z / direction.z) for v in raised]
        rays = s.world.node_tree.get_output_node('CYCLES').inputs['Surface'].links[0].from_node
        assert rays.inputs[0].links[0].from_socket.identifier == 'Is Camera Ray'
        back = rays.inputs[2].links[0].from_node
        bg = [display(x * back.inputs['Strength'].default_value) for x in back.inputs['Color'].default_value[:3]]
        assert light.hide_render == (flavor == 'off')
        return dict(scene=s.name, layer=view.name, camera=cam.name, frame=s.frame_current,
                    subframe=s.frame_subframe, size=[w,h], background=bg,
                    receiver=[xy(p) for p in corners(receiver)], caster=[xy(p) for p in raised],
                    shadow=[xy(p) for p in footprint])

    saves = [(f'{version}', version == 52, 'on')]
    if version == 45:
        saves += [('45-zstd', True, 'on'), ('45-off', True, 'off')]
    for tag, compress, flavor in saves:
        sun.hide_render = flavor == 'off'
        bpy.ops.wm.save_as_mainfile(filepath=str(ROOT / f'static-beauty-{tag}.blend'), compress=compress)
    if version == 45:
        # Exercise finite-distance falloff and area emission on the same
        # receiver. The blue lamp faces down; light location separates peaks.
        point = obj('Red Point', bpy.data.lights.new('Red emitter', 'POINT'))
        point.location = (-1.15, .28, .65)
        point.data.color, point.data.energy, point.data.shadow_soft_size = (1,0,0), 3, 0
        point.data.use_shadow = False
        area = obj('Blue Area', bpy.data.lights.new('Blue emitter', 'AREA'))
        area.location = (1.2, .28, .72)
        area.data.color, area.data.energy = (0,0,1), 2
        area.data.shape, area.data.size, area.data.size_y = 'RECTANGLE', .35, .22
        environment.inputs['Strength'].default_value = 0
        sky = tree.nodes.new('ShaderNodeTexSky')
        tree.links.new(sky.outputs['Color'], backdrop.inputs['Color'])
        path = ROOT / 'static-beauty-45-emitters.blend'
        bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True)
        audit(path, version)
        bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False)
        saved = bpy.context.view_layer.objects
        assert saved['Amber Sun'].hide_render and not saved['Red Point'].data.use_shadow
        assert saved['Red Point'].data.energy == 3 and saved['Blue Area'].data.shape == 'RECTANGLE'
    reports = []
    for tag, _, flavor in saves:
        path = ROOT / f'static-beauty-{tag}.blend'
        audit(path, version)
        bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False)
        reports.append(oracle(flavor))
    assert all(report == reports[0] for report in reports)
    reference = ROOT / 'static-beauty-oracle.json'
    if reference.exists():
        assert json.loads(reference.read_text()) == reports[0], 'independent reopened version mismatch'
    else:
        reference.write_text(json.dumps(reports[0], indent=2, sort_keys=True) + '\n')


if __name__ == '__main__':
    if sys.argv[1:] == ['--check-paths']:
        for path in sorted(ROOT.glob('static-beauty-*.blend')):
            audit(path, int(path.name.split('-')[2][:2]))
    else:
        dirs = [Path(os.environ.get(f'XDG_{kind}_HOME', '')) for kind in ('CONFIG','CACHE','DATA')]
        assert not sys.argv[1:] and os.environ.get('HOME') == '/' and len(set(dirs)) == 3
        assert all(p.is_absolute() and p.is_dir() and not any(p.iterdir()) for p in dirs)
        assert not any(key.startswith('BLENDER_USER_') for key in os.environ)
        author()

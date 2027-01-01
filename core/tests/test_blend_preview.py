"""Verify native .blend snapshots using an independently packed SDNA fixture."""
import hashlib
import math
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import unittest

from test_blend_inspect import BIN, END, HEADER, zstd_raw_frame
from test_preview import png_rgb

ASSET = os.environ.get('BLOODFORGE_BLEND_PREVIEW_ASSET')
BG = (28, 31, 38)


def saved_scene(*, bad_corner=False, external=False, linked_camera=False, axis_angle=False,
                baked=False, hide_triangle=False, material=False, bad_link_tail=False,
                bevel=False, detached_fan=False, uv=None, camera_mode="saved", ngon_faces=0,
                camera_near=.1, corner_triangle=None):
    schema = {
        'raw_data': [], 'ID': [('char', 'name[32]')],
        'ListBase': [('void', '*first'), ('void', '*last')],
        'RenderData': [('int', 'xsch'), ('int', 'ysch'), ('short', 'size'),
                       ('char', '_pad[2]'), ('float', 'xasp'), ('float', 'yasp')],
        'Scene': [('ID', 'id'), ('RenderData', 'r'), ('ListBase', 'view_layers'),
                  ('Object', '*camera'), ('Collection', '*master_collection')],
        'FileGlobal': [('Scene', '*curscene'), ('void', '*cur_view_layer')],
        'Collection': [('ID', 'id'), ('ListBase', 'gobject'), ('ListBase', 'children'), ('char', 'flag')],
        'CollectionObject': [('void', '*next'), ('void', '*prev'), ('Object', '*ob')],
        'Object': [('ID', 'id'), ('short', 'type'), ('short', 'restrictflag'), ('short', 'rotmode'),
                   ('short', 'totcol'), ('void', '*data'), ('Object', '*parent'), ('void', '**mat'),
                   ('void', '*matbits'), ('float', 'loc[3]'), ('float', 'dloc[3]'), ('float', 'size[3]'),
                   ('float', 'dscale[3]'), ('float', 'rot[3]'), ('float', 'drot[3]'),
                   ('float', 'parentinv[4][4]'), ('float', 'rotAxis[3]'), ('float', 'rotAngle'),
                   ('float', 'drotAxis[3]'), ('float', 'drotAngle')],
        'Camera': [('ID', 'id'), ('char', 'type'), ('char', 'sensor_fit'), ('char', '_pad[2]'),
                   *(("float", name) for name in ('lens', 'sensor_x', 'sensor_y', 'clipsta', 'clipend', 'shiftx', 'shifty'))],
        'AttributeStorage': [('void', '*dna_attributes'), ('int', 'dna_attributes_num')],
        'Attribute': [('char', '*name'), ('short', 'data_type'), ('int8_t', 'domain'),
                      ('int8_t', 'storage_type'), ('void', '*data')],
        'AttributeArray': [('void', '*data'), ('int8_t', 'is_single')],
        'Mesh': [('ID', 'id'), ('AttributeStorage', 'attribute_storage'),
                 ('int', 'totpoly'), ('int', 'totvert'), ('int', 'totloop'),
                 ('void', '*poly_offset_indices'), ('void', '**mat'), ('short', 'totcol')],
        'Material': [('ID', 'id'), ('char', 'use_nodes'), ('bNodeTree', '*nodetree')],
        'bNodeTree': [('ListBase', 'nodes'), ('ListBase', 'links')],
        'bNode': [('void', '*next'), ('void', '*prev'), ('char', 'idname[32]'),
                  ('short', 'custom1'), ('int', 'flag')],
        'bNodeLink': [('void', '*next'), ('void', '*prev'), ('bNode', '*tonode'),
                      ('bNode', '*fromnode'), ('bNodeSocket', '*tosock'), ('int', 'flag')],
        'bNodeSocket': [('char', 'identifier[32]')],
    }
    if camera_mode != 'saved':
        schema['Scene'].append(('ListBase', 'markers'))
        schema['TimeMarker'] = [('void', '*next'), ('void', '*prev'), ('Object', '*camera')]
    if bevel:
        schema['Object'] += [('ListBase', 'modifiers'), ('void', '*adt')]
        schema['ModifierData'] = [('void', '*next'), ('int', 'mode'), ('int', 'type'), ('char', 'name[32]')]
        schema['BevelModifierData'] = [('ModifierData', 'modifier'),
            *(("int", name) for name in ('flags', 'res', 'affect_type', 'val_flags', 'lim_flags',
                                         'profile_type', 'miter_inner', 'miter_outer', 'vmesh_method', 'mat')),
            *(("float", name) for name in ('value', 'bevel_angle', 'profile'))]
    sizes = {'void': 0, 'char': 1, 'int8_t': 1, 'short': 2, 'int': 4, 'float': 4}

    def size(kind):
        if kind not in sizes:
            sizes[kind] = sum((8 if '*' in name else size(field)) *
                              math.prod(map(int, re.findall(r'\[(\d+)\]', name)))
                              for field, name in schema[kind])
        return sizes[kind]

    for kind in schema:
        size(kind)
    types = list(sizes)
    names = list(dict.fromkeys(n for fields in schema.values() for _, n in fields))

    def pad(data):
        return data + b'\0' * (-len(data) % 4)

    def strings(items):
        return struct.pack('<I', len(items)) + b''.join(x.encode() + b'\0' for x in items)

    dna = pad(b'SDNANAME' + strings(names)) + pad(b'TYPE' + strings(types))
    dna += pad(b'TLEN' + struct.pack('<' + 'H' * len(types), *sizes.values()))
    dna += b'STRC' + struct.pack('<I', len(schema))
    for name, fields in schema.items():
        dna += struct.pack('<HH', types.index(name), len(fields))
        dna += b''.join(struct.pack('<HH', types.index(t), names.index(n)) for t, n in fields)

    def block(code, name, addr, data, count=1):
        if name:
            assert len(data) == sizes[name] * count, (name, len(data), sizes[name], count)
        return struct.pack('<4siQqq', code, list(schema).index(name) if name else 0, addr, len(data), count) + data

    def ident(prefix, name):
        return struct.pack('<32s', (prefix + name).encode())

    def obj(addr, name, kind, data=0, parent=0, loc=(0, 0, 0), factor=1, flags=0, axis=False):
        inverse = (1,0,0,0, 0,1,0,0, 0,0,1,0, -.5,0,0,1)
        modifier = 200 if bevel and addr == 14 else 0
        out = block(b'OB', 'Object', addr, ident('OB', name) +
                     struct.pack('<hhhhQQQQ42f', kind, flags, -1 if axis else 1, 0, data, parent, 0, 0,
                                 *loc, 0,0,0, factor,factor,factor, 1,1,1, 0,0,0, 0,0,0, *inverse,
                                 0,0,2, math.pi/2 if axis else 0, 0,3,0, math.pi/4 if axis else 0) +
                     (struct.pack('<QQQ', modifier, modifier, 0) if bevel else b''))
        if modifier:
            out += block(b'DATA', 'BevelModifierData', modifier,
                         struct.pack('<Qii32s10i3f', 0, 2, 24, b'Saved bevel',
                                     0, 3, 1, 0, 8, 0, 0, 0, 0, -1, .25, .6, .5))
        return out

    def mesh(addr, points, refs, offsets=None):
        n = len(refs)
        offsets = offsets or (0, n)
        has_uv = uv is not None and addr == 22
        material_slots = material and addr == 22
        out = block(b'ME', 'Mesh', addr, ident('ME', str(addr)) +
                    struct.pack('<QiiiiQQh', 100, 2 + has_uv, len(offsets) - 1, len(points), n, 107,
                                108 if material_slots else 0, int(material_slots)))
        attrs = struct.pack('<QhbbQQhbbQ', 101, 7, 0, 0, 102, 104, 3, 3, 0, 105)
        if has_uv:
            attrs += struct.pack('<QhbbQ', 109, 6, 3, 0, 110)
        out += block(b'DATA', 'Attribute', 100, attrs, 2 + has_uv)
        out += block(b'DATA', None, 101, b'position\0')
        out += block(b'DATA', 'AttributeArray', 102, struct.pack('<Qb', 103, 0))
        out += block(b'DATA', None, 103, b''.join(struct.pack('<3f', *p) for p in points))
        out += block(b'DATA', None, 104, b'.corner_vert\0')
        out += block(b'DATA', 'AttributeArray', 105, struct.pack('<Qb', 106, 0))
        out += block(b'DATA', None, 106, struct.pack(f'<{n}i', *refs))
        out += block(b'DATA', None, 107, struct.pack(f'<{len(offsets)}i', *offsets))
        if material_slots:
            out += block(b'DATA', None, 108, struct.pack('<Q', 23))
        if has_uv:
            out += block(b'DATA', None, 109, b'UVMap\0')
            out += block(b'DATA', 'AttributeArray', 110, struct.pack('<Qb', 111, uv == 'single'))
            out += block(b'DATA', None, 111, struct.pack('<2f', .25, .75) * (1 if uv == 'single' else n))
        return out

    rows = (11, 12, 13, 14, 15) if camera_mode in ('saved', 'inactive', 'hidden') else (13, 14, 15)
    last = 40 + len(rows) - 1
    active = (15 if linked_camera else 11) if camera_mode == 'saved' else 0
    marker = 4 if camera_mode == 'marker' else 0
    out = block(b'GLOB', 'FileGlobal', 1, struct.pack('<QQ', 2, 0))
    out += block(b'SC', 'Scene', 2, ident('SC', 'Saved') +
                 struct.pack('<iih2xffQQQQ', 160, 120, 50, 1, 1, 0, 0, active, 3) +
                 (struct.pack('<QQ', marker, marker) if camera_mode != 'saved' else b''))
    if marker:
        out += block(b'DATA', 'TimeMarker', marker, struct.pack('<QQQ', 0, 0, 11))
    out += block(b'DATA', 'Collection', 3, ident('GR', 'Master') + struct.pack('<QQQQB', 40, last, 0, 0, 8 if camera_mode == 'hidden' else 0))
    for i, address in enumerate(rows, 40):
        out += block(b'DATA', 'CollectionObject', i, struct.pack('<QQQ', i + 1 if i < last else 0,
                                                                  i - 1 if i > 40 else 0, address))
    out += obj(11, 'Saved cam', 11, 20)
    out += obj(12, 'Alt cam', 11, 20, loc=(1.6, 0, 0))
    out += obj(13, 'Concave face', 1, 21, parent=16, loc=(0, 0, -4))
    triangle_location = (0, 0, 0) if corner_triangle is not None else (0, 0, -4)
    out += obj(14, 'Corner cube' if bevel or detached_fan or uv else 'Corner triangle', 1, 22,
               loc=(.75, .35, -3.5) if bevel or detached_fan or uv else triangle_location,
               flags=4 if hide_triangle else 0, axis=axis_angle)
    if external:
        out += block(b'ID', 'ID', 15, ident('OB', 'Library camera' if linked_camera else 'Library object'))
    else:
        out += obj(15, 'Render hidden', 1, 21, factor=10, loc=(0, 0, -1), flags=4)
    out += obj(16, 'Unlinked transform parent', 0, loc=(.9, 0, 0), flags=4)
    out += block(b'CA', 'Camera', 20, ident('CA', 'Optics') +
                 struct.pack('<bb2x7f', 0, 0, 20, 32, 24, camera_near, 100, 0, 0))
    if ngon_faces:
        n = 1024
        points = [(math.cos(2*math.pi*i/n), math.sin(2*math.pi*i/n), 0) for i in range(n)]
        out += mesh(21, points, list(range(n))*ngon_faces, tuple(range(0, n*(ngon_faces+1), n)))
    else:
        out += mesh(21, [(-1.6,-1.6,0), (1.6,-1.6,0), (1.6,-.4,0), (-.4,-.4,0), (-.4,1.6,0), (-1.6,1.6,0)],
                    (0,1,2,3,4,99 if bad_corner else 5))
    # A different mesh purposely reuses every owner-local DATA address.
    triangle = corner_triangle if corner_triangle is not None else [(1.3,.7,0), (2,.7,0), (1.65,1.4,0)]
    if baked:
        # +90 degrees about Z, then +45 about Y (delta premultiplies).
        triangle = [(-y / math.sqrt(2), x, y / math.sqrt(2)) for x, y, _ in triangle]
    if bevel or detached_fan or uv:
        points = [(-1,-1,-1),(1,-1,-1),(1,1,-1),(-1,1,-1),(-1,-1,1),(1,-1,1),(1,1,1),(-1,1,1)]
        refs = [0,3,2,1,4,5,6,7,0,1,5,4,1,2,6,5,2,3,7,6,3,0,4,7]
        offsets = list(range(0, 25, 4))
        if detached_fan:
            points += [(1.5,1,1),(1,1.5,1)]
            refs += [6,8,9]
            offsets += [27]
        out += mesh(22, points, refs, offsets)
    else:
        out += block(b'ID', 'ID', 22, ident('ME', 'Library mesh')) if external else mesh(22, triangle, (0,1,2))
    if material:
        # Reuse old DATA addresses under a different owner; face is direct glass.
        out += block(b'MA', 'Material', 23, ident('MA', 'Glass') + struct.pack('<bQ', 1, 100))
        out += block(b'DATA', 'bNodeTree', 100, struct.pack('<QQQQ', 101, 102, 103, 104 if bad_link_tail else 103))
        out += block(b'DATA', 'bNode', 101, struct.pack('<QQ32shi', 102, 0, b'ShaderNodeOutputMaterial', 0, 64))
        out += block(b'DATA', 'bNode', 102, struct.pack('<QQ32shi', 0, 101, b'ShaderNodeBsdfGlass', 0, 0))
        out += block(b'DATA', 'bNodeLink', 103, struct.pack('<QQQQQi', 0, 0, 101, 102, 104, 0))
        out += block(b'DATA', 'bNodeSocket', 104, struct.pack('<32s', b'Surface'))
    return HEADER + out + block(b'DNA1', None, 999, dna) + END


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


class BlendPreviewTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)
        self.source = self.base / 'original.BLEND'
        self.out = self.base / 'clay.PNG'

    def run_preview(self, *args, mode='snapshot'):
        return subprocess.run([BIN, 'stage', mode, self.source, *args, '-o', self.out], cwd=self.base,
                              env={'PATH': '/nonexistent'}, capture_output=True, text=True, timeout=120)

    def pixels(self, *args):
        result = self.run_preview('--clay', *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f'{self.out}\n')
        return png_rgb(self.out)

    def test_concave_mesh_owner_local_arrays_saved_camera_and_parent(self):
        original = saved_scene()
        self.source.write_bytes(original)
        w, h, rgb = self.pixels()
        self.assertEqual((w, h), (80, 60))

        def pixel(x, y):
            offset = 3 * (y*w + x)
            return tuple(rgb[offset:offset+3])

        self.assertEqual(pixel(23, 30), BG)   # parent translation moves the left edge to x=25
        self.assertNotEqual(pixel(28, 30), BG)
        self.assertEqual(pixel(52, 26), BG)   # reflex corner must not be filled by a fan
        self.assertNotEqual(pixel(51, 43), BG)
        self.assertNotEqual(pixel(60, 18), BG)  # second mesh, same serialized DATA addresses
        self.assertEqual(pixel(5, 50), BG)    # a hidden foreground object would fill this
        self.assertEqual(self.source.read_bytes(), original)
        self.assertEqual(set(self.base.iterdir()), {self.source, self.out})

    def test_compressed_input_and_single_dimension_match_raw_default(self):
        data = saved_scene()
        self.source.write_bytes(data)
        raw = self.pixels()
        self.out.unlink()
        self.source.write_bytes(zstd_raw_frame(data))
        compressed = self.pixels('--width', '80', '--time', '0')
        self.assertEqual(raw, compressed)

    def test_explicit_camera_overrides_saved_camera(self):
        self.source.write_bytes(saved_scene())
        active = self.pixels()
        self.out.unlink()
        self.assertNotEqual(active[2], self.pixels('--camera', 'Alt cam')[2])

    def test_axis_angle_delta_matches_baked_geometry(self):
        self.source.write_bytes(saved_scene(baked=True))
        expected = self.pixels()
        self.out.unlink()
        self.source.write_bytes(saved_scene(axis_angle=True))
        self.assertEqual(self.pixels(), expected)

    def test_external_object_and_mesh_do_not_hide_local_geometry(self):
        self.source.write_bytes(saved_scene(hide_triangle=True))
        expected = self.pixels()
        self.out.unlink()
        self.source.write_bytes(saved_scene(external=True))
        result = self.run_preview('--clay')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('2 unresolved linked Blender IDs', result.stderr)
        self.assertEqual(png_rgb(self.out), expected)

    def test_linked_active_camera_requires_local_override(self):
        self.source.write_bytes(saved_scene(external=True, linked_camera=True))
        result = self.run_preview('--clay')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('unresolved linked Blender camera', result.stderr)
        self.assertFalse(self.out.exists())
        self.assertEqual(self.pixels('--camera', 'Alt cam')[:2], (80, 60))

    def test_owner_local_shader_lists_preserve_glass_omission(self):
        self.source.write_bytes(saved_scene(hide_triangle=True))
        expected = self.pixels()
        self.out.unlink()
        self.source.write_bytes(saved_scene(material=True))
        result = self.run_preview('--clay')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('1 volume/glass faces omitted', result.stderr)
        self.assertEqual(png_rgb(self.out), expected)

    def test_shader_link_list_tail_is_validated(self):
        self.source.write_bytes(saved_scene(material=True, bad_link_tail=True))
        result = self.run_preview('--clay')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('invalid Blender bNodeLink list tail', result.stderr)
        self.assertFalse(result.stdout)
        self.assertFalse(self.out.exists())

    def test_explicit_dimensions_can_request_wider_than_1080p(self):
        self.source.write_bytes(saved_scene())
        self.assertEqual(self.pixels('--width', '2048', '--height', '48')[:2], (2048, 48))

    def test_rejects_invalid_preview_options_without_publishing(self):
        self.source.write_bytes(saved_scene())
        for args, mode, diagnostic in [(('--camera', 'missing', '--clay'), 'snapshot', 'unknown camera'),
                                       (('--time', '1', '--clay'), 'snapshot', 'only --time 0'),
                                       ((), 'snapshot', 'explicit --clay'),
                                       (('--clay',), 'video', 'output must end in .mp4')]:
            with self.subTest(args=args, mode=mode):
                result = self.run_preview(*args, mode=mode)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(diagnostic, result.stderr)
                self.assertFalse(result.stdout)
                self.assertFalse(self.out.exists())

    def test_invalid_corner_and_existing_destination_are_not_published(self):
        self.source.write_bytes(saved_scene(bad_corner=True))
        bad = self.run_preview('--clay')
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn('invalid vertex', bad.stderr)
        self.assertFalse(bad.stdout)
        self.assertFalse(self.out.exists())
        self.out.write_bytes(b'original destination')
        exists = self.run_preview('--clay')
        self.assertNotEqual(exists.returncode, 0)
        self.assertIn('already exists', exists.stderr)
        self.assertFalse(exists.stdout)
        self.assertEqual(self.out.read_bytes(), b'original destination')

    @unittest.skipUnless(ASSET, 'set BLOODFORGE_BLEND_PREVIEW_ASSET for the Autumn integration test')
    def test_autumn_saved_camera_from_original_only(self):
        source = Path(ASSET).resolve()
        before = digest(source)
        self.source.symlink_to(source)
        w, h, rgb = self.pixels('--width', '800', '--height', '448')
        self.assertEqual((w, h), (800, 448))
        self.assertGreater(len(set(zip(rgb[::3], rgb[1::3], rgb[2::3]))), 100)
        self.assertEqual(set(self.base.iterdir()), {self.source, self.out})
        self.assertEqual(digest(source), before)

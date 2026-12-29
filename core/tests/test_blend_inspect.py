"""Native saved-scene inspection contract; fixture authored with stdlib struct."""
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
BIN = Path(os.environ.get('BLOODFORGE_CORE', ROOT / 'bin' / 'bloodforge')).resolve()
HEADER = b'BLENDER17-01v0502'
END = struct.pack('<4siQqq', b'ENDB', 0, 0, 0, 0)


def fixture(*, bases=True, layer_tree=False, linked=False, raw_sentinel=True,
            collection_children=None, layer_cycle=False):
    # Explicit padding is serialized as fields; all offsets must come from this DNA.
    schema = {
        **({'raw_data': (0, [])} if raw_sentinel else {}),
        'ListBase': (16, [('void', '*first'), ('void', '*last')]),
        'ID': (32, [('char', 'name[32]')]),
        'RenderData': (32, [('int', 'xsch'), ('short', 'size'), ('short', 'frs_sec'),
                            ('int', 'ysch'), ('int', 'cfra'), ('int', 'sfra'), ('int', 'efra'),
                            ('float', 'frs_sec_base'), ('float', 'xasp')]),
        'Scene': (96, [('ID', 'id'), ('RenderData', 'r'), ('ListBase', 'view_layers'),
                       ('Object', '*camera'), ('Collection', '*master_collection')]),
        'FileGlobal': (16, [('Scene', '*curscene'), ('ViewLayer', '*cur_view_layer')]),
        'ViewLayer': (64, [('char', 'name[32]'), ('ListBase', 'object_bases'), ('ListBase', 'layer_collections')]),
        'Base': (32, [('Base', '*next'), ('Base', '*prev'), ('Object', '*object'), ('short', 'flag'), ('char', '_pad[6]')]),
        'Object': (48, [('ID', 'id'), ('short', 'type'), ('short', 'restrictflag'), ('char', '_pad[4]'), ('void', '*data')]),
        'Mesh': (32, [('ID', 'id')]), 'Camera': (32, [('ID', 'id')]), 'Lamp': (32, [('ID', 'id')]),
        'Collection': (72, [('ID', 'id'), ('ListBase', 'gobject'), ('ListBase', 'children'), ('char', 'flag'), ('char', '_pad[7]')]),
        'CollectionObject': (24, [('CollectionObject', '*next'), ('CollectionObject', '*prev'), ('Object', '*ob')]),
        'CollectionChild': (24, [('CollectionChild', '*next'), ('CollectionChild', '*prev'), ('Collection', '*collection')]),
        'LayerCollection': (48, [('LayerCollection', '*next'), ('LayerCollection', '*prev'),
                                 ('Collection', '*collection'), ('short', 'flag'), ('char', '_pad[6]'),
                                 ('ListBase', 'layer_collections')]),
    }
    sizes = {'void': 0, 'char': 1, 'short': 2, 'int': 4, 'float': 4, **{k: v[0] for k, v in schema.items()}}
    types = list(sizes)
    names = list(dict.fromkeys(n for _, fields in schema.values() for _, n in fields))

    def pad(data):
        return data + b'\0' * (-len(data) % 4)

    def strings(items):
        return struct.pack('<I', len(items)) + b''.join(x.encode() + b'\0' for x in items)

    dna = pad(b'SDNANAME' + strings(names)) + pad(b'TYPE' + strings(types))
    dna += pad(b'TLEN' + struct.pack('<' + 'H' * len(types), *sizes.values()))
    dna += b'STRC' + struct.pack('<I', len(schema))
    for name, (_, fields) in schema.items():
        dna += struct.pack('<HH', types.index(name), len(fields))
        dna += b''.join(struct.pack('<HH', types.index(t), names.index(n)) for t, n in fields)

    def block(code, name, addr, data):
        return struct.pack('<4siQqq', code, list(schema).index(name) if name else 0, addr, len(data), 1) + data

    def ident(name):
        return struct.pack('<32s', name.encode())

    def collection(code, addr, name, objects, children):
        # DATA addresses are deliberately reused across collection owners.
        def rows(kind, first, targets):
            return b''.join(block(b'DATA', kind, first + i, struct.pack(
                '<QQQ', first + i + 1 if i + 1 < len(targets) else 0,
                first + i - 1 if i else 0, target)) for i, target in enumerate(targets))

        def endpoints(first, targets):
            return (first, first + len(targets) - 1) if targets else (0, 0)

        return (block(code, 'Collection', addr, ident('GR' + name) + struct.pack(
            '<QQQQB7x', *endpoints(31, objects), *endpoints(35, children), 0))
            + rows('CollectionObject', 31, objects) + rows('CollectionChild', 35, children))

    render = struct.pack('<ihhiiiiff', 800, 50, 30, 600, -3, -5, 50, 1.25, 1)
    out = block(b'GLOB', 'FileGlobal', 1, struct.pack('<QQ', 3, 4))
    out += block(b'SC', 'Scene', 2, ident('SCOther') + render + bytes(32))
    out += block(b'SC', 'Scene', 3, ident('SCMain') + render + struct.pack('<QQQQ', 4, 4, 13, 30))
    out += block(b'DATA', 'ViewLayer', 4, ident('Saved') + struct.pack('<QQQQ', 5 if bases else 0, 8 if bases else 0,
                                                                     36 if layer_tree else 0, 36 if layer_tree else 0))
    for i, obj in enumerate((11, 12, 13, 14), start=5):
        if bases:
            out += block(b'DATA', 'Base', i, struct.pack('<QQQh6x', i+1 if i < 8 else 0, i-1 if i > 5 else 0, obj, 214))
    children = {30: (40,), 40: (), **(collection_children or {})}
    out += collection(b'DATA', 30, 'Master', (11, 12, 13), children.pop(30))
    if layer_tree:
        out += block(b'DATA', 'LayerCollection', 36, struct.pack('<QQQh6xQQ', 0, 0, 30, 0, 37, 37))
        flags, child = (0, 36) if layer_cycle else (16, 0)
        out += block(b'DATA', 'LayerCollection', 37, struct.pack('<QQQh6xQQ', 0, 0, 40, flags, child, child))
    for addr, nexts in children.items():
        out += collection(b'GR', addr, f'Child{addr}', (14,) if addr == 40 else (), nexts)
    for addr, name, kind, flags, data in [(11, 'Cube', 1, 0, 21), (12, 'Cube Linked', 1, 4, 24 if linked else 21), (13, 'Cam', 11, 0, 22), (14, 'Key', 10, 0, 23), (15, 'Unlinked', 1, 0, 24)]:
        if linked and addr == 14:
            out += block(b'ID', 'ID', addr, ident('OBExternal object'))
            continue
        out += block(b'OB', 'Object', addr, ident('OB' + name) + struct.pack('<hh4xQ', kind, flags, data))
    for addr, code, name in [(21, b'ME', 'Mesh'), (22, b'CA', 'Camera'), (23, b'LA', 'Lamp'), (24, b'ME', 'Mesh')]:
        if linked and addr == 24:
            out += block(b'ID', 'ID', addr, ident('MEExternal mesh'))
        else:
            out += block(code, name, addr, ident(code.decode() + str(addr)))
    return HEADER + out + block(b'DNA1', None, 25, dna) + END


def zstd_raw_frame(data):
    # A single-segment frame with a raw final block, no external codec needed.
    return (bytes.fromhex('28b52ffd') + b'\xa0' + struct.pack('<I', len(data))
            + ((len(data) << 3) | 1).to_bytes(3, 'little') + data)


class BlendInspectTests(unittest.TestCase):
    def run_inspect(self, data, *args):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'fixture.BLEND'
            path.write_bytes(data)
            result = subprocess.run([BIN, 'stage', 'inspect', path, *args], cwd=directory,
                                    env={'PATH': ''}, capture_output=True, text=True, timeout=20)
            self.assertEqual(hashlib.sha256(path.read_bytes()).digest(), hashlib.sha256(data).digest())
            self.assertEqual(list(Path(directory).iterdir()), [path])
            return result

    def report(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, '')
        return json.loads(result.stdout, parse_constant=self.fail)

    def rejected(self, data, message, *args):
        result = self.run_inspect(data, *args)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertIn(message, result.stderr)

    def test_saved_scene_view_layer_and_shared_mesh(self):
        report = self.report(self.run_inspect(fixture(), '--time', '0'))
        self.assertEqual(report['format'], 'blend')
        self.assertEqual(report['scope'], 'saved_scene_inventory')
        self.assertEqual(report['scene'], 'Main')
        self.assertEqual(report['view_layer'], 'Saved')
        self.assertEqual(report['active_camera'], 'Cam')
        self.assertEqual(report['render'], dict(width=400, height=300, resolution_x=800,
                                               resolution_y=600, resolution_percent=50))
        self.assertEqual(report['frame'], dict(current=-3, start=-5, end=50, fps=24.0))
        self.assertEqual(report['inventory_source'], 'view_layer_bases')
        self.assertEqual(report['counts'], dict(objects=4, mesh_objects=2, mesh_data=1, lights=1, cameras=1))
        self.assertEqual([x['name'] for x in report['objects']], ['Cube', 'Cube Linked', 'Cam', 'Key'])
        self.assertTrue(report['objects'][1]['hide_render'])
        self.assertEqual(report['objects'][0]['data'], report['objects'][1]['data'])

    def test_collection_fallback_keeps_object_visibility(self):
        report = self.report(self.run_inspect(fixture(bases=False)))
        self.assertEqual(report['inventory_source'], 'scene_collection')
        self.assertEqual(report['counts']['objects'], 4)
        self.assertTrue(report['objects'][1]['hide_render'])

    def test_view_layer_collection_fallback_omits_excluded_child(self):
        report = self.report(self.run_inspect(fixture(bases=False, layer_tree=True)))
        self.assertEqual(report['inventory_source'], 'view_layer_collections')
        self.assertEqual([x['name'] for x in report['objects']], ['Cube', 'Cube Linked', 'Cam'])
        self.assertEqual(report['counts']['lights'], 0)

    def test_collection_fallback_rejects_ancestor_back_edge(self):
        self.rejected(fixture(bases=False, collection_children={40: (30,)}),
                      'cyclic Blender collection hierarchy')

    def test_view_layer_collection_fallback_rejects_ancestor_back_edge(self):
        self.rejected(fixture(bases=False, layer_tree=True, layer_cycle=True),
                      'cyclic Blender layer-collection hierarchy')

    def test_collection_fallback_accepts_shared_descendant(self):
        children = {30: (41, 42), 41: (40,), 42: (40,)}
        report = self.report(self.run_inspect(fixture(bases=False, collection_children=children)))
        self.assertEqual(report['inventory_source'], 'scene_collection')
        self.assertEqual([x['name'] for x in report['objects']], ['Cube', 'Cube Linked', 'Cam', 'Key'])

    def test_external_ids_reported_without_reading_a_library(self):
        report = self.report(self.run_inspect(fixture(linked=True)))
        self.assertEqual(report['unresolved_linked_ids'], ['OBExternal object', 'MEExternal mesh'])
        self.assertEqual(report['counts'], dict(objects=4, mesh_objects=2, mesh_data=1, lights=0, cameras=1))
        self.assertEqual(report['objects'][1]['data'], 'External mesh')
        self.assertEqual(report['objects'][3]['name'], 'External object')
        self.assertIsNone(report['objects'][3]['type_code'])
        self.assertIsNone(report['objects'][3]['hide_render'])

    def test_concatenated_zstd_and_skippable_frame(self):
        raw = fixture()
        compressed = zstd_raw_frame(raw[:130]) + struct.pack('<II3s', 0x184D2A50, 3, b'tag') + zstd_raw_frame(raw[130:])
        self.assertEqual(self.report(self.run_inspect(raw)), self.report(self.run_inspect(compressed)))
        self.rejected(compressed[:-1], 'Zstd')

    def test_invalid_container_dna_and_time_fail_without_json(self):
        raw = fixture()
        self.rejected(raw[:-32], 'ENDB')
        self.rejected(raw + b'\0', 'ENDB')
        self.rejected(raw[:33] + struct.pack('<q', -1) + raw[41:], 'block length')
        self.rejected(raw.replace(b'SDNANAME', b'SDNAMAME'), 'DNA1')
        self.rejected(raw, 'only --time 0', '--time', '1')

    def test_schema_requires_raw_data_sentinel(self):
        self.rejected(fixture(raw_sentinel=False), 'SDNA index 0 must be zero-sized raw_data')

    def test_typed_block_metadata_must_match_its_record_size(self):
        raw = fixture()
        start = len(HEADER) + 24  # FileGlobal BHead count
        self.rejected(raw[:start] + struct.pack('<q', 2) + raw[start+8:], 'typed record count')

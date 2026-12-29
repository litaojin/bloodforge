"""Verify GLB exchange without importing Blender or trusting our own reader."""

import base64
import json
import math
import struct
import tempfile
import unittest
from pathlib import Path


def unpack_glb(path):
    data = path.read_bytes()
    assert struct.unpack_from('<4sII', data) == (b'glTF', 2, len(data))
    size, kind = struct.unpack_from('<I4s', data, 12)
    assert kind == b'JSON' and size % 4 == 0
    doc = json.loads(data[20:20 + size])
    offset = 20 + size
    if offset == len(data):
        return doc, b''
    count, kind = struct.unpack_from('<I4s', data, offset)
    assert kind == b'BIN\x00' and count % 4 == 0 and offset + 8 + count == len(data)
    return doc, data[offset + 8:]


def write_fixture(path, doc, payload=None):
    text = json.dumps({'asset': {'version': '2.0'}, **doc}).encode()
    text += b' ' * (-len(text) % 4)
    chunks = struct.pack('<I4s', len(text), b'JSON') + text
    if payload is not None:
        payload += b'\x00' * (-len(payload) % 4)
        chunks += struct.pack('<I4s', len(payload), b'BIN\x00') + payload
    path.write_bytes(struct.pack('<4sII', b'glTF', 2, 12 + len(chunks)) + chunks)


def accessor_bytes(doc, payload, index):
    acc = doc['accessors'][index]
    view = doc['bufferViews'][acc['bufferView']]
    offset = view.get('byteOffset', 0) + acc.get('byteOffset', 0)
    return payload[offset:offset + view['byteLength']]


class StageGLBTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1] / 'tests')
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'scene.glb'

    def assertVector(self, actual, expected):
        self.assertEqual(len(actual), len(expected))
        for left, right in zip(actual, expected):
            self.assertAlmostEqual(left, right, places=6)

    def test_root_conversion_keeps_child_local_trs_and_animation(self):
        from stage.glb import read_glb, write_glb

        scene = {
            'fps': 30, 'duration': 3.5,
            'nodes': [{'name': 'Root', 'translation': [1, 2, 3], 'scale': [2, 3, 4]},
                      {'name': 'Child', 'parent': 'Root', 'translation': [4, 5, 6]}],
            'tracks': [
                {'node': 'Root', 'path': 'translation', 'times': [0, 2],
                 'values': [[1, 2, 3], [4, 5, 6]], 'interpolation': 'STEP'},
                {'node': 'Root', 'path': 'rotation', 'times': [0, 2],
                 'values': [[0, 0, 0, 1], [0, 0, math.sqrt(.5), math.sqrt(.5)]]},
                {'node': 'Child', 'path': 'scale', 'times': [0, 2],
                 'values': [[1, 1, 1], [1, 2, 3]]},
            ],
        }
        write_glb(scene, self.path)
        doc, payload = unpack_glb(self.path)
        self.assertEqual(doc['scenes'][doc['scene']]['nodes'], [0])
        root, child = doc['nodes']
        self.assertEqual(root['children'], [1])
        self.assertVector(root['translation'], [1, 3, -2])
        self.assertVector(root['rotation'], [-math.sqrt(.5), 0, 0, math.sqrt(.5)])
        self.assertEqual(root['scale'], [2, 3, 4])
        self.assertEqual(child['translation'], [4, 5, 6])
        animation, = doc['animations']
        expected = [('STEP', [1, 3, -2, 4, 6, -5]),
                    ('LINEAR', [-math.sqrt(.5), 0, 0, math.sqrt(.5), -.5, .5, .5, .5]),
                    ('LINEAR', [1, 1, 1, 1, 2, 3])]
        for channel, track, (interpolation, values) in zip(animation['channels'], scene['tracks'], expected, strict=True):
            self.assertEqual(channel['target'], {'node': int(track['node'] == 'Child'), 'path': track['path']})
            sampler = animation['samplers'][channel['sampler']]
            self.assertEqual(sampler['interpolation'], interpolation)
            self.assertEqual(doc['accessors'][sampler['input']]['min'], [0])
            self.assertEqual(doc['accessors'][sampler['input']]['max'], [2])
            self.assertEqual(struct.unpack('<2f', accessor_bytes(doc, payload, sampler['input'])), (0, 2))
            self.assertVector(struct.unpack(f'<{len(values)}f', accessor_bytes(doc, payload, sampler['output'])), values)
        result = read_glb(self.path)
        self.assertEqual((result['fps'], result['duration']), (30, 3.5))
        self.assertEqual(result['nodes'][1]['parent'], 'Root')
        self.assertVector(result['nodes'][0]['translation'], [1, 2, 3])
        self.assertVector(result['nodes'][0]['rotation'], [0, 0, 0, 1])
        for output, original in zip(result['tracks'], scene['tracks'], strict=True):
            self.assertEqual(output['times'], original['times'])
            self.assertEqual(output['interpolation'], original.get('interpolation', 'LINEAR'))
            for actual, expected in zip(output['values'], original['values'], strict=True):
                self.assertVector(actual, expected)

    def test_mesh_and_embedded_pbr_texture_use_standard_gltf_encodings(self):
        from stage.glb import read_glb, write_glb

        png = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP438DwHwAGgAJ/EEwb4QAAAABJRU5ErkJggg==')
        primitive = {'positions': [[-1, 2, 0], [1, 2, 0], [0, 3, 0]], 'triangles': [[2, 0, 1]],
                     'normals': [[0, 0, 1]] * 3, 'uv': [[0, 0], [1, 0], [.5, 1]], 'material': 'Paint'}
        material = {'base_color': [.25, .5, .75, .25], 'metallic': .5, 'roughness': .125, 'texture': 'Label'}
        scene = {'nodes': [{'name': 'Part', 'mesh': {'primitives': [primitive, {'positions': primitive['positions'],
                                                                             'triangles': [[0, 1, 2]]}]}}],
                 'materials': {'Paint': material}, 'textures': {'Label': {'data': png, 'mime': 'image/png'}}}
        write_glb(scene, self.path)
        doc, payload = unpack_glb(self.path)
        mesh = doc['meshes'][doc['nodes'][0]['mesh']]
        self.assertEqual(len(mesh['primitives']), 2)
        entry = mesh['primitives'][0]
        self.assertEqual(entry.get('mode', 4), 4)
        self.assertEqual(set(entry['attributes']), {'POSITION', 'NORMAL', 'TEXCOORD_0'})
        for semantic, field, size in [('POSITION', 'positions', 3), ('NORMAL', 'normals', 3), ('TEXCOORD_0', 'uv', 2)]:
            index = entry['attributes'][semantic]
            self.assertEqual(doc['accessors'][index]['componentType'], 5126)
            self.assertEqual(struct.unpack(f'<{size * 3}f', accessor_bytes(doc, payload, index)),
                             tuple(v for row in primitive[field] for v in row))
        pos = doc['accessors'][entry['attributes']['POSITION']]
        self.assertEqual((pos['min'], pos['max']), ([-1, 2, 0], [1, 3, 0]))
        index_format = {5121: '<3B', 5123: '<3H', 5125: '<3I'}[doc['accessors'][entry['indices']]['componentType']]
        self.assertEqual(struct.unpack(index_format, accessor_bytes(doc, payload, entry['indices'])), (2, 0, 1))
        mat = doc['materials'][entry['material']]
        self.assertEqual(mat['alphaMode'], 'BLEND')
        pbr = mat['pbrMetallicRoughness']
        self.assertEqual(pbr['baseColorFactor'], material['base_color'])
        self.assertEqual((pbr['metallicFactor'], pbr['roughnessFactor']), (.5, .125))
        image = doc['images'][doc['textures'][pbr['baseColorTexture']['index']]['source']]
        self.assertEqual(image['mimeType'], 'image/png')
        view = doc['bufferViews'][image['bufferView']]
        start = view.get('byteOffset', 0)
        self.assertEqual(payload[start:start + view['byteLength']], png)
        self.assertEqual(start % 4, 0)
        self.assertLessEqual(doc['buffers'][0]['byteLength'], len(payload))
        restored = read_glb(self.path)
        self.assertEqual(restored['nodes'][0]['mesh'], scene['nodes'][0]['mesh'])
        self.assertEqual(restored['materials'], scene['materials'])
        self.assertEqual(restored['textures'], scene['textures'])

    def test_camera_and_three_punctual_light_types_keep_local_orientation(self):
        from stage.glb import read_glb, write_glb

        camera = {'yfov': .8, 'znear': .03, 'zfar': 150}
        light_types = [{'type': 'point', 'range': 14}, {'type': 'directional'},
                       {'type': 'spot', 'range': 7, 'inner': .1, 'outer': .4}]
        lights = [{'color': [1, .5, .25], 'intensity': 22, **light} for light in light_types]
        nodes = [{'name': 'Rig', 'translation': [0, 1, 2]},
                 {'name': 'Camera', 'parent': 'Rig', 'camera': camera, 'rotation': [.5, .5, .5, .5]}]
        nodes += [{'name': light['type'], 'parent': 'Rig', 'light': light, 'rotation': [.5, -.5, .5, -.5]}
                  for light in lights]
        write_glb({'nodes': nodes}, self.path)
        doc, payload = unpack_glb(self.path)
        self.assertEqual(payload, b'')
        self.assertEqual(doc['cameras'][doc['nodes'][1]['camera']]['perspective'], camera)
        self.assertEqual(doc['cameras'][0]['type'], 'perspective')
        self.assertEqual(doc['nodes'][1]['rotation'], nodes[1]['rotation'])
        extension = 'KHR_lights_punctual'
        self.assertIn(extension, doc['extensionsUsed'])
        definitions = doc['extensions'][extension]['lights']
        for entry, original in zip(doc['nodes'][2:], nodes[2:], strict=True):
            definition = definitions[entry['extensions'][extension]['light']]
            self.assertEqual(entry['rotation'], original['rotation'])
            for key, value in original['light'].items():
                if key not in ('inner', 'outer'):
                    self.assertEqual(definition[key], value)
        self.assertEqual(definitions[2]['spot'], {'innerConeAngle': .1, 'outerConeAngle': .4})
        restored = read_glb(self.path)
        self.assertEqual(restored['nodes'][1]['camera'], camera)
        self.assertEqual([node['light'] for node in restored['nodes'][2:]], lights)

    def test_import_independent_interleaved_glb_with_normalized_unsigned_uv(self):
        from stage.glb import read_glb

        data = b''.join(struct.pack('<I3f2H', 0x01020304, *pos, *uv) for pos, uv in [
            ((0, 0, 0), (0, 0)), ((2, 0, 0), (65535, 0)), ((0, 3, 0), (0, 65535)),
        ])
        data += struct.pack('<3Bx2f6f', 2, 1, 0, 0, .75, 1, 2, 3, 4, 5, 6)
        write_fixture(self.path, {
            'scenes': [{'nodes': [0]}], 'nodes': [{'translation': [0, 3, 2], 'mesh': 0}],
            'meshes': [{'primitives': [{'attributes': {'POSITION': 0, 'TEXCOORD_0': 1}, 'indices': 2}]}],
            'buffers': [{'byteLength': len(data)}], 'bufferViews': [
                {'buffer': 0, 'byteLength': 60, 'byteStride': 20, 'target': 34962},
                {'buffer': 0, 'byteOffset': 60, 'byteLength': 3, 'target': 34963},
                {'buffer': 0, 'byteOffset': 64, 'byteLength': 8},
                {'buffer': 0, 'byteOffset': 72, 'byteLength': 24},
            ],
            'accessors': [
                {'bufferView': 0, 'byteOffset': 4, 'type': 'VEC3', 'componentType': 5126, 'count': 3,
                 'min': [0, 0, 0], 'max': [2, 3, 0]},
                {'bufferView': 0, 'byteOffset': 16, 'type': 'VEC2', 'componentType': 5123, 'count': 3,
                 'normalized': True},
                {'bufferView': 1, 'type': 'SCALAR', 'componentType': 5121, 'count': 3},
                {'bufferView': 2, 'type': 'SCALAR', 'componentType': 5126, 'count': 2, 'min': [0], 'max': [.75]},
                {'bufferView': 3, 'type': 'VEC3', 'componentType': 5126, 'count': 2},
            ],
            'animations': [{'samplers': [{'input': 3, 'output': 4}],
                            'channels': [{'sampler': 0, 'target': {'node': 0, 'path': 'translation'}}]}],
        }, data)
        result = read_glb(self.path)
        self.assertEqual((result['fps'], result['duration']), (24, .75))
        node, = result['nodes']
        self.assertEqual(node['translation'], [0, -2, 3])
        self.assertEqual(node['mesh']['primitives'], [{'positions': [[0, 0, 0], [2, 0, 0], [0, 3, 0]],
                                                      'triangles': [[2, 1, 0]], 'uv': [[0, 0], [1, 0], [0, 1]]}])
        track, = result['tracks']
        self.assertEqual(track['node'], node['name'])
        self.assertEqual(track['values'], [[1, -3, 2], [4, -6, 5]])

    def test_unknown_required_extension_rejects_optional_warns_and_uses_fallback(self):
        from stage.glb import read_glb

        extension = 'EXT_example_unsupported'
        doc = {'nodes': [{'name': 'Fallback', 'extensions': {extension: {}}}], 'scenes': [{'nodes': [0]}],
               'extensionsUsed': [extension]}
        write_fixture(self.path, {**doc, 'extensionsRequired': [extension]})
        with self.assertRaisesRegex(ValueError, f'required.*{extension}'):
            read_glb(self.path)

        write_fixture(self.path, doc)
        with self.assertWarnsRegex(UserWarning, f'optional.*{extension}') as caught:
            result = read_glb(self.path)
        self.assertEqual(result['nodes'][0]['name'], 'Fallback')
        self.assertEqual(len(caught.warnings), 1)

    def test_unsupported_material_channels_warn_without_losing_base_pbr(self):
        from stage.glb import read_glb

        write_fixture(self.path, {'materials': [{'name': 'Test', 'pbrMetallicRoughness': {'metallicFactor': .25},
                                                'doubleSided': True, 'emissiveFactor': [1, 0, 0]}]})
        with self.assertWarnsRegex(UserWarning, 'emissiveFactor') as caught:
            scene = read_glb(self.path)
        self.assertNotIn('doubleSided', str(caught.warning))
        self.assertEqual(scene['materials']['Test'], {'metallic': .25, 'roughness': 1, 'base_color': [1, 1, 1, 1], 'double_sided': True})

    def test_timeline_duration_survives_float32_endpoint_rounding(self):
        from stage.glb import read_glb, write_glb

        scene = {'fps': 25, 'duration': .1, 'nodes': [{'name': 'Root'}],
                 'tracks': [{'node': 'Root', 'path': 'translation', 'times': [0, .1],
                             'values': [[0, 0, 0], [1, 0, 0]]}]}
        write_glb(scene, self.path)
        result = read_glb(self.path)
        self.assertEqual(result['duration'], .1)
        self.assertEqual(result['tracks'][0]['times'][-1], result['duration'])

        del scene['duration']
        write_glb(scene, self.path)
        result = read_glb(self.path)
        self.assertAlmostEqual(result['duration'], .1)

    def test_export_rejects_key_times_that_collapse_at_glb_precision(self):
        from stage.glb import write_glb

        scene = {'fps': 24, 'duration': 2, 'nodes': [{'name': 'Root'}],
                 'tracks': [{'node': 'Root', 'path': 'scale', 'times': [1, 1 + 1e-9],
                             'values': [[1, 1, 1], [2, 2, 2]]}]}
        with self.assertRaisesRegex(ValueError, 'strictly increasing.*float32'):
            write_glb(scene, self.path)
        self.assertFalse(self.path.exists())

    def test_reader_rejects_nonfinite_vertex_data_even_with_finite_bounds(self):
        from stage.glb import read_glb

        data = struct.pack('<9f', 0, 0, 0, math.nan, 1, 2, 2, 3, 1)
        write_fixture(self.path, {
            'scenes': [{'nodes': [0]}], 'nodes': [{'mesh': 0}],
            'meshes': [{'primitives': [{'attributes': {'POSITION': 0}}]}],
            'buffers': [{'byteLength': len(data)}], 'bufferViews': [{'buffer': 0, 'byteLength': len(data)}],
            'accessors': [{'bufferView': 0, 'type': 'VEC3', 'componentType': 5126, 'count': 3,
                           'min': [0, 0, 0], 'max': [2, 3, 2]}],
        }, data)
        with self.assertRaisesRegex(ValueError, 'non-finite.*accessor|accessor.*non-finite'):
            read_glb(self.path)

    def test_writer_rejects_nonfinite_vertex_data_hidden_by_bounds(self):
        from stage.glb import write_glb

        scene = {'nodes': [{'name': 'Part', 'mesh': {'primitives': [
            {'positions': [[0, 0, 0], [math.nan, 1, 2], [2, 3, 1]], 'triangles': [[0, 1, 2]]},
        ]}}]}
        with self.assertRaisesRegex(ValueError, 'non-finite.*accessor|accessor.*non-finite'):
            write_glb(scene, self.path)
        self.assertFalse(self.path.exists())

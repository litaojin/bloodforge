"""Verify native Stage export by decoding its on-disk GLB independently."""
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

CORE = Path(__file__).resolve().parents[1]
BIN = Path(os.environ.get('BLOODFORGE_CORE', CORE / 'bloodforge-core')).resolve()


def decode(path):
    data = path.read_bytes()
    assert struct.unpack_from('<4sII', data) == (b'glTF', 2, len(data))
    chunks = {}
    offset = 12
    while offset < len(data):
        size, kind = struct.unpack_from('<I4s', data, offset)
        offset += 8
        assert size % 4 == 0 and kind not in chunks and offset + size <= len(data)
        chunks[kind] = data[offset:offset + size]
        offset += size
    assert list(chunks) in ([b'JSON'], [b'JSON', b'BIN\x00'])
    return json.loads(chunks[b'JSON']), chunks.get(b'BIN\x00', b'')


def accessor(doc, blob, index):
    row = doc['accessors'][index]
    view = doc['bufferViews'][row['bufferView']]
    offset = view.get('byteOffset', 0) + row.get('byteOffset', 0)
    assert offset % 4 == 0 and view['buffer'] == 0
    fmt = '<' + {5123: 'H', 5125: 'I', 5126: 'f'}[row['componentType']] * {
        'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}[row['type']]
    size = struct.calcsize(fmt) * row['count']
    assert size <= view['byteLength'] and offset + size <= len(blob)
    return list(struct.iter_unpack(fmt, blob[offset:offset + size]))


class GLBWriteTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)
        self.project = self.base / 'shot.BFS.JSON'
        self.output = self.base / 'shot.glb'

    def invoke(self, doc, flag='-o'):
        self.project.write_text(json.dumps({'version': 1, **doc}), encoding='utf-8')
        return subprocess.run([BIN, 'stage', 'export', self.project, flag, self.output],
                              cwd=self.base, env={'PATH': '/nonexistent'},
                              capture_output=True, text=True, timeout=10)

    def export(self, doc):
        result = self.invoke(doc)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(result.stderr)
        return decode(self.output)

    def test_baked_indexed_geometry_preserves_winding_under_root_basis_change(self):
        (self.base / 'model.bf').write_text('box Crate 2 4 6\nmove Crate 10 20 30\n')
        doc, blob = self.export({'geometry': 'model.bf', 'fps': 30, 'duration': 4})
        self.assertEqual(doc['scenes'][doc['scene']]['extras']['bloodforge'],
                         {'fps': 30, 'duration': 4})
        root, = doc['scenes'][doc['scene']]['nodes']
        node = doc['nodes'][root]
        self.assertEqual(node['name'], 'Crate')
        self.assertEqual(node['translation'], [0, 0, 0])
        for actual, expected in zip(node['rotation'], [-math.sqrt(.5), 0, 0, math.sqrt(.5)]):
            self.assertAlmostEqual(actual, expected)
        primitive, = doc['meshes'][node['mesh']]['primitives']
        self.assertEqual(primitive.get('mode', 4), 4)
        position = primitive['attributes']['POSITION']
        points = accessor(doc, blob, position)
        self.assertEqual(doc['accessors'][position]['min'], [9, 18, 27])
        self.assertEqual(doc['accessors'][position]['max'], [11, 22, 33])
        indices = [i for i, in accessor(doc, blob, primitive['indices'])]
        self.assertEqual(len(indices), 36)
        for i in range(0, len(indices), 3):
            a, b, c = [points[j] for j in indices[i:i + 3]]
            ab, ac = [v - u for u, v in zip(a, b)], [v - u for u, v in zip(a, c)]
            normal = [ab[(j + 1) % 3] * ac[(j + 2) % 3] - ab[(j + 2) % 3] * ac[(j + 1) % 3]
                      for j in range(3)]
            self.assertGreater(sum(n * (p - center) for n, p, center in zip(normal, a, [10, 20, 30])), 0)

    def test_camera_uses_parent_local_look_at_and_keeps_hierarchy(self):
        doc, blob = self.export({'nodes': [
            {'name': 'Camera', 'parent': 'Rig', 'translation': [0, -3, 0],
             'look_at': [0, 0, 0], 'camera': {'yfov_degrees': 60, 'znear': .2, 'zfar': 15}},
            {'name': 'Rig', 'translation': [1, 2, 3]},
        ]})
        self.assertFalse(blob)
        self.assertNotIn('buffers', doc)
        camera, root = doc['nodes']
        self.assertEqual(doc['scenes'][doc['scene']]['nodes'], [1])
        self.assertEqual(root['children'], [0])
        self.assertEqual(root['translation'], [1, 3, -2])
        self.assertEqual(camera['translation'], [0, -3, 0])
        # Local -Z is aimed at +Y; camera local +Y goes to stage +Z.
        x, y, z, w = camera['rotation']
        for actual, expected in zip([2 * (x*z+y*w), 2 * (y*z-x*w), 1-2*(x*x+y*y)],
                                    [0, -1, 0]):
            self.assertAlmostEqual(actual, expected)
        self.assertAlmostEqual(2 * (y*z+x*w), 1)
        perspective = doc['cameras'][camera['camera']]
        self.assertEqual(perspective['type'], 'perspective')
        self.assertAlmostEqual(perspective['perspective']['yfov'], math.pi / 3)
        self.assertEqual(perspective['perspective']['znear'], .2)
        self.assertEqual(perspective['perspective']['zfar'], 15)

    def test_rejects_cycle_without_touching_output(self):
        self.output.write_bytes(b'leave this intact')
        result = self.invoke({'nodes': [{'name': 'a', 'parent': 'b'}, {'name': 'b', 'parent': 'a'}]})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('parent cycle', result.stderr)
        self.assertFalse(result.stdout)
        self.assertEqual(self.output.read_bytes(), b'leave this intact')

    def test_animation_serializes_original_keys_in_correct_basis(self):
        tracks = [
            {'node': 'Root', 'path': 'translation', 'times': [.5, 2],
             'values': [[1, 2, 3], [4, 5, 6]]},
            {'node': 'Root', 'path': 'rotation', 'times': [0, 2],
             'values': [[0, 0, 0, 2], [0, 1, 0, 0]]},
            {'node': 'Child', 'path': 'scale', 'times': [0, 2], 'interpolation': 'STEP',
             'values': [[1, 2, 3], [3, 2, 1]]},
        ]
        doc, blob = self.export({'nodes': [{'name': 'Root', 'translation': [9, 8, 7]},
                                          {'name': 'Child', 'parent': 'Root'}], 'tracks': tracks})
        self.assertEqual(doc['nodes'][0]['translation'], [9, 7, -8])
        animation, = doc['animations']
        self.assertEqual(animation['name'], 'Timeline')
        self.assertEqual(len(animation['channels']), 3)
        expect = [[(1, 3, -2), (4, 6, -5)],
                  [(-math.sqrt(.5), 0, 0, math.sqrt(.5)), (0, math.sqrt(.5), -math.sqrt(.5), 0)],
                  [(1, 2, 3), (3, 2, 1)]]
        for i, channel in enumerate(animation['channels']):
            self.assertEqual(channel['target'], {'node': int(i == 2), 'path': tracks[i]['path']})
            sampler = animation['samplers'][channel['sampler']]
            times = accessor(doc, blob, sampler['input'])
            self.assertEqual(times, [(t,) for t in tracks[i]['times']])
            self.assertEqual(doc['accessors'][sampler['input']]['min'], list(times[0]))
            self.assertEqual(doc['accessors'][sampler['input']]['max'], list(times[-1]))
            self.assertEqual(sampler['interpolation'], tracks[i].get('interpolation', 'LINEAR'))
            values = accessor(doc, blob, sampler['output'])
            self.assertEqual(len(values), len(expect[i]))
            for actual, expected in zip(values, expect[i]):
                for a, b in zip(actual, expected):
                    self.assertAlmostEqual(a, b)

    def test_rejects_unrepresentable_or_unsupported_animation_without_creating_file(self):
        track = {'node': 'a', 'path': 'scale', 'times': [0, 1], 'values': [[1, 1, 1], [2, 2, 2]]}
        for bad, diagnostic in (
            (dict(track, times=[1, 1 + 1e-8]), 'float32'),
            (dict(track, values=[[1, 1, 1], [1e50, 2, 2]]), 'float32'),
            (dict(track, values=[[1, 1, 1], [1e-50, 2, 2]]), 'float32'),
            (dict(track, tangents=[]), 'unknown field tangents'),
            (dict(track, interpolation='CUBICSPLINE'), 'LINEAR or STEP'),
        ):
            with self.subTest(bad=bad):
                result = self.invoke({'nodes': [{'name': 'a'}], 'tracks': [bad]})
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(diagnostic, result.stderr)
                self.assertFalse(result.stdout)
                self.assertFalse(self.output.exists())

    def test_refuses_spatial_camera_tracks(self):
        for path, mode in [('translation', 'SPLINE'), ('look_at', 'LINEAR')]:
            track = dict(node='Cam', path=path, interpolation=mode,
                         times=[0, 1], values=[[1, 0, 0], [0, 1, 0]])
            result = self.invoke(dict(nodes=[dict(name='Cam', camera={})], tracks=[track]))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('GLB export does not support', result.stderr)
            self.assertFalse(result.stdout)
            self.assertFalse(self.output.exists())

    def test_refuses_native_camera_easing_without_publishing_a_glb(self):
        track = dict(node='Cam', path='translation', interpolation='SMOOTHSTEP',
                     times=[0, 1], values=[[0, 0, 0], [0, 1, 0]])
        result = self.invoke(dict(nodes=[dict(name='Cam', camera={})], tracks=[track]))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('GLB export does not support SMOOTHSTEP', result.stderr)
        self.assertFalse(result.stdout)
        self.assertFalse(self.output.exists())

    def test_embeds_texture_and_preserves_materials_and_top_left_uvs(self):
        from base64 import b64decode
        png = b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAF'
                        'AAH/iZk9HQAAAABJRU5ErkJggg==')
        (self.base / 'pixel.PNG').write_bytes(png)
        (self.base / 'model.bf').write_text('box a 2 4 6\nmove a 10 20 30\nbox b 1 1 1\n'
                                            'color b .25 .5 .75\nbox c 1 1 1\n')
        doc, blob = self.export({
            'geometry': 'model.bf', 'textures': {'pixel': 'pixel.PNG'},
            'materials': {'Paint': {'base_color': [.25, .5, .75, .5], 'metallic': .3,
                                    'roughness': .4, 'texture': 'pixel'}},
            'nodes': [{'name': 'a', 'material': 'Paint', 'uv_axes': 'xz'},
                      {'name': 'b'}, {'name': 'c', 'material': '@b'}],
        })
        a, b, c = [doc['meshes'][node['mesh']]['primitives'][0] for node in doc['nodes']]
        points = accessor(doc, blob, a['attributes']['POSITION'])
        uv = accessor(doc, blob, a['attributes']['TEXCOORD_0'])
        self.assertEqual(uv, [((x - 9) / 2, (33 - z) / 6) for x, _, z in points])
        material = doc['materials'][a['material']]
        self.assertEqual(material['name'], 'Paint')
        self.assertEqual(material['alphaMode'], 'BLEND')
        pbr = material['pbrMetallicRoughness']
        self.assertEqual(pbr['baseColorFactor'], [.25, .5, .75, .5])
        self.assertEqual(pbr['metallicFactor'], .3)
        self.assertEqual(pbr['roughnessFactor'], .4)
        image = doc['images'][doc['textures'][pbr['baseColorTexture']['index']]['source']]
        self.assertEqual(image['mimeType'], 'image/png')
        self.assertNotIn('uri', image)
        self.assertNotIn('uri', doc['buffers'][0])
        view = doc['bufferViews'][image['bufferView']]
        self.assertEqual(view['byteOffset'] % 4, 0)
        self.assertEqual(blob[view['byteOffset']:view['byteOffset'] + view['byteLength']], png)
        self.assertEqual(b['material'], c['material'])
        self.assertEqual(doc['materials'][b['material']]['pbrMetallicRoughness']['baseColorFactor'],
                         [.25, .5, .75, 1])

    def test_rejects_empty_or_mislabeled_texture(self):
        for data in (b'', b'not a PNG'):
            with self.subTest(data=data):
                (self.base / 'bad.png').write_bytes(data)
                result = self.invoke({'textures': {'bad': 'bad.png'}})
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('PNG', result.stderr)
                self.assertFalse(result.stdout)
                self.assertFalse(self.output.exists())

    def test_writes_punctual_light_references_and_spot_parameters(self):
        doc, _ = self.export({'nodes': [
            {'name': 'Sun', 'light': {'type': 'directional'}},
            {'name': 'Empty'},
            {'name': 'Spot', 'parent': 'Empty', 'light': {'type': 'spot', 'color': [.1, .2, .3],
                                                        'intensity': 12, 'range': 15, 'inner': .1, 'outer': .4}},
            {'name': 'Bulb', 'light': {'type': 'point', 'range': 4}},
        ]})
        ext = 'KHR_lights_punctual'
        self.assertEqual(doc['extensionsUsed'], [ext])
        lights = doc['extensions'][ext]['lights']
        self.assertNotIn('extensions', doc['nodes'][1])
        sun, spot, bulb = [lights[doc['nodes'][i]['extensions'][ext]['light']] for i in [0, 2, 3]]
        self.assertEqual(sun, {'name': 'Sun', 'type': 'directional', 'color': [1, 1, 1], 'intensity': 1})
        self.assertEqual(spot, {'name': 'Spot', 'type': 'spot', 'color': [.1, .2, .3], 'intensity': 12,
                                'range': 15, 'spot': {'innerConeAngle': .1, 'outerConeAngle': .4}})
        self.assertEqual(bulb['type'], 'point')
        self.assertEqual(bulb['range'], 4)
        self.assertNotIn('spot', bulb)

    def test_rejects_unsupported_light_settings(self):
        result = self.invoke({'nodes': [{'name': 'Lamp', 'light': {'type': 'point', 'outer': .4}}]})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('spot', result.stderr)
        self.assertFalse(result.stdout)
        self.assertFalse(self.output.exists())


    def test_export_prints_path_and_refuses_to_replace_existing_output(self):
        self.output = self.base / 'shot.GLB'
        first = self.invoke({}, '--output')
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(first.stdout, f'{self.output}\n')
        original = self.output.read_bytes()
        again = self.invoke({'fps': 30})
        self.assertNotEqual(again.returncode, 0)
        self.assertIn('output already exists', again.stderr)
        self.assertFalse(again.stdout)
        self.assertEqual(self.output.read_bytes(), original)

    def test_rejects_non_glb_extension(self):
        self.output = self.base / 'not-a-glb.txt'
        result = self.invoke({})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('output must end in .glb', result.stderr)
        self.assertFalse(result.stdout)
        self.assertFalse(self.output.exists())


if __name__ == '__main__':
    unittest.main()

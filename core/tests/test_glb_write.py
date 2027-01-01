"""Verify native Stage export by decoding its on-disk GLB independently."""
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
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
    @unittest.skipUnless(sys.platform == 'linux' and shutil.which('cc'), 'requires Linux and a C compiler')
    def test_frozen_export_does_not_publish_on_staging_close_error(self):
        project = CORE.parent / 'examples/night-shift/night.bfs.json'
        with tempfile.TemporaryDirectory() as directory:
            shim = Path(directory) / 'fail_close.so'
            subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-shared', '-fPIC',
                            Path(__file__).with_name('fail_depth_close.c'), '-o', shim, '-ldl'],
                           check=True, timeout=30)
            result = subprocess.run([BIN, 'stage', 'export', project, '--frame', '108', '-o', self.output],
                                    cwd=self.base, text=True, capture_output=True, timeout=30,
                                    env={**os.environ, 'LD_PRELOAD': str(shim),
                                         'BLOODFORGE_TEST_DEPTH_STAGING_PREFIX': str(self.base / '.shot.glb.blood-tmp-'),
                                         'BLOODFORGE_TEST_DEPTH_OUTPUT': str(self.output)})
        self.assertIn('injected staging close EIO (destination absent)', result.stderr)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertEqual(list(self.base.iterdir()), [])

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

    def freeze(self, project, frame):
        return subprocess.run([BIN, 'stage', 'export', project, '--frame', str(frame), '-o', self.output],
                              cwd=self.base, env={'PATH': '/nonexistent'},
                              capture_output=True, text=True, timeout=10)

    def test_night_shift_freezes_the_landing_and_close_camera(self):
        project = CORE.parent / 'examples/night-shift/night.bfs.json'
        result = self.freeze(project, 108)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f'{self.output}\n')
        self.assertFalse(result.stderr)
        doc, blob = decode(self.output)
        self.assertNotIn('animations', doc)
        self.assertNotIn('uri', doc['buffers'][0])
        nodes = {node['name']: i for i, node in enumerate(doc['nodes'])}
        actor, cup, foot, close = [doc['nodes'][nodes[name]] for name in ('Actor', 'Cup', 'Foot', 'Close')]
        self.assertIn(nodes['Cup'], actor['children'])
        self.assertIn(nodes['Foot'], cup['children'])
        roots = doc['scenes'][doc['scene']]['nodes']
        self.assertIn(nodes['Actor'], roots)
        self.assertIn(nodes['Close'], roots)
        self.assertEqual([n['name'] for n in doc['nodes'] if 'camera' in n], ['Close'])
        camera, = doc['cameras']
        self.assertEqual(close['camera'], 0)
        self.assertEqual(camera['name'], 'Close')
        self.assertAlmostEqual(camera['perspective']['yfov'], math.radians(26))
        self.assertEqual(close['translation'], [1, .797, 2.32])
        # glTF camera -Z points toward the saved target in Y-up space.
        x, y, z, w = close['rotation']
        direction = (0, .309, -2.05)
        for actual, v in zip((-2*(x*z+y*w), -2*(y*z-x*w), 2*(x*x+y*y)-1), direction):
            self.assertAlmostEqual(actual, v / math.hypot(*direction), places=12)

        # Actor is at its last seconds key; Cup reaches the cup_lands event key.
        self.assertEqual(actor['translation'], [.19, 0, -.34])
        self.assertEqual(cup['translation'], [.81, -.61, .75])
        self.assertEqual(foot['translation'], [0, 0, .022])
        primitive, = doc['meshes'][foot['mesh']]['primitives']
        vertices = accessor(doc, blob, primitive['attributes']['POSITION'])
        indices = [i for i, in accessor(doc, blob, primitive['indices'])]
        self.assertEqual(set(indices), set(range(len(vertices))))
        self.assertEqual(len(indices), 32 * 4 * 3)
        material = doc['materials'][primitive['material']]
        self.assertEqual(material['name'], 'Ink')
        self.assertEqual(material['pbrMetallicRoughness']['baseColorFactor'], [.025, .043, .06, 1])

        # Apply emitted local transforms to decoded binary vertices. At landing
        # the foot's lowest ring rests on stage Z=.75, which is glTF Y=.75.
        def transform(node, point):
            x, y, z, w = node['rotation']
            a, b, c = [u * s for u, s in zip(point, node['scale'])]
            u, v, t = (y*c-z*b, z*a-x*c, x*b-y*a)
            return [node['translation'][i] + p for i, p in enumerate((
                a + 2*(w*u+y*t-z*v), b + 2*(w*v+z*u-x*t), c + 2*(w*t+x*v-y*u)))]

        points = [transform(actor, transform(cup, transform(foot, v))) for v in vertices]
        for axis, (low, high) in enumerate(((.868, 1.132), (.75, .794), (.138, .402))):
            self.assertAlmostEqual(min(p[axis] for p in points), low, places=7)
            self.assertAlmostEqual(max(p[axis] for p in points), high, places=7)

        # Reach has independent rotation and scale keys on the same event.
        reach, wrist = [doc['nodes'][nodes[name]] for name in ('Reach', 'Wrist')]
        self.assertIn(nodes['Reach'], actor['children'])
        self.assertIn(nodes['Wrist'], reach['children'])
        wrist_world = transform(actor, transform(reach, transform(wrist, (0, 0, 0))))
        for actual, v in zip(wrist_world, (.738078, .944668, .213282)):
            self.assertAlmostEqual(actual, v, places=9)

    def test_frozen_export_applies_the_cut_at_its_first_frame(self):
        project = CORE.parent / 'examples/night-shift/night.bfs.json'
        for frame, camera in ((0, 'Wide'), (47, 'Wide'), (48, 'Medium'),
                              (95, 'Medium'), (96, 'Close'), (143, 'Close')):
            with self.subTest(frame=frame):
                result = self.freeze(project, frame)
                self.assertEqual(result.returncode, 0, result.stderr)
                doc, _ = decode(self.output)
                self.assertEqual([c['name'] for c in doc['cameras']], [camera])
                self.assertEqual([n['name'] for n in doc['nodes'] if 'camera' in n], [camera])
                self.output.unlink()

    def test_freezes_eased_parented_camera_and_light_without_shots(self):
        self.project.write_text(json.dumps({
            'version': 1, 'fps': 10, 'duration': 2,
            'nodes': [{'name': 'Rig', 'scale': [1, 2, 3]},
                      {'name': 'Cam', 'parent': 'Rig', 'camera': {}, 'translation': [0, -3, 0]},
                      {'name': 'Lamp', 'parent': 'Cam', 'light': {'type': 'point', 'range': 5}},
                      {'name': 'Alternate', 'camera': {}}],
            'tracks': [
                {'node': 'Cam', 'path': 'translation', 'interpolation': 'SMOOTHSTEP',
                 'frames': [0, 16], 'values': [[0, -4, 0], [0, -4, 16]]},
                {'node': 'Cam', 'path': 'look_at', 'frames': [0, 16],
                 'values': [[0, 0, 0], [0, 0, 10]]},
                {'node': 'Lamp', 'path': 'light.intensity', 'frames': [0, 16], 'values': [8, 16]},
                {'node': 'Lamp', 'path': 'light.color', 'frames': [0, 16],
                 'values': [[.5, 0, 1], [1, 1, 0]]},
            ],
        }))
        result = subprocess.run([BIN, 'stage', 'export', self.project, '--output', self.output, '--frame', '4'],
                                cwd=self.base, env={'PATH': '/nonexistent'},
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        doc, blob = decode(self.output)
        self.assertFalse(blob)
        self.assertNotIn('animations', doc)
        rig, cam, lamp, alternate = doc['nodes']
        self.assertEqual(rig['children'], [1])
        self.assertEqual(rig['scale'], [1, 2, 3])
        self.assertEqual(cam['children'], [2])
        self.assertEqual(cam['camera'], 0)
        self.assertEqual(alternate['camera'], 1)
        self.assertEqual([c['name'] for c in doc['cameras']], ['Cam', 'Alternate'])
        # Smoothstep(.25) * 16 = 2.5. The linear look-at key has the same
        # height here, so camera local forward is +Y, not pitched up/down.
        for actual, expected in zip(cam['translation'], (0, -4, 2.5)):
            self.assertAlmostEqual(actual, expected, places=12)
        x, y, z, w = cam['rotation']
        self.assertAlmostEqual(2*(x*w-y*z), 1, places=12)
        self.assertAlmostEqual(2*(x*x+y*y)-1, 0, places=12)
        ext = 'KHR_lights_punctual'
        self.assertEqual(lamp['extensions'][ext]['light'], 0)
        light, = doc['extensions'][ext]['lights']
        self.assertEqual(light, dict(name='Lamp', type='point', intensity=10,
                                     color=[.625, .25, .75], range=5))

    def test_frozen_export_validates_options_and_preserves_existing_output(self):
        self.project.write_text('{"version":1,"fps":12,"duration":2}')
        for flags, status, diagnostic in (
            (['--frame', '24', '-o', self.output], 1, 'frame must be in [0, 24)'),
            (['--frame', '4.0', '-o', self.output], 2, '--frame requires a nonnegative integer'),
            (['--frame', '-1', '-o', self.output], 2, '--frame requires a nonnegative integer'),
            (['--frame', '18446744073709551616', '-o', self.output], 2, '--frame requires a nonnegative integer'),
            (['-o', self.output, '--frame'], 2, 'usage:'),
            (['--frame', '-o', self.output], 2, 'usage:'),
            (['--frame', '0', '-o'], 2, 'usage:'),
            (['--frame', '0'], 2, 'usage:'),
            (['--frame', '0', '-o', self.output, '--frame', '0'], 2, 'usage:'),
            (['--frame', '0', '--output', self.output, '-o', self.output], 2, 'usage:'),
            (['--time', '0', '-o', self.output], 2, 'usage:'),
        ):
            with self.subTest(flags=flags):
                result = subprocess.run([BIN, 'stage', 'export', self.project, *flags], cwd=self.base,
                                        env={'PATH': '/nonexistent'}, capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, status, result.stderr)
                self.assertIn(diagnostic, result.stderr)
                self.assertFalse(result.stdout)
                self.assertFalse(self.output.exists())

        self.output.write_bytes(b'preserve frozen destination')
        again = self.freeze(self.project, 0)
        self.assertEqual(again.returncode, 1, again.stderr)
        self.assertIn('output already exists', again.stderr)
        self.assertFalse(again.stdout)
        self.assertEqual(self.output.read_bytes(), b'preserve frozen destination')
        self.assertCountEqual(self.base.iterdir(), [self.project, self.output])

    def test_frozen_export_refuses_unrepresentable_pose(self):
        self.project.write_text(json.dumps({
            'version': 1,
            'nodes': [{'name': 'Node'}],
            'tracks': [{'node': 'Node', 'path': 'scale', 'frames': [0, 1],
                        'values': [[1, 1, 1], [1e50, 1, 1]]}],
        }))
        result = self.freeze(self.project, 1)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('float32', result.stderr)
        self.assertFalse(result.stdout)
        self.assertFalse(self.output.exists())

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

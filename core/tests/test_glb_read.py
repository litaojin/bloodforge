"""Subprocess contract for the native Stage GLB reader."""
import base64
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
BIN = Path(os.environ.get('BLOODFORGE_CORE', ROOT / 'bin' / 'bloodforge')).resolve()


def glb(doc, payload=None):
    def chunk(kind, data, pad):
        data += pad * (-len(data) % 4)
        return struct.pack('<I4s', len(data), kind) + data

    chunks = chunk(b'JSON', json.dumps(doc).encode(), b' ')
    if payload is not None:
        chunks += chunk(b'BIN\0', payload, b'\0')
    return struct.pack('<4sII', b'glTF', 2, 12 + len(chunks)) + chunks


class GlbReadTests(unittest.TestCase):
    def invoke(self, data, *args):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'scene.GLB'
            path.write_bytes(data)
            return subprocess.run([BIN, 'stage', 'inspect', path, *args], cwd=directory,
                                  env={'PATH': ''}, capture_output=True, text=True, timeout=10)

    def report(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, '')
        return json.loads(result.stdout, parse_constant=self.fail)

    def test_static_scene_preserves_hierarchy_and_converts_y_up(self):
        report = self.report(self.invoke(glb({'asset': {'version': '2.0'}, 'nodes': [
            {'name': 'child', 'translation': [0, 2, 3]},
            {'name': 'parent', 'translation': [1, 2, 3], 'scale': [1, 2, 3], 'children': [0]},
        ], 'scenes': [{'nodes': [1]}]})))
        self.assertEqual(list(report['positions']), ['parent', 'child'])
        positions = report.pop('positions')
        self.assertEqual(report, dict(axis_up='Z', unit='m', fps=24, duration=0, time=0,
                                      nodes=2, meshes=0, cameras=[], lights=[], textures=[], tracks=0))
        for name, xyz in {'parent': [1, -3, 2], 'child': [1, -12, 6]}.items():
            for actual, expected in zip(positions[name], xyz, strict=True):
                self.assertAlmostEqual(actual, expected)

    def compare_roundtrip(self, scene, *times):
        from stage.cli import inspect
        from stage.glb import read_glb, write_glb

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'reference.glb'
            write_glb(scene, path)
            restored = read_glb(path)
            for time in times:
                with self.subTest(time=time):
                    actual = self.report(self.invoke(path.read_bytes(), '--time', str(time)))
                    expected = inspect(restored, time)
                    positions = actual.pop('positions')
                    wanted = expected.pop('positions')
                    self.assertEqual(actual, expected)
                    self.assertEqual(list(positions), list(wanted))
                    for name, xyz in wanted.items():
                        for left, right in zip(positions[name], xyz, strict=True):
                            self.assertAlmostEqual(left, right, places=6)

    def test_python_roundtrip_reports_meshes_cameras_lights_and_sorted_textures(self):
        png = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScLbtAAAAABJRU5ErkJggg==')
        self.compare_roundtrip({
            'fps': 30, 'duration': 3.5,
            'nodes': [
                {'name': 'Child', 'parent': 'Root', 'translation': [1, 2, 3], 'mesh': {'primitives': [{
                    'positions': [[0, 0, 0], [1, 0, 0], [0, 1, 0]], 'triangles': [[0, 1, 2]],
                    'normals': [[0, 0, 1]] * 3, 'uv': [[0, 0], [1, 0], [0, 1]], 'material': 'Paint',
                }]}},
                {'name': 'Root', 'translation': [-1, 2, 3], 'scale': [2, 3, 4]},
                {'name': 'Wide', 'camera': {'yfov': 1.2, 'znear': 0.1, 'zfar': 30}},
                {'name': 'Key', 'light': {'type': 'spot', 'color': [1, 0.8, 0.6], 'inner': 0.2, 'outer': 0.4}},
            ],
            'textures': {name: {'mime': 'image/png', 'data': png} for name in ('Zinc', 'Amber')},
            'materials': {'Paint': {'base_color': [1, 0.2, 0.1, 1], 'metallic': 0.2,
                                    'roughness': 0.5, 'texture': 'Amber'}},
        }, 0, 3.5)

    def test_python_roundtrip_samples_linear_and_step_trs_with_rounded_end(self):
        end = 1.2
        q = math.sqrt(0.5)
        self.compare_roundtrip({
            'duration': end,
            'nodes': [{'name': 'Arm', 'scale': [2, 1, 3]},
                      {'name': 'Joint', 'parent': 'Arm', 'translation': [1, 2, 3]},
                      {'name': 'Tip', 'parent': 'Joint', 'translation': [1, 0, 0]}],
            'tracks': [
                {'node': 'Arm', 'path': 'translation', 'times': [0, end],
                 'values': [[0, 0, 0], [4, 2, -3]]},
                {'node': 'Arm', 'path': 'rotation', 'times': [0, end],
                 'values': [[0, 0, 0, 1], [0, 0, -q, -q]]},
                {'node': 'Joint', 'path': 'scale', 'times': [0, 0.5, end], 'interpolation': 'STEP',
                 'values': [[1, 1, 1], [2, 1, 1], [3, 1, 1]]},
            ],
        }, 0, 0.25, 0.5, 0.8, end)

    def assert_rejected(self, data, diagnostic, *args):
        result = self.invoke(data, *args)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertIn(diagnostic, result.stderr)

    def test_rejects_unsupported_minimum_asset_version(self):
        data = glb({'asset': {'version': '2.0', 'minVersion': '2.1'}})
        self.assert_rejected(data, 'minVersion')

    def test_rejects_empty_animation(self):
        data = glb({'asset': {'version': '2.0'}, 'animations': [{'channels': [], 'samplers': []}]})
        self.assert_rejected(data, 'nonempty')

    def test_rejects_truncated_glb(self):
        self.assert_rejected(glb({'asset': {'version': '2.0'}})[:-4], 'header or file length')

    def test_rejects_unsupported_scene_features_without_partial_output(self):
        for definition, diagnostic in (
            ({'extensionsRequired': ['EXT_other']}, 'unsupported glTF extension'),
            ({'extensionsUsed': ['EXT_other']}, 'unsupported glTF extension'),
            ({'buffers': [{'uri': 'another.bin', 'byteLength': 4}]}, 'one embedded BIN'),
            ({'nodes': [{'matrix': [1, 0, 0, 0] * 4}]}, 'matrix transforms'),
            ({'nodes': [{'camera': 0}], 'cameras': [{'type': 'orthographic'}]}, 'perspective'),
            ({'nodes': [{'children': [1]}, {'children': [0]}]}, 'hierarchy cycle'),
            ({'nodes': [{'children': [2]}, {'children': [2]}, {}]}, 'multiple parents'),
        ):
            with self.subTest(definition=definition):
                self.assert_rejected(glb({'asset': {'version': '2.0'}, **definition}), diagnostic)

    def test_strided_attributes_and_triangle_index_validation(self):
        payload = b''.join(struct.pack('<3f2B2x', *row) for row in (
            (0, 0, 0, 0, 0), (1, 0, 0, 255, 0), (0, 1, 0, 0, 255))) + bytes((0, 1, 2))
        doc = {
            'asset': {'version': '2.0'}, 'buffers': [{'byteLength': len(payload)}],
            'bufferViews': [{'buffer': 0, 'byteLength': 48, 'byteStride': 16},
                            {'buffer': 0, 'byteLength': 3, 'byteOffset': 48}],
            'accessors': [{'bufferView': 0, 'componentType': 5126, 'type': 'VEC3', 'count': 3},
                          {'bufferView': 0, 'componentType': 5121, 'type': 'VEC2', 'count': 3,
                           'byteOffset': 12, 'normalized': True},
                          {'bufferView': 1, 'componentType': 5121, 'type': 'SCALAR', 'count': 3}],
            'nodes': [{'mesh': 0}, {'mesh': 0}],
            'meshes': [{'primitives': [{'attributes': {'POSITION': 0, 'TEXCOORD_0': 1}, 'indices': 2}]}],
        }
        self.assertEqual(self.report(self.invoke(glb(doc, payload)))['meshes'], 2)
        self.assert_rejected(glb(doc, payload[:-1] + b'\x03'), 'triangle index exceeds vertex count')
        doc['accessors'][0]['count'] = 4
        self.assert_rejected(glb(doc, payload), 'exceeds its bufferView')
        doc['accessors'][0].update(count=3, sparse={})
        self.assert_rejected(glb(doc, payload), 'sparse accessors')


if __name__ == '__main__':
    unittest.main()

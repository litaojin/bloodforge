"""Native stage inspect subprocess contract; no Python in the executable."""
import json
from math import sqrt
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

CORE = Path(__file__).resolve().parents[1]
BIN = Path(os.environ.get('BLOODFORGE_CORE', CORE / 'bloodforge-core')).resolve()


def invoke(path, *args):
    return subprocess.run([BIN, 'stage', 'inspect', path, *args],
                          capture_output=True, text=True, timeout=10)


class StageTests(unittest.TestCase):
    def report(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(result.stderr)
        return json.loads(result.stdout, parse_constant=self.fail)

    def test_empty_project_has_fixed_contract_and_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'scene.bfs.json'
            path.write_text('{"version":1}', encoding='utf-8')
            actual = self.report(invoke(path))
        self.assertEqual(actual, dict(axis_up='Z', unit='m', fps=24, duration=3, time=0,
                                      nodes=0, meshes=0, cameras=[], lights=[], textures=[],
                                      tracks=0, positions={}))

    def test_geometry_counts_real_objects_and_appends_implicit_nodes_in_order(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'scene.BFS.JSON'
            (path.parent / 'meshes.bf').write_text('box b 1 2 3\nmove b 9 8 7\n'
                                                   'sphere a 1 4 2\ncylinder c 1 1 3\n')
            path.write_text(json.dumps({'version': 1, 'geometry': 'meshes.bf', 'nodes': [
                {'name': 'a', 'translation': [1, 2, 3]},
                {'name': 'Camera', 'camera': {}, 'translation': [2, 3, 4]},
                {'name': 'Key', 'light': {'type': 'point'}},
            ]}))
            report = self.report(invoke(path))
        self.assertEqual((report['nodes'], report['meshes']), (5, 3))
        self.assertEqual(report['cameras'], ['Camera'])
        self.assertEqual(report['lights'], ['Key'])
        self.assertEqual(list(report['positions']), ['a', 'Camera', 'Key', 'b', 'c'])
        self.assertEqual(report['positions']['a'], [1, 2, 3])
        self.assertEqual(report['positions']['b'], [0, 0, 0], 'mesh translation is baked into vertices')

    def test_later_node_can_reference_an_earlier_implicit_material(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'scene.bfs.json'
            (path.parent / 'mesh.bf').write_text('box a 1 1 1\nbox b 1 1 1\n')
            path.write_text(json.dumps({'version': 1, 'geometry': 'mesh.bf', 'nodes': [
                {'name': 'a'}, {'name': 'b', 'material': '@a'},
            ]}))
            self.assertEqual(self.report(invoke(path))['meshes'], 2)

    def test_geometry_assets_cannot_escape_by_traversal_or_symlink(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            outside = base / 'outside.bf'
            outside.write_text('box leaked 1 1 1\n')
            folder = base / 'project'
            folder.mkdir()
            (folder / 'alias.bf').symlink_to(outside)
            (folder / 'in.bf').write_text('box inside 1 1 1\n')
            (folder / 'safe.bf').symlink_to('in.bf')
            path = folder / 'scene.bfs.json'
            path.write_text(json.dumps({'version': 1, 'geometry': 'safe.bf'}))
            self.assertEqual(self.report(invoke(path))['meshes'], 1)
            for name in ('../outside.bf', 'alias.bf', str(outside), 'unused/../in.bf'):
                with self.subTest(name=name):
                    path.write_text(json.dumps({'version': 1, 'geometry': name}))
                    result = invoke(path)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertFalse(result.stdout)
                    self.assertTrue(result.stderr)

    def test_nested_transforms_track_sampling_and_local_look_at(self):
        path = CORE / 'tests' / 'fixtures' / 'nested.bfs.json'
        for time, leaf in ((0, [12, 3, 0]), (1, [10 + 5/sqrt(2), 1/sqrt(2), 0]),
                           (2, [26, -4, 0]), (4, [26, -9, 0])):
            with self.subTest(time=time):
                report = self.report(invoke(path, '--time', str(time)))
                self.assertEqual((report['tracks'], report['fps'], report['duration'], report['time']),
                                 (4, 30, 4, time))
                for name, expected in (('leaf', leaf), ('aim_child', [0, 3, 0])):
                    for actual, wanted in zip(report['positions'][name], expected):
                        self.assertAlmostEqual(actual, wanted)

    def test_invalid_hierarchy_or_animation_has_no_stdout(self):
        nodes = [{'name': 'a', 'parent': 'b'}, {'name': 'b', 'parent': 'a'}]
        track = {'node': 'a', 'path': 'rotation', 'times': [0, 1],
                 'values': [[0, 0, 0, 1], [0, 0, 1, 0]]}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'scene.bfs.json'
            for doc in ({'nodes': nodes}, {'nodes': nodes[:1]},
                        {'nodes': [{'name': 'a', 'rotation': [0, 0, 0, 0]}]},
                        {'nodes': [{'name': 'a'}], 'tracks': [track, track]},
                        {'nodes': [{'name': 'a'}], 'tracks': [dict(track, times=[1, 1])]},
                        {'nodes': [{'name': 'a'}], 'tracks': [dict(track, interpolation='CUBIC')]}):
                with self.subTest(doc=doc):
                    path.write_text(json.dumps({'version': 1, **doc}))
                    result = invoke(path)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertFalse(result.stdout)
                    self.assertTrue(result.stderr)

    def test_room_reports_textures_cameras_lights_and_animation(self):
        path = CORE.parent / 'examples' / 'room' / 'room.bfs.json'
        report = self.report(invoke(path, '--time', '1.5'))
        self.assertEqual(report['textures'], ['Grid'])
        self.assertEqual(report['cameras'], ['Wide', 'Follow'])
        self.assertEqual(report['lights'], ['Key', 'Fill'])
        self.assertEqual(report['positions']['Walker'], [-0.6, 0, 0])
        self.assertEqual(report['positions']['ActorTorso'], [-0.6, 0, 0])
        self.assertEqual(report['tracks'], 4)

    def test_invalid_project_parameters_and_assets_have_no_stdout(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'scene.bfs.json'
            (path.parent / 'model.bf').write_text('box a 1 1 1\n')
            (path.parent / 'broken.bf').write_text('box a 0 1 1\n')
            (path.parent / 'texture.PNG').touch()
            with (path.parent / 'oversized.png').open('wb') as output:
                output.truncate(32 * 1024 * 1024 + 1)
            for doc in (
                {'fps': 24.0}, {'duration': 0}, {'geometry': 'broken.bf'},
                {'textures': {'bad': 'missing.png'}}, {'textures': {'bad': 'oversized.png'}},
                {'textures': {'bad': 'model.bf'}}, {'materials': {'bad': {'metallic': 2}}},
                {'materials': {'bad': {'texture': 'missing'}}},
                {'nodes': [{'name': 'a', 'camera': {'znear': 5, 'zfar': 1}}]},
                {'nodes': [{'name': 'a', 'light': {'type': 'directional', 'range': 1}}]},
                {'nodes': [{'name': 'a', 'light': {'type': 'spot', 'inner': 1, 'outer': .2}}]},
                {'nodes': [{'name': 'a', 'uv_axes': 'xy'}]},
                {'geometry': 'model.bf', 'nodes': [{'name': 'a', 'material': 'unknown'}]},
                {'geometry': 'model.bf', 'nodes': [{'name': 'a', 'uv_axes': 'zz'}]},
                {'geometry': 'model.bf', 'materials': {'@a': {}}},
                {'geometry': 'model.bf', 'nodes': [{'name': 'a', 'material': 'paint'}],
                 'materials': {'paint': {'texture': 'Tex'}}, 'textures': {'Tex': 'texture.PNG'}},
            ):
                with self.subTest(doc=doc):
                    path.write_text(json.dumps({'version': 1, **doc}))
                    result = invoke(path)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertFalse(result.stdout)
                    self.assertTrue(result.stderr)
            path.write_text(json.dumps({'version': 1, 'textures': {'Z': 'texture.PNG', 'A': 'texture.PNG'}}))
            self.assertEqual(self.report(invoke(path))['textures'], ['A', 'Z'])
            for args in (('--time', 'nan'), ('--time', '-1'), ('--time', '4'), ('--time',), ('--look', 'x')):
                with self.subTest(args=args):
                    result = invoke(path, *args)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertFalse(result.stdout)
                    self.assertTrue(result.stderr)

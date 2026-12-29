import pathlib
import tempfile
import unittest

from stage.scene import load_project, look_at, sample_track, world_matrices


class StageSceneTest(unittest.TestCase):
    def test_parent_timeline_shared_by_two_cameras(self):
        scene = {'nodes': [{'name': 'actor'}, {'name': 'head', 'parent': 'actor', 'translation': [0, 0, 1.65]}, {'name': 'wide'}, {'name': 'close'}],
                 'tracks': [{'node': 'actor', 'path': 'translation', 'times': [0, 2], 'values': [[0, 0, 0], [4, 0, 0]]}]}
        pose = world_matrices(scene, 1)
        self.assertEqual([pose['head'][i][3] for i in range(3)], [2, 0, 1.65])
        self.assertEqual(pose['wide'], pose['close'])

    def test_quaternion_shortest_path(self):
        track = {'path': 'rotation', 'times': [0, 1], 'values': [[0, 0, 0, 1], [0, 0, 0, -1]]}
        self.assertEqual(sample_track(track, 0.5), [0, 0, 0, 1])

    def test_look_at_orients_camera_negative_z_axis(self):
        q = look_at([0, -4, 0], [0, 0, 0])
        matrix = world_matrices({'nodes': [{'name': 'camera', 'rotation': q}]}, 0)['camera']
        for value, wanted in zip([-row[2] for row in matrix[:3]], [0, 1, 0]):
            self.assertAlmostEqual(value, wanted)

    def test_cycle_rejected(self):
        with self.assertRaisesRegex(ValueError, 'cycle'):
            world_matrices({'nodes': [{'name': 'a', 'parent': 'b'}, {'name': 'b', 'parent': 'a'}]}, 0)

    def test_project_uses_blood_mesh_and_planar_uv(self):
        root = pathlib.Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            (base / 'geometry.bf').write_text('box wall 2 3 0.2\n')
            (base / 'room.bfs.json').write_text('{"version":1,"geometry":"geometry.bf","nodes":[{"name":"wall","uv_axes":"xy","material":"basic"}],"materials":{"basic":{}}}')
            scene = load_project(base / 'room.bfs.json', root / 'bin' / 'bloodforge-core')
        prim = scene['nodes'][0]['mesh']['primitives'][0]
        self.assertEqual(len(prim['triangles']), 12)
        self.assertEqual(prim['material'], 'basic')
        self.assertEqual({p[0] for p in prim['uv']}, {0, 1})

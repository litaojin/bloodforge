"""Rigid attachment is baked into two ordinary replacement channels."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

BIN = Path(os.environ.get('BLOODFORGE_CORE', 'bin/bloodforge')).resolve()


class AttachTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'lock.bfs.json'
        self.scene = dict(version=1, fps=10, duration=1, nodes=[
            dict(name='Body'), dict(name='Boot', parent='Body'),
            dict(name='Toe', parent='Boot', translation=[1, 0, 0])], tracks=[
            dict(node='Body', path='translation', times=[0, .9], values=[[0, 0, 0], [9, 0, 0]]),
            dict(node='Body', path='rotation', times=[.3, .7], values=[[0, 0, 0, 1], [0, 0, 1, 0]]),
            dict(node='Boot', path='translation', frames=[0, 6], interpolation='STEP',
                 values=[[2, 0, 0], [4, 0, 0]])])

    def bake(self, node='Boot', parent='Body', ref='-', start=3, end=8):
        data = json.dumps(self.scene)
        self.path.write_text(data)
        result = subprocess.run([BIN, 'stage', 'attach', self.path, node, parent, ref,
                                 str(start), str(end)], capture_output=True, text=True, timeout=10)
        self.assertEqual(self.path.read_text(), data)
        return result

    def poses(self):
        self.path.write_text(json.dumps(self.scene))
        return [json.loads(subprocess.check_output([BIN, 'stage', 'inspect', self.path,
                                                    '--frame', str(f)]))['positions'] for f in range(10)]

    def replace(self, result, node):
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = json.loads(result.stdout)
        self.assertEqual([(t['node'], t['path']) for t in rows], [(node, 'translation'), (node, 'rotation')])
        for row in rows:
            self.assertEqual(row['times'], [f/10 for f in range(10)])
        self.scene['tracks'] = [r for r in self.scene['tracks'] if r['node'] != node] + rows

    def test_dash_is_world_even_with_a_moving_namesake(self):
        self.scene['nodes'].append(dict(name='-'))
        self.scene['tracks'].append(dict(node='-', path='translation', frames=[0, 9],
                                         values=[[0, 0, 0], [9, 0, 0]]))
        self.scene['tracks'][2]['values'][0] = [5, 0, 0]
        self.replace(self.bake(start=0, end=3), 'Boot')
        self.assertEqual([p['Boot'][0] for p in self.poses()[:3]], [5, 5, 5])

    def test_root_follows_named_reference_not_dash_parent(self):
        self.scene['nodes'].extend([dict(name='-'), dict(name='Cup')])
        self.scene['tracks'].append(dict(node='-', path='translation', frames=[0, 9],
                                         values=[[0, 0, 0], [18, 0, 0]]))
        self.replace(self.bake('Cup', '-', 'Body', 0, 3), 'Cup')
        self.assertEqual([p['Cup'][0] for p in self.poses()[:4]], [0, 1, 2, 0])

    def test_literal_dash_parent_cannot_bind_as_world(self):
        self.scene['nodes'].append(dict(name='-'))
        self.scene['nodes'][1]['parent'] = '-'
        self.refused('parent', parent='-')

    def test_grip_then_release(self):
        self.scene['nodes'] += [dict(name='Cup', translation=[6, 0, 0]),
                                dict(name='Handle', parent='Cup', translation=[1, 0, 0])]
        self.replace(self.bake('Cup', '-', 'Boot'), 'Cup')
        for f, pose in enumerate(self.poses()):
            for i, name in enumerate(('Cup', 'Handle')):
                expected = ([b + (i+1)*(t-b) for b, t in zip(pose['Boot'], pose['Toe'])]
                            if 3 <= f < 8 else [6+i, 0, 0])
                for a, b in zip(pose[name], expected):
                    self.assertAlmostEqual(a, b, delta=1e-10)

    def refused(self, reason, **kwargs):
        result = self.bake(**kwargs)
        self.assertEqual((result.returncode, len(result.stdout)), (1, 0))
        self.assertIn(reason, result.stderr)

    def test_feedback(self):
        for ref in ('Boot', 'Toe'):
            self.refused('feedback', ref=ref)

    def test_scaled_chain(self):
        self.scene['tracks'].append(dict(node='Body', path='scale', frames=[0, 9],
                                         values=[[1, 1, 1], [2, 1, 1]]))
        self.refused('scale')

    def test_bad_reference_space(self):
        self.scene['nodes'].append(dict(name='Guide', scale=[2, 2, 2]))
        self.refused('scale', ref='Guide')

    def test_large_coordinates(self):
        self.scene['nodes'].append(dict(name='Guide', translation=[1e20, 0, 0]))
        self.refused('precision', ref='Guide')

    def test_binding(self):
        self.refused('parent', parent='-')
        self.refused('unknown reference', ref='NoSuch')
        self.refused('unknown output', node='NoSuch')
        for start, end in [(0, 11), (3, 3), (-1, 4), (5, 3), ('3.0', 6)]:
            self.refused('frame range', start=start, end=end)
        self.scene['nodes'][1]['camera'] = dict(yfov_degrees=40)
        self.refused('camera')

    def test_world_lock(self):
        original = self.poses()
        self.replace(self.bake(), 'Boot')
        for f, pose in enumerate(self.poses()):
            for name in ('Boot', 'Toe'):
                expected = original[3 if 3 <= f < 8 else f][name]
                for a, b in zip(pose[name], expected):
                    self.assertAlmostEqual(a, b, delta=1e-10)

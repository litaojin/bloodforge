"""Bake world-space two-bone tracks and reopen through the public sampler."""
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

BIN = Path(os.environ.get('BLOODFORGE_CORE', 'bin/bloodforge')).resolve()


class ArmTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'arm.bfs.json'
        self.scene = dict(version=1, fps=10, duration=2, nodes=[
            dict(name='Anchor', translation=[2, 0, 0]),
            dict(name='Target', parent='Anchor'),
            dict(name='Pole', translation=[2, 1, 0]),
            dict(name='Upper'), dict(name='Lower'),
            dict(name='Joint', parent='Upper', translation=[0, 0, 1]),
            dict(name='Tip', parent='Lower', translation=[0, 0, 0.8])], tracks=[
                dict(node='Target', path='translation', times=[1, 1.2],
                     values=[[1, 0, 0], [1.4, 0, 0]])])

    def bake(self, low=10, high=160, a=1, b=0.8):
        self.path.write_text(json.dumps(self.scene))
        return subprocess.run([BIN, 'stage', 'ik', self.path, 'Anchor', 'Target', 'Pole',
                               'Upper', 'Lower', str(a), str(b), str(low), str(high), '10', '13'],
                              capture_output=True, text=True, timeout=10)

    def refused(self, reason, *limits):
        result = self.bake(*limits)
        self.assertEqual((result.returncode, result.stdout), (1, ''))
        self.assertIn(reason, result.stderr)

    def configure(self, a, b, distance, y=0):
        nodes = self.scene['nodes']
        nodes[0]['translation'] = [0, y, 0]
        nodes[2]['translation'] = [0, y+1, 0]
        nodes[5]['translation'][2] = a
        nodes[6]['translation'][2] = b
        self.scene['tracks'] = [dict(node='Target', path='translation', times=[1],
                                     values=[[distance, 0, 0]])]

    def test_decimal_singularities(self):
        for long, short, d in ((.2, .1, .3), (.3, .1, .2), (1000, .0001, 999.9999),
                               (1000, .0001, 1000.0001), (1, 1, 0), (1, 1, 2)):
            for a, b in ((long, short), (short, long)):
                with self.subTest(a=a, b=b, d=d):
                    self.configure(a, b, d)
                    self.refused('singular', 0, 180, a, b)

    def test_reachable_extremes_and_neighbors(self):
        for long, short, d in ((.2, .1, .3-1e-12), (.3, .1, .2+1e-12),
                               (1000, .01, 1000), (1000, .0001, 1000),
                               (1000, .0001, 999.99990001), (1000, .0001, 1000.00009999),
                               (.0001, .0001, .0001), (1000, 1000, 1e-6)):
            for a, b in ((long, short), (short, long)):
                with self.subTest(a=a, b=b, d=d):
                    self.configure(a, b, d)
                    result = self.bake(0, 180, a, b)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.scene['tracks'].extend(json.loads(result.stdout))
                    self.path.write_text(json.dumps(self.scene))
                    p = json.loads(subprocess.check_output(
                        [BIN, 'stage', 'inspect', self.path, '--frame', '10']))['positions']
                    self.assertGreater(p['Lower'][1], 0)
                    self.assertLess(math.dist(p['Joint'], p['Lower']), 1e-9)
                    self.assertLess(math.dist(p['Tip'], p['Target']), 1e-9)
                    for origin, length in (('Anchor', a), ('Target', b)):
                        self.assertAlmostEqual(math.dist(p[origin], p['Lower'])/length, 1, delta=5e-9)

    def test_limits_on_rounded_joint(self):
        self.configure(1, 1, 1)
        self.assertEqual(self.bake(120, 120, 1, 1).returncode, 0)
        # Lengths still pass, but the rounded world bend falls below 120 degrees.
        self.configure(1, 1, 1, 2**24)
        self.refused('flex', 120, 120, 1, 1)
        # A huge offset erases the tiny height without violating length tolerance.
        self.configure(1, 1, 2-1e-10, 2**40)
        self.refused('singular', 0, 180, 1, 1)

    def test_limits_on_sampled_fixed_length_endpoints(self):
        # The triangle and rounded elbow both fit, but normalizing the axes
        # and attaching fixed-length children changes the world-space bend.
        for y in (2**24, 2**25, 2**26):
            with self.subTest(y=y):
                self.configure(1, 1, 1, y)
                result = self.bake(0, 180, 1, 1)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.scene['tracks'].extend(json.loads(result.stdout))
                self.path.write_text(json.dumps(self.scene))
                p = json.loads(subprocess.check_output(
                    [BIN, 'stage', 'inspect', self.path, '--frame', '10']))['positions']
                def direction(start, end):
                    return math.atan2(p[end][1]-p[start][1], p[end][0]-p[start][0])
                actual = math.degrees(direction('Upper', 'Joint') - direction('Lower', 'Tip'))
                low = 119.99999996318958
                self.assertLess(actual, low-1e-9)
                self.configure(1, 1, 1, y)
                self.assertEqual(self.bake(actual, 120, 1, 1).returncode, 0)
                self.refused('frame 10: flex', low, 120, 1, 1)

    def test_limits(self):
        self.refused('frame 12: flex', 85, 150)
        self.refused('frame 10: flex', 10, 90)
        self.refused('invalid', 90, 50)

    def test_outside_reach(self):
        for x in (0, 0.1, 2):
            self.scene['tracks'][0]['values'][1][0] = x
            self.refused('unreachable')

    def test_world_rounding_cannot_shorten_a_bone(self):
        self.scene['nodes'][0]['translation'][0] = 1e15
        self.scene['nodes'][2]['translation'][0] = 1e15
        self.refused('precision')

    def test_axial_pole(self):
        self.scene['nodes'][2]['translation'] = [1, 0, 0]
        self.refused('frame 10: degenerate pole')

    def test_conflicting_output(self):
        self.scene['nodes'][2]['parent'] = 'Upper'
        self.refused('depends on')
        del self.scene['nodes'][2]['parent']
        self.scene['tracks'].append(dict(node='Lower', path='scale', times=[0], values=[[1, 1, 2]]))
        self.refused('tracked')
        self.scene['tracks'].pop()
        self.scene['nodes'][3]['scale'] = [1, 1, 2]
        self.refused('unit scale')

    def test_reopen_nonzero_trim(self):
        result = self.bake()
        self.assertEqual(result.returncode, 0, result.stderr)
        tracks = json.loads(result.stdout)
        self.assertEqual(len(tracks), 4)
        for track in tracks:
            self.assertEqual(track['times'], [1, 1.1, 1.2])
        self.scene['tracks'].extend(tracks)
        self.path.write_text(json.dumps(self.scene))
        for frame in range(10, 13):
            data = subprocess.check_output([BIN, 'stage', 'inspect', self.path, '--frame', str(frame)])
            p = json.loads(data)['positions']
            self.assertLess(math.dist(p['Target'], p['Tip']), 1e-9)
            self.assertLess(math.dist(p['Joint'], p['Lower']), 1e-9)
            self.assertGreater(p['Joint'][1], 0)
            self.assertAlmostEqual(p['Joint'][2], 0)
            self.assertAlmostEqual(math.dist(p['Anchor'], p['Joint']), 1)

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


class LightTracks(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / 'set.bf').write_text('box Wall 1 1 1\n')
        self.scene = dict(version=1, geometry='set.bf', duration=1, fps=24,
                          nodes=[dict(name='Lamp', light=dict(type='point', color=[1, .5, .2]))],
                          events=[dict(id='click', frame=12)],
                          tracks=[dict(node='Lamp', path='light.intensity', interpolation='STEP',
                                       frames=[0, dict(event='click', offset=0)], values=[2, 0])])

    def stage(self, verb, *args):
        (self.root / 'set.bfs.json').write_text(json.dumps(self.scene))
        return subprocess.run([os.environ['BLOODFORGE_CORE'], 'stage', verb, 'set.bfs.json', *args],
                              cwd=self.root, capture_output=True, text=True)

    def sample(self, frame):
        p = self.stage('inspect', '--frame', str(frame))
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)['light_radiance']['Lamp']

    def test_step_at_named_frame(self):
        self.assertEqual(self.sample(11), [2, 1, .4])
        self.assertEqual(self.sample(12), [0, 0, 0])
        self.scene['events'][0]['frame'] += 2
        self.assertEqual(self.sample(12), [2, 1, .4])
        self.assertEqual(self.sample(14), [0, 0, 0])

    def test_refuse_glb_without_light_animation_support(self):
        self.scene.pop('events')
        track = self.scene['tracks'][0]
        track.pop('frames')
        track['times'] = [0, .5]
        p = self.stage('export', '-o', 'bad.glb')
        self.assertNotEqual(p.returncode, 0)
        self.assertIn('light animation', p.stderr)
        self.assertFalse((self.root / 'bad.glb').exists())

    def test_bad_keys(self):
        for change, reason in [({'node': 'Wall'}, 'light node'), ({'values': [1, -1]}, 'intensity'),
                               ({'values': [0, [1]]}, 'finite number'),
                               ({'frames': [0, dict(event='lost', offset=0)]}, 'unknown event'),
                               ({'frames': [0, dict(event='click', offset=12)]}, 'outside'),
                               ({'frames': [12, dict(event='click', offset=0)]}, 'strictly increase')]:
            with self.subTest(change=change):
                old = self.scene['tracks'][0]
                self.scene['tracks'][0] = old | change
                p = self.stage('inspect', '--frame', '0')
                self.assertNotEqual(p.returncode, 0)
                self.assertIn(reason, p.stderr)
                self.assertFalse(p.stdout)
                self.scene['tracks'][0] = old
        self.scene['tracks'] *= 2
        self.assertIn('duplicate track', self.stage('inspect').stderr)

    @unittest.skipUnless(os.environ.get('BLOODFORGE_TEST_EGL_HARDWARE') == '1', 'strict EGL opt-in')
    def test_no_silent_skipping_of_animated_lamp(self):
        self.scene['nodes'].insert(0, dict(name='First', light=dict(type='point')))
        self.scene['nodes'].append(dict(name='Cam', camera=dict(yfov_degrees=60)))
        p = self.stage('video', '--camera', 'Cam', '--lit-color', '--backend', 'egl',
                       '--width', '96', '--height', '64', '-o', 'bad.mp4')
        self.assertNotEqual(p.returncode, 0)
        self.assertIn('Lamp: unsupported animated light', p.stderr)
        self.assertFalse((self.root / 'bad.mp4').exists())

    def test_mix_independent_linear_channels(self):
        self.scene['tracks'][0]['interpolation'] = 'LINEAR'
        self.scene['tracks'].append(dict(node='Lamp', path='light.color', times=[0, .5],
                                         values=[[1, 0, 0], [0, 0, 1]]))
        self.assertEqual(self.sample(6), [.5, 0, .5])
        self.scene['tracks'][1]['values'][1][2] = 1.01
        p = self.stage('inspect', '--frame', '0')
        self.assertNotEqual(p.returncode, 0)
        self.assertIn('light color', p.stderr)

    @unittest.skipUnless(os.environ.get('BLOODFORGE_TEST_EGL_HARDWARE') == '1', 'strict EGL opt-in')
    def test_seconds_step_clock(self):
        self.scene.pop('events')
        track = self.scene['tracks'][0]
        track.pop('frames')
        for path, values in [('light.intensity', [2, 0]), ('light.color', [[1, 1, 1], [0, 0, 0]])]:
            with self.subTest(path=path):
                track.update(path=path, values=values, times=[0, 5/24])
                expected = [True] * 5 + [False] * 19
                self.assertEqual([any(self.sample(i)) for i in range(24)], expected)
                # Adding 3/24 + 2/24 rounds below the STEP key at 5/24.
                for start, end, states in [(0, 1, expected), (.125, .375, expected[3:9]),
                                           (.13, .38, [True, True, False, False, False, False])]:
                    if start == .13:
                        track['times'][1] = .21  # .13 + 2/24 passes it; 5/24 does not.
                    red = self.receiver(start, end, len(states))
                    self.assertEqual([r > 150 for r in red], states, list(red))

    @unittest.skipUnless(os.environ.get('BLOODFORGE_TEST_EGL_HARDWARE') == '1', 'strict EGL opt-in')
    def test_receiver_goes_dark(self):
        red = self.receiver(.375, .625, 6)
        self.assertGreater(min(red[:3]), max(red[3:]) + 30, list(red))

    def receiver(self, start, end, count):
        self.scene['nodes'][1:] = [dict(name='Cam', camera=dict(yfov_degrees=60)),
                                   dict(name='Wall', translation=[0, 0, -2], material='Gray')]
        self.scene['materials'] = dict(Gray=dict(base_color=[.45, .45, .45, 1]))
        p = self.stage('video', '--camera', 'Cam', '--time', str(start), '--end', str(end),
                       '--lit-color', '--backend', 'egl', '--width', '96', '--height', '64',
                       '-o', 'out.mp4')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn('EGL hardware', p.stderr)
        raw = subprocess.check_output(['ffmpeg', '-v', 'error', '-i', self.root / 'out.mp4',
                                       '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])
        (self.root / 'out.mp4').unlink()
        self.assertEqual(len(raw), count * 96 * 64 * 3)
        return raw[(32 * 96 + 48) * 3::96 * 64 * 3]

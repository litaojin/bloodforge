"""Synthetic native project: inspect cuts and retime a visible contact."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from test_stage import BIN, invoke


class EventTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'contact.bfs.json'
        self.scene = dict(version=1, fps=24, duration=6, nodes=[
            dict(name='Wide', camera={}), dict(name='Close', camera={}),
            dict(name='Rig', rotation=[0, 0, 1, 0]),
            dict(name='Cup', parent='Rig', translation=[1, 0, -4]),
        ], tracks=[dict(node='Rig', path='translation', times=[0, 6],
                        values=[[0, 0, 0], [6, 0, 0]])], shots=[
            dict(id='entry', camera='Wide', start=0, end=48),
            dict(id='walk', camera='Close', start=48, end=96),
            dict(id='detail', camera='Wide', start=96, end=144)])

    def frame(self, index):
        self.path.write_text(json.dumps(self.scene))
        result = invoke(self.path, '--frame', str(index))
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_frame_pose_and_cut_neighbors(self):
        for index, shot, camera in [(47, 'entry', 'Wide'), (48, 'walk', 'Close'),
                                    (95, 'walk', 'Close'), (96, 'detail', 'Wide')]:
            report = self.frame(index)
            self.assertEqual((report['frame'], report['active_shot'], report['active_camera']),
                             (index, shot, camera))
            self.assertAlmostEqual(report['time'], index / 24)
            self.assertAlmostEqual(report['positions']['Cup'][0], index / 24 - 1)
            matrix = report['world_transforms']['Cup']
            self.assertEqual([row[:3] for row in matrix], [[-1, 0, 0], [0, -1, 0], [0, 0, 1]])
            self.assertEqual([row[3] for row in matrix], report['positions']['Cup'])
        del self.scene['shots']
        report = self.frame(143)
        self.assertIsNone(report['active_shot'])
        self.assertIsNone(report['active_camera'])
        self.assertEqual(report['events'], {})
        for arg in ['144', '-1', '1.0', '18446744073709551616']:
            result = invoke(self.path, '--frame', arg)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('frame', result.stderr)
            self.assertFalse(result.stdout)

    def contact(self):
        self.scene['events'] = [dict(id='cup_lands', frame=108)]
        self.scene['tracks'].append(dict(node='Cup', path='translation',
            frames=[0, 72, dict(event='cup_lands', offset=-1), dict(event='cup_lands', offset=0)],
            values=[[0, 2, -6], [0, 1, -6], [0, 1, -6], [0, 0, -6]]))

    def test_contact_follows_one_event_not_the_rig_or_cut(self):
        self.contact()
        controls = []
        for landing in (108, 120):
            self.scene['events'][0]['frame'] = landing
            samples = [self.frame(i) for i in range(107, 122)]
            for sample in samples:
                self.assertEqual(sample['events'], {'cup_lands': landing})
                self.assertEqual(sample['positions']['Cup'][1], 0 if sample['frame'] >= landing else -1)
                self.assertEqual(sample['active_shot'], 'detail')
            controls.append([s['world_transforms']['Rig'] for s in samples])
            legacy = json.loads(invoke(self.path, '--time', '4.5').stdout)
            self.assertEqual(legacy['positions'], samples[1]['positions'])
            self.assertNotIn('frame', legacy)
        self.assertEqual(*controls)

    def test_invalid_clocks_fail_before_publication(self):
        self.contact()
        event = self.scene['events'][0]
        track = self.scene['tracks'][1]
        ref = track['frames'][-1]
        invalid = [({'events': events}, 'events') for events in [
            {}, [event, event], [dict(event, id='bad id')], [dict(event, frame=144)],
            [dict(event, frame=-1)], [dict(event, frame=1.0)], [dict(event, frame=ref)],
            [dict(event, unexpected=True)], [dict(id='x')]]]
        invalid += [({'tracks': [dict(track, frames=[0, 72, 107, key])]}, 'frames') for key in [
            -1, 144, 107, 100, 108.0, True, {}, dict(event='cup_lands'),
            dict(ref, offset=-109), dict(ref, offset=36), dict(ref, event='unknown'),
            dict(ref, offset=0.5), dict(ref, event=ref), dict(ref, extra=0),
            dict(ref, offset=2**63), dict(ref, offset=2**63-1), dict(ref, offset=-2**63)]]
        invalid += [({'tracks': [dict(track, times=[0, 1, 2, 3])]}, 'frames'),
                    ({'tracks': [dict(track, values=[])]}, 'frames'),
                    ({'events': []}, 'unknown event cup_lands'),
                    ({'tracks': [dict(track, frames=[0, 72, 107, 2**64])]}, 'frames'),
                    ({'shots': [dict(id='cut', camera='Wide', start=0, end=ref)]}, 'shots')]
        out = self.path.with_suffix('.mp4')
        for changes, diagnostic in invalid:
            with self.subTest(changes=changes):
                self.path.write_text(json.dumps(dict(self.scene, **changes)))
                for result in (invoke(self.path, '--frame', '0'), subprocess.run(
                        [BIN, 'stage', 'video', self.path, '--shots', '--clay', '-o', out],
                        text=True, capture_output=True, timeout=10, env={'PATH': '/nonexistent'})):
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertFalse(result.stdout)
                    self.assertIn(diagnostic, result.stderr)
                    self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_export_refuses_frame_tracks(self):
        self.contact()
        self.path.write_text(json.dumps(self.scene))
        out = self.path.with_suffix('.glb')
        result = subprocess.run([BIN, 'stage', 'export', self.path, '-o', out],
                                text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 1)
        self.assertFalse(result.stdout)
        self.assertIn('frames', result.stderr)
        self.assertFalse(out.exists())

    def test_repeated_or_unknown_event_fields(self):
        self.contact()
        source = json.dumps(self.scene)
        for old, new in [('"frame": 108', '"frame": 0, "frame": 108'),
                         ('"offset": 0', '"offset": -2, "offset": 0'),
                         ('"events":', '"events": [], "events":'),
                         ('"frames":', '"frames": [], "frames":'),
                         ('"frames":', '"typo": true, "frames":')]:
            with self.subTest(field=old):
                self.path.write_text(source.replace(old, new))
                result = invoke(self.path, '--frame', '108')
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertFalse(result.stdout)
                self.assertRegex(result.stderr, 'duplicate|unknown')

    def check_trim(self, *mode):
        self.contact()
        base = self.path.parent
        (base / 'box.bf').write_text('box Cup 0.8 0.8 0.8\n')
        self.scene['geometry'] = 'box.bf'
        # 107/24 + 2/24 rounds down relative to 109/24: STEP must not slip.
        self.scene['tracks'].pop(0)
        track = self.scene['tracks'][0]
        track.update(interpolation='STEP')
        track['frames'][-1]['offset'] = 1
        self.assertEqual(self.frame(109)['positions']['Cup'][1], 0)
        raw = base / 'frames.rgb'
        encoder = base / 'ffmpeg'
        encoder.write_text(f'#!{sys.executable}\n'
                           'import pathlib, subprocess, sys\n'
                           'pixels = sys.stdin.buffer.read()\n'
                           f'pathlib.Path({str(raw)!r}).write_bytes(pixels)\n'
                           f'raise SystemExit(subprocess.run([{shutil.which("ffmpeg")!r}, *sys.argv[1:]], input=pixels).returncode)\n')
        encoder.chmod(0o700)

        def render(name, *selection):
            result = subprocess.run([BIN, 'stage', 'video', self.path, *mode, *selection,
                                     '--width', '96', '--height', '64', '--time', str(107/24),
                                     '--end', str(111/24), '-o', base / (name + '.mp4')],
                                    env=dict(os.environ, PATH=str(base)), timeout=30,
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            data = raw.read_bytes()
            raw.unlink()
            stride = 96 * 64 * 3
            self.assertEqual(len(data), 4 * stride)
            return [data[i:i+stride] for i in range(0, len(data), stride)]

        frames = render('cut', '--shots')
        self.assertEqual(frames[0], frames[1])
        self.assertNotEqual(frames[1], frames[2])
        self.assertEqual(frames[2], frames[3])
        self.assertTrue(render('single', '--camera', 'Wide') == frames, 'trim changed STEP timing')

    @unittest.skipUnless(shutil.which('ffmpeg'), 'needs ffmpeg')
    def test_clay_trim_step(self):
        self.check_trim('--clay')

    @unittest.skipUnless(os.environ.get('BLOODFORGE_TEST_EGL') == '1' and shutil.which('ffmpeg'),
                         'needs software EGL and ffmpeg')
    def test_egl_trim_step(self):
        self.check_trim('--lit-color', '--backend', 'egl-software')

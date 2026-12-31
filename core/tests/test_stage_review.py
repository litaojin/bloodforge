"""Native review sidecars: geometry and editorial intent have independent clocks."""
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

BIN = Path(os.environ['BLOODFORGE_CORE']).resolve() if 'BLOODFORGE_CORE' in os.environ else (
    Path(__file__).resolve().parents[2] / 'bin/bloodforge')


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.mesh = self.root / 'mesh.bf'
        self.mesh.write_text('box Desk 2 1 0.2\nmove Desk 0 0 0.4\n'
                             'cylinder Base 0.132 0.044 32\n')
        self.track = dict(node='Carrier', path='translation', frames=[0, 12],
                          values=[[0, 0, 1], [0, 0, 0.544]])
        self.scene = dict(version=1, fps=24, duration=1, geometry='mesh.bf',
                          nodes=[dict(name='A', camera={}), dict(name='B', camera={}),
                                 dict(name='Carrier'), dict(name='Base', parent='Carrier', scale=[1, 1, 2])],
                          tracks=[self.track], events=[dict(id='lands', frame=12)],
                          shots=[dict(id='entry', camera='A', start=0, end=9),
                                 dict(id='detail', camera='B', start=9, end=24)])
        cut = dict(event='lands', offset=-2)
        self.notes = dict(version=1, framing=dict(entry='全景', detail='特写'),
                          cues=[dict(start=0, end=cut, action='放下', check='方向'),
                                dict(start=cut, end=24, action='松手', check='接触')],
                          contact=dict(event='lands', object='Base', surface='Desk'))

    def run_cli(self, fmt='json', *args, error=0):
        (self.root / 's.bfs.json').write_text(json.dumps(self.scene))
        (self.root / 'n.json').write_text(self.notes if isinstance(self.notes, str) else json.dumps(self.notes))
        result = subprocess.run([BIN, 'stage', 'review', 's.bfs.json', '--notes', 'n.json',
                                 '--format', fmt, *args], env=dict(os.environ, PATH='/nonexistent'),
                                cwd=self.root, text=True, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, error, result.stderr)
        self.assertEqual(bool(result.stderr), bool(error))
        self.assertEqual(bool(result.stdout), not error)
        return result.stdout

    def test_contact(self):
        report = json.loads(self.run_cli())
        self.assertEqual((report['expected_frame'], report['actual_frame'], report['delta_frames']), (12, 12, 0))
        frames = report['frames']
        self.assertEqual([row['frame'] for row in frames], list(range(24)))
        self.assertEqual([frames[9][k] for k in ('shot', 'camera', 'shot_frame', 'timecode', 'framing', 'action')],
                         ['detail', 'B', 0, '00:00:00:09', '特写', '放下'])
        self.assertEqual(frames[10]['action'], '松手')
        self.assertAlmostEqual(frames[11]['gap_m'], .038)
        self.assertAlmostEqual(frames[12]['gap_m'], 0)

    def test_horizontal_caps_do_not_imply_upright(self):
        carrier, base = self.scene['nodes'][-2:]
        half = -math.atan(.5) / 2
        carrier.update(scale=[2, 1, 1], rotation=[0, math.sin(half), 0, math.cos(half)])
        base['rotation'] = [0, math.sin(math.pi/8), 0, math.cos(math.pi/8)]
        self.track['values'][1][2] = .5 + .044 * math.sqrt(1.6)
        mesh = self.mesh.read_text()
        for shape in ('cylinder Base 0.132 0.044 32', 'box Base 0.264 0.264 0.044'):
            with self.subTest(shape=shape):
                self.mesh.write_text(mesh.replace('cylinder Base 0.132 0.044 32', shape))
                self.run_cli(error=1)

    def test_quarter_turn_surface(self):
        self.mesh.write_text(self.mesh.read_text() + 'rotate Desk 0 0 90\n')
        self.track['values'] = [[0, .7, 1], [0, .7, .544]]
        data = json.loads(self.run_cli())
        self.assertTrue(data['passed'])
        self.assertEqual(data['actual_frame'], 12)

    def test_diagonal_and_skew_surface(self):
        self.mesh.write_text(self.mesh.read_text() + 'rotate Desk 0 0 45\n')
        self.run_cli(error=1)
        # Align just the first edge with X, leaving the second oblique.
        half = -math.atan(.5) / 2
        self.scene['nodes'].append(dict(name='Desk', scale=[2, 1, 1],
                                        rotation=[0, 0, math.sin(half), math.cos(half)]))
        self.run_cli(error=1)

    def test_measurement_is_not_the_event(self):
        for at in (10, 12, 14):
            self.track['frames'][1] = at
            data = json.loads(self.run_cli('json', '--debug'))
            self.assertEqual((data['actual_frame'], data['delta_frames'], data['passed']), (at, at-12, at == 12))
            self.assertAlmostEqual(data['frames'][at]['position_m'][2], .5)
            self.assertAlmostEqual(data['frames'][at]['step_m'][2], -.456 / at)
            self.assertEqual(data['frames'][at]['countdown'], 12-at)

    def test_not_a_landing(self):
        for x, start, end in [(0, 1, .545), (0, 1, .543), (0, .544, .544), (.9, 1, .544)]:
            self.track['values'] = [[x, 0, start], [x, 0, end]]
            data = json.loads(self.run_cli())
            self.assertIsNone(data['actual_frame'])
            self.assertIsNone(data['delta_frames'])
            self.assertFalse(data['passed'])
        self.track.update(frames=[0, 12, 13], values=[[0, 0, 1], [0, 0, .544], [0, 0, .4]])
        data = json.loads(self.run_cli())
        self.assertEqual(data['actual_frame'], 12)
        self.assertLess(data['frames'][13]['gap_m'], 0)
        self.assertFalse(data['passed'])

    def test_invalid(self):
        self.run_cli('html', error=2)
        self.run_cli('json', '--debug', '--debug', error=2)
        cue = self.notes['cues'][1]
        for row, key, values in [
            (cue, 'start', [11, 9, 10.0, -1, dict(event='lands', offset=2**63-1), dict(event='no', offset=0)]),
            (cue, 'end', [10, 23, 25]), (self.notes, 'version', [2, 1.0]),
            (self.notes, 'framing', [dict(entry='a'), dict(entry='a', other='b')]),
            (self.notes['contact'], 'event', ['missing']), (self.notes['contact'], 'object', ['Desk', 'A']),
            (self.notes['contact'], 'surface', ['Base', 'unknown']),
            (cue, 'action', ['', ' ', '<i>', '{tag}', r'\N', '\n', '\x00', '\u202e', '字'*100]),
            (self.scene['nodes'][0], 'name', ['A\n']),
        ]:
            old = row[key]
            for value in values:
                with self.subTest(key=key, value=value):
                    row[key] = value
                    self.run_cli(error=1)
            row[key] = old
        self.mesh.write_text(self.mesh.read_text() + 'rotate Desk 1 0 0\n')
        self.run_cli(error=1)

    def test_sidecar_clocks(self):
        srt = self.run_cli('srt').strip().split('\n\n')
        self.assertEqual(len(srt), 24)
        self.assertIn('00:00:00,042 --> 00:00:00,083', srt[1])
        self.assertIn('00:00:01,000', srt[-1])
        self.assertIn('detail', srt[9])
        self.assertIn('特写', srt[9])
        self.assertIn('放下', srt[9])
        self.assertNotIn('gap', srt[9])
        self.assertIn('gap', self.run_cli('srt', '--debug'))
        ass = self.run_cli('ass', '--debug')
        self.assertIn('PlayResX: 1280', ass)
        self.assertIn('PlayResY: 720', ass)
        self.assertIn('Noto Sans CJK SC', ass)
        self.assertIn('0:00:00.50,0:00:00.54,Pass,', ass)
        self.assertNotIn(',Fail,,', ass)
        def clock(f):
            cs = f*100//24
            return f'0:00:{cs//100:02}.{cs%100:02}'
        for i in range(24):
            self.assertIn(f'{clock(i)},{clock(i+1)},Slate,', ass)
        self.track['frames'][1] += 2
        late = self.run_cli('ass')
        self.assertIn(',Fail,,', late)
        self.assertIn('delta +2', late)
        self.assertNotIn(',Pass,,', late)
        self.track['values'][1][2] += .01
        self.assertIn('actual MISS', self.run_cli('srt'))

    def test_duplicate_or_oversize_notes(self):
        valid = json.dumps(self.notes)
        for bad in [valid.replace('"version":', '"version": 1, "version":'),
                    valid.replace('"entry":', '"entry": "X", "entry":'),
                    valid + ' ' * 1048576, valid[:-1]]:
            self.notes = bad
            self.run_cli(error=1)

    def test_moving_surface_and_event_end(self):
        self.scene['tracks'].append(dict(node='Desk', path='translation', frames=[0, 12],
                                        values=[[0, 0, -.12], [0, 0, 0]]))
        self.notes['cues'][-1]['end'] = dict(event='lands', offset=12)
        data = json.loads(self.run_cli())
        self.assertTrue(data['passed'])
        self.assertAlmostEqual(data['frames'][11]['gap_m'], .048)

    def test_review_work_budget(self):
        self.scene.update(fps=60, duration=120)
        self.scene['shots'][1]['end'] = self.notes['cues'][1]['end'] = 7200
        self.scene['nodes'].extend(dict(name=f'empty{i}') for i in range(700))
        self.run_cli(error=1)

    def test_libass_switches_on_the_exact_frame(self):
        if not shutil.which('ffmpeg') or 'Render ASS subtitles' not in subprocess.run(
                ['ffmpeg', '-hide_banner', '-filters'], stdout=subprocess.PIPE, text=True).stdout:
            self.skipTest('FFmpeg ass filter unavailable')
        # 11/24 is 458 ms: nearest centisecond (460 ms) would show the result one frame late.
        self.scene['events'][0]['frame'] = self.track['frames'][1] = 11
        (self.root / 'clock.ass').write_text(self.run_cli('ass'), encoding='utf-8')
        raw = subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'color=s=1280x720:r=24:d=1',
                              '-vf', 'ass=clock.ass,crop=1280:48:0:672', '-pix_fmt', 'rgb24',
                              '-threads', '1', '-f', 'rawvideo', '-'], cwd=self.root,
                             stdout=subprocess.PIPE, check=True, timeout=20).stdout
        size = 1280 * 48 * 3
        self.assertEqual(len(raw), 24 * size)
        for frame in range(24):
            rgb = raw[frame*size:(frame+1)*size]
            green = sum(g > 125 and g-r > 50 for r, g in zip(rgb[0::3], rgb[1::3]))
            self.assertEqual(green > 50, frame >= 11, frame)

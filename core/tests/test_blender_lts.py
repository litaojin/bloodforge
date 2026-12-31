"""Generate equivalent native saves in each active Blender LTS and test the CLI."""
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import subprocess as sp
import tempfile
import unittest

from test_blend_inspect import BIN

AUTHOR = Path(__file__).with_name('fixtures') / 'author_blender_lts.py'
WIDTH, HEIGHT = 160, 96
VIDEO_EDGE = 2  # H.264 uses a 2x2 chroma grid.


def run(*args, **kwargs):
    result = sp.run(args, capture_output=True, timeout=60, **kwargs)
    if result.returncode:
        raise AssertionError(f'{args}: exit {result.returncode}\n'
                             f'{result.stderr.decode(errors="replace")}')
    return result.stdout


def digest(path):
    return hashlib.sha256(path.read_bytes()).digest()


class BlenderLTS(unittest.TestCase):
    def test_45_still_cut_and_object_motion(self):
        self.check_release('BLENDER45_LTS', '4.5.18', b'BLENDER-v405')

    def test_52_still_cut_and_mesh_location_keys(self):
        self.check_release('BLENDER52_LTS', '5.2.6', b'BLENDER17-01v0502')

    def check_release(self, executable_env, version, header):
        executable = os.environ.get(executable_env)
        if not executable:
            self.skipTest(f'set {executable_env} to Blender {version}')
        with tempfile.TemporaryDirectory(prefix='bloodforge-lts-') as temp:
            folder = Path(temp)
            env = dict(os.environ, HOME=str(folder), LC_ALL='C')
            for name in ('XDG_CONFIG_HOME', 'XDG_CACHE_HOME', 'XDG_DATA_HOME'):
                env[name] = str(folder / name)
            for name in tuple(env):
                if name.startswith('BLENDER_USER_'):
                    del env[name]
            run(executable, '--background', '--factory-startup', '--disable-autoexec',
                '--threads', '2', '--python-exit-code', '71', '--python', AUTHOR,
                '--', folder, version, env=env)
            oracle = json.loads((folder / 'oracle.json').read_text())
            self.assertEqual(oracle['version'], version)
            is_52 = version.startswith('5.2.')
            for kind in ('still', 'cut', 'motion') + (('rotation', 'precision', 'linear') if is_52 else ()):
                with self.subTest(scene=kind):
                    results = []
                    for encoding in ('raw', 'zstd'):
                        with self.subTest(encoding=encoding):
                            src = folder / f'{kind}-{encoding}.blend'
                            before = digest(src)
                            try:
                                result = self.check_save(src, header, encoding, kind, version, oracle)
                                results.append(result)
                            finally:
                                self.assertEqual(digest(src), before, 'input changed')
                    if len(results) == 2:
                        self.assertEqual(results[0], results[1], 'raw and Zstandard differ')
            if not is_52:
                for owner, subject, action in (('object', 'Object', 'Camera position'),
                                               ('data', 'Camera', 'Camera lens')):
                    for encoding in ('raw', 'zstd'):
                        with self.subTest(camera_action=owner, encoding=encoding):
                            src = folder / f'fractional-camera-{owner}-{encoding}.blend'
                            result = sp.run([BIN, 'stage', 'preflight', src, '--color'],
                                            capture_output=True, text=True, timeout=30)
                            self.assertEqual(result.returncode, 1, result.stderr)
                            report = json.loads(result.stdout)
                            self.assertIn(f'only whole-frame {subject} keys are supported', report['diagnostic'])
                            self.assertEqual(report['context'], dict(object='Camera A', action=action, modifier=None))
                            self.check_refusal(src, ['--color'], report['diagnostic'])
                self.check_parent_actions(folder)

    def check_parent_actions(self, folder):
        cases = (
            ('fractional-object-parent', 'only whole-frame Object keys', 'Camera rig parent', 'Parent fractional action'),
            ('fractional-mesh-parent', 'only whole-frame Object keys', 'Camera rig parent', 'Parent fractional action'),
            ('fractional-bone-parent', 'only whole-frame rig keys', 'Bone rig parent', 'Bone rig fractional action'),
            ('parent-then-orthographic', 'supports perspective cameras only', 'Camera B', None),
            ('integral-object-parent', None, None, None),
            ('integral-bone-parent', None, None, None),
        )
        for kind, diagnostic, obj, action in cases:
            reports = []
            rendered = []
            for encoding, magic in (('raw', b'BLENDER-v405'), ('zstd', b'\x28\xb5\x2f\xfd')):
                with self.subTest(parent_action=kind, encoding=encoding):
                    src = folder / f'{kind}-{encoding}.blend'
                    self.assertTrue(src.read_bytes().startswith(magic))
                    before = digest(src)
                    try:
                        result = sp.run([BIN, 'stage', 'preflight', src, '--color'],
                                        env={'PATH': '/nonexistent'}, capture_output=True, text=True, timeout=30)
                        self.assertEqual(result.returncode, int(diagnostic is not None), result.stderr)
                        self.assertEqual(len(result.stdout.splitlines()), 1)
                        report = json.loads(result.stdout)
                        reports.append(report)
                        if diagnostic:
                            self.assertFalse(report['admitted'])
                            self.assertIsNone(report['clip'])
                            self.assertIn(diagnostic, report['diagnostic'])
                            self.assertEqual(report['context'], dict(object=obj, action=action, modifier=None))
                            self.check_refusal(src, ['--color'], report['diagnostic'])
                        else:
                            self.assertTrue(report['admitted'])
                            self.assertIsNone(report['diagnostic'])
                            self.assertIsNone(report['context'])
                            self.assertEqual(report['clip'], dict(first_frame=1, last_frame=6, frames=6,
                                                                 fps=24, width=160, height=96, cameras=2))
                            dst = src.with_suffix('.mp4')
                            run(BIN, 'stage', 'video', src, '--color', '-o', dst)
                            frames = run('ffprobe', '-v', 'error', '-select_streams', 'v:0', '-count_frames',
                                         '-show_entries', 'stream=nb_read_frames', '-of', 'csv=p=0', dst)
                            self.assertEqual(frames.strip(), b'6')
                            rendered.append(digest(dst))
                    finally:
                        self.assertEqual(digest(src), before, 'input changed')
            if len(reports) == 2:
                self.assertEqual(*reports, 'encoding must not change admission')
            if len(rendered) == 2:
                self.assertEqual(*rendered, 'encoding must not change rendering')

    def check_save(self, src, header, encoding, kind, version, oracle):
        with src.open('rb') as f:
            prefix = f.read(len(header))
        if encoding == 'zstd':
            self.assertTrue(prefix.startswith(b'\x28\xb5\x2f\xfd'))
            prefix = run('zstd', '-dc', src)[:len(header)]
        self.assertEqual(prefix, header)
        inventory = json.loads(run(BIN, 'stage', 'inspect', src))
        self.assertEqual(inventory['blender_version'], version.rsplit('.', 1)[0])
        self.assertEqual(inventory['scene'], 'LTS parity')
        self.assertEqual(inventory['view_layer'], 'ViewLayer')
        self.assertEqual(inventory['active_camera'], 'Camera A')
        self.assertEqual(inventory['counts']['mesh_objects'], 1)
        self.assertEqual(inventory['counts']['cameras'], 1 if kind == 'still' else 2)
        self.assertEqual(inventory['frame'], {'current': 1, 'start': 1, 'end': 6, 'fps': 24})
        if kind == 'rotation':
            self.check_refusal(src, ['--color'], 'Blender 5.2 mesh animation supports only location keys')
            return inventory, None
        still = kind == 'still'
        expected = oracle['samples'][src.name]
        if kind == 'precision':
            self.assertEqual(len(expected), 6)
            self.assertTrue(all(s['bounds'] == expected[0]['bounds'] for s in expected))
        elif kind == 'linear':
            expected = expected[1:2]
            self.assertEqual([s['frame'] for s in expected], [2])
            left, _, right, _ = expected[0]['bounds']
            self.assertAlmostEqual((left + right) / 2, WIDTH / 2, delta=.01)
        else:
            self.check_projection(src.name, expected, kind)
        output = src.with_suffix('.png' if still else '.mp4')
        args = [BIN, 'stage', 'snapshot' if still else 'video', src, '--color',
                '--width', str(WIDTH), '--height', str(HEIGHT), '-o', output]
        if kind == 'linear':
            args += ['--time', str(1/24), '--end', str(2/24)]
        run(*args)
        if kind == 'motion' and version.startswith('5.2.'):
            window = src.with_suffix('.window.mp4')
            run(*args[:-1], window, '--time', '0.041666666666666664', '--end', '0.125')
            self.check_pixels(window, expected[1:3], False)
            self.check_refusal(src, ['--clay'], 'static mesh scenes cannot have object animation')
        return inventory, self.check_pixels(output, expected, still)

    def check_refusal(self, src, mode, diagnostic):
        output = src.with_suffix('.refused.mp4')
        result = sp.run([BIN, 'stage', 'video', src, *mode, '-o', output],
                        capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(diagnostic, result.stderr)
        self.assertFalse(output.exists(), 'rejected job published an output')

    def check_projection(self, name, expected, kind):
        still = kind == 'still'
        self.assertEqual([s['frame'] for s in expected], list(range(1, 2 if still else 7)), name)
        self.assertEqual([s['camera'] for s in expected],
                         ['Camera A'] if still else ['Camera A'] * 3 + ['Camera B'] * 3, name)
        if still:
            return

        # Require disjoint tolerance ranges for the horizontal positions.
        min_shift = 2 * VIDEO_EDGE
        for shot in (expected[:3], expected[3:]):
            first, last = shot[0], shot[-1]
            label = f'{name} {first["camera"]} frames {first["frame"]}-{last["frame"]}'
            if kind == 'motion':
                self.assertGreater(abs(last['bounds'][0] - first['bounds'][0]), min_shift,
                                   f'{label}: marker did not move within shot')
            else:
                for sample in shot[1:]:
                    for actual, ref in zip(sample['bounds'], first['bounds']):
                        self.assertAlmostEqual(actual, ref, delta=.01,
                                               msg=f'{label}: cut-only marker moved within shot')
        # Camera B is to the right of A, so the cut shifts the marker left
        # even as the animated marker moves right within each shot.
        self.assertGreater(expected[2]['bounds'][0] - expected[3]['bounds'][0], min_shift,
                           f'{name} frames 3-4: no clear leftward displacement at camera cut')

    def check_pixels(self, output, expected, still):
        probe = json.loads(run('ffprobe', '-v', 'error', '-count_frames', '-show_entries',
                               'stream=width,height,nb_read_frames,r_frame_rate,time_base:'
                               'frame=best_effort_timestamp',
                               '-of', 'json', output))
        streams = probe['streams']
        self.assertEqual(len(streams), 1)
        stream = streams[0]
        self.assertEqual((stream['width'], stream['height'], int(stream['nb_read_frames'])),
                         (WIDTH, HEIGHT, len(expected)))
        if not still:
            self.assertEqual(stream['r_frame_rate'], '24/1')
            time_base = Fraction(stream['time_base'])
            self.assertEqual([f.get('best_effort_timestamp') for f in probe['frames']],
                             [Fraction(i, 24) / time_base for i in range(len(expected))],
                             f'{output.name}: presentation timestamps')
        pixels = run('ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-i', output,
                     '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-threads', '1', '-')
        size = WIDTH * HEIGHT * 3
        self.assertEqual(len(pixels), size * len(expected))
        edge = 1 if still else VIDEO_EDGE
        for i, sample in enumerate(expected):
            rgb = pixels[i*size:(i+1)*size]
            red = {(j % WIDTH + .5, j // WIDTH + .5)
                   for j, (r, g, b) in enumerate(zip(rgb[::3], rgb[1::3], rgb[2::3]))
                   if r > 170 and g < 90 and b < 90}
            label = f'{output.name} frame {sample["frame"]}'
            self.assertGreater(len(red), 150, label)
            x, y = zip(*red)
            bounds = (min(x), min(y), max(x), max(y))
            # The red extrema must reach each edge without spilling past the
            # expanded rectangle; every pixel centre inside the inset must be red.
            for actual, ref in zip(bounds, sample['bounds']):
                self.assertAlmostEqual(actual, ref, delta=edge, msg=f'{label}: {bounds}')
            left, top, right, bottom = sample['bounds']
            cols = [x + .5 for x in range(WIDTH) if left + edge <= x + .5 <= right - edge]
            rows = [y + .5 for y in range(HEIGHT) if top + edge <= y + .5 <= bottom - edge]
            self.assertTrue(cols and rows, f'{label}: empty marker inset')
            missing = sum((x, y) not in red for y in rows for x in cols)
            self.assertEqual(missing, 0, f'{label}: missing red pixels inside marker inset')
        return hashlib.sha256(pixels).digest()

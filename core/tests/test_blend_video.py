"""Exercise the executable and independently decode its Blender camera MP4."""
import json
import math
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from test_blend_inspect import BIN, ROOT

FIXTURES = Path(__file__).with_name('fixtures')
FFMPEG, FFPROBE = shutil.which('ffmpeg'), shutil.which('ffprobe')
W, H = 128, 96


def inside(quad, x, y):
    edges = [(b[0]-a[0])*(y-a[1]) - (b[1]-a[1])*(x-a[0])
             for a, b in zip(quad, quad[1:]+quad[:1])]
    return min(edges) >= 0 or max(edges) <= 0


class BlendVideoTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cwd = Path(directory.name)
        self.source = self.cwd / 'source.BLEND'
        self.output = self.cwd / 'preview.mp4'
        tools = self.cwd / 'tools'
        tools.mkdir()
        if FFMPEG:
            (tools / 'ffmpeg').symlink_to(FFMPEG)
        self.env = {'PATH': str(tools)}

    def run_video(self, fixture, *args, mode='--clay', program=BIN, env=None, prefix='camera-video'):
        original = (FIXTURES / f'{prefix}-{fixture}.blend').read_bytes()
        self.source.write_bytes(original)
        modes = [mode] if mode else []
        result = subprocess.run([program, 'stage', 'video', self.source, *modes, *args, '-o', self.output],
                                cwd=self.cwd, env=self.env if env is None else env, text=True,
                                capture_output=True, timeout=60)
        self.assertEqual(self.source.read_bytes(), original)
        return result

    def decode(self):
        report = json.loads(subprocess.check_output([FFPROBE, '-v', 'error', '-select_streams', 'v:0',
                                                      '-count_frames', '-show_streams', '-of', 'json', self.output]))
        stream, = report['streams']
        self.assertEqual((stream['codec_name'], stream['width'], stream['height'], stream['avg_frame_rate']),
                         ('h264', W, H, '4/1'))
        raw = subprocess.check_output([FFMPEG, '-v', 'error', '-threads', '1', '-i', self.output,
                                        '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])
        n = W*H*3
        self.assertEqual(len(raw), int(stream['nb_read_frames'])*n)
        return [raw[i:i+n] for i in range(0, len(raw), n)]

    @unittest.skipUnless(FFMPEG and FFPROBE, 'requires independent MP4 encoding and decoding tools')
    def test_clay_video_follows_blender_projected_geometry_at_every_frame(self):
        result = self.run_video('direct')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f'{self.output}\n')
        frames = self.decode()
        self.assert_matches_oracle(frames, range(5), color=False)

    @unittest.skipUnless(FFMPEG and FFPROBE, 'requires independent MP4 encoding and decoding tools')
    def test_aligned_start_rounds_before_counting_through_saved_end(self):
        result = self.run_video('direct', '--time', '.24999999875')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_matches_oracle(self.decode(), range(1, 5), color=False)

    @unittest.skipUnless(FFMPEG and FFPROBE, 'requires independent MP4 encoding and decoding tools')
    def test_end_just_after_aligned_start_includes_that_frame(self):
        for end in ('.2500000001', repr(math.nextafter(.25, math.inf))):
            with self.subTest(end=end):
                result = self.run_video('direct', '--time', '.24999999875', '--end', end)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assert_matches_oracle(self.decode(), range(1, 2), color=False)
                self.output.unlink()

    def assert_matches_oracle(self, frames, indices, *, color, packed=False):
        oracle = json.loads((FIXTURES / 'camera-video-oracle.json').read_text())['samples']
        self.assertEqual(len(set(frames)), len(frames))
        self.assert_projected_landmarks(frames, [(i, oracle[i]['uv']) for i in indices], color=color, packed=packed)

    def assert_projected_landmarks(self, frames, projections, *, color, packed=False):
        self.assertEqual(len(frames), len(projections))
        for frame, (index, quads) in zip(frames, projections):
            expected = [set(), set()]
            actual = [set(), set()]
            for i in range(W*H):
                x, y = (i % W + .5)/W, 1-(i//W+.5)/H
                for q, quad in enumerate(quads):
                    if inside(quad, x, y):
                        expected[q].add(i)
                r, g, b = frame[3*i:3*i+3]
                if color:
                    primary = b if packed else r
                    other = max(r, g) if packed else g
                    if primary > 110 and primary > 1.5*other:
                        actual[0].add(i)
                    if g > 110 and g > 1.5*r:
                        actual[1].add(i)
                elif min(r, g, b) > 85:
                    actual[0].add(i)
            if not color:
                expected = [expected[0] | expected[1]]
            for got, want in zip(actual, expected):
                self.assertGreater(len(got & want)/len(got | want), .94, (index, len(got), len(want)))

    def timeline_projections(self, fixture, start, end):
        oracle = json.loads((FIXTURES / f'{fixture}-oracle.json').read_text())
        return [(s['frame'], [[corner[:2] for corner in obj['corners']] for obj in s['landmarks']])
                for s in oracle['samples'] if start <= s['frame'] <= end]

    @unittest.skipUnless(FFMPEG and FFPROBE, 'requires independent MP4 encoding and decoding tools')
    def test_three_shot_video_matches_blender_at_each_frame_in_both_modes(self):
        projections = self.timeline_projections('camera-cuts', 21, 31)
        self.assertEqual([frame for frame, _ in projections], list(range(21, 32)))
        for mode in ('--clay', '--color'):
            with self.subTest(mode=mode):
                result = self.run_video('three-shot', mode=mode, prefix='camera-cuts')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, f'{self.output}\n')
                self.assert_projected_landmarks(self.decode(), projections, color=mode == '--color')
                self.output.unlink()

    @unittest.skipUnless(FFMPEG and FFPROBE, 'requires independent MP4 encoding and decoding tools')
    def test_bezier_shot_matches_blender_at_each_frame_in_both_modes(self):
        projections = self.timeline_projections('camera-bezier', 21, 39)
        self.assertEqual([frame for frame, _ in projections], list(range(21, 40)))
        for mode in ('--clay', '--color'):
            with self.subTest(mode=mode):
                result = self.run_video('shot', mode=mode, prefix='camera-bezier')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, f'{self.output}\n')
                self.assert_projected_landmarks(self.decode(), projections, color=mode == '--color')
                self.output.unlink()

    @unittest.skipUnless(FFMPEG and FFPROBE, 'requires independent MP4 encoding and decoding tools')
    def test_trimmed_clip_starts_on_cut_via_source_launcher(self):
        result = self.run_video('three-shot', '--time', '.75', '--end', '2.25', mode='--color',
                                prefix='camera-cuts', program=self.install_launcher())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_projected_landmarks(self.decode(), self.timeline_projections('camera-cuts', 24, 29), color=True)

    @unittest.skipUnless(FFMPEG and FFPROBE, 'requires independent MP4 encoding and decoding tools')
    def test_clip_ending_at_orthographic_cut_only_renders_perspective_shots(self):
        for mode in ('--clay', '--color'):
            with self.subTest(mode=mode):
                result = self.run_video('orthographic', '--end', '2', mode=mode, prefix='camera-cuts')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, f'{self.output}\n')
                self.assert_projected_landmarks(self.decode(), self.timeline_projections('camera-cuts', 21, 28), color=mode == '--color')
                self.output.unlink()

    def test_orthographic_marker_target_is_rejected_before_encoder(self):
        for mode in ('--clay', '--color'):
            with self.subTest(mode=mode):
                result = self.run_video('orthographic', '--end', '2.25', mode=mode,
                                        prefix='camera-cuts', env={'PATH': '/nonexistent'})
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn('Fixed tight: requires a perspective camera', result.stderr)
                self.assertEqual(result.stdout, '')
                self.assertFalse(self.output.exists())

    def install_launcher(self):
        layout = self.cwd / 'install'
        (layout / 'bin').mkdir(parents=True)
        (self.cwd / 'tools' / 'dirname').symlink_to(shutil.which('dirname'))
        shutil.copy2(ROOT / 'bloodforge', layout / 'bloodforge')
        shutil.copy2(BIN, layout / 'bin' / 'bloodforge')
        return layout / 'bloodforge'

    def test_explicit_clay_with_attached_end_reaches_native_validation(self):
        launcher = self.install_launcher()
        result = self.run_video('direct', '--end=1', program=launcher)
        self.assertIn('unsupported native preview option: --end=1', result.stderr)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, '')
        self.assertFalse(self.output.exists())

    @unittest.skipUnless(FFMPEG and FFPROBE, 'requires independent MP4 encoding and decoding tools')
    def test_color_video_uses_half_open_time_range_via_source_launcher(self):
        launcher = self.install_launcher()
        result = self.run_video('direct', '--time', '.25', '--end', '1', '--width', str(W), '--height', str(H),
                                mode='--color', program=launcher)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f'{self.output}\n')
        self.assert_matches_oracle(self.decode(), range(1, 4), color=True)
        self.output.unlink()
        bezier = self.run_video('bezier', program=launcher)
        self.assertEqual(bezier.returncode, 0, bezier.stderr)
        self.assertEqual(bezier.stdout, f'{self.output}\n')
        self.assertEqual(len(self.decode()), 5)

    def test_blend_video_without_explicit_native_mode_stays_on_transition_route(self):
        launcher = self.install_launcher()
        for args in [(), ('--beauty', '--spp', '8')]:
            with self.subTest(args=args):
                result = self.run_video('direct', *args, mode=None, program=launcher)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn('run make native-setup', result.stderr)
                self.assertEqual(result.stdout, '')
                self.assertFalse(self.output.exists())

    @unittest.skipUnless(FFMPEG and FFPROBE, 'requires independent MP4 encoding and decoding tools')
    def test_color_video_keeps_packed_texture_across_frames(self):
        result = self.run_video('packed', mode='--color')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_matches_oracle(self.decode(), range(5), color=True, packed=True)

    def test_unsupported_authored_features_fail_before_encoder(self):
        for name, diagnostic in [('lens', 'Camera data'),
                                 ('parent', 'unparented'), ('nla', 'NLA'), ('mesh', 'static mesh'),
                                 ('fractional', 'whole-frame camera keys')]:
            with self.subTest(name=name):
                result = self.run_video(name, env={'PATH': '/nonexistent'})
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(diagnostic, result.stderr)
                self.assertEqual(result.stdout, '')
                self.assertFalse(self.output.exists())

    def test_color_rejects_animated_material_and_node_tree_before_encoder(self):
        for fixture, diagnostic in [('material', 'Material animation'), ('node-color', 'node tree animation')]:
            with self.subTest(fixture=fixture):
                result = self.run_video(fixture, mode='--color', env={'PATH': '/nonexistent'})
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(diagnostic, result.stderr)
                self.assertEqual(result.stdout, '')
                self.assertFalse(self.output.exists())

    def test_invalid_span_and_odd_dimensions_fail_before_encoder(self):
        for args, diagnostic in [(('--time', '1', '--end', '1'), 'video end'),
                                 (('--time', '.24999999875', '--end', '.25'), 'video end'),
                                 (('--end', '2'), 'video end'), (('--width', '127'), 'even'),
                                 (('--time', '.1'), 'align'),
                                 (('--camera', 'Animated perspective'), 'saved active camera')]:
            with self.subTest(args=args):
                result = self.run_video('direct', *args, env={'PATH': '/nonexistent'})
                self.assertEqual(result.returncode, 1)
                self.assertIn(diagnostic, result.stderr)
                self.assertEqual(result.stdout, '')
                self.assertFalse(self.output.exists())

    @unittest.skipUnless(FFMPEG, 'requires the MP4 encoder')
    def test_raster_candidate_budget_carries_across_frames(self):
        args = ('--width', '4096', '--height', '3072')
        single = self.run_video('backdrop', *args, '--end', '.25')
        self.assertEqual(single.returncode, 0, single.stderr)
        self.output.unlink()
        full = self.run_video('backdrop', *args)
        self.assertIn('preview raster work limit exceeded', full.stderr)
        self.assertEqual(full.returncode, 1, full.stderr)
        self.assertEqual(full.stdout, '')
        self.assertEqual({p.name for p in self.cwd.iterdir()}, {'source.BLEND', 'tools'})

    def test_encoder_absence_and_no_clobber(self):
        result = self.run_video('direct', env={'PATH': '/nonexistent'})
        self.assertEqual(result.returncode, 1)
        self.assertIn('ffmpeg is required', result.stderr)
        self.assertFalse(self.output.exists())
        self.assertEqual({p.name for p in self.cwd.iterdir()}, {'source.BLEND', 'tools'})
        self.output.write_bytes(b'keep')
        result = self.run_video('direct')
        self.assertIn('output already exists', result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertEqual(self.output.read_bytes(), b'keep')

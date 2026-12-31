"""Exercise the executable and independently decode its Blender camera MP4."""
import json
import math
import os
from pathlib import Path
import shutil
import struct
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

    def test_egl_backend_requires_explicit_lit_color(self):
        result = self.run_video('direct', '--backend', 'egl', mode='--color', env={})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('--backend requires --lit-color', result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.cwd.glob('.bloodforge-preview*')), [])

    @unittest.skipUnless(os.environ.get('BLOODFORGE_TEST_EGL') == '1',
                         'opt in with BLOODFORGE_TEST_EGL=1 on a Mesa EGL software host')
    def test_egl_shadow_stays_fixed_in_world_space_when_camera_moves(self):
        native = ROOT / 'core/native'
        shadow = self.cwd / 'shadow-check'
        subprocess.run(['cc', '-std=c11', '-O2', '-pthread', str(FIXTURES.parent / 'egl_shadow_check.c'),
                        str(native / 'preview_egl.c'), str(native / 'beauty.c'), '-ldl', '-lm', '-o', str(shadow)],
                       check=True, timeout=30)
        result = subprocess.run([shadow], text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(os.environ.get('BLOODFORGE_TEST_EGL') == '1',
                         'opt in with BLOODFORGE_TEST_EGL=1 on a Mesa EGL software host')
    def test_egl_indexing_preserves_corner_attributes_and_first_depth_tie(self):
        native = ROOT / 'core/native'
        executable = self.cwd / 'index-check'
        subprocess.run(['cc', '-std=c11', '-O2', '-pthread', str(FIXTURES.parent / 'egl_index_check.c'),
                        str(native / 'beauty.c'), '-ldl', '-lm', '-o', str(executable)],
                       check=True, timeout=30)
        result = subprocess.run([executable], text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(os.environ.get('BLOODFORGE_TEST_EGL') == '1' and FFMPEG and FFPROBE,
                         'opt in with BLOODFORGE_TEST_EGL=1 on a Mesa EGL software host')
    def test_explicit_egl_software_uses_saved_cameras_and_packed_color(self):
        for prefix, fixture, projections, packed in (
            ('camera-video', 'packed', None, True),
            ('camera-cuts', 'three-shot', self.timeline_projections('camera-cuts', 21, 31), False),
            ('camera-bezier', 'shot', self.timeline_projections('camera-bezier', 21, 39), False),
        ):
            with self.subTest(fixture=fixture):
                result = self.run_video(fixture, '--backend', 'egl-software', '--timings', mode='--lit-color', prefix=prefix)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('EGL software', result.stderr)
                self.assertNotIn('bloodforge raster: ', result.stderr)
                frames = self.decode()
                phase = 'bloodforge timing: '
                timings = [json.loads(line[len(phase):]) for line in result.stderr.splitlines() if line.startswith(phase)]
                self.assertEqual([x['stage'] for x in timings[:6]],
                                 ['input', 'prepare', 'egl_init', 'geometry_cache', 'egl_upload', 'encoder_start'])
                self.assertEqual([x['frame'] for x in timings if x['stage'] == 'egl_render'], list(range(len(frames))))
                self.assertTrue(all(x['ok'] for x in timings))
                if projections is None:
                    self.assert_matches_oracle(frames, range(5), color=True, packed=packed)
                else:
                    self.assert_projected_landmarks(frames, projections, color=True)
                self.output.unlink()

    @unittest.skipUnless(FFMPEG and FFPROBE, 'requires independent MP4 encoding and decoding tools')
    def test_opt_in_timings_report_each_stage_without_changing_mp4(self):
        plain = self.run_video('direct', '--end', '.5', mode='--color')
        self.assertEqual(plain.returncode, 0, plain.stderr)
        self.assertNotIn('bloodforge timing:', plain.stderr)
        self.assertNotIn('bloodforge raster: ', plain.stderr)
        original = self.output.read_bytes()
        self.output.unlink()
        timed = self.run_video('direct', '--end', '.5', '--timings', mode='--color')
        self.assertEqual(timed.returncode, 0, timed.stderr)
        self.assertEqual(timed.stdout, plain.stdout)
        self.assertEqual(self.output.read_bytes(), original)
        self.assertEqual(len(self.decode()), 2)
        prefix = 'bloodforge timing: '
        rows = [json.loads(line[len(prefix):]) for line in timed.stderr.splitlines() if line.startswith(prefix)]
        self.assertEqual([x['stage'] for x in rows], ['input', 'prepare', 'geometry_cache', 'encoder_start',
                         'raster', 'encoder_write', 'raster', 'encoder_write', 'encoder_drain', 'publish'])
        self.assertTrue(all(type(x['ns']) is int and x['ns'] >= 0 and x['ok'] is True for x in rows))
        self.assertEqual([x['frame'] for x in rows if x['stage'] == 'raster'], [0, 1])
        prefix = 'bloodforge raster: '
        work = [json.loads(line[len(prefix):]) for line in timed.stderr.splitlines() if line.startswith(prefix)]
        self.assertEqual([r['frame'] for r in work], [0, 1])
        for r in work:
            self.assertTrue(r['complete'])
            self.assertTrue(0 < r['depth_writes'] <= r['covered'] <= r['candidate_work'] <= r['bbox_pixels'])
            self.assertGreater(r['fully_inside'], 0)
            self.assertLess(r['clip_planes'], 6*r['submitted'])

    @unittest.skipUnless(FFMPEG and FFPROBE, 'requires independent MP4 encoding and decoding tools')
    def test_video_reuses_screen_projection_for_shared_vertices(self):
        result = self.run_video('direct', '--end', '.25', '--timings', mode='--color')
        self.assertEqual(result.returncode, 0, result.stderr)
        prefix = 'bloodforge raster: '
        work, = [json.loads(line[len(prefix):]) for line in result.stderr.splitlines() if line.startswith(prefix)]
        # Two wholly visible quads: four triangles, but only eight vertices.
        self.assertEqual(work['fully_inside'], 4)
        self.assertEqual(work['inside_screen_vertices'], 8)
        self.assert_matches_oracle(self.decode(), range(1), color=True)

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

    def assert_projected_landmarks(self, frames, projections, *, color, packed=False, ignore=()):
        self.assertEqual(len(frames), len(projections))
        for frame, (index, quads) in zip(frames, projections):
            expected = [set(), set()]
            actual = [set(), set()]
            for i in range(W*H):
                if i in ignore:
                    continue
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
    def test_layout_safe_frame_preserves_cut_camera_projection(self):
        result = self.run_video('three-shot', '--time', '.75', '--end', '2.25',
                                mode='--layout', prefix='camera-cuts', program=self.install_launcher())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f'{self.output}\n')
        frames = self.decode()
        left, right, top, bottom = 12, 115, 9, 86  # 10% inset, rounded down, on 128×96
        for frame in frames:
            for x, y in ((left, H//2), (right, H//2), (W//2, top), (W//2, bottom)):
                pixel = 3*(y*W+x)
                self.assertGreater(min(frame[pixel:pixel+3]), 220)
        # Ignore the guide and its immediate lossy codec halo, not the landmarks.
        guide = {y*W+x for y in range(H) for x in range(W)
                 if ((abs(x-left) <= 2 or abs(x-right) <= 2) and top-2 <= y <= bottom+2)
                 or ((abs(y-top) <= 2 or abs(y-bottom) <= 2) and left-2 <= x <= right+2)}
        self.assert_projected_landmarks(frames, self.timeline_projections('camera-cuts', 24, 29),
                                        color=False, ignore=guide)

    def test_layout_rejects_other_render_modes_without_output(self):
        for mode, args in (('--clay', ()), ('--color', ()), ('--lit-color', ('--backend', 'egl-software'))):
            with self.subTest(mode=mode):
                result = self.run_video('direct', mode, *args, mode='--layout', env={'PATH': '/nonexistent'})
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('--layout is exclusive', result.stderr)
                self.assertEqual(result.stdout, '')
                self.assertFalse(self.output.exists())
                self.assertEqual(list(self.cwd.glob('.bloodforge-preview*')), [])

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

    def test_blend_video_requires_a_supported_explicit_mode(self):
        launcher = self.install_launcher()
        for args, error in [((), 'require explicit --clay'),
                            (('--beauty', '--spp', '8'), 'unsupported native preview option: --beauty')]:
            with self.subTest(args=args):
                result = self.run_video('direct', *args, mode=None, program=launcher)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(error, result.stderr)
                self.assertEqual(result.stdout, '')
                self.assertFalse(self.output.exists())

    @unittest.skipUnless(FFMPEG and FFPROBE, 'requires independent MP4 encoding and decoding tools')
    def test_color_video_keeps_packed_texture_across_frames(self):
        result = self.run_video('packed', mode='--color')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_matches_oracle(self.decode(), range(5), color=True, packed=True)

    @unittest.skipUnless(FFMPEG and FFPROBE, 'requires independent MP4 encoding and decoding tools')
    def test_opt_in_cpu_frame_workers_preserve_packed_video_and_account_for_odd_tail(self):
        def records(result, prefix):
            return [json.loads(line[len(prefix):]) for line in result.stderr.splitlines() if line.startswith(prefix)]

        args = ('--extended-work', '--timings')
        serial = self.run_video('packed', *args, mode='--color')
        self.assertEqual(serial.returncode, 0, serial.stderr)
        original = self.output.read_bytes()
        self.output.unlink()
        paired = self.run_video('packed', *args, '--cpu-frame-workers', '2', mode='--color',
                                program=self.install_launcher())
        self.assertEqual(paired.returncode, 0, paired.stderr)
        self.assertEqual(paired.stdout, serial.stdout)
        self.assertEqual(self.output.read_bytes(), original)
        self.assert_matches_oracle(self.decode(), range(5), color=True, packed=True)
        for result, expected in ((serial, [('raster', i) for i in range(5)]),
                                 (paired, [('raster_pair', 0), ('raster_pair', 2), ('raster', 4)])):
            timings = records(result, 'bloodforge timing: ')
            self.assertEqual([(x['stage'], x['frame']) for x in timings if x['stage'].startswith('raster')], expected)
            self.assertEqual([x['frame'] for x in timings if x['stage'] == 'encoder_write'], list(range(5)))
            self.assertTrue(all(x['ok'] for x in timings))
        self.assertEqual(records(serial, 'bloodforge raster: '), records(paired, 'bloodforge raster: '))

    @unittest.skipUnless(FFMPEG and shutil.which('zstd'), 'requires ffmpeg and zstd')
    def test_failed_cpu_frame_pair_reports_partial_work_without_serial_retry(self):
        # Corrupt a vertex in the second quad, after the first quad has drawn.
        raw = subprocess.check_output(['zstd', '-dc', FIXTURES / 'camera-video-direct.blend'], timeout=10)
        vertex = struct.pack('<3f', .19, .05, -.4)
        self.assertEqual(raw.count(vertex), 1)
        self.source.write_bytes(raw.replace(vertex, struct.pack('<3f', float('nan'), .05, -.4)))
        result = subprocess.run([BIN, 'stage', 'video', self.source, '--clay', '--end', '.5',
                                 '--extended-work', '--cpu-frame-workers', '2', '--timings', '-o', self.output],
                                cwd=self.cwd, env=self.env, text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('mesh transform is outside preview numeric limits', result.stderr)
        self.assertEqual(result.stdout, '')
        prefix = 'bloodforge timing: '
        timings = [json.loads(line[len(prefix):]) for line in result.stderr.splitlines() if line.startswith(prefix)]
        self.assertEqual([(x['stage'], x['frame'], x['ok']) for x in timings if 'frame' in x],
                         [('raster_pair', 0, False)], result.stderr)
        prefix = 'bloodforge raster: '
        work = [json.loads(line[len(prefix):]) for line in result.stderr.splitlines() if line.startswith(prefix)]
        self.assertEqual([(x['frame'], x['complete']) for x in work], [(0, False), (1, False)])
        self.assertTrue(all(x['candidate_work'] > 0 for x in work))
        self.assertEqual({p.name for p in self.cwd.iterdir()}, {'source.BLEND', 'tools'})

    def test_cpu_frame_workers_reject_invalid_values_and_egl(self):
        for mode, args, diagnostic in (
            ('--color', ('--cpu-frame-workers', '3'), '--cpu-frame-workers must be 1 or 2'),
            ('--lit-color', ('--backend', 'egl', '--cpu-frame-workers', '1'), 'CPU frame workers do not apply to EGL'),
        ):
            with self.subTest(args=args):
                result = self.run_video('direct', *args, mode=mode, env={})
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(diagnostic, result.stderr)
                self.assertEqual(result.stdout, '')
                self.assertFalse(self.output.exists())

    def test_unsupported_authored_features_fail_before_encoder(self):
        for name, diagnostic in [('lens', 'Camera data'),
                                 ('parent', 'unparented'), ('nla', 'NLA'),
                                 ('mesh', 'animated meshes must be render-visible'),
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
        full = self.run_video('backdrop', *args, '--timings')
        self.assertIn('preview raster work limit exceeded', full.stderr)
        self.assertEqual(full.returncode, 1, full.stderr)
        self.assertEqual(full.stdout, '')
        prefix = 'bloodforge timing: '
        rows = [json.loads(line[len(prefix):]) for line in full.stderr.splitlines() if line.startswith(prefix)]
        self.assertEqual(rows[-1]['stage'], 'raster')
        self.assertFalse(rows[-1]['ok'])
        self.assertGreater(rows[-1]['frame'], 0)
        self.assertNotIn('publish', {x['stage'] for x in rows})
        work_prefix = 'bloodforge raster: '
        work = [json.loads(line[len(work_prefix):]) for line in full.stderr.splitlines() if line.startswith(work_prefix)]
        self.assertEqual(work[-1]['frame'], rows[-1]['frame'])
        self.assertFalse(work[-1]['complete'])
        self.assertGreater(sum(x['candidate_work'] for x in work), 150_000_000)
        self.assertEqual({p.name for p in self.cwd.iterdir()}, {'source.BLEND', 'tools'})

    @unittest.skipUnless(FFMPEG and FFPROBE, 'requires independent MP4 encoding and decoding tools')
    def test_explicit_extended_work_budget_completes_the_same_backdrop_clip(self):
        plain = self.run_video('backdrop', '--width', '4096', '--height', '3072', '--end', '.25')
        self.assertEqual(plain.returncode, 0, plain.stderr)
        first = self.output.read_bytes()
        self.output.unlink()
        extended = self.run_video('backdrop', '--width', '4096', '--height', '3072', '--end', '.25',
                                  '--extended-work')
        self.assertEqual(extended.returncode, 0, extended.stderr)
        self.assertEqual(self.output.read_bytes(), first)
        self.output.unlink()
        full = self.run_video('backdrop', '--width', '4096', '--height', '3072', '--extended-work', '--timings')
        self.assertEqual(full.returncode, 0, full.stderr)
        prefix = 'bloodforge raster: '
        work = [json.loads(line[len(prefix):]) for line in full.stderr.splitlines() if line.startswith(prefix)]
        self.assertEqual([x['frame'] for x in work], list(range(5)))
        self.assertGreater(sum(x['candidate_work'] for x in work), 150_000_000)
        self.assertTrue(all(x['complete'] for x in work))
        self.assertTrue(all(x['candidate_work'] <= 150_000_000 for x in work))
        report = json.loads(subprocess.check_output([FFPROBE, '-v', 'error', '-select_streams', 'v:0',
            '-count_frames', '-show_entries', 'stream=codec_name,width,height,avg_frame_rate,nb_read_frames',
            '-of', 'json', self.output]))
        self.assertEqual(report['streams'], [dict(codec_name='h264', width=4096, height=3072,
                                                   avg_frame_rate='4/1', nb_read_frames='5')])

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
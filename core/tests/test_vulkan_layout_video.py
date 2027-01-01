"""Verify Vulkan Layout's RGB-only guide and the existing video clocks."""
from fractions import Fraction
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from test_blend_video import BIN, FFMPEG, FFPROBE, FIXTURES
from test_vulkan_project_video import records

W, H = 160, 96
STRIDE = W * H * 3
SAVED = FIXTURES / 'camera-cuts-three-shot.blend'


def safe_border(x, y):
    # Distance from the closest outside edge, in pixel indices. The guide
    # is the outline of the inset rectangle, not four full-width/height lines.
    dx, dy = min(x, W-1-x) - W//10, min(y, H-1-y) - H//10
    return min(dx, dy) == 0


class VulkanLayoutVideoTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.tools = self.root / 'tools'
        self.tools.mkdir()
        self.encoder = self.tools / 'ffmpeg'
        self.env = {'PATH': str(self.tools), 'MESA_SHADER_CACHE_DISABLE': 'true'}
        self.project = self.root / 'edit.bfs.json'
        (self.root / 'edit.bf').write_text('box Marker 1.5 1 .5\nmove Marker 0 0 -2.25\n')
        self.project.write_text(json.dumps(dict(
            version=1, geometry='edit.bf', fps=8, duration=1,
            nodes=[dict(name='A', camera=dict(yfov_degrees=90)),
                   dict(name='B', camera=dict(yfov_degrees=90), translation=[1, 0, 0])],
            tracks=[dict(node='Marker', path='translation', interpolation='LINEAR',
                         times=[0, 1], values=[[-1, 0, 0], [1, 0, 0]])],
            shots=[dict(id='first', camera='A', start=0, end=4),
                   dict(id='second', camera='B', start=4, end=8)])))

    def use_software(self):
        icd = os.getenv('BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD')
        if not icd:
            self.skipTest('set BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD to the llvmpipe ICD')
        self.env.update(VK_DRIVER_FILES=icd, VK_ICD_FILENAMES=icd)

    def invoke(self, scene, *flags, out='never.mp4', binary=BIN, command='video'):
        args = ['--width', str(W), '--height', str(H), *flags]
        if command == 'video':
            args += ['-o', out]
        return subprocess.run([binary, 'stage', command, scene, *args], cwd=self.root,
                              env=self.env, text=True, capture_output=True, timeout=60)

    def capture_rgb(self):
        tee = shutil.which('tee')
        if not (FFMPEG and FFPROBE and tee):
            self.skipTest('requires FFmpeg, FFprobe and tee')
        self.encoder.write_text(f'#!/bin/sh\n"{tee}" rgb.capture | "{FFMPEG}" "$@"\n')
        self.encoder.chmod(0o700)

    def render(self, scene, out, count, fps, *flags):
        result = self.invoke(scene, *flags, '--timings', '--backend', 'vulkan-software', out=out)
        self.assertEqual((result.returncode, result.stdout), (0, out+'\n'), result.stderr)
        self.assertEqual(result.stderr.count('Vulkan software: llvmpipe'), 1, result.stderr)
        timing = records(result, 'timing')
        self.assertFalse([r for r in timing if r['stage'] in ('raster', 'raster_pair', 'egl_render')])
        self.assertEqual([r['ok'] for r in timing if r['stage'] == 'vulkan_init'], [True])
        for stage in ('vulkan_render', 'encoder_write'):
            self.assertEqual([(r['frame'], r['ok']) for r in timing if r['stage'] == stage],
                             list(enumerate([True]*count)))
        work = records(result, 'raster')
        self.assertEqual([(r['frame'], r['complete']) for r in work], list(enumerate([True]*count)))
        self.assertTrue(all(r['covered'] == r['depth_writes'] == 0 < r['candidate_work'] for r in work))
        video = self.root / out
        report = json.loads(subprocess.check_output([
            FFPROBE, '-v', 'error', '-show_streams', '-show_frames', '-of', 'json', video]))
        stream, = report['streams']
        self.assertEqual((stream['codec_name'], stream['pix_fmt'], stream['width'], stream['height'],
                          Fraction(stream['avg_frame_rate'])), ('h264', 'yuv420p', W, H, fps))
        self.assertEqual([f.get('pts', f.get('pkt_pts')) * Fraction(stream['time_base']) for f in report['frames']],
                         [Fraction(i, fps) for i in range(count)])
        decoded = subprocess.check_output([FFMPEG, '-v', 'error', '-threads', '1', '-i', video,
                                           '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])
        raw = (self.root / 'rgb.capture').read_bytes()
        self.assertEqual(len(raw), STRIDE*count)
        self.assertEqual(len(decoded), len(raw))
        return raw, decoded, [r['candidate_work'] for r in work]

    def check_guide(self, clean, layout):
        raw, decoded, work = clean
        marked, marked_decoded, marked_work = layout
        self.assertEqual(work, marked_work)
        border = [3*(y*W+x) for y in range(H) for x in range(W) if safe_border(x, y)]
        self.assertEqual(len(border), 2*(W-2*(W//10)+H-2*(H//10))-4)
        # H.264 prediction and quantization can change high-contrast edges
        # independently of the guide. Check decoded flat regions outside a
        # one-macroblock guide halo; the raw oracle checks all edge pixels.
        interior = [3*(y*W+x) for y in range(2, H-2) for x in range(2, W-2)
                    if min(abs(min(x, W-1-x)-W//10), abs(min(y, H-1-y)-H//10)) > 16]
        for i in range(len(work)):
            start = i*STRIDE
            expected = bytearray(raw[start:start+STRIDE])
            self.assertTrue(all(expected[p:p+3] != b'\xff'*3 for p in border))
            for p in border:
                expected[p:p+3] = b'\xff'*3
            self.assertEqual(marked[start:start+STRIDE], expected, f'raw guide on frame {i}')
            flat = [start+p for p in interior
                    if all(raw[start+p+d:start+p+d+3] == raw[start+p:start+p+3]
                           for d in (-6, 6, -6*W, 6*W))]
            self.assertGreater(len(flat), 2000)
            self.assertLessEqual(max(abs(decoded[p+c]-marked_decoded[p+c])
                                     for p in flat for c in range(3)), 24, f'decoded frame {i}')
            self.assertGreater(min(marked_decoded[start+p] for p in border), 200, f'decoded guide on frame {i}')

    def test_saved_camera_layout_preserves_nonzero_trim_and_cuts(self):
        self.use_software()
        self.capture_rgb()
        trim = ('--time', '.5', '--end', '2.25')
        original = SAVED.read_bytes()
        layout = self.render(SAVED, 'layout.mp4', 7, 4, '--layout', *trim)
        clean = self.render(SAVED, 'clean.mp4', 7, 4, '--clay', *trim)
        full = self.render(SAVED, 'full.mp4', 11, 4, '--layout')
        self.check_guide(clean, layout)
        self.assertEqual(layout[0], full[0][2*STRIDE:9*STRIDE])
        self.assertGreaterEqual(len({clean[0][i:i+STRIDE] for i in range(0, len(clean[0]), STRIDE)}), 4)
        self.assertEqual(SAVED.read_bytes(), original)

    def test_named_project_layout_preserves_subframe_clock(self):
        self.use_software()
        self.capture_rgb()
        # Three samples at half-frame offsets on the named-camera seconds path.
        trim = ('--camera', 'A', '--time', '.0625', '--end', '.4375')
        layout = self.render(self.project, 'layout.mp4', 3, 8, '--layout', *trim)
        clean = self.render(self.project, 'clean.mp4', 3, 8, '--clay', *trim)
        self.check_guide(clean, layout)
        aligned = self.render(self.project, 'aligned.mp4', 3, 8, '--layout',
                              '--camera', 'A', '--end', '.375')
        for i in range(3):
            self.assertNotEqual(layout[0][i*STRIDE:(i+1)*STRIDE], aligned[0][i*STRIDE:(i+1)*STRIDE])

    def test_project_shot_layout_matches_full_slice_and_named_cameras(self):
        self.use_software()
        self.capture_rgb()
        trim = ('--time', '.25', '--end', '.75')
        layout = self.render(self.project, 'layout.mp4', 4, 8, '--layout', '--shots', *trim)
        clean = self.render(self.project, 'clean.mp4', 4, 8, '--clay', '--shots', *trim)
        self.check_guide(clean, layout)
        full = self.render(self.project, 'full.mp4', 8, 8, '--layout', '--shots')
        self.assertEqual(layout[0], full[0][2*STRIDE:6*STRIDE])
        a, b = [self.render(self.project, f'{cam}.mp4', 4, 8, '--layout', '--camera', cam, *trim)[0]
                for cam in ('A', 'B')]
        self.assertNotEqual(a, b)
        self.assertEqual(layout[0], a[:2*STRIDE]+b[2*STRIDE:])

    def test_cpu_layout_mp4_bytes_match_frozen_binary(self):
        if not FFMPEG:
            self.skipTest('requires FFmpeg')
        prior = os.getenv('BLOODFORGE_TEST_VULKAN_LAYOUT_PRIOR')
        if not prior:
            self.skipTest('set BLOODFORGE_TEST_VULKAN_LAYOUT_PRIOR to the frozen executable')
        prior = Path(prior).resolve(strict=True)
        self.assertFalse(prior.samefile(BIN))
        self.encoder.symlink_to(FFMPEG)
        for source, trim in ((SAVED, ('--time', '.5', '--end', '2.25')),
                             (self.project, ('--camera', 'A', '--time', '.0625', '--end', '.4375')),
                             (self.project, ('--shots', '--time', '.25', '--end', '.75'))):
            old = self.invoke(source, '--layout', *trim, out='old.mp4', binary=prior)
            new = self.invoke(source, '--layout', *trim, out='new.mp4')
            self.assertEqual((old.returncode, old.stdout), (0, 'old.mp4\n'), old.stderr)
            self.assertEqual((new.returncode, new.stdout), (0, 'new.mp4\n'), new.stderr)
            self.assertEqual((self.root / 'old.mp4').read_bytes(), (self.root / 'new.mp4').read_bytes())
            (self.root / 'old.mp4').unlink()
            (self.root / 'new.mp4').unlink()

    def test_layout_admission_not_widened_by_vulkan(self):
        cases = ((FIXTURES / 'blender45-still.blend', (), 'unsupported .blend header'),
                 (FIXTURES / 'camera-video-mesh.blend', (), 'cannot have object animation'),
                 (FIXTURES / 'video-poly-raw.blend', (), 'only static mesh geometry'),
                 (FIXTURES / 'camera-cuts-orthographic.blend', ('--time', '.5', '--end', '2.25'),
                  'requires a perspective camera'),
                 (self.project, ('--shots', '--time', '.01'), 'integer scene frames'))
        before = set(self.root.iterdir())
        for source, trim, reason in cases:
            with self.subTest(source=source.name):
                cpu = self.invoke(source, '--layout', *trim, '--timings')
                vk = self.invoke(source, '--layout', *trim, '--timings', '--backend', 'vulkan-software')
                self.assertEqual((cpu.returncode, cpu.stdout), (1, ''), cpu.stderr)
                self.assertIn(reason, cpu.stderr)
                self.assertEqual((vk.returncode, vk.stdout), (1, ''), vk.stderr)
                prefix = 'bloodforge timing: '
                self.assertEqual([line for line in vk.stderr.splitlines() if not line.startswith(prefix)],
                                 [line for line in cpu.stderr.splitlines() if not line.startswith(prefix)])
                self.assertTrue({r['stage'] for r in records(vk, 'timing')} <= {'input', 'prepare'})
                self.assertEqual(set(self.root.iterdir()), before)

    def test_excluded_selections_and_preflight_remain_usage_errors(self):
        before = set(self.root.iterdir())
        for flags in (('--backend', 'auto'), ('--backend', 'egl'),
                      ('--backend', 'vulkan-software', '--clay'),
                      ('--backend', 'vulkan-software', '--color'),
                      ('--backend', 'vulkan-software', '--lit-color'),
                      ('--backend', 'vulkan-software', '--linear-depth'),
                      ('--backend', 'vulkan-software', '--cpu-frame-workers', '1')):
            with self.subTest(flags=flags):
                result = self.invoke(SAVED, '--layout', *flags)
                self.assertEqual((result.returncode, result.stdout), (2, ''), result.stderr)
        result = self.invoke(SAVED, '--layout', '--backend', 'vulkan-software', command='preflight')
        self.assertEqual((result.returncode, result.stdout), (2, ''), result.stderr)
        self.assertIn('--layout does not apply to video preflight', result.stderr)
        self.assertEqual(set(self.root.iterdir()), before)

    def test_strict_hardware_and_missing_encoder_leave_no_mp4_or_staging(self):
        self.use_software()
        before = set(self.root.iterdir())
        for source, flags, end in ((SAVED, (), '.25'),
                                   (self.project, ('--shots',), '.125'),
                                   (self.project, ('--camera', 'A'), '.125')):
            for backend, reason in (('vulkan', 'no eligible Vulkan hardware device'),
                                    ('vulkan-software', 'ffmpeg is required')):
                with self.subTest(source=source.name, flags=flags, backend=backend):
                    result = self.invoke(source, '--layout', '--end', end, '--timings',
                                         '--backend', backend, *flags)
                    self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
                    self.assertIn(reason, result.stderr)
                    self.assertEqual(set(self.root.iterdir()), before)

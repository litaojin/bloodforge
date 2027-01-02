"""Verify native project Clay MP4 at the encoder boundary and after decode."""
from fractions import Fraction
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

from test_blend_video import BIN, FFMPEG, FFPROBE

W, H, FPS = 96, 64, 8
STRIDE = W * H * 3
BG = b'\x1c\x1f\x26'


def records(result, kind):
    prefix = f'bloodforge {kind}: '
    return [json.loads(line[len(prefix):]) for line in result.stderr.splitlines() if line.startswith(prefix)]


def hits_box(view_x, slope_x, slope_y, center, half):
    # Parametric ray in world coordinates: (view_x + dx*t, dy*t, -t).
    lo, hi = .05, 100
    for origin, direction, c, r in zip((view_x, 0, 0), (slope_x, slope_y, -1), center, half):
        a, b = sorted(((c-r-origin)/direction, (c+r-origin)/direction))
        lo, hi = max(lo, a), min(hi, b)
    return lo <= hi


class VulkanProjectVideoTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.tools = self.root / 'tools'
        self.tools.mkdir()
        self.env = {'PATH': str(self.tools)}
        self.scene = self.root / 'scene.bfs.json'
        (self.root / 'scene.bf').write_text('box Moving 1.5 1 .5\nmove Moving 0 0 -2.25\n'
                                            'box Marker 1 1.5 .5\nmove Marker 1.25 .5 -4.25\n')
        self.project = dict(version=1, geometry='scene.bf', fps=FPS, duration=1,
                            nodes=[dict(name='A', camera=dict(yfov_degrees=90)),
                                   dict(name='B', camera=dict(yfov_degrees=90), translation=[1, 0, 0]),
                                   dict(name='Rig'), dict(name='Moving', parent='Rig')],
                            events=[dict(id='cut', frame=3)],
                            tracks=[dict(node='Rig', path='translation', interpolation='LINEAR',
                                         times=[0, 1], values=[[-1, 0, 0], [1, 0, 0]]),
                                    dict(node='Marker', path='translation', interpolation='STEP',
                                         frames=[0, dict(event='cut', offset=0)],
                                         values=[[0, 0, 0], [0, 1, 0]])],
                            shots=[dict(id='first', camera='A', start=0, end=4),
                                   dict(id='second', camera='B', start=4, end=8)])
        self.save()

    def save(self):
        self.scene.write_text(json.dumps(self.project))

    def use_software(self):
        icd = os.getenv('BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD')
        if not icd:
            self.skipTest('set BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD to the llvmpipe ICD')
        self.env.update(VK_DRIVER_FILES=icd, VK_ICD_FILENAMES=icd)

    def invoke(self, *flags, output='never.mp4', binary=BIN, backend='vulkan-software', width=W, height=H):
        args = ('--backend', backend) if backend else ()
        return subprocess.run([binary, 'stage', 'video', self.scene, '--width', str(width), '--height', str(height),
                               *args, *flags, '-o', output], cwd=self.root, env=self.env,
                              text=True, capture_output=True, timeout=60)

    def capture_rgb(self):
        tee = shutil.which('tee')
        if not tee:
            self.skipTest('requires tee to capture real FFmpeg input')
        encoder = self.tools / 'ffmpeg'
        encoder.write_text(f'#!/bin/sh\n"{tee}" rgb.capture | "{FFMPEG}" "$@"\n')
        encoder.chmod(0o700)

    def render(self, output, samples, *flags):
        result = self.invoke('--clay', '--timings', *flags, output=output)
        self.assertEqual((result.returncode, result.stdout), (0, output + '\n'), result.stderr)
        self.assertEqual(result.stderr.count('Vulkan software: llvmpipe'), 1, result.stderr)
        timing = records(result, 'timing')
        self.assertEqual([r['ok'] for r in timing if r['stage'] == 'vulkan_init'], [True])
        self.assertFalse([r for r in timing if r['stage'] in ('raster', 'egl_render')])
        for stage in ('vulkan_render', 'encoder_write'):
            self.assertEqual([(r['frame'], r['ok']) for r in timing if r['stage'] == stage],
                             list(enumerate([True] * len(samples))))
        work = records(result, 'raster')
        self.assertEqual([(r['frame'], r['complete']) for r in work], list(enumerate([True] * len(samples))))
        self.assertTrue(all(r['covered'] == r['depth_writes'] == 0 < r['candidate_work'] for r in work))
        report = json.loads(subprocess.check_output([
            FFPROBE, '-v', 'error', '-show_streams', '-show_frames', '-of', 'json', self.root / output]))
        stream, = report['streams']
        self.assertEqual((stream['codec_name'], stream['pix_fmt'], stream['width'], stream['height'],
                          Fraction(stream['avg_frame_rate'])), ('h264', 'yuv420p', W, H, FPS))
        self.assertEqual([f.get('pts', f.get('pkt_pts')) * Fraction(stream['time_base']) for f in report['frames']],
                         [Fraction(i, FPS) for i in range(len(samples))])
        decoded = subprocess.check_output([FFMPEG, '-v', 'error', '-threads', '1', '-i', self.root / output,
                                           '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])
        rgb = (self.root / 'rgb.capture').read_bytes()
        self.assertEqual(len(rgb), STRIDE * len(samples))
        self.assertEqual(len(decoded), len(rgb))
        for i, (source_frame, cam_x) in enumerate(samples):
            self.check_geometry(rgb[i*STRIDE:(i+1)*STRIDE], decoded[i*STRIDE:(i+1)*STRIDE], source_frame, cam_x)
        return [rgb[i:i+STRIDE] for i in range(0, len(rgb), STRIDE)]

    def check_geometry(self, raw, decoded, source_frame, cam_x):
        expected = []
        for y in range(H):
            for x in range(W):
                dx, dy = (x+.5-W/2)/(H/2), (H/2-y-.5)/(H/2)
                expected.append(hits_box(cam_x, dx, dy, (-1+2*source_frame/FPS, 0, -2.25), (.75, .5, .25)) or
                                hits_box(cam_x, dx, dy, (1.25, .5+(source_frame >= 3), -4.25), (.5, .75, .25)))
        self.assertGreater(sum(expected), 300)
        self.assertLess(sum(expected), W*H//2)
        # Exclude a one-pixel raster boundary and a wider H.264 halo, not interior holes.
        for y in range(4, H-4):
            for x in range(4, W-4):
                p = y*W+x
                for radius, actual in ((1, raw[3*p:3*p+3] != BG),
                                       (3, min(decoded[3*p:3*p+3]) > 80)):
                    near = {expected[yy*W+xx] for yy in range(y-radius, y+radius+1)
                            for xx in range(x-radius, x+radius+1)}
                    if len(near) == 1:
                        self.assertEqual(actual, expected[p], (source_frame, cam_x, x, y, radius))

    @unittest.skipUnless(FFMPEG and FFPROBE, 'requires FFmpeg and FFprobe')
    def test_software_shots_preserve_cut_and_trim_clock(self):
        self.use_software()
        self.capture_rgb()
        samples = [(i, int(i >= 4)) for i in range(8)]
        full = self.render('full.mp4', samples, '--shots')
        cross = self.render('cut.mp4', samples[2:6], '--shots', '--time', '.25', '--end', '.75')
        self.assertEqual(cross, full[2:6])
        self.assertEqual(len(set(cross)), 4)
        a = self.render('a.mp4', [(i, 0) for i in range(2, 6)], '--camera', 'A', '--time', '.25', '--end', '.75')
        b = self.render('b.mp4', [(i, 1) for i in range(2, 6)], '--camera', 'B', '--time', '.25', '--end', '.75')
        self.assertEqual(cross, a[:2] + b[2:])
        self.assertNotEqual(a[2], b[2])

    @unittest.skipUnless(FFMPEG and FFPROBE, 'requires FFmpeg and FFprobe')
    def test_software_named_camera_keeps_legacy_subframe_start(self):
        self.use_software()
        # Without frame-key tracks, the named-camera route uses the seconds clock.
        self.project['tracks'].pop()
        self.save()
        self.capture_rgb()
        self.render('subframe.mp4', [(i+.5, 0) for i in range(2)], '--camera', 'A',
                    '--time', '.0625', '--end', '.3125')

    @unittest.skipUnless(FFMPEG, 'requires FFmpeg')
    def test_late_scene_failure_discards_frames_already_sent_to_encoder(self):
        self.use_software()
        (self.tools / 'ffmpeg').symlink_to(FFMPEG)
        # B's animated aim coincides with its eye at the cut, not before it.
        self.project['tracks'].append(dict(node='B', path='look_at', interpolation='STEP',
                                           frames=[0, 4], values=[[1, 0, -1], [1, 0, 0]]))
        self.save()
        initial = set(self.root.iterdir())
        for backend in (None, 'vulkan-software'):
            result = self.invoke('--clay', '--shots', '--timings', '--time', '.25', '--end', '.75', backend=backend)
            self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
            self.assertIn('cannot normalize a zero or non-finite vector', result.stderr)
            timing = records(result, 'timing')
            self.assertEqual([r['frame'] for r in timing if r['stage'] == 'encoder_write' and r['ok']], [0, 1])
            self.assertEqual((timing[-1]['stage'], timing[-1]['frame'], timing[-1]['ok']),
                             ('vulkan_render' if backend else 'raster', 2, False))
            work = records(result, 'raster')
            self.assertEqual([(r['frame'], r['complete']) for r in work],
                             [(0, True), (1, True), (2, False)] if backend else [])
            self.assertEqual(set(self.root.iterdir()), initial)

    @unittest.skipUnless(sys.platform == 'linux' and FFMPEG and shutil.which('cc'),
                         'requires Linux, FFmpeg and a C compiler')
    @unittest.skipIf(os.getenv('BLOODFORGE_TEST_VULKAN_LAYOUT') == 'embedded', 'legacy direct-symbol faults')
    def test_second_submission_double_wait_failure_discards_video_without_early_teardown(self):
        self.use_software()
        (self.tools / 'ffmpeg').symlink_to(FFMPEG)
        sdk = shlex.split(os.environ.get('VULKAN_CPPFLAGS', ''))
        headers = subprocess.run(['cc', *sdk, '-E', '-x', 'c', '-'], input='#include <vulkan/vulkan.h>\n',
                                 text=True, capture_output=True)
        if headers.returncode:
            self.skipTest('Vulkan headers unavailable; set VULKAN_CPPFLAGS for the test SDK')
        shim = self.root / 'vulkan-wait-inject.so'
        subprocess.run(['cc', *sdk, '-Werror', '-Wall', '-Wextra', '-shared', '-fPIC',
                        Path(__file__).with_name('vulkan_wait_inject.c'), '-ldl', '-o', shim], check=True)
        initial = set(self.root.iterdir())
        self.env.update(LD_PRELOAD=str(shim), BF_TEST_VULKAN_WAIT_MODE='unknown')
        result = self.invoke('--clay', '--shots', '--end', '.375', '--timings')
        self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
        self.assertIn('Vulkan software: llvmpipe', result.stderr)
        self.assertEqual(re.findall(r'^wait inject: submit ([0-9]+) \([1-9][0-9]* nonempty draws\)$',
                                    result.stderr, re.MULTILINE), ['1', '2'], result.stderr)
        self.assertIn('wait inject: wait 1 => -1\n', result.stderr)
        self.assertIn('wait inject: wait 2 => -2\n', result.stderr)
        timing = records(result, 'timing')
        self.assertEqual([(r['frame'], r['ok']) for r in timing if r['stage'] == 'vulkan_render'],
                         [(0, True), (1, False)])
        self.assertEqual([(r['frame'], r['ok']) for r in timing if r['stage'] == 'encoder_write'], [(0, True)])
        self.assertEqual(set(self.root.iterdir()), initial, result.stderr)
        self.assertNotIn('wait inject: EARLY', result.stderr)
        self.assertNotIn('wait inject: destroy device', result.stderr)
        self.assertIn('wait inject: pending at process exit, module resident=1', result.stderr)
        self.assertIn('vkWaitForFences returned VkResult -1; recovery returned VkResult -2', result.stderr)
        self.assertIn('Clay session quarantined', result.stderr)

    def test_invalid_cut_trim_and_unavailable_vulkan_never_start_encoder(self):
        binary = self.root / 'bloodforge'
        shutil.copyfile(BIN, binary)
        binary.chmod(0o700)
        initial = set(self.root.iterdir())
        missing = str(self.root / 'missing-icd.json')
        self.env.update(VK_ICD_FILENAMES=missing, VK_DRIVER_FILES=missing)
        unavailable = ('vkCreateInstance' if os.getenv('BLOODFORGE_TEST_VULKAN_LAYOUT') == 'embedded'
                       else 'optional Vulkan module unavailable')
        for trim, diagnostic in ((('--time', '.01'), 'integer scene frames'), ((), unavailable)):
            result = self.invoke('--clay', '--shots', '--timings', *trim, binary=binary)
            self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
            self.assertIn(diagnostic, result.stderr)
            self.assertNotIn('encoder_start', result.stderr)
            self.assertEqual(set(self.root.iterdir()), initial)

    def test_other_modes_cannot_select_vulkan(self):
        initial = set(self.root.iterdir())
        for flags in ((), ('--layout', '--clay'), ('--lit-color',), ('--camera-normals',)):
            result = self.invoke('--shots', *flags)
            self.assertEqual((result.returncode, result.stdout), (2, ''), result.stderr)
            self.assertIn('requires an explicit project --clay or --layout video mode', result.stderr)
            self.assertEqual(set(self.root.iterdir()), initial)

    def test_software_device_cannot_satisfy_hardware_or_missing_encoder(self):
        self.use_software()
        initial = set(self.root.iterdir())
        for backend, reason in (('vulkan', 'no eligible Vulkan hardware device'),
                                ('vulkan-software', 'ffmpeg is required')):
            result = self.invoke('--clay', '--shots', '--end', '.125', '--timings', backend=backend)
            self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
            self.assertIn(reason, result.stderr)
            timing = records(result, 'timing')
            self.assertEqual([r['ok'] for r in timing if r['stage'] == 'encoder_start'],
                             [False] if backend == 'vulkan-software' else [])
            self.assertEqual(set(self.root.iterdir()), initial)

    def test_existing_destination_wins_before_vulkan_initialization(self):
        output = self.root / 'never.mp4'
        output.symlink_to('absent')
        initial = set(self.root.iterdir())
        result = self.invoke('--clay', '--shots', '--timings')
        self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
        self.assertIn('output already exists', result.stderr)
        self.assertFalse(records(result, 'timing'))
        self.assertEqual(output.readlink(), Path('absent'))
        self.assertFalse(output.exists())
        self.assertEqual(set(self.root.iterdir()), initial)

    @unittest.skipUnless(FFMPEG, 'requires FFmpeg')
    def test_scanline_limit_is_per_frame_and_not_the_bbox_total(self):
        self.use_software()
        (self.tools / 'ffmpeg').symlink_to(FFMPEG)
        # Far-plane fronts project to 800x800 squares; every square is two triangles.
        # 120 copies exceed 150M bbox pixels in one frame, but not charged spans.
        self.project.update(nodes=[dict(name='A', camera=dict(yfov_degrees=90, znear=1, zfar=1.5))],
                            tracks=[], events=[], shots=[dict(id='one', camera='A', start=0, end=8)])
        self.save()
        geometry = self.root / 'scene.bf'
        tiles = [f'box Tile{i} 2.4 2.4 1\nmove Tile{i} 0 0 -2\n' for i in range(240)]
        geometry.write_text(''.join(tiles[:120]))
        args = ('--clay', '--shots', '--end', '.25', '--timings')
        result = self.invoke(*args, width=1000, height=1000, output='budget.mp4')
        self.assertEqual((result.returncode, result.stdout), (0, 'budget.mp4\n'), result.stderr)
        work = records(result, 'raster')
        self.assertEqual([(r['frame'], r['complete']) for r in work], [(0, True), (1, True)])
        self.assertTrue(all(r['bbox_pixels'] > 150_000_000 > r['candidate_work'] for r in work))
        self.assertGreater(sum(r['candidate_work'] for r in work), 150_000_000)
        self.assertTrue(all(r['covered'] == r['depth_writes'] == 0 for r in work))
        geometry.write_text(''.join(tiles))
        initial = set(self.root.iterdir())
        result = self.invoke(*args, width=1000, height=1000)
        self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
        self.assertIn('Vulkan Clay video raster work limit exceeded', result.stderr)
        work, = records(result, 'raster')
        self.assertEqual((work['frame'], work['complete']), (0, False))
        self.assertGreater(work['candidate_work'], 150_000_000)
        self.assertFalse([r for r in records(result, 'timing') if r['stage'] == 'encoder_write'])
        self.assertEqual(set(self.root.iterdir()), initial)

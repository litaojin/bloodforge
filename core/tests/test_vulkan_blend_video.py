"""Explicit Vulkan Clay MP4, with an independent Blender projection/clock oracle."""
from collections import Counter
from fractions import Fraction
import json
import math
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

from test_vulkan_single import EMBEDDED, MISSING_BACKEND, wait_shim_flags
from test_blend_color import ray_pixel
from test_blend_video import BIN, FFMPEG, FFPROBE, FIXTURES, inside
from test_blender52_moving_passes import cross, dot, interior_labels, winner_labels
from test_blender_lts import run

CC = shutil.which('cc')


@unittest.skipUnless(FFMPEG and FFPROBE, 'requires FFmpeg and FFprobe')
class VulkanBlendVideoTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cwd = Path(tmp.name)
        self.tools = self.cwd / 'tools'
        self.tools.mkdir()
        (self.tools / 'ffmpeg').symlink_to(FFMPEG)
        self.env = {'PATH': str(self.tools), 'MESA_SHADER_CACHE_DISABLE': 'true'}

    def use_software_icd(self):
        icd = os.environ.get('BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD')
        if not icd:
            self.skipTest('set BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD to the llvmpipe ICD')
        self.env.update(VK_DRIVER_FILES=icd, VK_ICD_FILENAMES=icd)

    def invoke(self, command, scene, *args, binary=BIN, env=None):
        source = FIXTURES / (scene + '.blend') if isinstance(scene, str) else scene
        return subprocess.run([binary, 'stage', command, source, *args],
                              cwd=self.cwd, env=self.env if env is None else env,
                              text=True, capture_output=True, timeout=60)

    def decode(self, name, w, h, fps, count):
        output = self.cwd / name
        report = json.loads(subprocess.check_output([
            FFPROBE, '-v', 'error', '-show_streams', '-show_frames', '-of', 'json', output]))
        stream, = report['streams']
        self.assertEqual((stream['codec_name'], stream['pix_fmt'], stream['width'], stream['height'],
                          Fraction(stream['avg_frame_rate'])), ('h264', 'yuv420p', w, h, fps))
        pts = [frame.get('pts', frame.get('pkt_pts')) for frame in report['frames']]
        self.assertTrue(all(isinstance(v, int) for v in pts), pts)
        self.assertEqual([v * Fraction(stream['time_base']) for v in pts],
                         [Fraction(i, fps) for i in range(count)])
        raw = subprocess.check_output([FFMPEG, '-v', 'error', '-threads', '1', '-i', output,
                                       '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])
        size = w*h*3
        self.assertEqual(len(raw), size*count)
        return [raw[i:i+size] for i in range(0, len(raw), size)]

    def capture_rgb(self):
        encoder = self.tools / 'ffmpeg'
        encoder.unlink()
        # Capture actual encoder input, while the same bytes stream to real FFmpeg.
        tee = shutil.which('tee')
        if not tee:
            self.skipTest('requires tee for the raw RGB oracle')
        encoder.write_text(f'#!/bin/sh\n"{tee}" rgb.capture | "{FFMPEG}" "$@"\n')
        encoder.chmod(0o700)

    def test_color_software_trim_preserves_saved_swatches_cuts_and_pts(self):
        self.use_software_icd()
        self.capture_rgb()
        w, h, fps = 128, 96, 4
        stride = w*h*3
        capture = self.cwd / 'rgb.capture'
        backend = ('--color', '--backend', 'vulkan-software')
        source = FIXTURES / 'camera-cuts-three-shot.blend'
        original = source.read_bytes()
        result = self.invoke('video', source, *backend, '--time', '.5', '--end', '2.25',
                             '--timings', '-o', 'cuts.mp4')
        self.assertEqual((result.returncode, result.stdout), (0, 'cuts.mp4\n'), result.stderr)
        self.assertEqual(result.stderr.count('Vulkan software: llvmpipe'), 1, result.stderr)
        timings = [json.loads(line.split(': ', 1)[1]) for line in result.stderr.splitlines()
                   if line.startswith('bloodforge timing: ')]
        self.assertEqual([r['ok'] for r in timings if r['stage'] == 'vulkan_init'], [True])
        for stage in ('vulkan_render', 'encoder_write'):
            self.assertEqual([(r['frame'], r['ok']) for r in timings if r['stage'] == stage],
                             [(i, True) for i in range(7)])
        frames = self.decode('cuts.mp4', w, h, fps, 7)
        trim = capture.read_bytes()
        self.assertEqual(len(trim), 7*stride)
        result = self.invoke('video', source, *backend, '-o', 'full.mp4')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.decode('full.mp4', w, h, fps, 11)
        self.assertEqual(trim, capture.read_bytes()[2*stride:9*stride])
        self.assertEqual(source.read_bytes(), original)
        samples = json.loads((FIXTURES / 'camera-cuts-oracle.json').read_text())['samples'][2:9]
        self.assertEqual([s['frame'] for s in samples], list(range(23, 30)))
        for i, sample in enumerate(samples):
            quads = [[(x, y) for x, y, _ in obj['corners']] for obj in sample['landmarks']]
            for rgb in (trim[i*stride:(i+1)*stride], frames[i]):
                for q, quad in enumerate(quads):
                    expect = {p for p in range(w*h) if inside(quad, (p%w+.5)/w, 1-(p//w+.5)/h)}
                    actual = set()
                    for p in range(w*h):
                        r, g, b = rgb[3*p:3*p+3]
                        wanted, other = (r, g) if q == 0 else (g, r)
                        if wanted > 110 and wanted > 1.5*max(other, b):
                            actual.add(p)
                    self.assertGreater(len(expect & actual)/len(expect | actual), .94,
                                       (sample['frame'], q, len(expect), len(actual)))

    def test_color_software_packed_texture_on_saved_bevel(self):
        self.use_software_icd()
        self.capture_rgb()
        oracle = json.loads((FIXTURES / 'video-bevel-textured-oracle.json').read_text())
        w, h, fps = (oracle[k] for k in ('width', 'height', 'fps'))
        result = self.invoke('video', 'video-bevel-textured', '--color', '--backend',
                             'vulkan-software', '--end', str(1/fps), '-o', 'texture.mp4')
        self.assertEqual(result.returncode, 0, result.stderr)
        decoded, = self.decode('texture.mp4', w, h, fps, 1)
        raw = (self.cwd / 'rgb.capture').read_bytes()
        self.assertEqual(len(raw), w*h*3)
        for name, band in oracle['bands'].items():
            for x, y in band['pixels']:
                p = 3*(y*w+x)
                for rgb, tolerance in ((raw, 1), (decoded, 14)):
                    self.assertLessEqual(max(abs(c-r) for c, r in zip(rgb[p:p+3], band['rgb'])),
                                         tolerance, (name, x, y, list(rgb[p:p+3]), band['rgb']))

    def test_color_software_packed_texture_perspective_near_clip_and_depth(self):
        self.use_software_icd()
        self.capture_rgb()
        w = h = 96
        oracle = {(x, y): ray_pixel(x, y) for y in range(h) for x in range(w)}
        for fixture in ('color', 'color-reversed'):
            with self.subTest(fixture=fixture):
                result = self.invoke('video', fixture, '--color', '--backend', 'vulkan-software',
                                     '--end', '.04', '-o', fixture + '.mp4')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('Vulkan software: llvmpipe', result.stderr)
                self.decode(fixture + '.mp4', w, h, 24, 1)
                raw = (self.cwd / 'rgb.capture').read_bytes()
                self.assertEqual(len(raw), w*h*3)
                counts = Counter()
                for (x, y), (kind, expected) in oracle.items():
                    if not all(oracle.get((x+dx, y+dy), (None,))[0] == kind
                               for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1))):
                        continue
                    p = 3*(y*w+x)
                    self.assertLessEqual(max(abs(a-b) for a, b in zip(raw[p:p+3], expected)), 1,
                                         (kind, x, y, tuple(raw[p:p+3]), expected))
                    counts[kind] += 1
                for kind in ('background', 'clipped', 'occluded', 'texture'):
                    self.assertGreater(counts[kind], 80, counts)

    def test_color_video_does_not_expand_other_vulkan_modes(self):
        for backend, flags in [('vulkan-software', flags) for flags in (
                (), ('--layout', '--color'), ('--lit-color', '--color'), ('--clay', '--color'), ('--linear-depth', '--color'),
                ('--color', '--cpu-frame-workers', '1'))] + [('auto', ('--color',))]:
            with self.subTest(backend=backend, flags=flags):
                result = self.invoke('video', 'camera-cuts-three-shot', '--backend', backend,
                                     *flags, '-o', 'never.mp4')
                self.assertEqual((result.returncode, result.stdout), (2, ''), result.stderr)
                self.assertEqual(set(self.cwd.iterdir()), {self.tools})

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_COLOR_PRIOR'), 'set a frozen baseline executable')
    def test_cpu_video_bytes_match_frozen_binary(self):
        prior = Path(os.environ['BLOODFORGE_TEST_VULKAN_COLOR_PRIOR']).resolve(strict=True)
        self.assertNotEqual(prior, BIN.resolve())
        for fixture, mode in (('camera-video-packed', '--color'), ('video-bevel-textured', '--color'),
                              ('camera-cuts-three-shot', '--color'), ('camera-cuts-three-shot', '--clay'),
                              ('camera-cuts-three-shot', '--layout')):
            with self.subTest(fixture=fixture, mode=mode):
                outputs = []
                trim = () if fixture == 'video-bevel-textured' else ('--end', '.75')
                for i, binary in enumerate((prior, BIN)):
                    name = f'control-{i}.mp4'
                    result = self.invoke('video', fixture, mode, *trim, '-o', name, binary=binary)
                    self.assertEqual((result.returncode, result.stdout), (0, name+'\n'), result.stderr)
                    path = self.cwd / name
                    outputs.append(path.read_bytes())
                    path.unlink()
                self.assertEqual(*outputs)

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_COLOR_PRIOR'), 'set a frozen baseline executable')
    @unittest.skipIf(EMBEDDED, 'legacy adjacent module ABI')
    def test_color_video_refuses_older_real_snapshot_and_clay_module(self):
        self.use_software_icd()
        module = 'bloodforge-vulkan-v1.so'
        prior = Path(os.environ['BLOODFORGE_TEST_VULKAN_COLOR_PRIOR']).resolve(strict=True)
        if not prior.with_name(module).is_file():
            self.skipTest('requires the pre-Color-video module beside the baseline executable')
        binary = self.cwd / 'bloodforge'
        shutil.copy2(BIN, binary)
        shutil.copy2(prior.with_name(module), self.cwd / module)
        result = self.invoke('video', 'camera-video-packed', '--color', '--backend', 'vulkan-software',
                             '--end', '.25', '--timings', '-o', 'never.mp4', binary=binary)
        self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
        self.assertIn('lacks the Color video session ABI', result.stderr)
        self.assertNotIn('encoder_start', result.stderr)
        self.assertEqual({p.name for p in self.cwd.iterdir()}, {'tools', binary.name, module})

    def test_software_trim_matches_saved_camera_motion_and_cuts(self):
        self.use_software_icd()
        self.capture_rgb()
        w, h = 160, 96
        base = ('--clay', '--backend', 'vulkan-software', '--width', str(w), '--height', str(h))
        args = (*base, '--time', '.5', '--end', '2.25')
        result = self.invoke('video', 'camera-cuts-three-shot', *args, '--timings', '-o', 'cuts.mp4')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, 'cuts.mp4\n')
        self.assertEqual(result.stderr.count('Vulkan software: llvmpipe'), 1, result.stderr)
        timings = [json.loads(line.split(': ', 1)[1]) for line in result.stderr.splitlines()
                   if line.startswith('bloodforge timing: ')]
        self.assertEqual([r['ok'] for r in timings if r['stage'] == 'vulkan_init'], [True])
        self.assertEqual([r['frame'] for r in timings if r['stage'] == 'vulkan_render' and r['ok']], list(range(7)))
        self.assertEqual([r['frame'] for r in timings if r['stage'] == 'encoder_write' and r['ok']], list(range(7)))
        frames = self.decode('cuts.mp4', w, h, 4, 7)
        capture = self.cwd / 'rgb.capture'
        trim = capture.read_bytes()
        stride = w*h*3
        self.assertEqual(len(trim), 7*stride)
        full = self.invoke('video', 'camera-cuts-three-shot', *base, '-o', 'full.mp4')
        self.assertEqual(full.returncode, 0, full.stderr)
        self.decode('full.mp4', w, h, 4, 11)
        full_rgb = capture.read_bytes()
        self.assertEqual(len(full_rgb), 11*stride)
        self.assertEqual(trim, full_rgb[2*stride:9*stride])
        oracle = json.loads((FIXTURES / 'camera-cuts-oracle.json').read_text())['samples']
        samples = [s for s in oracle if 23 <= s['frame'] <= 29]
        self.assertEqual(len(samples), len(frames))
        masks = []
        for i, (sample, rgb) in enumerate(zip(samples, frames)):
            # Blender's saved projection oracle is 128x96 and horizontal-fit.
            # Changing only the width preserves X and scales Y about the center.
            quads = [[(x, .5+(y-.5)*w/128) for x, y, _ in obj['corners']]
                     for obj in sample['landmarks']]
            expect = {p for p in range(w*h) if any(inside(q, (p%w+.5)/w, 1-(p//w+.5)/h) for q in quads)}
            actual = {p for p in range(w*h) if min(rgb[3*p:3*p+3]) > 85}
            self.assertGreater(len(expect & actual)/len(expect | actual), .94, sample['frame'])
            raw = trim[i*stride:(i+1)*stride]
            raw_mask = {p for p in range(w*h) if raw[3*p:3*p+3] != b'\x1c\x1f\x26'}
            for p in expect ^ raw_mask:
                x, y = p % w, p // w
                self.assertEqual({yy*w+xx in expect for yy in range(max(0, y-1), min(h, y+2))
                                  for xx in range(max(0, x-1), min(w, x+2))}, {False, True}, (i, x, y))
            masks.append(actual)
        self.assertGreaterEqual(len({frozenset(m) for m in masks}), 4)
        self.assertEqual({p.name for p in self.cwd.iterdir()}, {'tools', 'cuts.mp4', 'full.mp4', 'rgb.capture'})

    def test_preflight_matches_video_admission_before_loading_any_backend(self):
        self.check_preflight_matches_video('--clay')

    def test_color_preflight_matches_video_admission_before_loading_any_backend(self):
        self.check_preflight_matches_video('--color')

    def check_preflight_matches_video(self, mode):
        # An isolated copy has neither Vulkan ICD nor encoder. A scene refusal must win.
        binary = self.cwd / 'bloodforge'
        shutil.copyfile(BIN, binary)
        binary.chmod(0o700)
        missing = str(self.cwd / 'missing-icd.json')
        env = {'PATH': '/nonexistent', 'VK_ICD_FILENAMES': missing, 'VK_DRIVER_FILES': missing}
        unavailable = ('vkCreateInstance' if os.getenv('BLOODFORGE_TEST_VULKAN_LAYOUT') == 'embedded'
                       else 'optional Vulkan module unavailable')
        for backend in ('vulkan', 'vulkan-software'):
            args = (mode, '--backend', backend, '--time', '.5', '--width', '160', '--height', '96')
            src = 'camera-cuts-orthographic'
            preflight = self.invoke('preflight', src, *args, '--end', '2', binary=binary, env=env)
            self.assertEqual(preflight.returncode, 0, preflight.stderr)
            report = json.loads(preflight.stdout)
            self.assertEqual((report['schema_version'], report['mode'], report['backend'], report['admitted']),
                             (1, mode[2:], backend, True))
            self.assertEqual(report['clip'], dict(first_frame=23, last_frame=28, frames=6,
                                                  fps=4, width=160, height=96, cameras=2))
            preflight = self.invoke('preflight', src, *args, '--end', '2.25', binary=binary, env=env)
            self.assertEqual(preflight.returncode, 1, preflight.stderr)
            report = json.loads(preflight.stdout)
            self.assertFalse(report['admitted'])
            self.assertIn('requires a perspective camera', report['diagnostic'])
            self.assertEqual(report['context']['object'], 'Fixed tight')
            for end, diagnostic in (('2.25', report['diagnostic']), ('2', unavailable)):
                video = self.invoke('video', src, *args, '--end', end, '--timings', '-o', 'never.mp4',
                                    binary=binary, env=env)
                self.assertEqual(video.returncode, 1, video.stderr)
                self.assertIn(diagnostic, video.stderr)
                self.assertNotIn('encoder_start', video.stderr)
                self.assertEqual(video.stdout, '')
                self.assertEqual({p.name for p in self.cwd.iterdir()}, {'tools', 'bloodforge'})

    def test_software_clip_refuses_missing_encoder_or_incompatible_device(self):
        self.check_missing_encoder_or_incompatible_device('--clay')

    def test_color_software_clip_refuses_missing_encoder_or_incompatible_device(self):
        self.check_missing_encoder_or_incompatible_device('--color')

    def check_missing_encoder_or_incompatible_device(self, mode):
        self.use_software_icd()
        for backend, env, message in (
            ('vulkan', self.env, 'no eligible Vulkan hardware device'),
            ('vulkan-software', {**self.env, 'PATH': '/nonexistent'}, 'ffmpeg is required'),
            ('vulkan-software', {**self.env, 'VK_DRIVER_FILES': '/nonexistent',
                                'VK_ICD_FILENAMES': '/nonexistent'}, 'vkCreateInstance'),
        ):
            with self.subTest(message=message):
                result = self.invoke('video', 'camera-cuts-three-shot', mode, '--backend', backend,
                                     '--end', '.25', '-o', 'never.mp4', env=env)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(message, result.stderr)
                self.assertEqual(result.stdout, '')
                self.assertEqual({p.name for p in self.cwd.iterdir()}, {'tools'})

    @unittest.skipUnless(sys.platform == 'linux' and CC, 'requires Linux and a C compiler')
    @unittest.skipIf(os.getenv('BLOODFORGE_TEST_VULKAN_LAYOUT') == 'embedded', 'legacy module ABI')
    def test_video_requires_session_abi_even_if_still_draw_symbol_is_present(self):
        binary = self.cwd / 'bloodforge'
        shutil.copyfile(BIN, binary)
        binary.chmod(0o700)
        module = self.cwd / 'bloodforge-vulkan-v1.so'
        subprocess.run([CC, '-shared', '-fPIC', '-x', 'c', '-', '-o', module],
                       input='int bf_vulkan_draw_v1(void) { return 0; }', text=True, check=True)
        result = self.invoke('video', 'camera-cuts-three-shot', '--clay', '--backend', 'vulkan-software',
                             '--timings', '-o', 'never.mp4', binary=binary)
        self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
        self.assertIn('lacks the Clay video session ABI', result.stderr)
        self.assertNotIn('encoder_start', result.stderr)
        self.assertEqual({p.name for p in self.cwd.iterdir()}, {'tools', binary.name, module.name})

    def test_software_clip_cleans_up_on_broken_encoder_and_never_clobbers(self):
        self.check_encoder_rollback('--clay')

    def test_color_software_clip_cleans_up_on_broken_encoder_and_never_clobbers(self):
        self.check_encoder_rollback('--color')

    def test_layout_software_clip_cleans_up_on_broken_encoder_and_never_clobbers(self):
        self.check_encoder_rollback('--layout')

    def check_encoder_rollback(self, mode):
        self.use_software_icd()
        args = (mode, '--backend', 'vulkan-software', '--end', '.25')
        src = 'camera-cuts-three-shot'
        output = self.cwd / 'never.mp4'
        for dangling in (False, True):
            if dangling:
                output.symlink_to('absent')
            else:
                output.write_bytes(b'preserve this')
            video = self.invoke('video', src, *args, '-o', output)
            self.assertEqual(video.returncode, 1, video.stderr)
            self.assertEqual(video.stdout, '')
            if dangling:
                self.assertEqual(output.readlink(), Path('absent'))
                self.assertFalse((self.cwd / 'absent').exists())
            else:
                self.assertEqual(output.read_bytes(), b'preserve this')
            output.unlink()
            self.assertEqual({p.name for p in self.cwd.iterdir()}, {'tools'})
        encoder = self.tools / 'ffmpeg'
        encoder.unlink()
        # Consume RGB and leave partial bytes at the real staging pathname, then fail.
        encoder.write_text('#!/bin/sh\nfor last do :; done\n/bin/cat >/dev/null\n'
                           'printf incomplete > "${last#file:}"\nexit 7\n')
        encoder.chmod(0o700)
        video = self.invoke('video', src, *args, '--timings', '-o', output)
        self.assertEqual(video.returncode, 1, video.stderr)
        self.assertEqual(video.stdout, '')
        self.assertIn('ffmpeg could not encode H.264 MP4', video.stderr)
        self.assertIn('"stage":"encoder_write"', video.stderr)
        self.assertEqual({p.name for p in self.cwd.iterdir()}, {'tools'})

    @unittest.skipUnless(sys.platform == 'linux' and CC, 'requires Linux and a C compiler')
    def test_second_submission_wait_failure_only_tears_down_when_safe(self):
        self.check_second_submission_wait_failure('--clay', 'camera-cuts-three-shot', 'unknown')

    @unittest.skipUnless(sys.platform == 'linux' and CC, 'requires Linux and a C compiler')
    def test_color_second_submission_quarantines_real_pending_draw_and_atlas(self):
        self.check_second_submission_wait_failure('--color', 'camera-video-packed', 'pending')

    @unittest.skipUnless(sys.platform == 'linux' and CC, 'requires Linux and a C compiler')
    def test_layout_second_submission_quarantines_real_pending_clay_draw(self):
        self.check_second_submission_wait_failure('--layout', 'camera-cuts-three-shot', 'pending')

    def check_second_submission_wait_failure(self, color_flag, scene, unknown_mode):
        self.use_software_icd()
        sdk = shlex.split(os.environ.get('VULKAN_CPPFLAGS', ''))
        headers = subprocess.run([CC, *sdk, '-E', '-x', 'c', '-'], input='#include <vulkan/vulkan.h>\n',
                                 text=True, capture_output=True)
        if headers.returncode:
            self.skipTest('Vulkan headers unavailable; set VULKAN_CPPFLAGS for the test SDK')
        flags, fault_env = wait_shim_flags(self)
        shim = self.cwd / ('libvulkan.so.1' if EMBEDDED else 'vulkan-wait-inject.so')
        subprocess.run([CC, *sdk, *flags, '-Werror', '-Wall', '-Wextra', '-shared', '-fPIC',
                        Path(__file__).with_name('vulkan_wait_inject.c'), '-ldl', '-o', shim], check=True)
        faults = [(unknown_mode, -1, 2), ('lost', -4, 1), ('recover', -1, 2)]
        if unknown_mode == 'pending':
            faults.append(('pending-timeout', -1, 2))
        for mode, error, attempts in faults:
            with self.subTest(mode=mode):
                env = {**self.env, **fault_env, 'LD_PRELOAD': str(shim), 'BF_TEST_VULKAN_WAIT_MODE': mode}
                result = self.invoke('video', scene, color_flag, '--backend',
                                     'vulkan-software', '--width', '160', '--height', '96', '--end', '.75',
                                     '--timings', '-o', 'never.mp4', env=env)
                self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
                self.assertIn('Vulkan software: llvmpipe', result.stderr)
                submits = [line for line in result.stderr.splitlines() if line.startswith('wait inject: submit')]
                self.assertEqual(len(submits), 2, result.stderr)
                for i, line in enumerate(submits, 1):
                    self.assertRegex(line, rf'^wait inject: submit {i} \([1-9][0-9]* nonempty draws\)$')
                self.assertIn(f'wait inject: wait 1 => {error}\n', result.stderr)
                self.assertIn(f'returned VkResult {error}', result.stderr)
                timings = [json.loads(line.split(': ', 1)[1]) for line in result.stderr.splitlines()
                           if line.startswith('bloodforge timing: ')]
                self.assertEqual([(r['frame'], r['ok']) for r in timings if r['stage'] == 'vulkan_render'],
                                 [(0, True), (1, False)])
                self.assertEqual([(r['frame'], r['ok']) for r in timings if r['stage'] == 'encoder_write'],
                                 [(0, True)])
                self.assertEqual(set(self.cwd.iterdir()), {self.tools, shim}, result.stderr)
                self.assertNotIn('wait inject: EARLY', result.stderr)
                retries = [line for line in result.stderr.splitlines()
                           if line.startswith('wait inject: recovery fence timeout ')]
                self.assertEqual(len(retries), attempts - 1, result.stderr)
                if retries:
                    self.assertTrue(0 < int(retries[0].split()[-2]) <= 1_000_000_000, retries)
                if color_flag == '--color':
                    self.assertEqual(result.stderr.count('wait inject: descriptor sets updated'), 1, result.stderr)
                    self.assertEqual(result.stderr.count('wait inject: descriptor sets bound'), 2, result.stderr)
                if mode in (unknown_mode, 'pending-timeout'):
                    status = 2 if mode == 'pending-timeout' else -2
                    receipt = 'real recovery wait' if status == 2 else 'wait'
                    self.assertIn(f'wait inject: {receipt} 2 => {status}\n', result.stderr)
                    pipeline = 'Color' if color_flag == '--color' else 'Clay'
                    self.assertIn(f'recovery returned VkResult {status}, {pipeline} session quarantined',
                                  result.stderr)
                    self.assertIn('pending at process exit, module resident=1', result.stderr)
                    self.assertIn('immediate exit status=1', result.stderr)
                    self.assertNotIn('wait inject: destroy device', result.stderr)
                    if mode.startswith('pending'):
                        for i in (1, 2):
                            detail = 'fence VK_NOT_READY' if EMBEDDED else 'real fence not ready'
                            self.assertIn(f'wait inject: {detail} before wait {i}', result.stderr)
                else:
                    self.assertIn(f'wait inject: destroy device after {attempts} wait attempts', result.stderr)
                    self.assertNotIn('pending at process exit', result.stderr)

    def test_software_clip_uses_cpu_scanline_charge_when_bbox_exceeds_clip_budget(self):
        self.check_software_clip_uses_cpu_scanline_charge('--clay')

    def test_color_software_clip_uses_cpu_scanline_charge_without_cpu_shading(self):
        self.check_software_clip_uses_cpu_scanline_charge('--color')

    def check_software_clip_uses_cpu_scanline_charge(self, mode):
        self.use_software_icd()
        w, h = 4096, 3072
        args = (mode, '--width', str(w), '--height', str(h), '--end', '.5', '--timings')
        work = []
        for name, backend in (('cpu.mp4', ()), ('vulkan.mp4', ('--backend', 'vulkan-software'))):
            result = self.invoke('video', 'camera-video-backdrop', *args, *backend, '-o', name)
            self.assertEqual(result.returncode, 0, result.stderr)
            rows = [json.loads(line.split(': ', 1)[1]) for line in result.stderr.splitlines()
                    if line.startswith('bloodforge raster: ')]
            self.assertEqual([(r['frame'], r['complete']) for r in rows], [(0, True), (1, True)])
            self.assertGreater(sum(r['bbox_pixels'] for r in rows), 150_000_000)
            self.assertLess(sum(r['candidate_work'] for r in rows), 150_000_000)
            work.append([r['candidate_work'] for r in rows])
            if backend:
                self.assertIn('Vulkan software: llvmpipe', result.stderr)
                self.assertTrue(all(r['covered'] == r['depth_writes'] == 0 for r in rows))
        self.assertEqual(*work)
        self.decode('vulkan.mp4', w, h, 4, 2)

    def test_software_clip_aborts_after_completed_encoder_writes_on_cumulative_work_limit(self):
        self.check_cumulative_work_rollback('--clay')

    def test_color_software_clip_aborts_after_completed_encoder_writes_on_cumulative_work_limit(self):
        self.check_cumulative_work_rollback('--color')

    def test_layout_software_clip_aborts_after_completed_encoder_writes_on_cumulative_work_limit(self):
        self.check_cumulative_work_rollback('--layout')

    def check_cumulative_work_rollback(self, mode):
        self.use_software_icd()
        result = self.invoke('video', 'camera-video-backdrop', mode, '--backend', 'vulkan-software',
                             '--width', '4096', '--height', '3072', '--timings', '-o', 'never.mp4')
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, '')
        pipeline = 'Color' if mode == '--color' else 'Clay'
        self.assertIn(f'Vulkan {pipeline} video raster work limit exceeded', result.stderr)
        rows = [json.loads(line.split(': ', 1)[1]) for line in result.stderr.splitlines()
                if line.startswith('bloodforge timing: ')]
        self.assertEqual([r['frame'] for r in rows if r['stage'] == 'encoder_write' and r['ok']], [0, 1, 2])
        self.assertEqual((rows[-1]['stage'], rows[-1]['frame'], rows[-1]['ok']), ('vulkan_render', 3, False))
        work = [json.loads(line.split(': ', 1)[1]) for line in result.stderr.splitlines()
                if line.startswith('bloodforge raster: ')]
        self.assertEqual([(r['frame'], r['complete']) for r in work],
                         [(0, True), (1, True), (2, True), (3, False)])
        self.assertLessEqual(sum(r['candidate_work'] for r in work[:-1]), 150_000_000)
        self.assertGreater(sum(r['candidate_work'] for r in work), 150_000_000)
        self.assertEqual({p.name for p in self.cwd.iterdir()}, {'tools'})

    def author(self, executable, script, *args):
        folder = self.cwd / 'author'
        folder.mkdir()
        env = {k: v for k, v in os.environ.items() if not k.startswith('BLENDER_USER_')}
        env.update(HOME=str(folder), LC_ALL='C', **{
            f'XDG_{key}_HOME': str(folder / key.lower()) for key in ('CONFIG', 'CACHE', 'DATA')})
        run(executable, '-b', '--factory-startup', '--disable-autoexec', '--threads', '2',
            '--python-exit-code', '71', '-P', FIXTURES / script, '--', folder, *args, env=env)
        return folder

    @unittest.skipUnless(os.getenv('BLENDER52_LTS'), 'set BLENDER52_LTS to Blender 5.2.6')
    def test_software_raw_and_zstd_preserve_moving_mesh_depth_winners_across_trimmed_cut(self):
        self.check_moving_mesh_depth_winners('--clay')

    @unittest.skipUnless(os.getenv('BLENDER52_LTS'), 'set BLENDER52_LTS to Blender 5.2.6')
    def test_color_software_raw_and_zstd_preserve_moving_mesh_depth_winners_across_trimmed_cut(self):
        self.check_moving_mesh_depth_winners('--color')

    def check_moving_mesh_depth_winners(self, mode):
        self.use_software_icd()
        self.capture_rgb()
        folder = self.author(os.environ['BLENDER52_LTS'], 'author_blender52_moving_passes.py')
        oracle = json.loads((folder / 'moving-passes-oracle.json').read_text())
        captures = []
        w, h, fps = 160, 96, 24
        for name in ('cut-raw.blend', 'cut-zstd.blend'):
            source = folder / name
            before = source.read_bytes()
            output = name + '.mp4'
            args = (mode, '--backend', 'vulkan-software', '--time', str(1/fps), '--end', str(5/fps))
            result = self.invoke('video', source, *args, '-o', output)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(source.read_bytes(), before)
            decoded = self.decode(output, w, h, fps, 4)
            rgb = (self.cwd / 'rgb.capture').read_bytes()
            self.assertEqual(len(rgb), w*h*3*4)
            captures.append(rgb)
            samples = oracle[name]['frames'][1:5]
            self.assertEqual([(s['frame'], s['camera']) for s in samples], [(12, 'A'), (13, 'A'), (14, 'B'), (15, 'B')])
            counts = Counter()
            for i, sample in enumerate(samples):
                swatches = {'background': (28, 31, 38)}
                for tri in sample['triangles']:
                    if mode == '--color':
                        swatches[tri['name']] = {'Mover': (255, 0, 0), 'Stationary': (255, 255, 255)}[tri['name']]
                    else:
                        a, b, c = tri['points']
                        n = cross([v-u for u, v in zip(a, b)], [v-u for u, v in zip(a, c)])
                        light = dot(n, (-.334, .459, .835)) / math.hypot(*n)
                        swatches[tri['name']] = (int(105 + 125*min(1, max(0, light))),)*3
                for p, label in interior_labels(w, h, winner_labels(w, h, sample), 4):
                    pixel = decoded[i][3*p:3*p+3]
                    self.assertEqual(min(swatches, key=lambda k: math.dist(pixel, swatches[k])), label,
                                     (name, sample['frame'], p, list(pixel)))
                    # The exact background and each distinct winning swatch also
                    # have to survive at the raw encoder boundary, without a codec halo.
                    start = 3*(i*w*h+p)
                    self.assertEqual(tuple(rgb[start:start+3]), swatches[label], (name, label, p))
                    counts[label] += 1
            self.assertTrue(all(counts[k] > 100 for k in swatches), counts)
        self.assertEqual(*captures)
        options = (mode, '--backend', 'vulkan-software')
        before = set(self.cwd.iterdir())
        refused = folder / 'unsupported.blend'
        preflight = self.invoke('preflight', refused, *options)
        self.assertEqual(preflight.returncode, 1, preflight.stderr)
        report = json.loads(preflight.stdout)
        self.assertIn('supports only location keys', report['diagnostic'])
        result = self.invoke('video', refused, *options, '--timings', '-o', 'rejected.mp4')
        self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
        self.assertIn(report['diagnostic'], result.stderr)
        self.assertNotIn('vulkan_init', result.stderr)
        self.assertEqual(set(self.cwd.iterdir()), before)

    @unittest.skipUnless(os.getenv('BLENDER45_LTS'), 'set BLENDER45_LTS to Blender 4.5.18')
    def test_software_blender45_sampled_mesh_and_cut(self):
        self.check_blender45_sampled_mesh_and_cut('--clay')

    @unittest.skipUnless(os.getenv('BLENDER45_LTS'), 'set BLENDER45_LTS to Blender 4.5.18')
    def test_color_software_blender45_sampled_mesh_and_cut(self):
        self.check_blender45_sampled_mesh_and_cut('--color')

    def check_blender45_sampled_mesh_and_cut(self, mode):
        self.use_software_icd()
        folder = self.author(os.environ['BLENDER45_LTS'], 'author_blender_lts.py', '4.5.18')
        oracle = json.loads((folder / 'oracle.json').read_text())['samples']
        clips = []
        w, h, fps = 160, 96, 24
        for encoding in ('raw', 'zstd'):
            name = f'motion-{encoding}.blend'
            output = name + '.mp4'
            result = self.invoke('video', folder / name, mode, '--backend', 'vulkan-software',
                                 '--width', str(w), '--height', str(h), '--time', str(1/fps), '-o', output)
            self.assertEqual(result.returncode, 0, result.stderr)
            samples = oracle[name][1:]
            self.assertEqual([s['camera'] for s in samples], ['Camera A']*2 + ['Camera B']*3)
            frames = self.decode(output, w, h, fps, 5)
            for rgb, sample in zip(frames, samples):
                pixels = self.foreground(rgb, mode)
                self.assertGreater(len(pixels), 150)
                x, y = zip(*[(p%w+.5, p//w+.5) for p in pixels])
                for got, want in zip((min(x), min(y), max(x), max(y)), sample['bounds']):
                    self.assertAlmostEqual(got, want, delta=2, msg=str(sample))
            clips.append(frames)
        self.assertEqual(*clips)

    @unittest.skipUnless(os.getenv('BLENDER53'), 'set BLENDER53 to a Blender 5.3 executable')
    def test_software_blender53_parented_motion_and_cut(self):
        self.check_blender53_parented_motion_and_cut('--clay')

    @unittest.skipUnless(os.getenv('BLENDER53'), 'set BLENDER53 to a Blender 5.3 executable')
    def test_color_software_blender53_parented_motion_and_cut(self):
        self.check_blender53_parented_motion_and_cut('--color')

    def check_blender53_parented_motion_and_cut(self, mode):
        self.use_software_icd()
        folder = self.author(os.environ['BLENDER53'], 'author_motion53.py')
        clips = []
        w, h, fps = 320, 180, 24
        for name in ('motion', 'motion-z'):
            output = name + '.mp4'
            result = self.invoke('video', folder / (name + '.blend'), mode, '--backend', 'vulkan-software',
                                 '--time', str(1/fps), '-o', output)
            self.assertEqual(result.returncode, 0, result.stderr)
            samples = json.loads((folder / (name + '.json')).read_text())[1:]
            frames = self.decode(output, w, h, fps, 4)
            self.assertEqual(len(samples), len(frames))
            for rgb, (x, y) in zip(frames, samples):
                pixels = self.foreground(rgb, mode)
                self.assertGreater(len(pixels), 150)
                self.assertAlmostEqual(sum(p%w+.5 for p in pixels)/len(pixels), x, delta=1.5)
                self.assertAlmostEqual(sum(p//w+.5 for p in pixels)/len(pixels), y, delta=1.5)
            clips.append(frames)
        self.assertEqual(*clips)

    def foreground(self, rgb, mode):
        if mode == '--color':
            return [p for p, r in enumerate(rgb[::3]) if r > 170 and max(rgb[3*p+1:3*p+3]) < 70]
        return [p for p in range(len(rgb)//3) if min(rgb[3*p:3*p+3]) > 85]

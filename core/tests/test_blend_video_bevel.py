"""Native video against an independent reopened rounded-fold depth oracle."""
import json
import os
import subprocess
import unittest

import test_blend_video
from test_blend_video import FFMPEG, FFPROBE, FIXTURES


class StaticBevelVideoTests(unittest.TestCase):
    setUp = test_blend_video.BlendVideoTests.setUp
    run_video = test_blend_video.BlendVideoTests.run_video

    def decode_frames(self, w, h, fps):
        probe = json.loads(subprocess.check_output([FFPROBE, '-v', 'error', '-select_streams', 'v:0',
                                                    '-show_frames', '-show_entries',
                                                    'stream=codec_name,width,height:frame=best_effort_timestamp_time',
                                                    '-of', 'json', self.output]))
        self.assertEqual(probe['streams'], [dict(codec_name='h264', width=w, height=h)])
        self.assertEqual([float(f['best_effort_timestamp_time']) for f in probe['frames']], [0, 1/fps])
        raw = subprocess.check_output([FFMPEG, '-v', 'error', '-threads', '1', '-i', self.output,
                                      '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])
        stride = 3*w*h
        self.assertEqual(len(raw), 2*stride)
        return (raw[:stride], raw[stride:])

    def check_mode(self, mode, *flags):
        oracle = json.loads((FIXTURES / 'video-bevel-oracle.json').read_text())
        w, h = oracle['width'], oracle['height']
        r = self.run_video('three', '--timings', *flags, '--width', str(w), '--height', str(h), prefix='video-bevel', mode=mode)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('Weighted Normal not evaluated', r.stderr)
        for raw in self.decode_frames(w, h, 4):
            for name, points in oracle['witnesses'].items():
                for x,y,shade,rgb in points:
                    j = 3*(y*w+x)
                    pixel = raw[j:j+3]
                    if mode == '--clay':
                        self.assertLessEqual(max(abs(c-shade) for c in pixel), 14, (name,x,y,list(pixel),shade))
                    elif mode == '--color':
                        self.assertLessEqual(max(abs(c-r) for c,r in zip(pixel,rgb)), 17, (name,x,y,list(pixel),rgb))
                    else:
                        high = [c for c,r in zip(pixel,rgb) if r > 200]
                        low = [c for c,r in zip(pixel,rgb) if r < 100]
                        self.assertGreater(min(high)-max(low), 25, (name,x,y,list(pixel),rgb))
        return r

    def check_packed_png_on_generated_strips(self, mode, *flags):
        oracle = json.loads((FIXTURES / 'video-bevel-textured-oracle.json').read_text())
        w, h = oracle['width'], oracle['height']
        self.assertGreater(oracle['evaluated_corners'], oracle['source_corners'])
        r = self.run_video('textured', '--timings', *flags, prefix='video-bevel', mode=mode)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), str(self.output))
        self.assertEqual(list(self.cwd.glob('.bloodforge-preview*')), [])
        for i, raw in enumerate(self.decode_frames(w, h, oracle['fps'])):
            for name, band in oracle['bands'].items():
                rgb = band['rgb']
                strongest = rgb.index(max(rgb))
                for x, y in band['pixels']:
                    j = 3*(y*w+x)
                    pixel = raw[j:j+3]
                    witness = (i, name, x, y, list(pixel), rgb)
                    if mode == '--color':
                        self.assertLessEqual(max(abs(c-r) for c,r in zip(pixel, rgb)), 14, witness)
                    else:
                        # The fixed preview light changes intensity. The two
                        # opposing hue witnesses cannot both match the saved
                        # constant material, zero UV, or an inverted V axis.
                        self.assertGreater(pixel[strongest] - max(c for k,c in enumerate(pixel)
                                                                  if k != strongest), 55, witness)
        return r

    @unittest.skipUnless(FFMPEG and FFPROBE, 'requires independent MP4 encoding and decoding tools')
    def test_packed_png_on_generated_bevel_strips_cpu(self):
        self.check_packed_png_on_generated_strips('--color')

    @unittest.skipUnless(os.environ.get('BLOODFORGE_TEST_EGL') == '1' and FFMPEG and FFPROBE, 'opt in to software EGL')
    def test_packed_png_on_generated_bevel_strips_software_egl(self):
        r = self.check_packed_png_on_generated_strips('--lit-color', '--backend', 'egl-software')
        self.assertIn('EGL software', r.stderr)

    @unittest.skipUnless(os.environ.get('BLOODFORGE_TEST_STRICT_EGL') == '1' and FFMPEG and FFPROBE, 'opt in to native EGL')
    def test_packed_png_on_generated_bevel_strips_strict_egl(self):
        r = self.check_packed_png_on_generated_strips('--lit-color', '--backend', 'egl')
        self.assertIn('EGL hardware', r.stderr)
        self.assertIn('/dev/dri/renderD', r.stderr)

    @unittest.skipUnless(FFMPEG and FFPROBE, 'requires independent MP4 encoding and decoding tools')
    def test_roundover_changes_clay_and_color_depth_winner(self):
        for mode in ('--clay', '--color'):
            with self.subTest(mode=mode):
                self.check_mode(mode)
                self.output.unlink()

    @unittest.skipUnless(os.environ.get('BLOODFORGE_TEST_EGL') == '1' and FFMPEG and FFPROBE, 'opt in to software EGL')
    def test_roundover_changes_software_egl_depth_winner(self):
        r = self.check_mode('--lit-color', '--backend', 'egl-software')
        self.assertIn('EGL software', r.stderr)

    @unittest.skipUnless(os.environ.get('BLOODFORGE_TEST_STRICT_EGL') == '1' and FFMPEG and FFPROBE, 'opt in to native EGL')
    def test_roundover_changes_strict_egl_depth_winner(self):
        r = self.check_mode('--lit-color', '--backend', 'egl')
        self.assertIn('EGL hardware', r.stderr)
        self.assertIn('/dev/dri/renderD', r.stderr)

    def test_different_bevel_profile_fails_before_backend_or_encoder(self):
        r = self.run_video('unsupported', '--timings', '--backend', 'egl', prefix='video-bevel', mode='--lit-color')
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn('unsupported Bevel configuration', r.stderr)
        self.assertNotIn('"stage":"egl_init"', r.stderr)
        self.assertNotIn('"stage":"encoder_start"', r.stderr)
        self.assertFalse(self.output.exists())

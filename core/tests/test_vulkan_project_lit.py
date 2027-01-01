"""Native Stage Vulkan lit video with an analytic world-space shadow oracle."""
from copy import deepcopy
from fractions import Fraction
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest

from test_blend_video import BIN, FFMPEG, FFPROBE
from test_vulkan_project_video import W, H, FPS, STRIDE, records


@unittest.skipUnless(FFMPEG and FFPROBE, 'requires FFmpeg and FFprobe')
class VulkanProjectLitTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.tools = self.root / 'tools'
        self.tools.mkdir()
        self.env = {'PATH': str(self.tools), 'MESA_SHADER_CACHE_DISABLE': 'true'}
        self.scene = self.root / 'lit.bfs.json'
        # Draw the closer caster before the receiver. Geometry has its own local
        # transforms; the receiver also has a Stage parent.
        (self.root / 'lit.bf').write_text('box Cast .7 .8 .4\nmove Cast -.55 .5 -3.5\n'
                                         'box Wall 6 3 .4\nmove Wall 0 0 -5\n')
        self.project = dict(version=1, geometry='lit.bf', fps=FPS, duration=1,
                            nodes=[dict(name='A', camera=dict(yfov_degrees=60)),
                                   dict(name='B', camera=dict(yfov_degrees=60), translation=[-.9, 0, 0]),
                                   dict(name='Rig', translation=[0, 0, -.2]),
                                   dict(name='Wall', parent='Rig', material='Gray'),
                                   dict(name='SunRig', look_at=[-.6, 0, -.8]),
                                   dict(name='Sun', parent='SunRig', light=dict(type='directional',
                                                                             color=[1, .5, .25], intensity=.65))],
                            materials=dict(Gray=dict(base_color=[.45, .45, .45, 1])),
                            tracks=[dict(node='A', path='translation', interpolation='LINEAR',
                                         times=[0, 1], values=[[0, 0, 0], [.8, 0, 0]])],
                            shots=[dict(id='first', camera='A', start=0, end=4),
                                   dict(id='second', camera='B', start=4, end=8)])

    def use_software(self):
        icd = os.getenv('BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD')
        if not icd:
            self.skipTest('set BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD to the llvmpipe ICD')
        self.env.update(VK_DRIVER_FILES=icd, VK_ICD_FILENAMES=icd)

    def run_video(self, *flags, output='never.mp4', backend='vulkan-software', binary=BIN):
        self.scene.write_text(json.dumps(self.project))
        return subprocess.run([binary, 'stage', 'video', self.scene, '--width', str(W), '--height', str(H),
                               '--lit-color', '--backend', backend, '--timings', *flags, '-o', output],
                              cwd=self.root, env=self.env, text=True, capture_output=True, timeout=60)

    def capture_rgb(self):
        tee = shutil.which('tee')
        if not tee:
            self.skipTest('requires tee to capture real FFmpeg input')
        encoder = self.tools / 'ffmpeg'
        encoder.write_text(f'#!/bin/sh\n{shlex.quote(tee)} rgb.capture | {shlex.quote(FFMPEG)} "$@"\n')
        encoder.chmod(0o700)

    def render(self, output, cameras, *flags):
        result = self.run_video(*flags, output=output)
        self.assertEqual((result.returncode, result.stdout), (0, output + '\n'), result.stderr)
        self.assertEqual(result.stderr.count('Vulkan software: llvmpipe'), 1, result.stderr)
        self.assertIn('one static project directional light with world-space shadows', result.stderr)
        self.assertNotIn('bloodforge raster:', result.stderr)
        timing = records(result, 'timing')
        self.assertFalse([r for r in timing if r['stage'] in ('raster', 'egl_init', 'egl_render')])
        for stage in ('vulkan_render', 'encoder_write'):
            self.assertEqual([(r['frame'], r['ok']) for r in timing if r['stage'] == stage],
                             list(enumerate([True] * len(cameras))))
        report = json.loads(subprocess.check_output([
            FFPROBE, '-v', 'error', '-show_streams', '-show_frames', '-of', 'json', self.root / output]))
        stream, = report['streams']
        self.assertEqual((stream['codec_name'], stream['pix_fmt'], stream['width'], stream['height'],
                          Fraction(stream['avg_frame_rate'])), ('h264', 'yuv420p', W, H, FPS))
        self.assertEqual([f.get('pts', f.get('pkt_pts')) * Fraction(stream['time_base']) for f in report['frames']],
                         [Fraction(i, FPS) for i in range(len(cameras))])
        rgb = (self.root / 'rgb.capture').read_bytes()
        decoded = subprocess.check_output([FFMPEG, '-v', 'error', '-threads', '1', '-i', self.root / output,
                                           '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])
        self.assertEqual(len(rgb), STRIDE * len(cameras))
        self.assertEqual(len(decoded), len(rgb))
        for i, x in enumerate(cameras):
            self.check_light(rgb[i*STRIDE:(i+1)*STRIDE], decoded[i*STRIDE:(i+1)*STRIDE], x)
        self.assertFalse(list(self.root.glob('*bloodforge-preview*')))
        return [rgb[i:i+STRIDE] for i in range(0, len(rgb), STRIDE)]

    def check_light(self, raw, decoded, cam_x):
        # At the wall front (z=-5), each camera ray has a closed-form world
        # intersection. Intersect both the camera ray and the analytic light ray
        # against the *interior* slice of the box to keep edges out of the oracle.
        tan_half = 3 ** -.5
        intensity = self.project['nodes'][5]['light']['intensity']
        counts = [0, 0]
        for y in range(H):
            wy = 5 * (H / 2 - y - .5) * tan_half / (H / 2)
            if abs(wy - .5) >= .23:
                continue
            for x in range(W):
                wx = cam_x + 5 * (x + .5 - W / 2) * tan_half / (H / 2)
                if abs(wx) > 2.65:
                    continue
                eye_x = cam_x + (wx - cam_x) * 3.5 / 5
                if abs(eye_x + .55) < .53:
                    continue
                # Light goes (+.6, 0, +.8); the caster occupies z=-3.7..-3.3.
                light_x = wx + .75 * 1.5
                shadow = abs(light_x + .55) < .19
                if not shadow and abs(light_x + .55) < .57:
                    continue
                counts[shadow] += 1
                p = 3 * (y * W + x)
                for channel, color in enumerate((1, .5, .25)):
                    linear = .45 * (.39 + (0 if shadow else .8 * color * intensity))
                    expect = round(255 * (1.055 * linear ** (1/2.4) - .055))
                    self.assertAlmostEqual(raw[p+channel], expect, delta=2, msg=(cam_x, x, y, shadow, channel))
                    self.assertAlmostEqual(decoded[p+channel], expect, delta=12, msg=(cam_x, x, y, shadow, channel))
        self.assertGreater(counts[0], 50)
        self.assertGreater(counts[1], 8)

    def test_software_lit_shadow_motion_and_exact_encoder_clock(self):
        self.use_software()
        self.capture_rgb()
        cameras = [.1*i for i in range(4)] + [-.9] * 4
        full = self.render('full.mp4', cameras, '--shots')
        cut = self.render('cut.mp4', cameras[2:6], '--shots', '--time', '.25', '--end', '.75')
        self.assertEqual(cut, full[2:6])
        self.assertEqual(len(set(cut)), 3)
        named = self.render('named.mp4', [.05, .15], '--camera', 'A', '--time', '.0625', '--end', '.3125')
        self.assertNotEqual(named[0], full[0])
        self.project['nodes'][5]['light']['intensity'] = 0
        ambient = self.render('ambient.mp4', cameras[2:3], '--shots', '--time', '.25', '--end', '.375')
        self.assertNotEqual(ambient[0], cut[0])

    def test_ineligible_projects_refuse_before_device_or_encoder(self):
        original = deepcopy(self.project)
        for change, reason in (
            ('point', 'one static directional light'), ('extra', 'one static directional light'),
            ('missing', 'one static directional light'), ('sun_parent', 'static directional light'),
            ('intensity', 'static directional light'), ('mesh_parent', 'static meshes'),
            ('texture', 'does not support textures'), ('alpha', 'opaque solid materials'),
            ('cache', '--shot-cache requires'),
        ):
            with self.subTest(change=change):
                self.project = deepcopy(original)
                flags = ('--shots',)
                if change == 'point':
                    self.project['nodes'][5]['light']['type'] = 'point'
                elif change == 'extra':
                    self.project['nodes'].append(dict(name='Other', light=dict(type='directional')))
                elif change == 'missing':
                    self.project['nodes'].pop()
                elif change in ('sun_parent', 'intensity', 'mesh_parent'):
                    node = dict(sun_parent='SunRig', intensity='Sun', mesh_parent='Rig')[change]
                    path, values = ('light.intensity', [1, 2]) if change == 'intensity' else ('translation', [[0, 0, 0], [1, 0, 0]])
                    self.project['tracks'].append(dict(node=node, path=path, frames=[0, 7], values=values))
                elif change == 'texture':
                    # Unsupported even if the referenced asset is not present.
                    self.project['textures'] = dict(Image='unopened.png')
                    self.project['materials']['Gray']['texture'] = 'Image'
                    self.project['nodes'][3]['uv_axes'] = 'xy'
                elif change == 'alpha':
                    self.project['materials']['Gray']['base_color'][3] = .5
                else:
                    flags += ('--shot-cache', 'cache')
                self.scene.touch()
                initial = set(self.root.iterdir())
                result = self.run_video(*flags)
                self.assertEqual((result.returncode, result.stdout), (2 if change == 'cache' else 1, ''), result.stderr)
                self.assertIn(reason, result.stderr)
                self.assertNotIn('vulkan_init', result.stderr)
                self.assertNotIn('encoder_start', result.stderr)
                self.assertEqual(set(self.root.iterdir()), initial)

    def test_explicit_selection_and_pending_output_cleanup(self):
        self.use_software()
        self.scene.touch()
        initial = set(self.root.iterdir())
        for backend, reason in (('vulkan', 'no eligible Vulkan hardware device'),
                                ('vulkan-software', 'ffmpeg is required')):
            result = self.run_video('--shots', '--end', '.125', backend=backend)
            self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
            self.assertIn(reason, result.stderr)
            self.assertEqual(set(self.root.iterdir()), initial)
        (self.tools / 'ffmpeg').symlink_to(FFMPEG)
        # The second camera fails only after two selected A frames reached FFmpeg.
        self.project['tracks'].append(dict(node='B', path='look_at', interpolation='STEP',
                                            frames=[0, 4], values=[[-.9, 0, -1], [-.9, 0, 0]]))
        result = self.run_video('--shots', '--time', '.25', '--end', '.75')
        self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
        self.assertIn('cannot normalize a zero or non-finite vector', result.stderr)
        timing = records(result, 'timing')
        self.assertEqual([r['frame'] for r in timing if r['stage'] == 'encoder_write' and r['ok']], [0, 1])
        self.assertEqual((timing[-1]['stage'], timing[-1]['frame'], timing[-1]['ok']), ('vulkan_render', 2, False))
        self.assertEqual(set(self.root.iterdir()), initial)

    def test_pending_vulkan_shadow_and_camera_submission_leave_no_artifact(self):
        self.use_software()
        cc = shutil.which('cc')
        sdk = shlex.split(os.getenv('VULKAN_CPPFLAGS', ''))
        if not cc or subprocess.run([cc, *sdk, '-E', '-x', 'c', '-'], input='#include <vulkan/vulkan.h>\n',
                                    text=True, capture_output=True).returncode:
            self.skipTest('requires a C compiler and Vulkan headers (VULKAN_CPPFLAGS)')
        shim = self.root / 'wait.so'
        subprocess.run([cc, *sdk, '-Wall', '-Wextra', '-Werror', '-shared', '-fPIC',
                        Path(__file__).with_name('vulkan_wait_inject.c'), '-ldl', '-o', shim], check=True)
        self.scene.touch()
        (self.tools / 'ffmpeg').symlink_to(FFMPEG)
        initial = set(self.root.iterdir())
        self.env.update(LD_PRELOAD=str(shim), BF_TEST_VULKAN_WAIT_MODE='pending')
        for shadow in (True, False):
            with self.subTest(shadow=shadow):
                if shadow:
                    self.env['BF_TEST_VULKAN_WAIT_FIRST'] = '1'
                else:
                    del self.env['BF_TEST_VULKAN_WAIT_FIRST']
                result = self.run_video('--shots', '--end', '.25')
                self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
                self.assertIn('wait inject: submit 1 (1 nonempty draws)', result.stderr)
                self.assertEqual('wait inject: submit 2 (1 nonempty draws)' in result.stderr, not shadow)
                self.assertIn('wait inject: real fence not ready before wait 2', result.stderr)
                self.assertIn('lit Color session quarantined', result.stderr)
                self.assertIn('pending at process exit, module resident=1', result.stderr)
                self.assertNotRegex(result.stderr, r'encoder_write|EARLY|destroy device|wait inject: submit 3')
                self.assertEqual('encoder_start' in result.stderr, not shadow)
                self.assertEqual(set(self.root.iterdir()), initial)

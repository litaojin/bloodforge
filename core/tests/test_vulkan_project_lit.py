"""Native Stage Vulkan lit video with an analytic world-space shadow oracle."""
from copy import deepcopy
from fractions import Fraction
import json
import math
import os
from pathlib import Path
import shlex
import shutil
import struct
import subprocess
import tempfile
import unittest
import zlib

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
                              cwd=self.root, env=self.env, text=True, errors='backslashreplace',
                              capture_output=True, timeout=60)

    def capture_rgb(self):
        tee = shutil.which('tee')
        if not tee:
            self.skipTest('requires tee to capture real FFmpeg input')
        encoder = self.tools / 'ffmpeg'
        encoder.write_text(f'#!/bin/sh\n{shlex.quote(tee)} rgb.capture | {shlex.quote(FFMPEG)} "$@"\n')
        encoder.chmod(0o700)

    def render(self, output, cameras, *flags, backend='vulkan-software', texture=None, shadow_updates=()):
        result = self.run_video(*flags, output=output, backend=backend)
        self.assertEqual((result.returncode, result.stdout), (0, output + '\n'), result.stderr)
        vulkan = backend == 'vulkan-software'
        if vulkan:
            self.assertEqual(result.stderr.count('Vulkan software: llvmpipe'), 1, result.stderr)
            self.assertIn('one static project directional light with world-space shadows', result.stderr)
        else:
            self.assertIn('llvmpipe', result.stderr)
            self.assertNotIn('Vulkan software', result.stderr)
        self.assertNotIn('bloodforge raster:', result.stderr)
        timing = records(result, 'timing')
        self.assertFalse([r for r in timing if r['stage'] == 'raster' or
                          r['stage'].startswith('egl_' if vulkan else 'vulkan_')])
        for stage in ('vulkan_render' if vulkan else 'egl_render', 'encoder_write'):
            self.assertEqual([(r['frame'], r['ok']) for r in timing if r['stage'] == stage],
                             list(enumerate([True] * len(cameras))))
        self.assertEqual([(r['frame'], r['ok']) for r in timing if r['stage'] == 'vulkan_shadow_update'],
                         [(i, True) for i in shadow_updates])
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
            self.check_light(rgb[i*STRIDE:(i+1)*STRIDE], decoded[i*STRIDE:(i+1)*STRIDE], x, texture)
        self.assertFalse(list(self.root.glob('*bloodforge-preview*')))
        return [rgb[i:i+STRIDE] for i in range(0, len(rgb), STRIDE)]

    def check_light(self, raw, decoded, cam_x, texture=None):
        # At the wall front (z=-5), each camera ray has a closed-form world
        # intersection. Intersect both the camera ray and the analytic light ray
        # against the *interior* slice of the box to keep edges out of the oracle.
        tan_half = 3 ** -.5
        pose = cam_x if isinstance(cam_x, tuple) else (cam_x, 0)
        cam_x, yaw, caster_dx, wall_dx = (*pose, 0, 0)[:4]
        caster_x = -.55 + caster_dx
        intensity = self.project['nodes'][5]['light']['intensity']
        counts = [0, 0]
        for y in range(H):
            sy = (H / 2 - y - .5) * tan_half / (H / 2)
            for x in range(W):
                sx = (x + .5 - W / 2) * tan_half / (H / 2)
                depth = 5 / (math.cos(yaw) - sx*math.sin(yaw))
                wx, wy = cam_x + depth*(math.sin(yaw) + sx*math.cos(yaw)), depth*sy
                if abs(wy - .5) >= .23 or abs(wx - wall_dx) > 2.65:
                    continue
                eye_x = cam_x + (wx - cam_x) * 3.5 / 5
                if abs(eye_x - caster_x) < .53:
                    continue
                # Light goes (+.6, 0, +.8); the caster occupies z=-3.7..-3.3.
                light_x = wx + .75 * 1.5
                shadow = abs(light_x - caster_x) < .19
                if not shadow and abs(light_x - caster_x) < .57:
                    continue
                counts[shadow] += 1
                p = 3 * (y * W + x)
                for channel, color in enumerate((1, .5, .25)):
                    base = .45 if texture is None else texture(wx - wall_dx, wy, channel)
                    linear = base * (.39 + (0 if shadow else .8 * color * intensity))
                    expect = round(255 * self.srgb(linear))
                    self.assertAlmostEqual(raw[p+channel], expect, delta=3 if texture else 2,
                                           msg=(cam_x, x, y, shadow, channel))
                    # Keep the raw check dense, but don't treat the H.264
                    # reconstruction halo around the caster as material data.
                    if not texture or abs(eye_x - caster_x) >= .72:
                        self.assertAlmostEqual(decoded[p+channel], expect, delta=16 if texture else 12,
                                               msg=(cam_x, x, y, shadow, channel))
        self.assertGreater(counts[0], 50)
        self.assertGreater(counts[1], 8)

    @staticmethod
    def srgb(x):
        return 12.92*x if x <= .0031308 else 1.055*x**(1/2.4)-.055

    @staticmethod
    def linear(x):
        return x/12.92 if x <= .04045 else ((x+.055)/1.055)**2.4

    def sample_tinted_png(self, texels, tint, u, v, c):
        x, y = 3*(u % 1)-.5, 3*(1-v % 1)-.5
        i, j = math.floor(x), math.floor(y)
        # Repeat at texel edges; linearize BEFORE bilinear interpolation.
        value = sum((1-abs(x-i-dx))*(1-abs(y-j-dy)) *
                    self.linear(texels[3*(3*((j+dy) % 3)+(i+dx) % 3)+c]/255)
                    for dx in (0, 1) for dy in (0, 1))
        return value * self.linear(round(255*self.srgb(tint[c]))/255)

    def paint_png(self):
        texels = bytes([52, 201, 125, 182, 72, 210, 232, 159, 67,
                        197, 120, 221, 90, 225, 54, 150, 62, 175,
                        116, 82, 193, 205, 170, 98, 73, 214, 125])

        def chunk(kind, data):
            return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind+data))

        png = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 3, 3, 8, 2, 0, 0, 0))
        png += chunk(b'IDAT', zlib.compress(b''.join(b'\0'+texels[i:i+9] for i in (0, 9, 18)))) + chunk(b'IEND', b'')
        (self.root/'paint.png').write_bytes(png)
        return texels

    def test_software_project_texture_uv_tint_light_and_cut(self):
        self.use_software()
        self.capture_rgb()
        texels = self.paint_png()
        tint = [.42, .67, .82]
        self.project['textures'] = dict(Paint='paint.png')
        self.project['materials']['Gray'] = dict(texture='Paint', base_color=[*tint, 1])
        self.project['nodes'][3]['uv_axes'] = 'xy'
        # The saved Stage parent shifts the receiver; UVs are projected in the
        # authored .bf basis before that transform, not from camera pixels.
        self.project['nodes'][2]['translation'] = [.23, .27, -.2]

        axes = 'xy'

        def sample(wx, wy, c):
            ratio = {'x': (wx-.23+3)/6, 'y': (wy-.27+1.5)/3, 'z': 1}
            # This oracle uses the receiver's +Z face, so a projected Z
            # coordinate is exactly 1, at the repeated texture seam.
            return self.sample_tinted_png(texels, tint, ratio[axes[0]], ratio[axes[1]], c)

        yaw = math.atan(.15)
        self.project['nodes'][1]['rotation'] = [0, -math.sin(yaw/2), 0, math.cos(yaw/2)]
        cameras = [.1*i for i in range(4)] + [(-.9, yaw)]*4
        full = self.render('texture-full.mp4', cameras, '--shots', texture=sample)
        trim = ('--shots', '--time', '.25', '--end', '.75')
        cut = self.render('texture-cut.mp4', cameras[2:6], *trim, texture=sample)
        self.assertEqual(cut, full[2:6])
        self.assertEqual(len(set(cut)), 3)
        self.render('texture-egl.mp4', cameras[2:6], *trim, backend='egl-software', texture=sample)
        self.render('texture-named.mp4', [.05, .15], '--camera', 'A', '--time', '.0625',
                    '--end', '.3125', texture=sample)

        jpeg = self.root/'paint.jpg'
        subprocess.run([FFMPEG, '-v', 'error', '-threads', '1', '-i', self.root/'paint.png',
                        '-frames:v', '1', '-c:v', 'mjpeg', '-threads', '1', '-pix_fmt', 'yuvj444p',
                        '-q:v', '2', '-update', '1', jpeg], check=True, timeout=30)
        texels = subprocess.check_output([FFMPEG, '-v', 'error', '-threads', '1', '-i', jpeg,
                                           '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], timeout=30)
        self.assertEqual(len(texels), 27)
        # Exercise image 2 in the atlas and a second material using it. The
        # first (caster) still uses PNG, and an offscreen mesh shares the JPEG.
        with (self.root/'lit.bf').open('a') as f:
            f.write('box Far 1 1 1\nmove Far 8 8 -5\n')
        self.project['textures']['Jpeg'] = 'paint.jpg'
        self.project['materials']['Gray']['texture'] = 'Jpeg'
        self.project['materials']['Caster'] = dict(texture='Paint')
        self.project['materials']['OtherTint'] = dict(texture='Jpeg', base_color=[1, .5, .25, 1])
        self.project['nodes'] += [dict(name='Cast', material='Caster', uv_axes='xy'),
                                  dict(name='Far', material='OtherTint', uv_axes='xz')]
        for axes in ('xz', 'yz'):
            with self.subTest(jpeg_projection=axes):
                self.project['nodes'][3]['uv_axes'] = axes
                self.render(f'{axes}-vulkan.mp4', cameras[2:6], *trim, texture=sample)
                self.render(f'{axes}-egl.mp4', cameras[2:6], *trim, backend='egl-software', texture=sample)

    def test_software_project_texture_has_no_vulkan_validation_errors(self):
        if os.getenv('BLOODFORGE_TEST_VULKAN_VALIDATION') != '1':
            self.skipTest('set BLOODFORGE_TEST_VULKAN_VALIDATION=1 with Khronos validation installed')
        self.use_software()
        # Keep the renderer environment isolated, but allow a locally staged layer.
        for key in ('VK_LAYER_PATH', 'LD_LIBRARY_PATH'):
            if key in os.environ:
                self.env[key] = os.environ[key]
        layer = 'VK_LAYER_KHRONOS_validation'
        self.env.update(VK_INSTANCE_LAYERS=layer, VK_LOADER_DEBUG='error,layer')
        (self.tools / 'ffmpeg').symlink_to(FFMPEG)
        self.paint_png()
        self.project['textures'] = dict(Paint='paint.png')
        self.project['materials']['Gray']['texture'] = 'Paint'
        self.project['nodes'][3]['uv_axes'] = 'xy'

        self.author_moving_caster()
        result = self.run_video('--shots', '--time', '.25', '--end', '.625', output='validated.mp4')
        log = result.stderr + '\n' + result.stdout
        self.assertRegex(result.stderr, rf'Insert(?:ed)? device layer "?{layer}\b',
                         f'Khronos validation was not active (check installation and layer path):\n{log}')
        # Validation can report errors on stdout and still let vkAllocateDescriptorSets succeed.
        self.assertNotRegex(log, r'Validation Error|\(ERROR /|ERROR\s*\|', log)
        self.assertEqual((result.returncode, result.stdout), (0, 'validated.mp4\n'), log)
        self.assertIn('Vulkan software: llvmpipe', result.stderr)
        self.assertEqual([(r['frame'], r['ok']) for r in records(result, 'timing')
                          if r['stage'] == 'vulkan_shadow_update'], [(1, True)])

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

    def author_moving_caster(self, dx=.85):
        self.project['nodes'] += [dict(name='CasterRig'), dict(name='Cast', parent='CasterRig')]
        self.project['tracks'] = [dict(node='CasterRig', path='translation', interpolation='STEP',
                                       frames=[0, 3], values=[[0, 0, 0], [dx, 0, 0]])]

    def test_moving_caster_shadow_and_camera_only_cut(self):
        self.use_software()
        self.capture_rgb()
        self.author_moving_caster()
        # Move a textured receiver separately, after the caster move and
        # the camera-only cut. The UV oracle follows its .bf footprint.
        texels = self.paint_png()
        tint = [.42, .67, .82]
        self.project['textures'] = dict(Paint='paint.png')
        self.project['materials']['Gray'] = dict(texture='Paint', base_color=[*tint, 1])
        self.project['nodes'][3]['uv_axes'] = 'xy'
        self.project['tracks'].append(dict(node='Wall', path='translation', interpolation='STEP',
                                           frames=[0, 6], values=[[0, 0, 0], [.18, 0, 0]]))

        def sample(wx, wy, c):
            return self.sample_tinted_png(texels, tint, (wx+3)/6, (wy+1.5)/3, c)

        poses = [0]*3 + [(0, 0, .85, 0)] + [(-.9, 0, .85, 0)]*2 + [(-.9, 0, .85, .18)]*2
        full = self.render('motion.mp4', poses, '--shots', texture=sample, shadow_updates=(3, 6))
        trim = ('--shots', '--time', '.125', '--end', '.875')
        cut = self.render('motion-trim.mp4', poses[1:7], *trim, texture=sample, shadow_updates=(2, 5))
        self.assertEqual(cut, full[1:7])
        self.assertEqual(len(set(full)), 4)
        # Same two fixed-camera receiver pixels: old shadow clears, new
        # shadow darkens, before the camera-only cut on the next frame.
        for wx, sign in ((-1.675, 1), (-.825, -1)):
            x = int(W/2+wx/5*(H/2)*math.sqrt(3))
            y = int(H/2-.5/5*(H/2)*math.sqrt(3))
            p = (y*W+x)*3
            self.assertGreater(sign*(full[3][p]-full[2][p]), 12)

        # Reopen directly at the later pose with no geometry tracks. This
        # compares the updated Vulkan state with a fresh, static upload.
        self.project['tracks'] = []
        self.project['nodes'][6]['translation'] = [.85, 0, 0]
        self.project['nodes'][3]['translation'] = [.18, 0, 0]
        static = self.render('fresh-pose.mp4', poses[6:], '--shots', '--time', '.75', texture=sample)
        self.assertEqual(static, full[6:])

    def test_solid_geometry_affine_tracks_on_named_subframe_clock(self):
        self.use_software()
        self.capture_rgb()
        # Move a parent with nonuniform scale and quaternion rotation while
        # keeping the camera and its directional light fixed.
        self.author_moving_caster()
        rig = self.project['nodes'][6]
        turn = math.pi / 4
        tracks = []
        for path, values in (
            ('rotation', [[0, 0, 0, 1], [0, 0, math.sin(turn), math.cos(turn)]]),
            ('scale', [[1, 1, 1], [.7, 1.2, .9]]),
            ('translation', [[0, 0, 0], [.85, -.2, .15]]),
        ):
            tracks.append(dict(node=rig['name'], path=path, times=[.0625, .3125], values=values))
        self.project['tracks'] = tracks
        clip = self.run_video('--camera', 'A', '--time', '.0625', '--end', '.4375', output='affine.mp4')
        self.assertEqual((clip.returncode, clip.stdout), (0, 'affine.mp4\n'), clip.stderr)
        self.assertEqual([(r['frame'], r['ok']) for r in records(clip, 'timing')
                          if r['stage'] == 'vulkan_shadow_update'], [(1, True), (2, True)])
        animated = (self.root/'rgb.capture').read_bytes()
        self.assertEqual(len(animated), 3*STRIDE)
        self.project['tracks'] = []
        for i, t in enumerate((0, .5, 1)):
            rig.update(rotation=[0, 0, math.sin(t*turn), math.cos(t*turn)],
                       scale=[1-.3*t, 1+.2*t, 1-.1*t], translation=[.85*t, -.2*t, .15*t])
            static = self.run_video('--camera', 'A', '--end', '.125', output=f'affine-{i}.mp4')
            self.assertEqual(static.returncode, 0, static.stderr)
            self.assertEqual((self.root/'rgb.capture').read_bytes(), animated[i*STRIDE:(i+1)*STRIDE])
        self.assertEqual(len({animated[i*STRIDE:(i+1)*STRIDE] for i in range(3)}), 3)

    def test_moving_mesh_out_of_bounds_late_and_no_clobber(self):
        self.use_software()
        (self.tools/'ffmpeg').symlink_to(FFMPEG)
        self.author_moving_caster(dx=2e12)
        self.scene.touch()
        initial = set(self.root.iterdir())
        result = self.run_video('--shots')
        self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
        self.assertIn('world position outside preview limits', result.stderr)
        timing = records(result, 'timing')
        self.assertEqual([r['frame'] for r in timing if r['stage'] == 'encoder_write' and r['ok']], [0, 1, 2])
        self.assertEqual((timing[-1]['stage'], timing[-1]['frame'], timing[-1]['ok']), ('vulkan_render', 3, False))
        self.assertEqual(set(self.root.iterdir()), initial)

        # Let a destination appear after the initial no-clobber check and
        # after FFmpeg has encoded the complete moving clip.
        self.project['tracks'][0]['values'][1][0] = .85
        encoder = self.tools/'ffmpeg'
        encoder.unlink()
        encoder.write_text(f'#!/bin/sh\n{shlex.quote(FFMPEG)} "$@" || exit $?\n'
                           '(set -C; printf sibling > never.mp4)\n')
        encoder.chmod(0o700)
        result = self.run_video('--shots')
        self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
        self.assertIn('output already exists: never.mp4', result.stderr)
        timing = records(result, 'timing')
        self.assertEqual([r['frame'] for r in timing if r['stage'] == 'encoder_write' and r['ok']], list(range(8)))
        self.assertEqual((timing[-1]['stage'], timing[-1]['ok']), ('publish', False))
        dest = self.root/'never.mp4'
        self.assertEqual(dest.read_bytes(), b'sibling')
        self.assertEqual(set(self.root.iterdir()), initial | {dest})

    def test_moving_geometry_budget_includes_all_possible_shadow_draws(self):
        self.author_moving_caster()
        self.project.update(fps=25, duration=51)
        del self.project['shots']
        # 1,000 boxes × 12 triangles; 1,250 frames × two draws fits
        # exactly. Use a missing ICD to stop accepted input before rendering.
        with (self.root/'lit.bf').open('a') as f:
            for i in range(998):
                f.write(f'box Extra{i} 1 1 1\n')
        self.use_software()
        self.env.update(VK_DRIVER_FILES='/nonexistent/icd.json', VK_ICD_FILENAMES='/nonexistent/icd.json')
        self.scene.touch()
        initial = set(self.root.iterdir())
        fit = self.run_video('--camera', 'A', '--end', '50')
        self.assertEqual((fit.returncode, fit.stdout), (1, ''), fit.stderr)
        self.assertIn('vulkan_init', fit.stderr)
        self.assertNotIn('encoder_start', fit.stderr)
        self.assertNotIn('triangle work limit', fit.stderr)
        over = self.run_video('--camera', 'A', '--end', '50.04')
        self.assertEqual((over.returncode, over.stdout), (1, ''), over.stderr)
        self.assertIn('triangle work limit exceeded (includes shadow draw)', over.stderr)
        self.assertNotRegex(over.stderr, 'vulkan_init|encoder_start')
        self.project['tracks'] = []
        static = self.run_video('--camera', 'A', '--end', '50.04')
        self.assertEqual((static.returncode, static.stdout), (1, ''), static.stderr)
        self.assertIn('vulkan_init', static.stderr)
        self.assertNotIn('encoder_start', static.stderr)
        self.assertEqual(set(self.root.iterdir()), initial)

    def test_ineligible_projects_refuse_before_device_or_encoder(self):
        original = deepcopy(self.project)
        for change, reason in (
            ('point', 'one static directional light'), ('extra', 'one static directional light'),
            ('missing', 'one static directional light'), ('sun_parent', 'static directional light'),
            ('intensity', 'static directional light'),
            ('texture', 'unable to decode project PNG/JPEG texture'), ('alpha', 'requires opaque materials'),
            ('textured_alpha', 'requires opaque materials'), ('uv', 'textured material needs uv_axes'),
            ('unsupported_material', 'alpha_mode'),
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
                elif change in ('sun_parent', 'intensity'):
                    node = dict(sun_parent='SunRig', intensity='Sun')[change]
                    path, values = ('light.intensity', [1, 2]) if change == 'intensity' else ('translation', [[0, 0, 0], [1, 0, 0]])
                    self.project['tracks'].append(dict(node=node, path=path, frames=[0, 7], values=values))
                elif change in ('texture', 'textured_alpha', 'uv', 'unsupported_material'):
                    self.paint_png()
                    if change == 'texture':
                        (self.root/'paint.png').write_bytes(b'not an image')
                    self.project['textures'] = dict(Image='paint.png')
                    self.project['materials']['Gray']['texture'] = 'Image'
                    if change != 'uv':
                        self.project['nodes'][3]['uv_axes'] = 'xy'
                    if change == 'textured_alpha':
                        self.project['materials']['Gray']['base_color'][3] = .5
                    if change == 'unsupported_material':
                        self.project['materials']['Gray']['alpha_mode'] = 'blend'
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

    def test_project_image_count_limit_does_not_publish(self):
        self.paint_png()
        self.project['textures'] = {}
        with (self.root/'lit.bf').open('a') as f:
            for i in range(257):
                name = f'Image{i}'
                f.write(f'box {name} 1 1 1\nmove {name} 6 6 -5\n')
                self.project['textures'][name] = 'paint.png'
                self.project['materials'][name] = dict(texture=name)
                self.project['nodes'].append(dict(name=name, material=name, uv_axes='xy'))
        self.scene.touch()
        initial = set(self.root.iterdir())
        result = self.run_video('--shots', '--end', '.125')
        self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
        self.assertIn('Image256: unable to decode project PNG/JPEG texture within preview limits', result.stderr)
        self.assertNotRegex(result.stderr, r'vulkan_init|encoder_start')
        self.assertEqual(set(self.root.iterdir()), initial)

    def test_pr96_video_bytes_and_old_module_refusal(self):
        baseline = os.getenv('BLOODFORGE_TEST_PROJECT_LIT_BASELINE')
        if not baseline:
            self.skipTest('set BLOODFORGE_TEST_PROJECT_LIT_BASELINE to the frozen CLI beside its module')
        self.use_software()
        self.capture_rgb()
        args = ('--shots', '--time', '.25', '--end', '.75')
        self.scene.write_text(json.dumps(self.project))
        for backend in ('cpu', 'egl-software', 'vulkan-software'):
            with self.subTest(backend=backend):
                artifacts = []
                for i, binary in enumerate((baseline, BIN)):
                    out = f'{backend}-{i}.mp4'
                    if backend == 'cpu':
                        result = subprocess.run([binary, 'stage', 'video', self.scene, '--clay',
                                                 '--width', str(W), '--height', str(H), *args, '-o', out],
                                                cwd=self.root, env=self.env, text=True, capture_output=True, timeout=60)
                    else:
                        result = self.run_video(*args, output=out, backend=backend, binary=binary)
                    self.assertEqual((result.returncode, result.stdout), (0, out+'\n'), result.stderr)
                    artifacts.append(((self.root/out).read_bytes(), (self.root/'rgb.capture').read_bytes()))
                self.assertEqual(artifacts[0], artifacts[1])

        mixed = self.root/'old-module'
        mixed.mkdir()
        shutil.copy2(BIN, mixed/'bloodforge')
        shutil.copy2(Path(baseline).with_name('bloodforge-vulkan-v1.so'), mixed)
        self.paint_png()
        self.project['textures'] = dict(Paint='paint.png')
        self.project['materials']['Gray']['texture'] = 'Paint'
        self.project['nodes'][3]['uv_axes'] = 'xy'
        initial = set(self.root.iterdir())
        result = self.run_video(*args, binary=mixed/'bloodforge')
        self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
        self.assertIn('lacks the project lit Color texture session ABI', result.stderr)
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

    def build_wait_shim(self):
        cc = shutil.which('cc')
        sdk = shlex.split(os.getenv('VULKAN_CPPFLAGS', ''))
        if not cc or subprocess.run([cc, *sdk, '-E', '-x', 'c', '-'], input='#include <vulkan/vulkan.h>\n',
                                    text=True, capture_output=True).returncode:
            self.skipTest('requires a C compiler and Vulkan headers (VULKAN_CPPFLAGS)')
        shim = self.root / 'wait.so'
        subprocess.run([cc, *sdk, '-Wall', '-Wextra', '-Werror', '-shared', '-fPIC',
                        Path(__file__).with_name('vulkan_wait_inject.c'), '-ldl', '-o', shim], check=True)
        return shim

    def test_pending_vulkan_shadow_and_camera_submission_leave_no_artifact(self):
        self.use_software()
        shim = self.build_wait_shim()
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

    def test_shadow_refresh_failures_abort_after_completed_frames(self):
        self.use_software()
        shim = self.build_wait_shim()
        self.scene.touch()
        (self.tools/'ffmpeg').symlink_to(FFMPEG)
        self.author_moving_caster()
        initial = set(self.root.iterdir())
        # Initial shadow, then the three completed camera draws, then the
        # first update. Failure must not submit a camera draw for that pose.
        self.env.update(LD_PRELOAD=str(shim), BF_TEST_VULKAN_WAIT_SUBMIT='5')
        for fault, detail in (('submit-error', 'reject submit 5 (1 nonempty draws)'),
                              ('recover', 'real recovery wait 2 => 0'),
                              ('pending', 'real fence not ready before wait 2')):
            with self.subTest(fault=fault):
                self.env['BF_TEST_VULKAN_WAIT_MODE'] = fault
                result = self.run_video('--shots')
                self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
                self.assertIn('wait inject: ' + detail, result.stderr)
                self.assertIn('Vulkan lit Color shadow update render failed', result.stderr)
                timing = records(result, 'timing')
                self.assertEqual([(r['frame'], r['ok']) for r in timing if r['stage'] == 'encoder_write'],
                                 [(i, True) for i in range(3)])
                self.assertEqual([(r['stage'], r['frame'], r['ok']) for r in timing[-2:]],
                                 [('vulkan_shadow_update', 3, False), ('vulkan_render', 3, False)])
                self.assertNotRegex(result.stderr, r'EARLY|wait inject: submit 6')
                if fault != 'submit-error':
                    self.assertIn('initial fence timeout 120000000000 ns', result.stderr)
                    self.assertIn('recovery fence timeout 100000000 ns', result.stderr)
                if fault == 'pending':
                    self.assertIn('pending at process exit, module resident=1', result.stderr)
                    self.assertNotIn('destroy device', result.stderr)
                else:
                    self.assertIn('wait inject: destroy device', result.stderr)
                self.assertEqual(set(self.root.iterdir()), initial)

    def test_pr99_static_texture_bytes_and_update_abi_refusal(self):
        baseline = os.getenv('BLOODFORGE_TEST_PROJECT_LIT_MOTION_BASELINE')
        if not baseline:
            self.skipTest('set BLOODFORGE_TEST_PROJECT_LIT_MOTION_BASELINE to the frozen PR99 CLI beside its module')
        self.use_software()
        self.capture_rgb()
        self.paint_png()
        self.project['textures'] = dict(Paint='paint.png')
        self.project['materials']['Gray'] = dict(texture='Paint', base_color=[.42, .67, .82, 1])
        self.project['nodes'][3]['uv_axes'] = 'xy'
        args = ('--shots', '--time', '.25', '--end', '.75')
        artifacts = []
        for i, binary in enumerate((baseline, BIN)):
            output = f'static-{i}.mp4'
            result = self.run_video(*args, output=output, binary=binary)
            self.assertEqual((result.returncode, result.stdout), (0, output+'\n'), result.stderr)
            artifacts.append(((self.root/output).read_bytes(), (self.root/'rgb.capture').read_bytes()))
        self.assertEqual(*artifacts)

        mixed = self.root/'old-module'
        mixed.mkdir()
        shutil.copy2(BIN, mixed/'bloodforge')
        shutil.copy2(Path(baseline).with_name('bloodforge-vulkan-v1.so'), mixed)
        # PR99 modules still serve the unchanged static route.
        static = self.run_video(*args, output='mixed.mp4', binary=mixed/'bloodforge')
        self.assertEqual((static.returncode, static.stdout), (0, 'mixed.mp4\n'), static.stderr)
        self.assertEqual(((self.root/'mixed.mp4').read_bytes(), (self.root/'rgb.capture').read_bytes()), artifacts[0])
        self.author_moving_caster()
        initial = set(self.root.iterdir())
        result = self.run_video(*args, binary=mixed/'bloodforge')
        self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
        self.assertIn('lacks the lit Color shadow update ABI', result.stderr)
        self.assertNotRegex(result.stderr, r'encoder_start|Vulkan software')
        self.assertEqual(set(self.root.iterdir()), initial)

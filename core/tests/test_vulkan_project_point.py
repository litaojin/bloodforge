"""Compare real Stage point shadows to ray/box geometry and software EGL."""
from fractions import Fraction
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import unittest

from test_blend_video import BIN, FFMPEG, FFPROBE
import test_vulkan_project_lit as lit
from test_vulkan_project_video import FPS, H, STRIDE, W, records


@unittest.skipUnless(FFMPEG and FFPROBE, 'requires FFmpeg and FFprobe')
class VulkanProjectPointTests(unittest.TestCase):
    use_software = lit.VulkanProjectLitTests.use_software
    capture_rgb = lit.VulkanProjectLitTests.capture_rgb
    run_video = lit.VulkanProjectLitTests.run_video
    build_wait_shim = lit.VulkanProjectLitTests.build_wait_shim
    author_moving_caster = lit.VulkanProjectLitTests.author_moving_caster
    srgb = staticmethod(lit.VulkanProjectLitTests.srgb)
    linear = staticmethod(lit.VulkanProjectLitTests.linear)
    paint_png = lit.VulkanProjectLitTests.paint_png
    sample_tinted_png = lit.VulkanProjectLitTests.sample_tinted_png

    def setUp(self):
        lit.VulkanProjectLitTests.setUp(self)
        (self.root/'lit.bf').write_text('box Cast .48 .8 .22\nmove Cast 1.15 .12 -3.85\n'
                                        'box Wall 6 3 .4\nmove Wall 0 0 -5\n')
        self.project['nodes'][4] = dict(name='SunRig', translation=[2, 0, -3])
        self.project['nodes'][5]['light'] = dict(type='point', intensity=16, color=[1, .5, .25])

    @staticmethod
    def hits_box(start, end, margin):
        lo, hi = 0, 1
        for a, b, c, half in zip(start, end, (1.15, .12, -3.85), (.24, .4, .11)):
            radius = half + margin
            if a == b:
                if abs(c-a) > radius:
                    return False
                continue
            s, t = sorted(((c-radius-a)/(b-a), (c+radius-a)/(b-a)))
            lo, hi = max(lo, s), min(hi, t)
        return lo <= hi

    def check_light(self, raw, decoded, cam_x, texture=None):
        light = self.project['nodes'][5]['light']
        counts = dict(lit=0, shadow_x=0, shadow_z=0, outside=0)
        packed_base = self.linear(round(255*self.srgb(.45))/255)
        for y in range(H):
            wy = 5*(H/2-y-.5)/(H/2)/math.sqrt(3)
            for x in range(W):
                wx = cam_x + 5*(x+.5-W/2)/(H/2)/math.sqrt(3)
                world = (wx, wy, -5)
                origin = (2, 0, -3)
                if abs(wx) > 2.65 or abs(wy) > 1.25 or self.hits_box((cam_x, 0, 0), world, .08):
                    continue
                if self.hits_box(origin, world, -.05):
                    region = 'shadow_x' if wx < 0 else 'shadow_z'
                elif self.hits_box(origin, world, .065):
                    continue
                else:
                    region = 'lit'
                d = math.dist(origin, world)
                r = light.get('range', 0)
                attenuation = (1-(d/r)**4)**2 if r and d < r else 0 if r else 1
                if region == 'lit' and r and d >= r:
                    region = 'outside'
                counts[region] += 1
                weight = 0 if region.startswith('shadow') else 2/d * attenuation / d**2
                p = (y*W+x)*3
                # Ignore lossy chroma/macroblock halos near caster and shadow
                # edges; keep the dense pre-encode oracle above those edges.
                interior = not self.hits_box((cam_x, 0, 0), world, .22)
                if not region.startswith('shadow'):
                    interior &= not self.hits_box(origin, world, .16)
                for channel, color in enumerate(light['color']):
                    base = packed_base if texture is None else texture(wx, wy, channel)
                    expect = round(255*self.srgb(min(1, base*(.39 + color*light['intensity']*weight))))
                    self.assertAlmostEqual(raw[p+channel], expect, delta=2, msg=(cam_x, wx, wy, region, channel))
                    if interior:
                        self.assertAlmostEqual(decoded[p+channel], expect, delta=28 if texture else 20,
                                               msg=(cam_x, wx, wy, region, channel))
        for key in ('shadow_x', 'shadow_z', 'lit') + (('outside',) if light.get('range') else ()):
            self.assertGreater(counts[key], 6, (cam_x, counts))

    def point_render(self, *flags, output, cameras, backend='vulkan-software', texture=None):
        result = self.run_video(*flags, output=output, backend=backend)
        self.assertEqual((result.returncode, result.stdout), (0, output+'\n'), result.stderr)
        if backend == 'vulkan-software':
            self.assertIn('Vulkan software: llvmpipe', result.stderr)
            self.assertIn('one static project point light with world-space shadows', result.stderr)
        else:
            self.assertIn('llvmpipe', result.stderr)
            self.assertNotIn('Vulkan software:', result.stderr)
        self.assertNotIn('bloodforge raster:', result.stderr)
        timing = records(result, 'timing')
        self.assertFalse([r for r in timing if r['stage'] == 'vulkan_shadow_update'])
        for stage in ('vulkan_render' if backend == 'vulkan-software' else 'egl_render', 'encoder_write'):
            self.assertEqual([(r['frame'], r['ok']) for r in timing if r['stage'] == stage],
                             list(enumerate([True]*len(cameras))))
        report = json.loads(subprocess.check_output([
            FFPROBE, '-v', 'error', '-show_streams', '-show_frames', '-of', 'json', self.root/output]))
        stream, = report['streams']
        self.assertEqual((stream['codec_name'], stream['pix_fmt'], stream['width'], stream['height'],
                          Fraction(stream['avg_frame_rate'])), ('h264', 'yuv420p', W, H, FPS))
        self.assertEqual([f.get('pts', f.get('pkt_pts'))*Fraction(stream['time_base']) for f in report['frames']],
                         [Fraction(i, FPS) for i in range(len(cameras))])
        rgb = (self.root/'rgb.capture').read_bytes()
        decoded = subprocess.check_output([FFMPEG, '-v', 'error', '-threads', '1', '-i', self.root/output,
                                                '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])
        self.assertEqual(len(rgb), STRIDE*len(cameras))
        self.assertEqual(len(decoded), len(rgb))
        for i, pose in enumerate(cameras):
            self.check_light(rgb[i*STRIDE:(i+1)*STRIDE], decoded[i*STRIDE:(i+1)*STRIDE], pose, texture)
        return rgb

    def author_texture(self):
        texels = self.paint_png()
        tint = [.42, .67, .82]
        self.project['textures'] = dict(Paint='paint.png')
        self.project['materials']['Gray'] = dict(texture='Paint', base_color=[*tint, 1])
        self.project['nodes'][3]['uv_axes'] = 'xy'
        # The Stage parent shifts the receiver after the projection is fitted.
        self.project['nodes'][2]['translation'] = [.23, .13, -.2]
        return texels, tint

    def test_software_point_texture_tint_shadow_seam_and_clock(self):
        self.use_software()
        self.capture_rgb()
        texels, tint = self.author_texture()

        def sample(wx, wy, channel):
            uvw = dict(x=(wx-.23+3)/6, y=(wy-.13+1.5)/3, z=1)
            a, b = self.project['nodes'][3]['uv_axes']
            return self.sample_tinted_png(texels, tint, uvw[a], uvw[b], channel)

        args = ('--shots', '--time', '.25', '--end', '.75')
        cameras = [.2, .3, -.9, -.9]
        cut = self.point_render(*args, output='png.mp4', cameras=cameras, texture=sample)
        full = self.point_render('--shots', output='full-png.mp4', cameras=[0, .1, *cameras, -.9, -.9], texture=sample)
        self.assertEqual(cut, full[2*STRIDE:6*STRIDE])
        self.point_render(*args, output='png-egl.mp4', cameras=cameras, texture=sample, backend='egl-software')
        self.point_render('--camera', 'A', '--time', '.0625', '--end', '.3125', output='named-png.mp4',
                          cameras=[.05, .15], texture=sample)

        jpeg = self.root/'paint.jpg'
        # Deliberately unlike PNG so accidentally sampling its atlas slot fails.
        subprocess.run([FFMPEG, '-v', 'error', '-threads', '1', '-i', self.root/'paint.png',
                        '-vf', 'negate', '-frames:v', '1', '-c:v', 'mjpeg', '-threads', '1', '-pix_fmt', 'yuvj444p',
                        '-q:v', '2', '-update', '1', jpeg], check=True, timeout=30)
        texels = subprocess.check_output([FFMPEG, '-v', 'error', '-threads', '1', '-i', jpeg,
                                           '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], timeout=30)
        self.assertEqual(len(texels), 27)
        self.project['textures']['Jpeg'] = 'paint.jpg'
        self.project['materials']['Gray']['texture'] = 'Jpeg'
        self.project['materials']['Caster'] = dict(texture='Paint')
        self.project['nodes'].append(dict(name='Cast', material='Caster', uv_axes='xy'))
        self.project['nodes'][5]['light']['range'] = 3.75
        for axes in ('xz', 'yz'):
            self.project['nodes'][3]['uv_axes'] = axes
            for backend in ('vulkan-software', 'egl-software'):
                with self.subTest(axes=axes, backend=backend):
                    self.point_render(*args, output=f'{axes}-{backend}.mp4', cameras=cameras,
                                      texture=sample, backend=backend)

    def test_software_point_shadow_seam_range_and_cut(self):
        self.use_software()
        self.capture_rgb()
        args = ('--shots', '--time', '.25', '--end', '.75')
        cameras = [.2, .3, -.9, -.9]
        for name, changes in (('omitted', {}), ('finite', {'range': 3.75}), ('off', {'intensity': 0})):
            with self.subTest(light=name):
                self.project['nodes'][5]['light'].update(changes)
                vk = self.point_render(*args, output=f'{name}-vulkan.mp4', cameras=cameras)
                self.point_render(*args, output=f'{name}-egl.mp4', cameras=cameras, backend='egl-software')
                if name == 'omitted':
                    full = self.point_render('--shots', output='full.mp4', cameras=[0, .1, *cameras, -.9, -.9])
                    self.assertEqual(vk, full[2*STRIDE:6*STRIDE])
                    self.point_render('--camera', 'A', '--time', '.0625', '--end', '.3125',
                                      output='named.mp4', cameras=[.05, .15])

    def test_point_shadow_near_clip_and_tiny_positive_range(self):
        self.use_software()
        self.capture_rgb()
        self.project['tracks'] = []
        self.project['nodes'][0].update(translation=[0, 0, -.99], camera=dict(yfov_degrees=1.5, znear=.001))
        self.project['nodes'][2]['translation'] = [0, 0, 0]
        self.project['nodes'][4]['translation'] = [.0012, 0, -.998]
        light = self.project['nodes'][5]['light']
        light['intensity'] = .014
        base = self.linear(round(255*self.srgb(.45))/255)
        for name, z, x, range_, shadow in (
            ('before-near', -.9985, .0009, None, False),
            ('after-near', -.9995, .0003, None, True),
            ('finite-near', -.9985, .0009, .004, True),
            ('tiny-range', -.9985, .0009, 1e-100, False),
        ):
            # This caster lies on the point-to-wall ray but entirely outside
            # the camera rays. Finite .004 range moves the near plane to .00004.
            (self.root/'lit.bf').write_text(f'box Cast 0.0002 0.0002 0.00012\nmove Cast {x} 0 {z}\n'
                                           'box Wall .002 .002 .001\nmove Wall 0 0 -1.0005\n')
            if range_ is not None:
                light['range'] = range_
            for backend in ('vulkan-software', 'egl-software'):
                with self.subTest(case=name, backend=backend):
                    result = self.run_video('--camera', 'A', '--end', '.125', output=f'{name}-{backend}.mp4', backend=backend)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn('llvmpipe', result.stderr)
                    raw = (self.root/'rgb.capture').read_bytes()
                    self.assertEqual(len(raw), STRIDE)
                    ix, iy = W//2, H//2
                    unit = .01 * math.tan(math.radians(.75)) / (H/2)
                    world = (.5*unit, -.5*unit, -1)
                    d = math.dist(world, (.0012, 0, -.998))
                    # At this scale the inverse-square denominator is clamped.
                    weight = 0 if shadow or (range_ is not None and d >= range_) else .002/d/.01
                    pixel = (iy*W+ix)*3
                    for channel, color in enumerate(light['color']):
                        expected = round(255*self.srgb(base*(.39 + color*light['intensity']*weight)))
                        self.assertAlmostEqual(raw[pixel+channel], expected, delta=2)

    def check_point_resources_and_late_pending(self):
        self.use_software()
        (self.tools/'ffmpeg').symlink_to(FFMPEG)
        self.scene.touch()
        shim = self.build_wait_shim()
        initial = set(self.root.iterdir())
        self.env.update(LD_PRELOAD=str(shim), BF_TEST_VULKAN_REJECT_CUBE_FACE='1', BF_TEST_VULKAN_WAIT_SUBMIT='100')
        result = self.run_video('--shots')
        self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
        self.assertIn('wait inject: reject cube face 3 after 3 real faces', result.stderr)
        self.assertIn('wait inject: release 3 real cube face views', result.stderr)
        self.assertIn('wait inject: destroy device after 0 wait attempts', result.stderr)
        self.assertNotRegex(result.stderr, 'encoder_start|EARLY|wait inject: submit')
        self.assertEqual(set(self.root.iterdir()), initial)
        del self.env['BF_TEST_VULKAN_REJECT_CUBE_FACE']
        self.env.update(BF_TEST_VULKAN_WAIT_MODE='pending', BF_TEST_VULKAN_WAIT_SUBMIT='1')
        result = self.run_video('--shots', '--end', '.125')
        self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
        self.assertIn('wait inject: submit 1 (6 nonempty draws)', result.stderr)
        self.assertIn('wait inject: initial fence timeout 120000000000 ns', result.stderr)
        self.assertIn('wait inject: recovery fence timeout 100000000 ns', result.stderr)
        self.assertIn('wait inject: pending at process exit, module resident=1', result.stderr)
        self.assertNotRegex(result.stderr, 'encoder_start|EARLY|destroy device|wait inject: submit 2')
        self.assertEqual(set(self.root.iterdir()), initial)
        self.env['BF_TEST_VULKAN_WAIT_SUBMIT'] = '4'
        result = self.run_video('--shots', '--time', '.25', '--end', '.75')
        self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
        self.assertIn('wait inject: submit 1 (6 nonempty draws)', result.stderr)
        self.assertIn('pending at process exit, module resident=1', result.stderr)
        self.assertNotRegex(result.stderr, 'EARLY|destroy device|wait inject: submit 5')
        self.assertEqual([r['frame'] for r in records(result, 'timing') if r['stage']=='encoder_write' and r['ok']], [0, 1])
        self.assertEqual(set(self.root.iterdir()), initial)

    def test_point_resources_and_late_pending_do_not_publish(self):
        self.check_point_resources_and_late_pending()

    def test_point_texture_resources_and_late_pending_do_not_publish(self):
        self.author_texture()
        self.check_point_resources_and_late_pending()

    def test_point_admission_refuses_unsupported_scenes_without_opening_vulkan(self):
        self.author_texture()
        original = json.dumps(self.project)
        (self.root/'bad.png').write_bytes(b'not an image')
        self.scene.touch()
        initial = set(self.root.iterdir())
        for feature, reason in (
            ('mesh', 'point light requires static meshes'), ('light', 'requires one static point light'),
            ('radiance', 'requires one static point light'), ('mixed', 'no other lights'),
            ('texture', 'unable to decode project PNG/JPEG texture'), ('alpha', 'requires opaque materials'),
            ('uv', 'textured material needs uv_axes'), ('range', 'invalid light range'),
        ):
            with self.subTest(feature=feature):
                self.project = json.loads(original)
                if feature == 'mesh':
                    self.author_moving_caster()
                elif feature == 'light':
                    self.project['tracks'].append(dict(node='SunRig', path='translation', frames=[0], values=[[2, 0, -3]]))
                elif feature == 'radiance':
                    self.project['tracks'].append(dict(node='Sun', path='light.intensity', frames=[0], values=[16]))
                elif feature == 'mixed':
                    self.project['nodes'].append(dict(name='Other', light=dict(type='directional')))
                elif feature == 'texture':
                    self.project['textures']['Paint'] = 'bad.png'
                elif feature == 'uv':
                    del self.project['nodes'][3]['uv_axes']
                elif feature == 'range':
                    self.project['nodes'][5]['light']['range'] = -1
                else:
                    self.project['materials']['Gray']['base_color'][3] = .5
                result = self.run_video('--shots', '--end', '.125')
                self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
                self.assertIn(reason, result.stderr)
                self.assertNotRegex(result.stderr, 'vulkan_init|encoder_start')
                self.assertEqual(set(self.root.iterdir()), initial)

    def test_point_texture_image_count_limit_does_not_publish(self):
        lit.VulkanProjectLitTests.test_project_image_count_limit_does_not_publish(self)

    def test_point_texture_validation(self):
        if os.getenv('BLOODFORGE_TEST_VULKAN_VALIDATION') != '1':
            self.skipTest('set BLOODFORGE_TEST_VULKAN_VALIDATION=1 with Khronos validation installed')
        self.use_software()
        self.author_texture()
        (self.tools/'ffmpeg').symlink_to(FFMPEG)
        for key in ('VK_LAYER_PATH', 'LD_LIBRARY_PATH'):
            if key in os.environ:
                self.env[key] = os.environ[key]
        layer = 'VK_LAYER_KHRONOS_validation'
        self.env.update(VK_INSTANCE_LAYERS=layer, VK_LOADER_DEBUG='error,layer')
        result = self.run_video('--shots', '--end', '.125', output='validated.mp4')
        log = result.stderr + '\n' + result.stdout
        self.assertRegex(result.stderr, rf'Insert(?:ed)? device layer "?{layer}\b', log)
        self.assertNotRegex(log, r'Validation Error|\(ERROR /|ERROR\s*\|', log)
        self.assertEqual((result.returncode, result.stdout), (0, 'validated.mp4\n'), log)
        self.assertIn('Vulkan software: llvmpipe', result.stderr)

    def test_pr103_solid_parity_and_point_texture_abi_refusal(self):
        self.use_software()
        baseline = os.getenv('BLOODFORGE_TEST_PROJECT_POINT_TEXTURE_BASELINE')
        if not baseline:
            self.skipTest('set BLOODFORGE_TEST_PROJECT_POINT_TEXTURE_BASELINE to the PR103 CLI beside its module')
        (self.tools/'ffmpeg').symlink_to(FFMPEG)
        args = ('--shots', '--time', '.25', '--end', '.75')
        for backend in ('vulkan-software', 'egl-software'):
            with self.subTest(backend=backend):
                old = self.run_video(*args, binary=baseline, backend=backend, output=f'{backend}-old.mp4')
                new = self.run_video(*args, backend=backend, output=f'{backend}-new.mp4')
                for result in (old, new):
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn('llvmpipe', result.stderr)
                self.assertEqual((self.root/f'{backend}-old.mp4').read_bytes(),
                                 (self.root/f'{backend}-new.mp4').read_bytes())
        mixed = self.root/'old-module'
        mixed.mkdir()
        binary = mixed/'bloodforge'
        shutil.copy2(BIN, binary)
        shutil.copy2(Path(baseline).with_name('bloodforge-vulkan-v1.so'), mixed)
        self.author_texture()
        initial = set(self.root.iterdir())
        result = self.run_video(*args, binary=binary)
        self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
        self.assertIn('lacks the lit Color point shadow texture ABI', result.stderr)
        self.assertNotRegex(result.stderr, r'encoder_start|Vulkan software')
        self.assertEqual(set(self.root.iterdir()), initial)

    def test_earlier_module_refuses_point_without_fallback(self):
        self.use_software()
        baseline = os.getenv('BLOODFORGE_TEST_PROJECT_POINT_BASELINE')
        if not baseline:
            self.skipTest('set BLOODFORGE_TEST_PROJECT_POINT_BASELINE to the PR101 CLI beside its module')
        mixed = self.root/'old-module'
        mixed.mkdir()
        binary = mixed/'bloodforge'
        shutil.copy2(BIN, binary)
        shutil.copy2(Path(baseline).with_name('bloodforge-vulkan-v1.so'), mixed)
        self.scene.touch()
        initial = set(self.root.iterdir())
        result = self.run_video('--shots', '--end', '.125', binary=binary)
        self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
        self.assertIn('lacks the lit Color point shadow ABI', result.stderr)
        self.assertNotRegex(result.stderr, r'encoder_start|Vulkan software')
        self.assertEqual(set(self.root.iterdir()), initial)

    def test_triangle_budget_charges_all_six_cube_faces(self):
        self.use_software()
        self.author_texture()
        self.env.update(VK_DRIVER_FILES='/nonexistent/icd.json', VK_ICD_FILENAMES='/nonexistent/icd.json')
        self.project.update(fps=25, duration=100)
        del self.project['shots']
        with (self.root/'lit.bf').open('a') as f:
            for i in range(998):
                f.write(f'box Extra{i} 1 1 1\n')
        self.scene.touch()
        initial = set(self.root.iterdir())
        # 1,000 boxes × 12 triangles × (2,494 camera + six shadow draws).
        fit = self.run_video('--camera', 'A', '--end', '99.76')
        self.assertEqual((fit.returncode, fit.stdout), (1, ''), fit.stderr)
        self.assertIn('vulkan_init', fit.stderr)
        self.assertNotIn('encoder_start', fit.stderr)
        over = self.run_video('--camera', 'A', '--end', '99.8')
        self.assertEqual((over.returncode, over.stdout), (1, ''), over.stderr)
        self.assertIn('triangle work limit exceeded (includes shadow draw)', over.stderr)
        self.assertNotRegex(over.stderr, 'vulkan_init|encoder_start')
        self.assertEqual(set(self.root.iterdir()), initial)

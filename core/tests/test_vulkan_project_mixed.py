"""Two-light Stage Vulkan MP4: independent world-space rays and saved clock."""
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
import test_vulkan_project_point as point
from test_vulkan_project_video import FPS, H, STRIDE, W, records


@unittest.skipUnless(FFMPEG and FFPROBE, 'requires FFmpeg and FFprobe')
class VulkanProjectMixedTests(unittest.TestCase):
    use_software = lit.VulkanProjectLitTests.use_software
    capture_rgb = lit.VulkanProjectLitTests.capture_rgb
    run_video = lit.VulkanProjectLitTests.run_video
    build_wait_shim = lit.VulkanProjectLitTests.build_wait_shim
    srgb = staticmethod(lit.VulkanProjectLitTests.srgb)
    linear = staticmethod(lit.VulkanProjectLitTests.linear)
    paint_png = lit.VulkanProjectLitTests.paint_png
    sample_tinted_png = lit.VulkanProjectLitTests.sample_tinted_png
    author_texture = point.VulkanProjectPointTests.author_texture
    hits_box = staticmethod(point.VulkanProjectPointTests.hits_box)

    def setUp(self):
        point.VulkanProjectPointTests.setUp(self)
        self.project['nodes'][5]['light'].update(range=3.75, intensity=11, color=[.25, .5, 1])
        self.project['nodes'].extend([
            dict(name='DirectionalRig', look_at=[0, -.6, -.8]),
            dict(name='Directional', parent='DirectionalRig', light=dict(type='directional',
                                                                        intensity=.62, color=[1, .38, .18])),
        ])

    def render(self, label, cameras, *args, backend='vulkan-software'):
        output = label + '.mp4'
        result = self.run_video(*args, output=output, backend=backend)
        self.assertEqual((result.returncode, result.stdout), (0, output+'\n'), result.stderr)
        vk = backend == 'vulkan-software'
        self.assertIn('Vulkan software: llvmpipe' if vk else 'llvmpipe', result.stderr)
        self.assertIn('one static project directional light and one static project point light' if vk else
                      'one authored directional light and one authored point light', result.stderr)
        self.assertNotIn('bloodforge raster:', result.stderr)
        self.assertNotRegex(result.stderr, r'vulkan_(point|shadow)_update')
        timings = records(result, 'timing')
        for stage in ('vulkan_render' if vk else 'egl_render', 'encoder_write'):
            self.assertEqual([(r['frame'], r['ok']) for r in timings if r['stage'] == stage],
                             list(enumerate([True]*len(cameras))))
        report = json.loads(subprocess.check_output([
            FFPROBE, '-v', 'error', '-show_streams', '-show_frames', '-of', 'json', self.root/output]))
        stream, = report['streams']
        self.assertEqual((stream['codec_name'], stream['pix_fmt'], stream['width'], stream['height'],
                          Fraction(stream['avg_frame_rate'])), ('h264', 'yuv420p', W, H, FPS))
        self.assertEqual([f.get('pts', f.get('pkt_pts'))*Fraction(stream['time_base']) for f in report['frames']],
                         [Fraction(i, FPS) for i in range(len(cameras))])
        raw = (self.root/'rgb.capture').read_bytes()
        decoded = subprocess.check_output([FFMPEG, '-v', 'error', '-threads', '1', '-i', self.root/output,
                                           '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'])
        self.assertEqual(len(raw), len(cameras)*STRIDE)
        self.assertEqual(len(decoded), len(raw))
        return raw, decoded, result.stderr

    def check_pixels(self, raw, decoded, cameras, texture):
        point = self.project['nodes'][5]['light']
        sun = self.project['nodes'][7]['light']
        shift = self.project['nodes'][2]['translation']
        a, b = self.project['nodes'][3].get('uv_axes', 'xy')
        solid = self.linear(round(255*self.srgb(.45))/255)
        for i, camera in enumerate(cameras):
            regions = dict(sun_block=0, point_block=0, both_lit=0, outside=0)
            for y in range(H):
                for x in range(W):
                    depth = 4.8-shift[2]
                    wx = camera + depth*(x+.5-W/2)/(H/2)/math.sqrt(3)
                    wy = depth*(H/2-y-.5)/(H/2)/math.sqrt(3)
                    world = (wx, wy, -depth)
                    if abs(wx-shift[0]) > 2.65 or abs(wy-shift[1]) > 1.25:
                        continue
                    if self.hits_box((camera, 0, 0), world, .08):
                        continue
                    # Direction is toward the source: the inverse of look_at.
                    sun_end = (wx, wy+3, -depth+4)
                    origin = (2, 0, -3)
                    shadow = [self.hits_box(src, dst, -.045) for src, dst in
                              ((world, sun_end), (origin, world))]
                    if any(not known and self.hits_box(src, dst, .065) for known, (src, dst) in
                           zip(shadow, ((world, sun_end), (origin, world)))):
                        continue
                    d = math.dist(origin, world)
                    r = point.get('range', 0)
                    if r and d >= r:
                        regions['outside'] += 1
                    elif shadow == [True, False]:
                        regions['sun_block'] += 1
                    elif shadow == [False, True]:
                        regions['point_block'] += 1
                    elif not any(shadow):
                        regions['both_lit'] += 1
                    ws = 0 if shadow[0] else .8*sun['intensity']
                    wp = 0 if shadow[1] or (r and d >= r) else (depth-3)/d**3*point['intensity']
                    if r and wp:
                        wp *= (1-(d/r)**4)**2
                    p = i*STRIDE + 3*(y*W+x)
                    uvw = dict(x=(wx-shift[0]+3)/6, y=(wy-shift[1]+1.5)/3, z=1)
                    for c in range(3):
                        base = self.sample_tinted_png(*texture, uvw[a], uvw[b], c) if texture else solid
                        expect = round(255*self.srgb(min(1, base*(.39 + ws*sun['color'][c] + wp*point['color'][c]))))
                        self.assertAlmostEqual(raw[p+c], expect, delta=2, msg=(i, x, y, shadow, c))
                        if not self.hits_box((camera, 0, 0), world, .24):
                            self.assertAlmostEqual(decoded[p+c], expect, delta=28, msg=(i, x, y, shadow, c))
            for kind in ('sun_block', 'point_block', 'both_lit') + (('outside',) if point.get('range') else ()):
                self.assertGreater(regions[kind], 6, (i, regions))

    def test_solid_and_projected_texture_with_trimmed_cut_and_per_light_controls(self):
        self.use_software()
        self.capture_rgb()
        cameras = [.2, .3, -.9, -.9]
        args = ('--shots', '--time', '.25', '--end', '.75')
        lights = [self.project['nodes'][j]['light'] for j in (5, 7)]
        for material in ('solid', 'texture'):
            texture = self.author_texture() if material == 'texture' else None
            if texture:
                del lights[0]['range']
            for backend in ('vulkan-software', 'egl-software'):
                for off in (None, 0, 1):
                    if off is not None:
                        saved = lights[off]['intensity']
                        lights[off]['intensity'] = 0
                    try:
                        raw, decoded, _ = self.render(f'{material}-{backend}-{off}', cameras, *args, backend=backend)
                        self.check_pixels(raw, decoded, cameras, texture)
                        if off is None and backend == 'vulkan-software':
                            full, _, _ = self.render(f'{material}-full', [0, .1, *cameras, -.9, -.9], '--shots')
                            self.assertEqual(raw, full[2*STRIDE:6*STRIDE])
                            self.assertNotEqual(raw[STRIDE:2*STRIDE], raw[2*STRIDE:3*STRIDE])
                            named, decoded_named, _ = self.render(f'{material}-named', [.05, .15], '--camera', 'A',
                                                                  '--time', '.0625', '--end', '.3125')
                            self.check_pixels(named, decoded_named, [.05, .15], texture)
                    finally:
                        if off is not None:
                            lights[off]['intensity'] = saved

    def test_both_maps_submit_before_first_frame_and_pending_cleanup_quarantines(self):
        self.use_software()
        self.author_texture()
        (self.tools/'ffmpeg').symlink_to(FFMPEG)
        self.env.update(LD_PRELOAD=str(self.build_wait_shim()), BF_TEST_VULKAN_WAIT_MODE='pending')
        self.scene.touch()
        initial = set(self.root.iterdir())
        for submit, written in ((1, 0), (4, 2)):
            with self.subTest(submit=submit):
                self.env['BF_TEST_VULKAN_WAIT_SUBMIT'] = str(submit)
                result = self.run_video('--shots', '--time', '.25', '--end', '.75')
                self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
                self.assertIn('wait inject: submit 1 (7 nonempty draws)', result.stderr)
                self.assertIn('wait inject: pending at process exit, module resident=1', result.stderr)
                self.assertIn('recovery fence timeout 100000000 ns', result.stderr)
                self.assertNotRegex(result.stderr, f'EARLY|destroy device|wait inject: submit {submit+1}')
                self.assertEqual([r['frame'] for r in records(result, 'timing')
                                  if r['stage'] == 'encoder_write' and r['ok']], list(range(written)))
                if submit == 1:
                    self.assertNotIn('encoder_start', result.stderr)
                self.assertEqual(set(self.root.iterdir()), initial)

    def test_validation_on_solid_and_textured_mixed_descriptors(self):
        if os.getenv('BLOODFORGE_TEST_VULKAN_VALIDATION') != '1':
            self.skipTest('set BLOODFORGE_TEST_VULKAN_VALIDATION=1 with Khronos validation installed')
        self.use_software()
        (self.tools/'ffmpeg').symlink_to(FFMPEG)
        for key in ('VK_LAYER_PATH', 'LD_LIBRARY_PATH'):
            if key in os.environ:
                self.env[key] = os.environ[key]
        layer = 'VK_LAYER_KHRONOS_validation'
        self.env.update(VK_INSTANCE_LAYERS=layer, VK_LOADER_DEBUG='error,layer')
        for material in ('solid', 'texture'):
            if material == 'texture':
                self.author_texture()
            result = self.run_video('--shots', '--time', '.25', '--end', '.75', output=f'{material}.mp4')
            log = result.stderr + '\n' + result.stdout
            self.assertRegex(result.stderr, rf'Insert(?:ed)? device layer "?{layer}\b', log)
            self.assertNotRegex(log, r'Validation Error|\(ERROR /|ERROR\s*\|', log)
            self.assertEqual((result.returncode, result.stdout), (0, f'{material}.mp4\n'), log)
            self.assertIn('Vulkan software: llvmpipe', result.stderr)

    def test_rejects_extra_lights_and_scene_motion_before_vulkan(self):
        self.scene.touch()
        initial = set(self.root.iterdir())
        original = json.dumps(self.project)
        for case, reason in (('three', 'no other lights'), ('point', 'requires static lights'),
                             ('sun', 'requires static lights'), ('mesh', 'requires static meshes'),
                             ('cache', '--shot-cache requires')):
            with self.subTest(case=case):
                self.project = json.loads(original)
                flags = ('--shots', '--end', '.125')
                if case == 'three':
                    self.project['nodes'].append(dict(name='Extra', light=dict(type='directional')))
                elif case == 'cache':
                    flags += ('--shot-cache', 'cache')
                else:
                    node = {'point': 'SunRig', 'sun': 'Directional', 'mesh': 'Rig'}[case]
                    path, values = ('light.intensity', [1, 2]) if case == 'sun' else ('translation', [[0, 0, 0], [1, 0, 0]])
                    self.project['tracks'].append(dict(node=node, path=path, frames=[0, 7], values=values))
                result = self.run_video(*flags)
                self.assertEqual((result.returncode, result.stdout), (2 if case == 'cache' else 1, ''), result.stderr)
                self.assertIn(reason, result.stderr)
                self.assertNotRegex(result.stderr, 'vulkan_init|encoder_start')
                self.assertEqual(set(self.root.iterdir()), initial)

    def test_projected_jpeg_uses_its_own_atlas_slot_and_world_uv_axes(self):
        self.use_software()
        self.capture_rgb()
        _, tint = self.author_texture()
        jpeg = self.root/'paint.jpg'
        # Make JPEG unlike PNG so a wrong material slot cannot pass.
        subprocess.run([FFMPEG, '-v', 'error', '-threads', '1', '-i', self.root/'paint.png',
                        '-vf', 'negate', '-frames:v', '1', '-c:v', 'mjpeg', '-threads', '1',
                        '-pix_fmt', 'yuvj444p', '-q:v', '2', '-update', '1', jpeg], check=True, timeout=30)
        texels = subprocess.check_output([FFMPEG, '-v', 'error', '-threads', '1', '-i', jpeg,
                                          '-threads', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], timeout=30)
        self.assertEqual(len(texels), 27)
        self.project['textures']['Jpeg'] = 'paint.jpg'
        self.project['materials']['Gray']['texture'] = 'Jpeg'
        self.project['materials']['Caster'] = dict(texture='Paint')
        self.project['nodes'].append(dict(name='Cast', material='Caster', uv_axes='xy'))
        for axes in ('xz', 'yz'):
            self.project['nodes'][3]['uv_axes'] = axes
            for backend in ('vulkan-software', 'egl-software'):
                with self.subTest(axes=axes, backend=backend):
                    raw, decoded, _ = self.render(f'{axes}-{backend}', [.3, -.9], '--shots',
                                                  '--time', '.375', '--end', '.625', backend=backend)
                    self.check_pixels(raw, decoded, [.3, -.9], (texels, tint))

    def test_work_limit_charges_directional_map_and_all_six_cube_faces(self):
        self.use_software()
        self.env.update(VK_DRIVER_FILES='/nonexistent/icd.json', VK_ICD_FILENAMES='/nonexistent/icd.json')
        self.project.update(fps=25, duration=100)
        del self.project['shots']
        with (self.root/'lit.bf').open('a') as f:
            for i in range(998):
                f.write(f'box Extra{i} 1 1 1\n')
        # 1,000 boxes × 12 triangles × (2,493 camera + seven shadow draws).
        fit = self.run_video('--camera', 'A', '--end', '99.72')
        over = self.run_video('--camera', 'A', '--end', '99.76')
        for result in (fit, over):
            self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
            self.assertNotIn('encoder_start', result.stderr)
        self.assertIn('vulkan_init', fit.stderr)
        self.assertIn('triangle work limit exceeded', over.stderr)
        self.assertNotIn('vulkan_init', over.stderr)
        self.assertFalse((self.root/'never.mp4').exists())

    def test_frozen_pr107_module_and_unmodified_single_light_lanes(self):
        self.use_software()
        baseline = os.getenv('BLOODFORGE_TEST_PROJECT_MIXED_BASELINE')
        if not baseline:
            self.skipTest('set BLOODFORGE_TEST_PROJECT_MIXED_BASELINE to the frozen PR107 CLI beside its module')
        self.capture_rgb()
        self.author_texture()
        old_module_dir = self.root/'old-module'
        old_module_dir.mkdir()
        new_cli_old_module = old_module_dir/'bloodforge'
        shutil.copy2(BIN, new_cli_old_module)
        shutil.copy2(Path(baseline).with_name('bloodforge-vulkan-v1.so'), old_module_dir)
        args = ('--shots', '--time', '.25', '--end', '.75')
        old_mixed = self.run_video(*args, binary=new_cli_old_module)
        self.assertEqual((old_mixed.returncode, old_mixed.stdout), (1, ''), old_mixed.stderr)
        self.assertIn('lacks the mixed lit Color shadow ABI', old_mixed.stderr)
        self.assertNotIn('encoder_start', old_mixed.stderr)
        self.assertFalse((self.root/'never.mp4').exists())
        original = json.dumps(self.project)
        for kind, light_index in (('directional', 5), ('point', 7)):
            self.project = json.loads(original)
            del self.project['nodes'][light_index]['light']
            if kind == 'point':
                self.project['tracks'].append(dict(node='SunRig', path='translation', frames=[0, 7],
                                                   values=[[2, 0, -3], [2.1, .3, -3]]))
            receipts = []
            for name, binary in (('base', baseline), ('new', BIN), ('old-module', new_cli_old_module)):
                filename = f'{kind}-{name}.mp4'
                result = self.run_video(*args, output=filename, binary=binary)
                self.assertEqual((result.returncode, result.stdout), (0, filename+'\n'), result.stderr)
                self.assertIn('Vulkan software: llvmpipe', result.stderr)
                receipts.append(((self.root/filename).read_bytes(), (self.root/'rgb.capture').read_bytes()))
            self.assertTrue(all(receipt == receipts[0] for receipt in receipts[1:]), kind)

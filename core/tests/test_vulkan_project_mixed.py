"""Two-light Stage Vulkan MP4: independent world-space rays and saved clock."""
from fractions import Fraction
import json
import math
import os
from pathlib import Path
import re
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

    def render(self, label, cameras, *args, backend='vulkan-software', motion=False):
        output = label + '.mp4'
        result = self.run_video(*args, output=output, backend=backend)
        self.assertEqual((result.returncode, result.stdout), (0, output+'\n'), result.stderr)
        vk = backend == 'vulkan-software'
        self.assertIn('Vulkan software: llvmpipe' if vk else 'llvmpipe', result.stderr)
        lane = 'project' if motion else 'static project'
        self.assertIn(f'one {lane} directional light and one {lane} point light' if vk else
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
        return raw, decoded, result

    def check_pixels(self, raw, decoded, poses, texture):
        default_point = self.project['nodes'][5]['light']
        default_sun = self.project['nodes'][7]['light']
        shift = self.project['nodes'][2]['translation']
        a, b = self.project['nodes'][3].get('uv_axes', 'xy')
        solid = self.linear(round(255*self.srgb(.45))/255)
        totals = dict(sun_block=0, point_block=0, both_lit=0, outside=0)
        for i, pose in enumerate(poses):
            camera, direction, origin, caster, sun, point = (pose if isinstance(pose, tuple) else
                (pose, (0, .6, .8), (2, 0, -3), (1.15, .12, -3.85), default_sun, default_point))
            regions = dict(sun_block=0, point_block=0, both_lit=0, outside=0)
            for y in range(H):
                for x in range(W):
                    depth = 4.8-shift[2]
                    wx = camera + depth*(x+.5-W/2)/(H/2)/math.sqrt(3)
                    wy = depth*(H/2-y-.5)/(H/2)/math.sqrt(3)
                    world = (wx, wy, -depth)
                    if abs(wx-shift[0]) > 2.65 or abs(wy-shift[1]) > 1.25:
                        continue
                    if self.hits_box((camera, 0, 0), world, .08, caster):
                        continue
                    # Direction is toward the source: the inverse of look_at.
                    sun_end = tuple(w + 5*d for w, d in zip(world, direction))
                    shadow = [self.hits_box(src, dst, -.045, caster) for src, dst in
                              ((world, sun_end), (origin, world))]
                    if any(not known and self.hits_box(src, dst, .065, caster) for known, (src, dst) in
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
                    ws = 0 if shadow[0] else abs(direction[2])*sun['intensity']
                    wp = 0 if shadow[1] or (r and d >= r) else (depth+origin[2])/d**3*point['intensity']
                    if r and wp:
                        wp *= (1-(d/r)**4)**2
                    p = i*STRIDE + 3*(y*W+x)
                    uvw = dict(x=(wx-shift[0]+3)/6, y=(wy-shift[1]+1.5)/3, z=1)
                    for c in range(3):
                        base = self.sample_tinted_png(*texture, uvw[a], uvw[b], c) if texture else solid
                        expect = round(255*self.srgb(min(1, base*(.39 + ws*sun['color'][c] + wp*point['color'][c]))))
                        self.assertAlmostEqual(raw[p+c], expect, delta=2, msg=(i, x, y, shadow, c))
                        if not self.hits_box((camera, 0, 0), world, .24, caster):
                            self.assertAlmostEqual(decoded[p+c], expect, delta=28, msg=(i, x, y, shadow, c))
            for kind, count in regions.items():
                totals[kind] += count
            if not isinstance(pose, tuple):
                for kind in ('sun_block', 'point_block', 'both_lit') + (('outside',) if point.get('range') else ()):
                    self.assertGreater(regions[kind], 6, (i, regions))
        for kind in ('sun_block', 'point_block', 'both_lit') + (('outside',) if default_point.get('range') else ()):
            self.assertGreater(totals[kind], 6, totals)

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

    def author_mixed_motion(self):
        self.project['nodes'].extend([dict(name='CasterRig'), dict(name='Cast', parent='CasterRig')])
        for node, path, frame, before, after in (
            ('DirectionalRig', 'translation', 2, [0, 0, 0], [.25, 0, 0]),
            ('Directional', 'light.intensity', 3, .62, .37),
            ('Sun', 'light.color', 3, [.25, .5, 1], [.7, .35, .8]),
            ('DirectionalRig', 'rotation', 5, [-.316227766, 0, 0, .948683298], [.316227766, 0, 0, .948683298]),
            ('Sun', 'rotation', 5, [0, 0, 0, 1], [0, 0, 1, 0]),
            ('SunRig', 'translation', 6, [2, 0, -3], [2.12, .52, -3]),
            ('CasterRig', 'translation', 7, [0, 0, 0], [.08, .39, 0]),
        ):
            self.project['tracks'].append(dict(node=node, path=path, frames=[0, frame],
                                               values=[before, after], interpolation='STEP'))
        del self.project['nodes'][6]['look_at']
        self.project['nodes'][6]['rotation'] = [-.316227766, 0, 0, .948683298]

    def test_animated_mixed_clip_updates_only_the_affected_maps(self):
        self.use_software()
        self.capture_rgb()
        self.author_mixed_motion()
        self.env.update(LD_PRELOAD=str(self.build_wait_shim()), BF_TEST_VULKAN_WAIT_SUBMIT='100',
                        BF_TEST_VULKAN_TRACE_LIT_MAPS='1')
        for material in ('solid', 'texture'):
            texture = self.author_texture() if material == 'texture' else None
            if texture:
                del self.project['nodes'][5]['light']['range']
            poses = [(i/10 if i < 4 else -.9, (0, .6 if i < 5 else -.6, .8),
                      (2, 0, -3) if i < 6 else (2.12, .52, -3),
                      (1.15, .12, -3.85) if i < 7 else (1.23, .51, -3.85),
                      dict(self.project['nodes'][7]['light'], intensity=.62 if i < 3 else .37),
                      dict(self.project['nodes'][5]['light'], color=[.25, .5, 1] if i < 3 else [.7, .35, .8]))
                     for i in range(8)]
            args = ('--shots', '--time', '.125', '--end', '1')
            raw, decoded, result = self.render(f'{material}-motion', poses[1:], *args, motion=True)
            log = result.stderr
            self.check_pixels(raw, decoded, poses[1:], texture)
            cam = (0, 0, 1)
            maps = [(1, 6, 0), cam, cam, cam, cam, (1, 0, 0), cam, (0, 6, 0), cam, (1, 6, 0), cam]
            self.assertEqual([tuple(map(int, match)) for match in re.findall(
                r'wait inject: maps (\d+) directional (\d+) cube (\d+) camera (\d+)', log)],
                [(i, *m) for i, m in enumerate(maps, 1)], log)
            self.assertEqual([int(n) for n in re.findall(r'wait inject: submit \d+ \((\d+) nonempty draws\)', log)],
                             [sum(m) for m in maps], log)
            self.assertEqual([r['frame'] for r in records(result, 'timing')
                              if r['stage'] == 'vulkan_mixed_update'], [2, 4, 5, 6])
            full, _, _ = self.render(f'{material}-motion-full', poses, '--shots', motion=True)
            self.assertEqual(raw, full[STRIDE:])
            egl, decoded_egl, _ = self.render(f'{material}-motion-egl', poses[1:], *args, backend='egl-software')
            self.check_pixels(egl, decoded_egl, poses[1:], texture)
            named = [((i+.5)/10, *poses[i][1:]) for i in range(2, 8)]
            for backend in ('vulkan-software', 'egl-software'):
                raw_named, decoded_named, _ = self.render(f'{material}-named-{backend}', named, '--camera', 'A',
                    '--time', '.3125', '--end', '1', backend=backend, motion=True)
                self.check_pixels(raw_named, decoded_named, named, texture)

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

    def test_late_map_faults_do_not_encode_failed_frames_or_publish(self):
        self.use_software()
        self.author_mixed_motion()
        self.author_texture()
        (self.tools/'ffmpeg').symlink_to(FFMPEG)
        self.env.update(LD_PRELOAD=str(self.build_wait_shim()), BF_TEST_VULKAN_TRACE_LIT_MAPS='1')
        self.scene.touch()
        initial = set(self.root.iterdir())
        for submit, written, directional, cube in ((6, 4, 1, 0), (8, 5, 0, 6), (10, 6, 1, 6)):
            for fault in ('pending', 'recover'):
                with self.subTest(submit=submit, fault=fault):
                    self.env.update(BF_TEST_VULKAN_WAIT_MODE=fault, BF_TEST_VULKAN_WAIT_SUBMIT=str(submit))
                    result = self.run_video('--shots', '--time', '.125', '--end', '1')
                    log = result.stderr
                    self.assertEqual((result.returncode, result.stdout), (1, ''), log)
                    self.assertIn('Vulkan software: llvmpipe', log)
                    self.assertIn(f'wait inject: maps {submit} directional {directional} cube {cube} camera 0', log)
                    self.assertIn('recovery fence timeout 100000000 ns', log)
                    self.assertNotRegex(log, rf'EARLY|wait inject: submit {submit+1}\b')
                    if fault == 'pending':
                        self.assertIn('real fence not ready before wait 2', log)
                        self.assertIn('pending at process exit, module resident=1', log)
                        self.assertNotIn('destroy device', log)
                    else:
                        self.assertIn('real recovery wait 2 => 0', log)
                        self.assertIn('destroy device after 2 wait attempts', log)
                    timing = records(result, 'timing')
                    self.assertEqual([r['frame'] for r in timing if r['stage'] == 'encoder_write' and r['ok']],
                                     list(range(written)))
                    self.assertEqual([r['frame'] for r in timing if r['stage'] == 'vulkan_mixed_update' and not r['ok']],
                                     [written])
                    self.assertEqual(set(self.root.iterdir()), initial)

    def test_validation_on_solid_and_textured_mixed_descriptors(self):
        if os.getenv('BLOODFORGE_TEST_VULKAN_VALIDATION') != '1':
            self.skipTest('set BLOODFORGE_TEST_VULKAN_VALIDATION=1 with Khronos validation installed')
        self.use_software()
        self.author_mixed_motion()
        (self.tools/'ffmpeg').symlink_to(FFMPEG)
        for key in ('VK_LAYER_PATH', 'LD_LIBRARY_PATH'):
            if key in os.environ:
                self.env[key] = os.environ[key]
        layer = 'VK_LAYER_KHRONOS_validation'
        self.env.update(VK_INSTANCE_LAYERS=layer, VK_LOADER_DEBUG='error,layer')
        for material in ('solid', 'texture'):
            if material == 'texture':
                self.author_texture()
            result = self.run_video('--shots', '--time', '.125', '--end', '1', output=f'{material}.mp4')
            log = result.stderr + '\n' + result.stdout
            self.assertRegex(result.stderr, rf'Insert(?:ed)? device layer "?{layer}\b', log)
            self.assertNotRegex(log, r'Validation Error|\(ERROR /|ERROR\s*\|', log)
            self.assertEqual((result.returncode, result.stdout), (0, f'{material}.mp4\n'), log)
            self.assertIn('Vulkan software: llvmpipe', result.stderr)

    def test_rejects_unsupported_inputs_before_vulkan(self):
        self.scene.touch()
        initial = set(self.root.iterdir())
        original = json.dumps(self.project)
        for case, reason in (('three', 'no other lights'), ('spot', 'no other lights'),
                             ('negative-range', 'invalid light range'), ('alpha', 'requires opaque materials'),
                             ('cache', '--shot-cache requires')):
            with self.subTest(case=case):
                self.project = json.loads(original)
                flags = ('--shots', '--end', '.125')
                if case == 'three':
                    self.project['nodes'].append(dict(name='Extra', light=dict(type='directional')))
                elif case == 'spot':
                    self.project['nodes'][5]['light']['type'] = 'spot'
                elif case == 'negative-range':
                    self.project['nodes'][5]['light']['range'] = -1
                elif case == 'alpha':
                    self.project['materials']['Gray']['base_color'][3] = .5
                elif case == 'cache':
                    flags += ('--shot-cache', 'cache')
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

        tracks = self.project['tracks'][:]
        # 12,000 triangles permit exactly 2,500 camera+shadow passes.
        for node, path, values, last_fit in (
            ('Directional', 'light.intensity', [0, 1], 2493),
            ('DirectionalRig', 'rotation', [[0, 0, 0, 1], [1, 0, 0, 0]], 1247),
            ('SunRig', 'translation', [[2, 0, -3], [3, 0, -3]], 357),
            ('Rig', 'translation', [[0, 0, -.2], [1, 0, -.2]], 312),
        ):
            with self.subTest(node=node, path=path):
                if node == 'DirectionalRig':
                    self.project['nodes'][6].pop('look_at')
                self.project['tracks'] = tracks + [dict(node=node, path=path, frames=[0, 7], values=values)]
                fit = self.run_video('--camera', 'A', '--end', f'{last_fit/25:.2f}')
                over = self.run_video('--camera', 'A', '--end', f'{(last_fit+1)/25:.2f}')
                for result in (fit, over):
                    self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
                    self.assertNotIn('encoder_start', result.stderr)
                self.assertIn('vulkan_init', fit.stderr)
                self.assertIn('triangle work limit exceeded', over.stderr)
                self.assertNotIn('vulkan_init', over.stderr)
                self.assertFalse((self.root/'never.mp4').exists())

    def test_frozen_pr108_static_and_single_light_byte_parity(self):
        self.use_software()
        baseline = os.getenv('BLOODFORGE_TEST_PROJECT_MIXED_MOTION_BASELINE')
        if not baseline:
            self.skipTest('set BLOODFORGE_TEST_PROJECT_MIXED_MOTION_BASELINE to the frozen PR108 CLI beside its module')
        self.capture_rgb()
        old_module_dir = self.root/'old-module'
        old_module_dir.mkdir()
        new_cli_old_module = old_module_dir/'bloodforge'
        shutil.copy2(BIN, new_cli_old_module)
        shutil.copy2(Path(baseline).with_name('bloodforge-vulkan-v1.so'), old_module_dir)
        original = json.dumps(self.project)
        args = ('--shots', '--time', '.25', '--end', '.75')
        for material in ('solid', 'texture'):
            for lane in ('mixed', 'point', 'directional'):
                self.project = json.loads(original)
                if material == 'texture':
                    self.author_texture()
                if lane == 'point':
                    del self.project['nodes'][7]['light']
                    self.project['tracks'].append(dict(node='SunRig', path='translation', frames=[0, 7],
                                                       values=[[2, 0, -3], [2.1, .3, -3]]))
                elif lane == 'directional':
                    del self.project['nodes'][5]['light']
                    self.project['tracks'].append(dict(node='Rig', path='translation', frames=[0, 7],
                                                       values=[[0, 0, -.2], [.1, .3, -.2]]))
                receipts = []
                for name, binary in (('base', baseline), ('new', BIN), ('old-module', new_cli_old_module)):
                    output = f'{material}-{lane}-{name}.mp4'
                    result = self.run_video(*args, output=output, binary=binary)
                    self.assertEqual((result.returncode, result.stdout), (0, output+'\n'), result.stderr)
                    self.assertIn('Vulkan software: llvmpipe', result.stderr)
                    receipts.append(((self.root/output).read_bytes(), (self.root/'rgb.capture').read_bytes()))
                self.assertTrue(all(receipt == receipts[0] for receipt in receipts[1:]), (material, lane))
        self.project = json.loads(original)
        self.author_mixed_motion()
        result = self.run_video(*args, binary=new_cli_old_module)
        self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
        self.assertIn('lacks the lit Color mixed shadow update ABI', result.stderr)
        self.assertNotIn('encoder_start', result.stderr)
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

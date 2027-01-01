"""Opt-in Vulkan Clay CLI; opt-in software run uses a named ICD."""
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from test_blend_preview import saved_scene
from test_fixed_clay import BACKGROUND, ORACLE, SAVED, SAVED_PNG_SHA256, SOURCE, decode
from test_blender45_inspect import BIN, FIXTURES
from test_preview import png_rgb

CC = shutil.which('cc')


class VulkanClayTests(unittest.TestCase):
    def run_snapshot(self, directory, *flags, output='still.png', binary=BIN,
                     source=SOURCE, icd=None):
        env = {'PATH': '/nonexistent'}
        if icd is not None:
            env.update(VK_DRIVER_FILES=icd, VK_ICD_FILENAMES=icd)
        return subprocess.run([binary, 'stage', 'snapshot', source, *flags, '-o', output],
                              cwd=directory, env=env, capture_output=True,
                              text=True, timeout=30)

    def test_software_vulkan_rasterizes_analytic_silhouette_and_occlusion(self):
        icd = os.environ.get('BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD')
        if not icd:
            self.skipTest('set BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD to the llvmpipe ICD')
        expected = json.loads(ORACLE.read_text())
        with tempfile.TemporaryDirectory() as directory:
            args = ('--clay', '--fixed-camera', expected['camera'], '--backend', 'vulkan-software')
            root = Path(directory)
            for name in ('still.png', 'repeat.png'):
                result = self.run_snapshot(root, *args, output=name, icd=icd)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, name + '\n')
                self.assertIn('Vulkan software', result.stderr)
                self.assertIn('llvmpipe', result.stderr)
            w, h, rgb = png_rgb(root / 'still.png')
            self.assertEqual((w, h), (expected['width'], expected['height']))
            pixels = [rgb[i:i+3] for i in range(0, len(rgb), 3)]
            mask = [p != BACKGROUND for p in pixels]
            ref = decode(expected['mask'])
            changes = [i for i, inside in enumerate(mask) if inside != bool(ref[i])]
            # Vulkan's subpixel snapping/edge rule is not the Blender oracle's
            # analytic floating-point inclusion rule. Admit only silhouette
            # boundary differences, never interior holes or shifted coverage.
            self.assertLessEqual(len(changes), 4)
            for i in changes:
                x, y = i % w, i // w
                nearby = {ref[yy*w+xx] for yy in range(max(0, y-1), min(h, y+2))
                          for xx in range(max(0, x-1), min(w, x+2))}
                self.assertEqual(nearby, {0, 1}, f'non-edge change at {(x, y)}')
            shades = decode(expected['overlap_shades'])
            self.assertGreater(sum(bool(s) for s in shades), 300)
            self.assertEqual([pixels[i] for i, s in enumerate(shades) if s],
                             [bytes((s,)*3) for s in shades if s])
            self.assertEqual((root / 'still.png').read_bytes(), (root / 'repeat.png').read_bytes())

    def test_software_vulkan_keeps_geometry_with_smallest_saved_near_plane(self):
        icd = os.environ.get('BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD')
        if not icd:
            self.skipTest('set BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD to the llvmpipe ICD')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'scene.blend'
            control = root / 'control.blend'
            source.write_bytes(saved_scene(camera_near=2.0**-149))
            control.write_bytes(saved_scene())
            args = ('--clay', '--backend', 'vulkan-software')
            for name, scene, flags in (('cpu.png', source, ('--clay',)),
                                       ('control.png', control, args), ('tiny.png', source, args)):
                result = self.run_snapshot(root, *flags, source=scene, output=name, icd=icd)
                self.assertEqual(result.returncode, 0, result.stderr)
            counts = {}
            for name in ('cpu.png', 'control.png', 'tiny.png'):
                _, _, rgb = png_rgb(root / name)
                counts[name] = sum(rgb[i:i+3] != BACKGROUND for i in range(0, len(rgb), 3))
            self.assertEqual(counts['cpu.png'], 1011)
            self.assertGreater(counts['control.png'], 1000)
            self.assertEqual(counts['tiny.png'], counts['control.png'], counts)
            self.assertEqual(png_rgb(root / 'tiny.png'), png_rgb(root / 'control.png'))

    def test_software_vulkan_refuses_unrepresentable_depth_range_without_output(self):
        icd = os.environ.get('BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD')
        if not icd:
            self.skipTest('set BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD to the llvmpipe ICD')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'wide.blend'
            near = 2.0**-149
            # One visible face spans from the near plane to z=1; the other is at z=4.
            triangle = [(-near, 0, -near), (.4, .5, -1), (.4, -.5, -1)]
            source.write_bytes(saved_scene(camera_near=near, corner_triangle=triangle))
            cpu = self.run_snapshot(root, '--clay', source=source, output='cpu.png')
            self.assertEqual(cpu.returncode, 0, cpu.stderr)
            _, _, rgb = png_rgb(root / 'cpu.png')
            self.assertGreater(sum(rgb[i:i+3] != BACKGROUND for i in range(0, len(rgb), 3)), 1011)
            result = self.run_snapshot(root, '--clay', '--backend', 'vulkan-software',
                                       source=source, icd=icd)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn('Vulkan Clay depth range cannot be represented with normal D32 depths', result.stderr)
            self.assertEqual(result.stdout, '')
            self.assertEqual({p.name for p in root.iterdir()}, {'wide.blend', 'cpu.png'})

    def test_software_vulkan_preserves_interpolated_depth_winners_with_tiny_near_plane(self):
        icd = os.environ.get('BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD')
        if not icd:
            self.skipTest('set BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD to the llvmpipe ICD')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            scene = root / 'crossing.blend'
            # Positive view depth z=4+x/2 crosses the concave face at z=4.
            triangle = [(-2, -1.5, -3), (2, -1.5, -5), (0, 1, -4)]
            for name, near in (('control.png', .1), ('tiny.png', 2.0**-149)):
                scene.write_bytes(saved_scene(camera_near=near, corner_triangle=triangle))
                result = self.run_snapshot(root, '--clay', '--backend', 'vulkan-software',
                                           source=scene, output=name, icd=icd)
                self.assertEqual(result.returncode, 0, result.stderr)
                w, h, rgb = png_rgb(root / name)
                self.assertEqual((w, h), (80, 60))
                # Both pixel-center rays intersect both faces. The slope
                # wins on the left (shade 179), the flat face on the right (209).
                for x, gray in ((30, 179), (50, 209)):
                    i = 3*(40*w + x)
                    self.assertEqual(rgb[i:i+3], bytes((gray,)*3), (name, x))
            self.assertEqual(png_rgb(root / 'tiny.png'), png_rgb(root / 'control.png'))

    def test_hardware_vulkan_rejects_software_icd_without_publishing(self):
        icd = os.environ.get('BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD')
        if not icd:
            self.skipTest('set BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD to the llvmpipe ICD')
        with tempfile.TemporaryDirectory() as directory:
            result = self.run_snapshot(directory, '--clay', '--backend', 'vulkan', source=SAVED, icd=icd)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn('no eligible Vulkan hardware device', result.stderr)
            self.assertEqual(result.stdout, '')
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_vulkan_options_refuse_other_modes_before_output(self):
        with tempfile.TemporaryDirectory() as directory:
            for command, source, mode, error in (
                ('snapshot', FIXTURES / 'nested.bfs.json', '--color', 'unsupported native preview option'),
                ('video', FIXTURES / 'nested.bfs.json', '--layout', 'Vulkan requires an explicit project --clay video mode'),
                ('video', FIXTURES / 'nested.bfs.json', '--color', 'unsupported native preview option'),
                ('video', FIXTURES / 'nested.bfs.json', '--lit-color', 'Vulkan requires an explicit project --clay video mode'),
                ('video', SAVED, '--layout', 'Vulkan requires an explicit .blend --clay, --color or --lit-color video mode'),
            ):
                with self.subTest(command=command, source=source, mode=mode):
                    result = subprocess.run([BIN, 'stage', command, source, mode, '--backend', 'vulkan',
                                             '-o', 'unused.png'], cwd=directory, env={'PATH': '/nonexistent'},
                                            capture_output=True, text=True, timeout=20)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn(error, result.stderr)
                    self.assertEqual(result.stdout, '')
                    self.assertEqual(list(Path(directory).iterdir()), [])

    def test_vulkan_lit_refuses_legacy_save_before_loading_module(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run([BIN, 'stage', 'video', SAVED, '--lit-color', '--backend', 'vulkan',
                                     '-o', 'unused.mp4'], cwd=directory, env={'PATH': '/nonexistent'},
                                    capture_output=True, text=True, timeout=20)
            self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
            self.assertIn('requires a Blender 5.2 save', result.stderr)
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_missing_vulkan_module_fails_without_output_and_cpu_still_works(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            binary = root / 'bloodforge'
            binary.write_bytes(Path(BIN).resolve().read_bytes())
            binary.chmod(0o700)
            result = self.run_snapshot(root, '--clay', '--backend', 'vulkan', binary=binary, source=SAVED)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn('optional Vulkan module unavailable', result.stderr)
            self.assertEqual(result.stdout, '')
            self.assertEqual(list(root.iterdir()), [binary])
            cpu = self.run_snapshot(root, '--clay', binary=binary, source=SAVED)
            self.assertEqual(cpu.returncode, 0, cpu.stderr)
            self.assertEqual(hashlib.sha256((root / 'still.png').read_bytes()).hexdigest(),
                             SAVED_PNG_SHA256)

    @unittest.skipUnless(sys.platform == 'linux' and CC, 'requires Linux and a C compiler')
    def test_vulkan_module_with_missing_dependency_reports_load_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            dependency = root / 'libbf_vulkan_test_dependency.so'
            subprocess.run([CC, '-shared', '-fPIC', '-x', 'c', '-', '-o', dependency],
                           input='int dependency(void) { return 1; }', text=True, check=True)
            self.check_vulkan_module_failure(
                root, 'int dependency(void); int bf_vulkan_draw_v1(void) { return dependency(); }',
                ['-Wl,-z,defs', '-Wl,-rpath,$ORIGIN', '-L', root, '-lbf_vulkan_test_dependency'],
                'could not load optional Vulkan module', remove_after_link=dependency)

    @unittest.skipUnless(sys.platform == 'linux' and CC, 'requires Linux and a C compiler')
    def test_vulkan_module_without_draw_symbol_reports_abi_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            self.check_vulkan_module_failure(
                Path(directory), 'int another_symbol(void) { return 1; }', [],
                'optional Vulkan module lacks the required draw ABI')

    def check_vulkan_module_failure(self, root, code, link_flags, message, remove_after_link=None):
        binary = root / 'bloodforge'
        shutil.copyfile(BIN, binary)
        binary.chmod(0o700)
        module = root / 'bloodforge-vulkan-v1.so'
        subprocess.run([CC, '-shared', '-fPIC', '-x', 'c', '-', '-o', module, *link_flags],
                       input=code, text=True, check=True)
        if remove_after_link is not None:
            remove_after_link.unlink()
        result = self.run_snapshot(root, '--clay', '--backend', 'vulkan', binary=binary, source=SAVED)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(message, result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertEqual(set(root.iterdir()), {binary, module})

    def project(self, root, geometry, camera=None, **scene):
        source = root / 'scene.BFS.JSON'
        (root / 'scene.bf').write_text(geometry)
        scene.setdefault('nodes', [{'name': 'Cam', 'camera': camera or {}}])
        source.write_text(json.dumps(dict(version=1, geometry='scene.bf', **scene)))
        return source

    def software_icd(self):
        icd = os.environ.get('BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD')
        if not icd:
            self.skipTest('set BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD to the llvmpipe ICD')
        return icd

    def test_project_software_vulkan_samples_named_camera_and_clipped_geometry(self):
        icd = self.software_icd()
        w, h = 97, 61
        optics = dict(yfov_degrees=60, znear=1.4, zfar=6)
        near = 'box Near 1.6 0.9 0.24\nrotate Near 0 40 0\nmove Near 0 0.19 -1.65\n'
        far = 'box Far 3 2 0.2\nmove Far 0 -0.12 -4\n'
        outside = 'box Beyond 40 40 0.1\nmove Beyond 0 0 -7\n'

        def hit(ray, center, size, angle):
            # Intersect the original box faces in local space, not triangles
            # from either renderer. A ray clipped after entry can still exit.
            s, c = math.sin(math.radians(angle)), math.cos(math.radians(angle))
            def local(v):
                x, y, z = v
                return c*x - s*z, y, s*x + c*z
            origin = local(tuple(-v for v in center))
            direction = local(ray)
            best = optics['zfar']
            shade = 0
            for axis in range(3):
                for sign in (-1, 1):
                    if direction[axis] == 0:
                        continue
                    z = (sign*size[axis]/2 - origin[axis])/direction[axis]
                    if not optics['znear'] <= z < best:
                        continue
                    if any(abs(origin[j] + z*direction[j]) > size[j]/2
                           for j in range(3) if j != axis):
                        continue
                    light = sign * (-.334*c - .835*s, .459, -.334*s + .835*c)[axis]
                    best, shade = z, int(105 + 125*max(0, light))
            return best, bytes([shade])*3 if shade else BACKGROUND

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            scene = dict(fps=4, duration=1, nodes=[
                dict(name='Cam', parent='Rig', camera=optics), dict(name='Rig'),
                dict(name='Other', translation=[30, 0, 0], camera=optics),
                dict(name='Near', parent='Mover'), dict(name='Mover')],
                shots=[dict(id='other', camera='Other', start=0, end=4)], tracks=[
                    dict(node='Rig', path='translation', interpolation='STEP',
                         times=[0, .5], values=[[.13, 0, 0], [-.17, 0, 0]]),
                    dict(node='Mover', path='translation',
                         times=[0, 1], values=[[-.6, 0, 0], [.8, 0, 0]])])
            frames = []
            for i, (time, mover, cam) in enumerate(((0, -.6, .13), (.625, .275, -.17))):
                renders = []
                for j, geometry in enumerate((near + far, far + near)):
                    source = self.project(root, geometry + outside, **scene)
                    name = f'{i}-{j}.png'
                    result = self.run_snapshot(root, '--clay', '--camera', 'Cam', '--time', str(time),
                                               '--width', str(w), '--height', str(h),
                                               '--backend', 'vulkan-software', output=name,
                                               source=source, icd=icd)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout, name + '\n')
                    self.assertIn('Vulkan software: llvmpipe', result.stderr)
                    width, height, rgb = png_rgb(root / name)
                    self.assertEqual((width, height), (w, h))
                    renders.append(rgb)
                self.assertEqual(*renders)
                frames.append(renders[0])
                expected = []
                overlaps = 0
                for y in range(h):
                    for x in range(w):
                        ray = ((2*x + 1 - w)/(h*math.sqrt(3)),
                               (h - 2*y - 1)/(h*math.sqrt(3)), -1)
                        a = hit(ray, (mover - cam, .19, -1.65), (1.6, .9, .24), 40)
                        b = hit(ray, (-cam, -.12, -4), (3, 2, .2), 0)
                        if a[1] != BACKGROUND and b[1] != BACKGROUND:
                            self.assertLess(a[0], b[0])
                            overlaps += 1
                        expected.append(min(a, b)[1])
                self.assertGreater(overlaps, 100)
                differences = []
                for p, ref in enumerate(expected):
                    if renders[0][3*p:3*p+3] == ref:
                        continue
                    x, y = p % w, p // w
                    nearby = {expected[yy*w+xx] for yy in range(max(0, y-1), min(h, y+2))
                              for xx in range(max(0, x-1), min(w, x+2))}
                    self.assertGreater(len(nearby), 1, f'interior difference at {(x, y)}')
                    self.assertIn(renders[0][3*p:3*p+3], nearby)
                    differences.append((x, y))
                self.assertLessEqual(len(differences), 4, differences)
            self.assertNotEqual(*frames)

    def test_project_vulkan_keeps_first_face_at_exact_depth_tie(self):
        icd = self.software_icd()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            # At the near plane one box exits and the other enters, so
            # their coincident faces have opposite normals and shades.
            near = 'box Near 1 1 0.5\nmove Near 0 0 -1.75\n'
            far = 'box Far 1 1 0.5\nmove Far 0 0 -2.25\n'
            for geometry, shade in ((near + far, 105), (far + near, 209)):
                source = self.project(root, geometry, dict(znear=2, zfar=4))
                result = self.run_snapshot(root, '--clay', '--camera', 'Cam', '--backend', 'vulkan-software',
                                           '--width', '97', '--height', '61', source=source, icd=icd)
                self.assertEqual(result.returncode, 0, result.stderr)
                output = root / 'still.png'
                w, h, rgb = png_rgb(output)
                i = 3*((h//2)*w + w//2)
                self.assertEqual(rgb[i:i+3], bytes([shade])*3)
                output.unlink()

    def test_project_vulkan_keeps_visible_box_with_tiny_near_plane(self):
        icd = self.software_icd()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            frames = []
            for near, name in ((.1, 'control.png'), (1e-60, 'tiny.png')):
                source = self.project(root, 'box Box 1 1 1\nmove Box 0 0 -3\n', dict(znear=near))
                result = self.run_snapshot(root, '--clay', '--camera', 'Cam', '--backend', 'vulkan-software',
                                           '--width', '97', '--height', '61', output=name, source=source, icd=icd)
                self.assertEqual(result.returncode, 0, result.stderr)
                frames.append(png_rgb(root / name)[2])
            self.assertIn(bytes([209])*3, frames[0])
            self.assertEqual(*frames)

    def test_project_vulkan_usage_and_scene_refusals_publish_nothing(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            scene = self.project(root, 'box Box 1 1 1\nmove Box 0 0 -3\n', duration=1)
            initial = set(root.iterdir())
            for flags, code, diagnostic in (
                (('--camera', 'Cam'), 2, 'requires an explicit --clay snapshot'),
                (('--clay',), 2, 'specify --camera NAME'),
                (('--clay', '--camera', 'Missing'), 1, 'unknown camera'),
                (('--clay', '--camera', 'Cam', '--time', '1.01'), 1, 'within the scene duration'),
                (('--clay', '--camera', 'Cam', '--fixed-camera', '0,0,0,1,0,0,45'), 2, 'unsupported native preview option'),
                (('--clay', '--shots'), 2, 'unsupported native preview option'),
                (('--clay', '--camera', 'Cam', '--backend', 'vulkan'), 2, 'duplicate option: --backend'),
            ):
                with self.subTest(flags=flags):
                    result = self.run_snapshot(root, *flags, '--backend', 'vulkan-software', source=scene)
                    self.assertEqual(result.returncode, code, result.stderr)
                    self.assertIn(diagnostic, result.stderr)
                    self.assertEqual(result.stdout, '')
                    self.assertEqual(set(root.iterdir()), initial)

    def test_project_vulkan_missing_module_and_no_clobber(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            scene = self.project(root, 'box Box 1 1 1\nmove Box 0 0 -3\n')
            binary = root / 'bloodforge'
            shutil.copyfile(BIN, binary)
            binary.chmod(0o700)
            original = set(root.iterdir())
            args = ('--clay', '--camera', 'Cam')
            result = self.run_snapshot(root, *args, '--backend', 'vulkan-software', binary=binary, source=scene)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn('optional Vulkan module unavailable', result.stderr)
            self.assertEqual(result.stdout, '')
            self.assertEqual(set(root.iterdir()), original)

            output = root / 'still.png'
            for dangling in (False, True):
                missing = root / 'missing'
                if dangling:
                    output.symlink_to(missing)
                else:
                    output.write_bytes(b'leave intact')
                result = self.run_snapshot(root, *args, '--backend', 'vulkan-software', binary=binary, source=scene)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn('output already exists', result.stderr)
                self.assertEqual(result.stdout, '')
                if dangling:
                    self.assertEqual(output.readlink(), missing)
                    self.assertFalse(missing.exists())
                else:
                    self.assertEqual(output.read_bytes(), b'leave intact')
                output.unlink()
                self.assertEqual(set(root.iterdir()), original)

            result = self.run_snapshot(root, *args, binary=binary, source=scene)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stderr, '')
            self.assertEqual(result.stdout, 'still.png\n')
            self.assertEqual(png_rgb(output)[:2], (640, 360))

    def test_project_vulkan_hardware_and_missing_icd_refuse_without_output(self):
        icd = self.software_icd()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            scene = self.project(root, 'box Box 1 1 1\nmove Box 0 0 -3\n')
            original = set(root.iterdir())
            for backend, manifest, error in (
                ('vulkan', icd, 'no eligible Vulkan hardware device'),
                ('vulkan-software', str(root / 'missing-icd.json'), 'vkCreateInstance'),
            ):
                result = self.run_snapshot(root, '--clay', '--camera', 'Cam', '--backend', backend,
                                           source=scene, icd=manifest)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn(error, result.stderr)
                self.assertEqual(result.stdout, '')
                self.assertEqual(set(root.iterdir()), original)

    def overlapping_project_faces(self, root, count):
        # Only the fronts lie on the far plane. At 1000x1000 each front
        # covers an 800x800 square, but is submitted as two triangles whose
        # bounding boxes each cover that whole square.
        geometry = ''.join(f'box Tile{i} 2.4 2.4 1\nmove Tile{i} 0 0 -2\n' for i in range(count))
        return self.project(root, geometry, dict(yfov_degrees=90, znear=1, zfar=1.5))

    def test_project_vulkan_admits_cpu_scanline_work_above_bbox_budget(self):
        icd = self.software_icd()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            args = ('--clay', '--camera', 'Cam', '--width', '1000', '--height', '1000')
            for count, name in ((1, 'single.png'), (120, 'cpu.png')):
                scene = self.overlapping_project_faces(root, count)
                cpu = self.run_snapshot(root, *args, source=scene, output=name)
                self.assertEqual(cpu.returncode, 0, cpu.stderr)
            cpu_png = (root / 'cpu.png').read_bytes()
            self.assertEqual(cpu_png, (root / 'single.png').read_bytes())
            result = self.run_snapshot(root, *args, '--backend', 'vulkan-software', source=scene, icd=icd)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('Vulkan software: llvmpipe', result.stderr)
            inside = bytes((209,)*3)
            middle = BACKGROUND * 100 + inside * 800 + BACKGROUND * 100
            expected = (BACKGROUND * 100000) + middle * 800 + (BACKGROUND * 100000)
            self.assertEqual(png_rgb(root / 'still.png'), (1000, 1000, expected))
            self.assertEqual((root / 'still.png').read_bytes(), cpu_png)

    def test_project_cpu_and_vulkan_refuse_over_budget_scanline_work_before_publication(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            # Each copy covers 640,000 pixels; >150M in total even without
            # conservative span slack, and without relying on depth writes.
            scene = self.overlapping_project_faces(root, 240)
            original = set(root.iterdir())
            args = ('--clay', '--camera', 'Cam', '--width', '1000', '--height', '1000')
            for backend in ((), ('--backend', 'vulkan-software')):
                with self.subTest(backend=backend):
                    result = self.run_snapshot(root, *args, *backend, source=scene,
                                               icd=str(root / 'missing-icd.json'))
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertEqual(result.stderr, 'bloodforge stage: preview raster work limit exceeded\n')
                    self.assertEqual(result.stdout, '')
                    self.assertEqual(set(root.iterdir()), original)

    def test_project_vulkan_vertex_storage_limit_is_separate_from_raster_work(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            # 1,048,576 triangles fit the CPU work budget at 64x64, but
            # exceed the optional module's contiguous vertex buffer cap.
            geometry = ''.join(f'torus T{i} 1 .2 256 256\nrotate T{i} 17 29 8\nmove T{i} 0 0 -10\n'
                               for i in range(8))
            scene = self.project(root, geometry)
            args = ('--clay', '--camera', 'Cam', '--width', '64', '--height', '64')
            cpu = self.run_snapshot(root, *args, source=scene, output='cpu.png')
            self.assertEqual(cpu.returncode, 0, cpu.stderr)
            self.assertEqual(png_rgb(root / 'cpu.png')[:2], (64, 64))
            original = set(root.iterdir())
            result = self.run_snapshot(root, *args, '--backend', 'vulkan-software', source=scene,
                                       icd=str(root / 'missing-icd.json'))
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn('Vulkan Clay snapshot vertex storage limit exceeded', result.stderr)
            self.assertEqual(result.stdout, '')
            self.assertEqual(set(root.iterdir()), original)

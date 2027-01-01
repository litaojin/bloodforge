"""Saved-frame Beauty through the real Vulkan compute module (opt-in ICD)."""
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest

from test_blend_beauty import BIN, FIXTURES
from test_preview import png_rgb


def display(value):
    value = max(0, value) / (1 + max(0, value))
    return round(255 * (12.92*value if value <= .0031308 else 1.055*value**(1/2.4)-.055))


@unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_ICD'), 'opt in with a Mesa ICD manifest')
class VulkanBlendBeauty(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.env = {'PATH': '/nonexistent', 'VK_ICD_FILENAMES': os.environ['BLOODFORGE_TEST_VULKAN_ICD']}
        for key in ('VK_INSTANCE_LAYERS', 'VK_LAYER_PATH', 'LD_LIBRARY_PATH'):
            if key in os.environ:
                self.env[key] = os.environ[key]

    def run_beauty(self, fixture, output, *extra, backend='vulkan-software', code=0, env=None, binary=BIN):
        flags = [] if backend is None else ['--backend', backend]
        source = fixture if isinstance(fixture, Path) else FIXTURES / f'beauty-{fixture}.blend'
        original = source.read_bytes()
        depth = [] if '--depth' in extra else ['--depth', '2']
        p = subprocess.run([binary, 'stage', 'beauty', source, '--spp', '32', *depth,
                            *flags, *extra, '-o', output], cwd=self.root,
                           env=self.env if env is None else env, capture_output=True, text=True, timeout=45)
        self.assertEqual(p.returncode, code, p.stderr)
        self.assertEqual(p.stdout, f'{output}\n' if not code else '')
        self.assertNotIn('Validation Error', p.stderr)
        self.assertEqual(source.read_bytes(), original)
        return p.stderr

    def test_saved_camera_hdr_emitter_and_secondary_hit(self):
        image = self.root / 'beauty.png'
        stderr = self.run_beauty('indirect', image)
        self.assertIn('llvmpipe', stderr)
        self.assertIn('saved frame 23', stderr)
        self.assertIn('Front', stderr)
        self.assertIn('completed compute/fence/readback', stderr)
        self.assertNotIn('CPU BVH path trace', stderr)
        w, h, rgb = png_rgb(image)
        self.assertEqual((w, h), (96, 64))

        def pixel(x, y):
            offset = 3*(y*w+x)
            return rgb[offset:offset+3]

        # From the authored camera and planes: (85,32) hits the black-base
        # card directly, (0,0) misses both, and the centered receiver
        # contains no emission or direct/World light. Its signal must bounce.
        self.assertEqual(tuple(pixel(85, 32)), tuple(map(display, (7, 3.15, .7))))
        self.assertEqual(tuple(pixel(0, 0)), (0, 0, 0))
        mean = [sum(values)/64 for values in zip(*(pixel(x, y) for y in range(28, 36) for x in range(44, 52)))]
        r, g, b = mean
        self.assertGreater(r, 50)
        self.assertGreater(r, g + 10)
        self.assertGreater(g, b + 15)
        repeat = self.root / 'repeat.png'
        self.run_beauty('indirect', repeat)
        self.assertEqual(image.read_bytes(), repeat.read_bytes())
        self.run_beauty('indirect', image, code=1)
        self.assertEqual(image.read_bytes(), repeat.read_bytes())
        self.assertEqual(set(self.root.iterdir()), {image, repeat})

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_BEAUTY_WITNESS_SO'), 'needs raw witness module')
    def test_completed_linear_hdr_precedes_the_legacy_display_transform(self):
        binary = self.root / 'bloodforge'
        shutil.copy2(BIN, binary)
        shutil.copy2(os.environ['BLOODFORGE_TEST_VULKAN_BEAUTY_WITNESS_SO'],
                     self.root / 'bloodforge-vulkan-finals-v1.so')
        raw, image, control = [self.root / name for name in ('device.bin', 'raw.png', 'stock.png')]
        self.run_beauty('indirect', image, '--width', '97', '--height', '65', '--exposure', '1',
                        binary=binary, env={**self.env, 'BF_TEST_BEAUTY_RAW': str(raw)})
        self.run_beauty('indirect', control, '--width', '97', '--height', '65', '--exposure', '1')
        self.assertEqual(image.read_bytes(), control.read_bytes())
        w, h, rgb = png_rgb(image)
        self.assertEqual((w, h), (97, 65))
        pixels = list(struct.iter_unpack('<fffI', raw.read_bytes()))
        self.assertEqual(len(pixels), w*h)
        self.assertTrue(all(math.isfinite(c) for p in pixels for c in p[:3]))
        self.assertTrue(all(p[3] & 127 == 32 for p in pixels))
        for got, want in zip(pixels[32*w+86][:3], (14., 6.3, 1.4)):
            self.assertAlmostEqual(got, want, delta=2e-5)
        self.assertEqual(pixels[0][:3], (0., 0., 0.))
        samples = [pixels[y*w+x] for y in range(28, 36) for x in range(44, 52)]
        self.assertTrue(all((p[3] >> 7) & 255 for p in samples))
        means = [sum(values)/64 for values in zip(*samples)][:3]
        self.assertGreater(means[0], .1)
        self.assertAlmostEqual(means[1]/means[0], .45, delta=1e-5)
        self.assertAlmostEqual(means[2]/means[0], .1, delta=1e-5)
        expected = bytes(display(c) for p in pixels for c in p[:3])
        self.assertLessEqual(max(abs(a-b) for a, b in zip(rgb, expected)), 1)

    def test_unsupported_requests_do_not_open_a_device_or_publish(self):
        output = self.root / 'refused.png'
        for fixture, args, code, reason in [
            ('point', (), 1, 'light'),
            ('png', (), 1, 'texture'),
            ('world-direct', (), 1, 'constant World'),
            ('indirect', ('--depth', '3'), 1, 'depth 2'),
            ('indirect', ('--threads', '1'), 2, '--threads'),
        ]:
            with self.subTest(fixture=fixture, args=args):
                stderr = self.run_beauty(fixture, output, *args, code=code,
                                         env={**self.env, 'VK_ICD_FILENAMES': '/nonexistent.json'})
                self.assertIn(reason, stderr)
                self.assertNotIn('device_uuid=', stderr)
                self.assertNotIn('VkResult', stderr)
                self.assertEqual(list(self.root.iterdir()), [])

    def test_no_software_substitution_or_cpu_fallback(self):
        output = self.root / 'refused.png'
        stderr = self.run_beauty('indirect', output, backend='vulkan', code=1)
        self.assertIn('device', stderr)
        self.assertNotIn('completed compute/fence/readback', stderr)
        stderr = self.run_beauty('indirect', output, code=1,
                                 env={**self.env, 'VK_ICD_FILENAMES': '/nonexistent.json'})
        self.assertIn('Vulkan', stderr)
        self.assertNotIn('completed compute/fence/readback', stderr)
        self.assertEqual(list(self.root.iterdir()), [])
        binary = self.root / 'bloodforge'
        shutil.copy2(BIN, binary)
        stderr = self.run_beauty('indirect', output, code=1, binary=binary)
        self.assertIn('missing or invalid adjacent bloodforge-vulkan-finals-v1.so', stderr)
        self.assertEqual(set(self.root.iterdir()), {binary})

    def assert_admission_refusal(self, fixture, reason):
        # Exercise the real, available driver as well as the early refusal
        # path: the saved feature must win over any device/loader error.
        name = fixture.stem if isinstance(fixture, Path) else fixture
        for index, icd in enumerate((self.env['VK_ICD_FILENAMES'], '/nonexistent.json')):
            with self.subTest(fixture=fixture, icd=icd):
                before = set(self.root.iterdir())
                stderr = self.run_beauty(fixture, self.root / f'refused-{name}-{index}.png', code=1,
                                         env={**self.env, 'VK_ICD_FILENAMES': icd})
                self.assertIn(reason, stderr)
                self.assertNotIn('device_uuid=', stderr)
                self.assertNotIn('completed compute', stderr)
                self.assertNotIn('VkResult', stderr)
                self.assertEqual(set(self.root.iterdir()), before)

    def author_saved_controls(self, *args):
        author = FIXTURES / 'author_vulkan_blend_beauty.py'
        authored = subprocess.run([os.environ['BLENDER52_LTS'], '--background', '--factory-startup',
                                   '--disable-autoexec', '--python-exit-code', '71', '--python', author,
                                   '--', *args, self.root], cwd=self.root, capture_output=True, text=True, timeout=90,
                                  env={**os.environ, 'HOME': str(self.root), 'TMPDIR': str(self.root),
                                       'PYTHONDONTWRITEBYTECODE': '1'})
        self.assertEqual(authored.returncode, 0, authored.stdout + authored.stderr)

    @unittest.skipUnless(os.getenv('BLENDER52_LTS'), 'needs Blender 5.2.6 for generated saves')
    def test_reopened_ray_visibility_defaults_and_overrides(self):
        self.author_saved_controls('--ray-visibility')
        default, explicit = self.root / 'default.png', self.root / 'explicit.png'
        for name, output in [('default', default), ('explicit', explicit)]:
            stderr = self.run_beauty(self.root / f'beauty-world-rays-{name}.blend', output)
            self.assertIn('llvmpipe', stderr)
            self.assertIn('completed compute/fence/readback', stderr)
        self.assertEqual(default.read_bytes(), explicit.read_bytes())
        w, h, rgb = png_rgb(explicit)
        self.assertEqual((w, h), (96, 64))
        self.assertEqual(tuple(rgb[:3]), tuple(map(display, (.6, 1., 1.4))))
        offset = (32*w+48)*3
        self.assertNotEqual(rgb[offset:offset+3], rgb[:3])

        for flag in ('camera', 'diffuse', 'glossy', 'transmission', 'shadow', 'scatter'):
            self.assert_admission_refusal(self.root / f'beauty-world-rays-{flag}-off.blend', f'World {flag} visibility')
        for flag in ('visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission',
                     'visible_shadow', 'visible_volume_scatter', 'is_holdout', 'is_shadow_catcher'):
            self.assert_admission_refusal(self.root / f'beauty-object-rays-{flag}.blend', 'per-ray visibility')

    def test_saved_nonzero_anisotropy_is_refused(self):
        self.assert_admission_refusal('vulkan-anisotropic', 'anisotropy')

    def test_saved_linked_anisotropy_is_refused(self):
        self.assert_admission_refusal('vulkan-anisotropic-linked', 'anisotropy')

    def test_saved_world_camera_off_is_refused(self):
        self.assert_admission_refusal('vulkan-world-camera-off', 'World camera visibility')
        occupied = self.root / 'existing.png'
        occupied.write_bytes(b'keep')
        stderr = self.run_beauty('vulkan-world-camera-off', occupied, code=1)
        self.assertIn('World camera visibility', stderr)
        self.assertEqual(occupied.read_bytes(), b'keep')
        self.assertEqual(set(self.root.iterdir()), {occupied})

    def test_isotropic_surface_and_camera_visible_world_render(self):
        image = self.root / 'ordinary.png'
        stderr = self.run_beauty('vulkan-isotropic', image)
        self.assertIn('llvmpipe', stderr)
        self.assertIn('completed compute/fence/readback', stderr)
        w, h, rgb = png_rgb(image)
        self.assertEqual((w, h), (96, 64))
        self.assertEqual(tuple(rgb[:3]), tuple(map(display, (.6, 1., 1.4))))
        offset = (32*w+48)*3
        self.assertNotEqual(rgb[offset:offset+3], rgb[:3])

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_FAULT_SO'), 'needs Vulkan fence fault interposer')
    def test_failed_second_compute_tile_does_not_publish_png(self):
        output = self.root / 'refused.png'
        before = set(self.root.iterdir())
        stderr = self.run_beauty('indirect', output, code=1, env={**self.env,
            'LD_PRELOAD': os.environ['BLOODFORGE_TEST_VULKAN_FAULT_SO'],
            'BF_TEST_VKF_FAULT': 'timeout', 'BF_TEST_VKF_WAIT_AT': '2'})
        self.assertIn('test: injected timeout after real fence 2', stderr)
        self.assertIn('VkResult 2 (timeout)', stderr)
        self.assertNotIn('completed compute/fence/readback', stderr)
        self.assertEqual(set(self.root.iterdir()), before)

    @unittest.skipUnless(os.getenv('BLENDER52_LTS'), 'needs Blender 5.2.6 for generated saves')
    def test_reopened_constant_world_and_unsupported_scene_controls(self):
        self.author_saved_controls()
        output, zstd, cpu = [self.root / name for name in ('world.png', 'compressed.png', 'cpu.png')]
        source = self.root / 'beauty-constant.blend'
        self.run_beauty(source, output)
        self.run_beauty(self.root / 'beauty-constant-zstd.blend', zstd)
        self.assertEqual(output.read_bytes(), zstd.read_bytes())
        self.run_beauty(source, cpu, backend='cpu', env={'PATH': '/nonexistent'})
        w, h, rgb = png_rgb(output)
        cw, ch, reference = png_rgb(cpu)
        self.assertEqual((w, h), (cw, ch))
        self.assertEqual((w, h), (96, 64))
        self.assertEqual(bytes(rgb[:3]), bytes(map(display, (0., .25, 1.))))
        offset = (32*w+48)*3
        r, g, b = rgb[offset:offset+3]
        self.assertGreater(r, g + 25)
        self.assertGreater(g, 45)
        self.assertEqual(b, 0)
        self.assertLessEqual(max(abs(a-b) for a, b in zip(rgb, reference)), 2)
        refused = self.root / 'refused.png'
        for fixture, reason in [('modifier', 'modifiers'), ('visibility', 'per-ray visibility'),
                                ('layer-holdout', 'holdout')]:
            with self.subTest(fixture=fixture):
                before = set(self.root.iterdir())
                err = self.run_beauty(self.root / f'beauty-{fixture}.blend', refused, code=1,
                                      env={**self.env, 'VK_ICD_FILENAMES': '/nonexistent.json'})
                self.assertIn(reason, err)
                self.assertNotIn('device_uuid=', err)
                self.assertEqual(set(self.root.iterdir()), before)

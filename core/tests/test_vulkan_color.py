"""Saved unlit Color on explicit Vulkan, using independent RGB/ray witnesses."""
import base64
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile
import unittest
import zlib

from test_blend_color import BG, FIXTURES, ray_pixel, srgb
from test_blend_inspect import BIN
from test_preview import png_rgb

ICD = os.environ.get('BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD')
PRIOR = os.environ.get('BLOODFORGE_TEST_VULKAN_COLOR_PRIOR')
FIXTURE_NAMES = ('color', 'color-reversed', 'beauty-dark', 'beauty-jpg', 'packed-color-52',
                 'packed-color-45', 'packed-color-45-zstd', 'color-target-eevee',
                 'color-target-cycles', 'color-target-workbench', 'video-bevel-textured')
CC = shutil.which('cc')


class VulkanColorTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)

    def render(self, fixture, output='still.png', backend='vulkan-software', binary=BIN,
               icd=ICD, extra=(), env=None):
        source = self.root / 'input.BLEND'
        original = (FIXTURES / f'{fixture}.blend').read_bytes()
        source.write_bytes(original)
        flags = ['--backend', backend] if backend else []
        render_env = {'PATH': '/nonexistent', **(env or {})}
        if icd:
            render_env.update(VK_DRIVER_FILES=icd, VK_ICD_FILENAMES=icd)
        call = subprocess.run([binary, 'stage', 'snapshot', source.name, '--color', *flags, *extra, '-o', output],
                              cwd=self.root, env=render_env,
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(source.read_bytes(), original)
        return call

    def software(self, fixture, **kwargs):
        if not ICD:
            self.skipTest('set BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD to the llvmpipe ICD')
        result = self.render(fixture, **kwargs)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Vulkan software', result.stderr)
        self.assertIn('llvmpipe', result.stderr)
        self.assertEqual(result.stdout, 'still.png\n')
        path = self.root / 'still.png'
        decoded = png_rgb(path)
        path.unlink()
        self.assertEqual(set(self.root.iterdir()), {self.root / 'input.BLEND'})
        return decoded, result.stderr

    def test_packed_png_perspective_near_clip_and_depth_in_both_orders(self):
        # Precompute a dense independent ray map. Allow disagreement on an
        # explicitly counted boundary band, not on interior depth winners.
        expected_size = (96, 96)
        oracle = {(x, y): ray_pixel(x, y) for y in range(96) for x in range(96)}
        interior = {p for p, (kind, _) in oracle.items()
                    if all(oracle.get((p[0]+dx, p[1]+dy), (None,))[0] == kind
                           for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)))}
        for kind in ('texture', 'occluded', 'clipped', 'background'):
            self.assertGreater(sum(oracle[p][0] == kind for p in interior), 80)
        for fixture in ('color', 'color-reversed'):
            named = ('--camera', 'Front') if fixture == 'color-reversed' else ()
            (w, h, actual), diagnostics = self.software(fixture, extra=named)
            self.assertEqual((w, h), expected_size)
            self.assertIn('Front; saved frame 31', diagnostics)
            self.assertIn('1 distinct packed textures bound', diagnostics)
            edge_mismatches = []
            for (x, y), (kind, expected) in oracle.items():
                at = 3*(y*w+x)
                pixel = tuple(actual[at:at+3])
                if max(abs(a-b) for a, b in zip(pixel, expected)) <= 1:
                    continue
                witness = (fixture, x, y, kind, pixel, expected)
                self.assertNotIn((x, y), interior, witness)
                edge_mismatches.append(witness)
            self.assertLessEqual(len(edge_mismatches), 12, edge_mismatches)

    def test_corner_uv_layer_png_and_jpeg(self):
        reference = json.loads((FIXTURES / 'packed-color-oracle.json').read_text())
        expected, owners = (zlib.decompress(base64.b64decode(reference[k])) for k in ('rgb', 'owners'))
        for fixture in ('packed-color-52', 'packed-color-45', 'packed-color-45-zstd'):
            with self.subTest(fixture=fixture):
                (w, h, actual), diagnostics = self.software(fixture)
                self.assertEqual((w, h), (reference['width'], reference['height']))
                self.assertIn('2 distinct packed textures bound', diagnostics)
                for i, name in enumerate(reference['labels']):
                    interior = [3*p for p in range(w+1, w*(h-1)-1) if p%w not in (0,w-1) and
                                all(owners[p+dy*w+dx] == i for dx in (-1,0,1) for dy in (-1,0,1))]
                    self.assertGreater(len(interior), 100, name)
                    self.assertLessEqual(max(abs(actual[p+k]-expected[p+k]) for p in interior for k in range(3)),
                                         1, (fixture, name))
        (w, h, actual), diagnostics = self.software('beauty-jpg')
        self.assertEqual((w, h), (96, 64))
        self.assertIn('1 distinct packed textures bound', diagnostics)
        for y, expected in ((20, (0, 255, 0)), (42, (0, 0, 255))):
            at = 3*(y*w+69)
            self.assertLessEqual(max(abs(a-b) for a, b in zip(actual[at:at+3], expected)), 4)

    def test_saved_engine_and_unlit_swatch(self):
        red, green, blue = (255, 0, 0), (0, 255, 0), (0, 0, 255)
        yellow, cyan, magenta = (255, 255, 0), (0, 255, 255), (255, 0, 255)
        for engine, colors in (('eevee', (red, red, green, cyan)),
                               ('cycles', (green, blue, magenta, yellow)),
                               ('workbench', (green, yellow, green, cyan))):
            (w, h, rgb), _ = self.software(f'color-target-{engine}')
            self.assertEqual((w, h), (96, 64))
            self.assertEqual(tuple(tuple(rgb[p:p+3]) for p in (3*(y*w+x) for x, y in
                             ((26, 19), (69, 19), (26, 45), (69, 45)))), colors)
        (w, h, rgb), diagnostics = self.software('beauty-dark')
        self.assertEqual((w, h), (96, 64))
        self.assertIn('saved frame 23', diagnostics)
        at = 3*(32*w+26)
        self.assertEqual(tuple(rgb[at:at+3]), tuple(map(srgb, (.8, .025, .015))))
        self.assertEqual(tuple(rgb[:3]), BG)

    def test_textured_generated_bevel(self):
        oracle = json.loads((FIXTURES / 'video-bevel-textured-oracle.json').read_text())
        (w, h, rgb), diagnostics = self.software('video-bevel-textured')
        self.assertEqual((w, h), (oracle['width'], oracle['height']))
        self.assertIn('1 distinct packed textures bound', diagnostics)
        for name, band in oracle['bands'].items():
            self.assertTrue(band['pixels'], name)
            for x, y in band['pixels']:
                at = 3*(y*w+x)
                self.assertLessEqual(max(abs(a-b) for a, b in zip(rgb[at:at+3], band['rgb'])),
                                     1, (name, x, y, tuple(rgb[at:at+3]), band['rgb']))

    @unittest.skipUnless(CC and ICD, 'requires Linux SDK and the named software ICD')
    @unittest.skipIf(os.getenv('BLOODFORGE_TEST_VULKAN_LAYOUT') == 'embedded', 'legacy direct-symbol faults')
    def test_color_first_submission_wait_failure_keeps_descriptor_resources_safe(self):
        sdk = shlex.split(os.environ.get('VULKAN_CPPFLAGS', ''))
        headers = subprocess.run([CC, *sdk, '-E', '-x', 'c', '-'], input='#include <vulkan/vulkan.h>\n',
                                 text=True, capture_output=True)
        if headers.returncode:
            self.skipTest('Vulkan headers unavailable; set VULKAN_CPPFLAGS for the test SDK')
        shim = self.root / 'vulkan-wait-inject.so'
        subprocess.run([CC, *sdk, '-Werror', '-Wall', '-Wextra', '-shared', '-fPIC',
                        Path(__file__).with_name('vulkan_wait_inject.c'), '-ldl', '-o', shim], check=True)
        for mode, error, attempts in (('unknown', -1, 2), ('timeout', -1, 2),
                                      ('lost', -4, 1), ('recover', -1, 2)):
            with self.subTest(mode=mode):
                result = self.render('color', output=f'{mode}.png',
                                     env={'LD_PRELOAD': str(shim), 'BF_TEST_VULKAN_WAIT_MODE': mode,
                                          'BF_TEST_VULKAN_WAIT_FIRST': '1', 'MESA_SHADER_CACHE_DISABLE': 'true'})
                self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
                self.assertIn('wait inject: submit 1 (1 nonempty draws)', result.stderr)
                self.assertIn('wait inject: descriptor sets bound', result.stderr)
                self.assertIn(f'wait inject: wait 1 => {error}\n', result.stderr)
                self.assertIn(f'returned VkResult {error}', result.stderr)
                self.assertNotIn('wait inject: EARLY', result.stderr)
                retries = [line for line in result.stderr.splitlines() if 'recovery fence timeout' in line]
                self.assertEqual(len(retries), attempts - 1, result.stderr)
                if retries:
                    self.assertEqual(retries, ['wait inject: recovery fence timeout 100000000 ns'])
                if mode in ('unknown', 'timeout'):
                    recovery = -2 if mode == 'unknown' else 2  # VK_ERROR_OUT_OF_DEVICE_MEMORY / VK_TIMEOUT
                    self.assertIn(f'wait inject: wait 2 => {recovery}\n', result.stderr)
                    self.assertIn(f'recovery returned VkResult {recovery}, Color session quarantined', result.stderr)
                    self.assertIn('pending at process exit, module resident=1', result.stderr)
                    self.assertIn('immediate exit status=1', result.stderr)
                    self.assertNotIn('wait inject: destroy device', result.stderr)
                else:
                    if mode == 'recover':
                        self.assertIn('wait inject: real recovery wait 2 => 0\n', result.stderr)
                    self.assertIn(f'destroy device after {attempts} wait attempts', result.stderr)
                    self.assertNotIn('pending at process exit', result.stderr)
                self.assertEqual(set(self.root.iterdir()), {shim, self.root / 'input.BLEND'})

    def test_no_clobber_and_no_backend_fallback(self):
        self.software('color')  # Positive control on the exact same input.
        path = self.root / 'still.png'
        path.write_bytes(b'keep this')
        before = path.stat()
        result = self.render('color')
        self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
        self.assertIn('exists', result.stderr)
        self.assertEqual(path.read_bytes(), b'keep this')
        self.assertEqual((path.stat().st_ino, path.stat().st_mtime_ns), (before.st_ino, before.st_mtime_ns))
        path.unlink()
        path.symlink_to('missing-target')
        result = self.render('color')
        self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
        self.assertEqual(path.readlink(), Path('missing-target'))
        self.assertFalse((self.root / 'missing-target').exists())
        path.unlink()
        binary = self.root / 'bare-cli'
        shutil.copy2(BIN, binary)
        cases = [({'backend': 'vulkan'}, 'no eligible Vulkan hardware device'),
                 ({'icd': str(self.root / 'missing.json')}, 'no fallback')]
        if os.getenv('BLOODFORGE_TEST_VULKAN_LAYOUT') != 'embedded':
            cases.append(({'binary': binary}, 'optional Vulkan module unavailable'))
        for kwargs, message in cases:
            result = self.render('color', **kwargs)
            self.assertEqual((result.returncode, result.stdout), (1, ''), result.stderr)
            self.assertIn(message, result.stderr)
            self.assertEqual(set(self.root.iterdir()), {binary, self.root / 'input.BLEND'})

    def test_default_cpu_is_byte_identical_to_prior_binary(self):
        if not PRIOR:
            self.skipTest('set BLOODFORGE_TEST_VULKAN_COLOR_PRIOR to the frozen pre-Color binary')
        binary = self.root / 'bare-cli'
        shutil.copy2(BIN, binary)  # No module beside the executable.
        for fixture in FIXTURE_NAMES:
            with self.subTest(fixture=fixture):
                diagnostics = []
                for exe, output in ((Path(PRIOR).resolve(), 'prior.png'), (binary, 'candidate.png')):
                    result = self.render(fixture, output=output, backend=None, binary=exe,
                                         icd=str(self.root / 'missing.json'))
                    self.assertEqual((result.returncode, result.stdout), (0, output+'\n'), result.stderr)
                    self.assertNotIn('Vulkan', result.stderr)
                    diagnostics.append(result.stderr)
                self.assertEqual(*diagnostics)
                prior, candidate = (self.root / name for name in ('prior.png', 'candidate.png'))
                self.assertEqual(prior.read_bytes(), candidate.read_bytes())
                prior.unlink()
                candidate.unlink()

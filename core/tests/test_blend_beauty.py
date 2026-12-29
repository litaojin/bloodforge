"""Run the compiled native beauty command without anything on PATH."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_blend_inspect import BIN
from test_preview import png_rgb

FIXTURES = Path(__file__).with_name('fixtures')


class BlendBeautyTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)

    def run_beauty(self, fixture, *args):
        self.source = self.base / 'input.BLEND'
        self.original = (FIXTURES / f'beauty-{fixture}.blend').read_bytes()
        self.source.write_bytes(self.original)
        self.out = self.base / f'{fixture}.png'
        return subprocess.run([BIN, 'stage', 'beauty', self.source, *args, '-o', self.out], cwd=self.base,
                              env={'PATH': '/nonexistent'}, capture_output=True, text=True, timeout=90)

    def pixels(self, fixture, *args):
        run = self.run_beauty(fixture, '--spp', '8', *args)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, f'{self.out}\n')
        self.assertEqual(self.source.read_bytes(), self.original)
        w, h, rgb = png_rgb(self.out)
        return run.stderr, (w, h), lambda x, y: tuple(rgb[3*(y*w+x):3*(y*w+x)+3])

    def test_saved_point_light_and_authored_red(self):
        stderr, size, pixel = self.pixels('point')
        self.assertEqual(size, (96, 64))
        self.assertIn('frame 23', stderr)
        self.assertIn('1 point', stderr)
        red, green, blue = pixel(26, 32)
        self.assertGreater(red, 90)
        self.assertGreater(red, 2 * max(green, blue))
        self.assertEqual(pixel(0, 0), (0, 0, 0))

    def test_hidden_light_does_not_create_fill(self):
        stderr, _, pixel = self.pixels('dark')
        self.assertIn('0 point', stderr)
        self.assertEqual(pixel(26, 32), (0, 0, 0))

    def test_sun_lights_saved_surfaces(self):
        stderr, _, pixel = self.pixels('sun')
        self.assertIn('1 sun', stderr)
        self.assertGreater(pixel(26, 32)[0], 80)

    def test_secondary_rays_deliver_emission_to_an_unlit_receiver(self):
        stderr, _, pixel = self.pixels('indirect', '--depth', '2')
        self.assertIn('0 point, 0 sun, 0 area', stderr)
        receiver = [pixel(x, y) for y in range(28, 36) for x in range(44, 52)]
        red, green, blue = (sum(channel) / len(receiver) for channel in zip(*receiver))
        self.assertGreater(red, 50)
        self.assertGreater(red, green + 10)
        self.assertGreater(green, blue + 15)

    def test_packed_base_color_uses_corner_uv_for_png_and_jpeg(self):
        for codec in ('png', 'jpg'):
            with self.subTest(codec=codec):
                stderr, _, pixel = self.pixels(codec)
                self.assertIn('1 area', stderr)
                self.assertIn('1 distinct packed textures bound to submitted triangles', stderr)
                self.assertGreater(pixel(69, 20)[1], 2 * max(pixel(69, 20)[0], pixel(69, 20)[2], 24))
                self.assertGreater(pixel(69, 42)[2], 2 * max(pixel(69, 42)[0], pixel(69, 42)[1], 24))
                self.assertGreater(pixel(26, 32)[0], 90)

    def test_camera_override_and_output_guard(self):
        _, size, pixel = self.pixels('point', '--camera', 'Offset', '--width', '48', '--height', '32')
        self.assertEqual(size, (48, 32))
        self.assertGreater(pixel(10, 16)[0], 80)
        sentinel = self.out.read_bytes()
        result = self.run_beauty('point')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('already exists', result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertEqual(self.out.read_bytes(), sentinel)
        self.assertEqual(set(self.base.iterdir()), {self.source, self.out})

    def test_serial_parallel_and_default_png_are_identical(self):
        settings = ('--width', '97', '--height', '65', '--depth', '4')
        _, size, pixel = self.pixels('png', *settings, '--threads', '1')
        self.assertEqual(size, (97, 65))
        self.assertGreater(pixel(26, 32)[0], 80)
        serial = self.out.read_bytes()
        for workers in (('--threads', '4'), (), ('--threads', '64')):
            with self.subTest(workers=workers):
                self.out.unlink()
                self.pixels('png', *settings, *workers)
                self.assertTrue(self.out.read_bytes() == serial, 'PNG differs from the serial render')

    def test_invalid_thread_counts_leave_no_output(self):
        for args in (('--threads', '0'), ('--threads', '65'), ('--threads', '18446744073709551616'),
                     ('--threads', '-1'), ('--threads', 'four'), ('--threads', ''),
                     ('--threads', '1', '--threads', '2')):
            with self.subTest(args=args):
                run = self.run_beauty('point', *args)
                self.assertEqual(run.returncode, 2, run.stderr)
                expected = 'duplicate option' if len(args) == 4 else 'missing value' if not args[1] else 'from 1 to 64'
                self.assertIn(expected, run.stderr)
                self.assertIn('--threads', run.stderr)
                self.assertEqual(run.stdout, '')
                self.assertFalse(self.out.exists())

    def test_invalid_options_leave_no_output(self):
        for args in (('--spp', '0'), ('--spp', '2049'), ('--time', '1'), ('--look', 'look.json'), ('--denoise',)):
            with self.subTest(args=args):
                run = self.run_beauty('point', *args)
                self.assertEqual(run.returncode, 2, run.stderr)
                self.assertIn(args[0], run.stderr)
                self.assertEqual(run.stdout, '')
                self.assertFalse(self.out.exists())

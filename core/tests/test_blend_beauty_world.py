"""Native CLI tests for the saved Cycles World background subset."""
from math import sqrt
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_blend_inspect import BIN
from test_preview import png_rgb


class BlendBeautyWorldTests(unittest.TestCase):
    def render(self, name, threads=4):
        fixture = Path(__file__).with_name('fixtures') / f'beauty-world-{name}.blend'
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'world.png'
            run = subprocess.run([BIN, 'stage', 'beauty', fixture.resolve(), '--spp', '64',
                                  '--depth', '2', '--threads', str(threads), '-o', out],
                                 cwd=directory, env={'PATH': '/nonexistent'},
                                 capture_output=True, text=True, timeout=90)
            self.assertEqual(run.returncode, 0, run.stderr)
            w, h, rgb = png_rgb(out)
            self.assertEqual((w, h), (96, 64))
            return rgb, run.stderr

    def mean(self, rgb, xs, ys):
        return tuple(sum(rgb[3 * (y * 96 + x) + c] for x in xs for y in ys) / (len(xs)*len(ys))
                     for c in range(3))

    @staticmethod
    def display(value):
        value = value / (1 + value)  # native Reinhard, then sRGB
        return 255 * (12.92 * value if value <= .0031308 else 1.055 * value**(1/2.4) - .055)

    def assert_saved_gradient(self, rgb):
        # Independently evaluate the authored graph for center-column rays.
        # Cycles World Normal faces the ray origin; top pixels read negative Z.
        for y in (2, 19, 43, 61):
            with self.subTest(y=y):
                up = (1 - 2 * (y + .5) / 64) * (.5 * 36 / 40 * 64 / 96)
                z = -up / sqrt(1 + up * up)
                value = .08 + (.90 - .08) * (z + .85) / 1.60
                fac = max(0, min(1, (value - .16) / (.78 - .16)))
                expected = [self.display(.67 * (lo * (1 - fac) + hi * fac))
                            for lo, hi in zip((.9, .10, .07), (.04, .25, .85))]
                for actual, ref in zip(self.mean(rgb, range(45, 51), range(y, y+1)), expected):
                    self.assertAlmostEqual(actual, ref, delta=2.)

    def test_camera_branch_uses_authored_directional_color_not_lighting_branch(self):
        rgb, warnings = self.render('camera')
        self.assert_saved_gradient(rgb)
        self.assertNotIn('unsupported World', warnings)

    def test_unmixed_directional_background(self):
        rgb, warnings = self.render('direct')
        self.assert_saved_gradient(rgb)
        self.assertNotIn('unsupported World', warnings)

    def test_directional_environment_lights_diffuse_receiver_with_black_camera_branch(self):
        rgb, warnings = self.render('lighting')
        center = self.mean(rgb, range(44, 52), range(28, 36))
        # Neutral receiver, no lamp, no emission: only escaped bounce rays.
        # The +Z hemisphere reads the red half of the authored gradient.
        self.assertGreater(center[0], 130, center)
        self.assertLess(center[0], 165, center)  # catches a doubled light estimate
        self.assertGreater(center[0] - center[2], 45, center)
        self.assertEqual(self.mean(rgb, range(5), range(5)), (0, 0, 0))
        self.assertNotIn('unsupported World', warnings)
        self.assertEqual(rgb, self.render('lighting', threads=1)[0])

    def test_unsupported_gradient_is_black_and_reported(self):
        rgb, warnings = self.render('unsupported')
        self.assertFalse(any(rgb))
        self.assertIn('unsupported World', warnings)

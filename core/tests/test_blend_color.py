"""Verify native material-color PNG snapshots independently of the renderer."""
import math
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_blend_inspect import BIN
from test_preview import png_rgb

FIXTURES = Path(__file__).with_name('fixtures')
BG = (28, 31, 38)


def srgb(linear):
    return round(255 * (12.92 * linear if linear <= .0031308 else 1.055 * linear**(1/2.4) - .055))


def linear(byte):
    x = byte / 255
    return x / 12.92 if x <= .04045 else ((x + .055) / 1.055)**2.4


def cross(a, b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def texture_rgb(u, v):
    colors = (((229, 23, 42), (12, 180, 77)), ((51, 79, 205), (221, 160, 8)))
    x, y = 2*u - .5, 2*(1-v) - .5
    a, b = math.floor(x), math.floor(y)
    weights_x, weights_y = (1-(x-a), x-a), (1-(y-b), y-b)
    return tuple(srgb(sum(weights_x[i] * weights_y[j] * linear(colors[(b+j) % 2][(a+i) % 2][c])
                          for i in range(2) for j in range(2))) for c in range(3))


def ray_pixel(x, y):
    # Solve depth*ray = A + u*(B-A) + v*(C-A) by Cramer's rule.
    # This never projects triangle vertices or constructs a clipped polygon.
    ray = ((x+.5)/48-1, 1-(y+.5)/48, -1)
    a, ab, ac = (-.4, -.4, -.5), (2, -1.2, -3.5), (.4, 2, -2.5)
    neg_a = tuple(-k for k in a)
    normal = cross(ab, ac)
    det = -dot(ray, normal)
    depth = dot(neg_a, normal)/det
    u = -dot(ray, cross(neg_a, ac))/det
    v = -dot(ray, cross(ab, neg_a))/det
    on_triangle = u >= 0 and v >= 0 and u+v <= 1
    occluded = .1 < ray[0]*1.2 < .5 and -.35 < ray[1]*1.2 < 0
    if occluded and (not on_triangle or depth < 1 or depth > 1.2):
        return 'occluded' if on_triangle and depth > 1.2 else 'flat', tuple(map(srgb, (.02, .4, .85)))
    if on_triangle and depth >= 1:
        return 'texture', texture_rgb(.1+.75*u+.35*v, .1+.05*u+.8*v)
    return ('clipped' if on_triangle else 'background'), BG


class BlendColorTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)
        self.source = self.base / 'input.BLEND'
        self.out = self.base / 'output.PNG'

    def run_color(self, *args, program=BIN):
        return subprocess.run([program, 'stage', 'snapshot', self.source, '--color', *args, '-o', self.out],
                              cwd=self.base, env={'PATH': '/nonexistent'}, capture_output=True,
                              text=True, timeout=90)

    def pixels(self, fixture, *args, program=BIN):
        original = (FIXTURES / f'{fixture}.blend').read_bytes()
        self.source.write_bytes(original)
        run = self.run_color(*args, program=program)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, f'{self.out}\n')
        self.assertEqual(self.source.read_bytes(), original)
        w, h, rgb = png_rgb(self.out)
        return run.stderr, (w, h), lambda x, y: tuple(rgb[3*(y*w+x):3*(y*w+x)+3])

    def test_saved_camera_constant_linear_base_color_without_lights(self):
        stderr, size, pixel = self.pixels('beauty-dark')
        self.assertEqual(size, (96, 64))
        self.assertIn('saved frame 23', stderr)
        self.assertIn('native color', stderr)
        self.assertEqual(pixel(26, 32), tuple(map(srgb, (.8, .025, .015))))
        self.assertEqual(pixel(0, 0), BG)

    def test_material_outputs_follow_the_saved_engine(self):
        red, green, blue = (255, 0, 0), (0, 255, 0), (0, 0, 255)
        yellow, cyan, magenta = (255, 255, 0), (0, 255, 255), (255, 0, 255)
        for engine, colors in (
            ('eevee', (red, red, green, cyan)),
            ('cycles', (green, blue, magenta, yellow)),
            ('workbench', (green, yellow, green, cyan)),
        ):
            with self.subTest(engine=engine):
                _, size, pixel = self.pixels(f'color-target-{engine}')
                self.out.unlink()
                self.assertEqual(size, (96, 64))
                self.assertEqual(tuple(pixel(x, y) for x, y in ((26, 19), (69, 19), (26, 45), (69, 45))), colors)

    def test_packed_png_perspective_near_clip_and_occlusion_in_both_orders(self):
        samples = {}
        for y in range(5, 94, 3):
            for x in range(4, 96, 3):
                category, expected = ray_pixel(x, y)
                if all(ray_pixel(x+dx, y+dy)[0] == category for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1))):
                    samples[x, y] = category, expected
        for category in ('clipped', 'occluded', 'texture', 'background'):
            self.assertGreater(sum(kind == category for kind, _ in samples.values()), 4, category)
        for fixture in ('color', 'color-reversed'):
            with self.subTest(fixture=fixture):
                stderr, size, pixel = self.pixels(fixture)
                self.out.unlink()  # The decoder has already copied the pixels.
                self.assertEqual(size, (96, 96))
                for point, (kind, expected) in samples.items():
                    actual = pixel(*point)
                    self.assertTrue(all(abs(a-b) <= 1 for a, b in zip(actual, expected)), (point, kind, actual, expected))
                self.assertIn('1 distinct packed textures bound to submitted triangles', stderr)
                self.assertIn('1 surface graph/linked material fallbacks to saved diffuse', stderr)
                self.assertEqual(set(self.base.iterdir()), {self.source})

    def test_packed_jpeg_uses_default_uv_and_flips_v_once(self):
        stderr, size, pixel = self.pixels('beauty-jpg')
        self.assertEqual(size, (96, 64))
        self.assertTrue(all(abs(a-b) <= 4 for a, b in zip(pixel(69, 20), (0, 255, 0))))
        self.assertTrue(all(abs(a-b) <= 4 for a, b in zip(pixel(69, 42), (0, 0, 255))))
        self.assertIn('1 distinct packed textures bound to submitted triangles', stderr)

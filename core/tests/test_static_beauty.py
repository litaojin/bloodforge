"""Saved perspective, effective Cycles material, World routing and real shadows."""
import hashlib
import json
import math
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_blend_inspect import BIN
from test_preview import png_rgb

FIXTURES = Path(__file__).with_name('fixtures')
ORACLE = json.loads((FIXTURES / 'static-beauty-oracle.json').read_text())


def region(name, x, y, inset):
    # The oracle's quads are axis-aligned in image space. Ignore the jitter
    # band, not just a single landmark that could survive a projection error.
    xs, ys = zip(*ORACLE[name])
    return min(xs)+inset < x+.5 < max(xs)-inset and min(ys)+inset < y+.5 < max(ys)-inset


def radiance(rgb8):
    """Undo sRGB and the documented Reinhard display mapping (not Blender RGB)."""
    s = rgb8/255
    y = s/12.92 if s <= .04045 else ((s+.055)/1.055)**2.4
    return y/(1-y)


class StaticBeautyTests(unittest.TestCase):
    def run_case(self, tag):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            source, output = base / 'input.blend', base / 'beauty.png'
            authored = (FIXTURES / f'static-beauty-{tag}.blend').read_bytes()
            source.write_bytes(authored)
            source.chmod(0o444)
            stat = source.stat()
            result = subprocess.run([BIN, 'stage', 'beauty', str(source), '--spp', '64', '--depth', '2',
                                     '--threads', '1', '-o', str(output)], cwd=base,
                                    env={'PATH': '/nonexistent'}, capture_output=True, text=True, timeout=90)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, f'{output}\n')
            self.assertEqual(hashlib.sha256(source.read_bytes()).digest(), hashlib.sha256(authored).digest())
            self.assertEqual(source.stat().st_mtime_ns, stat.st_mtime_ns)
            self.assertEqual(set(base.iterdir()), {source, output})
            w, h, rgb = png_rgb(output)
            self.assertEqual([w,h], ORACLE['size'])
            self.assertIn(f"({ORACLE['camera']}; saved frame {ORACLE['frame']};", result.stderr)
            if tag.startswith('45'):
                self.assertIn(f"Blender scene {ORACLE['scene']}, view layer {ORACLE['layer']}, "
                              f"saved frame {ORACLE['frame']}, subframe {ORACLE['subframe']}", result.stderr)
                self.assertIn('Ignored Spot: unsupported Blender light type', result.stderr)
            if tag != '45-emitters':
                self.assertNotIn('unsupported World', result.stderr)
                self.assertIn(f"0 point, {0 if tag == '45-off' else 1} sun, 0 area lights; 1 skipped lights", result.stderr)
            return rgb, result.stderr

    def test_saved_beauty_projection_matches_independent_camera(self):
        for tag in ('52', '45', '45-zstd'):
            with self.subTest(tag=tag):
                rgb, _ = self.run_case(tag)
                w, h = ORACLE['size']
                for y in range(h):
                    for x in range(w):
                        i = 3*(y*w+x)
                        r, g, b = rgb[i:i+3]
                        if not region('receiver', x, y, -1):
                            self.assertEqual([r,g,b], ORACLE['background'], (x,y))
                        elif region('caster', x, y, 1):
                            self.assertGreater(r, max(g,b)+65, (x,y,r,g,b))
                        elif region('receiver', x, y, 1) and not region('caster', x, y, -1):
                            self.assertLess(r, 130, (x,y,r,g,b))
                            self.assertNotEqual([r,g,b], ORACLE['background'], (x,y))

    def test_disabled_sun_preserves_world_and_removes_only_direct_light(self):
        off, _ = self.run_case('45-off')
        w, h = ORACLE['size']
        for tag in ('45', '45-zstd', '52'):
            with self.subTest(tag=tag):
                on, _ = self.run_case(tag)
                lit = shadowed = 0
                for y in range(h):
                    for x in range(w):
                        i = 3*(y*w+x)
                        if not region('receiver', x, y, -1):
                            self.assertEqual(list(off[i:i+3]), ORACLE['background'])
                        if not region('receiver', x,y,1) or region('caster',x,y,-1):
                            continue
                        if region('shadow', x,y,1):
                            shadowed += 1
                            self.assertLess(abs(on[i]-off[i]), 7, (x,y))
                            # Nonzero green World illumination, not the much
                            # brighter blue camera branch. Red may contain bounce
                            # radiance from the emissive caster.
                            self.assertTrue(20 < off[i+1] < 34 and off[i+2] < 15, (x,y))
                        elif not region('shadow', x,y,-1):
                            lit += 1
                            # With roughness .95 and the near-forward receiver,
                            # direct red is approximately Lambert: base * saved
                            # energy * 2^exposure * cos(50deg) / pi ≈ .138.
                            # Allow dielectric specular and indirect-sample noise.
                            delta = radiance(on[i]) - radiance(off[i])
                            expected = .48 * .7 * 2 * math.cos(math.radians(50)) / math.pi
                            self.assertLess(abs(delta-expected), .022, (x,y,delta))
                self.assertGreater(lit, 2000)
                self.assertGreater(shadowed, 150)

    def test_legacy_compression_does_not_change_beauty_pixels(self):
        self.assertEqual(self.run_case('45'), self.run_case('45-zstd'))

    def test_legacy_point_falloff_and_area_orientation_survive_world_fallback(self):
        rgb, stderr = self.run_case('45-emitters')
        self.assertIn('1 point, 0 sun, 1 area lights; 1 skipped lights and 1 approximated lights', stderr)
        self.assertIn('Red Point: unsupported Blender light settings', stderr)
        self.assertIn('unsupported World branches/volume omitted', stderr)
        w, _ = ORACLE['size']
        def pixel(x, y):
            return rgb[3*(y*w+x):3*(y*w+x)+3]
        self.assertEqual(pixel(0, 0), bytes(3))
        # Reopened camera's receiver mapping: x_px=44.448+21.333*x,
        # y_px=29.5808-25.6*y. Sample each lamp's projected world position
        # and a left-hand receiver point at the same depth, farther from it.
        red, far, blue = pixel(20, 22), pixel(33, 12), pixel(70, 22)
        # Lambert estimates under the two lamp centers: point 1/(4πr²),
        # area ∼1/(πr²) for the small, normalized rectangle aligned to the
        # receiver. The tolerance covers finite footprint, GGX and sampling.
        self.assertAlmostEqual(radiance(red[0]), .48*3/(4*math.pi**2*.65**2), delta=.02)
        self.assertAlmostEqual(radiance(blue[2]), .31*2/(math.pi**2*.72**2), delta=.03)
        self.assertGreater(red[0], far[0]+20)
        self.assertGreater(blue[2], blue[0]+50)
        self.assertGreater(blue[2], red[2]+70)

    def test_legacy_beauty_resolves_packed_render_uv_and_socket_fallbacks(self):
        with tempfile.TemporaryDirectory() as directory:
            output = str(Path(directory) / 'packed.png')
            result = subprocess.run([BIN, 'stage', 'beauty', str(FIXTURES / 'packed-color-45.blend'),
                                     '--spp', '2', '--depth', '2', '-o', output], cwd=directory,
                                    env={'PATH': '/nonexistent'}, capture_output=True, text=True, timeout=90)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('2 distinct packed textures bound to submitted triangles', result.stderr)
            self.assertIn('1 textured faces without UVs', result.stderr)
            self.assertIn('5 base-color graph fallbacks', result.stderr)

    def test_legacy_data_and_finals_reject_nonbase_geometry(self):
        with tempfile.TemporaryDirectory() as directory:
            output = str(Path(directory) / 'out.bdepth')
            for name in ('static-beauty-45.blend', 'static-beauty-45-zstd.blend'):
                source = str(FIXTURES / name)
                for args, diagnostic in (
                    (('video', source, '--linear-depth', '-o', output), 'static meshes must be unparented'),
                    (('finals', source, '--probe'), 'static meshes must be unparented and have no modifiers'),
                ):
                    with self.subTest(input=name, mode=args[0]):
                        result = subprocess.run([BIN, 'stage', *args], cwd=directory,
                                                env={'PATH': '/nonexistent'}, capture_output=True, text=True, timeout=90)
                        self.assertEqual(result.returncode, 1)
                        self.assertIn(diagnostic, result.stderr)
                        self.assertEqual(result.stdout, '')
                        self.assertEqual(list(Path(directory).iterdir()), [])

"""Clay still coverage from Blender-evaluated synthetic round POLY curves."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_blend_inspect import BIN
from test_preview import png_rgb

FIXTURES = Path(__file__).with_name('fixtures')
BG = bytes((28, 31, 38))


class BlendRoundPolyTests(unittest.TestCase):
    def clay(self, name):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'original.blend'
            source.write_bytes((FIXTURES / f'round-poly-{name}.blend').read_bytes())
            digest = hashlib.sha256(source.read_bytes()).digest()
            output = root / 'clay.png'
            result = subprocess.run([BIN, 'stage', 'snapshot', source, '--clay', '-o', output],
                                    cwd=root, env={'PATH': '/nonexistent'}, capture_output=True,
                                    text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, f'{output}\n')
            self.assertEqual(hashlib.sha256(source.read_bytes()).digest(), digest)
            self.assertEqual(set(root.iterdir()), {source, output})
            return png_rgb(output), result.stderr

    def test_clay_matches_evaluated_round_poly_geometry(self):
        oracle = json.loads((FIXTURES / 'round-poly-oracle.json').read_text())
        (w, h, rgb), stderr = self.clay('clay')
        (rw, rh, reference), _ = self.clay('reference')
        expected = ''.join(oracle['mask'])
        self.assertEqual((w, h), (len(oracle['mask'][0]), len(oracle['mask'])))
        self.assertEqual((rw, rh), (w, h))

        def mask_difference(pixels):
            return sum((pixels[i:i+3] != BG) != (v == '1') for i, v in zip(range(0, len(pixels), 3), expected))

        # Allow tiny Blender float32 vs native raster differences at edges.
        self.assertLessEqual(mask_difference(reference), 3)
        self.assertLessEqual(mask_difference(rgb), 3, 'native clay dropped or reshaped round POLY geometry')
        for label, (x, y) in oracle['sample_pixels'].items():
            i = 3 * (y*w + x)
            with self.subTest(label=label, pixel=(x, y)):
                self.assertNotEqual(reference[i:i+3], BG)
                self.assertEqual(rgb[i:i+3], reference[i:i+3])
        self.assertIn(f"{sum(oracle['triangles'].values())} triangles", stderr)
        self.assertIn('3 round POLY curve objects', stderr)
        self.assertIn('0 unsupported objects skipped', stderr)

    def test_unsupported_curves_are_named_without_reporting_hidden_objects(self):
        (_, _, pixels), stderr = self.clay('unsupported')
        self.assertEqual(set(pixels[i:i+3] for i in range(0, len(pixels), 3)), {BG})
        for name, reason in (('No caps', 'end caps'), ('Tilted point', 'tilt'),
                             ('Nonunit radius', 'radius'), ('Bevel trim', 'bevel factors'),
                             ('Modified curve', 'modifiers'), ('Bezier', 'POLY'),
                             ('Instanced curve', 'instancing')):
            with self.subTest(name=name):
                self.assertRegex(stderr, rf'{name}: unsupported Blender curve[^\n]*{reason}')
        self.assertNotIn('Hidden curve', stderr)
        self.assertIn('7 unsupported objects skipped', stderr)

    def test_tight_hairpins_match_blender_loop_triangles(self):
        for name in ('hairpin-a', 'hairpin-b', 'hairpin-c'):
            with self.subTest(name=name):
                (w, h, actual), stderr = self.clay(name)
                (rw, rh, expected), _ = self.clay(f'{name}-triangles')
                self.assertEqual((w, h), (900, 600))
                self.assertEqual((w, h), (rw, rh))
                self.assertIn('1 round POLY curve objects rendered', stderr)
                self.assertIn('0 unsupported objects skipped', stderr)
                coverage = color = 0
                for i in range(0, len(actual), 3):
                    a, b = actual[i:i+3], expected[i:i+3]
                    coverage += (a == BG) != (b == BG)
                    color += a != b
                # Allow isolated edge/quantization pixels because the native
                # curve frames and Blender's are not computed at the same precision.
                self.assertLessEqual(coverage, 1)
                self.assertLessEqual(color, 8)

    def test_local_object_with_linked_curve_data_is_named_and_skipped(self):
        (w, h, pixels), stderr = self.clay('linked')

        def pixel(x, y):
            at = 3*(y*w+x)
            return pixels[at:at+3]
        self.assertEqual((w, h), (240, 160))
        self.assertEqual(pixel(120, 50), BG)
        self.assertNotEqual(pixel(120, 110), BG)
        self.assertIn('1 round POLY curve objects rendered', stderr)
        self.assertIn('1 object candidates skipped', stderr)
        self.assertIn('1 unsupported objects skipped', stderr)
        self.assertRegex(stderr, r'Local curve with linked data: unsupported Blender curve[^\n]*linked curve data')

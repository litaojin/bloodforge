"""Exercise saved Material and World target selection via native beauty."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_blend_inspect import BIN
from test_preview import png_rgb


class BlendBeautyTargetTests(unittest.TestCase):
    def render(self, name):
        fixture = Path(__file__).with_name('fixtures') / f'beauty-target-{name}.blend'
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory) / 'target.png'
            run = subprocess.run([BIN, 'stage', 'beauty', fixture.resolve(), '--spp', '8', '-o', out],
                                 cwd=directory, env={'PATH': '/nonexistent'},
                                 capture_output=True, text=True, timeout=90)
            self.assertEqual(run.returncode, 0, run.stderr)
            w, h, rgb = png_rgb(out)
            self.assertEqual((w, h), (96, 64))
        return lambda x, y: tuple(rgb[3*(y*w+x):3*(y*w+x)+3])

    def assert_dominant(self, pixel, channel):
        self.assertGreater(pixel[channel], 80, pixel)
        self.assertGreater(pixel[channel], 2 * max(v for i, v in enumerate(pixel) if i != channel), pixel)

    def test_inactive_cycles_beats_active_all_and_active_cycles_breaks_ties(self):
        pixel = self.render('exact')
        for location in ((26, 32), (69, 32), (0, 0)):
            with self.subTest(location=location):
                self.assert_dominant(pixel(*location), 1)

    def test_all_fallback_ignores_active_eevee_and_active_all_breaks_ties(self):
        pixel = self.render('fallback')
        for location, channel in (((26, 32), 2), ((69, 32), 1), ((0, 0), 2)):
            with self.subTest(location=location):
                self.assert_dominant(pixel(*location), channel)

    def test_eevee_only_drives_neither_material_nor_world(self):
        pixel = self.render('eevee-only')
        for location in ((0, 0), (26, 32)):
            with self.subTest(location=location):
                self.assertEqual(pixel(*location), (0, 0, 0))
        self.assert_dominant(pixel(69, 32), 1)

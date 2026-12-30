"""Saved-angle mesh bevel against a Blender-authored, reopened ray oracle."""
import base64
import hashlib
import json
import re
import struct
import subprocess
import tempfile
import unittest
import zlib
from pathlib import Path

from test_blender45_inspect import BIN, FIXTURES
from test_blend_preview import saved_scene
from test_preview import png_rgb


class StaticBevelTests(unittest.TestCase):
    def run_still(self, source, mode):
        before = hashlib.sha256(source.read_bytes()).digest()
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'out.png'
            args = (['beauty', str(source), '--spp', '8', '--depth', '2', '--threads', '1']
                    if mode == 'beauty' else ['snapshot', str(source), '--' + mode])
            result = subprocess.run([BIN, 'stage', *args, '-o', output], cwd=directory,
                                    env={'PATH': '/nonexistent'}, capture_output=True,
                                    text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(list(Path(directory).iterdir()), [output])
            self.assertEqual(hashlib.sha256(source.read_bytes()).digest(), before)
            return png_rgb(output), result.stderr

    def run_mutation(self, data, mode='clay'):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'test.blend'
            source.write_bytes(data)
            return self.run_still(source, mode)

    def test_bevel_diagnostic_escapes_saved_labels_on_one_line(self):
        raw = (FIXTURES / 'static-bevel-45.blend').read_bytes()
        labels = [(b'OBUnsupported Stack\0', b'OBUnsupported\x1bStack\0'),
                  (b'Upstream Solidify\0', b'Upstream\nSolidify\0')]
        for old, new in labels:
            self.assertEqual(len(old), len(new))
            self.assertEqual(raw.count(old), 1)
            raw = raw.replace(old, new)
        _, log = self.run_mutation(raw)
        self.assertIn(r'bloodforge stage: Unsupported\x1bStack: unsupported modifier stack '
                      r'(Upstream\nSolidify) not evaluated; using base mesh', log.splitlines())
        unicode_label = 'Upstream\u2028Solidié'.encode() + b'\0'
        original = b'Upstream\nSolidify\0'
        # Keep the NUL within the fixed-width DNA field without shifting offsets.
        self.assertLessEqual(len(unicode_label), 64)
        at = raw.index(original)
        end = at + len(unicode_label)
        self.assertFalse(any(raw[at+len(original):end]))
        raw = raw[:at] + unicode_label + raw[end:]
        _, log = self.run_mutation(raw)
        self.assertIn(r'bloodforge stage: Unsupported\x1bStack: unsupported modifier stack '
                      r'(Upstream\u{2028}Solidié) not evaluated; using base mesh', log.splitlines())

    def test_disconnected_vertex_fans_fall_back_to_the_complete_base_mesh(self):
        base, _ = self.run_mutation(saved_scene(detached_fan=True))
        actual, log = self.run_mutation(saved_scene(bevel=True, detached_fan=True))
        self.assertIn('Corner cube: Bevel with unsupported mesh topology not evaluated; using base mesh', log)
        self.assertNotIn('local static Bevel geometry prepared', log)
        self.assertEqual(actual, base)

    def test_constant_blender52_uv_does_not_disable_bevel(self):
        sharp, _ = self.run_mutation(saved_scene(uv='dense'))
        dense, log = self.run_mutation(saved_scene(bevel=True, uv='dense'))
        self.assertIn('local static Bevel geometry prepared for 1 mesh objects', log)
        self.assertNotEqual(dense, sharp)
        single, log = self.run_mutation(saved_scene(bevel=True, uv='single'))
        self.assertIn('local static Bevel geometry prepared for 1 mesh objects', log)
        self.assertEqual(single, dense)

    def test_saved_bevel_changes_the_local_winner_and_material_regions(self):
        oracle = json.loads((FIXTURES / 'static-bevel-oracle.json').read_text())
        rows = list(struct.iter_unpack('<BBfBBf', zlib.decompress(base64.b64decode(oracle['rows']))))
        w, h = oracle['width'], oracle['height']
        colors = [bytes(c) for c in oracle['colors']]
        witness = oracle['names'].index('Depth Witness') + 1
        witness_pixels = [i for i, row in enumerate(rows) if row[0] == witness and row[3] != witness]
        self.assertEqual(len(witness_pixels), oracle['gained_witness'])
        self.assertGreaterEqual(len(witness_pixels), 25)
        self.assertEqual(len(rows), w*h)
        copies = {}
        for suffix in ('', '-zstd'):
            source = FIXTURES / f'static-bevel-45{suffix}.blend'
            for mode in ('color', 'clay', 'beauty'):
                with self.subTest(fixture=suffix, mode=mode):
                    (width, height, rgb), log = self.run_still(source, mode)
                    self.assertEqual((width, height), (w,h))
                    for value in (oracle['scene'], oracle['layer'], oracle['camera'], f"saved frame {oracle['frame']}"):
                        self.assertIn(value, log)
                    if not suffix:
                        copies[('pixels', mode)] = rgb
                        copies[('triangles', mode)] = re.search(r'(\d+) triangles', log).group(1)
                    pixels = [rgb[i:i+3] for i in range(0, len(rgb), 3)]
                    if mode == 'color':
                        wins = sum(pixels[i] == colors[rows[i][1]] for i in witness_pixels)
                        self.assertGreaterEqual(wins, 0.95*len(witness_pixels),
                                                f'beveled ridge exposes the rear witness: {wins}/{len(witness_pixels)} local winners')
                        # Score each material slot separately (not dominance-weighted).
                        for j, color in enumerate(colors):
                            region = [i for i, row in enumerate(rows) if row[1] == j]
                            if region:
                                good = sum(pixels[i] == color for i in region)
                                self.assertGreaterEqual(good, .96*len(region), (list(color), good, len(region)))
                    elif mode == 'clay':
                        misses = sum((p == bytes((28,31,38))) != (row[0] == 0) for p,row in zip(pixels, rows))
                        self.assertLessEqual(misses, 12, 'clamped corner silhouette')
                    else:
                        self.assertEqual(re.search(r'(\d+) triangles', log).group(1), copies[('triangles', 'clay')])
                        # The authored materials emit their own swatch. Keep
                        # the jitter band outside the primary-hit comparison;
                        # weak reflected radiance does not define a slot.
                        for j, color in enumerate(colors[1:], 1):
                            region = [y*w+x for y in range(1,h-1) for x in range(1,w-1)
                                      if all(rows[(y+dy)*w+x+dx][1] == j for dy in (-1,0,1) for dx in (-1,0,1))]
                            if region:
                                good = sum(all((a >= 100) == (b > 0) for a,b in zip(pixels[i], color)) for i in region)
                                self.assertGreaterEqual(good, .96*len(region), (list(color), good, len(region)))
                    self.assertRegex(log, r'Unsupported Width: .*not evaluated')
                    self.assertRegex(log, r'Unsupported Stack: .*Upstream Solidify.*not evaluated')
                    self.assertRegex(log, r'Clamped Five: .*Weighted Normal.*not evaluated')
                    if suffix:
                        self.assertEqual(rgb, copies[('pixels', mode)])

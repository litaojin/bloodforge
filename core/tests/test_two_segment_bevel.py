"""Independent reopened Blender geometry against three real native still routes."""
import base64
import json
import re
import struct
import unittest
import zlib

from test_blender45_inspect import FIXTURES
import test_static_bevel


def load_oracle():
    oracle = json.loads((FIXTURES / 'two-segment-bevel-oracle.json').read_text())
    rows = {int(n): list(struct.iter_unpack('<BBf', zlib.decompress(base64.b64decode(v['rows']))))
            for n, v in oracle['variants'].items()}
    return oracle, rows


class TwoSegmentBevelTests(unittest.TestCase):
    run_still = test_static_bevel.StaticBevelTests.run_still

    def test_two_segments_match_saved_silhouette_winners_and_slots(self):
        for version in (45, 52):
            oracle, rows = load_oracle()
            w, h = oracle['width'], oracle['height']
            self.assertTrue(all(len(v) == w*h for v in rows.values()))
            exact = rows[2]
            mask = [owner != 0 for owner, _, _ in exact]
            witness = oracle['names'].index('Depth Witness') + 1
            ridge = oracle['names'].index('Two Segment Ridge') + 1
            witness_pixels = [i for i, (a, b) in enumerate(zip(exact, rows[0]))
                              if a[0] == witness and b[0] == ridge and b[2] + .003 < a[2]]
            self.assertGreaterEqual(len(witness_pixels), 150)
            alternatives = {n: [i for i, row in enumerate(v) if (row[0] != 0) != mask[i]]
                            for n, v in rows.items() if n != 2}
            self.assertTrue(all(len(p) >= 150 for p in alternatives.values()))
            palette = [bytes(rgb) for rgb in oracle['colors']]
            copies = {}
            for suffix in ('', '-zstd'):
                source = FIXTURES / f'two-segment-bevel-{version}{suffix}.blend'
                for mode in ('clay', 'color', 'beauty'):
                    with self.subTest(version=version, compression=suffix, mode=mode):
                        (width, height, rgb), log = self.run_still(source, mode)
                        self.assertEqual((width, height), (w, h))
                        self.assertIn(oracle['camera'], log)
                        if version == 45:
                            for label in (oracle['scene'], oracle['layer'], f"saved frame {oracle['frame']}"):
                                self.assertIn(label, log)
                        elif mode == 'beauty':
                            self.assertIn(f"saved frame {oracle['frame']}", log)
                        self.assertIn('Unsupported Six: unsupported Bevel configuration not evaluated; using base mesh', log)
                        pixels = [rgb[i:i+3] for i in range(0, len(rgb), 3)]
                        if mode != 'beauty':
                            actual = [p != palette[0] for p in pixels]
                            for n, selected in alternatives.items():
                                hits = sum(actual[i] == mask[i] for i in selected)
                                self.assertGreaterEqual(hits, .95*len(selected),
                                                        f'2 vs {n} segments: {hits}/{len(selected)} silhouette witnesses; {log}')
                            self.assertLessEqual(sum(a != b for a, b in zip(mask, actual)), 30)
                        if mode == 'color':
                            hits = sum(pixels[i] == palette[exact[i][1]] for i in witness_pixels)
                            self.assertGreaterEqual(hits, .98*len(witness_pixels),
                                                    f'{hits}/{len(witness_pixels)} changed nearest winners')
                            for j, color in enumerate(palette):
                                region = [i for i, row in enumerate(exact) if row[1] == j]
                                hits = sum(pixels[i] == color for i in region)
                                self.assertGreaterEqual(hits, .98*len(region), (j, hits, len(region)))
                        elif mode == 'beauty':
                            triangles = re.search(r'(\d+) triangles', log).group(1)
                            self.assertEqual(int(triangles), oracle['variants']['2']['triangles'])
                            # Emissive swatches expose which material won. Exclude
                            # edge pixels where the path tracer jitters primary rays.
                            for j, color in enumerate(palette[1:], 1):
                                region = [y*w+x for y in range(1, h-1) for x in range(1, w-1)
                                          if all(exact[(y+dy)*w+x+dx][1] == j
                                                 for dy in (-1, 0, 1) for dx in (-1, 0, 1))]
                                self.assertGreaterEqual(len(region), 20)
                                hits = sum(all((a >= 100) == (b > 0) for a,b in zip(pixels[i], color)) for i in region)
                                self.assertGreaterEqual(hits, .95*len(region), (j, hits, len(region)))
                        if mode != 'clay':
                            self.assertIn('1 distinct packed textures bound to submitted triangles', log)
                            self.assertIn('0 textured faces without UVs, 0 triangles with invalid UVs', log)
                        self.assertIn('local static Bevel geometry prepared for 2 mesh objects', log)
                        if suffix:
                            self.assertEqual(rgb, copies[mode])
                        else:
                            copies[mode] = rgb

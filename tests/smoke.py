"""End-to-end smoke test: real Blood executable, real Blender I/O and disk formats."""
import collections
import json
import math
import pathlib
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
CLI = ROOT / 'bloodforge.py'
EXAMPLE = ROOT / 'examples' / 'beacon.bf'


def signed_tet(a, b, c):
    return (a[0] * (b[1] * c[2] - b[2] * c[1]) +
            a[1] * (b[2] * c[0] - b[0] * c[2]) +
            a[2] * (b[0] * c[1] - b[1] * c[0])) / 6


class RealPipeline(unittest.TestCase):
    def run_cli(self, *args, ok=True):
        result = subprocess.run([sys.executable, str(CLI), *map(str, args)], capture_output=True, text=True, check=False)
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def test_geometry_and_blender_roundtrip(self):
        with tempfile.TemporaryDirectory(prefix='bloodforge-smoke-') as tmp:
            out = pathlib.Path(tmp)
            for ext in ('json', 'obj', 'stl', 'blend', 'glb'):
                self.run_cli('build', EXAMPLE, '-o', out / f'beacon.{ext}')
            scene = json.loads((out / 'beacon.json').read_text())
            by_name = {obj['name']: obj for obj in scene['objects']}
            self.assertEqual(set(by_name), {'plinth', 'stem', 'collar', 'lens', 'panel'})
            for obj in by_name.values():
                with self.subTest(obj=obj['name']):
                    vertices = obj['vertices']
                    edges = collections.Counter()
                    volume = 0
                    for a, b, c in obj['faces']:
                        self.assertEqual(len({a, b, c}), 3)
                        edges.update(((a, b), (b, c), (c, a)))
                        volume += signed_tet(vertices[a], vertices[b], vertices[c])
                    self.assertTrue(all(math.isfinite(x) for v in vertices for x in v))
                    self.assertTrue(all(count == 1 and edges[b, a] == 1 for (a, b), count in edges.items()))
                    self.assertGreater(volume, 0)
                    if obj['name'] == 'panel':
                        self.assertAlmostEqual(volume, 0.28 * 0.045 * 0.13, places=7)
            info = json.loads(self.run_cli('inspect', EXAMPLE).stdout)
            self.assertAlmostEqual(info['bounds']['min'][2], 0, places=6)
            self.assertAlmostEqual(info['bounds']['max'][2], 0.8415, places=6)
            obj_data = (out / 'beacon.obj').read_text().splitlines()
            self.assertEqual(sum(line.startswith('o ') for line in obj_data), 5)
            self.assertEqual(sum(line.startswith('f ') for line in obj_data), info['triangle_count'])
            stl = (out / 'beacon.stl').read_bytes()
            self.assertEqual(struct.unpack_from('<I', stl, 80)[0], info['triangle_count'])
            self.assertEqual(len(stl), 84 + 50 * info['triangle_count'])
            self.assertEqual((out / 'beacon.glb').read_bytes()[:4], b'glTF')
            for ext in ('blend', 'glb'):
                reopened = json.loads(self.run_cli('inspect', out / f'beacon.{ext}').stdout)
                self.assertEqual(reopened['triangle_count'], info['triangle_count'])
                self.assertEqual({item['name'] for item in reopened['objects']}, set(by_name))
                for field in ('min', 'max'):
                    for actual, expected in zip(reopened['bounds'][field], info['bounds'][field]):
                        self.assertAlmostEqual(actual, expected, places=5)
            self.run_cli('convert', out / 'beacon.blend', '-o', out / 'from_blend.json')
            roundtrip = {obj['name']: obj for obj in json.loads((out / 'from_blend.json').read_text())['objects']}
            for actual, expected in zip(roundtrip['lens']['color'], by_name['lens']['color']):
                self.assertAlmostEqual(actual, expected, places=6)
            self.run_cli('convert', out / 'beacon.glb', '-o', out / 'from_glb.blend')
            again = json.loads(self.run_cli('inspect', out / 'from_glb.blend').stdout)
            self.assertEqual(again['triangle_count'], info['triangle_count'])

    def test_bad_source_creates_no_model(self):
        with tempfile.TemporaryDirectory(prefix='bloodforge-smoke-') as tmp:
            source, target = (pathlib.Path(tmp) / name for name in ('invalid.bf', 'bad.obj'))
            source.write_text('# invalid primitive\nbox bad -1 2 3\n', encoding='utf-8')
            result = self.run_cli('build', source, '-o', target, ok=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertRegex(result.stderr, r'line\s+2|:2(?::|\b)')
            self.assertFalse(target.exists())


if __name__ == '__main__':
    unittest.main(verbosity=2)

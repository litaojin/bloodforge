"""Black-box mesh contract checks; no third-party dependencies."""
import collections
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

CORE = Path(__file__).resolve().parents[1]
BIN = Path(os.environ.get('BLOODFORGE_CORE', CORE / 'bloodforge-core')).resolve()


def invoke(source):
    with tempfile.TemporaryDirectory() as folder:
        script = Path(folder) / 'test scene.bf'
        script.write_bytes(source.encode('utf-8') if isinstance(source, str) else source)
        return subprocess.run([BIN, script], capture_output=True, text=True, timeout=10)


def sub(a, b):
    return [x - y for x, y in zip(a, b)]


def cross(a, b):
    return [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]]


def dot(a, b):
    return sum(x*y for x, y in zip(a, b))


class CoreTests(unittest.TestCase):
    def scene(self, source):
        self.assertTrue(BIN.is_file(), f'CLI not built: {BIN}')
        result = invoke(source)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, '')
        data = json.loads(result.stdout, parse_constant=lambda s: self.fail(s))
        self.assertEqual(set(data), {'objects'})
        for obj in data['objects']:
            self.assertEqual(set(obj), {'name', 'vertices', 'faces', 'color'})
            self.assertEqual(len(obj['color']), 3)
            self.assertTrue(all(type(c) in (float, int) and 0 <= c <= 1 for c in obj['color']))
        return data['objects']

    def solid(self, obj, vertex_count, face_count, volume, center=(0, 0, 0)):
        vertices, faces = obj['vertices'], obj['faces']
        self.assertEqual(len(vertices), vertex_count)
        self.assertEqual(len(faces), face_count)
        for v in vertices:
            self.assertEqual(len(v), 3)
            self.assertTrue(all(type(x) in (float, int) and math.isfinite(x) for x in v))
        self.assertEqual(len(set(map(tuple, vertices))), vertex_count)
        edges = collections.Counter()
        used = set()
        contributions = []
        for f in faces:
            self.assertEqual(len(f), 3)
            self.assertEqual(len(set(f)), 3)
            self.assertTrue(all(type(i) is int and 0 <= i < vertex_count for i in f))
            used.update(f)
            a, b, c = [sub(vertices[i], center) for i in f]
            normal = cross(sub(b, a), sub(c, a))
            self.assertGreater(dot(normal, a), 0, f'non-outward or degenerate face: {f}')
            contributions.append(dot(a, cross(b, c)) / 6)
            i, j, k = f
            edges.update([(i, j), (j, k), (k, i)])
        self.assertEqual(used, set(range(vertex_count)))
        self.assertTrue(all(n == edges[b, a] == 1 for (a, b), n in edges.items()))
        self.assertEqual(vertex_count - len(edges)//2 + face_count, 2)
        self.assertAlmostEqual(math.fsum(contributions), volume, delta=volume*1e-9)

    def test_box_is_centered_closed_and_outward(self):
        [obj] = self.scene('box base 2 3 4\n')
        self.assertEqual(obj['name'], 'base')
        self.solid(obj, 8, 12, 24)
        self.assertEqual(set(map(tuple, obj['vertices'])),
                         {(x, y, z) for x in (-1, 1) for y in (-1.5, 1.5) for z in (-2, 2)})

    def test_cylinder_has_two_watertight_caps(self):
        for sides in (3, 11):
            with self.subTest(sides=sides):
                [obj] = self.scene(f'cylinder post 2 3 {sides}\n')
                self.solid(obj, 2*sides+2, 4*sides, 6*sides*math.sin(math.tau/sides))
                for x, y, z in obj['vertices']:
                    self.assertIn(z, (-1.5, 1.5))
                    if (x, y) != (0, 0):
                        self.assertAlmostEqual(math.hypot(x, y), 2)


    def sweep(self, kind, segments, sides, half=False):
        [obj] = self.scene(f'{kind} pipe 2 0.5 {segments} {sides}')
        points, faces = obj['vertices'], obj['faces']
        caps = 2 if half else 0
        self.assertEqual(len(points), (segments + int(half))*sides + caps)
        self.assertEqual(len(set(map(tuple, points))), len(points))
        self.assertEqual(len(faces), (2*segments + caps)*sides)
        edges = collections.Counter()
        volume = []
        for i, j, k in faces:
            a, b, c = (points[n] for n in (i, j, k))
            self.assertGreater(math.hypot(*cross(sub(b, a), sub(c, a))), 0)
            volume.append(dot(a, cross(b, c))/6)
            edges.update([(i, j), (j, k), (k, i)])
        self.assertEqual({i for i, j in edges}, set(range(len(points))))
        self.assertTrue(all(n == edges[j, i] == 1 for (i, j), n in edges.items()))
        self.assertEqual(len(points) - len(edges)//2 + len(faces), caps)
        area = sides*0.5**2*math.sin(math.tau/sides)/2
        angle = math.pi if half else math.tau
        self.assertAlmostEqual(math.fsum(volume), area*2*segments*math.sin(angle/segments))
        for x, y, z in points:
            if half:
                self.assertGreaterEqual(x, -1e-14)
                if [x, y, z] in ([0, -2, 0], [0, 2, 0]):
                    continue
            self.assertAlmostEqual(math.hypot(math.hypot(x, y)-2, z), 0.5)

    def test_sweep_script_bounds(self):
        for kind in ('torus', 'half_torus'):
            words = f'{kind} pipe 2 1 32 8'.split()
            for n in range(1, len(words)):
                self.rejected(' '.join(words[:n]), 1, f'expected {kind}')
            self.rejected(' '.join(words)+' 0', 1, f'expected {kind}')
            for tail, detail in [('0 1 3 3', 'radius'), ('10001 1 3 3', 'radius'),
                                 ('2 NaN 3 3', 'tube'), ('2 0 3 3', 'tube'),
                                 ('2 2 3 3', 'tube'), ('2 3 3 3', 'tube'),
                                 ('2 1 2 3', 'segments'), ('2 1 257 3', 'segments'),
                                 ('2 1 3 2', 'sides'), ('2 1 3 257', 'sides'),
                                 ('2 1 3 3.1', 'sides')]:
                self.rejected(f'box b 1 1 1\n{kind} pipe {tail}', 2, detail)

    def test_half_torus_has_two_flat_caps(self):
        self.sweep('half_torus', 3, 3, half=True)
        self.sweep('half_torus', 32, 16, half=True)

    def test_torus_has_welded_seams(self):
        self.sweep('torus', 3, 3)
        self.sweep('torus', 64, 16)

    def test_sphere_has_welded_poles_and_latitudes(self):
        for sides, rings in ((3, 2), (13, 7)):
            with self.subTest(sides=sides, rings=rings):
                [obj] = self.scene(f'sphere globe 2 {sides} {rings}\n')
                levels = [(-2*math.cos(math.pi*k/rings), 2*math.sin(math.pi*k/rings))
                          for k in range(rings+1)]
                volume = sum((z1-z0)*(r0*r0+r0*r1+r1*r1)/3
                             for (z0, r0), (z1, r1) in zip(levels, levels[1:]))
                volume *= sides*math.sin(math.tau/sides)/2
                self.solid(obj, sides*(rings-1)+2, 2*sides*(rings-1), volume)
                self.assertIn([0, 0, -2], obj['vertices'])
                self.assertIn([0, 0, 2], obj['vertices'])
                for point in obj['vertices']:
                    self.assertAlmostEqual(math.hypot(*point), 2)


    def test_transforms_are_independent_local_and_persistent(self):
        [original] = self.scene('box base 2 4 6')
        parts = ['move base -3 11 5', 'rotate base 23 -45 61', 'scale base 2 3 0.5']
        [obj] = self.scene('\n'.join(['box base 2 4 6', 'move base 99 99 99',
                                      'rotate base 80 80 80', 'scale base 4 4 4', *parts]))
        [reordered] = self.scene('\n'.join(['box base 2 4 6', *reversed(parts)]))
        self.assertEqual(obj, reordered)
        self.assertEqual(obj['faces'], original['faces'])
        self.solid(obj, 8, 12, 144, center=(-3, 11, 5))
        sx, sy, sz = (math.sin(math.radians(a)) for a in (23, -45, 61))
        cx, cy, cz = (math.cos(math.radians(a)) for a in (23, -45, 61))
        for (x, y, z), actual in zip(original['vertices'], obj['vertices']):
            x, y, z = 2*x, 3*y, z/2
            y, z = cx*y-sx*z, sx*y+cx*z
            x, z = cy*x+sy*z, -sy*x+cy*z
            for a, b in zip(actual, (cz*x-sz*y-3, sz*x+cz*y+11, z+5)):
                self.assertAlmostEqual(a, b)

    def test_color_is_per_object_with_last_value_winning(self):
        a, b = self.scene('box a 1 1 1\nsphere b 1 4 2\ncolor a 1 0 0\ncolor a 0.2 0.4 1\n')
        self.assertEqual(a['color'], [0.2, 0.4, 1])
        self.assertEqual(b['color'], [0.8, 0.8, 0.8])


    def rejected(self, source, line, detail):
        result = invoke(source)
        self.assertGreater(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertIn(f': line {line}:', result.stderr)
        self.assertIn(detail, result.stderr)

    def test_lexer_and_creation_order(self):
        source = '# 注释\r\n  \t\r\n\tbox _A-b9 1e0 2.0 3# inline\r\nbox _a 1 1 1'
        self.assertEqual([o['name'] for o in self.scene(source)], ['_A-b9', '_a'])
        self.assertEqual(self.scene(' \r\n# empty'), [])

    def test_invalid_lines_report_physical_line_and_do_not_print_partial_json(self):
        cases = {
            'warp base 1 1 1': 'unknown command', 'box': 'expected box',
            'sphere b 1 3 2 extra': 'expected sphere', 'move base 1 2': 'expected move',
            'box base 1 1 1': 'duplicate object', 'sphere base 1 3 2': 'duplicate object',
            'rotate missing 1 2 3': 'unknown object', 'color "quoted" 0 0 0': 'invalid name',
            'box 9bad 1 1 1': 'invalid name', 'box has.dot 1 1 1': 'invalid name',
            'cylinder café 1 1 3': 'invalid name', 'sphere -starts 1 3 2': 'invalid name',
        }
        for line, detail in cases.items():
            with self.subTest(line=line):
                self.rejected(f'# header\nbox base 1 1 1\n\n{line}', 4, detail)

    def test_bad_and_out_of_range_numbers_are_rejected(self):
        cases = {
            'box b 0 1 1': 'box dimension', 'box b -1 1 1': 'box dimension',
            'box b 1e999 1 1': 'box dimension', 'box b 1e-999 1 1': 'box dimension',
            'box b 1junk 1 1': 'box dimension', 'box b 1000001 1 1': 'box dimension',
            'cylinder b -1 2 10': 'radius', 'cylinder b 1 0 10': 'height',
            'cylinder b 1 2 257': 'sides', 'cylinder b 1 2 3.5': 'sides',
            'sphere b 1 2 4': 'sides', 'sphere b 1 3 1': 'rings',
            'sphere b 1 3 257': 'rings', 'sphere b 1 3 18446744073709551616': 'rings',
            'sphere b NaN 8 8': 'radius', 'color base 0 inf 0': 'color',
            'color base -0.1 0 0': 'color', 'color base 0 0 1.1': 'color',
            'scale base 1 -1 1': 'scale', 'scale base 1 0 1': 'scale',
            'scale base 1 1 1000001': 'scale', 'move base 1e999 0 0': 'move',
            'move base 1e30 0 0': 'move', 'rotate base 1e30 0 0': 'rotate',
        }
        for line, detail in cases.items():
            with self.subTest(line=line):
                self.rejected(f'box base 1 1 1\n{line}', 2, detail)

    def test_cli_errors_have_no_stdout(self):
        for args in ([], ['a', 'b'], [str(CORE / 'no-such-file.bf')]):
            with self.subTest(args=args):
                result = subprocess.run([BIN, *args], capture_output=True, text=True, timeout=10)
                self.assertGreater(result.returncode, 0)
                self.assertTrue(result.stderr)
                self.assertFalse(result.stdout)
        result = invoke(b'box base 1 1 1\n#\xff')
        self.assertGreater(result.returncode, 0)
        self.assertIn('UTF-8', result.stderr)
        self.assertFalse(result.stdout)


if __name__ == '__main__':
    unittest.main()

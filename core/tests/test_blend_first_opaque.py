"""Independent pixel-center oracle for saved glass, opaque fallback and cuts."""
from collections import Counter
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_blend_depth import read_depth
from test_blend_inspect import BIN
from test_blend_normals import read_normals
from test_blend_object_ids import read_object_ids

SOURCE = Path(__file__).with_name('fixtures') / 'first-opaque-glass.blend'
NAMES = ['Glass only object', 'Opaque slot override', 'Front face slots',
         'Unsupported controls', 'Rear', 'Nearer opaque']
CONTROLS = ['Target and diffuse alpha', 'Opaque mix', 'Linked glass', 'Muted glass',
            'Glass with volume', 'Glass with displacement', 'Principled transmission', 'Opaque mix']
# (label, object ID, plane Z, world bounds, authored winding normal Z)
PLANES = [
    ('All glass', 1, 2, (-1.68, -.90, -.18, .67), -1),
    ('Object override', 2, 2, (.62, 1.40, -.18, .67), -1),
    ('Target glass', 3, 2, (-.83, -.10, -.18, .67), -1),
    ('Opaque face slot', 3, 2, (-.02, .55, -.18, .67), -1),
    ('Rear', 5, 4, (-3.29, 3.33, -2.47, .46), 1),
    ('Nearer opaque', 6, 1.5, (-.56, -.31, -.08, .16), -1),
] + [(label, 4, 2, (-1.70+.43*i, -1.35+.43*i, -.84, -.43), -1)
     for i, label in enumerate(CONTROLS)]


def ray_oracle(cx, cy, u, v):
    hits = []
    for label, obj, z, (l, r, b, t), nz in PLANES:
        x, y = cx + u*z, cy + v*z
        if min(abs(x-l), abs(x-r), abs(y-b), abs(y-t)) < 1e-6:
            return None  # Avoid edge comparisons against rounded Blender float32 fields.
        if l < x < r and b < y < t:
            hits.append((z, label, obj, nz))
    hits.sort()
    for_glass = hits[0][1] if hits and hits[0][1] in {'All glass', 'Target glass'} else None
    visible = [h for h in hits if h[1] not in {'All glass', 'Target glass'}]
    depth, region, obj, normal = visible[0] if visible else (0, 'Background', 0, 0)
    if for_glass:
        region = f'{for_glass} → {region}'
    return region, (depth, (0, 0, normal), obj)


class BlendFirstOpaqueTests(unittest.TestCase):
    def run_pass(self, output, mode, *args):
        return subprocess.run([BIN, 'stage', 'video', SOURCE, mode, '-o', output, *args],
                              cwd=output.parent, env={'PATH': '/nonexistent'},
                              capture_output=True, text=True, timeout=30)

    def test_three_passes_hit_first_opaque_across_cut(self):
        expected_meta = [{'index': i, 'source_frame': i+7, 'camera': 'First' if i < 2 else 'Cut'}
                         for i in range(4)]
        commands = [('linear-depth', 'bdepth', read_depth), ('camera-normals', 'bnormals', read_normals),
                    ('object-ids', 'bids', read_object_ids)]
        masks = []
        with tempfile.TemporaryDirectory() as directory:
            for component, (mode, ext, decode) in enumerate(commands):
                with self.subTest(mode=mode):
                    output = Path(directory) / f'glass.{ext}'
                    result = self.run_pass(output, f'--{mode}')
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout, f'{output}\n')
                    manifest, frames = decode(output)
                    self.assertEqual((manifest['width'], manifest['height'], manifest['fps']), (96, 96, 4))
                    self.assertEqual([{k: m[k] for k in expected_meta[0]} for m in manifest['frames']], expected_meta)
                    if mode == 'object-ids':
                        self.assertEqual(manifest['objects'], [{'id': i, 'name': name}
                                                              for i, name in enumerate(NAMES, 1)])
                        self.assertFalse(any(1 in row for frame in frames for row in frame))
                    mask = bytes(any(p) if mode == 'camera-normals' else p != 0
                                 for frame in frames for row in frame for p in row)
                    if masks:
                        self.assertEqual(mask, masks[0])
                    masks.append(mask)
                    self.assertEqual(frames[0], frames[1])
                    self.assertEqual(frames[2], frames[3])
                    self.assertNotEqual(frames[0], frames[2])
                    for i in (0, 2):
                        counts, wrong = Counter(), Counter()
                        cx, cy = (0, 0) if i == 0 else (.21, .17)
                        for y, row in enumerate(frames[i]):
                            for x, value in enumerate(row):
                                ray = ray_oracle(cx, cy, (x+.5)/48-1, 1-(y+.5)/48)
                                if ray is None:
                                    continue
                                region, triple = ray
                                counts[region] += 1
                                if value != triple[component]:
                                    wrong[region] += 1
                        self.assertTrue(all(counts[k] > 5 for k in {
                            'All glass → Rear', 'All glass → Background', 'Target glass → Rear',
                            'Target glass → Background', 'Nearer opaque', 'Opaque face slot',
                            'Object override', 'Rear', 'Background', *CONTROLS}), counts)
                        for region, n in wrong.items():
                            with self.subTest(frame=i+7, region=region):
                                self.assertEqual(n, 0, f'{n}/{counts[region]} rays hit the wrong surface')
                    trim = Path(directory) / f'trim.{ext}'
                    result = self.run_pass(trim, f'--{mode}', '--time', '.5', '--end', '.75')
                    self.assertEqual(result.returncode, 0, result.stderr)
                    trim_meta, trim_frames = decode(trim)
                    self.assertEqual(trim_frames, [frames[2]])
                    self.assertEqual({k: trim_meta['frames'][0][k] for k in expected_meta[0]},
                                     dict(expected_meta[2], index=0))
                    if mode == 'object-ids':
                        self.assertEqual(trim_meta['objects'], manifest['objects'])
                    warnings = [line for line in result.stderr.splitlines() if 'unsupported optical material' in line]
                    self.assertEqual(len(warnings), len(set(CONTROLS)), warnings)
                    for name in set(CONTROLS):
                        self.assertEqual(sum(name in line for line in warnings), 1, warnings)

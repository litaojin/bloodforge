"""D2: saved Blender winding normals from the Vulkan depth-test winner."""
from collections import Counter
import json
import math
import os
from pathlib import Path
import re
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

from test_blend_depth import read_depth
from test_blend_first_opaque import CONTROLS, ray_oracle
from test_blend_inspect import BIN
from test_blend_normals import FIXTURES, read_normals
from test_blend_object_ids import read_object_ids
from test_blender52_moving_passes import ray_hits
from test_vulkan_blend_depth import EMBEDDED, projected_edge_distance


def nearby_opaque_normals(sample, x, y):
    left, right, bottom, top = sample['slopes']
    dx, dy = (right-left)/160, (top-bottom)/96
    for ox in (-1/256, 0, 1/256):
        for oy in (-1/256, 0, 1/256):
            local = dict(sample, slopes=(left+(x+ox)*dx, left+(x+1+ox)*dx,
                                        top-(y+1+oy)*dy, top-(y+oy)*dy))
            hits = next(ray_hits(1, 1, local))
            if hits is not None:
                yield next((n for _, name, n in hits if name != 'Glass'), (0, 0, 0))


class VulkanBlendNormals(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = {'PATH': '/nonexistent'}
        for key in ('VK_INSTANCE_LAYERS', 'VK_LAYER_PATH', 'VK_LAYER_SETTINGS_PATH', 'LD_LIBRARY_PATH',
                    'MESA_SHADER_CACHE_DISABLE', '__GL_SHADER_DISK_CACHE'):
            if key in os.environ:
                self.env[key] = os.environ[key]

    def software(self):
        icd = os.getenv('BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD')
        if not icd:
            self.skipTest('set BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD to the llvmpipe ICD')
        self.env.update(VK_DRIVER_FILES=icd, VK_ICD_FILENAMES=icd)

    def invoke(self, source, *flags, out='never.bnormals', backend='vulkan-software',
               mode='--camera-normals', binary=BIN):
        if not isinstance(source, Path):
            source = FIXTURES / f'{source}.blend'
        original = source.read_bytes()
        selection = ('--backend', backend) if backend else ()
        result = subprocess.run([binary, 'stage', 'video', source, mode, *selection, *flags, '-o', out],
                                cwd=self.root, env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(source.read_bytes(), original)
        return result

    def render(self, source, out, *flags, **selection):
        result = self.invoke(source, *flags, out=out, **selection)
        self.assertEqual((result.returncode, result.stdout), (0, out+'\n'), result.stderr)
        self.assertEqual(result.stderr.count('Vulkan software: llvmpipe'), 1, result.stderr)
        self.assertNotIn('Validation Error', result.stderr)
        return self.root / out, result.stderr

    def assert_refused(self, source, reason, *flags, status=1, **selection):
        before = set(self.root.iterdir())
        result = self.invoke(source, *flags, **selection)
        self.assertEqual((result.returncode, result.stdout), (status, ''), result.stderr)
        self.assertIn(reason, result.stderr)
        self.assertEqual(set(self.root.iterdir()), before, result.stderr)
        return result.stderr

    def test_mirrored_nonuniform_winding_and_axial_depth(self):
        self.software()
        normal_file, _ = self.render('normals-winding', 'winding.bnormals')
        depth_file, _ = self.render('normals-winding', 'winding.bdepth', mode='--linear-depth')
        meta, (normals,) = read_normals(normal_file)
        _, (depth,) = read_depth(depth_file)
        self.assertEqual((meta['space'], meta['axes'], meta['normal'], meta['background']),
                         ('camera', ['right', 'up', 'backward'], 'winding-geometric-triangle', [0, 0, 0]))
        # Independently authored transformed vertices (1.5,-.75,-3),
        # (-1.5,-.75,-2.5) and (0,.75,-3).
        # The negative scale reverses the winding; never face-forward it.
        expected = tuple(c/math.sqrt(38) for c in (-1, -1, -6))
        covered = 0
        for y, row in enumerate(normals):
            for x, value in enumerate(row):
                self.assertEqual(any(value), depth[y][x] > 0, (x, y))
                if any(value):
                    self.assertLessEqual(math.dist(value, expected), 2e-6, (x, y, value))
                    u, v = (x+.5)/32-1, 1-(y+.5)/32
                    z = 17.25/(6-u-v)  # Ray/plane intersection in camera space.
                    self.assertTrue(math.isclose(depth[y][x], z, rel_tol=2e-6), (x, y, z, depth[y][x]))
                    covered += 1
                else:
                    self.assertEqual(struct.pack('<fff', *value), bytes(12), (x, y))
        self.assertGreater(covered, 100)
        self.assertLessEqual(math.dist(normals[32][32], expected), 2e-6)
        print(f'D2 mirrored nonuniform triangle: {covered} covered samples, signed XYZ {expected}')

    def test_near_clipped_original_triangle_and_reversed_draw_order(self):
        self.software()
        # Independently authored original vertices, no clipping fan in the oracle.
        tilted = dict(name='Tilted', points=((-.4, -.4, -.5), (1.6, -1.6, -4), (0, 1.6, -3)))
        a, b, c, d = ((.1, -.35, -1.2), (.5, -.35, -1.2), (.5, 0, -1.2), (.1, 0, -1.2))
        sample = dict(near=1, far=10, slopes=(-1, 1, -1, 1), triangles=[tilted,
                      dict(name='Front', points=(a, b, c)), dict(name='Front', points=(a, c, d))])
        previous = None
        for fixture in ('color', 'color-reversed'):
            normal_file, _ = self.render(fixture, f'{fixture}.bnormals', '--end', '.01')
            depth_file, _ = self.render(fixture, f'{fixture}.bdepth', '--end', '.01', mode='--linear-depth')
            _, (normals,) = read_normals(normal_file)
            _, (depth,) = read_depth(depth_file)
            counts, overlaps = Counter(), Counter()
            for at, hits in enumerate(ray_hits(96, 96, sample)):
                y, x = divmod(at, 96)
                n, z = normals[y][x], depth[y][x]
                self.assertEqual(any(n), z > 0, (fixture, x, y))
                if hits is None or any(abs(h[0]-1) < 1e-7 for h in hits):
                    continue
                expected_z, name, expected_n = hits[0] if hits else (0, 'background', (0, 0, 0))
                self.assertLessEqual(math.dist(n, expected_n), 2e-6, (fixture, x, y, name))
                self.assertTrue(math.isclose(z, expected_z, rel_tol=2e-6), (fixture, x, y, z, expected_z))
                counts[name] += 1
                if len(hits) > 1:
                    overlaps[name] += 1
            self.assertTrue(all(counts[k] > 100 for k in ('Front', 'Tilted', 'background')), counts)
            self.assertGreater(overlaps['Front'], 20)
            if previous is not None:
                self.assertEqual(previous, normals)
            previous = normals
            print(f'D2 clipped {fixture}: {sum(counts.values())}/9216 rays, {dict(counts)}, overlap {dict(overlaps)}')

    def test_first_opaque_cut_and_nonzero_trim(self):
        self.software()
        fixture = 'first-opaque-glass'
        normal_file, stderr = self.render(fixture, 'full.bnormals')
        depth_file, _ = self.render(fixture, 'full.bdepth', mode='--linear-depth')
        ids_file, _ = self.render(fixture, 'full.bids', mode='--object-ids')
        meta, normals = read_normals(normal_file)
        _, depths = read_depth(depth_file)
        _, ids = read_object_ids(ids_file)
        labels = [dict(index=i, source_frame=i+7, camera='First' if i < 2 else 'Cut') for i in range(4)]
        self.assertEqual(meta, dict(format='bloodforge-camera-normals-v1', width=96, height=96, fps=4,
                                    space='camera', axes=['right', 'up', 'backward'],
                                    normal='winding-geometric-triangle', background=[0, 0, 0],
                                    frame_bytes=len(b'PF\n96 96\n-1.0\n')+96*96*12, frames=labels))
        counts = Counter()
        for i, frame in enumerate(normals):
            cx, cy = (0, 0) if i < 2 else (.21, .17)
            for y, row in enumerate(frame):
                for x, value in enumerate(row):
                    z, obj = depths[i][y][x], ids[i][y][x]
                    self.assertTrue(any(value) == (z > 0) == (obj > 0), (i, x, y))
                    if not obj:
                        self.assertEqual(struct.pack('<fff', *value), bytes(12))
                    ray = ray_oracle(cx, cy, (x+.5)/48-1, 1-(y+.5)/48)
                    if ray is not None:
                        region, (expected_z, expected_n, expected_obj) = ray
                        self.assertEqual((value, obj), (expected_n, expected_obj), (i, x, y, region))
                        self.assertTrue(math.isclose(z, expected_z, rel_tol=2e-6), (i, x, y, region, z))
                        counts[region] += 1
        self.assertTrue(all(counts[k] > 5 for k in {'All glass → Rear', 'All glass → Background',
                        'Target glass → Rear', 'Target glass → Background', 'Nearer opaque',
                        'Opaque face slot', 'Object override', 'Rear', 'Background', *CONTROLS}), counts)
        self.assertEqual(stderr.count('unsupported optical material'), len(set(CONTROLS)))
        trim_file, _ = self.render(fixture, 'trim.bnormals', '--time', '.25', '--end', '.75')
        trim_meta, trim = read_normals(trim_file)
        self.assertEqual(trim, normals[1:3])
        self.assertNotEqual(trim[0], trim[1])
        self.assertEqual(trim_meta, dict(meta, frames=[dict(frame, index=i) for i, frame in enumerate(labels[1:3])]))
        print(f'D2 first opaque: {sum(counts.values())}/36864 rays, {dict(counts)}')

    def test_far_clip_excludes_the_beyond_far_surface(self):
        self.software()
        normal_file, _ = self.render('depth-scaled', 'scaled.bnormals')
        _, (normals,) = read_normals(normal_file)
        for y, row in enumerate(normals):
            for x, value in enumerate(row):
                u, v = (x+.5)/32-1, (24-y-.5)/32
                if -.75 < u < -.1 and -.5 < v < .5:
                    self.assertEqual(value, (0., 0., 1.), (x, y))
                else:
                    self.assertEqual(struct.pack('<fff', *value), bytes(12), (x, y))

    def author(self, version, script):
        blender = os.getenv(f'BLENDER{version}_LTS')
        if not blender:
            self.skipTest(f'set BLENDER{version}_LTS to the pinned Blender LTS executable')
        folder = self.root / script.removesuffix('.py')
        folder.mkdir()
        env = {k: v for k, v in os.environ.items() if not k.startswith('BLENDER_USER_')}
        env.update(HOME=str(folder), LC_ALL='C', **{f'XDG_{k}_HOME': str(folder / k.lower())
                                                   for k in ('CONFIG', 'CACHE', 'DATA')})
        result = subprocess.run([Path(blender).resolve(), '--background', '--factory-startup', '--disable-autoexec',
                                 '--threads', '2', '--python-exit-code', '71', '--python', FIXTURES / script,
                                 '--', folder], cwd=folder, capture_output=True, text=True, env=env, timeout=120)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return folder

    def check_reopened(self, version, folder, stem, info):
        flags = ('--time', str(1/24), '--end', str(5/24))
        raw_header = b'BLENDER-v405' if version == 45 else b'BLENDER17-01v0502'
        blobs = []
        for enc in ('raw', 'zstd'):
            source = folder / f'{stem}-{enc}.blend'
            self.assertTrue(source.read_bytes().startswith(raw_header if enc == 'raw' else b'\x28\xb5\x2f\xfd'))
            nfile, _ = self.render(source, f'{source.stem}.bnormals', *flags)
            dfile, _ = self.render(source, f'{source.stem}.bdepth', *flags, mode='--linear-depth')
            meta, normals = read_normals(nfile)
            _, depths = read_depth(dfile)
            blobs.append(nfile.read_bytes())
            samples = info[enc][1:5]
            self.assertEqual((meta['width'], meta['height'], meta['fps']), (160, 96, 24))
            self.assertEqual(meta['frames'], [dict(index=i, source_frame=s['frame'], camera=s['camera'])
                                             for i, s in enumerate(samples)])
            self.assertEqual([(s['frame'], s['camera']) for s in samples], [(12, 'A'), (13, 'A'), (14, 'B'), (15, 'B')])
            self.assertNotEqual(normals[0], normals[1], 'within-shot geometry must move')
            self.assertNotEqual(normals[1], normals[2], 'cut must change the normal image')
            counts, overlaps = Counter(), Counter()
            edges = checked = ambiguous = max_edge = max_n = max_z = 0
            vectors = set()
            for i, sample in enumerate(samples):
                for at, hits in enumerate(ray_hits(160, 96, sample)):
                    y, x = divmod(at, 160)
                    n, d = normals[i][y][x], depths[i][y][x]
                    self.assertEqual(any(n), d > 0, (i, x, y))
                    if not d:
                        self.assertEqual(struct.pack('<fff', *n), bytes(12))
                    else:
                        self.assertTrue(math.isclose(math.hypot(*n), 1, abs_tol=1e-6), (i, x, y, n))
                    if hits is None:
                        self.assertTrue(any(math.dist(n, nearby) <= 2e-6
                                            for nearby in nearby_opaque_normals(sample, x, y)), (i, x, y, n))
                        ambiguous += 1
                        continue
                    solid = [hit for hit in hits if hit[1] != 'Glass']
                    z, name, expected = solid[0] if solid else (0, 'background', (0, 0, 0))
                    expected_depth = z*.375
                    error = math.dist(n, expected)
                    checked += 1
                    if error > 2e-6 or not math.isclose(d, expected_depth, rel_tol=2e-6):
                        distance = projected_edge_distance(sample, x+.5, y+.5)
                        self.assertLessEqual(distance, 1/128, (version, stem, enc, i, x, y, name, n, expected, d, expected_depth))
                        self.assertTrue(any(math.dist(n, nearby) <= 2e-6
                                            for nearby in nearby_opaque_normals(sample, x, y)), (i, x, y, n))
                        max_edge = max(max_edge, distance)
                        edges += 1
                        continue
                    counts[name] += 1
                    max_n = max(max_n, error)
                    max_z = max(max_z, abs(d-expected_depth))
                    if len(solid) > 1:
                        overlaps[name] += 1
                    if name in ('Shutter', 'Gear'):
                        counts[f'{name} frame {sample["frame"]}'] += 1
                    if name == 'Gear':
                        self.assertLess(n[2], -.25)
                        vectors.add(tuple(round(c, 4) for c in n))
            self.assertGreater(counts['background'], 100)
            self.assertLessEqual(edges, 16, 'only a handful of subpixel edge witnesses may differ')
            if stem == 'gear':
                self.assertGreater(len(vectors), 24)
                self.assertGreater(counts['Tie first'], 100)
                self.assertTrue(all(counts[f'Gear frame {f}'] > 100 for f in range(12, 16)), counts)
            else:
                self.assertTrue(all(overlaps[k] > 100 for k in ('Mover', 'Stationary')), overlaps)
                if version == 45:
                    self.assertEqual([bool(counts[f'Shutter frame {f}']) for f in range(12, 16)],
                                     [False, True, True, False])
            print(f'D2 {version} {stem} {enc}: {checked}/61440 centre rays, {ambiguous} ambiguous; {edges} edge differences '
                  f'(max {max_edge:g} px); max signed XYZ error {max_n:g}, max axial error {max_z:g} m; '
                  f'{len(vectors)} gear vectors; winners {dict(counts)}, overlaps {dict(overlaps)}')
        self.assertEqual(blobs[0], blobs[1])

    def test_blender45_motion_visibility_and_gear(self):
        self.software()
        folder = self.author(45, 'author_blender45_data.py')
        self.check_reopened(45, folder, 'cut', json.loads((folder / 'oracle.json').read_text()))
        for stem, reason in (('rotation-raw', 'only location and render visibility keys'),
                             ('modifier-raw', 'unparented and have no modifiers'),
                             ('folded-raw', 'folded quad requires preview-only tessellation')):
            stderr = self.assert_refused(folder / f'{stem}.blend', reason)
            self.assertNotIn('stage: Vulkan', stderr)
        folder = self.author(45, 'author_vulkan_blend_normals.py')
        self.check_reopened(45, folder, 'gear', json.loads((folder / 'gear-oracle.json').read_text()))

    def test_blender52_motion_and_gear(self):
        self.software()
        folder = self.author(52, 'author_blender52_moving_passes.py')
        info = json.loads((folder / 'moving-passes-oracle.json').read_text())
        self.check_reopened(52, folder, 'cut', {enc: info[f'cut-{enc}.blend']['frames'] for enc in ('raw', 'zstd')})
        for stem in ('moving-fold-raw', 'stationary-fold-zstd'):
            stderr = self.assert_refused(folder / f'{stem}.blend', 'folded quad requires preview-only tessellation')
            self.assertNotIn('stage: Vulkan', stderr)
        folder = self.author(52, 'author_vulkan_blend_normals.py')
        self.check_reopened(52, folder, 'gear', json.loads((folder / 'gear-oracle.json').read_text()))

    def check_saved_d32_winner(self, version):
        self.software()
        folder = self.author(version, 'author_vulkan_blend_depth_winner.py')
        raw_header = b'BLENDER-v405' if version == 45 else b'BLENDER17-01v0502'
        for stem, winner, normal_z in (('equal-first', 1, 1), ('equal-reverse', 1, -1),
                                        ('near-metric', 2, -1), ('near-unitless', 1, 1)):
            blobs = []
            for enc, magic in (('raw', raw_header), ('zstd', b'\x28\xb5\x2f\xfd')):
                with self.subTest(stem=stem, encoding=enc):
                    source = folder / f'{stem}-{enc}.blend'
                    self.assertTrue(source.read_bytes().startswith(magic))
                    saved = json.loads(source.with_suffix('.json').read_text())
                    unitless = stem == 'near-unitless'
                    scale = 1.0 if unitless else .375
                    self.assertEqual((saved['unit'], saved['scale']), ('NONE' if unitless else 'METRIC', .375))
                    faces = saved['faces']
                    order = [('Back plus', [0, 1, 2]), ('Front minus', [0, 2, 1])]
                    if stem == 'equal-reverse':
                        order.reverse()
                    self.assertEqual([(f['name'], f['winding']) for f in faces], order)
                    distances = [-f['origin'] - f['vertex_z'] for f in faces]
                    # These flat triangles have no depth gradient. Confirm on reopened
                    # geometry that the metric pair differs by exactly one D32 ULP.
                    numerator = 2 if unitless else 1
                    words = [struct.unpack('<I', struct.pack('<f', numerator / (dist * scale)))[0]
                             for dist in distances]
                    self.assertEqual(words[1] - words[0], int(stem == 'near-metric'))
                    if stem.startswith('near-'):
                        self.assertGreater(distances[0], distances[1])
                    files = [self.render(source, f'{source.stem}.{ext}', mode=mode)[0]
                             for ext, mode in (('bnormals', '--camera-normals'), ('bids', '--object-ids'),
                                               ('bdepth', '--linear-depth'))]
                    blobs.append([path.read_bytes() for path in files])
                    normal_meta, (normals,) = read_normals(files[0])
                    id_meta, (ids,) = read_object_ids(files[1])
                    depth_meta, (depth,) = read_depth(files[2])
                    for meta in (normal_meta, id_meta, depth_meta):
                        self.assertEqual((meta['width'], meta['height']), (64, 64))
                    counts = Counter()
                    for nrow, irow, drow in zip(normals, ids, depth):
                        for n, obj, z in zip(nrow, irow, drow):
                            self.assertTrue(bool(any(n)) == bool(obj) == (z > 0))
                            if obj:
                                self.assertEqual(n[:2], (0, 0))
                                self.assertTrue(math.isclose(z, distances[winner - 1] * scale, rel_tol=2e-6))
                                counts[n[2], obj] += 1
                    print(f'D2 {version} {stem} {enc}: D32 {words}, normal Z × ID pixel counts {dict(counts)}')
                    self.assertEqual(counts, {(normal_z, winner): 242}, 'saved Vulkan normal/ID winner mismatch')
            if len(blobs) == 2:
                self.assertEqual(blobs[0], blobs[1])

    def test_blender45_saved_d32_winner(self):
        self.check_saved_d32_winner(45)

    def test_blender52_saved_d32_winner(self):
        self.check_saved_d32_winner(52)

    def test_cpu_default_matches_frozen_bytes(self):
        baseline = os.getenv('BLOODFORGE_TEST_BLEND_NORMALS_BASELINE')
        if not baseline:
            self.skipTest('set BLOODFORGE_TEST_BLEND_NORMALS_BASELINE to the frozen pre-change executable')
        for fixture in ('normals-winding', 'first-opaque-glass', 'camera-cuts-three-shot', 'color'):
            with self.subTest(fixture=fixture):
                old, new = f'{fixture}-old.bnormals', f'{fixture}-new.bnormals'
                a = self.invoke(fixture, out=old, backend=None, binary=Path(baseline).resolve())
                b = self.invoke(fixture, out=new, backend=None)
                self.assertEqual((a.returncode, a.stdout), (0, old+'\n'), a.stderr)
                self.assertEqual((b.returncode, b.stdout, b.stderr), (0, new+'\n', a.stderr))
                self.assertEqual((self.root / old).read_bytes(), (self.root / new).read_bytes())

    def test_explicit_backend_and_narrow_admission(self):
        binary = self.root / 'bloodforge'
        shutil.copy2(BIN, binary)
        missing = str(self.root / 'missing-icd.json')
        self.env.update(VK_DRIVER_FILES=missing, VK_ICD_FILENAMES=missing)
        unavailable = 'vkCreateInstance' if EMBEDDED else 'optional Vulkan module unavailable'
        self.assert_refused('normals-winding', unavailable, binary=binary)
        self.assert_refused('camera-cuts-three-shot', 'must align with a saved frame', '--time', '.01', binary=binary)
        self.assert_refused('normals-winding', 'even width and height', '--width', '65', binary=binary)
        self.assert_refused('camera-cuts-orthographic', 'perspective', binary=binary)
        self.assert_refused('camera-cuts-three-shot', 'camera normals output exceeds 512 MiB',
                            '--end', '.75', '--width', '4096', '--height', '4096', binary=binary)
        self.assert_refused('normals-winding', '--backend must be', backend='auto', status=2)
        self.assert_refused('normals-winding', 'does not support EGL', backend='egl-software', status=2)
        self.assert_refused('normals-winding', 'exclusive', '--clay', status=2)
        self.assert_refused('normals-winding', 'serial', '--cpu-frame-workers', '1', status=2)
        self.assert_refused('normals-winding', 'does not accept', '--timings', status=2)
        self.assert_refused('normals-winding', 'does not accept', '--extended-work', status=2)
        self.assert_refused('normals-winding', 'mutually exclusive', '--object-ids', status=2)
        self.assert_refused('normals-winding', 'unsupported native preview option: --device', '--device',
                            '01234567-89ab-cdef-0123-456789abcdef', backend='vulkan', status=2)

    def test_hardware_refuses_llvmpipe_and_software_refuses_missing_icd(self):
        self.software()
        self.assert_refused('normals-winding', 'no eligible Vulkan hardware device', backend='vulkan')
        absent = str(self.root / 'missing-icd.json')
        self.env.update(VK_DRIVER_FILES=absent, VK_ICD_FILENAMES=absent)
        self.assert_refused('normals-winding', 'vkCreateInstance')

    def test_no_clobber_including_dangling_symlink(self):
        self.software()
        output = self.root / 'never.bnormals'
        output.write_bytes(b'keep')
        self.assert_refused('normals-winding', 'output already exists')
        self.assertEqual(output.read_bytes(), b'keep')
        output.unlink()
        output.symlink_to('nonexistent')
        self.assert_refused('normals-winding', 'output already exists')
        self.assertEqual(output.readlink(), Path('nonexistent'))

    @unittest.skipUnless(sys.platform == 'linux' and shutil.which('cc'), 'requires Linux and a C compiler')
    def test_second_submission_failed_wait_discards_staging(self):
        self.software()
        sdk = shlex.split(os.getenv('VULKAN_CPPFLAGS', ''))
        headers = subprocess.run(['cc', *sdk, '-E', '-x', 'c', '-'], input='#include <vulkan/vulkan.h>\n',
                                 capture_output=True, text=True)
        if headers.returncode:
            self.skipTest('set VULKAN_CPPFLAGS to the Vulkan headers')
        shim = self.root / ('libvulkan.so.1' if EMBEDDED else 'vulkan-wait-inject.so')
        dispatch = []
        if EMBEDDED:
            real = os.getenv('BLOODFORGE_TEST_REAL_VULKAN_LOADER')
            if not real:
                self.skipTest('set BLOODFORGE_TEST_REAL_VULKAN_LOADER to an absolute system loader')
            dispatch = ['-DBF_TEST_EMBEDDED=1', '-Wl,-soname,libvulkan.so.1']
            self.env.update(LD_LIBRARY_PATH=str(self.root), BF_TEST_REAL_VULKAN_LOADER=real)
        subprocess.run(['cc', *sdk, *dispatch, '-Wall', '-Wextra', '-Werror', '-shared', '-fPIC',
                        Path(__file__).with_name('vulkan_wait_inject.c'), '-ldl', '-o', shim], check=True)
        self.env.update(LD_PRELOAD=str(shim), BF_TEST_VULKAN_WAIT_MODE='pending-timeout')
        stderr = self.assert_refused('first-opaque-glass', 'camera normals session quarantined', '--end', '.75')
        self.assertEqual(re.findall(r'^wait inject: submit ([0-9]+) \([1-9][0-9]* nonempty draws\)$',
                                    stderr, re.MULTILINE), ['1', '2'])
        pending = 'fence VK_NOT_READY' if EMBEDDED else 'real fence not ready'
        self.assertEqual(re.findall(rf'^wait inject: {pending} before wait ([0-9]+)$',
                                    stderr, re.MULTILINE), ['1', '2'], stderr)
        self.assertIn('wait inject: real recovery wait 2 => 2', stderr)
        self.assertIn('wait inject: pending at process exit, module resident=1', stderr)
        if EMBEDDED:
            self.assertIn('wait inject: fence VK_NOT_READY at immediate exit', stderr)
            self.assertIn('wait inject: immediate exit status=1', stderr)
            self.assertNotIn('UNSAFE exit destructor', stderr)
        self.assertNotIn('wait inject: EARLY', stderr)
        self.assertNotIn('wait inject: destroy device', stderr)
        print(stderr)

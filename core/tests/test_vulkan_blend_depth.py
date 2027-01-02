"""D1: independent saved Blender axial-depth oracles and strict Vulkan controls."""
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
from unittest.mock import patch

from test_blend_depth import FIXTURES, read_depth
from test_blend_first_opaque import CONTROLS, ray_oracle
from test_blend_inspect import BIN
from test_blender52_moving_passes import ray_hits

EMBEDDED = os.getenv('BLOODFORGE_TEST_VULKAN_LAYOUT') == 'embedded'


def nearby_opaque_depths(sample, x, y):
    left, right, bottom, top = sample['slopes']
    dx, dy = (right-left)/160, (top-bottom)/96
    for ox in (-1/256, 0, 1/256):
        for oy in (-1/256, 0, 1/256):
            local = dict(sample, slopes=(left+(x+ox)*dx, left+(x+1+ox)*dx,
                                         top-(y+1+oy)*dy, top-(y+oy)*dy))
            hits = next(ray_hits(1, 1, local))
            if hits is not None:
                yield next((z for z, name, _ in hits if name != 'Glass'), 0)


def projected_edge_distance(sample, x, y):
    left, right, bottom, top = sample['slopes']
    closest = math.inf
    for triangle in sample['triangles']:
        points = [(160*(a/-z-left)/(right-left), 96*(top-b/-z)/(top-bottom))
                  for a, b, z in triangle['points']]
        for (ax, ay), (bx, by) in zip(points, points[1:]+points[:1]):
            dx, dy = bx-ax, by-ay
            length_sq = dx*dx+dy*dy
            if length_sq:
                t = max(0, min(1, ((x-ax)*dx+(y-ay)*dy)/length_sq))
                closest = min(closest, math.hypot(x-ax-t*dx, y-ay-t*dy))
    return closest


class VulkanBlendDepth(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = {'PATH': '/nonexistent'}
        for key in ('VK_INSTANCE_LAYERS', 'VK_LAYER_PATH', 'LD_LIBRARY_PATH'):
            if key in os.environ:
                self.env[key] = os.environ[key]

    def software(self):
        icd = os.getenv('BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD')
        if not icd:
            self.skipTest('set BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD to the llvmpipe ICD')
        self.env.update(VK_DRIVER_FILES=icd, VK_ICD_FILENAMES=icd)

    def invoke(self, source, *flags, out='never.bdepth', backend='vulkan-software', binary=BIN,
               mode='--linear-depth', **kwargs):
        path = source if isinstance(source, Path) else FIXTURES / (source + '.blend')
        original = path.read_bytes()
        selection = ('--backend', backend) if backend else ()
        result = subprocess.run([binary, 'stage', 'video', path, mode, *selection, *flags, '-o', out],
                                cwd=self.root, env=self.env, capture_output=True, text=True,
                                timeout=60, **kwargs)
        self.assertEqual(path.read_bytes(), original)
        return result

    def render(self, source, out, *flags, **kwargs):
        r = self.invoke(source, *flags, out=out, **kwargs)
        self.assertEqual((r.returncode, r.stdout), (0, out+'\n'), r.stderr)
        if kwargs.get('backend', 'vulkan-software'):
            self.assertEqual(r.stderr.count('Vulkan software: llvmpipe'), 1, r.stderr)
            self.assertNotIn('Validation Error', r.stderr)
        return read_depth(self.root / out), r.stderr

    def assert_refused(self, source, reason, *flags, status=1, **kwargs):
        initial = set(self.root.iterdir())
        r = self.invoke(source, *flags, **kwargs)
        self.assertEqual((r.returncode, r.stdout), (status, ''), r.stderr)
        self.assertIn(reason, r.stderr)
        self.assertEqual(set(self.root.iterdir()), initial, r.stderr)
        return r.stderr

    def test_units_clipping_and_zero_background(self):
        self.software()
        (meta, (pixels,)), _ = self.render('depth-scaled', 'scaled.bdepth')
        self.assertEqual(meta, dict(format='bloodforge-linear-depth-v1', width=64, height=48,
                                    fps=24, units='m', axis='camera_-Z', background=0,
                                    meters_per_blender_unit=.25, frame_bytes=64*48*4+len(b'Pf\n64 48\n-1.0\n'),
                                    frames=[dict(index=0, source_frame=1, camera='Front', near_m=.25, far_m=1)]))
        counts = Counter()
        for y, row in enumerate(pixels):
            for x, value in enumerate(row):
                u, v = (x+.5)/32-1, (24-y-.5)/32
                expected = .5 if -.75 < u < -.1 and -.5 < v < .5 else 0
                self.assertEqual(struct.pack('<f', value), struct.pack('<f', expected), (x, y))
                counts[expected] += 1
        self.assertTrue(all(counts[k] > 0 for k in (0, .5)))
        print('D1 scaled oracle:', dict(counts))

    def test_first_opaque_oracle_across_nonzero_trim_and_cut(self):
        self.software()
        (meta, frames), stderr = self.render('first-opaque-glass', 'glass.bdepth')
        self.assertEqual((meta['width'], meta['height'], meta['fps']), (96, 96, 4))
        self.assertEqual([(f['index'], f['source_frame'], f['camera']) for f in meta['frames']],
                         [(i, i+7, 'First' if i < 2 else 'Cut') for i in range(4)])
        counts = Counter()
        max_error = 0
        for i, pixels in enumerate(frames):
            cx, cy = (0, 0) if i < 2 else (.21, .17)
            for y, row in enumerate(pixels):
                for x, value in enumerate(row):
                    ray = ray_oracle(cx, cy, (x+.5)/48-1, 1-(y+.5)/48)
                    if ray is None:
                        continue
                    region, (expected, _, _) = ray
                    counts[region] += 1
                    if not expected:
                        self.assertEqual(struct.pack('<f', value), b'\0'*4, (i, x, y, region))
                    else:
                        self.assertTrue(math.isclose(value, expected, rel_tol=2e-6), (i, x, y, region, value))
                        max_error = max(max_error, abs(value-expected))
        self.assertTrue(all(counts[k] > 5 for k in {
            'All glass → Rear', 'All glass → Background', 'Target glass → Rear',
            'Target glass → Background', 'Nearer opaque', 'Opaque face slot',
            'Object override', 'Rear', 'Background', *CONTROLS}), counts)
        self.assertEqual(len([l for l in stderr.splitlines() if 'unsupported optical material' in l]),
                         len(set(CONTROLS)))
        (trim, crossing), _ = self.render('first-opaque-glass', 'trim.bdepth', '--time', '.25', '--end', '.75')
        self.assertEqual(crossing, frames[1:3])
        self.assertNotEqual(crossing[0], crossing[1])
        self.assertEqual(trim['frames'], [dict(row, index=i) for i, row in enumerate(meta['frames'][1:3])])
        print(f'D1 glass oracle: {sum(counts.values())} rays, {96*96*4-sum(counts.values())} ambiguous, '
              f'max depth error {max_error:g} m, regions {dict(counts)}')

    @unittest.skipUnless(shutil.which('zstd'), 'requires a test-only zstd decoder')
    def test_zstd_and_raw_saved_camera_clip_bytes_match(self):
        self.software()
        raw = self.root / 'raw.blend'
        subprocess.run(['zstd', '-dq', FIXTURES / 'camera-cuts-three-shot.blend', '-o', raw], check=True)
        self.assertTrue(raw.read_bytes().startswith(b'BLENDER'))
        opts = ('--time', '.5', '--end', '2.25')
        (meta, _), _ = self.render(raw, 'raw.bdepth', *opts)
        self.render('camera-cuts-three-shot', 'zstd.bdepth', *opts)
        self.assertEqual((self.root / 'raw.bdepth').read_bytes(), (self.root / 'zstd.bdepth').read_bytes())
        self.assertEqual([f['source_frame'] for f in meta['frames']], list(range(23, 30)))
        self.assertGreater(len({f['camera'] for f in meta['frames']}), 1)

    def test_cpu_default_matches_frozen_bytes(self):
        baseline = os.getenv('BLOODFORGE_TEST_DEPTH_BASELINE')
        if not baseline:
            self.skipTest('set BLOODFORGE_TEST_DEPTH_BASELINE to the frozen pre-change executable')
        for source in ('depth-scaled', 'first-opaque-glass', 'camera-cuts-three-shot'):
            with self.subTest(source=source):
                _, old = self.render(source, 'old.bdepth', backend=None, binary=Path(baseline).resolve())
                _, new = self.render(source, 'new.bdepth', backend=None)
                self.assertEqual(old, new)
                self.assertEqual((self.root / 'old.bdepth').read_bytes(), (self.root / 'new.bdepth').read_bytes())
                (self.root / 'old.bdepth').unlink()
                (self.root / 'new.bdepth').unlink()

    def test_strict_backends_and_unselected_modes(self):
        self.software()
        self.assert_refused('depth-scaled', 'no eligible Vulkan hardware device', backend='vulkan')
        self.assert_refused('depth-scaled', '--backend must be', backend='auto', status=2)
        self.assert_refused('depth-scaled', 'omit --backend', backend='egl-software', status=2)
        self.assert_refused('depth-scaled', 'exclusive', '--clay', status=2)
        self.assert_refused('depth-scaled', 'does not accept', '--extended-work', status=2)
        self.assert_refused('depth-scaled', 'serial', '--cpu-frame-workers', '1', status=2)
        for flag in ('--camera-normals', '--object-ids'):
            self.assert_refused('depth-scaled', 'Vulkan requires an explicit', mode=flag, status=2)
        missing = str(self.root / 'missing-icd.json')
        self.env.update(VK_DRIVER_FILES=missing, VK_ICD_FILENAMES=missing)
        self.assert_refused('depth-scaled', 'vkCreateInstance')

    def test_admission_precedes_device_open(self):
        binary = self.root / 'bloodforge'
        shutil.copy2(BIN, binary)
        missing = str(self.root / 'missing-icd.json')
        self.env.update(VK_DRIVER_FILES=missing, VK_ICD_FILENAMES=missing)
        unavailable = 'vkCreateInstance' if EMBEDDED else 'optional Vulkan module unavailable'
        self.assert_refused('depth-scaled', unavailable, binary=binary)
        self.assert_refused('camera-cuts-three-shot', 'must align with a saved frame', '--time', '.01', binary=binary)
        self.assert_refused('depth-scaled', 'even width and height', '--width', '65', '--height', '48', binary=binary)
        self.assert_refused('camera-cuts-orthographic', 'perspective', binary=binary)

    def test_input_and_output_caps_precede_device_open(self):
        binary = self.root / 'bloodforge'
        shutil.copy2(BIN, binary)
        too_large = self.root / 'oversize.blend'
        with too_large.open('wb') as stream:
            stream.truncate(256*1024**2+1)
        # Don't read the intentionally oversized input back into the harness.
        r = subprocess.run([binary, 'stage', 'video', too_large, '--linear-depth',
                            '--backend', 'vulkan-software', '-o', 'never.bdepth'], cwd=self.root,
                           env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual((r.returncode, r.stdout), (1, ''), r.stderr)
        self.assertIn('regular file of at most 256 MiB', r.stderr)
        self.assertEqual(set(self.root.iterdir()), {binary, too_large})
        self.assert_refused('camera-cuts-three-shot', 'linear depth output exceeds 512 MiB',
                            '--width', '4096', '--height', '4096', '--end', '2', binary=binary)

    def check_motion(self, version, author, oracle, refusals):
        self.software()
        blender = os.getenv(f'BLENDER{version}_LTS')
        if not blender:
            self.skipTest(f'set BLENDER{version}_LTS to the pinned Blender LTS executable')
        folder = self.root / 'author'
        folder.mkdir()
        env = {k: v for k, v in os.environ.items() if not k.startswith('BLENDER_USER_')}
        env.update(HOME=str(folder), LC_ALL='C', **{f'XDG_{k}_HOME': str(folder / k.lower())
                                                   for k in ('CONFIG', 'CACHE', 'DATA')})
        subprocess.run([Path(blender).resolve(), '--background', '--factory-startup', '--disable-autoexec',
                        '--threads', '2', '--python-exit-code', '71', '--python', FIXTURES / author, '--', folder],
                       check=True, capture_output=True, env=env, timeout=120)
        info = json.loads((folder / oracle).read_text())
        scale = .375
        blobs = {}
        for enc in ('raw', 'zstd'):
            with self.subTest(version=version, encoding=enc):
                samples = (info[enc] if version == 45 else info[f'cut-{enc}.blend']['frames'])[1:5]
                source = folder / f'cut-{enc}.blend'
                out = f'cut-{enc}.bdepth'
                flags = ('--time', str(1/24), '--end', str(5/24))
                (meta, frames), _ = self.render(source, out, *flags)
                self.assertEqual((meta['width'], meta['height'], meta['fps'], meta['meters_per_blender_unit']),
                                 (160, 96, 24, scale))
                self.assertEqual([(f['source_frame'], f['camera']) for f in meta['frames']],
                                 [(12, 'A'), (13, 'A'), (14, 'B'), (15, 'B')])
                self.assertEqual(meta['frames'], [dict(index=i, source_frame=s['frame'], camera=s['camera'],
                                                       near_m=s['near']*scale, far_m=s['far']*scale)
                                                  for i, s in enumerate(samples)])
                counts, overlaps = Counter(), Counter()
                max_error = max_edge_distance = edge_differences = checked = ambiguous = 0
                for i, sample in enumerate(samples):
                    for at, hits in enumerate(ray_hits(160, 96, sample)):
                        y, x = divmod(at, 160)
                        value = frames[i][y][x]
                        checked += 1
                        if hits is None:
                            ambiguous += 1
                            self.assertTrue(any(math.isclose(value, z*scale, rel_tol=2e-6)
                                                for z in nearby_opaque_depths(sample, x, y)), (i, x, y, value))
                            continue
                        solid = [hit for hit in hits if hit[1] != 'Glass']
                        depth, name, _ = solid[0] if solid else (0, 'background', None)
                        matches = (math.isclose(value, depth*scale, rel_tol=2e-6) if depth
                                   else struct.pack('<f', value) == b'\0'*4)
                        if not matches:
                            # Device coverage snaps projected vertices to a subpixel grid.
                            # Bound nonmatching winners to a narrow analytical edge band.
                            distance = projected_edge_distance(sample, x+.5, y+.5)
                            self.assertLessEqual(distance, 1/128, (i, x, y, name, value, depth*scale))
                            nearby = list(nearby_opaque_depths(sample, x, y))
                            self.assertTrue(any(math.isclose(value, z*scale, rel_tol=2e-6) for z in nearby),
                                            (i, x, y, name, value, nearby))
                            max_edge_distance = max(max_edge_distance, distance)
                            edge_differences += 1
                            continue
                        counts[name] += 1
                        if len(solid) > 1:
                            overlaps[name] += 1
                        if depth:
                            max_error = max(max_error, abs(value-depth*scale))
                        if name == 'Shutter':
                            counts[f'Shutter frame {sample["frame"]}'] += 1
                self.assertTrue(all(overlaps[k] > 100 for k in ('Mover', 'Stationary')), overlaps)
                self.assertGreater(counts['background'], 100)
                print(f'D1 Blender {version} {enc}: {checked}/61440 rays, '
                      f'{edge_differences} edge differences (max {max_edge_distance:g} px), {ambiguous} ambiguous centres, '
                      f'max agreeing depth error {max_error:g} m, winners {dict(counts)}, overlaps {dict(overlaps)}')
                if version == 45:
                    self.assertEqual([bool(counts[f'Shutter frame {f}']) for f in range(12, 16)],
                                     [False, True, True, False])
                blobs[enc] = (self.root / out).read_bytes()
        if len(blobs) == 2:
            self.assertEqual(blobs['raw'], blobs['zstd'])
        for stem, diagnostic in refusals:
            stderr = self.assert_refused(folder / f'{stem}.blend', diagnostic)
            self.assertNotIn('Vulkan software:', stderr)

    def test_45_location_visibility_and_narrow_geometry(self):
        self.check_motion(45, 'author_blender45_data.py', 'oracle.json', (
            ('rotation-raw', 'only location and render visibility keys'),
            ('modifier-raw', 'unparented and have no modifiers'),
            ('folded-raw', 'folded quad requires preview-only tessellation'),
        ))

    def test_52_location_and_narrow_geometry(self):
        self.check_motion(52, 'author_blender52_moving_passes.py', 'moving-passes-oracle.json', (
            ('moving-fold-raw', 'folded quad requires preview-only tessellation'),
            ('stationary-fold-zstd', 'folded quad requires preview-only tessellation'),
        ))

    def test_no_clobber_including_dangling_symlink(self):
        self.software()
        output = self.root / 'never.bdepth'
        output.write_bytes(b'keep')
        self.assert_refused('depth-scaled', 'output already exists')
        self.assertEqual(output.read_bytes(), b'keep')
        output.unlink()
        output.symlink_to('nonexistent')
        self.assert_refused('depth-scaled', 'output already exists')
        self.assertEqual(output.readlink(), Path('nonexistent'))

    @unittest.skipUnless(sys.platform == 'linux' and shutil.which('cc'), 'requires Linux and a C compiler')
    def test_second_frame_output_write_failure_discards_staging(self):
        self.software()
        shim = self.root / 'fail_project_write.so'
        subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-shared', '-fPIC',
                        Path(__file__).with_name('fail_project_write.c'), '-ldl', '-o', shim], check=True)
        flags = ('--time', '.25', '--end', '.75')
        self.render('first-opaque-glass', 'control.bdepth', *flags)
        data = (self.root / 'control.bdepth').read_bytes()
        header_end = 12 + struct.unpack_from('<I', data, 8)[0]
        stride = json.loads(data[12:header_end])['frame_bytes']
        self.assertEqual(len(data), header_end + 2*stride)
        after = header_end + stride
        for offset, receipts in ((0, ['ENOSPC at 0 (destination absent)']),
                                 (after, [f'EINTR at {after}', f'short write at {after}: 7 bytes',
                                          f'ENOSPC at {after+7} (destination absent)'])):
            with self.subTest(offset=offset), patch.dict(self.env, LD_PRELOAD=str(shim),
                    BF_TEST_WRITE_OUTPUT=str(self.root / 'never.bdepth'), BF_TEST_WRITE_AFTER=str(offset)):
                stderr = self.assert_refused('first-opaque-glass', 'write preview', *flags)
                self.assertEqual(stderr.count('Vulkan software: llvmpipe'), 1, stderr)
                self.assertEqual(re.findall(r'^write fault: (.*)$', stderr, re.MULTILINE), receipts)

    @unittest.skipUnless(sys.platform == 'linux' and shutil.which('cc'), 'requires Linux and a C compiler')
    def test_close_failure_discards_staging(self):
        self.software()
        shim = self.root / 'fail_depth_close.so'
        subprocess.run(['cc', '-Wall', '-Wextra', '-Werror', '-shared', '-fPIC',
                        Path(__file__).with_name('fail_depth_close.c'), '-ldl', '-o', shim], check=True)
        self.env.update(LD_PRELOAD=str(shim),
                        BLOODFORGE_TEST_DEPTH_STAGING_PREFIX=str(self.root / '.never.bdepth.blood-tmp-'),
                        BLOODFORGE_TEST_DEPTH_OUTPUT=str(self.root / 'never.bdepth'))
        stderr = self.assert_refused('depth-scaled', 'write preview')
        self.assertIn('injected staging close EIO (destination absent)', stderr)
        self.assertEqual(stderr.count('Vulkan software: llvmpipe'), 1, stderr)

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
        stderr = self.assert_refused('first-opaque-glass', 'linear depth session quarantined', '--end', '.75')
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

"""D3: saved Blender integer IDs from Vulkan; decode and intersect saved geometry independently."""
from collections import Counter
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

from test_blend_first_opaque import CONTROLS, NAMES, SOURCE as GLASS, ray_oracle
from test_blend_depth import read_depth
from test_blend_inspect import BIN
from test_blend_object_ids import FIXTURES, SOURCE as SHARED, read_object_ids, shared_mesh_ray
from test_blender52_moving_passes import ray_hits
from test_vulkan_blend_depth import EMBEDDED, projected_edge_distance


class VulkanBlendIds(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = {'PATH': '/nonexistent', 'MESA_SHADER_CACHE_DISABLE': 'true', '__GL_SHADER_DISK_CACHE': '0'}
        self.backend = 'vulkan-software'
        self.device = 'Vulkan software: llvmpipe'
        for key in ('VK_INSTANCE_LAYERS', 'VK_LAYER_PATH', 'LD_LIBRARY_PATH'):
            if key in os.environ:
                self.env[key] = os.environ[key]

    def software(self):
        icd = os.getenv('BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD')
        if not icd:
            self.skipTest('set BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD to the llvmpipe ICD')
        self.env.update(VK_DRIVER_FILES=icd, VK_ICD_FILENAMES=icd)

    def oracle_device(self):
        # Hardware acceptance uses a caller-verified single exposed GPU.
        model = os.getenv('BLOODFORGE_TEST_BLEND_IDS_HARDWARE_MODEL')
        if not model:
            return self.software()
        self.backend = 'vulkan'
        self.device = f'Vulkan hardware: {model}'
        for key in ('VK_DRIVER_FILES', 'VK_ICD_FILENAMES', 'MESA_VK_DEVICE_SELECT',
                    'MESA_VK_DEVICE_SELECT_FORCE_DEFAULT_DEVICE'):
            if key in os.environ:
                self.env[key] = os.environ[key]

    def invoke(self, source, *flags, out='never.bids', backend='vulkan-software', binary=BIN, mode='--object-ids'):
        original = source.read_bytes()
        selection = ('--backend', backend) if backend else ()
        result = subprocess.run([binary, 'stage', 'video', source, mode, *selection,
                                 *flags, '-o', out], cwd=self.root, env=self.env,
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(source.read_bytes(), original)
        return result

    def render(self, source, out, *flags):
        result = self.invoke(source, *flags, out=out, backend=self.backend)
        self.assertEqual((result.returncode, result.stdout), (0, out+'\n'), result.stderr)
        self.assertEqual(result.stderr.count(self.device), 1, result.stderr)
        self.assertNotIn('Validation Error', result.stderr)
        return read_object_ids(self.root / out), result.stderr

    def check_depth_mask(self, source, ids, *flags):
        out = 'control.bdepth'
        result = self.invoke(source, *flags, out=out, backend=self.backend, mode='--linear-depth')
        self.assertEqual((result.returncode, result.stdout), (0, out+'\n'), result.stderr)
        self.assertEqual(result.stderr.count(self.device), 1, result.stderr)
        meta, depths = read_depth(self.root / out)
        (self.root / out).unlink()
        labels, frames = ids
        for key in ('width', 'height', 'fps'):
            self.assertEqual(meta[key], labels[key])
        self.assertEqual([{k: label[k] for k in ('index', 'source_frame', 'camera')}
                          for label in meta['frames']], labels['frames'])
        self.assertEqual([[[bool(x) for x in row] for row in frame] for frame in depths],
                         [[[bool(x) for x in row] for row in frame] for frame in frames])

    def assert_refused(self, source, reason, *flags, status=1, **selection):
        initial = set(self.root.iterdir())
        result = self.invoke(source, *flags, **selection)
        self.assertEqual((result.returncode, result.stdout), (status, ''), result.stderr)
        self.assertIn(reason, result.stderr)
        self.assertEqual(set(self.root.iterdir()), initial, result.stderr)
        return result.stderr

    def test_first_opaque_integer_winners_across_saved_cut_and_trim(self):
        self.oracle_device()
        (meta, frames), stderr = self.render(GLASS, 'full.bids')
        self.check_depth_mask(GLASS, (meta, frames))
        frame_labels = [dict(index=i, source_frame=i+7, camera='First' if i < 2 else 'Cut')
                        for i in range(4)]
        self.assertEqual(meta, dict(format='bloodforge-object-ids-v1', width=96, height=96, fps=4,
                                    encoding='u32le', row_order='top-to-bottom', background=0,
                                    frame_bytes=4*96*96, frames=frame_labels,
                                    objects=[dict(id=i, name=name) for i, name in enumerate(NAMES, 1)]))
        counts = Counter()
        for i, frame in enumerate(frames):
            cx, cy = (0, 0) if i < 2 else (.21, .17)
            for y, row in enumerate(frame):
                for x, value in enumerate(row):
                    ray = ray_oracle(cx, cy, (x+.5)/48-1, 1-(y+.5)/48)
                    if ray is not None:
                        region, (_, _, expected) = ray
                        self.assertEqual(value, expected, (i, x, y, region))
                        counts[region] += 1
        self.assertTrue(all(counts[k] > 5 for k in {
            'All glass → Rear', 'All glass → Background', 'Target glass → Rear',
            'Target glass → Background', 'Nearer opaque', 'Opaque face slot',
            'Object override', 'Rear', 'Background', *CONTROLS}), counts)
        self.assertEqual(stderr.count('unsupported optical material'), len(set(CONTROLS)))
        (trim, crossing), _ = self.render(GLASS, 'trim.bids', '--time', '.25', '--end', '.75')
        self.assertEqual(crossing, frames[1:3])
        self.assertNotEqual(crossing[0], crossing[1])
        self.assertEqual(trim, dict(meta, frames=[dict(frame, index=i)
                                                 for i, frame in enumerate(frame_labels[1:3])]))
        print(f'D3 first opaque: {sum(counts.values())}/{96*96*4} rays; {dict(counts)}')

    @unittest.skipUnless(shutil.which('zstd'), 'requires a test-only zstd decoder')
    def test_shared_mesh_ids_and_first_coplanar_winner_raw_and_zstd(self):
        self.oracle_device()
        raw = self.root / 'shared-raw.blend'
        subprocess.run(['zstd', '-dq', SHARED, '-o', raw], check=True)
        self.assertTrue(raw.read_bytes().startswith(b'BLENDER17-01v0502'))
        (meta, frames), _ = self.render(SHARED, 'zstd.bids')
        self.check_depth_mask(SHARED, (meta, frames))
        self.assertEqual(meta['objects'], [dict(id=i, name=name) for i, name in enumerate(
            ('Fog', 'Zulu rear', 'Alpha front', 'Tie'), 1)])
        self.assertEqual(meta['frames'], [dict(index=i, source_frame=i+7, camera='First' if i < 2 else 'Cut')
                                          for i in range(4)])
        counts = Counter()
        for i, frame in enumerate(frames):
            cx, cy = (0, 0) if i < 2 else (.8, .47)
            for y, row in enumerate(frame):
                for x, value in enumerate(row):
                    ray = shared_mesh_ray(cx, cy, (x+.5)/48-1, 1-(y+.5)/48)
                    if ray is not None:
                        region, expected = ray
                        self.assertEqual(value, expected, (i, x, y, region))
                        counts[region] += 1
        for region in ('fog', 'overlap', 'front', 'rear', 'background'):
            self.assertGreater(counts[region], 100, counts)
        self.render(raw, 'raw.bids')
        self.assertEqual((self.root / 'raw.bids').read_bytes(), (self.root / 'zstd.bids').read_bytes())
        print(f'D3 shared/tied objects: {sum(counts.values())}/{96*96*4} rays; {dict(counts)}')

    def test_cpu_default_matches_frozen_bytes(self):
        baseline = os.getenv('BLOODFORGE_TEST_IDS_BASELINE')
        if not baseline:
            self.skipTest('set BLOODFORGE_TEST_IDS_BASELINE to the frozen pre-change executable')
        for i, source in enumerate((GLASS, SHARED)):
            old, new = f'{i}-old.bids', f'{i}-new.bids'
            a = self.invoke(source, out=old, backend=None, binary=Path(baseline).resolve())
            b = self.invoke(source, out=new, backend=None)
            self.assertEqual((a.returncode, a.stdout), (0, old+'\n'), a.stderr)
            self.assertEqual((b.returncode, b.stdout, b.stderr), (0, new+'\n', a.stderr))
            self.assertEqual((self.root / old).read_bytes(), (self.root / new).read_bytes())

    def test_explicit_selection_and_admission_before_module(self):
        binary = self.root / 'bloodforge'
        shutil.copy2(BIN, binary)
        unavailable = 'vkCreateInstance' if EMBEDDED else 'optional Vulkan module unavailable'
        if EMBEDDED:
            absent = str(self.root / 'missing-icd.json')
            self.env.update(VK_DRIVER_FILES=absent, VK_ICD_FILENAMES=absent)
        self.assert_refused(SHARED, unavailable, binary=binary)
        self.assert_refused(SHARED, 'must align with a saved frame', '--time', '.01', binary=binary)
        self.assert_refused(SHARED, 'even width and height', '--width', '97', binary=binary)
        self.assert_refused(FIXTURES / 'camera-cuts-orthographic.blend', 'perspective', binary=binary)
        self.assert_refused(SHARED, 'exclusive', '--clay', status=2)
        self.assert_refused(SHARED, 'does not accept', '--extended-work', status=2)
        self.assert_refused(SHARED, 'serial', '--cpu-frame-workers', '1', status=2)
        self.assert_refused(SHARED, '--backend must be', backend='auto', status=2)
        self.assert_refused(SHARED, 'omit --backend for CPU', backend='egl-software', status=2)

    def test_hardware_refuses_software_icd_and_software_refuses_missing_icd(self):
        self.software()
        self.assert_refused(SHARED, 'no eligible Vulkan hardware device', backend='vulkan')
        absent = str(self.root / 'missing-icd.json')
        self.env.update(VK_DRIVER_FILES=absent, VK_ICD_FILENAMES=absent)
        self.assert_refused(SHARED, 'vkCreateInstance')

    def test_no_clobber_including_dangling_symlink(self):
        self.software()
        output = self.root / 'never.bids'
        output.write_bytes(b'keep')
        self.assert_refused(SHARED, 'output already exists')
        self.assertEqual(output.read_bytes(), b'keep')
        output.unlink()
        output.symlink_to('nonexistent')
        self.assert_refused(SHARED, 'output already exists')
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
        stderr = self.assert_refused(SHARED, 'object IDs session quarantined', '--end', '.75')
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

    def check_motion(self, version, author, oracle, names, refusals):
        self.oracle_device()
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
        ids = {name: i for i, name in enumerate(names, 1)}
        visible_ids = {0, *(i for name, i in ids.items() if name != 'Glass')}
        header = b'BLENDER-v405' if version == 45 else b'BLENDER17-01v0502'
        blobs = {}
        for enc in ('raw', 'zstd'):
            source = folder / f'cut-{enc}.blend'
            self.assertTrue(source.read_bytes().startswith(b'\x28\xb5\x2f\xfd' if enc == 'zstd' else header))
            samples = (info[enc] if version == 45 else info[source.name]['frames'])[1:5]
            out = f'cut-{enc}.bids'
            (meta, frames), _ = self.render(source, out, '--time', str(1/24), '--end', str(5/24))
            self.check_depth_mask(source, (meta, frames), '--time', str(1/24), '--end', str(5/24))
            self.assertEqual((meta['width'], meta['height'], meta['fps']), (160, 96, 24))
            self.assertEqual(meta['objects'], [dict(id=i, name=name) for name, i in ids.items()])
            self.assertEqual(meta['frames'], [dict(index=i, source_frame=i+12, camera='A' if i < 2 else 'B')
                                             for i in range(4)])
            self.assertEqual(meta['frames'], [dict(index=i, source_frame=s['frame'], camera=s['camera'])
                                             for i, s in enumerate(samples)])
            counts, overlaps = Counter(), Counter()
            checked = edge_differences = 0
            max_edge_distance = 0.0
            for i, sample in enumerate(samples):
                for at, hits in enumerate(ray_hits(160, 96, sample)):
                    y, x = divmod(at, 160)
                    value = frames[i][y][x]
                    self.assertIn(value, visible_ids)
                    if hits is None:
                        continue
                    solid = [hit for hit in hits if hit[1] != 'Glass']
                    name = solid[0][1] if solid else 'background'
                    checked += 1
                    if value != ids.get(name, 0):
                        # Vulkan snaps coverage to subpixel precision. Keep differences
                        # only at projected edges, and require exact integer interiors.
                        distance = projected_edge_distance(sample, x+.5, y+.5)
                        self.assertLessEqual(distance, 1/128, (enc, i, x, y, name, value))
                        max_edge_distance = max(max_edge_distance, distance)
                        edge_differences += 1
                        continue
                    counts[name] += 1
                    if len(solid) > 1:
                        overlaps[name] += 1
                    if name == 'Shutter':
                        counts[f'Shutter frame {sample["frame"]}'] += 1
            self.assertTrue(all(overlaps[k] > 100 for k in ('Mover', 'Stationary')), overlaps)
            self.assertGreater(counts['background'], 100)
            if version == 45:
                self.assertEqual([bool(counts[f'Shutter frame {f}']) for f in range(12, 16)],
                                 [False, True, True, False])
            blobs[enc] = (self.root / out).read_bytes()
            print(f'D3 Blender {version} {enc}: {checked}/61440 rays, '
                  f'{edge_differences} edge differences (max {max_edge_distance:g} px); '
                  f'winners {dict(counts)}, overlaps {dict(overlaps)}')
        self.assertEqual(blobs['raw'], blobs['zstd'])
        for stem, diagnostic in refusals:
            stderr = self.assert_refused(folder / f'{stem}.blend', diagnostic, backend=self.backend)
            self.assertNotIn(self.device, stderr)

    def test_45_location_visibility_and_narrow_geometry(self):
        self.check_motion(45, 'author_blender45_data.py', 'oracle.json',
                          ('Mover', 'Stationary', 'Shutter', 'Glass'), (
                              ('rotation-raw', 'only location and render visibility keys'),
                              ('modifier-raw', 'unparented and have no modifiers'),
                              ('folded-raw', 'folded quad requires preview-only tessellation'),
                          ))

    def test_52_location_and_narrow_geometry(self):
        self.check_motion(52, 'author_blender52_moving_passes.py', 'moving-passes-oracle.json',
                          ('Mover', 'Stationary'), (
                              ('moving-fold-raw', 'folded quad requires preview-only tessellation'),
                              ('stationary-fold-zstd', 'folded quad requires preview-only tessellation'),
                          ))

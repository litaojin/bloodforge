"""D6: exact native object IDs on a named software Vulkan device."""
import json
import math
import os
from pathlib import Path
import re
import resource
import shlex
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import unittest

from test_vulkan_single import EMBEDDED, MISSING_BACKEND, wait_shim_flags
from test_project_passes import BIN
from test_vulkan_project_depth import FPS, H, W, intersections


class VulkanProjectIds(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.geometry = self.root / 'set.bf'
        self.geometry.write_text('box ZBack 4.3 3.1 .5\nmove ZBack .17 .24 -4.54\n'
                                 + ''.join(f'box Hidden{i} 1 1 1\nmove Hidden{i} 0 0 -30\n' for i in range(255))
                                 + 'box Tilt 1.65 1.17 .4\nrotate Tilt 0 23 0\nmove Tilt 0 .114 -2.72\n'
                                 'box ATie 1.65 1.17 .4\nrotate ATie 0 23 0\nmove ATie 0 .114 -2.72\n'
                                 'box Near .32 .36 .42\nmove Near .83 -.43 -.51\n'
                                 'box Far 90 90 .3\nmove Far 0 0 -30\n')
        self.scene = self.root / 'set.bfs.json'
        self.project = dict(version=1, geometry='set.bf', fps=FPS, duration=1,
                            nodes=[dict(name='A', camera=dict(yfov_degrees=90, znear=.8, zfar=6)),
                                   dict(name='B', camera=dict(yfov_degrees=90, znear=.59, zfar=5),
                                        translation=[.68, 0, 0]),
                                   dict(name='Rig'), dict(name='Tilt', parent='Rig'), dict(name='ATie', parent='Rig')],
                            events=[dict(id='cut', frame=4)],
                            tracks=[dict(node='Rig', path='translation', interpolation='LINEAR',
                                         frames=[0, dict(event='cut', offset=0), 7],
                                         values=[[-.82, 0, 0], [.16, 0, 0], [.97, 0, 0]])],
                            shots=[dict(id='one', camera='A', start=0, end=4),
                                   dict(id='two', camera='B', start=4, end=8)])
        self.save()
        self.env = {'PATH': '/nonexistent'}

    def save(self):
        self.scene.write_text(json.dumps(self.project))

    def software(self):
        icd = os.getenv('BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD')
        if not icd:
            self.skipTest('set BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD to the llvmpipe ICD')
        self.env.update(VK_DRIVER_FILES=icd, VK_ICD_FILENAMES=icd)
        self.env.update({k: os.environ[k] for k in ('VK_INSTANCE_LAYERS', 'VK_LAYER_PATH', 'LD_LIBRARY_PATH')
                         if k in os.environ})

    def invoke(self, *flags, out='never.bids', backend='vulkan-software', binary=BIN,
               mode='object-ids', shots=True, size=(W, H), **kwargs):
        return subprocess.run([binary, 'stage', 'video', self.scene, *(['--shots'] if shots else []),
                               '--'+mode, '--width', str(size[0]), '--height', str(size[1]),
                               *(['--backend', backend] if backend else []), *flags, '-o', out],
                              cwd=self.root, env=self.env, capture_output=True, text=True, timeout=60, **kwargs)

    def render(self, out, *flags, backend='vulkan-software', binary=BIN):
        result = self.invoke(*flags, out=out, backend=backend, binary=binary)
        self.assertEqual((result.returncode, result.stdout), (0, out+'\n'), result.stderr)
        if backend:
            self.assertEqual(result.stderr.count('Vulkan software: llvmpipe'), 1, result.stderr)
            self.assertNotIn('Validation Error', result.stderr)
        else:
            self.assertEqual(result.stderr, '')
        return (self.root / out).read_bytes()

    def decode(self, data, first, stop):
        self.assertEqual(data[:8], b'BFOBJID\n')
        end = 12 + struct.unpack_from('<I', data, 8)[0]
        names = ['ZBack', *(f'Hidden{i}' for i in range(255)), 'Tilt', 'ATie', 'Near', 'Far']
        self.assertEqual(json.loads(data[12:end]), dict(
            format='bloodforge-object-ids-v1', width=W, height=H, fps=FPS,
            encoding='u32le', row_order='top-to-bottom', background=0, frame_bytes=W*H*4,
            objects=[dict(id=i+1, name=name) for i, name in enumerate(names)],
            frames=[dict(index=i-first, source_frame=i, camera='AB'[i >= 4], shot='two' if i >= 4 else 'one')
                    for i in range(first, stop)]))
        stride = W*H*4
        self.assertEqual(len(data), end + (stop-first)*stride)
        return [struct.unpack_from(f'<{W*H}I', data, end+i*stride) for i in range(stop-first)]

    def oracle(self, frame):
        second = frame >= 4
        eye_x = .68 if second else 0
        rig_x = -.82 + .98*frame/4 if frame <= 4 else .16 + .81*(frame-4)/3
        near, far = (.59, 5) if second else (.8, 6)
        boxes = [(1, (.17, .24, -4.54), (2.15, 1.55, .25), 0),
                 (257, (rig_x, .114, -2.72), (.825, .585, .2), math.radians(23)),
                 (258, (rig_x, .114, -2.72), (.825, .585, .2), math.radians(23)),
                 (259, (.83, -.43, -.51), (.16, .18, .21), 0),
                 (260, (0, 0, -30), (45, 45, .15), 0)]
        expected = []
        for y in range(H):
            for x in range(W):
                dx, dy = (x+.5-W/2)/(H/2), (H/2-y-.5)/(H/2)
                hits = [(t, obj) for obj, center, half, tilt in boxes
                        for t in intersections(eye_x, dx, dy, center, half, tilt) if near <= t <= far]
                expected.append(min(hits, default=(math.inf, 0))[1])
        self.assertEqual(set(expected), {0, 1, 257, 259} if second else {0, 1, 257})
        return tuple(expected)

    def test_software_exact_winners_and_offset_trim(self):
        self.software()
        full = self.decode(self.render('full.bids'), 0, 8)
        for frame, actual in enumerate(full):
            expected = self.oracle(frame)
            # Report the exact location of the first mismatching pixel.
            for i, (got, want) in enumerate(zip(actual, expected)):
                self.assertEqual(got, want, (frame, i % W, i // W))
        cross = self.decode(self.render('trim.bids', '--time', '.25', '--end', '.75'), 2, 6)
        self.assertEqual(cross, full[2:6])
        self.assertEqual(len(set(cross)), 4)

    def test_cpu_default_matches_frozen_bytes(self):
        baseline = os.getenv('BLOODFORGE_TEST_IDS_BASELINE')
        if not baseline:
            self.skipTest('set BLOODFORGE_TEST_IDS_BASELINE to the frozen pre-change executable')
        self.assertEqual(self.render('cpu.bids', backend=None),
                         self.render('baseline.bids', backend=None, binary=Path(baseline).resolve()))

    def assert_refused(self, result, diagnostic, initial, status=1):
        self.assertEqual((result.returncode, result.stdout), (status, ''), result.stderr)
        self.assertIn(diagnostic, result.stderr)
        self.assertEqual(set(self.root.iterdir()), initial, result.stderr)

    def test_selectors_and_unavailable_module(self):
        binary = self.root / 'bloodforge'
        shutil.copy2(BIN, binary)
        initial = set(self.root.iterdir())
        missing = str(self.root / 'missing-icd.json')
        self.env.update(VK_DRIVER_FILES=missing, VK_ICD_FILENAMES=missing)
        self.assert_refused(self.invoke(binary=binary), MISSING_BACKEND, initial)
        self.assert_refused(self.invoke('--time', '.01', binary=binary), 'integer scene frames', initial)
        self.assert_refused(self.invoke('--camera', 'A', shots=False), 'requires native .blend video or project video with --shots', initial, 2)
        self.assert_refused(self.invoke(backend='auto'), '--backend must be', initial, 2)
        self.assert_refused(self.invoke(mode='camera-normals'), 'Vulkan requires an explicit', initial, 2)

    def test_strict_hardware_and_missing_icd(self):
        self.software()
        initial = set(self.root.iterdir())
        self.assert_refused(self.invoke(backend='vulkan'), 'no eligible Vulkan hardware device', initial)
        missing = str(self.root / 'missing-icd.json')
        self.env.update(VK_DRIVER_FILES=missing, VK_ICD_FILENAMES=missing)
        self.assert_refused(self.invoke(), 'vkCreateInstance', initial)

    def test_atomic_failure_and_no_clobber(self):
        def limit():
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (28000, 28000))  # fails after frame one

        self.software()
        initial = set(self.root.iterdir())
        self.assert_refused(self.invoke(preexec_fn=limit), 'write preview', initial)
        output = self.root / 'never.bids'
        output.write_bytes(b'keep')
        initial.add(output)
        self.assert_refused(self.invoke(), 'output already exists', initial)
        self.assertEqual(output.read_bytes(), b'keep')
        output.unlink()
        output.symlink_to('missing')
        self.assert_refused(self.invoke(), 'output already exists', initial)
        self.assertEqual(output.readlink(), Path('missing'))

    def test_aggregate_raster_budget_rejects_second_frame(self):
        self.software()
        self.project.update(nodes=[dict(name='A', camera=dict(yfov_degrees=90, znear=1, zfar=1.5))],
                            tracks=[], events=[], shots=[dict(id='one', camera='A', start=0, end=8)])
        self.save()
        # The 800x800 fronts fit one frame but not two at the same candidate budget.
        self.geometry.write_text(''.join(f'box Tile{i} 2.4 2.4 1\nmove Tile{i} 0 0 -2\n' for i in range(120)))
        result = self.invoke('--end', '.125', size=(1000, 1000), out='fit.bids')
        self.assertEqual((result.returncode, result.stdout), (0, 'fit.bids\n'), result.stderr)
        initial = set(self.root.iterdir())
        self.assert_refused(self.invoke('--end', '.25', size=(1000, 1000)), 'raster work limit', initial)

    @unittest.skipUnless(sys.platform == 'linux' and shutil.which('cc'), 'requires Linux and a C compiler')
    def test_second_submission_failed_wait_quarantines_and_discards(self):
        self.software()
        sdk = shlex.split(os.getenv('VULKAN_CPPFLAGS', ''))
        headers = subprocess.run(['cc', *sdk, '-E', '-x', 'c', '-'], input='#include <vulkan/vulkan.h>\n',
                                 capture_output=True, text=True)
        if headers.returncode:
            self.skipTest('set VULKAN_CPPFLAGS to the Vulkan headers')
        flags, fault_env = wait_shim_flags(self)
        shim = self.root / ('libvulkan.so.1' if EMBEDDED else 'vulkan-wait-inject.so')
        subprocess.run(['cc', *sdk, *flags, '-Wall', '-Wextra', '-Werror', '-shared', '-fPIC',
                        Path(__file__).with_name('vulkan_wait_inject.c'), '-ldl', '-o', shim], check=True)
        initial = set(self.root.iterdir())
        self.env.update(fault_env, LD_PRELOAD=str(shim), BF_TEST_VULKAN_WAIT_MODE='unknown')
        result = self.invoke('--end', '.375')
        self.assert_refused(result, 'object IDs session quarantined', initial)
        self.assertEqual(re.findall(r'^wait inject: submit ([0-9]+) \([1-9][0-9]* nonempty draws\)$',
                                    result.stderr, re.MULTILINE), ['1', '2'])
        self.assertIn('wait inject: pending at process exit, module resident=1', result.stderr)
        self.assertNotIn('wait inject: EARLY', result.stderr)
        self.assertNotIn('wait inject: destroy device', result.stderr)

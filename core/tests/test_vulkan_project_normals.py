"""D5: signed geometric normals, checked against analytic box-plane hits."""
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

from test_project_passes import BIN
from test_vulkan_project_depth import check_project_write_failure

EMBEDDED = os.getenv("BLOODFORGE_TEST_VULKAN_LAYOUT") == "embedded"

W, H, FPS = 89, 71, 8


class VulkanProjectNormals(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / 'set.bf').write_text(
            'box Tilt 1.65 1.17 .4\nrotate Tilt 0 23 0\n'
            'box Back 4.3 3.1 .5\nmove Back .17 .24 -4.54\n'
            'box TieFirst .54 .55 .5\nbox TieSecond .54 .55 .5\n')
        angle = math.radians(17)
        self.scene = self.root / 'set.bfs.json'
        self.scene.write_text(json.dumps(dict(
            version=1, geometry='set.bf', fps=FPS, duration=1,
            nodes=[dict(name='A', camera=dict(yfov_degrees=90, znear=1.57, zfar=6)),
                   dict(name='CameraRig', rotation=[0, 0, math.sin(angle/2), math.cos(angle/2)]),
                   dict(name='B', parent='CameraRig', camera=dict(yfov_degrees=90, znear=1.75, zfar=6)),
                   dict(name='Rig', scale=[1.35, .78, 1.68]), dict(name='Tilt', parent='Rig'),
                   dict(name='TieFirst', translation=[-1.1, -.55, -1.75]),
                   dict(name='TieSecond', translation=[-1.1, -.55, -2.25])],
            events=[dict(id='cut', frame=4)],
            tracks=[dict(node='Rig', path='translation', interpolation='LINEAR',
                         frames=[0, dict(event='cut', offset=0), 7],
                         values=[[.24, .28, -2.32], [.44, .24, -2.15], [.81, .02, -2.32]])],
            shots=[dict(id='one', camera='A', start=0, end=4), dict(id='two', camera='B', start=4, end=8)])))
        self.env = {'PATH': '/nonexistent'}

    def software(self):
        icd = os.getenv('BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD')
        if not icd:
            self.skipTest('set BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD to the llvmpipe ICD')
        self.env.update(VK_DRIVER_FILES=icd, VK_ICD_FILENAMES=icd)
        self.env.update({k: os.environ[k] for k in ('VK_INSTANCE_LAYERS', 'VK_LAYER_PATH', 'LD_LIBRARY_PATH')
                         if k in os.environ})

    def invoke(self, *flags, out='never.bnormals', backend='vulkan-software', binary=BIN,
               scene=None, shots=True, mode='camera-normals', size=(W, H), **kwargs):
        return subprocess.run([binary, 'stage', 'video', scene or self.scene, *(['--shots'] if shots else []),
                               '--'+mode, '--width', str(size[0]), '--height', str(size[1]),
                               *(['--backend', backend] if backend else []), *flags, '-o', out],
                              cwd=self.root, env=self.env, capture_output=True, text=True, timeout=60, **kwargs)

    def render(self, out, *flags, backend='vulkan-software', binary=BIN, device='software: llvmpipe'):
        result = self.invoke(*flags, out=out, backend=backend, binary=binary)
        self.assertEqual((result.returncode, result.stdout), (0, out+'\n'), result.stderr)
        if backend:
            self.assertEqual(result.stderr.count('Vulkan '+device), 1, result.stderr)
            self.assertNotIn('Validation Error', result.stderr)
        else:
            self.assertEqual(result.stderr, '')
        return (self.root / out).read_bytes()

    def decode(self, data, first, stop):
        self.assertEqual(data[:8], b'BFNORM3\n')
        end = 12 + struct.unpack_from('<I', data, 8)[0]
        header = f'PF\n{W} {H}\n-1.0\n'.encode()
        stride = len(header) + W*H*12
        self.assertEqual(json.loads(data[12:end]), dict(
            format='bloodforge-camera-normals-v1', width=W, height=H, fps=FPS,
            space='camera', normal='winding-geometric-triangle', background=[0, 0, 0],
            axes=['right', 'up', 'backward'], frame_bytes=stride,
            frames=[dict(index=i-first, source_frame=i, camera='AB'[i >= 4], shot='two' if i >= 4 else 'one')
                    for i in range(first, stop)]))
        self.assertEqual(len(data), end + (stop-first)*stride)
        frames = []
        for i in range(stop-first):
            start = end+i*stride
            self.assertEqual(data[start:start+len(header)], header)
            rows = [data[start+len(header)+j*W*12:start+len(header)+(j+1)*W*12] for j in range(H)]
            frames.append(b''.join(reversed(rows)))
        return frames

    def oracle(self, frame):
        """Intersect original box planes in mesh coordinates; clip by axial t.

        For M = S*Ry the rows of M^-1 give world plane normals. The
        world-to-camera rotation maps those normals into right/up/back.
        """
        alpha = math.radians(17 if frame >= 4 else 0)
        ca, sa = math.cos(alpha), math.sin(alpha)
        near = 1.75 if frame >= 4 else 1.57
        if frame <= 4:
            start, end, u = (.24, .28, -2.32), (.44, .24, -2.15), frame/4
        else:
            start, end, u = (.44, .24, -2.15), (.81, .02, -2.32), (frame-4)/3
        tilt = tuple(p+(q-p)*u for p, q in zip(start, end))
        c, s = math.cos(math.radians(23)), math.sin(math.radians(23))
        inv = ((c/1.35, 0, -s/1.68), (0, 1/.78, 0), (s/1.35, 0, c/1.68))
        identity = ((1, 0, 0), (0, 1, 0), (0, 0, 1))
        boxes = [(tilt, (.825, .585, .2), inv), ((.17, .24, -4.54), (2.15, 1.55, .25), identity),
                 ((-1.1, -.55, -1.75), (.27, .275, .25), identity),
                 ((-1.1, -.55, -2.25), (.27, .275, .25), identity)]
        dot = lambda a, b: sum(p*q for p, q in zip(a, b))
        for y in range(H):
            for x in range(W):
                dx, dy = (2*x+1-W)/H, (H-2*y-1)/H
                ray = (ca*dx-sa*dy, sa*dx+ca*dy, -1)
                winner = (math.inf, (0, 0, 0), None)
                for obj, (center, half, rows) in enumerate(boxes):
                    origin = [dot(row, [-v for v in center]) for row in rows]
                    slope = [dot(row, ray) for row in rows]
                    for i, row in enumerate(rows):
                        if abs(slope[i]) < 1e-15:
                            continue
                        for side in (-1, 1):
                            t = (side*half[i]-origin[i])/slope[i]
                            if near <= t <= 6 and t < winner[0] and all(
                                    abs(origin[j]+slope[j]*t) <= half[j] for j in range(3) if i != j):
                                nx, ny, nz = (v*side/math.hypot(*row) for v in row)
                                winner = (t, (ca*nx+sa*ny, -sa*nx+ca*ny, nz), (obj, i, side))
                yield winner[1:]

    def test_software_normals_and_offset_trim(self):
        self.software()
        self.check_normals_and_offset_trim('vulkan-software', 'software: llvmpipe')

    def check_normals_and_offset_trim(self, backend, device):
        full = self.decode(self.render('full.bnormals', backend=backend, device=device), 0, 8)
        seen = set()
        expected_ids = []
        for frame, pixels in enumerate(full):
            expected = tuple(self.oracle(frame))
            expected_ids.append(tuple(0 if face is None else face[0]+1 for _, face in expected))
            for i, (got, (want, face)) in enumerate(zip(struct.iter_unpack('<fff', pixels), expected)):
                seen.add(face)
                where = (frame, i % W, i // W, face, got, want)
                if face is None:
                    self.assertEqual(pixels[i*12:(i+1)*12], bytes(12), where)
                else:
                    self.assertLessEqual(max(abs(a-b) for a, b in zip(got, want)), 2e-6, where)
                    self.assertAlmostEqual(math.hypot(*got), 1, places=6, msg=str(where))
        self.assertIn(None, seen)
        self.assertIn((0, 2, -1), seen)  # near clipping exposes the originally back-facing plane
        self.assertIn((0, 2, 1), seen)
        self.assertIn((2, 2, -1), seen)  # clipped first object's back wins the exact depth tie
        cross = self.decode(self.render('trim.bnormals', '--time', '.25', '--end', '.75',
                                        backend=backend, device=device), 2, 6)
        self.assertEqual(cross, full[2:6])
        self.assertEqual(len(set(cross)), 4)
        masks = [tuple(any(v) for v in struct.iter_unpack('<fff', f)) for f in full]
        cpu = self.decode(self.render('cpu.bnormals', backend=None), 0, 8)
        self.assertEqual(masks, [tuple(any(v) for v in struct.iter_unpack('<fff', f)) for f in cpu])
        for mode, ext in [('object-ids', 'bids'), ('linear-depth', 'bdepth')]:
            out = f'mask.{ext}'
            result = self.invoke(out=out, mode=mode, backend=backend)
            self.assertEqual((result.returncode, result.stdout), (0, out+'\n'), result.stderr)
            data = (self.root/out).read_bytes()
            start = 12 + struct.unpack_from('<I', data, 8)[0]
            pfm = f'Pf\n{W} {H}\n-1.0\n'.encode() if ext == 'bdepth' else b''
            stride = len(pfm) + W*H*4
            self.assertEqual(len(data), start+8*stride)
            for i, mask in enumerate(masks):
                frame = data[start+i*stride:start+(i+1)*stride]
                self.assertTrue(frame.startswith(pfm))
                flat = frame[len(pfm):]
                if pfm:
                    flat = b''.join(flat[j:j+W*4] for j in reversed(range(0, len(flat), W*4)))
                words = struct.unpack(f'<{W*H}I', flat)
                self.assertEqual(mask, tuple(bits != 0 for bits in words), (mode, i))
                if ext == 'bids':
                    self.assertEqual(words, expected_ids[i], i)

    def test_cpu_defaults_match_frozen_bytes(self):
        baseline = os.getenv('BLOODFORGE_TEST_NORMALS_BASELINE')
        if not baseline:
            self.skipTest('set BLOODFORGE_TEST_NORMALS_BASELINE to the frozen pre-change executable')
        for mode, ext in [('camera-normals', 'bnormals'), ('object-ids', 'bids'), ('linear-depth', 'bdepth')]:
            with self.subTest(mode=mode):
                for name, binary in [('cpu', BIN), ('frozen', Path(baseline).resolve())]:
                    out = f'{name}.{ext}'
                    result = self.invoke('--time', '.25', '--end', '.75', out=out, mode=mode, binary=binary, backend=None)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, out+'\n', ''))
                self.assertEqual((self.root/f'cpu.{ext}').read_bytes(), (self.root/f'frozen.{ext}').read_bytes())

    def assert_refused(self, result, diagnostic, initial, status=1):
        self.assertEqual((result.returncode, result.stdout), (status, ''), result.stderr)
        self.assertIn(diagnostic, result.stderr)
        self.assertEqual(set(self.root.iterdir()), initial, result.stderr)

    def files(self):
        return set(self.root.iterdir())

    def test_selectors_and_unavailable_module(self):
        binary = self.root/'bloodforge'
        shutil.copy2(BIN, binary)
        initial = self.files()
        missing = str(self.root/'missing-icd.json')
        self.env.update(VK_DRIVER_FILES=missing, VK_ICD_FILENAMES=missing)
        unavailable = 'vkCreateInstance' if EMBEDDED else 'optional Vulkan module unavailable'
        self.assert_refused(self.invoke(binary=binary), unavailable, initial)
        self.assert_refused(self.invoke('--camera', 'A', shots=False), 'project video with --shots', initial, 2)
        self.assert_refused(self.invoke(backend='auto'), '--backend must be', initial, 2)
        self.assert_refused(self.invoke(scene='unsupported.blend', shots=False), 'Vulkan requires an explicit', initial, 2)
        self.assert_refused(self.invoke('--time', '.01'), 'integer scene frames', initial)
        self.scene.write_text(self.scene.read_text().replace('[1.35, 0.78, 1.68]', '[-1.35, 0.78, 1.68]'))
        for backend in (None, 'vulkan-software'):
            self.assert_refused(self.invoke(backend=backend), 'Rig: scale must be positive', initial)

    def test_strict_hardware_and_missing_icd(self):
        self.software()
        initial = self.files()
        self.assert_refused(self.invoke(backend='vulkan'), 'no eligible Vulkan hardware device', initial)
        missing = str(self.root/'missing-icd.json')
        self.env.update(VK_DRIVER_FILES=missing, VK_ICD_FILENAMES=missing)
        self.assert_refused(self.invoke(), 'vkCreateInstance', initial)

    def test_existing_vulkan_passes_match_frozen_bytes(self):
        baseline = os.getenv('BLOODFORGE_TEST_NORMALS_BASELINE')
        if not baseline:
            self.skipTest('set BLOODFORGE_TEST_NORMALS_BASELINE to the frozen pre-change executable')
        self.software()
        old = Path(baseline).resolve()
        cases = [('old', old), ('new', BIN)]
        if not EMBEDDED:
            binary = self.root/'bloodforge'
            shutil.copy2(BIN, binary)
            shutil.copy2(old.with_name('bloodforge-vulkan-v1.so'), self.root)
            self.assert_refused(self.invoke(binary=binary), 'lacks the camera normals session ABI', self.files())
            cases.append(('oldabi', binary))
        for mode, ext in [('object-ids', 'bids'), ('linear-depth', 'bdepth')]:
            with self.subTest(mode=mode):
                for name, exe in cases:
                    out = f'{name}.{ext}'
                    result = self.invoke('--time', '.25', '--end', '.75', out=out, mode=mode, binary=exe)
                    self.assertEqual((result.returncode, result.stdout), (0, out+'\n'), result.stderr)
                    self.assertIn('Vulkan software: llvmpipe', result.stderr)
                frozen = (self.root/f'old.{ext}').read_bytes()
                if not EMBEDDED:
                    self.assertEqual((self.root/f'oldabi.{ext}').read_bytes(), frozen)
                self.assertEqual((self.root/f'new.{ext}').read_bytes(), frozen)

    @unittest.skipUnless(os.name == 'posix', 'requires POSIX file size limits')
    def test_late_write_and_no_clobber(self):
        self.software()
        pfm = f'PF\n{W} {H}\n-1.0\n'.encode()
        check_project_write_failure(self, 'never.bnormals', len(pfm)+W*H*12)
        output = self.root/'never.bnormals'
        output.write_bytes(b'keep')
        self.assert_refused(self.invoke(), 'output already exists', self.files())
        self.assertEqual(output.read_bytes(), b'keep')
        output.unlink()
        output.symlink_to('missing')
        self.assert_refused(self.invoke(), 'output already exists', self.files())
        self.assertEqual(output.readlink(), Path('missing'))

    def test_late_raster_budget_failure_is_atomic(self):
        self.software()
        self.scene.write_text(json.dumps(dict(version=1, geometry='set.bf', fps=FPS, duration=1,
            nodes=[dict(name='A', camera=dict(yfov_degrees=90, znear=1, zfar=1.5))],
            shots=[dict(id='one', camera='A', start=0, end=8)])))
        (self.root/'set.bf').write_text(''.join(f'box Tile{i} 2.4 2.4 1\nmove Tile{i} 0 0 -2\n' for i in range(120)))
        result = self.invoke('--end', '.125', size=(1000, 1000), out='fit.bnormals')
        self.assertEqual((result.returncode, result.stdout), (0, 'fit.bnormals\n'), result.stderr)
        self.assert_refused(self.invoke('--end', '.25', size=(1000, 1000)), 'raster work limit', self.files())

    @unittest.skipUnless(sys.platform == 'linux' and shutil.which('cc'), 'requires Linux and a C compiler')
    def test_second_submission_failed_wait_quarantines_and_discards(self):
        self.software()
        sdk = shlex.split(os.getenv('VULKAN_CPPFLAGS', ''))
        headers = subprocess.run(['cc', *sdk, '-E', '-x', 'c', '-'], input='#include <vulkan/vulkan.h>\n',
                                 capture_output=True, text=True)
        if headers.returncode:
            self.skipTest('set VULKAN_CPPFLAGS to the Vulkan headers')
        shim = self.root/('libvulkan.so.1' if EMBEDDED else 'vulkan-wait-inject.so')
        dispatch = []
        if EMBEDDED:
            real = os.getenv('BLOODFORGE_TEST_REAL_VULKAN_LOADER')
            if not real:
                self.skipTest('set BLOODFORGE_TEST_REAL_VULKAN_LOADER to an absolute system loader')
            dispatch = ['-DBF_TEST_EMBEDDED=1', '-Wl,-soname,libvulkan.so.1']
            self.env.update(LD_LIBRARY_PATH=str(self.root), BF_TEST_REAL_VULKAN_LOADER=real)
        subprocess.run(['cc', *sdk, *dispatch, '-Wall', '-Wextra', '-Werror', '-shared', '-fPIC',
                        Path(__file__).with_name('vulkan_wait_inject.c'), '-ldl', '-o', shim], check=True)
        self.env.update(LD_PRELOAD=str(shim), BF_TEST_VULKAN_WAIT_MODE='unknown')
        result = self.invoke('--end', '.375')
        self.assert_refused(result, 'camera normals session quarantined', {self.scene, self.root/'set.bf', shim})
        self.assertEqual(re.findall(r'^wait inject: submit ([0-9]+) \([1-9][0-9]* nonempty draws\)$',
                                    result.stderr, re.MULTILINE), ['1', '2'])
        self.assertIn('wait inject: pending at process exit, module resident=1', result.stderr)
        if EMBEDDED:
            self.assertIn('wait inject: fence VK_NOT_READY at immediate exit', result.stderr)
            self.assertIn('wait inject: immediate exit status=1', result.stderr)
            self.assertNotIn('UNSAFE exit destructor', result.stderr)
        self.assertNotIn('wait inject: EARLY', result.stderr)
        self.assertNotIn('wait inject: destroy device', result.stderr)

"""D4: read native Vulkan PFM against an independent pixel-centre ray oracle."""
import ctypes
import io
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

from test_vulkan_single import EMBEDDED, MISSING_BACKEND, wait_shim_flags
from test_project_passes import BIN

W, H, FPS = 67, 49, 8


def intersections(eye_x, dx, dy, center, half, tilt=0):
    # Inverse object rotation, then intersect each slab in ray parameter t.
    # t is camera -Z, not the length of the off-axis ray.
    c, s = math.cos(tilt), math.sin(tilt)
    x, y, z = eye_x-center[0], -center[1], -center[2]
    origin = (c*x-s*z, y, s*x+c*z)
    direction = (c*dx+s, dy, s*dx-c)
    lo, hi = -math.inf, math.inf
    for o, d, r in zip(origin, direction, half):
        if d == 0:
            if abs(o) > r:
                return ()
            continue
        a, b = sorted(((-r-o)/d, (r-o)/d))
        lo, hi = max(lo, a), min(hi, b)
    return (lo, hi) if hi >= lo else ()


def decode(path):
    f = io.BytesIO(path.read_bytes())
    assert f.read(8) == b'BFDEPTH\n'
    header = f.read(struct.unpack('<I', f.read(4))[0])
    meta = json.loads(header)
    frames = []
    for _ in meta['frames']:
        at = f.tell()
        assert f.readline() == b'Pf\n'
        assert f.readline() == f'{W} {H}\n'.encode()
        assert f.readline() == b'-1.0\n'
        rows = [struct.unpack(f'<{W}I', f.read(W*4)) for _ in range(H)]
        frames.append(tuple(v for row in reversed(rows) for v in row))
        assert f.tell() - at == meta['frame_bytes']
    assert not f.read()
    return header, meta, frames


def check_project_write_failure(test, output, stride):
    shim = test.root / 'fail_project_write.so'
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-shared', '-fPIC',
                    Path(__file__).with_name('fail_project_write.c'), '-ldl', '-o', shim], check=True)
    initial = set(test.root.iterdir())
    target = test.root.resolve() / output
    flags = ('--end', '.25')  # exactly two frames, including the frame whose write fails
    with patch.dict(test.env, LD_PRELOAD=str(shim), BF_TEST_WRITE_OUTPUT=str(target),
                    BF_TEST_WRITE_AFTER='0'):
        # The shim is active with an immediate write fault armed, but a different
        # destination and the real Vulkan driver must still run to completion.
        control = test.root / f'control{target.suffix}'
        result = test.invoke(*flags, out=control.name)
        test.assertEqual((result.returncode, result.stdout), (0, control.name+'\n'), result.stderr)
        test.assertEqual(result.stderr.count('Vulkan software: llvmpipe'), 1, result.stderr)
        test.assertNotIn('Validation Error', result.stderr)
        test.assertNotIn('write fault:', result.stderr)
        data = control.read_bytes()
        control.unlink()
        header_end = 12 + struct.unpack_from('<I', data, 8)[0]
        test.assertEqual(len(data), header_end + 2*stride)
        test.assertEqual(json.loads(data[12:header_end])['frame_bytes'], stride)
        after = header_end + stride

        # Deny the first write, then separately let the header and first frame
        # land. On frame two, exercise EINTR and a real short write before ENOSPC.
        for offset, receipts in ((0, ['ENOSPC at 0 (destination absent)']),
                                 (after, [f'EINTR at {after}', f'short write at {after}: 7 bytes',
                                          f'ENOSPC at {after+7} (destination absent)'])):
            with test.subTest(write_after=offset):
                fault_target = target if offset else target.with_name(f'first-{output}')
                test.env['BF_TEST_WRITE_OUTPUT'] = str(fault_target)
                test.env['BF_TEST_WRITE_AFTER'] = str(offset)
                result = test.invoke(*flags, out=fault_target.name)
                test.assert_refused(result, 'write preview', initial)
                test.assertEqual(result.stderr.count('Vulkan software: llvmpipe'), 1, result.stderr)
                test.assertNotIn('Validation Error', result.stderr)
                test.assertEqual(re.findall(r'^write fault: (.*)$', result.stderr, re.MULTILINE), receipts)


class VulkanProjectDepth(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        # Far receiver is first, tilted occluder moves across it, and repeated
        # coplanar geometry exercises strict depth equality. The cut changes eye
        # position and admits only the back face of a separate near object.
        self.geometry = self.root / 'set.bf'
        self.geometry.write_text('box Back 4.3 3.1 .5\nmove Back .17 .24 -4.54\n'
                                 'box Tilt 1.65 1.17 .4\nrotate Tilt 0 23 0\nmove Tilt 0 .114 -2.72\n'
                                 'box Tie 1.65 1.17 .4\nrotate Tie 0 23 0\nmove Tie 0 .114 -2.72\n'
                                 'box Near .32 .36 .42\nmove Near .83 -.43 -.51\n'
                                 'box Far 90 90 .3\nmove Far 0 0 -30\n')
        self.scene = self.root / 'set.bfs.json'
        self.project = dict(version=1, geometry='set.bf', fps=FPS, duration=1,
                            nodes=[dict(name='A', camera=dict(yfov_degrees=90, znear=.8, zfar=6)),
                                   dict(name='B', camera=dict(yfov_degrees=90, znear=.59, zfar=5),
                                        translation=[.68, 0, 0]),
                                   dict(name='Rig'), dict(name='Tilt', parent='Rig'), dict(name='Tie', parent='Rig')],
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
        for key in ('VK_INSTANCE_LAYERS', 'VK_LAYER_PATH', 'LD_LIBRARY_PATH'):
            if key in os.environ:
                self.env[key] = os.environ[key]

    def invoke(self, *flags, out='never.bdepth', backend='vulkan-software', binary=BIN, size=(W, H), **kwargs):
        selection = ('--backend', backend) if backend else ()
        return subprocess.run([binary, 'stage', 'video', self.scene, '--shots', '--linear-depth',
                               '--width', str(size[0]), '--height', str(size[1]),
                               *selection, *flags, '-o', out], cwd=self.root, env=self.env,
                              text=True, capture_output=True, timeout=60, **kwargs)

    def render(self, out, *flags, backend='vulkan-software', binary=BIN):
        r = self.invoke(*flags, out=out, backend=backend, binary=binary)
        self.assertEqual((r.returncode, r.stdout), (0, out+'\n'), r.stderr)
        if backend:
            self.assertEqual(r.stderr.count('Vulkan software: llvmpipe'), 1, r.stderr)
            self.assertNotIn('Validation Error', r.stderr)
        else:
            self.assertFalse(r.stderr)
        return decode(self.root / out)

    def check_oracle(self, bits, frame):
        eye_x = .68 if frame >= 4 else 0
        rig_x = -.82 + .98*frame/4 if frame <= 4 else .16 + .81*(frame-4)/3
        near, far = (.59, 5) if frame >= 4 else (.8, 6)
        winners = set()
        for y in range(H):
            for x in range(W):
                dx, dy = (x+.5-W/2)/(H/2), (H/2-y-.5)/(H/2)
                hits = [(t, obj) for obj, (center, half, tilt) in enumerate([
                    ((.17, .24, -4.54), (2.15, 1.55, .25), 0),
                    ((rig_x, .114, -2.72), (.825, .585, .2), math.radians(23)),
                    ((.83, -.43, -.51), (.16, .18, .21), 0),
                    ((0, 0, -30), (45, 45, .15), 0),
                ]) for t in intersections(eye_x, dx, dy, center, half, tilt) if near <= t <= far]
                actual = bits[y*W+x]
                if hits:
                    t, obj = min(hits)
                    winners.add(obj)
                    expected, = struct.unpack('<I', struct.pack('<f', t))
                    self.assertLessEqual(abs(actual-expected), 12, (frame, x, y, t, actual))
                else:
                    self.assertEqual(actual, 0, (frame, x, y))
        self.assertEqual(winners, {0, 1, 2} if frame >= 4 else {0, 1})

    def test_software_depth_moving_occlusion_and_cut(self):
        self.software()
        header, meta, full = self.render('full.bdepth')
        cpu_header, _, _ = self.render('cpu.bdepth', backend=None)
        self.assertEqual(header, cpu_header)
        self.assertEqual({k: v for k, v in meta.items() if k != 'frames'},
                         dict(format='bloodforge-linear-depth-v1', width=W, height=H, fps=FPS,
                              units='m', axis='camera_-Z', background=0, meters_per_project_unit=1,
                              frame_bytes=len(f'Pf\n{W} {H}\n-1.0\n')+W*H*4))
        self.assertEqual(meta['frames'], [dict(index=i, source_frame=i, camera='AB'[i >= 4],
                                              shot='two' if i >= 4 else 'one', near_m=.59 if i >= 4 else .8,
                                              far_m=5 if i >= 4 else 6) for i in range(8)])
        for frame, bits in enumerate(full):
            self.check_oracle(bits, frame)
        _, trim, cross = self.render('trim.bdepth', '--time', '.25', '--end', '.75')
        self.assertEqual(cross, full[2:6])
        self.assertEqual(trim['frames'], [dict(row, index=i) for i, row in enumerate(meta['frames'][2:6])])
        self.assertEqual(len(set(cross)), 4)

    @unittest.skipIf(EMBEDDED, 'direct C ABI oracle for the legacy module; CLI oracle runs separately')
    def test_raster_retains_first_exact_device_depth_tie(self):
        self.software()
        lib = ctypes.CDLL(str(BIN.with_name('bloodforge-vulkan-v1.so')))
        pointer, u32, u64 = ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint64
        opener = lib.bf_vulkan_depth_session_open_v1
        draw = lib.bf_vulkan_session_draw_v1
        close = lib.bf_vulkan_session_close_v1
        opener.argtypes = [u32, u32, u32, ctypes.POINTER(pointer), pointer]
        draw.argtypes = [pointer, pointer, u64, pointer, u64, pointer]
        close.argtypes = [pointer]
        close.restype = None
        with patch.dict(os.environ, self.env):
            session = pointer()
            info = ctypes.create_string_buffer(320)
            self.assertEqual(opener(2, W, H, ctypes.byref(session), info), 0, info.value)
            self.assertIn(b'llvmpipe', info.value)
            try:
                def triangle(z, tag):
                    return [-.75, -.75, z, tag, .75, -.75, z, tag, 0, .75, z, tag]

                first, tied = triangle(.5, 1), triangle(.5, 2)
                # Test-only different numerator tags make the tie observable;
                # real frames use one numerator for all triangles.
                for source, expected in [(first+tied, 2), (tied+first, 4),
                                         (tied+triangle(.5 + 2**-24, 1), 2/(1+2**-23)), ([], 0)]:
                    verts = (ctypes.c_float * len(source))(*source)
                    out = ctypes.create_string_buffer(4*W*H)
                    self.assertEqual(draw(session, verts, len(verts), out, len(out), info), 0, info.value)
                    self.assertEqual(out.raw[:4], b'\0'*4)
                    self.assertEqual(out.raw[(H//2*W+W//2)*4:][:4], struct.pack('<f', expected))
            finally:
                close(session)

    def test_cpu_default_matches_frozen_bytes(self):
        baseline = os.getenv('BLOODFORGE_TEST_DEPTH_BASELINE')
        if not baseline:
            self.skipTest('set BLOODFORGE_TEST_DEPTH_BASELINE to the frozen pre-change executable')
        self.render('baseline.bdepth', backend=None, binary=Path(baseline).resolve())
        self.render('cpu.bdepth', backend=None)
        self.assertEqual((self.root / 'baseline.bdepth').read_bytes(), (self.root / 'cpu.bdepth').read_bytes())

    def assert_refused(self, result, diagnostic, initial, status=1):
        self.assertEqual((result.returncode, result.stdout), (status, ''), result.stderr)
        self.assertIn(diagnostic, result.stderr)
        self.assertEqual(set(self.root.iterdir()), initial, result.stderr)

    def test_missing_module_and_invalid_trim(self):
        binary = self.root / 'bloodforge'
        shutil.copy2(BIN, binary)
        initial = set(self.root.iterdir())
        missing = str(self.root / 'missing-icd.json')
        self.env.update(VK_DRIVER_FILES=missing, VK_ICD_FILENAMES=missing)
        self.assert_refused(self.invoke(binary=binary), MISSING_BACKEND, initial)
        self.assert_refused(self.invoke('--time', '.01', binary=binary), 'integer scene frames', initial)

    def test_explicit_hardware_refuses_software_and_missing_icd(self):
        self.software()
        initial = set(self.root.iterdir())
        self.assert_refused(self.invoke(backend='vulkan'), 'no eligible Vulkan hardware device', initial)
        missing = str(self.root / 'missing-icd.json')
        self.env.update(VK_DRIVER_FILES=missing, VK_ICD_FILENAMES=missing)
        self.assert_refused(self.invoke(), 'vkCreateInstance', initial)

    def test_invalid_mode_selectors_are_never_admitted(self):
        initial = set(self.root.iterdir())
        for flags, reason in ((('--clay',), 'exclusive'), (('--timings',), 'does not accept'),
                              (('--camera', 'A'), 'exclusive'), (('--camera-normals',), 'mutually exclusive')):
            with self.subTest(flags=flags):
                self.assert_refused(self.invoke(*flags), reason, initial, status=2)
        self.assert_refused(self.invoke(backend='auto'), '--backend must be', initial, status=2)

    def test_late_scene_and_file_failure_leave_no_output(self):
        self.software()
        check_project_write_failure(self, 'never.bdepth', len(f'Pf\n{W} {H}\n-1.0\n') + W*H*4)
        initial = set(self.root.iterdir())
        self.project['nodes'].append(dict(name='Scaled', scale=[1, 2, 1]))
        self.project['nodes'][1]['parent'] = 'Scaled'
        self.save()
        self.assert_refused(self.invoke(), 'rigid camera', initial)

    def test_no_clobber_including_dangling_symlink(self):
        self.software()
        output = self.root / 'never.bdepth'
        output.write_bytes(b'keep')
        initial = set(self.root.iterdir())
        self.assert_refused(self.invoke(), 'output already exists', initial)
        self.assertEqual(output.read_bytes(), b'keep')
        output.unlink()
        output.symlink_to('missing')
        self.assert_refused(self.invoke(), 'output already exists', initial)
        self.assertEqual(output.readlink(), Path('missing'))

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
        self.assert_refused(result, 'linear depth session quarantined', initial)
        self.assertEqual(re.findall(r'^wait inject: submit ([0-9]+) \([1-9][0-9]* nonempty draws\)$',
                                    result.stderr, re.MULTILINE), ['1', '2'])
        self.assertIn('wait inject: pending at process exit, module resident=1', result.stderr)
        self.assertNotIn('wait inject: EARLY', result.stderr)
        self.assertNotIn('wait inject: destroy device', result.stderr)

    def test_aggregate_raster_budget_rejects_second_frame(self):
        self.software()
        self.project.update(nodes=[dict(name='A', camera=dict(yfov_degrees=90, znear=1, zfar=1.5))],
                            tracks=[], events=[], shots=[dict(id='one', camera='A', start=0, end=8)])
        self.save()
        # Far-plane fronts project to 800x800 squares. One frame of 120
        # overlapping tiles fits the work budget; two frames do not.
        self.geometry.write_text(''.join(f'box Tile{i} 2.4 2.4 1\nmove Tile{i} 0 0 -2\n' for i in range(120)))
        result = self.invoke('--end', '.125', size=(1000, 1000), out='fit.bdepth')
        self.assertEqual((result.returncode, result.stdout), (0, 'fit.bdepth\n'), result.stderr)
        initial = set(self.root.iterdir())
        self.assert_refused(self.invoke('--end', '.25', size=(1000, 1000)), 'raster work limit', initial)

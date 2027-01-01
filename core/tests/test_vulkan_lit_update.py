"""Direct Vulkan raster-module ABI tests; no Blender, CLI, or encoder needed."""
import ctypes as C
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess as sp
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_blend_inspect import BIN

W = H = 64
OK, FAILED = 0, 3


class ColorImage(C.Structure):
    _fields_ = [('rgb', C.POINTER(C.c_uint8)), ('w', C.c_uint32), ('h', C.c_uint32)]


class VulkanLitUpdate(unittest.TestCase):
    def setUp(self):
        icd = os.getenv('BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD')
        if not icd:
            self.skipTest('set BLOODFORGE_TEST_VULKAN_SOFTWARE_ICD to the llvmpipe ICD')
        env = patch.dict(os.environ, VK_ICD_FILENAMES=icd, VK_DRIVER_FILES=icd,
                         MESA_SHADER_CACHE_DISABLE='true')
        env.start()
        self.addCleanup(env.stop)
        lib = C.CDLL(str(BIN.with_name('bloodforge-vulkan-v1.so')))
        self.lib = lib
        ptr, u32, u64 = C.c_void_p, C.c_uint32, C.c_uint64
        self.open = lib.bf_vulkan_lit_texture_session_open_v1
        self.open.argtypes = [u32, u32, u32, ptr, u64, ptr, C.POINTER(ColorImage), u32, C.POINTER(ptr), ptr]
        self.draw = lib.bf_vulkan_lit_session_draw_v1
        self.draw.argtypes = [ptr, ptr, u64, ptr, u64, ptr]
        self.update = lib.bf_vulkan_lit_session_update_v1
        self.update.argtypes = [ptr, ptr, u64, ptr]
        for fn in (self.open, self.draw, self.update):
            fn.restype = u32
        self.close = lib.bf_vulkan_session_close_v1
        self.close.argtypes = [ptr]
        self.close.restype = None
        self.info = C.create_string_buffer(320)
        self.camera = (C.c_float * 16)(1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1)

    def vertices(self, shift=0):
        def quad(side, z):
            corners = [(-side, -side), (side, -side), (side, side), (-side, side)]
            return [value for i in (0, 1, 2, 0, 2, 3)
                    for value in (corners[i][0]+shift, corners[i][1], z, 0, .5, .5, 1)]

        # Camera sees the wide receiver in front of the small caster. The
        # saved Sun looks from +Z, so the hidden caster makes a visible shadow.
        data = quad(.625, .2) + quad(.125, .6)
        return (C.c_float * len(data))(*data)

    def session(self, vertices):
        session = C.c_void_p()
        texel = (C.c_uint8 * 3)(170, 130, 90)
        sun = (C.c_double * 6)(0, 0, 1, .61, .61, .61)
        self.assertEqual(self.open(2, W, H, vertices, len(vertices), sun, ColorImage(texel, 1, 1), 1,
                                   C.byref(session), self.info), OK, self.info.value)
        self.addCleanup(self.close, session)
        self.assertIn(b'llvmpipe', self.info.value)
        return session

    def rgb(self, session):
        out = C.create_string_buffer(3*W*H)
        self.assertEqual(self.draw(session, self.camera, len(self.camera), out, len(out), self.info),
                         OK, self.info.value)
        return out.raw

    def mixed_session(self, vertices, lights):
        open_mixed = self.lib.bf_vulkan_lit_mixed_session_open_v1
        open_mixed.argtypes = self.open.argtypes
        open_mixed.restype = self.open.restype
        self.update_mixed = self.lib.bf_vulkan_lit_mixed_session_update_v1
        self.update_mixed.argtypes = [C.c_void_p, C.c_void_p, C.c_uint64, C.c_void_p, C.c_void_p]
        self.update_mixed.restype = C.c_uint32
        session = C.c_void_p()
        texel = (C.c_uint8 * 3)(170, 130, 90)
        self.assertEqual(open_mixed(2, W, H, vertices, len(vertices), lights, ColorImage(texel, 1, 1), 1,
                                    C.byref(session), self.info), OK, self.info.value)
        self.addCleanup(self.close, session)
        self.assertIn(b'llvmpipe', self.info.value)
        return session

    def test_invalid_mixed_update_preserves_last_draw(self):
        lights = (C.c_double * 13)(0, 0, 1, .5, .2, .1, .1, .55, .72, .2, .3, .6, 2)
        vertices = self.vertices()
        for i in range(3, len(vertices), 7):
            vertices[i] = 0xFFFFFF  # mixed projected textures multiply by the packed tint
        session = self.mixed_session(vertices, lights)
        before = self.rgb(session)
        for field, val, reason in ((2, 0, b'directional packet'), (6, 1e15, b'point light position'),
                                   (12, 3, b'range must remain static')):
            packet = (C.c_double * 13)(*lights)
            packet[field] = val
            self.assertEqual(self.update_mixed(session, None, 0, packet, self.info), FAILED, self.info.value)
            self.assertIn(reason, self.info.value)
            self.assertEqual(self.rgb(session), before)
        moved = self.vertices(.25)
        moved[6] = 2
        lights[1] = .6
        lights[6] = .5
        self.assertEqual(self.update_mixed(session, moved, len(moved), lights, self.info), FAILED, self.info.value)
        self.assertIn(b'invalid lit Color update corner UV or image ID', self.info.value)
        self.assertEqual(self.rgb(session), before)
        self.assertEqual(self.update_mixed(session, None, 0, lights, self.info), OK, self.info.value)
        after = self.rgb(session)
        self.assertNotEqual(after, before)
        self.assertEqual(after, self.rgb(self.mixed_session(vertices, lights)))

    def test_mixed_direction_refreshes_only_a_changed_projection(self):
        if os.getenv('BF_TEST_VULKAN_TRACE_SUN_MATRIX'):
            lights = (C.c_double * 13)(.3, .5, 1, .5, .2, .1, .1, .55, .72, .2, .3, .6, 2)
            vertices = self.vertices(.125)
            for i in range(3, len(vertices), 7):
                vertices[i] = 0xFFFFFF
            session = self.mixed_session(vertices, lights)
            before = self.rgb(session)

            lights[0] += 1e-10
            self.assertEqual(self.update_mixed(session, None, 0, lights, self.info), OK, self.info.value)
            self.assertEqual(self.rgb(session), before)
            # Independent refit: the perturbed direction must really fit to
            # the same matrix, not just leave the cached matrix on screen.
            self.assertEqual(self.rgb(self.mixed_session(vertices, lights)), before)

            lights[3] = .1
            lights[6] += 1e-10  # also below the point source's float32 precision
            self.assertEqual(self.update_mixed(session, None, 0, lights, self.info), OK, self.info.value)
            radiance = self.rgb(session)
            self.assertNotEqual(radiance, before)

            lights[0] = -.3
            self.assertEqual(self.update_mixed(session, None, 0, lights, self.info), OK, self.info.value)
            turned = self.rgb(session)
            self.assertNotEqual(turned, radiance)
            self.assertEqual(turned, self.rgb(self.mixed_session(vertices, lights)))

            # Pull in one occurrence of a duplicated caster corner. The
            # other occurrence preserves the fit, but the depth mesh changes.
            vertices[6*7] += .125
            self.assertEqual(self.update_mixed(session, vertices, len(vertices), lights, self.info), OK, self.info.value)
            self.assertNotEqual(self.rgb(session), turned)
            return

        env = dict(os.environ, BF_TEST_VULKAN_TRACE_SUN_MATRIX='1',
                   BF_TEST_VULKAN_TRACE_LIT_MAPS='1', BF_TEST_VULKAN_WAIT_SUBMIT='100')
        layer = 'VK_LAYER_KHRONOS_validation'
        validate = os.getenv('BLOODFORGE_TEST_VULKAN_VALIDATION') == '1'
        if validate:
            env.update(VK_INSTANCE_LAYERS=layer, VK_LOADER_DEBUG='error,layer')
        with tempfile.TemporaryDirectory(prefix='vulkan-sun-matrix-') as temp:
            shim = self.build_wait_shim(temp)
            here = Path(__file__).resolve()
            run = sp.run([sys.executable, '-m', 'unittest', self.id()], cwd=here.parent,
                         env=dict(env, LD_PRELOAD=str(shim)), text=True, errors='replace',
                         capture_output=True, timeout=30)
        log = run.stdout + run.stderr
        self.assertEqual(run.returncode, 0, log)
        if validate:
            self.assertRegex(log, rf'Insert(?:ed)? device layer "?{layer}\b')
            self.assertNotRegex(log, r'Validation Error|\(ERROR /|ERROR\s*\|')
        before, tiny, tiny_fresh, radiance, turned, turned_fresh, mesh = re.findall(
            r'wait inject: camera sun matrix ([a-f0-9]{128})\n', log)
        self.assertEqual((tiny, tiny_fresh, radiance), (before, before, before), log)
        self.assertNotEqual(turned, before, log)
        self.assertEqual((turned_fresh, mesh), (turned, turned), log)
        cam, both, sun = (0, 0, 1), (1, 6, 0), (1, 0, 0)
        maps = [both, cam, cam, both, cam, cam, sun, cam, both, cam, both, cam]
        self.assertEqual([tuple(map(int, match)) for match in re.findall(
            r'wait inject: maps (\d+) directional (\d+) cube (\d+) camera (\d+)', log)],
            [(i, *passes) for i, passes in enumerate(maps, 1)], log)

    def test_invalid_texture_update_preserves_last_draw(self):
        center = (H//2*W + W//2)*3
        moved_shadow = center + W//8*3
        old = self.vertices()
        for corner, value in ((4, float('nan')), (6, 2)):
            with self.subTest(corner=corner):
                session = self.session(old)
                before = self.rgb(session)
                self.assertLess(before[center], before[moved_shadow], 'fixture must have a visible shadow')
                rejected = self.vertices(.25)
                rejected[corner] = value
                self.assertEqual(self.update(session, rejected, len(rejected), self.info), FAILED, self.info.value)
                self.assertIn(b'invalid lit Color update corner UV or image ID', self.info.value)
                after = self.rgb(session)
                changed = sum(before[i:i+3] != after[i:i+3] for i in range(0, len(before), 3))
                self.assertEqual(changed, 0, 'rejected update changed subsequent draw pixels')

        moved = self.vertices(.25)
        self.assertEqual(self.update(session, moved, len(moved), self.info), OK, self.info.value)
        after = self.rgb(session)
        self.assertGreater(after[center], before[center], 'old shadow must clear')
        self.assertLess(after[moved_shadow], before[moved_shadow], 'new shadow must darken')
        self.assertTrue(after == self.rgb(self.session(moved)), 'update must match a fresh open of the new pose')

    def test_runtime_error_requires_close(self):
        self.check_runtime_error_requires_close(False)

    def test_mixed_runtime_error_requires_close(self):
        self.check_runtime_error_requires_close(True)

    def check_runtime_error_requires_close(self, mixed):
        mode = os.getenv('BF_TEST_VULKAN_WAIT_MODE')
        if mode in ('submit-error', 'recover'):
            # This branch runs in the LD_PRELOAD subprocess, against a
            # real session with an already completed camera draw.
            if mixed:
                lights = (C.c_double * 13)(0, 0, 1, .5, .2, .1, .1, .55, .72, .2, .3, .6, 2)
                session = self.mixed_session(self.vertices(), lights)
                lights[1] = .6
                lights[6] = .5
                args = (lights, self.info)
                update = self.update_mixed
            else:
                session = self.session(self.vertices())
                args = (self.info,)
                update = self.update
            self.rgb(session)
            moved = self.vertices(.25)
            self.assertEqual(update(session, moved, len(moved), *args), FAILED, self.info.value)
            operation = b'vkQueueSubmit' if mode == 'submit-error' else b'vkWaitForFences'
            self.assertIn(operation, self.info.value)
            sentinel = b'\xA5' * (W*H*3)
            out = C.create_string_buffer(sentinel, len(sentinel))
            self.assertEqual(self.draw(session, self.camera, len(self.camera), out, len(out), self.info),
                             FAILED, self.info.value)
            self.assertIn(b'previous shadow update failed', self.info.value)
            self.assertTrue(out.raw == sentinel, 'failed draw touched the caller RGB buffer')
            self.assertEqual(update(session, moved, len(moved), *args), FAILED, self.info.value)
            self.assertIn(b'previous shadow update failed', self.info.value)
            return

        here = Path(__file__).resolve()
        with tempfile.TemporaryDirectory(prefix='vulkan-lit-update-') as temp:
            shim = self.build_wait_shim(temp)
            draws = 7 if mixed else 1
            test = 'test_mixed_runtime_error_requires_close' if mixed else 'test_runtime_error_requires_close'
            for fault, receipt in (('submit-error', f'reject submit 3 ({draws} nonempty draws)'),
                                   ('recover', 'real recovery wait 2 => 0')):
                with self.subTest(fault=fault):
                    run = sp.run([sys.executable, '-m', 'unittest',
                                  f'{here.stem}.VulkanLitUpdate.{test}'],
                                 cwd=here.parent, env=dict(os.environ, LD_PRELOAD=str(shim),
                                    BF_TEST_VULKAN_WAIT_MODE=fault, BF_TEST_VULKAN_WAIT_SUBMIT='3'),
                                 text=True, capture_output=True, timeout=30)
                    self.assertEqual(run.returncode, 0, run.stderr)
                    self.assertIn('wait inject: ' + receipt, run.stderr)
                    self.assertIn('wait inject: destroy device', run.stderr)
                    self.assertNotRegex(run.stderr, r'EARLY|wait inject: submit 4')

    def build_wait_shim(self, temp):
        cc = shutil.which('cc')
        sdk = shlex.split(os.getenv('VULKAN_CPPFLAGS', ''))
        if not cc or sp.run([cc, *sdk, '-E', '-x', 'c', '-'], input='#include <vulkan/vulkan.h>\n',
                            text=True, capture_output=True).returncode:
            self.skipTest('requires a C compiler and Vulkan headers (VULKAN_CPPFLAGS)')
        here = Path(__file__).resolve()
        shim = Path(temp) / 'wait.so'
        sp.run([cc, *sdk, '-Wall', '-Wextra', '-Werror', '-shared', '-fPIC',
                here.with_name('vulkan_wait_inject.c'), '-ldl', '-o', shim], check=True)
        return shim

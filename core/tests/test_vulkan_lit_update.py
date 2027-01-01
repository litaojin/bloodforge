"""Direct Vulkan raster-module ABI tests; no Blender, CLI, or encoder needed."""
import ctypes as C
import os
from pathlib import Path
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
        mode = os.getenv('BF_TEST_VULKAN_WAIT_MODE')
        if mode in ('submit-error', 'recover'):
            # This branch runs in the LD_PRELOAD subprocess, against a
            # real session with an already completed camera draw.
            session = self.session(self.vertices())
            self.rgb(session)
            moved = self.vertices(.25)
            self.assertEqual(self.update(session, moved, len(moved), self.info), FAILED, self.info.value)
            operation = b'vkQueueSubmit' if mode == 'submit-error' else b'vkWaitForFences'
            self.assertIn(operation, self.info.value)
            sentinel = b'\xA5' * (W*H*3)
            out = C.create_string_buffer(sentinel, len(sentinel))
            self.assertEqual(self.draw(session, self.camera, len(self.camera), out, len(out), self.info),
                             FAILED, self.info.value)
            self.assertIn(b'previous shadow update failed', self.info.value)
            self.assertTrue(out.raw == sentinel, 'failed draw touched the caller RGB buffer')
            self.assertEqual(self.update(session, moved, len(moved), self.info), FAILED, self.info.value)
            self.assertIn(b'previous shadow update failed', self.info.value)
            return

        cc = shutil.which('cc')
        sdk = shlex.split(os.getenv('VULKAN_CPPFLAGS', ''))
        if not cc or sp.run([cc, *sdk, '-E', '-x', 'c', '-'], input='#include <vulkan/vulkan.h>\n',
                            text=True, capture_output=True).returncode:
            self.skipTest('requires a C compiler and Vulkan headers (VULKAN_CPPFLAGS)')
        here = Path(__file__).resolve()
        with tempfile.TemporaryDirectory(prefix='vulkan-lit-update-') as temp:
            shim = Path(temp) / 'wait.so'
            sp.run([cc, *sdk, '-Wall', '-Wextra', '-Werror', '-shared', '-fPIC',
                    here.with_name('vulkan_wait_inject.c'), '-ldl', '-o', shim], check=True)
            for fault, receipt in (('submit-error', 'reject submit 3 (1 nonempty draws)'),
                                   ('recover', 'real recovery wait 2 => 0')):
                with self.subTest(fault=fault):
                    run = sp.run([sys.executable, '-m', 'unittest',
                                  f'{here.stem}.VulkanLitUpdate.test_runtime_error_requires_close'],
                                 cwd=here.parent, env=dict(os.environ, LD_PRELOAD=str(shim),
                                    BF_TEST_VULKAN_WAIT_MODE=fault, BF_TEST_VULKAN_WAIT_SUBMIT='3'),
                                 text=True, capture_output=True, timeout=30)
                    self.assertEqual(run.returncode, 0, run.stderr)
                    self.assertIn('wait inject: ' + receipt, run.stderr)
                    self.assertIn('wait inject: destroy device', run.stderr)
                    self.assertNotRegex(run.stderr, r'EARLY|wait inject: submit 4')

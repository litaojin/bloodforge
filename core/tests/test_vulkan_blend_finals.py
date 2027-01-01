"""Real software Vulkan saved Blender finals and independent linear EXR readback."""
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest

from test_blend_finals import BIN, FIXTURES, read_exr


@unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_ICD'), 'opt in with a Mesa ICD manifest')
class VulkanBlendFinals(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.env = {'PATH': '/nonexistent', 'VK_ICD_FILENAMES': os.environ['BLOODFORGE_TEST_VULKAN_ICD']}
        for key in ('VK_INSTANCE_LAYERS', 'VK_LAYER_PATH', 'LD_LIBRARY_PATH', 'TMPDIR'):
            if key in os.environ:
                self.env[key] = os.environ[key]

    def render(self, *flags, source='indirect', end='.01', depth=2, backend='vulkan-software', code=0, env=None):
        path = source if isinstance(source, Path) else FIXTURES / f'beauty-{source}.blend'
        backend_flags = [] if backend is None else ['--backend', backend]
        cmd = [BIN, 'stage', 'finals', path, '--end', end, '--width', '97', '--height', '65',
               '--spp', '32', '--depth', str(depth), *backend_flags, *flags]
        p = subprocess.run(cmd, cwd=self.root, env=self.env if env is None else env,
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, code, p.stderr)
        if code:
            self.assertEqual(p.stdout, '')
        self.assertNotIn('Validation Error', p.stderr)
        return p

    def test_saved_hdr_emitter_and_indirect_light_are_linear_exr(self):
        out = self.root / 'job'
        p = self.render('-o', out)
        self.assertEqual(p.stdout, f'{out}\n')
        self.assertIn('llvmpipe', p.stderr)
        self.assertRegex(p.stderr, r'device_uuid=[0-9a-f]{32} driver_uuid=[0-9a-f]{32}')
        self.assertIn('completed compute/fence/readback', p.stderr)
        exr, = out.glob('*.exr')
        w, h, rgb, tags = read_exr(exr)
        self.assertEqual((w, h), (97, 65))
        self.assertEqual(tags['bfSavedFrame'], ('int', struct.pack('<i', 1)))
        self.assertEqual(tags['bfClipIndex'], ('int', struct.pack('<i', 0)))
        self.assertEqual(tags['chromaticities'], ('chromaticities', struct.pack('<8f', .64, .33, .30, .60, .15, .06, .3127, .329)))
        self.assertTrue(all(math.isfinite(c) for pixel in rgb for c in pixel))
        self.assertEqual(rgb[0], (0., 0., 0.))
        for got, want in zip(rgb[32*w+86], (7., 3.15, .7)):
            self.assertAlmostEqual(got, want, delta=2e-5)
        # Authored receiver has no emission, World or lamp: only bounced card light reaches it.
        means = [sum(values)/64 for values in zip(*(rgb[y*w+x] for y in range(28, 36) for x in range(44, 52)))]
        self.assertGreater(means[0], .1)
        self.assertAlmostEqual(means[1]/means[0], .45, delta=1e-5)
        self.assertAlmostEqual(means[2]/means[0], .1, delta=1e-5)

    def test_probe_and_resume_are_bound_to_backend_and_exact_source(self):
        source = self.root / 'source.blend'
        original = (FIXTURES / 'beauty-vulkan-isotropic.blend').read_bytes()
        source.write_bytes(original)
        p = self.render('--probe', source=source)
        clock = json.loads(p.stdout)
        self.assertEqual([(i['index'], i['saved_frame']) for i in clock['probes']], [(0, 1)])
        self.assertIn('completed compute/fence/readback', p.stderr)
        self.assertEqual(set(self.root.iterdir()), {source})
        out = self.root / 'job'
        self.render('-o', out, source=source)
        exr = out / 'frame-000000.exr'
        record = out / 'job.txt'
        self.assertRegex(record.read_text(), r'renderer=vulkan-software-blend-static-1:[a-f0-9]{64}:[a-f0-9]{64}\n')

        def snapshot(path):
            st = path.stat()
            return st.st_ino, st.st_mtime_ns, path.read_bytes()

        checkpoint, frame = snapshot(record), snapshot(exr)
        p = self.render('--resume', '-o', out, source=source)
        self.assertNotIn('completed compute/fence/readback', p.stderr)
        self.assertEqual(snapshot(exr), frame)
        p = self.render('--resume', '-o', out, source=source, backend='cpu', code=1)
        self.assertIn('job mismatch', p.stderr)
        source.write_bytes((FIXTURES / 'beauty-indirect.blend').read_bytes())
        p = self.render('--resume', '-o', out, source=source, code=1)
        self.assertIn('job mismatch', p.stderr)
        source.write_bytes(original)
        # Keep the decoded scene identical but change the on-disk encoding.
        if shutil.which('zstd'):
            raw = subprocess.run(['zstd', '-dc', source], capture_output=True, check=True).stdout
            source.write_bytes(raw)
            p = self.render('--resume', '-o', out, source=source, code=1)
            self.assertIn('job mismatch', p.stderr)
            raw_out = self.root / 'raw-job'
            self.render('-o', raw_out, source=source)
            _, _, raw_pixels, raw_tags = read_exr(raw_out / exr.name)
            _, _, pixels, tags = read_exr(exr)
            self.assertEqual(raw_pixels, pixels)
            self.assertEqual(raw_tags['bfRowsBlake3'], tags['bfRowsBlake3'])
            self.assertNotEqual(raw_tags['bfJob'], tags['bfJob'])
            source.write_bytes(original)
        self.assertEqual(snapshot(exr), frame)
        exr.unlink()
        p = self.render('--resume', '-o', out, source=source)
        self.assertIn('completed compute/fence/readback', p.stderr)
        self.assertEqual(exr.read_bytes(), frame[2])
        self.assertEqual(snapshot(record), checkpoint)

    def test_unsupported_state_is_rejected_before_device_or_job(self):
        out = self.root / 'refused'
        invalid_icd = {**self.env, 'VK_ICD_FILENAMES': '/nonexistent.json'}
        for source, end, flags, code, reason in [
            ('point', '.01', (), 1, 'light'),
            ('png', '.01', (), 1, 'texture'),
            ('world-lighting', '.01', (), 1, 'constant World'),
            ('vulkan-world-camera-off', '.01', (), 1, 'World camera visibility'),
            ('vulkan-anisotropic', '.01', (), 1, 'anisotropy'),
            ('vulkan-anisotropic-linked', '.01', (), 1, 'anisotropy'),
            (FIXTURES / 'two-segment-bevel-52.blend', '.01', (), 1, 'modifiers'),
            (FIXTURES / 'static-beauty-45.blend', '.01', (), 1, 'requires a Blender 5.2 save'),
            ('indirect', '.25', (), 1, 'exactly one selected frame'),
            ('indirect', '.01', ('--depth=3',), 2, 'duplicate option'),
            ('indirect', '.01', ('--threads=1',), 2, '--threads'),
            ('indirect', '.01', ('--camera=Front',), 2, '--camera'),
            ('indirect', '.01', ('--exposure=0',), 2, '--exposure'),
            ('indirect', '.01', ('--device=anything',), 2, '--device'),
        ]:
            with self.subTest(source=source, flags=flags):
                p = self.render(*flags, '-o', out, source=source, end=end, code=code, env=invalid_icd)
                self.assertIn(reason, p.stderr)
                self.assertNotIn('VkResult', p.stderr)
                self.assertNotIn('device_uuid=', p.stderr)
                self.assertEqual(list(self.root.iterdir()), [])
        p = self.render('-o', out, backend='vulkan', code=1)
        self.assertIn('device', p.stderr)
        self.assertNotIn('completed compute', p.stderr)
        p = self.render('-o', out, depth=3, code=1, env=invalid_icd)
        self.assertIn('depth 2', p.stderr)
        self.assertNotIn('VkResult', p.stderr)
        self.assertEqual(list(self.root.iterdir()), [])

    @unittest.skipUnless(os.getenv('BLENDER52_LTS'), 'needs Blender 5.2.6 for generated saves')
    def test_single_frame_uses_the_saved_cut_winner_not_the_outgoing_camera(self):
        author = FIXTURES / 'author_vulkan_blend_beauty.py'
        p = subprocess.run([os.environ['BLENDER52_LTS'], '--background', '--factory-startup',
                            '--disable-autoexec', '--python-exit-code', '71', '--python', author,
                            '--', '--finals-cut', self.root], cwd=self.root, capture_output=True,
                           env={**os.environ, 'HOME': str(self.root), 'TMPDIR': str(self.root),
                                'PYTHONDONTWRITEBYTECODE': '1'}, text=True, timeout=90)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        scene = self.root / 'beauty-finals-cut.blend'
        good = self.root / 'beauty-finals-cut-control.blend'
        before, cut = self.root / 'before', self.root / 'cut'
        self.render('--time', '.25', '-o', before, end='.5', source=good)
        self.render('--time', '.5', '-o', cut, end='.75', source=scene)
        w, _, old, old_tags = read_exr(before / 'frame-000000.exr')
        _, _, new, new_tags = read_exr(cut / 'frame-000000.exr')
        self.assertEqual(old_tags['bfSavedFrame'], ('int', struct.pack('<i', 22)))
        self.assertEqual(new_tags['bfSavedFrame'], ('int', struct.pack('<i', 23)))
        self.assertEqual(old[32*w+48], (0., .25, 1.))
        self.assertEqual(new[0], old[0])
        self.assertGreater(new[32*w+48][0], .4)
        invalid_icd = {**self.env, 'VK_ICD_FILENAMES': '/nonexistent.json'}
        refused = self.root / 'refused'
        p = self.render('--time', '.25', '-o', refused, end='.5', source=scene, code=1, env=invalid_icd)
        self.assertIn('depth of field', p.stderr)
        self.assertNotIn('VkResult', p.stderr)
        self.assertFalse(refused.exists())
        for name, reason in [('object-ray-off', 'per-ray visibility'), ('mesh-motion', 'object animation')]:
            with self.subTest(saved_state=name):
                source = self.root / f'beauty-finals-{name}.blend'
                p = self.render('--time', '.5', '-o', refused, end='.75', source=source, code=1, env=invalid_icd)
                self.assertIn(reason, p.stderr)
                self.assertNotIn('VkResult', p.stderr)
                self.assertFalse(refused.exists())

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_B3SUM') or shutil.which('b3sum'), 'requires b3sum')
    def test_exr_binds_exact_source_loaded_module_and_rows(self):
        source = FIXTURES / 'beauty-vulkan-isotropic.blend'
        out = self.root / 'job'
        self.render('-o', out, source=source)
        b3sum = os.getenv('BLOODFORGE_TEST_B3SUM') or shutil.which('b3sum')

        def digest(data):
            return subprocess.run([b3sum], input=data, capture_output=True, check=True).stdout.split()[0]

        record = (out / 'job.txt').read_bytes()
        fields = dict(line.split(b'=', 1) for line in record.splitlines())
        self.assertEqual(fields[b'source-blake3'], digest(source.read_bytes()))
        module = Path(BIN).resolve().with_name('bloodforge-vulkan-finals-v1.so')
        self.assertEqual(fields[b'renderer'].split(b':')[1], digest(module.read_bytes()))
        exr = out / 'frame-000000.exr'
        w, h, _, tags = read_exr(exr)
        self.assertEqual(tags['bfJob'], ('string', digest(record)))
        self.assertEqual(tags['bfRowsBlake3'], ('string', digest(exr.read_bytes()[-(8+12*w)*h:])))

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_FAULT_SO'), 'needs Vulkan fence fault interposer')
    def test_failed_second_tile_leaves_checkpoint_only_then_resumes(self):
        clean = self.root / 'clean'
        self.render('-o', clean)
        for fault, detail in [('timeout', 'VkResult 2 (timeout)'),
                              ('lost', 'native .blend finals: Vulkan compute render failed; no CPU fallback')]:
            with self.subTest(fault=fault):
                failed = self.root / fault
                p = self.render('-o', failed, code=1, env={**self.env,
                    'LD_PRELOAD': os.environ['BLOODFORGE_TEST_VULKAN_FAULT_SO'],
                    'BF_TEST_VKF_FAULT': fault, 'BF_TEST_VKF_WAIT_AT': '2'})
                self.assertIn(f'test: injected {fault} after real fence 2', p.stderr)
                self.assertIn(detail, p.stderr)
                self.assertNotIn('completed compute/fence/readback', p.stderr)
                self.assertEqual({p.name for p in failed.iterdir()}, {'job.txt', '.job.txt.lock'})
                checkpoint = (failed / 'job.txt').stat()
                self.render('--resume', '-o', failed)
                self.assertEqual({p.name: p.read_bytes() for p in failed.iterdir()},
                                 {p.name: p.read_bytes() for p in clean.iterdir()})
                st = (failed / 'job.txt').stat()
                self.assertEqual((checkpoint.st_ino, checkpoint.st_mtime_ns), (st.st_ino, st.st_mtime_ns))

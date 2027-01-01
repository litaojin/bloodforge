"""Real software Vulkan saved Blender finals and independent linear EXR readback."""
import json
import math
import os
from pathlib import Path
import shutil
import signal
import struct
import subprocess
import tempfile
import time
import unittest

from test_blend_finals import BIN, FIXTURES, read_exr
from test_vulkan_finals import exr_bytes_without_job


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

    def command(self, *flags, source='indirect', end='.01', depth=2, backend='vulkan-software',
                width=97, height=65, spp=32):
        path = source if isinstance(source, Path) else FIXTURES / f'beauty-{source}.blend'
        backend_flags = [] if backend is None else ['--backend', backend]
        return [BIN, 'stage', 'finals', path, '--end', end, '--width', str(width), '--height', str(height),
                '--spp', str(spp), '--depth', str(depth), *backend_flags, *flags]

    def render(self, *flags, code=0, env=None, core=BIN, trace=None, **settings):
        cmd = self.command(*flags, **settings)
        cmd[0] = core
        if trace is not None:
            cmd = [shutil.which('strace'), '-f', '-e', 'trace=%file', '-o', trace, *cmd]
        p = subprocess.run(cmd, cwd=self.root, env=self.env if env is None else env,
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, code, p.stderr)
        if code:
            self.assertEqual(p.stdout, '')
        self.assertNotIn('Validation Error', p.stderr)
        return p

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_PRECOMBINED_CORE'), 'requires frozen pre-combined CLI and module')
    def test_precombined_blend_abi_and_exr_bytes(self):
        old = Path(os.environ['BLOODFORGE_TEST_VULKAN_PRECOMBINED_CORE'])
        reused = self.root / 'bloodforge'
        shutil.copy2(BIN, reused)
        module = 'bloodforge-vulkan-finals-v1.so'
        shutil.copyfile(old.with_name(module), self.root / module)
        baseline, candidate, compat = [self.root / name for name in ('baseline', 'candidate', 'compat')]
        for exe, out in ((old, baseline), (BIN, candidate), (reused, compat)):
            self.render('-o', out, core=exe, end='.125', width=64, height=64, spp=4)
        self.assertEqual((compat / 'job.txt').read_bytes(), (baseline / 'job.txt').read_bytes())
        for i in range(3):
            name = f'frame-{i:06}.exr'
            self.assertTrue((compat / name).read_bytes() == (baseline / name).read_bytes(), name)
            self.assertTrue(exr_bytes_without_job(candidate / name) == exr_bytes_without_job(baseline / name), name)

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

    def author(self, flag):
        author = FIXTURES / 'author_vulkan_blend_beauty.py'
        p = subprocess.run([os.environ['BLENDER52_LTS'], '--background', '--factory-startup',
                            '--disable-autoexec', '--python-exit-code', '71', '--python', author,
                            '--', flag, self.root], cwd=self.root, capture_output=True,
                           env={**os.environ, 'HOME': str(self.root), 'TMPDIR': str(self.root),
                                'XDG_CACHE_HOME': str(self.root / 'cache'),
                                'XDG_CONFIG_HOME': str(self.root / 'config'),
                                'XDG_DATA_HOME': str(self.root / 'data'),
                                'PYTHONDONTWRITEBYTECODE': '1'}, text=True, timeout=90)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    @unittest.skipUnless(os.getenv('BLENDER52_LTS'), 'needs Blender 5.2.6 for generated saves')
    def test_selected_frames_use_saved_cut_winners(self):
        self.author('--finals-cut')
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
        sequence = self.root / 'sequence'
        self.render('--time', '.25', '-o', sequence, end='.75', source=good)
        files = sorted(sequence.glob('*.exr'))
        self.assertEqual(len(files), 2)
        self.assertEqual(read_exr(files[0])[2], old)
        self.assertEqual(read_exr(files[1])[2], new)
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

    def sequence_settings(self, codec='raw'):
        return dict(source=self.root / f'beauty-finals-sequence-{codec}.blend', end='1.5')

    @unittest.skipUnless(os.getenv('BLENDER52_LTS'), 'needs Blender 5.2.6 for generated saves')
    def test_sequence_exr_clock_optics_hdr_and_exact_source(self):
        self.author('--finals-sequence')
        trim = ('--time', '.25')
        witness = json.loads((self.root / 'finals-sequence-witness.json').read_text())
        self.assertEqual([(frame, name) for frame, name, _ in witness],
                         [(22, 'Saved View'), (23, 'Zoom only'), (24, 'Saved View'),
                          (25, 'Shift and pose'), (26, 'Near clip')])
        masks = [mask for _, _, mask in witness]
        self.assertEqual(masks[0], masks[2])
        for a, b in [(0, 1), (2, 3), (3, 4)]:
            self.assertGreater(sum({x, y} == {'H', 'W'} for x, y in zip(masks[a], masks[b])), 100)
        self.assertNotIn('H', masks[-1])

        artifacts = {}
        for codec in ('raw', 'zstd'):
            settings = self.sequence_settings(codec)
            source_before = settings['source'].read_bytes()
            self.assertTrue(source_before.startswith(b'BLENDER17-01v0502' if codec == 'raw' else b'\x28\xb5\x2f\xfd'))
            before = set(self.root.iterdir())
            p = self.render(*trim, '--probe', **settings)
            clock = json.loads(p.stdout)
            self.assertEqual((clock['width'], clock['height'], clock['fps'], clock['frames']), (97, 65, 4, 5))
            self.assertEqual([(i['index'], i['saved_frame']) for i in clock['probes']], [(0, 22), (2, 24), (4, 26)])
            self.assertEqual(p.stderr.count('completed compute/fence/readback'), 3)
            self.assertEqual(set(self.root.iterdir()), before)

            out = self.root / codec
            p = self.render(*trim, '-o', out, **settings)
            self.assertIn('llvmpipe', p.stderr)
            self.assertEqual(p.stderr.count('device_uuid='), 1)
            self.assertEqual(p.stderr.count('completed compute/fence/readback'), 5)
            files = sorted(out.glob('*.exr'))
            self.assertEqual([f.name for f in files], [f'frame-{i:06}.exr' for i in range(5)])
            checkpoint = (out / 'job.txt').read_bytes()
            self.assertIn(b'\nfps=4\nfirst=22\nframes=5\n', checkpoint)
            fields = dict(line.split(b'=', 1) for line in checkpoint.splitlines())
            b3sum = os.getenv('BLOODFORGE_TEST_B3SUM') or shutil.which('b3sum')

            def digest(data):
                return subprocess.run([b3sum], input=data, capture_output=True, check=True).stdout.split()[0]

            if b3sum:
                self.assertEqual(fields[b'source-blake3'], digest(source_before))
            pixels, hashes, jobs = [], [], []
            for i, (path, (frame, _, mask)) in enumerate(zip(files, witness)):
                w, h, rgb, tags = read_exr(path)
                self.assertEqual((w, h), (97, 65))
                self.assertEqual(tags['pixelAspectRatio'], ('float', struct.pack('<f', 1.25)))
                self.assertEqual(tags['bfSavedFrame'], ('int', struct.pack('<i', frame)))
                self.assertEqual(tags['bfClipIndex'], ('int', struct.pack('<i', i)))
                self.assertTrue(all(math.isfinite(c) for pixel in rgb for c in pixel))
                for cls, expected in [('H', (8., 4., 2.)), ('W', (0., .25, 1.))]:
                    interior = [pixel for marker, pixel in zip(mask, rgb) if marker == cls]
                    if cls == 'W' or i != 4:
                        self.assertGreater(len(interior), 100)
                    self.assertTrue(all(pixel == expected for pixel in interior), (codec, i, cls))
                if b3sum:
                    self.assertEqual(tags['bfJob'], ('string', digest(checkpoint)))
                    self.assertEqual(tags['bfRowsBlake3'], ('string', digest(path.read_bytes()[-(8+12*w)*h:])))
                pixels.append(rgb)
                hashes.append(tags['bfRowsBlake3'])
                jobs.append(tags['bfJob'])
            self.assertEqual(len(set(jobs)), 1)
            self.assertEqual(hashes[0], hashes[2])
            self.assertEqual(len(set(hashes)), 4)
            self.assertEqual(settings['source'].read_bytes(), source_before)
            artifacts[codec] = (pixels, hashes, jobs[0], fields[b'source-blake3'])
        raw, zstd = artifacts['raw'], artifacts['zstd']
        self.assertEqual(raw[:2], zstd[:2])
        self.assertNotEqual(raw[2], zstd[2])
        self.assertNotEqual(raw[3], zstd[3])
        p = self.render(*trim, '--resume', '-o', self.root / 'raw', code=1, **self.sequence_settings('zstd'))
        self.assertIn('job mismatch', p.stderr)
        self.assertNotIn('completed compute', p.stderr)

    @unittest.skipUnless(os.getenv('BLENDER52_LTS'), 'needs Blender 5.2.6 for generated saves')
    def test_full_interval_admission_precedes_device_and_destination(self):
        self.author('--finals-sequence')
        bad = self.sequence_settings('bad-camera')
        # The unprobed bad clip plane wins frame 23, between probes 22 and 24.
        out = self.root / 'must-not-access'
        for i, flags in enumerate([('--probe',), ('-o', out), ('--resume', '-o', out)]):
            trace = self.root / f'trace-{i}' if shutil.which('strace') else None
            p = self.render('--time', '.25', *flags, code=1, trace=trace, **bad)
            self.assertIn('saved frame 23 camera is outside numeric/memory limits', p.stderr)
            self.assertNotIn('device_uuid=', p.stderr)
            self.assertFalse(out.exists())
            if trace is not None:
                for denied in (str(out), 'bloodforge-vulkan-finals-v1.so', 'libvulkan.so', '/dev/dri', '.job.txt.lock'):
                    self.assertNotIn(denied, '\n'.join(line for line in trace.read_text().splitlines()
                                                       if 'execve(' not in line))
        # Outside its winning interval, the same bad camera must not block.
        p = self.render('--time', '.75', '--probe', source=bad['source'], end='1.5')
        self.assertEqual(json.loads(p.stdout)['frames'], 3)

    @unittest.skipUnless(os.getenv('BLENDER52_LTS'), 'needs Blender 5.2.6 for generated saves')
    def test_frame_and_trace_budgets_before_device(self):
        self.author('--finals-sequence')
        source = self.sequence_settings()['source']
        env = {**self.env, 'VK_ICD_FILENAMES': str(self.root / 'missing-icd.json')}
        for exact, over, dims, reason in [
            ('16', '16.25', dict(width=1, height=1, spp=1), 'at most 64 selected frames'),
            ('2', '2.25', dict(width=256, height=256, spp=64), 'sequence trace work limit exceeded'),
        ]:
            p = self.render('--probe', source=source, end=exact, code=1, env=env, **dims)
            self.assertIn('Vulkan initialization failed', p.stderr)
            p = self.render('--probe', source=source, end=over, code=1, env=env, **dims)
            self.assertIn(reason, p.stderr)
            self.assertNotIn('Vulkan initialization', p.stderr)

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

    @staticmethod
    def snapshot(path):
        st = path.stat()
        return st.st_ino, st.st_mtime_ns, st.st_ctime_ns, path.read_bytes()

    @unittest.skipUnless(os.getenv('BLENDER52_LTS') and os.getenv('BLOODFORGE_TEST_VULKAN_FAULT_SO'),
                         'needs Blender 5.2.6 and the Vulkan fence interposer')
    def test_real_kill_and_failed_second_frame_resume_preserve_prefix(self):
        self.author('--finals-sequence')
        settings = self.sequence_settings('zstd')
        trim = ('--time', '.25')
        full = self.root / 'full'
        p = self.render(*trim, '-o', full, **settings)
        completes = [line for line in p.stderr.splitlines() if 'completed compute/fence/readback' in line]
        self.assertEqual(len(completes), 5)
        tiles = int(completes[0].split('tiles=')[1].split()[0])
        self.assertGreaterEqual(tiles, 2)
        fault_env = {**self.env, 'LD_PRELOAD': os.environ['BLOODFORGE_TEST_VULKAN_FAULT_SO'],
                     'BF_TEST_VKF_WAIT_AT': str(tiles + 2)}
        expected = {path.name: path.read_bytes() for path in full.iterdir()}
        prefix = {'job.txt', 'frame-000000.exr'}

        def retained(directory):
            self.assertEqual({p.name for p in directory.iterdir()}, prefix | {'.job.txt.lock'})
            keep = {name: self.snapshot(directory / name) for name in prefix}
            self.assertEqual({name: snap[3] for name, snap in keep.items()},
                             {name: expected[name] for name in prefix})
            return keep

        def resume(directory, keep):
            p = self.render(*trim, '--resume', '-o', directory, **settings)
            self.assertEqual(p.stderr.count('completed compute/fence/readback'), 4)
            self.assertEqual({name: self.snapshot(directory / name) for name in keep}, keep)
            self.assertEqual({path.name: path.read_bytes() for path in directory.iterdir()}, expected)

        no_device = self.root / 'no-device'
        p = self.render(*trim, '-o', no_device, code=1, **settings,
                        env={**self.env, 'VK_ICD_FILENAMES': str(self.root / 'missing-icd.json')})
        self.assertIn('Vulkan initialization failed', p.stderr)
        self.assertFalse(no_device.exists())

        failed = self.root / 'failed-frame'
        p = self.render(*trim, '-o', failed, code=1, **settings,
                        env={**fault_env, 'BF_TEST_VKF_FAULT': 'lost'})
        self.assertIn(f'test: injected lost after real fence {tiles + 2}', p.stderr)
        self.assertIn('Vulkan compute render failed; no CPU fallback', p.stderr)
        self.assertEqual(p.stderr.count('completed compute/fence/readback'), 1)
        resume(failed, retained(failed))

        interrupted = self.root / 'interrupted'
        with (self.root / 'child-stderr').open('w+b') as stderr, subprocess.Popen(
                self.command(*trim, '-o', interrupted, **settings), cwd=self.root,
                env={**fault_env, 'BF_TEST_VKF_FAULT': 'stop'}, stdout=subprocess.PIPE, stderr=stderr) as child:
            try:
                deadline = time.monotonic() + 30
                while True:
                    self.assertLess(time.monotonic(), deadline, 'renderer did not stop after the second frame fence')
                    # Keep the exit status for Popen to reap even on early failure.
                    state = os.waitid(os.P_PID, child.pid, os.WEXITED | os.WSTOPPED | os.WNOHANG | os.WNOWAIT)
                    if state is not None:
                        self.assertEqual(state.si_code, os.CLD_STOPPED)
                        self.assertEqual(state.si_status, signal.SIGSTOP)
                        break
                    time.sleep(.005)
                keep = retained(interrupted)
                p = self.render(*trim, '--resume', '-o', interrupted, code=1, **settings)
                self.assertIn('job directory is busy', p.stderr)
                self.assertNotIn('completed compute/fence/readback', p.stderr)
                self.assertEqual(keep, retained(interrupted))
            finally:
                child.kill()
                child.wait(timeout=10)
            self.assertEqual(child.returncode, -signal.SIGKILL)
            self.assertEqual(child.stdout.read(), b'')
            stderr.seek(0)
            log = stderr.read()
            self.assertIn(f'test: injected stop after real fence {tiles + 2}'.encode(), log)
            self.assertNotIn(b'Validation Error', log)
        resume(interrupted, keep)

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_BLEND_SINGLE_CORE'), 'needs frozen one-frame Vulkan core')
    def test_resume_from_single_frame_checkpoint_created_by_frozen_core(self):
        old = os.environ['BLOODFORGE_TEST_VULKAN_BLEND_SINGLE_CORE']
        frozen, candidate = self.root / 'frozen', self.root / 'candidate'
        self.render('-o', frozen, core=old)
        self.render('-o', candidate)
        names = ['job.txt', 'frame-000000.exr']
        saved = {n: self.snapshot(frozen / n) for n in names}
        self.assertEqual([saved[n][3] for n in names], [(candidate / n).read_bytes() for n in names])
        p = self.render('--resume', '-o', frozen)
        self.assertNotIn('completed compute/fence/readback', p.stderr)
        self.assertEqual({n: self.snapshot(frozen / n) for n in names}, saved)
        (frozen / names[1]).unlink()
        p = self.render('--resume', '-o', frozen)
        self.assertIn('completed compute/fence/readback', p.stderr)
        self.assertEqual(self.snapshot(frozen / names[0]), saved[names[0]])
        self.assertEqual((frozen / names[1]).read_bytes(), saved[names[1]][3])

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

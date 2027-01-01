"""Opt-in real Mesa software compute and independent linear EXR checks."""
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import unittest

import test_project_finals as project_finals
from test_blend_finals import BIN, read_exr


@unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_ICD'), 'opt in with a Mesa ICD manifest')
class VulkanFinals(unittest.TestCase):
    def setUp(self):
        project_finals.ProjectFinals.setUp(self)
        self.args += ['--end', '.125']
        self.env = {'PATH': '/nonexistent', 'VK_ICD_FILENAMES': os.environ['BLOODFORGE_TEST_VULKAN_ICD']}
        for key in ('VK_INSTANCE_LAYERS', 'VK_LAYER_PATH', 'LD_LIBRARY_PATH'):
            if key in os.environ:
                self.env[key] = os.environ[key]

    def run_cli(self, *flags, backend='vulkan-software', code=0, binary=BIN, env=None):
        p = subprocess.run([binary, *self.args[1:], '--backend', backend, *flags], cwd=self.root,
                           env=self.env if env is None else env, capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, code, p.stderr)
        if code:
            self.assertEqual(p.stdout, '')
        self.assertNotIn('Validation Error', p.stderr + p.stdout)
        return p

    def test_unlit_shot_compute_and_resume(self):
        cpu = self.root / 'cpu'
        self.run_cli('-o', cpu, backend='cpu')
        p = self.run_cli('-o', self.out)
        self.assertIn('vulkan-software', p.stderr)
        self.assertRegex(p.stderr, r'device_uuid=[0-9a-f]{32} driver_uuid=[0-9a-f]{32}')
        self.assertRegex(p.stderr, r'samples=16384 secondary=[1-9][0-9]* escapes=[1-9][0-9]*')
        path, = self.out.glob('*.exr')
        self.assertEqual(path.name, 'frame-000000.exr')
        w, h, pixels, tags = read_exr(path)
        self.assertEqual((w, h), (64, 64))
        for tag in ('bfSavedFrame', 'bfClipIndex'):
            self.assertEqual(tags[tag], ('int', struct.pack('<i', 0)))
        self.assertTrue(all(math.isfinite(x) and x >= 0 for pixel in pixels for x in pixel))
        for x, y, c in [(16, 32, 0), (32, 12, 2), (21, 12, 2), (26, 12, 2)]:
            rgb = pixels[y*w + x]
            self.assertGreater(rgb[c], max(.2, 3*rgb[2-c]), (x, y, rgb))
        cpu_pixels = read_exr(cpu / path.name)[2]
        for x, y in [(18, 32), (32, 12)]:
            region = [(y+dy)*w+x+dx for dx in range(-1, 2) for dy in range(-1, 2)]
            for c in range(3):
                a, b = [sum(im[i][c] for i in region)/len(region) for im in (cpu_pixels, pixels)]
                self.assertLessEqual(abs(a-b), .002 + .02*a, (x, y, c, a, b))
        record = self.out / 'job.txt'
        def snapshot(p):
            st = p.stat()
            return st.st_ino, st.st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest()
        before = snapshot(record), snapshot(path)
        self.assertIn('renderer=vulkan-software-stage-solid-1:', record.read_text())
        self.run_cli('--resume', '-o', self.out)
        self.assertEqual(before, (snapshot(record), snapshot(path)))
        for d, backend in [(cpu, 'vulkan-software'), (self.out, 'cpu')]:
            self.assertIn('job mismatch', self.run_cli('--resume', '-o', d, backend=backend, code=1).stderr)
        original = path.read_bytes()
        repeat = self.root / 'repeat'
        self.run_cli('-o', repeat)
        self.assertEqual(original, (repeat / path.name).read_bytes())
        path.unlink()
        self.run_cli('--resume', '-o', self.out)
        self.assertEqual(original, path.read_bytes())
        self.assertEqual(before[0], snapshot(record))
        saved = record.read_bytes()
        record.write_bytes(saved.replace(b'stage-solid-1:', b'stage-solid-2:'))
        retained = snapshot(record), snapshot(path)
        self.assertIn('job mismatch', self.run_cli('--resume', '-o', self.out, code=1).stderr)
        self.assertEqual(retained, (snapshot(record), snapshot(path)))
        files = set(self.root.rglob('*'))
        probe = json.loads(self.run_cli('--probe').stdout)
        self.assertEqual([(i['index'], i['saved_frame']) for i in probe['probes']], [(0, 0)])
        self.assertEqual(files, set(self.root.rglob('*')))

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_B3SUM') or shutil.which('b3sum'), 'requires b3sum')
    def test_exr_row_and_checkpoint_hashes(self):
        self.run_cli('-o', self.out)
        path = self.out / 'frame-000000.exr'
        w, h, _, tags = read_exr(path)
        b3sum = os.getenv('BLOODFORGE_TEST_B3SUM') or shutil.which('b3sum')
        def digest(data):
            return subprocess.run([b3sum], input=data, capture_output=True, check=True).stdout.split()[0]
        self.assertEqual(tags['bfRowsBlake3'], ('string', digest(path.read_bytes()[-(8+12*w)*h:])))
        self.assertEqual(tags['bfJob'], ('string', digest((self.out / 'job.txt').read_bytes())))

    def test_hdr_indirect_and_primary_miss(self):
        self.geom.write_text(self.geom.read_text().replace('Back 7 7', 'Back 6 6'))
        for strength, name in [(8, 'hdr'), (0, 'dark')]:
            self.project['finals_look'] = {'environment_strength': strength}
            self.scene.write_text(json.dumps(self.project))
            self.run_cli('-o', self.root / name)
        lit, dark = [read_exr(self.root / name / 'frame-000000.exr')[2] for name in ('hdr', 'dark')]
        for image in [lit, dark]:
            for actual, expected in zip(image[0], (.025, .035, .05)):
                self.assertAlmostEqual(actual, expected, delta=2e-6)
        self.assertGreater(lit[32*64+16][0], 4.0)
        self.assertEqual(dark[32*64+16], (0, 0, 0))
        # (32,32) stays well inside this smaller blue receiver for all jitters.
        self.assertGreater(lit[32*64+32][2], 4.0)
        self.assertEqual(dark[32*64+32][2], 0.0)

    def test_invisible_secondary_blocker_changes_hdr_receiver(self):
        self.project['finals_look'] = {'environment_strength': 8}
        self.project['materials']['absorber'] = dict(base_color=[0, 0, 0, 1], metallic=1, roughness=.7)
        self.scene.write_text(json.dumps(self.project))
        self.run_cli('-o', self.out)
        open_frame = read_exr(self.out / 'frame-000000.exr')[2]
        # Behind the camera (+Z); no primary ray can see this wall. The
        # second BSDF interaction absorbs the red receiver's outgoing rays.
        with self.geom.open('a') as out:
            out.write('box Absorber 400 400 .2\nmove Absorber 0 0 1\n')
        self.project['nodes'].append(dict(name='Absorber', material='absorber'))
        self.scene.write_text(json.dumps(self.project))
        blocked = self.root / 'blocked'
        p = self.run_cli('-o', blocked)
        blocked_frame = read_exr(blocked / 'frame-000000.exr')[2]
        a, b = [im[32*64+16][0] for im in (open_frame, blocked_frame)]
        self.assertGreater(a, 4)
        self.assertLess(b, .1*a, (a, b, p.stderr))

    def test_no_fallback_or_unsupported_features(self):
        self.assertIn('hardware', self.run_cli('-o', self.out, backend='vulkan', code=1).stderr)
        dead = dict(self.env, VK_ICD_FILENAMES=str(self.root / 'no-icd.json'))
        self.assertIn('Vulkan', self.run_cli('-o', self.out, env=dead, code=1).stderr)
        self.run_cli('--threads=1', '-o', self.out, code=2)
        self.args[self.args.index('--width')+1] = '257'
        self.assertIn('256 per side', self.run_cli('-o', self.out, env=dead, code=1).stderr)
        self.args[self.args.index('--width')+1] = '64'
        with self.geom.open('a') as out:
            original = self.geom.read_text()
            out.writelines(f'box Excess{i} 1 1 1\n' for i in range(342))
        self.assertIn('4096 triangle', self.run_cli('-o', self.out, env=dead, code=1).stderr)
        self.geom.write_text(original)
        self.project['nodes'].append(dict(name='Sun', light=dict(type='directional', intensity=1)))
        self.scene.write_text(json.dumps(self.project))
        self.assertIn('lights', self.run_cli('-o', self.out, env=dead, code=1).stderr)
        self.project['nodes'].pop()
        self.project['textures'] = {'ink': 'missing.png'}
        self.scene.write_text(json.dumps(self.project))
        self.assertIn('textures', self.run_cli('-o', self.out, env=dead, code=1).stderr)
        self.assertFalse(self.out.exists())

    def test_module_missing_invalid_and_abi(self):
        exe = self.root / 'portable' / 'bloodforge'
        exe.parent.mkdir()
        shutil.copy2(BIN, exe)
        module = exe.with_name('bloodforge-vulkan-finals-v1.so')
        for filename in (None, 'corrupt', 'symlink', 'wrong-abi'):
            with self.subTest(module=filename):
                expected = 'missing or invalid adjacent'
                if filename == 'corrupt':
                    module.write_bytes(b'not an ELF module')
                    expected = 'cannot load module'
                elif filename == 'symlink':
                    module.symlink_to(Path(BIN).with_name(module.name))
                elif filename == 'wrong-abi':
                    cc = shutil.which('cc')
                    if not cc:
                        self.skipTest('cc required for wrong-ABI control')
                    subprocess.run([cc, '-shared', '-fPIC', '-x', 'c', '-', '-o', module],
                                   input=b'int unrelated(void) { return 0; }', check=True)
                    expected = 'incompatible module ABI'
                p = self.run_cli('-o', self.out, binary=exe, code=1)
                self.assertIn(expected, p.stderr)
                self.assertFalse(self.out.exists())
                if filename is not None:
                    module.unlink()

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_RETILE_SO'), 'requires alternative tile module')
    def test_odd_dimensions_and_tiling_identity(self):
        self.args[self.args.index('--width')+1] = '65'
        self.args[self.args.index('--height')+1] = '67'
        p = self.run_cli('-o', self.out)
        self.assertIn('tiles=6 samples=17420', p.stderr)
        alt = self.root / 'retile'
        alt.mkdir()
        exe = alt / 'bloodforge'
        shutil.copy2(BIN, exe)
        shutil.copy2(os.environ['BLOODFORGE_TEST_VULKAN_RETILE_SO'], alt / 'bloodforge-vulkan-finals-v1.so')
        self.assertIn('job mismatch', self.run_cli('--resume', '-o', self.out, binary=exe, code=1).stderr)
        other = self.root / 'other'
        p = self.run_cli('-o', other, binary=exe)
        self.assertIn('tiles=8 samples=17420', p.stderr)
        orig, retile = (d / 'frame-000000.exr' for d in (self.out, other))
        self.assertEqual(read_exr(orig)[:2], (65, 67))
        self.assertEqual(read_exr(retile)[:2], (65, 67))
        size = (8+12*65)*67
        self.assertEqual(orig.read_bytes()[-size:], retile.read_bytes()[-size:])

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_FAULT_SO'), 'requires preload fault shim')
    def test_limits_and_failed_dispatch_never_publish_frame(self):
        shim = os.environ['BLOODFORGE_TEST_VULKAN_FAULT_SO']
        for fault, expected in [('limit', 'storage buffer range'), ('allocation', 'storage allocation exceeds'),
                                ('timeout', '(timeout)'), ('lost', '(device lost)')]:
            with self.subTest(fault=fault):
                out = self.root / fault
                env = dict(self.env, LD_PRELOAD=shim, BF_TEST_VKF_FAULT=fault)
                self.assertIn(expected, self.run_cli('-o', out, env=env, code=1).stderr)
                if fault in ('limit', 'allocation'):
                    self.assertFalse(out.exists())
                else:
                    self.assertEqual({p.name for p in out.iterdir()}, {'job.txt', '.job.txt.lock'})
                    checkpoint = (out / 'job.txt').read_bytes()
                    self.run_cli('--resume', '-o', out)
                    self.assertEqual(checkpoint, (out / 'job.txt').read_bytes())
                    self.assertEqual(read_exr(out / 'frame-000000.exr')[:2], (64, 64))

"""Opt-in real Mesa software compute and independent linear EXR checks."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import struct
import subprocess
import time
import unittest

import test_project_finals as project_finals
from test_blend_finals import BIN, read_exr

EMBEDDED = os.getenv('BLOODFORGE_TEST_VULKAN_LAYOUT') == 'embedded'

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

    def sequence_fixture(self, point=False):
        del self.args[-2:]  # select the full source clock unless trimmed at the call site
        self.project['shots'][1]['end'] = 6
        self.project['shots'].append(dict(id='three', camera='C', start=6, end=8))
        self.project['nodes'].append(dict(name='C', camera=dict(yfov_degrees=60), translation=[-1, 0, 0]))
        self.project['tracks'][0]['values'][-1] = [0, 0, -3]
        if point:
            self.project['nodes'].append(dict(name='Lamp', light=dict(type='point', intensity=32)))
            self.project['tracks'].append(dict(node='Lamp', path='translation', frames=[0, 7],
                                               values=[[-2, 2, -1], [2, 2, -1]]))
        self.scene.write_text(json.dumps(self.project))

    @staticmethod
    def retained_files(directory):
        # Do not compare atime: validation necessarily reads retained files.
        result = {}
        for path in [directory / 'job.txt', *directory.glob('*.exr')]:
            st = path.stat()
            result[path.name] = (st.st_dev, st.st_ino, st.st_mode, st.st_nlink, st.st_size,
                                 st.st_mtime_ns, st.st_ctime_ns, hashlib.sha256(path.read_bytes()).hexdigest())
        return result

    def test_sequence_uses_source_clock_affine_motion_and_two_cuts(self):
        self.sequence_fixture()
        p = self.run_cli('-o', self.out)
        self.assertEqual(p.stdout, f'{self.out}\n')
        self.assertEqual(p.stderr.count('device_uuid='), 1)
        self.assertEqual(p.stderr.count('completed compute/fence/readback'), 8)
        trim = self.root / 'trim'
        flags = ('--time', '.25', '--end', '1')
        files = set(self.root.rglob('*'))
        p = self.run_cli(*flags, '--probe')
        probe = json.loads(p.stdout)
        self.assertEqual([probe[k] for k in ('width', 'height', 'fps', 'frames')], [64, 64, 8, 6])
        self.assertEqual([(i['index'], i['saved_frame']) for i in probe['probes']], [(0, 2), (2, 4), (5, 7)])
        self.assertEqual(p.stderr.count('completed compute/fence/readback'), 3)
        self.assertEqual(files, set(self.root.rglob('*')))
        self.run_cli(*flags, '-o', trim)
        self.assertEqual(len(list(trim.glob('*.exr'))), 6)

        # Interior red witnesses: horizontal bar, quarter turn and scale,
        # then B's eye shift/motion, then C's opposing eye shift and 60° FOV.
        # The C witness at y=4 is above the bar with a 90° FOV.
        centers = [(16, 32)]*3 + [(32, 12), (21, 12), (26, 12), (50, 4), (50, 4)]
        for i, path in enumerate(sorted(self.out.glob('*.exr'))):
            w, h, rgb, tags = read_exr(path)
            self.assertEqual((w, h), (64, 64))
            self.assertEqual(tags['bfSavedFrame'], ('int', struct.pack('<i', i)))
            self.assertEqual(tags['bfClipIndex'], ('int', struct.pack('<i', i)))
            x, y = centers[i]
            r, _, b = rgb[y*w+x]
            self.assertGreater(r, max(.2, 3*b), (i, x, y, r, b))
            if i in (3, 4, 6):
                x, y = centers[i-1]
                r, _, b = rgb[y*w+x]
                self.assertGreater(b, max(.2, 3*r), (i, x, y, r, b))
            if i >= 2:
                partial = trim / f'frame-{i-2:06}.exr'
                tw, th, _, tags = read_exr(partial)
                self.assertEqual((tw, th), (w, h))
                self.assertEqual(tags['bfSavedFrame'], ('int', struct.pack('<i', i)))
                self.assertEqual(tags['bfClipIndex'], ('int', struct.pack('<i', i-2)))
                size = (8+12*w)*h
                self.assertEqual(partial.read_bytes()[-size:], path.read_bytes()[-size:])

    @unittest.skipUnless(hasattr(signal, 'SIGSTOP') and hasattr(os, 'WUNTRACED'), 'needs POSIX job control')
    def test_point_sequence_real_kill_and_resume(self):
        self.sequence_fixture(point=True)
        for name, value in [('width', 128), ('height', 128), ('spp', 32)]:
            self.args[self.args.index('--'+name)+1] = str(value)
        trim = ('--time', '.125', '--end', '1')
        frames, first = 7, 1
        full = self.root / 'full'
        p = self.run_cli(*trim, '-o', full)
        self.assertEqual(p.stderr.count('device_uuid='), 1)
        self.assertEqual(len(list(full.glob('*.exr'))), frames)
        completes = [line for line in p.stderr.splitlines() if 'completed compute/fence/readback' in line]
        self.assertEqual(len(completes), frames)
        for line in completes:
            self.assertRegex(line, r'samples=524288 .*shadows=[1-9][0-9]*')

        names = [f'frame-{i:06}.exr' for i in range(frames)]
        # Frames 1 and 2 share the same camera and geometry. Compare their
        # isolated light uploads to two consecutive dispatches on one context.
        row_size = (8 + 12*128)*128
        cold_rows = []
        for i in (1, 2):
            cold = self.root / f'cold-{i}'
            self.run_cli('--time', str(i/8), '--end', str((i+1)/8), '-o', cold)
            cold_rows.append((cold / names[0]).read_bytes()[-row_size:])
        self.assertNotEqual(*cold_rows)
        self.assertEqual(cold_rows, [(full / name).read_bytes()[-row_size:] for name in names[:2]])

        with (self.root / 'interrupted-stderr').open('w+b') as stderr, subprocess.Popen(
                [*self.args, '--backend', 'vulkan-software', *trim, '-o', self.out], cwd=self.root,
                env=self.env, stdout=subprocess.PIPE, stderr=stderr) as child:
            try:
                deadline = time.monotonic()+15
                while not (self.out / names[0]).exists():
                    self.assertIsNone(child.poll())
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(.001)
                child.send_signal(signal.SIGSTOP)
                self.assertTrue(os.WIFSTOPPED(os.waitpid(child.pid, os.WUNTRACED)[1]))
                prefix = sorted(path.name for path in self.out.glob('*.exr'))
                self.assertTrue(0 < len(prefix) < frames, prefix)
                self.assertEqual(prefix, names[:len(prefix)])
                self.assertEqual((self.out / 'job.txt').read_bytes(), (full / 'job.txt').read_bytes())
                for i, name in enumerate(prefix):
                    path = self.out / name
                    _, _, pixels, tags = read_exr(path)
                    self.assertEqual(tags['bfSavedFrame'], ('int', struct.pack('<i', first+i)))
                    self.assertEqual(tags['bfClipIndex'], ('int', struct.pack('<i', i)))
                    self.assertTrue(all(math.isfinite(c) for pixel in pixels for c in pixel))
                    self.assertEqual(path.read_bytes(), (full / name).read_bytes())
                before = self.retained_files(self.out)
                p = self.run_cli(*trim, '--resume', '-o', self.out, code=1)
                self.assertIn('job directory is busy', p.stderr)
                self.assertNotIn('completed compute/fence/readback', p.stderr)
                self.assertEqual(before, self.retained_files(self.out))
            finally:
                child.kill()
                child.wait(timeout=10)
            self.assertEqual(child.returncode, -signal.SIGKILL)
            self.assertEqual(child.stdout.read(), b'')
            stderr.seek(0)
            self.assertNotIn(b'Validation Error', stderr.read())

        # Corrupt a copy of the real prefix. Resume must validate it rather
        # than trace/publish a missing suffix or overwrite damaged output.
        damaged = self.root / 'damaged'
        shutil.copytree(self.out, damaged)
        bad = damaged / prefix[-1]
        content = bad.read_bytes()
        bad.write_bytes(content[:-1] + bytes([content[-1] ^ 1]))
        keep = self.retained_files(damaged)
        p = self.run_cli(*trim, '--resume', '-o', damaged, code=1)
        self.assertIn('invalid completed frame', p.stderr)
        self.assertNotIn('completed compute/fence/readback', p.stderr)
        self.assertEqual(keep, self.retained_files(damaged))

        p = self.run_cli(*trim, '--resume', '-o', self.out)
        self.assertEqual(p.stdout, f'{self.out}\n')
        self.assertEqual(p.stderr.count('completed compute/fence/readback'), frames-len(prefix))
        after = self.retained_files(self.out)
        self.assertEqual(before, {name: after[name] for name in before})
        self.assertEqual(set(after), {'job.txt', *names})
        for name in after:
            self.assertEqual((self.out / name).read_bytes(), (full / name).read_bytes())
        # Sparse resume cannot depend on prior scene uploads.
        for name in (names[0], names[-1]):
            (self.out / name).unlink()
        keep = self.retained_files(self.out)
        p = self.run_cli(*trim, '--resume', '-o', self.out)
        self.assertEqual(p.stderr.count('completed compute/fence/readback'), 2)
        after = self.retained_files(self.out)
        self.assertEqual(keep, {name: after[name] for name in keep})
        for name in (names[0], names[-1]):
            self.assertEqual((self.out / name).read_bytes(), (full / name).read_bytes())

    def test_unlit_shot_compute_and_resume(self):
        cpu = self.root / 'cpu'
        self.run_cli('-o', cpu, backend='cpu')
        p = self.run_cli('-o', self.out)
        self.assertIn('vulkan-software', p.stderr)
        self.assertRegex(p.stderr, r'device_uuid=[0-9a-f]{32} driver_uuid=[0-9a-f]{32}')
        self.assertRegex(p.stderr, r'samples=16384 secondary=[1-9][0-9]* escapes=[1-9][0-9]*')
        self.assertIn('shadows=0', p.stderr)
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
        policy = 'stage-embedded' if EMBEDDED else 'stage-solid'
        self.assertRegex(record.read_text(), rf'(?m)^renderer=vulkan-software-{policy}-1:[0-9a-f]{{64}}:[0-9a-f]{{64}}$')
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
        record.write_bytes(saved.replace(f'{policy}-1:'.encode(), f'{policy}-2:'.encode()))
        retained = snapshot(record), snapshot(path)
        self.assertIn('job mismatch', self.run_cli('--resume', '-o', self.out, code=1).stderr)
        self.assertEqual(retained, (snapshot(record), snapshot(path)))
        files = set(self.root.rglob('*'))
        probe = json.loads(self.run_cli('--probe').stdout)
        self.assertEqual([(i['index'], i['saved_frame']) for i in probe['probes']], [(0, 0)])
        self.assertEqual(files, set(self.root.rglob('*')))

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_B3SUM') or shutil.which('b3sum'), 'requires b3sum')
    def test_sequence_exr_row_and_checkpoint_hashes(self):
        self.sequence_fixture(point=True)
        p = self.run_cli('--time', '.25', '-o', self.out)
        b3sum = os.getenv('BLOODFORGE_TEST_B3SUM') or shutil.which('b3sum')
        def digest(data):
            return subprocess.run([b3sum], input=data, capture_output=True, check=True).stdout.split()[0]
        record = (self.out / 'job.txt').read_bytes()
        fields = dict(line.split('=', 1) for line in record.decode().splitlines())
        self.assertEqual([fields[k] for k in ('fps', 'first', 'frames')], ['8', '2', '6'])
        policy, code_hash, runtime = fields['renderer'].split(':')
        if EMBEDDED:
            self.assertEqual(policy, 'vulkan-software-stage-embedded-1')
            self.assertRegex(code_hash, r'^[0-9a-f]{64}$')
            self.assertNotEqual(code_hash, '0'*64)  # Zero is only used during the first link.
        else:
            self.assertEqual(policy, 'vulkan-software-stage-solid-1')
            module = Path(BIN).resolve().with_name('bloodforge-vulkan-finals-v1.so')
            self.assertEqual(code_hash, digest(module.read_bytes()).decode())
        self.assertRegex(runtime, r'^[0-9a-f]{64}$')
        self.assertIn(fields['renderer'], p.stderr)
        self.assertRegex(p.stderr, r'device_uuid=[0-9a-f]{32} driver_uuid=[0-9a-f]{32}')
        job = digest(record)
        for i in range(6):
            path = self.out / f'frame-{i:06}.exr'
            w, h, _, tags = read_exr(path)
            self.assertEqual(tags['bfRowsBlake3'], ('string', digest(path.read_bytes()[-(8+12*w)*h:])))
            self.assertEqual(tags['bfJob'], ('string', job))

        # Neither a different recorded build/module nor a different runtime
        # can reuse even an intact prefix.
        record_path = self.out / 'job.txt'
        for which, renderer in [('build', f'{policy}:{"0"*64}:{runtime}'),
                                ('runtime', f'{policy}:{code_hash}:{"0"*64}')]:
            with self.subTest(which=which):
                record_path.write_bytes(record.replace(fields['renderer'].encode(), renderer.encode()))
                keep = self.retained_files(self.out)
                p = self.run_cli('--time', '.25', '--resume', '-o', self.out, code=1)
                self.assertIn('job mismatch', p.stderr)
                self.assertNotIn('completed compute/fence/readback', p.stderr)
                self.assertEqual(keep, self.retained_files(self.out))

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

    def test_point_light_radiance_and_segment_visibility(self):
        # Receiver front at z=-4, camera at the origin looking down -Z.
        # At the center witness the shadow crosses (1.5,0,-3), out of
        # the camera ray. Moving the light to -X clears the same receiver.
        # A blocker beyond the emitter must not shadow that receiver.
        self.project['nodes'] = [dict(name='A', camera=dict(yfov_degrees=90)),
                                 dict(name='Rig', translation=[0, 0, -2]),
                                 dict(name='Lamp', parent='Rig', light=dict(type='point')),
                                 dict(name='Wall', material='receiver'),
                                 dict(name='Block', material='absorber')]
        self.project['materials'] = dict(receiver=dict(base_color=[1, 1, 1, 1], roughness=1),
                                         absorber=dict(base_color=[0, 0, 0, 1], metallic=1, roughness=1))
        self.project['finals_look'] = {'environment_strength': 0}
        self.project['shots'] = [dict(id='one', camera='A', start=0, end=8)]
        del self.project['events']
        color = (1, .5, .25)
        spp = 16
        self.args[self.args.index('--spp')+1] = str(spp)
        self.args[-1:] = ['.25', '--time', '.125']

        def hash32(n):
            n = ((n ^ (n >> 16)) * 0x7feb352d) & 0xffffffff
            n = ((n ^ (n >> 15)) * 0x846ca68b) & 0xffffffff
            return n ^ (n >> 16)

        def unit(v):
            length = math.sqrt(sum(a*a for a in v))
            return [a / length for a in v]

        def expected(x, y, lx, intensity):
            # Single diffuse/GGX reflection for white, roughness 1, metal 0.
            # At this roughness D is 1/pi and each Smith term is 2c/(1+c).
            rng = hash32(y*64+x)
            total = 0
            for _ in range(spp):
                draws = [((hash32((rng + i*0x9e3779b9) & 0xffffffff) >> 8) / 2**24) for i in (1, 2)]
                # Two camera draws plus the three BSDF draws at the receiver.
                # The analytic path is only used for the no-occluder control.
                rng = (rng + 5*0x9e3779b9) & 0xffffffff
                sx = 2*(x+draws[0])/64-1
                sy = 1-2*(y+draws[1])/64
                to_light = [lx-4*sx, -4*sy, 2-1e-5]
                wo, wi = unit([-sx, -sy, 1]), unit(to_light)
                half = unit([a+b for a, b in zip(wo, wi)])
                fresnel = .04 + .96*(1-sum(a*b for a, b in zip(wo, half)))**5
                total += (1-fresnel + fresnel/((1+wo[2])*(1+wi[2]))) * wi[2] / sum(a*a for a in to_light)
            return [c*intensity*total/(math.pi*spp) for c in color]

        points = [(31, 32), (13, 32)]
        cases = [('open', 3, 128, (9, 0, -3)), ('blocked', 3, 128, (1.5, 0, -3)),
                 ('beyond', 3, 128, (4.5, 0, -1)), ('moved', -3, 128, (1.5, 0, -3)),
                 ('half', 3, 64, (9, 0, -3)), ('off', 3, 0, (9, 0, -3))]
        results = {}
        for name, lx, intensity, (bx, by, bz) in cases:
            self.geom.write_text('box Wall 12 12 .5\nmove Wall 0 0 -4.25\n'
                                 f'box Block .5 .5 .5\nmove Block {bx} {by} {bz}\n')
            self.project['tracks'] = [dict(node='Lamp', path=path, frames=[0, 1], values=[first, value])
                                      for path, first, value in [('translation', [0, 0, 0], [lx, 0, 0]),
                                                                 ('light.intensity', 1, intensity),
                                                                 ('light.color', [0, 0, 1], color)]]
            self.scene.write_text(json.dumps(self.project))
            for backend in ('cpu', 'vulkan-software'):
                out = self.root / f'{name}-{backend}'
                p = self.run_cli('-o', out, backend=backend)
                if backend == 'vulkan-software':
                    self.assertIn('vulkan-software (CPU device) device=llvmpipe', p.stderr)
                    self.assertRegex(p.stderr, r'completed compute/fence/readback .*samples=65536 .*shadows=[1-9][0-9]*')
                path = out / 'frame-000000.exr'
                w, h, pixels, tags = read_exr(path)
                self.assertEqual((w, h), (64, 64))
                self.assertEqual(tags['bfSavedFrame'], ('int', struct.pack('<i', 1)))
                results[name, backend] = [pixels[y*w+x] for x, y in points]
                if name == 'open' and backend == 'vulkan-software':
                    original = path.read_bytes()
                    record = (out / 'job.txt').read_bytes()
                    path.unlink()
                    self.run_cli('--resume', '-o', out)
                    self.assertEqual(path.read_bytes(), original)
                    self.assertEqual((out / 'job.txt').read_bytes(), record)

        for backend in ('cpu', 'vulkan-software'):
            for name, lx in [('open', 3), ('moved', -3)]:
                for (x, y), actual in zip(points, results[name, backend]):
                    for a, e in zip(actual, expected(x, y, lx, 128)):
                        self.assertAlmostEqual(a, e, delta=2e-5, msg=(name, backend, x, y, actual))
            center, side = results['open', backend]
            self.assertGreater(center[0], 1)
            self.assertEqual(results['blocked', backend], [(0, 0, 0), side])
            self.assertEqual(results['beyond', backend], [center, side])
            self.assertGreater(results['moved', backend][0][0], 1)
            self.assertGreater(results['moved', backend][1][0], 4*side[0])
            self.assertEqual(results['half', backend], [tuple(c*.5 for c in rgb) for rgb in (center, side)])
            self.assertEqual(results['off', backend], [(0, 0, 0)]*len(points))
        for name, *_ in cases:
            for cpu, vk in zip(results[name, 'cpu'], results[name, 'vulkan-software']):
                for a, b in zip(cpu, vk):
                    self.assertAlmostEqual(a, b, delta=2e-5, msg=(name, cpu, vk))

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

    def test_unsupported_point_scene_refused_before_device_open(self):
        dead = dict(self.env, VK_ICD_FILENAMES=str(self.root / 'no-icd.json'))
        base_nodes = self.project['nodes'][:]
        point = dict(name='Lamp', light=dict(type='point', intensity=0))
        for nodes, extra, end, expected in [
            ([dict(name='Lamp', light=dict(type='point', range=10))], {}, '.125', 'finite light range'),
            ([point, dict(point, name='Extra')], {}, '.125', 'at most one point light'),
            ([point], {'finals_look': {'disk_radius': 1}}, '.125', 'does not support disk lights'),
        ]:
            with self.subTest(expected=expected):
                self.project['nodes'] = base_nodes + nodes
                self.scene.write_text(json.dumps(dict(self.project, **extra)))
                self.args[-1] = end
                p = self.run_cli('-o', self.out, env=dead, code=1)
                self.assertIn(expected, p.stderr)
                self.assertFalse(self.out.exists())

    def test_sequence_admission_bounds(self):
        del self.args[-2:]
        self.project['duration'] = 65 / 8
        self.project['shots'][-1]['end'] = 65
        self.scene.write_text(json.dumps(self.project))
        dead = dict(self.env, VK_ICD_FILENAMES=str(self.root / 'no-icd.json'))

        def refuse(reason, *flags):
            p = self.run_cli(*flags, '-o', self.out, env=dead, code=1)
            self.assertIn(reason, p.stderr)
            self.assertFalse(self.out.exists())

        refuse('at most 64 selected frames')
        refuse('Vulkan initialization failed', '--end', '8')  # exactly 64 frames
        for name, value in [('width', 256), ('height', 256), ('spp', 64)]:
            self.args[self.args.index('--'+name)+1] = str(value)
        # Eight full-size frames fit; the ninth exceeds the Vulkan trace budget.
        refuse('Vulkan initialization failed', '--end', '1')
        refuse('Vulkan finals sequence trace work limit', '--end', '1.125')

    def test_invalid_non_probe_sample_is_refused_before_device_or_job_access(self):
        self.sequence_fixture(point=True)
        dead = dict(self.env, VK_ICD_FILENAMES=str(self.root / 'no-icd.json'))
        existing = self.root / 'untouched'
        existing.mkdir()
        # Source frame 1 is outside the sparse probe at 0, 3, 7. Validate
        # each of camera, current transformed triangles and light at frame 1.
        for node, path, valid, invalid, reason in [
            ('A', 'scale', [1, 1, 1], [2, 1, 1], 'frame 1 requires a rigid camera'),
            ('Rig', 'scale', [1, 1, 1], [1, 1, 1e-12], 'frame 1: degenerate triangle'),
            ('Lamp', 'light.intensity', 32, 1e13, 'frame 1: project light outside numeric limits'),
        ]:
            with self.subTest(node=node):
                track = dict(node=node, path=path, frames=[0, 1, 2], values=[valid, invalid, valid])
                self.project['tracks'].append(track)
                self.scene.write_text(json.dumps(self.project))
                for flags in [('--probe',), ('-o', self.out), ('--resume', '-o', existing)]:
                    p = self.run_cli(*flags, env=dead, code=1)
                    self.assertIn(reason, p.stderr)
                    self.assertNotIn('Vulkan initialization failed', p.stderr)
                    self.assertFalse(self.out.exists())
                    self.assertEqual(list(existing.iterdir()), [])
                p = self.run_cli('--time', '.25', '--probe', env=dead, code=1)
                self.assertIn('Vulkan initialization failed', p.stderr)
                self.project['tracks'].pop()

        # The same non-rigid camera at the exact cut is no longer selected.
        self.project['tracks'].append(dict(node='A', path='scale', interpolation='STEP',
                                           frames=[0, 4], values=[[1, 1, 1], [2, 1, 1]]))
        self.scene.write_text(json.dumps(self.project))
        self.assertEqual(json.loads(self.run_cli('--probe').stdout)['frames'], 8)

    @unittest.skipUnless(os.getenv('BLOODFORGE_TEST_VULKAN_UNLIT_CORE'), 'requires frozen unlit CLI and adjacent module')
    @unittest.skipIf(EMBEDDED, 'legacy adjacent module compatibility')
    def test_frozen_unlit_module_and_checkpoint_compatibility(self):
        legacy = Path(os.environ['BLOODFORGE_TEST_VULKAN_UNLIT_CORE'])
        mixed = self.root / 'new-core-old-module' / 'bloodforge'
        mixed.parent.mkdir()
        module = 'bloodforge-vulkan-finals-v1.so'
        shutil.copy2(BIN, mixed)
        shutil.copy2(legacy.with_name(module), mixed.with_name(module))
        self.run_cli('-o', self.out, binary=legacy)
        path = self.out / 'frame-000000.exr'
        original = path.read_bytes()
        record = (self.out / 'job.txt').read_bytes()
        self.assertIn('job mismatch', self.run_cli('--resume', '-o', self.out, code=1).stderr)
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual((self.out / 'job.txt').read_bytes(), record)
        path.unlink()
        self.run_cli('--resume', '-o', self.out, binary=mixed)
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual((self.out / 'job.txt').read_bytes(), record)
        current = self.root / 'current'
        self.run_cli('-o', current)
        self.assertEqual(read_exr(current / path.name)[:3], read_exr(path)[:3])

        self.project['nodes'].append(dict(name='Point', translation=[-1, 2, -1], light=dict(type='point')))
        self.scene.write_text(json.dumps(self.project))
        old_cpu, new_cpu = self.root / 'old-cpu', self.root / 'new-cpu'
        self.run_cli('-o', old_cpu, backend='cpu', binary=legacy)
        self.run_cli('-o', new_cpu, backend='cpu')
        self.assertEqual((old_cpu / path.name).read_bytes(), (new_cpu / path.name).read_bytes())
        self.assertEqual((old_cpu / 'job.txt').read_bytes(), (new_cpu / 'job.txt').read_bytes())
        refused = self.root / 'point-with-old-module'
        p = self.run_cli('-o', refused, binary=mixed, code=1)
        self.assertIn('adjacent module does not support point lights', p.stderr)
        self.assertNotIn('device_uuid=', p.stderr)
        self.assertFalse(refused.exists())

    @unittest.skipIf(EMBEDDED, 'legacy module load and ABI failures')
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
    @unittest.skipIf(EMBEDDED, 'legacy module identity (embedded: test_vulkan_single)')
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

    def fault_environment(self):
        if not EMBEDDED:
            shim = os.getenv('BLOODFORGE_TEST_VULKAN_FAULT_SO')
            if not shim:
                self.skipTest('set BLOODFORGE_TEST_VULKAN_FAULT_SO for legacy direct-symbol faults')
            return dict(self.env, LD_PRELOAD=shim)

        real = os.getenv('BLOODFORGE_TEST_REAL_VULKAN_LOADER')
        if not real:
            self.skipTest('set BLOODFORGE_TEST_REAL_VULKAN_LOADER for embedded proc-table faults')
        self.assertTrue(Path(real).is_absolute() and Path(real).is_file(), real)
        proxy = self.root / 'libvulkan.so.1'
        subprocess.run([*shlex.split(os.getenv('CC', 'cc')), '-Wall', '-Wextra', '-Werror', '-shared', '-fPIC',
                        '-Wl,-soname,libvulkan.so.1', '-DBF_TEST_EMBEDDED=1',
                        *shlex.split(os.getenv('VULKAN_CPPFLAGS', '')),
                        Path(__file__).with_name('vulkan_finals_faults.c'), '-ldl', '-o', proxy], check=True)
        paths = [str(self.root)]
        if self.env.get('LD_LIBRARY_PATH'):
            paths.append(self.env['LD_LIBRARY_PATH'])
        return dict(self.env, LD_LIBRARY_PATH=os.pathsep.join(paths), BF_TEST_REAL_VULKAN_LOADER=real)

    def test_limits_and_failed_dispatch_never_publish_frame(self):
        fault_env = self.fault_environment()
        for fault, expected in [('limit', 'storage buffer range'), ('allocation', 'storage allocation exceeds'),
                                ('timeout', '(timeout)'), ('lost', '(device lost)')]:
            with self.subTest(fault=fault):
                out = self.root / fault
                env = dict(fault_env, BF_TEST_VKF_FAULT=fault)
                p = self.run_cli('-o', out, env=env, code=1)
                self.assertIn(expected, p.stderr)
                if fault in ('limit', 'allocation'):
                    self.assertFalse(out.exists())
                else:
                    self.assertIn(f'injected {fault} after real fence 1', p.stderr)
                    self.assertEqual({p.name for p in out.iterdir()}, {'job.txt', '.job.txt.lock'})
                    checkpoint = (out / 'job.txt').read_bytes()
                    self.run_cli('--resume', '-o', out)
                    self.assertEqual(checkpoint, (out / 'job.txt').read_bytes())
                    self.assertEqual(read_exr(out / 'frame-000000.exr')[:2], (64, 64))

    def test_late_fence_fault_preserves_only_completed_frames(self):
        fault_env = self.fault_environment()
        self.sequence_fixture(point=True)
        full = self.root / 'full'
        p = self.run_cli('-o', full)
        tiles = int(re.search(r'completed compute/fence/readback tiles=(\d+)', p.stderr)[1])
        self.assertGreaterEqual(tiles, 2)
        wait = str(2*tiles+2)  # second tile of frame 2, after frames 0 and 1 published
        for fault, reason in [('timeout', '(timeout)'), ('lost', '(device lost)')]:
            with self.subTest(fault=fault):
                out = self.root / fault
                env = dict(fault_env, BF_TEST_VKF_FAULT=fault, BF_TEST_VKF_WAIT_AT=wait)
                p = self.run_cli('-o', out, env=env, code=1)
                self.assertIn(f'injected {fault} after real fence {wait}', p.stderr)
                self.assertIn(reason, p.stderr)
                self.assertEqual(p.stderr.count('completed compute/fence/readback'), 2)
                keep = self.retained_files(out)
                self.assertEqual(set(keep), {'job.txt', 'frame-000000.exr', 'frame-000001.exr'})
                self.assertEqual({p.name for p in out.iterdir()}, set(keep) | {'.job.txt.lock'})
                for name in keep:
                    self.assertEqual((out / name).read_bytes(), (full / name).read_bytes())
                p = self.run_cli('--resume', '-o', out)
                self.assertEqual(p.stderr.count('completed compute/fence/readback'), 6)
                after = self.retained_files(out)
                self.assertEqual(keep, {name: after[name] for name in keep})
                self.assertEqual(set(after), set(self.retained_files(full)))
                for name in after:
                    self.assertEqual((out / name).read_bytes(), (full / name).read_bytes())
